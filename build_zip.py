# -*- coding: utf-8 -*-
# build_zip.py — сборка релизного zip прямо в папке проекта.
# Запуск: python build_zip.py [suffix]
# Результат: Target/context.addtolib-<version>.zip (первая запись — папка
# context.addtolib/). Версия читается из addon.xml (не хардкод).
# С суффиксом: Target/context.addtolib-<version>-<suffix>.zip (уникальное
# имя — обход устаревших кэшей Kodi, ключеванных по URL zip).
import json
import os
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
suffix = sys.argv[1] if len(sys.argv) > 1 else ''

# how many build archives to keep in Target/ - the folder is a build
# artifact, not a storage, and every build adds another megabyte
KEEP_ARCHIVES = 10


def prune_target(keep=KEEP_ARCHIVES):
  """Remove the older build archives."""
  target = os.path.join(ROOT, 'Target')
  if not os.path.isdir(target):
    return
  archives = [os.path.join(target, fn) for fn in os.listdir(target)
              if fn.startswith('context.addtolib-') and fn.endswith('.zip')]
  archives.sort(key=os.path.getmtime, reverse=True)
  for path in archives[keep:]:
    try:
      os.remove(path)
    except OSError:
      pass

with open(os.path.join(ROOT, 'addon.xml'), encoding='utf-8') as f:
    m = re.search(r'<addon\b[^>]*\bversion="([^"]+)"', f.read())
    if not m:
        raise SystemExit('build_zip: no version attribute in addon.xml')
    VERSION = m.group(1)

OUT = os.path.join(ROOT, 'Target', f'context.addtolib-{VERSION}{suffix and "-" + suffix or ""}.zip')

with open(os.path.join(ROOT, 'build_exclusions.json'), encoding='utf-8') as stream:
    _EXCLUSIONS = json.load(stream)
EXCLUDE_DIRS = frozenset(_EXCLUSIONS['dirs'])
EXCLUDE_FILES = frozenset(_EXCLUSIONS['files'])

if not os.path.isdir(os.path.join(ROOT, 'Target')):
    os.mkdir(os.path.join(ROOT, 'Target'))

def entry_info(path, arcname):
  """ZipInfo with the metadata the Windows builder writes.

  A Linux builder stamps entries as Unix (create_system=3, 0644); the
  archive has to look the same whichever machine built it.
  """
  info = zipfile.ZipInfo.from_file(path, arcname)
  info.create_system = 0
  info.external_attr = 0x81B60000
  info.compress_type = zipfile.ZIP_DEFLATED
  return info


with zipfile.ZipFile(OUT, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
    # папка аддона первой записью — требование Kodi (AddonInstaller.cpp)
    folder = zipfile.ZipInfo('context.addtolib/')
    folder.create_system = 0
    zf.writestr(folder, b'')
    for dirpath, dirnames, filenames in os.walk(ROOT):
        # sort dirnames too (filenames were already sorted) -
        # os.walk order is FS-dependent, the zip must be deterministic
        dirnames[:] = sorted(d for d in dirnames if d not in EXCLUDE_DIRS)
        for fn in sorted(filenames):
            if fn in EXCLUDE_FILES:
                continue
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, ROOT).replace('\\', '/')
            with open(full, 'rb') as stream:
                data = stream.read()
            zf.writestr(entry_info(full, 'context.addtolib/' + rel), data,
                        compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)

print(f'OK: {OUT} ({os.path.getsize(OUT)} bytes)')
prune_target()
print(f'OK: Target keeps the last {KEEP_ARCHIVES} archives')
