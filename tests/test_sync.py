# tests/test_sync.py
"""The transport double the sync tests share.

The transport is faked; local IO is REAL inside the temp profile.  The
merge itself is driven by the index and lives in sync_format4, so this
file keeps only the double - the tests that use it are in
test_sync_findings_16_24.py.
Run with: python tests/run_all.py
"""

from __future__ import annotations

import os

import helpers

helpers.setup_syspath()
helpers.setup_argv()


class _FakeDbx:
    """Minimal transport double with a canned cloud state."""

    def __init__(self):
        self.remote_files = {}  # dbx path -> content str
        self.remote_meta = []  # [(path, size, mtime)]
        self.deleted = []
        self.sent = []  # [(local, dbx)]
        self.sent_content = {}  # dbx -> content
        self.created = []

    def join(self, *args):
        return '/'.join(args)

    def Connect(self):
        return True

    def Disconnect(self):
        pass

    def exists(self, path):
        return False

    def convert_to_dbx(self, fl, prefix):
        return fl.replace(prefix, '').lstrip('/')

    def delete(self, path):
        pass

    def create_dir(self, path):
        self.created.append(path)

    def get_file(self, remote, local):
        if remote in self.remote_files:
            content = self.remote_files[remote]
        else:
            raise IOError('not found: %s' % remote)
        os.makedirs(os.path.dirname(local), exist_ok=True)
        with open(local, 'w', encoding='utf-8') as f:
            f.write(content)

    def send_file(self, local, dbx):
        with open(local, encoding='utf-8') as f:
            self.sent_content[dbx] = f.read()
        self.sent.append((local, dbx))

    def delete_files_list(self, lst):
        self.deleted.append(list(lst))

    def tree_sends(self):
        """Content sends minus service files (lock/corruption/stamp/
        manifest bookkeeping) - what the merge engine actually moved."""
        skip = ('synclock', 'corruption', 'vdbsync')
        return [(local, dbx) for local, dbx in self.sent
                if dbx.split('/')[-1] not in skip]

    def send_files_list(self, lst, prefix, dbx_dir):
        for local in lst:
            rel = local.replace(prefix, '').lstrip('/\\').replace('\\', '/')
            dbx = dbx_dir + '/' + rel
            with open(local, encoding='utf-8') as f:
                self.sent_content[dbx] = f.read()
            self.sent.append((local, dbx))

    def get_files_list(self, lst, prefix, local_path):
        for dbx in lst:
            rel = dbx.replace(prefix, '').lstrip('/')
            dest = os.path.join(local_path, *rel.split('/'))
            os.makedirs(os.path.dirname(dest), exist_ok=True)
            with open(dest, 'w', encoding='utf-8') as f:
                f.write(self.remote_files[dbx])

    def walk_files(self, *args):
        return []

    def walk_meta(self, *args):
        return list(self.remote_meta)
