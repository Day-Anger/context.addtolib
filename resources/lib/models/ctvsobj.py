# resources/lib/models/ctvsobj.py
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
########## CTVS:

### Import modules ...
import re
from typing import Any
from resources.lib.constants import (
    CR, Empty, FRead, FWrite, NewLine, STRM, TAG_PAR_TVSPACK_CURRENT_VERSION,
    TAG_PAR_TVSPACK_ESEP, TAG_PAR_TVSPACK_FSEP,
    TAG_PAR_TVSPACK_LSEP, TAG_PAR_TVSPACK_PSEP, TAG_PAR_TVSPACK_SSEP,
    TAG_PAR_TVSPACK_VERSEP, TAG_PAR_TVSPACK_VERSION, TAG_PAR_TVSRAWFILE,
    TAG_PAR_SCRIPT_ID,
)
from resources.lib.utils.tools import get_uniqname, inte, set_lower, sbool
from resources.lib import persistence
from resources.lib.exceptions import AddonError
from resources.lib.kodi.progress import CProgress
import resources.lib.repositories.dos as DOS
import xbmc

BGPROCESS = True


# Pack records are bare _sep.join() with no escaping: a source name
# containing a pack marker would split into phantom records on unpack.
# The comps FILE/FOLDER branches strip special chars, but the SRC branch
# does not (display names keep spaces) - strip the markers at the model
# boundary instead.
_PACK_MARKERS = (
    TAG_PAR_TVSPACK_LSEP, TAG_PAR_TVSPACK_SSEP, TAG_PAR_TVSPACK_FSEP,
    TAG_PAR_TVSPACK_ESEP, TAG_PAR_TVSPACK_PSEP, TAG_PAR_TVSPACK_VERSEP,
)


def _strip_pack_markers(name: str) -> str:
    for marker in _PACK_MARKERS:
        name = name.replace(marker, Empty)
    return name


### Provider error placeholders ...
# A provider that cannot reach its site answers with an error line instead
# of the listing.  The addon takes the listing as it is, so the placeholder
# has to be recognised by its text - the plugin that raised it is not known
# here.  The words are matched case-insensitively; the source name is
# lower-cased on its way into the pack.
_PROVIDER_ERROR_WORDS = ('ошибка', 'error', 'контент отсутствует')
_RX_NAME_GROUP = re.compile(r'\(([^()]*)\)')


def is_provider_error_title(title: str) -> bool:
    """Whether a provider listing item is an error placeholder."""
    if not isinstance(title, str) or not title:
        return False
    low = title.lower()
    return any(word in low for word in _PROVIDER_ERROR_WORDS)


def strip_provider_error_marks(name: str) -> str:
    """Remove the provider's error placeholders from a source name.

    The source name is built from the provider's current folder name, and
    that name carries the placeholder lines the provider showed while it
    was failing.  Such a name means nothing to the user and differs from
    box to box - the same show would be two different sources, and the
    packs would never settle.
    """
    if not name:
        return name

    def _repl(match):
        return Empty if is_provider_error_title(match.group(1)) else match.group(0)

    cleaned = _RX_NAME_GROUP.sub(_repl, name)
    cleaned = re.sub(r'\s{2,}', ' ', cleaned).strip()
    return cleaned if cleaned else name


def _clean_source_name(name: str) -> str:
    """The name a source is stored under."""
    return strip_provider_error_marks(_strip_pack_markers(name))


_EPISODE_FORBIDDEN = frozenset('/\\<>:"|?*')
_EPISODE_RESERVED = frozenset(
    ('CON', 'PRN', 'AUX', 'NUL', 'COM¹', 'COM²', 'COM³',
     'LPT¹', 'LPT²', 'LPT³')
    + tuple('COM%d' % idx for idx in range(1, 10))
    + tuple('LPT%d' % idx for idx in range(1, 10))
)


def _link_params(link: str) -> dict:
    """Query parameters of a plugin URL, lower-cased names."""
    if '?' not in link:
        return {}
    out = {}
    for part in link.split('?', 1)[1].split('&'):
        if not part:
            continue
        name, _, value = part.partition('=')
        out[name.lower()] = value
    return out


def _link_path(link: str) -> str:
    """The path part of a plugin URL (everything before the query)."""
    return link.split('?', 1)[0]


def _link_without_query(link: str) -> str:
    """The URL without its query string."""
    return _link_path(link)


def _link_without_last_segment(link: str) -> str:
    """The URL without the last segment of its path.

    '/serials/168934-x/episodes/' -> '/serials/168934-x/'
    """
    return _link_without_segments(link, 1)


def _link_without_segments(link: str, count: int) -> str:
    """The URL without the last *count* segments of its path."""
    path = _link_path(link)
    if '/' not in path.rstrip('/'):
        return Empty
    head = path.rstrip('/')
    for _ in range(count):
        if '/' not in head:
            return Empty
        head = head.rsplit('/', 1)[0]
    return head + '/' if head else '/'


def _belongs_to(item_link: str, link: str) -> bool:
    """Whether an item of a listing belongs to the series of *link*.

    The item belongs to it when it lives on the same path (or below
    it), names the same parameters plus the season it belongs to, and
    keeps the value of every parameter they have in common - the series
    itself is named by the common part.
    """
    item_path = _link_path(item_link)
    path = _link_path(link)
    if item_path != path and not item_path.startswith(path):
        return False
    item_params = _link_params(item_link)
    params = _link_params(link)
    if not set(params) <= set(item_params):
        return False
    return all(item_params[name] == value for name, value in params.items())


def is_season_listing(link: str, jsp=None) -> bool:
    """Whether the listing of *link* holds the SEASONS of a series.

    The provider is not known here, so the seasons are recognised by
    their shape and not by their links:

    - the items of a season list are FOLDERS (a season is entered, an
      episode is played - the provider tells the two apart by the type
      of the item), while the items of an episode list are files;
    - at least one of them belongs to the same series as the container.

    `jsp` is the listing of the same link when the caller already read it
    (`VidItems(dir_path)` keeps it): asking the provider again costs a second
    invoke, seconds on a Pi 3.
    """
    try:
        from resources.lib.models.li2_ import jsp_get_link, jsp_is_folder
        if jsp is None or getattr(jsp, 'link', Empty) != link:
            from resources.lib.models.li2_ import get_jsp
            jsp = get_jsp(link, Empty)
    except Exception:
        return False
    for index in range(jsp.count):
        item_link = jsp_get_link(jsp, index)
        if not item_link:
            continue
        if not jsp_is_folder(jsp, index):
            # a file in the listing - that is an episode list
            return False
        if _belongs_to(item_link, link):
            return True
    return False


def _link_without_param(link: str, name: str) -> str:
    """The URL without one of its query parameters."""
    if '?' not in link:
        return Empty
    head, _, query = link.partition('?')
    kept = [part for part in query.split('&')
            if part and part.partition('=')[0].lower() != name.lower()]
    return head + '?' + '&'.join(kept) if kept else head


def _link_candidates(link: str) -> list:
    """The links that can be the series behind a season link.

    The series link is the one whose listing holds the seasons.  It
    differs from the season link by the season parameter or by the last
    segment of the path - which one is provider specific, so every
    possibility is tried and the shape of the listing decides.
    """
    out = []

    def _add(candidate):
        if candidate and candidate not in out:
            out.append(candidate)

    _add(link)
    for name in _link_params(link):
        _add(_link_without_param(link, name))
    _add(_link_without_last_segment(link))
    _add(_link_without_segments(link, 2))
    return out


def find_series_link(link: str, known=None) -> str:
    """The link of the series behind a season link.

    The candidates are checked by the shape of their listing, so no
    knowledge about the provider is needed.  An empty result means the
    provider lays its tree out in a way this guess does not cover - the
    caller then keeps the season link and nothing breaks.

    `known` is the listing of *link* itself when the caller already read it:
    the first candidate is the link, so it is not asked again (a second
    invoke costs seconds on a Pi 3).
    """
    if not link:
        return Empty
    for candidate in _link_candidates(link):
        if is_season_listing(candidate, known):
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][ctvsobj] series link of [{link}] '
                f'is [{candidate}]', xbmc.LOGINFO,
            )
            return candidate
    xbmc.log(
        f'[{TAG_PAR_SCRIPT_ID}][ctvsobj] no series link found for [{link}] '
        f'(tried {_link_candidates(link)})', xbmc.LOGWARNING,
    )
    return Empty


def _decoded_value(value: str) -> str:
    """A query value, percent-decoded and case-folded."""
    try:
        from urllib.parse import unquote
        return unquote(value).lower()
    except Exception:
        return value.lower()


def _looks_like_a_path(value: str) -> bool:
    """Whether a query value names a path or a file.

    A provider may carry the series in the full path ("/series/x/") or
    in the bare file name ("series-x.html").  Short values are not names
    - a season number must not be mistaken for one.
    """
    return len(value) >= 12 and ('/' in value or '-' in value)


def _same_series_path(ep_params: dict, src_params: dict) -> bool:
    """Whether both links name the same series.

    A provider may carry the name of the series in different parameters
    of the two links - hdrezka names it "uri" in the series link and
    "url" in the episode link, dandy names it "url" and "season" - so
    the name itself is compared, not the name of the parameter holding
    it.  The episode has to name more than the series: a parameter the
    series link does not have (the season, the episode number) is what
    tells an episode from a placeholder that only repeats the series.
    """
    src_paths = [_decoded_value(value) for value in src_params.values()
                 if _looks_like_a_path(_decoded_value(value))]
    ep_paths = [_decoded_value(value) for value in ep_params.values()
                if _looks_like_a_path(_decoded_value(value))]
    if not src_paths or not ep_paths:
        return False
    if not set(src_params) - set(ep_params):
        # a placeholder repeats every parameter of the series and adds
        # nothing that tells an episode of it apart
        return False
    if not set(ep_params) - set(src_params):
        # the episode names no parameter of its own - a placeholder that
        # repeats the series looks exactly like this.  The name of the
        # parameter does not matter (tam names its own "ind" and "engine",
        # not "episode") - what matters is that it adds something.
        return False
    for src_path in src_paths:
        for ep_path in ep_paths:
            if src_path == ep_path or src_path in ep_path or ep_path in src_path:
                return True
    return False


def is_episode_link_of_source(ep_link: str, src_link: str) -> bool:
    """Whether an episode link belongs to the source it came from.

    A provider that cannot resolve an episode answers with the show
    listing instead of the episode.  Materialising that puts a listing
    - not an episode - into the library, and the record survives every
    merge and travels to the other box inside the pack.

    Two ways to tell an episode from such a placeholder:

    - the two links name the series the same way - the same parameter
      with the same value (the id of the series, the season, the
      quality).  The path of the series is not such a parameter: a
      placeholder repeats it;
    - the episode names the series on its own - the same path in a
      parameter of another name (hdrezka holds it in "uri" and in
      "url", dandy in "url" and in "season") - and names an episode
      number of its own.
    """
    if not ep_link:
        return False
    if not src_link:
        return True
    src_params = _link_params(src_link)
    if not src_params:
        return True
    ep_params = _link_params(ep_link)

    for name, value in src_params.items():
        if name.lower() in ('url', 'uri'):
            # the path of the series - a placeholder repeats it
            continue
        if ep_params.get(name) == value:
            return True

    if not set(ep_params) - set(src_params):
        # the episode names no parameter of its own - a placeholder that
        # repeats the series looks exactly like this.  The name of the
        # parameter does not matter (tam names its own "ind" and "engine",
        # not "episode") - what matters is that it adds something.
        return False
    return _same_series_path(ep_params, src_params)



def is_valid_episode_name(name: str) -> bool:
    """Return whether *name* is one safe cross-platform path component."""
    if not isinstance(name, str) or not name or name in ('.', '..'):
        return False
    if name[-1] in ('.', ' '):
        return False
    if any(ord(char) < 32 for char in name):
        return False
    if any(char in _EPISODE_FORBIDDEN for char in name):
        return False
    return name.split('.', 1)[0].upper() not in _EPISODE_RESERVED


def _episode_name_key(name: str) -> str:
    return set_lower(name)

##### TVS Object ...
class TVS:
       
    def __init__(self, def_file_name: str, def_file_path=Empty, Import=False) -> None:
        ## Pack file separators ...
        self._sep_lst = TAG_PAR_TVSPACK_LSEP
        self._sep_src = TAG_PAR_TVSPACK_SSEP + NewLine
        self._sep_frc = TAG_PAR_TVSPACK_FSEP + NewLine
        self._sep_eps = TAG_PAR_TVSPACK_ESEP + NewLine
        self._sep_prt = TAG_PAR_TVSPACK_PSEP + NewLine
        
        self._sep_ver = TAG_PAR_TVSPACK_VERSEP + NewLine
        self._PACK_VERS = TAG_PAR_TVSPACK_VERSION
        self._PACK_CURRENT = TAG_PAR_TVSPACK_CURRENT_VERSION
        
        ## Define TVS ...
        self._define(def_file_name, def_file_path, Import)
    
    def _define(self, def_file_name: str, def_file_path, Import) -> None:
        ## Set default param ...
        self.clear()
        self._file_name  = def_file_name
        self.lib_path    = def_file_path
        self.lib_name    = DOS.getdir(def_file_path) if def_file_path and Import else Empty 
        self.lib_defname = DOS.getdir(def_file_path) if def_file_path else Empty
        
        ## Import data on initialize ...
        if Import : self.dimport()
        
    ### Clear TV Show ...
    def clear(self) -> None:
        self.lib_path    = Empty
        self.packed_data: Any = Empty
        self._file_name  = Empty
        self._episodes: list = []
        self._sources: list = []
        self._folsources: list = []
        self._rawlist: list = []
        self._raw_readable = True
        self._raw_present = False
        self.seq         = 0
        self._sn_add     = 1
        self._inc_lock   = False
        self._pack_corrupt = False

    def _state_snapshot(self) -> tuple:
        return (
            [dict(itm) for itm in self._sources],
            [dict(itm) for itm in self._folsources],
            [dict(itm) for itm in self._episodes],
            [list(itm) for itm in self._rawlist],
            self.seq, self._sn_add, self._inc_lock, self.packed_data,
            self._raw_readable, self._raw_present,

        )

    def _restore_state(self, state: tuple) -> None:
        self._sources = [dict(itm) for itm in state[0]]
        self._folsources = [dict(itm) for itm in state[1]]
        self._episodes = [dict(itm) for itm in state[2]]
        self._rawlist = [list(itm) for itm in state[3]]
        self.seq, self._sn_add, self._inc_lock, self.packed_data = state[4:8]
        self._raw_readable = state[8]
        self._raw_present = state[9]
    
    ### Inside append ... 
    def _append(self, template, mark, var, appdict) -> bool:
        if not any(itm[mark] == template for itm in var):
            var.append(appdict)
            return True
        return False

    ### Append ...            
    def append_episode(
        self, original_name: str, new_name: str, link: str,
        src_id: int, season=Empty,
    ) -> None:
        ep_data = {
            'original_name': original_name, 'new_name': new_name,
            'link': link, 'src_id': src_id, 'season': season,
        }
        # The same link is the same episode even when the provider spells
        # its label differently: a rebuilt pack must not duplicate when
        # the titles it stored no longer match the provider's.
        if link and any(itm['link'] == link for itm in self._episodes):
            return
        if self._append(original_name, 'original_name', self._episodes, ep_data):
            for src in self._sources:
                if src['src_id'] == src_id and not self._inc_lock:
                    src['src_numb'] += self._sn_add
                    self._sn_add = 1
                    break
            if self.seq : self.seq += 1
            
    def get_series_link(self, link: str) -> str:
        """The stored series link of a source link (empty when unknown)."""
        for src in self._sources:
            if src['src_link'] == link:
                return src.get('src_slink', Empty)
        return Empty

    def set_series_link(self, link: str, slink: str) -> bool:
        """Remember the series link of a source link."""
        for src in self._sources:
            if src['src_link'] == link:
                if src.get('src_slink', Empty) == slink:
                    return False
                src['src_slink'] = slink
                return True
        return False

    def update_season(self, src_link: str, src_season, src_numb, src_name: str) -> None:
        src_name = _clean_source_name(src_name)
        for src in self._sources :
            if src_link == src['src_link']:
                if inte(src_season) >= inte(src['src_season']):
                    src['src_season'] = src_season
                    src['src_numb']   = src_numb
                    # The name of a source is a label, not data: it comes
                    # from the folder name the provider shows, and that
                    # changes on its own.  Overwriting it here would make
                    # the pack of the show differ between the two boxes
                    # and every sync would end in a conflict over a label.
                    if not src.get('src_name'):
                        src['src_name'] = src_name
                else:
                    self._inc_lock = True
              
    def append_fsource(
        self, fsrc_name: str, fsrc_link: str,
        fsrc_inum: int, fsrc_upd=True,
    ) -> None:
        fsrc_name = _clean_source_name(fsrc_name)
        self._append(fsrc_link, 'fsrc_link', self._folsources, {
            'fsrc_name': get_uniqname(
                fsrc_name,
                [itm['fsrc_name'] for itm in self._folsources],
            ),
            'fsrc_link': fsrc_link,
            'fsrc_inum': fsrc_inum,
            'fsrc_upd': fsrc_upd,
        })

    def append_source(
        self, src_name: str, src_link: str,
        src_season=Empty, src_upd=True,
        src_folmode=False, src_numb=0,
        src_slink=Empty,
    ) -> int:
        src_name = _clean_source_name(src_name)
        src_id = self.get_src_id(src_link)
        src_data = {
            'src_name': get_uniqname(
                src_name,
                [itm['src_name'] for itm in self._sources],
            ),
            'src_link': src_link, 'src_id': src_id,
            'src_upd': src_upd, 'src_season': src_season,
            'src_numb': src_numb, 'src_folmode': src_folmode,
            # the link of the series behind the season - the one whose
            # listing holds the seasons.  "Open source" uses it, and the
            # ".." of the listing then stays inside the provider
            'src_slink': src_slink,
        }
        if not self._append(src_link, 'src_link', self._sources, src_data):
            self.update_season(src_link, src_season, src_numb, src_name)
        return src_id 
    
    def inc_seq(self) -> None:
        self.seq += 1
    
    def inc_sn(self) -> None:
        self._sn_add += 1
    
    ### Exclude ...
    def _exclude(self, value, mark, var, skipvalue=Empty, skipmark=Empty) -> list:  
        return [itm for itm in var if value != itm[mark] or (skipvalue and itm[skipmark] != skipvalue)]
    
    def exclude_source(self, src_id: int) -> None:
        self._sources = self._exclude(src_id, 'src_id', self._sources)
    
    def exclude_episodes(self, src_id: int, season=Empty) -> None:
        self._episodes = self._exclude(src_id, 'src_id', self._episodes, season, 'season')
    
    def exclude_source_data(self, src_link: str, season=Empty) -> int:
        src_id = self.get_src_id(src_link)
        self.exclude_episodes(src_id, season=season)
        return src_id
    
    def exclude_folsource(self, frc_link: str) -> None:
        self._folsources = self._exclude(frc_link, 'fsrc_link', self._folsources)
    
    def remove_episode(self, src_id: int, eps_name: str) -> None:
        for eps in self._episodes[:]:
            if eps['src_id'] == src_id and eps['new_name'] == eps_name:
                self._episodes.remove(eps)
    
    ### Get ...  
    def get_multiseason_list(self, src_link: str) -> list:
        src_id = self.get_src_id(src_link)
        seasons = []
        for eps in self._episodes:
            if eps['src_id'] == src_id and eps['season'] not in seasons : seasons.append(eps['season'])
        return seasons    
      
    def get_eps_names_and_links(self) -> dict:
        return {eps['new_name']: eps['link'] for eps in self._episodes}
    
    def get_eps_names_and_links_forsrc(self, src_link: str) -> tuple[list, list]:
        src_id = self.get_src_id(src_link)
        eps = [eps for eps in self._episodes if eps['src_id'] == src_id]
        return [eps['new_name'] for eps in eps], [eps['link'] for eps in eps]
        
    def get_names_and_links(self) -> tuple[list, list, list, list]:
        return [src['src_name'] for src in self._sources], [src['src_link'] for src in self._sources], \
               [frc['fsrc_name'] for frc in self._folsources], [frc['fsrc_link'] for frc in self._folsources]
        
    def get_src_id(self, src_link: str) -> int:
        for src in self._sources : 
            if src_link == src['src_link'] : return src['src_id']
        
        cidx = 1    
        seq  = [src['src_id'] for src in self._sources]
        for idx in range(len(seq)+1)[1:] : 
            if cidx not in seq : return cidx
            cidx = idx+1
        return cidx
          
    def get_src_name_by_link(self, link: str) -> str:
        for itm in self._sources:
            if itm['src_link'] == link : return itm['src_name']
        return Empty
        
    def get_eps_name_by_link(self, link: str) -> str:
        for itm in self._episodes:
            if itm['link'] == link : return itm['new_name']
        return Empty 
    
    def get_direct(self) -> tuple[list, list, list]:
        return (self._episodes, self._folsources, self._sources)
    
    def get_eps_count(self) -> int:
        return len(self._episodes)
    
    def get_upd(self) -> tuple[list, list]:
        upd_list_s = [src['src_name'] for src in self._sources if src['src_upd']]
        upd_list_f = [frc['fsrc_name'] for frc in self._folsources if frc['fsrc_upd']]
        return upd_list_f, upd_list_s
    
    def get_frc_names_and_links(self) -> tuple[list, list]:
        return ([frc['fsrc_name'] for frc in self._folsources], [frc['fsrc_link'] for frc in self._folsources])
    
    def get_scr_numb_and_season(self, link: str) -> tuple[str, int]:
        for itm in self._sources:
            if itm['src_link'] == link : return itm['src_season'], itm['src_numb']
        return Empty, 0
    
    def get_scr_numb_season_mode(self, link: str) -> tuple[str, int, bool]:
        for itm in self._sources:
            if itm['src_link'] == link : return itm['src_season'], itm['src_numb'], itm['src_folmode'] 
        return Empty, 0, False
        
    def get_raw_link_list(self) -> list:
        return [itm[0] for itm in self._rawlist]
    
    def get_raw_eps(self) -> list:
        return [itm[1] for itm in self._rawlist]

    def get_raw_eps_for_link(self, link: str) -> list:
        return [itm[1] for itm in self._rawlist if itm[0] == link]
    
    ### Add target TVS to current TVS ...
    def join_tvs(self, tvs) -> None:
        src_id = dict()
        eps_ext, frc_ext, src_ext = tvs.get_direct()
        for src in src_ext:
            scr_old_id = src['src_id']
            # keep folmode/numb: without them a folder-mode source degrades
            # to per-episode mode after a join
            scr_new_id = self.append_source(
            src['src_name'], src['src_link'], src['src_season'], src['src_upd'],
            src_folmode=src['src_folmode'], src_numb=src['src_numb'],
            src_slink=src.get('src_slink', Empty),
            )
            src_id.update({scr_old_id: scr_new_id})
        
        for frc in frc_ext:
            self.append_fsource(frc['fsrc_name'], frc['fsrc_link'], frc['fsrc_inum'], frc['fsrc_upd'])
            
        for eps in eps_ext:
            # keep the episode season (multiseason detection); orphan
            # episodes (src_id without a source, corrupt pack) are skipped
            # instead of KeyError after a partial in-memory mutation
            nid = src_id.get(eps['src_id'])
            if nid is None: continue
            self.append_episode(
                eps['original_name'], eps['new_name'], eps['link'],
                nid, season=eps['season'],
            )
    
    ### Rename ...
    def rensource(self, src_old_name: str, src_new_name: str) -> None:
        # keep the append_source uniqueness invariant - a rename
        # onto a taken name must suffix, while a no-op rename must NOT
        # (get_uniqname would see the old name itself as taken and corrupt it)
        src_new_name = _clean_source_name(src_new_name)
        for src in self._sources:
            if src['src_name'] == src_old_name and src_new_name != src_old_name:
                src['src_name'] = get_uniqname(src_new_name, [itm['src_name'] for itm in self._sources])

    def renfsource(self, frc_old_name: str, frc_new_name: str) -> None:
        frc_new_name = _clean_source_name(frc_new_name)
        for frc in self._folsources:
            if frc['fsrc_name'] == frc_old_name and frc_new_name != frc_old_name:
                frc['fsrc_name'] = get_uniqname(frc_new_name, [itm['fsrc_name'] for itm in self._folsources])
    
    def ren_eps(self, src_id: int, oldname: str, newname: str) -> None:
        for itm in self._episodes:
            if itm['src_id'] == src_id and itm['new_name'] == oldname : itm['new_name'] = newname; break   

    def can_rename_eps(self, src_id: int, newname: str, oldname: str) -> bool:
        if not is_valid_episode_name(newname) or not is_valid_episode_name(oldname):
            return False
        old_idx = -1
        for idx, eps in enumerate(self._episodes):
            if eps['src_id'] == src_id and eps['new_name'] == oldname:
                old_idx = idx
                break
        if old_idx < 0:
            return False
        new_key = _episode_name_key(newname)
        return not any(
            idx != old_idx and _episode_name_key(eps['new_name']) == new_key
            for idx, eps in enumerate(self._episodes)
        )
    
    ### Set updateble flags ...
    def set_upd(self, fcr_names: list, scr_names: list) -> None:
        for src in self._sources:
            src['src_upd'] = src['src_name'] in scr_names
            
        for frc in self._folsources:
            frc['fsrc_upd'] = frc['fsrc_name'] in fcr_names 
    
    def reset_inum(self, frc_link: str, frc_inum: int) -> None:
        for frc in self._folsources:
            if frc['fsrc_link'] == frc_link : frc['fsrc_inum'] = frc_inum; break    
    
    ### Import and export tvs.pack 
    def dimport(self) -> None:
        self.packed_data = DOS.file(self._file_name, self.lib_path, f_type=FRead)
        if self.packed_data == -1: self.packed_data = Empty
        if persistence.has_document_header(self.packed_data):
            try:
                self._unpack_by_version()
            except persistence.PersistenceFormatError as error:
                import deb
                self._pack_corrupt = True
                deb.addraise(DOS.join(self.lib_path, self._file_name) + ' (corrupt current tvs.pack)')
                self._sources   = []
                self._folsources = []
                self._episodes  = []
                self.seq        = 0
        else:
            # A pack written by a box on the old protocol is read once with the
            # delimiter parser and written back as the document this build writes.
            try:
                import resources.lib.common as common
                payload = common._parse_legacy_tvs_pack(self.packed_data)
                if payload:
                    self._unpack10016(payload)
                    common.convert_state('TVS_PACK', int(self._PACK_CURRENT), payload,
                                         self._file_name, self.lib_path)
            except (TypeError, ValueError, IndexError, KeyError,
                    persistence.PersistenceFormatError) as error:
                import deb
                self._pack_corrupt = True
                deb.addraise(DOS.join(self.lib_path, self._file_name) + ' (corrupt tvs.pack, reset)')
                self._sources   = []
                self._folsources = []
                self._episodes  = []
                self.seq        = 0
        self._drop_non_episode_records()

    def _drop_non_episode_records(self) -> None:
        """Drop pack records that are not episodes of their source.

        A provider that failed to resolve an episode answers with the show
        listing instead of the episode.  Materialising that would put a
        listing - not an episode - into the library, and the record
        survives every merge and travels to the other box with the pack.
        """
        if not self._episodes:
            return
        links = {src['src_id']: src['src_link'] for src in self._sources}
        keep = []
        dropped = []
        for eps in self._episodes:
            src_link = links.get(eps.get('src_id'), Empty)
            if (is_episode_link_of_source(eps.get('link', Empty), src_link)
                    and not is_provider_error_title(eps.get('original_name', Empty))
                    and not is_provider_error_title(eps.get('new_name', Empty))):
                keep.append(eps)
            else:
                dropped.append(eps)
        if not dropped:
            return
        # A rule that would wipe every record of a source is wrong about
        # that source, not right about all of them: a provider whose link
        # shape the rule does not know would lose its whole season at once.
        # The pack travels to the other box, so a wrong drop is not local.
        lost = {eps.get('src_id') for eps in dropped} - {eps.get('src_id') for eps in keep}
        if lost:
            rescued = [eps for eps in dropped if eps.get('src_id') in lost]
            keep.extend(rescued)
            dropped = [eps for eps in dropped if eps.get('src_id') not in lost]
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}][ctvsobj] kept {len(rescued)} records '
                f'of source(s) {sorted(lost, key=str)}: the episode rule '
                f'would have wiped them', xbmc.LOGWARNING,
            )
        self._episodes = keep
        if not dropped:
            return
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}][ctvsobj] dropped {len(dropped)} '
            f'non-episode pack records: '
            f'{[eps.get("new_name", Empty) for eps in dropped]}',
            xbmc.LOGWARNING,
        )

    def dexport(self) -> int:
        if self._pack_corrupt:
            return -1
        try:
            self._pack()
        except (TypeError, ValueError, persistence.PersistenceFormatError):
            return -1
        if DOS.file(self._file_name, self.lib_path, self.packed_data, FWrite) == -1:
            return -1
        self._inc_lock = False
        return 0
    
    ### Pack and unpack TV Show data ...    
    def _document_payload(self) -> dict:
        def text(value):
            if not isinstance(value, str):
                raise persistence.PersistenceFormatError('TVS_PACK text field is invalid')
            return value

        return {
            'seq': int(self.seq),
            'sources': [
                [
                    text(itm['src_name']), text(itm['src_link']), str(itm['src_id']),
                    str(itm['src_upd']), text(itm['src_season']),
                    str(itm['src_numb']), str(itm['src_folmode']),
                    text(itm.get('src_slink', Empty)),
                ]
                for itm in self._sources
            ],
            'folders': [
                [
                    text(itm['fsrc_name']), text(itm['fsrc_link']),
                    str(itm['fsrc_inum']), str(itm['fsrc_upd']),
                ]
                for itm in self._folsources
            ],
            'episodes': [
                [
                    text(itm['original_name']), text(itm['new_name']), text(itm['link']),
                    str(itm['src_id']), text(itm['season']),
                ]
                for itm in self._episodes
            ],
        }

    def _pack(self) -> None:
        payload = self._document_payload()
        self.packed_data = persistence.encode_document(
            'TVS_PACK', int(self._PACK_CURRENT), payload)

    
    ### Unpack by version ...
    def _unpack_by_version(self) -> None:
        current = persistence.decode_document(
            self.packed_data, 'TVS_PACK', frozenset((10016, 10017)))
        if current is not None:
            self._unpack10016(current[1])
            return
        try:
            p_vers, p_data = self.packed_data.split(self._sep_ver)
            if p_vers == '10013':
                self._unpack10013(p_data)
                return
            if p_vers == '10015':
                self._unpack10015(p_data)
                return
        except (MemoryError, RecursionError):
            raise  # fatal resource errors must not degrade into _unpack()
        except Exception:
            pass
        self._unpack()

    def _unpack10016(self, payload: Any) -> None:
        if not isinstance(payload, dict):
            raise persistence.PersistenceFormatError('TVS_PACK payload is not an object')
        required = ('seq', 'sources', 'folders', 'episodes')
        if any(key not in payload for key in required):
            raise persistence.PersistenceFormatError('TVS_PACK payload is incomplete')
        if not isinstance(payload['seq'], int) or isinstance(payload['seq'], bool):
            raise persistence.PersistenceFormatError('TVS_PACK sequence is invalid')

        def rows(name, width):
            value = payload[name]
            if not isinstance(value, list):
                raise persistence.PersistenceFormatError('TVS_PACK rows are invalid')
            widths = width if isinstance(width, tuple) else (width,)
            for row in value:
                if not isinstance(row, list) or len(row) not in widths:
                    raise persistence.PersistenceFormatError('TVS_PACK row width is invalid')
            return value

        sources = rows('sources', (7, 8))
        folders = rows('folders', 4)
        episodes = rows('episodes', 5)
        # 10017 added the link of the series to the source record; the
        # older rows simply have no such field
        def as_int(value):
            if isinstance(value, bool):
                raise ValueError('boolean is not an integer field')
            if isinstance(value, float) and not value.is_integer():
                raise ValueError('fractional integer field')
            return int(value)

        try:
            parsed_sources = [
                {'src_name': _clean_source_name(name), 'src_link': link,
                 'src_id': as_int(src_id),
                 'src_upd': sbool(upd), 'src_season': season,
                 'src_numb': as_int(numb), 'src_folmode': sbool(folmode),
                 'src_slink': slink}
                for name, link, src_id, upd, season, numb, folmode, *rest
                in sources
                for slink in (rest[0] if rest else Empty,)
            ]
            parsed_folders = [
                {'fsrc_name': _clean_source_name(name), 'fsrc_link': link,
                 'fsrc_inum': as_int(num), 'fsrc_upd': sbool(upd)}
                for name, link, num, upd in folders
            ]
            parsed_episodes = [
                {'original_name': original, 'new_name': new_name, 'link': link,
                 'src_id': as_int(src_id), 'season': season}
                for original, new_name, link, src_id, season in episodes
            ]
        except (TypeError, ValueError, OverflowError) as error:
            raise persistence.PersistenceFormatError('TVS_PACK field type is invalid') from error
        if any(not isinstance(row[name], str) for row in parsed_sources
               for name in ('src_name', 'src_link', 'src_season')):
            raise persistence.PersistenceFormatError('TVS_PACK source text is invalid')
        if any(not isinstance(row[name], str) for row in parsed_folders
               for name in ('fsrc_name', 'fsrc_link')):
            raise persistence.PersistenceFormatError('TVS_PACK folder text is invalid')
        if any(not isinstance(row[name], str) for row in parsed_episodes
               for name in ('original_name', 'new_name', 'link', 'season')):
            raise persistence.PersistenceFormatError('TVS_PACK episode text is invalid')
        self._sources = parsed_sources
        self._folsources = parsed_folders
        self._episodes = parsed_episodes
        self.seq = payload['seq']
        self.packed_data = Empty

    ### Unpacker versions ...

    def _unpack10015(self, p_data) -> None:
        if not p_data: return
        self.packed_data = p_data
        src, frc, eps, seq       = (self.packed_data.split(self._sep_prt))
        if src:
            self._sources = [
                {'src_name': _clean_source_name(i1), 'src_link': i2, 'src_id': int(i3),
                 'src_upd': sbool(i4), 'src_season': i5,
                 'src_numb': int(i6), 'src_folmode': sbool(i7),
                 'src_slink': Empty}
                for itm in src.split(self._sep_src)
                for i1, i2, i3, i4, i5, i6, i7 in [itm.split(self._sep_lst)]
            ]
        if frc:
            self._folsources = [
                {'fsrc_name': _clean_source_name(i1), 'fsrc_link': i2,
                 'fsrc_inum': int(i3), 'fsrc_upd': sbool(i4)}
                for itm in frc.split(self._sep_frc)
                for i1, i2, i3, i4 in [itm.split(self._sep_lst)]
            ]
        if eps:
            self._episodes = [
                {'original_name': i1, 'new_name': i2, 'link': i3,
                 'src_id': int(i4), 'season': i5}
                for itm in eps.split(self._sep_eps)
                for i1, i2, i3, i4, i5 in [itm.split(self._sep_lst)]
            ]
        self.seq                 = int(seq)
        self.packed_data = Empty
    
    def _unpack10013(self, p_data) -> None:
        if not p_data: return
        self.packed_data = p_data
        src, frc, eps, seq       = (self.packed_data.split(self._sep_prt))
        if src:
            self._sources = [
                {'src_name': _clean_source_name(i1), 'src_link': i2, 'src_id': int(i3),
                 'src_upd': sbool(i4), 'src_season': i5,
                 'src_numb': int(i6), 'src_folmode': sbool(i7),
                 'src_slink': Empty}
                for itm in src.split(self._sep_src)
                for i1, i2, i3, i4, i5, i6, i7 in [itm.split(self._sep_lst)]
            ]
        if frc:
            self._folsources = [
                {'fsrc_name': _clean_source_name(i1), 'fsrc_link': i2,
                 'fsrc_inum': int(i3), 'fsrc_upd': sbool(i4)}
                for itm in frc.split(self._sep_frc)
                for i1, i2, i3, i4 in [itm.split(self._sep_lst)]
            ]
        if eps:
            self._episodes = [
                {'original_name': i1, 'new_name': i2, 'link': i3,
                 'src_id': int(i4), 'season': Empty}
                for itm in eps.split(self._sep_eps)
                for i1, i2, i3, i4 in [itm.split(self._sep_lst)]
            ]
        self.seq                 = int(seq)
        self.packed_data = Empty
        
    def _unpack(self) -> None:
        if not self.packed_data: return
        src, frc, eps, seq       = (self.packed_data.split(self._sep_prt))
        if src:
            self._sources = [
                {'src_name': _clean_source_name(i1), 'src_link': i2, 'src_id': int(i3),
                 'src_upd': sbool(i4), 'src_season': i5,
                 'src_numb': int(i6), 'src_folmode': False}
                for itm in src.split(self._sep_src)
                for i1, i2, i3, i4, i5, i6 in [itm.split(self._sep_lst)]
            ]
        if frc:
            self._folsources = [
                {'fsrc_name': _clean_source_name(i1), 'fsrc_link': i2,
                 'fsrc_inum': int(i3), 'fsrc_upd': sbool(i4)}
                for itm in frc.split(self._sep_frc)
                for i1, i2, i3, i4 in [itm.split(self._sep_lst)]
            ]
        if eps:
            self._episodes = [
                {'original_name': i1, 'new_name': i2, 'link': i3,
                 'src_id': int(i4), 'season': Empty}
                for itm in eps.split(self._sep_eps)
                for i1, i2, i3, i4 in [itm.split(self._sep_lst)]
            ]
        self.seq                 = int(seq)
        self.packed_data = Empty
    
    @staticmethod
    def _source_identity_links(source_link: str):
        """Return unique playable source links, or None when unavailable.

        Kept for callers that hold no listing of their own; the update check
        reads its source once and builds the set from that answer.
        """
        try:
            from resources.lib.models.li2_ import get_jsp, jsp_get_link, jsp_is_folder
            jsp = get_jsp(source_link, Empty)
            links = {
                jsp_get_link(jsp, index)
                for index in range(jsp.count)
                if not jsp_is_folder(jsp, index) and jsp_get_link(jsp, index)
            }
        except (AttributeError, ImportError, KeyError, TypeError, ValueError):
            return None
        return links or None

    ### Get source list with new episodes ...
    def check_new_eps(self, message=Empty, globp=None, globmsg=Empty) -> tuple[list, list, list, list]:
        if globp is None : 
            progress = CProgress(len(self._sources)+len(self._folsources), bg=BGPROCESS)
            progress.show(message)
            stepv: float = 1
        else             : 
            progress = globp 
            slen = len(self._sources)+len(self._folsources)
            if not slen:
                # sourceless show: consume its 100-point budget so the
                # shared global bar still lands exactly on 100% (each
                # show owns len(tmplist)*100/len(tmplist) of the bar)
                progress.step(globmsg, 100)
            stepv = 100.0 / slen if slen else 100
        
        self.os_getraw()
        if self._raw_present and not self._raw_readable:
            if globp is None:
                del progress
            return [], [], [], []
        
        src_list_names  = []
        src_list_links  = []
        rawlinklist   = self.get_raw_link_list()
        # the sources that answered nothing - the provider may have
        # dropped the series, or it may be unreachable right now.  The
        # user is told, nothing is marked and nothing is skipped: the
        # next run asks again.
        self.empty_sources: list = []
        # the sources that answered - a source that works again has to
        # be reported anew when it falls silent the next time
        self.ok_sources: list = []
        # how many sources the check asked
        self._checked = 0
        for src in self._sources:
            progress.step(src['src_name'] if not globmsg else globmsg, stepv)
            if not src['src_upd']: continue
            # The listing is asked the same way the update asks for it -
            # over JSON-RPC.  A provider that fell over answers with
            # nothing here, while the VFS listing may still show the
            # items of an earlier run.
            try:
                from resources.lib.models.li2_ import (get_jsp, jsp_get_link,
                                                       jsp_is_folder)
                jsp = get_jsp(src['src_link'], Empty)
                self._checked += 1
                if src['src_link'] in rawlinklist:
                    # a raw source holds dirs and files alike
                    src_itm_num = jsp.count
                else:
                    # the episodes of a season - the seasons themselves
                    # are folders and are not episodes
                    src_itm_num = sum(1 for index in range(jsp.count)
                                      if not jsp_is_folder(jsp, index))
            except Exception:
                self.empty_sources.append((src['src_name'], src['src_link'],
                                          'not reachable'))
                continue  # dead source/network skips instead of crashing
            if src['src_link'] in rawlinklist:
                loc_eps_num = sum(1 for itm in self._rawlist if itm[0] == src['src_link'])
            else:
                loc_eps_num = sum(1 for eps in self._episodes if eps['src_id'] == src['src_id'])

            if not src_itm_num and loc_eps_num:
                # the provider holds no episode of this source any more
                self.empty_sources.append((src['src_name'], src['src_link'],
                                          'no items'))
            elif src_itm_num:
                self.ok_sources.append((src['src_name'], src['src_link']))

            if src_itm_num > loc_eps_num:
                if src['src_link'] in rawlinklist:
                    local_links = {
                        itm[1] for itm in self._rawlist
                        if itm[0] == src['src_link']
                    }
                else:
                    # The pack keeps one record per link whatever source
                    # brought it (append_episode dedups by link).  A
                    # second source of the same listing owns no records
                    # of its own and would look "new" at every check
                    # while the update would add nothing.
                    local_links = {eps['link'] for eps in self._episodes}
                # the links of the listing this check already read: a second
                # read of the same source was a second provider invoke
                # (seconds on a Pi 3), and the answer is the same
                source_links = set()
                for index in range(jsp.count):
                    if jsp_is_folder(jsp, index):
                        continue
                    item_link = jsp_get_link(jsp, index)
                    if item_link:
                        source_links.add(item_link)
                source_links = source_links or None
                if (source_links is not None and local_links
                        and source_links.intersection(local_links)
                        and not source_links.difference(local_links)):
                    xbmc.log(
                        f'[{TAG_PAR_SCRIPT_ID}] update check ignored duplicate source items: '
                        f'[{src["src_name"]}]',
                        xbmc.LOGDEBUG,
                    )
                    continue
                src_list_names.append(src['src_name'])
                src_list_links.append(src['src_link'])
        
        frc_list_names  = []
        frc_list_links  = []
        for frc in self._folsources:
            progress.step(frc['fsrc_name'] if not globmsg else globmsg, stepv)
            if not frc['fsrc_upd']: continue
            # compare the SAME metric as the baseline - the
            # stored fsrc_inum counts dirs+files (vidFolCount), while
            # len(listdir[1]) counted files only: a folder source with
            # season subfolders never detected new episodes
            try:
                _dirs, _files = DOS.listdir(frc['fsrc_link'])
            except Exception:
                continue  # dead source skips instead of crashing
            frc_itm_num = len(_dirs) + len(_files)
            fol_num    = frc['fsrc_inum']
            if frc_itm_num > fol_num: 
                frc_list_names.append(frc['fsrc_name'])
                frc_list_links.append(frc['fsrc_link'])
        
        if globp is None : del progress

        self._report_check()

        return src_list_names, src_list_links, frc_list_names, frc_list_links

    def _report_check(self) -> None:
        """What the check covered, in one line.

        The line is there so the user can see which sources the check asked and
        which of them did not answer.  Written for every show, it becomes a line
        per show in a check of the whole library, and most of them say nothing:
        "0 of them answered nothing" buries the sources that actually stayed
        silent.  So the line is written only when there is something to say, and
        it names the source and why it answered nothing.
        """
        if not self.empty_sources:
            return
        names = ', '.join(f'{name} [{reason}]'
                          for name, _link, reason in self.empty_sources)
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}] checked '
            f'{self._checked} source{"" if self._checked == 1 else "s"} of '
            f'[{self.lib_name}]: {names} answered nothing',
            xbmc.LOGINFO,
        )
         
    
    ### OS ...
    def _source_file_backup(self, src_id: int, season=Empty) -> Any:
        backups = []
        for eps in self._episodes:
            if season and season != eps['season']:
                continue
            if eps['src_id'] != src_id:
                continue
            if not is_valid_episode_name(eps['new_name']):
                return None
            name = eps['new_name'] + STRM
            content = DOS.file(name, self.lib_path, f_type=FRead)
            if content == -1:
                return None
            backups.append((name, content))
        return backups

    def _restore_files(self, backups: list) -> bool:
        ok = True
        for name, content in backups:
            if DOS.file(name, self.lib_path, content, FWrite, True) == -1:
                ok = False
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}] failed to restore [{name}] in [{self.lib_path}]',
                    xbmc.LOGWARNING,
                )
        return ok

    def _backup_file_set(self, names: list) -> Any:
        backups = []
        for name in names:
            if not DOS.exists(DOS.join(self.lib_path, name)):
                backups.append((name, None))
                continue
            content = DOS.file(name, self.lib_path, f_type=FRead)
            if content == -1:
                return None
            backups.append((name, content))
        return backups

    def _restore_file_set(self, backups: list) -> bool:
        ok = True
        for name, content in backups:
            path = DOS.join(self.lib_path, name)
            if content is None:
                if DOS.exists(path) and not DOS.delf(path):
                    ok = False
            elif DOS.file(name, self.lib_path, content, FWrite, True) == -1:
                ok = False
        if not ok:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}] episode file rollback incomplete: [{self.lib_path}]',
                xbmc.LOGWARNING,
            )
        return ok

    def _rollback_renamed_file(
        self, new_path: str, old_path: str, old_name: str, content: str,
    ) -> bool:
        renamed = DOS.rename(new_path, old_path)
        restored = self._restore_files([(old_name, content)])
        if not renamed and restored and DOS.exists(new_path):
            DOS.delf(new_path)
        elif not restored:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}] episode rename rollback incomplete: [{new_path}]',
                xbmc.LOGWARNING,
            )
        return restored

    def os_clear(self) -> int:
        return 0 if DOS.remove(self.lib_path, False) else -1
    
    def os_delete(self, on_file=None) -> int:
        return 0 if DOS.remove(self.lib_path, on_file=on_file) else -1
    
    def os_rename(self, new_name: str) -> int:
        new_path_name = DOS.join(DOS.gettail(self.lib_path), new_name)
        # state follows the FS: a failed VFS rename must not
        # desync lib_name/lib_path from disk
        if DOS.rename(self.lib_path, new_path_name):
            self.lib_name = new_name
            self.lib_path = new_path_name
            return 0
        return -1
    
    def os_exclude_src(self, link: str, dexport=True, season=Empty,
                       remove_src=True, on_file=None) -> int:
        src_id = self.get_src_id(link)
        targets = [
            eps['new_name'] + STRM
            for eps in self._episodes
            if (not season or season == eps['season']) and eps['src_id'] == src_id
        ]
        backups = self._source_file_backup(src_id, season)
        if backups is None:
            return -1
        state = self._state_snapshot() if dexport else None
        for idx, name in enumerate(targets):
            if not DOS.delf(DOS.join(self.lib_path, name)):
                self._restore_files(backups[:idx])
                return -1
            if on_file is not None:
                on_file(name)
        self.exclude_source_data(link, season=season)
        if remove_src:
            self.exclude_source(src_id)
        if dexport:
            if self.dexport() == -1:
                self._restore_files(backups)
                if state is not None:
                    self._restore_state(state)
                return -1
        return 0
    
    def os_exclude_src_rest(self, src_link: str, prefix) -> int:
        state = self._state_snapshot()
        if self.os_clear() == -1:
            return -1
        self.exclude_source(self.exclude_source_data(src_link))
        if self.os_create(prefix) == -1:
            self._restore_state(state)
            return -1
        return 0

    def has_valid_episode_names(self) -> bool:
        names = [eps['new_name'] for eps in self._episodes]
        if any(not is_valid_episode_name(name) for name in names):
            return False
        keys = [_episode_name_key(name) for name in names]
        return len(keys) == len(set(keys))

    def os_create(self, prefix, overwrite=False) -> int:
        if not self.has_valid_episode_names():
            return -1
        if not DOS.mkdirs(self.lib_path):
            raise AddonError(f'Cannot create TVS folder: {self.lib_path}')
        if DOS.isvfs(self.lib_path) == -1:
            raise AddonError(f'Cannot create TVS folder: {self.lib_path}')
        # Second line of defence: a record that is not an episode must not
        # become a file.  The import path already dropped such records; this
        # also covers a pack built in memory.
        self._drop_non_episode_records()
        l_episodes = self.get_eps_names_and_links()
        backups = self._backup_file_set([name + STRM for name in l_episodes])
        if backups is None:
            return -1
        for eps in l_episodes:
            if self._os_create_strm(eps, self.lib_path, l_episodes[eps], overwrite, prefix) == -1:
                self._restore_file_set(backups)
                return -1
        result = self.dexport()
        if result == -1:
            self._restore_file_set(backups)
        return result

    def _os_create_strm(self, f_name: str, f_path: str, Link: str, Overwrite: bool, prefix) -> int:
        if prefix:
            try:
                # The path inside the strm is written the way this platform
                # spells it - that is the LOCAL form.  The portable form
                # (forward slashes, the library root replaced by a
                # placeholder) is what the backup and the format-4 packs
                # store, so that two boxes produce the same bytes.
                sv_link = prefix % (DOS.join(DOS.getdir(f_path), f_name + STRM)) + Link
            except TypeError:
                # a prefix without a placeholder must not kill the export -
                # fall back to the plain link instead of crashing
                xbmc.log(f'[{TAG_PAR_SCRIPT_ID}][ctvsobj] _os_create_strm: bad prefix [{prefix}], using plain link', xbmc.LOGWARNING)
                sv_link = Link
        else:
            sv_link = Link
        return -1 if DOS.file(f_name + STRM, f_path, sv_link, f_rew=Overwrite) == -1 else 0
        
    def os_addraw(self, link: str, itmlist: list) -> int:
        # Reload before EVERY write.  Callers may have loaded rows earlier,
        # and a later VFS write can tear the file; publishing the in-memory
        # list over that state would silently drop the unreadable rows.
        if DOS.isvfs(DOS.join(self.lib_path, TAG_PAR_TVSRAWFILE)) != -1:
            self.os_getraw()
            if not self._raw_readable:
                return -1
        state = self._state_snapshot()
        rawepsset = set((itm[0], itm[1]) for itm in self._rawlist)
        for itm in itmlist :
            key = (link, itm)
            if key not in rawepsset :
                self._rawlist.append([link, itm])
                rawepsset.add(key)

        # The writer emits only the document. The delimiter reader stays for
        # packs written before it; a value that contains a marker was already
        # a document, so nothing here changes for the reader.
        rawdata = persistence.encode_document('ERAW', 1, {'rows': self._rawlist})
        result = DOS.file(TAG_PAR_TVSRAWFILE, self.lib_path, rawdata, f_rew=True)
        del rawepsset
        if result == -1:
            self._restore_state(state)
            return -1
        return 0
        
    def os_getraw (self) -> None:
        # Clear stale in-memory rows before every read.  A missing/torn raw
        # file must not leave deleted episodes visible until process restart.
        self._rawlist = []
        self._raw_readable = False
        raw_path = DOS.join(self.lib_path, TAG_PAR_TVSRAWFILE)
        self._raw_present = DOS.isvfs(raw_path) != -1
        if not self._raw_present:
            return
        unpraw = DOS.file(TAG_PAR_TVSRAWFILE, self.lib_path, f_type=FRead)
        if isinstance(unpraw, int) : return
        if persistence.has_document_header(unpraw):
            try:
                decoded = persistence.decode_document(unpraw, 'ERAW', frozenset((1,)))
                payload = decoded[1] if decoded is not None else None
                if (not isinstance(payload, dict)
                        or not isinstance(payload.get('rows'), list)):
                    raise persistence.PersistenceFormatError('ERAW payload is invalid')
                for row in payload['rows']:
                    if (not isinstance(row, list) or len(row) != 2
                            or not all(isinstance(value, str) and value for value in row)):
                        raise persistence.PersistenceFormatError('ERAW row is invalid')
                    self._rawlist.append(list(row))
            except persistence.PersistenceFormatError as error:
                xbmc.log(
                    f'[{TAG_PAR_SCRIPT_ID}] malformed current tvs.eraw: [{error}]',
                    xbmc.LOGWARNING,
                )
                return
            self._raw_readable = True
            return
        lined  = unpraw.replace(CR, Empty).split(self._sep_eps)
        malformed = 0
        for itm in lined :
            row = itm.split(self._sep_lst)
            if len(row) == 2 and row[0] and row[1]:
                self._rawlist.append(row)
            elif itm:
                malformed += 1
        if malformed:
            xbmc.log(
                f'[{TAG_PAR_SCRIPT_ID}] malformed tvs.eraw rows: [{malformed}] in [{self.lib_path}]',
                xbmc.LOGWARNING,
            )
            return
        if self._rawlist:
            import resources.lib.common as common
            common.convert_state('ERAW', 1,
                                 common._parse_legacy_eraw(unpraw),
                                 TAG_PAR_TVSRAWFILE, self.lib_path)
        self._raw_readable = True
        
    def os_rename_eps(self, src_id: int, newname: str, oldname: str, _prefix) -> int:
        if not self.can_rename_eps(src_id, newname, oldname):
            return -1
        if newname == oldname:
            return 0
        old_idx = next(
            idx for idx, eps in enumerate(self._episodes)
            if eps['src_id'] == src_id and eps['new_name'] == oldname
        )
        old_eps = self._episodes[old_idx]
        state = self._state_snapshot()
        old_name = oldname + STRM
        new_name = newname + STRM
        old_path = DOS.join(self.lib_path, old_name)
        new_path = DOS.join(self.lib_path, new_name)
        case_only = _episode_name_key(oldname) == _episode_name_key(newname)
        if not case_only and DOS.exists(new_path):
            return -1
        content = DOS.file(old_name, self.lib_path, f_type=FRead)
        if content == -1:
            return -1
        if case_only:
            stage_path = new_path + '.rename-stage'
            if DOS.exists(stage_path):
                return -1
            if not DOS.rename(old_path, stage_path):
                return -1
            if DOS.exists(new_path):
                if not DOS.rename(stage_path, old_path):
                    xbmc.log(
                        f'[{TAG_PAR_SCRIPT_ID}] case-only rename recovery failed: [{stage_path}]',
                        xbmc.LOGWARNING,
                    )
                return -1
            if not DOS.rename(stage_path, new_path):
                if not DOS.rename(stage_path, old_path):
                    xbmc.log(
                        f'[{TAG_PAR_SCRIPT_ID}] case-only rename recovery failed: [{stage_path}]',
                        xbmc.LOGWARNING,
                    )
                return -1
        elif not DOS.rename(old_path, new_path):
            return -1
        if _prefix and self._os_create_strm(
            newname, self.lib_path, old_eps['link'], True, _prefix
        ) == -1:
            self._rollback_renamed_file(new_path, old_path, old_name, content)
            self._restore_state(state)
            return -1
        self.ren_eps(src_id, oldname, newname)
        result = self.dexport()
        if result == -1:
            self._rollback_renamed_file(new_path, old_path, old_name, content)
            self._restore_state(state)
        return result
        
    def os_remove_eps(self, src_id: int, eps_name: str) -> int:
        if not is_valid_episode_name(eps_name):
            return -1
        matches = [
            eps for eps in self._episodes
            if eps['new_name'] == eps_name
        ]
        owned = [eps for eps in matches if eps['src_id'] == src_id]
        if len(matches) != 1 or len(owned) != 1:
            return -1
        state = self._state_snapshot()
        name = eps_name + STRM
        content = DOS.file(name, self.lib_path, f_type=FRead)
        if content == -1:
            return -1
        if not DOS.delf(DOS.join(self.lib_path, name)):
            return -1
        self.remove_episode(src_id, eps_name)
        result = self.dexport()
        if result == -1:
            self._restore_files([(name, content)])
            self._restore_state(state)
        return result
        


class CLinkTable:
    
    def __init__(self, f_name: str, f_path: str, load=True) -> None:
        self._sep_lst = TAG_PAR_TVSPACK_LSEP
        self._sep_src = TAG_PAR_TVSPACK_SSEP + NewLine
        
        self._unp_table: Any = Empty
        self._table: list = []
        self._table_corrupt = False
        
        self._file_name = f_name
        self._file_path = f_path
        
        if load : self._load_table()
    
    def _load_table(self) -> None:
        self._unp_table = DOS.file(self._file_name, self._file_path, f_type=FRead)
        if self._unp_table == -1: self._unp_table = Empty
        self._table_corrupt = False
        if not persistence.has_document_header(self._unp_table):
            self._unp_table = self._unp_table.replace(CR, Empty)
        try:
            self._unpack()
        except persistence.PersistenceFormatError as error:
            import deb
            self._table_corrupt = True
            deb.addraise(DOS.join(self._file_path, self._file_name) + ' (corrupt current linktable)')
            self._table = []
        except (ValueError, IndexError, KeyError):
            import deb
            self._table_corrupt = True
            deb.addraise(DOS.join(self._file_path, self._file_name) + ' (corrupt linktable, reset)')
            self._table = []
        finally:
            self._unp_table = Empty

    def _unpack(self) -> None:
        self._table = []
        if self._unp_table:
            current = persistence.decode_document(
                self._unp_table, 'LINKTABLE', frozenset((1,)))
            if current is not None:
                payload = current[1]
                if not isinstance(payload, dict) or not isinstance(payload.get('rows'), list):
                    raise persistence.PersistenceFormatError('LINKTABLE payload is invalid')
                for row in payload['rows']:
                    if (not isinstance(row, list) or len(row) != 2
                            or not all(isinstance(value, str) for value in row)):
                        raise persistence.PersistenceFormatError('LINKTABLE row is invalid')
                    self._table.append({'stl_path': row[0], 'stl_link': row[1]})
            else:
                import resources.lib.common as common
                payload = common._parse_legacy_linktable(self._unp_table)
                self._table = [{'stl_path': row[0], 'stl_link': row[1]}
                               for row in payload['rows']]
                if self._table:
                    common.convert_state('LINKTABLE', 1, payload,
                                         self._file_name, self._file_path)
        self._unp_table = Empty

    def _pack(self) -> None:
        rows = []
        for itm in self._table:
            path, link = itm['stl_path'], itm['stl_link']
            if not isinstance(path, str) or not isinstance(link, str):
                raise persistence.PersistenceFormatError('LINKTABLE text field is invalid')
            rows.append([path, link])
        self._unp_table = persistence.encode_document(
            'LINKTABLE', 1, {'rows': rows})
    
    def _save_table(self) -> int:
        if self._table_corrupt:
            return -1
        try:
            self._pack()
        except (TypeError, ValueError, persistence.PersistenceFormatError):
            return -1
        return -1 if DOS.file(self._file_name, self._file_path, self._unp_table, f_rew=True) == -1 else 0
        
    def find(self, link: str) -> str:
        if not link : return Empty
        for itm in self._table:
            if itm['stl_link'] == link: return itm['stl_path']
        return Empty
    
    def _table_snapshot(self) -> list:
        return [dict(itm) for itm in self._table]

    def _commit_table(self, old_table: list, save: bool) -> int:
        if not save: return 0
        if self._save_table() == -1:
            self._table = old_table
            return -1
        return 0

    def add(self, path: str, link: str, save=True) -> int:
        old_table = self._table_snapshot()
        changed = self._add(path, path, False)
        changed = self._add(path, link, False) or changed
        if not changed:
            return 0
        return self._commit_table(old_table, save)

    def _add(self, path: str, link: str, save: bool) -> int:
        if any(itm['stl_link'] == link for itm in self._table):
            return 0
        old_table = self._table_snapshot()
        self._table.append({'stl_path': path, 'stl_link': link})
        if save and self._save_table() == -1:
            self._table = old_table
            return -1
        return 1

    def remove(self, link: str, save=True) -> int:
        old_table = self._table_snapshot()
        for itm in self._table:
            if itm['stl_link'] == link:
                self._table.remove(itm)
                return self._commit_table(old_table, save)
        return 0

    def exclude(self, path: str, save=True) -> int:
        old_table = self._table_snapshot()
        new_table = [itm for itm in self._table if itm['stl_path'] != path]
        if len(new_table) == len(self._table):
            return 0
        self._table = new_table
        return self._commit_table(old_table, save)

    def chpath(self, old_path: str, new_path: str, save=True) -> int:
        old_table = self._table_snapshot()
        changed = self._chlink(old_path, new_path, False)
        changed = self._chpath(old_path, new_path, False) or changed
        if not changed:
            return 0
        return self._commit_table(old_table, save)

    def _chpath(self, old_path: str, new_path: str, save=True) -> int:
        old_table = self._table_snapshot()
        changed = False
        for itm in self._table:
            if itm['stl_path'] == old_path and itm['stl_path'] != new_path:
                itm['stl_path'] = new_path
                changed = True
        if save and changed and self._save_table() == -1:
            self._table = old_table
            return -1
        return 1 if changed else 0

    def _chlink(self, old_link: str, new_link: str, save=True) -> int:
        old_table = self._table_snapshot()
        changed = False
        for itm in self._table:
            if itm['stl_link'] == old_link and itm['stl_link'] != new_link:
                itm['stl_link'] = new_link
                changed = True
        if save and changed and self._save_table() == -1:
            self._table = old_table
            return -1
        return 1 if changed else 0

    def save(self) -> int:
        return self._save_table()
    
    def load(self) -> None:
        self._load_table()
    
    