"""Parametric features and the regeneration engine.

A feature is a plain dict: {"id", "type", "name", "suppressed", "params": {...}}.
Rebuilding replays features in order into a ModelState. Geometry references
(faces, edges, sketch regions) are stored as geometric signatures and re-found
after every rebuild, so editing an earlier feature doesn't break later ones
in the common cases.
"""
from __future__ import annotations

import base64
import math
import os
import tempfile
from dataclasses import dataclass, field

import numpy as np

from . import kernel as K
from .i18n import N_, filled
from .sketch import Sketch
from .expr import parse_number, var_names

DEFAULT_COLOR = (0.60, 0.74, 0.85)      # Onshape-style steel blue

FEATURE_LABELS = {
    "sketch": "Sketch", "extrude": "Extrude", "revolve": "Revolve", "fillet": "Fillet",
    "chamfer": "Chamfer", "shell": "Shell", "plane": "Plane", "axis": "Axis", "mirror": "Mirror",
    "linear_pattern": "Linear pattern", "circular_pattern": "Circular pattern",
    "curve_pattern": "Curve pattern", "point_pattern": "Point pattern", "mate_connector": "Mate connector",
    "boolean": "Boolean", "import": "Import", "hole": "Hole", "variable": "Variable", "measure_value": "Variable", "derived": "Derived",
    "sweep": "Sweep", "loft": "Loft", "draft": "Draft", "split": "Split", "move": "Transform", "thread": "Thread",
    "sm_base": "Sheet metal", "sm_flange": "Flange", "sm_hem": "Hem", "sm_jog": "Jog", "sm_tab": "Tab",
    "sm_convert": "Convert to sheet metal", "delete_face": "Delete face", "move_face": "Move face", "offset_surface": "Offset surface",
}

# ISO metric screw data (coarse threads).  clearance: close / normal / loose (ISO 273)
HOLE_SIZES = ["M2", "M2.5", "M3", "M4", "M5", "M6", "M8", "M10", "M12"]
CLEARANCE = {"M2": (2.2, 2.4, 2.6), "M2.5": (2.7, 2.9, 3.1), "M3": (3.2, 3.4, 3.6), "M4": (4.3, 4.5, 4.8),
             "M5": (5.3, 5.5, 5.8), "M6": (6.4, 6.6, 7.0), "M8": (8.4, 9.0, 10.0), "M10": (10.5, 11.0, 12.0),
             "M12": (13.0, 13.5, 14.5)}
TAP_DRILL = {"M2": 1.6, "M2.5": 2.05, "M3": 2.5, "M4": 3.3, "M5": 4.2, "M6": 5.0, "M8": 6.8, "M10": 8.5,
             "M12": 10.2}
COUNTERBORE = {"M2": (4.4, 2.2), "M2.5": (5.5, 2.7), "M3": (6.5, 3.3), "M4": (8.0, 4.4), "M5": (10.0, 5.4),
               "M6": (11.0, 6.4), "M8": (15.0, 8.6), "M10": (18.0, 10.8), "M12": (20.0, 13.0)}  # socket head
COUNTERSINK = {"M2": 4.4, "M2.5": 5.5, "M3": 6.3, "M4": 9.4, "M5": 10.4, "M6": 12.6, "M8": 17.3, "M10": 20.0,
               "M12": 24.0}  # 90° flat head
# nuts: (width across flats, thickness) — hex ISO 4032, square DIN 562
HEX_NUT = {"M2": (4.0, 1.6), "M2.5": (5.0, 2.0), "M3": (5.5, 2.4), "M4": (7.0, 3.2), "M5": (8.0, 4.7),
           "M6": (10.0, 5.2), "M8": (13.0, 6.8), "M10": (16.0, 8.4), "M12": (18.0, 10.8)}
SQUARE_NUT = {"M2": (4.0, 1.2), "M2.5": (5.0, 1.6), "M3": (5.5, 1.8), "M4": (7.0, 2.2), "M5": (8.0, 2.7),
              "M6": (10.0, 3.2), "M8": (13.0, 4.0), "M10": (17.0, 5.0), "M12": (19.0, 6.0)}
NUT_TYPES = [("none", "None"), ("hex", "Hex nut"), ("square", "Square nut")]

# Thread feature: flank angle (included, degrees) and radial room for printed threads (mm per part)
THREAD_PROFILES = [("iso", "60° ISO / UN"), ("bsp", "55° BSP / Whitworth"), ("custom", "Custom angle")]
THREAD_PROFILE_ANGLE = {"iso": 60.0, "bsp": 55.0}
THREAD_FITS = [("none", "Exact size"), ("close", "Close (0.1 mm)"), ("normal", "Normal (0.15 mm)"),
               ("loose", "Loose (0.25 mm)"), ("custom", "Custom")]
THREAD_FIT_CLEARANCE = {"none": 0.0, "close": 0.1, "normal": 0.15, "loose": 0.25}


def thread_angle(p):
    """Included flank angle a Thread feature's params ask for (60° for threads from before the option)."""
    prof = p.get("profile", "iso")
    return float(p.get("angle", 60.0)) if prof == "custom" else THREAD_PROFILE_ANGLE.get(prof, 60.0)


def thread_clearance(p):
    """Radial clearance (mm) a Thread feature's params ask for. Threads from before the presets have
    no "fit" and keep their own clearance number."""
    fit = p.get("fit", "custom")
    if fit in THREAD_FIT_CLEARANCE:
        return THREAD_FIT_CLEARANCE[fit]
    return float(p.get("clearance", 0) or 0)


def hole_centres(sketch):
    """Hole positions in a sketch: its points and the centres of its circles.
    Returns ([(u, v)], [circle diameter or None])."""
    centres, sizes = [], []
    for eid, e in sketch.entities.items():
        if e["type"] == "point" and not e.get("virtual"):
            centres.append(tuple(sketch.points[e["p"]]))
            sizes.append(None)
        elif e["type"] == "circle":
            centres.append(tuple(sketch.points[e["c"]]))
            sizes.append(None if e.get("construction") else 2 * float(e["r"]))
    return centres, sizes


def hole_dims(p):
    """(drill diameter, counterbore (dia, depth) or None, countersink dia or None, label). An ISO hole with "Own
    counterbore / countersink sizes" ticked takes those sizes from the boxes, like a custom one."""
    std = p.get("standard", "custom")
    if std in ("clearance", "tapped") and p.get("own_dims") and p.get("size", "M4") in TAP_DRILL:
        d, _cb, _cs, label = hole_dims(dict(p, own_dims=False))
        style = p.get("style", "simple")
        cb = (float(p.get("counterbore_dia", 9)), float(p.get("counterbore_depth", 3))) if style == "counterbore" else None
        cs = float(p.get("countersink_dia", 10)) if style == "countersink" else None
        return d, cb, cs, label
    if std == "sketch":
        style = p.get("style", "simple")
        cb = (float(p.get("counterbore_dia", 9)), float(p.get("counterbore_depth", 3))) if style == "counterbore" else None
        cs = float(p.get("countersink_dia", 10)) if style == "countersink" else None
        return 1.0, cb, cs, N_("Size of the sketch circles")
    size = p.get("size", "M4")
    style = p.get("style", "simple")
    if std == "custom" or size not in TAP_DRILL:
        cb = (float(p.get("counterbore_dia", 9)), float(p.get("counterbore_depth", 3))) if style == "counterbore" else None
        cs = float(p.get("countersink_dia", 10)) if style == "countersink" else None
        return float(p.get("diameter", 5)), cb, cs, f"Ø{float(p.get('diameter', 5)):g}"
    if std == "tapped":
        d = TAP_DRILL[size]
        label = filled(N_("{size} tapped"), size=size)
    else:
        d = CLEARANCE[size][{"close": 0, "normal": 1, "loose": 2}.get(p.get("fit", "normal"), 1)]
        label = filled(N_("{size} clearance"), size=size)
    cb = COUNTERBORE[size] if style == "counterbore" else None
    cs = COUNTERSINK[size] if style == "countersink" else None
    return d, cb, cs, label


@dataclass
class Part:
    id: str
    name: str
    shape: object
    color: tuple = DEFAULT_COLOR
    face_colors: dict = None      # face index -> (r, g, b), e.g. from a coloured STEP file


def _surface_key_match(a, b, tol):
    """Do two faces lie on the same underlying surface (same plane, or same cylinder)?"""
    if a["type"] != b["type"]:
        return False
    if "n" in a and "n" in b:
        na, nb = np.array(a["n"]), np.array(b["n"])
        if na @ nb < 1 - 1e-6:
            return False
        return abs(na @ np.array(a["c"]) - nb @ np.array(b["c"])) < tol
    if "r" in a and "r" in b:
        if abs(a["r"] - b["r"]) > tol or abs(abs(np.dot(a["axis"], b["axis"])) - 1) > 1e-6:
            return False
        d = np.array(b["axis_p"]) - np.array(a["axis_p"])
        ax = np.array(a["axis"])
        return np.linalg.norm(d - (d @ ax) * ax) < tol
    return False


def carry_face_colors(old: Part, new_shape):
    """After a feature changes a part, keep the colours of faces that are still there —
    including faces that were trimmed (they stay on the same plane or cylinder)."""
    if not old.face_colors:
        return None
    old_faces = K.faces(old.shape)
    lo, hi = K.bbox(old.shape)
    tol = 1e-6 * (1 + float(np.linalg.norm(hi - lo)))
    sigs = []
    for i, col in old.face_colors.items():
        if i < len(old_faces):
            f = old_faces[i]
            flo, fhi = K.bbox(f)
            sigs.append((K.face_info(f), flo - tol * 10, fhi + tol * 10, col))
    out = {}
    for j, f in enumerate(K.faces(new_shape)):
        inf = K.face_info(f)
        c = np.array(inf["c"])
        # 1) unchanged face: same centre and area
        for oi, flo, fhi, col in sigs:
            if abs(oi["area"] - inf["area"]) <= 1e-6 * max(oi["area"], 1) and np.linalg.norm(np.array(oi["c"]) - c) < tol * 10:
                out[j] = col
                break
        else:
            # 2) trimmed face: same surface, and it sits within the old face's extent
            nlo, nhi = K.bbox(f)
            for oi, flo, fhi, col in sigs:
                if _surface_key_match(oi, inf, tol * 10) and np.all(nlo >= flo) and np.all(nhi <= fhi):
                    out[j] = col
                    break
    return out or None


@dataclass
class SketchResult:
    plane: K.Plane
    sketch: Sketch
    regions: list            # TopoDS_Face list
    region_info: list        # signature per region (see region_signature)
    bb: tuple = None         # (lo, hi) of all regions, for position-relative matching


@dataclass
class ModelState:
    parts: dict = field(default_factory=dict)        # id -> Part (ordered)
    sketches: dict = field(default_factory=dict)     # feature id -> SketchResult
    planes: dict = field(default_factory=dict)       # feature id -> Plane
    axes: dict = field(default_factory=dict)         # axis feature id -> (point, direction)
    part_counter: int = 0
    vars: dict = field(default_factory=dict)        # variable name -> value (mm / degrees / plain)
    sheet: dict = field(default_factory=dict)       # part id -> sheetmetal.SheetModel (sheet metal parts)
    history: dict = field(default_factory=dict)     # feature id -> (state before it, state after it)
    measured: dict = field(default_factory=dict)    # Measure value feature id -> its value
    var_kinds: dict = field(default_factory=dict)   # variable name -> length | angle | area | volume | number | any
    connectors: dict = field(default_factory=dict)  # Mate connector feature id -> its frame {o, x, y, z, name}
    # parts made so far by each feature: feature id -> count. A part's id is "<feature id>:p<n>", n counting only
    # that feature's parts, so suppressing or deleting an earlier feature never renumbers it (references to it,
    # its name / colour and assemblies using it stay on the same body).
    part_seq: dict = field(default_factory=dict)
    # Reading a file saved before part ids were per feature: ids are made the old way ("<feature id>:<n>", n
    # counting every part in the model), and each old id -> the id the part has now is noted in legacy_map.
    legacy_map: dict | None = None
    # the last fillet(s) done to each part: part id -> {"base": the shape before them, "specs": [(edge of base,
    # radius, radius2)], "result": the shape they made}. A later fillet that runs into their corner is redone
    # together with them (see run_fillet).
    blends: dict = field(default_factory=dict)
    # the names of each part's faces (see naming.py): part id -> naming.Names
    names: dict = field(default_factory=dict)
    # bodies the feature being run made, with their faces' names, for naming.carry to pass on
    name_tools: list = field(default_factory=list)
    # frames (see frames.py): part id -> what a frame segment, gusset or end cap is (profile, cut length, end
    # angles, axis …), for Frame trim and the cut list
    frames: dict = field(default_factory=dict)
    # sketch feature id -> its Tag profile (standard, description, columns, alignment points)
    profile_tags: dict = field(default_factory=dict)
    # Extrude cuts that missed everything the way they were set, so went the other way (run_extrude): feature ids.
    # The Extrude dialog turns its "Opposite direction" on for one, so its arrow shows where the cut goes (#143)
    turned: set = field(default_factory=set)
    # features that worked but left something out: feature id -> what (#111: a fillet's edges that are gone)
    warnings: dict = field(default_factory=dict)
    # Cut list feature id -> its table
    cut_lists: dict = field(default_factory=dict)

    def copy(self):
        return ModelState(dict(self.parts), dict(self.sketches), dict(self.planes), dict(getattr(self, "axes", {})),
                          self.part_counter,
                          dict(self.vars), dict(self.sheet), dict(self.history), dict(self.measured),
                          dict(self.var_kinds), dict(self.connectors), dict(self.part_seq), self.legacy_map,
                          dict(self.blends), dict(self.names), frames=dict(self.frames),
                          profile_tags=dict(self.profile_tags), cut_lists=dict(self.cut_lists),
                          turned=set(self.turned), warnings=dict(self.warnings))

    def new_part(self, shape, fid, color=DEFAULT_COLOR):
        self.part_counter += 1
        k = self.part_seq[fid] = self.part_seq.get(fid, 0) + 1
        pid = f"{fid}:p{k}"
        if self.legacy_map is not None:
            old = f"{fid}:{self.part_counter}"
            self.legacy_map[old] = pid
            pid = old
        p = Part(pid, f"Part {self.part_counter}", shape, color)
        self.parts[pid] = p
        return p


# --------------------------------------------------------------------------- reference resolution

def ref_outward(ref) -> bool:
    """Does this face pick mean the way the face really looks? On a mirrored face, picks made before that was put
    right (#150) went the other way, into the part: the sketches and extrudes made from them stay as they were."""
    return bool(ref.get("out"))


def make_ref(part_id, sub, kind, part_shape=None):
    info = K.face_info(sub) if kind == "face" else K.edge_info(sub)
    ref = {"part": part_id, **info}
    if kind == "face" and "n" in info:
        ref["out"] = True
    if part_shape is not None:
        lo, hi = K.bbox(part_shape)
        ref["bb"] = [lo.tolist(), hi.tolist()]
        try:                                   # where it sits in the part (see kernel.edge_context)
            ref["ctx"] = K.face_context(part_shape, sub) if kind == "face" else K.edge_context(part_shape, sub)
        except Exception:
            pass
        from . import naming
        name = naming.sub_name(part_shape, sub, kind)       # what it was made from (see naming.py)
        if name:
            ref["name"] = name
    return ref


def _named_candidates(state, ref, kind):
    """[(part id, face / edge)] with the reference's name, in its part (or any part, if that's gone)."""
    from . import naming
    name = ref.get("name")
    if not name:
        return []
    pids = [ref["part"]] if ref.get("part") in state.parts else list(state.parts)
    out = []
    for pid in pids:
        shape = state.parts[pid].shape
        rec = state.names.get(pid)
        if rec is None or not rec.shape.IsSame(shape):
            rec = naming.lookup(shape)
        if rec is None:
            continue
        out += [(pid, s) for s in naming.named(shape, name, kind)]
    return out


def _best_of(state, ref, kind, cands):
    """The candidate that best matches the reference's position and size (no threshold: they all have its name)."""
    lo, hi = np.full(3, 1e18), np.full(3, -1e18)
    for p in state.parts.values():
        a, b = K.bbox(p.shape)
        lo, hi = np.minimum(lo, a), np.maximum(hi, b)
    scale = max(float(np.linalg.norm(hi - lo)), 1e-6)
    best, best_s = None, None
    for pid, s in cands:
        shape = state.parts[pid].shape
        info = K.face_info(s) if kind == "face" else K.edge_info(s)
        sc = _score(info, ref, scale, list(K.bbox(shape)))
        sc += min(context_penalty(shape, s, kind, ref), 1e6)
        if best_s is None or sc < best_s:
            best, best_s = (pid, s), sc
    return best


def resolve_pieces(state, ref, kind):
    """Like resolve, but an edge split in two since it was picked (a notch drawn across it) gives every piece:
    all the edges with its name that run along the same line or circle. [(part id, edge)]."""
    best = resolve(state, ref, kind)
    if kind != "edge" or not ref.get("name"):
        return [best]
    same = [(pid, e) for pid, e in _named_candidates(state, ref, kind) if pid == best[0]]
    if len(same) < 2:
        return [best]
    a = K.edge_info(best[1])
    tol = 1e-6 * (1.0 + float(np.linalg.norm(np.subtract(*K.bbox(state.parts[best[0]].shape)))))
    out = [best]
    for pid, e in same:
        if e.IsSame(best[1]):
            continue
        b = K.edge_info(e)
        if a["type"] != b["type"]:
            continue
        if "d" in a and "d" in b:
            d = np.asarray(a["d"], float)
            off = np.asarray(b["c"], float) - np.asarray(a["c"], float)
            if abs(abs(float(np.dot(a["d"], b["d"]))) - 1) > 1e-9 or np.linalg.norm(off - (off @ d) * d) > tol:
                continue
        elif "r" in a and "r" in b:
            if abs(a["r"] - b["r"]) > tol or np.linalg.norm(np.subtract(a["center"], b["center"])) > tol \
                    or abs(abs(float(np.dot(a["axis"], b["axis"]))) - 1) > 1e-9:
                continue
        else:
            continue
        out.append((pid, e))
    return out


# how much each unit of (1 - cos) between a stored edge's face normals and a candidate's adds to its score: faces
# turned right round add 0.6 each (no match); turned 45° (an edited rotation upstream), about 0.18 in all
_ADJ_WEIGHT = 0.3


def context_penalty(shape, sub, kind, ref) -> float:
    """What a candidate face / edge adds to its match score for not sitting in the part the way the picked one did:
    0 when it agrees (or the reference is from before references kept their context), 1e9 when it can't be the same
    one — an outside corner for an inside one, a pocket floor for a top face, a face pointing the other way."""
    ctx = ref.get("ctx")
    if kind == "face":
        if "n" in ref:
            info = K.face_info(sub)
            if "n" in info and float(np.dot(info["n"], ref["n"])) < -0.5:
                return 1e9
        if not ctx or ctx.get("outline") not in ("convex", "concave"):
            return 0.0
        got = K.face_context(shape, sub).get("outline")
        return 1e9 if got in ("convex", "concave") and got != ctx["outline"] else 0.0
    if not ctx:
        return 0.0
    got = K.edge_context(shape, sub)
    if ctx.get("convex") is not None and got["convex"] is not None and got["convex"] != ctx["convex"]:
        return 1e9
    pen = 0.0
    if ctx.get("adj") and got["adj"]:
        for n in ctx["adj"]:
            best = max(float(np.dot(n, m)) for m in got["adj"])
            pen += (1.0 - best) * _ADJ_WEIGHT
    return pen


def _norm_pos(c, bb):
    lo, hi = np.array(bb[0]), np.array(bb[1])
    span = np.maximum(hi - lo, 1e-6)
    return (np.array(c) - lo) / span


def _score(info, ref, scale, bb=None):
    if info["type"] != ref["type"]:
        return 1e9
    s = np.linalg.norm(np.array(info["c"]) - np.array(ref["c"])) / scale
    if bb is not None and "bb" in ref:
        # position relative to the part's bounding box survives resizing
        s = min(s, 0.5 * np.linalg.norm(_norm_pos(info["c"], bb) - _norm_pos(ref["c"], ref["bb"])))
    size_key = "area" if ref["kind"] == "face" else "len"
    a, b = info[size_key], ref[size_key]
    s += abs(a - b) / max(a, b, 1e-9)
    for key in ("n", "d", "axis"):
        if key in ref and key in info:
            dot = abs(float(np.dot(info[key], ref[key])))
            s += (1 - dot) * 5
    if "r" in ref and "r" in info:
        s += abs(info["r"] - ref["r"]) / max(ref["r"], 1e-9)
    return s


def resolve(state: ModelState, ref, kind):
    """Find the face/edge in the current model best matching a stored signature.
    Returns (part_id, subshape) or raises KernelError."""
    if kind == "edge" and ref.get("kind") == "sketch_curve":
        # a sketch curve picked where an edge is wanted (a plane's line, #89): no part, the curve itself
        k2, shp = resolve_sketch_curve(state, ref)
        es = K.edges(shp) if k2 == "edge" else []
        if not es:
            raise K.KernelError("That sketch curve is gone — pick it again")
        return None, es[0]
    parts = [state.parts[ref["part"]]] if ref.get("part") in state.parts else list(state.parts.values())
    if not parts:
        raise K.KernelError("Missing reference: no parts")
    named = _named_candidates(state, ref, kind)
    if len(named) == 1:
        return named[0]
    if named:
        return _best_of(state, ref, kind, named)
    best, best_s = None, 1e9
    lo, hi = np.full(3, 1e18), np.full(3, -1e18)
    for p in parts:
        a, b = K.bbox(p.shape)
        lo, hi = np.minimum(lo, a), np.maximum(hi, b)
    scale = max(float(np.linalg.norm(hi - lo)), 1e-6)
    for p in parts:
        lo_p, hi_p = K.bbox(p.shape)
        bb = [lo_p, hi_p]
        subs = K.faces(p.shape) if kind == "face" else K.edges(p.shape)
        for s in subs:
            info = K.face_info(s) if kind == "face" else K.edge_info(s)
            sc = _score(info, ref, scale, bb)
            if sc < min(best_s, 0.6):
                sc += context_penalty(p.shape, s, kind, ref)      # only worked out for close candidates
            if sc < best_s:
                best, best_s = (p.id, s), sc
    if best is None or best_s > 0.6:
        raise K.KernelError(f"Missing {kind} reference")
    return best


def resolve_plane(state: ModelState, ref) -> K.Plane:
    kind = ref.get("kind")
    if kind == "std":
        return K.std_plane(ref["name"])
    if kind == "plane":
        if ref["fid"] not in state.planes:
            raise K.KernelError("Missing plane reference")
        return state.planes[ref["fid"]]
    if kind == "face":
        _, f = resolve(state, ref["face"], "face")
        pl = K.planar_face_plane(f, ref_outward(ref["face"]))
        if pl is None:
            raise K.KernelError("Face is not planar")
        # keep the stored sketch origin/x so sketches don't jump when the face changes size
        if "origin" in ref:
            o = np.array(ref["origin"], float)
            o = o - ((o - pl.origin) @ pl.normal) * pl.normal
            x = np.array(ref["xdir"], float)
            x = x - (x @ pl.normal) * pl.normal
            if np.linalg.norm(x) > 1e-6:
                pl = K.Plane(o, x / np.linalg.norm(x), pl.normal)
        return pl
    raise K.KernelError("Unknown plane reference")


def make_vertex_ref(part_id, pos, part_shape=None):
    ref = {"kind": "vertex", "part": part_id, "c": [float(x) for x in pos]}
    if part_shape is not None:
        lo, hi = K.bbox(part_shape)
        ref["bb"] = [lo.tolist(), hi.tolist()]
    return ref


def sketch_point_ref(sr, fid, point_id) -> dict:
    """A vertex reference to a point of a sketch (a line end, a circle centre, a sketch point). It follows the
    sketch point by its id; "c" is where it was when picked."""
    return {"kind": "sketch_point", "sketch": fid, "point": point_id,
            "c": [float(x) for x in sr.plane.to_world(*sr.sketch.points[point_id])]}


def resolve_sketch_curve(state: ModelState, ref):
    """("edge", TopoDS_Edge or compound) for one curve of a sketch, or ("vertex", TopoDS_Vertex) for a sketch
    point entity. ref = {"sketch": fid, "entity": eid}."""
    sr = state.sketches.get(ref.get("sketch"))
    if sr is None or ref.get("entity") not in sr.sketch.entities:
        raise K.KernelError("A measured sketch curve no longer exists")
    e = sr.sketch.entities[ref["entity"]]
    if e["type"] == "point":
        from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
        from OCP.gp import gp_Pnt
        p = sr.plane.to_world(*sr.sketch.points[e["p"]])
        return "vertex", BRepBuilderAPI_MakeVertex(gp_Pnt(*[float(x) for x in p])).Vertex()
    tmp = Sketch.from_dict(sr.sketch.to_dict())
    tmp.entities = {ref["entity"]: dict(e, construction=False)}
    edges = K.make_sketch_edges(sr.plane, tmp.curves())
    if not edges:
        raise K.KernelError("Couldn't make an edge from this sketch curve")
    if len(edges) == 1:
        return "edge", edges[0]
    from OCP.BRep import BRep_Builder
    from OCP.TopoDS import TopoDS_Compound
    comp, b = TopoDS_Compound(), BRep_Builder()
    b.MakeCompound(comp)
    for x in edges:
        b.Add(comp, x)
    return "edge", comp


def resolve_point(state: ModelState, ref) -> np.ndarray:
    """The position of the model vertex best matching a stored vertex reference."""
    if ref.get("kind") == "sketch_point":
        sr = state.sketches.get(ref.get("sketch"))
        if sr is None or ref.get("point") not in sr.sketch.points:
            raise K.KernelError("Missing vertex reference: the sketch point is gone")
        return np.asarray(sr.plane.to_world(*sr.sketch.points[ref["point"]]), float)
    parts =[state.parts[ref["part"]]] if ref.get("part") in state.parts else list(state.parts.values())
    if not parts:
        raise K.KernelError("Missing vertex reference: no parts")
    lo, hi = np.full(3, 1e18), np.full(3, -1e18)
    for p in parts:
        a, b = K.bbox(p.shape)
        lo, hi = np.minimum(lo, a), np.maximum(hi, b)
    scale = max(float(np.linalg.norm(hi - lo)), 1e-6)
    c0 = np.array(ref["c"], float)
    best, best_s = None, 1e9
    for p in parts:
        a, b = K.bbox(p.shape)
        for v in K.vertex_points(p.shape):
            sc = float(np.linalg.norm(v - c0)) / scale
            if "bb" in ref:
                sc = min(sc, 0.5 * float(np.linalg.norm(_norm_pos(v, [a, b]) - _norm_pos(c0, ref["bb"]))))
            if sc < best_s:
                best, best_s = v, sc
    if best is None or best_s > 0.6:
        raise K.KernelError("Missing vertex reference")
    return np.asarray(best, float)


# --------------------------------------------------------------------------- planes
# A plane feature takes any mix of planes / planar faces, curved faces, edges and vertices; the plane type is
# either chosen by the user or worked out from what was selected ("auto"), as in Onshape.

PLANE_TYPES = [
    ("auto", "Automatic"), ("offset", "Offset"), ("plane_point", "Plane + point"), ("line_angle", "Line + angle"),
    ("point_normal", "Point + edge normal"), ("three_point", "Three points"), ("mid_plane", "Mid plane"),
    ("curve_point", "Curve + point"), ("tangent", "Tangent"),
]
PLANE_TYPE_NAMES = dict(PLANE_TYPES)


def plane_items(p):
    """[(kind, ref)] a plane feature was built from: kind is plane | face | edge | vertex."""
    refs = p.get("refs")
    if refs:
        return [(r["k"], r["ref"]) for r in refs]
    if p.get("ref"):
        return [("plane", p["ref"])]
    return []


def plane_role(kind, ref):
    if kind == "vertex":
        return "point"
    if kind == "plane":
        return "plane"
    if kind == "face":
        return "plane" if ref.get("type") == int(K.GeomAbs_Plane) else "surface"
    if kind == "edge":
        return "line" if ref.get("type") == int(K.GeomAbs_Line) else "curve"
    return "?"


def detect_plane_type(roles):
    """The plane type that fits a selection (a list of roles from plane_role), or None."""
    n = {r: roles.count(r) for r in ("plane", "surface", "line", "curve", "point", "?")}
    total = len(roles)
    if total == 0:
        return "offset"
    if n["?"]:
        return None
    if n["point"] == 3 and total == 3:
        return "three_point"
    if n["point"] == 1 and n["plane"] == 1 and total == 2:
        return "plane_point"
    if n["point"] == 1 and n["line"] == 1 and total == 2:
        return "point_normal"
    if n["point"] == 1 and n["curve"] == 1 and total == 2:
        return "curve_point"
    if n["plane"] == 2 and total == 2:
        return "mid_plane"
    if n["line"] == 1 and total - n["line"] - n["plane"] == 0 and n["plane"] <= 1:
        return "line_angle"
    if n["surface"] == 1 and n["point"] <= 1 and total == 1 + n["point"]:
        return "tangent"
    if n["plane"] == 1 and total == 1:
        return "offset"
    return None


def plane_type(p):
    """The effective type of a plane feature's params (resolves 'auto'); None when the selection fits nothing."""
    t = p.get("type") or "auto"
    if t == "auto":
        return detect_plane_type([plane_role(k, r) for k, r in plane_items(p)])
    return t


AXIS_TYPES = [("auto", "Automatic"), ("middle", "Middle axis"), ("circle", "Circle axis")]
AXIS_TYPE_NAMES = {"middle": "Middle axis", "circle": "Circle axis"}


def axis_role(kind, ref):
    """What a pick is for an axis feature: "plane" (flat face/datum), "round" (round face or circular edge),
    "line" (anything else usable as an edge but fitting neither), or "?"."""
    if kind == "plane":
        return "plane"
    if kind == "face":
        return "plane" if ref.get("type") == int(K.GeomAbs_Plane) else "round"
    if kind == "edge":
        return "round" if ref.get("type") == int(K.GeomAbs_Circle) else "line"
    if kind == "sketch_edge":
        return "line" if ref.get("type") == int(K.GeomAbs_Line) else "round"
    return "?"


def detect_axis_type(roles):
    """The axis type that fits a selection (roles from axis_role), or None."""
    n = {r: roles.count(r) for r in ("plane", "round", "line", "?")}
    total = len(roles)
    if n["?"] or n["line"]:
        return None
    if total == 1 and n["round"] == 1:
        return "circle"
    if total == 2 and (n["plane"] == 2 or n["round"] == 2):
        return "middle"
    return None


def axis_type(p):
    """The effective type of an axis feature's params (resolves 'auto'); None when the selection fits nothing."""
    t = p.get("type") or "auto"
    if t == "auto":
        return detect_axis_type([axis_role(k, r) for k, r in plane_items(p)])
    return t


def _frame(origin, normal, xhint=None):
    n = np.asarray(normal, float)
    n = n / np.linalg.norm(n)
    o = np.asarray(origin, float)
    if xhint is not None:
        x = np.asarray(xhint, float)
        x = x - (x @ n) * n
        if np.linalg.norm(x) > 1e-6:
            return K.Plane(o, x / np.linalg.norm(x), n)
    for c in (np.array([1.0, 0, 0]), np.array([0, 1.0, 0]), np.array([0, 0, 1.0])):
        x = c - (c @ n) * n
        if np.linalg.norm(x) > 0.3:
            return K.Plane(o, x / np.linalg.norm(x), n)
    raise K.KernelError("Can't orient that plane")


def build_plane(state, p):
    """The datum plane a plane feature describes."""
    items = plane_items(p)
    typ = plane_type(p)
    if typ is None:
        raise K.KernelError("That selection doesn't fit a plane type — pick a plane or face, an edge, or points")
    flip = bool(p.get("flip"))
    by = {"plane": [], "surface": [], "line": [], "curve": [], "point": []}
    for k, ref in items:
        by.setdefault(plane_role(k, ref), []).append((k, ref))

    def face_plane(k, ref):
        return resolve_plane(state, ref if k == "plane" else {"kind": "face", "face": ref})

    def one(role, what, n=1):
        got = by[role] if isinstance(role, str) else [x for r in role for x in by[r]]
        if len(got) < n:
            raise K.KernelError(f"Select {what}")
        return got[:n]

    def done(pl):
        return K.Plane(pl.origin, pl.xdir, -pl.normal) if flip and typ != "offset" else pl

    if typ == "offset":
        base = face_plane(*by["plane"][0]) if by["plane"] else K.std_plane("Top")
        return base.offset(float(p.get("offset", 10)) * (-1 if flip else 1))
    if typ == "plane_point":
        base = face_plane(*one("plane", "a plane or planar face")[0])
        pt = resolve_point(state, one("point", "a vertex for the plane to pass through")[0][1])
        return done(K.Plane(pt, base.xdir, base.normal))
    if typ in ("point_normal", "curve_point"):
        _, eref = one(("line", "curve"), "an edge")[0]
        pt = resolve_point(state, one("point", "a vertex")[0][1])
        _, e = resolve(state, eref, "edge")
        if typ == "point_normal" and eref.get("type") == int(K.GeomAbs_Line):
            n = np.array(K.edge_info(e)["d"], float)          # perpendicular to a straight edge, through the point
            return done(_frame(pt, n))
        on, n = K.edge_closest(e, pt)                          # perpendicular to the curve where the point lies on it
        return done(_frame(on, n))
    if typ == "three_point":
        pts = [resolve_point(state, r) for _, r in one("point", "three vertices", 3)]
        n = np.cross(pts[1] - pts[0], pts[2] - pts[0])
        if np.linalg.norm(n) < 1e-9 * max(1.0, float(np.linalg.norm(pts[1] - pts[0]))):
            raise K.KernelError("The three points are in a straight line")
        x = pts[1] - pts[0]
        return done(_frame(pts[0], n / np.linalg.norm(n), x / np.linalg.norm(x)))
    if typ == "mid_plane":
        a, b = [face_plane(*it) for it in one("plane", "two planes or planar faces", 2)]
        na, nb = a.normal, b.normal
        if abs(float(na @ nb)) > 1 - 1e-9:                    # parallel: halfway between them
            d = float(na @ (b.origin - a.origin)) / 2
            return done(_frame(a.origin + d * na, na, a.xdir))
        nm = na + nb if float(na @ nb) >= 0 else na - nb      # not parallel: the plane bisecting them
        nm = nm / np.linalg.norm(nm)
        M = np.array([na, nb, np.cross(na, nb)])
        o = np.linalg.solve(M, np.array([na @ a.origin, nb @ b.origin, 0.0]))
        return done(_frame(o, nm))
    if typ == "line_angle":
        _, eref = one("line", "a straight edge")[0]
        _, e = resolve(state, eref, "edge")
        info = K.edge_info(e)
        a, d = np.array(info["p0"], float), np.array(info["d"], float)
        d = d / np.linalg.norm(d)
        u0 = None
        if by["plane"]:                                       # zero degrees: parallel to the chosen plane
            u0 = np.cross(face_plane(*by["plane"][0]).normal, d)
        if u0 is None or np.linalg.norm(u0) < 1e-6:           # otherwise: the plane holding the edge and world Z
            for c in (np.array([0, 0, 1.0]), np.array([1.0, 0, 0])):
                u0 = c - (c @ d) * d
                if np.linalg.norm(u0) > 1e-6:
                    break
        u0 = u0 / np.linalg.norm(u0)
        ang = math.radians(float(p.get("angle", 45)))
        u = math.cos(ang) * u0 + math.sin(ang) * np.cross(d, u0)
        return done(K.Plane(a, d, np.cross(d, u)))
    if typ == "tangent":
        faces_ = by["surface"] + [it for it in by["plane"] if it[0] == "face"]
        if not faces_:
            raise K.KernelError("Select a curved face")
        face = resolve(state, faces_[0][1], "face")[1]
        pt = resolve_point(state, by["point"][0][1]) if by["point"] else None
        on, n = K.surface_point_normal(face, pt)
        return done(_frame(on, n))
    raise K.KernelError("Unknown plane type")


def _unit(v):
    v = np.asarray(v, float)
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-300 else v


def _axis_classify(state, k, ref):
    """One pick for an axis feature, as ("plane", Plane, centre, face-or-None), ("round", (point, dir), None, None)
    or None when it fits neither."""
    try:
        if k == "plane":
            pl = resolve_plane(state, ref)
            return ("plane", pl, np.asarray(pl.origin, float), None)
        if k == "face":
            _, f = resolve(state, ref, "face")
            ax = K.face_axis(f)
            if ax is not None:
                return ("round", (np.asarray(ax[0], float), _unit(np.asarray(ax[1], float))), None, f)
            pl = K.planar_face_plane(f, ref_outward(ref))
            if pl is None:
                return None
            return ("plane", pl, np.asarray(K.face_info(f)["c"], float), f)
        if k == "edge":
            _, e = resolve(state, ref, "edge")
            info = K.edge_info(e)
            if "axis" in info and "center" in info:
                return ("round", (np.asarray(info["center"], float), _unit(np.asarray(info["axis"], float))), None, e)
    except Exception:
        return None
    return None


def build_axis(state, p):
    """The datum axis a axis feature describes: (point, direction). Types: "middle" (halfway between two
    parallel faces/planes, or between two parallel round axes; `turn90` picks the other in-plane direction for
    faces), "circle" (the axis of one round face or circular edge), "auto" picks from the selection."""
    typ = p.get("type") or "auto"
    items = plane_items(p)
    got = [_axis_classify(state, k, r) for k, r in items]
    got = [g for g in got if g is not None]

    if typ == "auto":
        if len(got) == 1 and got[0][0] == "round":
            typ = "circle"
        elif len(got) == 2 and got[0][0] == got[1][0] and got[0][0] in ("plane", "round"):
            typ = "middle"
        else:
            raise K.KernelError("Select two parallel faces or planes, two round faces or circular edges, "
                                "or one round face or circular edge")
    if typ == "circle":
        if len(got) != 1 or got[0][0] != "round":
            raise K.KernelError("Circle axis needs one round face or a circular edge")
        return got[0][1]
    if typ != "middle":
        raise K.KernelError("Unknown axis type")
    if len(got) != 2 or got[0][0] != got[1][0]:
        raise K.KernelError("Middle axis needs two parallel faces or planes, or two round faces or circular "
                            "edges with parallel axes")
    if got[0][0] == "round":
        (p1, d1), (p2, d2) = got[0][1], got[1][1]
        if float(d1 @ d2) < 0:
            d2 = -d2
        if abs(float(d1 @ d2)) < 1 - 1e-6:
            raise K.KernelError("Those axes aren't parallel — the middle axis needs parallel axes")
        return (p1 + p2) / 2, _unit(d1)
    # two parallel planes/faces: the axis lies in the mid plane, through the middle of the two faces,
    # along their longer side (or the other way with turn90)
    _t1, pa, ca, fa = got[0]
    _t2, pb, cb, _fb = got[1]
    if abs(float(pa.normal @ pb.normal)) < 1 - 1e-6:
        raise K.KernelError("Those planes aren't parallel — the middle axis needs parallel faces or planes")
    n = _unit(np.asarray(pa.normal, float))
    n = n if float(n @ np.asarray(ca, float)) >= float(n @ np.asarray(cb, float)) else -n
    mid = (np.asarray(ca, float) + np.asarray(cb, float)) / 2
    xdir = _unit(np.asarray(pa.xdir, float) - n * float(np.asarray(pa.xdir, float) @ n))
    ydir = _unit(np.cross(n, xdir))
    direction = xdir
    if fa is not None:
        try:
            verts = np.asarray(K.tessellate(fa).verts, float)
            if len(verts):
                eu = float(np.ptp(verts @ xdir))
                ev = float(np.ptp(verts @ ydir))
                if ev > eu:
                    direction = ydir
        except Exception:
            pass
    if p.get("turn90"):
        direction = ydir if direction is xdir else xdir
    return mid, _unit(direction)


def region_signature(face, outer=None):
    """What identifies a sketch region: where it is and how big, and — when known — `outer`, the ids of the sketch
    curves its outside boundary runs along. Curve ids survive edits to the sketch, so a region keeps being found
    after holes are drawn inside it or it is resized, as in Onshape."""
    info = K.face_info(face)
    sig = {"c": info["c"], "area": info["area"], "loops": K.face_loops(face), "edges": len(K.edges(face))}
    if outer:
        sig["outer"] = outer
        lo, hi = K.bbox(face)
        sig["box"] = [[float(x) for x in lo], [float(x) for x in hi]]      # where it was, for a later split
    return sig


def _split_pieces(r, pairs):
    """The region of ref r after a line was drawn across it: the regions that each run along some of its old
    outline curves, lie where it was, and between them run along all of those curves with about its area (less
    for any holes drawn at the same time). Nearest first, so a neighbour that merely shares an edge is left out.
    None if no such set."""
    want = set(r["outer"])
    box = r.get("box")
    pad = 0.0
    if box:
        lo, hi = np.asarray(box[0], float), np.asarray(box[1], float)
        pad = 0.02 * float(np.linalg.norm(hi - lo)) + 1e-6
    cands = []
    for f, info in pairs:
        o = set(info.get("outer") or ())
        if not (o & want):
            continue
        c = np.asarray(info["c"], float)
        if box and (np.any(c < lo - pad) or np.any(c > hi + pad)):
            continue
        cands.append((float(np.linalg.norm(c - np.asarray(r["c"], float))), f, info))
    cands.sort(key=lambda t: t[0])
    got, area, covered = [], 0.0, set()
    for _d, f, info in cands:
        if area + info["area"] > r["area"] * 1.02 + 1e-9:
            continue
        got.append(f)
        area += info["area"]
        covered |= set(info["outer"])
        if want <= covered:
            break
    return got if len(got) > 1 and want <= covered else None


def _joined(faces_):
    """Pieces of a split region as the one face they make together (the line across it dropped), or None."""
    try:
        sh = faces_[0]
        for q in faces_[1:]:
            sh = K.fuse(sh, q)
        fs = K.faces(K.clean(sh))
        total = sum(K.face_info(q)["area"] for q in faces_)
        if len(fs) == 1 and abs(K.face_info(fs[0])["area"] - total) < 1e-6 * max(total, 1.0):
            return fs[0]
    except Exception:
        pass
    return None


def region_outers(sk, plane, regions):
    """For each region face: the sorted ids of the sketch curves its outer boundary runs along, or None when an
    edge of it can't be put down to one curve (text outlines, say)."""
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    from OCP.BRepTools import BRepTools
    from .naming import CurveLocator
    loc = CurveLocator(sk)
    if not loc.owners or not regions:
        return [None] * len(regions)
    out = []
    for face in regions:
        ids = set()
        for e in K.edges(BRepTools.OuterWire_s(face)):
            ad = BRepAdaptor_Curve(e)
            mid = ad.Value((ad.FirstParameter() + ad.LastParameter()) / 2)
            cid = loc.find(plane.to_local(np.array([mid.X(), mid.Y(), mid.Z()])))
            if cid is None:
                ids = None
                break
            ids.add(cid)
        out.append(sorted(ids) if ids else None)
    return out


def _region_score(info, r, bb):
    scale = math.sqrt(max(info["area"], r["area"], 1e-9))
    s = np.linalg.norm(np.array(info["c"]) - np.array(r["c"])) / scale
    if bb is not None and r.get("bb"):
        s = min(s, np.linalg.norm(_norm_pos(info["c"], bb) - _norm_pos(r["c"], r["bb"])))
    s += abs(info["area"] - r["area"]) / max(info["area"], r["area"], 1e-9)
    if "loops" in r:
        s += abs(info["loops"] - r["loops"]) * 1.0
        s += min(abs(info["edges"] - r["edges"]), 4) * 0.15
    return s


def _note_twins(infos):
    """Regions bounded by the very same curves (the two halves of a circle with a line across it) can only be told
    apart by where they lie: each is given all their places, so that when the sketch is resized they can be matched
    up together (#150)."""
    groups = {}
    for info in infos:
        if info.get("outer"):
            groups.setdefault(tuple(info["outer"]), []).append(info)
    for same in groups.values():
        if len(same) > 1:
            places = [[*map(float, i["c"]), float(i["area"])] for i in same]
            for i, info in enumerate(same):
                info["twins"], info["twin"] = places, i
    return infos


def _match_twins(places, bb0, infos, bb1):
    """Which region each of `places` ([x, y, z, area], as they were picked) is now, matched all together so that no
    two get the same one, as indices into infos. Squared distances: the best match then keeps the regions in the same
    order however far they all moved."""
    from scipy.optimize import linear_sum_assignment
    old, new = np.array([q[:3] for q in places], float), np.array([i["c"] for i in infos], float)
    a0, a1 = np.array([q[3] for q in places], float), np.array([i["area"] for i in infos], float)
    size = ((a0[:, None] - a1[None, :]) / np.maximum(np.maximum(a0[:, None], a1[None, :]), 1e-9)) ** 2
    scale = max(float(np.mean(a0)), 1e-9)
    costs = [((old[:, None] - new[None, :]) ** 2).sum(2) / scale + size]
    if bb0 is not None and bb1 is not None:                  # (or by where they lie within the whole sketch)
        u, v = np.array([_norm_pos(q, bb0) for q in old]), np.array([_norm_pos(q, bb1) for q in new])
        costs.append(((u[:, None] - v[None, :]) ** 2).sum(2) + size)
    picks = [(float(c[rows, cols].sum()), cols) for c in costs for rows, cols in [linear_sum_assignment(c)]]
    return [int(i) for i in min(picks, key=lambda t: t[0])[1]]


def _twin_of(r, refs, same, bb):
    """The face for ref r among `same` regions [(face, info)], all bounded by the same curves as it was: matched
    together with the others like it. None when there's nothing to match it with."""
    infos = [info for _f, info in same]
    if len(r.get("twins") or ()) == len(same):
        return same[_match_twins(r["twins"], r.get("bb"), infos, bb)[r["twin"]]][0]
    places = []                                              # (files from before the twins were noted down)
    for q in refs:
        at = [*map(float, q["c"]), float(q["area"])]
        if q["sketch"] == r["sketch"] and q.get("outer") == r["outer"] and at not in places:
            places.append(at)
    if not 1 < len(places) <= len(same):
        return None
    mine = places.index([*map(float, r["c"]), float(r["area"])])
    return same[_match_twins(places, r.get("bb"), infos, bb)[mine]][0]


def resolve_regions(state: ModelState, refs):
    out = []
    for r in refs:
        sk = state.sketches.get(r["sketch"])
        if sk is None:
            raise K.KernelError("Missing sketch")
        pairs = list(zip(sk.regions, sk.region_info))
        if r.get("outer"):
            # the region whose outside runs along the same sketch curves — found however much it changed inside
            # (holes drawn in it) or in size; only if no region (or several) has that boundary does position decide
            same = [(f, info) for f, info in pairs if info.get("outer") == r["outer"]]
            if not same:
                # its outline was changed — a notch cut into it, its corners filleted, a tab added: the region
                # whose outside still runs along every one of those curves (and some new ones)
                want = set(r["outer"])
                same = [(f, info) for f, info in pairs if info.get("outer") and want <= set(info["outer"])]
            if len(same) == 1:
                out.append(same[0][0])
                continue
            if same:
                twin = _twin_of(r, refs, same, sk.bb)
                if twin is not None:
                    out.append(twin)
                    continue
                pairs = same
            else:
                # a line drawn across it: keep all of it — its pieces, joined back into one face
                pieces = _split_pieces(r, pairs)
                whole = _joined(pieces) if pieces else None
                if whole is not None:
                    out.append(whole)
                    continue
        best, best_s = None, 1e9
        for f, info in pairs:
            s = _region_score(info, r, sk.bb)
            if s < best_s:
                best, best_s = f, s
        if best is None or best_s > 1.5:
            raise K.KernelError("Missing sketch region")
        out.append(best)
    return out


def region_ref(state_or_result, sketch_fid, face):
    """Signature of a sketch region. Accepts a ModelState or the SketchResult itself."""
    sr = state_or_result
    if isinstance(sr, ModelState):
        sr = sr.sketches.get(sketch_fid)
    info = None
    if sr is not None:
        info = next((dict(i) for f, i in zip(sr.regions, sr.region_info) if f.IsSame(face)), None)
    ref = {"sketch": sketch_fid, **(info or region_signature(face))}
    if sr is not None and sr.bb is not None:
        ref["bb"] = [list(map(float, sr.bb[0])), list(map(float, sr.bb[1]))]
    return ref


def resolve_axis(state: ModelState, ref):
    kind = ref.get("kind")
    if kind == "std":
        d = {"X": [1, 0, 0], "Y": [0, 1, 0], "Z": [0, 0, 1]}[ref["name"]]
        return np.zeros(3), np.array(d, float)
    if kind == "sketch_line":
        sk = state.sketches.get(ref["sketch"])
        if sk is None or ref["line"] not in sk.sketch.entities:
            raise K.KernelError("Missing axis")
        e = sk.sketch.entities[ref["line"]]
        a = sk.plane.to_world(*sk.sketch.points[e["p1"]])
        b = sk.plane.to_world(*sk.sketch.points[e["p2"]])
        d = b - a
        if np.linalg.norm(d) < 1e-9:
            raise K.KernelError("Axis has zero length")
        return a, d / np.linalg.norm(d)
    if kind == "edge":
        _, e = resolve(state, ref["edge"], "edge")
        ln = K.edge_line(e)
        if ln is None:
            info = K.edge_info(e)
            if "axis" in info:
                return np.array(info["center"]), np.array(info["axis"])
            raise K.KernelError("Axis edge must be straight or circular")
        return ln
    if kind == "face":                         # a round face: the axis it turns about
        _, f = resolve(state, ref["face"], "face")
        ax = K.face_axis(f)
        if ax is None:
            raise K.KernelError("Axis face must be round (a cylinder, cone or other turned face)")
        return ax
    if kind == "face_normal":                  # a flat face, as a direction (#91): square to it
        _, f = resolve(state, ref["face"], "face")
        pl = K.planar_face_plane(f, ref_outward(ref["face"]))
        if pl is None:
            raise K.KernelError("That face isn't flat — pick a flat face, a plane, an edge or an axis")
        return np.asarray(K.face_info(f)["c"], float), np.asarray(pl.normal, float)
    if kind == "plane_normal":                 # a plane, as a direction (#91): its normal
        pl = resolve_plane(state, ref.get("plane") or {})
        return np.asarray(pl.origin, float), np.asarray(pl.normal, float)
    if kind == "axis":                         # a datum axis feature
        ax = getattr(state, "axes", {}).get(ref.get("fid")) if ref else None
        if ax is None:
            raise K.KernelError("Missing axis")
        return np.asarray(ax[0], float), np.asarray(ax[1], float)
    if kind == "mate_connector":               # its Z axis
        if "inline" in ref:                    # one made in the feature's own dialog (#67)
            fr = inline_connector(state, ref["inline"])
            return np.asarray(fr["o"], float), np.asarray(fr["z"], float)
        fr = state.connectors.get(ref.get("fid"))
        if fr is None:
            raise K.KernelError("Missing axis: the mate connector is gone")
        return np.asarray(fr["o"], float), np.asarray(fr["z"], float)
    raise K.KernelError("Select an axis")


# --------------------------------------------------------------------------- applying a body to the part set

def is_compound_part(part) -> bool:
    """A compound of solids (from the Compound feature): one part made of several solids that share their
    touching faces. Every other part is a single solid."""
    return part is not None and len(K.solids(part.shape)) > 1


def part_kind(part) -> str:
    """"solid", "compound" (several solids), "surface" or "curve" (only edges: a helix, a projected curve …)."""
    n = len(K.solids(part.shape))
    if n:
        return "compound" if n > 1 else "solid"
    return "surface" if K.has_faces(part.shape) else "curve"


def set_part_shape(state: ModelState, part: Part, shape):
    """Store a new shape for a part; disjoint solids become separate parts (like Onshape) — except a compound,
    which stays one part and is glued again so its solids keep sharing their touching faces."""
    pieces = K.solids(shape)
    if is_compound_part(state.parts.get(part.id)) and len(pieces) > 1:
        try:
            glued = K.glue_solids(pieces)
        except K.KernelError:
            glued = K.make_compound(pieces)
        state.parts[part.id] = Part(part.id, part.name, glued, part.color)
        return
    if len(pieces) <= 1:
        state.parts[part.id] = Part(part.id, part.name, pieces[0] if pieces else shape, part.color)
        return
    state.parts[part.id] = Part(part.id, part.name, pieces[0], part.color)
    for i, extra in enumerate(pieces[1:], 1):
        pid = f"{part.id}.{i}"
        state.parts[pid] = Part(pid, f"{part.name} ({i + 1})", extra, part.color)


def apply_body(state: ModelState, body, op: str, fid: str, scope=None):
    """Merge a tool body into the model according to op: new / add / remove / intersect."""
    if body is None:
        raise K.KernelError("Feature produced no geometry")
    sols = K.solids(body)
    if not sols:
        raise K.KernelError("Feature produced no solid")
    # curves (helixes) aren't material: never merge into them
    targets = [state.parts[p] for p in (scope or state.parts) if p in state.parts and K.faces(state.parts[p].shape)]
    if op == "add":
        # a compound keeps its separate solids: Add would fuse them into one, so new material isn't merged into it
        targets = [p for p in targets if not is_compound_part(p)]
    if op == "new" or (op == "add" and not targets):
        for s in sols:
            state.new_part(s, fid)
        return
    if op == "add":
        merged_into = []
        remaining = []
        for s in sols:
            hit = [p for p in targets if K.touches_or_intersects(p.shape, s)]
            if not hit:
                remaining.append(s)
                continue
            keep = hit[0]
            shape = keep.shape
            for p in hit[1:]:
                shape = K.fuse(shape, p.shape)
                state.parts.pop(p.id, None)
                targets.remove(p)
            shape = K.fuse(shape, s)
            state.parts[keep.id] = Part(keep.id, keep.name, shape, keep.color)
            targets[targets.index(keep)] = state.parts[keep.id]
            merged_into.append(keep.id)
        for s in remaining:
            state.new_part(s, fid)
        return
    hit_any = False
    for p in list(targets):
        if not K.intersects(p.shape, body):
            if op == "intersect":
                continue
            continue
        hit_any = True
        res = K.cut(p.shape, body) if op == "remove" else K.common(p.shape, body)
        if not K.solids(res):
            state.parts.pop(p.id)
            continue
        set_part_shape(state, p, res)
    if not hit_any:
        raise K.KernelError("Feature does not intersect any part")


# --------------------------------------------------------------------------- feature implementations

# --------------------------------------------------------------------------- variables & expressions

# params that hold numbers — these may also be expressions like "#wall * 2"
NUMERIC_KEYS = {"depth", "depth2", "angle", "radius", "distance", "thickness", "offset", "count", "spacing",
                "diameter", "counterbore_dia", "counterbore_depth", "dx", "dy", "dz", "rotate",
                "draft", "pitch", "twist", "scale_end", "major", "length", "clearance", "thread_clearance",
                "countersink_dia", "k", "relief_scale",
                # second-direction / other-side boxes, transform scale and helix: every number box a feature dialog
                # has must be listed here, or an expression typed in it reaches the geometry as text
                "thickness2", "offset2", "draft_angle", "draft_angle2", "angle2", "radius2", "distance2", "spacing2",
                "count2", "scale", "turns", "height", "start_angle"}

# number boxes that hold a whole count
WHOLE_KEYS = {"count", "count2"}


# what each numeric param holds, for unit checking: angles, plain numbers; the rest are lengths
ANGLE_KEYS = {"angle", "rotate", "draft", "twist", "angle2", "draft2", "start_angle", "pressure_angle",
              "draft_angle", "draft_angle2"}
NUMBER_KEYS = {"count", "count2", "k", "relief_scale", "scale_end", "turns", "ray_index", "teeth", "scale"}
ANY_KEYS = {"round_to", "density", "module"}


def param_kind(key) -> str:
    if key in ANGLE_KEYS:
        return "angle"
    if key in NUMBER_KEYS:
        return "number"
    if key in ANY_KEYS:
        return "any"
    return "length"


# numeric params of plugin features: feature type -> set of keys (filled in by freeshape.plugins)
EXTRA_NUMERIC: dict = {"measure_value": {"round_to", "ray_offset", "ray_index", "density"}, "compound": {"tolerance"},
                       "constrained_surface": {"tolerance"}}


def prepare(f, state):
    """A copy of feature f with every expression evaluated against the variables defined so far."""
    p = f.get("params", {})
    keys = NUMERIC_KEYS | EXTRA_NUMERIC.get(f.get("type"), set())
    if not any(isinstance(p.get(k), str) for k in keys):
        return f
    p2 = dict(p)
    for k in keys:
        v = p2.get(k)
        if isinstance(v, str):
            want = param_kind(k) if k in NUMERIC_KEYS else "any"      # plugin fields: not checked
            from .expr import text_problem
            why = text_problem(v, state.vars)
            if why:
                raise K.KernelError(f"{k.replace('_', ' ').capitalize()} '{v}': {why}")
            val = parse_number(v, angle=(want == "angle"), variables=state.vars)
            if val is None:
                bad = [n for n in var_names(v) if n not in state.vars]
                raise K.KernelError(f"Unknown variable #{bad[0]}" if bad else f"Can't read '{v}'")
            from .expr import check_units
            why = check_units(v, want, state.var_kinds)
            if why:
                raise K.KernelError(f"{k.replace('_', ' ').capitalize()} '{v}': {why}")
            p2[k] = int(round(val)) if k in WHOLE_KEYS else val
    return dict(f, params=p2)


def run_variable(state, f):
    p = f["params"]
    name = str(p.get("name", "")).strip().lstrip("#")
    if not name or not name.replace("_", "a").isalnum() or name[0].isdigit():
        raise K.KernelError("Variable names use letters, digits and _ (not starting with a digit)")
    val = parse_number(p.get("expr", ""), variables=state.vars)
    if val is None:
        bad = [n for n in var_names(p.get("expr", "")) if n not in state.vars]
        raise K.KernelError(f"Unknown variable #{bad[0]}" if bad else "Enter a value or expression")
    state.vars[name] = val
    state.var_kinds[name] = "any"          # (the old Variable feature has no unit: never checked)


def run_measure_value(state, f):
    from . import measure_value as MV
    MV.run(state, f)


def run_sketch(state, f):
    p = f["params"]
    plane = resolve_plane(state, p["plane"])
    sk = Sketch.from_dict(p["sketch"])
    # projected part edges go where their edges are now (#123)
    from .sketch_links import follow_links
    linked = follow_links(sk, state, plane)
    # dimensions driven by variables are re-evaluated and the sketch re-solved
    driven = [c for c in sk.constraints if isinstance(c.get("expr"), str)]
    from .expr import eval_text, text_problem
    for c in driven:
        why = text_problem(c["expr"], state.vars)
        if why:
            raise K.KernelError(f"Dimension '{c['expr']}': {why}")
        val = parse_number(c["expr"], angle=(c["type"] == "angle"), variables=state.vars)
        if val is None:
            bad = [n for n in var_names(c["expr"]) if n not in state.vars]
            raise K.KernelError(f"Unknown variable #{bad[0]}" if bad else f"Can't read '{c['expr']}'")
        c["value"] = val
    if (driven or linked) and not sk.solve():
        # a variable gave a dimension a value the sketch can't take (it would break its other constraints): say so,
        # rather than building regions from geometry that doesn't match its own dimensions. (A clash the sketch
        # already had, among dimensions no variable drives, is left as it was before.)
        failing = [c for c in driven if c["id"] in sk.status.get("bad", ())]
        if failing:
            dims = ", ".join(f"'{c['expr']}'" for c in failing[:3]) + (" …" if len(failing) > 3 else "")
            raise K.KernelError(f"The sketch can't be solved with these variable values — check dimension {dims}")
        if linked:
            raise K.KernelError("The sketch can't follow the part edges it projects — check its dimensions and "
                                "constraints")
    for e in sk.entities.values():             # text that comes from variables: "PN-" + #part
        if e["type"] == "text" and e.get("expr"):
            try:
                e["text"] = eval_text(e["expr"], state.vars)
            except ValueError as err:
                raise K.KernelError(f"Sketch text {e['expr']}: {err}")
            if not e["text"].strip():
                raise K.KernelError(f"Sketch text {e['expr']} is empty")
    sk.update_driven()                          # driven (reference) dimensions show the sizes as they are now (#131)
    regions = K.sketch_regions(plane, sk.curves())
    bb = K.bbox(K.compound(regions)) if regions else None
    outers = region_outers(sk, plane, regions)
    state.sketches[f["id"]] = SketchResult(plane, sk, regions,
                                           _note_twins([region_signature(r, o) for r, o in zip(regions, outers)]), bb)


def _profiles(state, p):
    profs = resolve_regions(state, p.get("regions", []))
    for fr in p.get("faces", []):
        _, face = resolve(state, fr, "face")
        profs.append(face)
    return profs


def _profile_normal(state, p, profs):
    if p.get("regions"):
        return state.sketches[p["regions"][0]["sketch"]].plane.normal
    pl = K.planar_face_plane(profs[0], bool(p.get("faces")) and ref_outward(p["faces"][0]))
    if pl is None:
        raise K.KernelError("Profile face must be planar")
    return pl.normal


def extrude_way(state, p, n):
    """The way an Extrude goes before any flip: the profile's normal, or (Onshape's Direction, #77) along the
    edge / sketch line / axis picked, turned to the profile's side."""
    n = np.asarray(n, float) / np.linalg.norm(n)
    ref = p.get("direction") if p.get("own_direction") else None
    if not ref:
        return n
    _a, dv = resolve_axis(state, ref)
    dv = np.asarray(dv, float)
    dv = dv / np.linalg.norm(dv)
    if abs(float(dv @ n)) < 1e-6:
        raise K.KernelError("That direction lies in the sketch plane — pick an edge, axis, face or plane that "
                            "leaves it")
    return dv if float(dv @ n) > 0 else -dv


def extrude_start_shift(p, way):
    """How far the profiles move before extruding: Onshape's Starting offset (#77), along the way the extrusion
    goes (extrude_way: the profile's normal, or the Direction picked — so a slanted extrusion slides along its
    direction rather than lifting off it)."""
    if not p.get("start_offset"):
        return np.zeros(3)
    dist = float(p.get("start_dist", 0.0) or 0.0)
    way = np.asarray(way, float) / np.linalg.norm(way)
    return way * (-dist if p.get("start_flip") else dist)


def run_extrude(state, f):
    from . import body_options as BO
    p = f["params"]
    profs = BO.profiles(state, p, _profiles(state, p))
    if not profs:
        raise K.KernelError("Select sketch regions or a planar face")
    n = BO.profile_normal(state, p, profs)
    way = extrude_way(state, p, n)
    shift = extrude_start_shift(p, way)
    if np.linalg.norm(shift) > 1e-12:
        profs = [K.translate(fc, shift) for fc in profs]

    def origin():
        return _profile_origin(state, p, profs) + (shift if p.get("regions") else 0.0)
    surface = BO.creation(p) == "surface"
    op = p.get("op", "add") if not surface else "new"
    flip = p.get("flip", False)
    end = p.get("end", "blind")
    depth = float(p.get("depth", 10))
    symmetric = end == "symmetric"
    cutting = op in ("remove", "intersect")
    if cutting and not p.get("regions"):
        # cutting from a face goes into the part by default
        flip = not flip
    # (files from before per-end options only had a Blind second end, and only after a Blind first end)
    second = bool(p.get("second")) and end not in ("symmetric", "through") and (end == "blind" or "end2" in p)
    end2 = p.get("end2", "blind") if second else None
    # the second end's own Opposite direction: it goes out the same way as the first end, and the extrusion is
    # what lies between the two ends (like a starting offset)
    same_side = second and bool(p.get("flip2")) and end2 not in ("symmetric", "through")
    draft_on = bool(p.get("draft")) and not surface
    a1 = float(p.get("draft_angle", 0)) if draft_on and end not in UP_TO else 0.0
    a2 = float(p.get("draft_angle2", 0)) if draft_on and p.get("draft2") and end2 not in UP_TO else 0.0
    through_both = end == "through" and (p.get("both", False) or (cutting and p.get("regions")))

    def through_len():
        lo, hi = np.full(3, 1e18), np.full(3, -1e18)
        for part in state.parts.values():
            a, b = K.bbox(part.shape)
            lo, hi = np.minimum(lo, a), np.maximum(hi, b)
        return float(np.linalg.norm(hi - lo)) * 2 + 10 if state.parts else depth

    def one_side(direction, end_type, length, up_to, offset, angle):
        """One end of the extrusion, from the sketch outwards: blind, through all or up to something — the
        same code for the first and the second end."""
        if end_type in UP_TO:
            q = dict(p, end=end_type, up_to=up_to, offset=offset)
            body = K.swept_together(profs, lambda prof: _sweep_up_to(state, q, prof, "extrude", direction))
        else:
            body = K.extrude(profs, direction, through_len() if end_type == "through" else length)
        if angle:
            body = BO.taper(body, origin(), n, direction, angle)
        return body

    mirror_end = second and end2 == "symmetric"

    def mirror_plane():
        nn = np.asarray(n, float) / np.linalg.norm(n)
        x = np.cross(nn, [0, 0, 1] if abs(nn[2]) < 0.9 else [1, 0, 0])
        return K.Plane(origin(), x / np.linalg.norm(x), nn)

    def make(direction):
        if mirror_end:
            # second end "Symmetric": whatever the first end is (up to a vertex, a draft…), the other side is its
            # mirror image over the sketch plane — like extruding one way then Mirror → Add
            body = one_side(direction, end, depth, p.get("up_to"), p.get("offset", 0.0), a1)
            return K.combine([body, K.mirror(body, mirror_plane())])
        side1 = ("blind" if symmetric else end, depth / 2 if symmetric else depth, p.get("up_to"),
                 p.get("offset", 0.0), a1)
        if symmetric:
            side2 = ("blind", depth / 2, None, 0.0, a1)
        elif through_both:
            side2 = ("through", 0.0, None, 0.0, a1)
        elif second:
            side2 = (end2, float(p.get("depth2", 0)), p.get("up_to2"), p.get("offset2", 0.0), a2)
        else:
            side2 = None
        if same_side:
            # both start at the sketch and go the same way, so the one that goes further holds the other
            solid = all(f.ShapeType() == 4 for f in profs)
            size = (lambda b: K.volume(b)) if solid else (lambda b: K.mass_props(b)["area"])
            near, far = sorted((one_side(direction, *side1), one_side(direction, *side2)), key=size)
            if size(far) - size(near) <= 1e-9 * max(size(far), 1.0):
                raise K.KernelError("Both ends are in the same place — the second end has to stop short of the "
                                    "first (or turn its arrow round)")
            body = K.cut(far, near)
            if body is None or (all(f.ShapeType() == 4 for f in profs) and K.volume(body) <= 1e-9):
                raise K.KernelError("Nothing is left between the two ends")
            return body
        plain = not (a1 or a2) and end not in UP_TO and (side2 is None or side2[0] in ("blind", "through"))
        if plain:
            # one prism from end to end (as files made before per-end options always did)
            if end == "through":
                dd = through_len()
                return K.extrude(profs, direction, dd, depth2=dd if through_both else 0.0)
            depth2 = float(p.get("depth2", 0)) if second else 0.0
            return K.extrude(profs, direction, depth, symmetric=symmetric, depth2=depth2)
        body = one_side(direction, *side1)
        start = crossing_start(direction)
        if start is not None:
            # the second end's vertex is on the first end's side (Onshape's trick: both ends up to the same
            # vertex, the second stopping short by X → a slab X thick ending at the vertex): the extrusion
            # starts out there instead of at the sketch
            if start > 0:
                body = K.cut(body, K.extrude(profs, direction, start))
            elif start < 0:
                body = K.combine([body, K.extrude(profs, -direction, -start)])
            if body is None or (all(f.ShapeType() == 4 for f in profs) and K.volume(body) <= 1e-9):
                raise K.KernelError("The second end is past the first end — make it stop short by less")
            return body
        if side2 is not None:
            body = K.combine([body, one_side(-direction, *side2)])
        return body

    def crossing_start(direction):
        """Where the extrusion starts (along `direction`, from the sketch) when the second end is up to a vertex
        that lies on the first end's side; None when it doesn't (the usual case)."""
        if same_side or not (second and end2 == "up_to_vertex" and (p.get("up_to2") or {}).get("kind") == "vertex"):
            return None
        q = resolve_point(state, p["up_to2"]["ref"])
        dn = np.asarray(direction, float) / np.linalg.norm(direction)
        reach = float((q - origin()) @ dn)      # how far along the first end's way
        if reach <= 1e-9:
            return None
        return reach - float(p.get("offset2", 0.0) or 0.0)    # stopping short: back towards the sketch

    d = -way if flip else way
    body = make(d)
    if cutting and end == "blind" and not second and state.parts:
        # like Onshape, a cut that misses everything is tried in the other direction
        targets = [state.parts[i] for i in (p.get("scope") or state.parts) if i in state.parts]
        if not any(K.intersects(t.shape, body) for t in targets):
            alt = make(-d)
            if any(K.intersects(t.shape, alt) for t in targets):
                body = alt
                state.turned.add(f["id"])
    from . import naming
    naming.note_sweep(state, f["id"], body, p, normal=n)
    BO.apply(state, body, dict(p, op=op), f["id"])


def _profile_origin(state, p, profs):
    """A point on the plane the profiles lie in (where an extrusion starts)."""
    if p.get("regions"):
        return np.asarray(state.sketches[p["regions"][0]["sketch"]].plane.origin, float)
    lo, hi = K.bbox(K.compound(profs))
    return (lo + hi) / 2


UP_TO = ("up_to_face", "up_to_vertex", "up_to_part", "up_to_next")
UP_TO_LABELS = [("up_to_next", "Up to next"), ("up_to_face", "Up to face"), ("up_to_part", "Up to part"),
                ("up_to_vertex", "Up to vertex")]


def _model_size(state, extra=()):
    lo, hi = np.full(3, 1e18), np.full(3, -1e18)
    for shp in [pt.shape for pt in state.parts.values()] + list(extra):
        a, b = K.bbox(shp)
        lo, hi = np.minimum(lo, a), np.maximum(hi, b)
    return float(np.linalg.norm(hi - lo)) if np.all(hi >= lo) else 100.0


def _sweep_up_to(state, p, face, kind, how):
    """One profile swept (extrude: along direction `how`; revolve: about axis `how` = (point, dir)) until it
    meets what p["up_to"] names: the next part in the way, a face (or plane), a part, or a vertex."""
    end = p.get("end")
    target = p.get("up_to") or {}
    offset = float(p.get("offset", 0.0) or 0.0)
    sheet = face.ShapeType() != 4             # a curve (wire) making a surface, not a face making a solid
    start = _first_point(face) if sheet else K.interior_point(face)     # a point on the profile
    size = _model_size(state, [face]) * 2 + 10

    if kind == "extrude":
        d = np.asarray(how, float) / np.linalg.norm(how)

        def sweep_long():
            return K.extrude([face], d, size)

        def far_end():
            return K.translate(face, d * size)
        seed = start + d * max(size * 1e-5, 1e-4)
    else:
        ap, ad = np.asarray(how[0], float), np.asarray(how[1], float)

        def sweep_long():
            return K.revolve([face], ap, ad, 359.0)

        def far_end():
            return K.rotate(face, ap, ad, 359.0)
        step = 0.05 if np.linalg.norm(np.cross(start - ap, ad)) > 1e-9 else 0.0
        seed = K.rotate_point(start, ap, ad, step)

    if end == "up_to_vertex":
        if target.get("kind") != "vertex":
            raise K.KernelError("Pick the vertex to go up to")
        q = resolve_point(state, target["ref"])
        if kind == "extrude":
            depth = float((q - start) @ d) - offset
            if depth <= 1e-9:
                raise K.KernelError("That vertex is behind the profile — click the direction arrow to flip it")
            return K.extrude([face], d, depth)
        ang = K.angle_about(start, q, ap, ad)
        if ang <= 1e-6:
            raise K.KernelError("That vertex is behind the profile — click the direction arrow to flip it")
        return K.revolve([face], ap, ad, ang)

    if end == "up_to_face":
        if target.get("kind") == "face":
            _pid, tf = resolve(state, target["ref"], "face")
            tool = K.termination_face(tf, offset, start)
        elif target.get("kind") == "plane":
            tool = K.termination_plane(resolve_plane(state, target["ref"]), offset, start)
        else:
            raise K.KernelError("Pick the face or plane to go up to")
    elif end == "up_to_part":
        pid = target.get("id") if target.get("kind") == "part" else None
        if pid not in state.parts:
            raise K.KernelError("Pick the part to go up to")
        tool = state.parts[pid].shape
    else:                                                   # up to next: whatever part is in the way first
        if not state.parts:
            raise K.KernelError("There are no parts for it to reach")
        tool = K.compound([pt.shape for pt in state.parts.values()])
    if sheet:
        body = K.keep_sheet_from(sweep_long(), tool, face)
    else:
        body = K.keep_piece_from(sweep_long(), tool, seed)
    if K.reaches_end(body, far_end()):                      # it went round what should stop it (#179)
        raise K.KernelError("What it goes up to covers only part of the profile, so it can't stop there — use a "
                            "smaller profile, or another end type such as Up to face")
    if kind == "extrude" and end in ("up_to_part", "up_to_next") and abs(offset) > 1e-12:
        # stop short by: the extrusion less its last `offset` along the way it goes (#77)
        if offset < 0:
            raise K.KernelError("Up to part / next can only stop short (a positive offset)")
        short = K.common(body, K.translate(body, -d * offset))
        if short is None or (not sheet and K.volume(short) <= 1e-9):
            raise K.KernelError("Stopping that short leaves nothing — use a smaller offset")
        body = short
    return body


def up_to_side(state, ftype, p, which=1) -> int:
    """Which way an Extrude / Revolve "Up to …" end has to go to reach its target: +1 the way it points without
    Opposite direction, -1 the other way, 0 if that can't be told (or either way works). which=2: the extrude's
    second end (its +1 is still the first end's way, as the second end always runs opposite the first). Used by
    the dialog to turn the arrow towards the face / vertex / part picked, as Onshape does."""
    from . import body_options as BO
    end = p.get("end") if which == 1 else p.get("end2")
    target = (p.get("up_to") if which == 1 else p.get("up_to2")) or {}
    if end not in UP_TO:
        return 0
    try:
        profs = BO.profiles(state, p, _profiles(state, p))
        if not profs:
            return 0
        solid_profs = [f for f in profs if f.ShapeType() == 4]

        def target_point():
            if end == "up_to_vertex" and target.get("kind") == "vertex":
                return resolve_point(state, target["ref"])
            if end == "up_to_face" and target.get("kind") == "face":
                return np.asarray(K.face_info(resolve(state, target["ref"], "face")[1])["c"], float)
            if end == "up_to_part" and target.get("kind") == "part" and target.get("id") in state.parts:
                lo, hi = K.bbox(state.parts[target["id"]].shape)
                return (np.asarray(lo, float) + np.asarray(hi, float)) / 2
            return None
        if ftype == "revolve":
            if end == "up_to_next" or not solid_profs:
                return 0
            a, d = resolve_axis(state, p.get("axis", {}))
            q = target_point()
            if q is None and end == "up_to_face" and target.get("kind") == "plane":
                return 0
            if q is None:
                return 0
            ang = K.angle_about(K.interior_point(solid_profs[0]), q, a, d)
            if ang < 1e-6 or abs(ang - 180) < 1e-6:
                return 0
            return 1 if ang < 180 else -1
        n0 = np.asarray(BO.profile_normal(state, p, profs), float)
        n = extrude_way(state, p, n0)
        cutting = p.get("op", "add") in ("remove", "intersect")
        if cutting and not p.get("regions"):
            n = -n                                         # (as run_extrude: cuts from a face go into the part)
        o = _profile_origin(state, p, profs) + extrude_start_shift(p, extrude_way(state, p, n0))
        if end == "up_to_face" and target.get("kind") == "plane":
            pl = resolve_plane(state, target["ref"])
            pn = np.asarray(pl.normal, float)
            den = float(n @ pn)
            if abs(den) < 1e-6:
                return 0
            t = float((np.asarray(pl.origin, float) - o) @ pn) / den
        elif end in ("up_to_face", "up_to_vertex"):
            q = target_point()
            if q is None:
                return 0
            t = float((q - o) @ n)
        else:                                              # up to next / up to a part: which way meets it
            if not solid_profs:
                return 0
            pid = target.get("id") if end == "up_to_part" and target.get("kind") == "part" else None
            if end == "up_to_part" and pid not in state.parts:
                return 0
            parts = [state.parts[pid]] if pid else list(state.parts.values())
            size = _model_size(state, solid_profs) * 2 + 10
            start = K.interior_point(solid_profs[0])
            eps = max(size * 1e-6, 1e-5)

            def meets(direction):
                sweep = K.extrude(solid_profs, direction, size)
                for pt in parts:
                    # building onto a part from its own face: that part isn't "the next one" that way
                    if not cutting and K._point_in(pt.shape, start + direction * eps):
                        continue
                    if K.intersects(pt.shape, sweep):
                        return True
                return False
            fwd, back = meets(n), meets(-n)
            return 0 if fwd == back else (1 if fwd else -1)
        if abs(t) < 1e-7:
            return 0
        return 1 if t > 0 else -1
    except (K.KernelError, KeyError, IndexError, ValueError, TypeError):
        return 0


def _first_point(wire):
    from . import body_options as BO
    return BO._ends(wire)[0]


def run_revolve(state, f):
    from . import body_options as BO
    p = f["params"]
    profs = BO.profiles(state, p, _profiles(state, p))
    a, d = resolve_axis(state, p.get("axis", {}))
    if p.get("flip"):
        d = -d
    end = p.get("end", "full")
    if end in UP_TO:
        body = K.swept_together(profs, lambda prof: _sweep_up_to(state, p, prof, "revolve", (a, d)))
        if p.get("mirror_end"):
            # symmetric: the same revolve mirrored over the sketch plane (the plane of the profile and axis)
            nn = BO.profile_normal(state, p, profs)
            nn = np.asarray(nn, float) / np.linalg.norm(nn)
            x = np.cross(nn, [0, 0, 1] if abs(nn[2]) < 0.9 else [1, 0, 0])
            pl = K.Plane(_profile_origin(state, p, profs), x / np.linalg.norm(x), nn)
            body = K.combine([body, K.mirror(body, pl)])
        from . import naming
        naming.note_sweep(state, f["id"], body, p, axis=(a, d))
        BO.apply(state, body, p, f["id"])
        return
    angle = 360.0 if end == "full" else float(p.get("angle", 180))
    back = 0.0
    if end == "two":                                   # two directions: angle one way, angle2 the other
        back = float(p.get("angle2", 90))
        if angle + back > 360 + 1e-9:
            raise K.KernelError("The two angles add up to more than 360°")
        angle += back
    body = K.revolve(profs, a, d, angle, symmetric=(end == "symmetric"), back=back)
    from . import naming
    naming.note_sweep(state, f["id"], body, p, axis=(a, d))
    BO.apply(state, body, p, f["id"])


def _group_by_part(state, refs, kind, lost=None):
    """{part id: [faces / edges]} the references name. With `lost` (a list), a reference that can't be found any
    more is noted there (its index) and left out, rather than failing the feature (#111)."""
    groups = {}
    for i, r in enumerate(refs):
        try:
            pieces = resolve_pieces(state, r, kind)
        except K.KernelError:
            if lost is None:
                raise
            lost.append(i)
            continue
        for pid, sub in pieces:
            got = groups.setdefault(pid, [])
            if not any(sub.IsSame(x) for x in got):
                got.append(sub)
    return groups


def _note_lost(state, f, lost, total, what="edges"):
    """A fillet or chamfer that left out picks it can't find any more (#111): it still rounds the rest, and says so
    (orange in the feature list); with none of them left it fails."""
    if not lost:
        return
    if len(lost) >= total:
        raise K.KernelError(f"None of the {what} picked can be found any more (the part has changed) — edit it and "
                            f"pick them again")
    state.warnings[f["id"]] = (f"{len(lost)} of the {total} {what} picked can't be found any more (the part has "
                               f"changed), so they were left out — edit it to pick them again or take them out")


def _drop_smooth(state, f, groups, what="round"):
    """Smooth joins picked — where an earlier round meets a flat face — have no corner to round or chamfer, and
    OpenCascade quietly does nothing with them (#150 case 9): leave them out and say so; with only those picked,
    it's an error that says what to do instead."""
    total = sum(len(es) for es in groups.values())
    dropped = 0
    for pid in list(groups):
        es = groups[pid]
        flags = K.smooth_edges(state.parts[pid].shape, es)
        keep = [e for e, sm in zip(es, flags) if not sm]
        dropped += len(es) - len(keep)
        if keep:
            groups[pid] = keep
        else:
            del groups[pid]
    if dropped and not groups:
        raise K.KernelError(f"Those edges are smooth joins (where a round meets a flat face), so there is no corner "
                            f"to {what} — to make an earlier round bigger, edit that fillet instead")
    if dropped:
        msg = (f"{dropped} of the {total} edges picked are smooth joins (where a round meets a flat face), so there "
               f"was no corner to {what} there — they were left out")
        old = state.warnings.get(f["id"])
        state.warnings[f["id"]] = f"{old}; {msg}" if old else msg
    return groups


def run_fillet(state, f):
    p = f["params"]
    lost = []
    groups = _group_by_part(state, p.get("edges", []), "edge", lost)
    _note_lost(state, f, lost, len(p.get("edges", [])))
    if not groups:
        raise K.KernelError("Select edges to fillet")
    groups = _drop_smooth(state, f, groups)
    for pid, es in groups.items():
        part = state.parts[pid]
        r = float(p.get("radius", 1))
        r2 = float(p.get("radius2", 1)) if p.get("variable") else None
        propagate = p.get("tangent", True) is not False
        if not propagate:
            state.parts[pid] = Part(pid, part.name, K.fillet(part.shape, es, r, r2, propagate=False), part.color)
            state.blends.pop(pid, None)
            continue
        try:
            out = K.fillet(part.shape, es, r, r2)
            state.blends[pid] = {"base": part.shape, "specs": [(e, r, r2) for e in es], "result": out}
        except K.BlendStuck:
            raise
        except K.KernelError as err:
            out = _fillet_into_corner(state, pid, es, r, r2)
            if out is None:
                raise err
        # (the volume alone can stay the same: inside corners add just what outside ones take away, #179)
        if math.isclose(K.volume(out), K.volume(part.shape), rel_tol=1e-9, abs_tol=1e-9) and math.isclose(
                K.mass_props(out)["area"], K.mass_props(part.shape)["area"], rel_tol=1e-9, abs_tol=1e-9):
            raise K.KernelError("The fillet didn't change the part — pick sharp edges to round")   # (#150)
        state.parts[pid] = Part(pid, part.name, out, part.color)


def _fillet_into_corner(state, pid, es, r, r2):
    """A fillet OpenCascade can't add on its own — typically an edge running into a corner an earlier fillet
    rounded, with a radius as big as that fillet's or bigger (Onshape's kernel lets it overflow into the round).
    If the part's last change was a fillet, do both together on the part as it was before it: rounded in one go,
    OpenCascade blends the corner. Fillet 1 and Fillet 2 stay separate features. None if that doesn't apply."""
    rec = state.blends.get(pid)
    part = state.parts[pid]
    if rec is None or not rec["result"].IsSame(part.shape):
        return None                         # something else has changed the part since that fillet
    mapped = K.edges_on(rec["base"], es)
    if mapped is None:
        return None                         # an edge the earlier fillet made: there's nothing to redo it on
    specs = rec["specs"] + [(e, r, r2) for e in mapped]
    out = K.fillet_specs(rec["base"], specs)
    if out is None:
        return None
    state.blends[pid] = {"base": rec["base"], "specs": specs, "result": out}
    return out


def run_chamfer(state, f):
    p = f["params"]
    lost = []
    groups = _group_by_part(state, p.get("edges", []), "edge", lost)
    _note_lost(state, f, lost, len(p.get("edges", [])))
    if groups:
        groups = _drop_smooth(state, f, groups, "chamfer")
    if not groups:
        raise K.KernelError("Select edges to chamfer")
    for pid, es in groups.items():
        part = state.parts[pid]
        mode = p.get("type", "equal")
        tp = p.get("tangent")                     # None: a chamfer from before the option (see K.chamfer)
        shape = K.chamfer(part.shape, es, float(p.get("distance", 1)), mode, float(p.get("distance2", 1)),
                          float(p.get("angle", 45)), bool(p.get("flip")), None if tp is None else bool(tp))
        state.parts[pid] = Part(pid, part.name, shape, part.color)


def run_shell(state, f):
    p = f["params"]
    groups = _group_by_part(state, p.get("faces", []), "face")
    if not groups:
        raise K.KernelError("Select faces to remove")
    for pid, fs in groups.items():
        part = state.parts[pid]
        state.parts[pid] = Part(pid, part.name,
                                K.shell(part.shape, fs, float(p.get("thickness", 1)), p.get("outward", False)),
                                part.color)


def run_delete_face(state, f):
    p = f["params"]
    groups = _group_by_part(state, p.get("faces", []), "face")
    if not groups:
        raise K.KernelError("Select faces to delete")
    for pid, fs in groups.items():
        part = state.parts[pid]
        state.parts[pid] = Part(pid, part.name, K.delete_faces(part.shape, fs, p.get("mode", "heal")), part.color)


def run_move_face(state, f):
    p = f["params"]
    refs = p.get("faces", [])
    if not refs:
        raise K.KernelError("Select flat faces to move")
    dist = float(p.get("distance", 1)) * (-1 if p.get("flip") else 1)
    for r in refs:                     # one at a time: each move changes the part the next face is found in
        pid, face = resolve(state, r, "face")
        part = state.parts[pid]
        state.parts[pid] = Part(pid, part.name, K.move_face(part.shape, face, dist), part.color)


def run_offset_surface(state, f):
    p = f["params"]
    refs = p.get("faces", [])
    if not refs:
        raise K.KernelError("Select faces to offset")
    dist = float(p.get("distance", 1)) * (-1 if p.get("flip") else 1)
    for r in refs:                     # each face becomes its own new surface body
        _pid, face = resolve(state, r, "face")
        state.new_part(K.offset_surface(face, dist), f["id"])


def run_plane(state, f):
    state.planes[f["id"]] = build_plane(state, f["params"])


def run_axis(state, f):
    state.axes[f["id"]] = build_axis(state, f["params"])


def _selected_parts(state, p):
    ids = [i for i in p.get("parts", []) if i in state.parts]
    if not ids:
        raise K.KernelError("Select parts")
    return ids


# --------------------------------------------------------------------------- feature patterns
def _feature_changes(state, fids):
    """What each feature did to the model, part by part: [(part id, material added, material removed)].
    Used to repeat features (a hole, a boss, a pocket) in a pattern or mirror."""
    out = []
    for fid in fids:
        h = state.history.get(fid)
        if h is None:
            raise K.KernelError("Pick features that come before this one (and aren't suppressed)")
        before, after = h
        for pid, part in after.parts.items():
            old = before.parts.get(pid)
            if old is None:
                out.append((pid, part.shape, None))
                continue
            if old.shape is part.shape:
                continue
            add, rem = K.cut(part.shape, old.shape), K.cut(old.shape, part.shape)
            tiny = 1e-9 * max(K.volume(old.shape), 1.0)
            out.append((pid, add if K.volume(add) > tiny else None, rem if K.volume(rem) > tiny else None))
    if not out:
        raise K.KernelError("Those features don't change any part, so there's nothing to repeat")
    return out


def _repeat_features(state, f, transforms):
    """Apply what the chosen features did again at each transform (a function shape -> moved shape): one feature
    after another in the order they were made, whatever order they were picked in, so a boss standing in a pocket
    isn't cut away by the pocket's copy (#179)."""
    made = {fid: i for i, fid in enumerate(state.history)}
    fids = sorted(f["params"].get("features", []), key=lambda fid: made.get(fid, -1))
    shapes = {}
    for pid, add, rem in _feature_changes(state, fids):
        if pid not in state.parts:            # the feature made a part that has since gone: new parts
            if add is not None:
                for T in transforms:
                    for sol in K.solids(T(add)):
                        state.new_part(sol, f["id"])
            continue
        shape = shapes.get(pid, state.parts[pid].shape)
        if add is not None:
            shape = K.fuse(shape, K.fuse_all([T(add) for T in transforms]))
        if rem is not None:
            shape = K.cut(shape, K.fuse_all([T(rem) for T in transforms]))
        shapes[pid] = shape
    for pid, shape in shapes.items():
        set_part_shape(state, state.parts[pid], shape)


def _features_mode(p):
    return p.get("type") == "features"


def face_feature_bodies(state, refs):
    """For 'pattern / mirror faces': the material the picked faces make — a boss, rib or pocket — found by healing
    those faces away (as Delete face does) and comparing. {part id: (added material, removed material)}."""
    out = {}
    for pid, fs in _group_by_part(state, refs, "face").items():
        part = state.parts[pid]
        healed = K.delete_faces(part.shape, fs, "heal")
        added = K.cut(part.shape, healed)
        removed = K.cut(healed, part.shape)
        add_s, rem_s = K.solids(added), K.solids(removed)
        if not add_s and not rem_s:
            raise K.KernelError("Those faces don't make a boss or pocket that can be repeated — pick all the "
                                "faces of one (e.g. a boss's side and top)")
        out[pid] = (K.compound(add_s) if add_s else None, K.compound(rem_s) if rem_s else None)
    if not out:
        raise K.KernelError("Select the faces to repeat")
    return out


def repeat_faces(state, p, moves):
    """Copy the material made by the picked faces with each of `moves` (shape -> moved shape), into its part."""
    for pid, (added, removed) in face_feature_bodies(state, p.get("faces", [])).items():
        part = state.parts[pid]
        shape = part.shape
        for mv in moves:
            if added is not None:
                shape = K.fuse(shape, mv(added))
        for mv in moves:
            if removed is not None:
                shape = K.cut(shape, mv(removed))
        set_part_shape(state, part, shape)


def _faces_mode(p):
    return p.get("type") == "faces"


def _carry_frames(state, made):
    """Copies of frame segments (a mirror, a pattern) are frame segments too, so the cut list counts them.
    made: [(the part copied, its copy's shape, the move that made it)]."""
    if state.frames:
        from . import frames as FR
        FR.carry_copies(state, made)


def run_mirror(state, f):
    p = f["params"]
    if _features_mode(p):
        plane = resolve_plane(state, p["plane"])
        _repeat_features(state, f, [lambda s_: K.mirror(s_, plane)])
        return
    if _faces_mode(p):
        plane = resolve_plane(state, p["plane"])
        repeat_faces(state, p, [lambda s_: K.mirror(s_, plane)])
        return
    ids = _selected_parts(state, p)
    plane = resolve_plane(state, p["plane"])
    bodies = [K.mirror(state.parts[i].shape, plane) for i in ids]
    body = K.compound(bodies)
    op = p.get("op", "add")
    apply_body(state, body, op, f["id"], p.get("scope") or (ids if op == "add" else None))
    _carry_frames(state, [(i, b, lambda s_: K.mirror(s_, plane)) for i, b in zip(ids, bodies)])


def run_linear_pattern(state, f):
    p = f["params"]
    ids = [] if _features_mode(p) or _faces_mode(p) else _selected_parts(state, p)
    dref = p.get("direction", {"kind": "std", "name": "X"})
    _, d = resolve_axis(state, dref)
    if p.get("flip"):
        d = -d
    n = int(p.get("count", 3))
    sp = float(p.get("spacing", 20))
    # a second direction makes a grid: every step one way combined with every step the other way
    n2, d2, sp2 = 1, np.zeros(3), 0.0
    if p.get("second"):
        _, d2 = resolve_axis(state, p.get("direction2") or {"kind": "std", "name": "Y"})
        if p.get("flip2"):
            d2 = -d2
        n2, sp2 = int(p.get("count2", 2)), float(p.get("spacing2", 20))
        if n2 < 1:
            raise K.KernelError("Second count must be at least 1")
    offsets = [d * sp * i + d2 * sp2 * j for j in range(n2) for i in range(n) if (i, j) != (0, 0)]
    if _features_mode(p) or _faces_mode(p):
        if not offsets:
            raise K.KernelError("Count must be at least 2")
        moves = [lambda s_, v=v: K.translate(s_, v) for v in offsets]
        if _faces_mode(p):
            repeat_faces(state, p, moves)
        else:
            _repeat_features(state, f, moves)
        return
    made = [(i, K.translate(state.parts[i].shape, v), lambda s_, v=v: K.translate(s_, v))
            for i in ids for v in offsets]
    copies = [shape for _i, shape, _mv in made]
    if not copies:
        raise K.KernelError("Count must be at least 2")
    apply_body(state, K.compound(copies), p.get("op", "add"), f["id"], p.get("scope"))
    _carry_frames(state, made)


def run_circular_pattern(state, f):
    p = f["params"]
    ids = [] if _features_mode(p) or _faces_mode(p) else _selected_parts(state, p)
    a, d = resolve_axis(state, p.get("axis", {"kind": "std", "name": "Z"}))
    n = int(p.get("count", 4))
    if n < 2:                                  # (before the step: a count of 0 would divide by zero)
        raise K.KernelError("Count must be at least 2")
    total = float(p.get("angle", 360))
    step = total / n if abs(total - 360) < 1e-9 else total / max(n - 1, 1)
    if _features_mode(p):
        if n < 2:
            raise K.KernelError("Count must be at least 2")
        _repeat_features(state, f, [lambda s_, k=k: K.rotate(s_, a, d, step * k) for k in range(1, n)])
        return
    if _faces_mode(p):
        if n < 2:
            raise K.KernelError("Count must be at least 2")
        repeat_faces(state, p, [lambda s_, k=k: K.rotate(s_, a, d, step * k) for k in range(1, n)])
        return
    made = [(i, K.rotate(state.parts[i].shape, a, d, step * k), lambda s_, k=k: K.rotate(s_, a, d, step * k))
            for i in ids for k in range(1, n)]
    copies = [shape for _i, shape, _mv in made]
    if not copies:
        raise K.KernelError("Count must be at least 2")
    apply_body(state, K.compound(copies), p.get("op", "add"), f["id"], p.get("scope"))
    _carry_frames(state, made)


def _pattern_moves(state, f, ids, moves, empty_msg="Count must be at least 2"):
    """Copy the parts / features / faces of a pattern with each of `moves` (shape -> moved shape)."""
    p = f["params"]
    if not moves:
        raise K.KernelError(empty_msg)
    if _faces_mode(p):
        repeat_faces(state, p, moves)
        return
    if _features_mode(p):
        _repeat_features(state, f, moves)
        return
    made = [(i, mv(state.parts[i].shape), mv) for i in ids for mv in moves]
    copies = [shape for _i, shape, _mv in made]
    if not copies:
        raise K.KernelError("Select the parts to pattern")
    apply_body(state, K.compound(copies), p.get("op", "add"), f["id"], p.get("scope"))
    _carry_frames(state, made)


def _pattern_seed_box(state, f, ids):
    """The middle of what a pattern copies (its parts, the material its features or faces make)."""
    p = f["params"]
    if _faces_mode(p):
        shapes = [s_ for a, r in face_feature_bodies(state, p.get("faces", [])).values() for s_ in (a, r) if s_]
    elif _features_mode(p):
        shapes = [s_ for _pid, a, r in _feature_changes(state, p.get("features", [])) for s_ in (a, r) if s_]
    else:
        shapes = [state.parts[i].shape for i in ids]
    if not shapes:
        raise K.KernelError("Select what to pattern")
    lo, hi = K.bbox(K.compound(shapes))
    return (np.asarray(lo, float) + np.asarray(hi, float)) / 2


def run_curve_pattern(state, f):
    """Copies spaced along a path (sketch curves or edges), turning with it as Onshape's Curve pattern does (or
    keeping their orientation). The first copy is the seed where it is; the others move as the path's start
    would move to each place along it."""
    p = f["params"]
    ids = [] if _features_mode(p) or _faces_mode(p) else _selected_parts(state, p)
    if not p.get("path"):
        raise K.KernelError("Pick the path to pattern along")
    wire = _path_wire(state, p["path"])
    n = int(p.get("count", 4))
    if n < 2:
        raise K.KernelError("Count must be at least 2")
    _f, length, closed = K.wire_frames(wire, [0.0])
    if p.get("spacing_mode", "fit") == "distance":
        step = float(p.get("spacing", 20))
        if step <= 0:
            raise K.KernelError("Spacing must be more than 0")
        if step * (n - 1) > length + 1e-6:
            raise K.KernelError(f"{n} copies {step:g} mm apart need a path {step * (n - 1):g} mm long; "
                                f"this one is {length:.4g} mm")
    else:
        step = length / n if closed else length / (n - 1)       # spread along it all (round a closed one)
    frames, _l, _c = K.wire_frames(wire, [step * k for k in range(n)], bool(p.get("flip")))
    (p0, t0), rest = frames[0], frames[1:]
    normal = None                                       # a flat path turns everything about its plane's normal
    samples, _l, _c = K.wire_frames(wire, np.linspace(0, length, 24))
    sp = np.array([q for q, _t in samples])
    sp = sp - sp.mean(axis=0)
    _u, sv, vt = np.linalg.svd(sp)
    if sv[0] > 1e-9 and sv[-1] < 1e-6 * sv[0]:
        normal = vt[-1]
    moves = []
    for q, t in rest:
        ang, axis = 0.0, None
        if not p.get("keep_orientation"):
            if normal is not None:
                ang = math.degrees(math.atan2(float(np.cross(t0, t) @ normal), float(t0 @ t)))
                axis = normal
            else:
                cr = np.cross(t0, t)
                if np.linalg.norm(cr) > 1e-9:
                    axis = cr / np.linalg.norm(cr)
                    ang = math.degrees(math.atan2(np.linalg.norm(cr), float(t0 @ t)))
        if axis is None or abs(ang) < 1e-9:
            moves.append(lambda s_, v=q - p0: K.translate(s_, v))
        else:
            moves.append(lambda s_, v=q - p0, a=ang, ax=axis: K.transform(s_, v, p0, ax, a))
    _pattern_moves(state, f, ids, moves)


def run_point_pattern(state, f):
    """A copy at each picked point (vertices or sketch points): moved by how far each point is from the reference
    point — or, with none picked, from the middle of what's copied."""
    p = f["params"]
    ids = [] if _features_mode(p) or _faces_mode(p) else _selected_parts(state, p)
    locs = p.get("locations") or []
    if not locs:
        raise K.KernelError("Pick the points to copy to")
    ref = p.get("reference")
    origin = resolve_point(state, ref) if ref else _pattern_seed_box(state, f, ids)
    moves = []
    for r in locs:
        v = resolve_point(state, r) - origin
        if np.linalg.norm(v) > 1e-9:                    # the seed's own place: it's already there
            moves.append(lambda s_, v=v: K.translate(s_, v))
    _pattern_moves(state, f, ids, moves, "Pick points away from the reference point")


def run_boolean(state, f):
    p = f["params"]
    op = p.get("op", "union")
    tools = [i for i in p.get("tools", []) if i in state.parts]
    targets = [i for i in p.get("targets", []) if i in state.parts]
    if op == "union":
        allp = tools + targets
        if len(allp) < 2:
            raise K.KernelError("Select at least two parts")
        keep = state.parts[allp[0]]
        shape = keep.shape
        for i in allp[1:]:
            other = state.parts[i] if p.get("keep_tools") else state.parts.pop(i)
            shape = K.fuse(shape, other.shape)
        if p.get("keep_tools"):
            # Keep tools (#84): the parts stay as they were, and the union is a new part
            state.new_part(shape, f["id"])
            return
        set_part_shape(state, keep, shape)
        return
    if not tools or not targets:
        raise K.KernelError("Select tool and target parts")
    shapes = [state.parts[i].shape for i in tools]
    if p.get("offset"):
        # Onshape's Offset (#84): the tools grow (Opposite direction: shrink) before they cut — all their faces, or
        # the faces picked — e.g. a clearance round a part subtracted from another
        dist = float(p.get("offset_dist", 0.0) or 0.0) * (-1 if p.get("offset_flip") else 1)
        if abs(dist) > 1e-12:
            if p.get("offset_all", True):
                shapes = [K.offset_solid(sh, dist) for sh in shapes]
            else:
                picked = {}
                for r in p.get("offset_faces") or []:
                    pid, face = resolve(state, r, "face")
                    if pid not in tools:
                        raise K.KernelError("Pick faces of the tool parts to offset")
                    picked.setdefault(pid, []).append(face)
                if not picked:
                    raise K.KernelError("Pick the tool faces to offset (or tick Offset all)")
                shapes = [K.offset_solid(state.parts[i].shape, dist, picked[i]) if i in picked
                          else state.parts[i].shape for i in tools]
    body = K.compound(shapes)
    if not p.get("keep_tools"):
        for i in tools:
            state.parts.pop(i)
    apply_body(state, body, "remove" if op == "subtract" else "intersect", f["id"], targets)


# Auto colour: distinct colours that read well under the 3D view's lighting, on light and dark backgrounds.
# Oranges and yellows are left out: those are the selection and hover highlight colours.
AUTO_COLORS = ["#4e79a7", "#59a14f", "#e15759", "#76b7b2", "#b07aa1", "#6b5b95", "#2a9d8f", "#ff9da7",
               "#c06c84", "#86bcb6", "#d37295", "#8cd17d", "#a0cbe8", "#5c7cfa", "#bab0ac", "#499894"]


def auto_colors(n, shift=0):
    """n clearly different colours as (r, g, b) in 0..1. Up to 16 come from the palette above (starting `shift`
    places along it, so asking again gives a fresh set); beyond that, evenly spread extra hues are added."""
    import colorsys
    k = len(AUTO_COLORS)
    out = []
    for i in range(n):
        if i < k:
            h = AUTO_COLORS[(i + shift) % k].lstrip("#")
            out.append(tuple(int(h[j:j + 2], 16) / 255 for j in (0, 2, 4)))
        else:
            hue = ((i - k) * 0.618033988749895 + 0.11) % 1.0      # golden-ratio steps
            if 0.04 < hue < 0.18:                                  # skip the highlight oranges / yellows
                hue += 0.16
            out.append(colorsys.hsv_to_rgb(hue, 0.55, 0.82))
    return out


# --------------------------------------------------------------------------- derived parts
# Set by the main window: callable(params) -> [(name, shape, colour, face colours)] — the parts of another Part
# Studio (in a configuration). Raises KernelError if it can't be reached.
LINKER = None
# Also set by the main window: callable(params, for_save=False) -> a string that identifies the saved source file
# as it is now (for_save: as the parts in this document came from it), or None when that can't be trusted (the
# source is open in a tab, missing, ...). Lets a document use the copy of the parts saved in it, instead of
# loading and rebuilding the whole source file, when the source hasn't changed since.
LINK_SOURCE_STAMP = None


def saved_copy_is_current(f) -> bool:
    fb = f.get("_fallback")
    if not fb or LINK_SOURCE_STAMP is None:
        return False
    try:
        now = LINK_SOURCE_STAMP(f["params"])
    except Exception:
        return False
    return now is not None and all(it.get("src") == now for it in fb)


def link_stamp(f):
    """Something that changes whenever a derived feature's source parts change (part of the rebuild cache key)."""
    if saved_copy_is_current(f):
        return ["saved", f["_fallback"][0]["src"]]
    if LINKER is None:
        return "nolink"
    try:
        return [id(sh) for _n, sh, _c, _fc in LINKER(f["params"])]
    except Exception as e:
        return f"missing:{e}"


def run_derived(state, f):
    """Parts from another Part Studio, kept linked: edit them there and they update here. If the source can't be
    found, the copy saved with this document is used."""
    p = f["params"]
    items = None
    err = None
    if saved_copy_is_current(f):
        pass                      # source unchanged since this file was saved: use the saved copy (below)
    elif LINKER is not None:
        try:
            items = LINKER(p)
        except K.KernelError as e:
            err = str(e)
    if items is None:
        fb = f.get("_fallback")
        if not fb:
            raise K.KernelError(err or "The Part Studio to derive from isn't open")
        items = [(it["name"], K.shape_from_brep(base64.b64decode(it["brep"])), tuple(it["color"]), None)
                 for it in fb]
    if not items:
        raise K.KernelError("There are no parts to derive (pick parts from the other Part Studio)")
    for name, shape, color, fcols in items:
        part = state.new_part(shape, f["id"], tuple(color) if color else DEFAULT_COLOR)
        state.parts[part.id] = Part(part.id, name or part.name, shape, part.color, fcols or None)


def is_brep_name(name) -> bool:
    return str(name).lower().endswith((".brep", ".brp"))


def run_import(state, f):
    p = f["params"]
    if p.get("brep"):              # saved as exact geometry: no STEP to translate
        for shape, name, color, fcols in K.unpack_import(p["brep"], p.get("meta") or []):
            part = state.new_part(shape, f["id"], tuple(color) if color else DEFAULT_COLOR)
            state.parts[part.id] = Part(part.id, name or part.name, part.shape, part.color, fcols or None)
        return
    data = base64.b64decode(p["data"])
    brep = is_brep_name(p.get("filename", ""))
    with tempfile.NamedTemporaryFile(suffix=".brep" if brep else ".step", delete=False) as tmp:
        tmp.write(data)
        path = tmp.name
    try:
        if brep:
            items = [(s, None, None, {}) for s in K.import_brep(path)]     # BREP holds no names or colours
        else:
            try:
                items = K.import_step_with_colors(path)
            except Exception:
                items = [(s, None, None, {}) for s in K.import_step(path)]   # plain geometry as a fallback
        for shape, name, color, fcols in items:
            part = state.new_part(shape, f["id"], tuple(color) if color else DEFAULT_COLOR)
            state.parts[part.id] = Part(part.id, name or part.name, part.shape, part.color, fcols or None)
    finally:
        os.unlink(path)


def hole_places(state, p):
    """Where the holes go: [(world centre, sketch plane normal, circle diameter or None, flipped?)] — every point
    and circle centre of the chosen sketch, then the sketch points picked one by one (from any sketches)."""
    out = []
    flips = [np.asarray(resolve_point(state, r), float) for r in p.get("flip_points") or [] if _ok_point(state, r)]

    def flipped(c):
        return any(float(np.linalg.norm(c - q)) < 1e-6 for q in flips)

    def add(c, n, size):
        c = np.asarray(c, float)
        if any(float(np.linalg.norm(c - q[0])) < 1e-6 for q in out):
            return                                  # the same place twice (a point picked from the chosen sketch)
        out.append((c, np.asarray(n, float), size, flipped(c)))
    sk = state.sketches.get(p.get("sketch")) if p.get("sketch") else None
    if p.get("sketch") and sk is None:
        raise K.KernelError("The sketch with the hole centres is gone — pick another, or pick points")
    if sk is not None:
        centres, sizes = hole_centres(sk.sketch)
        for (u, v), size in zip(centres, sizes):
            add(sk.plane.to_world(u, v), sk.plane.normal, size)
    for ref in p.get("points") or []:
        if ref.get("kind") != "sketch_point":
            raise K.KernelError("Holes go at sketch points — pick points or circle centres in a sketch")
        sr = state.sketches.get(ref.get("sketch"))
        if sr is None or ref.get("point") not in sr.sketch.points:
            raise K.KernelError("A picked hole point is gone (its sketch changed) — pick it again")
        size = next((2 * float(e["r"]) for e in sr.sketch.entities.values()
                     if e["type"] == "circle" and e.get("c") == ref["point"] and not e.get("construction")), None)
        add(sr.plane.to_world(*sr.sketch.points[ref["point"]]), sr.plane.normal, size)
    return out


def _ok_point(state, ref):
    try:
        resolve_point(state, ref)
        return True
    except K.KernelError:
        return False


def nut_dims(p):
    """(nut kind, width across flats, thickness), with the print clearance added; None for no nut pocket."""
    kind = p.get("nut", "none")
    if kind not in ("hex", "square"):
        return None
    table = HEX_NUT if kind == "hex" else SQUARE_NUT
    size = p.get("size", "M4")
    if p.get("standard") in ("clearance", "tapped") and size in table and not p.get("nut_own"):
        w, t = table[size]
    else:
        w, t = float(p.get("nut_width", 7.0)), float(p.get("nut_thickness", 3.2))
    c = float(p.get("nut_clearance", 0.0) or 0.0)
    if w <= 0 or t <= 0:
        raise K.KernelError("The nut's width and thickness must be positive")
    return kind, w + 2 * c, t + c


def run_hole(state, f):
    """Holes at sketch points: simple, counterbored or countersunk; custom size or ISO metric; a hex or square nut
    pocket along each one if asked for."""
    p = f["params"]
    places = hole_places(state, p)
    if not p.get("sketch") and not p.get("points"):
        raise K.KernelError("Pick sketch points (or circle centres) for the holes — or a whole sketch above")
    if not places:
        raise K.KernelError("Add sketch points or circles to place holes")
    if not state.parts:
        raise K.KernelError("There's no part to put holes in")
    # the parts to drill (none picked: all) — and only they decide where a head or nut pocket goes (#80)
    scope = [i for i in (p.get("scope") or []) if i in state.parts] or None
    if p.get("scope") and not scope:
        raise K.KernelError("The parts picked to drill are gone — pick them again")
    dia, cb, cs, _label = hole_dims(p)
    if dia <= 0:
        raise K.KernelError("Hole diameter must be positive")
    end = p.get("end", "through")
    through = end == "through"
    depth0 = float(p.get("depth", 10))
    lo, hi = np.full(3, 1e18), np.full(3, -1e18)
    for part in state.parts.values():
        a_, b_ = K.bbox(part.shape)
        lo, hi = np.minimum(lo, a_), np.maximum(hi, b_)
    big = float(np.linalg.norm(hi - lo)) * 2 + 10
    shapes = [state.parts[i].shape for i in scope] if scope else [pt.shape for pt in state.parts.values()]
    back = max(dia * 0.02, 1e-3)      # start a hair above the surface for clean cuts

    def material_on(c, direction):
        probe = K.cylinder(c, direction, dia / 2, min(big, max(depth0, 1.0)))
        return sum(K.volume(K.common(sh, probe)) for sh in shapes if K.intersects(sh, probe))

    holes = []                       # (start, direction, circle diameter or None, depth, sketch point)
    head_r = max([dia] + ([cb[0]] if cb else []) + ([cs] if cs else [])) / 2
    for c, n, size, flip in places:
        # each hole goes into the material (as Onshape: away from the side it's open to); a flipped one the other way
        d = -n if material_on(c, -n) >= material_on(c, n) else n
        d = -d if flip else d
        # as Onshape, a hole starts where it goes into the part, not at a sketch point off in the air (#80) — and on
        # a curved face, deep enough that the whole head (counterbore / countersink) is in the material
        z0 = 0.0
        if not p.get("start_from_sketch"):
            r = size / 2 if p.get("standard") == "sketch" and size else head_r
            z0 = _hole_entry(shapes, c, d, r) or 0.0
        holes.append([c + d * z0, d, size, depth0, c])
    if end in ("up_to_next", "up_to_face", "up_to_vertex"):
        # the shared up-to ends: each hole goes as deep as its own centre needs
        for h in holes:
            h[3] = _hole_depth_up_to(state, p, h[0], h[1], shapes)
    modelled = p.get("standard") == "tapped" and p.get("model_thread") and p.get("size") in K.ISO_PITCH
    if modelled:
        _model_hole_threads(state, f, p, holes, through, back, big)
    tools = []
    from_circles = p.get("standard") == "sketch"
    if from_circles and not any(h[2] for h in holes):
        raise K.KernelError("“Size of the sketch circles” needs circles in the sketch")
    cs_angle = float(p.get("countersink_angle", 90.0) or 90.0)
    if cs and not (1.0 < cs_angle < 179.0):
        raise K.KernelError("The countersink angle must be between 1° and 179°")
    nut = nut_dims(p)
    for c, d, circle_d, depth, at in holes:
        hd = dia
        clear = float((c - at) @ d) + back         # from the sketch point (off the part) down to where it starts
        if from_circles:
            if not circle_d:
                continue                              # a plain point: no size to take
            hd = circle_d
        start = c - d * back
        if clear > back + 1e-9 and (cb or cs):
            # the head's start is below the part's (curved) face: clear the way down to it
            tools.append(K.cylinder(at - d * back, d, (cb[0] if cb else cs) / 2, clear))
        if modelled:
            pass                                  # the threaded bore itself was cut above
        elif through:
            tools.append(K.cylinder(c - d * big, d, hd / 2, big * 2))
        else:
            tools.append(K.cylinder(start, d, hd / 2, depth + back))
        if not through and p.get("tip", True):
            # 118° drill point at the bottom of a blind hole
            tip_h = (hd / 2) / math.tan(math.radians(59))
            tools.append(K.cone(c + d * depth, d, hd / 2, 0.0, tip_h))
        if cb:
            cdia, cdep = cb
            if cdia <= hd:
                raise K.KernelError("Counterbore must be wider than the hole")
            tools.append(K.cylinder(start, d, cdia / 2, cdep + back))
        if cs:
            if cs <= hd:
                raise K.KernelError("Countersink must be wider than the hole")
            half = math.radians(cs_angle) / 2               # (90° — the usual flat head — unless set)
            h = (cs - hd) / 2 / math.tan(half)
            tools.append(K.cone(c - d * back, d, cs / 2 + back * math.tan(half), hd / 2, h + back))
        if nut is not None:
            tools.append(_nut_pocket(p, nut, c, d, hd, depth, through, shapes, big))
    tools = [t for t in tools if t is not None]
    if tools:
        apply_body(state, K.fuse_all(tools), "remove", f["id"], scope)


def _nut_pocket(p, nut, c, d, hd, depth, through, shapes, big):
    """A hex or square pocket for a nut around the hole at c (going along d): measured from where the hole goes
    into the material or from where it comes out (through several parts: the last one), at an offset; as thick as
    the nut, a set depth, or right out to that face (to slide the nut in)."""
    kind, w, t = nut
    rn = w / math.sqrt(3.0) if kind == "hex" else w / math.sqrt(2.0)      # the nut's corner radius
    # where the whole nut is in the material (#80): on a curved face the pocket goes deep enough that every part
    # of the nut is at least its thickness in — measured from the innermost point of the face under it
    reach = _footprint_reach(shapes, c, d, rn)
    if reach is None:
        raise K.KernelError("The hole doesn't go into any part, so there's nowhere for the nut")
    (z_in, z_in_outer), (z_out, z_out_outer) = reach
    open_out = through or z_out <= depth + 1e-9     # (a blind hole's far end is in the material: nothing to open)
    if not open_out:
        z_out = z_out_outer = min(z_out, depth)
    open_in = z_in_outer > 1e-9 or not any(K.material_at(sh, c - d * 1e-3) for sh in shapes)
    off = float(p.get("nut_offset", 0.0) or 0.0)
    mode = p.get("nut_depth_mode", "nut")
    thick = float(p.get("nut_depth", t) or t) if mode == "blind" else t
    if thick <= 0:
        raise K.KernelError("The nut pocket's depth must be positive")
    clear = max(rn, 1.0)
    if p.get("nut_from", "start") == "end":
        z1 = z_out - off
        z0 = z1 - thick
        if mode == "through":
            z0, z1 = z1 - thick, z_out + big * 0.01 + 1.0
        elif off <= 1e-9 and open_out:
            z1 = max(z1, z_out_outer + clear)        # open right out of a curved face (the nut goes in there)
    else:
        z0 = z_in + off
        z1 = z0 + thick
        if mode == "through":
            z0 = z_in - big * 0.01 - 1.0
        elif off <= 1e-9 and open_in:
            z0 = min(z0, z_in_outer - clear)
    if z1 - z0 <= 1e-9:
        raise K.KernelError("The nut pocket has no depth")
    # the nut's flats line up with the sketch's x direction, turned by the angle asked for
    x = np.cross(d, [0, 0, 1.0]) if abs(d[2]) < 0.9 else np.cross(d, [1.0, 0, 0])
    x = x / np.linalg.norm(x)
    y = np.cross(d, x)
    a = math.radians(float(p.get("nut_angle", 0.0) or 0.0))
    x, y = x * math.cos(a) + y * math.sin(a), y * math.cos(a) - x * math.sin(a)
    if kind == "hex":
        r = w / math.sqrt(3.0)                         # corner radius of a hexagon w across the flats
        pts = [x * r * math.cos(math.radians(30 + 60 * i)) + y * r * math.sin(math.radians(30 + 60 * i))
               for i in range(6)]
    else:
        pts = [(x * sx + y * sy) * (w / 2) for sx, sy in ((1, 1), (-1, 1), (-1, -1), (1, -1))]
    base = c + d * z0
    return K.prism_from_points([base + q for q in pts], d * (z1 - z0))


def _hole_depth_up_to(state, p, c, d, shapes):
    """How deep a hole at c (going along d) goes for an up-to end: to where it next comes out of the material,
    or to a face / plane / vertex — less any 'stop short by' offset."""
    end = p.get("end")
    target = p.get("up_to") or {}
    offset = float(p.get("offset", 0.0) or 0.0)
    if end == "up_to_next":
        hits = sorted({round(t, 9) for sh in shapes for t in K.ray_hits(sh, c, d) if t > 1e-6})
        for t in hits:
            if not any(K.material_at(sh, c + d * (t + 1e-4)) for sh in shapes):
                return t - offset
        raise K.KernelError("The hole doesn't come out of the part — use Through all or Blind")
    if end == "up_to_vertex":
        if target.get("kind") != "vertex":
            raise K.KernelError("Pick the vertex the hole goes up to")
        t = float((resolve_point(state, target["ref"]) - c) @ d)
    else:
        if target.get("kind") == "face":
            _pid, face = resolve(state, target["ref"], "face")
            surf = K.termination_face(face, 0.0, c)
        elif target.get("kind") == "plane":
            surf = K.termination_plane(resolve_plane(state, target["ref"]), 0.0, c)
        else:
            raise K.KernelError("Pick the face or plane the hole goes up to")
        hits = [t for t in K.ray_hits(surf, c, d) if t > 1e-6]
        if not hits:
            raise K.KernelError("The hole never reaches that face — pick another")
        t = hits[0]
    t -= offset
    if t <= 1e-6:
        raise K.KernelError("That is behind the start of the hole")
    return t


def _material_spans(shapes, o, d):
    """Where a line (o, d) runs through material: [(from, to)] distances along it, in order."""
    spans = []
    for sh in shapes:
        hits = K.ray_hits(sh, o, d)
        for a, b in zip(hits, hits[1:]):
            if b - a > 1e-9 and K.material_at(sh, o + d * ((a + b) / 2)):
                spans.append((a, b))
    spans.sort()
    out = []
    for a, b in spans:                       # (touching parts: one run)
        if out and a <= out[-1][1] + 1e-7:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def _footprint_lines(c, d, radius, rings=(0.5, 0.999), count=12):
    """The hole's centre line and lines around it, out to `radius` (a head's or nut's footprint)."""
    x = np.cross(d, [0, 0, 1.0]) if abs(d[2]) < 0.9 else np.cross(d, [1.0, 0, 0])
    x = x / np.linalg.norm(x)
    y = np.cross(d, x)
    out = [np.asarray(c, float)]
    for k in rings:
        for i in range(count):
            a = 2 * math.pi * (i + 0.5 * (k < 0.9)) / count
            out.append(c + (x * math.cos(a) + y * math.sin(a)) * radius * k)
    return out


def _footprint_reach(shapes, c, d, radius):
    """Along d from c, over a hole's footprint (radius): ((innermost, outermost) place it goes into the material,
    (innermost, outermost) place it comes out of the last part) — innermost: where all of the footprint is in;
    entering is never before c (0 if c is in the material already). None if it misses the parts."""
    d = np.asarray(d, float) / np.linalg.norm(d)
    ins, outs = [], []
    for o in _footprint_lines(c, d, radius):
        spans = [(a, b) for a, b in _material_spans(shapes, o, d) if b > 1e-9]
        if not spans:
            continue                         # (that side of it is off the edge of the part)
        ins.append(max(spans[0][0], 0.0))
        outs.append(spans[-1][1])
    if not ins:
        return None
    return (max(ins), min(ins)), (min(outs), max(outs))


def _hole_entry(shapes, c, d, radius):
    """How far along d from c the hole has to start for its whole footprint (radius) to be in the material: 0 if c
    is in the material already; None if it misses the parts."""
    got = _footprint_reach(shapes, c, d, radius)
    return None if got is None else got[0][0]


def _material_range(shapes, origin, axis, radius, big):
    """Where along `axis` (distances from `origin`) the parts have material within `radius`."""
    probe = K.cylinder(np.asarray(origin) - np.asarray(axis) * big, axis, radius, big * 2)
    zs = []
    for sh in shapes:
        if not K.intersects(sh, probe):
            continue
        com = K.common(sh, probe)
        pts = [np.asarray(q, float) for e in K.edges(com) for q in K.discretize_edge(e, radius * 0.05)]
        zs += [float((q - origin) @ axis) for q in pts]
    return (min(zs), max(zs)) if zs else None


def _model_hole_threads(state, f, p, holes, through, back, big):
    """Tapped holes with real ISO thread geometry, cut straight into the parts."""
    size = p.get("size")
    major, pitch = float(size[1:]), K.ISO_PITCH[size]
    clearance = float(p.get("thread_clearance", 0) or 0)
    scope = [i for i in (p.get("scope") or []) if i in state.parts]
    parts = [state.parts[i] for i in scope] if scope else list(state.parts.values())
    for c, d, _size, depth, *_at in holes:
        rng = _material_range([pt.shape for pt in parts], c, d, major / 2 + pitch, big)
        if rng is None:
            continue
        z0, z1 = (rng[0], rng[1]) if through else (max(rng[0], -back), min(rng[1], depth))
        if z1 - z0 < 1e-6:
            continue
        for part in [state.parts[pt.id] for pt in parts if pt.id in state.parts]:
            probe = K.cylinder(c + d * z0, d, major / 2 + pitch, z1 - z0)
            if not K.intersects(part.shape, probe):
                continue
            new = K.cut_internal_thread(part.shape, c, d, major, pitch, z0, z1,
                                        extend=(True, through), clearance=clearance, left=bool(p.get("left_hand")))
            set_part_shape(state, part, new)


def _nearest_size(diameter, internal):
    """ISO size for a round face: holes match the tap drill, shafts match the major diameter."""
    if internal:
        return min(TAP_DRILL, key=lambda k: abs(TAP_DRILL[k] - diameter))
    return min((k for k in K.ISO_PITCH if k in TAP_DRILL or k in ("M14", "M16", "M20", "M24")),
               key=lambda k: abs(float(k[1:]) - diameter))


def thread_spec(state, p, face):
    """What a Thread feature will do to one round face: dict with kind, size, major, pitch, z0, z1 …"""
    p0, ax, r, zmin, zmax, is_hole = K.cylinder_face_frame(face)
    size = p.get("size", "auto")
    if size == "custom":
        major, pitch, label = float(p.get("major", 2 * r)), float(p.get("pitch", 1.0)), "custom"
    else:
        if size == "auto" or size not in K.ISO_PITCH:
            size = _nearest_size(2 * r, is_hole)
        major, pitch, label = float(size[1:]), K.ISO_PITCH[size], size
    if pitch <= 0:
        raise K.KernelError("Pitch must be positive")
    return {"p0": p0, "axis": ax, "r": r, "zmin": zmin, "zmax": zmax, "internal": is_hole,
            "major": major, "pitch": pitch, "size": label}


def run_thread(state, f):
    """Real (modelled) threads on round faces: tap a hole, or thread a shaft."""
    p = f["params"]
    groups = _group_by_part(state, p.get("faces", []), "face")
    if not groups:
        raise K.KernelError("Select round faces (holes or shafts) to thread")
    left = bool(p.get("left_hand"))
    clearance = thread_clearance(p)
    angle = thread_angle(p)
    starts = int(round(float(p.get("starts", 1) or 1)))
    if not 1 <= starts <= 8:
        raise K.KernelError("Number of starts must be 1 to 8")
    lead_in = bool(p.get("lead_in", False))      # threads from before the option have none
    for pid, fs in groups.items():
        specs = [thread_spec(state, p, face) for face in fs]
        part = state.parts[pid]
        shape = part.shape
        taps = []                  # internal threads, cut together at the end
        chamfers = []              # lead-in rings for the open ends, cut once every thread is made
        for sp in specs:
            P, ax, p0 = sp["pitch"], sp["axis"], sp["p0"]
            z0, z1 = sp["zmin"], sp["zmax"]
            # which ends open into air? (probe just past each end, inside the thread's depth)
            radial = np.cross(ax, [1.0, 0, 0] if abs(ax[0]) < 0.9 else [0, 1.0, 0])
            radial /= np.linalg.norm(radial)
            rp = sp["r"] + (0.3 * P if sp["internal"] else -0.3 * P)
            open_lo = not K.material_at(shape, p0 + ax * (z0 - 0.3 * P) + radial * rp)
            open_hi = not K.material_at(shape, p0 + ax * (z1 + 0.3 * P) + radial * rp)
            if p.get("length_mode") == "length":
                L = float(p.get("length", z1 - z0))
                if L <= 0:
                    raise K.KernelError("Thread length must be positive")
                if open_lo or not open_hi:
                    z1 = min(z1, z0 + L)          # measured from the open (lower) end
                    open_hi = False
                else:
                    z0 = max(z0, z1 - L)
                    open_lo = False
            depth = K.thread_depth(P, angle)
            if sp["internal"]:
                core = sp["r"] + 0.002 if abs(sp["r"] - (sp["major"] / 2 - depth)) < 0.01 * P else sp["r"]
                taps.append((p0, ax, sp["major"], P, z0, z1,
                             dict(core_r=core, extend=(open_lo, open_hi), left=left, clearance=clearance,
                                  angle=angle, starts=starts)))
                rmaj = sp["major"] / 2 + clearance
                rmin = max(rmaj - depth, core)
            else:
                if abs(sp["major"] / 2 - sp["r"]) > 0.25 * P:
                    raise K.KernelError(f"Shaft Ø{2 * sp['r']:.4g} doesn't suit {sp['size']} — pick the size or use Custom")
                shape = K.external_thread(shape, p0, ax, sp["r"], P, z0, z1, left=left, clearance=clearance,
                                          angle=angle, starts=starts)
                rmaj = sp["r"] - clearance
                rmin = rmaj - depth
            if lead_in:
                for z_end, out, is_open in ((z0, -1, open_lo), (z1, +1, open_hi)):
                    if is_open:
                        chamfers.append(K.lead_in_tool(p0, ax, rmin, rmaj, z_end, out, sp["internal"], P))
        if taps:
            shape = K.cut_internal_threads(shape, taps)
        for tool in chamfers:
            shape = K.cut(shape, tool, check=True)
        # threads can leave a solid OpenCascade flags as invalid (later fillets would then fail at any size):
        # check and repair each solid on its own
        pieces = [K.heal(sol) for sol in K.solids(shape)] or [shape]
        set_part_shape(state, part, pieces[0] if len(pieces) == 1 else K.compound(pieces))


# --------------------------------------------------------------------------- sweep / loft / draft / split / move

def _path_wire(state, refs):
    from . import sketch_ops
    edges = []
    for r in refs:
        if r.get("kind") == "sketch_chain":
            sr = state.sketches.get(r["sketch"])
            if sr is None or r["entity"] not in sr.sketch.entities:
                raise K.KernelError("Missing sweep path")
            sk = sr.sketch
            e0 = sk.entities[r["entity"]]
            if e0["type"] == "circle":
                curves = [{"type": "circle", "c": sk.points[e0["c"]], "r": e0["r"]}]
            else:
                if sketch_ops._ends(e0) is None:          # a closed curve on its own (ellipse, closed spline)
                    ids = {r["entity"]}
                else:
                    chain, _closed = sketch_ops._chain(sk, r["entity"], splines=True)
                    ids = {k for k, _ in chain}
                    if r.get("only"):                     # just these curves of the chain (picked one by one)
                        ids &= set(r["only"])
                tmp = Sketch.from_dict(sk.to_dict())
                tmp.entities = {k: dict(v, construction=False) for k, v in tmp.entities.items() if k in ids}
                curves = tmp.curves()
            edges += K.make_sketch_edges(sr.plane, curves)
        elif r.get("kind") == "edge":
            _, e = resolve(state, r["edge"], "edge")
            edges.append(e)
        elif r.get("kind") == "region_edge":
            edges.append(region_edge(state, r))
        elif r.get("kind") == "outline":
            # the boundary of a region / flat face (its outer loop here; body_options takes the holes too)
            from OCP.BRepTools import BRepTools
            if len(refs) == 1:
                return BRepTools.OuterWire_s(outline_face(state, r))
            edges += K.edges(BRepTools.OuterWire_s(outline_face(state, r)))
    return K.make_wire(edges)


def region_edge(state, ref):
    """One edge of a sketch region's boundary ({"kind": "region_edge", "region": region ref, "c": its middle}):
    the region's edge nearest that middle point."""
    face = resolve_regions(state, [ref["region"]])[0]
    c = np.asarray(ref["c"], float)
    best, best_d = None, 1e18
    for e in K.edges(face):
        d = float(np.linalg.norm(np.asarray(K.edge_info(e)["c"]) - c))
        if d < best_d:
            best, best_d = e, d
    lo, hi = K.bbox(face)
    if best is None or best_d > 0.05 * float(np.linalg.norm(np.asarray(hi) - np.asarray(lo))) + 1e-6:
        raise K.KernelError("An edge of the sketch region is missing")
    return best


def outline_face(state, ref):
    """The region or face an 'outline' curve ref is the boundary of."""
    if ref.get("of") == "region":
        return resolve_regions(state, [ref["ref"]])[0]
    return resolve(state, ref["ref"], "face")[1]


def run_sweep(state, f):
    from . import body_options as BO
    p = f["params"]
    profs = BO.profiles(state, p, _profiles(state, p))
    if not p.get("path"):
        raise K.KernelError("Select the path to sweep along")
    path = _path_wire(state, p["path"])
    control = sweep_control(state, p)
    body = K.sweep_curves(profs, path, control) if BO.creation(p) == "surface" else K.sweep(profs, path, control)
    BO.apply(state, body, p, f["id"])


def sweep_control(state, p):
    """How a swept profile turns along the path (Sweep's 'Profile control')."""
    mode = p.get("control", "none")
    if mode == "lock_direction":
        ref = p.get("lock_dir") or {"kind": "std", "name": p.get("lock_std") or "Z"}
        return {"mode": mode, "dir": resolve_axis(state, ref)[1]}
    if mode == "lock_faces":
        fs = [resolve(state, r, "face")[1] for r in p.get("support", [])]
        if not fs:
            raise K.KernelError("Select the faces the path runs on")
        return {"mode": mode, "support": K.compound(fs)}
    if mode == "guide":
        if not p.get("guide"):
            raise K.KernelError("Select the guide curve")
        return {"mode": mode, "guide": _path_wire(state, p["guide"])}
    return {"mode": mode}


LOFT_CONDITIONS = [("none", "Default"), ("normal", "Normal to profile")]


def _loft_point(state, ref):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    q = resolve_point(state, ref)
    return BRepBuilderAPI_MakeVertex(K._pnt(q)).Vertex()


def _section_centre(sec):
    lo, hi = K.bbox(sec)
    return (np.asarray(lo, float) + np.asarray(hi, float)) / 2


def _with_end_conditions(p, sections, normals):
    """Onshape's start / end conditions, "Normal to profile": an extra copy of the end profile a little way out
    along its normal, so the loft leaves (or arrives at) that profile square to it. Magnitude: how far, as a share
    of the way to the next profile (1 = a tenth of it)."""
    out = list(sections)
    for which, idx, nxt in (("start", 0, 1), ("end", len(sections) - 1, len(sections) - 2)):
        if p.get(which + "_cond", "none") != "normal" or len(sections) < 2:
            continue
        sec, n = sections[idx], normals[idx]
        if sec.ShapeType() == K.TopAbs_VERTEX:
            raise K.KernelError("A point profile has no normal — use Default at that end")
        if n is None:
            pl = K.planar_face_plane(K.BRepBuilderAPI_MakeFace(K._caster("Wire")(sec), True).Face())
            if pl is None:
                raise K.KernelError("“Normal to profile” needs a flat profile at that end")
            n = np.asarray(pl.normal, float)
        n = np.asarray(n, float) / np.linalg.norm(n)
        gap = _section_centre(sections[nxt]) - _section_centre(sec)
        if float(gap @ n) < 0:
            n = -n
        reach = abs(float(gap @ n)) or float(np.linalg.norm(gap))
        m = float(p.get(which + "_mag", 1.0) or 0.0)
        if m <= 0:
            continue
        copy_ = K._caster("Wire")(K.translate(sec, n * reach * 0.1 * min(m, 5.0)))
        if which == "start":
            out.insert(1, copy_)
        else:
            out.insert(len(out) - 1, copy_)
    return out


def run_loft(state, f):
    from . import body_options as BO
    from OCP.BRepTools import BRepTools
    p = f["params"]
    profs, normals = [], []                           # faces (regions / faces), wires (curves) or vertices (points)
    for item in p.get("profiles", []):
        ref = item["ref"]
        if item["kind"] == "region":
            got = resolve_regions(state, [ref])
        elif item["kind"] == "path":
            got = [_path_wire(state, [ref])]
        elif item["kind"] == "vertex":
            got = [_loft_point(state, ref)]
        else:
            got = [resolve(state, ref, "face")[1]]
        sk = state.sketches.get(ref.get("sketch")) if isinstance(ref, dict) and item["kind"] != "vertex" else None
        profs += got
        normals += [np.asarray(sk.plane.normal, float) if sk else None] * len(got)
    c = BO.creation(p)
    path = _path_wire(state, p["path"]) if p.get("path") else None
    ruled = p.get("ruled", False)
    points = any(x.ShapeType() == K.TopAbs_VERTEX for x in profs)
    conds = any(p.get(k, "none") != "none" for k in ("start_cond", "end_cond"))
    if (points or conds) and path is not None:
        raise K.KernelError("Points and start / end conditions don't go with a path — clear the path")
    wires = [BRepTools.OuterWire_s(x) if x.ShapeType() == 4 else x for x in profs]
    for i, x in enumerate(profs):
        if x.ShapeType() == 4 and normals[i] is None:
            pl = K.planar_face_plane(x)
            normals[i] = np.asarray(pl.normal, float) if pl is not None else None
    if conds:
        wires = _with_end_conditions(p, wires, normals)
    if c == "solid" and path is None and not points and not conds and all(x.ShapeType() == 4 for x in profs):
        body = K.loft(profs, ruled)                       # as before
    elif c == "solid":
        body = K.loft_wires(wires, True, ruled, path)
    elif c == "surface":
        body = K.loft_wires(wires, False, ruled, path)
    else:                                             # thin: loft the wall's outer outlines, less the inner ones
        if points:
            raise K.KernelError("A thin loft can't go to a point — use Solid or Surface")
        if conds:
            raise K.KernelError("Start / end conditions work on Solid and Surface lofts")
        rings = [BO.thin_outlines(w, p.get("thickness", 2.0), p.get("thin_side", "mid"), nrm,
                                  p.get("thickness2", p.get("thickness", 2.0))) for w, nrm in zip(wires, normals)]
        if len({inner is None for _o, inner in rings}) > 1:
            raise K.KernelError("Thin loft profiles must be all closed or all open")
        body = K.loft_wires([o for o, _i in rings], True, ruled, path)
        if rings[0][1] is not None:
            body = K.cut(body, K.loft_wires([i for _o, i in rings], True, ruled, path))
    BO.apply(state, body, p, f["id"])


def run_draft(state, f):
    p = f["params"]
    groups = _group_by_part(state, p.get("faces", []), "face")
    if not groups:
        raise K.KernelError("Select faces to draft")
    neutral = resolve_plane(state, p.get("neutral") or {"kind": "std", "name": "Top"})
    pull = -neutral.normal if p.get("flip") else neutral.normal
    for pid, fs in groups.items():
        part = state.parts[pid]
        state.parts[pid] = Part(pid, part.name, K.draft(part.shape, fs, pull, float(p.get("angle", 3)), neutral),
                                part.color)


def split_tools(p):
    """The Split feature's cutting tools: [{"kind": plane|face|path, "ref", "both", "flip"}]. Splits made before
    2.0 had one plane and a "keep" choice; they read as one tool."""
    tools = p.get("tools")
    if tools:
        return tools
    if p.get("plane") is not None:
        keep = p.get("keep", "both")
        return [{"kind": "plane", "ref": p["plane"], "both": keep == "both", "flip": keep == "back"}]
    return []


def split_tool_shape(state, tool, around, size, trim=False):
    """The surface a Split tool cuts with, made big enough to go right through — or, a face with Trim to face
    boundaries, just the face (it cuts only as far as it reaches)."""
    kind, ref = tool["kind"], tool["ref"]
    if kind == "plane":
        return K.plane_face(resolve_plane(state, ref), around, size)
    if kind == "part":
        # a whole part as the tool (#102): a surface body — even one inside the part, or hidden — or a solid,
        # which cuts with its faces. A one-face surface is extended to cut right through unless Trim is ticked.
        if ref not in state.parts:
            raise K.KernelError("A part picked to split with is gone — pick it again")
        shp = state.parts[ref].shape
        fs = K.faces(shp)
        if not fs:
            raise K.KernelError("That part has no faces to split with")
        if len(fs) == 1 and not K.solids(shp) and not trim:
            return K.extended_face(fs[0], size)
        return shp
    if kind == "face":
        face = resolve(state, ref, "face")[1]
        return face if trim else K.extended_face(face, size)
    if kind == "path":
        if ref.get("kind") != "sketch_chain":
            raise K.KernelError("To split along a curve, pick a sketch curve (it is pushed out both ways "
                                "into a cutting surface)")
        from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
        wire = _path_wire(state, [ref])
        n = np.asarray(state.sketches[ref["sketch"]].plane.normal, float)
        wire = K.translate(wire, -n * size)
        return BRepPrimAPI_MakePrism(wire, K._vec(n * 2 * size)).Shape()
    raise K.KernelError("Pick planes, faces or sketch curves to split with")


SPLIT_TYPES = [("part", "Part"), ("face", "Face")]


def run_split(state, f):
    """Part split: cut parts or surfaces with any number of planes, faces (flat or curved — extended to cut right
    through, unless Trim to face boundaries) or sketch curves (pushed out into a surface). Each tool keeps both
    sides, or only the side its arrow points to. Surface parts whose faces were the tools go, unless Keep tools.
    Face split (#86): the picked faces are divided where the tools cross them; the part stays one part."""
    p = f["params"]
    if p.get("type", "part") == "face":
        _split_faces(state, p)
        return
    ids = _selected_parts(state, p)
    tools = split_tools(p)
    if not tools:
        raise K.KernelError("Pick planes, faces, surfaces or sketch curves to split with")
    if any(t["kind"] == "part" and t["ref"] in ids for t in tools):
        raise K.KernelError("A part can't split itself — take it out of the parts to split or the tools")
    lo, hi = np.full(3, 1e18), np.full(3, -1e18)
    for pid in ids:
        a, b = K.bbox(state.parts[pid].shape)
        lo, hi = np.minimum(lo, a), np.maximum(hi, b)
    size = float(np.linalg.norm(hi - lo)) * 2 + 10
    around = (lo + hi) / 2
    trim = bool(p.get("trim"))
    shapes = [split_tool_shape(state, t, around, size, trim) for t in tools]
    for pid in ids:
        part = state.parts[pid]
        pieces = K.split_with(part.shape, shapes)
        if len(pieces) < 2:
            # (keeping one side or both: a split that cuts nothing is a mistake, shown while the dialog is open)
            raise K.KernelError("The splitting surfaces don't cut through the part" +
                                (" — untick Trim to face boundaries, or pick a bigger face" if trim else ""))
        for t, sh in zip(tools, shapes):
            if t.get("both", True):
                continue
            want = -1.0 if t.get("flip") else 1.0
            pieces = [pc for pc in pieces if K.piece_side(pc, sh) * want > 0]
        if not pieces:
            raise K.KernelError("Nothing is left — every piece is on a side that isn't kept (flip an arrow)")
        set_part_shape(state, part, K.compound(pieces) if len(pieces) > 1 else pieces[0])
    if not p.get("keep_tools", True):
        # Onshape's Keep tools off: a surface whose faces did the cutting is used up (solid parts are never removed)
        for t in tools:
            owner = t["ref"].get("part") if t["kind"] == "face" and isinstance(t["ref"], dict) else None
            if t["kind"] == "part":
                owner = t["ref"]
            if owner in state.parts and owner not in ids and not K.solids(state.parts[owner].shape):
                del state.parts[owner]


def _split_faces(state, p):
    """Face split: each picked face is divided along the curves where the tools (planes, faces, sketch curves)
    cross it. The part keeps its shape; it just has more faces to pick (for a draft, a colour, a mate …)."""
    refs = p.get("faces") or []
    if not refs:
        raise K.KernelError("Pick the faces to split")
    tools = split_tools(p)
    if not tools:
        raise K.KernelError("Pick planes, faces or sketch curves to split the faces with")
    groups = _group_by_part(state, refs, "face")
    lo, hi = np.full(3, 1e18), np.full(3, -1e18)
    for pid in groups:
        a, b = K.bbox(state.parts[pid].shape)
        lo, hi = np.minimum(lo, a), np.maximum(hi, b)
    size = float(np.linalg.norm(hi - lo)) * 2 + 10
    shapes = [split_tool_shape(state, t, (lo + hi) / 2, size, bool(p.get("trim"))) for t in tools]
    for pid, fs in groups.items():
        part = state.parts[pid]
        out = K.split_faces(part.shape, fs, shapes)
        if out is None:
            raise K.KernelError("The tools don't cross the picked faces")
        set_part_shape(state, part, out)


def run_mate_connector(state, f):
    from . import mate_connectors as MC
    state.connectors[f["id"]] = MC.build(state, f["params"])


def inline_connector(state, mc):
    """The frame of a mate connector made inside another feature's dialog (#67, Onshape's implicit mate
    connector): mc is {"on": {"kind", "ref"}, "point": k, "flip": bool}, as a Mate connector feature's params."""
    from . import mate_connectors as MC
    if not mc or not mc.get("on"):
        raise K.KernelError("Pick a face, edge or vertex for the new mate connector")
    return MC.build(state, mc)


MOVE_TYPES = [("line", "Translate by line"), ("distance", "Translate by distance"), ("xyz", "Translate by XYZ"),
              ("mates", "Transform by mate connectors"), ("rotate", "Rotate"), ("copy", "Copy in place"),
              ("scale", "Scale"), ("points", "Translate from point to point")]


def _axis_segment(state, ref):
    """The two ends of a straight edge or sketch line picked as an axis (None for a world axis or a round edge)."""
    kind = (ref or {}).get("kind")
    if kind == "sketch_line":
        sk = state.sketches.get(ref["sketch"])
        if sk is None or ref["line"] not in sk.sketch.entities:
            raise K.KernelError("Missing line")
        e = sk.sketch.entities[ref["line"]]
        return (np.asarray(sk.plane.to_world(*sk.sketch.points[e["p1"]]), float),
                np.asarray(sk.plane.to_world(*sk.sketch.points[e["p2"]]), float))
    if kind == "edge":
        _, e = resolve(state, ref["edge"], "edge")
        info = K.edge_info(e)
        if "p0" in info:
            return np.asarray(info["p0"], float), np.asarray(info["p1"], float)
    return None


def move_function(state, p):
    """What a Transform (Move) feature does to each part, as a function shape -> moved shape. Its types follow
    Onshape's Transform: by XYZ (and an optional turn, as files before 2.5 had), by a line's length and direction,
    by a distance along a direction, from one point to another, a rotation, one mate connector onto another, or a
    uniform scale."""
    t = p.get("type", "xyz")
    flip = -1.0 if p.get("flip") else 1.0
    if t == "line":
        seg = _axis_segment(state, p.get("axis"))
        if seg is None and p.get("from_point") and p.get("to_point"):      # or two points standing for the line
            seg = (resolve_point(state, p["from_point"]), resolve_point(state, p["to_point"]))
        if seg is None:
            raise K.KernelError("Pick a straight edge or sketch line to move along (it moves by its length), or "
                                "two points")
        v = (seg[1] - seg[0]) * flip
        return lambda s_: K.translate(s_, v)
    if t == "distance":
        _a, d = resolve_axis(state, p.get("axis") or {"kind": "std", "name": "X"})
        v = np.asarray(d, float) * float(p.get("distance", 0) or 0) * flip
        return lambda s_: K.translate(s_, v)
    if t == "points":
        a, b = p.get("from_point"), p.get("to_point")
        if not a or not b:
            raise K.KernelError("Pick the point to move from and the point to move to")
        v = resolve_point(state, b) - resolve_point(state, a)
        return lambda s_: K.translate(s_, v)
    if t == "rotate":
        a, d = resolve_axis(state, p.get("axis") or {"kind": "std", "name": "Z"})
        ang = float(p.get("rotate", 0) or 0) * flip
        return lambda s_: K.transform(s_, (0, 0, 0), a, d, ang)
    if t == "mates":
        from . import mate_connectors as MC
        new = p.get("new_mc") or {}
        fa, fb = [inline_connector(state, new.get(k)) if p.get(k) == "new" else state.connectors.get(p.get(k))
                  for k in ("from_mc", "to_mc")]
        if fa is None or fb is None:
            raise K.KernelError("Choose the mate connector to move from and the one to move to (add them with "
                                "Mate connector first)")
        if p.get("flip"):                          # land the other way up: Z against Z
            fb = dict(fb, z=-fb["z"], y=-fb["y"])
        return MC.move_between(fa, fb)
    if t == "copy":
        return lambda s_: s_
    if t == "scale":
        k = float(p.get("scale", 1) or 0)
        if k <= 0:
            raise K.KernelError("The scale must be more than 0")
        pt = p.get("about")
        return lambda s_: K.scale(s_, resolve_point(state, pt) if pt else np.zeros(3), k)
    v = (float(p.get("dx", 0)), float(p.get("dy", 0)), float(p.get("dz", 0)))
    ang = float(p.get("rotate", 0))
    a, d = (np.zeros(3), np.array([0, 0, 1.0]))
    if abs(ang) > 1e-12:
        a, d = resolve_axis(state, p.get("axis") or {"kind": "std", "name": "Z"})
    return lambda s_: K.transform(s_, v, a, d, ang)


def _rigid_matrix(move):
    """The 4x4 rigid motion a shape function makes (found by moving four points through it), or None if it isn't
    one (a scale)."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCP.gp import gp_Pnt
    got = []
    for q in ((0, 0, 0), (1, 0, 0), (0, 1, 0), (0, 0, 1)):
        pts = K.vertex_points(move(BRepBuilderAPI_MakeVertex(gp_Pnt(*q)).Vertex()))
        if len(pts) != 1:
            return None
        got.append(np.asarray(pts[0], float))
    o = got[0]
    R = np.column_stack([got[1] - o, got[2] - o, got[3] - o])
    if not np.allclose(R.T @ R, np.eye(3), atol=1e-9) or np.linalg.det(R) < 0:
        return None
    M = np.eye(4)
    M[:3, :3], M[:3, 3] = R, o
    return M


def _moved_sheet(model, M):
    """A sheet metal part's model after the part is moved rigidly by M: its panels (and where its flat pattern
    lies) move with it. None for a motion that isn't rigid — the part is then plain solid geometry, and sheet
    metal features on it say so instead of building from where the sheet used to be."""
    if model is None or M is None:
        return None
    m = model.copy()
    for panel in m.panels:
        panel["fold"] = M @ np.asarray(panel["fold"], float)
        panel["flat"] = M @ np.asarray(panel["flat"], float)
    return m


def run_move(state, f):
    p = f["params"]
    ids = _selected_parts(state, p)
    move = move_function(state, p)
    M = _rigid_matrix(move) if any(pid in state.sheet for pid in ids) else None
    for pid in ids:
        part = state.parts[pid]
        moved = move(part.shape)
        sheet = _moved_sheet(state.sheet.get(pid), M)
        if p.get("copy") or p.get("type") == "copy":
            np_ = state.new_part(moved, f["id"], part.color)
            state.parts[np_.id] = Part(np_.id, part.name + " (copy)", moved, part.color, part.face_colors)
            if sheet is not None:
                state.sheet[np_.id] = sheet          # a copy of a sheet metal part is sheet metal too
            if pid in state.frames:                  # and a copy of a frame segment is a frame segment
                from . import frames as FR
                FR.carry(state, pid, part.shape, np_.id, move)
        else:
            state.parts[pid] = Part(pid, part.name, moved, part.color, part.face_colors)
            if pid in state.frames:                  # its frame record (axis, cut length) moves with it
                from . import frames as FR
                FR.carry(state, pid, part.shape, pid, move)
            if sheet is not None:
                state.sheet[pid] = sheet
            else:
                state.sheet.pop(pid, None)


def run_sm_base(state, f):
    """Sheet metal from sketch regions: a flat sheet of the given thickness (one part per region)."""
    from . import sheetmetal as SM
    p = f["params"]
    regions = resolve_regions(state, p.get("regions", []))
    if not regions:
        raise K.KernelError("Select the sketch region(s) for the sheet")
    t, r, k = float(p.get("thickness", 1.5)), float(p.get("radius", 1.5)), float(p.get("k", 0.44))
    if t <= 0:
        raise K.KernelError("The thickness must be more than 0")
    if not (0 < k <= 1):
        raise K.KernelError("The K-factor is between 0 and 1 (0.44 suits most steel and aluminium)")
    plane = state.sketches[p["regions"][0]["sketch"]].plane
    for face in regions:
        solid, model = SM.make_base(face, plane, t, r, k, bool(p.get("flip")),
                                    "rect" if p.get("relief", True) else "none", float(p.get("relief_scale", 1.5)))
        part = state.new_part(solid, f["id"])
        state.sheet[part.id] = model


def _sheet_edges(state, refs, what):
    """For each picked edge: (part id, its sheet model, panel, a, b, outward) — the panel edge it is."""
    if not refs:
        raise K.KernelError(f"Pick the edges to put {what} on")
    lo, hi = np.full(3, 1e18), np.full(3, -1e18)
    for part in state.parts.values():
        a, b = K.bbox(part.shape)
        lo, hi = np.minimum(lo, a), np.maximum(hi, b)
    scale = max(float(np.linalg.norm(hi - lo)), 1e-6)
    for ref in refs:
        pid = ref.get("part")
        if pid not in state.sheet:
            pid = next(iter(state.sheet), None) if len(state.sheet) == 1 else pid
        model = state.sheet.get(pid)
        if model is None or pid not in state.parts:
            raise K.KernelError(f"{what.capitalize()} go on sheet metal parts — make the part with Sheet metal first")
        panel, a, b, o = model.find_edge(ref, scale)
        yield pid, model, panel, a, b, o


def run_sm_hem(state, f):
    """Hems: fold the chosen edges right back over the sheet (180°)."""
    from . import sheetmetal as SM
    p = f["params"]
    for pid, model, panel, a, b, o in list(_sheet_edges(state, p.get("edges", []), "hems")):
        part = state.parts[pid]
        shape, model = SM.add_hem(part.shape, state.sheet[pid], panel, a, b, o, float(p.get("length", 10)),
                                  float(p["radius"]) if p.get("own_radius") else None, bool(p.get("down")), f["id"])
        state.parts[pid] = Part(pid, part.name, shape, part.color)
        state.sheet[pid] = model


def run_sm_jog(state, f):
    """Jogs: from the chosen edges the sheet steps up (or down) and carries on parallel."""
    from . import sheetmetal as SM
    p = f["params"]
    for pid, model, panel, a, b, o in list(_sheet_edges(state, p.get("edges", []), "jogs")):
        part = state.parts[pid]
        shape, model = SM.add_jog(part.shape, state.sheet[pid], panel, a, b, o, float(p.get("offset", 10)),
                                  float(p.get("length", 20)), float(p["radius"]) if p.get("own_radius") else None,
                                  bool(p.get("down")), f["id"])
        state.parts[pid] = Part(pid, part.name, shape, part.color)
        state.sheet[pid] = model


def run_sm_tab(state, f):
    """Tabs: more sheet in a panel's plane, from sketch regions drawn on its face."""
    from . import sheetmetal as SM
    p = f["params"]
    regions = resolve_regions(state, p.get("regions", []))
    if not regions:
        raise K.KernelError("Pick the sketch region(s) for the tab, drawn on a sheet metal face")
    for face in regions:
        done = False
        for pid, model in list(state.sheet.items()):
            try:
                shape, model = SM.add_tab(state.parts[pid].shape, model, face, f["id"])
            except K.KernelError:
                continue
            part = state.parts[pid]
            state.parts[pid] = Part(pid, part.name, shape, part.color)
            state.sheet[pid] = model
            done = True
            break
        if not done:
            raise K.KernelError("Draw the tab on the face of a sheet metal panel, touching its edge")


def run_sm_convert(state, f):
    """Make a flat plate (an imported one, say) into sheet metal, so it can get flanges and be unfolded."""
    from . import sheetmetal as SM
    p = f["params"]
    refs = p.get("faces", [])
    if not refs:
        raise K.KernelError("Pick one of the plate's big flat faces")
    pid, face = resolve(state, refs[0], "face")
    part = state.parts[pid]
    shape, model = SM.convert_plate(part.shape, face, float(p.get("radius", 1.5)), float(p.get("k", 0.44)),
                                    "rect" if p.get("relief", True) else "none", float(p.get("relief_scale", 1.5)))
    state.parts[pid] = Part(pid, part.name, shape, part.color)
    state.sheet[pid] = model


def run_sm_flange(state, f):
    """Flanges: bend the sheet up (or down) along the chosen edges."""
    from . import sheetmetal as SM
    p = f["params"]
    refs = p.get("edges", [])
    if not refs:
        raise K.KernelError("Pick the edges to put flanges on")
    lo, hi = np.full(3, 1e18), np.full(3, -1e18)
    for part in state.parts.values():
        a, b = K.bbox(part.shape)
        lo, hi = np.minimum(lo, a), np.maximum(hi, b)
    scale = max(float(np.linalg.norm(hi - lo)), 1e-6)
    for ref in refs:
        pid = ref.get("part")
        if pid not in state.sheet:
            # the ref may name a part that has since been renumbered: try every sheet metal part
            pid = next(iter(state.sheet), None) if len(state.sheet) == 1 else pid
        model = state.sheet.get(pid)
        part = state.parts.get(pid)
        if model is None or part is None:
            raise K.KernelError("Flanges go on sheet metal parts — make the part with Sheet metal first")
        panel, a, b, o = model.find_edge(ref, scale)
        radius = float(p["radius"]) if p.get("own_radius") else None
        shape, model = SM.add_flange(part.shape, model, panel, a, b, o, float(p.get("length", 20)),
                                     float(p.get("angle", 90)), radius, not p.get("down"),
                                     p.get("position", "outside"), f["id"])
        state.parts[pid] = Part(pid, part.name, shape, part.color)
        state.sheet[pid] = model


def _separately(run):
    """'Separate' on Extrude / Revolve / Sweep (New, Solid): each picked area or face is made on its own, so areas
    that touch — a square cut into four by a cross — give one part each instead of one fused part (as SALOME does,
    and Onshape's Sweep Separate custom feature)."""
    def go(state, f):
        from . import body_options as BO
        p = f["params"]
        items = [("regions", r) for r in p.get("regions", [])] + [("faces", x) for x in p.get("faces", [])]
        if not p.get("separate") or p.get("op", "add") != "new" or BO.creation(p) != "solid" or len(items) < 2:
            return run(state, f)
        before = set(state.parts)
        for kind, item in items:
            q = dict(p, regions=[item] if kind == "regions" else [], faces=[item] if kind == "faces" else [],
                     separate=False)
            run(state, dict(f, params=q))
        if p.get("separate_colors"):
            # each new part its own colour, to tell them apart (the Auto colour palette: no highlight oranges)
            new = [pid for pid in state.parts if pid not in before]
            for pid, col in zip(new, auto_colors(len(new))):
                old = state.parts[pid]
                state.parts[pid] = Part(old.id, old.name, old.shape, tuple(col), old.face_colors)
    go.__name__ = run.__name__
    go.__doc__ = run.__doc__
    return go


RUNNERS = {
    "sketch": run_sketch, "extrude": run_extrude, "revolve": run_revolve, "fillet": run_fillet,
    "chamfer": run_chamfer, "shell": run_shell, "plane": run_plane, "axis": run_axis, "mirror": run_mirror,
    "linear_pattern": run_linear_pattern, "circular_pattern": run_circular_pattern,
    "curve_pattern": run_curve_pattern, "point_pattern": run_point_pattern,
    "mate_connector": run_mate_connector,
    "boolean": run_boolean, "import": run_import, "hole": run_hole, "variable": run_variable, "measure_value": run_measure_value,
    "derived": run_derived,
    "sweep": run_sweep, "loft": run_loft, "draft": run_draft, "split": run_split, "move": run_move,
    "thread": run_thread, "sm_base": run_sm_base, "sm_flange": run_sm_flange,
    "sm_hem": run_sm_hem, "sm_jog": run_sm_jog, "sm_tab": run_sm_tab, "sm_convert": run_sm_convert,
    "delete_face": run_delete_face, "move_face": run_move_face, "offset_surface": run_offset_surface,
}
for _k in ("extrude", "revolve", "sweep"):
    RUNNERS[_k] = _separately(RUNNERS[_k])


def _more_features():
    from . import more_features as MF
    for k, fn in MF.RUNNERS.items():
        RUNNERS.setdefault(k, fn)
        FEATURE_LABELS.setdefault(k, MF.LABELS[k])


_more_features()


def _frame_features():
    """Frame, Frame trim, Gusset, End cap, Tag profile and Cut list (frames.py)."""
    from . import frames as FR
    for k, fn in FR.RUNNERS.items():
        RUNNERS.setdefault(k, fn)
        FEATURE_LABELS.setdefault(k, FR.LABELS[k])
        if k in FR.NUMERIC:
            EXTRA_NUMERIC.setdefault(k, set(FR.NUMERIC[k]))


_frame_features()


def _MF_DEFAULTS():
    import copy as _copy
    from . import more_features as MF
    from . import frames as FR
    return _copy.deepcopy({**MF.DEFAULTS, **FR.DEFAULTS})


def default_params(ftype: str, state: ModelState | None = None) -> dict:
    has_parts = bool(state and state.parts)
    op = "add" if has_parts else "new"
    from . import measure_value as _MV
    if ftype.startswith("plugin:"):
        from . import plugins
        return plugins.default_params(ftype, has_parts)
    return {
        "sketch": {"plane": {"kind": "std", "name": "Top"}, "sketch": Sketch().to_dict()},
        "extrude": {"creation": "solid", "regions": [], "faces": [], "curves": [], "thickness": 2.0,
                    "thickness2": 1.0, "thin_side": "mid", "end": "blind", "depth": 25.0, "depth2": 10.0,
                    "second": False, "end2": "blind", "flip": False, "draft": False, "draft_angle": 3.0,
                    "draft2": False, "draft_angle2": 3.0, "own_direction": False, "direction": None,
                    "start_offset": False, "start_dist": 5.0, "start_flip": False, "flip2": False, "op": op},
        "revolve": {"creation": "solid", "regions": [], "faces": [], "curves": [], "thickness": 2.0,
                    "thickness2": 1.0, "thin_side": "mid", "axis": {}, "end": "full", "angle": 180.0, "angle2": 90.0, "flip": False,
                    "op": op},
        "fillet": {"edges": [], "radius": 2.0, "variable": False, "radius2": 1.0, "tangent": True},
        "chamfer": {"edges": [], "type": "equal", "distance": 1.0, "distance2": 2.0, "angle": 45.0, "flip": False,
                    "tangent": True},
        "shell": {"faces": [], "thickness": 2.0, "outward": False},
        "delete_face": {"faces": [], "mode": "heal"},
        "move_face": {"faces": [], "distance": 2.0, "flip": False},
        "offset_surface": {"faces": [], "distance": 2.0, "flip": False},
        **{k: dict(v, **({"op": op} if k == "thicken" else {})) for k, v in _MF_DEFAULTS().items()},
        "plane": {"type": "auto", "refs": [], "offset": 20.0, "angle": 45.0, "flip": False},
        "axis": {"type": "auto", "refs": [], "turn90": False},
        "mirror": {"parts": [], "plane": {"kind": "std", "name": "Right"}, "op": "add"},
        "linear_pattern": {"parts": [], "direction": {"kind": "std", "name": "X"}, "count": 3,
                           "spacing": 30.0, "flip": False, "second": False,
                           "direction2": {"kind": "std", "name": "Y"}, "dir2_std": "Y", "count2": 2,
                           "spacing2": 30.0, "flip2": False, "op": "new"},
        "circular_pattern": {"parts": [], "axis": {"kind": "std", "name": "Z"}, "count": 6,
                             "angle": 360.0, "op": "new"},
        "curve_pattern": {"parts": [], "path": [], "count": 4, "spacing_mode": "fit", "spacing": 20.0,
                          "flip": False, "keep_orientation": False, "op": "new"},
        "point_pattern": {"parts": [], "locations": [], "reference": None, "op": "new"},
        "mate_connector": {"on": None, "point": 0, "flip": False, "rotate": 0.0, "dx": 0.0, "dy": 0.0, "dz": 0.0,
                           "align_z": None, "align_x": None},
        "boolean": {"op": "union", "tools": [], "targets": [], "keep_tools": False, "offset": False,
                    "offset_all": True, "offset_faces": [], "offset_dist": 1.0, "offset_flip": False},
        "import": {"data": "", "filename": ""},
        "variable": {"name": "", "expr": "10"},
        "measure_value": dict(_MV.DEFAULTS, entities=[]),
        "derived": {"uid": "", "path": "", "studio_name": "", "parts": ["*"], "config": None},
        "thread": {"faces": [], "size": "auto", "major": 6.0, "pitch": 1.0, "length_mode": "full", "length": 10.0,
                   "left_hand": False, "profile": "iso", "angle": 60.0, "starts": 1, "fit": "none",
                   "clearance": 0.15, "lead_in": True},
        "hole": {"sketch": None, "points": [], "flip_points": [], "standard": "clearance", "size": "M4",
                 "fit": "normal", "diameter": 5.0,
                 "model_thread": False, "thread_clearance": 0.0, "left_hand": False,
                 "depth": 10.0, "end": "through", "style": "simple", "tip": True, "own_dims": False,
                 "counterbore_dia": 9.0, "counterbore_depth": 3.0, "countersink_dia": 10.0,
                 "countersink_angle": 90.0, "nut": "none", "nut_own": False, "nut_width": 7.0,
                 "nut_thickness": 3.2, "nut_clearance": 0.0, "nut_from": "end", "nut_offset": 0.0,
                 "nut_depth_mode": "nut", "nut_depth": 5.0, "nut_angle": 0.0, "start_from_sketch": False,
                 "scope": None},
        "sweep": {"creation": "solid", "regions": [], "faces": [], "curves": [], "thickness": 2.0,
                  "thickness2": 1.0, "thin_side": "mid", "path": [], "control": "none", "lock_std": "Z",
                  "support": [], "guide": [], "op": op},
        "loft": {"creation": "solid", "profiles": [], "thickness": 2.0, "thickness2": 1.0, "thin_side": "mid",
                 "ruled": False, "path": [], "start_cond": "none", "start_mag": 1.0, "end_cond": "none",
                 "end_mag": 1.0, "op": op},
        "draft": {"faces": [], "neutral": {"kind": "std", "name": "Top"}, "angle": 3.0, "flip": False},
        "split": {"type": "part", "parts": [], "faces": [], "tools": [], "trim": False, "keep_tools": True},
        "move": {"type": "xyz", "parts": [], "dx": 0.0, "dy": 0.0, "dz": 0.0, "axis": {"kind": "std", "name": "Z"},
                 "axis_std": "Z", "rotate": 0.0, "distance": 10.0, "flip": False, "from_point": None,
                 "to_point": None, "from_mc": "", "to_mc": "", "scale": 1.0, "about": None, "copy": False},
        "sm_base": {"regions": [], "thickness": 1.5, "radius": 1.5, "k": 0.44, "flip": False, "relief": True,
                    "relief_scale": 1.5},
        "sm_hem": {"edges": [], "length": 10.0, "down": False, "own_radius": False, "radius": 0.75},
        "sm_jog": {"edges": [], "offset": 10.0, "length": 20.0, "down": False, "own_radius": False, "radius": 1.5},
        "sm_tab": {"regions": []},
        "sm_convert": {"faces": [], "radius": 1.5, "k": 0.44, "relief": True, "relief_scale": 1.5},
        "sm_flange": {"edges": [], "length": 20.0, "angle": 90.0, "position": "outside", "down": False,
                      "own_radius": False, "radius": 1.5},
    }[ftype]


def _matched_faces(src_shape, src_faces, dst_shape):
    """Faces of dst_shape that are the given faces of src_shape — unchanged, or trimmed by a later feature."""
    if src_shape.IsSame(dst_shape):
        return set(src_faces)
    fake = Part("x", "x", src_shape, DEFAULT_COLOR, {i: (1, 1, 1) for i in src_faces})
    return set((carry_face_colors(fake, dst_shape) or {}).keys())


def feature_new_faces(before: ModelState, after: ModelState):
    """{part id: set of face indices} that a feature created (faces of `after` with no counterpart in `before`)."""
    out = {}
    for pid, part in after.parts.items():
        old = before.parts.get(pid) or before.parts.get(pid.split(".")[0])
        n = len(K.faces(part.shape))
        if old is None:
            out[pid] = set(range(n))
            continue
        if old.shape.IsSame(part.shape):
            continue
        existing = _matched_faces(old.shape, range(len(K.faces(old.shape))), part.shape)
        new = set(range(n)) - existing
        if new:
            out[pid] = new
    return out


def map_faces_to(state_from: ModelState, faces_by_part, state_to: ModelState):
    """Follow faces from one model state to a later one (the faces the user sees now)."""
    out = {}
    for pid, fis in faces_by_part.items():
        src = state_from.parts.get(pid)
        if src is None:
            continue
        targets = [p for q, p in state_to.parts.items() if q == pid or q.split(".")[0] == pid]
        for p in targets:
            got = _matched_faces(src.shape, fis, p.shape)
            if got:
                out[p.id] = got
    return out
