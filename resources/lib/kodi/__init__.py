# resources/lib/kodi/__init__.py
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
# Kodi-facing layer : un (module union), gui (dialogs), addon
# (CAddon), progress (CProgress), comps (PATTERN), menues, help.
#
# NOTE: un must be imported FIRST — it builds the addon link and the
# tl/tla/tlraw/decolor lambdas that the other modules rely on.
########## __INIT__:

# NOTE: this package no longer re-exports anything — consumers import
# from resources.lib.kodi.un / .gui / .addon / ... directly.