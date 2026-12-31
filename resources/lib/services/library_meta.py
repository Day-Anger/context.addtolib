"""The scraped card of every show and movie, shared by the boxes.

A library of `.strm` files is matched by Kodi against the scrapers by the NAME
of the folder or of the file.  The names come from the providers
("квантовый.скачок", "скорая.помощь") and the same name belongs to several
titles - the box then keeps the 1989 Quantum Leap for a 2022 release, and
nothing on that box can tell the difference.

An NFO next to the library would pin the id, but Kodi reads an NFO as the WHOLE
information about the show: without `<episodeguide>` every `.strm` of the folder
is skipped, and with an id alone the show keeps no plot or art.  Writing the
full card into an NFO works, but then the card has to be copied by hand.

This module takes the card from the box whose library is already scraped and
hands it to the others over JSON-RPC, the same way the watch statuses travel:

* a box publishes the cards of its own library into one cloud document;
* the others apply the cards they are missing and start a normal library
  update - NOT a rescan of the folder: a rescan re-scrapes it by name and
  throws the card away: a scan re-scrapes by name and replaces the card.

Shows take the id through `uniqueid` too: Kodi 21 and 22 both accept it in
`SetTVShowDetails` and rewrite the row of each type (`AddUniqueIDs` in
VideoDatabase.cpp), which is what repairs a show matched to the wrong series.
`episodeguide` is sent as well (Kodi 22 stores it, the scraper reads it), and
`imdbnumber` is deliberately not used - it writes the imdb id into the
"default" uniqueid slot and corrupts the map.

The card of the cloud is the reference: a box never replaces a complete card of
another box, so the boxes do not chase each other.  To change a card, fix the
title on the box that publishes it (or drop the document and let the next
publisher seed it again).
"""

from __future__ import annotations

import json

import xbmc

from resources.lib import persistence
from resources.lib.constants import Empty, TAG_PAR_SCRIPT_ID
from resources.lib.repositories import dos as DOS

DOC_KIND = 'SHOWMETA'
DOC_VERSION = 1
PORTABLE_TVS = 'tvshows'
PORTABLE_MOV = 'movies'
ART_KINDS = ('poster', 'fanart', 'clearlogo', 'banner', 'landscape',
             'keyart', 'clearart', 'landscape')
ID_KINDS = ('tmdb', 'tvdb', 'imdb')
SHOW_FIELDS = ('title', 'originaltitle', 'plot', 'premiered', 'studio', 'genre')


# -- the document -----------------------------------------------------------
def load(text) -> dict:
    """Read the cloud document; unreadable answers an empty one."""
    if not isinstance(text, str) or not text:
        return {'shows': {}, 'movies': {}}
    try:
        if persistence.has_document_header(text):
            decoded = persistence.decode_document(
                text, DOC_KIND, frozenset((DOC_VERSION,)))
            payload = decoded[1] if decoded else None
        else:
            payload = json.loads(text.partition('\n')[2] or text)
    except Exception as error:
        xbmc.log(f'[{TAG_PAR_SCRIPT_ID}] library cards unreadable: [{error}]',
                 xbmc.LOGWARNING)
        return {'shows': {}, 'movies': {}}
    payload = payload or {}
    return {'shows': _cards(payload.get('shows')),
            'movies': _cards(payload.get('movies'))}


def _cards(value) -> dict:
    if not isinstance(value, dict):
        return {}
    return {str(key): card for key, card in value.items()
            if isinstance(card, dict)}


def dump(document: dict) -> str:
    return persistence.encode_document(
        DOC_KIND, DOC_VERSION,
        {'shows': document.get('shows') or {},
         'movies': document.get('movies') or {}})


def merge(cloud: dict, mine: dict) -> tuple[dict, bool]:
    """The document with my cards added. Returns (document, changed).

    A card already in the cloud wins unless it is empty: two boxes of the same
    library would otherwise rewrite each other's entries on every run.
    """
    document = {'shows': dict((cloud or {}).get('shows') or {}),
                'movies': dict((cloud or {}).get('movies') or {})}
    changed = False
    for group in ('shows', 'movies'):
        for key, card in ((mine or {}).get(group) or {}).items():
            current = document[group].get(key)
            if current and card_complete(current):
                continue
            if current != card:
                document[group][key] = card
                changed = True
    return document, changed


# -- the card of one title --------------------------------------------------
def card_of(details: dict) -> dict:
    """A `VideoLibrary.GetTVShowDetails`/`GetMovieDetails` answer as a card."""
    ids = details.get('uniqueid') or {}
    art = details.get('art') or {}
    return {
        'title': details.get('title') or Empty,
        'originaltitle': details.get('originaltitle') or Empty,
        'plot': details.get('plot') or Empty,
        'premiered': details.get('premiered') or Empty,
        'studio': list(details.get('studio') or []),
        'genre': list(details.get('genre') or []),
        'art': {kind: art[kind] for kind in ART_KINDS if art.get(kind)},
        'ids': {kind: str(ids[kind]) for kind in ID_KINDS if ids.get(kind)},
    }


def card_complete(card: dict) -> bool:
    return bool(card.get('plot') and (card.get('ids') or {}).get('tmdb'))


def usable(card: dict) -> bool:
    """A card that may be published or applied.

    The tmdb id has to be a number: a show whose match went wrong once keeps
    an imdb id (`tt17043230`) in that slot, and publishing or applying such a
    card only spreads the corruption to the other boxes.
    """
    if not isinstance(card, dict) or not card_complete(card):
        return False
    return str((card.get('ids') or {}).get('tmdb') or '').isdigit()


def needs_card(current: dict, card: dict) -> bool:
    """Whether the local title differs from the card of the document."""
    if not usable(card):
        return False
    if not current.get('plot'):
        return True
    for field in ('title', 'premiered'):
        value = card.get(field) or Empty
        if value and (current.get(field) or Empty) != value:
            return True
    local_ids = current.get('uniqueid') or {}
    wanted = (card.get('ids') or {}).get('tmdb')
    return bool(wanted) and str(local_ids.get('tmdb') or '') != str(wanted)


def show_params(tvshowid: int, card: dict) -> dict:
    """The `VideoLibrary.SetTVShowDetails` parameters of one card.

    The ids go into `uniqueid`: Kodi 21 and 22 both accept it for a show and
    rewrite the row of every type (`AddUniqueIDs`, VideoDatabase.cpp).  That is
    what repairs a show matched to the wrong series - the description and the
    art alone left the old id in place, so the card had to be applied again on
    every sync.  `episodeguide` is kept as well (Kodi 22 stores it, the scraper
    reads it as the show id); `imdbnumber` is not used - it writes the imdb id
    into the "default" slot of the uniqueid map.
    """
    params: dict = {'tvshowid': int(tvshowid)}
    for field in SHOW_FIELDS:
        value = card.get(field)
        if value:
            params[field] = value
    if card.get('art'):
        params['art'] = dict(card['art'])
    ids = {str(kind): str(value)
           for kind, value in (card.get('ids') or {}).items() if value}
    if ids:
        params['uniqueid'] = ids
    tmdb = ids.get('tmdb')
    if tmdb:
        params['episodeguide'] = tmdb
    return params


def movie_params(movieid: int, card: dict) -> dict:
    """The `VideoLibrary.SetMovieDetails` parameters of one card."""
    params: dict = {'movieid': int(movieid)}
    for field in SHOW_FIELDS:
        value = card.get(field)
        if value:
            params[field] = value
    year = str(card.get('premiered') or Empty)[:4]
    if not year.isdigit():
        year = Empty
    if year:
        params['year'] = int(year)
    if card.get('art'):
        params['art'] = dict(card['art'])
    if card.get('ids'):
        params['uniqueid'] = {str(kind): str(value)
                              for kind, value in card['ids'].items() if value}
    return params


# -- talking to Kodi --------------------------------------------------------
def _rpc(payload: dict) -> dict:
    try:
        answer = xbmc.executeJSONRPC(json.dumps(payload))
        return json.loads(answer) if isinstance(answer, str) else {}
    except Exception as error:
        xbmc.log(f'[{TAG_PAR_SCRIPT_ID}] library cards: json-rpc failed: '
                 f'[{error}]', xbmc.LOGWARNING)
        return {}


def _list(method: str, properties: list) -> list:
    answer = _rpc({'jsonrpc': '2.0', 'method': method,
                   'params': {'properties': properties,
                              'limits': {'start': 0, 'end': 5000}}, 'id': 1})
    key = 'tvshows' if 'TVShows' in method else 'movies'
    return (answer.get('result') or {}).get(key) or []


def apply_cards(document: dict) -> int:
    """Write the cards this box is missing. Returns how many were applied.

    The caller starts a NORMAL library update afterwards (no folder scan).

    Only the details and the ids of a title are written.  A re-scrape of the
    show is deliberately NOT asked for: `RefreshTVShow(title=...)` searches by
    the title AND the year of the item, the year of a show cannot be set
    through `SetTVShowDetails` (there is no such parameter), and the search
    then lands on the wrong series again: a show of 2022 comes back as the
    1989 one, and its episodes are replaced by that series' episodes.
    """
    shows = (document or {}).get('shows') or {}
    movies = (document or {}).get('movies') or {}
    applied = 0
    if shows:
        for item in _list('VideoLibrary.GetTVShows',
                          ['title', 'file', 'plot', 'premiered', 'uniqueid']):
            name = _name_of(item.get('file'))
            if not name:
                continue
            card = shows.get(PORTABLE_TVS + '/' + name) or shows.get(name)
            if not isinstance(card, dict) or not needs_card(item, card):
                continue
            _rpc({'jsonrpc': '2.0', 'method': 'VideoLibrary.SetTVShowDetails',
                  'params': show_params(item.get('tvshowid'), card), 'id': 1})
            applied += 1
    if movies:
        for item in _list('VideoLibrary.GetMovies',
                          ['title', 'file', 'plot', 'premiered', 'uniqueid']):
            name = _name_of(item.get('file'))
            if not name:
                continue
            card = movies.get(PORTABLE_MOV + '/' + name) or movies.get(name)
            if not isinstance(card, dict) or not needs_card(item, card):
                continue
            _rpc({'jsonrpc': '2.0', 'method': 'VideoLibrary.SetMovieDetails',
                  'params': movie_params(item.get('movieid'), card), 'id': 1})
            applied += 1
    if applied:
        xbmc.log(f'[{TAG_PAR_SCRIPT_ID}] library cards: {applied} titles took '
                 f'the card of the cloud', xbmc.LOGINFO)
    return applied


def _name_of(path) -> str:
    """The file or folder name of a library path, casefolded."""
    text = str(path or '').replace('\\', '/').rstrip('/')
    return text.rsplit('/', 1)[-1].casefold() if text else Empty


# -- the source: Kodi's own database ---------------------------------------
def find_video_db(database_dir: str) -> str:
    """The newest `MyVideos*.db` of the profile, or an empty string."""
    if not database_dir:
        return Empty
    try:
        _dirs, files = DOS.listdir(database_dir)
    except Exception:
        return Empty
    best = Empty
    best_version = -1
    for path in files:
        name = str(path).rsplit('/', 1)[-1].rsplit('\\', 1)[-1]
        if not (name.startswith('MyVideos') and name.endswith('.db')):
            continue
        digits = name[len('MyVideos'):-len('.db')]
        if not digits.isdigit():
            continue
        if int(digits) > best_version:
            best_version = int(digits)
            best = DOS.join(database_dir, name)
    return best


def export_cards(db_path: str = Empty) -> dict:
    """The cards of this box's library, read over JSON-RPC.

    `{'shows': {'tvshows/<folder>': card}, 'movies': {'movies/<file>': card}}` -
    the same portable spelling the library index uses.

    The database is not read directly any more.  Its columns are positional
    (`c05`, `c08`, `c14`) and their meaning differs between the Kodi versions
    of the boxes: exporting `c05` as `premiered` on one of them put `'7450'`
    into the card, the date could not be stored, and the movie was re-applied
    on every sync.  JSON-RPC names the fields, so the same call is right on
    Kodi 21 and 22.  `db_path` is kept for the callers; it is not read.

    Only usable cards are exported: a complete one (plot and a numeric tmdb id)
    and only for a title that is really in the library - a show needs at least
    one episode, a movie its file.  A show left behind by a deleted folder has
    no episodes, and its card would keep the stale key alive in the cloud.
    """
    document = {'shows': {}, 'movies': {}}
    for item in _list('VideoLibrary.GetTVShows',
                      ['title', 'originaltitle', 'plot', 'premiered', 'studio',
                       'genre', 'art', 'uniqueid', 'file', 'episode']):
        name = _name_of(item.get('file'))
        if not name or not int(item.get('episode') or 0):
            continue
        card = card_of(item)
        if usable(card):
            document['shows'][PORTABLE_TVS + '/' + name] = card
    for item in _list('VideoLibrary.GetMovies',
                      ['title', 'originaltitle', 'plot', 'premiered', 'studio',
                       'genre', 'art', 'uniqueid', 'file']):
        name = _name_of(item.get('file'))
        if not name:
            continue
        card = card_of(item)
        if usable(card):
            document['movies'][PORTABLE_MOV + '/' + name] = card
    return document
