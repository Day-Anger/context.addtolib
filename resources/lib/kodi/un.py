# resources/lib/kodi/un.py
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
########## MODULES UNION:

from resources.lib.constants import TAG_PAR_COLORTAG, TAG_PAR_LIB_FOLDER

### Set addon link...
from resources.lib.kodi.addon import CAddon

addon = CAddon()

import resources.lib.kodi.comps as CMP
import resources.lib.repositories.lib as lib

## Set others ...
LIB = lib.LibPaths(addon, TAG_PAR_LIB_FOLDER)


### Remove tags in text ...
def tl(text_tag):
    if not addon.COLORIZE:
        return CMP.comps_remtag(addon.tlraw(text_tag))
    return addon.tlraw(text_tag).replace(TAG_PAR_COLORTAG, addon.COLOR)


def tla(text_tag): return CMP.comps_remtag(addon.tlraw(text_tag))


def tlraw(text_tag): return addon.tlraw(text_tag)


def decolor(text):
    return CMP.comps_remtag(text) if not addon.COLORIZE else text.replace(TAG_PAR_COLORTAG, addon.COLOR)



