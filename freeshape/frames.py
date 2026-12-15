"""Frames: structural members (tubes, angles, channels, beams) along sketch curves and edges, and the tools that
work on them — Frame trim, Gusset, End cap, Tag profile and Cut list (as Onshape's frame tools)."""
# Terms used throughout the code:
#   edge     one curve of the selected path (a sketch curve or a part edge)
#   node     the point where edge ends meet
#   segment  a chain of edges that becomes one body (tangent edges merge when "Merge tangent segments" is on)
#   end      a segment's end at a node; `which` 0 = start, 1 = end
#   inward   the unit vector from the node into the segment; "beyond" is its opposite (the extension direction)
#   record   a frame part's data (profile, length, end angles, axis …): state.frames[part id]
from __future__ import annotations

import json
import math

import numpy as np
from OCP.BRep import BRep_Builder, BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Section
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepBuilderAPI import (BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon,
                                BRepBuilderAPI_MakeVertex, BRepBuilderAPI_MakeWire, BRepBuilderAPI_Transform)
from OCP.BRepClass import BRepClass_FaceClassifier
from OCP.BRepExtrema import BRepExtrema_DistShapeShape
from OCP.BRepGProp import BRepGProp
from OCP.BRepIntCurveSurface import BRepIntCurveSurface_Inter
from OCP.BRepLProp import BRepLProp_SLProps
from OCP.BRepOffsetAPI import BRepOffsetAPI_MakeOffset, BRepOffsetAPI_MakePipeShell
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakePrism
from OCP.BRepTools import BRepTools, BRepTools_WireExplorer
from OCP.Bnd import Bnd_Box
from OCP.GC import GC_MakeArcOfCircle
from OCP.GCPnts import GCPnts_AbscissaPoint
from OCP.GProp import GProp_GProps
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.GeomAbs import GeomAbs_Arc, GeomAbs_Circle, GeomAbs_Line, GeomAbs_Plane
from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_IN, TopAbs_ON, TopAbs_REVERSED, TopAbs_SOLID, TopAbs_WIRE
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS, TopoDS_Compound
from OCP.gp import gp_Ax1, gp_Ax2, gp_Ax3, gp_Circ, gp_Dir, gp_Lin, gp_Pln, gp_Pnt, gp_Trsf, gp_Vec

from . import api as fs
from . import profile_library as PL
from .i18n import N_, filled

NODE_TOL = 1e-3                                   # mm: two ends this close are the same node
COS_TANGENT = math.cos(math.radians(0.5))         # two ends with directions this close count as tangent
MIN_CORNER = math.radians(2.0)                    # corners sharper than this (folding back on themselves) are skipped

WORLD_Z = np.array([0.0, 0.0, 1.0])
WORLD_Y = np.array([0.0, 1.0, 0.0])
WORLD_X = np.array([1.0, 0.0, 0.0])


def _fail(message):
    raise fs.KernelError(str(message))


# ---------------------------------------------------------------------------------------------------------
# Small OCP helpers
# ---------------------------------------------------------------------------------------------------------
def _xyz(p) -> np.ndarray:
    return np.array([p.X(), p.Y(), p.Z()], float)


def _pnt(v) -> gp_Pnt:
    return gp_Pnt(float(v[0]), float(v[1]), float(v[2]))


def _dir(v) -> gp_Dir:
    return gp_Dir(float(v[0]), float(v[1]), float(v[2]))


def _vec(v) -> gp_Vec:
    return gp_Vec(float(v[0]), float(v[1]), float(v[2]))


def _unit(v):
    """Unit vector; None if it is close to zero."""
    v = np.asarray(v, float)
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-12 else None


def _cast(kind, shape):
    """TopoDS.Wire / Face / Edge cast (the name differs between OCP versions)."""
    fn = getattr(TopoDS, kind + "_s", None) or getattr(TopoDS, kind)
    return fn(shape)


def _explore(shape, what, kind):
    out = []
    exp = TopExp_Explorer(shape, what)
    while exp.More():
        out.append(_cast(kind, exp.Current()))
        exp.Next()
    return out


def _faces(shape):
    return _explore(shape, TopAbs_FACE, "Face")


def _wires(shape):
    return _explore(shape, TopAbs_WIRE, "Wire")


def _edges(shape):
    return _explore(shape, TopAbs_EDGE, "Edge")


def _solids(shape):
    return _explore(shape, TopAbs_SOLID, "Solid")


def _compound(shapes):
    comp, builder = TopoDS_Compound(), BRep_Builder()
    builder.MakeCompound(comp)
    for s in shapes:
        builder.Add(comp, s)
    return comp


def _volume(shape) -> float:
    g = GProp_GProps()
    BRepGProp.VolumeProperties_s(shape, g)
    return float(g.Mass())


def _area(shape) -> float:
    g = GProp_GProps()
    BRepGProp.SurfaceProperties_s(shape, g)
    return float(g.Mass())


def _transformed(shape, trsf):
    return BRepBuilderAPI_Transform(shape, trsf, True).Shape()


def _sample_edge(edge, n=16) -> np.ndarray:
    """Points on an edge: the two ends for a line, n + 1 points for a curve."""
    ad = BRepAdaptor_Curve(edge)
    a, b = ad.FirstParameter(), ad.LastParameter()
    if ad.GetType() == GeomAbs_Line:
        n = 1
    return np.array([_xyz(ad.Value(a + (b - a) * i / n)) for i in range(n + 1)])


def _sample_wire(wire, n=16) -> np.ndarray:
    return np.vstack([_sample_edge(e, n) for e in _edges(wire)])


def _unify(shape):
    """Cleans up the seams left by a union (faces in the same plane, edges on the same line)."""
    try:
        up = ShapeUpgrade_UnifySameDomain(shape, True, True, True)
        up.Build()
        out = up.Shape()
        return out if _solids(out) else shape
    except Exception:
        return shape


def _main_solid(shape):
    """The largest solid left after a cut (the offcuts are discarded)."""
    sols = _solids(shape)
    if not sols:
        return None
    best = max(sols, key=lambda s: abs(_volume(s)))
    if _volume(best) < 0:
        best = _cast("Solid", best.Reversed())
    return best


def _prism(face, vector):
    solid = BRepPrimAPI_MakePrism(face, _vec(vector)).Shape()
    return solid.Reversed() if _volume(solid) < 0 else solid


def _union(shapes):
    shapes = [s for s in shapes if s is not None]
    if not shapes:
        return None
    return shapes[0] if len(shapes) == 1 else _unify(fs.union(*shapes))


def _extent_along(shape, direction) -> float:
    """The length the shape covers along a direction (for the cut length)."""
    d = _unit(direction)
    trsf = gp_Trsf()
    trsf.SetTransformation(gp_Ax3(gp_Pnt(0, 0, 0), _dir(d)))      # direction → local Z
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(_transformed(shape, trsf), box, False, False)
    lo, hi = box.CornerMin(), box.CornerMax()
    return float(hi.Z() - lo.Z())


def _canonical(n):
    """Always picks the same one of a plane normal's two directions: the +Z side first, then +Y, then +X."""
    for axis in (WORLD_Z, WORLD_Y, WORLD_X):
        d = float(n @ axis)
        if abs(d) > 1e-9:
            return n if d > 0 else -n
    return n


def _fit_plane(points):
    """The (canonical) normal of the plane if the points lie in one plane; None if they are collinear or not
    planar."""
    pts = np.asarray(points, float)
    if len(pts) < 3:
        return None
    centred = pts - pts.mean(axis=0)
    _u, sv, vt = np.linalg.svd(centred, full_matrices=False)
    scale = max(float(sv[0]), 1e-9)
    if sv[1] / scale < 1e-7 or sv[2] / scale > 1e-6:
        return None
    return _canonical(vt[2])


# ---------------------------------------------------------------------------------------------------------
# Profiles (sections): in the XY plane, X = width, Y = height
# ---------------------------------------------------------------------------------------------------------
def _outline_wire(points, radii=None):
    """Closed polygon wire with optionally rounded corners. radii[i] is the radius of the corner points[i]."""
    pts = [np.asarray(p, float) for p in points]
    n = len(pts)
    radii = list(radii) if radii is not None else [0.0] * n
    corners = []                                   # per corner: (entry point, arc midpoint or None, exit point)
    for i, p in enumerate(pts):
        to_prev, to_next = pts[i - 1] - p, pts[(i + 1) % n] - p
        len_prev, len_next = np.linalg.norm(to_prev), np.linalg.norm(to_next)
        v1, v2 = to_prev / len_prev, to_next / len_next
        alpha = math.acos(max(-1.0, min(1.0, float(v1 @ v2))))
        r = float(radii[i])
        if r <= 1e-9 or alpha > math.pi - 1e-6 or alpha < 1e-6:
            corners.append((p, None, p))
            continue
        d = min(r / math.tan(alpha / 2), 0.499 * len_prev, 0.499 * len_next)
        r = d * math.tan(alpha / 2)
        bisector = (v1 + v2) / np.linalg.norm(v1 + v2)
        mid = p + bisector * (r / math.sin(alpha / 2) - r)
        corners.append((p + v1 * d, mid, p + v2 * d))

    def p3(q):
        return gp_Pnt(float(q[0]), float(q[1]), 0.0)

    mk = BRepBuilderAPI_MakeWire()
    for i in range(n):
        a, mid, b = corners[i]
        if mid is not None:
            mk.Add(BRepBuilderAPI_MakeEdge(GC_MakeArcOfCircle(p3(a), p3(mid), p3(b)).Value()).Edge())
        nxt = corners[(i + 1) % n][0]
        if np.linalg.norm(nxt - b) > 1e-9:
            mk.Add(BRepBuilderAPI_MakeEdge(p3(b), p3(nxt)).Edge())
    if not mk.IsDone():
        _fail("The profile outline could not be built — check its sizes")
    return mk.Wire()


def _circle_wire(radius):
    circ = gp_Circ(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), float(radius))
    return BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(circ).Edge()).Wire()


def _face(outer, hole=None):
    """The face inside the wire `outer`, less the wire `hole` (or each of a list of them)."""
    face = BRepBuilderAPI_MakeFace(outer, True).Face()
    for wire in ([] if hole is None else hole if isinstance(hole, list) else [hole]):
        cut = BRepAlgoAPI_Cut(face, BRepBuilderAPI_MakeFace(wire, True).Face())
        cut.Build()
        got = _faces(cut.Shape())
        if len(got) != 1:
            _fail("The wall is too thick for this profile")
        face = got[0]
    return face


def _rect(w, h):
    return [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]


# ---- sketched sections: outlines kept in the profile library (profile_library: "contour")
def _contour_wire(loop):
    def p3(q):
        return gp_Pnt(float(q[0]), float(q[1]), 0.0)

    items = list(loop[1:])
    if math.dist(items[-1][-2:], loop[0]) > 1e-7:
        items.append(list(loop[0]))                       # (closing back on the start)
    mk, at = BRepBuilderAPI_MakeWire(), loop[0]
    for item in items:
        end = item[-2:]
        if len(item) == 4:
            arc = GC_MakeArcOfCircle(p3(at), p3(item[:2]), p3(end))
            if not arc.IsDone():
                _fail("The profile's outline has an arc that can't be made")
            mk.Add(BRepBuilderAPI_MakeEdge(arc.Value()).Edge())
        elif math.dist(at, end) > 1e-9:
            mk.Add(BRepBuilderAPI_MakeEdge(p3(at), p3(end)).Edge())
        at = end
    if not mk.IsDone():
        _fail("The profile's outline could not be built")
    return mk.Wire()


def contour_faces(faces):
    """The faces of a sketched section, from its outline as the library keeps it."""
    out = []
    for loops in faces:
        wires = [_contour_wire(loop) for loop in loops]
        out.append(_face(wires[0], wires[1:]))
    return out


def _wire_contour(wire):
    """A wire in the XY plane as a library loop: lines stay lines and circular arcs stay arcs (a whole circle is two
    of them); any other curve becomes short lines."""
    def xy(ad, t):
        p = ad.Value(t)
        return [round(p.X(), 7) + 0.0, round(p.Y(), 7) + 0.0]

    start, items, n = None, [], 0
    ex = BRepTools_WireExplorer(wire)
    while ex.More():
        e = ex.Current()
        ad = BRepAdaptor_Curve(e)
        a, b = ad.FirstParameter(), ad.LastParameter()
        if e.Orientation() == TopAbs_REVERSED:
            a, b = b, a
        start = xy(ad, a) if start is None else start
        if ad.GetType() == GeomAbs_Line:
            items.append(xy(ad, b))
        elif ad.GetType() == GeomAbs_Circle:
            parts = 2 if abs(abs(b - a) - 2 * math.pi) < 1e-9 else 1
            for k in range(parts):
                t0, t1 = a + (b - a) * k / parts, a + (b - a) * (k + 1) / parts
                items.append(xy(ad, (t0 + t1) / 2) + xy(ad, t1))
        else:
            items += [xy(ad, a + (b - a) * i / 32) for i in range(1, 33)]
        n += 1
        ex.Next()
    if n != len(_edges(wire)) or not items:                # (not walked end to end: its points in order will do)
        pts = _loop(wire)
        return [[round(float(x), 7) + 0.0, round(float(y), 7) + 0.0] for x, y in pts]
    return [start] + items


def face_contours(faces):
    """The outline of faces in the XY plane, as the library keeps a sketched section: for each face its loops, the
    outer one first."""
    out = []
    for f in faces:
        outer = BRepTools.OuterWire_s(f)
        out.append([_wire_contour(w) for w in [outer] + [w for w in _wires(f) if not w.IsSame(outer)]])
    return out


# ---- parametric sections: a sketch whose dimensions follow the size's values (profile_library: "sketch")
_SECTIONS: dict = {}                                       # (what was asked for → its faces: solving takes a while)


def sketch_faces(sketch, regions, values, limits=()):
    """The faces of a parametric section: `sketch` (a sketch as a document keeps it) with its variables — the #names
    in its dimensions — given the numbers in `values`, solved, and the regions named by `regions` taken from it
    (each the ids of the sketch curves its outside runs along).
    `limits` are (expression, message) pairs: the expression must come out more than 0, or the message is the
    error. The faces are in the XY plane, the sketch's origin at the origin."""
    key = json.dumps([sketch, regions, values, limits], sort_keys=True)
    if key in _SECTIONS:
        return _SECTIONS[key]
    from . import features as F
    from . import kernel as K
    from .expr import parse_number, var_names
    from .sketch import Sketch

    def number(expr, is_angle=False):
        val = parse_number(expr, angle=is_angle, variables=values)
        if val is None:
            bad = [n for n in var_names(expr) if n not in values]
            _fail(f"The profile's sketch uses #{bad[0]}, which the size doesn't give" if bad else
                  f"The profile's sketch has a dimension that can't be read: '{expr}'")
        return val

    broken = PL.limit_problem(limits, values)
    if broken:
        _fail(broken[0].upper() + broken[1:])

    def solved(steps):
        """The sketch with its dimensions taken to their values in `steps` equal steps; None if it won't solve."""
        sk = Sketch.from_dict(sketch)
        driven = [c for c in sk.constraints if isinstance(c.get("expr"), str)]
        goal = [number(c["expr"], c["type"] == "angle") for c in driven]
        start = [c.get("value") if isinstance(c.get("value"), (int, float)) else g for c, g in zip(driven, goal)]
        for i in range(1, steps + 1):
            for c, a, b in zip(driven, start, goal):
                c["value"] = a + (b - a) * i / steps
            if driven and not sk.solve():
                return None
        return sk

    # (a size far from the one the sketch was drawn at may need to be walked to, not jumped to)
    sk = solved(1) or solved(8)
    if sk is None:
        _fail("The profile's sketch can't be solved with these sizes")
    for pid, (x, y) in sk.points.items():                  # (what solving leaves in the last decimals: 20, not
        sk.points[pid] = [round(x, 9) + 0.0, round(y, 9) + 0.0]                               # 19.9999999999995)
    gone = set()                                           # curves a size brings down to nothing (a radius of 0)
    for eid, e in sk.entities.items():
        if e.get("construction"):
            continue
        if (e["type"] == "line" and np.linalg.norm(sk.P(e["p1"]) - sk.P(e["p2"])) < 1e-9) \
                or (e["type"] in ("arc", "circle") and sk.radius(eid) < 1e-9):
            e["construction"] = True
            gone.add(eid)
    plane = K.std_plane("Top")
    faces = K.sketch_regions(plane, sk.curves())
    outers = F.region_outers(sk, plane, faces)
    picked = []
    for ref in regions:
        want = set(ref) - gone
        same = [f for f, o in zip(faces, outers) if want and o is not None and set(o) == want]
        if not same:                                       # (curves that run on into each other count as one)
            same = [f for f, o in zip(faces, outers) if o and set(o) <= want]
        if len(same) != 1:
            _fail("The profile's sketch doesn't close into its section with these sizes")
        picked.append(same[0])
    trsf = gp_Trsf()
    trsf.SetDisplacement(gp_Ax3(_pnt(plane.origin), _dir(plane.normal), _dir(plane.xdir)), gp_Ax3())
    out = [_cast("Face", f) for f in _faces(_transformed(_compound(picked), trsf))]
    if len(_SECTIONS) > 400:
        _SECTIONS.clear()
    _SECTIONS[key] = out
    return out


def _g(x):
    return ("%g" % x)


def entry_faces(entry):
    """The faces of a library section, from its entry (profile_library.entry()): a parametric sketch solved for
    the entry's values, or the outlines it keeps."""
    if entry.get("shape") == PL.SKETCH:
        return sketch_faces(entry["sketch"], entry["regions"], entry["dims"], entry.get("limits") or ())
    if entry.get("shape") == PL.CONTOUR:
        return contour_faces(entry["dims"]["faces"])
    _fail(f"Unknown profile shape: {entry.get('shape')}")


def section_loops(entry):
    """The outlines of a library section (N x 2 arrays, mm), for a picture of it."""
    return [_loop(w) for f in entry_faces(entry) for w in _wires(f)]


ALIGNMENTS = [("origin", "Profile origin"), ("centroid", "Centroid"),
              ("tl", "Top left"), ("tc", "Top centre"), ("tr", "Top right"),
              ("ml", "Middle left"), ("mc", "Middle (bounding box)"), ("mr", "Middle right"),
              ("bl", "Bottom left"), ("bc", "Bottom centre"), ("br", "Bottom right")]

CORNERS = [("miter", "Miter"), ("butt", "Butt"), ("coped", "Coped butt"), ("none", "None")]


class Profile:
    """A section ready to be placed: alignment point at the origin, in the XY plane."""

    def __init__(self, faces, label, standard="", description="", columns=None):
        self.faces = faces                                             # with their holes
        self.outer = [BRepBuilderAPI_MakeFace(BRepTools.OuterWire_s(f), True).Face() for f in faces]   # filled
        self.label = label
        self.standard, self.description = standard, description or label
        self.columns = dict(columns or {})                             # Tag profile's extra columns
        pts = np.vstack([_sample_wire(BRepTools.OuterWire_s(f)) for f in faces])
        self.points = pts[:, :2]                                       # 2D points on the outline
        self.radius = float(np.linalg.norm(self.points, axis=1).max())  # farthest point from the path

    def transformed(self, trsf):
        return Profile([_cast("Face", _transformed(f, trsf)) for f in self.faces], self.label, self.standard,
                       self.description, self.columns)


def _alignment_point(faces, how):
    if how == "origin":
        return 0.0, 0.0
    if how == "centroid":
        g = GProp_GProps()
        BRepGProp.SurfaceProperties_s(_compound(faces), g)
        c = g.CentreOfMass()
        return float(c.X()), float(c.Y())
    box = Bnd_Box()
    for f in faces:
        BRepBndLib.AddOptimal_s(f, box, False, False)
    lo, hi = box.CornerMin(), box.CornerMax()
    xs = {"l": lo.X(), "c": (lo.X() + hi.X()) / 2, "r": hi.X()}
    ys = {"b": lo.Y(), "m": (lo.Y() + hi.Y()) / 2, "t": hi.Y()}
    return float(xs[how[1]]), float(ys[how[0]])


def library_size(params):
    """The size chosen for a Frame's library profile: "size" if its family has it (the dialog's choice); else the
    family's own setting, "size_" + family (as scripts and older documents give it); else the family's default."""
    family = params.get("family", "shs")
    fam = PL.families().get(family)
    size, own = params.get("size"), params.get("size_" + family)
    if size and (size == "custom" or fam is None or size in fam["sizes"]):
        return size
    return own or size or (fam["default"] if fam else "")


def kept_entry(params):
    """The library entry a Frame keeps a copy of ("entry"), if it is the one its Type and Size name: the section is
    built from the copy, so the document stays as it is when the library changes, or isn't there at all."""
    e = params.get("entry")
    if not isinstance(e, dict) or params.get("source", "library") != "library":
        return None
    if e.get("family") != params.get("family", "shs") or e.get("name") != library_size(params):
        return None
    if not isinstance(e.get("dims"), dict):
        return None
    if e.get("shape") == PL.SKETCH:
        return e if isinstance(e.get("sketch"), dict) and isinstance(e.get("regions"), list) else None
    return e if e.get("shape") == PL.CONTOUR else None


def keep_entry(params, renew=False):
    """Give a Frame its copy of the library entry chosen (the dialog does, whenever the choice changes), unless it
    has it already. renew: take the library's again, as it is now."""
    size = library_size(params)
    if params.get("source", "library") != "library" or size == "custom":
        params.pop("entry", None)
    elif renew or kept_entry(params) is None:
        entry = PL.entry(params.get("family", "shs"), size)
        if entry is not None:
            params["entry"] = entry
        elif kept_entry(params) is None:
            params.pop("entry", None)


def entry_state(params):
    """How a Frame's copy of its library entry stands to the library: "same", "changed" (the library's is
    different now), "gone" (the library no longer has it) or None (it keeps no copy)."""
    kept = kept_entry(params)
    if kept is None:
        return None
    now = PL.entry(kept["family"], kept["name"])
    return "gone" if now is None else "same" if now == kept else "changed"


def library_stamp(params) -> bytes:
    """What a Frame takes from the profile library when it is built, for the rebuild cache: nothing if it keeps its
    own copy of the entry, has a custom size or a sketch profile; otherwise the library's entry as it is now."""
    if params.get("source", "library") != "library" or kept_entry(params) is not None:
        return b""
    size = library_size(params)
    if size == "custom":
        return b""
    return json.dumps(PL.entry(params.get("family", "shs"), size), sort_keys=True).encode()


def _library_profile(ctx):
    family = ctx.get("family", "shs")
    size = library_size(ctx.params)
    entry = kept_entry(ctx.params) if size != "custom" else None
    fam = PL.families().get(family)
    if entry is not None:
        pass                                          # (its own copy: the library isn't asked)
    elif fam is None:
        _fail(f"Unknown profile type: {family}")
    elif size == "custom":
        keys = PL.custom_keys(family)
        if not keys:
            _fail(f"{fam['label']} has no custom size")
        values = {k: float(ctx.get(k, 0.0)) for k in keys}
        if any(v < 0 if k == "c_r" else v <= 0 for k, v in values.items()):
            _fail("The profile's sizes must be more than 0")
        entry = PL.custom_entry(family, values)
    else:
        entry = PL.entry(family, size)
        if entry is None:
            _fail(f"Unknown {fam['short']} size: {size}")
    return Profile(entry_faces(entry),
                   f"{entry.get('short') or entry['family']} {entry['name']}", entry.get("standard") or "")


def profile_sketch(params):
    """The sketch (feature id) of the selected profile region, or None."""
    return next((ref.get("sketch") for kind, ref in (tuple(it) for it in params.get("profile") or [])
                 if kind == "region" and isinstance(ref, dict)), None)


def _sketch_profile(ctx):
    """The selected sketch regions, in the sketch's own axes (origin → profile origin, X → X, Y → Y). If the sketch is
    tagged with "Tag profile", its name, standard and extra columns come from the tag."""
    faces = ctx.regions("profile")
    if not faces:
        _fail("Select the closed sketch region to use as the profile")
    sketch_id = profile_sketch(ctx.params)
    sketches = getattr(ctx.state, "sketches", {})
    if sketch_id in sketches:                                    # sketch plane: with its origin and axes
        pl = sketches[sketch_id].plane
        frame = gp_Ax3(_pnt(pl.origin), _dir(pl.normal), _dir(pl.xdir))
    else:                                                        # if not found, the face's own plane
        ad = BRepAdaptor_Surface(faces[0])
        if ad.GetType() != GeomAbs_Plane:
            _fail("The profile must be a flat sketch region")
        frame = ad.Plane().Position()
    trsf = gp_Trsf()
    trsf.SetDisplacement(frame, gp_Ax3())
    faces = [_cast("Face", f) for f in _faces(_transformed(_compound(faces), trsf))]
    tag = getattr(ctx.state, "profile_tags", {}).get(sketch_id) or {}
    label = tag.get("description") or tag.get("standard") or "Custom profile"
    columns = dict(tag.get("columns") or [])
    return Profile(faces, label, tag.get("standard", ""), tag.get("description", ""), columns), tag


def sketch_entry(state, params):
    """What the profile library keeps of a Frame's sketch profile: {"faces": its outline in the sketch's axes (so
    the profile origin stays where it was drawn), "standard" and "description": its Tag profile's, "parametric":
    None, or — when dimensions of the sketch follow variables — {"sketch", "regions", "values": the variables and
    what they are now}, for a family whose sizes are values for them}."""
    prof, tag = _sketch_profile(_ctx(state, {"id": "", "params": params}))
    return dict(faces=face_contours(prof.faces), standard=tag.get("standard", ""),
                description=tag.get("description", ""), parametric=_parametric(state, params))


def _parametric(state, params):
    from .expr import var_names
    refs = [ref for kind, ref in (tuple(it) for it in params.get("profile") or []) if kind == "region"]
    result = getattr(state, "sketches", {}).get(profile_sketch(params))
    if result is None or not refs or not all(isinstance(r, dict) and r.get("outer")
                                             and r.get("sketch") == refs[0].get("sketch") for r in refs):
        return None
    sketch = result.sketch.to_dict()
    names = []
    for c in sketch["constraints"]:
        if isinstance(c.get("expr"), str):
            names += [n for n in var_names(c["expr"]) if n not in names]
    values = {n: state.vars.get(n) for n in names}
    if not names or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in values.values()):
        return None
    return dict(sketch=sketch, regions=[list(r["outer"]) for r in refs],
                values={n: float(v) for n, v in values.items()})


def _source_profile(ctx):
    """(section, tag): the selected source's section in its own axes — not mirrored, not aligned."""
    if ctx.get("source", "library") == "sketch":
        return _sketch_profile(ctx)
    return _library_profile(ctx), {}


def profile_corners(prof):
    """Corner points [(x, y)] on the section's outline, sorted top to bottom and left to right. A corner is a point
    where two edges meet at a kink; tangent transitions (the arc ends of a rounded corner) are not corners."""
    found = []
    for face in prof.faces:
        ends = []
        for sub in _edges(BRepTools.OuterWire_s(face)):
            e = Edge(sub)
            if e.ok() and not e.closed:
                ends += [(e, 0), (e, 1)]
        for i, (e, end) in enumerate(ends):
            p = e.p0 if end == 0 else e.p1
            for other, other_end in ends[i + 1:]:
                q = other.p0 if other_end == 0 else other.p1
                if other is e or np.linalg.norm(p - q) >= NODE_TOL:
                    continue
                if -float(Network._inward(e, end) @ Network._inward(other, other_end)) < COS_TANGENT:
                    found.append((round(float(p[0]), 6) + 0.0, round(float(p[1]), 6) + 0.0))
                break
    return sorted(set(found), key=lambda c: (-c[1], c[0]))


def _picked_alignment(ctx):
    """"Align at" box: the sketch point picked there, in the axes of the profile sketch (x, y); None if none is
    picked."""
    if ctx.get("source", "library") != "sketch":
        return None
    refs = [ref for kind, ref in _pairs(ctx.params, "align_at") if kind == "vertex"]
    sr = getattr(ctx.state, "sketches", {}).get(profile_sketch(ctx.params))
    if not refs or sr is None:
        return None
    from . import features as F
    world = np.asarray(F.resolve_point(ctx.state, refs[0]), float)
    if abs(float((world - np.asarray(sr.plane.origin, float)) @ np.asarray(sr.plane.normal, float))) > 1e-4:
        _fail("The alignment point isn't on the profile's sketch plane")
    x, y = sr.plane.to_local(world)
    return float(x), float(y)


def _mirrored_profile(ctx):
    """(section, source section, tag, mirrored?): the source's section; mirrored about the Y axis if "Mirror" is
    ticked."""
    source, tag = _source_profile(ctx)
    mirrored = bool(ctx.get("mirror", False))
    prof = source
    if mirrored:
        mirror = gp_Trsf()
        mirror.SetMirror(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(1, 0, 0)))          # x → -x
        prof = source.transformed(mirror)
    return prof, source, tag, mirrored


def _alignment_xy(prof, source, tag, mirrored, how):
    """The point of an "Alignment" option, in the axes of the (mirrored) section to be placed. The tag's points and
    the corners are mirrored with the section; the nine box points are relative to the placed section (left: its
    left)."""
    if how.startswith("tag:"):                                   # one of the tag's extra alignment points
        points = tag.get("points") or []
        k = int(how[4:]) if how[4:].isdigit() else -1
        if not 0 <= k < len(points):
            _fail("That alignment point isn't in the profile's tag any more — choose another alignment")
        x, y = points[k]
        return (-x if mirrored else x), y
    if tag and not tag.get("default_points", True) and how not in ("origin", "centroid"):
        _fail("This profile's tag hides the default alignment points — use the profile origin, the centroid "
              "or one of its own alignment points")
    if how.startswith("corner:"):                                # one of the section's own corners
        corners = profile_corners(source)
        k = int(how[7:]) if how[7:].isdigit() else -1
        if not 0 <= k < len(corners):
            _fail("The profile has no such corner any more — choose another alignment")
        x, y = corners[k]
        return (-x if mirrored else x), y
    return _alignment_point(prof.faces, how)


def _alignment_offset(ctx):
    """"Offset from the alignment point": the section shifts this far from the alignment point along its own X / Y."""
    if not ctx.get("align_offset", False):
        return 0.0, 0.0
    return float(ctx.get("align_dx", 0.0) or 0.0), float(ctx.get("align_dy", 0.0) or 0.0)


def profile_angle(ctx) -> float:
    """Rotation of the section about the path (degrees). The angle is measured from the "Angle reference" direction
    — on the edges of a picked face and round a closed loop, from how each member stands there: it has no effect if
    no reference is selected."""
    return float(ctx.get("angle", 0.0) or 0.0) if ctx.get("ref") else 0.0


def make_profile(ctx) -> Profile:
    """The section from the dialog's choices: source → mirror → alignment point (+ offset) → angle."""
    prof, source, tag, mirrored = _mirrored_profile(ctx)
    picked = _picked_alignment(ctx)
    if picked is not None:                                       # point picked in the sketch: replaces the listed one
        ax, ay = (-picked[0] if mirrored else picked[0]), picked[1]
    else:
        ax, ay = _alignment_xy(prof, source, tag, mirrored, ctx.get("align", "origin") or "origin")
    dx, dy = _alignment_offset(ctx)
    move = gp_Trsf()
    move.SetTranslation(gp_Vec(dx - ax, dy - ay, 0.0))
    turn = gp_Trsf()
    turn.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), math.radians(profile_angle(ctx)))
    return prof.transformed(turn.Multiplied(move))


def _loop(wire) -> np.ndarray:
    """The wire's points in order (N x 2): the edges are laid end to end."""
    pieces = [_sample_edge(e, 24)[:, :2] for e in _edges(wire)]
    out = pieces.pop(0)
    while pieces:
        k, flip = min(((i, f) for i in range(len(pieces)) for f in (False, True)),
                      key=lambda c: float(np.linalg.norm(pieces[c[0]][-1 if c[1] else 0] - out[-1])))
        piece = pieces.pop(k)
        out = np.vstack([out, piece[::-1] if flip else piece])
    return out


def profile_picture(state, params):
    """For the section picture in the dialog, in the axes of the (mirrored, unrotated) section to be placed: {"loops":
    outer and inner outlines [N x 2], "points": [(option, name, (x, y))] — every point in the "Alignment" list, "at":
    the selected alignment point, "path": where the path passes through the section (same as "at" if there is no
    offset), "picked": whether the point was picked in the sketch}. None if the section can't be built (no profile
    selected, a size missing)."""
    ctx = _ctx(state, {"id": "", "params": params})
    try:
        prof, source, tag, mirrored = _mirrored_profile(ctx)
        corners = profile_corners(source)
    except Exception:
        return None
    sx = -1.0 if mirrored else 1.0
    points = []
    for value, label in align_options(state, params, corners):
        if value.startswith("corner:"):
            x, y = corners[int(value[7:])]
            xy = (sx * x, y)
        elif value.startswith("tag:"):
            x, y = tag["points"][int(value[4:])]
            xy = (sx * x, y)
        else:
            xy = _alignment_point(prof.faces, value)
        points.append((value, label, (float(xy[0]) + 0.0, float(xy[1]) + 0.0)))
    try:
        picked = _picked_alignment(ctx)
    except Exception:
        picked = None
    if picked is not None:
        at = (sx * picked[0], picked[1])
    else:
        how = params.get("align") or "origin"
        at = next((xy for value, _label, xy in points if value == how), None)
    try:
        dx, dy = _alignment_offset(ctx)
    except (TypeError, ValueError):                     # while an expression is being typed in the box
        dx = dy = 0.0
    loops = [_loop(w) * np.array([sx, 1.0]) for f in source.faces for w in _wires(f)]
    return {"loops": loops, "points": points, "at": at, "picked": picked is not None,
            "path": None if at is None else (at[0] - dx, at[1] - dy)}


# ---------------------------------------------------------------------------------------------------------
# Path: edges → nodes → segments
# ---------------------------------------------------------------------------------------------------------
class Edge:
    def __init__(self, shape):
        self.shape = shape
        ad = BRepAdaptor_Curve(shape)
        a, b = ad.FirstParameter(), ad.LastParameter()
        p, v = gp_Pnt(), gp_Vec()
        ad.D1(a, p, v)
        self.p0, self.t0 = _xyz(p), _unit(_xyz(v))
        ad.D1(b, p, v)
        self.p1, self.t1 = _xyz(p), _unit(_xyz(v))
        ad.D1((a + b) / 2, p, v)
        self.pm, self.tm = _xyz(p), _unit(_xyz(v))         # midpoint and its tangent
        self.length = float(GCPnts_AbscissaPoint.Length_s(ad))
        self.line = ad.GetType() == GeomAbs_Line
        self.closed = (not self.line) and float(np.linalg.norm(self.p1 - self.p0)) < NODE_TOL
        self.points = _sample_edge(shape, 24)
        self.nodes = [None, None]
        self.up = None                   # if the path came from a face, that face's outward normal (see path_ups)
        self.along = None                # if the path came from a face / part, the direction the edge must run in
        self.firm = False                # direction also holds in a closed loop (part) — else the loop rule (face)

    def ok(self):
        return self.length > NODE_TOL and self.t0 is not None and self.t1 is not None

    def key(self):
        mid = self.points[len(self.points) // 2]
        ends = sorted([tuple(np.round(self.p0, 3)), tuple(np.round(self.p1, 3))])
        return (tuple(np.round(mid, 3)), round(self.length, 3), tuple(ends))


class Segment:
    """A chain of edges that becomes one body. items: [(Edge, reversed?)], from start to end."""

    def __init__(self, idx, items, closed):
        self.idx, self.items, self.closed = idx, items, closed
        self.length = sum(e.length for e, _ in items)
        first, last = items[0], items[-1]
        self._p = [first[0].p1 if first[1] else first[0].p0, last[0].p0 if last[1] else last[0].p1]
        self._t = [self._travel(first, 0), self._travel(last, 1)]     # tangents in the direction of travel
        self.nodes = [None, None] if closed else [first[0].nodes[1 if first[1] else 0],
                                                  last[0].nodes[0 if last[1] else 1]]
        directions = [self._travel(it, 0) for it in items]
        self.straight = all(e.line for e, _ in items) and all(d @ directions[0] > COS_TANGENT for d in directions)
        self.up = next((e.up for e, _ in items if e.up is not None), None)     # outward normal of the selected face
        self.locked = False              # whether "Lock profile faces" applies to this segment
        self.x = self.y = None           # profile axes at the start
        self.plane_normal = None         # normal, if a curved segment lies in one plane
        self.ext = [0.0, 0.0]            # extensions at the ends
        self.ops = [[], []]              # cuts at the ends
        self.trim = [0.0, 0.0]           # "Limit frame ends" shortenings (for the length in the name)
        self.raw = self.raw_outer = None  # unextended body of a curved segment (with holes / filled)

    @staticmethod
    def _travel(item, end):
        e, rev = item
        if end == 0:
            return -e.t1 if rev else e.t0
        return -e.t0 if rev else e.t1

    def point(self, which):
        return self._p[which]

    def travel(self, which):
        return self._t[which]

    def inward(self, which):
        return self._t[0] if which == 0 else -self._t[1]

    def beyond(self, which):
        return -self.inward(which)

    @property
    def prism(self):
        """A straight, unlocked segment is made with a single extrusion; the others are swept."""
        return self.straight and not self.locked

    def samples(self):
        return np.vstack([e.points for e, _ in self.items])


class Network:
    """Nodes, tangent pairings and segments of the selected edges."""

    def __init__(self, shapes, merge, ups=()):
        """ups: [(edge, up, direction of travel or None, firm?)] — for edges selected as a face or a part, the
        profile's "up" and the direction the edge must run in (see path_ups)."""
        seen, self.edges = set(), []
        for s in shapes:
            e = Edge(s)
            if e.ok() and e.key() not in seen:
                seen.add(e.key())
                self.edges.append(e)
        if not self.edges:
            _fail("Select the path: sketches or sketch lines, edges, faces, parts or vertices")
        up_of = {}
        for s, n, *more in ups:                        # (edge shared by two selections: the first selected wins)
            along, firm = (list(more) + [None, False])[:2]
            up_of.setdefault(Edge(s).key(), (np.asarray(n, float), along, bool(firm)))
        for e in self.edges:
            e.up, e.along, e.firm = up_of.get(e.key(), (None, None, False))
        self.pos = []                                  # node positions
        ends_at = {}                                   # node → [(edge, end)]
        for e in self.edges:
            if e.closed:
                continue
            for end, p in ((0, e.p0), (1, e.p1)):
                node = self._node(p)
                e.nodes[end] = node
                ends_at.setdefault(node, []).append((e, end))
        partner = self._tangent_pairs(ends_at)
        self.segments = self._oriented(self._chain(partner) if merge else [
            Segment(i, [(e, False)], e.closed) for i, e in enumerate(self.edges)])
        self.ends = {n: [] for n in range(len(self.pos))}        # node → [(segment, which)]
        self.through = {n: [] for n in range(len(self.pos))}     # node → [(segment, tangent)]: those passing through
        self.pair = {}                                           # (segment index, which) → unmerged tangent mate
        owner = {}
        for seg in self.segments:
            for k, (e, rev) in enumerate(seg.items):
                owner[id(e)] = seg
                if k + 1 < len(seg.items):
                    self.through[e.nodes[0 if rev else 1]].append((seg, Segment._travel((e, rev), 1)))
            if seg.closed and len(seg.items) > 1:                # a closed chain's closing node is inside it too
                self.through[seg.items[0][0].nodes[1 if seg.items[0][1] else 0]].append((seg, seg.travel(0)))
            if not seg.closed:
                for which in (0, 1):
                    self.ends[seg.nodes[which]].append((seg, which))
        if not merge:
            def side(e, end):                          # an edge's end → (its segment, that end of the segment)
                seg = owner[id(e)]
                return seg, (1 - end if seg.items[0][1] else end)
            for a, b in partner.items():
                (sa, wa), mate = side(*a), side(*b)
                self.pair[(sa.idx, wa)] = mate

    @staticmethod
    def _oriented(segments):
        """Sorts out the segments' directions of travel. Since the profile's X = Y × direction of travel, the
        direction decides which side of the path the section falls on; the edges' own directions (as drawn, or as they
        sit in the solid) are arbitrary — of a face's four edges, two may point one way and two the other.

        - Two segments meeting end to end at a corner flow the same way (one ends there, the other starts there): the
          direction spreads along the chain from the first selected segment. The direction does not pass through
          branching nodes (three or more ends).
        - A closed loop runs anticlockwise about its "up": the profile's +X always faces the inside of the loop. Up:
          the outward normal of the selected face, otherwise the canonical normal of the loop's plane (the Y in
          set_frames).
        - An edge selected as a part (object) or a face has a known direction (Edge.along, see path_ups): it turns the
          chain that way. A direction that comes from a face is not used in a closed loop (the loop rule gives the
          same result)."""
        at = {}
        for seg in segments:
            if not seg.closed:
                for which in (0, 1):
                    at.setdefault(seg.nodes[which], []).append((seg, which))
        flip, groups = {}, []                          # segment index → reversed?; [(chain's segments, loop?)]
        ring_up = {}                                   # segment index → the "up" of the closed loop it is in
        for seed in segments:
            if seed.idx in flip:
                continue
            flip[seed.idx] = False
            group, queue, ring = [seed], [] if seed.closed else [seed], True
            while queue:
                seg = queue.pop()
                for which in (0, 1):
                    ends = at[seg.nodes[which]]
                    if len(ends) == 2 and ends[0][0] is seg and ends[1][0] is seg:
                        continue                       # a single segment closing on itself
                    other = next(((s, w) for s, w in ends if s is not seg), None) if len(ends) == 2 else None
                    if other is None:
                        ring = False                   # free end or branch
                    elif other[0].idx not in flip:     # the other must join by its opposite end
                        flip[other[0].idx] = (which != other[1]) == flip[seg.idx]
                        group.append(other[0])
                        queue.append(other[0])
            groups.append((group, ring))
        for group, ring in groups:
            lead = next(((s, e, rev) for s in group for e, rev in s.items
                         if e.along is not None and (e.firm or not ring)), None)
            if lead is not None:                       # part / face edge: its direction decides the adjacent faces
                s, e, rev = lead
                if ((e.tm @ e.along < 0) != rev) != flip[s.idx]:
                    for s in group:
                        flip[s.idx] = not flip[s.idx]
                continue
            if not ring:
                continue
            up = next((s.up for s in group if s.up is not None), None)
            if up is None:
                up = _fit_plane(np.vstack([s.samples() for s in group]))
            if up is None:
                continue                               # non-planar loop: keeps the first segment's direction
            for s in group:
                ring_up[s.idx] = up
            centre, turn = np.vstack([s.samples() for s in group]).mean(axis=0), 0.0
            for s in group:
                pts = np.vstack([e.points[::-1] if rev else e.points for e, rev in s.items]) - centre
                swept = float(np.cross(pts[:-1], pts[1:]).sum(axis=0) @ up)
                turn += -swept if flip[s.idx] else swept
            if turn < -1e-9:                           # clockwise: all are reversed
                for s in group:
                    flip[s.idx] = not flip[s.idx]
        out = [Segment(s.idx, [(e, not rev) for e, rev in reversed(s.items)], s.closed) if flip[s.idx] else s
               for s in segments]
        for s in out:
            s.ring_up = ring_up.get(s.idx)
        return out

    def _node(self, p):
        for i, q in enumerate(self.pos):
            if np.linalg.norm(q - p) < NODE_TOL:
                return i
        self.pos.append(np.asarray(p, float))
        return len(self.pos) - 1

    @staticmethod
    def _inward(e, end):
        return e.t0 if end == 0 else -e.t1

    def _tangent_pairs(self, ends_at):
        """The pair of ends at each node that continue each other tangentially: {(edge, end): (edge, end)}, both ways.

        Only one member can pass through a node unbroken. If a node has more than one tangent pair (an X joint where
        two members cross), the pair of the edge selected first passes through; the others end at that node and butt
        against the one passing through."""
        order = {id(e): i for i, e in enumerate(self.edges)}
        partner = {}
        for ends in ends_at.values():
            cands = []
            for i in range(len(ends)):
                for j in range(i + 1, len(ends)):
                    if ends[i][0] is ends[j][0]:
                        continue
                    align = -float(self._inward(*ends[i]) @ self._inward(*ends[j]))
                    if align > COS_TANGENT:
                        first = sorted((order[id(ends[i][0])], order[id(ends[j][0])]))
                        cands.append((first, -align, i, j))
            if cands:
                _first, _a, i, j = min(cands)
                partner[ends[i]] = ends[j]
                partner[ends[j]] = ends[i]
        return partner

    def _chain(self, partner):
        segments, done = [], set()
        for start in self.edges:
            if id(start) in done:
                continue
            if start.closed:
                done.add(id(start))
                segments.append(Segment(len(segments), [(start, False)], True))
                continue
            # walk back to the start of the chain (in a closed chain we come back to the edge we started from)
            e, rev, closed = start, False, False
            while True:
                prev = partner.get((e, 1 if rev else 0))
                if prev is None:
                    break
                e, rev = prev[0], prev[1] == 0          # forward if we joined the previous edge at its end 1
                if e is start:
                    closed = True
                    break
            if closed:
                e, rev = start, False
            items = []
            while id(e) not in done:
                done.add(id(e))
                items.append((e, rev))
                nxt = partner.get((e, 0 if rev else 1))
                if nxt is None:
                    break
                e, rev = nxt[0], nxt[1] == 1            # forward if we entered the next edge at its end 0
            segments.append(Segment(len(segments), items, closed))
        return segments

    def nearest_node(self, p, tol=0.05):
        best, best_d = None, tol
        for i, q in enumerate(self.pos):
            d = float(np.linalg.norm(q - np.asarray(p, float)))
            if d <= best_d:
                best, best_d = i, d
        return best


def _edges_at_vertex(ctx, ref):
    """The edges touching a selected vertex (a sketch point or a part vertex)."""
    state = getattr(ctx, "state", None)
    if state is None or not isinstance(ref, dict):
        return []
    from freeshape import features as F
    out = []
    if ref.get("kind") == "sketch_point":
        sr = state.sketches.get(ref.get("sketch"))
        if sr is None:
            return []
        for eid, ent in sr.sketch.entities.items():
            if ent.get("construction"):
                continue
            if ent.get("type") in ("line", "arc", "ellipse_arc"):
                ends = (ent.get("p1"), ent.get("p2"))
            elif ent.get("type") == "spline" and not ent.get("closed") and len(ent.get("pts", [])) >= 2:
                ends = (ent["pts"][0], ent["pts"][-1])
            else:
                continue
            if ref.get("point") in ends:
                kind, shape = F.resolve_sketch_curve(state, {"sketch": ref["sketch"], "entity": eid})
                if kind == "edge":
                    out += _edges(shape)
        return out
    pos = np.asarray(F.resolve_point(state, ref), float)
    parts = [state.parts[ref["part"]]] if ref.get("part") in state.parts else list(state.parts.values())
    for part in parts:
        for e in fs.edges(part.shape):
            pts = _sample_edge(e, 1)
            if min(np.linalg.norm(pts[0] - pos), np.linalg.norm(pts[-1] - pos)) < NODE_TOL:
                out.append(e)
    return out


def _outline_edges(shape):
    """The edges of a face or solid that can serve as a path: the boundary edges of each face. Seam edges (the line
    where a cylinder closes on itself) and degenerate edges (the pole of a sphere) don't count as edges."""
    out = []
    for face in _faces(shape):
        for e in _edges(face):
            if BRep_Tool.Degenerated_s(e) or BRep_Tool.IsClosed_s(e, face):
                continue
            if not any(e.IsSame(o) for o in out):
                out.append(e)
    return out or [e for e in _edges(shape) if not BRep_Tool.Degenerated_s(e)]    # (wire body: it has no faces)


def item_edges(state, kind, ref):
    """The edges of one selection in the path box: an edge is itself; for a face and a part (object) their edges are
    used, and for a sketch selected as a whole its (non-construction) curves."""
    from . import features as F
    from . import kernel as K
    if kind == "sketch":
        sr = state.sketches.get(ref)
        if sr is None:
            _fail("A sketch picked for the path is missing")
        return [e for shape in K.make_sketch_edges(sr.plane, sr.sketch.curves()) for e in _edges(shape)]
    if kind == "edge":
        return [F.resolve(state, ref, "edge")[1]]
    if kind == "edges":
        return [F.resolve(state, r, "edge")[1] for r in ref]
    if kind == "face":
        return _outline_edges(F.resolve(state, ref, "face")[1])
    if kind == "part":
        if ref not in state.parts:
            _fail("A part picked for the path is missing")
        return _outline_edges(state.parts[ref].shape)
    return []


def path_edges(ctx):
    """Path edges from everything in the selection box, in selection order: sketch curves, part edges, the edges of
    selected faces, parts and sketches, and the edges touching selected vertices. (If the same edge comes twice — two
    adjacent faces — Network uses it once.)"""
    state = getattr(ctx, "state", None)
    if state is None:                                  # (context without a state: ready-made edges only)
        return list(ctx.edges("path"))
    shapes = []
    for kind, ref in (tuple(it) for it in ctx.get("path") or []):
        if kind == "vertex":
            shapes += _edges_at_vertex(ctx, ref)
        else:
            shapes += item_edges(state, kind, ref)
    return shapes


def path_parts(params) -> set:
    """Ids of the parts the path sits on: those selected as parts, plus the parts of the selected faces, edges and
    vertices. (While Frame is open these are drawn transparent, so that the members seated inside them show.)"""
    out = set()
    for kind, ref in (tuple(it) for it in params.get("path") or []):
        if kind == "part":
            out.add(ref)
        else:
            out |= {r.get("part") for r in (ref if kind == "edges" else [ref]) if isinstance(r, dict)}
    return {pid for pid in out if isinstance(pid, str)}


def _into_face(face, point, tangent, normal):
    """At a point on the face's boundary, the unit direction in the face's plane, perpendicular to the edge, that
    points into the face (None if not found): of the nearby points on either side, the side whose point is on the
    face."""
    side = _unit(np.cross(normal, tangent))
    if side is None:
        return None
    for step in (1e-2, 1e-3, 1e-1):
        inside = [BRepClass_FaceClassifier(face, gp_Pnt(*(point + sign * step * side)), 1e-7).State() == TopAbs_IN
                  for sign in (1.0, -1.0)]
        if inside[0] != inside[1]:
            return side if inside[0] else -side
    return None


def _shape_hash(shape) -> int:
    try:
        return hash(shape)
    except TypeError:                                  # (old OCP: no __hash__)
        return shape.HashCode(2147483647)


def _part_ups(shape, reference):
    """[(edge, up, direction of travel)] for the edges of a path selected as a part (object). Two faces meet at each
    edge; the section's axes face the outward normals of these faces (inside: the side where the part's centre of mass
    is): +Y out of one that is flat, +X out of the other. So a section whose corner sits on the edge stays on the same
    side with respect to both faces: the bottom-left corner seats them all outside the part, the top-right corner
    inside. Y's face: if an angle reference is given, the one whose normal is closest to it; otherwise (or on a tie)
    the one facing most up/down (Z), then the Y, then the X direction. The direction of travel is chosen so that the
    section's X (Y × direction) faces out of the other face — also when Y comes from the reference. In a part that is
    not a solid (a surface) the faces' orientations are arbitrary: the normals are turned outwards from the centre of
    mass."""
    centre = None
    if not _solids(shape):
        centre = np.vstack([_sample_edge(e, 8) for e in _edges(shape)]).mean(axis=0)
    owners = {}                                        # edge → [(the edge itself, face)]: faces meeting at the edge
    for face in _faces(shape):
        for e in _edges(face):
            owners.setdefault(_shape_hash(e), []).append((e, face))
    out = []
    for e in _outline_edges(shape):
        edge = Edge(e)
        if edge.tm is None:
            continue
        faces = []                                     # [(face, outward normal at the edge's midpoint, flat?)]
        for o, face in owners.get(_shape_hash(e), []):
            hit = _surface_normal([face], edge.pm) if o.IsSame(e) else None
            if hit is not None:
                n = hit[0]
                if centre is not None and n @ (edge.pm - centre) < 0:
                    n = -n
                faces.append((face, n, _is_flat(face)))
        flat = [item for item in faces if item[2]]
        if not flat:
            continue

        def rank(item):
            n = item[1]
            towards = round(abs(float(n @ reference)), 6) if reference is not None else 0.0
            return (towards, round(abs(float(n[2])), 6), round(abs(float(n[1])), 6), round(abs(float(n[0])), 6))

        face, normal, _flat = max(flat, key=rank)
        y = normal
        if reference is not None:                      # (set_frames: the reference is Y unless parallel to the edge)
            across = reference - (reference @ edge.tm) * edge.tm
            if np.linalg.norm(across) > 1e-6:
                y = across
        x = np.cross(y, edge.tm)                       # the section's X if the edge runs in its own direction
        outward = next((n for f, n, _f in faces if f is not face and abs(float(x @ n)) > 1e-6), None)
        if outward is None:                            # no other face, or tangent: outwards from inside Y's face
            side = _into_face(face, edge.pm, edge.tm, normal)
            outward = -side if side is not None else None
        along = None if outward is None else (edge.tm if x @ outward > 0 else -edge.tm)
        out.append((e, normal, along, True))
    return out


def _face_ups(face):
    """[(edge, up, direction of travel)] for the edges of a path selected as a face: +Y out of the face, +X into the
    face. (In a closed loop on its own the loop rule gives the direction — see Network._oriented; this direction is
    used when adjacent faces are selected together, where three edges meet at the corners and no loop is left.)"""
    normal = _face_point_normal(face)[1]
    out = []
    for e in _outline_edges(face):
        edge = Edge(e)
        side = _into_face(face, edge.pm, edge.tm, normal) if edge.tm is not None else None
        along = None if side is None else (edge.tm if np.cross(normal, edge.tm) @ side > 0 else -edge.tm)
        out.append((e, normal, along, False))
    return out


def path_ups(ctx, reference=None):
    """The profile's orientation for the edges of path items selected as a face or a part: [(edge, up, direction of
    travel or None, firm?)]. When a flat face is selected the profile's Y faces out of that face (on two opposite
    faces the frames mirror each other); no direction is given on curved faces ("Lock profile faces" is for that).
    When a part is selected each edge is oriented by its two adjacent faces (see _part_ups); reference: the direction
    of the angle reference. A "firm" direction (part) also holds in a closed loop; one that is not firm (face) gives
    way to the loop rule."""
    state = getattr(ctx, "state", None)
    if state is None:
        return []
    from . import features as F
    out = []
    for kind, ref in (tuple(it) for it in ctx.get("path") or []):
        if kind == "part":
            if ref in state.parts:                     # (path_edges reports a missing part)
                out += _part_ups(state.parts[ref].shape, reference)
            continue
        if kind != "face":
            continue
        try:
            face = _cast("Face", F.resolve(state, ref, "face")[1])
        except Exception:                              # (path_edges reports a missing face)
            continue
        if _is_flat(face):
            out += _face_ups(face)
    return out


# ---------------------------------------------------------------------------------------------------------
# Seating the profile on the path
# ---------------------------------------------------------------------------------------------------------
def _place(shape, origin, tangent, x):
    """Moves the section in the XY plane onto the path: origin → origin, Z → tangent, X → x."""
    trsf = gp_Trsf()
    trsf.SetDisplacement(gp_Ax3(), gp_Ax3(_pnt(origin), _dir(tangent), _dir(x)))
    return _transformed(shape, trsf)


def _surface_normal(faces, point):
    """Outward normal, at the point, of the face nearest to it: (normal, distance)."""
    best = None
    for f in faces:
        proj = GeomAPI_ProjectPointOnSurf(_pnt(point), BRep_Tool.Surface_s(f))
        if proj.NbPoints() < 1:
            continue
        u, v = proj.LowerDistanceParameters()
        props = BRepLProp_SLProps(BRepAdaptor_Surface(f), u, v, 1, 1e-6)
        if not props.IsNormalDefined():
            continue
        n = _xyz(props.Normal())
        if f.Orientation() == TopAbs_REVERSED:
            n = -n
        if best is None or proj.LowerDistance() < best[1]:
            best = (n, float(proj.LowerDistance()))
    return best


def _on_faces(seg, faces):
    return all((hit := _surface_normal(faces, p)) is not None and hit[1] < 1e-3 for p in seg.samples())


def set_frames(net, reference, lock_faces):
    """Sets each segment's profile axes (x, y) at its start. The profile's Y axis faces: the surface normal on a
    locked segment; out of the face if the path is the edges of a picked face, and along the loop's "up" in a closed
    loop (the angle reference doesn't change how these stand: it only lets the angle turn them); the angle reference
    if one is given (a member that runs along it: as its neighbour, turned round the corner — see _carry_reference);
    the normal of the plane if the path lies in one plane; otherwise the segment's own plane or the plane of the
    corner it makes with its neighbour; failing all of these, world Z."""
    plane = None if reference is not None else _fit_plane(np.vstack([e.points for e in net.edges]))
    for seg in net.segments:
        t = seg.travel(0)
        seg.plane_normal = None if seg.straight else _fit_plane(seg.samples())
        seg.locked = bool(lock_faces) and _on_faces(seg, lock_faces)
        ups = []
        if seg.locked:
            ups.append(_surface_normal(lock_faces, seg.point(0))[0])
        # on the edges of a picked face, and round a closed loop, the members stand by the face or the loop — one
        # direction can't be the same thing to all of them — and the angle turns each from there; elsewhere (and on
        # the edges of a picked part, whose faces the reference chooses between) the reference comes first
        firm = any(e.firm for e, _rev in seg.items)
        own = seg.up if seg.up is not None and not firm else getattr(seg, "ring_up", None)
        ups += [up for up in ((own, reference, seg.up, plane) if own is not None else (reference, seg.up, plane))
                if up is not None]
        if seg.plane_normal is not None:
            ups.append(seg.plane_normal)
        if seg.straight and not seg.closed:
            for which in (0, 1):                       # plane of the corner made with the neighbouring segment
                node = seg.nodes[which]
                others = [s.inward(w) for s, w in net.ends[node] if s is not seg]
                others += [d for s, d in net.through[node] if s is not seg]
                for d in others:
                    n = _unit(np.cross(t, d))
                    if n is not None:
                        ups.append(_canonical(n))
                        break
        ups += [WORLD_Z, WORLD_Y, WORLD_X]
        seg.referred = False                           # does its Y come from the angle reference?
        for up in ups:
            y = _unit(up - (up @ t) * t)
            if y is not None and np.linalg.norm(up - (up @ t) * t) > 1e-6:
                seg.y, seg.referred = y, up is reference
                break
        seg.x = np.cross(seg.y, t)
    if reference is not None:
        _carry_reference(net)


def _turned(v, a, b):
    """v, turned the way that takes the direction a onto b (the shortest turn); None if they are opposite."""
    axis, c = np.cross(a, b), float(a @ b)
    s = float(np.linalg.norm(axis))
    if s < 1e-9:
        return v if c > 0 else None
    k = axis / s
    return v * c + np.cross(k, v) * s + k * float(k @ v) * (1.0 - c)


def _carry_reference(net):
    """A straight member that runs along the angle reference can't face it. It takes the reference from a straight
    neighbour that does, turned round the corner between them with the path — so the members of a path all stand the
    same way to it, whichever of them the reference lies along. (Not on the edges of a picked face or part: there
    the faces say how a member stands.)"""
    waiting = [seg for seg in net.segments
               if not seg.referred and not seg.locked and seg.up is None and seg.straight and not seg.closed]
    while waiting:
        left = []
        for seg in waiting:
            y = None
            for which in (0, 1):
                for other, end in net.ends[seg.nodes[which]]:
                    if other is seg or not other.referred or not other.straight or y is not None:
                        continue
                    y = _turned(other.y, -other.inward(end), seg.inward(which))
            if y is None:
                left.append(seg)
                continue
            t = seg.travel(0)
            seg.y, seg.referred = _unit(y - (y @ t) * t), True
            seg.x = np.cross(seg.y, t)
        if len(left) == len(waiting):
            break
        waiting = left


# ---------------------------------------------------------------------------------------------------------
# Bodies
# ---------------------------------------------------------------------------------------------------------
def _spine(seg):
    mk = BRepBuilderAPI_MakeWire()
    for e, _rev in seg.items:
        mk.Add(e.shape)
        if not mk.IsDone():
            _fail("The path's curves don't join up end to end")
    return mk.Wire()


def _pipe(spine, wire, seg, support):
    mk = BRepOffsetAPI_MakePipeShell(spine)
    if seg.locked:
        if not mk.SetMode(support):
            _fail("Couldn't lock the profile to those faces — the path should lie on them")
    elif seg.plane_normal is not None:
        mk.SetMode(_dir(seg.plane_normal))       # planar path: profile keeps its orientation to the plane
    else:
        mk.SetMode(False)                        # corrected Frenet: keeps the profile perpendicular on a space curve
    mk.Add(wire, False, False)
    try:
        mk.Build()
        ok = mk.IsDone() and mk.MakeSolid()
    except Exception:
        ok = False
    if not ok:
        _fail("Sweep failed — the path may be too tight for the profile")
    solid = mk.Shape()
    return solid.Reversed() if _volume(solid) < 0 else solid


def sweep_raw(seg, prof, support):
    """Unextended body of a curved (or locked) segment: seg.raw (with holes) and seg.raw_outer (filled)."""
    spine = _spine(seg)
    full, filled = [], []
    for face in prof.faces:
        placed = _cast("Face", _place(face, seg.point(0), seg.travel(0), seg.x))
        outer_wire = BRepTools.OuterWire_s(placed)
        outer = _pipe(spine, outer_wire, seg, support)
        body = outer
        for w in _wires(placed):
            if not w.IsSame(outer_wire):
                body = fs.subtract(body, _pipe(spine, w, seg, support))
        filled.append(outer)
        full.append(body)
    seg.raw, seg.raw_outer = _union(full), _union(filled)
    if not _solids(seg.raw):
        _fail("Sweep didn't make a solid — the path may be too tight for the profile")


def _cap_faces(solid, point, tangent):
    """The flat cap faces at one end of a swept body."""
    out = []
    for f in _faces(solid):
        ad = BRepAdaptor_Surface(f)
        if ad.GetType() != GeomAbs_Plane:
            continue
        pln = ad.Plane()
        n, o = _xyz(pln.Axis().Direction()), _xyz(pln.Location())
        if abs(abs(float(n @ tangent)) - 1.0) < 1e-5 and abs(float((o - point) @ n)) < 1e-3:
            out.append(f)
    return out


def end_outline(seg, which, prof):
    """Outline of the section at one end of the segment, as 3D points relative to the end point."""
    if seg.prism:
        return prof.points[:, :1] * seg.x + prof.points[:, 1:] * seg.y
    caps = _cap_faces(seg.raw_outer, seg.point(which), seg.travel(which))
    if not caps:
        return prof.points[:, :1] * seg.x + prof.points[:, 1:] * seg.y
    return np.vstack([_sample_wire(BRepTools.OuterWire_s(f)) for f in caps]) - seg.point(which)


def through_outline(seg, point, tangent, prof):
    """Outline of the section, at a node, of a segment passing through it (relative to the node)."""
    if seg.prism:
        return prof.points[:, :1] * seg.x + prof.points[:, 1:] * seg.y
    sec = BRepAlgoAPI_Section(seg.raw_outer, gp_Pln(_pnt(point), _dir(tangent)), False)
    sec.Build()
    pts = [_sample_edge(e) for e in _edges(sec.Shape())] if sec.IsDone() else []
    if pts:
        pts = np.vstack(pts) - point
        pts = pts[np.linalg.norm(pts, axis=1) <= prof.radius * 1.01 + 1e-3]
    if len(pts) == 0:                                  # no section could be taken: a rough circle matching the radius
        a = _unit(np.cross(tangent, WORLD_Z)) if abs(tangent @ WORLD_Z) < 0.9 else _unit(np.cross(tangent, WORLD_X))
        b = np.cross(tangent, a)
        ang = np.linspace(0, 2 * math.pi, 24, endpoint=False)
        pts = prof.radius * (np.cos(ang)[:, None] * a + np.sin(ang)[:, None] * b)
    return pts


def extended_body(seg, prof, filled=False):
    """The segment's body including the extensions at its ends (filled: solid outer outline — the coping tool)."""
    faces = prof.outer if filled else prof.faces
    if seg.prism:
        t = seg.travel(0)
        start = seg.point(0) - t * seg.ext[0]
        length = seg.length + seg.ext[0] + seg.ext[1]
        if length <= NODE_TOL:
            _fail("A segment is too short for its corners")
        return _union([_prism(_place(f, start, t, seg.x), t * length) for f in faces])
    body = seg.raw_outer if filled else seg.raw
    if seg.closed:
        return body
    extra = []
    for which in (0, 1):
        if seg.ext[which] > 1e-9:
            for cap in _cap_faces(body, seg.point(which), seg.travel(which)):
                extra.append(_prism(cap, seg.beyond(which) * seg.ext[which]))
    return _union([body] + extra) if extra else body


def _block(point, normal, size):
    """Cutting box covering the `normal` side of the plane (only near the node)."""
    n = _unit(normal)
    x = _unit(np.cross(n, WORLD_Z)) if abs(n @ WORLD_Z) < 0.9 else _unit(np.cross(n, WORLD_X))
    y = np.cross(n, x)
    corner = np.asarray(point, float) - size * x - size * y
    return BRepPrimAPI_MakeBox(gp_Ax2(_pnt(corner), _dir(n), _dir(x)), 2 * size, 2 * size, size).Shape()


# ---------------------------------------------------------------------------------------------------------
# Corners
# ---------------------------------------------------------------------------------------------------------
def plane_cut(seg, which, outline, point, normal, reach=0.0):
    """Cuts the end with a plane: the `normal` side is discarded. Also works out the extension needed for the end to
    reach the plane everywhere. outline: the section points at the end (relative to the end point). False if it can't
    be cut."""
    u, c = seg.inward(which), seg.point(which)
    slope = float(u @ normal)
    if slope > -1e-6:                                # plane parallel to the segment or on the wrong side
        return False
    # the fibre through point q of the section is c + q + s·u; it meets the plane at s = ((point - c - q)·n) / (u·n)
    need = -(((np.asarray(point, float) - c) - outline) @ normal) / slope
    seg.ext[which] = max(seg.ext[which], float(need.max()), 0.0)
    seg.trim[which] = min(seg.trim[which], float(need.max()))
    radius = float(np.linalg.norm(outline, axis=1).max())
    size = 2.0 * (float(np.abs(need).max()) + radius + reach) + 1.0
    seg.ops[which].append(("plane", np.asarray(point, float), np.asarray(normal, float), size))
    return True


def _butt(seg, which, outline, axis, other_outline, tools, coped):
    """Butts the end against the face of the member along `axis` (coped: runs it in as far as the member's middle and
    copes it to the member's outline)."""
    u = seg.inward(which)
    m = _unit(u - (u @ axis) * axis)                 # perpendicular to the member, towards this segment
    if m is None or float(u @ m) < math.sin(MIN_CORNER):
        return None
    depth = other_outline @ m
    d = float((depth.max() + depth.min()) / 2) if coped else float(depth.max())
    reach = float(np.linalg.norm(other_outline, axis=1).max())
    if not plane_cut(seg, which, outline, seg.point(which) + m * d, -m, reach):
        return None
    if coped:
        seg.ops[which] += [("cope", t) for t in tools]
    return m, d


def _through(seg, which, outline, other, other_which, other_outline, coped):
    """This end passes through the corner: it extends far enough to cover the footprint of the member butting against
    it."""
    a, e = seg.inward(which), seg.beyond(which)
    ub = other.inward(other_which)
    m = _unit(ub - (ub @ a) * a)
    if m is None or float(ub @ m) < math.sin(MIN_CORNER):
        return
    depth = outline @ m
    d = float((depth.max() + depth.min()) / 2) if coped else float(depth.max())
    s = (d - other_outline @ m) / float(ub @ m)
    reach = (other_outline + s[:, None] * ub) @ e
    seg.ext[which] = max(seg.ext[which], float(reach.max()), 0.0)


def make_corners(net, prof, corner_of, flip_of):
    """Works out the extensions and cuts of the ends at each node."""
    outlines = {}

    def outline(seg, which):
        key = (seg.idx, which)
        if key not in outlines:
            outlines[key] = end_outline(seg, which, prof)
        return outlines[key]

    for node, pos in enumerate(net.pos):
        ctype, flip = corner_of(node), flip_of(node)
        if ctype == "none":
            continue
        # directions passing unbroken through the node: the inside of a merged segment, or an unmerged tangent pair
        lines, in_line = [], set()
        for seg, tangent in net.through[node]:
            lines.append((tangent, through_outline(seg, pos, tangent, prof), [seg]))
        for seg, which in net.ends[node]:
            mate = net.pair.get((seg.idx, which))
            if mate is not None and (seg.idx, which) not in in_line:
                in_line |= {(seg.idx, which), (mate[0].idx, mate[1])}
                lines.append((seg.inward(which), outline(seg, which), [seg, mate[0]]))
        plain = [(s, w) for s, w in net.ends[node] if (s.idx, w) not in in_line]
        for seg, which in plain:
            for axis, other_outline, tools in lines:           # always butts against a member passing through
                _butt(seg, which, outline(seg, which), axis, other_outline, tools, ctype == "coped")
            for other, other_which in plain:
                if other is seg and other_which == which:
                    continue
                u, uo = seg.inward(which), other.inward(other_which)
                angle_between = math.acos(max(-1.0, min(1.0, float(u @ uo))))
                if angle_between < MIN_CORNER:
                    continue
                if ctype == "miter":
                    n = _unit(uo - u)                           # bisector plane; the other member is on the n side
                    plane_cut(seg, which, outline(seg, which), seg.point(which), n)
                    continue
                first = (seg.idx, which) < (other.idx, other_which)
                if first != flip:                               # first selected passes through; "flip" reverses
                    _through(seg, which, outline(seg, which), other, other_which, outline(other, other_which),
                             ctype == "coped")
                else:
                    _butt(seg, which, outline(seg, which), uo, outline(other, other_which), [other],
                          ctype == "coped")


# ---------------------------------------------------------------------------------------------------------
# End limits ("Limit frame ends")
# ---------------------------------------------------------------------------------------------------------
def _free_ends(net):
    """Ends that touch no other member, in selection order."""
    out = []
    for seg in net.segments:
        if seg.closed:
            continue
        for which in (0, 1):
            node = seg.nodes[which]
            if len(net.ends[node]) == 1 and not net.through[node]:
                out.append((seg, which))
    return out


def _limit_target(ctx, key):
    """The limit selection: ("plane", point, normal) or ("solid", shape); None if nothing is selected."""
    pl = ctx.plane(key, None)
    if pl is not None:
        return "plane", np.asarray(pl.origin, float), np.asarray(pl.normal, float)
    for face in ctx.faces(key):
        ad = BRepAdaptor_Surface(face)
        if ad.GetType() == GeomAbs_Plane:
            pln = ad.Plane()
            return "plane", _xyz(pln.Location()), _xyz(pln.Axis().Direction())
        for part in ctx.parts():                     # curved face: up to the part it belongs to
            if any(face.IsSame(f) for f in fs.faces(part.shape)):
                return "solid", part.shape
        _fail("The limit face doesn't belong to a part")
    parts = ctx.parts(key)
    if parts:
        return "solid", parts[0].shape
    return None


def limit_end(seg, which, target, prof, label):
    outline = end_outline(seg, which, prof)
    c, e = seg.point(which), seg.beyond(which)
    if target[0] == "plane":
        _kind, origin, normal = target
        side = float(e @ normal)
        if abs(side) < 1e-6:
            _fail(f"The {label} limit is parallel to the segment it should trim")
        n = normal if side > 0 else -normal          # side to discard: beyond the end
        hit = c + e * (float((origin - c) @ n) / float(e @ n))
        if not plane_cut(seg, which, outline, hit, n):
            _fail(f"The {label} limit can't trim that segment")
        return
    shape = target[1]
    caster, far = BRepIntCurveSurface_Inter(), 0.0
    caster.Init(shape, gp_Lin(_pnt(c), _dir(e)), 1e-7)
    while caster.More():                              # farthest point where the axis pierces the target (forwards)
        far = max(far, float(caster.W()))
        caster.Next()
    seg.ext[which] = max(seg.ext[which], float(far))
    seg.ops[which].append(("solid", shape))


# ---------------------------------------------------------------------------------------------------------
# Feature
# ---------------------------------------------------------------------------------------------------------
def _reference_direction(ctx):
    """"Angle reference": the direction the profile's Y axis will face (an edge / axis, or the normal of a plane)."""
    if not ctx.get("ref"):
        return None
    pl = ctx.plane("ref", None)
    if pl is not None:
        return _unit(pl.normal)
    axis = ctx.axis("ref", None)
    return _unit(axis[1]) if axis is not None else None


def _corner_rules(ctx, net):
    default, flip = ctx.get("corner", "miter"), bool(ctx.get("flip", False))
    kinds, flipped = {}, set()
    if ctx.get("overrides", False):
        for ctype in ("miter", "butt", "coped", "none"):
            for p in ctx.points("ov_" + ctype):
                node = net.nearest_node(p)
                if node is None:
                    _fail("A corner override isn't at a corner of the path")
                if kinds.get(node, ctype) != ctype:
                    _fail("A corner has two override types: remove it from one of the boxes")
                kinds[node] = ctype
        for p in ctx.points("ov_flip"):
            node = net.nearest_node(p)
            if node is not None:
                flipped.add(node)
    return (lambda node: kinds.get(node, default)), (lambda node: flip != (node in flipped))


def _cut_angle(seg, which) -> float:
    """Angle of the cut at the end relative to a square cut (degrees): a miter is 45, a square cut 0."""
    u, best = seg.inward(which), 0.0
    for op in seg.ops[which]:
        if op[0] == "plane":
            c = min(1.0, abs(float(_unit(op[2]) @ u)))
            best = max(best, math.degrees(math.acos(c)))
    return best


def frame_bodies(ctx):
    """[{"solid": body, "record": record}]: one member for each segment along the selected path."""
    prof = make_profile(ctx)
    reference = _reference_direction(ctx)
    net = Network(path_edges(ctx), bool(ctx.get("merge", True)), path_ups(ctx, reference))
    lock_faces = ctx.faces("lock_faces") if ctx.get("lock", False) else []
    if ctx.get("lock", False) and not lock_faces:
        _fail("Select the faces to keep the profile normal to")
    support = _compound(lock_faces) if lock_faces else None
    set_frames(net, reference, lock_faces)
    for seg in net.segments:
        if not seg.prism:
            sweep_raw(seg, prof, support)
    make_corners(net, prof, *_corner_rules(ctx, net))
    if ctx.get("limit", False):
        free = _free_ends(net)
        for key, label, pick in (("limit_start", "start", 0), ("limit_end", "end", -1)):
            target = _limit_target(ctx, key)
            if target is None:
                continue
            if not free or (pick == -1 and len(free) < 2):
                _fail("The path has no open end to limit")
            limit_end(*free[pick], target, prof, label)

    cope_tools = {}

    def cope_tool(seg):
        if seg.idx not in cope_tools:
            cope_tools[seg.idx] = extended_body(seg, prof, filled=True)
        return cope_tools[seg.idx]

    out = []
    for seg in net.segments:
        body = extended_body(seg, prof)
        tools = []
        for which in (0, 1):
            for op in seg.ops[which]:
                if op[0] == "plane":
                    tools.append(_block(op[1], op[2], op[3]))
                elif op[0] == "cope":
                    tools.append(cope_tool(op[1]))
                else:
                    tools.append(op[1])
        if tools:
            body = fs.subtract(body, *tools)
        solid = _main_solid(body)
        if solid is None or abs(_volume(solid)) < 1e-9:
            _fail("A segment is cut away completely by its corners or limits")
        axis = None
        if seg.prism:
            origin, d = seg.point(0), seg.travel(0)
            lo, hi = _span(solid, origin, d)
            length, axis = hi - lo, _line(origin + d * lo, origin + d * hi)
        else:
            length = seg.length + sum(seg.ext[w] if seg.ext[w] > 0 else min(seg.trim[w], 0.0) for w in (0, 1))

        def outer(seg=seg, tools=tools):                 # filled outer body: Frame trim's cutting tool
            filled = extended_body(seg, prof, filled=True)
            return _main_solid(fs.subtract(filled, *tools) if tools else filled)

        out.append({"solid": solid, "record": {
            "kind": "segment", "profile": prof.label, "standard": prof.standard, "description": prof.description,
            "columns": dict(prof.columns), "length": float(length),
            "angles": [_cut_angle(seg, 0), _cut_angle(seg, 1)], "axis": axis, "outer": _Lazy(outer)}})
    return out


# ---------------------------------------------------------------------------------------------------------
# Records: a frame part's profile, length, end angles and axis (state.frames[part id])
# ---------------------------------------------------------------------------------------------------------
class _Lazy:
    """A shape computed once when needed (for costly intermediates such as the filled outer body)."""

    def __init__(self, make):
        self._make, self._value = make, None

    def __call__(self):
        if self._make is not None:
            try:
                self._value = self._make()
            except Exception:
                self._value = None
            self._make = None
        return self._value


def _line(a, b):
    return BRepBuilderAPI_MakeEdge(_pnt(a), _pnt(b)).Edge()


def _span(shape, origin, d):
    """The range (low, high) the shape covers along the direction `d` through `origin`."""
    trsf = gp_Trsf()
    trsf.SetTransformation(gp_Ax3(_pnt(origin), _dir(d)))         # origin → 0, d → local Z
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(_transformed(shape, trsf), box, False, False)
    return float(box.CornerMin().Z()), float(box.CornerMax().Z())


def _bounds(shape):
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, box, False, False)
    return _xyz(box.CornerMin()), _xyz(box.CornerMax())


def _apart(a, b, gap=1e-6):
    """Are the two shapes' bounding boxes clear of each other?"""
    (alo, ahi), (blo, bhi) = _bounds(a), _bounds(b)
    return bool(np.any(alo > bhi + gap) or np.any(blo > ahi + gap))


def _distance(point, shape) -> float:
    d = BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(_pnt(point)).Vertex(), shape)
    return float(d.Value()) if d.IsDone() else float("inf")


def axis_of(rec):
    """The record's axis: (start point, direction, length); None for curved members."""
    edge = (rec or {}).get("axis")
    if edge is None:
        return None
    pts = _sample_edge(edge, 1)
    d = _unit(pts[-1] - pts[0])
    return None if d is None else (pts[0], d, float(np.linalg.norm(pts[-1] - pts[0])))


def part_name(rec) -> str:
    """The part's automatic name: profile and cut length (in the document's unit); for a gusset or a cap, its
    description."""
    if rec.get("kind") == "segment" and rec.get("length") is not None:
        from . import units as U
        return f"{rec['profile']} - {U.length(rec['length'], 1)}"
    return rec.get("description") or rec.get("profile") or "Frame"


def _add(state, fid, solid, rec, color=None):
    """A new frame part (and its record); returns the part id."""
    from . import features as F
    part = state.new_part(solid, fid, tuple(color) if color else F.DEFAULT_COLOR)
    name = part_name(rec)
    state.parts[part.id] = F.Part(part.id, name, part.shape, part.color)
    state.frames[part.id] = dict(rec, feature=fid, name=name, shape=part.shape)
    return part.id


def _fresh(rec, shape) -> bool:
    """Does the record still describe this shape (has no other feature changed the part since the record)?"""
    return rec is not None and rec.get("shape") is not None and rec["shape"].IsSame(shape)


def tool_of(state, pid):
    """The body of the part to use for cutting other members: for a frame member the filled outer body (so that no
    tongue is left inside a tube), for other parts the part itself."""
    part, rec = state.parts[pid], state.frames.get(pid)
    if _fresh(rec, part.shape) and rec.get("outer") is not None:
        outer = rec["outer"]()
        if outer is not None:
            return outer
    return part.shape


def _update(state, pid, shape, rec, angle_at=None, outer=None):
    """Fits the record to the part's new (shortened) shape: length, axis, the angle of the ends that were cut. If the
    part's name is the automatic name, renews that too. angle_at(point, axis direction) → the angle of the cut at that
    end."""
    from . import features as F
    new, ax = dict(rec), axis_of(rec)
    if ax is not None:
        a, d, span = ax
        lo, hi = _span(shape, a, d)
        angles = list(rec.get("angles") or [0.0, 0.0])
        for which, cut, at in ((0, lo > 1e-4, a + d * lo), (1, hi < span - 1e-4, a + d * hi)):
            if cut and angle_at is not None:
                angles[which] = float(angle_at(at, d))
        new.update(axis=_line(a + d * lo, a + d * hi), length=float(hi - lo), angles=angles)
    elif rec.get("shape") is not None and rec.get("length") is not None:
        before = abs(_volume(rec["shape"]))
        if before > 1e-9:                                 # curved member: length scales with remaining volume
            new["length"] = float(rec["length"]) * min(1.0, abs(_volume(shape)) / before)
    new.update(shape=shape, outer=outer, name=part_name(new))
    part = state.parts[pid]
    if part.name == rec.get("name"):
        state.parts[pid] = F.Part(pid, new["name"], part.shape, part.color, part.face_colors)
    state.frames[pid] = new


def carry(state, source_id, source_shape, target_id, move):
    """Carries the record of a moved or copied part to its new place. move: shape → moved shape."""
    rec = state.frames.get(source_id)
    if rec is None or target_id not in state.parts:
        return
    new = dict(rec)
    if rec.get("axis") is not None:
        try:
            new["axis"] = _edges(move(rec["axis"]))[0]
        except Exception:
            new["axis"] = None
    old_outer = rec.get("outer")
    if old_outer is not None and _fresh(rec, source_shape):
        new["outer"] = _Lazy(lambda: move(old_outer()))
    else:
        new["outer"] = None
    new["shape"] = state.parts[target_id].shape
    state.frames[target_id] = new


def carry_copies(state, copies):
    """After a pattern or a mirror: copies = [(source part id, the copy's shape, move)]. If the copy stayed a separate
    part (was not merged with another part) it takes its source's record and name."""
    from . import features as F
    for source_id, shape, move in copies:
        source = state.parts.get(source_id)
        if source is None or source_id not in state.frames:
            continue
        for pid, part in list(state.parts.items()):
            if pid not in state.frames and part.shape.IsSame(shape):
                state.parts[pid] = F.Part(pid, source.name, part.shape, part.color, part.face_colors)
                carry(state, source_id, source.shape, pid, move)
                break


def current_length(state, pid):
    """The member's current cut length. If another feature (cut, split …) has shortened the member since the record,
    the length is measured again; if the member has been moved, the recorded length holds."""
    rec, part = state.frames[pid], state.parts[pid]
    length = rec.get("length")
    if length is None or _fresh(rec, part.shape):
        return length
    ax = axis_of(rec)
    if ax is None:
        return length
    a, d, span = ax
    try:
        lo, hi = _span(part.shape, a, d)
    except Exception:
        return length
    if lo >= -1e-3 and hi <= span + 1e-3 and hi - lo > 1e-6:
        return float(hi - lo)
    return length


# ---------------------------------------------------------------------------------------------------------
# Selections
# ---------------------------------------------------------------------------------------------------------
def _pairs(p, key):
    return [(k, r) for k, r in (p.get(key) or [])]


def _part_ids(state, p, key):
    out = []
    for kind, ref in _pairs(p, key):
        if kind == "part" and ref in state.parts and ref not in out:
            out.append(ref)
    return out


def _ctx(state, f):
    from .plugins import FeatureContext
    return FeatureContext(state, f)


def _face_point_normal(face):
    """The point at the middle of the face and the outward normal."""
    ad = BRepAdaptor_Surface(face)
    u = (ad.FirstUParameter() + ad.LastUParameter()) / 2
    v = (ad.FirstVParameter() + ad.LastVParameter()) / 2
    props = BRepLProp_SLProps(ad, u, v, 1, 1e-6)
    if not props.IsNormalDefined():
        _fail("That face has no direction to trim along")
    n = _xyz(props.Normal())
    if face.Orientation() == TopAbs_REVERSED:
        n = -n
    return _xyz(props.Value()), n


def _is_flat(face) -> bool:
    return BRepAdaptor_Surface(face).GetType() == GeomAbs_Plane


def _wire_face(wire):
    """The face bounded by a planar closed wire (even if the wire is reversed)."""
    face = BRepBuilderAPI_MakeFace(wire, True).Face()
    if _area(face) < 0 or _area(face) > 1e15:
        face = BRepBuilderAPI_MakeFace(_cast("Wire", wire.Reversed()), True).Face()
    return face


def _polygon_face(points):
    mk = BRepBuilderAPI_MakePolygon()
    for q in points:
        mk.Add(_pnt(q))
    mk.Close()
    return BRepBuilderAPI_MakeFace(mk.Wire(), True).Face()


# ---------------------------------------------------------------------------------------------------------
# Frame
# ---------------------------------------------------------------------------------------------------------
def run_frame(state, f):
    for item in frame_bodies(_ctx(state, f)):
        _add(state, f["id"], item["solid"], item["record"])


def align_options(state, params, corners=None):
    """The "Alignment" options in the dialog: if the sketch profile is tagged, the tag's extra points are listed too;
    if the tag hides the default points, the nine-point grid is left out. The section's own corners come last."""
    from . import units as U
    options, tag_points = list(ALIGNMENTS), []
    if params.get("source", "library") == "sketch":
        tag = getattr(state, "profile_tags", {}).get(profile_sketch(params)) or {}
        tag_points = [(f"tag:{k}", filled(N_("Profile point {n}"), n=k + 1)) for k in range(len(tag.get("points") or []))]
        if tag and not tag.get("default_points", True):          # the tag wants only its own points
            return [o for o in options if o[0] in ("origin", "centroid")] + tag_points
    corners = _corners_of(state, params) if corners is None else corners
    return options + tag_points + [(f"corner:{k}", filled(N_("Corner {n} ({x}, {y})"), n=k + 1, x=U.num(x, 2), y=U.num(y, 2)))
                                   for k, (x, y) in enumerate(corners)]


def _corners_of(state, params):
    """Corners of the selected section for the dialog (with a selection missing, or while an expression is being
    typed: empty — no corners are offered)."""
    try:
        return profile_corners(_source_profile(_ctx(state, {"id": "", "params": params}))[0])
    except Exception:
        return []


# ---------------------------------------------------------------------------------------------------------
# Frame trim
# ---------------------------------------------------------------------------------------------------------
MAX_GROUPS = 8


def _nearest_solid(solids, like):
    """The solid corresponding to the part `like`: the one whose centre of mass is nearest to it."""
    def centre(shape):
        g = GProp_GProps()
        BRepGProp.VolumeProperties_s(shape, g)
        return _xyz(g.CentreOfMass())
    c = centre(like)
    return min(solids, key=lambda s: float(np.linalg.norm(centre(s) - c))) if solids else None


def _trim(state, fid, pid, tools, keep_all, angle_at):
    """Subtracts the cutting tools from the part. The largest piece left keeps the same id; with keep_all the other
    pieces become new parts. Returns the resulting part ids (None if no tool touches the part)."""
    from . import features as F
    part, rec = state.parts[pid], state.frames.get(pid)
    tools = [t for t in tools if not _apart(part.shape, t)]
    if not tools:
        return None
    before = abs(_volume(part.shape))
    pieces = [s for s in _solids(fs.subtract(part.shape, *tools)) if abs(_volume(s)) > 1e-6]
    pieces.sort(key=lambda s: -abs(_volume(s)))
    if not pieces:
        _fail(f"'{part.name}' would be trimmed away completely")
    if len(pieces) == 1 and abs(abs(_volume(pieces[0])) - before) <= 1e-6 * max(before, 1.0):
        return None
    if not keep_all:
        pieces = pieces[:1]
    old_outer = rec.get("outer") if _fresh(rec, part.shape) else None
    cut_outer = _Lazy(lambda: _solids(fs.subtract(old_outer(), *tools))) if old_outer is not None else None
    out = []
    for k, piece in enumerate(pieces):
        piece = piece if _volume(piece) > 0 else _cast("Solid", piece.Reversed())
        if k == 0:
            state.parts[pid] = F.Part(pid, part.name, piece, part.color)
            target = pid
        else:
            extra = state.new_part(piece, fid, part.color)
            state.parts[extra.id] = F.Part(extra.id, part.name, piece, part.color)
            target = extra.id
        if rec is not None:
            outer = None
            if cut_outer is not None:
                outer = _Lazy(lambda piece=piece: _nearest_solid(cut_outer() or [], piece))
            _update(state, target, piece, rec, angle_at, outer)
        out.append(target)
    return out


def _trim_target(state, p):
    """"Face to trim to": {"origin", "normal", "face" (None if a plane is selected), "flat"}."""
    from . import features as F
    items = _pairs(p, "face")
    if not items:
        _fail("Select the face or plane to trim to")
    kind, ref = items[0]
    if kind == "plane":
        pl = F.resolve_plane(state, ref)
        return {"origin": np.asarray(pl.origin, float), "normal": _unit(pl.normal), "face": None, "flat": True}
    if kind != "face":
        _fail("Select a face or a plane to trim to")
    _pid, face = F.resolve(state, ref, "face")
    origin, normal = _face_point_normal(face)
    return {"origin": origin, "normal": _unit(normal), "face": face, "flat": _is_flat(face)}


def _face_tool(shape, target, flip, bounded):
    """The body covering the region to discard relative to the face / plane. Default: the side the face looks towards
    is kept, the side behind it is discarded."""
    remove = target["normal"] if flip else -target["normal"]
    lo, hi = _bounds(shape)
    centre = (lo + hi) / 2
    reach = float(np.linalg.norm(hi - lo)) + float(np.linalg.norm(centre - target["origin"])) + 10.0
    if target["face"] is not None and bounded:
        return _prism(target["face"], remove * reach)
    if not target["flat"]:
        _fail("Only a flat face can be extended past its edges — tick 'Trim to face boundaries' for this face")
    foot = centre - ((centre - target["origin"]) @ target["normal"]) * target["normal"]
    return _block(foot, remove, reach)


def run_frame_trim(state, f):
    p, fid = f["params"], f["id"]
    keep_all = bool(p.get("keep_all", True))
    if p.get("mode", "groups") == "face":
        ids = _part_ids(state, p, "parts")
        if not ids:
            _fail("Select the parts to trim")
        target = _trim_target(state, p)

        def angle_at(_point, d):
            if not target["flat"]:
                return 0.0
            return math.degrees(math.acos(min(1.0, abs(float(target["normal"] @ d)))))

        changed = False
        for pid in ids:
            tool = _face_tool(state.parts[pid].shape, target, bool(p.get("flip", False)),
                              bool(p.get("bounded", True)))
            changed = bool(_trim(state, fid, pid, [tool], keep_all, angle_at)) or changed
        if not changed:
            _fail("The face doesn't cut any of the parts — flip the side, or untick 'Trim to face boundaries'")
        return
    count = max(2, min(MAX_GROUPS, int(p.get("n_groups", 2) or 2)))
    groups = [g for g in (_part_ids(state, p, f"group_{i}") for i in range(1, count + 1)) if g]
    if len(groups) < 2:
        _fail("Select frames in at least two groups: each group is trimmed by the groups before it")
    seen = set()
    for group in groups:
        for pid in group:
            if pid in seen:
                _fail(f"'{state.parts[pid].name}' is in two groups — remove it from one of them")
            seen.add(pid)
    tools, changed = [], False                            # tools: [(part id, cutting body)]
    for gi, group in enumerate(groups):
        result = []
        for pid in group:
            if gi == 0:
                result.append(pid)
                continue

            def angle_at(point, d, tools=list(tools)):
                near = min(tools, key=lambda t: _distance(point, t[1]), default=None)
                ax = axis_of(state.frames.get(near[0])) if near else None
                if ax is None:
                    return 0.0
                between = math.degrees(math.acos(min(1.0, abs(float(ax[1] @ d)))))
                return abs(90.0 - between)

            got = _trim(state, fid, pid, [shape for _pid, shape in tools], keep_all, angle_at)
            changed = changed or bool(got)
            result += got or [pid]
        tools += [(pid, tool_of(state, pid)) for pid in result]
    if not changed:
        _fail("The frames in the later groups don't run into the earlier ones — nothing to trim")


# ---------------------------------------------------------------------------------------------------------
# Gusset
# ---------------------------------------------------------------------------------------------------------
def _on_face(face, point, tol=1e-4) -> bool:
    return BRepClass_FaceClassifier(face, _pnt(point), tol).State() in (TopAbs_IN, TopAbs_ON)


def _corner_faces(state, at, d, probe):
    """Flat faces through the point `at` that contain the direction `d`, and in each one the direction leading away
    from the corner: [(part id, outward normal, in-face direction)]."""
    out = []
    for pid, part in state.parts.items():
        if not _solids(part.shape):
            continue
        lo, hi = _bounds(part.shape)
        if np.any(at < lo - 1e-3) or np.any(at > hi + 1e-3):
            continue
        for face in _faces(part.shape):
            ad = BRepAdaptor_Surface(face)
            if ad.GetType() != GeomAbs_Plane:
                continue
            pln = ad.Plane()
            n = _xyz(pln.Axis().Direction())
            if face.Orientation() == TopAbs_REVERSED:
                n = -n
            if abs(float(n @ d)) > 1e-4 or abs(float((at - _xyz(pln.Location())) @ n)) > 1e-3:
                continue
            side = np.cross(d, n)
            for w in (side, -side):
                if _on_face(face, at + w * probe):
                    out.append((pid, n, w))
    return out


def _gusset_legs(state, at, d, length):
    """Directions of the gusset's two legs: along the two (concave) faces that face each other at the corner."""
    cands = _corner_faces(state, at, d, min(max(0.05 * length, 0.01), 1.0))
    best = None
    for i, (pa, na, wa) in enumerate(cands):
        for pb, nb, wb in cands[i + 1:]:
            if float(wa @ nb) > 0.02 and float(wb @ na) > 0.02:          # each in front of the other: concave
                score = (pa != pb, float(wa @ nb) + float(wb @ na))
                if best is None or score > best[0]:
                    best = (score, wa, wb)
    if best is None:
        _fail("Pick a straight edge in the inside corner between two frame segments with flat faces (gussets "
              "can't sit on round tubes or in a corner of type None)")
    return best[1], best[2]


def _closest_on_edge(state, edge, item):
    """The point on the edge nearest to the alignment selection (a vertex, edge or face)."""
    from . import features as F
    kind, ref = item
    if kind == "vertex":
        other = BRepBuilderAPI_MakeVertex(_pnt(F.resolve_point(state, ref))).Vertex()
    elif kind in ("edge", "face"):
        _pid, other = F.resolve(state, ref, kind)
    else:
        _fail("Align the gusset to a vertex, an edge or a face")
    dist = BRepExtrema_DistShapeShape(edge, other)
    if not dist.IsDone() or dist.NbSolution() < 1:
        _fail("The gusset can't be aligned to that")
    return _xyz(dist.PointOnShape1(1))


def gusset_body(state, p, ref):
    """The gusset body on the selected edge."""
    from . import features as F
    if isinstance(ref, dict) and ref.get("kind") == "sketch_curve":
        _fail("Gussets go on an edge of a frame segment, not on a sketch curve")
    _pid, edge = F.resolve(state, ref, "edge")
    if BRepAdaptor_Curve(edge).GetType() != GeomAbs_Line:
        _fail("Gussets need a straight edge")
    pts = _sample_edge(edge, 1)
    a, d, run = pts[0], _unit(pts[-1] - pts[0]), float(np.linalg.norm(pts[-1] - pts[0]))
    length, thick = float(p.get("length", 50.0)), float(p.get("thickness", 5.0))
    offset = float(p.get("offset", 0.0) or 0.0)
    if length <= 0 or thick <= 0:
        _fail("The gusset's length and thickness must be more than 0")
    flip = bool(p.get("flip", False))
    if p.get("position", "centered") == "aligned":
        target = _pairs(p, "align_to")
        if target:
            start = float((_closest_on_edge(state, edge, target[0]) - a) @ d)
            way = 1.0 if start <= run / 2 else -1.0             # towards the middle of the edge
            way = -way if flip else way
        else:
            start, way = (run, -1.0) if flip else (0.0, 1.0)
        centre = start + way * (thick / 2 + offset)
    else:
        centre = run / 2 + offset
    if centre < -1e-6 or centre > run + 1e-6:
        _fail("The gusset is off the end of the edge — reduce the offset")
    at = a + d * centre
    u1, u2 = _gusset_legs(state, at, d, length)
    base = at - d * (thick / 2)
    if p.get("type", "triangle") == "rectangle":
        outline = [base, base + u1 * length, base + (u1 + u2) * length, base + u2 * length]
    else:
        outline = [base, base + u1 * length, base + u2 * length]
    return _prism(_polygon_face(outline), d * thick)


def run_gusset(state, f):
    p = f["params"]
    edges = [ref for kind, ref in _pairs(p, "edges") if kind == "edge"]
    for kind, ref in _pairs(p, "edges"):
        if kind == "edges":
            edges += list(ref)
    if not edges:
        _fail("Select a straight edge in the corner between two frame segments")
    shape = "Rectangle" if p.get("type", "triangle") == "rectangle" else "Triangle"
    length, thick = float(p.get("length", 50.0)), float(p.get("thickness", 5.0))
    bodies = [gusset_body(state, p, ref) for ref in edges]
    for body in bodies:
        _add(state, f["id"], body, {
            "kind": "gusset", "profile": "Gusset", "standard": "", "columns": {}, "length": None,
            "angles": [0.0, 0.0], "axis": None, "outer": None,
            "description": f"{shape} gusset {_g(length)}x{_g(length)}x{_g(thick)}"})


# ---------------------------------------------------------------------------------------------------------
# End cap
# ---------------------------------------------------------------------------------------------------------
def _offset_wire(wire, dist):
    """A planar closed wire grown (+) or shrunk (−) by dist."""
    if abs(dist) < 1e-9:
        return wire
    face = _wire_face(wire)
    area = _area(face)
    for sign in (1.0, -1.0):                              # offset side depends on wire direction: check by area
        try:
            mk = BRepOffsetAPI_MakeOffset(face, GeomAbs_Arc)
            mk.Perform(sign * dist)
            wires = _wires(mk.Shape()) if mk.IsDone() else []
        except Exception:
            wires = []
        for w in wires:
            if (_area(_wire_face(w)) - area) * dist > 0:
                return w
    _fail("The offset is too large for this profile")


def _outline_box(wire, n):
    """The tightest rectangle around a flat outline: (centre, x, y, width, height)."""
    pts = _sample_wire(wire, 24)
    cands = []
    for e in _edges(wire):
        ad = BRepAdaptor_Curve(e)
        if ad.GetType() == GeomAbs_Line:
            cands.append(_xyz(ad.Line().Direction()))
    if not cands:
        cands = [np.cross(n, WORLD_Z) if abs(float(n @ WORLD_Z)) < 0.9 else np.cross(n, WORLD_X)]
    best = None
    for x in cands:
        x = _unit(x - float(x @ n) * n)
        if x is None:
            continue
        y = np.cross(n, x)
        us, vs = pts @ x, pts @ y
        w, h = float(us.max() - us.min()), float(vs.max() - vs.min())
        if best is None or w * h < best[0] - 1e-9:
            centre = x * float(us.max() + us.min()) / 2 + y * float(vs.max() + vs.min()) / 2 + n * float(pts[0] @ n)
            best = (w * h, centre, x, y, w, h)
    return best[1:]


def _cap_outline(p, face, n):
    """The cap's outline (in the plane of the face) and the dimensions for its description."""
    kind = p.get("type", "match")
    grow = float(p.get("offset", 0.0) or 0.0)
    if grow < 0:
        _fail("The offset can't be negative — use its arrow to make the cap smaller than the profile")
    grow = -grow if p.get("offset_flip", False) else grow
    outer = BRepTools.OuterWire_s(face)
    centre, x, y, w, h = _outline_box(outer, n)
    if kind == "match":
        return _offset_wire(outer, grow), f"{_g(round(w + 2 * grow, 2))}x{_g(round(h + 2 * grow, 2))}"
    if kind == "circle":
        radius = float(np.linalg.norm(_sample_wire(outer, 24) - centre, axis=1).max()) + grow
        if radius <= 0:
            _fail("The offset is too large for this profile")
        return _cast("Wire", _place(_circle_wire(radius), centre, n, x)), f"Ø{_g(round(2 * radius, 2))}"
    w, h = w + 2 * grow, h + 2 * grow
    if min(w, h) <= 0:
        _fail("The offset is too large for this profile")
    corner, size = p.get("corner", "none"), float(p.get("corner_size", 3.0) or 0.0)
    if corner in ("fillet", "chamfer") and not 0 < size < min(w, h) / 2:
        _fail("The corner size must be more than 0 and less than half the cap's shorter side")
    if corner == "chamfer":
        pts = []
        for (cx, cy), (ax_, ay_) in zip(_rect(w, h), ((1, 1), (-1, 1), (-1, -1), (1, -1))):
            first, second = (cx + ax_ * size, cy), (cx, cy + ay_ * size)
            pts += [second, first] if ax_ * ay_ > 0 else [first, second]
        wire = _outline_wire(pts)
    else:
        wire = _outline_wire(_rect(w, h), [size if corner == "fillet" else 0.0] * 4)
    return _cast("Wire", _place(wire, centre, n, x)), f"{_g(round(w, 2))}x{_g(round(h, 2))}"


def run_end_cap(state, f):
    from . import features as F
    p, fid = f["params"], f["id"]
    refs = [ref for kind, ref in _pairs(p, "faces") if kind == "face"]
    if not refs:
        _fail("Select the end faces of the frame segments to cap")
    thick = float(p.get("thickness", 3.0))
    if thick <= 0:
        _fail("The thickness must be more than 0")
    kind = p.get("type", "match")
    jobs = []                                              # resolve all first: cuts must not break face picks
    for ref in refs:
        pid, face = F.resolve(state, ref, "face")
        if not _is_flat(face):
            _fail("End caps go on flat end faces")
        _centre, n = _face_point_normal(face)
        jobs.append((pid, face, _unit(n)))
    for pid, face, n in jobs:
        part = state.parts[pid]
        if kind == "internal":
            outer = BRepTools.OuterWire_s(face)
            holes = [w for w in _wires(face) if not w.IsSame(outer)]
            if not holes:
                _fail("Internal end caps need a hollow profile (a tube)")
            inset = float(p.get("inset", 0.0) or 0.0)
            clearance = float(p.get("offset", 0.0) or 0.0)
            if inset < 0 or clearance < 0:
                _fail("The offsets of an internal end cap can't be negative")
            plugs = []
            for hole in holes:
                wire = _offset_wire(hole, -clearance)
                move = gp_Trsf()
                move.SetTranslation(_vec(-n * (inset + thick)))
                plugs.append(_prism(_transformed(_wire_face(wire), move), n * thick))
            centre, x, y, w, h = _outline_box(holes[0], n)
            size = f"{_g(round(w - 2 * clearance, 2))}x{_g(round(h - 2 * clearance, 2))}"
            bodies, label = plugs, "Internal end cap"
        else:
            wire, size = _cap_outline(p, face, n)
            cap_face = _wire_face(wire)
            if p.get("flip", False):                       # inwards: member shortens by the cap thickness
                rec = state.frames.get(pid)
                point = _sample_wire(BRepTools.OuterWire_s(face), 2)[0] - n * thick
                lo, hi = _bounds(part.shape)
                cut = _solids(fs.subtract(part.shape, _block(point, n, float(np.linalg.norm(hi - lo)) + 10.0)))
                cut = [s for s in cut if abs(_volume(s)) > 1e-6]
                if not cut:
                    _fail("The end cap is thicker than the segment is long")
                keep = max(cut, key=lambda s: abs(_volume(s)))
                outer_before = rec.get("outer") if _fresh(rec, part.shape) else None
                state.parts[pid] = F.Part(pid, part.name, keep, part.color)
                if rec is not None:
                    trimmed = None
                    if outer_before is not None:
                        size_ = float(np.linalg.norm(hi - lo)) + 10.0
                        trimmed = _Lazy(lambda ob=outer_before, pt=point, nn=n, sz=size_: _main_solid(
                            fs.subtract(ob(), _block(pt, nn, sz))))
                    _update(state, pid, keep, rec,
                            lambda _pt, d, nn=n: math.degrees(math.acos(min(1.0, abs(float(nn @ d))))), trimmed)
                move = gp_Trsf()
                move.SetTranslation(_vec(-n * thick))
                cap_face = _transformed(cap_face, move)
            bodies, label = [_prism(cap_face, n * thick)], "End cap"
        for body in bodies:
            solid = _main_solid(body)
            if solid is None or abs(_volume(solid)) < 1e-9:
                _fail("The end cap couldn't be built")
            _add(state, fid, solid, {
                "kind": "end_cap", "profile": label, "standard": "", "columns": {}, "length": None,
                "angles": [0.0, 0.0], "axis": None, "outer": None,
                "description": f"{label} {size}x{_g(thick)}"})


# ---------------------------------------------------------------------------------------------------------
# Tag profile
# ---------------------------------------------------------------------------------------------------------
MAX_COLUMNS = 6


def run_tag_profile(state, f):
    """Tags a sketch profile: its standard, description, extra columns and alignment points. The tag passes on to the
    Frames that use that sketch as their profile (and to their cut list)."""
    from . import features as F
    p = f["params"]
    sketches = {ref.get("sketch") for kind, ref in _pairs(p, "profile") if kind == "region" and isinstance(ref, dict)}
    sketches.discard(None)
    if not sketches:
        _fail("Select the sketch profile to tag (a closed sketch region)")
    if len(sketches) > 1:
        _fail("The profile's regions must all be in one sketch")
    sid = sketches.pop()
    sr = state.sketches.get(sid)
    if sr is None:
        _fail("The profile's sketch is missing")
    points = []
    for kind, ref in _pairs(p, "points"):
        if kind != "vertex":
            continue
        world = np.asarray(F.resolve_point(state, ref), float)
        if abs(float((world - np.asarray(sr.plane.origin, float)) @ np.asarray(sr.plane.normal, float))) > 1e-4:
            _fail("An alignment point isn't on the profile's sketch plane")
        points.append([float(v) for v in sr.plane.to_local(world)])
    columns, seen = [], set()
    for i in range(1, max(0, min(MAX_COLUMNS, int(p.get("n_columns", 0) or 0))) + 1):
        header, value = str(p.get(f"col_{i}_header", "")).strip(), str(p.get(f"col_{i}_value", "")).strip()
        if not header and not value:
            continue
        if not header:
            _fail(f"Column {i} has a value but no header")
        if header.lower() in seen or header.lower() in RESERVED:
            _fail(f"The column '{header}' is there twice" if header.lower() in seen
                  else f"'{header}' is one of the cut list's own columns — use another header")
        seen.add(header.lower())
        columns.append([header, value])
    state.profile_tags[sid] = {
        "feature": f["id"], "standard": str(p.get("standard", "")).strip(),
        "description": str(p.get("description", "")).strip(), "columns": columns,
        "default_points": bool(p.get("default_points", True)), "points": points}


# ---------------------------------------------------------------------------------------------------------
# Cut list
# ---------------------------------------------------------------------------------------------------------
MAX_OVERRIDES = 6
ITEM, QTY, LENGTH, ANGLE1, ANGLE2, DESCRIPTION, STANDARD = (
    "Item", "Qty", "Length", "Angle 1", "Angle 2", "Description", "Standard")
BASE_COLUMNS = [ITEM, QTY, LENGTH, ANGLE1, ANGLE2, DESCRIPTION, STANDARD]
FIXED = {ITEM, QTY, LENGTH, ANGLE1, ANGLE2}                # columns that can't be overridden
RESERVED = {c.lower() for c in BASE_COLUMNS}
NOT_SET = "Not set"


def _overrides(state, p):
    """Column overrides: [(column header, value, part ids or None = all)]."""
    out = []
    for i in range(1, max(0, min(MAX_OVERRIDES, int(p.get("n_overrides", 0) or 0))) + 1):
        column, value = str(p.get(f"ov_{i}_column", "")).strip(), str(p.get(f"ov_{i}_value", "")).strip()
        if not column:
            if value:
                _fail(f"Column override {i} has a value but no column")
            continue
        fixed = next((c for c in FIXED if c.lower() == column.lower()), None)
        if fixed:
            _fail(f"The '{fixed}' column is worked out from the model and can't be overridden")
        column = next((c for c in BASE_COLUMNS if c.lower() == column.lower()), column)
        ids = None if p.get(f"ov_{i}_all", True) else set(_part_ids(state, p, f"ov_{i}_frames"))
        out.append((column, value, ids))
    return out


def cut_list(state, p, name="Cut list"):
    """The cut list table: {"name", "columns" (the visible ones, in order), "all_columns", "hidden", "rows"}. A row:
    {"cells": {header: value}, "parts": [part id]}. Length in mm (float), angles in degrees (float)."""
    if p.get("all", True):
        ids = [pid for pid in state.parts if pid in state.frames]
    else:
        ids = _part_ids(state, p, "frames")
    if not ids:
        _fail("There are no frames to list — make a Frame first" if p.get("all", True)
              else "Select the frames to list")
    overrides = _overrides(state, p)
    user = []                                              # extra columns, in the order first seen
    lines = []
    for pid in ids:
        rec = state.frames.get(pid)
        if rec is None:                                    # a part that isn't a frame: listed by its name
            cells = {DESCRIPTION: state.parts[pid].name}
        else:
            length = current_length(state, pid)
            cells = {DESCRIPTION: rec.get("description") or rec.get("profile") or "",
                     STANDARD: rec.get("standard") or ""}
            if length is not None:
                first, second = sorted((round(float(a), 1) for a in (rec.get("angles") or [0.0, 0.0])), reverse=True)
                cells.update({LENGTH: round(float(length), 2), ANGLE1: first, ANGLE2: second})
            for header, value in (rec.get("columns") or {}).items():
                cells[header] = value
        for column, value, only in overrides:
            if only is None or pid in only:
                cells[column] = value
        for header in cells:
            if header not in BASE_COLUMNS and header not in user:
                user.append(header)
        lines.append((pid, cells))
    for column, _value, _only in overrides:
        if column not in BASE_COLUMNS and column not in user:
            user.append(column)
    text_columns = [DESCRIPTION, STANDARD] + user
    rows, index = [], {}
    for pid, cells in lines:
        for header in text_columns:
            if not cells.get(header):
                cells[header] = NOT_SET
        key = tuple((h, cells.get(h)) for h in BASE_COLUMNS[2:] + user)
        if key in index:
            index[key]["parts"].append(pid)
            index[key]["cells"][QTY] += 1
            continue
        row = {"cells": dict(cells, **{ITEM: len(rows) + 1, QTY: 1}), "parts": [pid]}
        index[key] = row
        rows.append(row)
    # text columns with no value entered at all are not shown
    every = [c for c in BASE_COLUMNS + user
             if c in FIXED or any(row["cells"].get(c) not in (None, "", NOT_SET) for row in rows)]
    order = [c for c in (p.get("order") or []) if c in every]
    every = order + [c for c in every if c not in order]
    hidden = [c for c in (p.get("hidden") or []) if c in every]
    return {"name": name, "all_columns": every, "hidden": hidden,
            "columns": [c for c in every if c not in hidden], "rows": rows}


def run_cut_list(state, f):
    state.cut_lists[f["id"]] = cut_list(state, f["params"], f.get("name") or "Cut list")


def cell_text(header, value, unit=None) -> str:
    """The text of a cell as shown in the table (length in the document's unit, angles in degrees)."""
    if value is None:
        return ""
    if header == LENGTH:
        from . import units as U
        return U.num(float(value), 2, unit)
    if header in (ANGLE1, ANGLE2):
        return f"{_g(round(float(value), 1))}°"
    return str(value)


def table_text(table, sep="\t", unit=None) -> str:
    """Plain text of the table (with its visible columns): for copying to the clipboard and for CSV."""
    from . import units as U
    heads = [f"{c} ({unit or U.unit()})" if c == LENGTH else c for c in table["columns"]]

    def quote(text):
        return '"%s"' % text.replace('"', '""') if sep == "," and ("," in text or '"' in text) else text

    out = [sep.join(quote(h) for h in heads)]
    for row in table["rows"]:
        out.append(sep.join(quote(cell_text(c, row["cells"].get(c), unit)) for c in table["columns"]))
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------------------------------------------------
# Feature registrations (features.py adds these to its own tables)
# ---------------------------------------------------------------------------------------------------------
DEFAULTS = {
    "frame": {
        "source": "library", "family": "shs",
        "c_w": 40.0, "c_h": 40.0, "c_t": 3.0, "c_tf": 5.0, "c_lip": 15.0, "c_r": 0.0, "profile": [],
        "path": [],
        "align": "origin", "align_at": [], "align_offset": False, "align_dx": 0.0, "align_dy": 0.0, "lock": False,
        "lock_faces": [], "merge": True, "angle": 0.0, "ref": [],
        "mirror": False, "corner": "miter", "flip": False, "overrides": False, "ov_miter": [], "ov_butt": [],
        "ov_coped": [], "ov_none": [], "ov_flip": [], "limit": False, "limit_start": [], "limit_end": []},
    "frame_trim": {
        "mode": "groups", "n_groups": 2, **{f"group_{i}": [] for i in range(1, MAX_GROUPS + 1)},
        "parts": [], "face": [], "flip": False, "bounded": True, "keep_all": True},
    "gusset": {"edges": [], "type": "triangle", "length": 50.0, "thickness": 5.0, "position": "centered",
               "align_to": [], "flip": False, "offset": 0.0},
    "end_cap": {"faces": [], "type": "match", "thickness": 3.0, "flip": False, "offset": 0.0,
                "offset_flip": False, "corner": "none", "corner_size": 3.0, "inset": 0.0},
    "tag_profile": {
        "profile": [], "default_points": True, "points": [], "standard": "", "description": "", "n_columns": 0,
        **{f"col_{i}_{part}": "" for i in range(1, MAX_COLUMNS + 1) for part in ("header", "value")}},
    "cut_list": {
        "all": True, "frames": [], "n_overrides": 0, "order": [], "hidden": [],
        **{f"ov_{i}_all": True for i in range(1, MAX_OVERRIDES + 1)},
        **{f"ov_{i}_frames": [] for i in range(1, MAX_OVERRIDES + 1)},
        **{f"ov_{i}_{part}": "" for i in range(1, MAX_OVERRIDES + 1) for part in ("column", "value")}},
}
RUNNERS = {"frame": run_frame, "frame_trim": run_frame_trim, "gusset": run_gusset, "end_cap": run_end_cap,
           "tag_profile": run_tag_profile, "cut_list": run_cut_list}
LABELS = {"frame": "Frame", "frame_trim": "Frame trim", "gusset": "Gusset", "end_cap": "End cap",
          "tag_profile": "Tag profile", "cut_list": "Cut list"}
# number boxes (those that take expressions and #variables); the shared keys (thickness, offset, length, angle) are
# already defined
NUMERIC = {"frame": {"c_w", "c_h", "c_t", "c_tf", "c_lip", "c_r", "align_dx", "align_dy"},
           "end_cap": {"corner_size", "inset"}}
