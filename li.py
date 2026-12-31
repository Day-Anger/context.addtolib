# li.py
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
########## LI Standalone (+JSP): one implementation, one module.

### The listitem scanning lives in resources/lib/models/li2_.py.  This name is
### an alias of that module, not a copy: a module global set through either
### name is the same object, and there is one implementation to maintain.
import sys as _sys

from resources.lib.models import li2_ as _impl

_sys.modules[__name__] = _impl
