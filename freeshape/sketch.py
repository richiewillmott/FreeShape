"""2D sketch model and geometric constraint solver.

Geometry:
  points    id -> [x, y]
  entities  id -> line   {p1, p2}
                  circle {c, r}
                  arc    {c, p1, p2}   counter-clockwise from p1 to p2
                  point  {p}
                  spline {pts: [point ids], closed}   smooth curve through its points
                         (poles: True = the points are control points; weights: one each, for a conic)
                  ellipse {c, a, r}   centre, a point at the end of the major axis, minor radius
                  ellipse_arc {c, a, r, p1, p2}   part of that ellipse, anticlockwise from p1 to p2
                  image  {p1, p2, data, aspect}   a picture to trace over: bottom-left and bottom-right corners,
                         a base64 PNG, height / width. Never part of a region.
                  text   {p, text, size, font, bold, italic, angle}   p = bottom-left of the text
  Every entity may carry "construction": True (ignored when building regions).

Constraints are dicts with a "type" and entity/point references. Dimensions are
constraints with a "value". The solver is a damped Gauss-Newton on a
minimum-norm step, so under-constrained geometry moves as little as possible
(which is what makes dragging and editing dimensions feel natural); when that
step can't improve (redundant constraints), it takes Levenberg-Marquardt steps.
Radii are solved in a form that keeps them positive (see _get_x)."""
from __future__ import annotations

import copy
import itertools
import math

import numpy as np

ORIGIN = "origin"


def _finite_value(v) -> bool:
    """A constraint's value (a number, or [x, y] for fix) holds only finite numbers. Non-numbers pass."""
    if isinstance(v, (list, tuple)):
        return all(_finite_value(x) for x in v)
    if isinstance(v, (int, float)):
        return math.isfinite(v)
    return True

# Constraint types that carry an editable value (i.e. dimensions)
PATTERN_HOLD = 200.0     # how much harder a pattern's originals are to move than other points (Sketch.solve) …
PATTERN_HOLD_STILL = 1e4  # … and when nothing is being dragged (a dimension or count changed): they stay put
DIMENSIONS = {"distance", "hdistance", "vdistance", "radius", "diameter", "angle"}

POINT_KEYS = ("p1", "p2", "c", "p", "a")       # entity keys that hold one point id (splines: "pts")

CONSTRAINT_LABELS = {
    "coincident": "Coincident", "point_on": "Coincident", "horizontal": "Horizontal",
    "vertical": "Vertical", "parallel": "Parallel", "perpendicular": "Perpendicular",
    "equal": "Equal", "tangent": "Tangent", "concentric": "Concentric", "midpoint": "Midpoint", "arc_midpoint": "Arc midpoint",
    "fix": "Fix", "symmetric": "Symmetric", "distance": "Distance", "hdistance": "Horizontal distance",
    "vdistance": "Vertical distance", "radius": "Radius", "diameter": "Diameter", "angle": "Angle",
    "normal": "Normal", "pattern": "Pattern", "cpattern": "Circular pattern",
}


class Sketch:
    def __init__(self):
        self.points: dict[str, list] = {ORIGIN: [0.0, 0.0]}
        self.entities: dict[str, dict] = {}
        self.constraints: list[dict] = []
        self._n = itertools.count(1)
        self.status = {}          # results of the last solve (for colouring)

    # ------------------------------------------------------------------ ids / serialisation
    def _id(self, prefix):
        while True:
            i = f"{prefix}{next(self._n)}"
            if i not in self.points and i not in self.entities and not any(c.get("id") == i for c in self.constraints):
                return i

    def to_dict(self):
        return {"points": copy.deepcopy(self.points), "entities": copy.deepcopy(self.entities),
                "constraints": copy.deepcopy(self.constraints)}

    def helper_ids(self) -> set:
        """Construction lines that only hold the sketch together — the diagonal of a centre rectangle, copies of
        part edges made by snapping — which are shown while editing the sketch but not in the 3D view."""
        out = {k for k, e in self.entities.items() if e.get("helper")}
        used = set()
        for e in self.entities.values():
            if e["type"] == "line" and not e.get("construction"):
                used |= {e["p1"], e["p2"]}
        for c in self.constraints:
            if c["type"] == "midpoint" and len(c.get("refs", [])) > 1:
                e = self.entities.get(c["refs"][1])
                if e and e["type"] == "line" and e.get("construction") and e["p1"] in used and e["p2"] in used:
                    out.add(c["refs"][1])      # a centre rectangle's diagonal (older files have no "helper" flag)
        return out

    @staticmethod
    def from_dict(d) -> "Sketch":
        s = Sketch()
        s.points = copy.deepcopy(d.get("points", {}))
        s.points.setdefault(ORIGIN, [0.0, 0.0])
        s.entities = copy.deepcopy(d.get("entities", {}))
        s.constraints = copy.deepcopy(d.get("constraints", []))
        nums = [int("".join(ch for ch in k if ch.isdigit()) or 0)
                for k in list(s.points) + list(s.entities) + [c.get("id", "") for c in s.constraints]]
        s._n = itertools.count(max(nums + [0]) + 1)
        return s

    def copy(self) -> "Sketch":
        return Sketch.from_dict(self.to_dict())

    # ------------------------------------------------------------------ creation
    def add_point(self, x, y) -> str:
        pid = self._id("p")
        self.points[pid] = [float(x), float(y)]
        return pid

    def add_line(self, a, b, construction=False) -> str:
        eid = self._id("l")
        self.entities[eid] = {"type": "line", "p1": a, "p2": b, "construction": construction}
        return eid

    def add_circle(self, c, r, construction=False) -> str:
        eid = self._id("c")
        self.entities[eid] = {"type": "circle", "c": c, "r": float(r), "construction": construction}
        return eid

    def add_arc(self, c, p1, p2, construction=False) -> str:
        eid = self._id("a")
        self.entities[eid] = {"type": "arc", "c": c, "p1": p1, "p2": p2, "construction": construction}
        return eid

    def add_spline(self, pts, closed=False, construction=False) -> str:
        eid = self._id("s")
        self.entities[eid] = {"type": "spline", "pts": list(pts), "closed": bool(closed),
                              "construction": construction}
        return eid

    def add_ellipse(self, c, a, r, construction=False) -> str:
        """Ellipse centred on point c, major axis out to point a, minor radius r."""
        eid = self._id("e")
        self.entities[eid] = {"type": "ellipse", "c": c, "a": a, "r": float(r), "construction": construction}
        return eid

    def add_ellipse_arc(self, c, a, r, p1, p2, construction=False) -> str:
        """Part of the ellipse (centre c, major axis out to a, minor radius r), anticlockwise from p1 to p2."""
        eid = self._id("e")
        self.entities[eid] = {"type": "ellipse_arc", "c": c, "a": a, "r": float(r), "p1": p1, "p2": p2,
                              "construction": construction}
        return eid

    def add_image(self, p1, p2, data: str, aspect: float) -> str:
        """A picture to trace over, its bottom edge from point p1 to p2; data is a base64 PNG."""
        eid = self._id("im")
        self.entities[eid] = {"type": "image", "p1": p1, "p2": p2, "data": data, "aspect": float(aspect),
                              "construction": True}
        return eid

    def add_text(self, p, text, size=10.0, font="Arial", bold=False, italic=False, angle=0.0, expr=None) -> str:
        """Text with its bottom-left at point p; size is the font size (mm), angle in degrees. expr: a text
        expression ("PN-" + #part) worked out from the variables on every rebuild; `text` is its last value."""
        eid = self._id("t")
        self.entities[eid] = {"type": "text", "p": p, "text": str(text), "size": float(size), "font": font,
                              "bold": bool(bold), "italic": bool(italic), "angle": float(angle),
                              "construction": False}
        if expr:
            self.entities[eid]["expr"] = str(expr)
        return eid

    def add_point_entity(self, p) -> str:
        eid = self._id("pt")
        self.entities[eid] = {"type": "point", "p": p, "construction": True}
        return eid

    def add_constraint(self, ctype, *refs, value=None) -> dict:
        c = {"id": self._id("k"), "type": ctype, "refs": list(refs)}
        if value is not None:
            c["value"] = [float(v) for v in value] if isinstance(value, (list, tuple)) else float(value)
        self.constraints.append(c)
        return c

    def entity_points(self, eid) -> list[str]:
        e = self.entities[eid]
        return [e[k] for k in POINT_KEYS if k in e] + list(e.get("pts", ()))

    def delete(self, ids):
        """Delete entities, points or constraints (and anything that depends on them)."""
        ids = set(ids)
        cons_ids = {c["id"] for c in self.constraints if c["id"] in ids}
        ent_ids = {i for i in ids if i in self.entities}
        pt_ids = {i for i in ids if i in self.points and i != ORIGIN}
        for eid, e in list(self.entities.items()):
            if any(p in pt_ids for p in self.entity_points(eid)):
                ent_ids.add(eid)
        for eid in ent_ids:
            self.entities.pop(eid, None)
        # remove now-orphaned points
        used = {ORIGIN}
        for eid in self.entities:
            used.update(self.entity_points(eid))
        for pid in list(self.points):
            if pid not in used:
                pt_ids.add(pid)
                self.points.pop(pid)
        gone = ent_ids | pt_ids | cons_ids
        self.constraints = [c for c in self.constraints
                            if c["id"] not in gone and not any(r in gone for r in c["refs"])]

    def curves_at(self, pid) -> list:
        """The curves (not point entities) that use point pid: as an end, a centre or a spline point."""
        return [k for k, e in self.entities.items() if e["type"] != "point" and pid in self.entity_points(k)]

    def release_point(self, pid) -> bool:
        """Delete on a curve's end or centre point (#170, #168), as in Onshape: the curves stay. The constraints on
        the point go, and where several curves meet there they come apart — each keeps its end where it is, on a
        point of its own. True if anything changed."""
        if pid == ORIGIN or pid not in self.points:
            return False
        users = self.curves_at(pid)
        if not users:
            return False
        before = len(self.constraints)
        self.constraints = [c for c in self.constraints if pid not in c.get("refs", ())]
        changed = len(self.constraints) != before
        at = list(self.points[pid])
        for eid in users[1:]:                     # the first curve keeps the point; the others get their own
            e = self.entities[eid]
            q = self.add_point(*at)
            for k in POINT_KEYS:
                if e.get(k) == pid:
                    e[k] = q
            if "pts" in e:
                e["pts"] = [q if x == pid else x for x in e["pts"]]
            changed = True
        return changed

    def merge_points(self, keep, drop):
        """Replace point `drop` with `keep` everywhere (used when snapping endpoints together)."""
        if keep == drop or drop == ORIGIN:
            return
        for e in self.entities.values():
            for k in POINT_KEYS:
                if e.get(k) == drop:
                    e[k] = keep
            if "pts" in e:
                e["pts"] = [keep if q == drop else q for q in e["pts"]]
        for c in self.constraints:
            c["refs"] = [keep if r == drop else r for r in c["refs"]]
        self.points.pop(drop, None)
        # drop now-degenerate constraints
        self.constraints = [c for c in self.constraints
                            if not (c["type"] == "coincident" and c["refs"][0] == c["refs"][1])]

    # ------------------------------------------------------------------ geometry queries
    def P(self, pid):
        return np.array(self.points[pid], float)

    def angle_corner(self, l1, l2, pos):
        """For an angle dimension between lines l1 and l2 placed at `pos` (u, v): ((s1, s2), degrees) — which way
        along each line (+1: from its p1 to p2, -1: back) bounds the corner `pos` is in, and that corner's angle
        (#138, as Onshape). None if the lines are parallel."""
        e1, e2 = self.entities[l1], self.entities[l2]
        a1, a2 = self.P(e1["p1"]), self.P(e2["p1"])
        d1, d2 = self.P(e1["p2"]) - a1, self.P(e2["p2"]) - a2
        n1, n2 = float(np.linalg.norm(d1)), float(np.linalg.norm(d2))
        if n1 < 1e-12 or n2 < 1e-12:
            return None
        d1, d2 = d1 / n1, d2 / n2
        den = d1[0] * d2[1] - d1[1] * d2[0]
        if abs(den) < 1e-9:
            return None
        w = a2 - a1
        t = (w[0] * d2[1] - w[1] * d2[0]) / den
        X = a1 + t * d1                                  # where the lines (as drawn on and on) cross
        v = np.asarray(pos, float) - X
        best = None
        for s1 in (1, -1):
            for s2 in (1, -1):
                u1, u2 = s1 * d1, s2 * d2
                det = u1[0] * u2[1] - u1[1] * u2[0]
                a = (v[0] * u2[1] - v[1] * u2[0]) / det       # v = a·u1 + b·u2: inside the corner when both >= 0
                b = (u1[0] * v[1] - u1[1] * v[0]) / det
                score = min(a, b)
                if best is None or score > best[0]:
                    best = (score, (s1, s2), u1, u2)
        _sc, sides, u1, u2 = best
        cr = u1[0] * u2[1] - u1[1] * u2[0]
        return sides, math.degrees(math.atan2(abs(cr), float(u1 @ u2)))

    def angle_vertex(self, l1, l2):
        """Where lines l1 and l2, drawn on and on, cross (u, v); None if they are parallel."""
        e1, e2 = self.entities[l1], self.entities[l2]
        a1, a2 = self.P(e1["p1"]), self.P(e2["p1"])
        d1, d2 = self.P(e1["p2"]) - a1, self.P(e2["p2"]) - a2
        den = d1[0] * d2[1] - d1[1] * d2[0]
        if abs(den) < 1e-12 * max(1.0, float(np.linalg.norm(d1) * np.linalg.norm(d2))):
            return None
        w = a2 - a1
        return a1 + (w[0] * d2[1] - w[1] * d2[0]) / den * d1

    def radius(self, eid):
        e = self.entities[eid]
        if e["type"] in ("circle", "ellipse", "ellipse_arc"):
            return e["r"]
        if e["type"] == "arc":
            return float(np.linalg.norm(self.P(e["p1"]) - self.P(e["c"])))
        return 0.0

    def arc_angles(self, eid):
        e = self.entities[eid]
        c = self.P(e["c"])
        a1 = math.atan2(*(self.P(e["p1"]) - c)[::-1])
        a2 = math.atan2(*(self.P(e["p2"]) - c)[::-1])
        while a2 <= a1 + 1e-9:
            a2 += 2 * math.pi
        return a1, a2

    def polyline(self, eid, n=48) -> np.ndarray:
        """Points to draw an entity, in sketch coordinates."""
        e = self.entities[eid]
        t = e["type"]
        if t == "line":
            return np.array([self.P(e["p1"]), self.P(e["p2"])])
        if t == "circle":
            c = self.P(e["c"])
            a = np.linspace(0, 2 * math.pi, n + 1)
            return c + e["r"] * np.c_[np.cos(a), np.sin(a)]
        if t == "arc":
            c = self.P(e["c"])
            r = self.radius(eid)
            a1, a2 = self.arc_angles(eid)
            a = np.linspace(a1, a2, max(8, int(n * (a2 - a1) / (2 * math.pi)) + 2))
            return c + r * np.c_[np.cos(a), np.sin(a)]
        if t == "point":
            return np.array([self.P(e["p"])])
        if t == "spline":
            from . import kernel as K
            return K.spline_sample([self.points[q] for q in e["pts"]], e.get("closed", False), max(n, 64),
                                   e.get("poles", False), e.get("weights"))
        if t == "ellipse_arc":
            c, ax, r = self.ellipse_axes(eid)
            t1, t2 = self.ellipse_arc_params(eid)
            a = np.linspace(t1, t2, max(16, int(max(n, 64) * (t2 - t1) / (2 * math.pi)) + 2))
            return c + np.outer(np.cos(a), ax) + np.outer(np.sin(a), r * np.array([-ax[1], ax[0]]) /
                                                          (np.linalg.norm(ax) + 1e-12))
        if t == "image":
            return self.image_box(eid)
        if t == "ellipse":
            c, ax, r = self.ellipse_axes(eid)
            a = np.linspace(0, 2 * math.pi, max(n, 64) + 1)
            return c + np.outer(np.cos(a), ax) + np.outer(np.sin(a), r * np.array([-ax[1], ax[0]]) /
                                                          (np.linalg.norm(ax) + 1e-12))
        if t == "text":                 # the box around the text (its outlines: polylines())
            return self.text_box(eid)
        return np.zeros((0, 2))

    def polylines(self, eid, n=48) -> list:
        """Every outline of an entity, in sketch coordinates: one for most curves, one per glyph outline for
        text."""
        e = self.entities[eid]
        if e["type"] == "text":
            from . import kernel as K
            return [self._text_place(e, loop) for loop in K.text_outlines(*self._text_key(e))]
        return [self.polyline(eid, n)]

    def ellipse_axes(self, eid):
        """(centre, major-axis vector, minor radius) of an ellipse."""
        e = self.entities[eid]
        c = self.P(e["c"])
        return c, self.P(e["a"]) - c, float(e["r"])

    @staticmethod
    def ellipse_param(c, ax, r, p) -> float:
        """The parameter angle t of point p on the ellipse c + cos t·ax + sin t·r·n (n: ax turned a quarter)."""
        A = float(np.linalg.norm(ax)) + 1e-12
        u = np.asarray(ax, float) / A
        w = np.asarray(p, float) - np.asarray(c, float)
        x, y = w @ u, w[0] * -u[1] + w[1] * u[0]
        return math.atan2(y / (abs(r) + 1e-12), x / A)

    def ellipse_arc_params(self, eid):
        """(t1, t2) of an ellipse arc, t2 > t1."""
        e = self.entities[eid]
        c, ax, r = self.ellipse_axes(eid)
        t1 = self.ellipse_param(c, ax, r, self.P(e["p1"]))
        t2 = self.ellipse_param(c, ax, r, self.P(e["p2"]))
        while t2 <= t1 + 1e-9:
            t2 += 2 * math.pi
        return t1, t2

    def image_box(self, eid):
        """The picture's corners (closed): bottom-left, bottom-right, top-right, top-left, bottom-left."""
        e = self.entities[eid]
        a, b = self.P(e["p1"]), self.P(e["p2"])
        w = b - a
        up = np.array([-w[1], w[0]]) * float(e.get("aspect", 1.0))
        return np.array([a, b, b + up, a + up, a])

    @staticmethod
    def _text_key(e):
        return (e.get("text", ""), e.get("font", "Arial"), float(e.get("size", 10.0)),
                bool(e.get("bold")), bool(e.get("italic")))

    def _text_place(self, e, pts):
        """Text outlines are made at the origin; move / turn them to where the text sits."""
        a = math.radians(e.get("angle", 0.0))
        R = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
        return np.asarray(pts, float) @ R.T + self.P(e["p"])

    def text_box(self, eid):
        e = self.entities[eid]
        from . import kernel as K
        lo, hi = K.text_extent(*self._text_key(e))
        box = np.array([[lo[0], lo[1]], [hi[0], lo[1]], [hi[0], hi[1]], [lo[0], hi[1]], [lo[0], lo[1]]])
        return self._text_place(e, box)

    def curves(self) -> list[dict]:
        """Non-construction geometry in the format kernel.sketch_regions expects."""
        out = []
        for eid, e in self.entities.items():
            if e.get("construction"):
                continue
            if e["type"] == "line":
                out.append({"type": "line", "p1": self.points[e["p1"]], "p2": self.points[e["p2"]]})
            elif e["type"] == "circle":
                out.append({"type": "circle", "c": self.points[e["c"]], "r": e["r"]})
            elif e["type"] == "arc":
                c = self.P(e["c"])
                r = self.radius(eid)
                a1, a2 = self.arc_angles(eid)
                am = (a1 + a2) / 2
                out.append({"type": "arc", "p1": self.points[e["p1"]],
                            "pm": (c + r * np.array([math.cos(am), math.sin(am)])).tolist(),
                            "p2": (c + r * np.array([math.cos(a2), math.sin(a2)])).tolist()})
            elif e["type"] == "spline":
                out.append({"type": "spline", "pts": [self.points[q] for q in e["pts"]],
                            "closed": bool(e.get("closed")), "poles": bool(e.get("poles")),
                            "weights": e.get("weights")})
            elif e["type"] == "ellipse_arc":
                c, ax, r = self.ellipse_axes(eid)
                t1, t2 = self.ellipse_arc_params(eid)
                out.append({"type": "ellipse_arc", "c": c.tolist(), "major": ax.tolist(), "r": r, "t1": t1, "t2": t2})
            elif e["type"] == "ellipse":
                c, ax, r = self.ellipse_axes(eid)
                out.append({"type": "ellipse", "c": c.tolist(), "major": ax.tolist(), "r": r})
            elif e["type"] == "text":
                out.append({"type": "text", "key": list(self._text_key(e)), "p": self.points[e["p"]],
                            "angle": float(e.get("angle", 0.0))})
        return out

    def lines(self):
        """All lines (including construction) as (eid, p0, p1) — used for revolve axes."""
        return [(eid, self.P(e["p1"]), self.P(e["p2"])) for eid, e in self.entities.items() if e["type"] == "line"]

    # ------------------------------------------------------------------ solver
    def _layout(self):
        """Map each free scalar to a column in the variable vector."""
        idx = {}
        n = 0
        for pid in self.points:
            if pid == ORIGIN:
                continue
            idx[(pid, 0)] = n
            idx[(pid, 1)] = n + 1
            n += 2
        for eid, e in self.entities.items():
            if e["type"] in ("circle", "ellipse", "ellipse_arc"):
                idx[(eid, "r")] = n
                n += 1
        return idx, n

    # A radius is solved for as x, with r = r0 * exp(x / r0) and r0 its value when the solve starts (x = 0 then):
    # a radius can't reach zero or go negative (a circle dragged "through" another stays a circle, and the solve
    # reports the tangency it can't keep), and near the start dr/dx = 1, so steps share movement out as before.
    _R_MIN = 1e-6

    @staticmethod
    def _r_of(x, r0):
        return r0 * math.exp(min(max(x / r0, -700.0), 50.0))

    def _get_x(self, idx, n):
        x = np.zeros(n)
        self._r0 = {}
        for (k, j), i in idx.items():
            if j == "r":
                r = self.entities[k]["r"]
                self._r0[k] = max(abs(float(r)), self._R_MIN) if math.isfinite(r) else float("nan")
                x[i] = 0.0 if math.isfinite(r) else float("nan")
            else:
                x[i] = self.points[k][j]
        return x

    def _set_x(self, idx, x):
        for (k, j), i in idx.items():
            if j == "r":
                self.entities[k]["r"] = float(self._r_of(x[i], self._r0[k]))
            else:
                self.points[k][j] = float(x[i])

    def _equations(self):
        """Yield (constraint_id, residual_fn, var_keys). residual_fn(get) -> list of floats."""
        eqs = []
        ents = self.entities

        def pt(get, p):
            return np.array([get((p, 0)), get((p, 1))])

        def rad(get, eid):
            e = ents[eid]
            if e["type"] in ("circle", "ellipse", "ellipse_arc"):
                r0 = (getattr(self, "_r0", None) or {}).get(eid)
                return get((eid, "r")) if r0 is None else self._r_of(get((eid, "r")), r0)
            return float(np.linalg.norm(pt(get, e["p1"]) - pt(get, e["c"])))

        def pkeys(*pids):
            return [(p, j) for p in pids for j in (0, 1)]

        def ekeys(eid):
            e = ents[eid]
            ks = pkeys(*([e[k] for k in POINT_KEYS if k in e] + list(e.get("pts", ()))))
            if e["type"] in ("circle", "ellipse", "ellipse_arc"):
                ks.append((eid, "r"))
            return ks

        def line_dir(get, eid):
            e = ents[eid]
            return pt(get, e["p2"]) - pt(get, e["p1"])

        # every line's length now (the start of the solve), floored at a millionth of the sketch's size so a
        # zero-length line can't divide by zero
        pts = np.asarray([v for v in self.points.values()], float).reshape(-1, 2)
        floor = 1e-6 * max(1.0, float(np.ptp(pts, axis=0).max()) if len(pts) > 1 else 1.0)
        len0 = {}
        for eid, e in ents.items():
            if e["type"] == "line" and e.get("p1") in self.points and e.get("p2") in self.points:
                d = np.asarray(self.points[e["p2"]], float) - np.asarray(self.points[e["p1"]], float)
                len0[eid] = max(float(np.hypot(*d)), floor) if np.all(np.isfinite(d)) else 0.0

        # implicit arc constraint: both endpoints on the same radius
        for eid, e in ents.items():
            if e["type"] == "arc":
                def f(get, e=e):
                    c = pt(get, e["c"])
                    return [np.linalg.norm(pt(get, e["p1"]) - c) - np.linalg.norm(pt(get, e["p2"]) - c)]
                eqs.append((None, f, pkeys(e["c"], e["p1"], e["p2"])))
            elif e["type"] == "ellipse_arc":        # implicit: both ends on the ellipse
                for k in ("p1", "p2"):
                    f, keys = self._make_eq("point_on", [e[k], eid], 0.0, pt, rad, line_dir, pkeys, ekeys, ents)
                    eqs.append((None, f, keys))

        for c in self.constraints:
            if c.get("driven"):
                continue                 # a driven (reference) dimension only shows a size: it holds nothing (#131)
            t, R = c["type"], c["refs"]
            v = c.get("value", 0.0)
            try:
                f, keys = self._make_eq(t, R, v, pt, rad, line_dir, pkeys, ekeys, ents, len0, c.get("sides"))
            except (KeyError, IndexError):
                continue
            if f is not None:
                eqs.append((c["id"], f, keys))
        return eqs

    @staticmethod
    def _make_eq(t, R, v, pt, rad, line_dir, pkeys, ekeys, ents, len0=None, sides=None):
        def typ(i):
            return ents[R[i]]["type"] if R[i] in ents else "pointref"

        if t == "coincident":
            a, b = R
            return (lambda g: list(pt(g, a) - pt(g, b))), pkeys(a, b)
        if t == "point_on":
            p, e = R
            if typ(1) == "line":
                l1, l2 = ents[e]["p1"], ents[e]["p2"]

                def f(g):
                    d = pt(g, l2) - pt(g, l1)
                    L = np.linalg.norm(d) + 1e-12
                    w = pt(g, p) - pt(g, l1)
                    return [(d[0] * w[1] - d[1] * w[0]) / L]
                return f, pkeys(p) + ekeys(e)
            if typ(1) in ("circle", "arc"):
                cc = ents[e]["c"]
                return (lambda g: [np.linalg.norm(pt(g, p) - pt(g, cc)) - rad(g, e)]), pkeys(p) + ekeys(e)
            if typ(1) in ("ellipse", "ellipse_arc"):
                cc, aa = ents[e]["c"], ents[e]["a"]

                def f(g):                   # (x/a)^2 + (y/b)^2 = 1 in the ellipse's own axes, scaled to mm
                    c0 = pt(g, cc)
                    ax = pt(g, aa) - c0
                    A = np.linalg.norm(ax) + 1e-12
                    u = ax / A
                    w = pt(g, p) - c0
                    x, y = w @ u, w[0] * -u[1] + w[1] * u[0]
                    B = abs(rad(g, e)) + 1e-12
                    return [(math.sqrt((x / A) ** 2 + (y / B) ** 2) - 1.0) * min(A, B)]
                return f, pkeys(p) + ekeys(e)
            return None, []
        if t in ("horizontal", "vertical"):
            j = 1 if t == "horizontal" else 0
            if len(R) == 1:
                a, b = ents[R[0]]["p1"], ents[R[0]]["p2"]
            else:
                a, b = R
            return (lambda g: [pt(g, a)[j] - pt(g, b)[j]]), pkeys(a, b)
        if t in ("parallel", "perpendicular"):
            l1, l2 = R

            # Divided by the lines' lengths when the solve started, not their lengths now: still 0 exactly when the
            # lines are parallel (perpendicular) and about sin (cos) of the angle near the start, but stretching a
            # line no longer makes it look nearly met. (Divided by the current lengths, a solve that couldn't
            # converge slid points off to kilometres away, where every such constraint looks almost met.)
            n = ((len0 or {}).get(l1, 0.0) * (len0 or {}).get(l2, 0.0)) or None

            def f(g, n0=n):
                d1 = line_dir(g, l1)
                d2 = line_dir(g, l2)
                n = n0 if n0 else (np.linalg.norm(d1) * np.linalg.norm(d2)) + 1e-12
                if t == "parallel":
                    return [(d1[0] * d2[1] - d1[1] * d2[0]) / n]
                return [(d1 @ d2) / n]
            return f, ekeys(l1) + ekeys(l2)
        if t == "equal":
            a, b = R
            if typ(0) == "line" and typ(1) == "line":
                return (lambda g: [np.linalg.norm(line_dir(g, a)) - np.linalg.norm(line_dir(g, b))]), ekeys(a) + ekeys(b)
            return (lambda g: [rad(g, a) - rad(g, b)]), ekeys(a) + ekeys(b)
        if t == "concentric":
            a, b = R
            ca = ents[a]["c"] if a in ents else a
            cb = ents[b]["c"] if b in ents else b
            return (lambda g: list(pt(g, ca) - pt(g, cb))), pkeys(ca, cb)
        if t == "normal":
            # a line at right angles to a curve where they meet (Onshape's Normal). A circle or arc: the line runs
            # through its centre. An ellipse: the line lies along the ellipse's normal at `foot`, the line's end
            # on (or nearest) the ellipse.
            l, e = R[0], R[1]
            l1, l2 = ents[l]["p1"], ents[l]["p2"]
            if ents[e]["type"] in ("circle", "arc"):
                cc = ents[e]["c"]

                def f(g):
                    d = pt(g, l2) - pt(g, l1)
                    w = pt(g, cc) - pt(g, l1)
                    return [(d[0] * w[1] - d[1] * w[0]) / (np.linalg.norm(d) + 1e-12)]
                return f, ekeys(l) + pkeys(cc)
            foot = R[2] if len(R) > 2 else l1
            cc, aa = ents[e]["c"], ents[e]["a"]

            def f(g):
                c0 = pt(g, cc)
                ax = pt(g, aa) - c0
                A = np.linalg.norm(ax) + 1e-12
                u = ax / A
                vv = np.array([-u[1], u[0]])
                B = abs(rad(g, e)) + 1e-12
                w = pt(g, foot) - c0
                grad = u * ((w @ u) / A ** 2) + vv * ((w @ vv) / B ** 2)       # the ellipse's normal there
                d = pt(g, l2) - pt(g, l1)
                return [(d[0] * grad[1] - d[1] * grad[0]) / ((np.linalg.norm(d) * np.linalg.norm(grad)) + 1e-12)]
            return f, ekeys(l) + ekeys(e)
        if t == "normal_at":
            # arc/circle `a` meets line `l` at point `p` at right angles to the radius (i.e. tangent there).
            # Pins the tangent point first-order, so filleted corners solve as fully defined.
            a, l, p = R
            cc = ents[a]["c"]
            l1, l2 = ents[l]["p1"], ents[l]["p2"]

            def f(g):
                d = pt(g, l2) - pt(g, l1)
                return [float((pt(g, p) - pt(g, cc)) @ d) / (np.linalg.norm(d) + 1e-12)]
            return f, pkeys(p, cc, l1, l2)
        if t == "midpoint":
            p, l = R
            a, b = ents[l]["p1"], ents[l]["p2"]
            return (lambda g: list(pt(g, p) - (pt(g, a) + pt(g, b)) / 2)), pkeys(p, a, b)
        if t == "arc_midpoint" and typ(1) == "arc":
            p, l = R
            a, b, c = (ents[l][k] for k in ("p1", "p2", "c"))

            def f(g):
                center = pt(g, c)
                u, w = pt(g, a) - center, pt(g, b) - center
                start = math.atan2(u[1], u[0])
                sweep = (math.atan2(w[1], w[0]) - start) % (2 * math.pi)
                t0 = start + sweep / 2
                q = center + np.linalg.norm(u) * np.array([math.cos(t0), math.sin(t0)])
                return list(pt(g, p) - q)
            return f, pkeys(p, a, b, c)
        if t == "tangent":
            a, b = R
            if typ(0) != "line" and typ(1) == "line":
                a, b = b, a
            if ents[a]["type"] == "line":      # (after the swap: the circle picked first was quietly ignored, #167)
                l1, l2 = ents[a]["p1"], ents[a]["p2"]
                cc = ents[b]["c"]

                def f(g):
                    d = pt(g, l2) - pt(g, l1)
                    L = np.linalg.norm(d) + 1e-12
                    w = pt(g, cc) - pt(g, l1)
                    return [abs(d[0] * w[1] - d[1] * w[0]) / L - rad(g, b)]
                return f, ekeys(a) + ekeys(b)
            ca, cb = ents[a]["c"], ents[b]["c"]
            internal = v < 0  # stored sign chooses internal/external tangency

            def f(g):
                dd = np.linalg.norm(pt(g, ca) - pt(g, cb))
                return [dd - (abs(rad(g, a) - rad(g, b)) if internal else rad(g, a) + rad(g, b))]
            return f, ekeys(a) + ekeys(b)
        if t == "symmetric":
            a, b, l = R
            l1, l2 = ents[l]["p1"], ents[l]["p2"]

            def f(g):
                d = pt(g, l2) - pt(g, l1)
                L = np.linalg.norm(d) + 1e-12
                m = (pt(g, a) + pt(g, b)) / 2 - pt(g, l1)
                w = pt(g, b) - pt(g, a)
                return [(d[0] * m[1] - d[1] * m[0]) / L, (w @ d) / L]
            return f, pkeys(a, b, l1, l2)
        if t == "pattern":
            # a pattern copy's point sits i steps along the pattern's direction line (and j along its second one)
            # from the point it was copied from: refs (point, copy, line[, line2]), value [i, j]
            a, b, l1 = R[0], R[1], R[2]
            e1 = ents[l1]
            e2 = ents[R[3]] if len(R) > 3 else None
            i, j = (v[0], v[1]) if isinstance(v, (list, tuple)) else (v, 0)

            def f(g):
                off = i * (pt(g, e1["p2"]) - pt(g, e1["p1"]))
                if e2 is not None:
                    off = off + j * (pt(g, e2["p2"]) - pt(g, e2["p1"]))
                return list(pt(g, b) - pt(g, a) - off)
            keys = pkeys(a, b, e1["p1"], e1["p2"]) + (pkeys(e2["p1"], e2["p2"]) if e2 is not None else [])
            return f, keys
        if t == "cpattern":
            # a circular pattern copy's point is its original turned i steps about the pattern's centre; a step is
            # the turn from the pattern's first construction line to its second (both from the centre): refs
            # (point, copy, line, line2), value i
            a, b, l1, l2 = R[0], R[1], R[2], R[3]
            e1, e2 = ents[l1], ents[l2]
            i = float(v[0] if isinstance(v, (list, tuple)) else v)

            def f(g):
                c = pt(g, e1["p1"])
                u, w = pt(g, e1["p2"]) - c, pt(g, e2["p2"]) - pt(g, e2["p1"])
                th = i * math.atan2(u[0] * w[1] - u[1] * w[0], u @ w)
                q = pt(g, a) - c
                cs, sn = math.cos(th), math.sin(th)
                return list(pt(g, b) - c - np.array([cs * q[0] - sn * q[1], sn * q[0] + cs * q[1]]))
            keys = pkeys(a, b, e1["p1"], e1["p2"], e2["p1"], e2["p2"])
            return f, keys
        if t == "fix":
            p = R[0]
            x0, y0 = v if isinstance(v, (list, tuple)) else (0, 0)
            return (lambda g: [pt(g, p)[0] - x0, pt(g, p)[1] - y0]), pkeys(p)
        if t in ("distance", "hdistance", "vdistance"):
            if len(R) == 1:      # line length
                a, b = ents[R[0]]["p1"], ents[R[0]]["p2"]
                R = [a, b]
            a, b = R
            if a in ents and ents[a]["type"] == "line":
                a, b = b, a
            if b in ents and ents[b]["type"] == "line":   # point-to-line distance
                l1, l2 = ents[b]["p1"], ents[b]["p2"]

                def f(g):
                    d = pt(g, l2) - pt(g, l1)
                    L = np.linalg.norm(d) + 1e-12
                    w = pt(g, a) - pt(g, l1)
                    return [abs(d[0] * w[1] - d[1] * w[0]) / L - v]
                return f, pkeys(a, l1, l2)
            if a in ents:
                a = ents[a].get("c", ents[a].get("p"))
            if b in ents:
                b = ents[b].get("c", ents[b].get("p"))
            if t == "hdistance":
                return (lambda g: [abs(pt(g, a)[0] - pt(g, b)[0]) - v]), pkeys(a, b)
            if t == "vdistance":
                return (lambda g: [abs(pt(g, a)[1] - pt(g, b)[1]) - v]), pkeys(a, b)
            return (lambda g: [np.linalg.norm(pt(g, a) - pt(g, b)) - v]), pkeys(a, b)
        if t in ("radius", "diameter"):
            e = R[0]
            k = 1.0 if t == "radius" else 2.0
            return (lambda g: [k * rad(g, e) - v]), ekeys(e)
        if t == "angle":
            l1, l2 = R
            th = math.radians(v)
            # which way along each line the angle is measured (#138: the corner the dimension was placed in);
            # without "sides" (older files, patterns) each line's own direction, as before
            s1, s2 = (float(sides[0]), float(sides[1])) if isinstance(sides, (list, tuple)) and len(sides) == 2 \
                else (1.0, 1.0)

            def f(g):
                d1 = s1 * line_dir(g, l1)
                d2 = s2 * line_dir(g, l2)
                n = (np.linalg.norm(d1) * np.linalg.norm(d2)) + 1e-12
                cr = (d1[0] * d2[1] - d1[1] * d2[0]) / n
                dt = (d1 @ d2) / n
                # unsigned angle between the lines (0..180)
                return [math.atan2(abs(cr), dt) - th]
            return f, ekeys(l1) + ekeys(l2)
        return None, []

    def solve(self, weights: dict | None = None, iters=60, tol=1e-9, ignore=None) -> bool:
        """Solve all constraints in place (see _solve_all), then bring each dimension's label along with what it
        measures (#152)."""
        for c in self.constraints:                       # a label placed since the last solve: where it is now
            if c.get("pos") and "at" not in c:
                a = self._dim_anchor(c)
                if a is not None:
                    c["at"] = a
        try:
            return self._solve_all(weights, iters, tol, ignore)
        finally:
            self.update_driven()
            self.follow_labels()

    def measure(self, c):
        """What a dimension measures in the sketch as it is now (the value a driving one would hold): mm, or degrees
        for an angle. None if it can't be worked out."""
        probe = dict(c, value=0.0, driven=False)
        saved = self.constraints
        self.constraints = [probe]
        try:
            eqs = self._equations()
            idx, n = self._layout()
            x = self._get_x(idx, n)
        except (KeyError, IndexError, TypeError, ValueError):
            return None
        finally:
            self.constraints = saved
        get = lambda k: 0.0 if k[0] == ORIGIN else x[idx[k]]
        for cid, f, _keys in eqs:
            if cid == c.get("id"):
                try:
                    r = float(np.atleast_1d(f(get))[0])
                except (KeyError, IndexError, TypeError, ValueError):
                    return None
                if not math.isfinite(r):
                    return None
                return math.degrees(r) if c["type"] == "angle" else r
        return None

    def update_driven(self):
        """Driven (reference) dimensions show what the geometry measures now (#131)."""
        for c in self.constraints:
            if c.get("driven") and c.get("type") in DIMENSIONS:
                v = self.measure(c)
                if v is not None:
                    c["value"] = float(v)

    def _dim_anchor(self, c):
        """Where a dimension's shape is, to carry its label along: [x, y] (the middle of what it measures), or
        [x, y, r] for a radius / diameter (its circle's centre and size). None if it can't be worked out."""
        try:
            R = c.get("refs") or []
            if c["type"] in ("radius", "diameter"):
                e = self.entities[R[0]]
                C = self.P(e["c"])
                return [float(C[0]), float(C[1]), float(self.radius(R[0]))]
            if c["type"] not in DIMENSIONS:
                return None
            pts = []
            for r in R:
                if r in self.points:
                    pts.append(self.P(r))
                else:
                    e = self.entities[r]
                    if "c" in e:
                        pts.append(self.P(e["c"]))
                    elif "p1" in e and "p2" in e:
                        pts.append((self.P(e["p1"]) + self.P(e["p2"])) / 2)
                    elif "p" in e:
                        pts.append(self.P(e["p"]))
            if not pts:
                return None
            m = np.mean(pts, axis=0)
            return [float(m[0]), float(m[1])]
        except (KeyError, IndexError, TypeError, ValueError):
            return None

    def follow_labels(self):
        """Move each placed dimension label by as much as its shape moved since it was last put right (its "at"):
        a radius or diameter label keeps its side of the circle and its gap from the edge, others move with the
        middle of what they measure."""
        for c in self.constraints:
            if not c.get("pos"):
                continue
            new = self._dim_anchor(c)
            old = c.get("at")
            if new is None:
                continue
            try:
                pos = np.array(c["pos"], float)
                if old is not None and len(old) == len(new):
                    o, n = np.array(old[:2], float), np.array(new[:2], float)
                    if len(new) == 3:
                        r0, r1 = float(old[2]), float(new[2])
                        v = pos - o
                        d = float(np.linalg.norm(v))
                        if d >= r0 and d > 1e-12:
                            pos = n + v / d * (d - r0 + r1)        # same side, same gap outside the edge
                        else:
                            pos = n + v * (r1 / r0 if r0 > 1e-12 else 1.0)   # inside: in step with the size
                    else:
                        pos = pos + (n - o)
                    if np.all(np.isfinite(pos)):
                        c["pos"] = [float(pos[0]), float(pos[1])]
            except (TypeError, ValueError):
                continue
            c["at"] = new

    def _solve_all(self, weights: dict | None = None, iters=60, tol=1e-9, ignore=None) -> bool:
        """Solve all constraints in place. `weights` raises the cost of moving specific
        variables (e.g. the point being dragged). Returns True if every constraint is met.
        `ignore`: ids of constraints to leave out of the solve (ones that already can't be met, so a drag elsewhere
        isn't spoiled by them); they are still checked afterwards and reported in status["bad"] if not met."""
        pats = [c for c in self.constraints if c["type"] in ("pattern", "cpattern") and len(c["refs"]) >= 3]
        if not pats:
            return self._solve(weights, iters, tol, ignore)
        # a sketch pattern: the plain solve first — it handles drags (of the original, a copy or a pattern line)
        # with every copy pulling its weight, so the pattern moves as a whole
        start = self._snapshot()
        if self._solve(weights, iters, tol, ignore):
            return True
        first = (self._snapshot(), self.status)
        # it didn't meet everything — typically a big new spacing or angle, which a solve that moves every copy at
        # once can't follow: solve again from where it started without the copies (so the pattern's construction
        # lines move, not the originals), put every copy where its pattern now says, then solve the lot
        self._restore(start)
        copies = {c["refs"][1] for c in pats}
        copy_ents = {k for k in self.entities if (pts := self.entity_points(k)) and all(q in copies for q in pts)}
        skip = {c["id"] for c in self.constraints
                if c["type"] in ("pattern", "cpattern") or any(r in copies or r in copy_ents for r in c["refs"])}
        self._solve(weights, iters, tol, set(ignore or ()) | skip)
        self._place_copies(pats)
        if self._solve(weights, iters, tol, ignore):
            return True
        if len(self.status.get("bad", ())) > len(first[1].get("bad", ())):
            self._restore(first[0])                      # (the first try met more: keep that)
            self.status = first[1]
        return False

    def _snapshot(self):
        return ({k: list(v) for k, v in self.points.items()},
                {k: e["r"] for k, e in self.entities.items() if "r" in e})

    def _restore(self, snap):
        pts, radii = snap
        for k, v in pts.items():
            if k in self.points:
                self.points[k] = list(v)
        for k, r in radii.items():
            if k in self.entities:
                self.entities[k]["r"] = r

    def _place_copies(self, pats):
        """Put each pattern copy's point exactly where its pattern constraint puts it."""
        for c in pats:
            a, b, l1 = c["refs"][0], c["refs"][1], c["refs"][2]
            if a not in self.points or b not in self.points or l1 not in self.entities:
                continue
            v = c.get("value")
            vals = list(v) if isinstance(v, (list, tuple)) else [v or 0]
            e1 = self.entities[l1]
            if c["type"] == "pattern":
                i, j = (vals + [0, 0])[:2]
                off = float(i) * (self.P(e1["p2"]) - self.P(e1["p1"]))
                if len(c["refs"]) > 3 and c["refs"][3] in self.entities:
                    e2 = self.entities[c["refs"][3]]
                    off = off + float(j) * (self.P(e2["p2"]) - self.P(e2["p1"]))
                self.points[b] = [float(x) for x in self.P(a) + off]
            elif len(c["refs"]) > 3 and c["refs"][3] in self.entities:
                e2 = self.entities[c["refs"][3]]
                cc = self.P(e1["p1"])
                u, w = self.P(e1["p2"]) - cc, self.P(e2["p2"]) - self.P(e2["p1"])
                th = float(vals[0]) * math.atan2(u[0] * w[1] - u[1] * w[0], u @ w)
                q = self.P(a) - cc
                cs, sn = math.cos(th), math.sin(th)
                self.points[b] = [float(cc[0] + cs * q[0] - sn * q[1]), float(cc[1] + sn * q[0] + cs * q[1])]

    def _solve(self, weights: dict | None = None, iters=60, tol=1e-9, ignore=None) -> bool:
        idx, n = self._layout()
        if n == 0:
            self.status = {"ok": True, "bad": set(), "free": set(), "dof": 0}
            return True
        eqs = self._equations()
        # a dimension that isn't a finite number (inf / nan from a file or an old expression) can't be solved for:
        # leave it out and report it, rather than letting it poison the whole sketch
        unreadable = {c["id"] for c in self.constraints if not _finite_value(c.get("value", 0.0))}
        if unreadable:
            eqs = [e for e in eqs if e[0] not in unreadable]
        ignore = set(ignore or ()) - {None}
        set_aside = [e for e in eqs if e[0] in ignore]
        if set_aside:
            eqs = [e for e in eqs if e[0] not in ignore]
        x = self._get_x(idx, n)
        if not np.all(np.isfinite(x)):
            self.status = {"ok": False, "bad": set(unreadable), "free": set(), "dof": n}
            return False
        w = np.ones(n)
        # a pattern's originals (and a circular one's centre) hold still when its spacing, angle or count changes:
        # the copies and the pattern's own construction lines move instead (a drag still moves them: its weight is
        # higher)
        hold = PATTERN_HOLD if weights else PATTERN_HOLD_STILL
        for k in self.constraints:
            if k["type"] in ("pattern", "cpattern") and k["refs"]:
                held = [k["refs"][0]]
                if k["type"] == "cpattern" and len(k["refs"]) > 2 and k["refs"][2] in self.entities:
                    held.append(self.entities[k["refs"][2]]["p1"])
                for pid in held:
                    for j in (0, 1):
                        if (pid, j) in idx:
                            w[idx[(pid, j)]] = max(w[idx[(pid, j)]], hold)
        for e in self.entities.values():                  # (and the radii of its circles)
            pat = e.get("pattern")
            if isinstance(pat, dict):
                for src in pat.get("source", ()):
                    if (src, "r") in idx:
                        w[idx[(src, "r")]] = max(w[idx[(src, "r")]], hold)
        if weights:
            for k, val in weights.items():
                if k in idx:
                    w[idx[k]] = val

        def evaluate(x, want_jac):
            rows, J = [], []
            for cid, f, keys in eqs:
                def get(k, x=x):
                    if k[0] == ORIGIN:
                        return 0.0
                    return x[idx[k]]
                r = np.atleast_1d(np.asarray(f(get), float))
                rows.append(r)
                if want_jac:
                    jr = np.zeros((len(r), n))
                    for k in set(keys):
                        if k not in idx:
                            continue
                        i = idx[k]
                        h = 1e-7 * max(1.0, abs(x[i]))
                        xp = x.copy()
                        xp[i] += h

                        def getp(kk, xp=xp):
                            if kk[0] == ORIGIN:
                                return 0.0
                            return xp[idx[kk]]
                        jr[:, i] = (np.atleast_1d(np.asarray(f(getp), float)) - r) / h
                    J.append(jr)
            r = np.concatenate(rows) if rows else np.zeros(0)
            Jm = np.vstack(J) if (want_jac and J) else np.zeros((0, n))
            return r, Jm

        r, J = evaluate(x, True)
        for _ in range(iters):
            err = float(r @ r)
            if err < tol * tol:
                break
            Js = J / w           # weighted minimum-norm step
            step_y, *_ = np.linalg.lstsq(Js, -r, rcond=1e-7)
            step = step_y / w
            lam = 1.0
            improved = False
            if np.all(np.isfinite(step)):
                for _ls in range(12):
                    xn = x + lam * step
                    rn, _ = evaluate(xn, False)
                    if rn @ rn < err:
                        improved = True
                        break
                    lam *= 0.5
            if not improved:
                # Redundant (consistent) constraints make J nearly singular; its tiny singular values blow the
                # Gauss-Newton step up. A damped step, (JᵀJ + μI) dy = -Jᵀr in the weighted variables, stays in
                # proportion; μ grows until a step helps (a large μ is a short step down the gradient).
                g = Js.T @ Js
                rhs = -(Js.T @ r)
                mu = 1e-9 * max(float(np.max(np.diag(g))) if g.size else 1.0, 1e-12)
                for _lm in range(24):
                    try:
                        step_y = np.linalg.solve(g + mu * np.eye(n), rhs)
                    except np.linalg.LinAlgError:
                        mu *= 10.0
                        continue
                    xn = x + step_y / w
                    rn, _ = evaluate(xn, False)
                    if np.all(np.isfinite(rn)) and rn @ rn < err:
                        improved = True
                        break
                    mu *= 10.0
            if not improved:
                break
            x = xn
            r, J = evaluate(x, True)

        self._set_x(idx, x)
        # ---- diagnostics: which constraints fail, which variables remain free
        bad = set()
        pos = 0
        for cid, f, keys in eqs:
            k = len(np.atleast_1d(f(lambda kk: 0.0 if kk[0] == ORIGIN else x[idx[kk]])))
            if cid and np.any(np.abs(r[pos:pos + k]) > 1e-6):
                bad.add(cid)
            pos += k
        bad |= unreadable
        for cid, f, keys in set_aside:          # left out of the solve, but still say whether they're met
            if np.any(np.abs(np.atleast_1d(f(lambda kk: 0.0 if kk[0] == ORIGIN else x[idx[kk]]))) > 1e-6):
                bad.add(cid)
        # a circle that the solve shrank to (almost) nothing to meet its constraints has gone: regions skip it, so
        # say so rather than report success — its constraints are what can't be met with a real circle
        if self._r0:
            pts = [v for v in self.points.values()]
            size = max(1.0, float(np.ptp(np.asarray(pts, float), axis=0).max())) if len(pts) > 1 else 1.0
            tiny = 1e-6 * size
            for eid, r0 in self._r0.items():
                if self.entities[eid]["r"] < tiny <= r0:
                    bad |= {c["id"] for c in self.constraints if eid in c.get("refs", ())} or {eid}
        free = set()
        dof = n
        if J.size:
            _, s, vt = np.linalg.svd(J, full_matrices=True)
            # (the Jacobian is by finite differences, good to about 1e-7: a constraint that only repeats others leaves
            # a singular value about that size, which must not count as one more fixed freedom — #139)
            rank = int(np.sum(s > 1e-6 * max(1.0, s[0] if len(s) else 1)))
            dof = n - rank
            null = vt[rank:]
            if len(null):
                mag = np.linalg.norm(null, axis=0)
                for (kk, j), i in idx.items():
                    if mag[i] > 1e-6:
                        free.add(kk)
        else:
            free = {k for (k, _) in idx}
        self.status = {"ok": not bad, "bad": bad, "free": free, "dof": dof}
        return not bad

    def is_entity_free(self, eid) -> bool:
        free = self.status.get("free", set())
        if eid in free:
            return True
        return any(p in free for p in self.entity_points(eid))
