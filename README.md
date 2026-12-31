# Add to Lib (`context.addtolib`) — 2.0.0

[Русская версия](README_ru.md)

Kodi context-menu addon: add movies and TV shows from other add-ons
into the Kodi library as `.strm` links, with background services
(episode/season updates, cloud sync, backups). Requires **Kodi 21+
(Omega/Piers)**.

## Install

- Via the Day-Anger repository (auto-updates): install
  `repository.dayanger` from
  [Day-Anger/repository.dayanger](https://github.com/Day-Anger/repository.dayanger)
  (*Install from zip file*), then install *Add to Lib* from
  *Install from repository*.
- Manual: take the zip from
  [Releases](https://github.com/Day-Anger/context.addtolib/releases),
  *Install from zip* in Kodi.

The Kodi repository (`repository.dayanger`) is a separate project: it holds
the index (`addons.xml` + zips) and publishes it through GitHub Pages.

## Lineage

Based on Taifxx/xxtrep (last code change Dec 2016, v1.0.16; unmaintained
since), rewritten for Kodi 21+ (Python 3, new auth/sync). Original
per-file copyright headers are kept; see also `changelog.txt` /
`changelog_ru.txt`.

## Credentials

No OAuth client is built into the add-on: both providers are BYOK.

- Dropbox: your own App key (a PKCE client identifier, no secret) from the
  Dropbox App Console, entered in the settings (`DBXAPPKEY`).
- Google Drive: your own OAuth client ID and secret from the Google Cloud
  Console (client type `TVs and Limited Input devices`, consent screen in
  Production), entered in the settings (`GDCLIENTID` / `GDCLIENTSECRET`).

A box that is already connected keeps the client its token was issued to.
Access and refresh tokens remain in the local profile and are never written
to reports, logs, backups, or the repository.

## Development

- `python tests/run_all.py` — stdlib `unittest` suite (Kodi modules mocked
  in `tests/mock_kodi/`).
- `python build_zip.py [suffix]` — dev builds into `Target/`
  (`Target/` is gitignored; the release zip is published by the separate
  `repository.dayanger` project).
- Publishing is automatic: a push to `master` runs
  `.github/workflows/publish.yml`, which builds the release archive and
  updates `Day-Anger/repository.dayanger`. Working branches are not
  published. Kodi compares `version` in `addon.xml`, so a release commit
  has to raise it.

## License

GPL v3 — see `LICENSE.txt`. Issues and pull requests are welcome.
