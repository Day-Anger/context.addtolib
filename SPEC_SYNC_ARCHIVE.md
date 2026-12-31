# SPEC: archive transport (format 4) and the SQLite master

Status: **phase 1 implemented** (r14x, 2026-10-22), phase 2 and phase 3 **not
started**.  This document is the design of record; the status of every work
item is in В§11.  Supersedes v1 (written against a pre-parallelism snapshot
and stale in several places) and v2 (a draft written before any of it was
coded).

Scope: `resources/lib/services/sync.py` (2781 lines),
`resources/lib/services/sync_format4.py` (1181),
`resources/lib/services/dropboxapi.py` (699),
`resources/lib/services/gdriveapi.py` (666),
`resources/lib/repositories/zip.py` (213),
`resources/lib/repositories/pack.py` (171),
`resources/lib/constants.py`, `context_ex.py`, `resources/lib/models/ctvsobj.py`.
Test suite: 1351 `def test_` cases, stdlib `unittest` only.

## 0. Refreshed facts (v1 was wrong on all of these)

| v1 claimed | reality in the tree |
|---|---|
| `BULK_WORKERS = 4`, "raise to 8" | already `= 8` in `dropboxapi.py` and `gdriveapi.py` |
| "route the download path and the byte comparison through `_parallel_map`" | done: `_parallel_compare` (sync.py) uses `run_parallel`; `get_files_list` fans the downloads out; `vdb_download_full` downloads in bulk |
| `sync.py` 2513 lines | 2781 |
| 1165 tests | 1351 |
| `files/delete_folder` | no such endpoint. The code uses `/2/files/delete_v2` (`dbxv2.py`), and it is **recursive** - deleting a folder is **one request**, not one per file |
| the cloud layout in Dropbox terms | see В§6 - the layout is expressed in the provider's path abstraction, and the Google Drive differences are listed |

Rate-limit and pacing work already in the tree (r72-r75): shared throttle
(`THROTTLE_PAUSE`), shared request-rate governor (`MIN_REQUEST_INTERVAL`,
`MAX_REQUEST_INTERVAL`, atomic slot reservation under `_PACE_LOCK`), and
item-level re-queue in the pool (`BULK_ITEM_RETRIES`) so one throttled file no
longer kills a batch of a thousand.

Two properties of the ZIP format that the design has to respect (measured, see
В§5.1): the member timestamp grid is **2 seconds** and `ZipInfo.date_time` is a
**local time** tuple.

## 1. Goal

Move the managed library tree between two boxes in a constant number of
round-trips instead of one per file.

Measured on the live account (2026-10-19/20):

* 1278 files, 0.87 MB total;
* serial fetch: **0.948 s/file** -> ~20 min per full pass;
* 8 workers: **0.124 s/file** -> ~2.6 min;
* but the account is throttled: a 1286-request upload hits **HTTP 429** and
  the batch dies (`bulk failed: [http 429]`), while a single request succeeds.

The bottleneck is **round-trips and the rate limit**, not bandwidth: the link
sat at 12-20 KB/s against a 0.87 MB library. One object instead of 1278 removes
both.

Success criterion: a full sync issues **O(sources)** requests (<= ~70) instead
of O(files), and the upload of a changed library survives a 429-limited account.

## 2. Decisions (proposed - please confirm)

| # | Decision | Recommendation | Rationale |
|---|---|---|---|
| D1 | Mixed versions of the two boxes | **Freeze the legacy cloud area; detect the old box; never auto-delete** | No coordinated deployment needed; silent divergence becomes a loud warning |
| D2 | Pack granularity | **One pack per directory (per show)** | 61 objects instead of 1286; only a changed show moves; a whole-library pack re-uploads everything on any change |
| D3 | md5 policy on weak boxes | **Hash candidates only** (mtime/size differ from the manifest) + a "strict check" setting | Removes a full read+hash of the library on every sync |
| D4 | Data model | **SQLite is the master; the `.strm` files become derived** | Merge granularity becomes per episode; the payload stops being "whatever files are on disk" |
| D5 | Delivery order | **Transport shell first (phase 1), SQLite payload second (phase 2)** | The shell unblocks today's 429 and is reused by phase 2; nothing is thrown away |

### 2.1 Answers to the open questions

**Q1 - `sqlite3` availability, or a byte-identical JSON fallback?**

`sqlite3` is in the Kodi Python on this machine (`_sqlite3.pyd` in
`system/python/DLLs`). The **Android and LibreELEC runtimes are not verified
yet**, and that is a hard prerequisite for phase 2, not a preference.

The phase-2 design therefore does **not** depend on SQLite being present:
the index is a *row container*, and two containers are specified -
`sqlite3` (phase 2a) and the project's existing deterministic JSON document
format (`persistence.py`, phase 2b). The row model, the merge and the
materializer are identical; only the container differs. The phase-2 gate
(В§12) measures both, and the JSON container is the fallback if a target
runtime lacks the module. The requirement is not "byte-for-byte identical
containers" - it is that **the same rows produce the same decisions and the
same `.strm` files**, so switching containers changes nothing observable.

**Container 2b must use the canonical form of `persistence.py`**
(`encode_document` / `decode_document`): sorted keys, no stray whitespace,
stable int/float types, no NaN/Inf. Otherwise the parity test would depend
on the serializer instead of on the data, and the same rows could hash
differently in the two containers.

**Q2 - "SQLite master" ownership: index or disk?**

The **index is the master; the files on disk are derived**. Concretely:

* the index (rows) is the authoritative statement of what the library
  contains - which show, which season, which episode, which link;
* the `.strm` files are a **materialization** of the index, regenerated on
  every box from the local index;
* the packs/indexes in the cloud are **transports of the index**, not a
  second copy of the library state;
* therefore there is no split-brain: the index is the only writer, the files
  follow it, and a file that disagrees with the index is regenerated, not
  merged.

This also answers the "who owns the row" question: a row is owned by the
*source* it came from (the plugin URL) and carries the change marker; the
merge is per row against the base index.

**Q3 - measurement gate before phase 2?**

Yes, and it is a hard gate. Phase 2 is enabled only after phase 1 has
measured, on the real library, over a defined number of syncs:

| metric | why |
|---|---|
| requests per full sync | must be O(sources), not O(files) - the whole point |
| bytes moved per sync | the transport budget |
| **spurious re-uploads** (files uploaded whose content did not change) | the mtime round-trip hazard of В§5 - must be **0** |
| manifest round-trip equality (pack в†’ unpack в†’ manifest) | byte-identity of the canonical form |
| **zero-delta round trip**: pack в†’ unpack в†’ manifest yields the identical key set and identical `(key, mtime, size, md5)` with no change to the local manifest | catches a leak of the DOS 2-second grid or of any rounding |
| re-upload rate after a no-op sync | must be 0; a non-zero value means the mtime chain is broken |
| wall clock, requests and 429s per sync | the weak-box budget |

Phase 2 does not start until those numbers are on the table.

## 3. Cloud layout, format 4

The format-4 area uses **new paths**, so a format-3 client cannot misread it
and cannot mistake the cloud for empty:

```
/format4            "4"                    cloud format marker
/index4.base        <manifest>             THE COMMIT POINT
/packs/<sha1>.zip   <pack>                 immutable, content-addressed
```

The format-3 area is **not touched** during the migration:

```
/LIB/<show>/<ep>.strm     legacy per-file objects  (frozen, still readable)
/LIB/merge.base           legacy manifest          (frozen)
/LIB/vdbsync              sync state file          (frozen)
/watchsync                watched statuses         (own file, at the root)
/synlock, /corruption     locks / corruption flags (shared, unchanged)
```

The watched statuses are **not** in the legacy area: the finalize deletes that
area, and the statuses have to survive it.  Their file sits at the root of the
cloud (`/watchsync`); the local copy stays where it is - every box keeps its
own statuses.  The path is a contract between the boxes: both have to move to
it at the same time.

Rationale for a separate area: `_format_ok()` (`sync.py`) reads **only the
local** `sync.format` in the profile - a format-3 client never looks at a cloud
marker. If phase 1 deleted `/LIB`, a format-3 box would see an empty cloud,
decide "local ahead", and re-upload its tree as per-file objects, reverting the
migration. With the legacy area frozen, the old box keeps working exactly as it
does today.

Cost: the cloud holds both areas (~2x, ~1 MB). Benefit: no coordinated
deployment, no data loss, no silent divergence.

## 4. The manifest `/index4.base`

The real document (the `persistence.py` header, then the JSON body):

```
ATL-JSON	1	ATL-PACK	1
{"dirs":{"tvshows/9-1-1":{"files":{"9-1-1.s08e01.strm":[1792494688.0,159,"6fc264ae240024bb3e0914a9d8a026b0"], ...},"pack":"sha1:94ae070a4ea5fa63f8a18b204ba7995ce1a7c91e"}},"generation":148,"legacy_frozen_at":"2026-10-20T11:06:44Z"}
```

```json
{
  "dirs": {
    "tvshows/the.ark": {
      "files": {
        "the.ark.s03e01.strm": [1790447334.0, 181, "md5hex"],
        "the.ark.s03e02.strm": [1790447334.0, 181, "md5hex"]
      },
      "pack": "sha1:9f2c..."
    },
    "": {"files": {"linktable": [1790447334.0, 19997, "md5hex"]}, "pack": "sha1:41ab..."}
  },
  "generation": 148,
  "legacy_frozen_at": "2026-10-20T11:06:44Z"
}
```

* Per-file fingerprints (mtime, size, md5) - the **delta index**, the same
  shape the format-3 manifest already uses.  The files are a **map** (name ->
  fingerprint), not a list of rows.
* The directory names are the **portable** ones (`tvshows/…`, `movies/…`),
  never the local names of a box: the index is shared by both boxes and the
  folder names are a setting that differs from box to box.  The local path is
  rebuilt from the setting (В§11.1).
* `pack` - the name of the pack holding that directory. The manifest *names*
  the pack; the pack is immutable. "The manifest says X, the pack holds Y"
  is impossible by construction.
* **The commit point is the manifest write.** Packs are uploaded first; a crash
  between upload and manifest leaves the old manifest (and therefore the old
  content) current, and the orphan pack is unreferenced garbage.
* `generation` increments per manifest write - it is the cheap "is this the
  same as last time" check that replaces the content hash.
* `legacy_frozen_at` - the timestamp of the migration, used by the detector
  (В§7).

## 5. The pack: a pure content container

A pack holds the files of one directory (the show directory plus its
`tvs.pack`/`tvs.eraw`, or the library root with `linktable`).

**The pack carries content only. Timestamps live in the manifest, and the
manifest is the only carrier of them.** The two properties below follow from
that, and both are mandatory.

### 5.1 Member timestamps are FIXED - the manifest carries the mtime

`CZIP.zipdir` currently stamps each member with
`time.localtime(os.path.getmtime(fullpath))` (`zip.py:79`). Two measured
problems with that, both in the ZIP format itself:

* **the DOS timestamp grid is 2 seconds.** Measured: a member with mtime
  1790447335 (odd) comes back as 1790447334 - one second is lost.
* **`ZipInfo.date_time` is a LOCAL time tuple.** The dev box runs at +0300; a
  box in another zone would restore the member at a different epoch, so the
  same pack would unpack to different mtimes on the two boxes.

**Requirement:** every member is stamped with a fixed timestamp
(1980-01-01 00:00:00). Then the pack bytes are a deterministic function of
the content alone - the same library always packs to the same bytes, the
SHA-1 is stable, and the "skip if it already exists" dedup actually fires.
Neither the 2-second grid nor the timezone can touch the content.

### 5.2 Unpacking must apply the manifest's mtimes - this is not optional

`ZipFile.extract` and the addon's own `CZIP.unzip` **do not restore member
timestamps**; the extracted files get "now". The merge compares mtime+size
against the manifest, so an unpacked tree would look entirely changed and the
whole library would be re-uploaded on every sync - the 20-minute pathology,
permanently.

**Requirement:** the unpacker writes the members and then applies the mtime
recorded **in the manifest** (`os.utime`), not the member's own timestamp. The
manifest already stores full-precision epoch seconds, so it is unaffected by
the 2-second grid. The same rule applies to the materializer in phase 2.

**Guard:** for paths that belong to a format-4 pack the unpacker must never
take an mtime from the ZIP member. The member timestamp is cosmetic; a later
"optimisation" that starts using it would reintroduce the drift.

> Note on v1 of this spec: it proposed a fixed member timestamp and was
> corrected to "take the timestamp from the manifest". Both were wrong in the
> same way - they made the ZIP member the carrier of the mtime. The carrier is
> the manifest; the member timestamp is cosmetic and therefore fixed.

### 5.3 `unzip_subset` must reuse the existing guards

`CZIP.unzip` already implements: the UTF-8 flag check (`flag_bits & 0x800`),
the cp437 fallback for legacy names, the zip-slip rejection (`..`, absolute
paths, drive letters), and duplicate detection via `seen_paths`. A subset
extraction must run the **same** checks - the guard logic is factored out of
`unzip` into a shared helper, used by both.

## 6. Provider abstraction

The layout above is written in paths. The Google Drive transport addresses
files by ID and has no cheap recursive folder delete, so:

* the layout is defined over "the provider's path abstraction"; on Google
  Drive the directory key is the provider's folder id;
* the recursive delete of the legacy area is one request on Dropbox
  (`/2/files/delete_v2` is recursive) and a per-entry delete loop on Google
  Drive - the phase-1 "finalize" action must therefore be rate-limit aware on
  that provider (the pool and the pacing from r73-r75 apply);
* the rate limits differ per provider; the pacing governor is per transport.

## 7. Mixed versions: detection and finalization

### 7.1 Detector priority (no guessing)

1. **Format 4 is present** (`/format4`, or `/index4.base`, or a generation
   marker) в†’ the client uses format 4. It does **not** fall back to a
   retrospective merge through the legacy branch: the legacy area is frozen
   data, and merging it back in would resurrect the pre-migration state.
2. **Otherwise** в†’ legacy (format 3), with an explicit B-migration base
   (the legacy manifest).
3. **Legacy fallback is used only** when format 4 is partially broken or
   unavailable *and* there is an unambiguous recovery rule. Never as a
   default.

The two data paths stay separated: the legacy branch never writes into the
format-4 area and the format-4 branch never reads the legacy area except
for the detector (В§7.2).

### 7.2 prepare / detect / finalize

1. **prepare** (user-initiated on the upgraded box): build the packs from the
   local tree, upload them, write `/index4.base` and `/format4`, record
   `legacy_frozen_at`. **The legacy area is left untouched.**
2. **detect**: every format-4 sync issues **one** cheap metadata request on the
   legacy area and compares its newest modification time with
   `legacy_frozen_at`. If the legacy area changed after the freeze, the other
   box is still on format 3 -> the client **warns the user** ("the second box
   is still on the old format; its changes are not reaching this one") and
   offers the legacy per-file path as a fallback. Cost: one request per sync,
   and it turns a silent divergence into a visible one.
3. **finalize** (user-initiated, only after both boxes are on format 4):
   delete the legacy area. One recursive delete on Dropbox. **The finalize
   action is guarded**: it refuses to run until the measurement gate of
   В§2.1 Q3 has passed on this box (zero spurious re-uploads, zero-delta round
   trip).

The format-4 client keeps reading the format-3 cloud as before until
"prepare" is run - the new code is safe to install on both boxes first.

## 8. Sync flow in format 4

### Decision phase (no `list_folder`)

1. Download `/index4.base` (1 request). Missing/unreadable -> В§9.
2. Compare the cloud manifest with the local manifest -> per-file changed sets.
3. Conflicts = files changed on both sides -> the existing per-file dialog.

The cloud listing (`list_folder` + cursor pagination) disappears from the merge
loop entirely. It stays only for the legacy detector (В§7.2) and for the
format-3 compatibility path.

### Content phase

| state | action | requests |
|---|---|---|
| local ahead | pack the changed directories, upload the packs, write the manifest | 1 per changed dir + 1 |
| cloud ahead | download the changed packs, extract, validate, apply, write the manifest | 1 per changed dir |
| conflict | resolve per file, then pack and upload | 1 per changed dir + 1 |
| nothing changed | write nothing | 1 |

A pack holds the **whole** directory, so one changed file rewrites that
directory's pack - the price of the per-directory granularity.

**The transport needs a binary path.** The text helpers decode UTF-8, which a
pack (a zip) is not: `get_file`/`send_file` would fail on it. Both providers
already take bytes at the API level, so the transports gained `put_binary`
and `get_binary` - no encoding of their own, and the pacing/throttling of
the transport applies unchanged.

**Writing a directory is not atomic as a whole, and does not need to be.**
Each file is written with the existing atomic path (`DOS.file` stages, moves
the old file aside, publishes), the mtime is applied from the manifest
afterwards, and the files the manifest no longer names are removed. The
**manifest is the commit point**: until it is written, an interrupted run
simply replays the difference on the next sync.

### Recovery from a lost manifest

Today a poisoned cloud manifest forces a byte-by-byte comparison of all 1278
files, because there is no baseline to arbitrate with. Under format 4 the same
failure costs one request per referenced pack: download the packs the last good
manifest named, unpack, scan -> that is the baseline. The manifest is written
after every successful sync, and the packs it names are immutable, so the
recovery has a known-good target.

## 9. Phase 2: the SQLite master

The transport shell is done; the payload changes from "zip of the tree" to
"SQLite index", and the `.strm` files become derived artifacts.

### Schema

```sql
CREATE TABLE shows(show_path TEXT PRIMARY KEY, seq INTEGER, title TEXT);
CREATE TABLE episodes(show_path TEXT, season INT, episode INT,
                      strmurl TEXT, tag TEXT, updated_at REAL,
                      deleted INT DEFAULT 0,
                      PRIMARY KEY(show_path, season, episode));
```

`seq` already exists in the domain model (`CTVS.seq`, `ctvsobj.py`) as the
per-show version counter, and `CTVS.join_tvs` is already a union merge of two
show objects. The database is the same model with a queryable storage behind
it - not a foreign transplant.

### Merge

Three-way, per row: base (last converged index) / local / cloud. `seq` is the
coarse per-show marker; the row diff is the fine decision. Conflicts become
**per episode** ("episode 5: which source?"), not per file. The 54-dialog
case observed in practice becomes 0-2 dialogs.

### Materializer

Rows -> `.strm` files, **byte-identical to today's format**
(`strmtype=#10003&strmfile=...&strmurl=...`), written incrementally (only the
rows that changed) and with the mtimes taken from the **index** (В§5.2). Kodi
scans the directory, so the files still have to exist on disk - the win is
that they are no longer the *synced payload*.

### Ownership: the index is the master, the files are derived

The index is the authoritative statement of what the library contains; the
`.strm` files are a materialization of it. A file that disagrees with the
index is regenerated, not merged - that is what keeps the two from drifting
into a split-brain, and it is what makes the index the only writer. The
packs in the cloud transport the index; they are not a second copy of the
library state.

### Container: pluggable, not load-bearing

The index is a *row container*. Two are specified: `sqlite3` (phase 2a) and
the project's deterministic JSON document format (phase 2b, `persistence.py`).
The row model, the merge, the materializer and the conflict UI are identical;
only the container differs. Which one is used is decided by the phase-2
measurement gate (В§2.1 Q1), not by taste.

**Prerequisite for phase 2a, on every target runtime** (Android, LibreELEC,
Windows, Linux, ARM): not just `import sqlite3` - a successful
read/write/transaction *and* the locking behaviour under concurrent access.
An import that succeeds is not evidence that the module works. If a target
fails any of these, phase 2 uses container 2b there, or phase 2 is blocked
for that target.

### The materializer is deterministic

Same rows -> the same files, byte for byte: a fixed write order, the shared
`CALLURLTMPL` prefix, the same path normalisation. Otherwise the tree could
differ in invisible ways between two boxes that hold identical rows.

### Consequence for content addressing

A SQLite file is **not byte-deterministic** (page layout, freelist, change
counter), so a hash-named pack is impossible. The database is therefore named
by **generation** (`/index-<gen>.db`) and the manifest names the generation.
Dedup of identical content is lost - a minor win against the commit-point
property, which is not.

### Migration

Build the index from the existing `.strm` files and `tvs.pack` locally, once.

## 10. Phase 3: weak-device hygiene (independent)

* **One** local library walk per sync instead of 2-4 (`lib_scan()`,
  `_scan_local_meta()`, and the libimg maintenance each walk the tree today).
* md5 computed **only for candidates** - files whose mtime/size differ from
  the manifest. The manifest's stored digest is carried forward for the rest.
  The residual blind spot (a file that changed while keeping mtime *and*
  size) is covered by the "strict check" setting (D3).
* The flash budget: a phase-1 sync writes one pack per changed directory plus
  the extracted members; phase 2 writes the index plus the changed `.strm`.

## 11. Work items

### 11.1 The interface between the orchestrator and the format-4 module

`sync.py` stays the orchestrator; `resources/lib/services/sync_format4.py`
holds the format-4 logic. The interface is deliberately narrow - if it starts
needing private members of `sync.py`, the seam is in the wrong place.

```
sync.py (orchestrator)                        sync_format4.py
  detect the format   в”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв–є   cloud_has_format4()
  local scan          в”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв–є   decide(local_meta, digests,
                                                index_local, index_cloud)
  conflict dialog     в—„в”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђв”Ђ   decision.conflicts
  locks, synlock, watchsync, UI, gates  (stay here)
```

What the orchestrator hands over: the transport, the library and profile
directories, the template, and the local scan (the meta/digest maps it
already computes).

What it gets back: a `Format4Decision` - `upload_dirs`, `download_dirs`,
`conflicts`, `added`, `removed`, `unchanged`. No GUI calls, no dialogs, no
locks inside the module: the orchestrator owns all of that.

The **legacy-activity detector** (1.6) and the **measurement gates** (Q3)
stay in the orchestrator: both are cross-format concerns and must not be
buried inside the format-4 branch.

The manifest parsing is **not** duplicated: `pack.py` owns it, and both
formats keep using the existing `_manifest_*` helpers where they already
fit.

### Phase 1 - transport shell

| # | Task | Files | Status |
|---|---|---|---|
| 1.1 | Deterministic packing: member timestamps from the manifest; mtime restore on unpack; `unzip_subset` sharing the existing guards | `resources/lib/repositories/zip.py`, new `resources/lib/repositories/pack.py` | **done** |
| 1.2 | Format 4 constants, manifest build/parse, `generation`, cloud paths | `resources/lib/constants.py`, `resources/lib/services/sync.py` | **done** |
| 1.3 | Decision phase from the manifest; remove `list_folder` from the merge loop | `resources/lib/services/sync.py`, `resources/lib/services/sync_format4.py` | **done** |
| 1.4 | Content phase: pack/upload per directory, extract/validate/apply, commit via the manifest | `sync_format4.py`, `pack.py`, `dropboxapi.py`, `gdriveapi.py` | **done** |
| 1.5 | Migration: `prepare` (packs + manifest + `/format4`, legacy frozen) and `finalize` (explicit, recursive delete) | `sync.py`, `context_ex.py` | **done** |
| 1.6 | Legacy-activity detector + warning (one metadata request) | `sync.py`, `context_ex.py` | **done** |
| 1.7 | Format-4 client on a format-3 cloud: unchanged behaviour until `prepare` | `sync.py` | **done** |

The format-4 logic lives in `resources/lib/services/sync_format4.py` (the
narrow seam of В§11.1); `sync.py` stays the orchestrator and owns the locks,
the dialogs and the gates.

### Phase 2 - SQLite master

**not started.**

| # | Task | Files |
|---|---|---|
| 2.1 | Schema + row mapping | new `resources/lib/repositories/index_db.py` |
| 2.2 | Three-way row merge, `seq` as the coarse marker | `index_db.py`, `sync.py` |
| 2.3 | Materializer: rows -> `.strm` byte-identical, incremental, mtime restored | new `resources/lib/kodi/materialize.py`, `call.py` |
| 2.4 | Payload = the index; the manifest carries the generation + row digests | `pack.py`, `sync.py` |
| 2.5 | Migration packs -> index | `index_db.py` |
| 2.6 | Conflict UI per episode | `context_ex.py`, strings in all three languages |

### Phase 3 - weak-device hygiene

**not started.**

| # | Task | Files | Note |
|---|---|---|---|
| 3.1 | One local walk per sync | `sync.py` | the tree is walked several times today: `_scan_local_meta()`, `lib_scan()` and the libimg maintenance |
| 3.2 | md5 for candidates only + the "strict check" setting | `sync.py`, `constants.py`, `resources/settings.xml` | today every file up to 1 MB is hashed on every scan (`sync.py`, `_scan_local_meta`) |

## 12. Tests

Phase 1: pack determinism (same content => same bytes => same SHA-1, with a
fixed member timestamp); **mtime round trip** (pack -> unpack -> the file
carries the manifest's mtime, including an odd second - the DOS grid must not
leak in); byte-identity of the canonical form (manifest -> pack -> manifest
equals the original); `unzip_subset` against zip-slip, cp437 names and
duplicates; manifest round-trip and generation handling; "the manifest names a
pack that is not there" => **upload the missing pack again** (the wording of
this test changed - see В§17.1); migration prepare/finalize; the
legacy-activity detector fires on a post-freeze change and stays quiet
otherwise; a format-4 client on a format-3 cloud behaves exactly as before.

Phase 2: schema; row merge including a single-episode conflict; the
materializer produces byte-identical `.strm`; index round-trip; packs -> index
migration; **the same rows produce the same decisions in both containers**
(SQLite and JSON) - the container must not change the outcome.

Beyond the phase-1 set, phase 2 adds:

* **TZ independence**: a pack built at +03:00, unpacked under UTC and under
  -07:00, yields the same **epoch** on the filesystem (the wall-clock
  rendering may differ, the instant must not). This is the regression guard
  for В§5.1/В§5.2.
* **Sub-second boundary**: a manifest mtime with a `.9` fraction survives the
  round trip where the platform allows it (the manifest stores full
  precision; `os.utime` takes a float).
* **Container parity, end to end**: the same index rows in 2a and 2b produce
  the same set of `.strm`, the same manifests and the same conflict
  decisions - not just the same parsed rows.
* **Empty sync**: after a sync with no changes, zero files are re-uploaded
  (watchsync and the ordinary sync).

Phase 3: the walk counter (one walk per sync); no digest is computed for
unchanged files.

All tests stay stdlib `unittest`, no new dependencies, and must pass in both
orders (the suite runs reversed as well as forward).

## 13. Risks

| Risk | Mitigation |
|---|---|
| An old box overwrites the new cloud | the legacy area is frozen, never auto-deleted; the detector warns; finalize is explicit |
| Data loss on a crash | packs are uploaded before the manifest; the manifest is the only source of truth; the legacy area survives until finalize |
| Endless re-upload | mtimes are restored on unpack (5.2) and materialised (2.3) |
| Non-reproducible packs | member timestamps come from the manifest (5.1) |
| Flash wear on a weak box | one pack per changed directory instead of 1278 files; extraction is limited to the changed members |
| Google Drive semantics | the layout is expressed over the provider's path abstraction; the recursive delete is Dropbox-only (В§6) |
| `sqlite3` missing on a target | the phase-2 index container is pluggable (В§2.1 Q1): `sqlite3` or the existing deterministic JSON document format. The row model and the merge do not change |
| The ZIP mtime grid / local timezone corrupts the timestamps | the pack carries content only; the manifest carries the mtimes and the unpacker applies them (В§5.1, В§5.2) |
| The cloud is throttled | one object instead of 1278 requests; the pacing governor handles the rest |

## 14. Rollout

1. Install the format-4 code on **both** boxes. The cloud is untouched: the
   format-3 path keeps working.
2. On box A: "prepare migration" - packs, manifest, `/format4`; the legacy
   area is frozen.
3. Box B (still format 3) keeps working against the legacy area. Box A sees
   its activity and warns.
4. Upgrade box B. It migrates and merges against the format-4 state.
5. "Finalize migration" - the legacy area is deleted (one request on Dropbox).

State (2026-10-22): steps 1 (box A) - 3 are done - the cloud holds
`/format4`, `/index4.base` and the packs, the legacy area is frozen, and the
detector reports the activity of the old box.  Step 4 waits: the second box
is off.  Step 5 is deliberately **not** run: it is a destructive action, and
the watched statuses have to be out of the legacy area first (r153).

## 15. Known limits

* The staging area for a pack is written to the profile (flash). For phase 1
  that is the size of the changed directories; phase 2 adds the size of the
  index. On a 0.87 MB library this is irrelevant; on a large library it is the
  dominant flash cost.
* Superseded packs stay in the cloud (immutable and unreferenced). They are
  safe but need a cleanup policy - **implemented** in r150: the packs the
  index does not name are removed after the manifest is written.
* A pack is all-or-nothing for its directory: one changed episode rewrites
  that show's pack.
* Phase 2 loses content-addressed dedup (В§9).
* The materializer must reproduce the current `.strm` format byte-for-byte,
  otherwise the existing Kodi library entries break.
* The local library tree is walked more than once per sync and every file up
  to 1 MB is hashed every time (phase 3, not started).
* The format-4 branch has **no progress of its own**: the merge is driven by
  the index and does no per-file work, so the progress bar used to keep the
  message of the step before it and look stuck.  The stages were added
  (r152); the percentage stays at 0% during the merge - the index decides
  everything at once, there is no counter to advance.
* A relative path handed to the VFS is resolved by Kodi against the running
  script ("script://<addon id>/<file>") and every read of it fails.  The
  file operations refuse such a path now (r151) and log the caller.

## 16. Lifecycle of the legacy path

The addon is **not published** - it runs only on the owner's own devices
(the Windows dev box and the Android TV box).  That changes the calculus:

* the legacy merge path is **not** kept for other users' migrations.  It
  exists only until the second box is on format 4;
* once both boxes are on format 4 and the finalize has run, the legacy
  path becomes dead code and can be **removed** - roughly 400 lines of
  merge in `sync.py` plus the prepare/finalize menu entries;
* the transition mode (the frozen legacy area next to the format-4 area)
  is therefore a short-lived state, not a permanent compatibility
  layer.

A new device that joins the existing cloud reads the index and joins
format 4 on its own - there is nothing to decide for it.  The only case
the legacy bootstrap still serves is a completely empty cloud, which for
this addon means a brand new account; the decision whether to start a
fresh cloud in format 4 can be taken when the legacy path is removed and
the question stops being ambiguous.

## 17. Findings from the live measurement (2026-10-20)

| metric | legacy | format 4 |
|---|---|---|
| full merge | 20+ min, HTTP 429 | **~50 s** |
| requests | one per file (1286) | **one per directory** |
| packs after a sync | - | +1 (the one directory that really changed) |
| spurious re-uploads | - | **0** |

Two defects the measurement exposed, both fixed:

1. **The decision must be made on the content, not on the mtime.**  The
   index is shared by both boxes, so its mtime is a baseline the files
   on a box do not necessarily carry - 737 unchanged files looked
   changed and every sync wanted to re-upload them.  The size decides
   now, and the content hash breaks the tie.
2. **The path inside a .strm must not carry the platform separator.**
   The background scan rewrote the files with `strmfile=#9-1-1\...`
   (Windows) while the cloud held `#9-1-1/...` (Android).  Same file,
   different bytes, different hash - the two boxes re-uploaded the
   library back and forth for ever.  The path is now always written
   with forward slashes.

## 17.1 What the implementation found later (2026-10-22)

Three defects of the phase-1 implementation, found while the two boxes were
being put on format 4.  All three are fixed; they are written down here
because the design text did not cover them.

1. **The provider lists the packs by their path, not by their name.**
   `listdir('/packs')` returns `packs/sha1_xxx.zip`, while the manifest
   names the pack `sha1_xxx.zip`.  The comparison never matched, so the
   cleanup of the superseded packs removed **every** pack (including the
   ones the manifest names) and built the path `/packs/packs/...`, which
   does not exist - the delete then failed silently.  Both places compare
   the base name now (r150).
2. **A missing pack is uploaded again, not refused.**  The wording of the
   test in В§12 said "refuse to proceed"; the implementation uploads the
   pack again instead.  Refusing would have left the other box with an
   index and no files, and the merge trusts the index: it would have
   looked like a library that is already in sync.
3. **A relative path in the VFS.**  Kodi resolves a path without a drive
   and without a protocol against the running script ("script://...") and
   every read of it fails.  The file operations refuse such a path now and
   log the caller (r151).
