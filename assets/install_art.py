"""Install the add-on icon from the source artwork kept in assets/.

The icon is the 512x512 PNG shipped under resources/media/icon-<hash>.png and
named by <assets><icon> in addon.xml.  Kodi caches a texture by the asset path,
so the content hash is part of the file name: new artwork means a new path and
a new cache entry.  The source stays in assets/, which is excluded from the
build.

Run with: py -3 assets/install_art.py
"""
import hashlib
import io
import os
import re

from PIL import Image

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SOURCE = os.path.join(REPO, "assets", "addtolib_icon.png")
MEDIA = os.path.join(REPO, "resources", "media")
ADDON_XML = os.path.join(REPO, "addon.xml")
SIZE = 512


def main():
    image = Image.open(SOURCE)
    print("source:", image.format, image.mode, image.size,
          os.path.getsize(SOURCE), "bytes")
    if image.mode != "RGB":
        image = image.convert("RGB")
    if image.size != (SIZE, SIZE):
        image = image.resize((SIZE, SIZE), Image.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, "PNG", optimize=True)
    data = buffer.getvalue()
    name = "icon-%s.png" % hashlib.sha256(data).hexdigest()[:8]
    for old in os.listdir(MEDIA):
        if old.startswith("icon") and old.endswith(".png") and old != name:
            os.remove(os.path.join(MEDIA, old))
    with open(os.path.join(MEDIA, name), "wb") as stream:
        stream.write(data)
    with open(ADDON_XML, encoding="utf-8", newline="") as stream:
        text = stream.read()
    text = re.sub(r"<icon>[^<]*</icon>",
                  "<icon>resources/media/%s</icon>" % name, text, count=1)
    with open(ADDON_XML, "w", encoding="utf-8", newline="") as stream:
        stream.write(text)
    print("icon:", image.size, len(data), "bytes ->", name)


if __name__ == "__main__":
    main()
