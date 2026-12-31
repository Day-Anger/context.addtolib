# resources/lib/kodi/menues.py
from __future__ import annotations
#
#     Copyright (C) 2016 Taifxx
#     Copyright (C) 2026 Day-Anger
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
########## MENUES:

### Import local modules ...
from resources.lib.constants import Empty, TAG_MNU_BACKMAIN, TAG_MNU_QL, TAG_MNU_QR, TAG_PAR_LNPAGE
from resources.lib.utils.deecode import de
from resources.lib.kodi.un import tl
import resources.lib.kodi.gui as GUI
from typing import Any
  

### Menues ... 
class TagMenue:

    def __init__(self, *args, **kwargs) -> None:
                
        self._cancel_tag = kwargs['cancel_tag']
        self._back_tag   = kwargs['back_tag']
        self._next_tag   = kwargs['next_tag']
        self._title     = kwargs.get('title', Empty)
        self._addict    = kwargs.get('addict', Empty)
        
        vis_cond         = kwargs['vis_cond']
        page_c_limit      = kwargs['page_limit'] 
        
        itm_list = args

        ref_page: list          = []
        rp_un_form_mnu_items: list = []
        un_form_mnu_items: list   = []
        for itm in itm_list:
            if not self._xin(itm['hideCond'], vis_cond):
                try:
                    # the refPage READ routes the item (KeyError ->
                    # normal flow); the list itself is legacy spare
                    ref_page.append(itm['refPage'])
                    rp_un_form_mnu_items.append(itm)
                except (KeyError, TypeError):
                    un_form_mnu_items.append(itm)
        
        un_sort_mnu_items   = [[itm['pos'], itm['tag']] for itm in un_form_mnu_items]
        un_sort_mnu_items.sort()
        mnu_items         = [itm[1] for itm in un_sort_mnu_items]
        
        # NOTE: the item-dict key is 'refPage' (camelCase) - it is part of
        # the TagMenue contract with context_ex, not a local to rename
        rp_un_sort_mnu_items = [[itm['pos'], itm['refPage'], itm['tag']] for itm in rp_un_form_mnu_items]
        rp_un_sort_mnu_items.sort()
        rp_mnu_items       = [[itm[1], itm[2]] for itm in rp_un_sort_mnu_items]

        page_c_limit -= 1

        # fit-first: everything (normal + ref) on one page when it fits -
        # refPage only places items once pagination is actually needed, so
        # a fitting menu never grows a next button or splits its ref pair
        if (mnu_items or rp_mnu_items) and \
                len(mnu_items) + len(rp_mnu_items) <= page_c_limit:
            self._mnu_pages = [mnu_items + [itm[1] for itm in rp_mnu_items]
                               + [self._cancel_tag]]
            return

        pages = self._paginate_normal(mnu_items, page_c_limit)
        # atomic ref placement: a same-page group lands wholly on its
        # target page (appended after that page's items); padding gaps
        # cannot occur with real data (refPages 0/1, non-empty flow)
        groups: dict = {}
        for ref_page_num, tag in rp_mnu_items:
            groups.setdefault(ref_page_num, []).append(tag)
        for target in sorted(groups):
            while len(pages) <= target:
                pages.append([])
            pages[target].extend(groups[target])
        pages = [page for page in pages if page]
        for idx, page in enumerate(pages):
            if idx < len(pages) - 1 and self._next_tag not in page:
                page.append(self._next_tag)

        self._mnu_pages = pages
        if self._mnu_pages : self._mnu_pages[0].append(self._cancel_tag)
        for idx in range(len(self._mnu_pages))[1:] : self._mnu_pages[idx].append(self._back_tag)

    def _paginate_normal(self, mnu_items: list, page_c_limit: int) -> list:
        # plain greedy fill without ref items (their placement is a
        # separate pass above): full pages take limit-1 plus a next button,
        # the last page takes the rest. page_c_limit comes pre-decremented.
        pages: list = []
        idx = 0
        remaining = len(mnu_items)
        guard = 0
        while remaining > 0:
            guard += 1
            assert guard < 10000
            # same clamp as before: degenerate limits must still consume
            page_limit = max(2, page_c_limit)
            if remaining >= page_limit:
                add_count = page_limit - 1
                nxt = [self._next_tag]
            else:
                add_count = remaining
                nxt = []
            pages.append(mnu_items[idx:idx + add_count] + nxt)
            idx += add_count
            remaining -= add_count
        return pages
    
    
    def _xin(self, seq_q, seq_v) -> bool:
        for itm in seq_q:
            if isinstance(itm, tuple):
                if seq_v.issuperset(itm) : return True
            else:
                if itm in seq_v          : return True
        return False
    
    
    def _show_page(self, page_num) -> Any:
        if self._mnu_pages :
            # clamp: page_num persists across doAction loop iterations while
            # the menu is rebuilt with fewer pages
            page_num = max(0, min(page_num, len(self._mnu_pages) - 1))
            mnu_vals  = self._mnu_pages[page_num]
            mnu_names = [tl(itm) for itm in self._mnu_pages[page_num]]
            _plen = len(self._mnu_pages)   
            _msg  = self._addict + (TAG_PAR_LNPAGE % (str(page_num+1), str(_plen)) if _plen > 1 else Empty) 
            if self._title : return mnu_vals[GUI.dlg_sel(mnu_names, self._title, lnmsg=_msg)]
            else           : return mnu_vals[GUI.dlg_sel(mnu_names, lnmsg=_msg)]
        else: return self._cancel_tag
    
    def show(self, page_num = 0) -> tuple:
        result = Empty
        while result in [Empty, self._back_tag, self._next_tag]:
            result = self._show_page(page_num)
            if   result == self._back_tag : page_num -= 1
            elif result == self._next_tag : page_num += 1
                
        return page_num, result


class SimpleMenue:

    def __init__(
        self, mnu_names, mnu_vals, cancel_name, cancel_val,
        mnu_multi_sel=False, mnu_sel_mark=Empty, mnu_title=Empty,
        mnu_sel_def=None, reset_itm=Empty,
    ) -> None:
        self._cancel_val   = cancel_val
        self._cancel_name  = cancel_name
        # copy the caller's lists: show() appends the cancel entry and must
        # not leak it into the caller's data
        self._mnu_names    = list(mnu_names)
        self._mnu_vals     = list(mnu_vals)
        self._title       = mnu_title
        self._mnu_multi_sel = mnu_multi_sel
        self._mnu_sel_mark  = mnu_sel_mark
        self._mnu_sel_def   = mnu_sel_def
        self._reset_itm    = reset_itm 
    
    
    def show(self) -> Any:
        # idempotent: a second show() must not duplicate the cancel entry -
        # work on locals, never mutate the instance lists
        mnu_vals  = self._mnu_vals + [self._cancel_val]
        mnu_names = self._mnu_names + [self._cancel_name]

        args    : list = [mnu_names]
        sel_mark = [self._mnu_sel_mark]
        
        if self._title : title = [self._title]
        else           : title = []
        
        if self._mnu_sel_def : sel_def = {'sel_def':self._mnu_sel_def}
        else               : sel_def = dict()
        
        sel_def.update({'reset_itm':self._reset_itm})
        
        ## Show Menue and parse result ...
        if self._mnu_multi_sel:
            args += sel_mark + title 
            res_list = GUI.dlg_selmul(*args, **sel_def)
            result: list = []
            for idx in res_list : result.append(mnu_vals[idx])       
        else:
            args += title
            result = mnu_vals[GUI.dlg_sel(*args)]
        return  result


def sub_menue(
    subm_names: list, subm_vals=Empty, default=Empty, title=Empty,
    defidx=0, cancel_val=TAG_MNU_BACKMAIN, cancel_name=Empty,
    multi_sel=False, multi_sel_def_list=None, sel_markm=Empty,
    reset_itm=Empty,
) -> Any:
    subm_c_names: list
    if not subm_vals: 
        subm_c_vals  = list(subm_names)
        subm_c_names = [tl(itm) for itm in subm_names]
    else: 
        subm_c_vals  = list(subm_vals)
        subm_c_names = list(subm_names)  # copy: pop/insert below must not touch the caller's list
    
    # multi_def must be computed BEFORE the default-item reorder below:
    # multi_sel_def_list indices refer to the ORIGINAL positions
    if multi_sel_def_list : multi_def = [subm_c_names[idx] for idx in multi_sel_def_list]
    else               : multi_def = []

    if default in subm_c_vals :
        idx    = subm_c_vals.index(default)
        subm_c_vals.pop(idx)
        src_nm  = subm_c_names.pop(idx)
        src_q_nm = de(tl(TAG_MNU_QR)) +de(src_nm)+ de(tl(TAG_MNU_QL))
        
        subm_c_vals.insert(defidx, default)
        subm_c_names.insert(defidx, src_q_nm)
        
    if cancel_name : cnl_name = tl(cancel_name) 
    else          : cnl_name = tl(TAG_MNU_BACKMAIN)
                 
    menue = SimpleMenue(cancel_name  = cnl_name,
                        cancel_val   = cancel_val,
                        mnu_vals     = subm_c_vals, 
                        mnu_names    = subm_c_names,
                        mnu_title    = title,
                        mnu_multi_sel = multi_sel,
                        mnu_sel_mark  = sel_markm,
                        mnu_sel_def   = multi_def,
                        reset_itm    = reset_itm)
                        
    result = menue.show(); del menue
    return result