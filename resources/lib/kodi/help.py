# resources/lib/kodi/help.py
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
########## HLP:

### Import modules ...
from resources.lib.constants import (
    FRead, TAG_LNG_ID, TAG_PAG_HELPXML, TAG_PAR_HELPFILE, TAG_PAR_HELPPATH,
    TAG_PAR_SCRIPT_ID, TAG_TTL_HELP,
)
from resources.lib.kodi.un import addon, decolor, tl
import resources.lib.kodi.gui as GUI
import resources.lib.repositories.dos as DOS
import xbmc


##### Show help ...
class ShowHelp(GUI.CAltDTmpl):
    def __init__(self) -> None:
        help_dir = DOS.join(addon.path, *TAG_PAR_HELPPATH)
        lang = tl(TAG_LNG_ID)
        # Kodi returns "RU"/"EN"/"ES" via strings.po, but files are lower-case (help.ru).
        # DOS.exists is case-insensitive on Windows but xbmcvfs.File may be case-sensitive
        # on some platforms (Linux/LibreELEC). Try both cases and fallback to English.
        candidates: list[str] = []
        if lang and lang != str(TAG_LNG_ID):
            candidates.append(TAG_PAR_HELPFILE + lang)
            low = lang.lower()
            if low != lang:
                candidates.append(TAG_PAR_HELPFILE + low)
        # always try English as fallback, plus lower-case ru for safety
        for fb in (TAG_PAR_HELPFILE + "en", TAG_PAR_HELPFILE + "ru", TAG_PAR_HELPFILE + "es"):
            if fb not in candidates:
                candidates.append(fb)

        help_text: str | int = -1
        tried: list[str] = []
        for cand in candidates:
            tried.append(cand)
            txt = DOS.file(cand, help_dir, f_type=FRead)
            if isinstance(txt, str) and txt:
                # strip UTF-8 BOM if present
                if txt.startswith("\ufeff"):
                    txt = txt.lstrip("\ufeff")
                if txt.strip():
                    help_text = txt
                    break
                else:
                    xbmc.log(f"[{TAG_PAR_SCRIPT_ID}][help] file '{cand}' empty after strip", xbmc.LOGWARNING)
            elif txt == -1:
                continue
            else:
                xbmc.log(f"[{TAG_PAR_SCRIPT_ID}][help] file '{cand}' unexpected type {type(txt)}", xbmc.LOGWARNING)

        if help_text == -1 or not isinstance(help_text, str):
            xbmc.log(f"[{TAG_PAR_SCRIPT_ID}][help] all candidates failed {tried} -> using fallback message", xbmc.LOGWARNING)
            help_text = (
                "Help file not found.\nTried: " + ", ".join(tried)
                + f"\nhelp_dir={help_dir}\naddon.path={addon.path}\nlang={lang!r}"
            )

        self.help_text = help_text

        self.tblen = 300
        self.tbpos = 0

        GUI.CAltDTmpl.__init__(self, xml_file=TAG_PAG_HELPXML)

    def onInit(self, xml) -> None:
        # decolor expects str; guard against -1/int from failed read (should not happen after __init__ fallback)
        text = self.help_text if isinstance(self.help_text, str) else str(self.help_text)
        try:
            rendered = decolor(text)
        except Exception as e:
            xbmc.log(f"[{TAG_PAR_SCRIPT_ID}][help] decolor failed: {e} help_text preview={text[:200]!r}", xbmc.LOGWARNING)
            rendered = text
        xml.getControl(100).setLabel(tl(TAG_TTL_HELP))
        try:
            xml.getControl(200).setText(rendered)
        except Exception as e:
            xbmc.log(f"[{TAG_PAR_SCRIPT_ID}][help] setText failed: {e}", xbmc.LOGERROR)
            raise

    def onClick(self, control_id, xml) -> None:
        if control_id == 150: xml.stop()

    def onAction(self, action, xml) -> None:
        act_id = action.getId()
        if act_id == 105 and self.tbpos < self.tblen:
            self.tbpos += 1; xml.getControl(200).scroll(self.tbpos)
        if act_id == 104 and self.tbpos > 0:
            self.tbpos -= 1; xml.getControl(200).scroll(self.tbpos)

        xml.re_action(action)

