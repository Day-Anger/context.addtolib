"""The link table is machine-local and must not travel between the boxes.

It maps the sources of the library to their absolute paths - the paths
of the machine it was written on.  Synced as an ordinary file it
differs on every path, so every sync ends in a conflict over it.
"""
import sys
import unittest

sys.path.insert(0, 'tests')
sys.path.insert(0, '.')
import helpers

helpers.setup_syspath()
helpers.setup_argv()

from resources.lib.services.sync import DbxSync


class MachineLocalFileCase(unittest.TestCase):

    def test_the_link_table_is_machine_local(self):
        self.assertTrue(DbxSync._is_machine_local('/lib/linktable'))
        self.assertTrue(DbxSync._is_machine_local('lib\\linktable'))

    def test_the_library_files_are_not(self):
        for key in ('/lib/TV Shows/x/tvs.pack',
                    '/lib/TV Shows/x/невский.strm',
                    '/lib/TV Shows/x/tvs.eraw'):
            self.assertFalse(DbxSync._is_machine_local(key), key)

    def test_a_file_that_ends_like_it_is_not(self):
        # only the file name counts, not a prefix of it
        self.assertFalse(DbxSync._is_machine_local('/lib/linktable.json'))
        self.assertFalse(DbxSync._is_machine_local('/lib/mylinktable'))


if __name__ == '__main__':
    unittest.main()
