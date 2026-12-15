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


def follow_links(sk, state, plane) -> bool:
    """Move the sketch's projected geometry to where its source edges are now in `state` (the model before the
    sketch). Returns True if anything moved. Geometry whose edge can't be found, or no longer projects as the same
    kind of curve, is left where it was. Doesn't solve: the caller does, so what's attached comes along too."""
    from .features import resolve                   # (features imports this module's users)
    groups: dict[str, list[dict]] = {}
    for c in sk.constraints:
        src = c.get("src")
        if isinstance(src, dict) and isinstance(src.get("ref"), dict) and src.get("role"):
            groups.setdefault(json.dumps(src["ref"], sort_keys=True), []).append(c)
    moved = False
    for cons in groups.values():
        src = cons[0]["src"]
        try:
            _pid, edge = resolve(state, src["ref"], "edge")
            now = project_edge(edge, plane)
        except Exception:                            # (a reference that no longer finds anything: stay put)
            continue
        if now is None or now["kind"] != src.get("kind"):
            continue
        for c in cons:
            role = c["src"]["role"]
            if role not in now:
                continue
            val = now[role]
            if c["type"] == "fix" and c.get("refs"):
                old = c.get("value")
                if old is None or not np.allclose(old, val, atol=1e-9):
                    moved = True
                c["value"] = [float(val[0]), float(val[1])]
                pid = c["refs"][0]
                if pid in sk.entities:                 # a fixed point entity: its point
                    pid = sk.entities[pid].get("p")
                if pid in sk.points:
                    sk.points[pid] = [float(val[0]), float(val[1])]
            elif c["type"] in ("radius", "diameter") and role == "r":
                v = float(val) * (2 if c["type"] == "diameter" else 1)
                if not math.isclose(float(c.get("value") or 0), v, abs_tol=1e-9):
                    moved = True
                c["value"] = v
                e = sk.entities.get((c.get("refs") or [None])[0])
                if e is not None and "r" in e:
                    e["r"] = float(val)
    return moved
