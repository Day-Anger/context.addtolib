# resources/lib/kodi/comps.py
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
########## COMPS:

### Import modules ...
from resources.lib.constants import (
    Dot, Empty, TAG_PAR_VIDEOSEXT, TAG_TYP_ALL, TAG_TYP_FILE, TAG_TYP_FOLDER,
    TAG_TYP_PREFILE, TAG_TYP_SRC, TAG_TYP_TVS,
)
from resources.lib.utils.deecode import de
from resources.lib.utils.tools import set_lower
import re
from typing import Any

##### Patterns for file and folder names ...
class PATTERN:
    remove_tags: str = r'\[[^\[\]]*\]'
    file_remove_spch: str = r'[/\\<>:"\|\?\* \t\n\r\u200f]+'
    # same pattern for folders by design - keep the alias, do not fork
    folder_remove_spch: str = file_remove_spch
    file_remove_ext: str = r'\.[^.]{1,4}$'
    folder_name_by_file: str = (
        r'(.+)(?:([sS]{1}[.]?[\d]+[.]?[eE]{1}[.]?[\d]+)'
        r'|((?<![0-9])[\d]{1,2}[xX][\d]{1,3}(?![0-9])))'
    )
    season_and_eps: str = r'([sS]{1}[.]?[\d]+[.]?[eE]{1}[.]?[\d]+)'
    # the other spelling of the same thing: "1x01" - the season number, an
    # "x", the episode number.  The digits around it must not belong to a
    # resolution ("1920x1080" is not an episode).
    season_and_eps_x: str = r'(?<![0-9])([0-9]{1,2})[xX]([0-9]{1,3})(?![0-9])'
    season_only: str = r'([\d]+)'
    clear_name_by_file: str = r'[^a-zA-ZА-Яа-я\d)]+$'
    remove_fdots: str = r'^[.]+'
    remove_edots: str = r'[.]+$'
    remove_multidots: str = r'[.]{2,}'

    @staticmethod
    def file_remove_ext2() -> str: return '(\\' + '$)|(\\'.join(TAG_PAR_VIDEOSEXT) + '$)'

    @staticmethod
    def add_season(season: int, episode: int) -> str: return f's{season:0>2}e{episode:0>2}.'

    @staticmethod
    def add_seq(episode: int) -> str: return f'{episode:0>2}.'


### Pre-compiled hot-path singletons: create_name runs per
# episode, so the constant patterns below must not recompile per call.
# (Dynamic-pattern methods keep re.compile - CPython's internal pattern
# cache covers those; only constants can be hoisted.)
_RX_REMOVE_TAGS = re.compile(PATTERN.remove_tags)
_RX_FOLDER_BY_FILE = re.compile(PATTERN.folder_name_by_file)
_RX_WORD = re.compile(r'[^0-9a-zA-ZА-Яа-я]+')


def _words(name: str) -> list:
    """The words of a name, lower-cased.

    The folder of the addon and the name the provider shows spell the
    same thing differently ("9-1-1.lone.star" / "9-1-1: lone star"), so
    the names are compared word by word.
    """
    if not name:
        return []
    return [word for word in _RX_WORD.split(name.lower()) if word]


### Remove xbmc tags from text ...
def comps_remtag(arg): return _RX_REMOVE_TAGS.sub(Empty, arg)


##### To create file and folder names ...
def create_name(comps_item: Comps, *args: int, **kwargs: Any) -> None:
    sw = {arg for arg in args}
    sw.update([TAG_TYP_ALL])

    if sw.issuperset({TAG_TYP_ALL}):
        comps_item.lower()
        comps_item.sub(PATTERN.remove_tags)

    if sw.issuperset({TAG_TYP_ALL, TAG_TYP_TVS}):
        pass  # reserved hook: TVS-specific ALL handling goes here

    if sw.issuperset({TAG_TYP_FOLDER}):
        comps_item.sub(PATTERN.folder_remove_spch, Dot)

    if sw.issuperset({TAG_TYP_FOLDER, TAG_TYP_TVS}):
        comps_item.match(PATTERN.folder_name_by_file)
        comps_item.sub(PATTERN.clear_name_by_file)

    if sw.issuperset({TAG_TYP_SRC}):

        pre_sub = comps_item()

        if kwargs['season']:
            season = kwargs['season']
        else:
            seasoneps = Comps(comps_item.search(PATTERN.season_and_eps))
            season = seasoneps.search(PATTERN.season_only)
            if not season:
                # the other spelling: "1x01"
                seasoneps = Comps(comps_item.search(PATTERN.season_and_eps_x))
                season = seasoneps.search(PATTERN.season_only)
            del seasoneps

        # keep the base name (group 1) instead of sub() which removed the
        # whole string; clear_name_by_file strips the trailing separator
        # the greedy group 1 leaves behind ("show name " -> "show name")
        m = _RX_FOLDER_BY_FILE.search(comps_item() or Empty)
        if m is not None:
            comps_item(m.group(1))
            comps_item.sub(PATTERN.clear_name_by_file)
        comps_item.sub(PATTERN.file_remove_ext)
        comps_item.sub(PATTERN.remove_fdots)

        tmp_season = Empty
        tmp_discr = Empty

        if season: tmp_season = f' * Season: {season}'
        if pre_sub != comps_item():
            base = comps_item()
            srcname = kwargs['src_folder']
            # The name of the show is not a discriminator - the sources
            # are listed in the menu of that very show.  It is cut off
            # first, so that what is left tells the sources of one show
            # apart (the dub of the same season).  The names are compared
            # word by word: the folder of the addon and the name the
            # provider shows spell the same thing differently
            # ("9-1-1.lone.star" / "9-1-1: lone star").
            show = kwargs.get('show_name', Empty)
            cut = False
            if show:
                base_words = _words(base)
                show_words = _words(show)
                if base_words[:len(show_words)] == show_words:
                    rest = base_words[len(show_words):]
                    tmp_discr = (' (%s)' % ' '.join(rest)) if rest else Empty
                    cut = True
            if not cut:
                # discriminator = the part of the base name that is not
                # already in the source name ("show name (extended)" vs
                # "Show Name" -> " (extended)"); fall back to the whole
                # base in parens
                if base and srcname and set_lower(base).startswith(set_lower(srcname)):
                    tmp_discr = base[len(srcname):]
                elif base:
                    tmp_discr = f' ({base})'
                # an empty base leaves no discriminator - empty brackets
                # in the name of a source are noise

        srcname = kwargs['src_folder']
        srcname = srcname.replace(tmp_season, Empty)
        srcname = srcname.replace(tmp_discr, Empty)

        comps_item(srcname + tmp_discr + tmp_season)

    if sw.issuperset({TAG_TYP_PREFILE}):
        comps_item.recompile(PATTERN.file_remove_spch)

    if sw.issuperset({TAG_TYP_FILE}):

        comps_item.sub(PATTERN.file_remove_ext2())

        if kwargs:
            if kwargs['Seq']:
                comps_item.add(PATTERN.add_seq(kwargs['Episode']))
            elif kwargs['Season'] != Empty:
                comps_item.add(PATTERN.add_season(kwargs['Season'], kwargs['Episode']))
        comps_item.sub_compiled(Dot, toself=True)

        comps_item.sub(PATTERN.remove_multidots, rep_text=Dot)
        comps_item.sub(PATTERN.remove_fdots)
        comps_item.sub(PATTERN.remove_edots)


def create_name_once(not_formated_name: str, *args: int, **kwargs: Any) -> str:
    cmps_name = Comps(not_formated_name)
    create_name(cmps_name, *args, **kwargs)
    formated_name = cmps_name() or Empty
    del cmps_name
    return formated_name


##### Simple RE Object for file and folder names ...
class Comps:

    def __init__(self, data: str = Empty) -> None:
        self.class_data = str(data)

    def recompile(self, pattern: str) -> None:
        self.class_compile = re.compile(pattern)

    def match(self, pattern: str) -> None:
        tmp_match = re.compile(pattern).match(self.class_data)
        self.class_data = tmp_match.group(1) if tmp_match is not None else Empty

    def match_compiled(self) -> str:
        tmp_match = self.class_compile.match(self.class_data)
        return tmp_match.group(1) if tmp_match is not None else Empty

    def sub(self, pattern: str, rep_text: str = Empty) -> None:
        self.class_data = de(self.class_data)

        self.class_data = re.compile(pattern).sub(rep_text, self.class_data)

    def sub_compiled(self, rep_text: str = Empty, toself: bool = False) -> str | None:
        if toself:
            self.class_data = self.class_compile.sub(rep_text, self.class_data)
            return None
        else:
            return self.class_compile.sub(rep_text, self.class_data)

    def search(self, pattern: str) -> str:
        tmp_search = re.compile(pattern).search(self.class_data)
        return tmp_search.group(0) if tmp_search is not None else Empty

    def add(self, data: str) -> None:
        self.class_data = data + self.class_data

    def lower(self) -> None:
        self.class_data = set_lower(self.class_data)

    def isempty(self) -> bool:
        return self.class_data == Empty

    def clear(self) -> None:
        self.class_data = Empty

    def __call__(self, data: str | None = None) -> str | None:
        # None (not Empty) is the "get" sentinel: '' is a valid value
        # to set - the old Empty-sentinel silently kept stale content
        if data is not None:
            self.class_data = data
            return None
        else:
            return self.class_data

