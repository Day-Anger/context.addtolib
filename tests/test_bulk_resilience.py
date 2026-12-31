# tests/test_bulk_resilience.py
"""The bulk pool must survive provider throttling.

A 429 from the provider must not kill the whole batch ("bulk failed"): an
upload of a thousand files would be lost because one file was throttled.
The pool now re-queues a throttled item, and a 429 holds every worker
back instead of only the unlucky one.
"""

from __future__ import annotations

from unittest import mock

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.dropboxapi as dropboxapi
from resources.lib.services.dbxv2 import DbxError


class _PoolHost:
    """The bits of the transport that _parallel_map touches."""

    progstepfnc = None
    progmsg = ''

    def raise_report(self):
        pass


class BulkResilienceCase(helpers.AddonTestCase):

    def test_a_throttled_item_is_requeued_and_the_batch_completes(self):
        host = _PoolHost()
        seen = []

        def fn(item):
            seen.append(item)
            if item == 'b' and seen.count('b') < 3:
                raise DbxError(429, 'transient', 'slow down', 0.0, retryable=True)
            return item.upper()

        out = dropboxapi.DropboxConnect._parallel_map(host, fn, ['a', 'b', 'c'])
        self.assertEqual(out, ['A', 'B', 'C'],
                         'the throttled item must not lose the batch')
        self.assertGreaterEqual(seen.count('b'), 3)

    def test_a_permanently_failing_item_fails_the_batch(self):
        host = _PoolHost()

        def fn(item):
            raise DbxError(429, 'transient', 'slow down', 0.0, retryable=True)

        with self.assertRaises(DbxError):
            dropboxapi.DropboxConnect._parallel_map(host, fn, ['a'])

    def test_a_programming_error_is_not_retried(self):
        host = _PoolHost()
        calls = []

        def fn(item):
            calls.append(item)
            raise DbxError(400, 'bad', 'nope', 0.0, retryable=False)

        with self.assertRaises(DbxError):
            dropboxapi.DropboxConnect._parallel_map(host, fn, ['a'])
        self.assertEqual(len(calls), 1,
                         'a non-retryable error must not be retried')

    def test_the_results_keep_the_submission_order(self):
        host = _PoolHost()

        def fn(item):
            return item

        out = dropboxapi.DropboxConnect._parallel_map(host, fn, ['x', 'y', 'z'])
        self.assertEqual(out, ['x', 'y', 'z'])

    def test_a_429_holds_every_worker_back(self):
        client = object.__new__(dropboxapi.DropboxConnect)
        client.limit_time = 5
        client.limit_count = 3
        calls = []

        def fail():
            calls.append(1)
            raise DbxError(429, 'transient', 'slow down', 0.0, retryable=True)

        with mock.patch.object(dropboxapi, 'wait') as wait:
            with self.assertRaises(DbxError):
                client._retry_call(fail)
        self.assertTrue(wait.called)
        sleeps = [call[0][0] for call in wait.call_args_list]
        self.assertIn(dropboxapi.THROTTLE_PAUSE, sleeps,
                      'a 429 must pause longer than a plain backoff')
        self.assertGreater(getattr(client, '_throttle_until', 0.0), 0.0,
                           'the throttle was not armed for the other workers')

    def test_a_plain_transient_error_keeps_the_short_backoff(self):
        client = object.__new__(dropboxapi.DropboxConnect)
        client.limit_time = 5
        client.limit_count = 1

        def fail():
            raise DbxError(500, 'transient', 'oops', 0.0, retryable=True)

        with mock.patch.object(dropboxapi, 'wait') as wait:
            with self.assertRaises(DbxError):
                client._retry_call(fail)
        sleeps = [call[0][0] for call in wait.call_args_list]
        self.assertIn(5, sleeps, 'the exponential backoff was lost')

    def test_the_throttle_holds_the_next_call_back(self):
        client = object.__new__(dropboxapi.DropboxConnect)
        client._throttle_until = 0.0
        with mock.patch.object(dropboxapi, 'wait') as wait:
            client._wait_throttle()
        wait.assert_not_called()
        client._throttle_until = 9999999999.0
        with mock.patch.object(dropboxapi, 'wait') as wait:
            client._wait_throttle()
        self.assertTrue(wait.called, 'the throttle did not hold the worker')

    def test_a_429_slows_the_whole_pool_down(self):
        client = object.__new__(dropboxapi.DropboxConnect)
        client.limit_time = 1
        client.limit_count = 1
        client._interval = dropboxapi.MIN_REQUEST_INTERVAL

        def fail():
            raise DbxError(429, 'transient', 'slow down', 0.0, retryable=True)

        with mock.patch.object(dropboxapi, 'wait'):
            with self.assertRaises(DbxError):
                client._retry_call(fail)
        self.assertGreater(client._interval, dropboxapi.MIN_REQUEST_INTERVAL,
                           'the request rate was not lowered')

    def test_the_request_rate_is_capped(self):
        client = object.__new__(dropboxapi.DropboxConnect)
        client._interval = dropboxapi.MAX_REQUEST_INTERVAL
        with mock.patch.object(dropboxapi, 'wait'):
            client._pace()
        self.assertLessEqual(client._interval, dropboxapi.MAX_REQUEST_INTERVAL)

    def test_the_pacing_holds_the_next_request_start(self):
        client = object.__new__(dropboxapi.DropboxConnect)
        client._interval = 0.0
        client._next_request_at = 9999999999.0
        with mock.patch.object(dropboxapi, 'wait') as wait:
            client._pace()
        self.assertTrue(wait.called, 'the pacing did not hold the request')

    def test_concurrent_workers_get_different_slots(self):
        """The slot reservation must be atomic.

        Without the lock every worker read the same timestamp and they
        all fired at once - the exact burst the provider refuses, which
        is what made the pool useless.
        """
        import threading
        client = object.__new__(dropboxapi.DropboxConnect)
        client._interval = 0.5
        client._next_request_at = 0.0
        starts = []
        barrier = threading.Barrier(8)

        def worker():
            barrier.wait()
            with mock.patch.object(dropboxapi, 'wait'):
                client._pace()
                starts.append(client._next_request_at)

        threads = [threading.Thread(target=worker) for _ in range(8)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        # every worker must have reserved its own slot
        self.assertEqual(len(set(starts)), 8,
                         'the workers shared a slot - the rate is not limited')
