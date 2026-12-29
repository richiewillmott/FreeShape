"""Sketch editing operations: fillet, chamfer, polygon, split, offset, slot, mirror and patterns.

Pure geometry on a Sketch (no Qt), so they can be tested headlessly and reused by scripts.
Each raises ValueError with a user-readable message when it can't be done.
"""
from __future__ import annotations

import math

import numpy as np

from .sketch import Sketch, ORIGIN

TOL = 1e-7


def _ang(c, p):
    return math.atan2(p[1] - c[1], p[0] - c[0])


def _ccw_contains(c, p1, p2, p3):
    a1 = _ang(c, p1)
    a2 = (_ang(c, p2) - a1) % (2 * math.pi)
    a3 = (_ang(c, p3) - a1) % (2 * math.pi)
    return a3 < a2


def _users(sk: Sketch, pid):
    return [eid for eid, e in sk.entities.items() if pid in sk.entity_points(eid) and e["type"] != "point"]


# --------------------------------------------------------------------------- fillet

def fillet_corner(sk: Sketch, pid: str, r: float) -> str:
    """Round the corner where exactly two lines meet at point `pid`. Returns the new arc id."""
    if r <= 0:
        raise ValueError("Radius must be positive")
    users = _users(sk, pid)
    lines = [u for u in users if sk.entities[u]["type"] == "line"]
    if len(users) != 2 or len(lines) != 2:
        raise ValueError("Click a corner where two lines meet")
    P = sk.P(pid)
    ends = []
    for lid in lines:
        e = sk.entities[lid]
        other = e["p2"] if e["p1"] == pid else e["p1"]
        ends.append((lid, "p1" if e["p1"] == pid else "p2", sk.P(other)))
    (l1, k1, A), (l2, k2, B) = ends
    la, lb = np.linalg.norm(A - P), np.linalg.norm(B - P)
    if la < TOL or lb < TOL:
        raise ValueError("Lines are too short")
    u1, u2 = (A - P) / la, (B - P) / lb
    phi = math.acos(float(np.clip(u1 @ u2, -1, 1)))
    if phi < 1e-3 or phi > math.pi - 1e-3:
        raise ValueError("The two lines are in line with each other")
    theta = phi / 2
    dist = r / math.tan(theta)
    if dist >= la - 1e-9 or dist >= lb - 1e-9:
        raise ValueError("Radius is too large for these lines")
    T1, T2 = P + u1 * dist, P + u2 * dist
    bis = (u1 + u2) / np.linalg.norm(u1 + u2)
    C = P + bis * (r / math.sin(theta))
    t1, t2, c = sk.add_point(*T1), sk.add_point(*T2), sk.add_point(*C)
    sk.entities[l1][k1] = t1
    sk.entities[l2][k2] = t2
    construction = sk.entities[l1].get("construction", False) and sk.entities[l2].get("construction", False)
    M = C + (P - C) / np.linalg.norm(P - C) * r
    aid = sk.add_arc(c, t1, t2, construction) if _ccw_contains(C, T1, T2, M) else sk.add_arc(c, t2, t1, construction)
    if sk.entities[l1].get("layer"):
        sk.entities[aid]["layer"] = sk.entities[l1]["layer"]
    # Keep the old corner as a "virtual sharp": it stays on both lines, and any length
    # dimensions on those lines now measure to it — so a dimensioned shape keeps its size.
    far = {l1: sk.entities[l1]["p2" if k1 == "p1" else "p1"], l2: sk.entities[l2]["p2" if k2 == "p1" else "p1"]}
    for k in sk.constraints:
        if k["type"] in ("distance", "hdistance", "vdistance") and len(k["refs"]) == 1 and k["refs"][0] in far:
            k["refs"] = [far[k["refs"][0]], pid]
    if not any(e["type"] == "point" and e["p"] == pid for e in sk.entities.values()):
        vs = sk.add_point_entity(pid)
        sk.entities[vs]["virtual"] = True
    sk.add_constraint("point_on", pid, l1)
    sk.add_constraint("point_on", pid, l2)
    sk.add_constraint("tangent", aid, l1)
    sk.add_constraint("tangent", aid, l2)
    sk.add_constraint("normal_at", aid, l1, t1)
    sk.add_constraint("normal_at", aid, l2, t2)
    rc = sk.add_constraint("radius", aid, value=r)
    rc["pos"] = (M + (M - C) / np.linalg.norm(M - C) * max(r, 1.0) * 1.2).tolist()
    sk.solve()
    return aid


def _corner_lines(sk: Sketch, pid: str):
    """The two lines meeting at corner `pid`, each as (line id, key of its end at pid, its other end)."""
    users = _users(sk, pid)
    lines = [u for u in users if sk.entities[u]["type"] == "line"]
    if len(users) != 2 or len(lines) != 2:
        raise ValueError("Click a corner where two lines meet")
    out = []
    for lid in lines:
        e = sk.entities[lid]
        k = "p1" if e["p1"] == pid else "p2"
        out.append((lid, k, sk.P(e["p2" if k == "p1" else "p1"])))
    return out


def chamfer_corner(sk: Sketch, pid: str, d: float) -> str:
    """Cut the corner where exactly two lines meet at `pid` with a straight line, `d` back along each line
    (an equal-distance chamfer). Returns the new line id."""
    if d <= 0:
        raise ValueError("Distance must be positive")
    (l1, k1, A), (l2, k2, B) = _corner_lines(sk, pid)
    P = sk.P(pid)
    la, lb = np.linalg.norm(A - P), np.linalg.norm(B - P)
    if la < TOL or lb < TOL:
        raise ValueError("Lines are too short")
    u1, u2 = (A - P) / la, (B - P) / lb
    if abs(float(u1[0] * u2[1] - u1[1] * u2[0])) < 1e-6:
        raise ValueError("The two lines are in line with each other")
    if d >= la - 1e-9 or d >= lb - 1e-9:
        raise ValueError("Distance is too large for these lines")
    t1, t2 = sk.add_point(*(P + u1 * d)), sk.add_point(*(P + u2 * d))
    sk.entities[l1][k1] = t1
    sk.entities[l2][k2] = t2
    construction = sk.entities[l1].get("construction", False) and sk.entities[l2].get("construction", False)
    cid = sk.add_line(t1, t2, construction)
    if sk.entities[l1].get("layer"):
        sk.entities[cid]["layer"] = sk.entities[l1]["layer"]
    # the old corner stays as a "virtual sharp" on both lines (as for a fillet), so length dimensions keep
    # measuring to it; two hidden legs from it, kept equal, carry the one chamfer dimension
    far = {l1: sk.entities[l1]["p2" if k1 == "p1" else "p1"], l2: sk.entities[l2]["p2" if k2 == "p1" else "p1"]}
    for k in sk.constraints:
        if k["type"] in ("distance", "hdistance", "vdistance") and len(k["refs"]) == 1 and k["refs"][0] in far:
            k["refs"] = [far[k["refs"][0]], pid]
    if not any(e["type"] == "point" and e["p"] == pid for e in sk.entities.values()):
        vs = sk.add_point_entity(pid)
        sk.entities[vs]["virtual"] = True
    sk.add_constraint("point_on", pid, l1)
    sk.add_constraint("point_on", pid, l2)
    legs = []
    for t in (t1, t2):
        leg = sk.add_line(pid, t, True)
        sk.entities[leg]["helper"] = True
        legs.append(leg)
    sk.add_constraint("equal", legs[0], legs[1])
    dc = sk.add_constraint("distance", legs[0], value=d)
    M = (sk.P(t1) + sk.P(t2)) / 2
    dc["pos"] = (P + (P - M) * 0.8).tolist() if np.linalg.norm(P - M) > TOL else P.tolist()
    sk.solve()
    return cid


# --------------------------------------------------------------------------- polygon

def polygon(sk: Sketch, centre, first_corner_angle: float, size: float, sides: int, inscribed=True,
            construction=False, centre_pid=None, level=None) -> dict:
    """A regular polygon with `sides` sides about `centre`.

    inscribed: `size` is the radius to the corners (the corners sit on a construction circle).
    Otherwise circumscribed: `size` is the radius to the middle of the sides (the sides touch a construction
    circle), so the circle's diameter is the across-flats size, handy for nut pockets.
    level: "flat" (one side level), "point" (a corner straight up) or None, adds the constraint that keeps it so.
    Returns {"points", "sides", "circle"}: "circle" is the construction circle to dimension."""
    n = int(sides)
    if n < 3:
        raise ValueError("A polygon needs at least 3 sides")
    if size <= TOL:
        raise ValueError("Size must be positive")
    c = np.asarray(centre, float)
    step = 2 * math.pi / n
    R = size if inscribed else size / math.cos(math.pi / n)
    ctr = centre_pid or sk.add_point(*c)
    angs = [first_corner_angle + k * step for k in range(n)]
    pts = [sk.add_point(c[0] + R * math.cos(a), c[1] + R * math.sin(a)) for a in angs]
    edges = [sk.add_line(pts[k], pts[(k + 1) % n], construction) for k in range(n)]
    # regular: corners on a circle and all sides the same length
    outer = sk.add_circle(ctr, R, True)
    for pid in pts:
        sk.add_constraint("point_on", pid, outer)
    for k in range(1, n):
        sk.add_constraint("equal", edges[0], edges[k])
    circle = outer
    if not inscribed:
        sk.entities[outer]["helper"] = True          # only holds the corners; the inner circle is the one shown
        circle = sk.add_circle(ctr, size, True)
        sk.add_constraint("tangent", edges[0], circle)

    def near(a, target):
        return abs((a - target + math.pi) % (2 * math.pi) - math.pi) < 1e-6

    if level == "flat":
        k = next((k for k in range(n) if near(angs[k] + step / 2, math.pi / 2) or near(angs[k] + step / 2, -math.pi / 2)),
                 None)
        if k is not None:
            sk.add_constraint("horizontal", edges[k])
    elif level == "point":
        k = next((k for k in range(n) if near(angs[k], math.pi / 2)), None)
        if k is not None:
            sk.add_constraint("vertical", ctr, pts[k])
    sk.solve()
    return {"points": pts, "sides": edges, "circle": circle}


def polygon_angle(d, sides: int, inscribed=True, snap_deg=4.0):
    """Angle of a polygon's first corner when the mouse is at offset `d` from the centre (on a corner when
    inscribed, on the middle of a side when circumscribed), and whether it snapped level: "flat" (a side
    level), "point" (a corner straight up) or None."""
    step = 360.0 / int(sides)
    deg = math.degrees(math.atan2(d[1], d[0])) - (0.0 if inscribed else step / 2)
    for level, target in (("flat", 90.0 - step / 2), ("point", 90.0)):
        k = (deg - target) % step
        if min(k, step - k) < snap_deg:
            return math.radians(deg - k if k < step / 2 else deg + step - k), level
    return math.radians(deg), None


# --------------------------------------------------------------------------- split

def split(sk: Sketch, eid: str, at) -> list:
    """Split a line or arc in two at the point nearest `at`. The halves share a new end point, stay in line
    (or on the same circle) and keep the original's constraints. Returns [first half, second half]."""
    e = sk.entities.get(eid)
    if e is None or e["type"] not in ("line", "arc"):
        raise ValueError("Split works on lines and arcs")
    at = np.asarray(at, float)
    cons = e.get("construction", False)
    p2 = e["p2"]
    if e["type"] == "line":
        a, b = sk.P(e["p1"]), sk.P(p2)
        d = b - a
        L2 = float(d @ d)
        if L2 < TOL:
            raise ValueError("The line is too short")
        t = float((at - a) @ d) / L2
        if not (1e-3 < t < 1 - 1e-3):
            raise ValueError("Click part-way along the line, not at an end")
        q = sk.add_point(*(a + t * d))
        # constraints that depend on the whole line's length or ends move to a hidden copy of the whole line
        whole = None
        for c in sk.constraints:
            if eid not in c["refs"]:
                continue
            if (c["type"] in ("distance", "hdistance", "vdistance") and c["refs"] == [eid]) or \
                    c["type"] in ("equal", "midpoint"):
                if whole is None:
                    whole = sk.add_line(e["p1"], p2, True)
                    sk.entities[whole]["helper"] = True
                c["refs"] = [whole if r == eid else r for r in c["refs"]]
        e["p2"] = q
        second = sk.add_line(q, p2, cons)
        if e.get("layer"):
            sk.entities[second]["layer"] = e["layer"]
        hv = [c["type"] for c in sk.constraints if c["refs"] == [eid] and c["type"] in ("horizontal", "vertical")]
        for t_ in hv:
            sk.add_constraint(t_, second)
        if not hv:
            sk.add_constraint("parallel", eid, second)
    else:
        C = sk.P(e["c"])
        r = sk.radius(eid)
        a1, a2 = sk.arc_angles(eid)
        span = (a2 - a1) % (2 * math.pi)
        ang = (math.atan2(at[1] - C[1], at[0] - C[0]) - a1) % (2 * math.pi)
        if not (1e-3 < ang < span - 1e-3):
            raise ValueError("Click part-way along the arc, not at an end")
        q = sk.add_point(*(C + r * np.array([math.cos(a1 + ang), math.sin(a1 + ang)])))
        # A snapped midpoint belongs to the original span, not either half.
        # Keep its centre and original endpoints shared with the visible arcs.
        whole = None
        for c in sk.constraints:
            if c["type"] == "arc_midpoint" and c["refs"][1] == eid:
                if whole is None:
                    whole = sk.add_arc(e["c"], e["p1"], p2, True)
                    sk.entities[whole]["helper"] = True
                c["refs"][1] = whole
        e["p2"] = q
        second = sk.add_arc(e["c"], q, p2, cons)
        if e.get("layer"):
            sk.entities[second]["layer"] = e["layer"]
    sk.solve()
    return [eid, second]


# --------------------------------------------------------------------------- tangent arc

def end_direction(sk: Sketch, pid: str):
    """(curve id, direction) of the open curve that ends at point `pid`, the direction pointing on out of the
    curve past that end (the way a tangent arc started there would set off). None if no curve ends there."""
    for eid in _users(sk, pid):
        e = sk.entities[eid]
        ends = _ends(e)
        if not ends or pid not in ends:
            continue
        P = sk.P(pid)
        if e["type"] == "line":
            d = P - sk.P(e["p2"] if e["p1"] == pid else e["p1"])
        elif e["type"] == "arc":
            r = P - sk.P(e["c"])
            ccw = np.array([-r[1], r[0]])            # the way the arc runs, p1 → p2
            d = ccw if pid == e["p2"] else -ccw
        else:                                        # spline, elliptical arc: the last bit of its outline
            pts = sk.polyline(eid, 128)
            if pid == ends[1]:
                d = pts[-1] - pts[-2]
            else:
                d = pts[0] - pts[1]
        n = float(np.linalg.norm(d))
        if n > TOL:
            return eid, d / n
    return None


def tangent_arc(sk: Sketch, start_pid: str, end, end_pid=None, construction=False) -> str:
    """An arc that carries on smoothly (tangent) from the curve ending at `start_pid` and finishes at `end`
    (sketch coords; end_pid: an existing point to finish on). Returns the arc id."""
    found = end_direction(sk, start_pid)
    if found is None:
        raise ValueError("Start a tangent arc from the end of a line or arc")
    src, T = found
    P = sk.P(start_pid)
    Q = sk.P(end_pid) if end_pid else np.asarray(end, float)
    v = Q - P
    nrm = np.array([-T[1], T[0]])
    k = float(v @ nrm)
    if abs(k) < 1e-9 * max(1.0, float(np.linalg.norm(v))) or float(v @ v) < TOL:
        raise ValueError("The end is straight on from the start: use a line")
    r = float(v @ v) / (2 * abs(k))
    side = 1.0 if k > 0 else -1.0
    C = P + side * nrm * r
    c = sk.add_point(*C)
    q = end_pid or sk.add_point(*Q)
    aid = sk.add_arc(c, start_pid, q, construction) if side > 0 else sk.add_arc(c, q, start_pid, construction)
    s = sk.entities[src]
    if s["type"] == "line":
        sk.add_constraint("tangent", aid, src)
        sk.add_constraint("normal_at", aid, src, start_pid)
    elif s["type"] == "arc":
        dd = float(np.linalg.norm(C - sk.P(s["c"])))
        rs = sk.radius(src)
        internal = abs(dd - abs(r - rs)) < abs(dd - (r + rs))
        sk.add_constraint("tangent", aid, src, value=-1.0 if internal else 1.0)
    sk.solve()
    return aid


# --------------------------------------------------------------------------- extend

def _seg_hits(path, poly):
    """Where polyline `path` first crosses polyline `poly`: [(distance along path, point)]."""
    out = []
    path = np.asarray(path, float)
    poly = np.asarray(poly, float)
    if len(path) < 2 or len(poly) < 2:
        return out
    run = 0.0
    for i in range(len(path) - 1):
        a, d = path[i], path[i + 1] - path[i]
        L = float(np.linalg.norm(d))
        if L < 1e-15:
            continue
        c = poly[:-1]
        f = poly[1:] - c
        den = d[0] * f[:, 1] - d[1] * f[:, 0]
        ok = np.abs(den) > 1e-15
        w = c - a
        t = np.where(ok, (w[:, 0] * f[:, 1] - w[:, 1] * f[:, 0]) / np.where(ok, den, 1), -1)
        s = np.where(ok, (w[:, 0] * d[1] - w[:, 1] * d[0]) / np.where(ok, den, 1), -1)
        hit = ok & (t > 1e-9) & (t <= 1 + 1e-12) & (s >= -1e-9) & (s <= 1 + 1e-9)
        for tt in t[hit]:
            out.append((run + tt * L, a + tt * d))
        run += L
    return out


def _span(sk: Sketch) -> float:
    pts = np.array(list(sk.points.values()), float)
    return max(float(np.ptp(pts, axis=0).max()) if len(pts) > 1 else 0.0, 10.0)


def extend(sk: Sketch, eid: str, at) -> str:
    """Lengthen a line (straight on) or an arc (round its circle) from the end nearer `at` until it meets the
    next curve; the new end stays on that curve. Returns the id of the end point moved."""
    e = sk.entities.get(eid)
    if e is None or e["type"] not in ("line", "arc"):
        raise ValueError("Extend works on lines and arcs")
    at = np.asarray(at, float)
    end = "p1" if np.linalg.norm(sk.P(e["p1"]) - at) < np.linalg.norm(sk.P(e["p2"]) - at) else "p2"
    E = sk.P(e[end])
    if e["type"] == "line":
        other = sk.P(e["p2" if end == "p1" else "p1"])
        d = E - other
        d = d / max(float(np.linalg.norm(d)), 1e-12)
        path = np.array([E, E + d * _span(sk) * 20])
    else:
        C = sk.P(e["c"])
        r = sk.radius(eid)
        a0 = math.atan2(E[1] - C[1], E[0] - C[0])
        a1, a2 = sk.arc_angles(eid)
        room = 2 * math.pi - (a2 - a1)               # round to the arc's other end, no further
        sgn = 1.0 if end == "p2" else -1.0           # p2 carries on anticlockwise, p1 clockwise
        a = a0 + sgn * np.linspace(0, room, 720)
        path = C + r * np.c_[np.cos(a), np.sin(a)]
    best = None
    for oid, o in sk.entities.items():
        if oid == eid or o["type"] in ("point", "text", "image") or o.get("helper"):
            continue
        for dist, q in _seg_hits(path, sk.polyline(oid, 256)):
            if dist > 1e-7 and (best is None or dist < best[0]):
                best = (dist, q, oid)
    if best is None:
        raise ValueError("Nothing for it to reach: extend runs straight on (or round the arc) to the next curve")
    _, q, target = best
    old = e[end]
    if old == ORIGIN or len(_users(sk, old)) > 1:
        e[end] = sk.add_point(*q)                   # the end is shared: give this curve its own end
    else:
        sk.points[old] = [float(q[0]), float(q[1])]
    if sk.entities[target]["type"] in ("line", "circle", "arc", "ellipse", "ellipse_arc"):
        sk.add_constraint("point_on", e[end], target)
    sk.solve()
    return e[end]


# --------------------------------------------------------------------------- transform

def transform(sk: Sketch, ids, dx: float, dy: float, angle_deg: float = 0.0, centre=(0.0, 0.0), copy=False,
              scale: float = 1.0):
    """Move (and turn by `angle_deg` about `centre`, scaled by `scale` about it) the selected geometry, or with
    copy=True a copy of it, keeping the copy's shape constraints. Returns the ids of the geometry moved / made."""
    ents = [i for i in _geometry(sk, ids)]
    c = np.asarray(centre, float)
    a = math.radians(angle_deg)
    R = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
    off = np.array([float(dx), float(dy)])
    k = float(scale)

    def T(p):
        return c + k * (R @ (np.asarray(p, float) - c)) + off

    def sized(e):
        # a uniform scale takes radii (and text size) with it; arcs take theirs from their points
        if e["type"] in ("circle", "ellipse", "ellipse_arc") and "r" in e:
            e["r"] = float(e["r"]) * k
        elif e["type"] == "text" and "size" in e:
            e["size"] = float(e["size"]) * k
    if copy:
        cons = SHAPE_CONS_LIN if abs(angle_deg) < 1e-12 else SHAPE_CONS_ROT
        _, emap = _copy(sk, ents, T, copy_cons=cons)
        for i in emap.values():
            sized(sk.entities[i])
        sk.solve()
        return list(emap.values())
    pts = {p for i in ents for p in sk.entity_points(i)} - {ORIGIN}
    weights = {}
    for p in pts:
        sk.points[p] = T(sk.P(p)).tolist()
        weights[(p, 0)] = weights[(p, 1)] = 1e3
    for i in ents:
        sized(sk.entities[i])
        if sk.entities[i]["type"] == "text":
            sk.entities[i]["angle"] = float(sk.entities[i].get("angle", 0.0)) + angle_deg
    sk.solve(weights=weights)
    return ents


# --------------------------------------------------------------------------- conic

def conic_weight(rho: float) -> float:
    """The middle weight of a conic drawn as a rational quadratic: rho < 0.5 ellipse, 0.5 parabola,
    > 0.5 hyperbola (as in other CAD programs)."""
    if not (0.0 < rho < 1.0):
        raise ValueError("Rho must be between 0 and 1")
    return rho / (1.0 - rho)


def conic(sk: Sketch, a, b, shoulder, rho: float, construction=False, a_pid=None, b_pid=None) -> str:
    """A conic from a to b, tangent at both ends to the lines towards the shoulder point."""
    w = conic_weight(rho)
    pa = a_pid or sk.add_point(*a)
    pb = b_pid or sk.add_point(*b)
    ps = sk.add_point(*shoulder)
    if np.linalg.norm(sk.P(pa) - sk.P(pb)) < TOL:
        raise ValueError("The ends are in the same place")
    eid = sk.add_spline([pa, ps, pb], False, construction)
    sk.entities[eid]["poles"] = True
    sk.entities[eid]["weights"] = [1.0, w, 1.0]
    sk.entities[eid]["rho"] = float(rho)
    sk.solve()
    return eid


# --------------------------------------------------------------------------- offset

def _ends(e, splines=True):
    """(start, end) point ids of an open curve: a line, arc or open spline; None for anything else."""
    if e["type"] in ("line", "arc", "ellipse_arc"):
        return e["p1"], e["p2"]
    if splines and e["type"] == "spline" and not e.get("closed") and len(e.get("pts", [])) >= 2:
        return e["pts"][0], e["pts"][-1]
    return None


def _chain(sk: Sketch, eid: str, splines=False):
    """Ordered list of (eid, forward) for the chain of connected lines/arcs (and open splines, with
    splines=True) containing eid."""
    ents = {k: dict(e, p1=_ends(e, splines)[0], p2=_ends(e, splines)[1]) if _ends(e, splines) else e
            for k, e in sk.entities.items()}
    adj = {}
    for k, e in ents.items():
        if _ends(sk.entities[k], splines):
            for p in (e["p1"], e["p2"]):
                adj.setdefault(p, []).append(k)
    chain = [(eid, True)]
    seen = {eid}
    closed = False
    cur, fwd = eid, True
    while True:
        e = ents[cur]
        end = e["p2"] if fwd else e["p1"]
        nb = [x for x in adj.get(end, []) if x != cur]
        if len(adj.get(end, [])) != 2 or not nb:
            break
        nxt = nb[0]
        if nxt == eid:
            closed = True
            break
        if nxt in seen:
            break
        seen.add(nxt)
        nf = ents[nxt]["p1"] == end
        chain.append((nxt, nf))
        cur, fwd = nxt, nf
    if not closed:
        cur = eid
        while True:
            start = ents[cur]["p1"] if chain[0][1] else ents[cur]["p2"]
            nb = [x for x in adj.get(start, []) if x != cur]
            if len(adj.get(start, [])) != 2 or not nb or nb[0] in seen:
                break
            prv = nb[0]
            seen.add(prv)
            pf = ents[prv]["p2"] == start
            chain.insert(0, (prv, pf))
            cur = prv
    return chain, closed


def _left_normal(v):
    n = np.array([-v[1], v[0]])
    return n / max(np.linalg.norm(n), 1e-12)


def _intersections(c1, c2):
    """Intersections of two curves given as ('line', P, D) or ('circle', C, r)."""
    if c1[0] == "line" and c2[0] == "line":
        P, D = c1[1], c1[2]
        Q, E = c2[1], c2[2]
        den = D[0] * E[1] - D[1] * E[0]
        if abs(den) < 1e-12:
            return []
        w = Q - P
        t = (w[0] * E[1] - w[1] * E[0]) / den
        return [P + t * D]
    if c1[0] == "circle" and c2[0] == "line":
        c1, c2 = c2, c1
    if c1[0] == "line" and c2[0] == "circle":
        P, D = c1[1], c1[2] / np.linalg.norm(c1[2])
        C, r = c2[1], c2[2]
        f = P - C
        b = f @ D
        disc = b * b - (f @ f - r * r)
        if disc < -1e-9:
            return []
        s = math.sqrt(max(disc, 0))
        return [P + (-b - s) * D, P + (-b + s) * D]
    C1, r1, C2, r2 = c1[1], c1[2], c2[1], c2[2]
    d = np.linalg.norm(C2 - C1)
    if d < 1e-12 or d > r1 + r2 + 1e-9 or d < abs(r1 - r2) - 1e-9:
        return []
    a = (r1 * r1 - r2 * r2 + d * d) / (2 * d)
    h = math.sqrt(max(r1 * r1 - a * a, 0))
    m = C1 + a * (C2 - C1) / d
    perp = np.array([-(C2 - C1)[1], (C2 - C1)[0]]) / d
    return [m + h * perp, m - h * perp]


def offset(sk: Sketch, eid: str, dist: float):
    """Offset the chain containing `eid`. Positive distance = outward for closed chains."""
    if abs(dist) < TOL:
        raise ValueError("Offset distance can't be zero")
    e0 = sk.entities.get(eid)
    if e0 is None or e0["type"] in ("point", "spline", "ellipse", "ellipse_arc", "text", "image"):
        raise ValueError("Offset works on lines, arcs and circles")
    cons = e0.get("construction", False)
    if e0["type"] == "circle":
        r = e0["r"] + dist
        if r <= TOL:
            raise ValueError("Offset is larger than the circle")
        nid = sk.add_circle(e0["c"], r, cons)
        if e0.get("layer"):
            sk.entities[nid]["layer"] = e0["layer"]
        return [nid]
    chain, closed = _chain(sk, eid)
    # orientation: positive offset = outward on a closed chain
    s = dist
    if closed:
        pts = []
        for k, fwd in chain:
            pl = sk.polyline(k, 32)
            pts.extend(pl if fwd else pl[::-1])
        pts = np.array(pts)
        area = 0.5 * np.sum(pts[:, 0] * np.roll(pts[:, 1], -1) - np.roll(pts[:, 0], -1) * pts[:, 1])
        s = -dist if area > 0 else dist          # CCW: outward is to the right
    items = []
    for k, fwd in chain:
        e = sk.entities[k]
        if e["type"] == "line":
            S, E = (sk.P(e["p1"]), sk.P(e["p2"])) if fwd else (sk.P(e["p2"]), sk.P(e["p1"]))
            n = _left_normal(E - S)
            items.append({"eid": k, "fwd": fwd, "type": "line", "S": S + s * n, "E": E + s * n,
                          "curve": ("line", S + s * n, E - S)})
        else:
            C = sk.P(e["c"])
            r = sk.radius(k)
            r2 = r - s if fwd else r + s
            if r2 <= TOL:
                raise ValueError("Offset is larger than an arc's radius")
            S, E = (sk.P(e["p1"]), sk.P(e["p2"])) if fwd else (sk.P(e["p2"]), sk.P(e["p1"]))
            items.append({"eid": k, "fwd": fwd, "type": "arc", "C": e["c"],
                          "S": C + (S - C) / np.linalg.norm(S - C) * r2,
                          "E": C + (E - C) / np.linalg.norm(E - C) * r2,
                          "curve": ("circle", C, r2)})
    n = len(items)
    joints = []          # new vertex positions; joint i is between item i-1 and item i
    for i in range(n):
        if i == 0 and not closed:
            joints.append(items[0]["S"])
            continue
        a, b = items[i - 1], items[i]
        guess = (a["E"] + b["S"]) / 2
        if np.linalg.norm(a["E"] - b["S"]) < 1e-6:
            joints.append(guess)
            continue
        cand = _intersections(a["curve"], b["curve"])
        joints.append(min(cand, key=lambda p: np.linalg.norm(p - guess)) if cand else guess)
    if not closed:
        joints.append(items[-1]["E"])
    pids = [sk.add_point(*p) for p in joints]
    new = []
    for i, it in enumerate(items):
        a = pids[i]
        b = pids[(i + 1) % len(pids)] if closed else pids[i + 1]
        if it["type"] == "line":
            lid = sk.add_line(a, b, cons)
            sk.add_constraint("parallel", lid, it["eid"])
            new.append(lid)
        else:
            new.append(sk.add_arc(it["C"], a, b, cons) if it["fwd"] else sk.add_arc(it["C"], b, a, cons))
        if sk.entities[it["eid"]].get("layer"):
            sk.entities[new[-1]]["layer"] = sk.entities[it["eid"]]["layer"]
    sk.solve()
    return new


# --------------------------------------------------------------------------- slot

def slot(sk: Sketch, a, b, width: float, construction=False, a_pid=None, b_pid=None):
    """Straight slot between centre points a and b (sketch coords). Returns the new entity ids."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    L = np.linalg.norm(b - a)
    if L < TOL:
        raise ValueError("Slot ends are in the same place")
    if width <= 0:
        raise ValueError("Width must be positive")
    w = width / 2
    d = (b - a) / L
    n = np.array([-d[1], d[0]])
    A = a_pid or sk.add_point(*a)
    B = b_pid or sk.add_point(*b)
    pa_l, pb_l = sk.add_point(*(a + n * w)), sk.add_point(*(b + n * w))
    pb_r, pa_r = sk.add_point(*(b - n * w)), sk.add_point(*(a - n * w))
    top = sk.add_line(pa_l, pb_l, construction)
    bot = sk.add_line(pb_r, pa_r, construction)
    end_b = sk.add_arc(B, pb_r, pb_l, construction)
    end_a = sk.add_arc(A, pa_l, pa_r, construction)
    centre = sk.add_line(A, B, True)
    for arc in (end_a, end_b):
        sk.add_constraint("tangent", arc, top)
        sk.add_constraint("tangent", arc, bot)
    sk.add_constraint("equal", end_a, end_b)
    rc = sk.add_constraint("radius", end_b, value=w)
    rc["pos"] = (b + d * w * 1.6 + n * w * 0.6).tolist()
    sk.solve()
    return [top, bot, end_a, end_b, centre]


# --------------------------------------------------------------------------- mirror & patterns

def _geometry(sk: Sketch, ids):
    ents = [i for i in ids if i in sk.entities]
    if not ents:
        raise ValueError("Select the sketch geometry first")
    return ents


def _copy(sk: Sketch, ents, transform, keep=frozenset(), orient_flip=False, copy_cons=(), src: Sketch | None = None):
    """Copy entities with transform(uv)->uv. Points in `keep` map to themselves. With `src`, the entities (and
    the constraints copied with them) are `src`'s, copied into `sk` (a paste from another sketch, #145)."""
    S = sk if src is None else src
    pmap = {}

    def P(pid):
        if pid in keep:
            return pid
        if pid not in pmap:
            pmap[pid] = sk.add_point(*transform(S.P(pid)))
        return pmap[pid]

    emap = {}
    for eid in ents:
        e = S.entities[eid]
        c = e.get("construction", False)
        t = e["type"]
        if t == "line":
            emap[eid] = sk.add_line(P(e["p1"]), P(e["p2"]), c)
        elif t == "circle":
            emap[eid] = sk.add_circle(P(e["c"]), e["r"], c)
        elif t == "arc":
            p1, p2 = P(e["p1"]), P(e["p2"])
            emap[eid] = sk.add_arc(P(e["c"]), p2, p1, c) if orient_flip else sk.add_arc(P(e["c"]), p1, p2, c)
        elif t == "point":
            emap[eid] = sk.add_point_entity(P(e["p"]))
        elif t == "spline":
            emap[eid] = sk.add_spline([P(q) for q in e["pts"]], e.get("closed", False), c)
            for k in ("poles", "weights"):
                if k in e:
                    sk.entities[emap[eid]][k] = list(e[k]) if k == "weights" else e[k]
        elif t == "ellipse":
            emap[eid] = sk.add_ellipse(P(e["c"]), P(e["a"]), e["r"], c)
        elif t == "ellipse_arc":
            p1, p2 = P(e["p1"]), P(e["p2"])
            if orient_flip:
                p1, p2 = p2, p1
            emap[eid] = sk.add_ellipse_arc(P(e["c"]), P(e["a"]), e["r"], p1, p2, c)
        elif t == "image":
            p1, p2 = P(e["p1"]), P(e["p2"])
            emap[eid] = sk.add_image(p1, p2, e["data"], e.get("aspect", 1.0))
        elif t == "text":
            # text keeps reading left to right: it moves and turns with the copy but is never mirrored
            o = np.asarray(S.P(e["p"]), float)
            d = np.asarray(transform(o + np.array([1.0, 0.0])), float) - np.asarray(transform(o), float)
            turn = 0.0 if orient_flip else math.degrees(math.atan2(d[1], d[0]))
            vals = {k: e[k] for k in ("text", "size", "font", "bold", "italic") if k in e}
            emap[eid] = sk.add_text(P(e["p"]), angle=e.get("angle", 0.0) + turn, **vals)
    for old, new in emap.items():                      # (a copy keeps its source's layer, whatever is current)
        lay = S.entities[old].get("layer")
        if lay:
            sk.entities[new]["layer"] = lay
        else:
            sk.entities[new].pop("layer", None)
    if copy_cons:
        allmap = {**pmap, **emap}
        inside = set(ents) | set(pmap)
        for k in list(S.constraints):
            if k["type"] in copy_cons and all(r in inside or r in keep for r in k["refs"]) \
                    and any(r in inside for r in k["refs"]):
                c2 = sk.add_constraint(k["type"], *[allmap.get(r, r) for r in k["refs"]], value=k.get("value"))
                if k.get("expr"):
                    c2["expr"] = k["expr"]
                if k.get("sides"):
                    c2["sides"] = list(k["sides"])          # (an angle's corner, #138)
    return pmap, emap


def copy_for_clipboard(sk: Sketch, ids):
    """What Ctrl+C keeps of a sketch's selected geometry (#145): a snapshot of the sketch, the entities picked, and
    the middle of what they span (the point that follows the mouse when pasted). None if nothing is picked."""
    ents = [i for i in ids if i in sk.entities]
    if not ents:
        return None
    pts = np.array([sk.P(p) for i in ents for p in sk.entity_points(i)], float)
    if not len(pts):
        return None
    mid = (pts.min(axis=0) + pts.max(axis=0)) / 2
    return {"sketch": sk.to_dict(), "ents": ents, "anchor": [float(mid[0]), float(mid[1])]}


def paste(sk: Sketch, clip, at) -> list:
    """Ctrl+V: a copy of the clipboard's geometry in `sk`, its middle at `at` (u, v), with the constraints and
    dimensions between its own pieces (not those tying it to anything else). Returns the new entity ids."""
    src = Sketch.from_dict(clip["sketch"])
    ents = [e for e in clip["ents"] if e in src.entities]
    if not ents:
        return []
    off = np.asarray(at, float) - np.asarray(clip["anchor"], float)
    _pm, emap = _copy(sk, ents, lambda q: np.asarray(q, float) + off, copy_cons=PASTE_CONS, src=src)
    return list(emap.values())


SHAPE_CONS_ROT = ("coincident", "point_on", "parallel", "perpendicular", "equal", "tangent", "concentric", "midpoint", "arc_midpoint")
SHAPE_CONS_LIN = SHAPE_CONS_ROT + ("horizontal", "vertical")
# what a paste keeps between its own pieces: their shape, and their sizes
PASTE_CONS = SHAPE_CONS_LIN + ("distance", "hdistance", "vdistance", "radius", "diameter", "angle")


def mirror(sk: Sketch, ids, axis_line: str):
    """Mirror selected geometry about a line, linked with symmetric constraints."""
    ents = [i for i in _geometry(sk, ids) if i != axis_line]
    ax = sk.entities.get(axis_line)
    if ax is None or ax["type"] != "line":
        raise ValueError("Pick a line to mirror about")
    A, B = sk.P(ax["p1"]), sk.P(ax["p2"])
    d = (B - A) / max(np.linalg.norm(B - A), 1e-12)

    def refl(p):
        v = p - A
        return A + 2 * (v @ d) * d - v

    pts = {p for e in ents for p in sk.entity_points(e)}
    on_axis = {p for p in pts if abs((sk.P(p) - A)[0] * d[1] - (sk.P(p) - A)[1] * d[0]) < 1e-7}
    pmap, emap = _copy(sk, ents, refl, keep=frozenset(on_axis), orient_flip=True)
    for old, new in pmap.items():
        sk.add_constraint("symmetric", old, new, axis_line)
    for old, new in emap.items():
        if sk.entities[new]["type"] == "circle":
            sk.add_constraint("equal", old, new)
    sk.solve()
    return list(emap.values())


def linear_pattern(sk: Sketch, ids, direction, count: int, spacing: float, direction2=None, count2: int = 1,
                   spacing2: float = 0.0, along=None, along2=None):
    """Copies along a direction; with a second direction, a grid (every step one way with every step the other).

    The pattern stays live: a construction line from the first selected item's first point gives the direction
    and the step (its length is dimensioned), and every copied point is held one step further along it by a
    "pattern" constraint. Turn or re-dimension the line — or delete its dimension and dimension between two
    copies instead — and every copy follows; the counts can be changed later (set_pattern_counts).
    along / along2: a sketch line the direction was taken from (the pattern line is kept parallel to it)."""
    ents = _geometry(sk, ids)
    count, count2 = int(count), int(count2)
    if count < 1 or count2 < 1:
        raise ValueError("Count must be at least 1")
    if count * count2 < 2:
        raise ValueError("Count must be at least 2")
    pat = {"source": list(ents), "count": count, "count2": 1}
    line = _pattern_line(sk, ents, direction, spacing, along)
    if direction2 is not None:
        line2 = _pattern_line(sk, ents, direction2, spacing2, along2)
        sk.entities[line2]["pattern_of"] = line
        pat.update(line2=line2, count2=count2)
    sk.entities[line]["pattern"] = pat
    new = _build_pattern(sk, line)
    sk.solve()
    return new


def _pattern_line(sk: Sketch, ents, direction, spacing, along=None):
    """The construction line that drives one direction of a pattern: from the first point of the first item,
    one step long, its length dimensioned."""
    d = np.asarray(direction, float)
    d = d / max(np.linalg.norm(d), 1e-12)
    if abs(float(spacing)) < 1e-9:
        raise ValueError("Spacing can't be zero")
    anchor = sk.entity_points(ents[0])[0]
    line = sk.add_line(anchor, sk.add_point(*(sk.P(anchor) + d * float(spacing))), construction=True)
    sk.add_constraint("distance", line, value=abs(float(spacing)))
    if along in sk.entities and sk.entities[along]["type"] == "line":
        sk.add_constraint("parallel", line, along)
    return line


def pattern_lines(sk: Sketch):
    """{line id: pattern} for every live sketch pattern (keyed by its first construction line; a circular one has
    "kind": "circular")."""
    return {k: e["pattern"] for k, e in sk.entities.items() if e["type"] == "line" and isinstance(e.get("pattern"), dict)}


def _build_pattern(sk: Sketch, line):
    """Make a pattern's copies from its source as it is now, each point tied to its original."""
    pat = sk.entities[line]["pattern"]
    src = [e for e in pat["source"] if e in sk.entities]
    if not src:
        pat["copies"] = []
        return []
    if pat.get("kind") == "circular":
        return _build_circular(sk, line, src)
    line2 = pat.get("line2") if pat.get("line2") in sk.entities else None
    n1, n2 = int(pat.get("count", 1)), int(pat.get("count2", 1)) if line2 else 1

    def step(lid):
        e = sk.entities[lid]
        return sk.P(e["p2"]) - sk.P(e["p1"])
    v1 = step(line)
    v2 = step(line2) if line2 else np.zeros(2)
    lines = [line] + ([line2] if line2 else [])
    new = []
    for j in range(n2):
        for i in range(n1):
            if not (i or j):
                continue
            off = v1 * i + v2 * j
            pmap, emap = _copy(sk, src, lambda p, off=off: p + off)
            for old, cp in pmap.items():
                sk.add_constraint("pattern", old, cp, *lines, value=[i, j])
            for old, cp in emap.items():
                if sk.entities[cp]["type"] in ("circle", "ellipse", "ellipse_arc"):
                    sk.add_constraint("equal", old, cp)        # the radius isn't a point: keep it the same
            new += list(emap.values())
    pat["copies"] = new
    return new


def _build_circular(sk: Sketch, line, src):
    pat = sk.entities[line]["pattern"]
    line2 = pat.get("line2")
    if line2 not in sk.entities:
        pat["copies"] = []
        return []
    th = _pattern_step(sk, line)
    c = sk.P(sk.entities[line]["p1"])
    new = []
    for i in range(1, int(pat.get("count", 1))):
        a = th * i
        R = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
        pmap, emap = _copy(sk, src, lambda p, R=R: c + R @ (p - c))
        for old, cp in pmap.items():
            sk.add_constraint("cpattern", old, cp, line, line2, value=[i])
        for old, cp in emap.items():
            if sk.entities[cp]["type"] in ("circle", "ellipse", "ellipse_arc"):
                sk.add_constraint("equal", old, cp)        # the radius isn't a point: keep it the same
        new += list(emap.values())
    pat["copies"] = new
    return new


def set_pattern_counts(sk: Sketch, line, count=None, count2=None):
    """Change how many copies a live sketch pattern has (1 in a direction drops that direction's copies; a circular
    pattern keeps the angle it spans).
    The old copies are replaced by new ones made from the source as it is now."""
    e = sk.entities.get(line)
    if e is None or not isinstance(e.get("pattern"), dict):
        raise ValueError("That isn't a sketch pattern")
    pat = e["pattern"]
    n1 = int(pat.get("count", 1) if count is None else count)
    n2 = int(pat.get("count2", 1) if count2 is None else count2)
    if n1 < 1 or n2 < 1:
        raise ValueError("Count must be at least 1")
    old = [c for c in pat.get("copies", []) if c in sk.entities]
    if old:
        sk.delete(old)
    if pat.get("kind") == "circular":
        _set_circular_count(sk, line, n1)
    pat.update(count=n1, count2=n2)
    new = _build_pattern(sk, line)
    sk.solve()
    return new


def circular_pattern(sk: Sketch, ids, centre, count: int, total_angle: float = 360.0, centre_point=None):
    """Copies turned about a centre: `count` in all, spread over `total_angle` degrees (360: all the way round,
    evenly; negative: clockwise).

    The pattern stays live, like a linear one: two construction lines run from the centre — the first to the first
    selected item, the second one step further round — with an angle dimension between them, and every copied point
    is held its number of steps round from the point it was copied from by a "cpattern" constraint. Change the angle
    (or move the centre, or the items) and every copy follows; the count can be changed later (set_pattern_counts).
    centre_point: the sketch point at the centre, if one was picked (the pattern then follows it)."""
    ents = _geometry(sk, ids)
    count = int(count)
    if count < 2:
        raise ValueError("Count must be at least 2")
    c = np.asarray(centre, float)
    full = abs(abs(float(total_angle)) - 360) < 1e-9
    step = math.radians(float(total_angle)) / (count if full else count - 1)
    if abs(math.sin(step)) < 1e-9 and math.cos(step) > 0:
        raise ValueError("The copies would all lie on top of each other — use a different angle")
    if centre_point not in sk.points:
        centre_point = next((k for k, q in sk.points.items() if np.linalg.norm(np.asarray(q, float) - c) < 1e-9),
                            None) or sk.add_point(*c)
    c = np.asarray(sk.P(centre_point), float)
    pts = [q for e in ents for q in sk.entity_points(e)]
    anchor = next((q for q in pts if np.linalg.norm(sk.P(q) - c) > 1e-6), None)
    if anchor is None:
        raise ValueError("Pick a centre away from the items to pattern")
    line = sk.add_line(centre_point, anchor, construction=True)
    R = np.array([[math.cos(step), -math.sin(step)], [math.sin(step), math.cos(step)]])
    line2 = sk.add_line(centre_point, sk.add_point(*(c + R @ (sk.P(anchor) - c))), construction=True)
    sk.add_constraint("equal", line, line2)
    sk.add_constraint("angle", line, line2, value=math.degrees(abs(math.atan2(math.sin(step), math.cos(step)))))
    sk.entities[line2]["pattern_of"] = line
    sk.entities[line]["pattern"] = {"kind": "circular", "source": list(ents), "count": count, "full": full,
                                    "line2": line2, "centre": centre_point}
    new = _build_pattern(sk, line)
    sk.solve()
    return new


def _pattern_step(sk: Sketch, line):
    """A circular pattern's step: the signed turn (radians) from its first construction line to its second."""
    pat = sk.entities[line]["pattern"]
    e1, e2 = sk.entities[line], sk.entities[pat["line2"]]
    u = sk.P(e1["p2"]) - sk.P(e1["p1"])
    w = sk.P(e2["p2"]) - sk.P(e2["p1"])
    return math.atan2(u[0] * w[1] - u[1] * w[0], u @ w)


def _set_circular_count(sk: Sketch, line, n):
    """A circular pattern's new count, keeping the angle it spans (all the way round stays all the way round)."""
    pat = sk.entities[line]["pattern"]
    old_n = int(pat.get("count", 2))
    full = bool(pat.get("full"))
    th = _pattern_step(sk, line)
    if n >= 2 and old_n >= 2:
        total = th * (old_n if full else old_n - 1)
        th2 = total / (n if full else n - 1)
        if abs(math.sin(th2)) < 1e-9 and math.cos(th2) > 0:
            raise ValueError("The copies would all lie on top of each other")
        e1, e2 = sk.entities[line], sk.entities[pat["line2"]]
        c = sk.P(e1["p1"])
        u = sk.P(e1["p2"]) - c
        R = np.array([[math.cos(th2), -math.sin(th2)], [math.sin(th2), math.cos(th2)]])
        sk.points[e2["p2"]] = list(map(float, c + R @ u))
        for k in sk.constraints:
            if k["type"] == "angle" and set(k["refs"]) == {line, pat["line2"]}:
                k["value"] = math.degrees(abs(math.atan2(math.sin(th2), math.cos(th2))))
                k.pop("expr", None)


def extent_along(sk: Sketch, ids, d):
    d = np.asarray(d, float) / max(np.linalg.norm(d), 1e-12)
    vals = []
    for eid in ids:
        if eid in sk.entities:
            vals += [float(p @ d) for p in sk.polyline(eid, 24)]
    return (max(vals) - min(vals)) if vals else 0.0
