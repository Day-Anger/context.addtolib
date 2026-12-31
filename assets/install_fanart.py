"""Install the fanart from the source artwork kept in assets/.

The fanart is the JPEG shipped as fanart-<hash>.jpg in the add-on root and
named by <assets><fanart> in addon.xml, at one of the sizes the add-on rules
allow, RGB without alpha.  Kodi caches a texture by the asset path, so the
content hash is part of the file name: new artwork means a new path and a new
cache entry.  The source stays in assets/, which is excluded from the build.

Run with: py -3 assets/install_fanart.py
"""
import hashlib
import io
import os
import re

from PIL import Image

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(REPO, "assets", "addtolib_fanart.jpg")
ADDON_XML = os.path.join(REPO, "addon.xml")
ALLOWED = ((1280, 720), (1920, 1080), (3840, 2160))
QUALITY = 90


def main():
    image = Image.open(SOURCE)
    print("source:", image.format, image.mode, image.size,
          os.path.getsize(SOURCE), "bytes")
    if image.mode != "RGB":
        raise SystemExit(f"mode {image.mode}, the rules require RGB without alpha")
    size = image.size
    if size not in ALLOWED:
        fits = [candidate for candidate in ALLOWED
                if candidate[0] >= size[0] and candidate[1] >= size[1]]
        if not fits:
            raise SystemExit(f"size {size} is larger than every allowed size")
        target_size = min(fits, key=lambda s: s[0])
        image = image.resize(target_size, Image.LANCZOS)
        print(f"size {size} is not allowed, resized to {target_size}")
    buffer = io.BytesIO()
    image.save(buffer, "JPEG", quality=QUALITY, optimize=True)
    data = buffer.getvalue()
    name = "fanart-%s.jpg" % hashlib.sha256(data).hexdigest()[:8]
    for old in os.listdir(REPO):
        if old.startswith("fanart") and old.endswith(".jpg") and old != name:
            os.remove(os.path.join(REPO, old))
    with open(os.path.join(REPO, name), "wb") as stream:
        stream.write(data)
    with open(ADDON_XML, encoding="utf-8", newline="") as stream:
        text = stream.read()
    text = re.sub(r"<fanart>[^<]*</fanart>",
                  "<fanart>%s</fanart>" % name, text, count=1)
    with open(ADDON_XML, "w", encoding="utf-8", newline="") as stream:
        stream.write(text)
    print("fanart:", image.size, len(data), "bytes ->", name)


if __name__ == "__main__":
    main()
