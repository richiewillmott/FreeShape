# Building FreeShape

This is for people who want to run FreeShape from its source code, change it, or make the installers themselves.
To just **use** FreeShape, download it from the [latest release](https://github.com/richiewillmott/FreeShape/releases/latest)
instead — see the [README](README.md).

## Run from source

You need Python 3.10–3.13 (64-bit) from https://www.python.org. On Windows, tick "Add python.exe to PATH" when installing.

Then just start it — **the first run installs everything automatically**:

- **Windows:** double-click `run_freeshape.bat`
- **Mac / Linux:** run `./run_freeshape.sh` (or `python3 start.py`)

The first start creates a private `.venv` folder next to the app and downloads OpenCascade, Qt and the
other requirements, simulation's included (about 450 MB, a few minutes). After that it opens straight away. To open a file:
`python start.py examples/bracket.fshape`. To reinstall from scratch, delete the `.venv` folder.

If you'd rather manage it yourself: `pip install -r requirements.txt` then `python -m freeshape`.

**Simulation** needs three of those requirements: **gmsh** (the mesher, with its own native library), **SciPy** and
**scikit-fem**. Without them FreeShape still runs, and the Simulation button says what's missing. On Linux, gmsh's
library needs the system's GLU and a few X11 libraries — on Debian / Ubuntu
`sudo apt install libglu1-mesa libxrender1 libxcursor1 libxfixes3 libxext6 libxft2 libxinerama1 libgomp1` (desktops
usually have them already).

## Make a Windows program (.exe)

Double-click **`build_exe.bat`** (Windows). It uses the same Python setup, then packs everything — OpenCascade,
Qt, the logo and icons — into **`dist\FreeShape\FreeShape.exe`**, which runs on any 64-bit Windows PC without
Python. It also makes **`dist\FreeShape-portable-<version>.zip`** (unzip anywhere and run). If
[Inno Setup](https://jrsoftware.org/isdl.php) (free) is installed it also builds **`dist\FreeShape-Setup-<version>.exe`**,
a normal installer with Start-menu and desktop shortcuts, FreeShape icons on `.fshape` / `.fasm` files
(double-click to open them) and FreeShape in "Open with" for STEP files. The first build takes 5–10 minutes;
the app folder is large (about 1.2 GB, mostly the geometry engine; simulation adds about 130 MB), the installer
much smaller.

**The self-test.** Every build checks the packed app with `FreeShape --self-test result.txt` (it writes `OK`, or what
failed): the geometry engine and display libraries load, and two small simulations — a cantilever against beam theory
and heat along a bar — give the textbook answers, so a build where gmsh, SciPy or scikit-fem didn't get packed in
fails there rather than on someone's computer.

## Automatic builds on GitHub (Windows, Mac and Linux)

You don't need to build anything by hand: **publishing a release on GitHub** builds the Windows installer, the Mac
`.dmg` (Apple Silicon) and the Linux AppImage on GitHub's own computers, checks each one starts, and attaches all
three to the release (`.github/workflows/mac.yml`). **Actions → Build (Windows, Mac, Linux) → Run workflow** makes a
test build instead, with the files, a screenshot of FreeShape running on the Mac and the logs on a private
*Test builds* draft release (only you can see it). On a Mac of your own, `bash packaging/mac/build_mac.sh` builds the Mac app locally.

## Make a Flatpak

From an AppImage (the release's, or your own from the section below), with `org.flatpak.Builder` and the
`org.freedesktop.Sdk//25.08` SDK installed (`flatpak install --user flathub org.flatpak.Builder
org.freedesktop.Sdk//25.08`; a system `flatpak-builder` is used instead if it is 1.4 or newer — older ones stop at
*appstream-compose*, which the 25.08 SDK no longer has), run **`bash packaging/flatpak/build_flatpak.sh dist/FreeShape-<version>-x86_64.AppImage`**.
It makes **`dist/FreeShape-<version>-x86_64.flatpak`**, with the menu entry, logo, file types and their icons; install
it with `flatpak install --user dist/FreeShape-<version>-x86_64.flatpak`. The release workflow builds it too. (It is
for GitHub releases: Flathub doesn't take it — Flathub builds everything from source, and its rules don't allow
AI-assisted manifests.) The file types' document icons come from `packaging/linux/mime-icons`; if the `.ico` files in
`freeshape/assets` change, run `python packaging/linux/make_mime_icons.py` to remake them.

## Make a Linux AppImage

On Linux, with the requirements and PyInstaller installed (`python3 -m pip install -r requirements.txt pyinstaller`),
run **`bash packaging/linux/build_appimage.sh`**. It packs FreeShape, checks the packed app with its self-test and
makes **`dist/FreeShape-<version>-x86_64.AppImage`** (about 250 MB). Install the libraries gmsh needs (see *Run from
source*) before building, so they're packed in with it. An AppImage runs on Linux systems at least as new as the
one it was built on, so build on the oldest distro you want to support.

## Make a Debian / Ubuntu package (.deb)

On Debian or Ubuntu, with the same requirements installed, run **`bash packaging/linux/build_deb.sh`**. It makes
**`dist/freeshape_<version>_amd64.deb`**: FreeShape in `/opt/freeshape`, a `freeshape` command, the menu entry and
icons, and `.fshape` / `.fasm` / `.fdwg` files set to open with it. Install it with
`sudo apt install ./dist/freeshape_<version>_amd64.deb`. (`SKIP_PYINSTALLER=1` reuses the app the AppImage build
just packed.) Releases get a .deb automatically; for a release made before that, run **Actions → Debian package →
Run workflow** with its tag (e.g. `v3.0.0`), and the .deb is attached to that release.

The **Debian package compatibility** workflow builds on Ubuntu 22.04, inspects the package layout, then
installs, runs the headless self-test and removes the same package in Debian 12/13 and Ubuntu 24.04/26.04.
It does not publish releases or replace interactive desktop/OpenGL testing.

## Where things are in the code

```
freeshape/
  kernel.py      OpenCascade wrappers: extrude, revolve, booleans, fillet, shell, regions, tessellation, STEP/STL
  sketch.py      sketch model + constraint solver
  sketch_ops.py  sketch fillet, offset, slot, mirror and patterns
  expr.py        numbers with units, expressions and #variables
  measure.py     measurements between faces, edges and parts
  features.py    feature implementations and reference re-finding
  document.py    feature list, rollback, cached regeneration, undo/redo, save/load
  drawing.py     2D drawings: views (hidden-line removal), dimensions, title block, DXF export
  sheetmetal.py  sheet metal: panels and bends, flanges, exact flat patterns, flat-pattern DXF
  dxf.py         a small DXF (AutoCAD R12) writer
  assembly.py    assemblies: instances, mate connectors, the mate solver, interference, BOM, .fasm files
  ui/            Qt interface: viewport (OpenGL), sketcher, feature dialogs, panels, main window
tests/               headless tests (python -m pytest tests)
examples/            example documents (bracket, hinge assembly) and the scripts that build them
```

## Tests

`python -m pytest tests` runs the automatic tests (no window needed). They also run on every Mac build on GitHub.
