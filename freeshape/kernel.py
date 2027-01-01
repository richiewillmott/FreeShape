"""Geometry kernel: thin, robust wrappers around OpenCascade (OCP).

Everything that touches B-rep geometry lives here so the rest of the app
works with plain Python/numpy data.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from OCP.gp import gp_Pnt, gp_Vec, gp_Dir, gp_Ax1, gp_Ax2, gp_Ax3, gp_Pln, gp_Circ, gp_Trsf
from OCP.BRepBuilderAPI import (
    BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_Transform,
    BRepBuilderAPI_MakeWire,
)
from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism, BRepPrimAPI_MakeRevol
from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse, BRepAlgoAPI_Cut, BRepAlgoAPI_Common, BRepAlgoAPI_Splitter
from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet, BRepFilletAPI_MakeChamfer
from OCP.BRepOffsetAPI import BRepOffsetAPI_MakeThickSolid
from OCP.BRepMesh import BRepMesh_IncrementalMesh
from OCP.BRep import BRep_Tool
from OCP.BRepAdaptor import BRepAdaptor_Curve, BRepAdaptor_Surface
from OCP.GCPnts import GCPnts_QuasiUniformDeflection, GCPnts_TangentialDeflection
from OCP.GC import GC_MakeArcOfCircle
from OCP.GeomAbs import GeomAbs_Plane, GeomAbs_Line, GeomAbs_Circle, GeomAbs_Cylinder, GeomAbs_C1
from OCP.TopAbs import TopAbs_FACE, TopAbs_EDGE, TopAbs_SOLID, TopAbs_REVERSED, TopAbs_VERTEX
from OCP.TopExp import TopExp_Explorer, TopExp
from OCP.TopoDS import TopoDS, TopoDS_Compound
try:
    from OCP.TopTools import TopTools_ListOfShape, TopTools_IndexedMapOfShape
except ImportError:  # OCP >= 8 exposes NCollection templates directly
    from OCP.OCP.collections import (List_TopoDS_Shape as TopTools_ListOfShape,
                                     IndexedMap_TopoDS_Shape_TopTools_ShapeMapHasher as TopTools_IndexedMapOfShape)
from OCP.TopLoc import TopLoc_Location
from OCP.BRep import BRep_Builder
from OCP.GProp import GProp_GProps
from OCP.BRepGProp import BRepGProp
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
from OCP.STEPControl import STEPControl_Writer, STEPControl_Reader, STEPControl_AsIs
from OCP.StlAPI import StlAPI_Writer
from OCP.IFSelect import IFSelect_RetDone
from OCP.BRepCheck import BRepCheck_Analyzer


# OCP renamed the static casts between releases (TopoDS.Face_s -> TopoDS.Face); support both.
def _caster(name):
    fn = getattr(TopoDS, name + "_s", None) or getattr(TopoDS, name)
    return fn


_as_face = _caster("Face")
_as_edge = _caster("Edge")
_as_solid = _caster("Solid")
_as_vertex = _caster("Vertex")
_as_wire = _caster("Wire")
_as_shell = _caster("Shell")


class KernelError(Exception):
    """A geometry operation failed (shown to the user as a red feature)."""


# --------------------------------------------------------------------------- planes

@dataclass
class Plane:
    """A sketch / datum plane: origin plus orthonormal x, y, normal axes."""
    origin: np.ndarray
    xdir: np.ndarray
    normal: np.ndarray

    @property
    def ydir(self) -> np.ndarray:
        # used for every sketch point drawn on screen, so remember it (re-worked out if the axes change)
        key = (np.asarray(self.normal, float).tobytes(), np.asarray(self.xdir, float).tobytes())
        hit = self.__dict__.get("_ydir")
        if hit is None or hit[0] != key:
            hit = (key, np.cross(self.normal, self.xdir))
            self.__dict__["_ydir"] = hit
        return hit[1]

    def to_world(self, u, v) -> np.ndarray:
        return self.origin + u * self.xdir + v * self.ydir

    def to_local(self, p) -> tuple[float, float]:
        d = np.asarray(p, float) - self.origin
        return float(d @ self.xdir), float(d @ self.ydir)

    def gp_ax3(self) -> gp_Ax3:
        return gp_Ax3(_pnt(self.origin), _dir(self.normal), _dir(self.xdir))

    def offset(self, dist: float, flip: bool = False) -> "Plane":
        n = -self.normal if flip else self.normal
        xd = self.xdir if not flip else self.xdir
        return Plane(self.origin + dist * self.normal, xd.copy(), n.copy())

    def to_dict(self):
        return {"o": self.origin.tolist(), "x": self.xdir.tolist(), "n": self.normal.tolist()}

    @staticmethod
    def from_dict(d):
        return Plane(np.array(d["o"], float), np.array(d["x"], float), np.array(d["n"], float))


def std_plane(name: str) -> Plane:
    """Onshape's default planes. Top = XY, Front = XZ, Right = YZ (Z up)."""
    o = np.zeros(3)
    if name == "Top":
        return Plane(o, np.array([1.0, 0, 0]), np.array([0, 0, 1.0]))
    if name == "Front":
        return Plane(o, np.array([1.0, 0, 0]), np.array([0, -1.0, 0]))
    if name == "Right":
        return Plane(o, np.array([0, 1.0, 0]), np.array([1.0, 0, 0]))
    raise KeyError(name)


def _pnt(p) -> gp_Pnt:
    return gp_Pnt(float(p[0]), float(p[1]), float(p[2]))


def _dir(v) -> gp_Dir:
    return gp_Dir(float(v[0]), float(v[1]), float(v[2]))


def _vec(v) -> gp_Vec:
    return gp_Vec(float(v[0]), float(v[1]), float(v[2]))


def _np(p) -> np.ndarray:
    return np.array([p.X(), p.Y(), p.Z()])


# --------------------------------------------------------------------------- topology helpers

def faces(shape):
    m = TopTools_IndexedMapOfShape()
    TopExp.MapShapes_s(shape, TopAbs_FACE, m)
    return [_as_face(m.FindKey(i)) for i in range(1, m.Size() + 1)]


def edges(shape):
    m = TopTools_IndexedMapOfShape()
    TopExp.MapShapes_s(shape, TopAbs_EDGE, m)
    return [_as_edge(m.FindKey(i)) for i in range(1, m.Size() + 1)]


def has_faces(shape) -> bool:
    return TopExp_Explorer(shape, TopAbs_FACE).More()


def solids(shape):
    out = []
    exp = TopExp_Explorer(shape, TopAbs_SOLID)
    while exp.More():
        out.append(_as_solid(exp.Current()))
        exp.Next()
    return out


def compound(shapes):
    b = BRep_Builder()
    c = TopoDS_Compound()
    b.MakeCompound(c)
    for s in shapes:
        b.Add(c, s)
    return c


def _list(shapes) -> TopTools_ListOfShape:
    lst = TopTools_ListOfShape()
    for s in shapes:
        lst.Append(s)
    return lst


def bbox(shape):
    b = Bnd_Box()
    BRepBndLib.Add_s(shape, b, False)
    if b.IsVoid():
        return np.zeros(3), np.zeros(3)
    return _np(b.CornerMin()), _np(b.CornerMax())


def is_valid(shape) -> bool:
    try:
        return BRepCheck_Analyzer(shape).IsValid()
    except Exception:
        return False


def clean(shape):
    """Merge coplanar faces / collinear edges left behind by booleans."""
    try:
        u = ShapeUpgrade_UnifySameDomain(shape, True, True, True)
        u.Build()
        return u.Shape()
    except Exception:
        return shape


# --------------------------------------------------------------------------- measurements / signatures

_VOLUME_CACHE = {}


def _has_freeform(shape) -> bool:
    from OCP.GeomAbs import GeomAbs_BSplineSurface, GeomAbs_BezierSurface, GeomAbs_SurfaceOfExtrusion
    for f in faces(shape):
        if BRepAdaptor_Surface(f).GetType() in (GeomAbs_BSplineSurface, GeomAbs_BezierSurface):
            return True
    return False


def volume(shape) -> float:
    """Exact volume. Uses the adaptive (Gauss-Kronrod) integrator, which is right on swept and ruled
    surfaces such as threads where the quick method can be badly wrong. Free-form (e.g. thread)
    surfaces use a relative accuracy of 1e-4 — still 4+ significant figures — because the full
    accuracy is slow there. Results are cached per shape."""
    key = hash(shape)
    hit = _VOLUME_CACHE.get(key)
    if hit is not None and hit[0].IsSame(shape) and hit[0].IsEqual(shape):
        return hit[1]
    g = GProp_GProps()
    BRepGProp.VolumePropertiesGK_s(shape, g, 1e-4 if _has_freeform(shape) else 1e-6)
    v = g.Mass()
    if len(_VOLUME_CACHE) > 2000:
        _VOLUME_CACHE.clear()
    _VOLUME_CACHE[key] = (shape, v)
    return v


def rough_volume(shape) -> float:
    """Volume to about 1% — fast even on thread surfaces. For sanity checks only."""
    g = GProp_GProps()
    BRepGProp.VolumePropertiesGK_s(shape, g, 0.1)
    return g.Mass()


def mass_props(shape):
    g = GProp_GProps()
    # CGFlag: the adaptive integrator only computes the centre of mass when asked to
    BRepGProp.VolumePropertiesGK_s(shape, g, 1e-4 if _has_freeform(shape) else 1e-6, False, False, True)
    sa = GProp_GProps()
    BRepGProp.SurfaceProperties_s(shape, sa)
    return {"volume": g.Mass(), "area": sa.Mass(), "centroid": _np(g.CentreOfMass())}


_FACE_INFO: dict = {}     # hash(face) -> (face, info): faces are re-measured on every rebuild otherwise


def face_info(face) -> dict:
    """A geometric signature of a face, used to re-find it after a rebuild."""
    key = hash(face)
    hit = _FACE_INFO.get(key)
    if hit is None or not (hit[0].IsSame(face) and hit[0].IsEqual(face)):
        if len(_FACE_INFO) > 20_000:
            _FACE_INFO.clear()
        hit = (face, _face_info(face))
        _FACE_INFO[key] = hit
    return {k: (list(v) if isinstance(v, list) else v) for k, v in hit[1].items()}


def _face_info(face) -> dict:
    g = GProp_GProps()
    BRepGProp.SurfaceProperties_s(face, g)
    ad = BRepAdaptor_Surface(face)
    st = ad.GetType()
    info = {"kind": "face", "area": g.Mass(), "c": _np(g.CentreOfMass()).tolist(), "type": int(st)}
    if st == GeomAbs_Plane:
        pl = ad.Plane()
        n = _np(pl.Axis().Direction())
        if face.Orientation() == TopAbs_REVERSED:
            n = -n
        info["n"] = n.tolist()
    elif st == GeomAbs_Cylinder:
        cy = ad.Cylinder()
        info["r"] = cy.Radius()
        info["axis"] = _np(cy.Axis().Direction()).tolist()
        info["axis_p"] = _np(cy.Axis().Location()).tolist()
    return info


def face_axis(face):
    """(point, unit direction) of the axis a round face turns about — a cylinder, cone, torus or any other surface
    of revolution — or None for a face without one (a sphere has no one axis)."""
    from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Torus, GeomAbs_SurfaceOfRevolution
    ad = BRepAdaptor_Surface(face)
    st = ad.GetType()
    if st == GeomAbs_Cylinder:
        ax = ad.Cylinder().Axis()
    elif st == GeomAbs_Cone:
        ax = ad.Cone().Axis()
    elif st == GeomAbs_Torus:
        ax = ad.Torus().Axis()
    elif st == GeomAbs_SurfaceOfRevolution:
        ax = ad.AxeOfRevolution()
    else:
        return None
    return _np(ax.Location()), _np(ax.Direction())


def face_loops(face) -> int:
    from OCP.TopAbs import TopAbs_WIRE
    n = 0
    exp = TopExp_Explorer(face, TopAbs_WIRE)
    while exp.More():
        n += 1
        exp.Next()
    return n


def edge_info(edge) -> dict:
    g = GProp_GProps()
    BRepGProp.LinearProperties_s(edge, g)
    ad = BRepAdaptor_Curve(edge)
    ct = ad.GetType()
    info = {"kind": "edge", "len": g.Mass(), "c": _np(g.CentreOfMass()).tolist(), "type": int(ct)}
    if ct == GeomAbs_Line:
        info["d"] = _np(ad.Line().Direction()).tolist()
        info["p0"] = _np(ad.Value(ad.FirstParameter())).tolist()
        info["p1"] = _np(ad.Value(ad.LastParameter())).tolist()
    elif ct == GeomAbs_Circle:
        ci = ad.Circle()
        info["r"] = ci.Radius()
        info["center"] = _np(ci.Location()).tolist()
        info["axis"] = _np(ci.Axis().Direction()).tolist()
    return info


# ---------------------------------------------------------------------- where an edge / face sits in its part
# A picked edge or face is re-found after a rebuild by its geometry (edge_info / face_info). Geometry alone can't
# tell a pocket's inside corner from the box's outside corner once the pocket is gone, so a reference also keeps
# its context: whether the edge is convex (an outside corner) or concave (an inside one) and which way the two
# faces meeting there face; for a face, whether its outline is convex, concave or mixed. These don't change when
# dimensions change, so the stricter match never gets in the way of an ordinary edit.
_ADJ_CACHE: list = []          # [(shape, edge -> faces map)], the few shapes looked at last


def _edge_face_map(shape):
    for sh, emap in _ADJ_CACHE:
        if sh.IsSame(shape) and sh.IsEqual(shape):
            return emap
    try:
        from OCP.TopTools import TopTools_IndexedDataMapOfShapeListOfShape
    except ImportError:  # OCP >= 8
        from OCP.OCP.collections import (
            IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher as
            TopTools_IndexedDataMapOfShapeListOfShape)
    emap = TopTools_IndexedDataMapOfShapeListOfShape()
    TopExp.MapShapesAndAncestors_s(shape, TopAbs_EDGE, TopAbs_FACE, emap)
    _ADJ_CACHE.insert(0, (shape, emap))
    del _ADJ_CACHE[8:]
    return emap


def _faces_at_edge(shape, edge):
    emap = _edge_face_map(shape)
    j = emap.FindIndex(edge)
    if j <= 0:
        return []
    seen = []
    for f in emap.FindFromIndex(j):
        if not any(f.IsSame(g) for g in seen):
            seen.append(f)
    return [_as_face(f) for f in seen]


def _normal_at(face, p):
    """The outward unit normal of a face at (near) point p, or None."""
    from OCP.BRepLProp import BRepLProp_SLProps
    from OCP.ShapeAnalysis import ShapeAnalysis_Surface
    try:
        uv = ShapeAnalysis_Surface(BRep_Tool.Surface_s(face)).ValueOfUV(_pnt(p), 1e-6)
        props = BRepLProp_SLProps(BRepAdaptor_Surface(face), uv.X(), uv.Y(), 1, 1e-6)
        if not props.IsNormalDefined():
            return None
        n = _np(props.Normal())
    except Exception:
        return None
    if face.Orientation() == TopAbs_REVERSED:
        n = -n
    return n / max(np.linalg.norm(n), 1e-12)


def _into_face(face, p, n, t, step):
    """The unit direction from point p (on one of the face's edges) into the face, at right angles to the edge
    (tangent t), or None if it can't be told."""
    from OCP.BRepClass import BRepClass_FaceClassifier
    from OCP.TopAbs import TopAbs_IN
    u = np.cross(n, t)
    if np.linalg.norm(u) < 1e-9:
        return None
    u = u / np.linalg.norm(u)
    for sign in (1.0, -1.0):
        q = p + sign * step * u
        try:
            if BRepClass_FaceClassifier(face, _pnt(q), step * 0.1).State() == TopAbs_IN:
                return sign * u
        except Exception:
            return None
    return None


def edge_context(shape, edge) -> dict:
    """{"convex": True (outside corner) | False (inside corner) | None (smooth, open or unknown),
        "adj": [outward normal of each face meeting at the edge, at its middle]}."""
    fs = _faces_at_edge(shape, edge)
    ad = BRepAdaptor_Curve(edge)
    t0, t1 = ad.FirstParameter(), ad.LastParameter()
    p, v = gp_Pnt(), gp_Vec()
    ad.D1(0.5 * (t0 + t1), p, v)
    pt, tan = _np(p), np.array([v.X(), v.Y(), v.Z()])
    if np.linalg.norm(tan) < 1e-12:
        return {"convex": None, "adj": []}
    tan = tan / np.linalg.norm(tan)
    normals = [n for n in (_normal_at(f, pt) for f in fs) if n is not None]
    out = {"convex": None, "adj": [n.tolist() for n in normals]}
    if len(fs) != 2 or len(normals) != 2:
        return out
    g = GProp_GProps()
    BRepGProp.LinearProperties_s(edge, g)
    step = min(max(g.Mass() * 1e-3, 1e-4), 0.05)
    u2 = _into_face(fs[1], pt, normals[1], tan, step)
    if u2 is None:
        return out
    k = float(np.dot(normals[0], u2))      # face 2 runs away below face 1 (convex) or rises above it (concave)
    if abs(k) > 0.02:                      # (about 1°; flatter than that is a smooth join, not a corner)
        out["convex"] = k < 0
    return out


def face_context(shape, face) -> dict:
    """{"outline": "convex" | "concave" | "mixed" | None}: what the edges round the face's outside make with the
    faces next to it — a box's top is convex all round, a pocket's floor concave all round."""
    from OCP.BRepTools import BRepTools
    try:
        wire = BRepTools.OuterWire_s(face)
    except Exception:
        return {"outline": None}
    kinds = set()
    exp = TopExp_Explorer(wire, TopAbs_EDGE)
    while exp.More():
        c = edge_context(shape, _as_edge(exp.Current()))["convex"]
        if c is not None:
            kinds.add(c)
        exp.Next()
    if not kinds:
        return {"outline": None}
    return {"outline": "mixed" if len(kinds) == 2 else ("convex" if True in kinds else "concave")}


def edge_closest(edge, pt):
    """(point on the edge nearest `pt`, unit tangent of the edge there)."""
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCP.gp import gp_Vec
    ext = BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(_pnt(pt)).Vertex(), edge)
    if not ext.IsDone() or ext.NbSolution() < 1:
        raise KernelError("Couldn't find that point on the edge")
    from OCP.BRepExtrema import BRepExtrema_IsOnEdge
    from OCP.BRep import BRep_Tool as _BT
    on = _np(ext.PointOnShape2(1))
    ad = BRepAdaptor_Curve(edge)
    if ext.SupportTypeShape2(1) == BRepExtrema_IsOnEdge:
        t = ext.ParOnEdgeS2(1)[0]
    else:                                   # the nearest point is one of the edge's end vertices
        t = _BT.Parameter_s(_as_vertex(ext.SupportOnShape2(1)), edge)
    p, v = gp_Pnt(), gp_Vec()
    ad.D1(t, p, v)
    d = np.array([v.X(), v.Y(), v.Z()])
    if np.linalg.norm(d) < 1e-12:
        raise KernelError("The edge has no direction at that point")
    return on, d / np.linalg.norm(d)


def surface_point_normal(face, pt=None):
    """(point, outward unit normal) on a face: the point of the face nearest `pt`, or its middle when pt is None."""
    from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
    from OCP.BRepGProp import BRepGProp_Face
    from OCP.BRep import BRep_Tool
    from OCP.BRepTools import BRepTools
    from OCP.gp import gp_Vec
    if pt is None:
        u0, u1, v0, v1 = BRepTools.UVBounds_s(face)
        u, v = (u0 + u1) / 2, (v0 + v1) / 2
    else:
        proj = GeomAPI_ProjectPointOnSurf(_pnt(pt), BRep_Tool.Surface_s(face))
        if proj.NbPoints() < 1:
            raise KernelError("Couldn't find that point on the surface")
        u, v = proj.LowerDistanceParameters()
    p, n = gp_Pnt(), gp_Vec()
    BRepGProp_Face(face).Normal(u, v, p, n)
    nv = np.array([n.X(), n.Y(), n.Z()])
    if np.linalg.norm(nv) < 1e-12:
        raise KernelError("The surface has no direction there")
    return _np(p), nv / np.linalg.norm(nv)


def vertex_points(shape):
    """Positions of a shape's vertices, in the same order the viewport numbers them."""
    return _vertices_np(shape)


def planar_face_plane(face, outward=False) -> Plane | None:
    """The plane a flat face lies in; None if it isn't flat. outward: its normal is the way the face really looks,
    on a mirrored face too (see outward_normal)."""
    ad = BRepAdaptor_Surface(face)
    if ad.GetType() != GeomAbs_Plane:
        return None
    pl = ad.Plane()
    pos = pl.Position()
    n = _np(pos.Direction())
    x = _np(pos.XDirection())
    if face.Orientation() == TopAbs_REVERSED:
        n = -n
    if outward and not pos.Direct():
        n = -n
    g = GProp_GProps()
    BRepGProp.SurfaceProperties_s(face, g)
    c = _np(g.CentreOfMass())
    # Sketch frame sits on the face centroid; pick an x-axis aligned with the world if possible
    for cand in (np.array([1.0, 0, 0]), np.array([0, 1.0, 0]), np.array([0, 0, 1.0])):
        proj = cand - (cand @ n) * n
        if np.linalg.norm(proj) > 0.3:
            x = proj / np.linalg.norm(proj)
            break
    origin = c - ((c - _np(pos.Location())) @ n) * n
    return Plane(origin, x, n)


def edge_line(edge):
    """(point, direction) if the edge is straight, else None."""
    ad = BRepAdaptor_Curve(edge)
    if ad.GetType() != GeomAbs_Line:
        return None
    ln = ad.Line()
    return _np(ln.Location()), _np(ln.Direction())


# --------------------------------------------------------------------------- sketch → regions

# --------------------------------------------------------------------------- sketch splines, text

def _clean_pts2d(pts, closed):
    """Spline points with repeats removed (an interpolating spline can't pass through one spot twice)."""
    out = []
    for q in pts:
        q = (float(q[0]), float(q[1]))
        if not out or math.hypot(q[0] - out[-1][0], q[1] - out[-1][1]) > 1e-7:
            out.append(q)
    if closed and len(out) > 2 and math.hypot(out[0][0] - out[-1][0], out[0][1] - out[-1][1]) < 1e-7:
        out.pop()
    return out


def pole_curve_2d(pts, closed=False, weights=None):
    """A B-spline that uses the points as its control polygon (it starts and ends on the end points and is pulled
    towards the others), cubic where there are enough points. weights: one per point for a rational curve: three
    points weighted 1, w, 1 make an exact conic. None if there aren't enough points."""
    from OCP.Geom2d import Geom2d_BSplineCurve
    from OCP.OCP.collections import Array1_gp_Pnt2d, Array1_double, Array1_int
    from OCP.gp import gp_Pnt2d
    q = [(float(x), float(y)) for x, y in pts]
    n = len(q)
    if n < (3 if closed else 2):
        return None
    deg = min(3, n - 1)
    poles = Array1_gp_Pnt2d(1, n)
    for i, (x, y) in enumerate(q, 1):
        poles.SetValue(i, gp_Pnt2d(x, y))
    if closed:                          # periodic: n + 1 knots, each once
        nk, mult_of = n + 1, (lambda i: 1)
    else:                               # clamped: the ends repeated degree + 1 times
        nk = n - deg + 1
        mult_of = (lambda i: deg + 1 if i in (1, nk) else 1)
    knots, mults = Array1_double(1, nk), Array1_int(1, nk)
    for i in range(1, nk + 1):
        knots.SetValue(i, float(i - 1))
        mults.SetValue(i, mult_of(i))
    try:
        if weights is not None and len(weights) == n:
            w = Array1_double(1, n)
            for i, v in enumerate(weights, 1):
                w.SetValue(i, max(float(v), 1e-6))
            return Geom2d_BSplineCurve(poles, w, knots, mults, deg, bool(closed))
        return Geom2d_BSplineCurve(poles, knots, mults, deg, bool(closed))
    except Exception:
        return None


def sketch_spline_2d(pts, closed=False, poles=False, weights=None):
    """The curve of a sketch spline: through its points, or (poles) using them as control points."""
    return pole_curve_2d(pts, closed, weights) if poles else spline_curve_2d(pts, closed)


def spline_curve_2d(pts, closed=False):
    """A smooth curve passing through the points (closed: a loop), as an OpenCascade 2D B-spline.
    None if there aren't enough points."""
    from OCP.Geom2dAPI import Geom2dAPI_Interpolate
    from OCP.OCP.collections import HArray1_gp_Pnt2d as TColgp_HArray1OfPnt2d
    from OCP.gp import gp_Pnt2d
    q = _clean_pts2d(pts, closed)
    if len(q) < (3 if closed else 2):
        return None
    arr = TColgp_HArray1OfPnt2d(1, len(q))
    for i, (x, y) in enumerate(q, 1):
        arr.SetValue(i, gp_Pnt2d(x, y))
    it = Geom2dAPI_Interpolate(arr, bool(closed), 1e-7)
    it.Perform()
    if not it.IsDone():
        return None
    return it.Curve()


def spline_sample(pts, closed=False, n=64, poles=False, weights=None) -> np.ndarray:
    """Points along the spline through `pts` (or with them as control points), for drawing (n per span, so it
    stays smooth however long)."""
    c = sketch_spline_2d(pts, closed, poles, weights)
    if c is None:
        return np.array([[float(x), float(y)] for x, y in pts]).reshape(-1, 2)
    spans = max(1, len(pts) - (0 if closed else 1))
    k = max(n // 2, 16) * spans
    a, b = c.FirstParameter(), c.LastParameter()
    out = np.empty((k + 1, 2))
    for i, t in enumerate(np.linspace(a, b, k + 1)):
        p = c.Value(t)
        out[i] = (p.X(), p.Y())
    return out


_FONT_CACHE: dict = {}


def text_shape(text, font="Arial", size=10.0, bold=False, italic=False):
    """Text as flat faces (one per glyph, letters like "o" with their holes), bottom-left at the origin in XY.
    Uses the computer's fonts; an unknown font falls back to one that exists."""
    key = (text, font, round(float(size), 6), bool(bold), bool(italic))
    hit = _FONT_CACHE.get(key)
    if hit is not None:
        return hit
    from OCP.StdPrs import StdPrs_BRepFont, StdPrs_BRepTextBuilder
    from OCP.Font import (Font_FA_Regular, Font_FA_Bold, Font_FA_Italic, Font_FA_BoldItalic,
                          Font_StrictLevel_Any)
    from OCP.TCollection import TCollection_AsciiString
    from OCP.NCollection import NCollection_String
    if not str(text).strip() or size <= 0:
        shp = TopoDS_Compound()
        BRep_Builder().MakeCompound(shp)
    else:
        aspect = (Font_FA_BoldItalic if bold and italic else Font_FA_Bold if bold else
                  Font_FA_Italic if italic else Font_FA_Regular)
        f = StdPrs_BRepFont()
        if not f.FindAndInit(TCollection_AsciiString(str(font or "Arial")), aspect, float(size),
                             Font_StrictLevel_Any):
            raise KernelError(f"No font available for the text (looked for {font})")
        shp = StdPrs_BRepTextBuilder().Perform(f, NCollection_String(str(text)), gp_Ax3())
    if len(_FONT_CACHE) > 200:
        _FONT_CACHE.clear()
    _FONT_CACHE[key] = shp
    return shp


def text_outlines(text, font="Arial", size=10.0, bold=False, italic=False) -> list:
    """The text's outlines as 2D polylines (bottom-left at the origin), for drawing in the sketch."""
    key = ("outl", text, font, round(float(size), 6), bool(bold), bool(italic))
    hit = _FONT_CACHE.get(key)
    if hit is not None:
        return hit
    shp = text_shape(text, font, size, bold, italic)
    out = [discretize_edge(e, max(size, 0.1) * 0.002)[:, :2].astype(float) for e in edges(shp)]
    out = [p for p in out if len(p) >= 2]
    _FONT_CACHE[key] = out
    return out


def text_extent(text, font="Arial", size=10.0, bold=False, italic=False):
    """(lo, hi) corners of the box around the text, in its own coordinates (bottom-left of the first letter
    at the origin). Empty text gets a small box so it can still be found and clicked."""
    shp = text_shape(text, font, size, bold, italic)
    if not edges(shp):
        return np.array([0.0, 0.0]), np.array([size * 0.6, size * 0.7])
    lo, hi = bbox(shp)
    return np.array([min(lo[0], 0.0), min(lo[1], 0.0)]), np.array([hi[0], max(hi[1], size * 0.7)])


def make_sketch_edges(plane: Plane, curves) -> list:
    """curves: list of dicts {'type': 'line'|'circle'|'arc', ...} in sketch (u, v) coordinates."""
    out = []
    ax3 = plane.gp_ax3()
    for c in curves:
        try:
            if c["type"] == "line":
                a = plane.to_world(*c["p1"])
                b = plane.to_world(*c["p2"])
                if np.linalg.norm(a - b) < 1e-7:
                    continue
                out.append(BRepBuilderAPI_MakeEdge(_pnt(a), _pnt(b)).Edge())
            elif c["type"] == "circle":
                if c["r"] < 1e-7:
                    continue
                ax2 = gp_Ax2(_pnt(plane.to_world(*c["c"])), ax3.Direction(), ax3.XDirection())
                out.append(BRepBuilderAPI_MakeEdge(gp_Circ(ax2, float(c["r"]))).Edge())
            elif c["type"] == "arc":
                p1 = plane.to_world(*c["p1"])
                pm = plane.to_world(*c["pm"])
                p2 = plane.to_world(*c["p2"])
                if min(np.linalg.norm(p1 - pm), np.linalg.norm(p2 - pm), np.linalg.norm(p1 - p2)) < 1e-7:
                    continue
                arc = GC_MakeArcOfCircle(_pnt(p1), _pnt(pm), _pnt(p2)).Value()
                out.append(BRepBuilderAPI_MakeEdge(arc).Edge())
            elif c["type"] == "spline":
                from OCP.GeomAPI import GeomAPI
                c2 = sketch_spline_2d(c["pts"], c.get("closed", False), c.get("poles", False), c.get("weights"))
                if c2 is None:
                    continue
                c3 = GeomAPI.To3d_s(c2, gp_Pln(ax3))
                out.append(BRepBuilderAPI_MakeEdge(c3).Edge())
            elif c["type"] == "ellipse":
                from OCP.gp import gp_Elips
                ax = np.asarray(c["major"], float)
                A, B = float(np.linalg.norm(ax)), abs(float(c["r"]))
                if A < 1e-7 or B < 1e-7:
                    continue
                u = ax / A
                if B > A:                       # OpenCascade wants the longer axis first
                    A, B, u = B, A, np.array([-u[1], u[0]])
                ctr = plane.to_world(*c["c"])
                xd = plane.to_world(*(np.asarray(c["c"], float) + u)) - ctr
                ax2 = gp_Ax2(_pnt(ctr), ax3.Direction(), _dir(xd))
                if abs(A - B) < 1e-9:
                    out.append(BRepBuilderAPI_MakeEdge(gp_Circ(ax2, A)).Edge())
                else:
                    out.append(BRepBuilderAPI_MakeEdge(gp_Elips(ax2, A, B)).Edge())
            elif c["type"] == "ellipse_arc":
                from OCP.gp import gp_Elips
                ax = np.asarray(c["major"], float)
                A, B = float(np.linalg.norm(ax)), abs(float(c["r"]))
                if A < 1e-7 or B < 1e-7:
                    continue
                u = ax / A
                t1, t2 = float(c["t1"]), float(c["t2"])
                if B > A:                       # longer axis first; the angles turn back a quarter with it
                    A, B, u = B, A, np.array([-u[1], u[0]])
                    t1, t2 = t1 - math.pi / 2, t2 - math.pi / 2
                ctr = plane.to_world(*c["c"])
                xd = plane.to_world(*(np.asarray(c["c"], float) + u)) - ctr
                ax2 = gp_Ax2(_pnt(ctr), ax3.Direction(), _dir(xd))
                curve = gp_Circ(ax2, A) if abs(A - B) < 1e-9 else gp_Elips(ax2, A, B)
                out.append(BRepBuilderAPI_MakeEdge(curve, t1, t2).Edge())
            elif c["type"] == "text":
                out.extend(edges(_place_text(plane, c)))
        except Exception:
            continue
    return out


def sketch_regions(plane: Plane, curves) -> list:
    """Split the sketch plane by all sketch curves and return every bounded region as a face.

    This mirrors Onshape: overlapping profiles give separate, individually selectable regions.
    """
    edges_ = make_sketch_edges(plane, curves)
    if not edges_:
        return []
    lo, hi = bbox(compound(edges_))
    pts = [plane.to_local(p) for p in (lo, hi, [lo[0], hi[1], lo[2]], [hi[0], lo[1], hi[2]],
                                       [lo[0], lo[1], hi[2]], [hi[0], hi[1], lo[2]])]
    us = [p[0] for p in pts]
    vs = [p[1] for p in pts]
    margin = max(max(us) - min(us), max(vs) - min(vs), 1.0) * 0.5 + 10
    u0, u1, v0, v1 = min(us) - margin, max(us) + margin, min(vs) - margin, max(vs) + margin
    big = BRepBuilderAPI_MakeFace(gp_Pln(plane.gp_ax3()), u0, u1, v0, v1).Face()
    sp = BRepAlgoAPI_Splitter()
    sp.SetArguments(_list([big]))
    sp.SetTools(_list(edges_))
    sp.SetFuzzyValue(1e-6)
    sp.Build()
    if not sp.IsDone():
        return []
    regions = []
    tol = 1e-4 * margin
    for f in faces(sp.Shape()):
        # the piece outside every curve reaches the big face's edge: not a region. Tested on its corners in the
        # plane — a world bounding box can't tell on a tilted plane (a 3-point plane, #174)
        if any(abs(u - u0) < tol or abs(u - u1) < tol or abs(w - v0) < tol or abs(w - v1) < tol
               for u, w in (plane.to_local(v) for v in _vertices_np(f))):
            continue
        regions.append(_join_split_edges(f))
    glyphs = _text_glyph_faces(plane, curves)
    if glyphs:
        regions = [f for f in regions if not _is_letter_hole(f, glyphs)]
    return regions


def outline_key(face) -> tuple:
    """What tells one flat face from another: the way it faces and points along its edges, to 1e-6 mm."""
    def at(p):
        return round(p.X(), 6) + 0.0, round(p.Y(), 6) + 0.0, round(p.Z(), 6) + 0.0
    out = []
    for e in edges(face):
        c = BRepAdaptor_Curve(e)
        a, b = c.FirstParameter(), c.LastParameter()
        kind = c.GetType()
        n = 1 if kind == GeomAbs_Line else 3 if kind == GeomAbs_Circle else 24    # (a spline can change in one part)
        out.append(tuple(at(c.Value(a + (b - a) * k / n)) for k in range(n + 1)))
    return (at(BRepAdaptor_Surface(face).Plane().Axis().Direction()), face.Orientation() == TopAbs_REVERSED,
            tuple(sorted(out)))


def _join_split_edges(face):
    """A region with its boundary pieces of one curve joined where nothing else meets them — chiefly a circle's
    own start point, which isn't a corner: without this an extruded round wall is two faces with an edge between
    them that Onshape doesn't have (and that a later boolean, merging them, makes "disappear", #90)."""
    try:
        u = ShapeUpgrade_UnifySameDomain(face, True, False, False)
        u.Build()
        out = u.Shape()
        fs = faces(out)
        if len(fs) != 1 or len(edges(fs[0])) >= len(edges(face)):
            return face
        if abs(face_info(fs[0])["area"] - face_info(face)["area"]) > 1e-7 * max(face_info(face)["area"], 1.0):
            return face
        return fs[0]
    except Exception:
        return face


def _place_text(plane: Plane, c):
    """The text shape of a sketch text curve, moved and turned to where it sits on the sketch plane."""
    shp = text_shape(*c["key"])
    t_rot = gp_Trsf()
    t_rot.SetRotation(gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), math.radians(c.get("angle", 0.0)))
    t_mov = gp_Trsf()
    t_mov.SetTranslation(gp_Vec(float(c["p"][0]), float(c["p"][1]), 0.0))
    t_pl = gp_Trsf()
    t_pl.SetDisplacement(gp_Ax3(), plane.gp_ax3())        # sketch (u, v) -> the sketch plane in 3D
    return BRepBuilderAPI_Transform(shp, t_pl.Multiplied(t_mov.Multiplied(t_rot)), True).Shape()


def _text_glyph_faces(plane: Plane, curves) -> list:
    out = []
    for c in curves:
        if c.get("type") == "text":
            try:
                out.extend(faces(_place_text(plane, c)))
            except Exception:
                pass
    return out


def _is_letter_hole(region, glyphs) -> bool:
    """True for the empty middle of a letter (the inside of an "o", "e", "A" …): a sketch region that sits
    inside a letter's outline but isn't part of the letter. Extruding text then gives letters, not discs."""
    from OCP.BRepClass import BRepClass_FaceClassifier
    from OCP.TopAbs import TopAbs_IN, TopAbs_ON
    m = tessellate(region)
    if not len(m.tris):
        return False
    tri = m.verts[m.tris]
    area = np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
    q = tri[int(np.argmax(area))].mean(0)                    # a point well inside the region
    p = _pnt(q)
    for g in glyphs:
        lo, hi = bbox(g)
        if np.any(q < lo - 1e-6) or np.any(q > hi + 1e-6):
            continue
        if BRepClass_FaceClassifier(g, p, 1e-7).State() in (TopAbs_IN, TopAbs_ON):
            return False                                     # part of a letter
        try:
            outer = BRepBuilderAPI_MakeFace(BRepTools_OuterWire(g)).Face()
        except Exception:
            continue
        if BRepClass_FaceClassifier(outer, p, 1e-7).State() == TopAbs_IN:
            return True                                      # inside the letter's outline, not the letter
    return False


def BRepTools_OuterWire(face):
    from OCP.BRepTools import BRepTools
    return BRepTools.OuterWire_s(face)


def _vertices_np(shape):
    m = TopTools_IndexedMapOfShape()
    TopExp.MapShapes_s(shape, TopAbs_VERTEX, m)
    return [_np(BRep_Tool.Pnt_s(_as_vertex(m.FindKey(i)))) for i in range(1, m.Size() + 1)]


# --------------------------------------------------------------------------- solid features

def _any_touch(shapes) -> bool:
    """Might any two of these touch, going by their boxes? (The letters of a text don't.)"""
    boxes = [bbox(s) for s in shapes]
    lo, hi = np.array([b[0] for b in boxes], float), np.array([b[1] for b in boxes], float)
    near = np.all((lo[:, None] <= hi[None, :] + 1e-6) & (lo[None, :] <= hi[:, None] + 1e-6), axis=2)
    return int(near.sum()) > len(boxes)


def swept_together(profile_faces, sweep):
    """Each profile swept (sweep(face) -> shape) and the results joined. Where OpenCascade joins them wrongly — many
    touching regions of one sketch can give a missing or an endless piece (#150) — the profiles are joined first and
    then swept, if that comes to the volume they have between them."""
    parts = [sweep(f) for f in profile_faces]
    if len(parts) < 2 or not all(solids(s) for s in parts) or not _any_touch(profile_faces):
        return combine(parts)
    vols = [volume(s) for s in parts]
    total = sum(vols)
    tol = (3e-4 if any(_has_freeform(s) for s in parts) else 1e-6) * total + 1e-9      # (as exact as volume() is)
    whole = failed = None
    try:
        whole = combine(parts)
        v = volume(whole)
        if abs(v - total) <= tol and is_valid(whole):
            return whole
        wrong = not (max(vols) - tol <= v <= total + tol)
    except KernelError as exc:
        failed, wrong = exc, True
    try:                                        # (profiles that overlap also come to less than their total)
        outline = profile_faces[0]
        for f in profile_faces[1:]:
            outline = fuse(outline, f)
        again = combine([sweep(f) for f in faces(outline)])
        v = volume(again)
        if (abs(v - total) <= tol or (wrong and max(vols) - tol <= v <= total + tol)) and is_valid(again):
            return again
    except KernelError:
        pass
    if failed is not None:
        raise failed
    return whole


def extrude(profile_faces, direction: np.ndarray, depth: float, symmetric=False, depth2: float = 0.0):
    if not profile_faces:
        raise KernelError("Select sketch regions or a planar face to extrude")
    if abs(depth) < 1e-9 and abs(depth2) < 1e-9:
        raise KernelError("Depth must be non-zero")
    if abs(depth + (0.0 if symmetric else depth2)) < 2e-7:       # (OpenCascade makes nothing thinner than 1e-7: #179)
        raise KernelError("That depth is too small to make anything — use a bigger one")
    d = np.asarray(direction, float)
    d = d / np.linalg.norm(d)

    def sweep(f):
        start = f
        if symmetric:
            total = depth
            start = translate(f, -d * total / 2)
            vec = d * total
        elif depth2:
            start = translate(f, -d * depth2)
            vec = d * (depth + depth2)
        else:
            vec = d * depth
        mk = BRepPrimAPI_MakePrism(start, _vec(vec))
        mk.Build()
        if not mk.IsDone():
            raise KernelError("Extrude failed")
        return mk.Shape()
    return swept_together(profile_faces, sweep)


def revolve(profile_faces, axis_p, axis_d, angle_deg: float, symmetric=False, back: float = 0.0):
    """back: start that many degrees behind the profile (two directions: angle_deg is then the total)."""
    if not profile_faces:
        raise KernelError("Select sketch regions to revolve")
    if abs(angle_deg) < 1e-6:                                    # (#179)
        raise KernelError("The angle must be more than 0°")
    ax = gp_Ax1(_pnt(axis_p), _dir(axis_d))
    ang = math.radians(angle_deg)

    def sweep(f):
        start = f
        if symmetric and angle_deg < 360:
            start = rotate(f, axis_p, axis_d, -angle_deg / 2)
        elif back:
            start = rotate(f, axis_p, axis_d, -back)
        if abs(angle_deg) >= 360 - 1e-9:
            mk = BRepPrimAPI_MakeRevol(start, ax)
        else:
            mk = BRepPrimAPI_MakeRevol(start, ax, ang)
        mk.Build()
        if not mk.IsDone():
            raise KernelError("Revolve failed (does the profile cross the axis?)")
        return mk.Shape()
    return swept_together(profile_faces, sweep)


# --------------------------------------------------------------------------- "up to" end conditions

def interior_point(face) -> np.ndarray:
    """A point well inside a face (the middle of its largest mesh triangle — safe for C or O shapes)."""
    m = tessellate(face)
    if not len(m.tris):
        lo, hi = bbox(face)
        return (lo + hi) / 2
    tri = m.verts[m.tris].astype(float)
    area = np.linalg.norm(np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0]), axis=1)
    return tri[int(np.argmax(area))].mean(0)


def termination_face(face, offset=0.0, start_point=None, size=1e4):
    """A face to stop an extrude at: the whole (extended) surface of `face`, moved `offset` towards
    `start_point` (a positive offset stops short of the face). Planes become a big square."""
    from OCP.BRepAdaptor import BRepAdaptor_Surface
    from OCP.Geom import Geom_OffsetSurface
    pl = planar_face_plane(face)
    if pl is not None:
        return termination_plane(pl, offset, start_point, size)
    surf = BRep_Tool.Surface_s(face)
    if abs(offset) > 1e-12:
        cands = [Geom_OffsetSurface(surf, float(offset)), Geom_OffsetSurface(surf, -float(offset))]
        if start_point is not None:
            def dist(sf):
                from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
                pr = GeomAPI_ProjectPointOnSurf(_pnt(start_point), sf)
                return pr.LowerDistance() if pr.NbPoints() else 1e18
            cands.sort(key=dist)
        surf = cands[0]
    u0, u1, v0, v1 = surf.Bounds()
    clamp = lambda x: max(-size, min(size, x))             # noqa: E731
    mk = BRepBuilderAPI_MakeFace(surf, clamp(u0), clamp(u1), clamp(v0), clamp(v1), 1e-6)
    if not mk.IsDone():
        raise KernelError("Can't extend that face to stop at")
    return mk.Face()


def termination_plane(pl: Plane, offset=0.0, start_point=None, size=1e4):
    n = np.asarray(pl.normal, float)
    o = np.asarray(pl.origin, float)
    if abs(offset) > 1e-12:
        side = 1.0
        if start_point is not None and float((np.asarray(start_point, float) - o) @ n) < 0:
            side = -1.0
        o = o + n * side * float(offset)
    p2 = Plane(o, pl.xdir, n)
    return BRepBuilderAPI_MakeFace(gp_Pln(p2.gp_ax3()), -size, size, -size, size).Face()


def keep_piece_from(long_body, tool, seed) -> object:
    """Cut `long_body` (a profile swept too far) with `tool` and keep the piece that contains `seed` (a point
    just past the profile): the sweep up to where it first meets the tool."""
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.TopAbs import TopAbs_IN
    sp = BRepAlgoAPI_Splitter()
    sp.SetArguments(_list([long_body]))
    sp.SetTools(_list([tool]))
    sp.SetFuzzyValue(1e-7)
    sp.Build()
    if not sp.IsDone():
        raise KernelError("Couldn't find where the extrude meets that")
    pieces = solids(sp.Shape())
    if len(pieces) < 2:
        raise KernelError("It never reaches that — check the direction (click the arrow to flip it) or pick another")
    for sol in pieces:
        cl = BRepClass3d_SolidClassifier(sol, _pnt(seed), 1e-7)
        if cl.State() == TopAbs_IN:
            return sol
    raise KernelError("Couldn't find where the extrude meets that")


def reaches_end(piece, end) -> bool:
    """Does a piece kept by keep_piece_from / keep_sheet_from run on to the far end of the long sweep (`end`: the
    profile moved there)? Then what should have stopped it covers only part of the profile, and the sweep went
    round it (#179)."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    if end.ShapeType() == TopAbs_FACE:
        pts = [interior_point(f) for f in faces(piece) if planar_face_plane(f) is not None]
    else:
        lines = [np.asarray(discretize_edge(e), float).reshape(-1, 3) for e in edges(piece)]
        pts = [(q[(len(q) - 1) // 2] + q[(len(q) - 1) // 2 + 1]) / 2 if len(q) == 2 else q[len(q) // 2]
               for q in lines if len(q) > 1]
    for q in pts:
        dd = BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(_pnt(q)).Vertex(), end)
        if dd.IsDone() and dd.Value() < 1e-5:
            return True
    return False


def keep_sheet_from(long_sheet, tool, start):
    """The surface version of keep_piece_from: cut a sheet (curves swept too far) with `tool` and keep the
    pieces still joined to the start curves `start` — the surface up to where it first meets the tool."""
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    sp = BRepAlgoAPI_Splitter()
    sp.SetArguments(_list([long_sheet]))
    sp.SetTools(_list([tool]))
    sp.SetFuzzyValue(1e-7)
    sp.Build()
    if not sp.IsDone():
        raise KernelError("Couldn't find where the surface meets that")
    pieces = faces(sp.Shape())
    if len(pieces) <= len(faces(long_sheet)):
        raise KernelError("It never reaches that — check the direction (click the arrow to flip it) or pick another")
    keep = []
    for f in pieces:
        dd = BRepExtrema_DistShapeShape(f, start)
        if dd.IsDone() and dd.Value() < 1e-6:
            keep.append(f)
    if not keep:
        raise KernelError("Couldn't find where the surface meets that")
    return keep[0] if len(keep) == 1 else compound(keep)


def ray_hits(shape, origin, direction):
    """Distances along a ray (origin, direction) at which it crosses the shape's faces, nearest first."""
    from OCP.BRepIntCurveSurface import BRepIntCurveSurface_Inter
    from OCP.gp import gp_Lin
    d = np.asarray(direction, float) / np.linalg.norm(direction)
    it = BRepIntCurveSurface_Inter()
    it.Init(shape, gp_Lin(_pnt(origin), _dir(d)), 1e-7)
    out = []
    while it.More():
        out.append(float(it.W()))
        it.Next()
    return sorted(out)


def rotate_point(q, axis_p, axis_d, angle_deg):
    """A point turned about an axis (right-hand rule)."""
    t = gp_Trsf()
    t.SetRotation(gp_Ax1(_pnt(axis_p), _dir(axis_d)), math.radians(angle_deg))
    r = _pnt(q).Transformed(t)
    return np.array([r.X(), r.Y(), r.Z()])


def angle_about(a, b, axis_p, axis_d) -> float:
    """How far (degrees, 0..360, right-hand rule) point a must turn about the axis to line up with point b."""
    d = np.asarray(axis_d, float) / np.linalg.norm(axis_d)
    o = np.asarray(axis_p, float)
    va, vb = np.asarray(a, float) - o, np.asarray(b, float) - o
    va, vb = va - (va @ d) * d, vb - (vb @ d) * d
    ang = math.degrees(math.atan2(float(np.cross(va, vb) @ d), float(va @ vb)))
    return ang % 360.0


def translate(shape, v):
    t = gp_Trsf()
    t.SetTranslation(_vec(v))
    return BRepBuilderAPI_Transform(shape, t, True).Shape()


def rotate(shape, p, d, angle_deg):
    t = gp_Trsf()
    t.SetRotation(gp_Ax1(_pnt(p), _dir(d)), math.radians(angle_deg))
    return BRepBuilderAPI_Transform(shape, t, True).Shape()


def mirror(shape, plane: Plane):
    t = gp_Trsf()
    t.SetMirror(gp_Ax2(_pnt(plane.origin), _dir(plane.normal)))
    return BRepBuilderAPI_Transform(shape, t, True).Shape()


def _solid_volume(shape):
    try:
        return rough_volume(shape) if solids(shape) else None
    except Exception:
        return None


def _plausible(cls, a, b, res):
    """Rough volume sanity check on a boolean result (catches gross failures such as a cut that
    returned nothing or swelled the part)."""
    va, vb = _solid_volume(a), _solid_volume(b)
    if va is None or vb is None:
        return True                      # not solids: nothing to check against
    vr = _solid_volume(res)
    if vr is None:
        vr = 0.0                         # an empty result is only right if the volume really vanished
    tol = 0.03 * (va + vb) + 1e-9
    if cls is BRepAlgoAPI_Cut:
        return va - vb - tol <= vr <= va + tol
    if cls is BRepAlgoAPI_Fuse:
        return max(va, vb) - tol <= vr <= va + vb + tol
    return vr <= min(va, vb) + tol


def _repair(shape):
    """OpenCascade's shape healer; returns the fixed shape only if it is now valid."""
    from OCP.ShapeFix import ShapeFix_Shape
    try:
        fx = ShapeFix_Shape(shape)
        fx.SetPrecision(1e-7)
        fx.SetMaxTolerance(1e-4)
        fx.Perform()
        out = fx.Shape()
        return out if is_valid(out) else None
    except Exception:
        return None


def heal(shape):
    """The shape, repaired if OpenCascade's checker finds it invalid (and the repair makes it valid); otherwise
    unchanged. Invalid solids make later fillets, chamfers and shells fail at every size."""
    try:
        if shape is None or is_valid(shape):
            return shape
    except Exception:
        return shape
    fixed = _repair(shape)
    return fixed if fixed is not None else shape


def _run_boolean(cls, a, b, fuzzy, preset):
    if preset:                     # settings applied before the operation runs
        op = cls()
        op.SetArguments(_list([a]))
        op.SetTools(_list([b]))
        op.SetFuzzyValue(fuzzy)
        op.SetRunParallel(True)    # same result, spread over the CPU cores (threads: several plugs at once)
        op.Build()
    else:                          # the original one-step form (runs with its own defaults)
        op = cls(a, b)
        op.SetFuzzyValue(fuzzy)
        op.SetRunParallel(True)
        op.Build()
    return op.Shape() if op.IsDone() else None


def _boolean(cls, a, b, check=False, single=False, volume_check=False):
    """check=True: careful mode for delicate geometry such as threads — the result must be a valid
    shape (OpenCascade's healer is tried on tolerance blemishes) and not empty, and exact tolerances
    are tried first. single=True: the result must be one solid (the pieces were meant to merge).
    volume_check=True: also a rough volume sanity check."""
    if not check:
        res = _run_boolean(cls, a, b, 1e-6, False)
        if res is None:
            raise KernelError("Boolean operation failed")
        res = clean(res)
        if solids(res) and not is_valid(res):
            # e.g. a part and its mirror image joined at the mirror plane (#150 case 7): an invalid face at the seam
            # that OpenCascade's healer fixes; left as it was, later features fail on it or give nonsense
            res = _repair(res) or res
        return res
    want_solid = bool(solids(a)) and cls is not BRepAlgoAPI_Common
    for fuzzy, preset in ((0.0, True), (1e-7, True), (1e-5, True), (1e-6, False)):
        r = _run_boolean(cls, a, b, fuzzy, preset)
        if r is None:
            continue
        if not is_valid(r):
            r = _repair(r)               # usually just edge tolerances at the new cut edges
            if r is None:
                continue
        n = len(solids(r))
        if (want_solid and n == 0) or (single and n != 1):
            continue
        if volume_check and not _plausible(cls, a, b, r):
            continue
        return r
    raise KernelError("Boolean operation failed")


def fuse(a, b, check=False, single=False, volume_check=False):
    return _boolean(BRepAlgoAPI_Fuse, a, b, check, single, volume_check)


def cut(a, b, check=False, volume_check=False):
    return _boolean(BRepAlgoAPI_Cut, a, b, check, False, volume_check)


def common(a, b, check=False, volume_check=False):
    return _boolean(BRepAlgoAPI_Common, a, b, check, False, volume_check)


def combine(shapes):
    """Results of moving several profiles: solids are fused into one body; surfaces (from curves) are kept side
    by side in a compound — fusing open sheets isn't meaningful."""
    shapes = [s for s in shapes if s is not None]
    if not shapes:
        return None
    if all(solids(s) for s in shapes):
        return fuse_all(shapes)
    return shapes[0] if len(shapes) == 1 else compound(shapes)


def sweep_curves(wires, path_wire, control=None):
    """Surfaces made by sweeping curves (wires) along a path."""
    return combine([_pipe_shell(path_wire, w, control, solid=False) for w in wires])


def fuse_all(shapes):
    shapes = [s for s in shapes if s is not None]
    if not shapes:
        return None
    acc = shapes[0]
    for s in shapes[1:]:
        acc = fuse(acc, s)
    return acc


def intersects(a, b) -> bool:
    la, ha = bbox(a)
    lb, hb = bbox(b)
    if np.any(ha < lb - 1e-6) or np.any(hb < la - 1e-6):
        return False
    try:
        c = common(a, b)
        return volume(c) > 1e-9
    except KernelError:
        return False


def touches_or_intersects(a, b) -> bool:
    la, ha = bbox(a)
    lb, hb = bbox(b)
    if np.any(ha < lb - 1e-6) or np.any(hb < la - 1e-6):
        return False
    try:
        f = fuse(a, b)
        return len(solids(f)) < len(solids(a)) + len(solids(b))
    except KernelError:
        return False


def _blend_ok(before, after):
    """A fillet / chamfer result we can trust: a valid solid with no more pieces than before. OpenCascade sometimes
    'succeeds' with a too-big radius and returns overlapping, self-intersecting rounds instead of failing."""
    try:
        if after is None or after.IsNull() or not is_valid(after):
            return False
        if len(solids(after)) > max(1, len(solids(before))):
            return False
        v = volume(after)
        return v > 1e-9 and abs(v - volume(before)) < volume(before)
    except Exception:
        return False


class BlendStuck(KernelError):
    """OpenCascade didn't finish a fillet or chamfer in the time allowed."""

    def __init__(self):
        from . import blend_worker
        super().__init__(f"Gave up after {blend_worker.LIMIT:g} seconds: the geometry engine got stuck on these edges. "
                         "Try a different size, or fewer edges at a time.")


class _Calls:
    """Stands in for OpenCascade's fillet / chamfer maker: notes the edges added to it."""

    def __init__(self):
        self.calls = []

    def Add(self, *a):
        self.calls.append(("Add", a))

    def AddDA(self, *a):
        self.calls.append(("AddDA", a))


_stuck = []                 # the latest blends that got stuck: (kind, shape, calls) — not waited for again
_STUCK_MAX = 8
_BLEND_MAKERS = {"fillet": BRepFilletAPI_MakeFillet, "chamfer": BRepFilletAPI_MakeChamfer}


def _blend_pack(shape) -> bytes:
    import io
    from OCP.BinTools import BinTools
    b = io.BytesIO()
    BinTools.Write_s(shape, b)
    return b.getvalue()


def _blend_unpack(data: bytes):
    import io
    from OCP.BinTools import BinTools
    from OCP.TopoDS import TopoDS_Shape
    s = TopoDS_Shape()
    BinTools.Read_s(s, io.BytesIO(data))
    return s


def _blend_maker(kind, shape, calls):
    mk = _BLEND_MAKERS[kind](shape)
    for name, args in calls:
        getattr(mk, name)(*args)
    return mk


def _blend_build(mk, shape):
    try:
        mk.Build()
    except Exception:
        return None
    if not mk.IsDone():
        return None
    out = mk.Shape()
    return out if _blend_ok(shape, out) else None


def _blend_calls(kind, shape, calls):
    """(In the helper process) the calls, with edges and faces given by number, done on the shape."""
    pools = {"e": edges(shape), "f": faces(shape)}
    calls = [(n, [pools[a[0]][a[1]] if isinstance(a, tuple) else a for a in args]) for n, args in calls]
    return _blend_build(_blend_maker(kind, shape, calls), shape)


def _blend_simple(mk, shape):
    """Only straight and round edges between flat, round and toroidal faces, in the whole smooth chains? OpenCascade
    does those quickly (they can fail, but they don't get stuck)."""
    from OCP.GeomAbs import (GeomAbs_Plane as P, GeomAbs_Cylinder as C, GeomAbs_Cone as N, GeomAbs_Sphere as S,
                             GeomAbs_Torus as T)
    owner = _edge_faces(shape)
    for i in range(1, mk.NbContours() + 1):
        for j in range(1, mk.NbEdges(i) + 1):
            e = mk.Edge(i, j)
            if BRepAdaptor_Curve(e).GetType() not in (GeomAbs_Line, GeomAbs_Circle):
                return False
            if any(BRepAdaptor_Surface(f).GetType() not in (P, C, N, S, T) for f in owner.get(e) or ()):
                return False
    return True


def _numbered(shape, calls):
    """The calls with their edges and faces replaced by numbers ("e", i) / ("f", i) — None if one isn't the shape's."""
    es, fs = edges(shape), faces(shape)
    out = []
    for name, args in calls:
        row = []
        for a in args:
            if not hasattr(a, "ShapeType"):
                row.append(float(a))
                continue
            kind, pool = ("f", fs) if a.ShapeType() == TopAbs_FACE else ("e", es)
            i = next((i for i, x in enumerate(pool) if x.IsSame(a)), None)
            if i is None:
                return None
            row.append((kind, i))
        out.append((name, row))
    return out


def _run_blend(kind, shape, calls, limit=None):
    """Do a fillet / chamfer; None if it doesn't work. Raises BlendStuck if OpenCascade doesn't finish: anything but a
    simple one is done in a helper process that can be stopped (see blend_worker)."""
    from . import blend_worker as W
    mk = _blend_maker(kind, shape, calls)
    if W.in_worker or _blend_simple(mk, shape):
        return _blend_build(mk, shape)
    num = _numbered(shape, calls)
    if num is None:
        return _blend_build(mk, shape)
    if any(k == kind and s.IsSame(shape) and n == num for k, s, n in _stuck):
        raise BlendStuck()
    try:
        got = W.ask(kind, _blend_pack(shape), num, limit)
    except W.Stuck:
        if limit is None:                                # (not if it was only given part of the time)
            _stuck.append((kind, shape, num))
            del _stuck[:-_STUCK_MAX]
        raise BlendStuck()
    except W.Failed:
        return None
    except OSError:
        return _blend_build(mk, shape)
    return None if got is None else _blend_unpack(got)


def _try_blend(make, shape, edge_list, size, add=None, limit=None):
    """Fillet / chamfer the edges; None if it doesn't work. add(mk, edge, size) adds one edge (default: one
    radius / distance); variable radii and two-distance chamfers pass their own."""
    rec = _Calls()
    for e in edge_list:
        if add is None:
            rec.Add(float(size), e)
        else:
            add(rec, e, float(size))
    return _run_blend("fillet" if make is BRepFilletAPI_MakeFillet else "chamfer", shape, rec.calls, limit)


def _largest_blend(make, shape, edge_list, size, add=None):
    """The largest size below `size` that works (binary search), or None — for a helpful error message. The whole
    search gets the time one blend does."""
    import time
    from . import blend_worker
    if len(edge_list) > 24:
        return None
    lo, hi, cut_short = 0.0, float(size), False
    end = time.monotonic() + blend_worker.LIMIT
    for _ in range(9):
        mid = (lo + hi) / 2
        left = end - time.monotonic()
        if left <= 0.1:
            cut_short = True
            break
        try:
            ok = _try_blend(make, shape, edge_list, mid, add, left) is not None
        except BlendStuck:
            cut_short = True
            break
        if ok:
            lo = mid
        else:
            hi = mid
    if cut_short and lo <= 1e-6:
        raise KernelError("That size doesn't work on these edges, and the search for one that does took too long. Try a "
                          "much smaller size, or fewer edges at a time.")
    return lo if lo > 1e-6 else None


def _nice_down(x):
    """Round down to a tidy number for the message (e.g. 39.06 -> 39, 2.47 -> 2.4)."""
    step = 1.0 if x >= 10 else 0.1 if x >= 1 else 0.01
    return math.floor(x / step) * step


def fillet(shape, edge_list, radius: float, radius2: float | None = None, propagate=True):
    """Round the edges (and the smooth chains they belong to). radius2: a variable fillet whose radius changes
    evenly from `radius` at one end of each chain to radius2 at the other. propagate False (Onshape's Tangent
    propagation off): round just the picked edges even where they carry on smoothly into others."""
    if not edge_list:
        raise KernelError("Select edges to fillet")
    if radius <= 0 or (radius2 is not None and radius2 <= 0):
        raise KernelError("Radius must be positive")
    if propagate is False and _has_smooth_neighbours(shape, edge_list):
        # OpenCascade's fillet always follows the smooth chain: cut the round along the picked edges instead
        if radius2 is not None:
            raise KernelError("A variable radius needs Tangent propagation — tick it, or use one radius")
        try:
            out = _chamfer_by_cut(shape, edge_list, radius, "round", smooth_ends=True)
        except KernelError:
            raise
        except Exception:
            out = None
        if out is None:
            raise KernelError("Without Tangent propagation only straight edges between flat faces can be rounded "
                              "on their own here — tick Tangent propagation to round the whole smooth chain")
        return out
    add = None
    if radius2 is not None:
        ratio = float(radius2) / float(radius)

        def add(mk, e, r):
            mk.Add(r, r * ratio, e)
    out = _try_blend(BRepFilletAPI_MakeFillet, shape, edge_list, radius, add)
    if out is None and not is_valid(shape):
        # a solid OpenCascade sees as invalid (left by an earlier feature) can't be rounded at any size:
        # repair it, and find the picked edges again on the repaired solid
        fixed = _repair(shape)
        if fixed is not None:
            moved = _same_edges(fixed, edge_list)
            if moved:
                shape, edge_list = fixed, moved
                out = _try_blend(BRepFilletAPI_MakeFillet, shape, edge_list, radius, add)
    if out is None:
        best = _largest_blend(BRepFilletAPI_MakeFillet, shape, edge_list, radius, add)
        if not best:
            raise KernelError("Couldn't round these edges at any size — they may meet very narrow faces or slivers "
                              "left by earlier features. Try picking the face instead, or a different edge.")
        raise KernelError(f"Fillet radius too large for these edges (the rounds would overlap or not fit) — the "
                          f"largest that works here is about {_nice_down(best):g} mm")
    return out


def fillet_specs(shape, specs):
    """Round several edges at once, each with its own radius: specs = [(edge, radius, radius2 or None)]. The
    result, or None if it doesn't work (same checks as fillet). Edges rounded together can meet at a corner
    that edges rounded one feature at a time can't (see features.run_fillet)."""
    return _run_blend("fillet", shape, [("Add", (float(r), e) if r2 is None else (float(r), float(r2), e))
                                        for e, r, r2 in specs])


def fillet_frame(shape, edge, t_frac=0.5):
    """At a point along an edge (t_frac of the way): (point, unit tangent, outward normals n1, n2 of its two faces,
    convex?) — or None for an edge without two faces (or where the faces' normals can't be found)."""
    fs = _faces_at_edge(shape, edge)
    if len(fs) != 2:
        return None
    ad = BRepAdaptor_Curve(edge)
    t0, t1 = ad.FirstParameter(), ad.LastParameter()
    pp, vv = gp_Pnt(), gp_Vec()
    ad.D1(t0 + (t1 - t0) * t_frac, pp, vv)
    p, tan = _np(pp), np.array([vv.X(), vv.Y(), vv.Z()])
    if np.linalg.norm(tan) < 1e-12:
        return None
    n1, n2 = _normal_at(fs[0], p), _normal_at(fs[1], p)
    if n1 is None or n2 is None or abs(float(np.dot(n1, n2))) > 1 - 1e-9:
        return None
    convex = edge_context(shape, edge)["convex"]
    return p, tan / np.linalg.norm(tan), n1, n2, convex is not False


def fillet_outline(shape, edge, radius, samples=16, arcs=(0.0, 0.5, 1.0)):
    """Where a round of `radius` on this edge would run, without making it (so it can be shown even when it's too
    big to make): the two lines where a ball rolled along the edge touches its faces, and arcs across the round at a
    few places. Returns a list of polylines (world points); [] when it can't be told."""
    lines_a, lines_b, cross = [], [], []
    r = float(radius)
    for k in range(samples + 1):
        f = k / samples
        fr = fillet_frame(shape, edge, f)
        if fr is None:
            return []
        p, t, n1, n2, convex = fr
        s = -1.0 if convex else 1.0                 # the ball sits inside an outside corner, outside an inside one
        A = np.array([n1, n2, t])
        try:
            c = p + np.linalg.solve(A, np.array([s * r, s * r, 0.0]))
        except np.linalg.LinAlgError:
            return []
        a, b = c - s * r * n1, c - s * r * n2       # where the ball touches each face
        lines_a.append(a)
        lines_b.append(b)
        if any(abs(f - x) < 0.5 / samples for x in arcs):
            u, v = a - c, b - c
            ang = math.acos(max(-1.0, min(1.0, float(np.dot(u, v)) / (r * r))))
            if ang < 1e-9:
                continue
            w = np.cross(np.cross(u, v), u)
            w = w / np.linalg.norm(w) * r
            cross.append(np.array([c + math.cos(ang * i / 12) * u + math.sin(ang * i / 12) * w for i in range(13)]))
    return [np.array(lines_a), np.array(lines_b)] + cross


def edges_on(shape, edge_list, tol=None):
    """For each edge, the edge of `shape` it lies along (the same curve, perhaps longer — an edge an earlier
    fillet or chamfer trimmed back); None if any of them isn't one of shape's edges trimmed (a fillet's own
    edge, say)."""
    from OCP.GeomAPI import GeomAPI_ProjectPointOnCurve
    lo, hi = bbox(shape)
    tol = tol or max(1e-6, 1e-6 * float(np.linalg.norm(hi - lo)))
    cands = []
    for b in edges(shape):
        try:
            ad = BRepAdaptor_Curve(b)
            t0, t1 = ad.FirstParameter(), ad.LastParameter()
            crv = BRep_Tool.Curve_s(b, t0, t1)            # (located: in the shape's own position)
        except Exception:
            continue
        if crv is None:
            continue
        cands.append((b, crv, min(t0, t1), max(t0, t1)))
    out = []
    for e in edge_list:
        pts = np.asarray(discretize_edge(e), float)
        samples = [pts[0], pts[len(pts) // 2], pts[-1]]
        found = None
        for b, crv, t0, t1 in cands:
            ok = True
            for q in samples:
                pr = GeomAPI_ProjectPointOnCurve(_pnt(q), crv, t0, t1)      # within the edge, not its extension
                if pr.NbPoints() == 0 or pr.LowerDistance() > tol:
                    ok = False
                    break
            if ok:
                found = b
                break
        if found is None:
            return None
        out.append(found)
    return out


def _has_smooth_neighbours(shape, edge_list):
    """True if any of the edges carries on smoothly into an edge that isn't one of them (round a fillet, say) —
    so a chamfer that follows tangent chains would bevel more than was picked."""
    from .selection_tools import tangent_edges
    all_e = edges(shape)
    picked = {i for i, e in enumerate(all_e) if any(e.IsSame(x) for x in edge_list)}
    for i in picked:
        if set(tangent_edges(shape, i)) - picked:
            return True
    return False


def chamfer(shape, edge_list, dist: float, mode="equal", dist2: float | None = None, angle: float | None = None,
            flip=False, propagate=None):
    """Bevel the edges. mode: 'equal' (dist on both faces), 'two' (dist on one face, dist2 on the other) or
    'angle' (dist on one face, at `angle` degrees to it). flip swaps which face is measured from.
    propagate (Onshape's Tangent propagation): True — the bevel follows each edge's smooth chain, or it's an
    error; False — just the picked edges, at any size; None (chamfers from before the option) — the chain if that
    works, else just the picked edges."""
    if not edge_list:
        raise KernelError("Select edges to chamfer")
    if dist <= 0 or (mode == "two" and (dist2 or 0) <= 0):
        raise KernelError("Distance must be positive")
    if mode == "angle" and not (0 < float(angle or 0) < 90):
        raise KernelError("Angle must be between 0° and 90°")
    add = None
    if mode in ("two", "angle"):
        owner = _edge_faces(shape)
        ratio = float(dist2) / float(dist) if mode == "two" else None

        def add(mk, e, d):
            fs = owner.get(e)
            if not fs:
                mk.Add(d, e)
                return
            face = fs[1] if flip and len(fs) > 1 else fs[0]
            if mode == "two":
                mk.Add(d, d * ratio, e, face)
            else:
                mk.AddDA(d, math.radians(float(angle)), e, face)
    if propagate is False and _has_smooth_neighbours(shape, edge_list):
        # just these edges, though they carry on smoothly into others: OpenCascade's chamfer always follows the
        # chain, so cut the bevel along the picked edges instead
        out = None
        try:
            out = _chamfer_by_cut(shape, edge_list, dist, mode, dist2, angle, flip, smooth_ends=True)
        except KernelError:
            raise
        except Exception:
            out = None
        if out is None:
            raise KernelError("Without Tangent propagation only straight edges between flat faces can be chamfered "
                              "on their own here — tick Tangent propagation to bevel the whole smooth chain")
        return out
    stuck = None
    try:
        out = _try_blend(BRepFilletAPI_MakeChamfer, shape, edge_list, dist, add)
    except BlendStuck as err:
        out, stuck = None, err
    if out is None and stuck is None and not is_valid(shape):
        fixed = _repair(shape)                       # (as for fillets: an invalid solid can't be bevelled)
        if fixed is not None:
            moved = _same_edges(fixed, edge_list)
            if moved:
                shape, edge_list = fixed, moved
                out = _try_blend(BRepFilletAPI_MakeChamfer, shape, edge_list, dist, add)
    if out is None and (propagate is None or not _has_smooth_neighbours(shape, edge_list)):
        # OpenCascade's chamfer often gives up where a straight edge between two flat faces runs into a
        # rounded corner (a fillet made earlier). Cut the bevel as a prism instead, carried on through the
        # rounded corner it runs into. (With Tangent propagation on and a smooth chain beyond the picked edges,
        # that would bevel less than asked for: an error instead, as in Onshape.)
        try:
            out = _chamfer_by_cut(shape, edge_list, dist, mode, dist2, angle, flip)
        except Exception:
            out = None
    if out is None and stuck is not None:
        raise stuck
    if out is None:
        best = _largest_blend(BRepFilletAPI_MakeChamfer, shape, edge_list, dist, add)
        if not best:
            raise KernelError("Couldn't chamfer these edges at any size — they may meet very narrow faces or slivers "
                              "left by earlier features. Try a different edge.")
        chain = propagate is True and _has_smooth_neighbours(shape, edge_list)
        raise KernelError(f"Chamfer too large for these edges (the cuts would overlap or not fit) — the largest "
                          f"that works here is about {_nice_down(best):g} mm"
                          + (". It carries on along the smooth chain from them (Tangent propagation): untick that "
                             "to bevel just the picked edges" if chain else ""))
    return out


def _same_edges(shape, edge_list):
    """The edges of `shape` that match `edge_list` by position (ends and middle), or None if any is missing."""
    def key(e):
        info = edge_info(e)
        lo, hi = bbox(e)
        return np.round(np.concatenate([np.asarray(info["c"]), lo, hi]), 4)
    pool = [(key(e), e) for e in edges(shape)]
    out = []
    for e in edge_list:
        k = key(e)
        hit = next((x for kk, x in pool if np.allclose(kk, k, atol=1e-3)), None)
        if hit is None:
            return None
        out.append(hit)
    return out


def _point_in(shape, pt):
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.TopAbs import TopAbs_IN
    return BRepClass3d_SolidClassifier(shape, _pnt(pt), 1e-7).State() == TopAbs_IN


def _smooth_continuation(shape, edge_list, end, way):
    """The edge (not one of edge_list) that carries straight on from `end` the way `way` goes (a tangent
    continuation: the next piece of a smooth chain), and which way it bends off the line — a unit vector, or None
    if it runs straight on. None if no edge carries on there."""
    end = np.asarray(end, float)
    for e in edges(shape):
        if any(e.IsSame(x) for x in edge_list):
            continue
        pts = discretize_edge(e)
        if len(pts) < 2:
            continue
        pts = np.asarray(pts, float)
        if float(np.linalg.norm(pts[0] - end)) < 1e-6:
            seq = pts
        elif float(np.linalg.norm(pts[-1] - end)) < 1e-6:
            seq = pts[::-1]
        else:
            continue
        tan = seq[1] - seq[0]
        if np.linalg.norm(tan) < 1e-12 or float(tan @ way) / np.linalg.norm(tan) < 1 - 1e-3:
            continue                                     # meets it at an angle: a corner, not a continuation
        mid = seq[len(seq) // 2] - end
        dev = mid - way * float(mid @ way)
        if float(np.linalg.norm(dev)) < 1e-6 * max(1.0, float(np.linalg.norm(mid))):
            return e, None
        return e, dev / np.linalg.norm(dev)
    return None


def _chamfer_by_cut(shape, edge_list, dist, mode="equal", dist2=None, angle=None, flip=False, smooth_ends=False):
    """A chamfer of straight, convex edges between two flat faces, made by cutting a prism along each edge
    (mode "round": a fillet of radius dist, the prism less a cylinder — for a fillet of just the picked edges).
    At an end where the edge runs into a rounded corner (faces that aren't flat), the cut carries on through the
    corner's material; elsewhere it stops at the end. None if the edges aren't all like that or the result is bad."""
    owner = _edge_faces(shape)
    lo, hi = bbox(shape)
    big = float(np.linalg.norm(np.asarray(hi) - np.asarray(lo))) + 1.0
    v_faces = {}                                     # faces round each end vertex, by position
    for f in faces(shape):
        for e in edges(f):
            info = edge_info(e)
            for key in ("p0", "p1"):
                if key in info:
                    v_faces.setdefault(tuple(np.round(info[key], 6)), []).append(f)
    tools = []
    removed = 0.0
    for e in edge_list:
        info = edge_info(e)
        if "p0" not in info:
            return None
        fs = owner.get(e) or []
        if len(fs) != 2:
            return None
        pls = [planar_face_plane(f) for f in fs]
        if any(pl is None for pl in pls):
            return None
        if flip:
            fs, pls = fs[::-1], pls[::-1]
        p0, p1 = np.asarray(info["p0"], float), np.asarray(info["p1"], float)
        L = float(np.linalg.norm(p1 - p0))
        t = (p1 - p0) / L
        mid = (p0 + p1) / 2
        us = []
        for f, pl in zip(fs, pls):                   # in each face, the way away from the edge
            u = np.cross(pl.normal, t)
            u /= np.linalg.norm(u)
            probe = mid + u * min(1e-3 * big, 0.05)
            if _dist_point_shape(probe, f) > 1e-5:
                u = -u
            us.append(u)
        u1, u2 = us
        d1 = float(dist)
        th = math.acos(max(-1.0, min(1.0, float(u1 @ u2))))      # the angle between the two faces, inside
        if mode == "round":                          # a fillet of radius dist: it meets each face s from the edge
            if not (1e-3 < th < math.pi - 1e-3):
                return None
            d1 = float(dist) / math.tan(th / 2)
            d2 = d1
        elif mode == "two":
            d2 = float(dist2)
        elif mode == "angle":                        # from A = d1 along face 1, at `angle` to face 1, to face 2
            a = math.radians(float(angle))
            # in the section plane: u1 = (1, 0), u2 = (cos th, sin th); A = (d1, 0); line A + k(-cos a, sin a)
            M = np.array([[-math.cos(a), -math.cos(th)], [math.sin(a), -math.sin(th)]])
            k, s_ = np.linalg.solve(M, np.array([-d1, 0.0]))
            d2 = abs(s_)
        else:
            d2 = d1
        A, B = mid + u1 * d1, mid + u2 * d2
        if _dist_point_shape(A, fs[0]) > 1e-6 * big or _dist_point_shape(B, fs[1]) > 1e-6 * big:
            return None                              # wider than the faces it cuts into
        if not _point_in(shape, (mid + A + B) / 3):  # a concave edge: a chamfer there adds material
            return None
        out = -(u1 + u2)
        out /= np.linalg.norm(out)
        reach = max(d1, d2)
        sec = [u1 * d1, u2 * d2, u2 * d2 + out * reach, u1 * d1 + out * reach]   # the bevel's section, round the edge

        def prism(a, b):
            pts = [a + q for q in sec]
            from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeFace
            from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
            poly = BRepBuilderAPI_MakePolygon()
            for q in pts:
                poly.Add(_pnt(q))
            poly.Close()
            face = BRepBuilderAPI_MakeFace(poly.Wire(), True).Face()
            return BRepPrimAPI_MakePrism(face, _vec(b - a)).Shape()

        ends = []
        for end, sgn in ((p0, -1.0), (p1, 1.0)):
            near = v_faces.get(tuple(np.round(end, 6)), [])
            rounded = any(planar_face_plane(f) is None for f in near)
            step = 0.01 * reach
            cont = _smooth_continuation(shape, edge_list, end, t * sgn) if smooth_ends else None
            if cont is not None:
                # Tangent propagation off, and the edge carries on smoothly into one that wasn't picked: the round
                # (or bevel) stops square at this end, as Onshape's does. Where that next edge bends back into
                # the material, Onshape can't end it there either and fails — so does this.
                bend = cont[1]
                if mode == "round" and bend is not None and float(bend @ out) < -1e-3:
                    raise KernelError("Without Tangent propagation this round can't stop where the edge carries on "
                                      "smoothly round the bend — tick Tangent propagation, or pick the whole "
                                      "smooth chain")
                ends.append(end)
                continue
            if rounded:
                # carry on through the corner's material that touches this end, but no further
                piece = common(shape, prism(end, end + t * sgn * big))
                ext = step
                for sol in solids(piece):
                    plo, phi = bbox(sol)
                    ds = [float((np.asarray(c) - end) @ (t * sgn)) for c in (plo, phi)]
                    if min(ds) < 1e-4 * big:
                        ext = max(ext, max(ds) + step)
            else:
                ext = step if not _point_in(shape, end + t * sgn * step) else 0.0
            ends.append(end + t * sgn * ext)
        tool = prism(ends[0], ends[1])
        if mode == "round":
            # the corner less the ball's path: what a fillet of radius dist takes away
            r = float(dist)
            bis = (u1 + u2) / np.linalg.norm(u1 + u2)
            centre = bis * (r / math.sin(th / 2))
            span = ends[1] - ends[0]
            ln = float(np.linalg.norm(span))
            tool = cut(tool, cylinder(ends[0] + centre - t * ln * 0.01, t, r, ln * 1.02))
            removed += (r * d1 - 0.5 * r * r * (math.pi - th)) * L
        else:
            removed += 0.5 * d1 * d2 * float(np.linalg.norm(np.cross(u1, u2))) * L
        tools.append(tool)
    res = cut(shape, compound(tools) if len(tools) > 1 else tools[0])
    if res is None or res.IsNull() or not is_valid(res) or len(solids(res)) != len(solids(shape)):
        return None
    gone = volume(shape) - volume(res)
    if gone < 0.5 * removed:                       # it must at least bevel the edges themselves
        return None
    return res


def _dist_point_shape(pt, shp):
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape
    ext = BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(_pnt(pt)).Vertex(), shp)
    return ext.Value() if ext.IsDone() else 1e9


class _EdgeFaces:
    """The faces each edge of a shape lies on."""

    def __init__(self, shape):
        self.fe = [(f, edges(f)) for f in faces(shape)]

    def get(self, e):
        return [f for f, es in self.fe if any(e.IsSame(x) for x in es)]


def _edge_faces(shape):
    return _EdgeFaces(shape)


def _thick_solid(shape, remove_faces, off):
    """OpenCascade's shell; None if it fails or makes a bad solid (it can turn a solid inside out)."""
    mk = BRepOffsetAPI_MakeThickSolid()
    try:
        mk.MakeThickSolidByJoin(shape, _list(remove_faces), off, 1e-4)
        mk.Build()
    except Exception:
        return None
    if not mk.IsDone():
        return None
    out = mk.Shape()
    try:
        if out.IsNull() or not is_valid(out) or volume(out) <= 1e-9:
            return None
    except Exception:
        return None
    return out


def _natural_faces_rebuilt(shape):
    """The solid with each round face (cone, cylinder, sphere, torus) that covers a plain rectangle of its surface
    made again from the surface and that rectangle — its edges then become true lines and circles. A loft between
    circles gives a cone whose seam is a Bézier curve and whose surface is a trimmed copy, which OpenCascade's
    offset (shell, thicken) can't work with. Returns (new solid, {index of a face in `shape`: its new face}), or
    None if nothing needed it or the rebuild didn't give a good solid."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Sewing, BRepBuilderAPI_MakeSolid
    from OCP.BRepTools import BRepTools
    from OCP.ShapeFix import ShapeFix_Solid
    from OCP.TopoDS import TopoDS
    from OCP.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Sphere, GeomAbs_Torus
    from OCP.TopAbs import TopAbs_SHELL
    fs = faces(shape)
    sew = BRepBuilderAPI_Sewing(1e-6)
    added, n = [], 0
    for f in fs:
        nf = f
        if BRepAdaptor_Surface(f).GetType() in (GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Sphere, GeomAbs_Torus):
            s = BRep_Tool.Surface_s(f)
            if s.DynamicType().Name() == "Geom_RectangularTrimmedSurface":
                s = s.BasisSurface()
            try:
                u0, u1, v0, v1 = BRepTools.UVBounds_s(f)
                cand = BRepBuilderAPI_MakeFace(s, u0, u1, v0, v1, 1e-7).Face()
                a0, a1 = face_info(f)["area"], face_info(cand)["area"]
                if abs(a0 - a1) <= 1e-6 * max(a0, 1.0):      # the face is the whole rectangle (no holes, trims)
                    cand.Orientation(f.Orientation())
                    nf, n = cand, n + 1
            except Exception:
                nf = f
        added.append(nf)
        sew.Add(nf)
    if not n:
        return None
    try:
        sew.Perform()
        sh = sew.SewedShape()
        if sh.ShapeType() != TopAbs_SHELL:
            return None
        sol = BRepBuilderAPI_MakeSolid(TopoDS.Shell(sh)).Solid()
        fx = ShapeFix_Solid(sol)
        fx.Perform()
        sol = fx.Solid()
    except Exception:
        return None
    if not is_valid(sol) or abs(volume(sol) - volume(shape)) > 1e-6 * max(abs(volume(shape)), 1.0):
        return None
    new_faces = faces(sol)
    mapping = {}
    for i, nf in enumerate(added):
        got = sew.Modified(nf)
        hit = next((g for g in new_faces if g.IsSame(got)), None)
        if hit is None:                                  # (fall back to where the face is)
            c = np.asarray(face_info(fs[i])["c"], float)
            hit = min(new_faces, key=lambda g: float(np.linalg.norm(np.asarray(face_info(g)["c"], float) - c)))
        mapping[i] = hit
    return sol, mapping


def _shell_at_fillet(shape, opening, t):
    """Cut a cavity made by offsetting the solid and extending its opening."""
    info = face_info(opening)
    if "n" not in info or len(solids(shape)) != 1:
        return None
    n, c = np.array(info["n"]), np.array(info["c"])
    rounds = []
    for edge in edges(opening):
        neighbours = [f for f in _faces_at_edge(shape, edge) if not f.IsSame(opening)]
        if len(neighbours) != 1:
            return None
        face = neighbours[0]
        side = face_info(face)
        if "n" in side and abs(n @ side["n"]) < 1e-7:
            continue
        # A convex round tangent to the opening has its axis one radius below it.
        if ("r" not in side or abs(n @ side["axis"]) > 1e-7
                or abs(n @ (c - side["axis_p"]) - side["r"]) > 1e-6):
            return None
        rounds.append(face)
    if not rounds:
        return None

    def extend(body, depth):
        caps = []
        for face in faces(body):
            fi = face_info(face)
            if "n" in fi and n @ fi["n"] > 1 - 1e-9 and abs(n @ (c - fi["c"]) - depth) < 1e-6:
                caps.append(face)
        if len(caps) != 1 or len(solids(body)) != 1:
            raise KernelError("Could not identify the opening")
        grown = move_face(body, caps[0], t)
        if not math.isclose(volume(grown) - volume(body), t * face_info(caps[0])["area"], rel_tol=1e-7):
            raise KernelError("Could not extend the opening")
        return grown

    # A round no larger than the wall disappears on the inside only. If all
    # disappear, extend first so a deep wall doesn't collapse the closed offset.
    small = [f for f in rounds if face_info(f)["r"] <= t]
    body = delete_faces(shape, small) if small else shape
    if len(small) == len(rounds):
        cavity = offset_solid(extend(body, 0), -t)
    else:
        cavity = extend(offset_solid(body, -t), t)
    if len(solids(cavity)) != 1 or not is_valid(cavity):
        return None
    tray = cut(shape, cavity, check=True)
    if len(solids(tray)) == 1 and math.isclose(volume(shape) - volume(tray), volume(cavity), rel_tol=1e-7):
        return tray
    return None


def _shell_sharp_inside(shape, opening, t):
    """An inward shell through one opening where the part has rounds no bigger than the wall (#150 case 11: R2
    corners, a 2.15 wall): their inside can't be offset (it would need a negative radius), so OpenCascade gives up.
    As Onshape: the inside gets sharp corners there. The cavity is the part with those rounds taken off, offset
    inwards, and run out through the opening; it's cut from the part, and checked. None if that doesn't apply."""
    info = face_info(opening)
    if "n" not in info or len(solids(shape)) != 1:
        return None
    n, c = np.array(info["n"], float), np.array(info["c"], float)
    small = [f for f in faces(shape) if "r" in face_info(f) and not f.IsSame(opening)
             and face_info(f)["r"] <= t + 1e-9 and face_info(f).get("type") in (1, 2, 3, 4)]
    if not small:
        return None
    try:
        body = delete_faces(shape, small)
    except KernelError:
        return None
    if body is None or len(solids(body)) != 1:
        return None
    try:
        inner = offset_solid(body, -t)
    except KernelError:
        return None
    if inner is None or len(solids(inner)) != 1:
        return None
    caps = [f for f in faces(inner) if "n" in face_info(f) and n @ face_info(f)["n"] > 1 - 1e-9
            and abs(n @ (c - face_info(f)["c"]) - t) < 1e-6]
    if len(caps) != 1:
        return None
    try:
        cavity = move_face(inner, caps[0], t + 1e-3 * max(1.0, t))    # (out through the opening)
        tray = cut(shape, cavity, check=True)
    except KernelError:
        return None
    if len(solids(tray)) != 1 or not is_valid(tray) or not volume(tray) < volume(shape):
        return None
    return tray


def shell(shape, remove_faces, thickness: float, outward=False):
    if thickness <= 0:
        raise KernelError("Thickness must be positive")
    off = thickness if outward else -thickness
    out = _thick_solid(shape, remove_faces, off)
    if out is None:
        # e.g. a loft between two circles: its cone has a Bézier seam OpenCascade can't offset — make its round
        # faces again from their surfaces and try once more
        got = _natural_faces_rebuilt(shape)
        if got is not None:
            sol, mapping = got
            fs = faces(shape)
            idx = [next((i for i, x in enumerate(fs) if x.IsSame(f)), None) for f in remove_faces]
            if None not in idx:
                out = _thick_solid(sol, [mapping[i] for i in idx], off)
    # OpenCascade can report success yet return the original solid at a tangent rim.
    unchanged = out is not None and math.isclose(volume(out), volume(shape))
    if unchanged and not outward and len(remove_faces) == 1:
        try:
            out = _shell_at_fillet(shape, remove_faces[0], thickness)
        except KernelError:
            out = None
    if out is not None and math.isclose(volume(out), volume(shape)):
        out = None                       # (never right: a shell always takes material away, or adds it outward)
    if out is None and not unchanged and not outward and len(remove_faces) == 1:
        out = _shell_sharp_inside(shape, remove_faces[0], thickness)     # rounds no bigger than the wall (#150)
    if out is None:
        if unchanged:
            raise KernelError("Shell left the part unchanged — try a smaller thickness, or shelling before "
                              "any fillets next to the removed faces")
        raise KernelError("Shell failed — try a smaller thickness")
    return out


def delete_faces(shape, faces, mode="heal"):
    """Remove faces from a body (for cleaning up imported parts): heal = the surrounding faces grow to close the
    gap (removes fillets, chamfers, bosses, holes), cap = fill the opening with a flat face, open = leave the
    void open (the result is an open shell)."""
    faces = list(faces)
    if not faces:
        raise KernelError("Select faces to delete")
    if mode == "heal":
        from OCP.BRepAlgoAPI import BRepAlgoAPI_Defeaturing
        try:
            d = BRepAlgoAPI_Defeaturing()
            d.SetShape(shape)
            for f in faces:
                d.AddFaceToRemove(f)
            d.Build()
            ok = d.IsDone()
        except Exception:
            ok = False
        if not ok or not solids(d.Shape()) or not is_valid(d.Shape()):
            raise KernelError("Couldn't heal over those faces — select the whole fillet / chamfer / hole, "
                              "or try Cap")
        return clean(d.Shape())
    from OCP.BRepTools import BRepTools_ReShape
    rs = BRepTools_ReShape()
    for f in faces:
        rs.Remove(f)
    from OCP.TopExp import TopExp_Explorer as _E
    from OCP.TopAbs import TopAbs_SHELL as _SH
    ex0 = _E(rs.Apply(shape), _SH)
    shells = []
    while ex0.More():                         # the body without those faces is an open shell, not a solid
        shells.append(ex0.Current())
        ex0.Next()
    if not shells:
        raise KernelError("Those faces can't be deleted from this part")
    opened = compound(shells)
    if mode == "open":
        return opened
    if mode == "cap":
        from OCP.ShapeAnalysis import ShapeAnalysis_FreeBounds
        from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_Sewing, BRepBuilderAPI_MakeSolid
        from OCP.TopExp import TopExp_Explorer as _Exp
        from OCP.TopAbs import TopAbs_WIRE, TopAbs_SHELL
        fb = ShapeAnalysis_FreeBounds(opened, 1e-5, False, False)
        sew = BRepBuilderAPI_Sewing(1e-4)
        sew.Add(opened)
        n = 0
        ex = _Exp(fb.GetClosedWires(), TopAbs_WIRE)
        while ex.More():
            mk = BRepBuilderAPI_MakeFace(_as_wire(ex.Current()), True)     # a flat cap over each opening
            if not mk.IsDone():
                raise KernelError("Can't cap that opening with a flat face — try Heal")
            sew.Add(mk.Face())
            n += 1
            ex.Next()
        if not n:
            raise KernelError("The faces leave no opening to cap")
        sew.Perform()
        res = sew.SewedShape()
        sh = _Exp(res, TopAbs_SHELL)
        if sh.More():
            sol = BRepBuilderAPI_MakeSolid(_as_shell(sh.Current()))
            if sol.IsDone() and is_valid(sol.Shape()):
                return sol.Shape()
        raise KernelError("Couldn't close the part after capping — try Heal or Leave open")
    raise KernelError("Unknown delete-face mode")


def outward_normal(face) -> np.ndarray | None:
    """The way a solid's flat face really looks, out of the solid; None if it isn't flat. face_info()["n"] and
    planar_face_plane() take it from the plane's axis, which on a mirrored face points into the solid; picks, sketches
    and extrudes saved before rely on that, so those are left as they are (#150; see features.ref_outward)."""
    ad = BRepAdaptor_Surface(face)
    if ad.GetType() != GeomAbs_Plane:
        return None
    pos = ad.Plane().Position()
    n = _np(pos.Direction())
    return -n if (face.Orientation() == TopAbs_REVERSED) == pos.Direct() else n


def move_face(shape, face, distance):
    """Push (distance > 0) or pull (distance < 0) a flat face along its normal, growing or cutting the body."""
    n = outward_normal(face)
    if n is None:
        raise KernelError("Move face works on flat faces")
    if abs(distance) < 1e-9:
        return shape
    if distance > 0:
        return clean(fuse(shape, extrude([face], n, distance)))
    out = clean(cut(shape, extrude([face], -n, -distance)))
    if solids(shape) and not solids(out):                        # (#179)
        raise KernelError("Moving the face that far leaves nothing of the part — use a smaller distance")
    return out


def offset_solid(shape, distance, face_list=None):
    """A solid grown (distance > 0) or shrunk by `distance` all round, its edges rounded as a true offset — or, with
    face_list, just those faces moved out (or in) by it."""
    from OCP.BRepOffsetAPI import BRepOffsetAPI_MakeOffsetShape
    from OCP.BRepOffset import BRepOffset_MakeOffset, BRepOffset_Skin
    from OCP.GeomAbs import GeomAbs_Arc, GeomAbs_Intersection
    from OCP.TopAbs import TopAbs_SHELL
    d = float(distance)
    if abs(d) < 1e-12:
        return shape
    out = None
    try:
        if face_list:
            mo = BRepOffset_MakeOffset()
            mo.Initialize(shape, 0.0, 1e-5, BRepOffset_Skin, False, False, GeomAbs_Intersection, False)
            for f in face_list:
                mo.SetOffsetOnFace(f, d)
            mo.MakeOffsetShape()
            if mo.IsDone():
                out = mo.Shape()
        else:
            mk = BRepOffsetAPI_MakeOffsetShape()
            mk.PerformByJoin(shape, d, 1e-5, BRepOffset_Skin, False, False, GeomAbs_Arc)
            if mk.IsDone():
                out = mk.Shape()
    except Exception:
        out = None
    if out is not None and out.IsNull():
        out = None
    if out is not None:
        sols = solids(out)
        if not sols:
            from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeSolid
            try:
                shells = []
                ex = TopExp_Explorer(out, TopAbs_SHELL)
                while ex.More():
                    shells.append(_as_shell(ex.Current()))
                    ex.Next()
                sols = [BRepBuilderAPI_MakeSolid(sh).Solid() for sh in shells]
            except Exception:
                sols = []
        out = compound(sols) if len(sols) > 1 else (sols[0] if sols else None)
    if face_list and out is None:
        # flat faces only: push each one out (or in) along its normal
        out = shape
        for f in face_list:
            out = move_face(out, f, d)
    if out is None or not is_valid(out) or volume(out) <= 1e-9:
        raise KernelError("Couldn't offset the tools by this much — try a smaller offset")
    return out


def offset_surface(face, distance):
    """A new surface (one face) at `distance` from `face`, measured along the face's outward normal (negative =
    the other way). Works on flat and curved faces; the result is a surface body, not a solid."""
    from OCP.BRepOffsetAPI import BRepOffsetAPI_MakeOffsetShape
    from OCP.TopExp import TopExp_Explorer as _E
    from OCP.TopAbs import TopAbs_FACE
    if abs(distance) < 1e-9:
        raise KernelError("Offset distance is zero")
    try:
        mk = BRepOffsetAPI_MakeOffsetShape()
        mk.PerformByJoin(face, float(distance), 1e-4)
        ok = mk.IsDone()
    except Exception:
        ok = False
    if not ok:
        raise KernelError("Couldn't offset that surface by this distance")
    ex = _E(mk.Shape(), TopAbs_FACE)
    faces = []
    while ex.More():
        faces.append(ex.Current())
        ex.Next()
    if not faces:
        raise KernelError("Couldn't offset that surface by this distance")
    return compound(faces)


# --------------------------------------------------------------------------- tessellation

@dataclass
class Mesh:
    verts: np.ndarray        # (n,3) float32
    normals: np.ndarray      # (n,3) float32
    tris: np.ndarray         # (m,3) uint32
    tri_face: np.ndarray     # (m,) face index for each triangle
    face_ranges: list = field(default_factory=list)   # per face (tri_start, tri_end)
    edge_polys: list = field(default_factory=list)    # per edge (k,3) polyline
    vertices: np.ndarray = field(default_factory=lambda: np.zeros((0, 3), np.float32))   # shape vertices, in order
    face_edges: list = field(default_factory=list)    # per face: indices (into edge_polys) of its boundary edges
    seam_polys: dict = field(default_factory=dict)    # edge index -> polyline of the seam edges (where a round face
    #                                                   closes on itself): edge_polys leaves them empty, so they can't
    #                                                   be picked; View ▸ Display ▸ Show seam edges draws these (#119)


def default_deflection(shape) -> float:
    """Linear mesh tolerance used for display: 0.1 % of the part's size."""
    lo, hi = bbox(shape)
    return max(float(np.linalg.norm(hi - lo)) * 0.001, 1e-3)


_INSTANCE_MESHES: dict = {}     # repeated parts (screws in an assembly STEP): the shared shape's mesh, built once


def _rigid_matrix(trsf):
    """4x4 matrix of a gp_Trsf, or None if it isn't a plain rotation + translation (scaled / mirrored)."""
    M = np.array([[trsf.Value(r, c) for c in range(1, 5)] for r in range(1, 4)], float)
    R = M[:, :3]
    if not np.allclose(R @ R.T, np.eye(3), atol=1e-9) or np.linalg.det(R) < 0:
        return None
    return M


def _moved_mesh(m: "Mesh", M) -> "Mesh":
    R, t = M[:, :3], M[:, 3]
    return Mesh((m.verts @ R.T + t).astype(np.float32), (m.normals @ R.T).astype(np.float32), m.tris,
                m.tri_face, list(m.face_ranges),
                [(np.asarray(e, float) @ R.T + t).astype(np.float32) if len(e) else e for e in m.edge_polys],
                (np.asarray(m.vertices, float) @ R.T + t).astype(np.float32).reshape(-1, 3), m.face_edges,
                {i: (np.asarray(e, float) @ R.T + t).astype(np.float32) for i, e in m.seam_polys.items()})


def tessellate(shape, lin_defl: float | None = None, ang_defl: float = 0.2) -> Mesh:
    if lin_defl is None and ang_defl == 0.2:
        ready = _ready_step_mesh(shape)
        if ready is not None:
            return ready
    loc = shape.Location()
    if not loc.IsIdentity():
        # A placed copy of a shared shape (STEP assemblies repeat parts this way): mesh the shared shape once
        # and move the result, instead of pulling the same triangles out of OpenCascade for every copy.
        M = _rigid_matrix(loc.Transformation())
        if M is not None:
            base = shape.Located(TopLoc_Location())
            key = (hash(base), lin_defl, ang_defl)
            hit = _INSTANCE_MESHES.get(key)
            if hit is None or not (hit[0].IsSame(base) and hit[0].IsEqual(base)):
                if len(_INSTANCE_MESHES) > 256:
                    _INSTANCE_MESHES.clear()
                hit = (base, _tessellate(base, lin_defl, ang_defl))
                _INSTANCE_MESHES[key] = hit
            return _moved_mesh(hit[1], M)
    return _tessellate(shape, lin_defl, ang_defl)


def _tessellate(shape, lin_defl: float | None = None, ang_defl: float = 0.2) -> Mesh:
    if lin_defl is None:
        lin_defl = default_deflection(shape)
    BRepMesh_IncrementalMesh(shape, lin_defl, False, ang_defl, True)
    V, N, T, TF, ranges = [], [], [], [], []
    base = 0
    ntri = 0
    for fi, f in enumerate(faces(shape)):
        loc = TopLoc_Location()
        tri = BRep_Tool.Triangulation_s(f, loc)
        if tri is None:
            ranges.append((ntri, ntri))
            continue
        # One Python call per node / triangle is the slow part, so keep each to a single call and do the
        # rest (placement, winding, normals) on whole arrays.
        nb = tri.NbNodes()
        node = tri.Node
        pts = np.array([node(i).Coord() for i in range(1, nb + 1)], float).reshape(-1, 3)
        nt = tri.NbTriangles()
        trg = tri.Triangle
        idx = np.array([trg(i).Get() for i in range(1, nt + 1)], np.int64).reshape(-1, 3) - 1
        rev = f.Orientation() == TopAbs_REVERSED
        if rev:
            idx = idx[:, [0, 2, 1]]
        R = None
        if not loc.IsIdentity():
            trsf = loc.Transformation()
            Mx = np.array([[trsf.Value(r, c) for c in range(1, 5)] for r in range(1, 4)], float)
            R = Mx[:, :3]
            pts = pts @ R.T + Mx[:, 3]
        # vertex normals from the surface if available, else from triangles
        if tri.HasNormals():
            nrm = np.array([tri.Normal(i).Coord() for i in range(1, nb + 1)], float).reshape(-1, 3)
            if R is not None:
                nrm = nrm @ R.T
            if rev:
                nrm = -nrm
        else:
            fn = np.cross(pts[idx[:, 1]] - pts[idx[:, 0]], pts[idx[:, 2]] - pts[idx[:, 0]])
            nrm = np.zeros((nb, 3))
            for k in range(3):
                for c in range(3):
                    nrm[:, c] += np.bincount(idx[:, k], weights=fn[:, c], minlength=nb)
        ln = np.linalg.norm(nrm, axis=1, keepdims=True)
        ln[ln == 0] = 1
        nrm /= ln
        V.append(pts)
        N.append(nrm)
        T.append(idx + base)
        TF.append(np.full(nt, fi, dtype=np.int32))
        ranges.append((ntri, ntri + nt))
        ntri += nt
        base += nb
    seams = seam_edge_indices(shape)
    polys, seam_polys = [], {}
    for i, e in enumerate(edges(shape)):
        # seam edges (where a cylinder closes on itself) aren't shown or pickable, as in Onshape; their lines are
        # kept apart, for Show seam edges
        if i in seams:
            polys.append(np.zeros((0, 3), np.float32))
            try:
                seam_polys[i] = np.asarray(discretize_edge(e, lin_defl), np.float32).reshape(-1, 3)
            except Exception:
                pass
        else:
            polys.append(discretize_edge(e, lin_defl))
    vpts = np.array(_vertices_np(shape), np.float32).reshape(-1, 3)
    fe = face_edge_lists(shape)
    if V:
        mesh = Mesh(np.vstack(V).astype(np.float32), np.vstack(N).astype(np.float32),
                    np.vstack(T).astype(np.uint32), np.concatenate(TF), ranges, polys, vpts, fe, seam_polys)
    else:
        mesh = Mesh(np.zeros((0, 3), np.float32), np.zeros((0, 3), np.float32),
                    np.zeros((0, 3), np.uint32), np.zeros(0, np.int32), ranges, polys, vpts, fe)
    return mesh


def face_edge_lists(shape) -> list:
    """For each face (in faces() order), the indices (in edges() order) of the edges around it — used to draw
    a hovered face as an outline."""
    m = TopTools_IndexedMapOfShape()
    TopExp.MapShapes_s(shape, TopAbs_EDGE, m)
    out = []
    for f in faces(shape):
        idx = []
        exp = TopExp_Explorer(f, TopAbs_EDGE)
        while exp.More():
            i = m.FindIndex(exp.Current()) - 1
            if i >= 0 and i not in idx:
                idx.append(i)
            exp.Next()
        out.append(idx)
    return out


def make_compound(shapes):
    c, b = TopoDS_Compound(), BRep_Builder()
    b.MakeCompound(c)
    for x in shapes:
        b.Add(c, x)
    return c


def glue_solids(shapes, tolerance: float = 0.0):
    """A compound of the solids whose touching faces are shared, as SALOME's Glue faces / Partition: where two
    solids touch, the faces (and their edges and vertices) are merged into one, so the solids are joined
    conformally but stay separate solids. Faces that only partly touch are split so the touching patch is
    shared; solids that overlap are split where they cross. `tolerance` glues faces that are this close
    (OpenCascade's fuzzy value)."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_BuilderAlgo
    args = TopTools_ListOfShape()
    for x in shapes:
        args.Append(x)
    g = BRepAlgoAPI_BuilderAlgo()
    g.SetArguments(args)
    if tolerance > 0:
        g.SetFuzzyValue(float(tolerance))
    g.SetRunParallel(True)
    g.Build()
    if not g.IsDone() or (hasattr(g, "HasErrors") and g.HasErrors()):
        raise KernelError("Couldn't glue these solids")
    out = g.Shape()
    if not solids(out):
        raise KernelError("Gluing gave no solids")
    return out


TOPOLOGY_KINDS = ("VERTEX", "EDGE", "WIRE", "FACE", "SHELL", "SOLID")


def topology_counts(shape) -> dict:
    """How many distinct vertices, edges, wires, faces, shells and solids a shape has (shared ones once), as
    SALOME's 'What is'."""
    from OCP.TopAbs import TopAbs_SHELL, TopAbs_WIRE
    kinds = {"VERTEX": TopAbs_VERTEX, "EDGE": TopAbs_EDGE, "WIRE": TopAbs_WIRE, "FACE": TopAbs_FACE,
             "SHELL": TopAbs_SHELL, "SOLID": TopAbs_SOLID}
    out = {}
    for name in TOPOLOGY_KINDS:
        m = TopTools_IndexedMapOfShape()
        TopExp.MapShapes_s(shape, kinds[name], m)
        out[name] = m.Extent()
    return out


def edge_classes(shape, ang_tol: float = 1e-3) -> list:
    """For each edge (in edges() order): 'sharp', 'tangent' (the faces either side meet smoothly — a fillet's
    edges, say) or 'boundary' (an open edge with a face on one side only: the rim of a surface). Edges on no
    face (curve parts) are 'sharp'."""
    from OCP.BRepLib import BRepLib
    from OCP.GeomAbs import GeomAbs_C0
    try:
        from OCP.TopTools import TopTools_IndexedDataMapOfShapeListOfShape
    except ImportError:  # OCP >= 8
        from OCP.OCP.collections import (
            IndexedDataMap_TopoDS_Shape_List_TopoDS_Shape_TopTools_ShapeMapHasher as
            TopTools_IndexedDataMapOfShapeListOfShape)
    try:
        BRepLib.EncodeRegularity_s(shape, ang_tol)          # records smooth joins on the edges (fast, C++)
    except Exception:
        pass
    emap = TopTools_IndexedDataMapOfShapeListOfShape()
    TopExp.MapShapesAndAncestors_s(shape, TopAbs_EDGE, TopAbs_FACE, emap)
    m = TopTools_IndexedMapOfShape()
    TopExp.MapShapes_s(shape, TopAbs_EDGE, m)
    out = []
    for i in range(1, m.Extent() + 1):
        e = _as_edge(m.FindKey(i))
        j = emap.FindIndex(e)
        fs = []
        if j > 0:
            seen = []
            for f in emap.FindFromIndex(j):
                if not any(f.IsSame(g) for g in seen):
                    seen.append(f)
            fs = [_as_face(f) for f in seen]
        if len(fs) == 1:
            out.append("sharp" if BRep_Tool.IsClosed_s(e, fs[0]) else "boundary")
        elif len(fs) == 2:
            try:
                smooth = BRep_Tool.HasContinuity_s(e, fs[0], fs[1]) and \
                    BRep_Tool.Continuity_s(e, fs[0], fs[1]) != GeomAbs_C0
            except Exception:
                smooth = False
            out.append("tangent" if smooth else "sharp")
        else:
            out.append("sharp")
    return out


def smooth_edges(shape, edge_list) -> list:
    """Which of these edges of `shape` are smooth joins — where a round meets a flat face, so there is no corner to
    round or chamfer (#150 case 9). [bool], in the same order."""
    every = edges(shape)
    classes = edge_classes(shape)
    out = []
    for e in edge_list:
        i = next((k for k, x in enumerate(every) if x.IsSame(e)), None)
        out.append(i is not None and i < len(classes) and classes[i] == "tangent")
    return out


def seam_edge_indices(shape) -> set:
    m = TopTools_IndexedMapOfShape()
    TopExp.MapShapes_s(shape, TopAbs_EDGE, m)
    out = set()
    for f in faces(shape):
        exp = TopExp_Explorer(f, TopAbs_EDGE)
        while exp.More():
            e = _as_edge(exp.Current())
            try:
                if BRep_Tool.IsClosed_s(e, f):
                    out.add(m.FindIndex(e) - 1)
            except Exception:
                pass
            exp.Next()
    return out


EDGE_ANGLE = 0.1      # radians: the most an outline may turn between two points (~63 segments per circle)


def plane_section(shape, plane: "Plane") -> list:
    """The edges where `shape` (a face, a part …) crosses the plane."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Section
    try:
        sec = BRepAlgoAPI_Section(shape, gp_Pln(plane.gp_ax3()))
        sec.Build()
        if not sec.IsDone():
            return []
        return edges(sec.Shape())
    except Exception:
        return []


def discretize_edge(e, defl=0.01, ang_defl=EDGE_ANGLE) -> np.ndarray:
    """Points along an edge. Both a distance limit (defl) and an angle limit apply, so a small hole on a big
    part is still drawn round rather than as a polygon (the distance limit alone scales with the part)."""
    try:
        ad = BRepAdaptor_Curve(e)
        if ad.GetType() == GeomAbs_Line:
            return np.array([_np(ad.Value(ad.FirstParameter())), _np(ad.Value(ad.LastParameter()))], np.float32)
        try:
            d = GCPnts_TangentialDeflection(ad, ang_defl, defl, 2)
            if d.NbPoints() >= 2:
                return np.array([_np(d.Value(i)) for i in range(1, d.NbPoints() + 1)], np.float32)
        except Exception:
            pass
        d = GCPnts_QuasiUniformDeflection(ad, defl)
        if d.IsDone() and d.NbPoints() >= 2:
            return np.array([_np(d.Value(i)) for i in range(1, d.NbPoints() + 1)], np.float32)
        a, b = ad.FirstParameter(), ad.LastParameter()
        return np.array([_np(ad.Value(a + (b - a) * t)) for t in np.linspace(0, 1, 32)], np.float32)
    except Exception:
        return np.zeros((0, 3), np.float32)


# --------------------------------------------------------------------------- import / export

def export_step(shapes, path):
    w = STEPControl_Writer()
    for s in shapes:
        w.Transfer(s, STEPControl_AsIs)
    if w.Write(str(path)) != IFSelect_RetDone:
        raise KernelError("STEP export failed")


# STL resolution: (largest distance from the true surface in mm, largest angle between neighbouring facets in °)
STL_RESOLUTIONS = {"coarse": (0.2, 30.0), "medium": (0.05, 17.0), "fine": (0.01, 6.0)}


def export_stl(shapes, path, defl=0.05, angle=17.0):
    """Binary STL. defl: the facets stay within this distance (mm) of the true surface; angle: the most two
    neighbouring facets on a curve may turn (degrees)."""
    import math
    shp = compound(shapes) if len(shapes) != 1 else shapes[0]
    if defl <= 0 or angle <= 0:
        raise KernelError("The STL deviation and angle must be more than 0")
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    shp = BRepBuilderAPI_Copy(shp, True, False).Shape()     # a fresh copy: a finer mesh from before isn't reused
    BRepMesh_IncrementalMesh(shp, float(defl), False, math.radians(float(angle)), True)
    w = StlAPI_Writer()
    w.ASCIIMode = False            # binary STL: about a fifth of the size of text STL for curved parts
    if not w.Write(shp, str(path)):
        raise KernelError("STL export failed")


_STEP_CACHE: dict = {}      # sha1 of a STEP file's bytes -> import result (filled by the background reader too)


def step_cache_key(data: bytes) -> str:
    import hashlib
    return hashlib.sha1(data).hexdigest()


_STEP_MESHES: dict = {}     # same key -> {hash(solid): (solid, Mesh)}: display meshes made by the background reader


def remember_step(key, result, meshes=None):
    if len(_STEP_CACHE) > 6:
        old = next(iter(_STEP_CACHE))
        _STEP_CACHE.pop(old)
        _STEP_MESHES.pop(old, None)
    _STEP_CACHE[key] = result
    if meshes:
        _STEP_MESHES[key] = {hash(sol): (sol, m) for (sol, *_r), m in zip(result, meshes) if m is not None}


def _ready_step_mesh(shape):
    if not _STEP_MESHES:
        return None
    h = hash(shape)
    for table in _STEP_MESHES.values():
        hit = table.get(h)
        if hit is not None and hit[0].IsSame(shape) and hit[0].IsEqual(shape):
            return hit[1]
    return None


def step_disk_cache_dir():
    """Where read STEP files are kept between sessions (FREESHAPE_STEP_CACHE overrides; "off" disables)."""
    import os
    env = os.environ.get("FREESHAPE_STEP_CACHE")
    if env:
        return None if env.lower() == "off" else env
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".cache")
    return os.path.join(base, "FreeShape", "step_cache")


STEP_DISK_CACHE_MAX_BYTES = 3_000_000_000     # oldest entries go once the cache is bigger than this


def load_step_disk_cache(key):
    """(result, meshes or None) for a STEP file read in an earlier session, or None. Reading a big STEP is
    the slow part of opening a file that holds one; the result of reading it never changes."""
    import os
    d = step_disk_cache_dir()
    if not d:
        return None
    prefix = os.path.join(d, key)
    if not (os.path.exists(prefix + ".brep") and os.path.exists(prefix + ".json")):
        return None
    try:
        res = load_step_result(prefix)
        meshes = load_step_meshes(prefix, res)
        now = None
        for ext in (".brep", ".json", ".mesh.npz"):
            if os.path.exists(prefix + ext):
                os.utime(prefix + ext, now)          # recently used: keep it longest
        return res, meshes
    except Exception:
        return None


def store_step_disk_cache(key, src_prefix=None, result=None):
    """Keep a read STEP file for next time: copy the background reader's files (src_prefix), or write
    `result`. Never fails loudly — the cache is only an optimisation."""
    import os, shutil
    d = step_disk_cache_dir()
    if not d:
        return
    try:
        os.makedirs(d, exist_ok=True)
        dst = os.path.join(d, key)
        tmp = dst + f".tmp{os.getpid()}"
        if src_prefix is not None:
            for ext in (".mesh.npz", ".json", ".brep"):        # .brep last: it marks the entry complete
                if os.path.exists(src_prefix + ext):
                    shutil.copyfile(src_prefix + ext, tmp + ext)
                    os.replace(tmp + ext, dst + ext)
        elif result is not None:
            save_step_result(result, tmp)
            for ext in (".json", ".brep"):
                os.replace(tmp + ext, dst + ext)
        _trim_step_disk_cache(d)
    except Exception:
        pass


def _trim_step_disk_cache(d):
    import os
    entries = {}
    for name in os.listdir(d):
        if ".tmp" in name:
            continue
        key = name.split(".")[0]
        fp = os.path.join(d, name)
        sz, mt = os.path.getsize(fp), os.path.getmtime(fp)
        e = entries.setdefault(key, [0, 0.0])
        e[0] += sz
        e[1] = max(e[1], mt)
    total = sum(e[0] for e in entries.values())
    for key, (sz, _mt) in sorted(entries.items(), key=lambda kv: kv[1][1]):
        if total <= STEP_DISK_CACHE_MAX_BYTES:
            break
        for ext in (".brep", ".json", ".mesh.npz"):
            try:
                os.remove(os.path.join(d, key + ext))
            except OSError:
                pass
        total -= sz


def import_step_with_colors(path, progress=None):
    """Read a STEP file keeping part names and colours.
    Returns a list of (solid, name or None, (r, g, b) or None, {face index: (r, g, b)}).
    progress(stage_text) is called between the slow stages, if given."""
    with open(path, "rb") as fh:
        key = step_cache_key(fh.read())
    hit = _STEP_CACHE.get(key)
    if hit is not None:
        return list(hit)
    disk = load_step_disk_cache(key)
    if disk is not None:
        remember_step(key, disk[0], disk[1])
        return list(disk[0])
    out = _import_step_with_colors(path, progress)
    remember_step(key, out)
    store_step_disk_cache(key, result=out)
    return list(out)


# ------------------------------------------------------------- imports kept as exact geometry (not STEP)
# An import feature stores its parts as a BREP (OpenCascade's own exact format) plus names and colours, so opening
# a file doesn't translate the STEP again. Older files that hold the STEP itself still open, and are converted
# when saved.

def pack_import(items):
    """(base64 BREP of all the solids, [{name, color, faces}]) for an import result."""
    import base64
    raw = shape_to_brep(compound([sol for sol, *_ in items]), triangles=False)
    meta = [{"name": nm, "color": list(c) if c else None,
             "faces": {str(k): list(v) for k, v in (fc or {}).items()}} for _s, nm, c, fc in items]
    return base64.b64encode(raw).decode(), meta


def saved_import_key(brep_b64: str) -> str:
    """Cache key of a saved import's geometry (worked out once per string)."""
    import hashlib
    hit = _SAVED_KEYS.get(id(brep_b64))
    if hit is None or hit[0] is not brep_b64:
        if len(_SAVED_KEYS) > 32:
            _SAVED_KEYS.clear()
        hit = (brep_b64, "b" + hashlib.sha1(brep_b64.encode()).hexdigest())
        _SAVED_KEYS[id(brep_b64)] = hit
    return hit[1]


_SAVED_KEYS: dict = {}


def unpack_import(brep_b64: str, meta):
    """The parts of a saved import: [(solid, name, colour, face colours)], read straight from the BREP (no STEP
    translation). Remembered, and found in the disk cache with display meshes if read before."""
    import base64
    from OCP.TopoDS import TopoDS_Iterator
    key = saved_import_key(brep_b64)
    hit = _STEP_CACHE.get(key)
    if hit is not None:
        return list(hit)
    disk = load_step_disk_cache(key)
    if disk is not None and len(disk[0]) == len(meta):
        remember_step(key, disk[0], disk[1])
        return list(disk[0])
    shp = shape_from_brep(base64.b64decode(brep_b64))
    sols = []
    it = TopoDS_Iterator(shp)
    while it.More():
        sols.append(it.Value())
        it.Next()
    if len(sols) != len(meta):
        raise KernelError("The imported geometry saved in this file is damaged")
    out = [(sol, m.get("name"), tuple(m["color"]) if m.get("color") else None,
            {int(k): tuple(v) for k, v in (m.get("faces") or {}).items()}) for sol, m in zip(sols, meta)]
    remember_step(key, out)
    return list(out)


def adopt_import(step_key, brep_b64):
    """A STEP just converted to saved geometry: let the saved form use the parts (and display meshes) already
    read for the STEP, here and in the disk cache, so nothing is read or meshed twice."""
    import os
    key = saved_import_key(brep_b64)
    res = _STEP_CACHE.get(step_key)
    if res is not None:
        _STEP_CACHE[key] = res
        if step_key in _STEP_MESHES:
            _STEP_MESHES[key] = _STEP_MESHES[step_key]
    d = step_disk_cache_dir()
    if d and os.path.exists(os.path.join(d, step_key + ".brep")):
        store_step_disk_cache(key, src_prefix=os.path.join(d, step_key))
    elif res is not None:
        store_step_disk_cache(key, result=res)
    return key


def _import_step_with_colors(path, progress=None):
    progress = progress or (lambda _t: None)
    from OCP.STEPCAFControl import STEPCAFControl_Reader
    from OCP.TDocStd import TDocStd_Document
    from OCP.TCollection import TCollection_ExtendedString
    from OCP.XCAFDoc import (XCAFDoc_DocumentTool, XCAFDoc_ColorTool, XCAFDoc_ShapeTool,
                             XCAFDoc_ColorGen, XCAFDoc_ColorSurf)
    from OCP.TDF import TDF_Label
    from OCP.TDataStd import TDataStd_Name
    from OCP.Quantity import Quantity_Color
    from OCP.TopLoc import TopLoc_Location
    try:
        from OCP.TDF import TDF_LabelSequence
    except ImportError:
        from OCP.OCP.collections import Sequence_TDF_Label as TDF_LabelSequence

    doc = TDocStd_Document(TCollection_ExtendedString("freeshape"))
    reader = STEPCAFControl_Reader()
    reader.SetColorMode(True)
    reader.SetNameMode(True)
    progress("Reading the STEP file")
    if reader.ReadFile(str(path)) != IFSelect_RetDone:
        raise KernelError(f"Could not read STEP file {path}")
    progress("Converting it into solids")
    if not reader.Transfer(doc):
        raise KernelError("STEP transfer failed")
    st = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
    ct = XCAFDoc_DocumentTool.ColorTool_s(doc.Main())

    def static(cls, name):
        return getattr(cls, name + "_s", None) or getattr(cls, name)

    is_ref = static(XCAFDoc_ShapeTool, "IsReference")
    is_asm = static(XCAFDoc_ShapeTool, "IsAssembly")
    get_ref = static(XCAFDoc_ShapeTool, "GetReferredShape")
    get_comps = static(XCAFDoc_ShapeTool, "GetComponents")
    get_shape = static(XCAFDoc_ShapeTool, "GetShape")
    get_loc = static(XCAFDoc_ShapeTool, "GetLocation")
    get_subs = static(XCAFDoc_ShapeTool, "GetSubShapes")
    label_color = static(XCAFDoc_ColorTool, "GetColor")

    def to_srgb(x):
        # OpenCascade keeps colours linear; the screen (and the original CAD app) shows sRGB
        x = min(max(float(x), 0.0), 1.0)
        return 12.92 * x if x <= 0.0031308 else 1.055 * x ** (1 / 2.4) - 0.055

    def color_of(label):
        for t in (XCAFDoc_ColorSurf, XCAFDoc_ColorGen):
            c = Quantity_Color()
            try:
                if label_color(label, t, c):
                    return (to_srgb(c.Red()), to_srgb(c.Green()), to_srgb(c.Blue()))
            except Exception:
                pass
        return None

    def name_of(label):
        attr = TDataStd_Name()
        try:
            if label.FindAttribute(TDataStd_Name.GetID_s(), attr):
                n = attr.Get().ToExtString().strip()
                # exporters often write placeholders like "NONE" or "SOLID" — treat those as no name
                if not n or n.upper() in ("NONE", "UNNAMED", "NO NAME", "SOLID", "BODY", "SHAPE", "COMPOUND") \
                        or n.upper().startswith(("=>[", "OPEN CASCADE")):
                    return None
                return n
        except Exception:
            return None
        return None

    out = []

    def dominant_sub_color(label, sub_shape):
        """Colour covering the most area among coloured faces/solids under a label."""
        seq = TDF_LabelSequence()
        get_subs(label, seq)
        weights = {}
        for i in range(1, seq.Length() + 1):
            sl = seq.Value(i)
            c = color_of(sl)
            if c is None:
                continue
            sh = get_shape(sl)
            for f in faces(sh):
                g = GProp_GProps()
                BRepGProp.SurfaceProperties_s(f, g)
                weights[c] = weights.get(c, 0.0) + g.Mass()
        return max(weights, key=weights.get) if weights else None

    def walk(label, loc, color, name, depth=0):
        if depth > 64:
            return
        if is_ref(label):
            ref = TDF_Label()
            get_ref(label, ref)
            l2 = loc.Multiplied(get_loc(label))
            walk(ref, l2, color_of(label) or color, name_of(label) or name, depth + 1)
            return
        own_name = name_of(label) or name
        own_color = color_of(label) or color
        if is_asm(label):
            comps = TDF_LabelSequence()
            get_comps(label, comps, False)
            for i in range(1, comps.Length() + 1):
                walk(comps.Value(i), loc, own_color, own_name, depth + 1)
            return
        shape = get_shape(label)
        if shape.IsNull():
            return
        sols = solids(shape) or [shape]
        sub_color = None if own_color else dominant_sub_color(label, shape)
        for k, sol in enumerate(sols):
            c = own_color
            if c is None:
                sl = TDF_Label()
                try:
                    if st.FindSubShape(label, sol, sl):
                        c = color_of(sl)
                except Exception:
                    pass
            nm = own_name if len(sols) == 1 or not own_name else f"{own_name} ({k + 1})"
            # per-face colours (only kept when they differ from the part's main colour)
            fcols = {}
            sol_faces = faces(sol)
            raw = {}
            for fi, fc in enumerate(sol_faces):
                col = None
                for t in (XCAFDoc_ColorSurf, XCAFDoc_ColorGen):
                    q = Quantity_Color()
                    try:
                        if ct.GetColor(fc, t, q):
                            col = (to_srgb(q.Red()), to_srgb(q.Green()), to_srgb(q.Blue()))
                            break
                    except Exception:
                        pass
                if col is not None:
                    raw[fi] = col
            if c is None and raw and len(raw) == len(sol_faces) and len(set(raw.values())) == 1:
                c = next(iter(raw.values()))          # every face the same colour: that's the part colour
            elif c is None and not raw:
                c = sub_color
            # colour only on some faces: the rest keep the default grey, like in the original CAD app
            for fi, col in raw.items():
                if c is None or max(abs(a - b) for a, b in zip(col, c)) > 0.02:
                    fcols[fi] = col
            out.append((sol.Moved(loc) if not loc.IsIdentity() else sol, nm, c, fcols))

    progress("Collecting parts, names and colours")
    free = TDF_LabelSequence()
    st.GetFreeShapes(free)
    for i in range(1, free.Length() + 1):
        walk(free.Value(i), TopLoc_Location(), None, None)
    if not out:
        raise KernelError("No solids found in STEP file")
    return out


def export_brep(shapes, path):
    """OpenCascade's own BREP format: the exact shapes, written as the kernel holds them (no translation, so
    nothing is lost or healed on the way — the most faithful way to move a model between OCC programs such as
    FreeCAD). It keeps geometry only: no part names or colours. Several parts go in one compound."""
    from OCP.BRepTools import BRepTools
    shp = compound(shapes) if len(shapes) != 1 else shapes[0]
    if not BRepTools.Write_s(shp, str(path)):
        raise KernelError("BREP export failed")


def import_brep(path):
    """Read a BREP file: each solid in it becomes a part (or the whole shape if it holds no solids)."""
    from OCP.BRepTools import BRepTools
    from OCP.TopoDS import TopoDS_Shape
    shp = TopoDS_Shape()
    if not BRepTools.Read_s(shp, str(path), BRep_Builder()) or shp.IsNull():
        raise KernelError(f"Could not read BREP file {path}")
    sols = solids(shp)
    return sols if sols else [shp]


STL_MAX_TRIANGLES = 200_000     # more than this makes a solid too heavy to model with: simplify the mesh first


def import_stl(path, progress=None):
    """Read an STL mesh as parts: each separate closed body becomes a solid (flat areas merged back into single
    faces, curved ones stay faceted), and a body with holes in its mesh comes in as a surface.
    Returns [(shape, name, colour, face colours)], like import_step_with_colors."""
    import os
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeShapeOnMesh, BRepBuilderAPI_MakeSolid
    from OCP.Poly import Poly_Triangle, Poly_Triangulation
    from OCP.RWStl import RWStl
    from OCP.ShapeFix import ShapeFix_Shell, ShapeFix_Solid
    from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
    from OCP.TopoDS import TopoDS_Shell
    from scipy.sparse import coo_matrix
    from scipy.sparse.csgraph import connected_components

    say = progress or (lambda *_: None)
    say("Reading the mesh")
    tri = RWStl.ReadFile_s(str(path))
    if tri is None or tri.NbTriangles() == 0:
        raise KernelError(f"Could not read {os.path.basename(str(path))} as an STL file (or it has no triangles)")
    m = tri.NbTriangles()
    if m > STL_MAX_TRIANGLES:
        raise KernelError(f"This mesh has {m:,} triangles — too many to turn into a solid (the limit is "
                          f"{STL_MAX_TRIANGLES:,}). Simplify it first, e.g. Decimate in Blender or MeshLab.")
    pts = np.array([[q.X(), q.Y(), q.Z()] for q in (tri.Node(i) for i in range(1, tri.NbNodes() + 1))])
    tris = np.array([tri.Triangle(i).Get() for i in range(1, m + 1)], dtype=np.int64) - 1
    area2 = np.linalg.norm(np.cross(pts[tris[:, 1]] - pts[tris[:, 0]], pts[tris[:, 2]] - pts[tris[:, 0]]), axis=1)
    tris = tris[(area2 > 1e-12) & (tris[:, 0] != tris[:, 1]) & (tris[:, 1] != tris[:, 2]) & (tris[:, 0] != tris[:, 2])]
    if not len(tris):
        raise KernelError("The STL file has no triangles with any area")

    # separate bodies: triangles joined through shared corners
    n = len(pts)
    a = np.concatenate([tris[:, 0], tris[:, 1], tris[:, 2]])
    b = np.concatenate([tris[:, 1], tris[:, 2], tris[:, 0]])
    _, label = connected_components(coo_matrix((np.ones(len(a)), (a, b)), shape=(n, n)), directed=False)
    body_of = label[tris[:, 0]]
    bodies = [tris[body_of == k] for k in np.unique(body_of)]
    bodies.sort(key=len, reverse=True)

    stem = os.path.splitext(os.path.basename(str(path)))[0]
    out = []
    for k, bt in enumerate(bodies):
        say(f"Building body {k + 1} of {len(bodies)}" if len(bodies) > 1 else "Building the solid")
        used = np.unique(bt)
        remap = np.full(n, -1, dtype=np.int64)
        remap[used] = np.arange(len(used))
        local = remap[bt]
        pt = Poly_Triangulation(len(used), len(local), False)
        for i, p in enumerate(pts[used], 1):
            pt.SetNode(i, gp_Pnt(float(p[0]), float(p[1]), float(p[2])))
        for i, (x, y, z) in enumerate(local + 1, 1):
            pt.SetTriangle(i, Poly_Triangle(int(x), int(y), int(z)))
        mk = BRepBuilderAPI_MakeShapeOnMesh(pt)
        mk.Build()
        builder = BRep_Builder()
        shell = TopoDS_Shell()
        builder.MakeShell(shell)
        for f in faces(mk.Shape()):
            builder.Add(shell, f)

        # closed: every edge in exactly two triangles; consistent: each directed edge once (its twin runs back)
        und = np.sort(np.stack([np.concatenate([local[:, 0], local[:, 1], local[:, 2]]),
                                np.concatenate([local[:, 1], local[:, 2], local[:, 0]])], axis=1), axis=1)
        _, counts = np.unique(und, axis=0, return_counts=True)
        closed = bool(np.all(counts == 2))
        directed = np.stack([np.concatenate([local[:, 0], local[:, 1], local[:, 2]]),
                             np.concatenate([local[:, 1], local[:, 2], local[:, 0]])], axis=1)
        consistent = len(np.unique(directed, axis=0)) == len(directed)

        shape = None
        if closed:
            if consistent:
                shell.Closed(True)
                solid = BRepBuilderAPI_MakeSolid(shell).Solid()
                g = GProp_GProps()
                BRepGProp.VolumeProperties_s(solid, g)
                if g.Mass() < 0:                                # triangles wound inwards
                    solid = solid.Reversed()
                if is_valid(solid):
                    shape = solid
            if shape is None:                                   # the slow, careful way
                fx = ShapeFix_Shell(shell)
                fx.Perform()
                fs = ShapeFix_Solid(BRepBuilderAPI_MakeSolid(fx.Shell()).Solid())
                fs.Perform()
                shape = fs.Solid()
        else:
            shape = shell                                       # open mesh: a surface body
        say("Merging flat areas")
        u = ShapeUpgrade_UnifySameDomain(shape, True, True, False)
        u.Build()
        merged = u.Shape()
        if not merged.IsNull() and (not closed or is_valid(merged)):
            shape = merged
        name = stem if len(bodies) == 1 else f"{stem} {k + 1}"
        out.append((shape, name, None, {}))
    return out


def import_step(path):
    r = STEPControl_Reader()
    if r.ReadFile(str(path)) != IFSelect_RetDone:
        raise KernelError(f"Could not read STEP file {path}")
    r.TransferRoots()
    shp = r.OneShape()
    sols = solids(shp)
    return sols if sols else [shp]


# --------------------------------------------------------------------------- sweep / loft / draft / split / move

def make_wire(edge_list):
    """Join edges into one wire, ordering them end-to-end (they may be picked in any order)."""
    if not edge_list:
        raise KernelError("Select a path")
    def ends(e):
        p = discretize_edge(e)
        return p[0].astype(float), p[-1].astype(float)
    remaining = list(edge_list)
    chain = [remaining.pop(0)]
    a, b = ends(chain[0])
    head, tail = a, b
    tol = max(1e-4, 1e-6 * float(np.linalg.norm(b - a)))
    changed = True
    while remaining and changed:
        changed = False
        for e in list(remaining):
            p, q = ends(e)
            if np.linalg.norm(p - tail) < tol * 100 or np.linalg.norm(q - tail) < tol * 100:
                chain.append(e)
                tail = q if np.linalg.norm(p - tail) < np.linalg.norm(q - tail) else p
            elif np.linalg.norm(p - head) < tol * 100 or np.linalg.norm(q - head) < tol * 100:
                chain.insert(0, e)
                head = q if np.linalg.norm(p - head) < np.linalg.norm(q - head) else p
            else:
                continue
            remaining.remove(e)
            changed = True
    if remaining:
        raise KernelError("Path edges must connect end to end")
    mk = BRepBuilderAPI_MakeWire()
    for e in chain:
        mk.Add(e)
    if not mk.IsDone():
        raise KernelError("Path edges must connect end to end")
    return mk.Wire()


SWEEP_CONTROLS = [("none", "Normal to the path"), ("keep", "Keep profile orientation"),
                  ("lock_direction", "Lock to a direction"), ("lock_faces", "Lock to faces"),
                  ("guide", "Follow a guide curve")]


def _pipe_shell(path_wire, wire, control=None, solid=True):
    """Sweep one wire — or several (a loft along a path) — along a path. control: how the profile turns as it
    goes — {"mode": none | keep | lock_direction | lock_faces | guide, "dir": direction, "support": faces,
    "guide": wire}."""
    from OCP.BRepOffsetAPI import BRepOffsetAPI_MakePipeShell
    from OCP.BRepBuilderAPI import BRepBuilderAPI_RightCorner
    from OCP.BRepFill import BRepFill_TypeOfContact
    mk = BRepOffsetAPI_MakePipeShell(path_wire)
    c = control or {}
    mode = c.get("mode", "none")
    if mode == "keep":
        mk.SetMode(gp_Ax2())                # fixed frame: the profile slides along without turning
    elif mode == "lock_direction":
        mk.SetMode(_dir(c["dir"]))          # keeps a constant angle to the direction
    elif mode == "lock_faces":
        if not mk.SetMode(c["support"]):
            raise KernelError("Couldn't lock the profile to those faces — the path should lie on them")
    elif mode == "guide":
        mk.SetMode(c["guide"], True, BRepFill_TypeOfContact.BRepFill_NoContact)
    else:
        mk.SetMode(False)                   # corrected Frenet: keeps the profile upright along the path
    mk.SetTransitionMode(BRepBuilderAPI_RightCorner)   # clean mitred joins at sharp corners
    for w in (wire if isinstance(wire, (list, tuple)) else [wire]):
        mk.Add(w, False, mode not in ("lock_faces",) and isinstance(wire, (list, tuple)))
    try:
        mk.Build()
    except Exception:
        raise KernelError("Sweep failed — the path may be too tight for the profile") from None
    if not mk.IsDone():
        raise KernelError("Sweep failed — the path may be too tight for the profile")
    if solid:
        mk.MakeSolid()
    return mk.Shape()


def sweep(profile_faces, path_wire, control=None):
    from OCP.BRepTools import BRepTools
    from OCP.TopAbs import TopAbs_WIRE
    if not profile_faces:
        raise KernelError("Select a profile to sweep")
    out = []
    for f in profile_faces:
        outer = BRepTools.OuterWire_s(f)
        try:
            body = _pipe_shell(path_wire, outer, control)
            exp = TopExp_Explorer(f, TopAbs_WIRE)
            while exp.More():                 # holes in the profile become tunnels
                w = TopoDS.Wire(exp.Current()) if hasattr(TopoDS, "Wire") else exp.Current()
                if not w.IsSame(outer):
                    body = cut(body, _pipe_shell(path_wire, w, control))
                exp.Next()
        except KernelError:
            raise
        except Exception as exc:
            raise KernelError("Sweep failed — the path may be too tight for the profile") from exc
        out.append(body)
    res = fuse_all(out)
    if not solids(res):
        raise KernelError("Sweep didn't make a solid — the profile should be a closed region")
    if volume(res) < 0:
        res = res.Reversed()
    return res


def loft_wires(wires, solid=True, ruled=False, path=None):
    """Loft through wires in order: a solid (closed wires) or a surface; along `path` if given."""
    if len(wires) < 2:
        raise KernelError("Select at least two profiles, in order")
    if path is not None:
        if any(w.ShapeType() == TopAbs_VERTEX for w in wires):
            raise KernelError("A loft along a path can't start or end at a point")
        try:
            return _pipe_shell(path, list(wires), None, solid=solid)
        except KernelError:
            raise KernelError("Loft along that path failed — the profiles should sit on the path, in order") \
                from None
    from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
    mk = BRepOffsetAPI_ThruSections(bool(solid), bool(ruled), 1e-6)
    for i, w in enumerate(wires):
        if w.ShapeType() == TopAbs_VERTEX:
            if 0 < i < len(wires) - 1:
                raise KernelError("A point can only be the first or the last profile of a loft")
            mk.AddVertex(_caster("Vertex")(w))         # a loft to a point (a cone from a circle and a point …)
        else:
            mk.AddWire(_caster("Wire")(w))
    try:
        mk.Build()
    except Exception as exc:
        raise KernelError("Loft failed — try profiles with similar shapes") from exc
    if not mk.IsDone():
        raise KernelError("Loft failed — try profiles with similar shapes")
    return mk.Shape()


def loft(profile_faces, ruled=False):
    from OCP.BRepOffsetAPI import BRepOffsetAPI_ThruSections
    from OCP.BRepTools import BRepTools
    if len(profile_faces) < 2:
        raise KernelError("Select at least two profiles, in order")
    mk = BRepOffsetAPI_ThruSections(True, bool(ruled), 1e-6)
    for f in profile_faces:
        mk.AddWire(BRepTools.OuterWire_s(f))
    try:
        mk.Build()
    except Exception as exc:
        raise KernelError("Loft failed — try profiles with similar shapes") from exc
    if not mk.IsDone():
        raise KernelError("Loft failed — try profiles with similar shapes")
    return mk.Shape()


def draft(shape, face_list, pull_dir, angle_deg, neutral: Plane):
    from OCP.BRepOffsetAPI import BRepOffsetAPI_DraftAngle
    if not face_list:
        raise KernelError("Select faces to draft")
    # (OpenCascade's draft can change the shape it works on — its edges' tolerances — so it works on a copy: a draft
    # that fails mustn't damage the part as it was, which is what's kept)
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    cp = BRepBuilderAPI_Copy(shape, True, False)
    shape = cp.Shape()
    face_list = [_as_face(cp.Modified(f).First()) if cp.Modified(f).Size() else f for f in face_list]
    mk = BRepOffsetAPI_DraftAngle(shape)
    pln = gp_Pln(_pnt(neutral.origin), _dir(neutral.normal))
    for f in face_list:
        mk.Add(f, _dir(pull_dir), math.radians(angle_deg), pln, True)
        if not mk.AddDone():
            raise KernelError("Can't draft one of the faces (drafting works on flat or cylindrical side faces)")
    try:
        mk.Build()
    except Exception as exc:
        raise KernelError("Draft failed — try a smaller angle") from exc
    if not mk.IsDone():
        raise KernelError("Draft failed — try a smaller angle")
    out = mk.Shape()
    # OpenCascade's draft can hand back a broken solid without saying so, typically where a drafted face meets a
    # fillet or chamfer (#150 cases 4–6): repair it if that works, and never let more (or less) material go than a
    # draft of that angle can move — at most each face's area times its height above the neutral plane times tan
    broken = ("The draft made a broken solid here — this usually happens where a drafted face meets a fillet or "
              "chamfer. Try the draft before the fillet / chamfer, or a smaller angle")
    if not is_valid(out):
        out = _repair(out)
        if out is None:
            raise KernelError(broken)
    if len(solids(out)) != len(solids(shape)):
        raise KernelError(broken)
    pull = _unit_np(np.asarray(pull_dir, float))
    o = np.asarray(neutral.origin, float)
    bound = 0.0
    for f in face_list:
        pts = np.asarray(vertex_points(f), float).reshape(-1, 3)
        if not len(pts):                             # (a face with no corners: a full cylinder's side)
            pts = np.concatenate([np.asarray(discretize_edge(e), float) for e in edges(f)])
        h = float(np.max(np.abs((pts - o) @ pull)))
        bound += face_info(f)["area"] * h * math.tan(math.radians(abs(angle_deg)))
    v0, v1 = volume(shape), volume(out)
    if abs(v1 - v0) > 1.25 * bound + 1e-6 * max(v0, 1.0):
        raise KernelError(broken)
    return out


def section_cut(shape, p0, n):
    """The model with everything in front of the cutting plane removed (the side `n` points to), for a section
    view. Each solid is cut on its own, so a multi-part model stays separate parts."""
    p0, n = np.asarray(p0, float), _unit_np(n)
    lo, hi = bbox(shape)
    size = float(np.linalg.norm(hi - lo)) * 2 + 10
    pl = Plane(p0, _any_perp(n), n)
    tool = BRepBuilderAPI_MakeFace(gp_Pln(pl.gp_ax3()), -size, size, -size, size).Face()
    keep = []
    for sol in solids(shape) or [shape]:
        sp = BRepAlgoAPI_Splitter()
        sp.SetArguments(_list([sol]))
        sp.SetTools(_list([tool]))
        sp.SetFuzzyValue(1e-7)
        sp.Build()
        pieces = solids(sp.Shape()) if sp.IsDone() else [sol]
        for q in pieces:
            c = interior_point_solid(q)
            if float((c - p0) @ n) < 0:
                keep.append(q)
    return compound(keep)


def interior_point_solid(sol) -> np.ndarray:
    """A point inside a solid (its centre of mass if that is inside, else the middle of a face nudged in)."""
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.TopAbs import TopAbs_IN
    c = mass_props(sol)["centroid"]
    if BRepClass3d_SolidClassifier(sol, _pnt(c), 1e-7).State() == TopAbs_IN:
        return c
    lo, hi = bbox(sol)
    eps = float(np.linalg.norm(hi - lo)) * 1e-4 + 1e-6
    for f in faces(sol):
        m = tessellate(f)
        if not len(m.tris):
            continue
        tri = m.verts[m.tris].astype(float)
        cr = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
        i = int(np.argmax(np.linalg.norm(cr, axis=1)))
        q, nrm = tri[i].mean(0), _unit_np(cr[i])
        for sgn in (-1, 1):
            t = q + sgn * eps * nrm
            if BRepClass3d_SolidClassifier(sol, _pnt(t), 1e-7).State() == TopAbs_IN:
                return t
    return c


def _unit_np(v):
    v = np.asarray(v, float)
    return v / (np.linalg.norm(v) + 1e-300)


def _any_perp(n):
    a = np.array([1.0, 0, 0]) if abs(n[0]) < 0.9 else np.array([0, 1.0, 0])
    x = np.cross(n, a)
    return x / np.linalg.norm(x)


def breakout_cut(shape, r, u, d, contour_uv, s_depth, depth_tol=1e-9):
    """A broken-out section: inside `contour_uv` (2D points in the view plane spanned by unit right `r` and up
    `u`), remove everything in front of the plane `P·d = s_depth` (`d` unit, towards the viewer), leaving the
    rest. The contour is extruded from in front of the model back to that plane and cut out of each solid on its
    own, so a multi-part model stays separate parts and the model itself is untouched."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeFace
    r, u, d = _unit_np(r), _unit_np(u), _unit_np(d)
    lo, hi = bbox(shape)
    corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
    ss = corners @ d
    s_lo, s_hi = float(ss.min()), float(ss.max())
    if not (s_lo + depth_tol < float(s_depth) < s_hi - depth_tol):
        raise KernelError("The depth is outside the part")
    margin = float(np.linalg.norm(hi - lo)) * 0.5 + 10
    front = s_hi + margin
    poly = BRepBuilderAPI_MakePolygon()
    seen = []
    for pu, pv in contour_uv:
        q = r * float(pu) + u * float(pv) + d * front
        if seen and np.linalg.norm(q - seen[-1]) < 1e-9:
            continue
        seen.append(q)
        poly.Add(_pnt(q))
    if len(seen) < 3:
        raise KernelError("The contour is too small")
    poly.Close()
    face = BRepBuilderAPI_MakeFace(poly.Wire(), True).Face()
    tool = extrude([face], -d, front - float(s_depth))
    out = []
    for sol in solids(shape) or [shape]:
        try:
            q = cut(sol, tool)
        except Exception:
            q = sol
        out.extend(solids(q) or [q])
    return compound(out)


def section_cut_path(shape, path, extrude_dir, view_dir):
    """A complex (stepped / broken) section: `path` is a polyline of 3D points lying in one plane, the cutting
    surface is that polyline extruded both ways along `extrude_dir` (the parent view direction), and everything
    on the `view_dir` side of the folded surface is removed (`view_dir` points from the model towards the
    section viewer and lies in the path plane). The ends of the path are extended past the model, the model is
    split on the folded curtain, and a piece is kept when a ray from inside it towards the viewer crosses the
    curtain an odd number of times — i.e. the piece is on the far side of the surface."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeFace
    pts = [np.asarray(p, float) for p in path]
    if len(pts) < 2:
        raise KernelError("A section path needs at least two points")
    for a, b in zip(pts, pts[1:]):
        if np.linalg.norm(b - a) < 1e-9:
            raise KernelError("A section path has a zero-length segment")
    extr, view = _unit_np(extrude_dir), _unit_np(view_dir)
    perp = np.cross(extr, view)
    if np.linalg.norm(perp) < 1e-9:
        raise KernelError("The section view direction must lie in the section path's plane")
    perp = _unit_np(perp)
    lo, hi = bbox(shape)
    size = float(np.linalg.norm(hi - lo)) * 2 + 10
    ext = [pts[0] - _unit_np(pts[1] - pts[0]) * size] + pts + [pts[-1] + _unit_np(pts[-1] - pts[-2]) * size]
    faces = []
    for a, b in zip(ext, ext[1:]):
        poly = BRepBuilderAPI_MakePolygon()
        for q in (a - extr * size, b - extr * size, b + extr * size, a + extr * size):
            poly.Add(_pnt(q))
        poly.Close()
        faces.append(BRepBuilderAPI_MakeFace(poly.Wire(), True).Face())
    tool = compound(faces)
    P2 = np.array([[float(p @ perp), float(p @ view)] for p in ext])      # (across, towards viewer)

    def _kept(c):
        beta, alpha = float(c @ perp) + 1e-9, float(c @ view)              # the nudge breaks exact vertex ties
        crossings = 0
        for (b1, a1), (b2, a2) in zip(P2, P2[1:]):
            if b1 == b2:
                continue
            if (b1 <= beta < b2) or (b2 <= beta < b1):
                if a1 + (beta - b1) * (a2 - a1) / (b2 - b1) > alpha + 1e-9:
                    crossings += 1
        return crossings % 2 == 1

    keep = []
    for sol in solids(shape) or [shape]:
        sp = BRepAlgoAPI_Splitter()
        sp.SetArguments(_list([sol]))
        sp.SetTools(_list([tool]))
        sp.SetFuzzyValue(1e-7)
        sp.Build()
        if not sp.IsDone():
            keep.append(sol)
            continue
        for q in solids(sp.Shape()):
            if _kept(interior_point_solid(q)):
                keep.append(q)
    return compound(keep)


def section_faces_path(cut_shape, path, extrude_dir, view_dir, tol=1e-6):
    """The cut faces of a complex section, grouped by solid: faces lying in one of the path's segment planes.
    A segment whose plane contains the view direction (a stepped section's connecting plane, seen edge-on)
    makes no hatched area and is left out."""
    extr, view = _unit_np(extrude_dir), _unit_np(view_dir)
    planes = []
    pts = [np.asarray(p, float) for p in path]
    for a, b in zip(pts, pts[1:]):
        seg = b - a
        if np.linalg.norm(seg) < 1e-9:
            continue
        m = _unit_np(np.cross(_unit_np(seg), extr))
        if abs(float(m @ view)) >= 1e-6:
            planes.append((a, m))
    out = []
    for sol in solids(cut_shape):
        fs = []
        for f in faces(sol):
            pl = planar_face_plane(f)
            if pl is None:
                continue
            for a, m in planes:
                if abs(abs(float(pl.normal @ m)) - 1) < 1e-7 and \
                        abs(float((np.asarray(pl.origin) - a) @ m)) < tol * 100 + 1e-7:
                    fs.append(f)
                    break
        out.append(fs)
    return out


def section_faces(cut_shape, p0, n, tol=1e-6):
    """The cut faces of a section (those lying in the cutting plane), grouped by solid: [[faces of solid 0], …]."""
    p0, n = np.asarray(p0, float), _unit_np(n)
    out = []
    for sol in solids(cut_shape):
        fs = []
        for f in faces(sol):
            pl = planar_face_plane(f)
            if pl is not None and abs(abs(float(pl.normal @ n)) - 1) < 1e-7 and \
                    abs(float((np.asarray(pl.origin) - p0) @ n)) < tol * 100 + 1e-7:
                fs.append(f)
        out.append(fs)
    return out


def hatch_segments(face, origin, along, across, spacing):
    """Hatch lines filling a flat face: straight lines running `along`, `spacing` apart in the `across`
    direction (both in the face's plane), clipped to the face (holes stay empty). [(P, Q)] in 3D."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Common
    along, across = _unit_np(along), _unit_np(across)
    pts = np.array(_vertices_np(face) or [interior_point(face)])
    m = tessellate(face)
    if len(m.verts):
        pts = np.vstack([pts, m.verts.astype(float)])
    o = np.asarray(origin, float)
    a = (pts - o) @ along
    b = (pts - o) @ across
    if spacing <= 0 or (b.max() - b.min()) / spacing > 4000:
        return []
    k0, k1 = math.floor(b.min() / spacing), math.ceil(b.max() / spacing)
    lines = []
    for k in range(k0, k1 + 1):
        base = o + across * k * spacing
        P, Q = base + along * (a.min() - 1), base + along * (a.max() + 1)
        lines.append(BRepBuilderAPI_MakeEdge(_pnt(P), _pnt(Q)).Edge())
    if not lines:
        return []
    cm = BRepAlgoAPI_Common(compound(lines), face)
    cm.Build()
    if not cm.IsDone():
        return []
    out = []
    for e in edges(cm.Shape()):
        pl = discretize_edge(e)
        if len(pl) >= 2:
            out.append((np.asarray(pl[0], float), np.asarray(pl[-1], float)))
    return out


def split_by_plane(shape, plane: Plane):
    lo, hi = bbox(shape)
    size = float(np.linalg.norm(hi - lo)) * 2 + 10
    c = plane.origin + ((lo + hi) / 2 - plane.origin) - (((lo + hi) / 2 - plane.origin) @ plane.normal) * plane.normal
    u0, v0 = plane.to_local(c)
    tool = BRepBuilderAPI_MakeFace(gp_Pln(plane.gp_ax3()), u0 - size, u0 + size, v0 - size, v0 + size).Face()
    sp = BRepAlgoAPI_Splitter()
    sp.SetArguments(_list([shape]))
    sp.SetTools(_list([tool]))
    sp.SetFuzzyValue(1e-6)
    sp.Build()
    if not sp.IsDone():
        raise KernelError("Split failed")
    pieces = solids(sp.Shape())
    if len(pieces) < 2:
        raise KernelError("The plane doesn't cut through the part")
    return pieces


def plane_face(plane: Plane, around, size):
    """A square of a plane, 2·size across, centred where `around` projects onto it."""
    around = np.asarray(around, float)
    c = around - ((around - plane.origin) @ plane.normal) * plane.normal
    u0, v0 = plane.to_local(c)
    return BRepBuilderAPI_MakeFace(gp_Pln(plane.gp_ax3()), u0 - size, u0 + size, v0 - size, v0 + size).Face()


def extended_face(face, size):
    """The whole surface a face lies on, big enough (about `size`) to cut right through a part: a plane as a big
    square, a cylinder or cone all the way round and long, a sphere or torus complete, a surface swept from a
    curve (an extruded sketch curve) long. Other surfaces are used as they are."""
    from OCP.BRep import BRep_Tool
    from OCP.BRepTools import BRepTools
    from OCP.GeomAbs import (GeomAbs_Plane, GeomAbs_Cylinder, GeomAbs_Cone, GeomAbs_Sphere, GeomAbs_Torus,
                             GeomAbs_SurfaceOfExtrusion)
    ad = BRepAdaptor_Surface(face)
    t = ad.GetType()
    surf = BRep_Tool.Surface_s(face)
    u0, u1, v0, v1 = BRepTools.UVBounds_s(face)
    uc, vc = (u0 + u1) / 2, (v0 + v1) / 2
    if t == GeomAbs_Plane:
        u0, u1, v0, v1 = uc - size, uc + size, vc - size, vc + size
    elif t in (GeomAbs_Cylinder, GeomAbs_SurfaceOfExtrusion):
        if t == GeomAbs_Cylinder:
            u0, u1 = 0.0, 2 * math.pi
        v0, v1 = vc - size, vc + size
    elif t == GeomAbs_Cone:
        cone = ad.Cone()
        apex_v = -cone.RefRadius() / math.sin(cone.SemiAngle()) if abs(math.sin(cone.SemiAngle())) > 1e-9 else -1e9
        u0, u1 = 0.0, 2 * math.pi
        lo_, hi_ = vc - size, vc + size
        if apex_v < vc:
            lo_ = max(lo_, apex_v + 1e-6 * size)
        else:
            hi_ = min(hi_, apex_v - 1e-6 * size)
        v0, v1 = lo_, hi_
    elif t in (GeomAbs_Sphere, GeomAbs_Torus):
        u0, u1, v0, v1 = surf.Bounds()
    else:
        return face
    mf = BRepBuilderAPI_MakeFace(surf, u0, u1, v0, v1, 1e-7)
    if not mf.IsDone():
        return face
    out = mf.Face()
    if face.Orientation() == TopAbs_REVERSED:
        out.Reverse()
    return out


def _tool_normal_at(point, tool):
    """(distance, nearest point, unit normal there) from a point to a cutting surface, or None."""
    from OCP.BRepExtrema import BRepExtrema_DistShapeShape, BRepExtrema_IsInFace
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
    from OCP.BRepLProp import BRepLProp_SLProps
    p = np.asarray(point, float)
    dss = BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(_pnt(p)).Vertex(), tool)
    if not dss.IsDone():
        return None
    for i in range(1, dss.NbSolution() + 1):
        if dss.SupportTypeShape2(i) != BRepExtrema_IsInFace:
            continue
        f = _as_face(dss.SupportOnShape2(i))
        u, v = dss.ParOnFaceS2(i)
        pr = BRepLProp_SLProps(BRepAdaptor_Surface(f), u, v, 1, 1e-7)
        if not pr.IsNormalDefined():
            continue
        n = _np(pr.Normal())
        if f.Orientation() == TopAbs_REVERSED:
            n = -n
        return float(dss.Value()), _np(dss.PointOnShape2(i)), n / np.linalg.norm(n)
    return None


def side_of(point, tool) -> float:
    """Which side of a cutting surface (a face or a shell) a point is on: + on the side its normal points to."""
    p = np.asarray(point, float)
    got = _tool_normal_at(p, tool)
    if got is not None:
        return float((p - got[1]) @ got[2])
    best, dmin = 0.0, None
    for f in faces(tool):           # nearest spot is on an edge of the surface: use the nearest face's surface
        try:
            q, n = surface_point_normal(f, p)
        except KernelError:
            continue
        d = float(np.linalg.norm(p - q))
        if dmin is None or d < dmin:
            dmin, best = d, float((p - q) @ n)
    return best


def piece_side(piece, tool) -> float:
    """Which side of a cutting surface a piece cut off by it lies on (+ = the side the surface's normal points
    to). A piece the surface cut has a face lying on it, facing away from the piece: that settles it exactly.
    Otherwise a point inside the piece is tested."""
    lo, hi = bbox(piece)
    tol = float(np.linalg.norm(hi - lo)) * 1e-6 + 1e-7
    for f in faces(piece):
        try:
            q, n = surface_point_normal(f)
        except KernelError:
            continue
        got = _tool_normal_at(q, tool)
        if got is None or got[0] > tol:
            continue
        dot = float(n @ got[2])
        if abs(dot) > 0.5:
            return -dot              # the piece's outside faces against the tool's normal: it's on the + side
    if not solids(piece):                       # a piece of a surface: a point on it
        return side_of(surface_point_normal(faces(piece)[0])[0], tool)
    return side_of(interior_point_solid(piece), tool)


def split_with(shape, tools):
    """The solids a shape is cut into by any number of cutting surfaces (faces or shells). A surface (no solids)
    comes back as its pieces: faces still joined across an edge the tools didn't make stay together."""
    sp = BRepAlgoAPI_Splitter()
    sp.SetArguments(_list([shape]))
    sp.SetTools(_list(list(tools)))
    sp.SetFuzzyValue(1e-6)
    sp.Build()
    if not sp.IsDone():
        raise KernelError("Split failed")
    if solids(shape):
        return solids(sp.Shape())
    return _sheet_pieces(faces(sp.Shape()), tools)


def _sheet_pieces(fs, tools):
    """Faces of a split surface, grouped into pieces: two faces sharing an edge are one piece unless that edge lies
    on a tool (where the cut was)."""
    if not fs:
        return []
    lo, hi = bbox(compound(fs))
    tol = float(np.linalg.norm(np.asarray(hi) - np.asarray(lo))) * 1e-6 + 1e-6
    tool = compound(list(tools))
    parent = list(range(len(fs)))

    def root(i):
        while parent[i] != i:
            i = parent[i]
        return i
    owners = {}
    for i, f in enumerate(fs):
        for e in edges(f):
            key = None
            for x in owners:
                if x.IsSame(e):
                    key = x
                    break
            if key is None:
                owners[e] = [i]
            else:
                owners[key].append(i)
    for e, idx in owners.items():
        if len(idx) < 2:
            continue
        pts = discretize_edge(e)
        mid = np.asarray(pts[len(pts) // 2], float)
        if _dist_point_shape(mid, tool) <= tol:
            continue                                     # the cut: the faces on either side are separate pieces
        for j in idx[1:]:
            parent[root(j)] = root(idx[0])
    groups = {}
    for i in range(len(fs)):
        groups.setdefault(root(i), []).append(fs[i])
    out = []
    for g in groups.values():
        if len(g) == 1:
            out.append(g[0])
        else:
            from OCP.BRepBuilderAPI import BRepBuilderAPI_Sewing
            sew = BRepBuilderAPI_Sewing(1e-6)
            for f in g:
                sew.Add(f)
            sew.Perform()
            out.append(sew.SewedShape())
    return out


def split_faces(shape, face_list, tools):
    """The shape with each of the faces divided where the tools cross it (the curves of their intersection are
    imprinted); None if no tool crosses any of the faces."""
    from OCP.BRepFeat import BRepFeat_SplitShape
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Section
    sp = BRepFeat_SplitShape(shape)
    n = 0
    for f in face_list:
        for t in tools:
            sec = BRepAlgoAPI_Section(f, t, False)
            sec.ComputePCurveOn1(True)
            sec.Approximation(True)
            sec.Build()
            if not sec.IsDone():
                continue
            for e in edges(sec.Shape()):
                try:
                    sp.Add(_caster("Edge")(e), _caster("Face")(f))
                    n += 1
                except Exception:
                    continue
    if not n:
        return None
    try:
        sp.Build()
    except Exception as exc:
        raise KernelError("Couldn't split those faces") from exc
    if not sp.IsDone():
        raise KernelError("Couldn't split those faces")
    out = sp.Shape()
    if not is_valid(out) or len(faces(out)) <= len(faces(shape)):
        return None
    return out


def transform(shape, translate_v=(0, 0, 0), axis_p=(0, 0, 0), axis_d=(0, 0, 1), angle_deg=0.0):
    t = gp_Trsf()
    if abs(angle_deg) > 1e-12:
        t.SetRotation(gp_Ax1(_pnt(axis_p), _dir(axis_d)), math.radians(angle_deg))
    m = gp_Trsf()
    m.SetTranslation(_vec(translate_v))
    t = m.Multiplied(t)
    return BRepBuilderAPI_Transform(shape, t, True).Shape()


def wire_frames(wire, distances, from_end=False):
    """Points and unit tangents along a wire at the given arc-length distances from its start (or its end, going
    back): [(point, tangent)], plus the wire's length and whether it's closed."""
    from OCP.BRepAdaptor import BRepAdaptor_CompCurve
    from OCP.GCPnts import GCPnts_AbscissaPoint
    c = BRepAdaptor_CompCurve(wire)
    length = GCPnts_AbscissaPoint.Length_s(c)
    u0 = c.FirstParameter()
    out = []
    for s in distances:
        s = float(min(max(s, 0.0), length))
        if from_end:
            s = length - s
        u = GCPnts_AbscissaPoint(c, s, u0).Parameter() if s > 1e-12 else u0
        pnt, vec = gp_Pnt(), gp_Vec()
        c.D1(u, pnt, vec)
        t = np.array([vec.X(), vec.Y(), vec.Z()], float)
        t = t / (np.linalg.norm(t) or 1.0)
        out.append((np.array([pnt.X(), pnt.Y(), pnt.Z()], float), -t if from_end else t))
    return out, float(length), bool(c.IsClosed())


def cylinder(base, direction, radius, height):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    ax = gp_Ax2(_pnt(base), _dir(direction))
    return BRepPrimAPI_MakeCylinder(ax, float(radius), float(height)).Shape()


def prism_from_points(points, vec):
    """A solid: the flat polygon through `points` (in order) swept along the vector `vec`."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
    poly = BRepBuilderAPI_MakePolygon()
    for q in points:
        poly.Add(_pnt(q))
    poly.Close()
    face = BRepBuilderAPI_MakeFace(poly.Wire(), True).Face()
    return BRepPrimAPI_MakePrism(face, _vec(vec)).Shape()


def cone(base, direction, r1, r2, height):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCone
    ax = gp_Ax2(_pnt(base), _dir(direction))
    return BRepPrimAPI_MakeCone(ax, float(r1), float(r2), float(height)).Shape()


# --------------------------------------------------------------------------- modelled threads

# ISO 261 coarse pitches
ISO_PITCH = {"M1.6": 0.35, "M2": 0.4, "M2.5": 0.45, "M3": 0.5, "M4": 0.7, "M5": 0.8, "M6": 1.0, "M8": 1.25,
             "M10": 1.5, "M12": 1.75, "M14": 2.0, "M16": 2.0, "M20": 2.5, "M24": 3.0}
THREAD_H = 0.5413   # thread depth (5H/8) as a fraction of the pitch, ISO 68-1


def thread_depth(pitch, angle=60.0):
    """Depth of a thread with this included flank angle (degrees). The profile keeps the ISO
    proportions — crest flat P/8, root gap P/4 — so 60° is the ISO 68-1 depth and 55° about the
    Whitworth/BSP depth. A wider angle gives a shallower thread, a narrower one a deeper thread."""
    angle = float(angle)
    if not 20.0 <= angle <= 120.0:
        raise KernelError("Thread angle must be between 20° and 120°")
    if abs(angle - 60.0) < 1e-9:
        return THREAD_H * float(pitch)
    return 0.3125 * float(pitch) / math.tan(math.radians(angle / 2))


def _frame(origin, axis):
    """Transform from the local Z-up thread frame to world (origin, axis)."""
    t = gp_Trsf()
    t.SetTransformation(gp_Ax3(_pnt(origin), _dir(axis)), gp_Ax3(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)))
    return t


def _uv_segment(surf, a, b):
    """An edge on `surf` that is a straight line in its (angle, height) parameters — on a
    cylinder that's an exact helix (or a straight vertical line)."""
    from OCP.Geom2d import Geom2d_Line
    from OCP.gp import gp_Pnt2d, gp_Dir2d
    from OCP.BRepLib import BRepLib
    dx, dy = b[0] - a[0], b[1] - a[1]
    L = math.hypot(dx, dy)
    e = BRepBuilderAPI_MakeEdge(Geom2d_Line(gp_Pnt2d(*a), gp_Dir2d(dx, dy)), surf, 0.0, L).Edge()
    # long helices need enough approximation segments (about 8 per turn) to stay accurate
    turns = abs(dx) / (2 * math.pi)
    BRepLib.BuildCurves3d_s(e, 1e-7, GeomAbs_C1, 14, max(30, int(math.ceil(turns * 8))))
    return e


def _tooth(r_in, r_out, w_in, w_out, pitch, z0, turns, left=False):
    """One continuous helical thread tooth about +Z, built face by face: its base and crest are exact
    cylinder faces and its flanks are ruled between exact helices. Base width w_in at r_in, crest
    width w_out at r_out.

    Every face covers at most one turn (the tooth is split at angle 0 on each turn). A single face
    that wraps the cylinder many times is legal in OpenCascade, but its boolean operations then
    produce subtly wrong results on some lengths; one turn per face keeps them exact."""
    from OCP.Geom import Geom_CylindricalSurface
    from OCP.BRepFill import BRepFill
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Sewing, BRepBuilderAPI_MakeSolid
    sgn = -1.0 if left else 1.0
    S_in = Geom_CylindricalSurface(gp_Ax3(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), r_in)
    S_out = Geom_CylindricalSurface(gp_Ax3(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)), r_out)
    n = max(1, int(round(turns)))
    faces_ = []

    def band(S, w, k):
        u0, u1 = sgn * 2 * math.pi * k, sgn * 2 * math.pi * (k + 1)
        h0, h1 = z0 + k * pitch, z0 + (k + 1) * pitch
        pts = [(u0, h0 - w / 2), (u1, h1 - w / 2), (u1, h1 + w / 2), (u0, h0 + w / 2)]
        es = [_uv_segment(S, pts[i], pts[(i + 1) % 4]) for i in range(4)]
        mw = BRepBuilderAPI_MakeWire()
        for e in es:
            mw.Add(e)
        return BRepBuilderAPI_MakeFace(S, mw.Wire(), True).Face(), es

    for k in range(n):
        f_in, e_in = band(S_in, w_in, k)
        f_out, e_out = band(S_out, w_out, k)
        faces_ += [f_in, f_out, BRepFill.Face_s(e_in[0], e_out[0]), BRepFill.Face_s(e_in[2], e_out[2])]
        if k == 0:
            faces_.append(BRepFill.Face_s(e_in[3], e_out[3]))     # start wall
        if k == n - 1:
            faces_.append(BRepFill.Face_s(e_in[1], e_out[1]))     # end wall
    sew = BRepBuilderAPI_Sewing(1e-6)
    for f in faces_:
        sew.Add(f)
    sew.Perform()
    shell = _caster("Shell")(sew.SewedShape())
    sol = BRepBuilderAPI_MakeSolid(shell).Solid()
    if volume(sol) < 0:
        sol.Reverse()
    return sol


def _local_cylinder(r, z0, z1):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    return BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, z0), gp_Dir(0, 0, 1)), float(r), float(z1 - z0)).Shape()


_ROD_CACHE: dict = {}     # same rod (radii, pitch, ends, hand) -> its solid; holes in a part are usually alike


def _threaded_rod(rmin, rmaj, pitch, a, b, left=False, angle=60.0, starts=1):
    """A threaded rod about +Z (see _build_threaded_rod). Building one is the slow part of a Thread
    feature, so identical rods (four tapped holes of one size, or the same thread on the next rebuild)
    are built once and reused. The result is only ever copied/transformed, never changed."""
    key = tuple(round(float(x), 9) for x in (rmin, rmaj, pitch, a, b, angle)) + (bool(left), int(starts))
    hit = _ROD_CACHE.get(key)
    if hit is None:
        hit = _build_threaded_rod(rmin, rmaj, pitch, a, b, left, angle, starts)
        if len(_ROD_CACHE) > 64:
            _ROD_CACHE.pop(next(iter(_ROD_CACHE)))
        _ROD_CACHE[key] = hit
    return hit


def _build_threaded_rod(rmin, rmaj, pitch, a, b, left=False, angle=60.0, starts=1):
    """A threaded rod about +Z from z=a to z=b (core at rmin, crests at rmaj), with ISO proportions
    (crest flat P/8) and this included flank angle. `starts` teeth sit one pitch apart, each winding
    with a lead of starts × pitch (a multi-start thread screws in that many times faster).
    Each tooth's base sits a little inside the core (flanks extended at the flank angle) — with the
    exact-helix tooth that joins reliably and about 3× faster than a base lying exactly on the core."""
    P = float(pitch)
    n = int(starts)
    if n < 1:
        raise KernelError("A thread needs at least one start")
    if rmaj - rmin < 1e-3:
        raise KernelError("Thread is too shallow")
    if b - a <= 1e-6:
        raise KernelError("Thread length must be positive")
    lead = n * P
    eps = 0.05 * P
    w_in = 0.75 * P + 2 * eps * math.tan(math.radians(float(angle) / 2))
    start = a - 2 * lead
    turns = int(math.ceil((b + 2 * lead - start) / lead))
    # the core must reach well past both ends of every tooth (its end turns are about a lead wide):
    # a tooth end poking out of the core's flat end makes the join subtly broken
    rod = _local_cylinder(rmin, start - 1.5 * lead, start + turns * lead + (n - 1) * P + 1.5 * lead)
    for k in range(n):
        tooth = _tooth(rmin - eps, rmaj, w_in, 0.125 * P, lead, start + k * P, turns, left)
        rod = fuse(rod, tooth, check=True, single=True)
    return common(rod, _local_cylinder(rmaj + 0.1 * P, a, b), check=True)


def threaded_plugs(origin, axis, major, pitch, z0, z1, core_r=None, extend=(True, True), left=False, clearance=0.0,
                   angle=60.0, starts=1):
    """Solids that, cut from a part, leave an internal (tapped) thread along `axis` between
    distances z0 and z1 from `origin`. `extend` says whether each end opens into air (the thread then
    runs out cleanly past it). core_r: radius of an existing hole the thread is cut into.
    clearance: extra radial room (mm), e.g. for 3D-printed threads. angle: included flank angle;
    starts: number of thread starts."""
    P = float(pitch)
    rmaj = major / 2 + clearance
    rmin = max(rmaj - thread_depth(P, angle), core_r or 0.0)
    run = 2 * P * max(1, int(starts))
    a = z0 - (run if extend[0] else 0.0)
    b = z1 + (run if extend[1] else 0.0)
    rod = _threaded_rod(rmin, rmaj, P, a, b, left, angle, starts)
    return [BRepBuilderAPI_Transform(rod, _frame(origin, axis), True).Shape()]


def lead_in_tool(origin, axis, rmin, rmaj, z_end, outward, internal, pitch):
    """A ring that, cut from a thread's open end, leaves a 45° lead-in chamfer so the first turn
    starts cleanly instead of as a thin sliver. External threads are chamfered from the minor
    diameter at the end face; internal ones get a countersink out to the major diameter.
    z_end: the end along `axis` from `origin`; outward: +1 if the air beyond it is at larger z."""
    s = 1.0 if outward > 0 else -1.0
    ext = 0.2 * float(pitch)                   # reach a little past the end face, into the air
    if internal:
        lo = rmin - 0.05 * pitch
        pts = [(rmaj, z_end), (rmaj + ext, z_end + s * ext), (lo, z_end + s * ext),
               (lo, z_end - s * (rmaj - lo))]
    else:
        hi = rmaj + 0.1 * pitch
        pts = [(rmin, z_end), (rmin, z_end + s * ext), (hi, z_end + s * ext), (hi, z_end - s * (hi - rmin))]
    mw = BRepBuilderAPI_MakeWire()
    for (r0, h0), (r1, h1) in zip(pts, pts[1:] + pts[:1]):
        mw.Add(BRepBuilderAPI_MakeEdge(gp_Pnt(r0, 0, h0), gp_Pnt(r1, 0, h1)).Edge())
    face = BRepBuilderAPI_MakeFace(mw.Wire(), True).Face()
    ring = BRepPrimAPI_MakeRevol(face, gp_Ax1(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1))).Shape()
    return BRepBuilderAPI_Transform(ring, _frame(origin, axis), True).Shape()


def cut_internal_threads(shape, jobs):
    """Tap several threads at once: jobs are cut_internal_thread argument tuples (origin, axis, major,
    pitch, z0, z1, kw). All the plugs go in one cut, much quicker than one cut per hole on an ever more
    detailed part. Falls back to one at a time if the plugs touch or the combined cut fails."""
    plugs = []
    for origin, axis, major, pitch, z0, z1, kw in jobs:
        plugs += threaded_plugs(origin, axis, major, pitch, z0, z1, **kw)
    boxes = [bbox(pl) for pl in plugs]
    apart = all(np.any(boxes[i][1] < boxes[j][0] - 1e-6) or np.any(boxes[j][1] < boxes[i][0] - 1e-6)
                for i in range(len(boxes)) for j in range(i + 1, len(boxes)))
    if len(plugs) > 1 and apart:
        n0 = len(faces(shape))
        try:
            out = cut(shape, compound(plugs), check=True)
            # each thread adds faces; if any plug missed the material, redo one by one for the right message
            if len(faces(out)) >= n0 + len(jobs):
                return out
        except KernelError:
            pass
    for origin, axis, major, pitch, z0, z1, kw in jobs:
        shape = cut_internal_thread(shape, origin, axis, major, pitch, z0, z1, **kw)
    return shape


def cut_internal_thread(shape, origin, axis, major, pitch, z0, z1, **kw):
    """Tap a thread into `shape`: cut the threaded plug sections out of it, one at a time."""
    n0 = len(faces(shape))
    for plug in threaded_plugs(origin, axis, major, pitch, z0, z1, **kw):
        shape = cut(shape, plug, check=True)
    if len(faces(shape)) <= n0:
        raise KernelError("The thread didn't cut into any material here")
    return shape


def external_thread(shape, origin, axis, shaft_r, pitch, z0, z1, left=False, clearance=0.0, angle=60.0, starts=1):
    """Thread a round shaft: the plain section between z0 and z1 is replaced by a threaded rod
    whose crests sit on the shaft's surface (less any clearance)."""
    P = float(pitch)
    rmaj = shaft_r - clearance
    T = _frame(origin, axis)
    sleeve = BRepBuilderAPI_Transform(_local_cylinder(shaft_r + 0.1 * P, z0, z1), T, True).Shape()
    n0 = len(faces(shape))
    rod = _threaded_rod(rmaj - thread_depth(P, angle), rmaj, P, z0, z1, left, angle, starts)
    rod = BRepBuilderAPI_Transform(rod, T, True).Shape()
    lo, hi = bbox(shape)
    slo, shi = bbox(sleeve)
    if np.all(lo >= slo - 1e-6) and np.all(hi <= shi + 1e-6):
        # the thread runs the whole length of a plain rod: nothing is left of the original, it *is* the rod
        return rod
    shape = cut(shape, sleeve, check=True)
    out = fuse(shape, rod, check=True, single=True)
    if len(faces(out)) <= n0:
        raise KernelError("Couldn't thread this shaft")
    return out


def material_at(shape, point) -> bool:
    from OCP.BRepClass3d import BRepClass3d_SolidClassifier
    from OCP.TopAbs import TopAbs_IN
    c = BRepClass3d_SolidClassifier(shape, _pnt(point), 1e-7)
    return c.State() == TopAbs_IN


def cylinder_face_frame(face):
    """For a cylindrical face: (axis point, unit axis, radius, z-min, z-max along the axis, is_hole)."""
    from OCP.BRepLProp import BRepLProp_SLProps
    ad = BRepAdaptor_Surface(face)
    if ad.GetType() != GeomAbs_Cylinder:
        raise KernelError("Pick a round (cylindrical) face")
    cy = ad.Cylinder()
    p0 = _np(cy.Axis().Location())
    d = _np(cy.Axis().Direction())
    r = cy.Radius()
    zs = [float((v - p0) @ d) for v in _vertices_np(face)]
    poly = [np.asarray(q, float) for e in edges(face) for q in discretize_edge(e, r * 0.01)]
    zs += [float((q - p0) @ d) for q in poly]
    u = (ad.FirstUParameter() + ad.LastUParameter()) / 2
    v = (ad.FirstVParameter() + ad.LastVParameter()) / 2
    props = BRepLProp_SLProps(ad, u, v, 1, 1e-7)
    n = _np(props.Normal())
    if face.Orientation() == TopAbs_REVERSED:
        n = -n
    pt = _np(props.Value())
    radial = pt - p0 - ((pt - p0) @ d) * d
    is_hole = float(n @ radial) < 0          # normal points at the axis: material is outside → a hole
    return p0, d, r, min(zs), max(zs), is_hole


# --------------------------------------------------------------------------- section view

def section_caps(shape, plane: Plane):
    """Faces where `plane` cuts `shape` (the solid caps shown in a section view).
    Material on the +normal side is removed."""
    lo, hi = bbox(shape)
    c = (lo + hi) / 2
    size = float(np.linalg.norm(hi - lo)) + 10
    d0 = float((c - plane.origin) @ plane.normal)
    if d0 - size > 0 or d0 + size < 0:
        return []                                  # plane misses the part entirely
    u0, v0 = plane.to_local(c)
    big = BRepBuilderAPI_MakeFace(gp_Pln(plane.gp_ax3()), u0 - size, u0 + size, v0 - size, v0 + size).Face()
    try:
        common_ = BRepAlgoAPI_Common(shape, big)
        common_.Build()
        if not common_.IsDone():
            return []
        return [f for f in faces(common_.Shape())]
    except Exception:
        return []


# --------------------------------------------------------------------------- assemblies: placement, storage, export

def trsf_from_matrix(M) -> gp_Trsf:
    """A 4x4 rigid transform (numpy) as an OpenCascade gp_Trsf."""
    M = np.asarray(M, float)
    t = gp_Trsf()
    t.SetValues(*(float(M[r, c]) for r in range(3) for c in range(4)))
    return t


def transform_matrix(shape, M):
    """A copy of the shape moved by a 4x4 rigid transform (numpy)."""
    return BRepBuilderAPI_Transform(shape, trsf_from_matrix(M), True).Shape()


def scale(shape, centre, factor):
    """A copy of the shape scaled by `factor` the same in every direction, about `centre`."""
    t = gp_Trsf()
    t.SetScale(_pnt(centre), float(factor))
    return BRepBuilderAPI_Transform(shape, t, True).Shape()


def located(shape, M):
    """The shape placed by a 4x4 rigid transform. Shares geometry with the original (cheap)."""
    M = np.asarray(M, float)
    if np.allclose(M, np.eye(4), atol=1e-12):
        return shape
    return shape.Moved(TopLoc_Location(trsf_from_matrix(M)))


def shape_to_brep(shape, triangles=True) -> bytes:
    """Serialise a shape (OpenCascade's native BREP text), zlib-compressed. triangles=False leaves out any
    display mesh the shape carries (exact geometry only: smaller)."""
    import os, tempfile, zlib
    from OCP.BRepTools import BRepTools
    fd, path = tempfile.mkstemp(suffix=".brep")
    os.close(fd)
    try:
        if triangles:
            BRepTools.Write_s(shape, path)
        else:
            from OCP.TopTools import TopTools_FormatVersion
            BRepTools.Write_s(shape, path, False, False, TopTools_FormatVersion.TopTools_FormatVersion_VERSION_1)
        with open(path, "rb") as fh:
            return zlib.compress(fh.read(), 6)
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def shape_from_brep(data: bytes):
    import os, tempfile, zlib
    from OCP.BRepTools import BRepTools
    from OCP.TopoDS import TopoDS_Shape
    fd, path = tempfile.mkstemp(suffix=".brep")
    with os.fdopen(fd, "wb") as fh:
        fh.write(zlib.decompress(data))
    try:
        shp = TopoDS_Shape()
        BRepTools.Read_s(shp, path, BRep_Builder())
        if shp.IsNull():
            raise KernelError("Stored part copy is unreadable")
        return shp
    finally:
        try:
            os.remove(path)
        except OSError:
            pass


def export_step_named(items, path, assembly_name="Assembly"):
    """STEP export as a real assembly: one product per distinct part, placed once per instance, keeping
    names and colours. items: [(local shape, 4x4 transform, instance name, (r, g, b) or None)]."""
    try:
        from OCP.STEPCAFControl import STEPCAFControl_Writer
        from OCP.TDocStd import TDocStd_Document
        from OCP.TCollection import TCollection_ExtendedString
        from OCP.XCAFDoc import XCAFDoc_DocumentTool, XCAFDoc_ColorGen
        from OCP.TDataStd import TDataStd_Name
        from OCP.Quantity import Quantity_Color, Quantity_TOC_RGB
        doc = TDocStd_Document(TCollection_ExtendedString("XmlOcaf"))
        st = XCAFDoc_DocumentTool.ShapeTool_s(doc.Main())
        ct = XCAFDoc_DocumentTool.ColorTool_s(doc.Main())
        top = st.NewShape()
        TDataStd_Name.Set_s(top, TCollection_ExtendedString(str(assembly_name)))
        protos = []                       # [(shape, label)] one product per distinct part
        for shape, M, name, color in items:
            lab = next((l for s, l in protos if s.IsSame(shape)), None)
            if lab is None:
                lab = st.AddShape(shape, False)
                base = str(name).rsplit(" <", 1)[0] if name else "Part"
                TDataStd_Name.Set_s(lab, TCollection_ExtendedString(base))
                if color is not None:
                    ct.SetColor(lab, Quantity_Color(float(color[0]), float(color[1]), float(color[2]),
                                                    Quantity_TOC_RGB), XCAFDoc_ColorGen)
                protos.append((shape, lab))
            comp = st.AddComponent(top, lab, TopLoc_Location(trsf_from_matrix(M)))
            if name:
                TDataStd_Name.Set_s(comp, TCollection_ExtendedString(str(name)))
        st.UpdateAssemblies()
        w = STEPCAFControl_Writer()
        w.SetNameMode(True)
        w.SetColorMode(True)
        if not w.Transfer(doc, STEPControl_AsIs):
            raise KernelError("transfer failed")
        if w.Write(str(path)) != IFSelect_RetDone:
            raise KernelError("write failed")
    except Exception:
        export_step([located(s, M) for s, M, _n, _c in items], path)


def save_step_result(result, prefix, meshes=None):
    """Write an import result as prefix.brep (all solids) + prefix.json (names, colours) — used to pass a STEP
    file read in a background process back to the app quickly. meshes (tessellate() of each solid, made in the
    background too) go in prefix.mesh.npz."""
    import json as _json
    comp = compound([sol for sol, *_ in result])
    from OCP.BRepTools import BRepTools
    if meshes:
        BRepTools.Clean_s(comp)          # the meshes travel separately; keep the .brep small and quick to read
    BRepTools.Write_s(comp, prefix + ".brep")
    if meshes:
        save_meshes(meshes, prefix + ".mesh.npz")
    meta = [{"name": nm, "color": list(c) if c else None, "faces": {str(k): list(v) for k, v in (fc or {}).items()}}
            for _s, nm, c, fc in result]
    with open(prefix + ".json", "w") as fh:
        _json.dump(meta, fh)


def load_step_result(prefix):
    import json as _json
    from OCP.BRepTools import BRepTools
    from OCP.TopoDS import TopoDS_Shape, TopoDS_Iterator
    shp = TopoDS_Shape()
    BRepTools.Read_s(shp, prefix + ".brep", BRep_Builder())
    with open(prefix + ".json") as fh:
        meta = _json.load(fh)
    sols = []
    it = TopoDS_Iterator(shp)
    while it.More():
        sols.append(it.Value())
        it.Next()
    if len(sols) != len(meta):
        raise KernelError("Background STEP read returned mismatched data")
    return [(sol, m["name"], tuple(m["color"]) if m["color"] else None,
             {int(k): tuple(v) for k, v in m["faces"].items()}) for sol, m in zip(sols, meta)]


def save_meshes(meshes, path):
    arrs = {"n": np.array([len(meshes)])}
    for i, m in enumerate(meshes):
        ep = [np.asarray(e, np.float32).reshape(-1, 3) for e in m.edge_polys]
        arrs[f"{i}v"], arrs[f"{i}n"], arrs[f"{i}t"], arrs[f"{i}tf"] = m.verts, m.normals, m.tris, m.tri_face
        arrs[f"{i}fr"] = np.asarray(m.face_ranges, np.int64).reshape(-1, 2)
        arrs[f"{i}e"] = np.vstack(ep) if ep else np.zeros((0, 3), np.float32)
        arrs[f"{i}eo"] = np.cumsum([0] + [len(e) for e in ep])
        arrs[f"{i}x"] = np.asarray(m.vertices, np.float32).reshape(-1, 3)
        arrs[f"{i}fe"] = np.array([k for fe in m.face_edges for k in fe], np.int64)
        arrs[f"{i}feo"] = np.cumsum([0] + [len(fe) for fe in m.face_edges])
        sk = sorted(m.seam_polys)
        sp = [np.asarray(m.seam_polys[k], np.float32).reshape(-1, 3) for k in sk]
        arrs[f"{i}si"] = np.asarray(sk, np.int64)
        arrs[f"{i}s"] = np.vstack(sp) if sp else np.zeros((0, 3), np.float32)
        arrs[f"{i}so"] = np.cumsum([0] + [len(e) for e in sp])
    np.savez(path, **arrs)


def load_step_meshes(prefix, result):
    """Meshes saved by the background reader for `result` (from load_step_result), or None. A mesh is only
    used if it matches its solid's face and edge counts."""
    import os as _os
    path = prefix + ".mesh.npz"
    if not _os.path.exists(path):
        return None
    try:
        z = np.load(path)
        if int(z["n"][0]) != len(result):
            return None
        out = []
        for i, (sol, *_r) in enumerate(result):
            eo, feo = z[f"{i}eo"], z[f"{i}feo"]
            e, fe = z[f"{i}e"], z[f"{i}fe"].tolist()
            m = Mesh(z[f"{i}v"], z[f"{i}n"], z[f"{i}t"], z[f"{i}tf"], [tuple(r) for r in z[f"{i}fr"].tolist()],
                     [e[eo[k]:eo[k + 1]] for k in range(len(eo) - 1)], z[f"{i}x"],
                     [fe[feo[k]:feo[k + 1]] for k in range(len(feo) - 1)])
            if f"{i}si" in z.files:                  # (files saved before seam edges were kept have none)
                so, s = z[f"{i}so"], z[f"{i}s"]
                m.seam_polys = {int(k): s[so[j]:so[j + 1]] for j, k in enumerate(z[f"{i}si"].tolist())}
            ok = len(m.face_ranges) == len(faces(sol)) and len(m.edge_polys) == len(edges(sol))
            out.append(m if ok else None)
        return out
    except Exception:
        return None


def face_edge_indices(shape, face_indices):
    """Indices (in edges(shape) order) of the edges bounding the given faces."""
    m = TopTools_IndexedMapOfShape()
    TopExp.MapShapes_s(shape, TopAbs_EDGE, m)
    fs = faces(shape)
    out = set()
    for fi in face_indices:
        if 0 <= fi < len(fs):
            for e in edges(fs[fi]):
                k = m.FindIndex(e)
                if k > 0:
                    out.add(k - 1)
    return out


# --------------------------------------------------------------------------- 2D drawing views (hidden-line removal)

_HLR_CACHE: dict = {}


def _hlr_curves(compound_shape, defl):
    """2D curves of an HLR result compound (it lies in the projection plane, z = 0)."""
    out = []
    if compound_shape is None or compound_shape.IsNull():
        return out
    for e in edges(compound_shape):
        try:
            ad = BRepAdaptor_Curve(e)
            ct = ad.GetType()
            a, b = ad.FirstParameter(), ad.LastParameter()
            if ct == GeomAbs_Line:
                p0, p1 = _np(ad.Value(a)), _np(ad.Value(b))
                if np.linalg.norm(p1[:2] - p0[:2]) > 1e-9:
                    out.append(("line", (float(p0[0]), float(p0[1])), (float(p1[0]), float(p1[1]))))
                continue
            if ct == GeomAbs_Circle:
                ci = ad.Circle()
                c = _np(ci.Location())
                r = ci.Radius()
                p0, p1 = _np(ad.Value(a)), _np(ad.Value(b))
                a0 = math.atan2(p0[1] - c[1], p0[0] - c[0])
                sweep = b - a
                if _np(ci.Axis().Direction())[2] < 0:     # runs clockwise on the paper: flip to counter-clockwise
                    a0 = math.atan2(p1[1] - c[1], p1[0] - c[0])
                out.append(("circle", (float(c[0]), float(c[1])), float(r), float(a0), float(a0 + sweep)))
                continue
            pts = discretize_edge(e, defl)
            if len(pts) == 2:
                p0, p1 = pts[0], pts[1]
                if abs(p1[0] - p0[0]) + abs(p1[1] - p0[1]) > 1e-12:
                    out.append(("line", (float(p0[0]), float(p0[1])), (float(p1[0]), float(p1[1]))))
                continue
            if len(pts) >= 2:
                xy = np.asarray(pts, float)[:, :2]
                # a curve seen edge-on (e.g. a hole's rim from the side) is just a straight line
                ctr = xy.mean(axis=0)
                _u, _s, vt = np.linalg.svd(xy - ctr)
                dd = vt[0]
                if float(np.max(np.abs((xy - ctr) @ np.array([-dd[1], dd[0]])))) < max(defl, 1e-7):
                    t = (xy - ctr) @ dd
                    a2, b2 = ctr + dd * t.min(), ctr + dd * t.max()
                    if np.linalg.norm(b2 - a2) > 1e-9:
                        out.append(("line", (float(a2[0]), float(a2[1])), (float(b2[0]), float(b2[1]))))
                    continue
                out.append(("poly", [(float(q[0]), float(q[1])) for q in xy]))
        except Exception:
            continue
    return out


def _line_param(p, q):
    """(direction angle, offset from the origin, t0, t1) of the infinite line through p, q, with t measured along
    a fixed direction of that line — so collinear segments can be compared as intervals."""
    dx, dy = q[0] - p[0], q[1] - p[1]
    n = math.hypot(dx, dy)
    if n < 1e-15:
        return None
    dx, dy = dx / n, dy / n
    if dx < 0 or (dx == 0 and dy < 0):
        dx, dy = -dx, -dy
    t0, t1 = p[0] * dx + p[1] * dy, q[0] * dx + q[1] * dy
    return math.atan2(dy, dx), p[0] * dy - p[1] * dx, min(t0, t1), max(t0, t1)


def _drop_covered(hidden, visible, tol):
    """Hidden lines lying exactly under visible ones (e.g. a back edge right behind a front edge) are left out.
    Visible lines are grouped by the infinite line they're on and sorted along it, so finding whether a hidden
    line is covered is a binary search — fast even with tens of thousands of edges (big STEP models)."""
    import bisect
    ang_q, off_q = 1e-6, max(tol * 10, 1e-9)
    groups = {}
    for c in visible:
        if c[0] != "line":
            continue
        lp = _line_param(c[1], c[2])
        if lp is not None:
            k = (int(round(lp[0] / ang_q)), int(round(lp[1] / off_q)))
            groups.setdefault(k, []).append((lp[2], lp[3]))
    index = {}
    for k, iv in groups.items():
        iv.sort()
        starts = [a for a, _b in iv]
        best, run = [], -1e300
        for _a, b in iv:
            run = max(run, b)
            best.append(run)                 # furthest reach of any interval starting at or before this one
        index[k] = (starts, best)
    circ = {}
    for c in visible:
        if c[0] == "circle":
            circ.setdefault((round(c[1][0] / off_q), round(c[1][1] / off_q)), []).append(c[2])
    out = []
    for c in hidden:
        if c[0] == "line":
            lp = _line_param(c[1], c[2])
            if lp is not None:
                k0, k1 = int(round(lp[0] / ang_q)), int(round(lp[1] / off_q))
                covered = False
                for da in (-1, 0, 1):
                    for do in (-1, 0, 1):
                        ix = index.get((k0 + da, k1 + do))
                        if ix is None:
                            continue
                        j = bisect.bisect_right(ix[0], lp[2] + tol) - 1
                        if j >= 0 and ix[1][j] >= lp[3] - tol:
                            covered = True
                            break
                    if covered:
                        break
                if covered:
                    continue
        elif c[0] == "circle":
            kx, ky = round(c[1][0] / off_q), round(c[1][1] / off_q)
            if any(abs(r - c[2]) < tol for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                   for r in circ.get((kx + dx, ky + dy), ())):
                continue
        out.append(c)
    return out


def view_axes(d, up):
    """Right / up / towards-the-viewer unit vectors of a drawing view."""
    d = np.asarray(d, float)
    d = d / np.linalg.norm(d)
    up = np.asarray(up, float)
    up = up - d * (up @ d)
    if np.linalg.norm(up) < 1e-9:
        up = np.array([0.0, 0, 1]) if abs(d[2]) < 0.9 else np.array([0.0, 1, 0])
        up = up - d * (up @ d)
    up = up / np.linalg.norm(up)
    right = np.cross(up, d)
    return right, up, d


def _hlr_key(shape, d, up, fast=False):
    _r, upv, dv = view_axes(d, up)
    return (id(shape), tuple(np.round(dv, 9)), tuple(np.round(upv, 9)), bool(fast))


def hlr_cached(shape, d, up):
    """The exact view if it has been worked out already, else None."""
    hit = _HLR_CACHE.get(_hlr_key(shape, d, up))
    return hit[1] if hit is not None and hit[0] is shape else None


def hlr_store(shape, d, up, res, fast=False):
    if len(_HLR_CACHE) > 96:
        _HLR_CACHE.clear()
    _HLR_CACHE[_hlr_key(shape, d, up, fast)] = (shape, res)


def hlr_project(shape, d, up, defl=None, fast=False):
    """Hidden-line views for 2D drawings, like Onshape's. d = direction from the part towards the viewer.
    Returns {"visible", "hidden", "tangent"}: lists of ("line", p0, p1) / ("circle", centre, r, a0, a1)
    / ("poly", points) in the view's 2D coordinates (model units; x = right, y = up, origin = world origin).
    fast=True works from the part's mesh: near-instant, but round edges come out as short straight pieces
    (used for a first look while the exact view is worked out)."""
    from OCP.HLRAlgo import HLRAlgo_Projector
    right, upv, dv = view_axes(d, up)
    key = _hlr_key(shape, d, up, fast)
    hit = _HLR_CACHE.get(key)
    if hit is not None and hit[0] is shape:
        return hit[1]
    if fast:
        ex = hlr_cached(shape, d, up)
        if ex is not None:
            return ex
    lo, hi = bbox(shape)
    size = float(np.linalg.norm(hi - lo)) or 1.0
    defl = defl or max(size * 2e-4, 1e-3)
    ax = gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(*dv), gp_Dir(*right))
    if fast:
        from OCP.HLRBRep import HLRBRep_PolyAlgo, HLRBRep_PolyHLRToShape
        from OCP.BRepMesh import BRepMesh_IncrementalMesh
        BRepMesh_IncrementalMesh(shape, size * 1e-3, False, 0.15, True)
        algo = HLRBRep_PolyAlgo()
        algo.Load(shape)
        algo.Projector(HLRAlgo_Projector(ax))
        algo.Update()
        h = HLRBRep_PolyHLRToShape()
        h.Update(algo)
    else:
        from OCP.HLRBRep import HLRBRep_Algo, HLRBRep_HLRToShape
        algo = HLRBRep_Algo()
        algo.Add(shape)
        algo.Projector(HLRAlgo_Projector(ax))
        algo.Update()
        algo.Hide()
        h = HLRBRep_HLRToShape(algo)
    vis = _hlr_curves(h.VCompound(), defl) + _hlr_curves(h.OutLineVCompound(), defl)
    hid = _hlr_curves(h.HCompound(), defl) + _hlr_curves(h.OutLineHCompound(), defl)
    tan = _hlr_curves(h.Rg1LineVCompound(), defl)
    res = {"visible": vis, "hidden": _drop_covered(hid, vis, size * 1e-6 + 1e-6), "tangent": tan}
    hlr_store(shape, d, up, res, fast)
    return res


def hlr_is_quick(shape):
    """Simple parts are projected exactly straight away; anything bigger gets a quick first look."""
    return len(edges(shape)) <= 60


def snap_features(shape):
    """3D points a drawing dimension can attach to: (vertices Nx3, [(centre, axis, radius)]).
    The seam point on a full circle (where a hole's edge starts and ends) isn't a real corner, so it's left out.
    Both lists come in the shape's own order, so the same feature keeps its index while the model's topology
    stays the same (e.g. when only a dimension changes)."""
    vm = TopTools_IndexedMapOfShape()
    TopExp.MapShapes_s(shape, TopAbs_VERTEX, vm)
    real = set()                         # vertices on at least one edge that isn't a full circle or a seam
    seams = seam_edge_indices(shape)
    for ei, e in enumerate(edges(shape)):
        if ei in seams:
            continue
        try:
            ad = BRepAdaptor_Curve(e)
            closed = ad.GetType() == GeomAbs_Circle and abs((ad.LastParameter() - ad.FirstParameter())
                                                             - 2 * math.pi) < 1e-7
        except Exception:
            closed = False
        fv, lv = TopExp.FirstVertex_s(e), TopExp.LastVertex_s(e)
        if not fv.IsNull() and fv.IsSame(lv):
            closed = True                    # any loop (e.g. a cross hole's rim on a round hub) has no real corner
        if closed or BRep_Tool.Degenerated_s(e):
            continue
        for v in (fv, lv):
            if not v.IsNull():
                real.add(vm.FindIndex(v))
    verts = []
    for i in range(1, vm.Size() + 1):
        verts.append(_np(BRep_Tool.Pnt_s(_as_vertex(vm.FindKey(i)))) if i in real else None)
    circles = []
    seen = {}
    for e in edges(shape):
        try:
            ad = BRepAdaptor_Curve(e)
            if ad.GetType() != GeomAbs_Circle:
                continue
            ci = ad.Circle()
            c = _np(ci.Location())
            ax = _np(ci.Axis().Direction())
            r = ci.Radius()
            full = abs((ad.LastParameter() - ad.FirstParameter()) - 2 * math.pi) < 1e-7
            k = (tuple(np.round(c, 6)), round(r, 6))
            if k in seen:
                if full:
                    j = seen[k]
                    circles[j] = (circles[j][0], circles[j][1], circles[j][2], True, False)
                continue
            seen[k] = len(circles)
            circles.append((c, ax, r, full, False))
        except Exception:
            continue
    # holes and shafts by their round faces too: a hole drilled across a round hub has no flat circular edge,
    # but its cylinder still looks like a circle when seen along its axis
    for f in faces(shape):
        try:
            ad = BRepAdaptor_Surface(f)
            if ad.GetType() != GeomAbs_Cylinder:
                continue
            cy = ad.Cylinder()
            ax = _np(cy.Axis().Direction())
            p0 = _np(cy.Axis().Location())
            c = p0 - ax * float(p0 @ ax)
            r = cy.Radius()
            full = abs((ad.LastUParameter() - ad.FirstUParameter()) - 2 * math.pi) < 1e-7
            k = ("cyl", tuple(np.round(c, 6)), tuple(np.round(np.abs(ax), 6)), round(r, 6))
            if k in seen:
                continue
            seen[k] = len(circles)
            circles.append((c, ax, r, full, True))
        except Exception:
            continue
    nan = np.full(3, np.nan)
    arr = np.array([nan if q is None else q for q in verts]) if verts else np.zeros((0, 3))
    return arr, circles
