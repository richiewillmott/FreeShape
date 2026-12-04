# FreeShape

**Parametric CAD that works like Onshape, but free, offline and yours.** Windows, Mac and Linux. No cloud, no
account, no public-by-default designs.

![FreeShape demo: change a number and the part rebuilds, surfaces that turn into a solid, a gear assembly with an exploded view, and a 2D drawing](docs/images/freeshape_demo.gif)

**[⬇ Download the latest release](https://github.com/richiewillmott/FreeShape/releases/latest)** · [User guide](docs/USER_GUIDE.md) · [What's new](CHANGES.md)

## Why

Onshape is great to use but cloud-only. FreeCAD is free and local but hard to love. FreeShape sits in between:
the Onshape workflow — feature list, sketcher, mates, drawings — running on your own computer, on the same
OpenCascade kernel FreeCAD uses, so you get real B-rep solids and proper STEP files.

## What you can do

- **Part Studios** — constrained sketches (polygons, conics, splines, DXF and image import …); extrude, revolve,
  sweep and loft as solids, surfaces or thin walls; fillets, chamfers, shell, draft, ribs, holes and real ISO threads;
  surface tools (fill, thicken, enclose, offset); move or delete faces of imported parts; springs along a helix;
  patterns, mirror, booleans, split; variables with units, and variables *measured from the model* that follow every
  change.
- **Assemblies** — Onshape-style mates, sub-assemblies, gear / rack / screw relations, a standard parts library
  (ISO screws, nuts, bearings), exploded views, interference check and bill of materials.
- **Drawings** — projected, section and detail views, dimensions that follow the model, parts lists and balloons;
  export **PDF** or **DXF with real AutoCAD dimensions**.
- **Sheet metal** — flanges, hems, jogs and tabs, exact flat patterns with bend lines, and nesting on stock
  sheets for laser cutting.
- **Configurations, derived parts and version history** — many sizes from one table, and a readable *what
  changed* between any two versions, shown in 3D.
- **Import and export** — STEP (with colours, fast even with hundreds of parts), STL for 3D printing, BREP;
  pictures (PNG) with a transparent background.
- **Plugins and scripts** — ready-made Gridfinity bins, timing pulleys, gears, Lighten pockets, laser-cut boxes and
  batch export, or write your own in Python ([PLUGINS.md](PLUGINS.md)); export any project as a Python script that
  builds it again.

| Part Studio | Assemblies | Drawings | Sheet metal |
|---|---|---|---|
| ![](docs/screenshot.png) | ![](docs/images/assembly.png) | ![](docs/images/drawing.png) | ![](docs/images/sheet_metal.png) |

## New in 2.9

- **Extrude along any direction** — an edge, axis, flat face or plane — with a starting offset and a second end that
  has its own arrow.
- **Holes from any number of sketches**, each flipped as you like, starting where they go into the part — and nut
  pockets (hex or square) for captive nuts.
- **Loft to a point**, and *Normal to profile* start / end conditions.
- **Fillet without tangent propagation**, **Boolean offset** (a clearance round what you subtract), **Face split**.
- **Mate connectors placed as in Onshape** — every place on a face shown under the mouse, and their axes realigned to
  an edge, axis, face or plane.
- **Selection boxes as Onshape's**, and the mouse wheel to change a number box's value.

### New in 2.8

- **Save image** — the 3D view as a PNG with a transparent background, up to three times as sharp as the screen.
- **Named views** can be used in drawings, and shared by every file on your computer.
- **Parts list in sections** — solids, compounds, surfaces and curves, each with an eye to hide or show them all.
- **Sketch patterns with a live preview** — any number of curves, lines included, in one or two directions; and box
  selection in more sketch tools.
- **More to pick as an axis** — round faces and mate connectors, as well as edges and sketch lines.
- **Update notice** — FreeShape tells you when there's a newer release; whether to get it is up to you.

Release notes: [2.9.0](docs/releases/2.9.0.md), [2.8.1](docs/releases/2.8.1.md), [2.8.0](docs/releases/2.8.0.md), [2.7.0](docs/releases/2.7.0.md). Full history in [CHANGES.md](CHANGES.md).

## Install

Grab the file for your system from the [latest release](https://github.com/richiewillmott/FreeShape/releases/latest):

| | File | First run |
|---|---|---|
| **Windows** | `FreeShape-Setup-<version>.exe` (or the portable zip) | SmartScreen warning: **More info → Run anyway** |
| **Mac** (Apple Silicon) | `FreeShape-<version>-mac-arm64.dmg` | Drag to Applications, then right-click → **Open** |
| **Linux** | `FreeShape-<version>-x86_64.AppImage` | `chmod +x` it and run; or `am -i freeshape` |
| **Debian / Ubuntu** | `freeshape_<version>_amd64.deb` | `sudo apt install ./freeshape_<version>_amd64.deb`, then FreeShape is in your app menu |
| **Flatpak** (Bazzite, Fedora Silverblue, SteamOS, Mint …) | `FreeShape-<version>-x86_64.flatpak` | `flatpak install --user FreeShape-<version>-x86_64.flatpak` (or double-click it) — FreeShape in your app menu, and its files with their own icons, opening in it |

The Flatpak is attached to each release (it isn't on Flathub). Update by installing the next release's file the same
way; `flatpak uninstall io.github.richiewillmott.FreeShape` removes it.

Prefer the AppImage on a system without `.deb` support? Put `install_user.sh` (from the release, or
[packaging/linux](packaging/linux/install_user.sh)) next to it and run `bash install_user.sh`. It sets up what the
Windows installer does — the menu entry and logo, `.fshape` / `.fasm` / `.fdwg` files with their own icons, and
double-click to open — all in your home folder, no root needed. It works alongside Gear Lever too: if Gear Lever has
already put FreeShape in your menu, it keeps that and adds the file types. `bash install_user.sh --uninstall` undoes
it.

The installers aren't code-signed yet, hence the warnings. If the AppImage says FUSE is missing, run it with
`--appimage-extract-and-run` or install `libfuse2`. To run from source or build it yourself, see
[BUILDING.md](BUILDING.md).

When it starts, FreeShape asks GitHub whether there's a newer release and shows a notice if so; nothing is downloaded
or installed, and *Help* turns it off.

## Know Onshape? You already know FreeShape

Right-drag rotates, middle-drag pans, the wheel zooms. Select a plane and press `Shift+S` to sketch; `L`, `R`,
`C`, `D` draw lines, rectangles, circles and dimensions. `S` opens your tools at the mouse, `Tab` picks what's
behind, `P` hides the planes. Double-click any feature to edit it, and drag the rollback bar through history. Type
`#name` in any box to use a variable.

Everything else — every tool, key and option — is in the **[user guide](docs/USER_GUIDE.md)**. Option-by-option
progress against Onshape is tracked in [FEATURE_PARITY.md](FEATURE_PARITY.md).

## Honest limits

FreeShape is a capable tool for hobby, prototyping and small-business work, not a drop-in Onshape replacement:
no FeatureScript (Python plugins and scripts instead), no flexible sub-assemblies or mate limits yet, no real-time
collaboration or cloud (on purpose), and references are re-found by geometry, so a drastic upstream change can
occasionally make a later feature need re-picking (it turns red rather than using the wrong edge). The full list is in the [user guide](docs/USER_GUIDE.md#honest-limits).

## Licence

Free software under the **GNU GPL v3** — use it for anything, share it, change it; if you share a changed version,
share its source too. See [LICENSE](LICENSE). Built on OpenCascade and Qt / PySide6
([THIRD-PARTY-NOTICES.txt](THIRD-PARTY-NOTICES.txt)).

Copyright © 2026 Richard Willmott. Made with a lot of help from Claude.
