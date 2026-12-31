# tests/test_jsp_relative_probe.py
"""A listing asked with a name that has no base must name its caller.

    warning: CreateLoader - unsupported protocol(addons) in
    addons://install/tvs.pack

The warning appears once per PlgMain run that actually executed, on the
thread that won the startup guard, always before the action body.  Every
DOS entry point carries the relative-path probe, and no `[dos] RELATIVE`
line appears anywhere in that log - so the bare name does not pass through
DOS.  The listing is asked through Kodi's directory loader, which resolves
a name without a base against the running add-on: `CreateLoader` is the
directory-loader path, and the only entry to it that bypasses DOS is the
JSON-RPC listing.

The probe is diagnostics only.  A relative path already answers nothing,
so the empty result the probe returns is the result the failed loader
gives anyway.

Run with: python tests/run_all.py
"""

from __future__ import annotations

import xbmc

import helpers

helpers.setup_syspath()
helpers.setup_argv()

import li  # noqa: E402  (root standalone module, like ctx.py does)
import resources.lib.models.li2_ as li2_  # noqa: E402
from resources.lib.constants import (  # noqa: E402
    TAG_PAR_SCRIPT_ID,
    TAG_PAR_TVSPACK_FILE,
)


def _named(api: str) -> bool:
    lines = [msg for msg, _level in xbmc.log_calls]
    marker = f'[dos] RELATIVE path in {api}'
    return any(marker in line and TAG_PAR_TVSPACK_FILE in line
               for line in lines)


class JspRelativeProbeCase(helpers.AddonTestCase):

    def test_li_names_the_caller_of_a_bare_name(self) -> None:
        jsp = li.get_jsp(TAG_PAR_TVSPACK_FILE, 'S')
        logged = [m for m, _ in xbmc.log_calls]
        self.assertTrue(_named('get_jsp'), f'log: {logged}')
        self.assertEqual(jsp.count, 0)
        self.assertEqual(jsp.link, TAG_PAR_TVSPACK_FILE)
        # the caller is named instead of the loader being asked
        self.assertEqual(xbmc.jsonrpc_calls, [], 'the listing was still asked')

    def test_li2_names_the_caller_of_a_bare_name(self) -> None:
        jsp = li2_.get_jsp(TAG_PAR_TVSPACK_FILE, 'S')
        logged = [m for m, _ in xbmc.log_calls]
        self.assertTrue(_named('get_jsp'), f'log: {logged}')
        self.assertEqual(jsp.count, 0)
        self.assertEqual(xbmc.jsonrpc_calls, [], 'the listing was still asked')

    def test_the_items_object_of_a_bare_name_stays_empty(self) -> None:
        items = li2_.VidItems(TAG_PAR_TVSPACK_FILE, 'S')
        self.assertEqual(items.vid_list_items, [])
        self.assertEqual(items.vid_c_path, TAG_PAR_TVSPACK_FILE)
        self.assertEqual(xbmc.jsonrpc_calls, [], 'the listing was still asked')

    def test_a_protocol_path_is_not_a_bare_name(self) -> None:
        # the probe must not touch a path that has its own base
        self.jsonrpc('Files.GetDirectory', '{"result":{"files":[]}}')
        jsp = li2_.get_jsp('plugin://x', 'S')
        self.assertEqual(xbmc.log_calls, [], f'log: {xbmc.log_calls}')
        calls = xbmc.jsonrpc_calls
        self.assertEqual(len(calls), 1, 'the listing was not asked')
        self.assertEqual(jsp.count, 0)

    def test_the_probe_line_carries_the_script_id(self) -> None:
        li.get_jsp(TAG_PAR_TVSPACK_FILE, 'S')
        lines = [msg for msg, _level in xbmc.log_calls]
        prefix = f'[{TAG_PAR_SCRIPT_ID}]'
        hit = any(msg.startswith(prefix) for msg in lines)
        self.assertTrue(hit, f'log: {lines}')


if __name__ == '__main__':
    import unittest

    unittest.main()
