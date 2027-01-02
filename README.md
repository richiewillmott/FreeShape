# FreeShape

## A fork of [Richie Willmott](https://github.com/richiewillmott) [FreeShape](https://github.com/richiewillmott/FreeShape).

---
**Parametric CAD that works like Onshape, but free, offline and yours.** Windows, Mac and Linux, or
[in your browser (beta)](https://freeshape.github.io/). No cloud, no account, no public-by-default designs.

![FreeShape demo: change a number and the part rebuilds, sketch lines that become surfaces and then a solid, a gear train that turns and explodes, stress and heat simulation, and a 2D drawing](docs/images/freeshape_demo.gif)

**[⬇ Download the latest release](https://github.com/richiewillmott/FreeShape/releases/latest)** · **[▶ Try it in your browser (beta)](https://freeshape.github.io/)** · [User guide](docs/USER_GUIDE.md) · [What's new in 3.4](docs/releases/3.4.0.md)

## Why

Onshape is great to use but cloud-only. FreeCAD is free and local but hard to love. FreeShape sits in between:
the Onshape workflow — feature list, sketcher, mates, drawings — running on your own computer, on the same
OpenCascade kernel FreeCAD uses, so you get real B-rep solids and proper STEP files.

## What you can do

- **Part Studios** — constrained sketches (splines, conics, DXF and image import …); extrude, revolve, sweep and loft
  as solids, surfaces or thin walls; fillets, chamfers, shell, draft, ribs, holes and real ISO threads; surface tools;
  patterns, mirror, booleans; frames from standard sections with trims, gussets, end caps and a cut list;
  variables with units, including ones *measured from the model*.
- **Assemblies** — Onshape-style mates, sub-assemblies, gear / rack / screw relations, a standard parts library
  (ISO screws, nuts, bearings), exploded views, interference check and bill of materials.
- **Drawings** — projected, section and detail views, dimensions that follow the model, parts lists and balloons;
  export **PDF** or **DXF with real AutoCAD dimensions**.
- **Sheet metal** — flanges, hems, jogs and tabs, exact flat patterns with bend lines, and nesting for laser cutting.
- **Simulation** — stress, deflection and safety factor under load; temperatures and a heatsink's °C/W.
- **Configurations, derived parts and version history** — many sizes from one table, and a readable *what changed*
  between any two versions, shown in 3D.
- **Import and export** — STEP (with colours), STL both ways (meshes come in as solids you can model on), BREP, and
  PNG pictures with a transparent background.
- **Plugins and scripts** — Gridfinity bins, timing pulleys, gears, laser-cut boxes and more, or write your own in
  Python ([PLUGINS.md](PLUGINS.md)).
- **In your language** — English, German, Spanish, French, Italian, Japanese, Russian or Simplified Chinese
  (View ▸ Language).

| Part Studio | Assemblies | Drawings |
|:---:|:---:|:---:|
| ![A part in the Part Studio](docs/screenshot.png) | ![A gear assembly](docs/images/assembly.png) | ![A 2D drawing with dimensions](docs/images/drawing.png) |
|    **Sheet metal** | **Stress simulation** | **Heat simulation** |
| ![A sheet metal part and its flat pattern](docs/images/sheet_metal.png) | ![Stress simulation: an aluminium bracket held by its bolt hole, 400 N on its base, coloured by von Mises stress with a safety factor of 2.1](docs/images/simulation_stress.png) | ![Heat simulation: a finned aluminium heatsink with 15 W into its pad, in still air, coloured by temperature, 3.71 °C/W](docs/images/simulation_heat.png) |

## New in 3.4

- **FreeShape Online (beta)** — [try it in your browser](https://freeshape.github.io/), with nothing to install and no
  account. It runs completely on your own computer, not on a server, and your files stay on your PC like normal.
- **Roll the view by dragging** — Shift+right-drag turns the model about the middle of the screen.
- **Better feature dialogs** — tall ones scroll, picked faces fade as you preview, and lost picks clear in one go.
- **Sketches that behave** — pull joined lines apart by deleting their join, Equal and Tangent keep your first pick's
  size and place, and Delete and Fix do only what you'd expect.
- **Show seam edges**, foldable groups for plugin settings, and fixes for Up to ends, patterns and fillets.

[Release notes](docs/releases/3.4.0.md) · [user guide](docs/USER_GUIDE.md) · full history in [CHANGES.md](CHANGES.md).

## Install

Grab the file for your system from the [latest release](https://github.com/richiewillmott/FreeShape/releases/latest):

| | File | First run |
|---|---|---|
| **Windows** | `FreeShape-Setup-<version>.exe` (or the portable zip) | SmartScreen warning: **More info → Run anyway** |
| **Mac** (Apple Silicon) | `FreeShape-<version>-mac-arm64.dmg` | Drag to Applications, then right-click → **Open** |
| **Linux** | `FreeShape-<version>-x86_64.AppImage` | `chmod +x` it and run; or `am -i freeshape` |
| **Debian / Ubuntu** | `freeshape_<version>_amd64.deb` | `sudo apt install ./freeshape_<version>_amd64.deb` |
| **Flatpak** (Bazzite, Silverblue, SteamOS, Mint …) | `FreeShape-<version>-x86_64.flatpak` | `flatpak install --user FreeShape-<version>-x86_64.flatpak`, or double-click it |

- The installers aren't code-signed yet, hence the warnings.
- The Flatpak isn't on Flathub: update by installing the next release's file the same way, and remove it with
  `flatpak uninstall io.github.richiewillmott.FreeShape`.
- If the AppImage says FUSE is missing, run it with `--appimage-extract-and-run` or install `libfuse2`.
- **Can't install anything?** [FreeShape Online](https://freeshape.github.io/) (beta) runs in Chrome, Edge or
  Firefox. It runs completely on your own computer, not on a server, and opens and saves files on your PC like normal.
  It takes about 20–30 seconds to start, and has no simulation yet.
- To run from source or build it yourself, see [BUILDING.md](BUILDING.md).

When it starts, FreeShape asks GitHub whether there's a newer release and shows a notice if so; nothing is downloaded
or installed, and *Help* turns it off.

## Know Onshape? You already know FreeShape

Right-drag rotates (with `Shift`, it rolls), middle-drag pans, the wheel zooms. Select a plane and press `Shift+S` to
sketch; `L`, `R`, `C`, `D` draw lines, rectangles, circles and dimensions. `S` opens your tools at the mouse, `Tab` or
`` ` `` (Select other…) picks what's behind, `P` hides the planes. `Enter` accepts a feature and `Shift+Enter` accepts
it and starts another. Double-click any feature to edit it, and drag the rollback bar through history. Type `#name` in
any box to use a variable.

Everything else — every tool, key and option — is in the **[user guide](docs/USER_GUIDE.md)**. Option-by-option
progress against Onshape is tracked in [FEATURE_PARITY.md](FEATURE_PARITY.md).

## Honest limits

FreeShape is a capable tool for hobby, prototyping and small-business work, not a drop-in Onshape replacement:

- no FeatureScript (Python plugins and scripts instead), and no flexible sub-assemblies or mate limits yet;
- simulation is one part at a time, linear static stress and steady heat — no assemblies, contact or vibration yet;
- no real-time collaboration or cloud (on purpose);
- faces and edges an Extrude or Revolve made are tracked by name, like Onshape's (after the sketch curve each came
  from), and sketch regions by the curves around them, so resizing, holes, notches or a line drawn into a sketch
  afterwards carry through. Faces other features made (fillet rounds, holes) are still re-found by geometry, so a
  drastic change can occasionally make a feature on them need re-picking: a fillet or chamfer then keeps the edges
  it can still find and turns orange, other features turn red, rather than using the wrong edge.

The full list is in the [user guide](docs/USER_GUIDE.md#honest-limits).

## Licence

Free software under the **GNU GPL v3** — use it for anything, share it, change it; if you share a changed version,
share its source too. See [LICENSE](LICENSE). Built on OpenCascade and Qt / PySide6
([THIRD-PARTY-NOTICES.txt](THIRD-PARTY-NOTICES.txt)).

Copyright © 2026 Richard Willmott. Made with a lot of help from Claude.
