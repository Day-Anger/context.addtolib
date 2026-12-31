# tests/test_pending_tasks.py
"""Work that could not run while the library was busy is queued.

The queue is a profile document: a task holds what the work needs, a second
identical task is ignored (ten taps on "update" are one update), a task older
than the TTL is not applied, and a provider that keeps failing loses its task
after MAX_TRIES instead of growing the queue forever.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import os
import time

import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib.services import pending_tasks

ENTRY = {'kind': 'tvs', 'folder': os.path.join('LIB', 'TV Shows', 'probe'),
         'link': 'plugin://probe/season', 'c_name': 'Probe',
         'season': '01', 'numb': 0, 'folmode': False}


class PendingAddCase(helpers.AddonTestCase):

    def test_an_entry_survives_a_round_trip(self):
        self.assertTrue(pending_tasks.enqueue(dict(ENTRY)))

        rows = pending_tasks.entries()

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['link'], ENTRY['link'])
        self.assertEqual(rows[0]['folder'], ENTRY['folder'])
        self.assertIn('ts', rows[0])

    def test_a_second_identical_add_is_ignored(self):
        self.assertTrue(pending_tasks.enqueue(dict(ENTRY)))
        self.assertFalse(pending_tasks.enqueue(dict(ENTRY)))

        self.assertEqual(len(pending_tasks.entries()), 1)

    def test_another_season_is_another_entry(self):
        self.assertTrue(pending_tasks.enqueue(dict(ENTRY)))
        self.assertTrue(pending_tasks.enqueue(dict(ENTRY, season='02')))

        self.assertEqual(len(pending_tasks.entries()), 2)

    def test_two_updates_are_one_task(self):
        self.assertTrue(pending_tasks.enqueue({'kind': 'update', 'path': ''}))
        self.assertFalse(pending_tasks.enqueue({'kind': 'update', 'path': ''}))

        self.assertEqual(len(pending_tasks.entries()), 1)

    def test_two_updates_of_different_paths_are_two_tasks(self):
        self.assertTrue(pending_tasks.enqueue({'kind': 'update', 'path': 'LIB/A'}))
        self.assertTrue(pending_tasks.enqueue({'kind': 'update', 'path': 'LIB/B'}))

        self.assertEqual(len(pending_tasks.entries()), 2)

    def test_two_scans_of_the_same_source_are_one_task(self):
        scan = {'kind': 'scan', 'folder': 'LIB/TV Shows/probe',
                'link': 'plugin://probe/season', 'season': ''}
        self.assertTrue(pending_tasks.enqueue(dict(scan)))
        self.assertFalse(pending_tasks.enqueue(dict(scan)))

        self.assertEqual(len(pending_tasks.entries()), 1)

    def test_an_entry_older_than_the_ttl_is_not_applied(self):
        pending_tasks.enqueue(dict(ENTRY))
        # age the entry past the TTL the way a week of uptime would
        pending_tasks.enqueue(dict(ENTRY, season='03'))
        rows = pending_tasks.entries()
        rows[0]['ts'] = time.time() - pending_tasks.PENDING_TTL - 60
        self.assertTrue(pending_tasks._save(rows))

        fresh = pending_tasks.entries()

        self.assertEqual(len(fresh), 1)
        self.assertEqual(fresh[0]['season'], '03')

    def test_a_successful_entry_leaves_the_queue(self):
        pending_tasks.enqueue(dict(ENTRY))

        applied, failed = pending_tasks.apply_all(lambda row: pending_tasks.TAG_ERR_OK)

        self.assertEqual((applied, failed), (1, 0))
        self.assertEqual(pending_tasks.entries(), [])

    def test_a_failing_entry_is_retried_then_dropped(self):
        pending_tasks.enqueue(dict(ENTRY))

        results = [pending_tasks.apply_all(lambda row: 1) for _ in range(pending_tasks.MAX_TRIES)]

        self.assertEqual([r[0] for r in results], [0, 0, 0])
        self.assertEqual([r[1] for r in results], [1, 1, 1])
        self.assertEqual(pending_tasks.entries(), [],
                         'a provider that stays down must not grow the queue')

    def test_a_failing_entry_survives_the_first_attempt(self):
        pending_tasks.enqueue(dict(ENTRY))

        pending_tasks.apply_all(lambda row: 1)

        rows = pending_tasks.entries()
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['tries'], 1)
