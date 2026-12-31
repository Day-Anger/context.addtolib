# tests/test_transport_body_cap.py
"""A response body is read to memory, so it is bounded (registry N-263).

The thin clients read the answer with one `resp.read()`: a broken or hostile
remote could announce gigabytes and a 512 MB box would try to hold them.  The
cap is far above anything the sync moves (a pack is tens of KB).

Run with: python tests/run_all.py
"""

from __future__ import annotations

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import resources.lib.services.dbxv2 as dbxv2
import resources.lib.services.gdrive as gdrive


class _Response:
    """The part of an HTTP response the reader touches."""

    def __init__(self, body: bytes, announced=None, amt_aware: bool = True):
        self.body = body
        self.headers = {'content-length': str(announced if announced is not None
                                              else len(body))}
        self.amt_aware = amt_aware

    def read(self, amt=None):
        if amt is None or not self.amt_aware:
            return self.body
        return self.body[:amt]


class BodyCapCase(helpers.AddonTestCase):
    def _modules(self):
        return ((dbxv2, dbxv2.DbxError, dbxv2.MAX_BODY_BYTES),
                (gdrive, gdrive.GdError, gdrive.MAX_BODY_BYTES))

    def test_a_body_under_the_cap_is_read_whole(self):
        for module, _error, _limit in self._modules():
            body = module._read_body(_Response(b'x' * 1024))
            self.assertEqual(len(body), 1024)

    def test_an_announced_body_over_the_cap_is_refused_before_reading(self):
        for module, error, limit in self._modules():
            with self.assertRaises(error) as caught:
                module._read_body(_Response(b'', announced=limit + 1))
            self.assertEqual(caught.exception.tag, 'body_too_large')

    def test_a_body_over_the_cap_without_a_length_is_refused(self):
        # no content-length (chunked): the read itself is capped
        for module, error, limit in self._modules():
            response = _Response(b'x' * (limit + 1), announced=0)
            with self.assertRaises(error) as caught:
                module._read_body(response)
            self.assertEqual(caught.exception.tag, 'body_too_large')

    def test_a_response_without_a_capped_read_is_still_bounded(self):
        for module, error, limit in self._modules():
            response = _Response(b'x' * (limit + 1), announced=0,
                                 amt_aware=False)
            with self.assertRaises(error):
                module._read_body(response)

    def test_a_garbage_length_does_not_crash_the_read(self):
        for module, _error, _limit in self._modules():
            response = _Response(b'ok')
            response.headers = {'content-length': 'not a number'}
            self.assertEqual(module._read_body(response), b'ok')
