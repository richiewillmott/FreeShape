"""Names for faces and edges that survive edits (Onshape-style topological naming).

An Extrude or Revolve names the faces it makes: a side face after the sketch curve it was swept from
("<feature>|<sketch>.<curve>"), an Extrude's caps "<feature>|start" (on the sketch) and "<feature>|end". Curve ids
don't change when the sketch is edited, so the face made from a curve keeps its name however the sketch is
resized, turned or added to. An edge is named after the two faces it runs between.

After every feature the names are passed on to the faces of the parts it changed: a face that is still there keeps
its name; a face that was trimmed, split or merged (a fillet, a cut through it, a boss on it) takes the name of the
face it lies on the same surface as and overlaps; a moved part's faces keep theirs. Faces a feature makes that
aren't named (fillet rounds, say) have none, and references to them are found by position as before.

A reference to a face or edge stores its name (make_ref); resolving it looks for that name first and only falls
back to position and size when no face or edge has it any more.
"""
from __future__ import annotations

import math
import weakref

import numpy as np

from . import kernel as K


class Names:
    """The names of a shape's faces, in K.faces order (None: not named)."""
    __slots__ = ("shape", "faces", "names", "_index", "_surf", "_box", "_edges", "_by_edge_name", "__weakref__")

    def __init__(self, shape, faces, names):
        self.shape, self.faces, self.names = shape, faces, names
        self._index = None
        self._surf = {}
        self._box = {}
        self._edges = None             # hash -> [(edge, name or None)]
        self._by_edge_name = None      # edge name -> [edge]

    def _edge_names(self):
        """Every edge's name, worked out in one pass over the faces: "<face name>&<face name>" (sorted) for an edge
        between two named faces."""
        if self._edges is None:
            seen = {}                  # hash -> [(edge, [face index])]
            for i, f in enumerate(self.faces):
                for e in K.edges(f):
                    lst = seen.setdefault(hash(e), [])
                    for item in lst:
                        if item[0].IsSame(e):
                            if i not in item[1]:
                                item[1].append(i)
                            break
                    else:
                        lst.append((e, [i]))
            self._edges, self._by_edge_name = {}, {}
            for h, lst in seen.items():
                for e, idx in lst:
                    nm = None
                    if len(idx) == 2 and self.names[idx[0]] and self.names[idx[1]]:
                        nm = "&".join(sorted((self.names[idx[0]], self.names[idx[1]])))
                        self._by_edge_name.setdefault(nm, []).append(e)
                    self._edges.setdefault(h, []).append((e, nm))
        return self._edges, self._by_edge_name

    def edge_name_of(self, edge):
        edges, _ = self._edge_names()
        return next((nm for e, nm in edges.get(hash(edge), ()) if e.IsSame(edge)), None)

    def edges_named(self, name):
        return list(self._edge_names()[1].get(name, ()))

    def name_of(self, face):
        if self._index is None:
            self._index = {}
            for i, f in enumerate(self.faces):
                self._index.setdefault(hash(f), []).append(i)
        for i in self._index.get(hash(face), ()):
            if self.faces[i].IsSame(face):
                return self.names[i]
        return None

    def surface(self, i):
        if i not in self._surf:
            self._surf[i] = _surface_of(self.faces[i])
        return self._surf[i]

    def box(self, i):
        if i not in self._box:
            self._box[i] = K.bbox(self.faces[i])
        return self._box[i]


# every Names made, by its shape's hash: make_ref only has the part's shape to go on
_REG: "weakref.WeakValueDictionary[int, Names]" = weakref.WeakValueDictionary()


def _record(shape, faces, names) -> Names:
    rec = Names(shape, faces, names)
    _REG[hash(shape)] = rec
    return rec


def lookup(shape) -> Names | None:
    rec = _REG.get(hash(shape))
    return rec if rec is not None and rec.shape.IsSame(shape) else None


def face_name(shape, face):
    rec = lookup(shape)
    return rec.name_of(face) if rec is not None else None


def edge_name(shape, edge):
    """"<face name>&<face name>" (sorted) for an edge between two named faces, else None."""
    rec = lookup(shape)
    return rec.edge_name_of(edge) if rec is not None else None


def sub_name(shape, sub, kind):
    try:
        return face_name(shape, sub) if kind == "face" else edge_name(shape, sub)
    except Exception:
        return None


def named(shape, name, kind):
    """The faces (or edges) of shape with that name."""
    rec = lookup(shape)
    if rec is None or not name:
        return []
    if kind == "face":
        return [f for f, n in zip(rec.faces, rec.names) if n == name]
    return rec.edges_named(name)


# --------------------------------------------------------------------------- what surface a face lies on

def _surface_of(face):
    """(Geom surface object, analytic key or None) of a face. Faces trimmed by a boolean or fillet usually keep the
    very same surface object; failing that, planes and cylinders are compared by their equations."""
    from OCP.BRep import BRep_Tool
    try:
        geom = BRep_Tool.Surface_s(face)
    except Exception:
        geom = None
    info = K.face_info(face)
    key = None
    if "n" in info:
        n = np.asarray(info["n"], float)
        key = ("plane", n, float(n @ np.asarray(info["c"], float)))
    elif "r" in info:
        key = ("cyl", float(info["r"]), np.asarray(info["axis"], float), np.asarray(info["axis_p"], float))
    return geom, key


def _same_surface(a, b, tol):
    if a[0] is not None and a[0] is b[0]:
        return True
    ka, kb = a[1], b[1]
    if ka is None or kb is None or ka[0] != kb[0]:
        return False
    if ka[0] == "plane":
        dot = float(ka[1] @ kb[1])
        if abs(dot) < 1 - 1e-9:
            return False
        return abs(ka[2] - math.copysign(1.0, dot) * kb[2]) < tol
    if abs(ka[1] - kb[1]) > tol or abs(abs(float(ka[2] @ kb[2])) - 1) > 1e-9:
        return False
    d = kb[3] - ka[3]
    return float(np.linalg.norm(d - (d @ ka[2]) * ka[2])) < tol


def _overlap(a, b, pad):
    lo = np.maximum(a[0], b[0])
    hi = np.minimum(a[1], b[1])
    if np.any(lo > hi + pad):
        return -1.0
    return float(np.prod(np.maximum(hi - lo, 0.0) + pad))


def face_before(shape, face, earlier):
    """The face of `earlier` (a part as it was before a feature) that `face` of `shape` (the part as the feature left
    it) is, whole or trimmed: the very face if the feature didn't touch it; else the face, among those with its name
    first and then any, that its edges lie on and whose surface its middle lies on. None for a face the feature made
    (a fillet's round, a chamfer's bevel: its edges lie on the faces either side of it, its middle on neither). The
    edges are tested on each face itself, not only on its surface: a frame round an island, both tops at the same
    height, lie on one plane (and from one Extrude have the same name). Points are projected rather than surfaces
    compared, as a fillet may give a freeform face a copy of its surface."""
    from OCP.ShapeAnalysis import ShapeAnalysis_ShapeTolerance
    old = K.faces(earlier)
    same = next((f for f in old if f.IsSame(face)), None)
    if same is not None:
        return same
    lo, hi = K.bbox(earlier)
    tol = max(1e-6 * (1.0 + float(np.linalg.norm(hi - lo))), 10.0 * ShapeAnalysis_ShapeTolerance().Tolerance(face, 1))
    box, edge_pts, middle = K.bbox(face), _edge_points_of(face), _middle(face)
    name = face_name(shape, face)
    for cands in ((named(earlier, name, "face") if name else []), old):
        for f in cands:
            fb = K.bbox(f)                       # (the quick tests first: on a big part most faces fail the box)
            if np.any(box[0] < fb[0] - tol) or np.any(box[1] > fb[1] + tol):
                continue
            if (middle is None or _lies_on([middle], f, tol)) and _on_face(edge_pts, f, tol):
                return f
    return None


def _edge_points_of(face):
    """The ends and middle of each of a face's edges (not a cone's or sphere's point-like ones)."""
    from OCP.BRep import BRep_Tool
    return [p for e in K.edges(face) if not BRep_Tool.Degenerated_s(e) for p in _edge_points(e, 3)]


def _middle(face):
    """A point in the middle of a face's surface (it may be in one of the face's holes: it's only used to tell which
    surface the face is on), or None."""
    try:
        return K.surface_point_normal(face)[0]
    except K.KernelError:
        return None                     # (no normal at its middle)


def _lies_on(points, face, tol):
    """Do all the points lie on the (untrimmed) surface of the face?"""
    from OCP.BRep import BRep_Tool
    from OCP.GeomAPI import GeomAPI_ProjectPointOnSurf
    surf = BRep_Tool.Surface_s(face)
    for p in points:
        pr = GeomAPI_ProjectPointOnSurf(K._pnt(p), surf)
        if pr.NbPoints() < 1 or pr.LowerDistance() > tol:
            return False
    return True


def _on_face(points, face, tol):
    """Do all the points lie on the face itself (inside it or on its edges, not in a hole or beyond its outline)?"""
    from OCP.BRepClass import BRepClass_FaceClassifier
    from OCP.TopAbs import TopAbs_IN, TopAbs_ON
    return all(BRepClass_FaceClassifier(face, K._pnt(p), tol).State() in (TopAbs_IN, TopAbs_ON) for p in points)


def _tshape_key(face):
    from OCP.TopLoc import TopLoc_Location
    return hash(face.Located(TopLoc_Location()))


# --------------------------------------------------------------------------- passing names on after a feature

def carry(state, before):
    """After a feature ran: give the faces of every part it changed their names (see the module doc). `before` is
    the parts dict as it was before the feature; state.names still holds the names from then."""
    prev = dict(state.names)
    tools = list(state.name_tools)
    state.name_tools = []
    gone = [prev[pid] for pid in before if pid not in state.parts and pid in prev]
    out = {}
    for pid, part in state.parts.items():
        own = prev.get(pid) or (prev.get(pid.split(".")[0]) if "." in pid else None)
        if own is not None and own.shape.IsSame(part.shape):
            out[pid] = own
            continue
        srcs = ([own] if own is not None else []) + gone + tools
        if not srcs:
            continue
        try:
            out[pid] = _carry(part.shape, srcs, own)
        except Exception:
            continue
    state.names = out


def _carry(shape, srcs, own=None) -> Names:
    faces = K.faces(shape)
    names = [None] * len(faces)
    by_hash, by_tshape = {}, {}
    for src in srcs:
        for f, nm in zip(src.faces, src.names):
            if nm:
                by_hash.setdefault(hash(f), []).append((f, nm))
                by_tshape.setdefault(_tshape_key(f), nm)
    if own is not None and len(own.faces) == len(faces) and not any(hash(f) in by_hash for f in faces) and _same_layout(own.faces, faces):
        # the part moved, or was copied and moved, as a whole (a Transform makes a fresh copy, face for face)
        return _record(shape, faces, list(own.names))
    rest = []
    for i, f in enumerate(faces):
        hit = next((nm for g, nm in by_hash.get(hash(f), ()) if g.IsSame(f)), None)
        if hit is None:
            hit = by_tshape.get(_tshape_key(f))     # the same face moved (a Transform, a pattern's copy)
        if hit is None:
            rest.append(i)
        names[i] = hit
    if rest:
        lo, hi = K.bbox(shape)
        tol = 1e-6 * (1.0 + float(np.linalg.norm(hi - lo)))
        for i in rest:
            surf, box = _surface_of(faces[i]), K.bbox(faces[i])
            for src in srcs:
                best, best_o = None, -1.0
                for j, nm in enumerate(src.names):
                    if not nm or not _same_surface(src.surface(j), surf, tol):
                        continue
                    o = _overlap(src.box(j), box, tol * 10)
                    if o > best_o:
                        best, best_o = nm, o
                if best is not None and best_o >= 0:
                    names[i] = best
                    break
    return _record(shape, faces, names)


def _same_layout(old, new):
    """Do two face lists match face for face — same kind of surface, same area — and as a rigid move would leave
    them (the distances between their centres kept)?"""
    a = [K.face_info(f) for f in old]
    b = [K.face_info(f) for f in new]
    for x, y in zip(a, b):
        if x["type"] != y["type"] or abs(x["area"] - y["area"]) > 1e-7 * max(x["area"], 1.0):
            return False
    ca = np.asarray([x["c"] for x in a], float)
    cb = np.asarray([y["c"] for y in b], float)
    da = np.linalg.norm(ca - ca[0], axis=1)
    db = np.linalg.norm(cb - cb[0], axis=1)
    return bool(np.all(np.abs(da - db) < 1e-6 * (1.0 + float(da.max(initial=0.0)))))


def note(state, rec: Names):
    """A body a feature made (before it was added to or cut from the parts), with its faces' names: its faces are
    where the parts' new faces get their names from."""
    state.name_tools.append(rec)


# --------------------------------------------------------------------------- naming an Extrude / Revolve's body

class CurveLocator:
    """Which sketch curve a point (u, v) of the sketch lies on (None: none within a hair)."""

    def __init__(self, sk):
        owners, starts, ends = [], [], []
        for eid, e in sk.entities.items():
            if e.get("construction") or e["type"] in ("point", "image", "text"):
                continue
            try:
                pts = np.asarray(sk.polyline(eid, 64), float).reshape(-1, 2)
            except (KeyError, IndexError, ValueError):
                continue
            if len(pts) < 2:
                continue
            starts.append(pts[:-1])
            ends.append(pts[1:])
            owners += [eid] * (len(pts) - 1)
        self.owners = owners
        if not owners:
            return
        A, B = np.vstack(starts), np.vstack(ends)
        self.A, self.AB = A, B - A
        self.L2 = np.maximum((self.AB * self.AB).sum(axis=1), 1e-18)
        self.lo = np.minimum(A, B).min(axis=0)
        size = float(np.ptp(np.vstack([A, B]), axis=0).max()) or 1.0
        # a curve's polyline is within about 1/1000 of the sketch's size of the curve (64 steps round a circle as
        # big as the sketch); a point is matched to the nearest curve within twice that
        self.tol = 2e-3 * size + 1e-6
        n = max(1, min(256, int(math.sqrt(len(owners))) * 2))
        self.cell = size / n + 1e-12
        self.grid = {}
        c0 = np.floor((np.minimum(A, B) - self.tol - self.lo) / self.cell).astype(int)
        c1 = np.floor((np.maximum(A, B) + self.tol - self.lo) / self.cell).astype(int)
        for i in range(len(owners)):
            for gx in range(c0[i, 0], c1[i, 0] + 1):
                for gy in range(c0[i, 1], c1[i, 1] + 1):
                    self.grid.setdefault((gx, gy), []).append(i)

    def find(self, uv):
        if not self.owners:
            return None
        uv = np.asarray(uv, float)
        g = np.floor((uv - self.lo) / self.cell).astype(int)
        near = self.grid.get((int(g[0]), int(g[1])))
        if not near:
            return None
        near = np.asarray(near)
        a, ab = self.A[near], self.AB[near]
        t = np.clip(((uv - a) * ab).sum(axis=1) / self.L2[near], 0.0, 1.0)
        d = np.linalg.norm(a + ab * t[:, None] - uv, axis=1)
        k = int(np.argmin(d))
        return self.owners[near[k]] if d[k] <= self.tol else None


def _edge_points(edge, n=5):
    from OCP.BRepAdaptor import BRepAdaptor_Curve
    ad = BRepAdaptor_Curve(edge)
    t0, t1 = ad.FirstParameter(), ad.LastParameter()
    out = []
    for k in range(n):
        p = ad.Value(t0 + (t1 - t0) * k / (n - 1))
        out.append([p.X(), p.Y(), p.Z()])
    return np.asarray(out, float)


def name_sweep(fid, body, sketches, normal=None, axis=None) -> Names:
    """Names for the faces of an Extrude (normal: its sketch's normal, for the caps) or Revolve (axis: its (point,
    direction)) made from regions of `sketches` [(sketch feature id, SketchResult)]: a face swept from a curve is
    named after it — it has an edge lying flat over the sketch along just that curve (an extrusion's bottom edge, a
    revolve's profile), or, on a revolve, a point of it turned back about the axis lies on that curve."""
    faces = K.faces(body)
    names = [None] * len(faces)
    locs = []
    for sid, sr in sketches:
        try:
            locs.append((sid, sr.plane, CurveLocator(sr.sketch)))
        except Exception:
            continue
    lo, hi = K.bbox(body)
    tol = 1e-6 * (1.0 + float(np.linalg.norm(hi - lo)))
    caps = []
    nn = None if normal is None else np.asarray(normal, float) / max(np.linalg.norm(normal), 1e-12)
    for i, face in enumerate(faces):
        info = K.face_info(face)
        if nn is not None and "n" in info and abs(float(np.dot(info["n"], nn))) > 1 - 1e-9:
            caps.append(i)
            continue
        ids = set()
        for e in K.edges(face):
            try:
                pts = _edge_points(e)
            except Exception:
                continue
            for sid, pl, loc in locs:
                pn = np.asarray(pl.normal, float)
                h = (pts - np.asarray(pl.origin, float)) @ pn
                if float(np.ptp(h)) > tol * 10:
                    continue                       # not lying flat over this sketch (an extrusion's upright edge)
                cid = loc.find(pl.to_local(pts[len(pts) // 2]))
                if cid is not None and all(loc.find(pl.to_local(q)) == cid for q in (pts[1], pts[-2])):
                    ids.add(f"{sid}.{cid}")
        if len(ids) != 1 and axis is not None:
            ids = _turned_back(face, axis, locs)
        if len(ids) == 1:
            names[i] = f"{fid}|{ids.pop()}"
    if caps and nn is not None:
        # the cap furthest from the sketch is the end, the others the start (symmetric: the end is the one the
        # normal points to)
        hs = {i: float(np.asarray(K.face_info(faces[i])["c"], float) @ nn) for i in caps}
        base = float(np.asarray(sketches[0][1].plane.origin, float) @ nn) if sketches else min(hs.values())
        far = max(abs(h - base) for h in hs.values())
        top = max(h - base for h in hs.values() if abs(abs(h - base) - far) < tol * 10)
        for i, h in hs.items():
            end = far > tol * 10 and abs(abs(h - base) - far) < tol * 10 and h - base > top - tol * 10
            names[i] = f"{fid}|{'end' if end else 'start'}"
    return _record(body, faces, names)


def _turned_back(face, axis, locs):
    """The sketch curves a point inside a revolved face lands on when turned back about the axis into the sketch."""
    a, d = np.asarray(axis[0], float), np.asarray(axis[1], float)
    d = d / max(np.linalg.norm(d), 1e-12)
    try:
        q = np.asarray(K.interior_point(face), float)
    except Exception:
        return set()
    t = float((q - a) @ d)
    r = float(np.linalg.norm((q - a) - t * d))
    ids = set()
    for sid, pl, loc in locs:
        u = np.cross(np.asarray(pl.normal, float), d)
        if np.linalg.norm(u) < 1e-9:
            continue
        u = u / np.linalg.norm(u)
        for sign in (1.0, -1.0):
            cid = loc.find(pl.to_local(a + d * t + sign * r * u))
            if cid is not None:
                ids.add(f"{sid}.{cid}")
    return ids


def note_sweep(state, fid, body, p, normal=None, axis=None):
    """Name an Extrude / Revolve body made from p's sketch regions (see name_sweep) and note it for carry."""
    try:
        sids = []
        for r in p.get("regions") or []:
            if r.get("sketch") in state.sketches and r["sketch"] not in sids:
                sids.append(r["sketch"])
        note(state, name_sweep(fid, body, [(s, state.sketches[s]) for s in sids], normal, axis))
    except Exception:
        pass
