# resources/lib/services/__init__.py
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
# Background services : sync (Dropbox), srv (main service),
# ctx (script starter), dropboxapi (Dropbox connect).
#
# NOTE: no star imports here on purpose. srv.py imports context_ex, which
# does `from resources.lib import *` — importing srv during resources/lib
# __init__ would hit a partially-initialized package. Submodules are
# imported directly by their consumers (call.py, __init__.py, service.py,
# context.py, lfm_service.py).
########## __INIT__: