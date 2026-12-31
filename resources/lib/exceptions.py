# resources/lib/exceptions.py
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
# Addon-specific exceptions .
#
# AddonError is raised for fatal setup failures (currently by
# ctvsobj.os_create when the TVS folder cannot be created); other
# error paths report via errord()/deb.addraise() instead of raising.
########## EXCEPTIONS:


class AddonError(Exception):
    """Base class for all addon-specific errors."""

# AddonConfigError/AddonDataError removed - dead code (never raised
# anywhere; only AddonError is used, by ctvsobj os_create)