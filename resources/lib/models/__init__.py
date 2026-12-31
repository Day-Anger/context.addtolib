# resources/lib/models/__init__.py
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
# Data models : ctvsobj (TVS object), call (CPlayer/CMedInfo),
# li2_ (listitem scanning, JSP variant).
#
# NOTE: li2_ is NOT star-imported here — it is a variant of li.py whose
# classes (vidItems etc.) would shadow the li.py originals that flow in via
# call -> ext -> repositories -> li2 -> li (baseline binding, mypy conflict).
# Import it directly: `import resources.lib.models.li2_ as LI2`.
########## __INIT__:

# NOTE: this package no longer re-exports anything — consumers import
# from resources.lib.models.ctvsobj / .call directly.