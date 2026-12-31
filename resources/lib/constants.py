# resources/lib/constants.py
from __future__ import annotations
#
#     Copyright (C) 2011-2014 Martijn Kaijser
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
# Merged constants module: string constants and TAG_* ids (the old
# resources/lib/ext/base/const.py and tags.py are merged here).
########## CONST:

### Import modules ...
from typing import Literal

### Constants ...
# Windows path separator ('\\') and Unix path separator ('/').  The NAMES
# look inverted (BACKSLASH is the Windows one); the VALUES are load-bearing:
# dos.join, dropboxapi and the exists() probes all depend on them.
BACKSLASH              = '\\'
FORWARDSLASH           = '/'
NewLine                = '\n'
CR                     = '\r'
STRM                   = '.strm'
FWrite: Literal['w']   = 'w'
FAppend: Literal['a']  = 'a'
FRead: Literal['r']    = 'r'
Empty                  = ''
Space                  = ' '
Dot                    = '.'
Colon                  = ':'
Dash                   = '-'

########## DEFINE TAGS:


#### System param's ...

### Library folder name ...
TAG_PAR_LIB_FOLDER          = 'LIB'

### TMP folders names ...
TAG_PAR_TMP                 = 'TMP'
TAG_PAR_TMPA                = 'TMPA'

### Addon ...
TAG_PAR_SCRIPT_ID           = 'context.addtolib'
ADDON_VERSION               = '2.0.0'
TAG_PAR_COLORS_FILE         = 'colors'

### Addon folders ...
TAG_PAR_RESFOLDER           = 'resources'
TAG_PAR_BSFOLDER            = 'bs'
TAG_PAR_SKINSFOLDER         = (TAG_PAR_RESFOLDER, 'skins')

TAG_PAR_SPLASH_FILE         = (TAG_PAR_RESFOLDER, TAG_PAR_BSFOLDER, 'splash.mp4')

### Dropbox API ...
TAG_PAR_DROPBOX_LF          = 'synclock'
TAG_PAR_DROPBOX_LCODE       = 'XX000000'
TAG_PAR_DROPBOX_SYNC_FILE   = 'vdbsync'
TAG_PAR_DROPBOX_SYNC_T_FILE = 'vdbsync.tmp'
TAG_PAR_DROPBOX_LI_FILE     = 'libimg'
TAG_PAR_DROPBOX_LI_T_FILE   = 'libimg.tmp'
TAG_PAR_DROPBOX_LI_S_FILE   = 'libimg.sync'
TAG_PAR_DROPBOX_CORR_FILE   = 'corruption'
TAG_PAR_DROPBOX_UID_FILE    = 'uid'
### Format 4: the index and the packs.  The index is the baseline both
### boxes agree on, and the packs hold the library by directory.
TAG_PAR_FORMAT4_FILE        = 'format4'
TAG_PAR_INDEX4_FILE         = 'index4.base'
### The cloud index this box last read, with the remote revision it had.  The
### next run reads it from the profile instead of downloading the whole
### document (165 KB in the live library) when the cloud copy did not change.
TAG_PAR_INDEX4_CACHE        = 'index4.cloud'
TAG_PAR_INDEX4_REV          = 'index4.rev'
TAG_PAR_PACKS_DIR           = 'packs'
SYNC_FORMAT_VERSION_4       = '4'
# Sync outcome modes.  They live here so the format-4 module can use them
# without importing sync.py (which would be an import cycle).
STYPE_NO_SYNC               = 0
STYPE_UPLOAD                = 1
STYPE_DOWNLOAD              = 2
STYPE_MERGED                = 3
STYPE_UPLOAD_FULL           = 11
STYPE_DOWNLOAD_FULL         = 22
TAG_PAR_DROPBOX_SYNC_T_DIR  = 'SYNC_TMP'
TAG_PAR_DROPBOX_PATH        = (TAG_PAR_RESFOLDER, 'lib', 'dropbox')
TAG_PAR_DBXACCESSTOKEN_FILE = 'dropbox_access_token'
TAG_PAR_DROPBOX_LISEPREC    = '\n'
TAG_PAR_DROPBOX_LISEPTM     = '<**DBXTM**>'
TAG_PAR_DROPBOX_MSGSEP      = '#'
# Server-suggested Retry-After is honored only up to this ceiling.  Taken
# verbatim it can be minutes per attempt, and the compare/upload loops call
# it once per file: the sync then held its locks, showed 0% and looked hung
# while it politely slept through the throttle.
MAX_RETRY_AFTER             = 30.0

# How long a container jump is given before the fallback mechanism is
# tried: Container.Update is swallowed when the addon just closed one of
# its own dialogs, and the fallback (ActivateWindow) does not depend on
# the current window.
GO_TARGET_GRACE             = 2.0

# Dropbox app key (API v2 PKCE public client - no client secret exists).
# No key is compiled in: the user's own App key comes from the settings
# (DBXAPPKEY, BYOK).  A box that is already linked keeps the key its
# stored token was issued to, so the move to BYOK needs no re-auth.
TAG_PAR_DBXAPPKEY           = ''

### Google Drive API (device flow).  The OAuth client is the user's own:
### there is no compiled client in the add-on, so its secret never ships
### in the source.  Both values are set in the settings (GDCLIENTID /
### GDCLIENTSECRET); empty means Google Drive cannot be authorized.
TAG_PAR_GDCLIENTID          = ''
TAG_PAR_GDCLIENTSECRET      = ''
TAG_PAR_GDACCESSTOKEN_FILE  = 'gdrive_access_token'

# Google Drive authorization dialog strings (device flow).
TAG_DLG_GDXP1               = 30223
TAG_DLG_GDXP2               = 30224
TAG_DLG_GDXP3               = 30225
TAG_DLG_GDXP4               = 30227
TAG_DLG_GDWAIT              = 30228
TAG_TTL_GDTTL               = 30226

# Auth-method choice (dlg_dropbox page 0): phone via LAN relay or manual entry
TAG_DLG_AUTHTITLE           = 30229
TAG_DLG_AUTHRELAY           = 30230
TAG_DLG_AUTHMANUAL          = 30231

# Merge-conflict dialog (two-way sync): heading carries %s path,
# options keep-mine / keep-theirs / skip-all (abort, nothing applied)
TAG_DLG_MERGEC_HEAD         = 30968
TAG_DLG_MERGEC_MINE         = 30969
TAG_DLG_MERGEC_THEIRS       = 30970
TAG_DLG_MERGEC_SKIP         = 30971

# Localized playback option labels and service messages.
TAG_PAR_PBMETHOD_PREDEFINED = 30972
TAG_PAR_PBMETHOD_CLASSIC    = 30973
TAG_PAR_PBMETHOD_ALTERNATE  = 30974
TAG_TTL_SERVICE_START       = 30975
TAG_TTL_SERVICE_END         = 30976
TAG_TTL_SERVICE_EMERGENCY   = 30977
TAG_TTL_SERVICE_ERROR       = 30978
TAG_TTL_SERVICE_BACKUP      = 30979
TAG_TTL_SERVICE_SCAN        = 30980
TAG_TTL_SERVICE_SYNC        = 30981
TAG_TTL_SERVICE_DISABLED    = 30983

# Sync provider selector (settings.xml `syncprovider` integer option value).
SYNC_PROVIDER_GOOGLE        = 0
SYNC_PROVIDER_DROPBOX       = 1


### Addon work files ...
TAG_PAR_TVSPACK_FILE        = 'tvs.pack'
TAG_PAR_TVSRAWFILE          = 'tvs.eraw'
TAG_PAR_STL_FILE            = 'linktable'
TAG_PAR_FSET_FILE           = 'fset'
TAG_PAR_PTYPETABLE_FILE     = 'pttable'
# the sources that were reported as silent - a source is reported once,
# until it answers again
TAG_PAR_EMPTY_TOLD          = 'empty_told'

### Backup portability placeholder (replaces the library root LIB.lib inside
### backup archives; restored to the current system's LIB.lib on restore) ...
TAG_PAR_LIBPLACEHOLDER      = '@LIB@'

### Members of a library archive that are not library files.  The provider
### table lives at the root of `libpath`, not in `LIB`, so the walk of the
### library never sees it; the settings and the watched-state document are
### not library data either.  They are carried under one directory of the
### archive, so unpacking never writes them into the library.
TAG_PAR_ATL_DIR             = '_atl'
TAG_PAR_SETTINGS_FILE       = 'settings.json'
### Staging for reading one member of an archive: the archive may live on a
### VFS path, and the document is applied from a local file.
TAG_PAR_MEMBER_TMP          = 'MEMBER'
TAG_PAR_WS_RESTORE_FILE     = 'watchsync.restore'
### Adds the user asked for while the library was busy (a scan, a sync or an
### update held the run guard).  The service applies them when it is free.
TAG_PAR_PENDING_FILE        = 'pending_tasks'
### Settings that are secrets: never written into an archive.  The tokens
### are not settings (they are profile files) and the Dropbox app key is a
### public identifier, so only the Google client secret is listed here.
TAG_PAR_SECRET_SETTINGS     = ('GDCLIENTSECRET',)
### Settings the code writes, not the user: the service state and the
### "a token is stored" flag of the settings screen.  A restored `true`
### would claim a state this box does not have, so they stay out of the
### document and are re-asserted by the runs themselves.
TAG_PAR_RUNTIME_SETTINGS    = ('srvstatus', 'srvstatusv', 'acsstkn')

### Addon work files (tmp) ...
TAG_PAR_TVSUPD_FILE         = 'tvsupd'
TAG_PAR_TVSUPDNOW_FILE      = 'updnow'
TAG_PAR_STRARTF             = 'lock_started'
TAG_PAR_STRARTF_OWNER       = 'lock_started.owner'
TAG_PAR_LAACTT              = 'laactt'
TAG_PAR_WS_FILE             = 'watchsync'
TAG_PAR_WS_TMP_FILE         = 'watchsync.tmp'
### The scraped card of every show and movie (title, plot, art, ids), written by the box
### whose library is scraped and applied by the others.  A show is matched by
### its folder name; the card is what lets the boxes agree on WHICH series it
### is (two "Квантовый скачок" of 1989 and 2022 look the same by name).
TAG_PAR_SHOWMETA_FILE       = 'showmeta'
### This box's own memory of the watched state it last saw: identity ->
### (watched, dateadded of the row).  Machine-local on purpose - it is what
### proves that a flag changed on THIS box since the last run, and a rebuilt
### library (new dateadded) is told apart from a user's click by the same row
### stamp.  It never travels: the boxes share the document, not their rows.
TAG_PAR_WATCH_BASE_FILE     = 'watch.base'
### Watched-state changes Kodi announced (identity, watched, dateadded, the
### moment of the click).  The service records them, the sync consumes them and
### drops what a finished run has used.  Machine-local, never uploaded.
TAG_PAR_WATCH_PENDING_FILE  = 'watch.pending'
### A library change waiting for a sync: the time of the last change.  The
### service's sync action runs once after the library has been quiet for
### `srv.SYNC_REQUEST_QUIET_SEC`, so adding a series season by season is one
### sync and not one run per season.
TAG_PAR_SYNCREQ_FILE        = 'syncreq'
### The moment a sync run actually finished.  A run that was REFUSED (no
### connection, the cloud lock held by another box) never writes it, so the
### change request above stays pending until the work is really done.
TAG_PAR_SYNCDONE_FILE       = 'syncdone'
### Content hashes of the library files from the previous runs, keyed by
### size and mtime - the local scan is the biggest phase of a sync.
TAG_PAR_DIGESTCACHE_FILE    = 'digestcache'

### Video extensions ...
TAG_PAR_VIDEOSEXT           = (
    '.avi', '.mpeg', '.wmv', '.asf', '.flv', '.mkv', '.mka', '.mp4',
    '.m4a', '.aac', '.ogg', '.ogm', '.ram', '.rm', '.rv', '.ra',
    '.rmvb', '.3gp',
)

### Backup files template (credential files are NEVER backed up:
### refresh tokens stay on the box that owns them, see R-8) ...
TAG_PAR_SYSFLSTMPL          = (
    '.strm', TAG_PAR_TVSPACK_FILE, TAG_PAR_TVSRAWFILE,
    TAG_PAR_STL_FILE, TAG_PAR_FSET_FILE, TAG_PAR_PTYPETABLE_FILE,
    TAG_PAR_TVSUPD_FILE, TAG_PAR_TVSUPDNOW_FILE, TAG_PAR_STRARTF,
    TAG_PAR_DROPBOX_SYNC_FILE,
)
TAG_PAR_DROPBOX_TMPL        = ('.strm', TAG_PAR_TVSPACK_FILE, TAG_PAR_TVSRAWFILE, TAG_PAR_STL_FILE)

### Default tmpl ...
TAG_PAR_TVSDEFSEASON        = '01'
TAG_PAR_SETDEF              = 'Default'
TAG_PAR_MNUCOLORFORMAT      = '[COLOR %s]%s[/COLOR]'
TAG_PAR_COLORTAG            = '##COLOR##'
TAG_PAR_LNPAGE              = '  -  (%s/%s)'
TAG_PAR_LNSEP               = ' > '
TAG_PAR_TTLQ                = '%s  ( %s ):'

### Zip ...
TAG_PAR_ZIPCN               = 'CN'
TAG_PAR_ZIPST               = 'atl.backup.'
TAG_PAR_ZIPTMPL             = TAG_PAR_ZIPST + '%s.%s.'+ TAG_PAR_ZIPCN + '.zip'
# Year the YY-MM-DD backup-name format appeared (the Kodi 21 port); anything
# older could only be written by 1.0.16 in DD-MM-YY order (parse_backupname).
TAG_PAR_PORTYEAR            = 2026
# How many times a silent update retries a folder source link before
# declaring it dead (a slow server may just be late) and moving on.
TAG_PAR_LNKRETRY            = 3
# How many sources the report about the empty ones names.  The message
# box of the custom skin holds about five lines - the headline and the
# hint take two of them, a longer list is cut off at the top.
TAG_PAR_SRCMISSING_MAX      = 3

### XML
TAG_PAR_XMLW_SELDLG         = 'XDialogSelect.xml'
TAG_PAR_XMLW_SELDLGSUB      = 'XDialogSelectSub.xml'
TAG_PAR_XMLW_OKDLG          = 'XDialogOk.xml'
TAG_PAR_XMLW_YESNODLG       = 'XDialogYesNo.xml'
TAG_PAR_XMLW_RESUMEDLG      = 'XDialogResume.xml'
TAG_PAR_XMLW_NOWPLAYDLG     = 'XDialogNowPlay.xml'
TAG_PAR_XMLW_DROPBOX        = 'Dropbox.xml'
TAG_PAR_XMLW_GDRIVE         = 'GDrive.xml'

### Help ...
TAG_PAG_HELPXML             = 'DialogHelp.xml'
TAG_PAR_HELPFILE            = 'help.'
TAG_PAR_HELPPATH            = (TAG_PAR_RESFOLDER, 'help')

### Time ...
TAG_PAR_TIMENUMFORMAT       = '{:0>2}'
TAG_PAR_TIMESEP             = ':'

### URL ...
TAG_PAR_CALLURLTMPL         = 'plugin://%s//?#strmtype=#%s&#strmfile=#%s&#strmurl=#'
TAG_PAR_REPFN               = '%s'
TAG_PAR_ACTION              = 'action='
TAG_PAR_IGNOREST            = 'ignorestarted'

### tvs.pack separators ...
TAG_PAR_TVSPACK_LSEP        = '<**LSTSEP**>'
TAG_PAR_TVSPACK_SSEP        = '<**SRCSEP**>'
TAG_PAR_TVSPACK_FSEP        = '<**FRCSEP**>'
TAG_PAR_TVSPACK_ESEP        = '<**EPSSEP**>'
TAG_PAR_TVSPACK_PSEP        = '<**PRTSEP**>'

TAG_PAR_TVSPACK_VERSEP      = '<**VERSIONSEP**>'
TAG_PAR_TVSPACK_VERSION     = '10015'
TAG_PAR_TVSPACK_CURRENT_VERSION = '10017'

### Containers starts with ...
TAG_CON_STARTSW_EXT         =  'plugin:'
TAG_CON_STARTSW_VID         =  'videodb:'
TAG_CON_STARTSW_PVD         =  'playlistvideo:'


#### Const Tags ...

### Default ...
DEFAULT                 = 10000

### Types ...
TAG_TYP_ALL             = 10001
TAG_TYP_MOV             = 10002
TAG_TYP_TVS             = 10003
TAG_TYP_SRC             = 10004
TAG_TYP_FOLDER          = 10005
TAG_TYP_PREFILE         = 10006
TAG_TYP_FILE            = 10007

### Containers ...
TAG_CON_LOCAL           = 10071
TAG_CON_EXT             = 10072
TAG_CON_VID             = 10073
TAG_CON_PVD             = 10074

### Condidions ...
TAG_CND_FOUND           = 10075
TAG_CND_NOTFOUND        = 10076
TAG_CND_LISTEMPTY       = 10077
TAG_CND_NEWSRC          = 10078
TAG_CND_OLDSRC          = 10079
TAG_CND_NOUPD           = 10080
TAG_CND_NEWFRC          = 10081
TAG_CND_OLDFRC          = 10082
TAG_CND_UPDPRC          = 10083
TAG_CND_NOUPDPRC        = 10084
TAG_CND_NOGL            = 10085
TAG_CND_NOACTION        = 10086
TAG_CND_PLAY            = 10087
TAG_CND_DBXNOAUTH       = 10088
TAG_CND_NOTISMOV        = 10089
TAG_CND_ISMOV           = 10090

### Free actions ...
TAG_ACT_LPRESET         = 10200
TAG_ACT_SHADOWUPD       = 10201
TAG_ACT_DONOTHING       = 10202
TAG_ACT_CHCOLOR         = 10203
TAG_ACT_RENAMER         = 10204
TAG_ACT_BACKUP          = 10205
TAG_ACT_REMBACK         = 10206
TAG_ACT_RESTBACK        = 10207
TAG_ACT_RESETTBU        = 10208
TAG_ACT_AUTOBACKUP      = 10209
TAG_ACT_RESKIN          = 10210
TAG_ACT_DBXCONNECT      = 10211
TAG_ACT_DBXDISCONNECT   = 10212
TAG_ACT_SYNC            = 10213
TAG_ACT_WATCHSYNC       = 10214
TAG_ACT_STOPSRV         = 10215
TAG_ACT_STARTSRV        = 10216
TAG_ACT_WMARK           = 10217
TAG_ACT_PENDING         = 10218
# CAction sentinel: constructor args after it are ignored on
# service startup (timer-gated runs still check them)
TAG_ACT_SKIP_ON_STARTUP = 999


#### Strings Tags ...

### Language ...
TAG_LNG_ID              = 30000

### Menue ...
TAG_MNU_MOV             = 30001
TAG_MNU_TVS             = 30002
TAG_MNU_TVSU            = 30003
TAG_MNU_OPEN            = 30004
TAG_MNU_RESCAN          = 30005
TAG_MNU_REMSRC          = 30006
TAG_MNU_RESTORE         = 30007
TAG_MNU_DELETE          = 30008
TAG_MNU_VIDLIBU         = 30009
TAG_MNU_CHKNEW          = 30010
TAG_MNU_JOIN            = 30011
TAG_MNU_TVSREN          = 30012
TAG_MNU_SRCREN          = 30013
TAG_MNU_UPDMAN          = 30014
TAG_MNU_ADDEXIST        = 30015
TAG_MNU_ADDNEW          = 30016
TAG_MNU_SM              = 30017
TAG_MNU_SHOWALL         = 30018
TAG_MNU_SRCMAN          = 30019
TAG_MNU_TVSMAN          = 30020
TAG_MNU_QR              = 30021
TAG_MNU_QL              = 30022
TAG_MNU_NEW             = 30023
TAG_MNU_ADDFOL          = 30024
TAG_MNU_SRE             = 30025
TAG_MNU_UPDFOL          = 30026
TAG_MNU_VIDLIBCLN       = 30027
TAG_MNU_REBSTL          = 30029
TAG_MNU_DEFNMMOV        = 30030
TAG_MNU_NEWNMMOV        = 30031
TAG_MNU_ATVSNM          = 30032
TAG_MNU_ATVSNUMT        = 30033
TAG_MNU_DEFNM           = 30035
TAG_MNU_SEQNUM          = 30036
TAG_MNU_SEANUM          = 30037
TAG_MNU_STARTADD        = 30038
TAG_MNU_ATVS            = 30039
TAG_MNU_ATVSSERT        = 30040
TAG_MNU_SERDEF          = 30041
TAG_MNU_SERTPL          = 30042
TAG_MNU_SEASON          = 30043
TAG_MNU_RFROM           = 30044
TAG_MNU_SFRBEGIN        = 30045
TAG_MNU_ADVADD          = 30046
TAG_MNU_CHKNEWGL        = 30047
TAG_MNU_RESTOREALL      = 30048
TAG_MNU_SMM             = 30049
TAG_MNU_RAWADD          = 30050
TAG_MNU_BRWSREN         = 30051
TAG_MNU_CONTUPD         = 30052
TAG_MNU_RESCANALLS      = 30053
TAG_MNU_RESCANFULL      = 30054
TAG_MNU_YES             = 30055
TAG_MNU_NO              = 30056
TAG_MNU_CLOSEDLG        = 30057
TAG_MNU_ADVLSORT        = 30058
TAG_MNU_ADVLSORTDOWN    = 30059
TAG_MNU_ADVLSORTUP      = 30060
TAG_MNU_EPSLISTCORR     = 30061
TAG_MNU_NUMBCORR        = 30062
TAG_MNU_PBTYPES         = 30063
TAG_MNU_DBSYNC          = 30064
TAG_MNU_DELMOV          = 30065
TAG_MNU_DELTVS          = 30066
TAG_MNU_REMARKALL       = 30067
TAG_MNU_TVSSTALN        = 30068
TAG_MNU_FOLDMODE        = 30069

### Static mnu ...
TAG_MNU_MORE            = 30090
TAG_MNU_BACKMAIN        = 30091
TAG_MNU_OK              = 30092
TAG_MNU_HELP            = 30096
TAG_MNU_SET             = 30097
TAG_MNU_BACK            = 30098
TAG_MNU_CANCEL          = 30099

### Confirms ...
TAG_CFR_RESCAN          = 30071
TAG_CFR_REMSRC          = 30072
TAG_CFR_RESTORE         = 30073
TAG_CFR_DELETE          = 30074
TAG_CFR_TVSREN          = 30075
TAG_CFR_JOIN            = 30076
TAG_CFR_CLEANVL         = 30077
TAG_CFR_DEFNM           = 30078
TAG_CFR_RESTOREALL      = 30079
TAG_CFR_RESCANALLS      = 30080
TAG_CFR_RESCANFULL      = 30081
TAG_CFR_RENAMER         = 30082
TAG_CFR_UNLOCK          = 30083
TAG_CFR_REMBACK         = 30084
TAG_CFR_RESTBACK        = 30085
TAG_CFR_EXCLPLUG        = 30086

### Dialogs messages ...
TAG_DLG_INNM            = 30103
TAG_DLG_INSE            = 30104
TAG_DLG_NUMSKIP         = 30105
TAG_DLG_PBT1            = 30107
TAG_DLG_PBT2            = 30108
TAG_DLG_PBTAD1          = 30109
TAG_DLG_PBTAD2          = 30110
TAG_DLG_PBTADTIMEO      = 30111
TAG_DLG_PBTADTCLAS      = 30112
TAG_DLG_PBTADTISP       = 30113
TAG_DLG_PBTADTFOLD      = 30114
TAG_DLG_PBTT1           = 30115
TAG_DLG_PBTT2           = 30116
TAG_DLG_PBTT3           = 30117
TAG_DLG_PBTT4           = 30118
TAG_DLG_PBTT5           = 30119
TAG_DLG_PBTALT          = 30120
TAG_DLG_PBTREM          = 30121
TAG_DLG_NPINFO          = 30122
TAG_DLG_NPINFRAT        = 30123
TAG_DLG_NPINFSRC        = 30124
TAG_DLG_NPINFPBT        = 30125
TAG_DLG_NPDIRL          = 30126
TAG_DLG_PBTTRAN         = 30127
TAG_DLG_PBTTRANI        = 30128
TAG_DLG_DBXP1           = 30129
TAG_DLG_DBXP2           = 30130
TAG_DLG_DBXP3           = 30131
TAG_DLG_DBXP4           = 30132
TAG_DLG_DBXP5           = 30133
TAG_DLG_DBXPEC          = 30134
TAG_DLG_DBXPRGSMSGS     = 30135
TAG_DLG_CORR1           = 30136
TAG_DLG_CORR2           = 30137
TAG_DLG_CORR3           = 30138
TAG_DLG_CORR_FORCE      = 30139
TAG_DLG_CORR_UNL        = 30140
TAG_DLG_MOVIEDEL        = 30141
TAG_DLG_TVSDEL          = 30142
TAG_DLG_SCLNDB          = 30143
TAG_DLG_SREMEF          = 30144
TAG_DLG_LOCKSYQ         = 30145
TAG_DLG_RENM            = 30146
TAG_DLG_CURRTVS         = 30147
TAG_DLG_EXCLADDON       = 30148

### Titles ...
TAG_TTL_NM              = 30150
TAG_TTL_ENTNAME         = 30151
TAG_TTL_CHSNAME         = 30152
TAG_TTL_ADDTVS          = 30153
TAG_TTL_NEWEPS          = 30154
TAG_TTL_EXITVS          = 30155
TAG_TTL_CHKUPD          = 30156
TAG_TTL_ENTNAMEM        = 30158
TAG_TTL_ADVADD          = 30159
TAG_TTL_RESTOREALL      = 30160
TAG_TTL_CHKUPDGL        = 30161
TAG_TTL_BRWSREN         = 30164
TAG_TTL_BRWSRENEP       = 30165
TAG_TTL_COLORIZE        = 30166
TAG_TTL_BACKUP          = 30168
TAG_TTL_RESTBACK        = 30169
TAG_TTL_RESTLIB         = 30170
TAG_TTL_RESTRL          = 30171
TAG_TTL_RESTUL          = 30172
TAG_TTL_RESTCHK         = 30173
TAG_TTL_BCKNM           = 30174
TAG_TTL_RESTAT          = 30175
TAG_TTL_RESTATC         = 30176
TAG_TTL_RESTRTMP        = 30177
TAG_TTL_PACK            = 30178
TAG_TTL_REMOLDBCK       = 30179
TAG_TTL_CLRERRDT        = 30180
TAG_TTL_CLRERRD         = 30181
TAG_TTL_HELP            = 30182
TAG_TTL_MAINMNU         = 30183
TAG_TTL_RESKIN          = 30184
TAG_TTL_RAWADDEPS       = 30185
TAG_TTL_SYNCAUTO        = 30186
# 30187 / 30188 ("Forced uploading", "Forced downloading") are gone: the
# direction of a sync is decided by what each side holds, not by a menu tap -
# a tap that meant "send my changes" deleted the other box's library when the
# cloud was not empty.
TAG_TTL_SYNCUNLOCK      = 30189
TAG_TTL_SYNCSENDCH      = 30190
# Publish the index from the local tree.
TAG_TTL_SYNCPREP         = 30233
TAG_TTL_DBXTTL          = 30191
TAG_TTL_DBXOK           = 30192
TAG_TTL_DBXCANCEL       = 30193
TAG_TTL_DBXKEYB         = 30195
TAG_TTL_DBXOPEN         = 30197
TAG_TTL_SVIDDB          = 30198
TAG_TTL_SWS             = 30199
TAG_TTL_LOCKSY          = 30200


### Set ...
TAG_SET_RENAMER         = 30436

### Ok messages ...
TAG_ERR_OK              = 30301
TAG_ERR_OK_MOVADD       = 30302
TAG_ERR_OK_TVSADD       = 30303
TAG_ERR_OK_TVSUPD       = 30304
TAG_ERR_OK_RESCAN       = 30305
TAG_ERR_OK_RESTOR       = 30306
TAG_ERR_OK_REMSRC       = 30307
TAG_ERR_OK_DELETE       = 30308
TAG_ERR_OK_CHKNEW       = 30309
TAG_ERR_OK_TVSREN       = 30310
TAG_ERR_OK_SRCREN       = 30311
TAG_ERR_OK_JOIN         = 30312
TAG_ERR_OK_ADDFOL       = 30313
TAG_ERR_OK_UPDFOL       = 30314
TAG_ERR_OK_SETUPD       = 30315
TAG_ERR_OK_REBSTL       = 30317
TAG_ERR_OK_RESTOREALL   = 30318
TAG_ERR_OK_BRWSREN      = 30319
TAG_ERR_OK_NEWFRC       = 30320
TAG_ERR_OK_RESCANALLS   = 30321
TAG_ERR_OK_RESCANFULL   = 30322
TAG_ERR_OK_RENAMER      = 30323
TAG_ERR_OK_BACKUP       = 30324
TAG_ERR_OK_REMBACK      = 30325
TAG_ERR_OK_RESTBACK     = 30326
TAG_ERR_OK_NOBACK       = 30327
TAG_ERR_OK_DBXSMAC      = 30328
TAG_ERR_OK_DBXSMDL      = 30329
TAG_ERR_OK_DBXSMUP      = 30330
TAG_ERR_OK_DBXWSMAC     = 30331
TAG_ERR_OK_DBXWSMDL     = 30332
TAG_ERR_OK_DBXWSMUP     = 30333
TAG_ERR_OK_SYNCUNLOCK   = 30334
TAG_ERR_OK_MTVSDEL      = 30335
TAG_ERR_OK_SYNCLOCK     = 30336
TAG_ERR_OK_EPSREM       = 30337
TAG_ERR_OK_EXCLUPLUG    = 30338
TAG_ERR_OK_DBXSMMG      = 30339
# The sync finished, but the other box still writes to the frozen legacy
# area - its changes do not reach this one.
TAG_ERR_OK_DBXLEGACY    = 30340

### Errors ...
TAG_ERR_NOTFILE         = 30201
TAG_ERR_INCINPUT        = 30202
TAG_ERR_LISTEMPTY       = 30203
TAG_ERR_ABORT           = 30204
TAG_ERR_NOTOJOIN        = 30205
TAG_ERR_DEDLINK         = 30206
TAG_ERR_NONAME          = 30207
TAG_ERR_NONAME2         = 30208
TAG_ERR_DEFEPS          = 30209
TAG_ERR_BROKENLINK      = 30210
TAG_ERR_BROKENLINK2     = 30211
TAG_ERR_LIB             = 30212
TAG_ERR_LIBACT          = 30213
TAG_ERR_LOCK            = 30214
TAG_ERR_OL              = 30215
TAG_ERR_BADZIP          = 30216
TAG_ERR_NOBCKPATH       = 30217
TAG_ERR_NOBCKPATHM      = 30218
TAG_ERR_INCPBTYPE       = 30219
TAG_ERR_NODBXCONNECT    = 30220
TAG_ERR_DBXISLOCK       = 30221
TAG_ERR_DBXRAISE        = 30222
TAG_ERR_SRCMISSING      = 30236
TAG_ERR_SRCMISSING2     = 30237
TAG_DLG_SRCSTALE        = 30238
TAG_ERR_MERGEABORT      = 30232

### Other ...
TAG_SET_RUN             = 30479
TAG_SET_STOP            = 30480

### Backup: the members that are not library files, and the restore of them
TAG_TTL_WMARK           = 30984
TAG_CFR_WMARK           = 30985
TAG_ERR_OK_WMARK        = 30986
TAG_ERR_NOWMARK         = 30987
TAG_CFR_RESTCFG         = 30988
TAG_ERR_OK_RESTCFG      = 30989
TAG_ERR_NORESTCFG       = 30990

### Adds queued while the library was busy
TAG_ERR_OK_QUEUED       = 30991
TAG_ERR_OK_PENDING      = 30992
TAG_ERR_PENDING         = 30993
TAG_TTL_SERVICE_PENDING = 30994
