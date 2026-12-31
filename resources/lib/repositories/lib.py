# resources/lib/repositories/lib.py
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
########## LIB:

### Import modules ...
import resources.lib.repositories.dos as DOS
from resources.lib.utils import tools

### Set library folders names ...
class LibPaths:
    
    def __init__(self, addon, lib_folder: str) -> None:
        self.addon     = addon
        self.lib_folder = lib_folder
        # The root is a setting, so the check reads it at call time instead of
        # capturing the value of this construction.
        tools.set_library_filter(self.holds)
    
    def holds(self, path: str) -> bool:
        """True when `path` is inside this library."""
        return DOS.compath_start(path, self.lib)
    
    @property 
    def libpath (self) -> str : return self.addon.libpath    
    @property 
    def lib     (self) -> str : return DOS.join(self.addon.libpath, self.lib_folder)
    @property 
    def mov     (self) -> str : return DOS.join(self.addon.libpath, self.lib_folder, self.addon.mov_folder)
    @property 
    def tvsf    (self) -> str : return DOS.join(self.addon.libpath, self.lib_folder, self.addon.tvs_folder) 
    
    def tvs(self, path): return DOS.join(self.tvsf, path)

    def mov_name(self): return self.addon.mov_folder
    def tvs_name(self): return self.addon.tvs_folder

