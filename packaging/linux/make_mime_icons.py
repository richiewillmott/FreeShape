"""Saves FreeShape's document icons (part, assembly, drawing) as PNGs in packaging/linux/mime-icons, for the
Flatpak's file types. Run it again if the .ico files in freeshape/assets change:

    python packaging/linux/make_mime_icons.py
"""
import os

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "..", "..", "freeshape", "assets")
PNG_DIR = os.path.join(HERE, "mime-icons")
SIZES = (48, 128, 256)
DOCS = {"part": "fshape_doc.ico", "assembly": "fasm_doc.ico", "drawing": "fdwg_doc.ico"}


def main():
    for s in SIZES:
        os.makedirs(os.path.join(PNG_DIR, str(s)), exist_ok=True)
        for kind, ico in DOCS.items():
            im = Image.open(os.path.join(ASSETS, ico))
            im.size = (s, s)                           # pick that size out of the .ico
            im.copy().convert("RGBA").save(os.path.join(PNG_DIR, str(s), f"{kind}.png"), optimize=True)
    print(f"Wrote {len(SIZES) * len(DOCS)} icons to {PNG_DIR}")


if __name__ == "__main__":
    main()
