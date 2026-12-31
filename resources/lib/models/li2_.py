# resources/lib/models/li2_.py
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
########## LI2 (JSP):

### Import modules ...
from typing import Any
from resources.lib.constants import Empty, TAG_PAR_VIDEOSEXT
from resources.lib.utils.tools import inte, set_lower
from resources.lib.repositories.dos import _jsp_path, probe_relative
import json
import xbmc

### The spellings `li` exposed: the addon and its tests import them through
### that name, which is this module, so they stay here.
PAR_VIDEOSEXT = list(TAG_PAR_VIDEOSEXT)
_Empty = Empty


class _struct:
    def __del__(self):
        self.__dict__.clear()


DETVIDEXT = False


### Items ...
def current_item_pos(): return inte(xbmc.getInfoLabel('Container.CurrentItem'))


def items_count(): return inte(xbmc.getInfoLabel('Container.NumItems'))


### Container info ...
def get_cpath(): return xbmc.getInfoLabel('Container.FolderPath')


def get_cname(): return xbmc.getInfoLabel('Container.FolderName')


def get_cplug(): return xbmc.getInfoLabel('Container.PluginName')


### Listitem info ...
# idx defaults are evaluated at CALL time, not import time (the
# frozen current_item_pos() default captured the position at module import;
# after a container switch the infolabels described the wrong listitem)
def get_li(infolabel, idx=None):
    # same TOCTOU fix as li.get_li: literal 0 offset for the
    # current item instead of a second current_item_pos() call
    if idx is None: return xbmc.getInfoLabel(f'ListitemNoWrap(0).{infolabel}')
    return xbmc.getInfoLabel(f'ListitemNoWrap({idx - current_item_pos()}).{infolabel}')






def get_link(idx=None): return get_li('FileNameAndPath', idx)


def get_path(idx=None): return get_li('Path', idx)


def get_fname(idx=None): return get_li('FileName', idx)


def get_folpath(idx=None): return get_li('FolderPath', idx)


def get_title(idx=None): return get_li('Label', idx)


def get_title_f(idx=None): return get_title(idx)


def is_folder (idx=None) -> bool:
    if idx is None: idx = current_item_pos()
    if DETVIDEXT and is_vid_ext(get_title(idx)) : return False
    return get_li('Property(IsPlayable)',idx) in ('false', Empty) and not get_fname(idx)
    
def is_vid_ext(name: str) -> bool:
    for itm in TAG_PAR_VIDEOSEXT:
        if set_lower(name).endswith(itm) : return True
    return False 
    

### JSP functions ...
_listdircmd = (
    '{"jsonrpc": "2.0", "method": "Files.GetDirectory",'
    ' "params": {"properties": ["file", "title"],'
    ' "directory":"%s", "media":"files"}, "id": "1"}'
)

def get_jsp(dir_path: str, src_name: str) -> _struct:
    if probe_relative(dir_path, 'get_jsp'):
        # The listing goes through Kodi's directory loader, which resolves a
        # name without a base against the running add-on: the call answers
        # nothing and the warning "unsupported protocol" names nobody, because
        # this path does not pass through DOS.  The probe names the caller, and
        # the empty result below is the result the failed loader already gives.
        _jsp = _struct()
        _jsp.link, _jsp.name = dir_path, src_name
        _jsp.itm_list, _jsp.count = [], 0
        return _jsp
    try:
        # escape the path for the JSON string literal: a path with '"' or '\'
        # makes the command invalid, and the source scans as empty
        _itm_list = json.loads(xbmc.executeJSONRPC(_listdircmd % _jsp_path(dir_path)))['result']['files']
    except (ValueError, KeyError, TypeError):
        _itm_list = []
    if not isinstance(_itm_list, list): _itm_list = []  # files:null guard
    _jsp     = _struct()
    
    _jsp.link    = dir_path
    _jsp.name    = src_name
    _jsp.itm_list = _itm_list
    _jsp.count   = len(_itm_list)
        
    return _jsp 

def jsp_get_label(jsp, idx=0): return jsp.itm_list[idx].get('label', Empty)
def jsp_get_link(jsp, idx=0): return jsp.itm_list[idx].get('file', Empty)

def jsp_is_folder(jsp, idx) -> bool:
    return jsp.itm_list[idx].get('filetype') in ('folder', 'directory')

### Listitems Object ...
class VidItems:

    def __init__(self, dir_path=Empty, src_name=Empty) -> None:
        if not dir_path : self.norm_init()
        else           : self.jsp_init (dir_path, src_name)
    
    
    def jsp_init(self, dir_path: str, src_name: str) -> None:
    
        jsp: Any = get_jsp(dir_path, src_name)
    
        ## Current jsp data ...
        self.vid_folder_name_def = Empty
        self.vid_curr          = Empty  # norm_init reads it live; jsp has none
        self.vid_c_path         = jsp.link
        self.vid_c_name         = jsp.name
        # The listing itself is kept: a caller that has to look at the same
        # link again (the series-link probe, the update check) would otherwise
        # pay a second provider invoke - seconds on a Pi 3.
        self.vid_jsp            = jsp
        self.vid_is_empty       = True
        self.vid_fol_count      = jsp.count
        ## Local items list...
        self.vid_list_items     = []
        self.vid_list_items_raw  = []
            
        ## Create items list ...
        for idx in range(0, self.vid_fol_count):
            label = jsp_get_label(jsp, idx)
            link  = jsp_get_link(jsp, idx)
            self.vid_list_items_raw.append([label, link])
            if jsp_is_folder(jsp, idx) : continue
            self.vid_list_items.append([label, link])
            
        if self.vid_list_items : 
            self.vid_is_empty = False
            ## Set as default first nofolder item ...
            self.vid_folder_name_def = self.vid_list_items[0][0] 
    
    
    def norm_init(self) -> None:
        
        ## Current listitem data ...
        self.vid_folder_name_def = Empty
        self.vid_curr          = get_title_f()
        self.vid_path          = get_path()
        self.vid_is_folder      = is_folder()
        self.vid_f_path         = get_folpath()
        self.vid_link          = get_link()
        self.vid_c_path         = get_cpath()
        self.vid_c_name         = get_cname()
        self.vid_c_plug         = get_cplug()
        self.vid_is_empty       = True
        self.vid_fol_count      = items_count()
        # this listing came from the screen, not from the provider: there is
        # nothing to hand to a caller that wants the provider's answer
        self.vid_jsp            = None
        ## Local items list...
        self.vid_list_items     = []
        self.vid_list_items_raw  = []
        
        ## If current item is not a folder, set it as default ...
        if not self.vid_is_folder : self.vid_folder_name_def = self.vid_curr
            
        ## Create items list ...
        curpos = current_item_pos()

        def _li(infolabel, idx):
            return xbmc.getInfoLabel(f'ListitemNoWrap({idx - curpos}).{infolabel}')
        for idx in range(1, self.vid_fol_count+1):
            label = _li('Label', idx)
            link  = _li('FileNameAndPath', idx)
            self.vid_list_items_raw.append([label, link])
            if DETVIDEXT and is_vid_ext(label) : continue
            if _li('Property(IsPlayable)', idx) in ('false', Empty) and not _li('FileName', idx) : continue
            self.vid_list_items.append([label, link])
            
        if self.vid_list_items : 
            self.vid_is_empty = False
            ## Set as default first nofolder item, if current item is a folder ...
            if self.vid_folder_name_def == Empty : self.vid_folder_name_def  = self.vid_list_items[0][0] 
        
    def setmanually(self, manlist) -> None:
        manlist = set(manlist)
        self.vid_list_items  = [itm for idx, itm in enumerate(self.vid_list_items_raw) if idx in manlist]
    
    def reverse(self) -> None:
        self.vid_list_items.reverse()
        self.vid_list_items_raw.reverse()
    
    def get_only_nexts(self) -> list:
        nexts = False
        ret_list = []
        for itm in self.vid_list_items:
            if itm[0] == self.vid_curr : nexts = True; continue
            if not nexts : continue
            ret_list.append(itm[1])
        
        return ret_list 

    def convert_to_folder_mode(self):
        for itm in self.vid_list_items:
            itm[1] = self.vid_c_path
            
        for itm in self.vid_list_items_raw:
            itm[1] = self.vid_c_path
             
