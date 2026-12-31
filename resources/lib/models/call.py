# resources/lib/models/call.py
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
########## CALL:

### Import modules ...
# NOTE: services.sync is imported LAZILY inside call_strm - it pulls GUI +
# progress + the Dropbox chain (perf doc rule #1: lazy heavy imports).
from resources.lib.constants import (
    Empty, FRead, FWrite, NewLine, Space, TAG_CND_NOACTION, TAG_CND_PLAY, TAG_DLG_NPDIRL,
    TAG_DLG_NPINFO, TAG_DLG_NPINFPBT, TAG_DLG_NPINFRAT, TAG_DLG_NPINFSRC, TAG_DLG_PBT1, TAG_DLG_PBT2,
    TAG_DLG_PBTAD1, TAG_DLG_PBTAD2, TAG_DLG_PBTADTCLAS, TAG_DLG_PBTADTFOLD,
    TAG_DLG_PBTADTIMEO, TAG_DLG_PBTADTISP, TAG_DLG_PBTALT, TAG_DLG_PBTT1, TAG_DLG_PBTT2,
    TAG_DLG_PBTT3, TAG_DLG_PBTT4, TAG_DLG_PBTT5, TAG_DLG_PBTTRAN, TAG_DLG_PBTTRANI,
    TAG_ERR_DEDLINK, TAG_ERR_DEFEPS, TAG_ERR_INCPBTYPE, TAG_MNU_CLOSEDLG, TAG_MNU_RFROM,
    TAG_MNU_SFRBEGIN, TAG_PAR_ACTION, TAG_PAR_PTYPETABLE_FILE, TAG_PAR_SCRIPT_ID, TAG_PAR_SPLASH_FILE,
    TAG_PAR_TIMENUMFORMAT, TAG_PAR_TIMESEP, TAG_PAR_TVSPACK_LSEP, TAG_PAR_TVSPACK_SSEP,
    TAG_TYP_MOV, TAG_TYP_TVS,
)
from resources.lib.utils.deecode import de
from resources.lib.exceptions import AddonError
from resources.lib.utils.tools import flte, inte, set_cap_all, set_lower, timefromsec, wait
from resources.lib import persistence
from resources.lib.kodi.un import LIB, addon, tl
import resources.lib.kodi.gui as GUI
import resources.lib.repositories.dos as DOS
import resources.lib.repositories.li2 as LI
import json
import sys
import xbmc
import xbmcgui
import xbmcplugin
from typing import Any

## Get handle ...
try: HANDLE = int(sys.argv[1])
except (IndexError, ValueError): HANDLE = -1


def _execute_mutation(command: str) -> bool:
    """Return True only for a confirmed Kodi JSON-RPC mutation."""
    try:
        response = json.loads(xbmc.executeJSONRPC(command))
    except (TypeError, ValueError) as error:
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}] JSON-RPC mutation returned invalid JSON: [{error}]',
            xbmc.LOGWARNING,
        )
        return False
    if (not isinstance(response, dict)
            or response.get('error') is not None
            or response.get('result') != 'OK'):
        error = response.get('error') if isinstance(response, dict) else response
        xbmc.log(
            f'[{TAG_PAR_SCRIPT_ID}] JSON-RPC mutation was not confirmed: [{error}]',
            xbmc.LOGWARNING,
        )
        return False
    return True


# PBTYPES_LIST is built lazily on first use: building it at import
# time via tl() crashed the addon on import when a translation was missing.
def get_pbtypes_list() -> list:
    return [tl(TAG_DLG_PBTT1), tl(TAG_DLG_PBTT2), tl(TAG_DLG_PBTT3), tl(TAG_DLG_PBTT4), tl(TAG_DLG_PBTTRAN)]


def _coerce_playback_type(value) -> int:
    if isinstance(value, bool):
        return 0
    try:
        result = int(value)
    except (TypeError, ValueError, OverflowError):
        return 0
    if isinstance(value, str) and (not value.strip() or not value.strip().lstrip('-').isdigit()):
        return 0
    if isinstance(value, float) and value != result:
        return 0
    return result if 1 <= result <= len(get_pbtypes_list()) else 0


## Player ...
class CPlayer(xbmc.Player):

    def __init__(self) -> None:
        # xbmc.Player.__init__(self) -- core arg removed in Kodi 19 (PR #17456)
        xbmc.Player.__init__(self)

    def wait_openlink(self, splash: str) -> bool:
        spath = set_lower(splash)
        wtime = 0
        while True:
            if self.isPlaying() and spath != set_lower(self.getPlayingFile()): break
            wait(1)
            wtime += 1
            if wtime > addon.DEDLPTIME: return False
        return True

    def wait_buffering(self) -> None:
        wait(1)
        buflevel = 0
        wtime = 0
        while buflevel < 3:
            _oldpos = self.getTime() if self.isPlaying() else 0
            # bounded like every other wait in CPlayer: a paused
            # or stalled-but-"playing" stream must not hang the thread forever
            while self.isPlaying() and _oldpos == self.getTime():
                wait(1)
                wtime += 1
                if wtime > addon.DEDLPTIME: return
            buflevel += 1

    def seek(self, pos) -> None:
        if addon.WAITBSEEK: wait(addon.WAITBSEEK)
        if self.isPlaying(): self.seekTime(pos)  # GUI.seekPlay(pos)

    def try_isp(self, strmurl: str, current_cont, skipgo) -> int:
        if not skipgo: GUI.go_target(strmurl)

        wtime = 0
        errorn = 0
        while True:
            if self.isPlaying(): break
            if current_cont != LI.get_cpath() and current_cont != Empty:
                errorn = 1; break
            wait(1)
            wtime += 1
            if wtime > addon.DEDLPTIME: errorn = 2; break
        if errorn: wait(1); GUI.back()
        return errorn

    def wait_folder(self, currentcont) -> int:
        wtime = 0
        lopen = False
        while True:
            if wtime > addon.DEDLPTIME: return 2
            wait(1)
            wtime += 1
            if not lopen:
                # single read per iteration: two get_cpath() calls could
                # straddle a container switch and mix old/new paths
                cpath = LI.get_cpath()
                if currentcont == cpath: continue
                else:
                    currentcont = cpath
                    lopen = True
                    if not LI.items_count(): return 1

            if self.isPlaying(): break
            if currentcont != LI.get_cpath(): return 2
        return 0

    def wait_or_stay(self, currentcont) -> int:
        wtime = 0
        lopen = False
        while True:
            if wtime > addon.DEDLPTIME: return 1
            wait(1)
            wtime += 1
            if not lopen:
                # single read per iteration (same TOCTOU note as wait_folder)
                cpath = LI.get_cpath()
                if currentcont == cpath: continue
                else:
                    currentcont = cpath
                    lopen = True

            if self.isPlaying(): break
            if currentcont != LI.get_cpath(): return 1
        return 0

    ## Get playback type (manual) ... 
    def pb_type_selector(self, strmurl: str, url_prefix) -> int:
        pbtypes_list_l = get_pbtypes_list() + [tl(TAG_DLG_PBTT5)]

        autodetect = False
        t_name = prefix_to_name(url_prefix)

        GUI.dlg_ok(tl(TAG_DLG_PBT1), title=t_name)
        result = GUI.dlg_sel(pbtypes_list_l, tl(TAG_DLG_PBT2))
        if result == 5:
            autodetect = True
            GUI.msg(tl(TAG_DLG_PBTAD1), tl(TAG_DLG_PBTAD2))
            wait(2)
            current_cont = LI.get_cpath()
            GUI.go_target(strmurl)

            PTYPE = 0
            wtime = 0
            wplayback = False
            while True:
                if self.isPlaying(): wplayback = True; break
                if current_cont != LI.get_cpath() and current_cont != Empty:
                    if LI.items_count() > 0: PTYPE = 3; break
                    else: break
                wait(1)
                wtime += 1
                if wtime > 30:
                    if GUI.dlg_yn(tl(TAG_DLG_PBTADTIMEO), title=t_name): wtime = 0
                    else: break

            if not PTYPE:
                if not wplayback:
                    GUI.back()
                    PTYPE = 1
                else: PTYPE = 2
            else: GUI.back()

        else: PTYPE = result + 1

        wait(1)
        if PTYPE == 1: GUI.dlg_ok(tl(TAG_DLG_PBTADTCLAS), title=t_name)
        elif PTYPE == 2:
            if not autodetect: GUI.go_target(strmurl)
            GUI.dlg_ok(tl(TAG_DLG_PBTADTISP), title=t_name)
        elif PTYPE == 3: GUI.dlg_ok(tl(TAG_DLG_PBTADTFOLD), title=t_name)
        elif PTYPE == 4: GUI.dlg_ok(tl(TAG_DLG_PBTALT), title=t_name)
        elif PTYPE == 5: GUI.dlg_ok(tl(TAG_DLG_PBTTRANI), title=t_name)

        return PTYPE


## Emergency running ...        
def simplerun(strm_url: str) -> None:
    list_item = xbmcgui.ListItem(path=strm_url)
    list_item.setProperty('IsPlayable', 'true')
    if HANDLE >= 0: xbmcplugin.setResolvedUrl(HANDLE, True, list_item)
    GUI.msg(tl(TAG_ERR_DEFEPS))


## Set video info from infopar dict via InfoTagVideo setters ...
def set_video_info(listitem, infpar: dict) -> None:
    tag = listitem.getVideoInfoTag()
    if infpar.get('Title'): tag.setTitle(infpar['Title'])
    if infpar.get('Genre'): tag.setGenres(infpar['Genre'] if isinstance(infpar['Genre'], list) else [infpar['Genre']])
    if infpar.get('Year'): tag.setYear(inte(infpar['Year']))
    if infpar.get('Rating'):
        try:
            tag.setRating(float(infpar['Rating']))
        except (ValueError, TypeError):
            pass  # corrupt library data degrades to unrated
    if infpar.get('Plot'): tag.setPlot(infpar['Plot'])
    if infpar.get('Country'):
        val = infpar['Country']
        tag.setCountries(val if isinstance(val, list) else [val])
    if infpar.get('tvshowtitle'): tag.setTvShowTitle(infpar['tvshowtitle'])
    if infpar.get('director'):
        val = infpar['director']
        tag.setDirectors(val if isinstance(val, list) else [val])
    if infpar.get('votes'): tag.setVotes(inte(infpar['votes']))
    if infpar.get('mpaa'): tag.setMpaa(infpar['mpaa'])
    if infpar.get('studio'):
        val = infpar['studio']
        tag.setStudios(val if isinstance(val, list) else [val])
    if infpar.get('writer'):
        val = infpar['writer']
        tag.setWriters(val if isinstance(val, list) else [val])
    # season/episode 0 (Specials) is meaningful - guard
    # against missing/empty only, not against falsy zero
    if infpar.get('season') is not None and infpar.get('season') != Empty: tag.setSeason(inte(infpar['season']))
    if infpar.get('episode') is not None and infpar.get('episode') != Empty: tag.setEpisode(inte(infpar['episode']))
    if infpar.get('originaltitle'): tag.setOriginalTitle(infpar['originaltitle'])
    if infpar.get('premiered'): tag.setPremiered(infpar['premiered'])
    if infpar.get('aired'): tag.setFirstAired(infpar['aired'])
    if infpar.get('date'): tag.setDateAdded(infpar['date'])
    if infpar.get('castandrole'):
        # entries are (name, role) pairs from the library scan - skip
        # malformed ones instead of unpack-crashing the whole info
        tag.setCast([xbmc.Actor(name=n, role=r) for n, r in
                     (c for c in infpar['castandrole']
                      if isinstance(c, (list, tuple)) and len(c) == 2)])
    elif infpar.get('cast'):
        tag.setCast([xbmc.Actor(name=n) for n in infpar['cast']])


## Run splash video ...
def runsplash(medinfo, infpar: dict) -> str:
    splash_path = DOS.join(addon.path, *TAG_PAR_SPLASH_FILE)
    splash_li = xbmcgui.ListItem(path=splash_path)
    splash_li.setProperty('IsPlayable', 'true')

    # art stays Empty (a str) when the library lookup found
    # nothing - xbmcgui.ListItem.setArt requires a dict, so guard the
    # call itself (the `in` checks below are harmless on a str, but
    # setArt('') would TypeError -> blanket except -> simplerun, which
    # drops ALL metadata, not just the art)
    if 'season.poster' in medinfo.art:
        medinfo.art['icon'] = medinfo.art['season.poster']
        medinfo.img = medinfo.art['season.poster']
    elif 'tvshow.poster' in medinfo.art:
        medinfo.art['icon'] = medinfo.art['tvshow.poster']
        medinfo.img = medinfo.art['tvshow.poster']
    elif 'poster' in medinfo.art:
        medinfo.art['icon'] = medinfo.art['poster']
        medinfo.img = medinfo.art['poster']

    if isinstance(medinfo.art, dict): splash_li.setArt(medinfo.art)
    set_video_info(splash_li, infpar)
    set_video_info(splash_li, {'Title': Space})

    if HANDLE >= 0: xbmcplugin.setResolvedUrl(HANDLE, True, splash_li)
    del splash_li
    return splash_path


## Main function ...
def call_strm(strmtype: str, strmurl: str, strmfile: str) -> None:
    ## Stop theme ...
    GUI.stop_play()
    wait(1)

    ## Exit if empty URL ...
    if not strmurl: GUI.dlg_ok(tl(TAG_ERR_DEDLINK)); return

    ## Get playback main type (0 - predefined) ...
    SPBMETHOD = addon.PBMETHOD
    if SPBMETHOD == 'Classic only': PBMETOD = 1
    elif SPBMETHOD == 'Alternate only (CORE dependent)': PBMETOD = 2
    else: PBMETOD = 0

    ## Init ...
    PTYPE = 0
    player = CPlayer()
    pre_path = LIB.tvsf if strmtype == str(TAG_TYP_TVS) else LIB.mov
    ## Check playback launching from Kodi library ...
    if not DOS.exists(DOS.join(pre_path, strmfile)):
        ## If not from library ...
        simplerun(strmurl)
        del player
        return

    else:
        ## Get strm file ...
        strmfile_s = DOS.getdir(strmfile)
        strmfldr_s = DOS.getdir(DOS.gettail(strmfile))

        ## PreInit values ...
        listitem: Any = None
        pli: Any = Empty

        try: playlist = xbmc.PlayList(xbmc.PLAYLIST_VIDEO)
        except Exception:
            import deb
            deb.addraise(DOS.join(addon.profile, '_errors_'))
            playlist = Empty

        ## Try get media info ...
        try:
            ## Get medinfo ...
            medinfo = CMedInfo(strmfldr_s, strmfile_s, strmtype)

            ## Init main listitem (playable element) ...
            listitem = xbmcgui.ListItem(path=strmurl)
            listitem.setProperty('IsPlayable', 'true')
            if strmtype == str(TAG_TYP_TVS):
                if isinstance(medinfo.art, dict):
                    if 'season.poster' in medinfo.art:
                        medinfo.art['icon'] = medinfo.art['season.poster']
                        medinfo.img = medinfo.art['season.poster']
                    elif 'tvshow.poster' in medinfo.art:
                        medinfo.art['icon'] = medinfo.art['tvshow.poster']
                        medinfo.img = medinfo.art['tvshow.poster']
            else:
                # art may be Empty (str) when the movie was not
                # found in the library - guard so we degrade to "no art"
                # instead of TypeError -> simplerun (losing all metadata)
                if isinstance(medinfo.art, dict) and 'poster' in medinfo.art:
                    medinfo.art['icon'] = medinfo.art['poster']
                    medinfo.img = medinfo.art['poster']
            if isinstance(medinfo.art, dict): listitem.setArt(medinfo.art)

            ## PreInit values ...
            splash_path = Empty
            skipgo = False
            keepcontainer = LI.get_cpath()

            ## Transmit information to player ...
            if strmtype == str(TAG_TYP_TVS):
                infpar = {
                    'Title': medinfo.title, 'Genre': medinfo.genre,
                    'Year': medinfo.year, 'Rating': medinfo.rating,
                    'Plot': medinfo.plot, 'Country': medinfo.country,
                    'tvshowtitle': medinfo.showtitle,
                    'director': medinfo.director, 'votes': medinfo.votes,
                    'mpaa': medinfo.mpaa, 'studio': medinfo.studio,
                    'writer': medinfo.writer, 'season': medinfo.season,
                    'episode': medinfo.episode,
                    'originaltitle': medinfo.originaltitle,
                    'premiered': medinfo.date, 'aired': medinfo.date,
                    'date': medinfo.date, 'cast': medinfo.cast,
                    'castandrole': medinfo.castandrole,
                }

            else:
                infpar = {
                    'Title': medinfo.title, 'Genre': medinfo.genre,
                    'Year': medinfo.year, 'Rating': medinfo.rating,
                    'Plot': medinfo.plot, 'Country': medinfo.country,
                    'director': medinfo.director, 'votes': medinfo.votes,
                    'mpaa': medinfo.mpaa, 'studio': medinfo.studio,
                    'writer': medinfo.writer,
                    'originaltitle': medinfo.originaltitle,
                    'premiered': medinfo.date, 'aired': medinfo.date,
                    'date': medinfo.date, 'cast': medinfo.cast,
                    'castandrole': medinfo.castandrole,
                }

                ## Clear playlist if movie was running ...
                if playlist: playlist.clear()

            set_video_info(listitem, infpar)

        ## Emergency running ...
        except Exception as e:
            xbmc.log(f'[{TAG_PAR_SCRIPT_ID}] Exception [{e}]', xbmc.LOGWARNING)
            simplerun(strmurl)
            del player
            return

        ## PLAYBACK TYPES:

        url_prefix = get_url_prefix(strmurl)
        ### Predefined type ...
        if PBMETOD == 0:
            if url_prefix:
                p_table = PlayersTable(strmurl)
                PTYPE = p_table.get_p_type()
                if PTYPE == -1:
                    splash_path = runsplash(medinfo, infpar)
                    wait(1)
                    player.stop()
                    PTYPE = player.pb_type_selector(strmurl, url_prefix)
                    if PTYPE == 0:  # selector cancelled - abort cleanly
                        del listitem, player
                        return
                    p_table.set_p_type(url_prefix, PTYPE)

                    if PTYPE == 2: skipgo = True

            else: PTYPE = 1

        ### Classic type ...
        if (PBMETOD == 1 or PTYPE == 1) and HANDLE >= 0:
            xbmcplugin.setResolvedUrl(HANDLE, True, listitem)

        ### ISP type ...
        if PTYPE == 2:
            if not splash_path:
                splash_path = runsplash(medinfo, infpar)
                wait(1)
                player.stop()
            wait(1)
            errorn = player.try_isp(strmurl, keepcontainer, skipgo)
            if errorn:
                if errorn == 1: GUI.dlg_ok(
                    tl(TAG_ERR_INCPBTYPE) % (
                        prefix_to_name(url_prefix) if url_prefix
                        else tl(TAG_DLG_NPDIRL)
                    ), title=medinfo.title,
                )
                if errorn == 2: GUI.dlg_ok(tl(TAG_ERR_DEDLINK), title=medinfo.title)
                del listitem, player
                return

        ### Folder type ...
        if PTYPE == 3:
            if not splash_path:
                splash_path = runsplash(medinfo, infpar)
                wait(1)
                player.stop()
            wait(1)
            GUI.go_target(strmurl)

        ### Alternate type ...
        if PBMETOD == 2 or PTYPE == 4:
            if not splash_path:
                splash_path = runsplash(medinfo, infpar)
                wait(1)
                player.stop()
            wait(1)
            player.play(strmurl, listitem)

        ### ISPSAW
        if PTYPE == 5:
            pli = get_pli(playlist)
            cwnd = xbmcgui.getCurrentWindowId()
            if not splash_path:
                splash_path = runsplash(medinfo, infpar)
                wait(1)
                player.stop()
            xbmc.executebuiltin(f'ActivateWindow({cwnd}, {strmurl})')

        ## Wait link opening for classic and alternate types ...
        if PTYPE not in [2, 3, 5] and not player.wait_openlink(splash_path):
            GUI.dlg_ok(tl(TAG_ERR_DEDLINK), title=medinfo.title)
            del listitem, player
            return

        ## Wait link opening for folder type ...
        elif PTYPE == 3:
            errorn = player.wait_folder(keepcontainer)
            if errorn:
                if errorn == 1:
                    GUI.dlg_ok(
                        tl(TAG_ERR_INCPBTYPE) % (
                            prefix_to_name(url_prefix) if url_prefix
                            else tl(TAG_DLG_NPDIRL)
                        ), title=medinfo.title,
                    )
                    if player.isPlaying(): player.stop()
                if errorn == 2: GUI.dlg_ok(tl(TAG_ERR_DEDLINK), title=medinfo.title)
                del listitem, player
                return

        ## Auto back to video library ...
        elif PTYPE == 5:
            errorn = player.wait_or_stay(keepcontainer)
            xbmc.executebuiltin(f'ActivateWindow({cwnd}, {keepcontainer})')
            set_pli(playlist, pli)
            if errorn:
                GUI.dlg_ok(tl(TAG_ERR_DEDLINK), title=medinfo.title)
                del listitem, player
                return

        ## Set focus to player ...
        wait(2)
        GUI.focus_payer()

        ## Run Playback Control ...
        wtime1 = 0
        possleep = True
        cp_totime: float = 0
        cp_time: float = 0
        cp_watched = 0
        if addon.PLAYBCONT:
            pn_timer = 5

            ### Resume ...
            pb_set = False
            fargs = timefromsec(medinfo.pos, TAG_PAR_TIMENUMFORMAT, TAG_PAR_TIMESEP)
            # Skip our resume dialog/seek if Kodi already seeked to the
            # resume position (Kodi shows its own "Resume from X" dialog
            # for library items). Decide on settled state, never on timing:
            # the system dialog is answered long before slow sources flow
            # (minutes of buffering), so any fixed window has a hole.
            # Phase A: while a modal dialog is open the user may still be
            # answering it - wait it out (bounded).
            # Phase B: poll playback until a seek lands or flow proves
            # steady (stalled time during buffering is NOT settled - a
            # landing seek still comes with the flow).
            kodi_already_seeked = False
            if medinfo.pos:
                try:
                    if player.isPlaying():
                        for _dlg in range(120):
                            if not GUI.dlg_any_open():
                                break
                            # playback died while a dialog was open (user
                            # cancelled/closed it): stop burning time here
                            if not player.isPlaying():
                                break
                            wait(0.5)
                        steady = 0
                        prev = -1.0
                        for _flow in range(120):
                            cur = player.getTime()
                            # 5 sec tolerance for rounding / keyframe seek
                            if abs(cur - medinfo.pos) < 5:
                                kodi_already_seeked = True
                                break
                            # dead playback ends the watch at once instead
                            # of polling a corpse to the timeout
                            if not player.isPlaying():
                                break
                            if cur > prev and cur > 1.0:
                                steady += 1
                                if steady >= 3:
                                    break
                            else:
                                steady = 0
                            prev = cur
                            wait(2.0)
                except Exception:
                    pass
            if addon.RESDLG and medinfo.pos and not addon.AUTORES and not kodi_already_seeked:
                rfrom = tl(TAG_MNU_RFROM) % (
                    fargs[0], fargs[1], fargs[2], fargs[3], fargs[4],
                )
                pbm = GUI.dlg_resume(
                    [tl(TAG_MNU_SFRBEGIN), rfrom, tl(TAG_MNU_CLOSEDLG)],
                    title=medinfo.title,
                )
                if pbm == 0: pb_set = True; medinfo.resetpos()
                elif pbm == 1: pb_set = True
                elif pbm == 2: pb_set = False
                pn_timer = 0

            if ((addon.AUTORES and medinfo.pos) or pb_set) and not kodi_already_seeked: player.seek(medinfo.pos)

            ### Buffering ...
            player.wait_buffering()

            ### Get plaing file for control ...
            if player.isPlaying(): playing_file = player.getPlayingFile()
            else: del listitem, player; return

            if addon.USENOWPLAY:
                pbt = get_pbtypes_list()
                PBM = [pbt[0], pbt[3]]

                # The template takes `%.1f` for the rating, so that slot has to
                # hold a number.  CMedInfo leaves the rating empty when the
                # played file is not a library row, and an external infopar can
                # carry it as a string: formatting it raw raises TypeError and
                # kills the playback run.
                inf = tl(TAG_DLG_NPINFO).replace('**', NewLine) % (
                    medinfo.title, medinfo.year,
                    tl(TAG_DLG_NPINFRAT), flte(medinfo.rating),
                    tl(TAG_DLG_NPINFSRC),
                    de(prefix_to_name(url_prefix)) if url_prefix
                    else tl(TAG_DLG_NPDIRL),
                    tl(TAG_DLG_NPINFPBT),
                    pbt[PTYPE - 1] if PTYPE
                    else PBM[PBMETOD - 1],
                )

                now_play(inf, medinfo.img, addon.NOWPLAYTIME, pn_timer, player.isPlaying)

            ### Keep playback control while playback ...
            while player.isPlaying():
                ### Get playback position (skip if skipping by time is ON) ...
                if wtime1 >= addon.POSUPD and not possleep:
                    ### Cancel if file name was changed ...
                    if playing_file != player.getPlayingFile(): break
                    cp_time = player.getTime()
                    cp_totime = player.getTotalTime()
                    cp_watched = medinfo.setpos(cp_time, cp_totime, addon.WPERC)
                    if cp_watched < 0:
                        cp_time = 0
                        cp_watched = 0
                    wtime1 = 0

                ### Inc. timer ...
                wait(1)
                wtime1 += 1

                ### Turn off skipping by time ...
                if wtime1 > addon.POSSLEEP: possleep = False

        ## End operations ...
        if PTYPE == 5 and playlist and cp_totime - cp_time < addon.POSUPD: player.play(playlist)

        wait(1)
        del listitem, player

        if PTYPE == 3:
            wait(1)
            if keepcontainer != LI.get_cpath(): GUI.back()

        if addon.USEWS and addon.ACSSTKN and (cp_time or cp_watched):
            from resources.lib.services import sync   # lazy: heavy sync chain
            dbx = sync.DbxSync()
            if dbx.is_authorize():
                queued = dbx.put_changes_record(
                    strmfile, cp_watched, cp_time, cp_totime,
                    strmtype == str(TAG_TYP_MOV),
                )
                if queued is not False:
                    dbx.send_watched_info()
            else:
                # A stale shared flag must not enqueue watched data for the
                # newly selected provider.
                addon.addon.setSetting('acsstkn', 'false')
            del dbx




## Playlist restoring ...
def get_pli(playlist) -> list:
    if not playlist: return []
    vid_items = LI.VidItems()
    return vid_items.get_only_nexts()


def set_pli(playlist, pli: list) -> None:
    if not pli: return
    playlist.clear()
    for itm in pli:
        playlist.add(itm)


def now_play(text: str, img=Empty, showtime: int = 5, pretime: int = 0, stop_if=None) -> None:
    GUI.Thrd(GUI.DlgNowPlayX, text, img, showtime, pretime, stop_if)


## Arguments Parsing ...
def parse_args() -> list:
    try: argv1: Any = sys.argv[1]
    except IndexError: argv1 = Empty

    try:
        argv1 = int(argv1.replace(TAG_PAR_ACTION, Empty)) if argv1 and argv1.startswith(TAG_PAR_ACTION) else Empty
    except ValueError:
        argv1 = Empty  # stale non-numeric RunScript action=
    if argv1: return [argv1]

    kwargs = get_params()
    if not kwargs: return [TAG_CND_NOACTION]
    call_strm(**kwargs)
    return [TAG_CND_PLAY]


## Get add-on params (as link) ...    
def get_params() -> dict:
    param: dict = {}
    try: paramstring = sys.argv[2]
    except IndexError: paramstring = Empty
    if len(paramstring) >= 2:
        params = sys.argv[2]
        cleanedparams = params.replace('?#', '')
        pairsofparams = cleanedparams.split('&#')
        param = {}
        for i in range(len(pairsofparams)):
            splitparams = pairsofparams[i].split('=#')
            if (len(splitparams)) == 2:
                param[splitparams[0].lstrip('?')] = splitparams[1]

    return param


## Media info class ...
class CMedInfo:

    def __init__(self, fname: str, fname2: str, stype: str) -> None:
        self.fname = fname
        self.fname2 = fname2
        try:
            self.type = int(stype)
        except (ValueError, TypeError):
            raise AddonError(f'CMedInfo: invalid media type {stype!r}')
        if self.type not in (TAG_TYP_TVS, TAG_TYP_MOV):
            raise AddonError(f'CMedInfo: unknown media type {self.type}')
        self.id = 0
        self.fid = 0
        self.w = 0
        self.pos = 0
        self.path = Empty
        self.patheps = Empty
        self.title = Empty
        self.year = Empty
        self.rating = Empty
        self.genre = Empty
        self.plot = Empty
        self.img = Empty
        self.season = Empty

        self.votes = Empty
        self.episode = Empty
        self.showtitle = Empty
        self.writer = Empty
        self.originaltitle = Empty
        self.studio = Empty
        self.mpaa = Empty
        self.director = Empty
        self.date = Empty
        # country was only set inside the found-in-library
        # loops - a missing match left the attribute undefined and the
        # infpar dict in call_strm raised AttributeError -> blanket except
        # -> simplerun (losing ALL metadata)
        self.country = Empty
        self.art: Any = Empty

        self.cast: list = []
        self.castandrole: list = []

        self.cmd_mov = (
            '{"jsonrpc": "2.0", "method": "VideoLibrary.GetMovies",'
            ' "params": { "properties": ["file", "thumbnail", "title",'
            ' "year", "rating", "genre", "plot", "country", "director",'
            ' "originaltitle", "writer", "studio", "mpaa", "votes",'
            ' "cast", "art"] },  "id": 1}'
        )
        self.cmd_tvs_tvs = (
            '{"jsonrpc": "2.0",'
            ' "method": "VideoLibrary.GetTVShows",'
            ' "params": { "properties": ["file", "genre", "year",'
            ' "studio", "mpaa"] },  "id": 1}'
        )
        self.cmd_tvs_eps = (
            '{"jsonrpc": "2.0",'
            ' "method": "VideoLibrary.GetEpisodes",'
            ' "params": { "properties": ["season", "plot", "file",'
            ' "rating", "votes", "episode", "showtitle", "writer",'
            ' "originaltitle", "director", "firstaired", "art",'
            ' "cast"], "tvshowid":%s },  "id": 1}'
        )
        self.cmd_tvs_sea = (
            '{"jsonrpc": "2.0",'
            ' "method": "VideoLibrary.GetSeasons",'
            ' "params": { "properties": ["season", "thumbnail"],'
            ' "tvshowid":%s },  "id": 1}'
        )

        self.cmd_mov_w = (
            '{"jsonrpc": "2.0",'
            ' "method": "VideoLibrary.GetMovieDetails",'
            ' "params": { "properties": ["playcount", "resume"],'
            ' "movieid":%s }, "id": 1}'
        )
        self.cmd_tvs_w = (
            '{"jsonrpc": "2.0",'
            ' "method": "VideoLibrary.GetEpisodeDetails",'
            ' "params": { "properties": ["playcount", "resume"],'
            ' "episodeid": %s }, "id": 1}'
        )

        self.cmd_set_mov = (
            '{"jsonrpc": "2.0",'
            ' "method": "VideoLibrary.SetMovieDetails",'
            ' "params": {"movieid":%s,'
            ' "resume": {"position":%s, "total":%s} }, "id": 1}'
        )
        self.cmd_set_tvs = (
            '{"jsonrpc": "2.0",'
            ' "method": "VideoLibrary.SetEpisodeDetails",'
            ' "params": {"episodeid":%s,'
            ' "resume": {"position":%s, "total":%s} }, "id": 1}'
        )

        self.cmd_set_movw = (
            '{"jsonrpc": "2.0",'
            ' "method": "VideoLibrary.SetMovieDetails",'
            ' "params": {"movieid":%s,'
            ' "playcount": %s }, "id": 1}'
        )
        self.cmd_set_tvsw = (
            '{"jsonrpc": "2.0",'
            ' "method": "VideoLibrary.SetEpisodeDetails",'
            ' "params": {"episodeid":%s,'
            ' "playcount": %s }, "id": 1}'
        )

        if self.type == TAG_TYP_TVS: self.gettvs()
        elif self.type == TAG_TYP_MOV: self.getmov()

    def getmov(self) -> None:
        self.path = DOS.join(LIB.mov, self.fname2)

        mov_list = self.js(self.cmd_mov, 'movies')
        if mov_list is not None:  # None-guard
            for mov in mov_list:
                if DOS.compath(mov['file'], self.path):
                    self.img = mov['thumbnail']
                    self.title = mov['title']
                    self.year = mov['year']
                    self.rating = mov['rating']
                    self.genre = mov['genre']
                    self.plot = mov['plot']
                    self.fid = mov['movieid']
                    self.country = mov['country']

                    self.director = mov['director']
                    self.originaltitle = mov['originaltitle']
                    self.writer = mov['writer']
                    self.studio = mov['studio']
                    self.mpaa = mov['mpaa']
                    self.votes = mov['votes']
                    self.art = mov['art']
                    cast = mov['cast']

                    for itm in cast:
                        self.cast.append(itm['name'])
                        if itm['role']: self.castandrole.append((itm['name'], itm['role']))

                    break

        mvd = self.js(self.cmd_mov_w % self.fid, 'moviedetails')
        # None-guard: js() returns None on error/missing key
        # (e.g. the library entry is not scanned yet) - degrade to defaults
        # instead of TypeError -> silent simplerun fallback.
        if isinstance(mvd, dict):
            self.w = mvd.get('playcount') or 0
            m_resume = mvd.get('resume')
            # A null or missing resume degrades to 0 for this field only; the
            # metadata read above stays.  Subscripting None throws out of the
            # model into the blanket except of call_strm, which loses ALL
            # metadata for the run.
            self.pos = m_resume.get('position', 0) if isinstance(m_resume, dict) else 0

    def gettvs(self) -> None:
        self.path = LIB.tvs(self.fname)
        self.patheps = DOS.join(self.path, self.fname2)

        tvs_list = self.js(self.cmd_tvs_tvs, 'tvshows')
        if tvs_list is not None:  # None-guard
            for tvs in tvs_list:
                if DOS.compath(tvs['file'], self.path):
                    self.id = tvs['tvshowid']
                    self.genre = tvs['genre']
                    self.year = tvs['year']
                    self.country = Empty

                    self.studio = tvs['studio']
                    self.mpaa = tvs['mpaa']

                    break

        eps_list = self.js(self.cmd_tvs_eps % (self.id), 'episodes')
        if eps_list is not None:  # None-guard
            for eps in eps_list:
                if DOS.compath(eps['file'], self.patheps):
                    self.title = eps['label']
                    self.rating = eps['rating']
                    self.plot = eps['plot']
                    self.season = eps['season']
                    self.fid = eps['episodeid']

                    self.votes = eps['votes']
                    self.episode = eps['episode']
                    self.showtitle = eps['showtitle']
                    self.writer = eps['writer']
                    self.originaltitle = eps['originaltitle']
                    self.director = eps['director']
                    self.date = eps['firstaired']
                    self.art = eps['art']
                    cast = eps['cast']

                    for itm in cast:
                        self.cast.append(itm['name'])
                        if itm['role']: self.castandrole.append((itm['name'], itm['role']))

                    break

        sea_list = self.js(self.cmd_tvs_sea % (str(self.id)), 'seasons')
        if sea_list is not None:  # None-guard
            for sea in sea_list:
                if sea['season'] == self.season: self.img = sea['thumbnail']

        epd = self.js(self.cmd_tvs_w % self.fid, 'episodedetails')

        if isinstance(epd, dict):
            self.w = epd.get('playcount') or 0
            ep_resume = epd.get('resume')
            # Same contract as the movie branch: the field degrades, the rest of
            # the info stays.
            self.pos = ep_resume.get('position', 0) if isinstance(ep_resume, dict) else 0

    def js(self, cmd: str, key: str) -> Any:
        try:
            value = json.loads(xbmc.executeJSONRPC(cmd))
        except (ValueError, TypeError):
            return None

        # a malformed response can parse to a non-dict (int,
        # list, str) - 'in' on those raises TypeError OUTSIDE the try
        if not isinstance(value, dict): return None
        res = value.get('result')
        # '{"result": null}' - 'in' on None/list would TypeError
        if not isinstance(res, dict): return None
        if key in res: return res[key]

        return None

    def setpos(self, pos, total, wperc=0) -> int:
        if self.w: return 1

        cmd = cmd2 = Empty
        if self.type == TAG_TYP_TVS: cmd = self.cmd_set_tvs; cmd2 = self.cmd_set_tvsw
        elif self.type == TAG_TYP_MOV: cmd = self.cmd_set_mov; cmd2 = self.cmd_set_movw

        # no library match (fid 0) or unknown type: nothing to mark
        if not self.fid or not cmd: return 0

        watched = 0
        original_pos, original_total = pos, total

        if addon.WCHF and wperc:
            if total > 0 and 1.0 * pos / total * 100 > wperc:
                if not _execute_mutation(cmd2 % (str(self.fid), '1')):
                    # Keep the resume position if Kodi rejected the watched
                    # mutation; never report a false watched state.
                    return 0 if self._setpos(cmd, original_pos, original_total) else -1
                pos = total = 0
                watched = 1

        resume_ok = self._setpos(cmd, pos, total)
        # A confirmed playcount is authoritative even if clearing the stale
        # resume record failed; the caller must not undo the watched flag.
        return watched if watched else (0 if resume_ok else -1)

    def _setpos(self, cmd: str, pos, total) -> bool:
        return _execute_mutation(cmd % (str(self.fid), str(pos), str(total)))

    def resetpos(self) -> None:
        self.pos = 0
        self.setpos(0, 0, 0)


class PlayersTable():

    def __init__(self, strmurl=Empty) -> None:
        self._SEP1 = TAG_PAR_TVSPACK_LSEP
        self._SEP2 = TAG_PAR_TVSPACK_SSEP + NewLine

        self._file_name = TAG_PAR_PTYPETABLE_FILE
        self._path = addon.libpath

        self.strmurl = strmurl
        self.p_table: list = []
        self.load_table()

    def get_p_type(self) -> int:
        if not self.strmurl: return -2
        if not self.p_table: return -1
        # longest prefix wins: a generic plug must not shadow a
        # more specific one listed after it
        best, bestlen = -1, -1
        for plug, num in self.p_table:
            ptype = _coerce_playback_type(num)
            if ptype and self.strmurl.startswith(plug) and len(plug) > bestlen:
                best, bestlen = ptype, len(plug)
        return best

    def set_p_type(self, plug: str, ptype) -> int:
        normalized = _coerce_playback_type(ptype)
        if not normalized:
            return TAG_ERR_INCPBTYPE
        old_table = [list(rec) for rec in self.p_table]
        new_type = True
        for idx, rec in enumerate(self.p_table):
            if rec[0] == plug:
                self.p_table[idx][1] = str(normalized)
                new_type = False
                break

        if new_type:
            self.p_table.append([plug, str(normalized)])
        if self.save_table() == -1:
            self.p_table = old_table
            return -1
        return 0

    def remove_p_type(self, plug: str) -> int:
        old_table = [list(rec) for rec in self.p_table]
        for idx, rec in enumerate(self.p_table):
            if rec[0] == plug:
                self.p_table.pop(idx)
                if self.save_table() == -1:
                    self.p_table = old_table
                    return -1
                return 0
        return 0

    def load_table(self) -> None:
        unpack = DOS.file(self._file_name, self._path, f_type=FRead)
        self.p_table = []
        if isinstance(unpack, int) or not unpack: return
        if persistence.has_document_header(unpack):
            try:
                decoded = persistence.decode_document(unpack, 'PTTABLE', frozenset((1,)))
                payload = decoded[1] if decoded is not None else None
                if not isinstance(payload, dict) or not isinstance(payload.get('rows'), list):
                    return
                for row in payload['rows']:
                    if (isinstance(row, list) and len(row) == 2
                            and isinstance(row[0], str) and row[0]
                            and _coerce_playback_type(row[1])):
                        self.p_table.append([row[0], str(row[1])])
                return
            except persistence.PersistenceFormatError:
                return
        # Keep only complete records with a valid playback type.  The
        # selector indexes pbt[PTYPE - 1], so values outside this range
        # must never survive a hand-edited/corrupt pttable.
        import resources.lib.common as common
        payload = common._parse_legacy_pttable(unpack)
        if payload['rows']:
            self.p_table = payload['rows']
            common.convert_state('PTTABLE', 1, payload,
                                 self._file_name, self._path)

    def save_table(self) -> int:
        try:
            rows = []
            for row in self.p_table:
                if (not isinstance(row, (list, tuple)) or len(row) != 2
                        or not isinstance(row[0], str) or not row[0]
                        or not _coerce_playback_type(row[1])):
                    return -1
                rows.append([row[0], str(row[1])])
            pack = persistence.encode_document('PTTABLE', 1, {'rows': rows})
        except (TypeError, ValueError, persistence.PersistenceFormatError):
            return -1
        return -1 if DOS.file(self._file_name, self._path, pack, FWrite) == -1 else 0

    def getall(self) -> tuple:
        if self.p_table: return [rec[0] for rec in self.p_table], [rec[1] for rec in self.p_table]
        else: return Empty, Empty


## Get source add-on name (URL prefix) ...
def get_url_prefix(strmurl: str) -> str:
    prefix = Empty
    PPREFIX = 'plugin://'
    if strmurl.startswith(PPREFIX):
        tmp_url = strmurl.replace(PPREFIX, Empty)
        fidx = tmp_url.find('/')
        if fidx > 0: prefix = PPREFIX + tmp_url[:fidx + 1]

    return prefix


def prefix_to_name(url_prefix: str) -> str:
    turl = url_prefix
    turl = turl.replace('plugin://plugin.', Empty)
    turl = turl.replace('video.', Empty)
    turl = turl.replace('/', Empty)
    turl = turl.replace('.', Space)
    turl = set_cap_all(turl)
    return turl

