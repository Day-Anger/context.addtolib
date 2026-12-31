# resources/lib/utils/deecode.py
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
########## DEECODE:
### Encode, Decode ...
def de(text):
    try:
        return text.decode('utf-8')
    except (UnicodeDecodeError, AttributeError):
        return text


# Python 3 only (Kodi 21+): e() is identity, the py2 .encode branch
# and the esys version switch are dead - de() above does the only
# live work (bytes->str decoding)
def e(text):
    return text


def ede(text): return e(de(text))


def jede(*args): return map(ede, args)


def esys(e_text):
    return e_text

