"""Packs FreeShape's logo and document icons into the end of install_user.sh, so that script works on its own
(downloaded next to the AppImage). Run it again if the icons in freeshape/assets change:

    python packaging/linux/embed_icons.py
"""
import base64
import io
import os
import tarfile

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(HERE, "..", "..", "freeshape", "assets")
SCRIPT = os.path.join(HERE, "install_user.sh")
SIZES = (48, 128, 256)
DOCS = {"part": "fshape_doc.ico", "assembly": "fasm_doc.ico", "drawing": "fdwg_doc.ico"}


def _png(im):
    out = io.BytesIO()
    im.convert("RGBA").save(out, "PNG", optimize=True)
    return out.getvalue()


def _add(tar, name, data):
    info = tarfile.TarInfo(name)
    info.size = len(data)
    info.mtime = 0
    tar.addfile(info, io.BytesIO(data))


def main():
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for s in SIZES:
            with open(os.path.join(ASSETS, f"logo_{s}.png"), "rb") as f:
                _add(tar, f"icons/apps/{s}/freeshape.png", f.read())
            for kind, ico in DOCS.items():
                im = Image.open(os.path.join(ASSETS, ico))
                im.size = (s, s)                       # pick that size out of the .ico
                _add(tar, f"icons/mimetypes/{s}/{kind}.png", _png(im.copy()))
    payload = base64.encodebytes(buf.getvalue()).decode()
    with open(SCRIPT) as f:
        text = f.read()
    head = text.split("\n__ICONS__\n")[0].rstrip("\n") + "\n"
    with open(SCRIPT, "w") as f:
        f.write(head + "__ICONS__\n" + payload)
    print(f"Packed {len(buf.getvalue())} bytes of icons into {SCRIPT}")


if __name__ == "__main__":
    main()
