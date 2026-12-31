# resources/lib/repositories/__init__.py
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
# Storage layer : dos (file ops), zip (backup archive),
# lib (library paths), li2 (listitem scanning, integration variant).
########## __INIT__:

# NOTE: this package no longer re-exports anything — consumers import
# from resources.lib.repositories.dos / .zip / .lib / .li2 directly.