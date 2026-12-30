# Task: datum axes and dimension tolerances

Repository: OlegUshakov-pl/FreeShape, branch `dev`. Python + PySide6.
Do Part A and Part B as separate stages. After each one run the tests and stop for my check.

## Part A: datum axes (part studio)

### Current state
- Datum planes exist as a feature: `run_plane` / `state.planes` (`freeshape/features.py`),
  toolbar button "Plane" (`ui/mainwindow.py`). There is no datum axis feature.
- `resolve_axis()` already finds the axis of a round face or circular edge.

### Goal
Two toolbar buttons next to "Plane":
1. **Middle axis**: the axis lies halfway between two picked surfaces.
   - Two parallel flat faces (or planes): the axis lies in the mid plane, through the middle of the two faces.
     It runs along their longer side; a "Turn 90°" checkbox switches to the other direction.
   - Two round faces or circular edges with parallel axes (e.g. two holes): the axis is parallel to them,
     halfway between.
   - Anything else (not parallel, mixed types): show an error, create nothing.
2. **Circle axis**: pick a circular edge or a round face (cylinder, cone). The axis goes through its center.

### Requirements
- A new feature `axis`, handled like `plane`: in the feature list, editable, renamable, deletable,
  hideable, saved in the document, updated when the model changes. Lost reference: feature error, no crash.
- Drawn as a dash-dot line slightly longer than the referenced geometry.
- Pickable wherever an axis is accepted now (revolve, circular pattern, etc.): add the reference kind
  to `resolve_axis()` and to the picking code in `ui/dialogs.py`.

## Part B: tolerances in the drawing dimension dialog

### Current state
- `DimDialog` (`ui/drawing_ui.py`) has Decimal places, Before, After, Text.
- `dim_text()` and the DXF export are in `freeshape/drawing.py`.

### Library
Port `web/src/iso286.js` from D:\ai_projects\Axion\web\src\iso286.js to `freeshape/iso286.py`
(pure Python, no dependencies). Copy the tables exactly, do not retype values from memory.
Keep the MIT notice and the source named in the file header in `THIRD-PARTY-NOTICES.txt`.
- Uppercase `JS` must work (the JS version returns nothing for `JS7`).
- Unsupported size or class: return None, never raise.

### Dialog
New field "Tolerance" with modes:
- None
- Symmetric: ±value
- Deviations: upper and lower
- ISO fit: class (H7, g6, …) with a choice of what to show: `H7`, `+0.021 / 0`, or both.
  The nominal size is the measured value. Show a preview of the deviations.

### Output
- Upper deviation above lower, smaller text, next to the value. Zero is written as `0`.
- Works for linear, diameter and radius dimensions (radius: only Symmetric and Deviations).
  Angles: only Symmetric and Deviations, in degrees.
- Screen, PDF and DXF show the same. ISO deviations are recalculated when the model size changes.
- Old files and existing prefix / suffix / text behave as before. If "Text" overrides the value,
  the tolerance is still added after it, but ISO fit still uses the measured size.

## Rules
- UI text through `tr()` / `N_()`, add Russian strings (`docs/TRANSLATING.md`).
- No new dependencies, no unrelated refactoring.
- Tests: `tests/test_datum_axis.py` (parallel faces, two holes, rejected pairs), `tests/test_iso286.py`. Required values in mm (upper / lower):
  25 H7 +0.021/0, 25 g6 -0.007/-0.020, 25 k6 +0.015/+0.002, 25 p6 +0.035/+0.022,
  25 JS7 +0.0105/-0.0105, 100 H7 +0.035/0.

## Done when
1. An axis built from a cylinder can be used for a circular pattern.
2. On a 100 x 40 x 20 block, Middle axis on the two faces 20 apart runs along the 100 mm side, at 10 mm.
3. A 25 mm diameter on a drawing with H7 shows the deviations, also after saving and in PDF and DXF.
