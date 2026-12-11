"""Feature parity with Onshape, tracked option by option — and the shared tools those options are built from.

Issue #27: go feature by feature; whenever an option turns out to be something several features have, build it
once as a shared tool and use it everywhere, so the same option never ends up written twice (or behaving two
different ways). Options that aren't built yet are still listed here, so the to-do list is a tree of shared
tools rather than one-off requests.

Run  python -m freeshape.parity  to rewrite FEATURE_PARITY.md from this file. tests/test_parity.py checks the
document is current and that every shared tool marked built points at real code.

Status: "done", "partial" (works with limits — see the note), "todo", "n/a" (not relevant to this feature).
"""
from __future__ import annotations

DONE, PARTIAL, TODO, NA = "done", "partial", "todo", "n/a"

# ----------------------------------------------------------------------------- shared tools
# id: (name, what it does, where the code is — "module:function" — or None while it's still to build)
SHARED = {
    "profiles": ("Profile picking", "Sketch regions and flat faces as profiles; sketch curves and edges for "
                 "surfaces / thin walls", "freeshape.body_options:profiles"),
    "creation": ("Creation type", "Solid / Surface / Thin from the same profiles",
                 "freeshape.body_options:profiles"),
    "thin": ("Thin wall", "Thicken curves or region outlines into a wall: one thickness either side or "
             "split, or two different thicknesses",
             "freeshape.body_options:thin_faces"),
    "surface_result": ("Surface bodies", "Open surfaces become their own surface bodies",
                       "freeshape.body_options:apply"),
    "merge": ("Merge with the model", "New / Add / Remove / Intersect", "freeshape.features:apply_body"),
    "merge_scope": ("Merge scope", "Choose which parts Add / Remove / Intersect act on",
                    "freeshape.ui.dialogs:_scope_field"),
    "end_blind": ("Blind / symmetric ends", "A set distance, one way or both ways equally",
                  "freeshape.kernel:extrude"),
    "end_through": ("Through all", "Far enough to go through every part", "freeshape.features:run_extrude"),
    "end_up_to": ("Up to next / face / part / vertex", "Stop at geometry, optionally short of it by an offset",
                  "freeshape.features:_sweep_up_to"),
    "second_end": ("Second end", "A second, independent end the other way, with any end type and its own "
                   "draft", "freeshape.features:run_extrude"),
    "flip": ("Opposite direction", "Reverse the direction", "freeshape.features:run_extrude"),
    "draft": ("Draft / taper", "Lean faces by an angle about a neutral plane", "freeshape.body_options:taper"),
    "axis": ("Axis / direction picking", "Sketch line, edge, round face, mate connector "
             "or world axis as an axis or direction",
             "freeshape.features:resolve_axis"),
    "edge_chains": ("Tangent chains", "Pick one edge or face, get the smooth chain it belongs to (OpenCascade "
                    "carries fillets, chamfers and drafts along it)", "freeshape.kernel:fillet"),
    "pattern_faces": ("Pattern / mirror faces", "Repeat or mirror the boss / pocket some faces make (found by "
                      "healing them away, as Delete face does)", "freeshape.features:face_feature_bodies"),
    "two_directions": ("Two directions", "A second direction (patterns) or second angle (revolve)",
                       "freeshape.features:run_linear_pattern"),
    "guides": ("Guide curves", "Extra curves a loft or sweep must follow", "freeshape.kernel:_pipe_shell"),
    "end_conditions_tangency": ("Start / end tangency", "Make a loft or sweep start/end normal or tangent to "
                                "a face", None),
    "loft_path": ("Loft along a path", "Sections placed along a path curve", "freeshape.kernel:loft_wires"),
    "surface_merge": ("Surface New / Add", "A new surface body, or sewn into the surfaces it meets",
                      "freeshape.body_options:_sew_into_surfaces"),
    "smart_selection": ("Smart selection", "Edges picked first make a surface; switching Solid ⇄ Thin / Surface "
                        "turns the faces into their outlines and back", "freeshape.ui.dialogs:FeatureDialog"),
    "mirror_end": ("Symmetric second end", "The other side is the first end mirrored over the sketch plane, "
                   "whatever its end type", "freeshape.features:run_extrude"),
    "frame_record": ("Frame segment records", "Each frame part's profile, cut length, end angles and axis, kept "
                     "through trims, end caps, moves, mirrors and patterns", "freeshape.frames:carry"),
    "count_rows": ("Numbered rows", "+ Add / − Remove rows of settings in a dialog (groups, columns, overrides)",
                   "freeshape.ui.dialogs:FeatureDialog"),
    "thicken": ("Thicken", "A solid from a face or surface: one side, the other, centred or two thicknesses",
                "freeshape.more_features:thicken_shape"),
    "profile_control": ("Profile control", "How a swept profile turns along the path (keep orientation, lock "
                        "to a direction or faces, follow a guide)", "freeshape.kernel:_pipe_shell"),
}

# ----------------------------------------------------------------------------- features, option by option
# feature: (name, [(option, shared tool id or None, status, note)])
FEATURES = {
    "extrude": ("Extrude", [
        ("Solid", "creation", DONE, ""),
        ("Surface", "creation", DONE, "from sketch curves, edges or region outlines"),
        ("Thin", "thin", DONE, "both sides equally, or one side"),
        ("Thin — two different thicknesses", "thin", DONE, ""),
        ("Faces and sketch regions", "profiles", DONE, ""),
        ("Sketch curves and edges", "profiles", DONE, "for Surface and Thin"),
        ("Edges picked first make a surface; Solid ⇄ Thin / Surface keeps the selection", "smart_selection", DONE, ""),
        ("Surface: New / Add", "surface_merge", DONE, ""),
        ("Blind", "end_blind", DONE, ""),
        ("Symmetric", "end_blind", DONE, ""),
        ("Through all", "end_through", DONE, ""),
        ("Up to next / face / part / vertex", "end_up_to", DONE, "Solid, Thin and Surface"),
        ("Offset from the up-to face", "end_up_to", DONE, "'Stop short by' — up to face and vertex; up to part "
         "and next stop short along the extrude (no going past)"),
        ("Opposite direction", "flip", DONE, ""),
        ("Direction", None, DONE, "along an edge, sketch line or axis, or square to a flat face or plane"),
        ("Starting offset", None, PARTIAL, "a distance from the sketch; Onshape can also start at a face or vertex"),
        ("Draft", "draft", DONE, "Blind, Symmetric and Through all"),
        ("Second end position", "second_end", DONE, "Blind, Through all or any Up to; its own Opposite direction"),
        ("Second end draft", "draft", DONE, "its own angle"),
        ("Second end: Symmetric (mirror of the first end, any type)", "mirror_end", DONE, ""),
        ("New / Add / Remove / Intersect", "merge", DONE, ""),
        ("Merge scope", "merge_scope", DONE, ""),
    ]),
    "revolve": ("Revolve", [
        ("Solid", "creation", DONE, ""),
        ("Surface", "creation", DONE, ""),
        ("Thin", "thin", DONE, ""),
        ("Faces and sketch regions", "profiles", DONE, ""),
        ("Sketch curves and edges", "profiles", DONE, "for Surface and Thin"),
        ("Edges picked first make a surface; Solid ⇄ Thin / Surface keeps the selection", "smart_selection", DONE, ""),
        ("Surface: New / Add", "surface_merge", DONE, ""),
        ("Revolve axis", "axis", DONE, ""),
        ("Full", None, DONE, ""),
        ("One direction", None, DONE, ""),
        ("Symmetric", None, DONE, ""),
        ("Two directions (second angle)", "two_directions", DONE, ""),
        ("Up to next / face / part / vertex", "end_up_to", DONE, "Solid, Thin and Surface"),
        ("Up to … mirrored both ways (symmetric)", "mirror_end", DONE, ""),
        ("Opposite direction", "flip", DONE, ""),
        ("New / Add / Remove / Intersect", "merge", DONE, ""),
        ("Merge scope", "merge_scope", DONE, ""),
    ]),
    "sweep": ("Sweep", [
        ("Solid", "creation", DONE, ""),
        ("Surface", "creation", DONE, ""),
        ("Thin", "thin", DONE, ""),
        ("Faces and sketch regions", "profiles", DONE, ""),
        ("Sketch curves and edges", "profiles", DONE, "for Surface and Thin"),
        ("Edges picked first make a surface; Solid ⇄ Thin / Surface keeps the selection", "smart_selection", DONE, ""),
        ("Surface: New / Add", "surface_merge", DONE, ""),
        ("Path", None, DONE, ""),
        ("Profile control", "profile_control", DONE, "normal to path, keep orientation, lock to a direction "
         "or to faces"),
        ("Guide curves", "guides", PARTIAL, "one guide curve"),
        ("New / Add / Remove / Intersect", "merge", DONE, ""),
        ("Merge scope", "merge_scope", DONE, ""),
    ]),
    "loft": ("Loft", [
        ("Solid", "creation", DONE, ""),
        ("Surface", "creation", DONE, ""),
        ("Thin", "thin", DONE, ""),
        ("Profiles in order", "profiles", DONE, "regions, faces and sketch curves"),
        ("A point as the first or last profile", None, DONE, "a sketch point or vertex"),
        ("Surface: New / Add", "surface_merge", DONE, ""),
        ("Ruled (straight) sides", None, DONE, ""),
        ("Guide curves", "guides", TODO, "OpenCascade's loft has no guide curves — needs a different surfacing "
         "approach"),
        ("Start / end conditions", "end_conditions_tangency", PARTIAL, "Normal to profile, with a magnitude "
         "(an extra section just off the end profile); OpenCascade's loft has no tangent-to-face control"),
        ("Path", "loft_path", DONE, ""),
        ("New / Add / Remove / Intersect", "merge", DONE, ""),
        ("Merge scope", "merge_scope", DONE, ""),
    ]),
    "fillet": ("Fillet", [
        ("Edges and faces", None, DONE, ""),
        ("Constant radius", None, DONE, ""),
        ("Tangent propagation", "edge_chains", DONE, "a checkbox: off rounds just the picked edges (straight "
         "edges between flat faces)"),
        ("Conic / curvature cross-section", None, TODO, "OpenCascade fillets are circular-section only"),
        ("Variable radius", None, PARTIAL, "start and end radii (either can be an expression); Onshape also allows "
         "radii at points"),
    ]),
    "chamfer": ("Chamfer", [
        ("Edges and faces", None, DONE, ""),
        ("Equal distance", None, DONE, ""),
        ("Two distances", None, DONE, "with Flip sides"),
        ("Distance and angle", None, DONE, ""),
        ("Tangent propagation", "edge_chains", DONE, "a checkbox: off bevels just the picked edges"),
    ]),
    "shell": ("Shell", [
        ("Faces to remove", None, DONE, ""),
        ("Thickness", None, DONE, ""),
        ("Shell outward", None, DONE, ""),
    ]),
    "draft": ("Draft", [
        ("Faces to draft", None, DONE, ""),
        ("Neutral plane", "draft", DONE, ""),
        ("Pull direction / flip", "draft", DONE, ""),
        ("Tangent propagation", "edge_chains", DONE, ""),
        ("Parting line draft", None, TODO, "a substantial feature of its own"),
    ]),
    "hole": ("Hole", [
        ("Simple / counterbore / countersink", None, DONE, ""),
        ("ISO clearance and tapped sizes", None, DONE, ""),
        ("Modelled thread", None, DONE, ""),
        ("Through all / blind", "end_blind", DONE, ""),
        ("Up to next / face / vertex", "end_up_to", DONE, "with 'Stop short by'"),
        ("Drill point", None, DONE, ""),
        ("Sketch points from several sketches", None, DONE, "or a whole sketch"),
        ("Flip the direction of single holes", None, DONE, ""),
        ("Your own counterbore / countersink size on ISO holes", None, DONE, "and the countersink angle"),
        ("Nut pocket (FreeShape extra)", None, DONE, "hex or square, ISO sizes or your own, from either end"),
        ("Starts where it goes into the part", None, DONE, "not at a sketch point off in the air; on a curved "
         "face the head and nut are kept wholly in the material — or Start from the sketch plane"),
        ("Mate connectors as hole positions", None, TODO, ""),
    ]),
    "linear_pattern": ("Linear pattern", [
        ("Parts", None, DONE, ""),
        ("Features", None, DONE, ""),
        ("Faces", "pattern_faces", DONE, ""),
        ("Direction", "axis", DONE, ""),
        ("Second direction", "two_directions", DONE, ""),
        ("New / Add / Remove / Intersect", "merge", DONE, ""),
        ("Merge scope", "merge_scope", DONE, ""),
    ]),
    "circular_pattern": ("Circular pattern", [
        ("Parts", None, DONE, ""),
        ("Features", None, DONE, ""),
        ("Faces", "pattern_faces", DONE, ""),
        ("Axis", "axis", DONE, ""),
        ("Angle and count", None, DONE, ""),
        ("New / Add / Remove / Intersect", "merge", DONE, ""),
        ("Merge scope", "merge_scope", DONE, ""),
    ]),
    "curve_pattern": ("Curve pattern", [
        ("Parts", None, DONE, ""),
        ("Features", None, DONE, ""),
        ("Faces", "pattern_faces", DONE, ""),
        ("Path (sketch curves or edges)", None, DONE, ""),
        ("Count, spread or distance apart", None, DONE, ""),
        ("Turn with the path / keep orientation", None, DONE, ""),
        ("New / Add / Remove / Intersect", "merge", DONE, ""),
        ("Merge scope", "merge_scope", DONE, ""),
    ]),
    "point_pattern": ("Point pattern", [
        ("Parts", None, DONE, ""),
        ("Features", None, DONE, ""),
        ("Faces", "pattern_faces", DONE, ""),
        ("Locations (vertices, sketch points)", None, DONE, ""),
        ("Reference point", None, DONE, "optional: else the middle of what's patterned"),
        ("New / Add / Remove / Intersect", "merge", DONE, ""),
        ("Merge scope", "merge_scope", DONE, ""),
    ]),
    "move": ("Transform", [
        ("Translate by line", "axis", DONE, "by the line's own length, or between two points"),
        ("Translate by distance", "axis", DONE, ""),
        ("Translate by XYZ", None, DONE, ""),
        ("Transform by mate connectors", None, DONE, ""),
        ("Rotate", "axis", DONE, ""),
        ("Copy in place", None, DONE, ""),
        ("Scale", None, DONE, "uniform, about a point or the origin; a scaled sheet metal part becomes a plain "
         "part"),
        ("Copy part", None, DONE, "'Keep the original'; sheet metal parts moved, turned or copied stay sheet metal"),
        ("Translate from point to point", None, DONE, "FreeShape extra"),
    ]),
    "mate_connector": ("Mate connector", [
        ("On a face, edge or vertex", None, DONE, ""),
        ("Points of the face to choose from (Shift)", None, DONE, "middle, corners, edge middles, round-edge "
                                                                  "centres; a round face's axis ends"),
        ("Places shown under the mouse; a click takes the nearest; Shift locks the face", None, DONE,
         "the place a click would take is drawn as the connector"),
        ("Flip primary axis", "flip", DONE, ""),
        ("Rotate about Z", None, DONE, ""),
        ("Realign primary / secondary axis", None, DONE, "along an edge, axis, flat face or plane"),
        ("Move along X / Y / Z", None, DONE, ""),
        ("Used by Transform", None, DONE, ""),
        ("Used in assemblies", None, TODO, "assemblies make their own from what you click"),
        ("Owner part / Point pattern of mate connectors", None, TODO, ""),
    ]),
    "mirror": ("Mirror", [
        ("Parts", None, DONE, ""),
        ("Features", None, DONE, ""),
        ("Faces", "pattern_faces", DONE, ""),
        ("Mirror plane", None, DONE, ""),
        ("New / Add / Remove / Intersect", "merge", DONE, ""),
        ("Merge scope", "merge_scope", DONE, ""),
    ]),
    "thicken": ("Thicken", [
        ("Surfaces and faces", None, DONE, ""),
        ("One side / other side / symmetric", "thicken", DONE, ""),
        ("Two thicknesses", "thicken", DONE, ""),
        ("Neighbouring faces joined, outside corners filled", "thicken", PARTIAL, "flat faces; curved faces are "
         "joined but their corners aren't filled"),
        ("New / Add / Remove / Intersect", "merge", DONE, ""),
        ("Merge scope", "merge_scope", DONE, ""),
    ]),
    "enclose": ("Enclose", [
        ("Surfaces, faces and planes", None, DONE, "they may cross each other; the closed-off space is kept"),
        ("Keep tools", None, DONE, ""),
        ("New / Add / Remove / Intersect", "merge", DONE, ""),
        ("Merge scope", "merge_scope", DONE, ""),
    ]),
    "fill": ("Fill", [
        ("Boundary: edges and sketch curves", None, DONE, "one closed loop"),
        ("Position / tangent continuity", None, PARTIAL, "one choice for the whole boundary (Onshape sets it "
         "edge by edge); tangent to surface bodies' edges"),
        ("Curvature continuity", None, TODO, "OpenCascade's filling stops at tangent"),
        ("Guide points", None, DONE, ""),
        ("Guide curves", None, TODO, ""),
        ("Surface: New / Add", "surface_result", DONE, ""),
    ]),
    "constrained_surface": ("Constrained surface", [
        ("Points (vertices, sketch points)", None, DONE, ""),
        ("Parts (all their vertices)", None, DONE, "dense ones are sampled (2000 points)"),
        ("Mesh (STL / OBJ)", None, TODO, "FreeShape doesn't import meshes yet; a point cloud or scan imported as "
         "STEP / BREP works through its vertices"),
        ("Tolerance", None, DONE, "an error when the fit can't keep to it"),
        ("Trimmed to the points' outline", None, PARTIAL, "trimmed to a rectangle in the surface's own (u, v)"),
        ("Surface: New / Add", "surface_result", DONE, ""),
    ]),
    "rib": ("Rib", [
        ("Sketch lines", None, PARTIAL, "straight lines; arcs and splines not yet"),
        ("Thickness", None, DONE, ""),
        ("Parallel / normal to the sketch plane", None, DONE, ""),
        ("Opposite direction", "flip", DONE, ""),
        ("Parts to grow out to", None, DONE, ""),
        ("Extend profiles up to part", None, TODO, "the lines must reach the part already"),
        ("Draft", "draft", TODO, ""),
    ]),
    "frame": ("Frame", [
        ("Library profiles", None, DONE, "EN sizes: square, rectangular and round tube, angle, UPN, IPE, HEA, "
         "HEB, flat, square and round bar — or a custom size of any of them"),
        ("Sketch profile", "profiles", DONE, "a closed sketch region; Tag profile names it"),
        ("Sketch curves, edges, faces and vertices as the path", None, DONE,
         "straight and curved segments; a face, a part or a whole sketch (clicked in the feature list) gives "
         "its edges"),
        ("Alignment", None, DONE, "profile origin, centroid, the nine box points, a tagged profile's own points; "
         "also the profile's own corners, a sketch point picked on the profile, and an X / Y offset; a picture of "
         "the profile in the dialog shows every point (corners numbered) and takes clicks"),
        ("Lock profile faces", None, DONE, ""),
        ("Merge tangent segments", None, DONE, ""),
        ("Angle and angle reference", "axis", DONE,
         "the angle is measured from the reference (no reference: no turn)"),
        ("Mirror across Y axis", None, DONE, ""),
        ("Default corner type: miter / butt / coped butt / none", None, DONE, ""),
        ("Flip corner", "flip", DONE, ""),
        ("Corner overrides", None, DONE,
         "click a corner box, then the corner points on the path (only corners can be picked)"),
        ("Limit frame ends", None, DONE, "a plane, face or part at the start and at the end"),
        ("Segments named by profile and cut length", "frame_record", DONE, ""),
    ]),
    "frame_trim": ("Frame trim", [
        ("Ordered groups", "count_rows", DONE, "up to 8 groups; each is trimmed by the groups before it"),
        ("Face: parts to trim, face or plane to trim to", None, DONE, ""),
        ("Side to keep", "flip", DONE, ""),
        ("Trim to face boundaries", None, DONE, ""),
        ("Keep all pieces / only the largest", None, DONE, ""),
        ("Cut list follows the new length and end angle", "frame_record", DONE, ""),
    ]),
    "gusset": ("Gusset", [
        ("Edges where two segments meet", None, DONE, "straight edges between flat faces, as Onshape"),
        ("Triangle / rectangle", None, DONE, ""),
        ("Length and thickness", None, DONE, ""),
        ("Centered / aligned", None, DONE, ""),
        ("Alignment entity and flip", "flip", DONE, "a vertex, edge or face; none: an end of the edge"),
        ("Offset", None, DONE, ""),
        ("Listed in the cut list", "frame_record", DONE, ""),
    ]),
    "end_cap": ("End cap", [
        ("End faces", None, DONE, "square and mitred ends"),
        ("Match profile / rectangle / circle / internal", None, DONE, ""),
        ("Thickness, outwards or into the segment", "flip", DONE, "into the segment shortens it"),
        ("Offset, outwards or inwards", "flip", DONE, ""),
        ("Rectangle corners: sharp / fillet / chamfer", None, DONE, ""),
        ("Internal: gap to the wall and distance from the end", None, DONE, ""),
        ("Listed in the cut list", "frame_record", DONE, ""),
    ]),
    "tag_profile": ("Tag profile", [
        ("Sketch profile", "profiles", DONE, ""),
        ("Standard and description", None, DONE, ""),
        ("Show default points", None, DONE, ""),
        ("Additional alignment points", None, DONE, "sketch points of the profile's sketch"),
        ("Add column", "count_rows", DONE, "up to 6 columns"),
    ]),
    "cut_list": ("Cut list", [
        ("Select all frames / picked frames", None, DONE, ""),
        ("Item, quantity, length, end angles, description, standard", "frame_record", DONE, ""),
        ("Columns from tagged profiles", None, DONE, ""),
        ("Column overrides", "count_rows", DONE, "up to 6; for all frames or picked ones"),
        ("Move and hide columns", None, DONE, "right-click a column in the table; kept in the feature"),
        ("Copy table / export CSV", None, DONE, ""),
        ("Composite part per cut list", None, TODO, "FreeShape has no composite parts; the table stands for it"),
        ("Table in drawings", None, TODO, ""),
    ]),
    "helix": ("Helix", [
        ("Around an axis, circle edge or cylinder", "axis", DONE, ""),
        ("Turns and pitch / height and turns / height and pitch", None, DONE, ""),
        ("Start angle", None, DONE, ""),
        ("Clockwise / anticlockwise", None, DONE, ""),
        ("Opposite direction", "flip", DONE, ""),
        ("Around a cone", None, TODO, ""),
    ]),
    "delete_part": ("Delete part", [
        ("Parts", None, DONE, ""),
    ]),
    "boolean": ("Boolean", [
        ("Union / subtract / intersect", None, DONE, ""),
        ("Keep tools", None, DONE, "Union too: the parts stay and the union is a new part"),
        ("Offset", None, DONE, "the tools grown or shrunk before Subtract / Intersect — all faces or the ones "
         "picked"),
        ("Subtract complement", None, DONE, "FreeShape's Intersect: keeps only the targets' material "
         "inside the tools"),
    ]),
    "split": ("Split", [
        ("By plane", None, DONE, ""),
        ("By face (flat or curved)", None, DONE, ""),
        ("By sketch curve", None, DONE, ""),
        ("Keep both sides or one", None, DONE, ""),
        ("Several tools at once", None, DONE, "each keeps both sides or its own side"),
        ("Face split (divide faces, the part stays one)", None, DONE, ""),
        ("Split surfaces", None, DONE, ""),
        ("Trim to face boundaries", None, DONE, ""),
        ("Keep tools", None, DONE, "a surface whose faces did the cutting goes unless ticked"),
        ("Split by a whole part or surface body as one tool", None, DONE, "picked in the parts list or the view — a hidden one too"),
    ]),
}

SCORE = {DONE: 1.0, PARTIAL: 0.5, TODO: 0.0}


def feature_parity(fid) -> float:
    """Share of a feature's options that are built (partial counts half), 0–100."""
    opts = [o for o in FEATURES[fid][1] if o[2] != NA]
    return 100.0 * sum(SCORE[o[2]] for o in opts) / max(len(opts), 1)


def overall_parity() -> float:
    opts = [o for _n, os_ in FEATURES.values() for o in os_ if o[2] != NA]
    return 100.0 * sum(SCORE[o[2]] for o in opts) / max(len(opts), 1)


def users(tool):
    """[(feature name, option, status)] of every option built on a shared tool."""
    return [(name, opt, st) for _fid, (name, opts) in FEATURES.items() for opt, t, st, _n in opts if t == tool]


MARK = {DONE: "✅", PARTIAL: "🟡", TODO: "⬜", NA: "—"}


def render_markdown() -> str:
    L = ["# Feature parity", "",
         "Generated from `freeshape/parity.py` — edit that file, then run `python -m freeshape.parity`.", "",
         "Following [issue #27](https://github.com/richiewillmott/FreeShape/issues/27): features are finished "
         "option by option, and any option more than one feature has is built **once** as a shared tool "
         "(below) and reused, so it behaves the same everywhere. Options not built yet are listed too.", "",
         f"**Overall: {overall_parity():.0f}%** of the listed options (partial counts half).", "",
         "✅ done · 🟡 partial · ⬜ to do", "", "## Features", "",
         "| Feature | Parity |", "|---|---|"]
    for fid, (name, _opts) in FEATURES.items():
        L.append(f"| [{name}](#{name.lower().replace(' ', '-')}) | {feature_parity(fid):.0f}% |")
    L.append("")
    for fid, (name, opts) in FEATURES.items():
        L += [f"### {name}", "", f"{feature_parity(fid):.0f}% · shared tools used: "
              + (", ".join(sorted({SHARED[t][0] for _o, t, _s, _n in opts if t})) or "none"), ""]
        for opt, tool, st, note in opts:
            extra = f" — {note}" if note else ""
            via = f" *(shared: {SHARED[tool][0]})*" if tool else ""
            L.append(f"- {MARK[st]} {opt}{via}{extra}")
        L.append("")
    L += ["## Shared tools", "",
          "Each is built once and used by every feature listed under it. A tool marked *to build* is needed by "
          "the options shown, and should be built as a shared tool when the first of them is done.", ""]
    for tid, (name, about, code) in SHARED.items():
        where = f"`{code}`" if code else "*to build*"
        L.append(f"- **{name}** — {about}. {where}")
        for fname, opt, st in users(tid):
            L.append(f"  - {MARK[st]} {fname}: {opt}")
    L.append("")
    return "\n".join(L)


if __name__ == "__main__":
    import os
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "FEATURE_PARITY.md")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(render_markdown())
    print(f"Wrote {path} — overall {overall_parity():.0f}%")
