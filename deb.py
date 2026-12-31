# deb.py
from __future__ import annotations
#
#     Copyright (C) 2016 Taifxx
#
#    This program is free software: you can redistribute it and/or modify
#    it under the terms of the GNU General Public License as published by
#    the Free Software Foundation, either version 3 of the License, or
#    (at your option) any later version.
#
#    This program is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#    GNU General Public License for more details.
#
#    You should have received a copy of the GNU General Public License
#    along with this program. If not, see <http://www.gnu.org/licenses/>.
#
########## DEB:

### Import modules ...
import os
import sys
import time
import traceback

# cap the _errors_ log: recurring errors must not grow it without bound.
# The date format is locale-independent: %x is ambiguous across locales.
_MAX_LOG_SIZE = 256 * 1024


def addraise(filepath: str) -> None:
    current_time_sec = time.localtime(time.time())
    err_time = time.strftime('%H:%M:%S', current_time_sec)
    err_date = time.strftime('%Y-%m-%d', current_time_sec)
    _err_type, _err_msg, _err_tb = sys.exc_info()
    err_type = str(_err_type)
    err_msg = str(_err_msg)
    err_tb = ''.join(traceback.format_tb(_err_tb))

    line = '--------------------------------------------------------------'
    data = (
        f'{line}\nEXCEPTION :: {err_date} :: {err_time} \nTraceback ::\n'
        f'---\n{err_tb}---\nType      :: {err_type}\n'
        f'Message   :: {err_msg}\n---\n'
    )

    data2 = (
        'Extended  :: \n'
        f'Platform   : {sys.platform}\n'
        f'Coding sys : {sys.getfilesystemencoding()}\n'
        f'Coding def : {sys.getdefaultencoding()}\n\n'
    )

    try:
        oversized = (os.path.exists(filepath)
                     and os.path.getsize(filepath) > _MAX_LOG_SIZE)
    except OSError:
        oversized = False

    try:
        if oversized:
            # Write the replacement first.  If opening or replacing it
            # fails, the previous diagnostic log remains intact.
            replacement = filepath + '.new'
            try:
                with open(replacement, 'w', encoding='utf-8') as file:
                    file.write(data + data2)
                os.replace(replacement, filepath)
            except OSError:
                try:
                    os.remove(replacement)
                except OSError:
                    pass
        else:
            with open(filepath, 'a', encoding='utf-8') as file:
                file.write(data + data2)
    except OSError:
        pass  # the crash-logger must never mask the original exception

