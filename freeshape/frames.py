"""Frames: structural members (tubes, angles, channels, beams) along sketch curves and edges, and the tools that
work on them — Frame trim, Gusset, End cap, Tag profile and Cut list (as Onshape's frame tools)."""
# Sözlük (kod boyunca kullanılan terimler):
#   kenar    seçilen yolun bir eğrisi (çizim eğrisi ya da parça kenarı)
#   düğüm    kenar uçlarının buluştuğu nokta
#   segment  tek gövde olacak kenar zinciri ("Merge tangent segments" açıksa teğet kenarlar birleşir)
#   uç       bir segmentin bir düğümdeki sonu; `which` 0 = baş, 1 = son
#   içe yön  düğümden segmentin içine doğru birim vektör; "öte yön" bunun tersidir (uzatma yönü)
#   kayıt    bir çerçeve parçasının bilgisi (profil, boy, uç açıları, eksen …): state.frames[parça no]
from __future__ import annotations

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
from OCP.BRepTools import BRepTools
from OCP.Bnd import Bnd_Box
from OCP.GC import GC_MakeArcOfCircle
from OCP.GCPnts import GCPnts_AbscissaPoint
from OCP.GProp import GProp_GProps
from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
from OCP.GeomAbs import GeomAbs_Arc, GeomAbs_Line, GeomAbs_Plane
from OCP.ShapeUpgrade import ShapeUpgrade_UnifySameDomain
from OCP.TopAbs import TopAbs_EDGE, TopAbs_FACE, TopAbs_IN, TopAbs_ON, TopAbs_REVERSED, TopAbs_SOLID, TopAbs_WIRE
from OCP.TopExp import TopExp_Explorer
from OCP.TopoDS import TopoDS, TopoDS_Compound
from OCP.gp import gp_Ax1, gp_Ax2, gp_Ax3, gp_Circ, gp_Dir, gp_Lin, gp_Pln, gp_Pnt, gp_Trsf, gp_Vec

from . import api as fs

NODE_TOL = 1e-3                                   # mm: bu kadar yakın iki uç aynı düğümdür
COS_TANGENT = math.cos(math.radians(0.5))         # yönleri bu kadar yakın iki uç teğet sayılır
MIN_CORNER = math.radians(2.0)                    # bundan dar (üst üste katlanan) köşeler işlenmez

WORLD_Z = np.array([0.0, 0.0, 1.0])
WORLD_Y = np.array([0.0, 1.0, 0.0])
WORLD_X = np.array([1.0, 0.0, 0.0])


def _fail(message):
    raise fs.KernelError(str(message))


# ---------------------------------------------------------------------------------------------------------
# Küçük OCP yardımcıları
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
    """Birim vektör; sıfıra yakınsa None."""
    v = np.asarray(v, float)
    n = float(np.linalg.norm(v))
    return v / n if n > 1e-12 else None


def _cast(kind, shape):
    """TopoDS.Wire / Face / Edge dönüşümü (OCP sürümleri arasında adı değişir)."""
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
    """Kenar üzerinde noktalar: doğru için iki uç, eğri için n + 1 nokta."""
    ad = BRepAdaptor_Curve(edge)
    a, b = ad.FirstParameter(), ad.LastParameter()
    if ad.GetType() == GeomAbs_Line:
        n = 1
    return np.array([_xyz(ad.Value(a + (b - a) * i / n)) for i in range(n + 1)])


def _sample_wire(wire, n=16) -> np.ndarray:
    return np.vstack([_sample_edge(e, n) for e in _edges(wire)])


def _unify(shape):
    """Birleştirmeden kalan dikişleri (aynı düzlemdeki yüzler, aynı doğrudaki kenarlar) temizler."""
    try:
        up = ShapeUpgrade_UnifySameDomain(shape, True, True, True)
        up.Build()
        out = up.Shape()
        return out if _solids(out) else shape
    except Exception:
        return shape


def _main_solid(shape):
    """Kesimden sonra kalan en büyük gövde (kesim artıkları atılır)."""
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
    """Şeklin bir yön boyunca kapladığı uzunluk (kesim boyu için)."""
    d = _unit(direction)
    trsf = gp_Trsf()
    trsf.SetTransformation(gp_Ax3(gp_Pnt(0, 0, 0), _dir(d)))      # yön → yerel Z
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(_transformed(shape, trsf), box, False, False)
    lo, hi = box.CornerMin(), box.CornerMax()
    return float(hi.Z() - lo.Z())


def _canonical(n):
    """Bir düzlem normalinin iki yönünden hep aynısını seçer: önce +Z, sonra +Y, sonra +X tarafı."""
    for axis in (WORLD_Z, WORLD_Y, WORLD_X):
        d = float(n @ axis)
        if abs(d) > 1e-9:
            return n if d > 0 else -n
    return n


def _fit_plane(points):
    """Noktalar tek bir düzlemdeyse o düzlemin (kanonik) normali; aynı doğrudaysa ya da düzlemsel değilse None."""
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
# Profiller (kesitler): XY düzleminde, X = genişlik, Y = yükseklik
# ---------------------------------------------------------------------------------------------------------
def _outline_wire(points, radii=None):
    """Köşeleri isteğe göre yuvarlatılmış kapalı çokgen teli. radii[i], points[i] köşesinin yarıçapıdır."""
    pts = [np.asarray(p, float) for p in points]
    n = len(pts)
    radii = list(radii) if radii is not None else [0.0] * n
    corners = []                                   # her köşe için (giriş noktası, yay ortası ya da None, çıkış)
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
    face = BRepBuilderAPI_MakeFace(outer, True).Face()
    if hole is None:
        return face
    cut = BRepAlgoAPI_Cut(face, BRepBuilderAPI_MakeFace(hole, True).Face())
    cut.Build()
    got = _faces(cut.Shape())
    if len(got) != 1:
        _fail("The wall is too thick for this profile")
    return got[0]


def _rect(w, h):
    return [(-w / 2, -h / 2), (w / 2, -h / 2), (w / 2, h / 2), (-w / 2, h / 2)]


def _tube_radius(t):
    """EN 10219 soğuk şekillendirilmiş kutu profillerin dış köşe yarıçapı (anma değeri)."""
    return 2.0 * t if t <= 6 else (2.5 * t if t <= 10 else 3.0 * t)


def rect_tube(w, h, t, ro=None):
    if min(w, h) <= 2 * t or t <= 0:
        _fail("The wall thickness must be less than half the tube's size")
    ro = _tube_radius(t) if ro is None else max(0.0, ro)
    ro = min(ro, 0.499 * min(w, h))
    ri = max(0.0, ro - t)
    return [_face(_outline_wire(_rect(w, h), [ro] * 4), _outline_wire(_rect(w - 2 * t, h - 2 * t), [ri] * 4))]


def round_tube(d, t):
    if d <= 2 * t or t <= 0:
        _fail("The wall thickness must be less than half the diameter")
    return [_face(_circle_wire(d / 2), _circle_wire(d / 2 - t))]


def angle(a, b, t, r1=0.0, r2=None):
    """L profil: kollar +X (a) ve +Y (b) yönünde, kök yarıçapı r1, uç yarıçapı r2."""
    if t <= 0 or t >= min(a, b):
        _fail("The angle's thickness must be less than its legs")
    r2 = r1 / 2 if r2 is None else r2
    pts = [(0, 0), (a, 0), (a, t), (t, t), (t, b), (0, b)]
    pts = [(x - a / 2, y - b / 2) for x, y in pts]
    return [_face(_outline_wire(pts, [0, 0, r2, r1, r2, 0]))]


def channel(h, b, tw, tf, r1=0.0, r2=0.0, slope=0.0):
    """U profil, ağzı +X'e bakar. slope > 0 ise başlıkların iç yüzü eğimlidir (UPN: %8) ve tf, b / 2'deki
    kalınlıktır."""
    toe, root = tf - slope * b / 2, tf + slope * (b / 2 - tw)
    if min(tw, toe) <= 0 or tw >= b or 2 * root >= h:
        _fail("The channel's thicknesses don't fit its size")
    pts = [(0, 0), (b, 0), (b, toe), (tw, root), (tw, h - root), (b, h - toe), (b, h), (0, h)]
    pts = [(x - b / 2, y - h / 2) for x, y in pts]
    return [_face(_outline_wire(pts, [0, 0, r2, r1, r1, r2, 0, 0]))]


def i_beam(h, b, tw, tf, r=0.0):
    if min(tw, tf) <= 0 or tw >= b or 2 * tf >= h:
        _fail("The beam's thicknesses don't fit its size")
    x, y, w = b / 2, h / 2, tw / 2
    pts = [(-x, -y), (x, -y), (x, -y + tf), (w, -y + tf), (w, y - tf), (x, y - tf), (x, y), (-x, y),
           (-x, y - tf), (-w, y - tf), (-w, -y + tf), (-x, -y + tf)]
    return [_face(_outline_wire(pts, [0, 0, 0, r, r, 0, 0, 0, 0, r, r, 0]))]


def flat_bar(w, h):
    if min(w, h) <= 0:
        _fail("The bar's sizes must be more than 0")
    return [_face(_outline_wire(_rect(w, h)))]


def round_bar(d):
    if d <= 0:
        _fail("The diameter must be more than 0")
    return [_face(_circle_wire(d / 2))]


def _g(x):
    return ("%g" % x)


def _sizes(rows, fmt):
    return [(fmt(*r), r) for r in rows]


# Kütüphane: aile → (etiket, kısa ad, [(boyut etiketi, ölçüler)], üretici, özel ölçü alanları).
# Ölçüler mm; I ve U profiller (h, b, tw, tf, r), köşebent (a, t, r1), kutu (.., t), boru (d, t).
_IPE = [(80, 46, 3.8, 5.2, 5), (100, 55, 4.1, 5.7, 7), (120, 64, 4.4, 6.3, 7), (140, 73, 4.7, 6.9, 7),
        (160, 82, 5.0, 7.4, 9), (180, 91, 5.3, 8.0, 9), (200, 100, 5.6, 8.5, 12), (220, 110, 5.9, 9.2, 12),
        (240, 120, 6.2, 9.8, 15), (270, 135, 6.6, 10.2, 15), (300, 150, 7.1, 10.7, 15)]
_HEA = [(96, 100, 5, 8, 12), (114, 120, 5, 8, 12), (133, 140, 5.5, 8.5, 12), (152, 160, 6, 9, 15),
        (171, 180, 6, 9.5, 15), (190, 200, 6.5, 10, 18), (230, 240, 7.5, 12, 21), (290, 300, 8.5, 14, 27)]
_HEB = [(100, 100, 6, 10, 12), (120, 120, 6.5, 11, 12), (140, 140, 7, 12, 12), (160, 160, 8, 13, 15),
        (180, 180, 8.5, 14, 15), (200, 200, 9, 15, 18), (240, 240, 10, 17, 21), (300, 300, 11, 19, 27)]
_UPN = [(80, 45, 6, 8, 8), (100, 50, 6, 8.5, 8.5), (120, 55, 7, 9, 9), (140, 60, 7, 10, 10),
        (160, 65, 7.5, 10.5, 10.5), (180, 70, 8, 11, 11), (200, 75, 8.5, 11.5, 11.5)]
_HE_NAMES = (100, 120, 140, 160, 180, 200, 240, 300)

FAMILIES = {
    "shs": dict(
        label="Square tube (SHS)", short="SHS",
        sizes=_sizes([(20, 2), (25, 2), (30, 2), (30, 3), (40, 2), (40, 3), (40, 4), (50, 3), (50, 4), (50, 5),
                      (60, 3), (60, 4), (60, 5), (70, 4), (80, 4), (80, 5), (80, 6), (100, 4), (100, 5), (100, 6),
                      (100, 8), (120, 5), (120, 6), (150, 6), (150, 8)], lambda a, t: f"{_g(a)}x{_g(a)}x{_g(t)}"),
        default="40x40x3", make=lambda a, t: rect_tube(a, a, t), uses=("c_w", "c_t", "c_r"),
        custom=lambda c: (rect_tube(c["c_w"], c["c_w"], c["c_t"], c["c_r"]),
                          f"{_g(c['c_w'])}x{_g(c['c_w'])}x{_g(c['c_t'])}")),
    "rhs": dict(
        label="Rectangular tube (RHS)", short="RHS",
        sizes=_sizes([(30, 20, 2), (40, 20, 2), (40, 30, 3), (50, 30, 3), (60, 40, 3), (60, 40, 4), (80, 40, 3),
                      (80, 40, 4), (80, 60, 4), (100, 50, 4), (100, 50, 5), (100, 60, 4), (120, 60, 5),
                      (120, 80, 5), (150, 100, 6), (200, 100, 6)],
                     lambda w, h, t: f"{_g(w)}x{_g(h)}x{_g(t)}"),
        default="60x40x3", make=lambda w, h, t: rect_tube(w, h, t), uses=("c_w", "c_h", "c_t", "c_r"),
        custom=lambda c: (rect_tube(c["c_w"], c["c_h"], c["c_t"], c["c_r"]),
                          f"{_g(c['c_w'])}x{_g(c['c_h'])}x{_g(c['c_t'])}")),
    "chs": dict(
        label="Round tube (CHS)", short="CHS",
        sizes=_sizes([(21.3, 2.6), (26.9, 2.6), (33.7, 3.2), (42.4, 3.2), (48.3, 3.2), (60.3, 3.6), (76.1, 3.6),
                      (88.9, 4), (114.3, 4.5), (139.7, 5), (168.3, 6)], lambda d, t: f"{_g(d)}x{_g(t)}"),
        default="48.3x3.2", make=lambda d, t: round_tube(d, t), uses=("c_w", "c_t"),
        custom=lambda c: (round_tube(c["c_w"], c["c_t"]), f"{_g(c['c_w'])}x{_g(c['c_t'])}")),
    "angle": dict(
        label="Equal angle (L)", short="L",
        sizes=_sizes([(20, 3, 3.5), (25, 3, 3.5), (30, 3, 5), (40, 4, 6), (50, 5, 7), (60, 6, 8), (70, 7, 9),
                      (80, 8, 10), (100, 10, 12)], lambda a, t, r: f"{_g(a)}x{_g(a)}x{_g(t)}"),
        default="40x40x4", make=lambda a, t, r: angle(a, a, t, r), uses=("c_w", "c_h", "c_t", "c_r"),
        custom=lambda c: (angle(c["c_w"], c["c_h"], c["c_t"], c["c_r"]),
                          f"{_g(c['c_w'])}x{_g(c['c_h'])}x{_g(c['c_t'])}")),
    "upn": dict(
        label="Channel (UPN)", short="UPN",
        sizes=_sizes(_UPN, lambda h, b, tw, tf, r: _g(h)),
        default="100", make=lambda h, b, tw, tf, r: channel(h, b, tw, tf, r, r / 2, 0.08),
        uses=("c_w", "c_h", "c_t", "c_tf", "c_r"),
        custom=lambda c: (channel(c["c_h"], c["c_w"], c["c_t"], c["c_tf"], c["c_r"]),
                          f"{_g(c['c_h'])}x{_g(c['c_w'])}x{_g(c['c_t'])}x{_g(c['c_tf'])}")),
    "ipe": dict(
        label="I-beam (IPE)", short="IPE", sizes=_sizes(_IPE, lambda h, b, tw, tf, r: _g(h)), default="100",
        make=i_beam, uses=("c_w", "c_h", "c_t", "c_tf", "c_r"),
        custom=lambda c: (i_beam(c["c_h"], c["c_w"], c["c_t"], c["c_tf"], c["c_r"]),
                          f"{_g(c['c_h'])}x{_g(c['c_w'])}x{_g(c['c_t'])}x{_g(c['c_tf'])}")),
    "hea": dict(
        label="Wide-flange beam (HEA)", short="HEA", sizes=[(str(n), r) for n, r in zip(_HE_NAMES, _HEA)],
        default="100", make=i_beam, uses=("c_w", "c_h", "c_t", "c_tf", "c_r"),
        custom=lambda c: (i_beam(c["c_h"], c["c_w"], c["c_t"], c["c_tf"], c["c_r"]),
                          f"{_g(c['c_h'])}x{_g(c['c_w'])}x{_g(c['c_t'])}x{_g(c['c_tf'])}")),
    "heb": dict(
        label="Wide-flange beam (HEB)", short="HEB", sizes=[(str(n), r) for n, r in zip(_HE_NAMES, _HEB)],
        default="100", make=i_beam, uses=("c_w", "c_h", "c_t", "c_tf", "c_r"),
        custom=lambda c: (i_beam(c["c_h"], c["c_w"], c["c_t"], c["c_tf"], c["c_r"]),
                          f"{_g(c['c_h'])}x{_g(c['c_w'])}x{_g(c['c_t'])}x{_g(c['c_tf'])}")),
    "flat": dict(
        label="Flat bar", short="Flat",
        sizes=_sizes([(20, 3), (25, 5), (30, 5), (40, 5), (50, 5), (50, 8), (60, 8), (80, 10), (100, 10)],
                     lambda w, h: f"{_g(w)}x{_g(h)}"),
        default="40x5", make=flat_bar, uses=("c_w", "c_h"),
        custom=lambda c: (flat_bar(c["c_w"], c["c_h"]), f"{_g(c['c_w'])}x{_g(c['c_h'])}")),
    "square": dict(
        label="Square bar", short="Square", sizes=_sizes([(10,), (12,), (16,), (20,), (25,), (30,), (40,)], _g),
        default="20", make=lambda a: flat_bar(a, a), uses=("c_w",),
        custom=lambda c: (flat_bar(c["c_w"], c["c_w"]), _g(c["c_w"]))),
    "round": dict(
        label="Round bar", short="Round",
        sizes=_sizes([(8,), (10,), (12,), (16,), (20,), (25,), (30,), (40,), (50,)], _g),
        default="20", make=round_bar, uses=("c_w",),
        custom=lambda c: (round_bar(c["c_w"]), _g(c["c_w"]))),
}

ALIGNMENTS = [("origin", "Profile origin"), ("centroid", "Centroid"),
              ("tl", "Top left"), ("tc", "Top centre"), ("tr", "Top right"),
              ("ml", "Middle left"), ("mc", "Middle (bounding box)"), ("mr", "Middle right"),
              ("bl", "Bottom left"), ("bc", "Bottom centre"), ("br", "Bottom right")]

CORNERS = [("miter", "Miter"), ("butt", "Butt"), ("coped", "Coped butt"), ("none", "None")]


# Kütüphane ailelerinin ölçü standartları (kesim listesinin "Standard" sütunu; özel ölçülerde boş kalır)
STANDARDS = {"shs": "EN 10219", "rhs": "EN 10219", "chs": "EN 10219", "angle": "EN 10056", "upn": "EN 10365",
             "ipe": "EN 10365", "hea": "EN 10365", "heb": "EN 10365", "flat": "EN 10058", "square": "EN 10059",
             "round": "EN 10060"}


class Profile:
    """Yerleştirilmeye hazır kesit: hizalama noktası orijinde, XY düzleminde."""

    def __init__(self, faces, label, standard="", description="", columns=None):
        self.faces = faces                                             # delikleriyle birlikte
        self.outer = [BRepBuilderAPI_MakeFace(BRepTools.OuterWire_s(f), True).Face() for f in faces]   # dolu
        self.label = label
        self.standard, self.description = standard, description or label
        self.columns = dict(columns or {})                             # Tag profile'ın ek sütunları
        pts = np.vstack([_sample_wire(BRepTools.OuterWire_s(f)) for f in faces])
        self.points = pts[:, :2]                                       # dış hat üzerinde 2B noktalar
        self.radius = float(np.linalg.norm(self.points, axis=1).max())  # yoldan en uzak nokta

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


def _library_profile(ctx):
    family = ctx.get("family", "shs")
    spec = FAMILIES.get(family)
    if spec is None:
        _fail(f"Unknown profile type: {family}")
    size = ctx.get("size_" + family, spec["default"])
    if size == "custom":
        values = {k: float(ctx.get(k, 0.0)) for k in ("c_w", "c_h", "c_t", "c_tf", "c_r")}
        if any(values[k] <= 0 for k in spec["uses"] if k != "c_r") or values["c_r"] < 0:
            _fail("The profile's sizes must be more than 0")
        faces, text = spec["custom"](values)
        return Profile(faces, f"{spec['short']} {text}")
    dims = dict(spec["sizes"]).get(size)
    if dims is None:
        _fail(f"Unknown {spec['short']} size: {size}")
    return Profile(spec["make"](*dims), f"{spec['short']} {size}", STANDARDS.get(family, ""))


def profile_sketch(params):
    """Seçilen profil bölgesinin çizimi (özellik no) ya da None."""
    return next((ref.get("sketch") for kind, ref in (tuple(it) for it in params.get("profile") or [])
                 if kind == "region" and isinstance(ref, dict)), None)


def _sketch_profile(ctx):
    """Seçilen çizim bölgeleri, çizimin kendi eksenleriyle (orijin → profil orijini, X → X, Y → Y). Çizim
    "Tag profile" ile etiketlendiyse adı, standardı ve ek sütunları etiketten gelir."""
    faces = ctx.regions("profile")
    if not faces:
        _fail("Select the closed sketch region to use as the profile")
    sketch_id = profile_sketch(ctx.params)
    sketches = getattr(ctx.state, "sketches", {})
    if sketch_id in sketches:                                    # çizim düzlemi: orijini ve eksenleriyle
        pl = sketches[sketch_id].plane
        frame = gp_Ax3(_pnt(pl.origin), _dir(pl.normal), _dir(pl.xdir))
    else:                                                        # bulunamazsa yüzün kendi düzlemi
        ad = BRepAdaptor_Surface(faces[0])
        if ad.GetType() != GeomAbs_Plane:
            _fail("The profile must be a flat sketch region")
        frame = ad.Plane().Position()
    trsf = gp_Trsf()
    trsf.SetDisplacement(frame, gp_Ax3())
    faces = [_cast("Face", f) for f in _faces(_transformed(_compound(faces), trsf))]
    tag = getattr(ctx.state, "profile_tags", {}).get(sketch_id) or {}
    label = tag.get("description") or tag.get("standard") or "Custom profile"
    return Profile(faces, label, tag.get("standard", ""), tag.get("description", ""), dict(tag.get("columns") or [])), tag


def _source_profile(ctx):
    """(kesit, etiket): seçilen kaynağın kesiti kendi eksenlerinde — aynalanmamış, hizalanmamış."""
    if ctx.get("source", "library") == "sketch":
        return _sketch_profile(ctx)
    return _library_profile(ctx), {}


def profile_corners(prof):
    """Kesitin dış hattındaki köşe noktaları [(x, y)], yukarıdan aşağı ve soldan sağa sıralı. Köşe: iki kenarın
    kırılarak buluştuğu nokta; teğet geçişler (yuvarlatılmış köşenin yay uçları) köşe değildir."""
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
    """"Align at" kutusunda seçilen çizim noktası, profil çiziminin eksenlerinde (x, y); seçilmediyse None."""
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
    """(kesit, kaynak kesit, etiket, aynalı mı): kaynağın kesiti; "Mirror" seçiliyse Y eksenine göre aynalanmış."""
    source, tag = _source_profile(ctx)
    mirrored = bool(ctx.get("mirror", False))
    prof = source
    if mirrored:
        mirror = gp_Trsf()
        mirror.SetMirror(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(1, 0, 0)))          # x → -x
        prof = source.transformed(mirror)
    return prof, source, tag, mirrored


def _alignment_xy(prof, source, tag, mirrored, how):
    """Bir "Alignment" seçeneğinin noktası, yerleştirilecek (aynalanmış) kesitin eksenlerinde. Etiketin noktaları ve
    köşeler kesitle birlikte aynalanır; dokuz kutu noktası yerleştirilen kesite göredir (sol: onun solu)."""
    if how.startswith("tag:"):                                   # etiketin ek hizalama noktalarından biri
        points = tag.get("points") or []
        k = int(how[4:]) if how[4:].isdigit() else -1
        if not 0 <= k < len(points):
            _fail("That alignment point isn't in the profile's tag any more — choose another alignment")
        x, y = points[k]
        return (-x if mirrored else x), y
    if tag and not tag.get("default_points", True) and how not in ("origin", "centroid"):
        _fail("This profile's tag hides the default alignment points — use the profile origin, the centroid "
              "or one of its own alignment points")
    if how.startswith("corner:"):                                # kesitin kendi köşelerinden biri
        corners = profile_corners(source)
        k = int(how[7:]) if how[7:].isdigit() else -1
        if not 0 <= k < len(corners):
            _fail("The profile has no such corner any more — choose another alignment")
        x, y = corners[k]
        return (-x if mirrored else x), y
    return _alignment_point(prof.faces, how)


def _alignment_offset(ctx):
    """"Offset from the alignment point": kesit, hizalama noktasından kendi X / Y'sinde bu kadar kayar."""
    if not ctx.get("align_offset", False):
        return 0.0, 0.0
    return float(ctx.get("align_dx", 0.0) or 0.0), float(ctx.get("align_dy", 0.0) or 0.0)


def profile_angle(ctx) -> float:
    """Kesitin yol çevresindeki dönüşü (derece). Açı "Angle reference" yönünden ölçülür: referans seçilmediyse
    etkisizdir."""
    return float(ctx.get("angle", 0.0) or 0.0) if ctx.get("ref") else 0.0


def make_profile(ctx) -> Profile:
    """Diyalogdaki seçimlere göre kesit: kaynak → aynalama → hizalama noktası (+ ofset) → açı."""
    prof, source, tag, mirrored = _mirrored_profile(ctx)
    picked = _picked_alignment(ctx)
    if picked is not None:                                       # çizimde seçilen nokta: listedekinin yerine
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
    """Telin noktaları sırayla (N x 2): kenarlar uç uca dizilir."""
    pieces = [_sample_edge(e, 24)[:, :2] for e in _edges(wire)]
    out = pieces.pop(0)
    while pieces:
        k, flip = min(((i, f) for i in range(len(pieces)) for f in (False, True)),
                      key=lambda c: float(np.linalg.norm(pieces[c[0]][-1 if c[1] else 0] - out[-1])))
        piece = pieces.pop(k)
        out = np.vstack([out, piece[::-1] if flip else piece])
    return out


def profile_picture(state, params):
    """Diyalogdaki kesit resmi için, yerleştirilecek (aynalanmış, döndürülmemiş) kesitin eksenlerinde:
    {"loops": dış ve iç hatlar [N x 2], "points": [(seçenek, adı, (x, y))] — "Alignment" listesindeki her nokta,
    "at": seçili hizalama noktası, "path": yolun kesitten geçtiği yer (ofset yoksa "at" ile aynı), "picked": nokta
    çizimde mi seçildi}. Kesit kurulamıyorsa (profil seçilmedi, ölçü eksik) None."""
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
    except (TypeError, ValueError):                     # kutuya ifade yazılırken
        dx = dy = 0.0
    loops = [_loop(w) * np.array([sx, 1.0]) for f in source.faces for w in _wires(f)]
    return {"loops": loops, "points": points, "at": at, "picked": picked is not None,
            "path": None if at is None else (at[0] - dx, at[1] - dy)}


# ---------------------------------------------------------------------------------------------------------
# Yol: kenarlar → düğümler → segmentler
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
        self.pm, self.tm = _xyz(p), _unit(_xyz(v))         # ortadaki nokta ve teğet
        self.length = float(GCPnts_AbscissaPoint.Length_s(ad))
        self.line = ad.GetType() == GeomAbs_Line
        self.closed = (not self.line) and float(np.linalg.norm(self.p1 - self.p0)) < NODE_TOL
        self.points = _sample_edge(shape, 24)
        self.nodes = [None, None]
        self.up = None                   # yol bir yüzden geldiyse o yüzün dış normali (bkz. path_ups)
        self.along = None                # yol bir yüzden / parçadan geldiyse kenarın ilerlemesi gereken yön
        self.firm = False                # bu yön kapalı halkada da geçerli mi (parça) — yoksa halka kuralı (yüz)

    def ok(self):
        return self.length > NODE_TOL and self.t0 is not None and self.t1 is not None

    def key(self):
        mid = self.points[len(self.points) // 2]
        ends = sorted([tuple(np.round(self.p0, 3)), tuple(np.round(self.p1, 3))])
        return (tuple(np.round(mid, 3)), round(self.length, 3), tuple(ends))


class Segment:
    """Tek gövde olacak kenar zinciri. items: [(Edge, ters mi)], baştan sona."""

    def __init__(self, idx, items, closed):
        self.idx, self.items, self.closed = idx, items, closed
        self.length = sum(e.length for e, _ in items)
        first, last = items[0], items[-1]
        self._p = [first[0].p1 if first[1] else first[0].p0, last[0].p0 if last[1] else last[0].p1]
        self._t = [self._travel(first, 0), self._travel(last, 1)]     # ilerleme yönünde teğetler
        self.nodes = [None, None] if closed else [first[0].nodes[1 if first[1] else 0],
                                                  last[0].nodes[0 if last[1] else 1]]
        directions = [self._travel(it, 0) for it in items]
        self.straight = all(e.line for e, _ in items) and all(d @ directions[0] > COS_TANGENT for d in directions)
        self.up = next((e.up for e, _ in items if e.up is not None), None)     # seçilen yüzün dış normali
        self.locked = False              # "Lock profile faces" bu segmente uygulanıyor mu
        self.x = self.y = None           # baştaki profil eksenleri
        self.plane_normal = None         # eğri segment tek düzlemdeyse normali
        self.ext = [0.0, 0.0]            # uçlardaki uzatmalar
        self.ops = [[], []]              # uçlardaki kesimler
        self.trim = [0.0, 0.0]           # "Limit frame ends" kısaltmaları (ad içindeki boy için)
        self.raw = self.raw_outer = None  # eğri segmentin uzatılmamış gövdesi (delikli / dolu)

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
        """Düz ve kilitsiz segment tek bir uzatma (extrude) ile yapılır; diğerleri süpürülür."""
        return self.straight and not self.locked

    def samples(self):
        return np.vstack([e.points for e, _ in self.items])


class Network:
    """Seçilen kenarların düğümleri, teğet eşleşmeleri ve segmentleri."""

    def __init__(self, shapes, merge, ups=()):
        """ups: [(kenar, yukarı, ilerleme yönü ya da None, kesin mi)] — yüz ya da parça olarak seçilen kenarlar için
        profilin "yukarı"sı ve kenarın ilerlemesi gereken yön (bkz. path_ups)."""
        seen, self.edges = set(), []
        for s in shapes:
            e = Edge(s)
            if e.ok() and e.key() not in seen:
                seen.add(e.key())
                self.edges.append(e)
        if not self.edges:
            _fail("Select the path: sketches or sketch lines, edges, faces, parts or vertices")
        up_of = {}
        for s, n, *more in ups:                        # (iki seçimin ortak kenarı: ilk seçilen geçerli)
            along, firm = (list(more) + [None, False])[:2]
            up_of.setdefault(Edge(s).key(), (np.asarray(n, float), along, bool(firm)))
        for e in self.edges:
            e.up, e.along, e.firm = up_of.get(e.key(), (None, None, False))
        self.pos = []                                  # düğüm konumları
        ends_at = {}                                   # düğüm → [(kenar, uç)]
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
        self.ends = {n: [] for n in range(len(self.pos))}        # düğüm → [(segment, which)]
        self.through = {n: [] for n in range(len(self.pos))}     # düğüm → [(segment, teğet)]: içinden geçenler
        self.pair = {}                                           # (segment no, which) → birleşmemiş teğet eşi
        owner = {}
        for seg in self.segments:
            for k, (e, rev) in enumerate(seg.items):
                owner[id(e)] = seg
                if k + 1 < len(seg.items):
                    self.through[e.nodes[0 if rev else 1]].append((seg, Segment._travel((e, rev), 1)))
            if seg.closed and len(seg.items) > 1:                # kapalı zincirin kapanış düğümü de içeridedir
                self.through[seg.items[0][0].nodes[1 if seg.items[0][1] else 0]].append((seg, seg.travel(0)))
            if not seg.closed:
                for which in (0, 1):
                    self.ends[seg.nodes[which]].append((seg, which))
        if not merge:
            def side(e, end):                          # kenarın ucu → (segmenti, segmentin o ucu)
                seg = owner[id(e)]
                return seg, (1 - end if seg.items[0][1] else end)
            for a, b in partner.items():
                (sa, wa), mate = side(*a), side(*b)
                self.pair[(sa.idx, wa)] = mate

    @staticmethod
    def _oriented(segments):
        """Segmentlerin ilerleme yönlerini düzenler. Profilin X'i = Y × ilerleme yönü olduğundan yön, kesitin yolun
        hangi yanına düştüğünü belirler; kenarların kendi (çizildikleri ya da gövdede durdukları) yönleri ise
        rastgeledir — bir yüzün dört kenarından ikisi bir yöne, ikisi öbür yöne bakabilir.

        - Köşede uç uca gelen iki segment aynı yöne akar (biri orada biter, öteki oradan başlar): yön, ilk seçilen
          segmentten zincir boyunca yayılır. Dallanan düğümlerden (üç ve daha çok uç) yön geçmez.
        - Kapalı bir halka "yukarı"sına göre saat yönünün tersine döner: profilin +X'i hep halkanın içine bakar.
          Yukarı: seçilen yüzün dış normali, yoksa halkanın düzleminin kanonik normali (set_frames'teki Y).
        - Parça (nesne) ya da yüz olarak seçilen kenarın yönü bellidir (Edge.along, bkz. path_ups): zinciri o
          yöne çevirir. Yüzden gelen yön kapalı halkada kullanılmaz (halka kuralı aynı sonucu verir)."""
        at = {}
        for seg in segments:
            if not seg.closed:
                for which in (0, 1):
                    at.setdefault(seg.nodes[which], []).append((seg, which))
        flip, groups = {}, []                          # segment no → ters mi; [(zincirin segmentleri, halka mı)]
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
                        continue                       # kendi üzerine kapanan tek segment
                    other = next(((s, w) for s, w in ends if s is not seg), None) if len(ends) == 2 else None
                    if other is None:
                        ring = False                   # serbest uç ya da dallanma
                    elif other[0].idx not in flip:     # öteki, bu ucun karşı ucuyla bağlanmalı
                        flip[other[0].idx] = (which != other[1]) == flip[seg.idx]
                        group.append(other[0])
                        queue.append(other[0])
            groups.append((group, ring))
        for group, ring in groups:
            lead = next(((s, e, rev) for s in group for e, rev in s.items
                         if e.along is not None and (e.firm or not ring)), None)
            if lead is not None:                       # parçanın / yüzün kenarı: yönü komşu yüzleri belirler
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
                continue                               # düzlemsel olmayan halka: ilk segmentin yönünde kalır
            centre, turn = np.vstack([s.samples() for s in group]).mean(axis=0), 0.0
            for s in group:
                pts = np.vstack([e.points[::-1] if rev else e.points for e, rev in s.items]) - centre
                swept = float(np.cross(pts[:-1], pts[1:]).sum(axis=0) @ up)
                turn += -swept if flip[s.idx] else swept
            if turn < -1e-9:                           # saat yönünde: hepsi ters çevrilir
                for s in group:
                    flip[s.idx] = not flip[s.idx]
        return [Segment(s.idx, [(e, not rev) for e, rev in reversed(s.items)], s.closed) if flip[s.idx] else s
                for s in segments]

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
        """Her düğümde birbirinin teğet devamı olan uç çifti: {(kenar, uç): (kenar, uç)}, iki yönlü.

        Bir düğümden yalnızca bir eleman kesintisiz geçebilir. Düğümde birden çok teğet çift varsa (iki elemanın
        çaprazlandığı X birleşimi) önce seçilen kenarın çifti geçer; ötekiler o düğümde biter ve geçene dayanır."""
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
            # zincirin başına kadar geri git (kapalı zincirde başladığımız kenara döneriz)
            e, rev, closed = start, False, False
            while True:
                prev = partner.get((e, 1 if rev else 0))
                if prev is None:
                    break
                e, rev = prev[0], prev[1] == 0          # önceki kenara sonundan (uç 1) bağlandıysak düzdür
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
                e, rev = nxt[0], nxt[1] == 1            # sonraki kenara başından (uç 0) girdiysek düzdür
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
    """Seçilen bir köşeye (çizim noktası ya da parça köşesi) değen kenarlar."""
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
    """Bir yüzün ya da gövdenin yol olabilecek kenarları: her yüzün sınır kenarları. Dikiş kenarları (silindirin
    kendi üzerine kapandığı çizgi) ve dejenere kenarlar (kürenin kutbu) kenar sayılmaz."""
    out = []
    for face in _faces(shape):
        for e in _edges(face):
            if BRep_Tool.Degenerated_s(e) or BRep_Tool.IsClosed_s(e, face):
                continue
            if not any(e.IsSame(o) for o in out):
                out.append(e)
    return out or [e for e in _edges(shape) if not BRep_Tool.Degenerated_s(e)]    # (tel gövde: yüzü yok)


def item_edges(state, kind, ref):
    """Yol kutusundaki bir seçimin kenarları: kenar kendisidir; yüzün ve parçanın (nesnenin) kenarları, bütün
    olarak seçilen çizimin (yardımcı olmayan) eğrileri kullanılır."""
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
    """Seçim kutusundaki her şeyden yol kenarları, seçim sırasıyla: çizim eğrileri, parça kenarları, seçilen
    yüzlerin, parçaların ve çizimlerin kenarları, seçilen köşelere değen kenarlar. (Aynı kenar iki kez gelirse —
    komşu iki yüz — Network bir kez kullanır.)"""
    state = getattr(ctx, "state", None)
    if state is None:                                  # (durumu olmayan bağlam: yalnızca hazır kenarlar)
        return list(ctx.edges("path"))
    shapes = []
    for kind, ref in (tuple(it) for it in ctx.get("path") or []):
        if kind == "vertex":
            shapes += _edges_at_vertex(ctx, ref)
        else:
            shapes += item_edges(state, kind, ref)
    return shapes


def path_parts(params) -> set:
    """Yolun üstünde durduğu parçaların kimlikleri: parça olarak seçilenler ile seçilen yüzlerin, kenarların ve
    köşelerin parçaları. (Frame açıkken bunlar saydam çizilir: içlerine oturan elemanlar görünsün.)"""
    out = set()
    for kind, ref in (tuple(it) for it in params.get("path") or []):
        if kind == "part":
            out.add(ref)
        else:
            out |= {r.get("part") for r in (ref if kind == "edges" else [ref]) if isinstance(r, dict)}
    return {pid for pid in out if isinstance(pid, str)}


def _into_face(face, point, tangent, normal):
    """Yüzün sınırındaki noktada, yüzün düzleminde kenara dik olup yüzün içine bakan birim yön (bulunamazsa
    None): iki yandaki yakın noktalardan hangisi yüzün üstündeyse o yan."""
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
    except TypeError:                                  # (eski OCP: __hash__ yok)
        return shape.HashCode(2147483647)


def _part_ups(shape, reference):
    """Parça (nesne) olarak seçilen yolun kenarları için [(kenar, yukarı, ilerleme yönü)]. Her kenarda iki yüz
    buluşur; kesitin eksenleri bu yüzlerin dış normallerine bakar (iç: parçanın ağırlık merkezinin olduğu yan):
    +Y düz olan birinin, +X ötekinin dışına. Böylece köşesi kenarda duran kesit iki yüze göre de aynı yanda kalır:
    sol alt köşe hepsini parçanın dışına, sağ üst köşe içine oturtur. Y'nin yüzü: açı referansı verildiyse
    normali ona en yakın olan; yoksa (ya da eşitlikte) en çok yukarı/aşağı (Z), sonra Y, sonra X yönüne bakan.
    İlerleme yönü, kesitin X'i (Y × yön) öteki yüzün dışına baksın diye seçilir — Y referanstan geldiğinde de.
    Gövde olmayan parçada (yüzey) yüzlerin yönü rastgeledir: normaller ağırlık merkezinden dışarı çevrilir."""
    centre = None
    if not _solids(shape):
        centre = np.vstack([_sample_edge(e, 8) for e in _edges(shape)]).mean(axis=0)
    owners = {}                                        # kenar → [(kenarın kendisi, yüz)]: kenarında buluşan yüzler
    for face in _faces(shape):
        for e in _edges(face):
            owners.setdefault(_shape_hash(e), []).append((e, face))
    out = []
    for e in _outline_edges(shape):
        edge = Edge(e)
        if edge.tm is None:
            continue
        faces = []                                     # [(yüz, kenarın ortasındaki dış normal, düz mü)]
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
        if reference is not None:                      # (set_frames: referans kenara paralel değilse Y odur)
            across = reference - (reference @ edge.tm) * edge.tm
            if np.linalg.norm(across) > 1e-6:
                y = across
        x = np.cross(y, edge.tm)                       # kenar kendi yönünde ilerlerse kesitin X'i
        outward = next((n for f, n, _f in faces if f is not face and abs(float(x @ n)) > 1e-6), None)
        if outward is None:                            # öteki yüz yok ya da teğet: Y'nin yüzünün içinden dışarı
            side = _into_face(face, edge.pm, edge.tm, normal)
            outward = -side if side is not None else None
        along = None if outward is None else (edge.tm if x @ outward > 0 else -edge.tm)
        out.append((e, normal, along, True))
    return out


def _face_ups(face):
    """Yüz olarak seçilen yolun kenarları için [(kenar, yukarı, ilerleme yönü)]: +Y yüzün dışına, +X yüzün içine.
    (Tek başına kapalı halkada yönü halka kuralı verir — bkz. Network._oriented; bu yön, komşu yüzler birlikte
    seçildiğinde, köşelerde üç kenar buluşup halka kalmadığında kullanılır.)"""
    normal = _face_point_normal(face)[1]
    out = []
    for e in _outline_edges(face):
        edge = Edge(e)
        side = _into_face(face, edge.pm, edge.tm, normal) if edge.tm is not None else None
        along = None if side is None else (edge.tm if np.cross(normal, edge.tm) @ side > 0 else -edge.tm)
        out.append((e, normal, along, False))
    return out


def path_ups(ctx, reference=None):
    """Yüz ya da parça olarak seçilen yol öğelerinin kenarları için profilin duruşu: [(kenar, yukarı, ilerleme
    yönü ya da None, kesin mi)]. Düz bir yüz seçildiğinde profilin Y'si o yüzün dışına bakar (karşılıklı iki yüzde
    çerçeveler birbirinin aynası olur); eğri yüzlerde yön verilmez ("Lock profile faces" bunun içindir). Parça
    seçildiğinde her kenar komşu iki yüzüne göre durur (bkz. _part_ups); reference: açı referansının yönü.
    "Kesin" yön (parça) kapalı halkada da geçerlidir; kesin olmayan (yüz) halka kuralına yol verir."""
    state = getattr(ctx, "state", None)
    if state is None:
        return []
    from . import features as F
    out = []
    for kind, ref in (tuple(it) for it in ctx.get("path") or []):
        if kind == "part":
            if ref in state.parts:                     # (eksik parçayı path_edges bildirir)
                out += _part_ups(state.parts[ref].shape, reference)
            continue
        if kind != "face":
            continue
        try:
            face = _cast("Face", F.resolve(state, ref, "face")[1])
        except Exception:                              # (eksik yüzü path_edges bildirir)
            continue
        if _is_flat(face):
            out += _face_ups(face)
    return out


# ---------------------------------------------------------------------------------------------------------
# Profilin yola oturtulması
# ---------------------------------------------------------------------------------------------------------
def _place(shape, origin, tangent, x):
    """XY düzlemindeki kesiti yola taşır: orijin → origin, Z → teğet, X → x."""
    trsf = gp_Trsf()
    trsf.SetDisplacement(gp_Ax3(), gp_Ax3(_pnt(origin), _dir(tangent), _dir(x)))
    return _transformed(shape, trsf)


def _surface_normal(faces, point):
    """Noktaya en yakın yüzün o noktadaki dış normali (yüz, mesafe)."""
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
    """Her segmentin baştaki profil eksenlerini (x, y) belirler. Profilin Y ekseni şuna bakar: kilitli segmentte
    yüzey normaline; açı referansı verildiyse ona; yol bir yüzün kenarlarıysa o yüzün dış normaline; yol tek
    düzlemdeyse o düzlemin normaline; değilse segmentin kendi düzlemine ya da komşusuyla yaptığı köşenin
    düzlemine; hiçbiri yoksa dünya Z'sine."""
    plane = None if reference is not None else _fit_plane(np.vstack([e.points for e in net.edges]))
    for seg in net.segments:
        t = seg.travel(0)
        seg.plane_normal = None if seg.straight else _fit_plane(seg.samples())
        seg.locked = bool(lock_faces) and _on_faces(seg, lock_faces)
        ups = []
        if seg.locked:
            ups.append(_surface_normal(lock_faces, seg.point(0))[0])
        ups += [up for up in (reference, seg.up, plane) if up is not None]
        if seg.plane_normal is not None:
            ups.append(seg.plane_normal)
        if seg.straight and not seg.closed:
            for which in (0, 1):                       # komşu segmentle yapılan köşenin düzlemi
                node = seg.nodes[which]
                others = [s.inward(w) for s, w in net.ends[node] if s is not seg]
                others += [d for s, d in net.through[node] if s is not seg]
                for d in others:
                    n = _unit(np.cross(t, d))
                    if n is not None:
                        ups.append(_canonical(n))
                        break
        ups += [WORLD_Z, WORLD_Y, WORLD_X]
        for up in ups:
            y = _unit(up - (up @ t) * t)
            if y is not None and np.linalg.norm(up - (up @ t) * t) > 1e-6:
                seg.y = y
                break
        seg.x = np.cross(seg.y, t)


# ---------------------------------------------------------------------------------------------------------
# Gövdeler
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
        mk.SetMode(_dir(seg.plane_normal))       # düzlemsel yol: profil düzleme göre hep aynı durur
    else:
        mk.SetMode(False)                        # düzeltilmiş Frenet: uzay eğrisinde profili dik tutar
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
    """Eğri (ya da kilitli) segmentin uzatılmamış gövdesi: seg.raw (delikli) ve seg.raw_outer (dolu)."""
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
    """Süpürülmüş gövdenin bir ucundaki düz kapak yüzleri."""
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
    """Segmentin bir ucundaki kesitin dış hattı, uç noktasına göre 3B noktalar olarak."""
    if seg.prism:
        return prof.points[:, :1] * seg.x + prof.points[:, 1:] * seg.y
    caps = _cap_faces(seg.raw_outer, seg.point(which), seg.travel(which))
    if not caps:
        return prof.points[:, :1] * seg.x + prof.points[:, 1:] * seg.y
    return np.vstack([_sample_wire(BRepTools.OuterWire_s(f)) for f in caps]) - seg.point(which)


def through_outline(seg, point, tangent, prof):
    """İçinden geçen segmentin bir düğümdeki kesitinin dış hattı (düğüme göre)."""
    if seg.prism:
        return prof.points[:, :1] * seg.x + prof.points[:, 1:] * seg.y
    sec = BRepAlgoAPI_Section(seg.raw_outer, gp_Pln(_pnt(point), _dir(tangent)), False)
    sec.Build()
    pts = [_sample_edge(e) for e in _edges(sec.Shape())] if sec.IsDone() else []
    if pts:
        pts = np.vstack(pts) - point
        pts = pts[np.linalg.norm(pts, axis=1) <= prof.radius * 1.01 + 1e-3]
    if len(pts) == 0:                                  # kesit alınamadıysa: yarıçapı tutan kaba bir çember
        a = _unit(np.cross(tangent, WORLD_Z)) if abs(tangent @ WORLD_Z) < 0.9 else _unit(np.cross(tangent, WORLD_X))
        b = np.cross(tangent, a)
        ang = np.linspace(0, 2 * math.pi, 24, endpoint=False)
        pts = prof.radius * (np.cos(ang)[:, None] * a + np.sin(ang)[:, None] * b)
    return pts


def extended_body(seg, prof, filled=False):
    """Segmentin, uçlarındaki uzatmalarla birlikte gövdesi (filled: içi dolu dış hat — oyma kalıbı)."""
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
    """Düzlemin `normal` tarafını (yalnızca düğümün yakınında) kaplayan kesme kutusu."""
    n = _unit(normal)
    x = _unit(np.cross(n, WORLD_Z)) if abs(n @ WORLD_Z) < 0.9 else _unit(np.cross(n, WORLD_X))
    y = np.cross(n, x)
    corner = np.asarray(point, float) - size * x - size * y
    return BRepPrimAPI_MakeBox(gp_Ax2(_pnt(corner), _dir(n), _dir(x)), 2 * size, 2 * size, size).Shape()


# ---------------------------------------------------------------------------------------------------------
# Köşeler
# ---------------------------------------------------------------------------------------------------------
def plane_cut(seg, which, outline, point, normal, reach=0.0):
    """Ucu bir düzlemle keser: `normal` tarafı atılır. Düzleme her yerde ulaşması için gereken uzatmayı da
    hesaplar. outline: uçtaki kesit noktaları (uç noktasına göre). Kesilemiyorsa False."""
    u, c = seg.inward(which), seg.point(which)
    slope = float(u @ normal)
    if slope > -1e-6:                                # düzlem segmente paralel ya da ters tarafta
        return False
    # kesitin q noktasından geçen lif c + q + s·u; düzlemi s = ((point - c - q)·n) / (u·n) değerinde keser
    need = -(((np.asarray(point, float) - c) - outline) @ normal) / slope
    seg.ext[which] = max(seg.ext[which], float(need.max()), 0.0)
    seg.trim[which] = min(seg.trim[which], float(need.max()))
    radius = float(np.linalg.norm(outline, axis=1).max())
    size = 2.0 * (float(np.abs(need).max()) + radius + reach) + 1.0
    seg.ops[which].append(("plane", np.asarray(point, float), np.asarray(normal, float), size))
    return True


def _butt(seg, which, outline, axis, other_outline, tools, coped):
    """Ucu, `axis` doğrultusundaki elemanın yüzüne dayar (coped: ortasına kadar sokup dış hattına göre oyar)."""
    u = seg.inward(which)
    m = _unit(u - (u @ axis) * axis)                 # elemana dik, bu segmente doğru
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
    """Bu uç köşeden geçer: kendisine dayanan elemanın izini örtecek kadar uzar."""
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
    """Her düğümde uçların uzatmalarını ve kesimlerini belirler."""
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
        # düğümden kesintisiz geçen doğrultular: birleşmiş bir segmentin içi ya da birleşmemiş teğet çift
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
            for axis, other_outline, tools in lines:           # geçen elemana her zaman dayanır
                _butt(seg, which, outline(seg, which), axis, other_outline, tools, ctype == "coped")
            for other, other_which in plain:
                if other is seg and other_which == which:
                    continue
                u, uo = seg.inward(which), other.inward(other_which)
                angle_between = math.acos(max(-1.0, min(1.0, float(u @ uo))))
                if angle_between < MIN_CORNER:
                    continue
                if ctype == "miter":
                    n = _unit(uo - u)                           # açıortay düzlemi; öbür eleman n tarafında
                    plane_cut(seg, which, outline(seg, which), seg.point(which), n)
                    continue
                first = (seg.idx, which) < (other.idx, other_which)
                if first != flip:                               # önce seçilen eleman geçer; "flip" tersine çevirir
                    _through(seg, which, outline(seg, which), other, other_which, outline(other, other_which),
                             ctype == "coped")
                else:
                    _butt(seg, which, outline(seg, which), uo, outline(other, other_which), [other],
                          ctype == "coped")


# ---------------------------------------------------------------------------------------------------------
# Uç sınırları ("Limit frame ends")
# ---------------------------------------------------------------------------------------------------------
def _free_ends(net):
    """Başka hiçbir elemana değmeyen uçlar, seçim sırasıyla."""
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
    """Sınır seçimi: ("plane", nokta, normal) ya da ("solid", şekil); seçim yoksa None."""
    pl = ctx.plane(key, None)
    if pl is not None:
        return "plane", np.asarray(pl.origin, float), np.asarray(pl.normal, float)
    for face in ctx.faces(key):
        ad = BRepAdaptor_Surface(face)
        if ad.GetType() == GeomAbs_Plane:
            pln = ad.Plane()
            return "plane", _xyz(pln.Location()), _xyz(pln.Axis().Direction())
        for part in ctx.parts():                     # eğri yüz: ait olduğu parçaya kadar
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
        n = normal if side > 0 else -normal          # atılacak taraf: ucun ötesi
        hit = c + e * (float((origin - c) @ n) / float(e @ n))
        if not plane_cut(seg, which, outline, hit, n):
            _fail(f"The {label} limit can't trim that segment")
        return
    shape = target[1]
    caster, far = BRepIntCurveSurface_Inter(), 0.0
    caster.Init(shape, gp_Lin(_pnt(c), _dir(e)), 1e-7)
    while caster.More():                              # eksenin hedefi deldiği en uzak nokta (ileri yönde)
        far = max(far, float(caster.W()))
        caster.Next()
    seg.ext[which] = max(seg.ext[which], float(far))
    seg.ops[which].append(("solid", shape))


# ---------------------------------------------------------------------------------------------------------
# Özellik
# ---------------------------------------------------------------------------------------------------------
def _reference_direction(ctx):
    """"Angle reference": profilin Y ekseninin bakacağı yön (bir kenar / eksen ya da bir düzlemin normali)."""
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
    """Uçtaki kesimin dik kesime göre açısı (derece): gönye 45, dik kesim 0."""
    u, best = seg.inward(which), 0.0
    for op in seg.ops[which]:
        if op[0] == "plane":
            c = min(1.0, abs(float(_unit(op[2]) @ u)))
            best = max(best, math.degrees(math.acos(c)))
    return best


def frame_bodies(ctx):
    """[{"solid": gövde, "record": kayıt}]: seçilen yol boyunca her segment için bir eleman."""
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

        def outer(seg=seg, tools=tools):                 # dolu dış gövde: Frame trim'in kesme kalıbı
            filled = extended_body(seg, prof, filled=True)
            return _main_solid(fs.subtract(filled, *tools) if tools else filled)

        out.append({"solid": solid, "record": {
            "kind": "segment", "profile": prof.label, "standard": prof.standard, "description": prof.description,
            "columns": dict(prof.columns), "length": float(length),
            "angles": [_cut_angle(seg, 0), _cut_angle(seg, 1)], "axis": axis, "outer": _Lazy(outer)}})
    return out


# ---------------------------------------------------------------------------------------------------------
# Kayıtlar: bir çerçeve parçasının profili, boyu, uç açıları ve ekseni (state.frames[parça no])
# ---------------------------------------------------------------------------------------------------------
class _Lazy:
    """Gerektiğinde bir kez hesaplanan şekil (dolu dış gövde gibi pahalı ara ürünler için)."""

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
    """Şeklin `origin`den geçen `d` doğrultusu boyunca kapladığı aralık (alt, üst)."""
    trsf = gp_Trsf()
    trsf.SetTransformation(gp_Ax3(_pnt(origin), _dir(d)))         # origin → 0, d → yerel Z
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(_transformed(shape, trsf), box, False, False)
    return float(box.CornerMin().Z()), float(box.CornerMax().Z())


def _bounds(shape):
    box = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, box, False, False)
    return _xyz(box.CornerMin()), _xyz(box.CornerMax())


def _apart(a, b, gap=1e-6):
    """İki şeklin sınır kutuları birbirine değmiyor mu?"""
    (alo, ahi), (blo, bhi) = _bounds(a), _bounds(b)
    return bool(np.any(alo > bhi + gap) or np.any(blo > ahi + gap))


def _distance(point, shape) -> float:
    d = BRepExtrema_DistShapeShape(BRepBuilderAPI_MakeVertex(_pnt(point)).Vertex(), shape)
    return float(d.Value()) if d.IsDone() else float("inf")


def axis_of(rec):
    """Kaydın ekseni: (baş noktası, yön, boy); eğri elemanlarda None."""
    edge = (rec or {}).get("axis")
    if edge is None:
        return None
    pts = _sample_edge(edge, 1)
    d = _unit(pts[-1] - pts[0])
    return None if d is None else (pts[0], d, float(np.linalg.norm(pts[-1] - pts[0])))


def part_name(rec) -> str:
    """Parçanın otomatik adı: profil ve kesim boyu (belgenin biriminde); guse ve kapakta tanımı."""
    if rec.get("kind") == "segment" and rec.get("length") is not None:
        from . import units as U
        return f"{rec['profile']} - {U.length(rec['length'], 1)}"
    return rec.get("description") or rec.get("profile") or "Frame"


def _add(state, fid, solid, rec, color=None):
    """Yeni bir çerçeve parçası (ve kaydı); parça numarasını döndürür."""
    from . import features as F
    part = state.new_part(solid, fid, tuple(color) if color else F.DEFAULT_COLOR)
    name = part_name(rec)
    state.parts[part.id] = F.Part(part.id, name, part.shape, part.color)
    state.frames[part.id] = dict(rec, feature=fid, name=name, shape=part.shape)
    return part.id


def _fresh(rec, shape) -> bool:
    """Kayıt hâlâ bu şekli mi anlatıyor (parça kayıttan sonra başka bir özellikle değişmemiş mi)?"""
    return rec is not None and rec.get("shape") is not None and rec["shape"].IsSame(shape)


def tool_of(state, pid):
    """Parçanın başka elemanları kesmekte kullanılacak gövdesi: çerçeve elemanında içi dolu dış gövde (boru
    içinde dil kalmasın diye), diğer parçalarda parçanın kendisi."""
    part, rec = state.parts[pid], state.frames.get(pid)
    if _fresh(rec, part.shape) and rec.get("outer") is not None:
        outer = rec["outer"]()
        if outer is not None:
            return outer
    return part.shape


def _update(state, pid, shape, rec, angle_at=None, outer=None):
    """Kaydı parçanın yeni (kısalmış) şekline uydurur: boy, eksen, kesilen uçların açısı. Parçanın adı otomatik
    addıysa onu da yeniler. angle_at(nokta, eksen yönü) → o uçtaki kesimin açısı."""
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
        if before > 1e-9:                                 # eğri eleman: boy, kalan hacimle orantılı
            new["length"] = float(rec["length"]) * min(1.0, abs(_volume(shape)) / before)
    new.update(shape=shape, outer=outer, name=part_name(new))
    part = state.parts[pid]
    if part.name == rec.get("name"):
        state.parts[pid] = F.Part(pid, new["name"], part.shape, part.color, part.face_colors)
    state.frames[pid] = new


def carry(state, source_id, source_shape, target_id, move):
    """Taşınan ya da kopyalanan parçanın kaydını yeni yerine götürür. move: şekil → taşınmış şekil."""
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
    """Çoğaltma ve aynalamadan sonra: copies = [(kaynak parça no, kopyanın şekli, move)]. Kopya ayrı bir parça
    olarak kaldıysa (başka parçayla birleşmediyse) kaynağının kaydını ve adını alır."""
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
    """Elemanın şimdiki kesim boyu. Kayıttan sonra başka bir özellik (kesme, bölme …) elemanı kısalttıysa boy
    yeniden ölçülür; eleman yerinden oynatıldıysa kayıttaki boy geçerlidir."""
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
# Seçimler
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
    """Yüzün ortasındaki nokta ve dış normal."""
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
    """Düzlemsel kapalı telin sınırladığı yüz (tel ters yönlü olsa da)."""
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
    """Diyalogdaki "Alignment" seçenekleri: çizim profili etiketliyse etiketin ek noktaları da listelenir,
    etiket varsayılan noktaları gizliyorsa dokuz noktalı ızgara çıkarılır. Sonda kesitin kendi köşeleri vardır."""
    from . import units as U
    options, tag_points = list(ALIGNMENTS), []
    if params.get("source", "library") == "sketch":
        tag = getattr(state, "profile_tags", {}).get(profile_sketch(params)) or {}
        tag_points = [(f"tag:{k}", f"Profile point {k + 1}") for k in range(len(tag.get("points") or []))]
        if tag and not tag.get("default_points", True):          # etiket yalnızca kendi noktalarını istiyor
            return [o for o in options if o[0] in ("origin", "centroid")] + tag_points
    corners = _corners_of(state, params) if corners is None else corners
    return options + tag_points + [(f"corner:{k}", f"Corner {k + 1} ({U.num(x, 2)}, {U.num(y, 2)})")
                                   for k, (x, y) in enumerate(corners)]


def _corners_of(state, params):
    """Diyalog için seçili kesitin köşeleri (eksik seçimde, ifade yazılırken: boş — köşe önerilmez)."""
    try:
        return profile_corners(_source_profile(_ctx(state, {"id": "", "params": params}))[0])
    except Exception:
        return []


# ---------------------------------------------------------------------------------------------------------
# Frame trim
# ---------------------------------------------------------------------------------------------------------
MAX_GROUPS = 8


def _nearest_solid(solids, like):
    """`like` parçasına karşılık gelen gövde: ağırlık merkezi ona en yakın olan."""
    def centre(shape):
        g = GProp_GProps()
        BRepGProp.VolumeProperties_s(shape, g)
        return _xyz(g.CentreOfMass())
    c = centre(like)
    return min(solids, key=lambda s: float(np.linalg.norm(centre(s) - c))) if solids else None


def _trim(state, fid, pid, tools, keep_all, angle_at):
    """Parçadan kesme kalıplarını çıkarır. Kalan en büyük parça aynı numarayla kalır; keep_all ise öteki parçalar
    yeni parça olur. Sonuçtaki parça numaralarını döndürür (parçaya hiçbir kalıp değmiyorsa None)."""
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
    """"Face to trim to": {"origin", "normal", "face" (düzlem seçildiyse None), "flat"}."""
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
    """Yüze / düzleme göre atılacak bölgeyi kaplayan gövde. Varsayılan: yüzün baktığı taraf kalır, arkası atılır."""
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
            tool = _face_tool(state.parts[pid].shape, target, bool(p.get("flip", False)), bool(p.get("bounded", True)))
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
    tools, changed = [], False                            # tools: [(parça no, kesme gövdesi)]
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
    """`at` noktasından geçen, `d` doğrultusunu içeren düz yüzler ve her birinde köşeden uzaklaşan yön:
    [(parça no, dış normal, yüz içi yön)]."""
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
    """Guse'nin iki kenarının yönleri: köşede birbirine bakan (içbükey) iki yüz boyunca."""
    cands = _corner_faces(state, at, d, min(max(0.05 * length, 0.01), 1.0))
    best = None
    for i, (pa, na, wa) in enumerate(cands):
        for pb, nb, wb in cands[i + 1:]:
            if float(wa @ nb) > 0.02 and float(wb @ na) > 0.02:          # her yüz ötekinin önünde: içbükey köşe
                score = (pa != pb, float(wa @ nb) + float(wb @ na))
                if best is None or score > best[0]:
                    best = (score, wa, wb)
    if best is None:
        _fail("Pick a straight edge in the inside corner between two frame segments with flat faces (gussets "
              "can't sit on round tubes or in a corner of type None)")
    return best[1], best[2]


def _closest_on_edge(state, edge, item):
    """Hizalama seçiminin (köşe, kenar ya da yüz) kenar üzerindeki en yakın noktası."""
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
    """Seçilen kenardaki guse gövdesi."""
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
            way = 1.0 if start <= run / 2 else -1.0             # kenarın ortasına doğru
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
    """Düzlemsel kapalı telin dist kadar büyütülmüşü (+) ya da küçültülmüşü (−)."""
    if abs(dist) < 1e-9:
        return wire
    face = _wire_face(wire)
    area = _area(face)
    for sign in (1.0, -1.0):                              # öteleme yönü telin yönüne bağlıdır: alanla denetlenir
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
    """Düz bir dış hattı en dar saran dikdörtgen: (merkez, x, y, genişlik, yükseklik)."""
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
    """Kapağın dış hattı (yüzün düzleminde) ve tanımındaki ölçüler."""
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
    jobs = []                                              # önce hepsi çözülür: kesimler yüz seçimlerini bozmasın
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
            if p.get("flip", False):                       # içe doğru: eleman kapak kalınlığı kadar kısalır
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
    """Bir çizim profilini etiketler: standardı, tanımı, ek sütunları ve hizalama noktaları. Etiket, o çizimi
    profil olarak kullanan Frame'lere (ve onların kesim listesine) geçer."""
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
FIXED = {ITEM, QTY, LENGTH, ANGLE1, ANGLE2}                # geçersiz kılınamayan sütunlar
RESERVED = {c.lower() for c in BASE_COLUMNS}
NOT_SET = "Not set"


def _overrides(state, p):
    """Sütun geçersiz kılmaları: [(sütun başlığı, değer, parça numaraları ya da None = hepsi)]."""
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
    """Kesim listesi tablosu: {"name", "columns" (görünenler, sırasıyla), "all_columns", "hidden", "rows"}.
    Bir satır: {"cells": {başlık: değer}, "parts": [parça no]}. Boy mm (float), açılar derece (float)."""
    if p.get("all", True):
        ids = [pid for pid in state.parts if pid in state.frames]
    else:
        ids = _part_ids(state, p, "frames")
    if not ids:
        _fail("There are no frames to list — make a Frame first" if p.get("all", True)
              else "Select the frames to list")
    overrides = _overrides(state, p)
    user = []                                              # ek sütunlar, ilk görüldükleri sırayla
    lines = []
    for pid in ids:
        rec = state.frames.get(pid)
        if rec is None:                                    # çerçeve olmayan parça: adıyla listelenir
            cells = {DESCRIPTION: state.parts[pid].name}
        else:
            length = current_length(state, pid)
            cells = {DESCRIPTION: rec.get("description") or rec.get("profile") or "", STANDARD: rec.get("standard") or ""}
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
    # değeri hiç girilmemiş metin sütunları gösterilmez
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
    """Bir hücrenin tabloda görünen metni (boy belgenin biriminde, açılar derece)."""
    if value is None:
        return ""
    if header == LENGTH:
        from . import units as U
        return U.num(float(value), 2, unit)
    if header in (ANGLE1, ANGLE2):
        return f"{_g(round(float(value), 1))}°"
    return str(value)


def table_text(table, sep="\t", unit=None) -> str:
    """Tablonun (görünen sütunlarıyla) düz metni: panoya kopyalamak ve CSV için."""
    from . import units as U
    heads = [f"{c} ({unit or U.unit()})" if c == LENGTH else c for c in table["columns"]]

    def quote(text):
        return '"%s"' % text.replace('"', '""') if sep == "," and ("," in text or '"' in text) else text

    out = [sep.join(quote(h) for h in heads)]
    for row in table["rows"]:
        out.append(sep.join(quote(cell_text(c, row["cells"].get(c), unit)) for c in table["columns"]))
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------------------------------------------------
# Özellik kayıtları (features.py bunları kendi tablolarına ekler)
# ---------------------------------------------------------------------------------------------------------
DEFAULTS = {
    "frame": {
        "source": "library", "family": "shs", **{"size_" + k: v["default"] for k, v in FAMILIES.items()},
        "c_w": 40.0, "c_h": 40.0, "c_t": 3.0, "c_tf": 5.0, "c_r": 0.0, "profile": [], "path": [],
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
# sayı kutuları (ifade ve #değişken alabilenler); ortak anahtarlar (thickness, offset, length, angle) zaten tanımlı
NUMERIC = {"frame": {"c_w", "c_h", "c_t", "c_tf", "c_r", "align_dx", "align_dy"}, "end_cap": {"corner_size", "inset"}}
