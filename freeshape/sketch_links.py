"""Projected part edges that follow their source (#123).

Projecting a part edge into a sketch (the sketcher's Use tool) adds fixed sketch geometry where the edge lies on the
sketch plane. Each "fix" (and, for a full circle, "radius") constraint it adds carries a "src" — the edge's
reference (features.make_ref) and which bit of the projection it holds ("a" / "b" of a line, "c" / "p1" / "p2" /
"r" of a circle or arc, "p" of a point) — so that when the model changes upstream, follow_links measures the edge
again and moves the projected geometry with it, as Onshape does. Sketches saved before this have no "src" and stay
where they were."""
from __future__ import annotations

import json
import math

import numpy as np

from . import kernel as K


def _ccw_contains(c, p1, p2, p3) -> bool:
    """Does the counter-clockwise arc from p1 to p2 around c pass through p3?"""
    ang = lambda p: math.atan2(p[1] - c[1], p[0] - c[0])
    a1 = ang(p1)
    return (ang(p3) - a1) % (2 * math.pi) < (ang(p2) - a1) % (2 * math.pi)


def project_edge(edge, plane) -> dict | None:
    """Where a part edge falls on a sketch plane, as the sketch geometry the Use tool makes from it:
    {"kind": "circle", "c", "r"} for a circle facing the plane, {"kind": "arc", "c", "p1", "p2"} (counter-clockwise
    from p1 to p2) for part of one, {"kind": "line", "a", "b"} for anything that looks straight from the plane (a
    nearer the edge's start), {"kind": "point", "p"} for an edge seen end-on, or None for a curve that's none of
    these. Coordinates are the plane's own (u, v); the edge needn't lie on the plane."""
    info = K.edge_info(edge)
    n = np.asarray(plane.normal, float)
    poly = np.asarray(K.discretize_edge(edge), float)
    if not len(poly):
        return None
    uvs = np.array([plane.to_local(q) for q in poly], float)
    if "r" in info and abs(abs(np.asarray(info["axis"], float) @ n) - 1) < 1e-6:
        c = np.array(plane.to_local(info["center"]), float)
        if len(poly) > 1 and np.linalg.norm(poly[0] - poly[-1]) > 1e-6:
            p0, p1, mid = uvs[0], uvs[-1], uvs[len(uvs) // 2]
            if not _ccw_contains(c, p0, p1, mid):
                p0, p1 = p1, p0
            return {"kind": "arc", "c": c.tolist(), "p1": p0.tolist(), "p2": p1.tolist()}
        return {"kind": "circle", "c": c.tolist(), "r": float(info["r"])}
    if len(uvs) < 2:
        return None
    ctr = uvs.mean(axis=0)
    _u, _sv, vt = np.linalg.svd(uvs - ctr)
    d = vt[0]
    off = np.abs((uvs - ctr) @ np.array([-d[1], d[0]]))
    size = max(float(np.ptp(uvs, axis=0).max()), 1e-9)
    if float(off.max()) > 1e-4 * max(size, 1.0) + 1e-7:
        return None
    t = (uvs - ctr) @ d
    a, b = ctr + d * t.min(), ctr + d * t.max()
    if np.linalg.norm(b - a) < 1e-7:
        return {"kind": "point", "p": a.tolist()}
    if np.linalg.norm(a - uvs[0]) > np.linalg.norm(b - uvs[0]):
        a, b = b, a                                    # (so its ends keep their order when the edge moves)
    return {"kind": "line", "a": a.tolist(), "b": b.tolist()}


KIND_ROLES = {"circle": ("c", "r"), "arc": ("c", "p1", "p2"), "line": ("a", "b"), "point": ("p",)}


def section_geo(edge, plane) -> dict | None:
    """A curve lying in the sketch plane (where a face crosses it: Intersect) as the sketch geometry made from it:
    like project_edge, plus {"kind": "spline", "closed", "pts"} (up to 24 points along it) for any other curve."""
    info = K.edge_info(edge)
    poly = np.asarray(K.discretize_edge(edge), float)
    if len(poly) < 2:
        return None
    uvs = np.array([plane.to_local(q) for q in poly], float)
    closed = float(np.linalg.norm(uvs[0] - uvs[-1])) < 1e-6
    n = np.asarray(plane.normal, float)
    if "r" in info and abs(abs(np.asarray(info["axis"], float) @ n) - 1) < 1e-6:
        c = np.array(plane.to_local(info["center"]), float)
        if closed:
            return {"kind": "circle", "c": c.tolist(), "r": float(info["r"])}
        p0, p1 = uvs[0], uvs[-1]
        if not _ccw_contains(c, p0, p1, uvs[len(uvs) // 2]):
            p0, p1 = p1, p0
        return {"kind": "arc", "c": c.tolist(), "p1": p0.tolist(), "p2": p1.tolist()}
    ctr = uvs.mean(axis=0)
    _u, _sv, vt = np.linalg.svd(uvs - ctr)
    d = vt[0]
    off = np.abs((uvs - ctr) @ np.array([-d[1], d[0]]))
    size = max(float(np.ptp(uvs, axis=0).max()), 1e-9)
    if float(off.max()) <= 1e-4 * max(size, 1.0) + 1e-7:
        t = (uvs - ctr) @ d
        a, b = ctr + d * t.min(), ctr + d * t.max()
        if np.linalg.norm(b - a) < 1e-7:
            return None
        if np.linalg.norm(a - uvs[0]) > np.linalg.norm(b - uvs[0]):
            a, b = b, a
        return {"kind": "line", "a": a.tolist(), "b": b.tolist()}
    pts = uvs[:-1] if closed else uvs
    keep = pts[np.unique(np.linspace(0, len(pts) - 1, min(len(pts), 24)).round().astype(int))]
    if len(keep) < (3 if closed else 2):
        return None
    return {"kind": "spline", "closed": closed, "pts": keep.tolist()}


def _role_value(geo, role):
    if role in geo:
        return geo[role]
    if role.startswith("s") and role[1:].isdigit() and "pts" in geo:
        i = int(role[1:])
        return geo["pts"][i] if i < len(geo["pts"]) else None
    return None


def _points_of(geo):
    if geo["kind"] == "spline":
        return np.asarray(geo["pts"], float)
    return np.asarray([geo[k] for k in ("c", "p1", "p2", "a", "b", "p") if k in geo], float)


def _apply(sk, c, val) -> bool:
    """Put one linked constraint (a fix's point, or a circle's radius) at its new value. True if it moved."""
    if val is None:
        return False
    if c["type"] == "fix" and c.get("refs"):
        old = c.get("value")
        moved = old is None or not np.allclose(old, val, atol=1e-9)
        c["value"] = [float(val[0]), float(val[1])]
        pid = c["refs"][0]
        if pid in sk.entities:                       # a fixed point entity: its point
            pid = sk.entities[pid].get("p")
        if pid in sk.points:
            sk.points[pid] = [float(val[0]), float(val[1])]
        return moved
    if c["type"] in ("radius", "diameter"):
        v = float(val) * (2 if c["type"] == "diameter" else 1)
        moved = not math.isclose(float(c.get("value") or 0), v, abs_tol=1e-9)
        c["value"] = v
        e = sk.entities.get((c.get("refs") or [None])[0])
        if e is not None and "r" in e:
            e["r"] = float(val)
        return moved
    return False


def follow_links(sk, state, plane) -> bool:
    """Move the sketch's projected (Use) and intersected (Intersect) geometry to where its source edges and faces
    are now in `state` (the model before the sketch). Returns True if anything moved. Geometry whose source can't
    be found, or no longer gives the same kind of curve, is left where it was. Doesn't solve: the caller does, so
    what's attached comes along too."""
    from .features import resolve                   # (features imports this module's users)
    groups: dict[tuple, list[dict]] = {}
    for c in sk.constraints:
        src = c.get("src")
        if isinstance(src, dict) and isinstance(src.get("ref"), dict) and src.get("role"):
            groups.setdefault((src.get("of", "use"), json.dumps(src["ref"], sort_keys=True)), []).append(c)
    moved = False
    for (of, _key), cons in groups.items():
        ref = cons[0]["src"]["ref"]
        if of != "intersect":
            try:
                _pid, edge = resolve(state, ref, "edge")
                now = project_edge(edge, plane)
            except Exception:                        # (a reference that no longer finds anything: stay put)
                continue
            if now is None or now["kind"] != cons[0]["src"].get("kind"):
                continue
            for c in cons:
                moved |= _apply(sk, c, _role_value(now, c["src"]["role"]))
            continue
        # Intersect: where the face (or whole part) crosses the plane now, each piece to the nearest new curve of
        # its kind (a face can cross in more or fewer curves after a change: the ones without a match stay put)
        try:
            if ref.get("whole"):
                target = state.parts[ref["part"]].shape
            else:
                _pid, target = resolve(state, ref, "face")
            found = [g for g in (section_geo(e, plane) for e in K.plane_section(target, plane)) if g is not None]
        except Exception:
            continue
        pieces: dict[int, list[dict]] = {}
        for c in cons:
            pieces.setdefault(int(c["src"].get("piece", 0)), []).append(c)
        pairs = []
        for pc, cs in pieces.items():
            kind = cs[0]["src"].get("kind")
            olds = [c["value"] for c in cs if c["type"] == "fix" and isinstance(c.get("value"), list)]
            if not olds:
                continue
            centre = np.mean(np.asarray(olds, float), axis=0)
            n_pts = sum(1 for c in cs if c["src"]["role"].startswith("s"))
            for j, g in enumerate(found):
                if g["kind"] != kind or (kind == "spline" and len(g["pts"]) != n_pts):
                    continue
                pairs.append((float(np.linalg.norm(_points_of(g).mean(axis=0) - centre)), pc, j))
        used_p, used_g = set(), set()
        for _cost, pc, j in sorted(pairs):
            if pc in used_p or j in used_g:
                continue
            used_p.add(pc)
            used_g.add(j)
            for c in pieces[pc]:
                moved |= _apply(sk, c, _role_value(found[j], c["src"]["role"]))
    return moved


def glyph_kind(c) -> str:
    """How a constraint shows in a sketch (#123): a "fix" that follows a part — projected (Use) or intersected
    (Intersect) — shows as that, not as a plain anchor; anything else as its own type."""
    if c.get("type") == "fix" and isinstance(c.get("src"), dict):
        return "intersected" if c["src"].get("of") == "intersect" else "projected"
    return c.get("type", "")
