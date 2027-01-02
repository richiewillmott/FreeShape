"""2D drawings, like Onshape's Drawing tab.

A drawing shows a part (or a whole Part Studio, or an assembly) on a sheet of paper:

* views worked out from the 3D model with hidden-line removal — a base view, views projected from it
  (first-angle / ISO or third-angle / ANSI), and isometric views; visible edges thick, hidden edges dashed,
  centre marks on holes,
* dimensions that measure the model (lengths, horizontal / vertical / aligned distances, point-to-line
  distances, diameters and radii) and follow it when the part changes,
* notes, a border with grid zones, and a title block,
* export to DXF (opens in AutoCAD) and PDF.

Everything on the sheet is built once into a list of simple paper-space items (lines, arcs, polylines, filled
triangles and text, in millimetres from the sheet's bottom-left corner). The screen, the PDF and the DXF all draw
that same list, so what you export is exactly what you see.

Views keep their model in the source's own coordinates; a view maps model point P to paper as
    paper = o + scale * (P · right, P · up)
where o is the paper position of the model origin. Dimension ends are stored as 3D model points (a vertex, or a
circle's centre / radius) and re-found on the current model each time, so they stay attached after edits.
"""
from __future__ import annotations

import base64
import bisect
import copy
import json
import math
import os
import time
import uuid

import numpy as np

from . import kernel as K

FILE_FORMAT = "freeshape-drawing"
FILE_VERSION = 1

SHEETS = {"A4": (297.0, 210.0), "A3": (420.0, 297.0), "A2": (594.0, 420.0), "A1": (841.0, 594.0),
          "A0": (1189.0, 841.0),
          "A0x2": (1189.0, 1682.0), "A0x3": (1189.0, 2523.0),
          "A1x3": (841.0, 1783.0), "A1x4": (841.0, 2378.0),
          "A2x3": (594.0, 1261.0), "A2x4": (594.0, 1682.0), "A2x5": (594.0, 2102.0),
          "A3x3": (420.0, 891.0), "A3x4": (420.0, 1189.0), "A3x5": (420.0, 1486.0),
          "A3x6": (420.0, 1783.0), "A3x7": (420.0, 2080.0),
          "A4x3": (297.0, 630.0), "A4x4": (297.0, 841.0), "A4x5": (297.0, 1051.0),
          "A4x6": (297.0, 1261.0), "A4x7": (297.0, 1471.0)}
SCALES = [10.0, 5.0, 2.0, 1.0, 0.5, 0.2, 0.1, 0.05, 0.02, 0.01]
DIRECTIONS = {
    # name: (direction from the part towards the viewer, up)
    "Front": ((0, -1, 0), (0, 0, 1)),
    "Back": ((0, 1, 0), (0, 0, 1)),
    "Top": ((0, 0, 1), (0, 1, 0)),
    "Bottom": ((0, 0, -1), (0, -1, 0)),
    "Right": ((1, 0, 0), (0, 0, 1)),
    "Left": ((-1, 0, 0), (0, 0, 1)),
    "Isometric": ((1, -1, 1), (0, 0, 1)),
}
MARGIN = 10.0              # border inset from the sheet edge
TB_W, TB_H = 180.0, 36.0   # title block
TEXT_H = 3.5               # dimension / note text height (mm on paper), ISO 129
BALLOON_R = 4.5            # balloon circle radius (mm on paper)
ARROW_L, ARROW_W = 3.0, 0.9
GAP = 1.0                  # gap between a part and its extension line
OVERSHOOT = 2.0            # extension lines run past the dimension line by this much

TITLE_FIELDS = [("title", "Title"), ("number", "Drawing number"), ("rev", "Revision"), ("drawn", "Drawn by"),
                ("date", "Date"), ("company", "Company"), ("material", "Material"),
                ("tolerance", "General tolerances"), ("sheet", "Sheet")]


def _ray_hits(o, d, T):
    """Distance along the ray (o, d) to the nearest of the triangles T (n, 3, 3), or None (Möller–Trumbore)."""
    if not len(T):
        return None
    o, d = np.asarray(o, float), np.asarray(d, float)
    e1, e2 = T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]
    pv = np.cross(d, e2)
    det = np.einsum("ij,ij->i", e1, pv)
    ok = np.abs(det) > 1e-14
    inv = np.where(ok, 1.0 / np.where(ok, det, 1.0), 0.0)
    tv = o - T[:, 0]
    uu = np.einsum("ij,ij->i", tv, pv) * inv
    qv = np.cross(tv, e1)
    vv = (qv @ d) * inv
    t = np.einsum("ij,ij->i", e2, qv) * inv
    hit = ok & (uu >= -1e-9) & (vv >= -1e-9) & (uu + vv <= 1 + 1e-9) & (t > 1e-9)
    return float(t[hit].min()) if hit.any() else None


def _curve_points(c):
    """A view curve as a list of 2D points (arcs sampled finely)."""
    if c[0] == "line":
        return [np.asarray(c[1], float), np.asarray(c[2], float)]
    if c[0] == "circle":
        n = max(12, int(abs(c[4] - c[3]) / (2 * math.pi) * 96))
        ts = np.linspace(c[3], c[4], n + 1)
        return list(np.stack([c[1][0] + c[2] * np.cos(ts), c[1][1] + c[2] * np.sin(ts)], axis=1))
    return [np.asarray(q, float) for q in c[1]]


def _clip_to_circle(pts, c, r):
    """The parts of a polyline that lie inside a circle (for detail views)."""
    out, cur = [], []
    c = np.asarray(c, float)

    def inside(q):
        return float(np.linalg.norm(q - c)) <= r + 1e-12

    def cross_at(a, b):
        d = b - a
        f = a - c
        A, B, C = d @ d, 2 * f @ d, f @ f - r * r
        disc = B * B - 4 * A * C
        if A < 1e-24 or disc < 0:
            return []
        sq = math.sqrt(disc)
        return sorted(t for t in ((-B - sq) / (2 * A), (-B + sq) / (2 * A)) if 0 <= t <= 1)
    for i in range(len(pts) - 1):
        a, b = np.asarray(pts[i], float), np.asarray(pts[i + 1], float)
        ts = cross_at(a, b)
        ia = inside(a)
        if ia and not cur:
            cur = [a]
        state = ia
        for t in ts:
            q = a + (b - a) * t
            if state:
                cur.append(q)
                out.append(cur)
                cur = []
            else:
                cur = [q]
            state = not state
        if state:
            cur.append(b)
    if len(cur) >= 2:
        out.append(cur)
    return [p for p in out if len(p) >= 2]


def scale_label(s):
    if s >= 1:
        return f"{s:g}:1"
    return f"1:{1 / s:g}"


def fmt_value(v, dp=None):
    if dp is None:
        txt = f"{v:.2f}".rstrip("0").rstrip(".")
    else:
        txt = f"{v:.{int(dp)}f}"
    return "0" if txt in ("-0", "") else txt


def _unit(v):
    v = np.asarray(v, float)
    n = np.linalg.norm(v)
    return v / n if n > 1e-12 else v


class DrawingDoc:
    kind = "drawing"

    def __init__(self):
        self.uid = uuid.uuid4().hex
        self.name = "Drawing 1"
        self.path = None
        self.dirty = False
        self.listeners = []
        self.resolver = None                 # callable(source) -> TopoDS shape (set by the main window)
        self.bom_resolver = None             # callable(source) -> [{"name", "qty", "mass", "shapes"}] (parts list)
        self.bom: list[dict] = []            # parts list rows: {"item", "name", "qty", "mass"} (saved in the file)
        self._bom_shapes: list = []          # each row's shapes, placed as in the model
        self.source = None                   # what the drawing shows (see the main window's resolver)
        self.sheet = {"size": "A3", "portrait": False, "scale": 1.0, "projection": "first"}
        self.title = {"title": "", "number": "", "rev": "A", "drawn": "", "date": time.strftime("%d/%m/%Y"),
                      "company": "", "material": "", "tolerance": "ISO 2768-m", "sheet": "1/1"}
        self.views: list[dict] = []
        self.annots: list[dict] = []
        self.sketches: list[dict] = []     # 2D sketches drawn on the sheet: {"id", "pos": [x, y] (paper mm), "sketch"}
        from .document import Document as _Doc
        self.layers: list[dict] = [_Doc._layer0()]   # sheet-sketch layers (the views' own print layers are LAYER_STYLE)
        self.current_layer: str = "0"                # layer new sheet geometry goes to
        self.shape = None
        self.error = None
        self._fallback = None                # the shape saved in the file (used if the source can't be found)
        self._undo: list[str] = []
        self._redo: list[str] = []
        self._counter = 0
        self._items = None                   # cached paper-space items
        self.version = 0                     # bumps whenever the picture changes
        self.hlr_async = None                # callable(doc, view): work out the exact view in the background
        self._saved_views = None             # exact views stored in the file (used if the model is unchanged)
        # attributes some generic window code looks at
        from .features import ModelState
        self.features = []
        self.hidden_parts = set()
        self.hidden_features = set()
        self.state = ModelState()

    # ------------------------------------------------------------------ ids, undo
    def new_id(self, prefix):
        self._counter += 1
        used = ({v["id"] for v in self.views} | {a["id"] for a in self.annots}
                | {s["id"] for s in getattr(self, "sketches", [])})
        while f"{prefix}{self._counter}" in used:
            self._counter += 1
        return f"{prefix}{self._counter}"

    def view(self, vid):
        return next((v for v in self.views if v["id"] == vid), None)

    def annot(self, aid):
        return next((a for a in self.annots if a["id"] == aid), None)

    def sketch(self, sid):
        return next((s for s in getattr(self, "sketches", []) if s["id"] == sid), None)

    # ------------------------------------------------------------------ sheet-sketch layers (same table shape as a Part Studio's)
    def layer(self, name):
        return next((l for l in getattr(self, "layers", []) if l["name"] == name), None)

    def entity_layer_name(self, ent):
        name = ent.get("layer") if isinstance(ent, dict) else None
        return name if name and self.layer(name) is not None else "0"

    def add_layer(self, name=None, color="", linetype="Continuous", width=0.0, visible=True, locked=False):
        from .document import Document as _Doc
        if linetype not in _Doc.LAYERTYPES:
            raise ValueError(f"Unknown line type {linetype!r}")
        if name is None:
            n = 1
            while self.layer(f"Layer {n}") is not None:
                n += 1
            name = f"Layer {n}"
        name = str(name).strip()
        if not name:
            raise ValueError("A layer needs a name")
        if self.layer(name) is not None:
            raise ValueError(f"A layer named {name!r} already exists")
        entry = {"name": name, "color": str(color or ""), "visible": bool(visible), "locked": bool(locked),
                 "linetype": linetype, "width": float(width or 0.0)}
        self.layers.append(entry)
        return entry

    def _sketch_dicts(self):
        for s in getattr(self, "sketches", []):
            if isinstance(s.get("sketch"), dict):
                yield s["sketch"]

    def rename_layer(self, old, new):
        if old == "0":
            raise ValueError("Layer 0 can't be renamed")
        lay = self.layer(old)
        if lay is None:
            raise ValueError(f"There's no layer {old!r}")
        new = str(new).strip()
        if not new or self.layer(new) is not None:
            raise ValueError(f"A layer named {new!r} already exists" if new else "A layer needs a name")
        lay["name"] = new
        if self.current_layer == old:
            self.current_layer = new
        for skd in self._sketch_dicts():
            for e in skd.get("entities", {}).values():
                if isinstance(e, dict) and e.get("layer") == old:
                    e["layer"] = new

    def delete_layer(self, name):
        if name == "0":
            raise ValueError("Layer 0 can't be deleted")
        lay = self.layer(name)
        if lay is None:
            raise ValueError(f"There's no layer {name!r}")
        self.layers.remove(lay)
        if self.current_layer == name:
            self.current_layer = "0"
        for skd in self._sketch_dicts():
            for e in skd.get("entities", {}).values():
                if isinstance(e, dict) and e.get("layer") == name:
                    e.pop("layer", None)

    def is_empty(self):
        return not self.views and not self.annots and not getattr(self, "sketches", [])

    def _snapshot(self):
        return json.dumps({"sheet": self.sheet, "title": self.title, "views": self.views, "annots": self.annots,
                           "sketches": getattr(self, "sketches", []), "source": self.source,
                           "layers": getattr(self, "layers", []),
                           "current_layer": getattr(self, "current_layer", "0")})

    def _restore(self, snap):
        d = json.loads(snap)
        self.sheet, self.title, self.views, self.annots = d["sheet"], d["title"], d["views"], d["annots"]
        self.sketches = d.get("sketches", [])     # (a snapshot from before sheet sketches has none)
        from .document import Document as _Doc
        self.layers = _Doc._normalize_layers(d.get("layers"))
        self.current_layer = d.get("current_layer") if self.layer(d.get("current_layer")) else "0"
        if d.get("source") != self.source:
            self.source = d.get("source")
            self.refresh(notify=False)

    def checkpoint(self):
        self._undo.append(self._snapshot())
        if len(self._undo) > 200:
            self._undo.pop(0)
        self._redo.clear()
        self.dirty = True

    def can_undo(self):
        return bool(self._undo)

    def can_redo(self):
        return bool(self._redo)

    def undo(self):
        if self._undo:
            self._redo.append(self._snapshot())
            self._restore(self._undo.pop())
            self.dirty = True
            self.changed()

    def redo(self):
        if self._redo:
            self._undo.append(self._snapshot())
            self._restore(self._redo.pop())
            self.dirty = True
            self.changed()

    def notify(self):
        for cb in list(self.listeners):
            cb()

    def changed(self, notify=True):
        """Something on the sheet changed: rebuild the picture."""
        self._items = None
        self._by_owner = None
        self.version += 1
        if notify:
            self.notify()

    # ------------------------------------------------------------------ the model being drawn
    def refresh(self, notify=True):
        """Fetch the current model (picking up edits in its Part Studio / Assembly)."""
        old = self.shape
        self.error = None
        shape = None
        if self.source is not None and self.resolver is not None:
            try:
                shape = self.resolver(self.source)
            except Exception as e:
                self.error = str(e)
        if shape is None and self._fallback is not None:
            shape = self._fallback
            if self.error is None and self.resolver is not None and self.source is not None:
                self.error = "Linked model not found — showing the copy saved in this drawing"
            elif self.error:
                self.error += " — showing the copy saved in this drawing"
        if shape is None and old is not None:
            shape = old
        self.shape = shape
        if shape is not old:
            self._snaps = {}
            if shape is not None:
                self._use_saved_views()
                self._reattach()
            self._update_bom()
        self.changed(notify)

    # ------------------------------------------------------------------ parts list (BOM) and balloons
    def _update_bom(self):
        """Refresh the parts list from the model (keeps the saved one if the model can't be reached)."""
        self._bom_meshes = None
        if self.bom_resolver is None or self.source is None:
            return
        try:
            rows = self.bom_resolver(self.source) or []
        except Exception:
            return
        self.bom = [{"item": i + 1, "name": r.get("name", "?"), "qty": int(r.get("qty", 1)),
                     "mass": r.get("mass")} for i, r in enumerate(rows)]
        self._bom_shapes = [list(r.get("shapes", [])) for r in rows]

    def add_bom_table(self, pos=None, checkpoint=True):
        """The parts list, sitting on the title block (or at `pos`, its bottom-right corner on the paper)."""
        if not self.bom:
            raise ValueError("This drawing's model has no parts list (make a drawing of an assembly or of all the "
                             "parts in a Part Studio)")
        for a in self.annots:
            if a["type"] == "bom":
                return a
        W, _H = self.sheet_size()
        a = {"type": "bom", "pos": list(pos) if pos is not None else [W - MARGIN, MARGIN + TB_H]}
        return self.add_annot(a) if checkpoint else self._add_annot_quiet(a)

    def _add_annot_quiet(self, a):
        a["id"] = self.new_id("A")
        self.annots.append(a)
        self.changed()
        return a

    def _meshes(self):
        """Per BOM row, the triangle meshes of its parts (for finding which part is where in a view)."""
        if getattr(self, "_bom_meshes", None) is None:
            out = []
            for shapes in self._bom_shapes:
                tris = []
                for shp in shapes:
                    m = K.tessellate(shp)
                    if len(m.tris):
                        tris.append(m.verts[m.tris].astype(float))
                out.append(np.vstack(tris) if tris else np.zeros((0, 3, 3)))
            self._bom_meshes = out
        return self._bom_meshes

    def _first_hit(self, origin, direction):
        """(row index, point) of the first part a ray meets, or None."""
        best = None
        for ri, T in enumerate(self._meshes()):
            t = _ray_hits(origin, direction, T)
            if t is not None and (best is None or t < best[0]):
                best = (t, ri)
        if best is None:
            return None
        return best[1], np.asarray(origin, float) + np.asarray(direction, float) * best[0]

    def part_at(self, v, xy):
        """Which parts-list row is under paper point xy in view v, and the 3D point there."""
        if not self.bom or not self._bom_shapes:
            return None
        r, u, d = self.axes(v)
        uv = self.from_paper(v, xy)
        lo, hi = self._bbox()
        far = float(np.linalg.norm(hi - lo)) * 2 + 10
        centre = (lo + hi) / 2
        o = r * uv[0] + u * uv[1] + d * (float(centre @ d) + far)
        return self._first_hit(o, -d)

    def _visible_point(self, v, ri):
        """A point on row ri's part that can be seen in view v (so its balloon doesn't point at something
        hidden): of many points spread over the part, the visible one nearest its middle. Falls back to any
        point on it when none is visible."""
        shapes = self._bom_shapes[ri] if ri < len(self._bom_shapes) else []
        if not shapes:
            return None
        _r, _u, d = self.axes(v)
        d = np.asarray(d, float)
        lo, hi = self._bbox()
        far = float(np.linalg.norm(hi - lo)) * 2 + 10
        best = None
        for shp in shapes:                                   # the first copy that shows anywhere will do
            m = K.tessellate(shp)
            if not len(m.tris):
                continue
            tri = m.verts[m.tris].astype(float)
            nrm = np.cross(tri[:, 1] - tri[:, 0], tri[:, 2] - tri[:, 0])
            area = np.linalg.norm(nrm, axis=1)
            facing = (nrm @ d) > 1e-9 * (area + 1e-30)       # triangles turned towards the viewer
            idx = np.nonzero(facing)[0]
            if not len(idx):
                continue
            idx = idx[np.argsort(-area[idx])][:80]
            cands = tri[idx].mean(1)
            mid = self.project(v, cands.mean(0))
            order = np.argsort(np.linalg.norm(self.project(v, cands) - mid, axis=1))
            for q in cands[order]:
                hit = self._first_hit(q + d * far, -d)
                if hit is not None and hit[0] == ri and np.linalg.norm(hit[1] - q) < 1e-6 * far + 1e-6:
                    return q
            if best is None:
                best = cands[order[0]]
        return best

    def add_balloon(self, v, item, anchor, pos, checkpoint=True):
        a = {"type": "balloon", "view": v["id"], "item": int(item), "anchor": [float(x) for x in anchor],
             "pos": [float(x) for x in pos]}
        return self.add_annot(a) if checkpoint else self._add_annot_quiet(a)

    def auto_balloons(self, v):
        """A balloon for every parts-list row seen in view v that doesn't have one there yet, fanned out round
        the view. Returns how many were added."""
        if not self.bom:
            raise ValueError("This drawing's model has no parts list")
        have = {a["item"] for a in self.annots if a["type"] == "balloon" and a.get("view") == v["id"]}
        x0, y0, x1, y1 = self.view_box(v)
        C = np.array([(x0 + x1) / 2, (y0 + y1) / 2])
        placed = [np.asarray(a["pos"], float) for a in self.annots if a["type"] == "balloon"]
        todo = []
        for ri, row in enumerate(self.bom):
            if row["item"] in have:
                continue
            q = self._visible_point(v, ri)
            if q is not None:
                todo.append((row["item"], q))
        if not todo:
            return 0
        self.checkpoint()
        for item, q in todo:
            A = self.to_paper(v, self.project(v, q))
            d = A - C
            ang = math.atan2(d[1], d[0]) if np.linalg.norm(d) > 1e-6 else math.pi / 4
            for k in range(36):                              # turn round until it is clear of the other balloons
                a = ang + (k // 2 + 1) * 0.17 * (1 if k % 2 else -1) if k else ang
                dirv = np.array([math.cos(a), math.sin(a)])
                ts = [t for t in ((x0 - C[0]) / dirv[0] if dirv[0] < -1e-9 else None,
                                  (x1 - C[0]) / dirv[0] if dirv[0] > 1e-9 else None,
                                  (y0 - C[1]) / dirv[1] if dirv[1] < -1e-9 else None,
                                  (y1 - C[1]) / dirv[1] if dirv[1] > 1e-9 else None) if t is not None]
                P = C + dirv * (min(ts) + 12.0)
                if all(np.linalg.norm(P - o) > 2 * BALLOON_R + 2 for o in placed):
                    break
            placed.append(P)
            self.annots.append({"id": self.new_id("A"), "type": "balloon", "view": v["id"], "item": item,
                                "anchor": [float(x) for x in q], "pos": [float(x) for x in P]})
        self.changed()
        return len(todo)

    def _bom_items(self, out, a):
        """The parts list: a table with ITEM / PART / QTY (and MASS when known), its bottom-right corner at pos."""
        rows = self.bom
        show_mass = any(r.get("mass") for r in rows)
        h = 7.0
        name_w = max([len(str(r["name"])) for r in rows] + [10]) * TEXT_H * 0.62 + 6
        cols = [("ITEM", 14.0, "center"), ("PART", min(max(name_w, 50.0), 140.0), "left"), ("QTY", 14.0, "center")]
        if show_mass:
            cols.append(("MASS (g)", 24.0, "right"))
        W = sum(c[1] for c in cols)
        x1, y0 = a["pos"]
        x0 = x1 - W
        n = len(rows) + 1
        y1 = y0 + n * h
        owner = a["id"]
        L = lambda p, q, lay="BOM": out.append(("line", lay, owner, p, q))       # noqa: E731
        L((x0, y0), (x1, y0), "BOM_THICK")
        L((x0, y1), (x1, y1), "BOM_THICK")
        L((x0, y0), (x0, y1), "BOM_THICK")
        L((x1, y0), (x1, y1), "BOM_THICK")
        L((x0, y1 - h), (x1, y1 - h), "BOM_THICK")
        for k in range(1, n - 1):
            L((x0, y0 + k * h), (x1, y0 + k * h))
        x = x0
        for _c, w, _al in cols[:-1]:
            x += w
            L((x, y0), (x, y1))

        def cell(ci, row_from_top, text):
            cx0 = x0 + sum(c[1] for c in cols[:ci])
            w, al = cols[ci][1], cols[ci][2]
            yb = y1 - (row_from_top + 1) * h
            px = cx0 + w / 2 if al == "center" else (cx0 + 2 if al == "left" else cx0 + w - 2)
            out.append(("text", "NOTE", owner, (px, yb + h / 2), str(text), TEXT_H * 0.9, 0.0, al, "middle"))
        for ci, (title, _w, _al) in enumerate(cols):
            cell(ci, 0, title)
        for k, r in enumerate(rows):
            cell(0, k + 1, r["item"])
            cell(1, k + 1, r["name"])
            cell(2, k + 1, r["qty"])
            if show_mass:
                cell(3, k + 1, fmt_value(r["mass"], 1) if r.get("mass") else "")

    def _balloon_items(self, out, a):
        v = self.view(a.get("view"))
        if v is None:
            return
        P = np.asarray(a["pos"], float)
        A = self.to_paper(v, self.project(v, a["anchor"]))
        owner = a["id"]
        out.append(("circle", "BALLOON", owner, tuple(P), BALLOON_R))
        out.append(("text", "NOTE", owner, tuple(P), str(a["item"]), TEXT_H, 0.0, "center", "middle"))
        d = A - P
        L = float(np.linalg.norm(d))
        if L > BALLOON_R + 0.5:
            u = d / L
            out.append(("line", "BALLOON", owner, tuple(P + u * BALLOON_R), tuple(A)))
            s = 0.7                                          # a dot where the leader touches the part
            out.append(("tri", "BALLOON", owner, (A[0] - s, A[1]), (A[0], A[1] + s), (A[0] + s, A[1])))
            out.append(("tri", "BALLOON", owner, (A[0] - s, A[1]), (A[0], A[1] - s), (A[0] + s, A[1])))

    def source_label(self):
        s = self.source or {}
        if s.get("kind") == "assembly":
            return f"Assembly “{s.get('name', '?')}”"
        if s.get("kind") == "studio":
            what = s.get("part_name") if s.get("part") not in (None, "*") else "all parts"
            if s.get("flat"):
                what += " (flat pattern)"
            return f"{s.get('studio_name', 'Part Studio')} · {what}"
        return "Blank drawing (no model)"

    # ------------------------------------------------------------------ sheet geometry
    def sheet_size(self):
        if self.sheet.get("size") == "custom":
            w = float(self.sheet.get("custom_w", 297.0))
            h = float(self.sheet.get("custom_h", 210.0))
        else:
            w, h = SHEETS.get(self.sheet.get("size", "A3"), SHEETS["A3"])
        return (h, w) if self.sheet.get("portrait") else (w, h)

    def view_scale(self, v):
        return float(v.get("scale") or self.sheet.get("scale") or 1.0)

    def axes(self, v):
        return K.view_axes(v["d"], v["up"])

    def project(self, v, P):
        """3D model point(s) -> 2D view coordinates (model units)."""
        r, u, _d = self.axes(v)
        P = np.asarray(P, float)
        return np.stack([P @ r, P @ u], axis=-1)

    def to_paper(self, v, uv):
        return np.asarray(v["o"], float) + self.view_scale(v) * np.asarray(uv, float)

    def from_paper(self, v, xy):
        return (np.asarray(xy, float) - np.asarray(v["o"], float)) / self.view_scale(v)

    def model_extent(self, d, up):
        """2D bounds (model units) of the model seen from direction d (from its bounding box corners)."""
        if self.shape is None:
            return np.zeros(2), np.zeros(2)
        lo, hi = self._bbox()
        corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
        r, u, _ = K.view_axes(d, up)
        uv = np.stack([corners @ r, corners @ u], axis=-1)
        return uv.min(axis=0), uv.max(axis=0)

    def view_shape(self, v):
        """What a view shows: the model, or for a section view the model with the part in front of the cut
        removed, and in any view with the material inside its broken-out sections removed down to their depth
        planes (all cached until the model, the cut or a breakout changes). A detail view shows what its
        parent shows. A breakout that can't be built on the model as it now is is skipped (the whole view)."""
        if self.shape is None:
            return None
        if v.get("type") == "detail":
            p = self.view(v.get("parent"))
            return self.view_shape(p) if p is not None else self.shape
        bo = v.get("breakouts") or []
        sec = v.get("type") == "section" and v.get("cut")
        if not sec and not bo:
            return self.shape
        key = (id(self.shape), json.dumps(v["cut"], sort_keys=True) if sec else None,
               tuple(v["d"]) if sec else None, json.dumps(bo, sort_keys=True))
        cache = self.__dict__.setdefault("_cut_cache", {})
        hit = cache.get(v["id"])
        if hit is not None and hit[0] == key and hit[2] is self.shape:
            return hit[1]
        try:
            if sec and (v["cut"].get("path") or []):
                shp = K.section_cut_path(self.shape, v["cut"]["path"], v["cut"]["pd"], v["d"])
            else:
                shp = K.section_cut(self.shape, v["cut"]["p0"], v["d"]) if sec else self.shape
        except Exception:
            shp = self.shape
        for b in bo:
            try:
                shp = self._apply_breakout(shp, v, b)
            except Exception as ex:
                self.__dict__.setdefault("_bo_errors", {})[f"{v['id']}:{b['id']}"] = str(ex)
        cache[v["id"]] = (key, shp, self.shape)
        return shp

    def curves(self, v):
        """The view's edges. Exact straight away for simple parts; for complex ones (with a window to do the
        work in the background) a quick mesh-based picture first, replaced when the exact one is ready."""
        empty = {"visible": [], "hidden": [], "tangent": []}
        shp = self.view_shape(v)
        if shp is None:
            return empty
        try:
            ex = K.hlr_cached(shp, v["d"], v["up"])
            if ex is None:
                if self.hlr_async is not None and not K.hlr_is_quick(shp):
                    self.hlr_async(self, v)
                    ex = K.hlr_project(shp, v["d"], v["up"], fast=True)
                else:
                    ex = K.hlr_project(shp, v["d"], v["up"])
        except Exception:
            return empty
        return self._breakout_filter(v, ex)

    def _breakout_filter(self, v, res):
        """Drop HLR pieces that lie on a breakout contour: those are the walls of the removed material (and the
        cut face's outline), replaced by the thin wavy boundary. Cached on the unfiltered curves' identity."""
        ev = self.view(v.get("parent")) if v.get("type") == "detail" else v
        bo = (ev or {}).get("breakouts") or []
        if not bo or ev is None:
            return res
        key = (id(res), json.dumps(bo, sort_keys=True))
        cache = self.__dict__.setdefault("_bo_curve_cache", {})
        hit = cache.get(key)
        if hit is not None and hit[0] is res:
            return hit[1]
        polys = [np.asarray(self.breakout_uv_points(b), float) for b in bo]
        tol = 0.05

        def on_contour(q):
            q = np.asarray(q, float)
            for P in polys:
                if not len(P):
                    continue
                A, B = P, np.roll(P, -1, axis=0)
                AB = B - A
                t = np.clip(((q - A) * AB).sum(axis=1) / np.maximum((AB * AB).sum(axis=1), 1e-18), 0, 1)
                if float(np.min(np.linalg.norm(A + AB * t[:, None] - q, axis=1))) <= tol:
                    return True
            return False

        out = {}
        for layer, lst in res.items():
            kept = []
            for c in lst:
                if c[0] == "line":
                    mid = (np.asarray(c[1], float) + np.asarray(c[2], float)) / 2
                    if on_contour(c[1]) and on_contour(c[2]) and on_contour(mid):
                        continue
                    kept.append(c)
                elif c[0] == "poly":
                    pts = list(c[1])
                    for p, q in zip(pts, pts[1:]):
                        m = (np.asarray(p, float) + np.asarray(q, float)) / 2
                        if on_contour(p) and on_contour(q) and on_contour(m):
                            continue
                        kept.append(("line", p, q))
                elif c[0] == "circle":
                    cen = np.asarray(c[1], float)
                    a0, a1 = float(c[3]), float(c[4])
                    sam = [cen + float(c[2]) * np.array([math.cos(t), math.sin(t)])
                           for t in np.linspace(a0, a1, 17)]
                    if all(on_contour(q) for q in sam):
                        continue
                    kept.append(c)
                else:
                    kept.append(c)
            out[layer] = kept
        cache[key] = (res, out)
        return out

    def exact_ready(self):
        return self.shape is None or all(K.hlr_cached(self.view_shape(v), v["d"], v["up"]) is not None
                                         for v in self.views)

    def view_box(self, v):
        """Paper rectangle (x0, y0, x1, y1) around a view."""
        if v.get("type") == "detail" and v.get("detail"):
            c, r = np.asarray(v["detail"]["c"], float), float(v["detail"]["r"])
            a, b = self.to_paper(v, c - r), self.to_paper(v, c + r)
            return (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))
        lo, hi = self.model_extent(v["d"], v["up"])
        a, b = self.to_paper(v, lo), self.to_paper(v, hi)
        return (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]))

    def drawing_area(self):
        """Inside the border, above the title block band."""
        W, H = self.sheet_size()
        return (MARGIN + 5, MARGIN + TB_H + 6, W - MARGIN - 5, H - MARGIN - 5)

    # ------------------------------------------------------------------ views
    def add_view(self, d, up, centre, kind="base", parent=None, align=None, checkpoint=True):
        if checkpoint:
            self.checkpoint()
        v = {"id": self.new_id("V"), "type": kind, "d": [float(x) for x in _unit(d)], "up": [float(x) for x in up],
             "o": [0.0, 0.0], "scale": None, "hidden": kind != "iso", "tangent": kind == "iso",
             "centre_marks": kind != "iso", "parent": parent, "align": align, "label": ""}
        lo, hi = self.model_extent(v["d"], v["up"])
        mid = (lo + hi) / 2
        v["o"] = (np.asarray(centre, float) - self.view_scale(v) * mid).tolist()
        if v["hidden"]:
            v["hidden"] = self.hidden_is_readable(v)
        self.views.append(v)
        self.changed()
        return v

    def _sheet_normal(self):
        """The flat pattern's normal (its biggest flat face's)."""
        best = None
        for f in K.faces(self.shape):
            pl = K.planar_face_plane(f)
            if pl is None:
                continue
            a = K.face_info(f).get("area", 0)
            if best is None or a > best[0]:
                best = (a, pl.normal)
        return None if best is None else np.asarray(best[1], float)

    def hidden_is_readable(self, v):
        """Hidden edges help on simple parts but bury a gear or a PCB in dashes: show them by default only
        when there aren't many (they can always be switched on per view)."""
        cv = self.curves(v)
        weight = sum(1 if c[0] != "poly" else 3 for c in cv.get("hidden", []))
        return weight <= 60

    def projected_dir(self, parent, side):
        """Direction and up of a view placed on `side` (unit 2D vector on paper) of `parent`, by the standard
        (first angle: the view from the left goes on the right; third angle: the view from the right)."""
        r, u, d = self.axes(parent)
        horiz = abs(side[0]) >= abs(side[1])
        s3 = r * np.sign(side[0]) if horiz else u * np.sign(side[1])
        first = self.sheet.get("projection", "first") == "first"
        nd = -s3 if first else s3
        if horiz:
            nup = u
        else:
            su = float(np.sign(side[1]))
            nup = (su * d) if first else (-su * d)
        return nd, nup, ("h" if horiz else "v")

    def add_projected(self, parent, paper_pt):
        """A view projected from `parent`, on the side of `paper_pt` (kept lined up with it)."""
        box = self.view_box(parent)
        c = np.array([(box[0] + box[2]) / 2, (box[1] + box[3]) / 2])
        side = np.asarray(paper_pt, float) - c
        if np.linalg.norm(side) < 1e-6:
            return None
        diag = min(abs(side[0]), abs(side[1])) > 0.5 * max(abs(side[0]), abs(side[1]))
        self.checkpoint()
        if diag:
            # off the corner: an isometric view of that corner, like Onshape
            r, u, d = self.axes(parent)
            nd = d + r * np.sign(side[0]) + u * np.sign(side[1])
            v = self.add_view(nd, u, paper_pt, kind="iso", parent=None, checkpoint=False)
            v["scale"] = parent.get("scale")
            self.changed()
            return v
        nd, nup, align = self.projected_dir(parent, side)
        v = self.add_view(nd, nup, paper_pt, kind="projected", parent=parent["id"], align=align, checkpoint=False)
        v["scale"] = parent.get("scale")
        self._line_up(v)
        self.changed()
        return v

    # ------------------------------------------------------------------ section and detail views
    def next_letter(self):
        used = {v.get("letter") for v in self.views}
        for ch in "ABCDEFGHJKLMNPQRSTUVWXYZ":           # I and O are skipped, as is usual on drawings
            if ch not in used:
                return ch
        return "Z"

    def _add_section(self, parent, uv_pts, cut, place, checkpoint=True):
        """Create a section view for a cutting path given as uv points on `parent` (2+ points) and its stored
        cut dict. The view direction is perpendicular to the path's longest segment (in the parent plane),
        towards the side `place` is on; you look at the cut from that side and the cut faces are hatched."""
        r, u, pd = self.axes(parent)
        pts3 = [r * float(q[0]) + u * float(q[1]) for q in uv_pts]
        segs = [b - a for a, b in zip(pts3, pts3[1:])]
        i = int(np.argmax([float(np.linalg.norm(s)) for s in segs])) if segs else 0
        if not segs or np.linalg.norm(segs[i]) < 1e-9:
            raise ValueError("Draw the cutting line by clicking two different points")
        n = _unit(np.cross(_unit(segs[i]), pd))
        mid = (self.to_paper(parent, uv_pts[i]) + self.to_paper(parent, uv_pts[i + 1])) / 2
        w = np.asarray(place, float) - mid
        if float(np.asarray([n @ r, n @ u]) @ w) < 0:
            n = -n                                       # the viewer is on the side the view is placed on
        up = np.asarray(parent["up"], float)
        up = up - (up @ n) * n
        if np.linalg.norm(up) < 1e-6:
            up = np.asarray(pd, float)
        if checkpoint:
            self.checkpoint()
        v = self.add_view(n, _unit(up), place, kind="section", parent=parent["id"], checkpoint=False)
        v["cut"] = cut
        v["letter"] = self.next_letter()
        v["cut_line"] = {"a": [float(c) for c in uv_pts[0]], "b": [float(c) for c in uv_pts[-1]],
                          "letter": v["letter"], "letter_h": TEXT_H * 1.4}
        if len(uv_pts) > 2:
            v["cut_line"]["pts"] = [[float(c) for c in q] for q in uv_pts]
        v["title_off"] = [0.0, 0.0]
        v["title_h"] = TEXT_H
        v["arrow_off"] = {"a": [0.0, 0.0], "b": [0.0, 0.0]}
        v["letter_off"] = {"a": [0.0, 0.0], "b": [0.0, 0.0]}
        v["hidden"] = False
        v["scale"] = parent.get("scale")
        v["o"] = (np.asarray(place, float) - self.view_scale(v) * np.mean(self.model_extent(v["d"], v["up"]),
                                                                            axis=0)).tolist()
        self.changed()
        return v

    def add_section(self, parent, a, b, place, checkpoint=True):
        """A section view cut along the line a-b (paper points, any angle) drawn on `parent`, placed at
        `place` (paper). You look at the cut from the side the view is placed on; the cut faces are hatched."""
        r, u, _pd = self.axes(parent)
        ua, ub = self.from_paper(parent, a), self.from_paper(parent, b)
        if np.linalg.norm(r * (ub[0] - ua[0]) + u * (ub[1] - ua[1])) < 1e-9:
            raise ValueError("Draw the cutting line by clicking two different points")
        p0 = r * ua[0] + u * ua[1]
        return self._add_section(parent, [ua, ub], {"p0": [float(x) for x in p0]}, place, checkpoint)

    def add_section_path(self, parent, pts, place, checkpoint=True):
        """A complex (stepped / broken) section: a polyline of paper points drawn over `parent` (any mix of
        horizontal, vertical and inclined segments), or taken from an open sheet-sketch polyline. Placed at
        `place`: you look from that side, perpendicular to the path's longest segment. Two points make an
        ordinary straight section."""
        paper = []
        for q in pts:
            q = np.asarray(q, float)
            if not paper or np.linalg.norm(q - paper[-1]) > 1e-9:
                paper.append(q)
        if len(paper) < 2:
            raise ValueError("Draw the cutting line by clicking two different points")
        if len(paper) == 2:
            return self.add_section(parent, paper[0], paper[1], place, checkpoint)
        r, u, pd = self.axes(parent)
        uv_pts = [self.from_paper(parent, q) for q in paper]
        pts3 = [r * float(q[0]) + u * float(q[1]) for q in uv_pts]
        if any(np.linalg.norm(b - a) < 1e-9 for a, b in zip(pts3, pts3[1:])):
            raise ValueError("Draw the cutting line by clicking two different points")

        def _cross(a, b, c):
            return float((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))

        def _touch(a, b, p):                       # p on segment a-b (collinear and between)?
            return abs(_cross(a, b, p)) < 1e-9 and min(a[0], b[0]) - 1e-9 <= p[0] <= max(a[0], b[0]) + 1e-9 \
                and min(a[1], b[1]) - 1e-9 <= p[1] <= max(a[1], b[1]) + 1e-9

        for a, b, c in zip(uv_pts, uv_pts[1:], uv_pts[2:]):
            u, v = b - a, c - b
            if abs(_cross(a, b, c)) < 1e-9 and float(u @ v) < 0:
                raise ValueError("The section path folds back on itself — draw it as one open polyline")
        for i in range(len(uv_pts) - 1):           # the path must be a simple open chain, never crossing itself
            for j in range(i + 2, len(uv_pts) - 1):
                a, b, c, d = uv_pts[i], uv_pts[i + 1], uv_pts[j], uv_pts[j + 1]
                o1, o2, o3, o4 = _cross(a, b, c), _cross(a, b, d), _cross(c, d, a), _cross(c, d, b)
                if (o1 * o2 < -1e-18 and o3 * o4 < -1e-18) or _touch(a, b, c) or _touch(a, b, d) \
                        or _touch(c, d, a) or _touch(c, d, b):
                    raise ValueError("The section path crosses itself — draw it as one open polyline")
        cut = {"p0": [float(x) for x in pts3[0]],
               "path": [[float(x) for x in p] for p in pts3],
               "pd": [float(x) for x in pd]}
        return self._add_section(parent, uv_pts, cut, place, checkpoint)

    def add_detail(self, parent, c, radius, place, factor=2.0, checkpoint=True):
        """An enlarged view of the circle (centre c, radius in paper mm) on `parent`, placed at `place`."""
        if radius <= 0:
            raise ValueError("Drag out a circle round the area to enlarge")
        if checkpoint:
            self.checkpoint()
        cuv = self.from_paper(parent, c)
        rm = float(radius) / self.view_scale(parent)
        v = {"id": self.new_id("V"), "type": "detail", "d": list(parent["d"]), "up": list(parent["up"]),
             "o": [0.0, 0.0], "scale": self.view_scale(parent) * float(factor), "hidden": parent.get("hidden", False),
             "tangent": parent.get("tangent", False), "centre_marks": True, "parent": parent["id"], "align": None,
             "label": "", "letter": self.next_letter(), "detail": {"c": [float(x) for x in cuv], "r": rm}}
        v["o"] = (np.asarray(place, float) - self.view_scale(v) * cuv).tolist()
        self.views.append(v)
        self.changed()
        return v

    # ------------------------------------------------------------------ broken-out sections (local cuts on a view)
    @staticmethod
    def breakout_uv_points(bo):
        """A breakout contour as densified closed points in the view's model coordinates (uv)."""
        c = bo.get("contour") or {}
        if c.get("kind") == "circle":
            cen = np.asarray(c["c"], float)
            a = np.linspace(0, 2 * math.pi, 65)[:-1]
            return [tuple(q) for q in cen + float(c["r"]) * np.c_[np.cos(a), np.sin(a)]]
        pts = [tuple(float(x) for x in q) for q in c.get("pts", [])]
        if c.get("kind") == "spline" and len(pts) >= 3:
            return [tuple(q) for q in K.spline_sample(pts, True, 96)]
        return pts

    @staticmethod
    def _validate_contour(contour):
        """Raise ValueError unless `contour` is a usable closed breakout contour (in view model coordinates)."""
        c = contour or {}
        kind = c.get("kind")
        if kind == "circle":
            cen, r = c.get("c"), c.get("r")
            if cen is None or len(cen) != 2 or not all(math.isfinite(float(x)) for x in cen) \
                    or r is None or not math.isfinite(float(r)) or float(r) <= 0:
                raise ValueError("Draw a circle for the broken-out section")
            return {"kind": "circle", "c": [float(cen[0]), float(cen[1])], "r": float(r)}
        if kind not in ("spline", "rect"):
            raise ValueError("Draw a closed contour for the broken-out section")
        pts = []
        for q in c.get("pts", []):
            if len(q) != 2 or not all(math.isfinite(float(x)) for x in q):
                raise ValueError("The contour must be closed — click to close it, then OK")
            pts.append((float(q[0]), float(q[1])))
        # drop a repeated closing point and consecutive duplicates
        clean = []
        for q in pts:
            if not clean or np.linalg.norm(np.asarray(q) - np.asarray(clean[-1])) > 1e-9:
                clean.append(q)
        if len(clean) > 1 and np.linalg.norm(np.asarray(clean[0]) - np.asarray(clean[-1])) <= 1e-9:
            clean.pop()
        if len(clean) < 3:
            raise ValueError("The contour must be closed — click to close it, then OK")
        P = np.asarray(clean, float)
        area2 = abs(float(np.sum(P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1])))
        if area2 < 1e-9:
            raise ValueError("The contour is too small — draw a closed area first")
        n = len(P)

        def seg_cross(a, b, c, d):
            def ori(p, q, r):
                return float((q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]))
            o1, o2, o3, o4 = ori(a, b, c), ori(a, b, d), ori(c, d, a), ori(c, d, b)
            return (o1 * o2 < -1e-12) and (o3 * o4 < -1e-12)

        for i in range(n):
            for j in range(i + 2, n):
                if i == 0 and j == n - 1:
                    continue                       # (adjacent through the closing point)
                if seg_cross(P[i], P[(i + 1) % n], P[j], P[(j + 1) % n]):
                    raise ValueError("The contour crosses itself — fix the loop, then OK")
        return {"kind": kind, "pts": [[float(x), float(y)] for x, y in clean]}

    def _depth_range(self, v):
        """(lo, hi) of the model along the view's direction: the depth plane's position s = P·d̂ lies between."""
        if self.shape is None:
            return None
        _r, _u, d = self.axes(v)
        lo, hi = self._bbox()
        corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
        ss = corners @ d
        return float(ss.min()), float(ss.max())

    def add_breakout(self, v, contour, s_depth, checkpoint=True):
        """Add a broken-out section to view `v`: material inside `contour` (view model coordinates) is removed
        down to the plane `P·d = s_depth`. Raises ValueError on a bad contour or a depth outside the part."""
        contour = self._validate_contour(contour)
        s_depth = float(s_depth)
        rng = self._depth_range(v)
        if rng is not None and not (rng[0] + 1e-9 < s_depth < rng[1] - 1e-9):
            raise ValueError("That depth is outside the part — pick a plane inside it")
        bo = {"id": self.new_id("B"), "contour": contour, "depth_ref": {"s": s_depth}}
        # prove it builds on the model as it is now, before anything is stored
        if self.shape is not None:
            try:
                self._apply_breakout(self.shape, v, bo)
            except Exception as ex:
                raise ValueError(f"That broken-out section can't be built: {ex}")
        if checkpoint:
            self.checkpoint()
        v.setdefault("breakouts", []).append(bo)
        self.__dict__.get("_cut_cache", {}).pop(v["id"], None)
        self.changed()
        return bo

    def update_breakout(self, v, bid, contour, s_depth, checkpoint=True):
        """Replace a breakout's contour and depth (one undo step)."""
        bo = next((b for b in v.get("breakouts", []) if b["id"] == bid), None)
        if bo is None:
            raise ValueError("That broken-out section is gone")
        contour = self._validate_contour(contour)
        s_depth = float(s_depth)
        rng = self._depth_range(v)
        if rng is not None and not (rng[0] + 1e-9 < s_depth < rng[1] - 1e-9):
            raise ValueError("That depth is outside the part — pick a plane inside it")
        trial = {"id": bid, "contour": contour, "depth_ref": {"s": s_depth}}
        if self.shape is not None:
            try:
                self._apply_breakout(self.shape, v, trial)
            except Exception as ex:
                raise ValueError(f"That broken-out section can't be built: {ex}")
        if checkpoint:
            self.checkpoint()
        bo["contour"] = contour
        bo["depth_ref"] = {"s": s_depth}
        self.__dict__.get("_cut_cache", {}).pop(v["id"], None)
        self.changed()
        return bo

    def _apply_breakout(self, shape, v, bo):
        r, u, d = self.axes(v)
        return K.breakout_cut(shape, r, u, d, self.breakout_uv_points(bo), float(bo["depth_ref"]["s"]))

    def breakout(self, v, bid):
        return next((b for b in (v or {}).get("breakouts", []) if b["id"] == bid), None)

    def section_letter_h(self, v):
        """The height of the section's letters on paper (mm)."""
        cl = v.get("cut_line") or {}
        h = cl.get("letter_h")
        return float(h) if h else TEXT_H * 1.4

    def _cut_line_uv(self, v):
        """The stored cutting line's ends in the parent view's model coordinates ((a, b) as uv points), or None."""
        pts = self._cut_line_uv_pts(v)
        return (pts[0], pts[-1]) if pts else None

    def _cut_line_uv_pts(self, v):
        """All stored cutting-path points in the parent view's model coordinates (uv): the `pts` of a complex
        section, else [a, b] of a straight one; None if no line is stored."""
        cl = v.get("cut_line")
        if cl is None:
            return None
        pts = cl.get("pts")
        if pts and len(pts) >= 2:
            return [np.asarray(q, float) for q in pts]
        a, b = cl.get("a"), cl.get("b")
        if a is None or b is None:
            return None
        return [np.asarray(a, float), np.asarray(b, float)]

    def cut_line_paper_pts(self, v):
        """All cutting-path points as paper points (plus letter and its height), or None if no line is stored."""
        parent = self.view(v.get("parent"))
        uv = self._cut_line_uv_pts(v)
        if parent is None or uv is None:
            return None
        cl = v.get("cut_line") or {}
        return [self.to_paper(parent, q) for q in uv], \
            (cl.get("letter") or v.get("letter") or "A"), float(cl.get("letter_h") or TEXT_H * 1.4)

    def cut_line_paper(self, v):
        """The cutting line as paper points, the letter and its paper height; None if no line is stored."""
        parent = self.view(v.get("parent"))
        uv = self._cut_line_uv(v)
        if parent is None or uv is None:
            return None
        a, b = uv
        cl = v.get("cut_line") or {}
        return self.to_paper(parent, a), self.to_paper(parent, b), \
            (cl.get("letter") or v.get("letter") or "A"), float(cl.get("letter_h") or TEXT_H * 1.4)

    def cut_line_tail(self, v):
        """Per-end arrow/letter tail geometry for a stored cut line: (letter, letter_h, nd, arrow_off, letter_off,
        tail, thick_start, thick_end, arrow_tip, letter_pos) for 'a' and 'b', or None.
        tail/letter_pos are paper points the arrow segment and the letter are drawn around."""
        parent = self.view(v.get("parent"))
        uv = self._cut_line_uv(v)
        if parent is None or uv is None:
            return None
        A, B, letter, letter_h = self.cut_line_paper(v)
        if A is None:
            return None
        pd_uv = self.project(parent, np.asarray(v["d"], float))
        if np.linalg.norm(pd_uv) < 1e-9:
            return None
        nd = _unit(pd_uv)
        arrow_off = v.get("arrow_off") or {}
        letter_off = v.get("letter_off") or {}
        out = {}
        for key, E in (("a", A), ("b", B)):
            ao = np.asarray(arrow_off.get(key) or [0.0, 0.0], float)
            lo = np.asarray(letter_off.get(key) or [0.0, 0.0], float)
            tail = E + nd * 8.0 + ao
            thick_end = E + nd * ARROW_L + ao
            arrow_tip = E + ao
            letter_pos = E + nd * (8.0 + 1.5) + lo
            out[key] = {"tail": tail, "thick_end": thick_end, "arrow_tip": arrow_tip,
                        "letter_pos": letter_pos, "nd": nd, "letter": letter,
                        "letter_h": letter_h}
        return out

    def _section_center_paper(self, v):
        x0, y0, x1, y1 = self.view_box(v)
        return np.array([(x0 + x1) / 2, (y0 + y1) / 2])

    def section_title_pos(self, v):
        """Paper position and size of the section's title text (center-bottom-top anchored at the view's top)."""
        x0, y0, x1, _y1 = self.view_box(v)
        off = v.get("title_off") or [0.0, 0.0]
        h = float(v.get("title_h") or TEXT_H)
        text = self.section_title_text(v)
        return (x0 + x1) / 2 + float(off[0]), y0 - 6 + float(off[1]), h, text

    def sync_cut_line(self, v):
        """Recompute the 3D cut from the stored line so moving the line moves the cut plane (for a complex
        section, the whole path). The view direction `d` is left as is."""
        parent = self.view(v.get("parent"))
        uv = self._cut_line_uv_pts(v)
        if parent is None or uv is None:
            return
        r, u, pd = self.axes(parent)
        pts3 = [r * float(q[0]) + u * float(q[1]) for q in uv]
        cl = v.get("cut_line") or {}
        cl["a"], cl["b"] = [float(c) for c in uv[0]], [float(c) for c in uv[-1]]
        if len(uv) > 2 or cl.get("pts"):
            v["cut"] = {"p0": [float(x) for x in pts3[0]],
                        "path": [[float(x) for x in p] for p in pts3],
                        "pd": [float(x) for x in pd]}
        else:
            v["cut"] = {"p0": [float(x) for x in pts3[0]]}

    def section_title_text(self, v):
        """The SECTION title, either the stored override or derived from the letter."""
        cl = v.get("cut_line") or {}
        letter = (cl.get("letter") or v.get("letter"))
        text = v.get("title_text")
        if text:
            return str(text)
        if v.get("type") == "section" and letter:
            return f"SECTION {letter}-{letter}"
        if v.get("type") == "detail" and letter:
            return f"DETAIL {letter} ({scale_label(self.view_scale(v))})"
        return v.get("label", "")

    def view_title(self, v):
        if v.get("type") == "section":
            return self.section_title_text(v)
        if v.get("type") == "detail" and v.get("letter"):
            return f"DETAIL {v['letter']} ({scale_label(self.view_scale(v))})"
        return v.get("label", "")

    def _line_up(self, v):
        """Keep a projected view in line with its parent (same height for side views, same x for top views)."""
        p = self.view(v.get("parent")) if v.get("parent") else None
        if p is None:
            return
        # a model point that is in both views must line up: the origin works because the axes are shared
        if v["align"] == "h":
            v["o"][1] = p["o"][1] + 0.0
        else:
            v["o"][0] = p["o"][0] + 0.0

    def move_view(self, v, delta):
        """Move a view on the paper. A projected view only slides along its line with its parent; the views
        projected from this one come along, so everything stays lined up."""
        delta = np.asarray(delta, float)
        if v.get("parent") and v.get("align"):
            delta = np.array([delta[0], 0.0]) if v["align"] == "h" else np.array([0.0, delta[1]])

        def shift(view):
            view["o"] = (np.asarray(view["o"], float) + delta).tolist()
            for a in self.annots:
                if a.get("view") == view["id"] and a.get("pos") is not None:
                    a["pos"] = (np.asarray(a["pos"], float) + delta).tolist()    # its dimensions come too
            for ch in self.views:
                if ch.get("parent") == view["id"]:
                    shift(ch)
        shift(v)
        self.changed()

    def delete(self, ids):
        ids = set(ids)
        # a broken-out section is deleted by its "<view id>:<breakout id>" pseudo-id (its boundary's selection)
        bo_remove = []
        for oid in ids:
            if isinstance(oid, str) and ":" in oid:
                vid, bid = oid.split(":", 1)
                vv = self.view(vid)
                if vv is not None and self.breakout(vv, bid) is not None:
                    bo_remove.append((vid, bid))
        # deleting a view takes its projected views and its dimensions with it
        grow = True
        while grow:
            grow = False
            for v in self.views:
                if v.get("parent") in ids and v["id"] not in ids:
                    ids.add(v["id"])
                    grow = True
        self.checkpoint()
        self.views = [v for v in self.views if v["id"] not in ids]
        for vid, bid in bo_remove:
            vv = self.view(vid)
            if vv is not None:
                vv["breakouts"] = [b for b in vv.get("breakouts", []) if b["id"] != bid]
                self.__dict__.get("_cut_cache", {}).pop(vid, None)
        self.annots = [a for a in self.annots if a["id"] not in ids and a.get("view") not in ids
                       and a.get("sketch") not in ids]
        self.sketches = [s for s in getattr(self, "sketches", []) if s["id"] not in ids]
        self.changed()

    def auto_layout(self, which=("Front", "Top", "Right", "Isometric")):
        """Standard views (front, plan, side, isometric) laid out evenly on the sheet, at the biggest standard
        scale that fits."""
        self.views = []
        self.annots = []
        if self.shape is None:
            return
        if (self.source or {}).get("flat"):
            self._flat_layout()
            return
        first = self.sheet.get("projection", "first") == "first"
        fd, fu = DIRECTIONS["Front"]
        flo, fhi = self.model_extent(fd, fu)
        fw, fh = fhi - flo
        lo, hi = K.bbox(self.shape)
        depth = float(hi[1] - lo[1])
        ilo, ihi = self.model_extent(*DIRECTIONS["Isometric"])
        iw, ih = ihi - ilo
        want_top, want_side, want_iso = "Top" in which, "Right" in which, "Isometric" in which
        x0, y0, x1, y1 = self.drawing_area()
        AW, AH = x1 - x0, y1 - y0
        min_gap = 12.0

        def sizes(sc):
            c0 = sc * fw
            c1 = max(sc * depth if want_side else 0, sc * iw if want_iso else 0)
            r_front = sc * fh
            r_plan = max(sc * depth if want_top else 0, sc * ih if want_iso else 0)
            return c0, c1, r_front, r_plan
        scale = SCALES[-1]
        for sc in SCALES:
            c0, c1, rf, rp = sizes(sc)
            ncol = 2 if c1 > 0 else 1
            nrow = 2 if rp > 0 else 1
            if c0 + c1 + (ncol + 1) * min_gap <= AW and rf + rp + (nrow + 1) * min_gap <= AH:
                scale = sc
                break
        self.sheet["scale"] = scale
        c0, c1, rf, rp = sizes(scale)
        ncol = 2 if c1 > 0 else 1
        nrow = 2 if rp > 0 else 1
        gx = (AW - c0 - c1) / (ncol + 1)
        gy = (AH - rf - rp) / (nrow + 1)
        col0 = x0 + gx + c0 / 2
        col1 = x0 + 2 * gx + c0 + c1 / 2
        # first angle: front on the top row, plan below it; third angle: plan on top, front below
        r_top_h, r_bot_h = (rf, rp) if first else (rp, rf)
        row_top = y1 - gy - r_top_h / 2
        row_bot = y1 - 2 * gy - r_top_h - r_bot_h / 2
        front_y = row_top if first else row_bot
        plan_y = row_bot if first else row_top
        front = self.add_view(fd, fu, (col0, front_y), checkpoint=False)
        if want_top:
            nd, nup, al = self.projected_dir(front, np.array([0.0, -1.0 if first else 1.0]))
            v = self.add_view(nd, nup, (col0, plan_y), kind="projected", parent=front["id"], align=al,
                              checkpoint=False)
            self._line_up(v)
        if want_side:
            nd, nup, al = self.projected_dir(front, np.array([1.0, 0.0]))
            v = self.add_view(nd, nup, (col1, front_y), kind="projected", parent=front["id"], align=al,
                              checkpoint=False)
            self._line_up(v)
        if want_iso:
            self.add_view(*DIRECTIONS["Isometric"], (col1, plan_y), kind="iso", checkpoint=False)
        self.changed()

    def _flat_layout(self):
        """A flat pattern: one view looking straight at the sheet, as big as fits."""
        n = self._sheet_normal()
        if n is None:
            n = np.array([0.0, 0.0, 1.0])
        if n[2] < -1e-9 or (abs(n[2]) < 1e-9 and (n[1] < -1e-9 or (abs(n[1]) < 1e-9 and n[0] < 0))):
            n = -n
        up = np.array([0.0, 1.0, 0.0]) if abs(n[1]) < 0.9 else np.array([0.0, 0.0, 1.0])
        lo, hi = self.model_extent(n, up)
        w, h = hi - lo
        x0, y0, x1, y1 = self.drawing_area()
        scale = SCALES[-1]
        for sc in SCALES:
            if sc * w + 40 <= x1 - x0 and sc * h + 40 <= y1 - y0:
                scale = sc
                break
        self.sheet["scale"] = scale
        v = self.add_view(n, up, ((x0 + x1) / 2, (y0 + y1) / 2), checkpoint=False)
        v["hidden"] = False
        self.changed()

    # ------------------------------------------------------------------ snapping & dimension ends
    def _snapdata(self):
        if self.shape is None:
            return np.zeros((0, 3)), []
        s = self.__dict__.setdefault("_snaps", {})
        key = id(self.shape)
        if key not in s:
            s.clear()
            s[key] = K.snap_features(self.shape)
        return s[key]

    def _bbox(self):
        bb = getattr(self, "_bb", None)
        if bb is None or bb[0] is not self.shape:
            lo, hi = K.bbox(self.shape)
            bb = self._bb = (self.shape, lo, hi)
        return bb[1], bb[2]

    def _size(self):
        if self.shape is None:
            return 1.0
        lo, hi = self._bbox()
        return float(np.linalg.norm(hi - lo)) or 1.0

    def bend_lines(self, v):
        """Bend lines of a flat-pattern drawing in this view's 2D coordinates (model units): [(uvA, uvB)].
        Only where the sheet is seen face-on, like where they're drawn."""
        bends = (self.source or {}).get("bends") if (self.source or {}).get("flat") else None
        if not bends or self.shape is None:
            return []
        n = self._sheet_normal()
        _r, _u, dv = self.axes(v)
        if n is None or abs(abs(float(n @ dv)) - 1) > 1e-6:
            return []
        return [(np.asarray(self.project(v, p0), float), np.asarray(self.project(v, p1), float))
                for p0, p1, _lab in bends]

    def snap_data(self, v):
        """Everything the Dimension tool hit-tests in a view, as arrays in paper coordinates (cached until the
        view or the model changes)."""
        cv = self.curves(v)
        key = (id(self.shape), id(cv), tuple(v["d"]), tuple(v["up"]), tuple(v["o"]), self.view_scale(v),
               bool(v.get("hidden")), bool(v.get("tangent")),
               json.dumps((self.source or {}).get("bends")) if (self.source or {}).get("flat") else "")
        cache = self.__dict__.setdefault("_snapview", {})
        hit = cache.get(v["id"])
        if hit is not None and hit[0] == key:
            return hit[1]
        pts = self.snap_points(v)
        o, s = np.asarray(v["o"], float), self.view_scale(v)
        la, lb, hc = [], [], []
        sa, sb = [], []                     # every drawn piece of line, to check something is really there
        shown = ("visible", "hidden") if v.get("hidden") else ("visible",)
        if v.get("tangent"):
            shown = shown + ("tangent",)
        for k in shown:
            for c in cv.get(k, []):
                if c[0] == "line":
                    la.append(c[1])
                    lb.append(c[2])
                    sa.append(c[1])
                    sb.append(c[2])
                elif c[0] == "circle":
                    hc.append((o + s * np.asarray(c[1], float), c[2] * s, c[3], c[4]))
                    n = max(8, int(abs(c[4] - c[3]) / (2 * math.pi) * 72))
                    ts = np.linspace(c[3], c[4], n + 1)
                    q = np.stack([c[1][0] + c[2] * np.cos(ts), c[1][1] + c[2] * np.sin(ts)], axis=1)
                    sa.extend(q[:-1])
                    sb.extend(q[1:])
                else:
                    q = np.asarray(c[1], float)
                    if len(q) >= 2:
                        sa.extend(q[:-1])
                        sb.extend(q[1:])
        # flat patterns: the bend lines can be dimensioned to, like edges
        for A, B in self.bend_lines(v):
            la.append(A)
            lb.append(B)
            sa.append(A)
            sb.append(B)
        circ = [(P3, r, self.to_paper(v, uv), ci) for P3, _ax, r, uv, ci in self.circles_in_view(v)]
        data = {
            "items": pts,
            "xy": np.array([q[2] for q in pts], float).reshape(-1, 2),
            "centre": np.array([q[0] == "centre" for q in pts], bool),
            "LA": o + s * np.array(la, float).reshape(-1, 2), "LB": o + s * np.array(lb, float).reshape(-1, 2),
            "hc": hc,
            "circ": circ,
            "cC": np.array([c[2] for c in circ], float).reshape(-1, 2),
            "cR": np.array([c[1] * s for c in circ], float),
            "SA": o + s * np.array(sa, float).reshape(-1, 2), "SB": o + s * np.array(sb, float).reshape(-1, 2),
        }
        cache[v["id"]] = (key, data)
        return data

    def snap_points(self, v):
        """[(kind, 3D point, paper xy, extra)] — vertices and circle centres a dimension can attach to."""
        verts, circles = self._snapdata()
        out = []
        nv, nc = len(verts), len(circles)
        if nv:
            pp = self.to_paper(v, self.project(v, np.nan_to_num(verts)))
            for i, (P, xy) in enumerate(zip(verts, pp)):
                if not np.isnan(P[0]):
                    out.append(("vertex", P, xy, {"i": i, "n": nv}))
        _r, _u, d = self.axes(v)
        for i, (c, ax, r, _full, from_face) in enumerate(circles):
            facing = abs(abs(float(np.dot(_unit(ax), d))) - 1) < 1e-6
            if from_face and not facing:
                continue                      # a cylinder's axis point only means something seen end-on
            xy = self.to_paper(v, self.project(v, c))
            out.append(("centre", c, xy, {"r": r, "axis": ax, "facing": facing, "i": i, "n": nc}))
        return out

    def circles_in_view(self, v, full_only=False):
        """Circles that look round in this view (their axis points at the viewer)."""
        _verts, circles = self._snapdata()
        _r, _u, d = self.axes(v)
        out, seen = [], set()
        for ci, (c, ax, r, full, _ff) in enumerate(circles):
            if full_only and not full:
                continue
            if abs(abs(float(np.dot(_unit(ax), d))) - 1) > 1e-6:
                continue
            uv = self.project(v, c)
            k = (round(float(uv[0]), 5), round(float(uv[1]), 5), round(r, 5))
            if k in seen:
                continue
            seen.add(k)
            out.append((c, ax, r, uv, ci))
        return out

    def resolve(self, a):
        """Where a stored dimension end is on the current model: (3D point, radius or None), or None if gone."""
        verts, circles = self._snapdata()
        P = np.asarray(a["p"], float)
        tol = 0.02 * self._size() + 1e-6
        i = a.get("i")
        if a["kind"] == "vertex":
            if not len(verts):
                return None
            # same topology as when it was picked (e.g. only a dimension changed): the same vertex by number
            if i is not None and a.get("n") == len(verts) and 0 <= i < len(verts) and not np.isnan(verts[i][0]):
                return verts[i], None, i, len(verts)
            d = np.linalg.norm(np.nan_to_num(verts, nan=1e30) - P, axis=1)
            j = int(np.argmin(d))
            return (verts[j], None, j, len(verts)) if d[j] <= tol else None
        if i is not None and a.get("n") == len(circles) and 0 <= i < len(circles):
            return circles[i][0], circles[i][2], i, len(circles)
        best = None
        for j, (c, _ax, r, _full, _ff) in enumerate(circles):
            dc = float(np.linalg.norm(c - P))
            if dc > tol:
                continue
            score = dc + 0.5 * abs(r - float(a.get("r", r)))
            if best is None or score < best[0]:
                best = (score, c, r, j)
        return None if best is None else (best[1], best[2], best[3], len(circles))

    def line_ends(self, v):
        """End points (view coordinates) of the straight edges drawn in a view — where outline edges of round
        faces (a cylinder seen from the side) can be dimensioned from."""
        cv = self.curves(v)
        pts = [c[i] for key in ("visible", "hidden") for c in cv.get(key, []) if c[0] == "line" for i in (1, 2)]
        pts += [q for A, B in self.bend_lines(v) for q in (A, B)]
        return np.array(pts, float) if pts else np.zeros((0, 2))

    def _reattach(self):
        """After the model changed: move each dimension end onto its feature in the new model."""
        for a in self.annots:
            for k in ("a", "a2", "b", "b2"):
                end = a.get(k)
                if not isinstance(end, dict):
                    continue
                if "p" not in end and end.get("kind") != "uv":
                    # sheet-sketch axis/dimension ends (an element of a sketch drawn on the sheet) —
                    # not model features, leave them alone
                    continue
                if end.get("kind") == "uv":
                    v = self.view(a.get("view"))
                    ends = self.line_ends(v) if v is not None else np.zeros((0, 2))
                    if len(ends):
                        dd = np.linalg.norm(ends - np.asarray(end["uv"], float), axis=1)
                        j = int(np.argmin(dd))
                        if dd[j] <= 0.02 * self._size() + 1e-6:
                            end["uv"] = [float(x) for x in ends[j]]
                            end.pop("lost", None)
                            continue
                    end["lost"] = True
                    continue
                hit = self.resolve(end)
                if hit is not None:
                    end["p"] = [float(x) for x in hit[0]]
                    if hit[1] is not None:
                        end["r"] = float(hit[1])
                    end["i"], end["n"] = int(hit[2]), int(hit[3])
                    end.pop("lost", None)
                else:
                    end["lost"] = True

    # ------------------------------------------------------------------ dimensions & notes
    def add_annot(self, a):
        self.checkpoint()
        a["id"] = self.new_id("D" if a["type"] != "note" else "N")
        self.annots.append(a)
        self.changed()
        return a

    def end_uv(self, v, end):
        """A dimension end in the view's 2D coordinates (model units)."""
        if end.get("kind") == "uv":
            return np.asarray(end["uv"], float)
        return self.project(v, end["p"])

    def _skdim_geometry(self, a):
        """Paper geometry and value of a dimension on a sheet sketch (type "skdim"), in the same shape as
        dim_geometry's answers so the usual dimension drawing applies. Points are the sketch's own, by id (so
        moving or editing the sketch carries the dimension; the snapshot taken when it was placed is the fallback
        if what it measured was erased)."""
        entry = self.sketch(a.get("sketch"))
        if entry is None:
            return None
        from .sketch import Sketch
        sk = Sketch.from_dict(entry.get("sketch") or {})
        off = np.asarray(entry.get("pos") or [0.0, 0.0], float)

        def pt(ref):
            if not isinstance(ref, dict):
                return None
            q = sk.points.get(ref.get("pid")) if ref.get("pid") else None
            if q is None:
                q = ref.get("snap")
            return None if q is None else np.asarray(q, float) + off

        kind = a.get("kind")
        if kind in ("dia", "rad"):
            C = pt(a.get("a"))
            if C is None:
                return None
            e = sk.entities.get(a.get("eid"))
            R = float(e["r"]) if e is not None and "r" in e else float(a.get("r", 0.0))
            return (kind, (C, R), 2 * R if kind == "dia" else R)
        if kind == "pl":
            A, L1, L2 = pt(a.get("a")), pt(a.get("b")), pt(a.get("b2"))
            if A is None or L1 is None or L2 is None:
                return None
            d = _unit(L2 - L1)
            F = L1 + d * float((A - L1) @ d)
            return ("lin", (A, F, "perp"), abs(float((A - L1) @ np.array([-d[1], d[0]]))))
        A, B = pt(a.get("a")), pt(a.get("b"))
        if A is None or B is None:
            return None
        o = a.get("orient", "a")
        val = abs(B[0] - A[0]) if o == "h" else abs(B[1] - A[1]) if o == "v" else float(np.linalg.norm(B - A))
        return ("lin", (A, B, o), val)

    def dim_geometry(self, a):
        """Paper-space anchor points and the measured value of a dimension: (kind, data, value) or None."""
        if a.get("type") == "skdim":
            return self._skdim_geometry(a)
        v = self.view(a.get("view"))
        if v is None:
            return None
        P = lambda end: self.to_paper(v, self.end_uv(v, end))
        t = a["type"]
        if t == "lin":
            A, B = P(a["a"]), P(a["b"])
            uvA, uvB = self.end_uv(v, a["a"]), self.end_uv(v, a["b"])
            o = a.get("orient", "a")
            val = abs(uvB[0] - uvA[0]) if o == "h" else abs(uvB[1] - uvA[1]) if o == "v" else \
                float(np.linalg.norm(uvB - uvA))
            return ("lin", (A, B, o), val)
        if t == "pl":
            A = P(a["a"])
            L1, L2 = P(a["b"]), P(a["b2"])
            uvA = self.end_uv(v, a["a"])
            u1, u2 = self.end_uv(v, a["b"]), self.end_uv(v, a["b2"])
            dd = _unit(u2 - u1)
            n = np.array([-dd[1], dd[0]])
            val = abs(float((uvA - u1) @ n))
            # the foot of the perpendicular, on paper
            pd = _unit(L2 - L1)
            F = L1 + pd * float((A - L1) @ pd)
            return ("lin", (A, F, "perp"), val)
        if t in ("dia", "rad"):
            C = P(a["a"])
            r = float(a["a"].get("r", 1.0))
            return (t, (C, r * self.view_scale(v)), (2 * r if t == "dia" else r))
        if t == "clin":
            # a linear dimension of one circle: between its two tangent points, horizontal or vertical —
            # drawn (and exported) exactly like a linear dimension between those points, value = the size across
            C = P(a["a"])
            R = float(a["a"].get("r", 1.0)) * self.view_scale(v)
            o = "v" if a.get("orient") == "v" else "h"
            d = np.array([0.0, 1.0]) if o == "v" else np.array([1.0, 0.0])
            return ("lin", (C - d * R, C + d * R, o), 2 * float(a["a"].get("r", 1.0)))
        if t == "ang":
            A1, A2 = P(a["a"]), P(a["a2"])
            B1, B2 = P(a["b"]), P(a["b2"])
            d1, d2 = _unit(A2 - A1), _unit(B2 - B1)
            det = float(d1[0] * d2[1] - d1[1] * d2[0])
            if abs(det) < 1e-9:
                return None
            # where the two edges meet, on paper; the arc goes in the region the placement point is in, so the
            # angle shown is the one between the two rays on that side (the acute one, or its supplement)
            tt = float((B1 - A1)[0] * d2[1] - (B1 - A1)[1] * d2[0]) / det
            X = A1 + d1 * tt
            pos = np.asarray(a.get("pos", [0.0, 0.0]), float)
            R = max(float(np.linalg.norm(pos - X)), 2.0)
            rays = sorted({float(np.mod(math.atan2(d[1], d[0]), 2 * math.pi)) for d in (d1, -d1, d2, -d2)})
            pa = float(np.mod(math.atan2((pos - X)[1], (pos - X)[0]), 2 * math.pi)) if np.linalg.norm(pos - X) > 1e-9 else rays[0]
            i = bisect.bisect_right(rays, pa) - 1
            lo_r = rays[i]
            hi_r = rays[i + 1] if i + 1 < len(rays) else rays[0] + 2 * math.pi
            return ("ang", (X, R, lo_r, hi_r), math.degrees(hi_r - lo_r))
        return None

    def _tol_pieces(self, a, value):
        """Tolerance display pieces for a dimension: [(text, "upper" | "lower" | "side")] — deviations stacked
        (upper above lower), a symmetric ± or an ISO class beside the value. Empty for no tolerance (or an ISO
        class the tables don't cover at this size)."""
        mode = a.get("tol_mode")
        if not mode or mode == "none":
            return []
        dp = a.get("dp")

        def fv(v):                                     # (deviations are small: up to 4 places, zeros trimmed)
            if dp is not None:
                return fmt_value(v, dp)
            return f"{abs(v):.4f}".rstrip("0").rstrip(".") or "0"

        def dev(v):
            return "0" if abs(v) < 1e-12 else ("+" if v > 0 else "-") + fv(abs(v))

        if mode == "sym":
            v = a.get("tol_sym")
            return [(f"±{fv(abs(v))}", "side")] if v is not None else []
        if mode == "dev":
            if "tol_up" not in a or "tol_lo" not in a:
                return []
            return [(dev(a["tol_up"]), "upper"), (dev(a["tol_lo"]), "lower")]
        if mode == "iso":
            cls = str(a.get("tol_class") or "").strip()
            if not cls:
                return []
            from . import iso286
            lim = iso286.limits(value, cls)          # nominal = the measured value, recalculated live
            if lim is None:
                return []
            show = a.get("tol_show", "both")
            out = []
            if show in ("class", "both"):
                out.append((cls, "side"))
            if show in ("dev", "both"):
                out += [(dev(lim[0]), "upper"), (dev(lim[1]), "lower")]
            return out
        return []

    def _tol_suffix(self, a, value):
        """The tolerance as one-line text after the value (panel labels, DXF dimension text)."""
        pieces = self._tol_pieces(a, value)
        if not pieces:
            return ""
        s = ""
        side = [t for t, k in pieces if k == "side"]
        if side:
            s += " " + side[0]
        up = next((t for t, k in pieces if k == "upper"), None)
        if up is not None:
            lo = next(t for t, k in pieces if k == "lower")
            s += f" {up} / {lo}"
        return s

    def _tol_items(self, out, layer, own, at, ang, main_text, pieces):
        """Stacked tolerance texts next to a dimension's value on the sheet: upper above lower (smaller),
        a class or ± beside the value. `at`/`ang` are the main text's anchor and reading angle."""
        if not pieces:
            return
        at = np.asarray(at, float)
        rd = np.array([math.cos(math.radians(ang)), math.sin(math.radians(ang))])
        up = np.array([-rd[1], rd[0]])
        h = TEXT_H * 0.72
        cur = at + rd * (len(main_text) * TEXT_H * 0.62 / 2 + 1.2)
        for t, k in pieces:
            if k != "side":
                continue
            out.append(("text", layer, own, tuple(cur), t, h, ang, "left", "bottom"))
            cur = cur + rd * (len(t) * h * 0.62 + 1.2)
        up_t = next((t for t, k in pieces if k == "upper"), None)
        if up_t is not None:
            lo_t = next(t for t, k in pieces if k == "lower")
            out.append(("text", layer, own, tuple(cur + up * (TEXT_H * 0.55)), up_t, h, ang, "left", "bottom"))
            out.append(("text", layer, own, tuple(cur - up * (TEXT_H * 0.15)), lo_t, h, ang, "left", "top"))

    def dim_text(self, a, value, tol=True):
        if a.get("text"):
            base = a["text"]                       # (a tolerance still goes after an overriding text)
        else:
            pre = {"dia": "Ø", "rad": "R"}.get(a.get("kind") if a["type"] == "skdim" else a["type"], "")
            suf = "°" if a["type"] == "ang" else ""
            base = f"{a.get('prefix', '')}{pre}{fmt_value(value, a.get('dp'))}{suf}{a.get('suffix', '')}"
        return base + self._tol_suffix(a, value) if tol else base

    def dim_text_anchor(self, a):
        """Paper position, angle and text of a dimension's text label (as drawn)."""
        g = self.dim_geometry(a)
        if g is None:
            return None
        kind, data, value = g
        text = self.dim_text(a, value)
        pos = np.asarray(a.get("pos", [0.0, 0.0]), float)
        off = np.asarray(a.get("text_off", [0.0, 0.0]), float)
        if kind == "lin":
            A, B, o = data
            A, B = np.asarray(A, float), np.asarray(B, float)
            u = np.array([1.0, 0.0]) if o == "h" else np.array([0.0, 1.0]) if o == "v" else _unit(B - A)
            if np.linalg.norm(B - A) < 1e-9 and o not in ("h", "v"):
                u = np.array([1.0, 0.0])
            n = np.array([-u[1], u[0]])
            A2 = A + n * float((pos - A) @ n)
            B2 = B + n * float((pos - B) @ n)
            span = B2 - A2
            Ls = float(np.linalg.norm(span))
            sd = span / Ls if Ls > 1e-9 else u
            ang = self._reading_angle(sd)
            rd = np.array([math.cos(math.radians(ang)), math.sin(math.radians(ang))])
            up = np.array([-rd[1], rd[0]])
            t = float((pos - A2) @ sd)
            at = (A2 + B2) / 2 if 0 <= t <= Ls else A2 + sd * t
            at = at + up * 0.8
            return at + off, ang, text
        if kind == "ang":
            X, R, lo_r, hi_r = data
            X = np.asarray(X, float)
            mid = (lo_r + hi_r) / 2
            tang = np.array([-math.sin(mid), math.cos(mid)])
            at = X + R * np.array([math.cos(mid), math.sin(mid)]) \
                + np.array([math.cos(mid), math.sin(mid)]) * 0.8
            return at + off, self._reading_angle(tang), text
        C, R = data
        C = np.asarray(C, float)
        dv = pos - C
        dist = float(np.linalg.norm(dv))
        u = dv / dist if dist > 1e-9 else np.array([0.7071, 0.7071])
        tw = len(text) * TEXT_H * 0.62
        if dist > R + 0.5:
            right = 1.0 if u[0] >= 0 else -1.0
            at = np.array([pos[0] + right * (tw / 2 + 1), pos[1] + 0.8])
            return at + off, 0.0, text
        ang = self._reading_angle(u)
        rd = np.array([math.cos(math.radians(ang)), math.sin(math.radians(ang))])
        up = np.array([-rd[1], rd[0]])
        return pos + up * 0.8 + off, ang, text

    # ------------------------------------------------------------------ building the picture
    def items(self):
        if self._items is None:
            self._items = [it for lst in self.items_by_owner().values() for it in lst]
        return self._items

    def items_by_owner(self):
        """Items grouped by what they belong to (None = border and title block, then each view, each
        annotation). A view's list is reused as long as nothing about that view changed, so moving one view
        or adding a dimension doesn't redo every view."""
        if getattr(self, "_by_owner", None) is not None:
            return self._by_owner
        cache = self.__dict__.setdefault("_owner_cache", {})
        by = {}
        W, H = self.sheet_size()
        sk = ("sheet", W, H, json.dumps(self.sheet, sort_keys=True), json.dumps(self.title, sort_keys=True), self.name)
        hit = cache.get(None)
        if hit is None or hit[0] != sk:
            lst = []
            self._border(lst, W, H)
            self._title_block(lst, W, H)
            hit = (sk, lst)
        by[None] = hit[1]
        new_cache = {None: hit}
        for v in self.views:
            vk = self._view_key(v)
            hit = cache.get(v["id"])
            if hit is None or hit[0] != vk:
                lst = []
                self._view_items(lst, v)
                hit = (vk, lst)
            by[v["id"]] = hit[1]
            new_cache[v["id"]] = hit
        for a in self.annots:
            lst = []
            try:
                if a["type"] == "note":
                    self._note_items(lst, a)
                elif a["type"] == "surf":
                    self._surf_items(lst, a)
                elif a["type"] == "bom":
                    if self.bom:
                        self._bom_items(lst, a)
                elif a["type"] == "balloon":
                    self._balloon_items(lst, a)
                elif a["type"] == "axis":
                    self._axis_items(lst, a)
                else:
                    self._dim_items(lst, a)
            except Exception:
                lst = []
            by[a["id"]] = lst
        for s in getattr(self, "sketches", []):
            lst = []
            try:
                self._sketch_items(lst, s)
            except Exception:
                lst = []
            by[s["id"]] = lst
        self._owner_cache = new_cache
        self._by_owner = by
        return by

    def _sketch_items(self, out, entry):
        """A sheet sketch's printable geometry: its non-construction curves as polylines, shifted by the sketch's
        paper position. Construction geometry, helpers and sketch points never reach the sheet (or the exports)."""
        from .sketch import Sketch
        sk = Sketch.from_dict(entry.get("sketch") or {})
        pos = np.asarray(entry.get("pos") or [0.0, 0.0], float)
        own = entry["id"]
        skip = sk.helper_ids()
        for eid, e in sk.entities.items():
            if eid in skip or e.get("construction") or e["type"] in ("point", "image"):
                continue
            lname = self.entity_layer_name(e)
            lay = self.layer(lname)
            if lay is not None and not lay.get("visible", True):
                continue                                   # a hidden layer's curves are not on the sheet either
            layer = "SKETCH" if lname == "0" else f"SK:{lname}"   # (resolved to the layer's style when drawn/exported)
            for pts in sk.polylines(eid, 96):
                pts = np.asarray(pts, float)
                if len(pts) < 2:
                    continue
                out.append(("poly", layer, own, [tuple(q) for q in pts + pos]))

    def _view_key(self, v):
        cv = self.curves(v)
        bends = (self.source or {}).get("bends") if (self.source or {}).get("flat") else None
        kids = [(c["type"], c.get("letter"), c.get("cut"), c["d"], c.get("detail"),
                 c.get("cut_line"), c.get("title_off"), c.get("title_h"), c.get("title_text"),
                 c.get("arrow_off"), c.get("letter_off"))
                for c in self.views if c.get("parent") == v["id"] and c.get("type") in ("section", "detail")]
        return (id(self.view_shape(v)), id(cv), tuple(v["d"]), tuple(v["up"]), tuple(v["o"]), self.view_scale(v),
                bool(v.get("hidden")), bool(v.get("tangent")), bool(v.get("centre_marks", True)), self.view_title(v),
                json.dumps(bends) if bends else "", json.dumps(kids), json.dumps(v.get("detail")),
                json.dumps(v.get("cut")), json.dumps(v.get("breakouts") or []),
                json.dumps(v.get("cut_line")), json.dumps(v.get("title_off")), v.get("title_h"), v.get("title_text"),
                json.dumps(v.get("arrow_off")), json.dumps(v.get("letter_off")))

    # items: (kind, layer, owner, ...) — kinds: line (p0, p1) · arc (c, r, a0deg, a1deg) · circle (c, r) ·
    #        poly (pts) · tri (p0, p1, p2) filled · text (pos, text, height, angle_deg, halign, valign)
    def _border(self, out, W, H):
        L = lambda a, b, layer="BORDER": out.append(("line", layer, None, a, b))
        L((0, 0), (W, 0), "TRIM")
        L((W, 0), (W, H), "TRIM")
        L((W, H), (0, H), "TRIM")
        L((0, H), (0, 0), "TRIM")
        m = MARGIN
        L((m, m), (W - m, m))
        L((W - m, m), (W - m, H - m))
        L((W - m, H - m), (m, H - m))
        L((m, H - m), (m, m))
        # grid zones: numbers along the top and bottom, letters up the sides
        nx = max(2, int(round((W - 2 * m) / 50)))
        ny = max(2, int(round((H - 2 * m) / 50)))
        for i in range(1, nx):
            x = m + (W - 2 * m) * i / nx
            L((x, 0.0 + m * 0.5), (x, m), "BORDER_THIN")
            L((x, H - m), (x, H - m * 0.5), "BORDER_THIN")
        for i in range(nx):
            x = m + (W - 2 * m) * (i + 0.5) / nx
            out.append(("text", "BORDER_TEXT", None, (x, m * 0.5), str(i + 1), 2.5, 0.0, "center", "middle"))
            out.append(("text", "BORDER_TEXT", None, (x, H - m * 0.5), str(i + 1), 2.5, 0.0, "center", "middle"))
        letters = "ABCDEFGHJKLMNP"
        for j in range(1, ny):
            y = m + (H - 2 * m) * j / ny
            L((m * 0.5, y), (m, y), "BORDER_THIN")
            L((W - m, y), (W - m * 0.5, y), "BORDER_THIN")
        for j in range(ny):
            y = m + (H - 2 * m) * (j + 0.5) / ny
            ch = letters[(ny - 1 - j) % len(letters)]
            out.append(("text", "BORDER_TEXT", None, (m * 0.5, y), ch, 2.5, 0.0, "center", "middle"))
            out.append(("text", "BORDER_TEXT", None, (W - m * 0.5, y), ch, 2.5, 0.0, "center", "middle"))

    def title_cells(self):
        """(x, y, w, h, key, label, text height) of the title block cells, x/y from the block's corner."""
        return [
            (0, 24, 120, 12, "title", "Title", 5.0), (120, 24, 60, 12, "number", "Drawing number", 3.5),
            (0, 12, 40, 12, "drawn", "Drawn by", 3.0), (40, 12, 30, 12, "date", "Date", 3.0),
            (70, 12, 25, 12, "scale", "Scale", 3.5), (95, 12, 25, 12, "size", "Size", 3.5),
            (120, 12, 40, 12, "projection", "Projection", 0), (160, 12, 20, 12, "rev", "Rev", 3.5),
            (0, 0, 60, 12, "company", "Company", 3.0), (60, 0, 60, 12, "material", "Material", 3.0),
            (120, 0, 40, 12, "tolerance", "General tolerances", 2.5), (160, 0, 20, 12, "sheet", "Sheet", 3.0),
        ]

    def title_value(self, key):
        if key == "scale":
            return scale_label(float(self.sheet.get("scale", 1.0)))
        if key == "size":
            if self.sheet.get("size") == "custom":
                return "Custom"
            return self.sheet.get("size", "A3")
        if key == "title" and not self.title.get("title"):
            return self.name
        return str(self.title.get(key, ""))

    def _title_block(self, out, W, H):
        x0, y0 = W - MARGIN - TB_W, MARGIN
        L = lambda a, b, layer="TITLE": out.append(("line", layer, None, a, b))
        L((x0, y0), (x0 + TB_W, y0))
        L((x0 + TB_W, y0), (x0 + TB_W, y0 + TB_H))
        L((x0 + TB_W, y0 + TB_H), (x0, y0 + TB_H))
        L((x0, y0 + TB_H), (x0, y0))
        for (cx, cy, cw, ch, key, label, th) in self.title_cells():
            X, Y = x0 + cx, y0 + cy
            L((X, Y), (X + cw, Y), "TITLE_THIN")
            L((X, Y), (X, Y + ch), "TITLE_THIN")
            out.append(("text", "TITLE_LABEL", None, (X + 1.2, Y + ch - 1.2), label, 1.8, 0.0, "left", "top"))
            if key == "projection":
                self._projection_symbol(out, X + cw / 2, Y + ch * 0.42)
                continue
            val = self.title_value(key)
            if val:
                # shrink long text to fit its box
                h = th
                while h > 1.8 and len(val) * h * 0.62 > cw - 3:
                    h -= 0.25
                out.append(("text", "TITLE_TEXT", None, (X + 1.5, Y + 2.2), val, h, 0.0, "left", "baseline"))

    def _projection_symbol(self, out, cx, cy):
        """ISO first- or third-angle projection symbol."""
        first = self.sheet.get("projection", "first") == "first"
        s = 1.0
        d_small, d_big, L_ = 3.2 * s, 6.4 * s, 7.0 * s
        cone_x = cx - 6 if first else cx + 6
        circ_x = cx + 6 if first else cx - 6
        # truncated cone side view, small end on the left
        a0, a1 = cone_x - L_ / 2, cone_x + L_ / 2
        pts = [(a0, cy - d_small / 2), (a1, cy - d_big / 2), (a1, cy + d_big / 2), (a0, cy + d_small / 2)]
        for i in range(4):
            out.append(("line", "TITLE_THIN", None, pts[i], pts[(i + 1) % 4]))
        out.append(("circle", "TITLE_THIN", None, (circ_x, cy), d_big / 2))
        out.append(("circle", "TITLE_THIN", None, (circ_x, cy), d_small / 2))
        for (x, w) in ((cone_x, L_ + 3), (circ_x, d_big + 3)):
            out.append(("line", "CENTER", None, (x - w / 2, cy), (x + w / 2, cy)))
        out.append(("line", "CENTER", None, (circ_x, cy - d_big / 2 - 1.5), (circ_x, cy + d_big / 2 + 1.5)))

    def _view_items(self, out, v):
        if v.get("type") == "detail" and v.get("detail"):
            self._detail_items(out, v)
            return
        cv = self.curves(v)
        layers = [("visible", "VISIBLE")]
        if v.get("hidden"):
            layers.append(("hidden", "HIDDEN"))
        if v.get("tangent"):
            layers.append(("tangent", "TANGENT"))
        o = np.asarray(v["o"], float)
        s = self.view_scale(v)
        T = lambda q: (float(o[0] + s * q[0]), float(o[1] + s * q[1]))
        for key, layer in layers:
            for c in cv.get(key, []):
                if c[0] == "line":
                    out.append(("line", layer, v["id"], T(c[1]), T(c[2])))
                elif c[0] == "circle":
                    a0, a1 = math.degrees(c[3]), math.degrees(c[4])
                    if a1 - a0 >= 359.999:
                        out.append(("circle", layer, v["id"], T(c[1]), c[2] * s))
                    else:
                        out.append(("arc", layer, v["id"], T(c[1]), c[2] * s, a0, a1))
                else:
                    out.append(("poly", layer, v["id"], [T(q) for q in c[1]]))
        if v.get("centre_marks", True):
            marks = {}
            for _c, _ax, r, uv, _i in self.circles_in_view(v, full_only=True):
                k = (round(float(uv[0]), 4), round(float(uv[1]), 4))
                if k not in marks or r > marks[k][0]:
                    marks[k] = (r, uv)
            for r, uv in marks.values():
                C = T(uv)
                ext = r * s + 2.0
                out.append(("line", "CENTER", v["id"], (C[0] - ext, C[1]), (C[0] + ext, C[1])))
                out.append(("line", "CENTER", v["id"], (C[0], C[1] - ext), (C[0], C[1] + ext)))
        bends = (self.source or {}).get("bends") if (self.source or {}).get("flat") else None
        if bends and self.shape is not None:
            # flat pattern: bend lines with their direction / angle / radius, where the sheet is seen face-on
            n = self._sheet_normal()
            _r, _u, dv = self.axes(v)
            if n is not None and abs(abs(float(n @ dv)) - 1) < 1e-6:
                for p0, p1, lab in bends:
                    A, B = T(self.project(v, p0)), T(self.project(v, p1))
                    out.append(("line", "BEND", v["id"], A, B))
                    d = np.subtract(B, A)
                    ang = self._reading_angle(d) if np.linalg.norm(d) > 1e-9 else 0.0
                    rd = np.array([math.cos(math.radians(ang)), math.sin(math.radians(ang))])
                    mid = (np.asarray(A) + np.asarray(B)) / 2 + np.array([-rd[1], rd[0]]) * 0.8
                    out.append(("text", "BEND", v["id"], tuple(mid), lab, 2.5, ang, "center", "bottom"))
        if v.get("type") == "section" and v.get("cut"):
            if (v["cut"].get("path") or []):
                self._section_path_hatch_items(out, v, T)
            else:
                self._hatch_items(out, v, T)
        for bo in v.get("breakouts") or []:
            self._breakout_hatch_items(out, v, T, bo)
            for run in self.breakout_boundary_runs(v, bo):
                out.append(("poly", "BREAKOUT", v["id"], run))
        for ch in self.views:
            if ch.get("parent") != v["id"]:
                continue
            if ch.get("type") == "section" and ch.get("cut"):
                self._cut_line_items(out, v, ch)
            elif ch.get("type") == "detail" and ch.get("detail"):
                c = T(ch["detail"]["c"])
                rr = ch["detail"]["r"] * s
                out.append(("circle", "DETAIL", v["id"], c, rr))
                q = (c[0] + rr * 0.75 + 1.5, c[1] + rr * 0.75 + 1.5)
                out.append(("text", "NOTE", v["id"], q, ch["letter"], TEXT_H * 1.4, 0.0, "left", "bottom"))
        title = self.view_title(v)
        if title:
            if v.get("type") == "section":
                tx, ty, th, _t = self.section_title_pos(v)
                out.append(("text", "NOTE", v["id"], (tx, ty), title, th, 0.0, "center", "top"))
            else:
                x0, y0, x1, _y1 = self.view_box(v)
                out.append(("text", "NOTE", v["id"], ((x0 + x1) / 2, y0 - 6), title, TEXT_H, 0.0, "center", "top"))

    def _hatch_items(self, out, v, T):
        """Hatch the cut faces of a section view: 45° lines, alternating direction from one part to the next."""
        r, u, d = self.axes(v)
        spacing = 2.5 / self.view_scale(v)                   # 2.5 mm apart on the paper, whatever the scale
        p0 = v["cut"]["p0"]
        try:
            groups = K.section_faces(self.view_shape(v), p0, d)
        except Exception:
            return
        for i, fs in enumerate(groups):
            along = _unit(r + u) if i % 2 == 0 else _unit(r - u)
            across = _unit(np.cross(d, along))
            off = spacing * (0.5 if i % 3 == 2 else 0.0)
            for f in fs:
                for P, Q in K.hatch_segments(f, np.asarray(p0) + across * off, along, across, spacing):
                    out.append(("line", "HATCH", v["id"], T(self.project(v, P)), T(self.project(v, Q))))

    def _section_path_hatch_items(self, out, v, T):
        """Hatch a complex section's cut faces (one per path segment plane): 45° lines in the section view,
        lifted onto each face's plane so an inclined segment's hatch still lands at 45° on the paper."""
        r, u, d = self.axes(v)
        spacing = 2.5 / self.view_scale(v)                   # 2.5 mm apart on the paper, whatever the scale
        path, pd = v["cut"]["path"], np.asarray(v["cut"]["pd"], float)
        try:
            groups = K.section_faces_path(self.view_shape(v), path, pd, d)
        except Exception:
            return
        for i, fs in enumerate(groups):
            along2 = _unit(r + u) if i % 2 == 0 else _unit(r - u)      # 45° in the section view
            across2 = _unit(np.cross(d, along2))
            off = spacing * (0.5 if i % 3 == 2 else 0.0)
            for f in fs:
                pl = K.planar_face_plane(f)
                if pl is None:
                    continue
                m, denom = _unit(np.asarray(pl.normal, float)), float(np.asarray(pl.normal, float) @ d)
                if abs(denom) < 1e-6:
                    continue                                           # edge-on connecting plane: no area

                def lift(w, m=m, denom=denom):
                    return w - d * (float(w @ m) / denom)              # in the face plane, projecting to w

                along, across = lift(along2), lift(across2)
                origin = np.asarray(pl.origin, float) + across * off
                for P, Q in K.hatch_segments(f, origin, along, across, spacing * float(np.linalg.norm(across))):
                    out.append(("line", "HATCH", v["id"], T(self.project(v, P)), T(self.project(v, Q))))

    def _silhouette_tris(self, v):
        """The view's silhouette as projected triangles (uv): the model's mesh seen from this view, cached per
        cut shape. None if it can't be had (callers then draw everything)."""
        shp = self.view_shape(v)
        if shp is None:
            return None
        key = (id(shp), tuple(np.round(v["d"], 9)), tuple(np.round(v["up"], 9)))
        cache = self.__dict__.setdefault("_sil_cache", {})
        hit = cache.get(key)
        if hit is not None and hit[0] is shp:
            return hit[1]
        T = None
        try:
            m = K.tessellate(shp)
            verts = np.asarray(m.verts, float)
            tris = np.asarray(m.tris)
            if len(verts) and len(tris):
                T = self.project(v, verts)[tris]
        except Exception:
            T = None
        cache[key] = (shp, T)
        return T

    @staticmethod
    def _in_silhouette(T, pts):
        """Which of the uv points lie inside the projected triangles `T` (the part's outline in this view)."""
        pts = np.asarray(pts, float).reshape(-1, 2)
        if T is None or not len(T):
            return np.ones(len(pts), bool)
        A, B, C = T[:, 0], T[:, 1], T[:, 2]
        lo, hi = T.min(axis=1), T.max(axis=1)
        v0, v1 = B - A, C - A
        den = v0[:, 0] * v1[:, 1] - v0[:, 1] * v1[:, 0]
        ok = np.abs(den) > 1e-12
        out = np.zeros(len(pts), bool)
        for i, q in enumerate(pts):
            cand = ok & (q[0] >= lo[:, 0] - 1e-9) & (q[0] <= hi[:, 0] + 1e-9) \
                & (q[1] >= lo[:, 1] - 1e-9) & (q[1] <= hi[:, 1] + 1e-9)
            if not cand.any():
                continue
            w = q - A[cand]
            dd = den[cand]
            al = (w[:, 0] * v1[cand, 1] - w[:, 1] * v1[cand, 0]) / dd
            be = (v0[cand, 0] * w[:, 1] - v0[cand, 1] * w[:, 0]) / dd
            out[i] = bool(np.any((al >= -1e-9) & (be >= -1e-9) & (al + be <= 1 + 1e-9)))
        return out

    def breakout_boundary_runs(self, v, bo):
        """The broken-out boundary on paper: the (rectangular/circular) contour as a thin straight line, but
        only where it lies on the part — runs of paper points (each run a polyline) that stay inside the view's
        silhouette. Cached per cut shape, breakout, view placement and scale."""
        shp = self.view_shape(v)
        key = (id(shp), v["id"], json.dumps(bo, sort_keys=True), tuple(v["o"]), self.view_scale(v))
        cache = self.__dict__.setdefault("_bo_bnd_cache", {})
        hit = cache.get(key)
        if hit is not None and hit[0] is shp:
            return hit[1]
        raw = [np.asarray(q, float) for q in self.breakout_uv_points(bo)]
        if len(raw) < 3:
            runs = [[tuple(self.to_paper(v, q)) for q in raw]] if raw else []
            cache[key] = (shp, runs)
            return runs
        closed = raw + [raw[0]]
        seg = np.array([float(np.linalg.norm(b - a)) for a, b in zip(closed, closed[1:])])
        total = float(seg.sum())
        if total < 1e-9:
            cache[key] = (shp, [])
            return []
        step = 1.5 / self.view_scale(v)                      # ~1.5 mm on paper
        n = max(24, int(total / step))
        cum = np.concatenate([[0.0], np.cumsum(seg)])
        edges = np.array(closed, float)
        samples = []
        for i in range(n):
            s = total * i / n
            k = min(int(np.searchsorted(cum, s, side="right") - 1), len(seg) - 1)
            a, b = edges[k], edges[k + 1]
            samples.append(a + (b - a) * ((s - cum[k]) / (seg[k] or 1.0)))
        S = np.array(samples)
        mids = (S + np.roll(S, -1, axis=0)) / 2
        inside = self._in_silhouette(self._silhouette_tris(v), mids)
        runs = []
        if inside.all():
            loop = [tuple(self.to_paper(v, q)) for q in S]
            loop.append(loop[0])
            runs = [loop]
        elif inside.any():
            start = int(np.argmax(~inside))                  # begin just after a gap, so runs don't wrap
            idx = [(start + 1 + i) % n for i in range(n)]
            cur = []
            for i in idx:
                if inside[i]:
                    if not cur:
                        cur = [tuple(self.to_paper(v, S[i]))]
                    cur.append(tuple(self.to_paper(v, S[(i + 1) % n])))
                elif len(cur) >= 2:
                    runs.append(cur)
                    cur = []
            if len(cur) >= 2:
                runs.append(cur)
            runs = [r for r in runs if len(r) >= 2]
        cache[key] = (shp, runs)
        return runs

    def _bo_contains(self, bo, uv):
        """Is view point `uv` (model units) inside a breakout contour?"""
        c = bo.get("contour") or {}
        q = np.asarray(uv, float)
        if c.get("kind") == "circle":
            return float(np.linalg.norm(q - np.asarray(c["c"], float))) <= float(c["r"]) + 1e-9
        P = np.asarray(self.breakout_uv_points(bo), float)
        if not len(P):
            return False
        x, y = q
        inside = False
        for (x1, y1), (x2, y2) in zip(P, np.roll(P, -1, axis=0)):
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1 + 1e-300) + x1:
                inside = not inside
        return inside

    def _breakout_hatch_items(self, out, v, T, bo):
        """Hatch a broken-out section's cut faces: the faces created by the cut in its depth plane, inside the
        contour only (a model face that happens to lie in that plane outside the contour stays unhatched)."""
        r, u, d = self.axes(v)
        spacing = 2.5 / self.view_scale(v)
        s = float(bo["depth_ref"]["s"])
        p0 = d * s
        try:
            groups = K.section_faces(self.view_shape(v), p0, d)
        except Exception:
            return
        for i, fs in enumerate(groups):
            along = _unit(r + u) if i % 2 == 0 else _unit(r - u)
            across = _unit(np.cross(d, along))
            off = spacing * (0.5 if i % 3 == 2 else 0.0)
            for f in fs:
                try:
                    cen = K.interior_point(f)
                except Exception:
                    continue
                if not self._bo_contains(bo, self.project(v, cen)):
                    continue
                for P, Q in K.hatch_segments(f, p0 + across * off, along, across, spacing):
                    out.append(("line", "HATCH", v["id"], T(self.project(v, P)), T(self.project(v, Q))))

    def _cut_line_items(self, out, parent, sec):
        """The cutting line on the parent view: chain line with thick ends, arrows showing which way you look,
        and the section's letter at each end. The line is editable: its ends are stored in the section view."""
        pd_uv = self.project(parent, np.asarray(sec["d"], float))          # towards the section's viewer
        if np.linalg.norm(pd_uv) < 1e-9:
            return
        nd = _unit(pd_uv)
        ld = np.array([-nd[1], nd[0]])
        cl = sec.get("cut_line")
        P0 = None
        if cl is not None:
            PTS = [self.to_paper(parent, q) for q in self._cut_line_uv_pts(sec)]
            P0 = PTS[0]
        else:
            P0 = self.to_paper(parent, self.project(parent, sec["cut"]["p0"]))
            x0, y0, x1, y1 = self.view_box(parent)
            corners = np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]]) - P0
            ts = corners @ ld
            t0, t1 = float(ts.min()) - 5.0, float(ts.max()) + 5.0
            PTS = [P0 + ld * t0, P0 + ld * t1]
        A, B = PTS[0], PTS[-1]
        owner = parent["id"]
        for P, Q in zip(PTS, PTS[1:]):
            out.append(("line", "CUT", owner, tuple(P), tuple(Q)))
        for i, P in enumerate(PTS):                      # thick marks at the bends of a complex section
            if 0 < i < len(PTS) - 1:
                for Q in (PTS[i - 1], PTS[i + 1]):
                    d = _unit(np.asarray(Q, float) - P)
                    out.append(("line", "CUT_THICK", owner, tuple(P), tuple(P + d * 6.0)))
        letter = (cl.get("letter") if cl else None) or sec.get("letter") or "A"
        letter_h = float(cl.get("letter_h") if cl else 0.0) or TEXT_H * 1.4
        arrow_off = sec.get("arrow_off") or {}
        letter_off = sec.get("letter_off") or {}
        ends = (("a", A, _unit(PTS[1] - PTS[0])), ("b", B, _unit(PTS[-2] - PTS[-1]))) if len(PTS) > 1 else \
            (("a", A, ld), ("b", B, -ld))
        for key, E, inward in ends:
            ao = np.asarray(arrow_off.get(key) or [0.0, 0.0], float)
            lo = np.asarray(letter_off.get(key) or [0.0, 0.0], float)
            out.append(("line", "CUT_THICK", owner, tuple(E), tuple(E + inward * 6.0)))
            tail = E + nd * 8.0 + ao                       # arrow from the viewer's side onto the line
            out.append(("line", "CUT_THICK", owner, tuple(tail), tuple(E + nd * ARROW_L + ao)))
            self._arrow(out, owner, tuple(E + ao), -nd)
            out.append(("text", "NOTE", owner, tuple(E + nd * (8.0 + 1.5) + lo), letter, letter_h, 0.0,
                        "center", "bottom" if nd[1] >= 0 else "top"))

    def _detail_items(self, out, v):
        """A detail view: everything the parent view shows inside the circle (edges, hatching, centre lines),
        enlarged, with the circle as its boundary and its title underneath."""
        parent = self.view(v.get("parent"))
        if parent is None:
            return
        c, rad = np.asarray(v["detail"]["c"], float), float(v["detail"]["r"])
        o, s = np.asarray(v["o"], float), self.view_scale(v)
        po, ps = np.asarray(parent["o"], float), self.view_scale(parent)
        back = lambda q: (np.asarray(q, float) - po) / ps                    # parent paper -> model view coords
        T = lambda q: (float(o[0] + s * q[0]), float(o[1] + s * q[1]))
        for it in self._parent_picture(parent):
            kind, layer = it[0], it[1]
            if kind == "line":
                pts = [back(it[3]), back(it[4])]
            elif kind == "poly":
                pts = [back(q) for q in it[3]]
            elif kind in ("circle", "arc"):
                cc, rr = back(it[3]), it[4] / ps
                a0, a1 = (0.0, 360.0) if kind == "circle" else (it[5], it[6])
                ts = np.radians(np.linspace(a0, a1, max(12, int(abs(a1 - a0) / 360 * 96)) + 1))
                pts = list(np.stack([cc[0] + rr * np.cos(ts), cc[1] + rr * np.sin(ts)], axis=1))
            else:
                continue
            for piece in _clip_to_circle(pts, c, rad):
                if len(piece) == 2:
                    out.append(("line", layer, v["id"], T(piece[0]), T(piece[1])))
                else:
                    out.append(("poly", layer, v["id"], [T(q) for q in piece]))
        out.append(("circle", "DETAIL", v["id"], T(c), rad * s))
        x0, y0, x1, _y1 = self.view_box(v)
        out.append(("text", "NOTE", v["id"], ((x0 + x1) / 2, y0 - 6), self.view_title(v), TEXT_H, 0.0,
                    "center", "top"))

    def _parent_picture(self, parent):
        """The drawing of a view's model (edges, hatching, centre lines — not its labels or the markers of other
        views), cached while that view is unchanged. Detail views are cut out of it."""
        cache = self.__dict__.setdefault("_picture_cache", {})
        key = self._view_key(parent)
        hit = cache.get(parent["id"])
        if hit is not None and hit[0] == key:
            return hit[1]
        lst = []
        self._view_items(lst, parent)
        keep = {"VISIBLE", "HIDDEN", "TANGENT", "HATCH", "CENTER", "BEND"}
        pic = [it for it in lst if it[1] in keep and it[0] in ("line", "poly", "circle", "arc")]
        cache[parent["id"]] = (key, pic)
        return pic

    def _surf_items(self, out, a):
        """A surface-finish symbol on an edge: its point sits on the edge at `t` along it (so it follows the edge
        when the model changes), the arm runs to the right (mirrored to the left if `mirror`), and the value
        (e.g. "Ra 1.6") is written under the arm, beside the long leg. `flip` puts it under the edge instead of
        over it; `angle` rotates the whole symbol around its point (degrees).

        The symbol itself follows GOST 2.309 / ISO 1302: two legs of unequal length, each at 60 degrees to the
        surface (30 degrees from the perpendicular through the point), the long leg twice the height of the short
        one (ISO heights H2 = 2*H1; `height` here is the long leg's height, as the whole symbol's height before).
        For "remove" a horizontal bar joins the short leg's top to the long leg at the same height, closing a
        triangle there while the long leg runs on past it to the arm. For "nop" a circle sits inside the V,
        tangent to both legs, and that is all: no arm and no value is written for it (the stored value is kept, so
        switching the type back brings the text back). Mirroring swaps the legs and the arm's side."""
        own = a["id"]
        pos = a.get("pos")
        if isinstance(pos, (list, tuple)) and len(pos) >= 2:
            V0 = np.asarray(pos, float)                  # free symbol: no edge it follows
            layer = "NOTE"
        else:
            v = self.view(a.get("view"))
            if v is None or not isinstance(a.get("a"), dict) or not isinstance(a.get("b"), dict):
                return
            lost = any(isinstance(a.get(k), dict) and a[k].get("lost") for k in ("a", "b"))
            layer = "DIM_LOST" if lost else "NOTE"
            A = self.to_paper(v, self.end_uv(v, a["a"]))
            B = self.to_paper(v, self.end_uv(v, a["b"]))
            t = float(min(1.0, max(0.0, a.get("t", 0.5))))
            V0 = A + (B - A) * t                       # the symbol's point, on the edge
        h = float(a.get("height", 8.0) or 8.0)
        sx = -1.0 if a.get("mirror") else 1.0      # arm to the left when mirrored to the other side
        sy = -1.0 if a.get("flip") else 1.0        # arms downward when the symbol sits under the edge
        ang = math.radians(float(a.get("angle", 0.0) or 0.0))
        ca, sa = math.cos(ang), math.sin(ang)

        def R(x, y):  # local offset -> paper point, rotated by angle around the symbol point
            return V0 + np.array([ca * x - sa * y, sa * x + ca * y])

        tan30 = 0.5773502691896258               # legs at 60 degrees to the surface: horizontal offset per unit height
        hs = 0.5 * h                             # short leg's height (the long leg's is h, so H2 = 2*H1)
        short_top = R(-sx * tan30 * hs, sy * hs)
        long_top = R(sx * tan30 * h, sy * h)
        L = lambda p, q: out.append(("line", layer, own, tuple(p), tuple(q)))       # noqa: E731
        L(short_top, V0)
        L(V0, long_top)
        if a.get("symbol", "basic") == "nop":      # removal prohibited: the circle in the V, and nothing else (no arm, no value)
            r = 0.4 * hs                           # centre on the V's axis at 2r from the point, so it touches both legs
            out.append(("circle", layer, own, tuple(R(0.0, sy * 2 * r)), r))
            return
        value = str(a.get("value", "Ra 1.6"))
        text_h = max(2.0, h * 0.45)
        # the arm (the shelf over the value) runs from the top of the long leg, past the whole value written under it
        shelf = max(1.4 * h, 0.25 * h + len(value) * text_h * 0.62 + 0.25 * h)
        arm_end = R(sx * tan30 * h + sx * shelf, sy * h)
        L(long_top, arm_end)
        if a.get("symbol", "basic") == "remove":   # removal required: a bar closing the triangle at the short leg's height
            L(short_top, R(sx * tan30 * hs, sy * hs))
        text_ang = float(a.get("angle", 0.0) or 0.0)
        va = "top" if sy > 0 else "bottom"         # the value hangs under the arm, towards the point
        if sx > 0:
            tpos, ha = R(tan30 * h + 0.25 * h, sy * h - sy * 0.12 * h), "left"
        else:
            tpos, ha = R(-tan30 * h - 0.25 * h, sy * h - sy * 0.12 * h), "right"
        out.append(("text", layer, own, tuple(tpos), value, text_h, text_ang, ha, va))

    def _note_items(self, out, a):
        lines = str(a.get("text", "")).split("\n")
        h = float(a.get("height", TEXT_H))
        x, y = a["pos"]
        font = a.get("font")
        bold = bool(a.get("bold"))
        italic = bool(a.get("italic"))
        hexcol = a.get("color")
        for i, ln in enumerate(lines):
            out.append(("text", "NOTE", a["id"], (x, y - i * h * 1.6), ln, h, 0.0, "left", "top",
                        font, bold, italic, hexcol))

    def _arrow(self, out, owner, tip, direction):
        """Filled arrowhead with its tip at `tip`, pointing along `direction`."""
        d = _unit(direction)
        n = np.array([-d[1], d[0]])
        tip = np.asarray(tip, float)
        base = tip - d * ARROW_L
        out.append(("tri", "DIM", owner, tuple(tip), tuple(base + n * ARROW_W), tuple(base - n * ARROW_W)))

    @staticmethod
    def _reading_angle(d):
        ang = math.degrees(math.atan2(d[1], d[0]))
        while ang > 90.0001:
            ang -= 180
        while ang <= -89.9999:
            ang += 180
        return ang

    def _axis_items(self, out, a):
        """Centre lines of an "axis" annotation: a line through a round element's centre along its axis (a
        crosshair where the axis points at the viewer), or the line joining/midway between two elements.
        Layer CENTER, so they print and export like other centre lines. Endpoints follow the view/sketch."""
        own = a["id"]
        kind = a.get("kind")
        ext = float(a["ext"]) if a.get("ext") is not None else 3.0   # extension past the element (mm; auto = 3)
        ea = float(a["ext_a"]) if a.get("ext_a") is not None else ext   # per-end extensions (dragged ends)
        eb = float(a["ext_b"]) if a.get("ext_b") is not None else ext

        def line(p, q):
            if np.linalg.norm(np.asarray(p, float) - np.asarray(q, float)) > 1e-9:
                out.append(("line", "CENTER", own, tuple(p), tuple(q)))

        def seg_through(c1, c2, ext1, ext2):
            c1, c2 = np.asarray(c1, float), np.asarray(c2, float)
            u = _unit(c2 - c1)
            if np.linalg.norm(u) < 1e-9:
                return
            line(c1 - u * ext1, c2 + u * ext2)

        def midline(A1, B1, A2, B2, ext_a, ext_b):
            """The line midway between two parallel lines, running parallel to them past both their ends."""
            A1, B1, A2, B2 = (np.asarray(q, float) for q in (A1, B1, A2, B2))
            d = _unit(B1 - A1)
            if np.linalg.norm(d) < 1e-9:
                return
            M = ((A1 + B1) / 2 + (A2 + B2) / 2) / 2
            ss = [float(q @ d) for q in (A1, B1, A2, B2)]
            sM = float(M @ d)
            line(M + d * (min(ss) - sM - ext_a), M + d * (max(ss) - sM + ext_b))

        if kind in ("circle", "middle", "middle_lines"):
            v = self.view(a.get("view"))
            if v is None or self.shape is None:
                return
            s = self.view_scale(v)
            if kind == "circle":
                end = a["a"]
                uv = self.end_uv(v, end)
                C = self.to_paper(v, uv)
                C3 = np.asarray(end.get("p") or (0, 0, 0), float)
                d3 = np.asarray(a.get("dir") or (0, 0, 1), float)
                u2 = self.project(v, C3 + d3) - self.project(v, C3)
                Rp = float(end.get("r") or 0) * s
                if np.linalg.norm(u2) < 0.05:              # axis at the viewer: a centre cross
                    line((C[0] - Rp - ea * s, C[1]), (C[0] + Rp + eb * s, C[1]))
                    line((C[0], C[1] - Rp - ea * s), (C[0], C[1] + Rp + eb * s))
                else:
                    lo, hi = self._bbox()
                    corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1])
                                        for z in (lo[2], hi[2])])
                    ss = corners @ _unit(d3)
                    sc = float(C3 @ _unit(d3))
                    P1 = self.to_paper(v, self.project(v, C3 + _unit(d3) * (float(ss.min()) - ea - sc)))
                    P2 = self.to_paper(v, self.project(v, C3 + _unit(d3) * (float(ss.max()) + eb - sc)))
                    line(P1, P2)
                return
            if kind == "middle":
                C1 = self.to_paper(v, self.end_uv(v, a["a"]))
                C2 = self.to_paper(v, self.end_uv(v, a["b"]))
                seg_through(C1, C2, (float(a["a"].get("r") or 0) + ea) * s, (float(a["b"].get("r") or 0) + eb) * s)
                return
            A1 = self.to_paper(v, self.end_uv(v, a["a"]))
            B1 = self.to_paper(v, self.end_uv(v, a["b"]))
            A2 = self.to_paper(v, self.end_uv(v, a["c"]))
            B2 = self.to_paper(v, self.end_uv(v, a["d"]))
            midline(A1, B1, A2, B2, ea * s, eb * s)
            return
        # sheet-sketch axes: elements of a sketch drawn on the sheet, in paper mm
        entry = self.sketch(a.get("sketch"))
        if entry is None:
            return
        from .sketch import Sketch
        sk = Sketch.from_dict(entry.get("sketch") or {})
        off = np.asarray(entry.get("pos") or [0.0, 0.0], float)

        def pt(ref):
            if not isinstance(ref, dict):
                return None
            q = sk.points.get(ref.get("pid")) if ref.get("pid") else None
            if q is None:
                q = ref.get("snap")
            return None if q is None else np.asarray(q, float) + off

        def radius(ref, eid, stored):
            e = sk.entities.get(eid) if eid else None
            return float(e["r"]) if e is not None and "r" in e else float(stored or 0.0)

        if kind == "sk_circle":
            C = pt(a.get("a"))
            if C is None:
                return
            R = radius(a.get("a"), a.get("eid"), a.get("r"))
            line((C[0] - R - ea, C[1]), (C[0] + R + eb, C[1]))
            line((C[0], C[1] - R - ea), (C[0], C[1] + R + eb))
        elif kind == "sk_middle":
            C1, C2 = pt(a.get("a")), pt(a.get("b"))
            if C1 is None or C2 is None:
                return
            seg_through(C1, C2, radius(a.get("a"), a.get("eid1"), a.get("r1")) + ea,
                        radius(a.get("b"), a.get("eid2"), a.get("r2")) + eb)
        elif kind == "sk_middle_lines":
            A1, B1, A2, B2 = pt(a.get("a")), pt(a.get("b")), pt(a.get("c")), pt(a.get("d"))
            if None in (A1, B1, A2, B2):
                return
            midline(A1, B1, A2, B2, ea, eb)

    def _dim_items(self, out, a):
        g = self.dim_geometry(a)
        if g is None:
            return
        kind, data, value = g
        lost = any(isinstance(a.get(k), dict) and a[k].get("lost") for k in ("a", "a2", "b", "b2"))
        layer = "DIM_LOST" if lost else "DIM"
        own = a["id"]
        text = self.dim_text(a, value, tol=False)
        tol_pieces = self._tol_pieces(a, value)
        pos = np.asarray(a.get("pos", [0, 0]), float)
        off = np.asarray(a.get("text_off", [0.0, 0.0]), float)
        if kind == "lin":
            A, B, o = data
            A, B = np.asarray(A, float), np.asarray(B, float)
            if o == "h":
                u = np.array([1.0, 0.0])
            elif o == "v":
                u = np.array([0.0, 1.0])
            else:
                u = _unit(B - A)
                if np.linalg.norm(B - A) < 1e-9:
                    u = np.array([1.0, 0.0])
            n = np.array([-u[1], u[0]])
            A2 = A + n * float((pos - A) @ n)
            B2 = B + n * float((pos - B) @ n)
            # extension lines (with a small gap at the part, running a little past the dimension line)
            for P0, P1 in ((A, A2), (B, B2)):
                e = P1 - P0
                L = float(np.linalg.norm(e))
                if L > GAP + 0.2:
                    ed = e / L
                    out.append(("line", layer, own, tuple(P0 + ed * GAP), tuple(P1 + ed * OVERSHOOT)))
            span = B2 - A2
            Ls = float(np.linalg.norm(span))
            sd = span / Ls if Ls > 1e-9 else u
            if Ls >= 2 * ARROW_L + 2:
                out.append(("line", layer, own, tuple(A2), tuple(B2)))
                self._arrow(out, own, A2, -sd)
                self._arrow(out, own, B2, sd)
            else:
                # too tight: arrows outside, pointing in
                out.append(("line", layer, own, tuple(A2 - sd * (ARROW_L + 4)), tuple(B2 + sd * (ARROW_L + 4))))
                self._arrow(out, own, A2, sd)
                self._arrow(out, own, B2, -sd)
            ang = self._reading_angle(sd)
            rd = np.array([math.cos(math.radians(ang)), math.sin(math.radians(ang))])
            up = np.array([-rd[1], rd[0]])
            t = float((pos - A2) @ sd)
            if 0 <= t <= Ls:
                at = (A2 + B2) / 2
            else:
                at = A2 + sd * t
            at = at + up * 0.8 + off
            out.append(("text", layer, own, tuple(at), text, TEXT_H, ang, "center", "bottom"))
            self._tol_items(out, layer, own, at, ang, text, tol_pieces)
            return
        if kind == "ang":
            X, R, lo_r, hi_r = data
            X = np.asarray(X, float)
            for ray_a in (lo_r, hi_r):            # extension lines from the corner out to the arc, past it a little
                d = np.array([math.cos(ray_a), math.sin(ray_a)])
                out.append(("line", layer, own, tuple(X + d * GAP), tuple(X + d * (R + OVERSHOOT))))
            nseg = max(8, int(math.degrees(hi_r - lo_r) / 3))
            pts = [tuple(X + R * np.array([math.cos(t), math.sin(t)])) for t in np.linspace(lo_r, hi_r, nseg + 1)]
            out.append(("poly", layer, own, pts))
            for ray_a, sgn in ((lo_r, -1.0), (hi_r, 1.0)):     # arrowheads on the arc, pointing along it
                tang = np.array([-math.sin(ray_a), math.cos(ray_a)]) * sgn
                self._arrow(out, own, X + R * np.array([math.cos(ray_a), math.sin(ray_a)]), tang)
            mid = (lo_r + hi_r) / 2
            tang = np.array([-math.sin(mid), math.cos(mid)])
            at = X + R * np.array([math.cos(mid), math.sin(mid)]) \
                + np.array([math.cos(mid), math.sin(mid)]) * 0.8 + off
            ang = self._reading_angle(tang)
            out.append(("text", layer, own, tuple(at), text, TEXT_H, ang, "center", "bottom"))
            self._tol_items(out, layer, own, at, ang, text, tol_pieces)
            return
        C, R = data
        C = np.asarray(C, float)
        dv = pos - C
        dist = float(np.linalg.norm(dv))
        u = dv / dist if dist > 1e-9 else np.array([0.7071, 0.7071])
        E = C + u * R
        tw = len(text) * TEXT_H * 0.62
        if dist > R + 0.5:
            # leader from outside: arrow touching the circle, a line out to the text, and a short shoulder
            if kind == "dia":
                E2 = C - u * R
                out.append(("line", layer, own, tuple(E2), tuple(pos)))
                self._arrow(out, own, E, u)
                self._arrow(out, own, E2, -u)
            else:
                out.append(("line", layer, own, tuple(C), tuple(pos)))
                self._arrow(out, own, E, u)
            right = 1.0 if u[0] >= 0 else -1.0
            sh_end = pos + np.array([right * (tw + 2), 0.0])
            out.append(("line", layer, own, tuple(pos), tuple(sh_end)))
            at_d = np.array([pos[0] + right * (tw / 2 + 1), pos[1] + 0.8]) + off
            out.append(("text", layer, own, tuple(at_d), text, TEXT_H, 0.0, "center", "bottom"))
            self._tol_items(out, layer, own, at_d, 0.0, text, tol_pieces)
        else:
            if kind == "dia":
                E2 = C - u * R
                out.append(("line", layer, own, tuple(E2), tuple(E)))
                self._arrow(out, own, E, u)
                self._arrow(out, own, E2, -u)
            else:
                out.append(("line", layer, own, tuple(C), tuple(E)))
                self._arrow(out, own, E, u)
            ang = self._reading_angle(u)
            rd = np.array([math.cos(math.radians(ang)), math.sin(math.radians(ang))])
            up = np.array([-rd[1], rd[0]])
            at_d = pos + up * 0.8 + off
            out.append(("text", layer, own, tuple(at_d), text, TEXT_H, ang, "center", "bottom"))
            self._tol_items(out, layer, own, at_d, ang, text, tol_pieces)

    # ------------------------------------------------------------------ files
    def to_json(self, embed=True):
        d = {"format": FILE_FORMAT, "version": FILE_VERSION, "name": self.name, "uid": self.uid,
             "source": copy.deepcopy(self.source), "sheet": self.sheet, "title": self.title,
             "views": self.views, "annots": self.annots, "bom": self.bom,
             "sketches": getattr(self, "sketches", []),
             "layers": getattr(self, "layers", []), "current_layer": getattr(self, "current_layer", "0")}
        if embed and self.shape is not None:
            try:
                raw = K.shape_to_brep(self.shape)
                d["_brep"] = base64.b64encode(raw).decode()
                # the exact views, so reopening doesn't have to work them out again
                import hashlib
                saved = []
                for v in self.views:
                    ex = K.hlr_cached(self.shape, v["d"], v["up"])
                    if ex is not None:
                        saved.append({"d": v["d"], "up": v["up"], "curves": ex})
                if saved:
                    d["_views"] = {"model": hashlib.sha1(raw).hexdigest(), "views": saved}
            except Exception:
                pass
        if self.path and d["source"] and d["source"].get("path"):
            try:
                d["source"]["relpath"] = os.path.relpath(d["source"]["path"],
                                                         os.path.dirname(os.path.abspath(self.path)))
            except ValueError:
                pass
        return json.dumps(d, indent=1)

    def save(self, path=None):
        self.path = path or self.path
        txt = self.to_json()
        tmp = self.path + ".tmp"
        with open(tmp, "w") as fh:
            fh.write(txt)
        os.replace(tmp, self.path)
        self.dirty = False

    @staticmethod
    def load(path, resolver=None, hlr_async=None):
        with open(path) as fh:
            d = json.load(fh)
        return DrawingDoc.from_dict(d, path, resolver, hlr_async)

    @staticmethod
    def from_dict(d, path=None, resolver=None, hlr_async=None, refresh=True):
        """A drawing from its file contents (what load() reads, and what a FreeShape script builds)."""
        if d.get("format") != FILE_FORMAT:
            raise K.KernelError("Not a FreeShape drawing")
        g = DrawingDoc()
        g.name = d.get("name", "Drawing 1")
        g.uid = d.get("uid") or g.uid
        g.source = d.get("source")
        g.sheet.update(d.get("sheet", {}))
        g.title.update(d.get("title", {}))
        g.views = d.get("views", [])
        g.annots = d.get("annots", [])
        g.sketches = d.get("sketches", []) or []     # (drawings saved before sheet sketches have none)
        from .document import Document as _Doc
        g.layers = _Doc._normalize_layers(d.get("layers"))
        g.current_layer = d.get("current_layer") if g.layer(d.get("current_layer")) else "0"
        g.bom = d.get("bom", [])
        g.path = path
        src = g.source or {}
        if path and src.get("relpath") and not (src.get("path") and os.path.exists(src["path"])):
            cand = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(path)), src["relpath"]))
            if os.path.exists(cand):
                src["path"] = cand
        if d.get("_brep"):
            try:
                g._fallback = K.shape_from_brep(base64.b64decode(d["_brep"]))
            except Exception:
                g._fallback = None
        nums = [int("".join(c for c in x["id"] if c.isdigit()) or 0) for x in g.views + g.annots + g.sketches]
        nums += [int("".join(c for c in b["id"] if c.isdigit()) or 0)
                 for v in g.views for b in v.get("breakouts", [])]
        g._counter = max(nums + [0])
        g._saved_views = d.get("_views")
        g.resolver = resolver
        g.hlr_async = hlr_async
        if refresh:
            g.refresh(notify=False)
        return g

    def _use_saved_views(self):
        """Reuse the exact views stored in the file when the model is the same as when it was saved."""
        sv, self._saved_views = self._saved_views, None
        if not sv or self.shape is None:
            return
        try:
            import hashlib
            if hashlib.sha1(K.shape_to_brep(self.shape)).hexdigest() != sv.get("model"):
                return
            for item in sv.get("views", []):
                K.hlr_store(self.shape, item["d"], item["up"], item["curves"])
        except Exception:
            pass


# =========================================================================== export
LAYER_STYLE = {
    # layer: (pen width mm, dash pattern in mm or None, DXF colour, DXF linetype)
    "TRIM": (0.1, None, 8, "CONTINUOUS"),
    "BORDER": (0.7, None, 7, "CONTINUOUS"),
    "BORDER_THIN": (0.35, None, 7, "CONTINUOUS"),
    "BORDER_TEXT": (0.25, None, 7, "CONTINUOUS"),
    "TITLE": (0.5, None, 7, "CONTINUOUS"),
    "TITLE_THIN": (0.25, None, 7, "CONTINUOUS"),
    "TITLE_LABEL": (0.18, None, 8, "CONTINUOUS"),
    "TITLE_TEXT": (0.25, None, 7, "CONTINUOUS"),
    "VISIBLE": (0.5, None, 7, "CONTINUOUS"),
    "HIDDEN": (0.25, (3.0, 1.5), 8, "DASHED"),
    "TANGENT": (0.18, None, 8, "CONTINUOUS"),
    "CENTER": (0.18, (8.0, 1.5, 1.5, 1.5), 1, "CENTER"),
    "DIM": (0.18, None, 3, "CONTINUOUS"),
    "DIM_LOST": (0.18, None, 1, "CONTINUOUS"),
    "NOTE": (0.25, None, 7, "CONTINUOUS"),
    "BEND": (0.18, (6.0, 1.5, 1.5, 1.5), 1, "CENTER"),
    "HATCH": (0.18, None, 8, "CONTINUOUS"),
    "CUT": (0.25, (8.0, 1.5, 1.5, 1.5), 7, "CENTER"),
    "CUT_THICK": (0.7, None, 7, "CONTINUOUS"),
    "DETAIL": (0.25, None, 7, "CONTINUOUS"),
    "BOM": (0.25, None, 7, "CONTINUOUS"),
    "BOM_THICK": (0.5, None, 7, "CONTINUOUS"),
    "BALLOON": (0.25, None, 7, "CONTINUOUS"),
    "SKETCH": (0.35, None, 7, "CONTINUOUS"),
    "BREAKOUT": (0.18, None, 8, "CONTINUOUS"),
}


def sketch_layer_style(doc, name):
    """(width mm, dash pattern in mm or None, hex colour) for a sheet sketch layer's items ("SK:<name>"), or
    None if the drawing has no such layer. The style a closed sheet sketch keeps on the sheet and in exports."""
    lay = doc.layer(name) if doc is not None and getattr(doc, "layer", None) else None
    if lay is None:
        return None
    dash = {"Dashed": (3.0, 1.5), "Center": (8.0, 1.5, 1.5, 1.5)}.get(lay.get("linetype"))
    return (float(lay.get("width") or 0.0) or LAYER_STYLE["SKETCH"][0], dash, lay.get("color") or "")


_ACI = {1: (255, 0, 0), 2: (255, 255, 0), 3: (0, 255, 0), 4: (0, 255, 255), 5: (0, 0, 255),
        6: (255, 0, 255), 7: (255, 255, 255), 8: (128, 128, 128), 9: (192, 192, 192)}


def _sk_dxf_name(layer):
    """A sheet-sketch item layer's DXF name: "SK:<name>" -> "SK_<name>" (':' is not allowed in a DXF layer name)."""
    return "".join(c if c.isalnum() or c in "_-" else "_" for c in layer)


def _aci_color(hex_color):
    """Nearest AutoCAD colour index for a '#rrggbb' layer colour (7 = white/black when unset or unparsable)."""
    s = str(hex_color or "").strip().lstrip("#")
    try:
        if len(s) == 3:
            s = "".join(c * 2 for c in s)
        rgb = tuple(int(s[i:i + 2], 16) for i in (0, 2, 4)) if len(s) == 6 else None
    except ValueError:
        rgb = None
    if rgb is None:
        return 7
    return min(_ACI, key=lambda k: sum((a - b) ** 2 for a, b in zip(rgb, _ACI[k])))


def export_dxf(doc: DrawingDoc, path, full_size=False):
    """Write the sheet as a DXF file for AutoCAD.
    full_size: scale everything so the views are at true size (1:1 model units) instead of paper size.
    With ezdxf installed (normally it is): AutoCAD 2010 DXF with real, editable AutoCAD dimensions and an Arial
    text style. Without it: a plain R12 DXF with the dimensions drawn as lines and text."""
    try:
        import ezdxf  # noqa: F401
    except ImportError:
        return _export_dxf_r12(doc, path, full_size)
    return _export_dxf_ezdxf(doc, path, full_size)



def _dxf_mapping(doc: DrawingDoc, full_size: bool):
    """How paper points of each thing on the sheet go into the DXF: owner (None, a view id or an annotation id) ->
    (point map, length factor, the scale its model sizes are drawn at on paper). On paper size everything stays put.
    Full size: the border and notes scale by 1 / sheet scale as before, and each view is drawn at true size about
    its own place — a view at its own scale (a detail view, or one given a scale in its properties) too, so every
    view measures 1:1 in the DXF."""
    sc = float(doc.sheet.get("scale", 1.0) or 1.0)
    k = 1.0 / sc if full_size else 1.0
    views = {v["id"]: v for v in doc.views}
    view_of = {a["id"]: views.get(a.get("view")) for a in doc.annots}

    def for_view(v):
        vs = doc.view_scale(v)
        if not full_size:
            return (lambda p: (float(p[0]), float(p[1]))), 1.0, vs
        o = np.asarray(v["o"], float)
        return (lambda p: tuple(float(x) for x in (o * k + (np.asarray(p, float)[:2] - o) / vs))), 1.0 / vs, vs

    sheet = ((lambda p: (float(p[0]) * k, float(p[1]) * k)), k, sc)

    def mapping(owner):
        v = views.get(owner) or view_of.get(owner)
        return for_view(v) if v is not None else sheet
    return mapping, k


def _export_dxf_ezdxf(doc: DrawingDoc, path, full_size=False):
    import ezdxf
    from ezdxf.enums import TextEntityAlignment
    mapping, k = _dxf_mapping(doc, full_size)
    out = ezdxf.new("R2010", setup=False)
    out.units = ezdxf.units.MM
    out.header["$MEASUREMENT"] = 1
    out.header["$LUNITS"] = 2
    out.header["$LTSCALE"] = k
    out.header["$PSLTSCALE"] = 0
    W, H = doc.sheet_size()
    out.header["$LIMMIN"] = (0, 0)
    out.header["$LIMMAX"] = (W * k, H * k)
    from .dxf import LINETYPES
    for name, (desc, pat) in LINETYPES.items():
        if pat and name not in out.linetypes:
            out.linetypes.add(name, pattern=[sum(abs(x) for x in pat)] + list(pat), description=desc)
    std = out.styles.get("Standard")
    std.dxf.font = "arial.ttf"
    for name, (_wd, _dash, col, lt) in LAYER_STYLE.items():
        if name == "TRIM":
            continue
        out.layers.add(name, color=col, linetype=lt if lt in out.linetypes else "Continuous")
    for name in {it[1] for it in doc.items() if it[1].startswith("SK:")}:   # sheet-sketch layers
        lay = doc.layer(name[3:])
        if lay is not None:
            lt = str(lay.get("linetype", "Continuous")).upper()
            out.layers.add(_sk_dxf_name(name), color=_aci_color(lay.get("color")),
                           linetype=lt if lt in out.linetypes else "Continuous")
    msp = out.modelspace()
    dim_ids = {a["id"] for a in doc.annots if a["type"] not in ("note", "surf", "axis")}
    align = {("left", "baseline"): TextEntityAlignment.LEFT, ("left", "bottom"): TextEntityAlignment.BOTTOM_LEFT,
             ("left", "middle"): TextEntityAlignment.MIDDLE_LEFT, ("left", "top"): TextEntityAlignment.TOP_LEFT,
             ("center", "baseline"): TextEntityAlignment.CENTER,
             ("center", "bottom"): TextEntityAlignment.BOTTOM_CENTER,
             ("center", "middle"): TextEntityAlignment.MIDDLE_CENTER,
             ("center", "top"): TextEntityAlignment.TOP_CENTER, ("right", "baseline"): TextEntityAlignment.RIGHT,
             ("right", "bottom"): TextEntityAlignment.BOTTOM_RIGHT,
             ("right", "middle"): TextEntityAlignment.MIDDLE_RIGHT, ("right", "top"): TextEntityAlignment.TOP_RIGHT}
    for it in doc.items():
        kind, layer, owner = it[0], it[1], it[2]
        if layer == "TRIM" or owner in dim_ids:
            continue
        S, f, _vs = mapping(owner)
        at = {"layer": _sk_dxf_name(layer)}
        if kind == "line":
            msp.add_line(S(it[3]), S(it[4]), dxfattribs=at)
        elif kind == "circle":
            msp.add_circle(S(it[3]), it[4] * f, dxfattribs=at)
        elif kind == "arc":
            msp.add_arc(S(it[3]), it[4] * f, it[5], it[6], dxfattribs=at)
        elif kind == "poly":
            msp.add_lwpolyline([S(q) for q in it[3]], dxfattribs=at)
        elif kind == "tri":
            msp.add_solid([S(it[3]), S(it[4]), S(it[5])], dxfattribs=at)
        elif kind == "text":
            _k, _l, _o, pos, txt, h, ang, ha, va = it[:9]
            t = msp.add_text(txt, height=h * k, rotation=ang, dxfattribs={**at, "style": "Standard"})
            t.set_placement(S(pos), align=align.get((ha, va), TextEntityAlignment.LEFT))
    # real AutoCAD dimensions: they measure the paper, so DIMLFAC turns that back into model sizes
    for a in doc.annots:
        if a["type"] in ("note", "surf"):
            continue
        S, f, vs = mapping(a["id"])
        try:
            _ezdxf_dim(doc, msp, a, k, S, f, vs, full_size)
        except Exception:
            # if AutoCAD-style can't be made for this one, draw it as lines and text like on screen
            items = []
            doc._dim_items(items, a)
            for it in items:
                at = {"layer": it[1]}
                if it[0] == "line":
                    msp.add_line(S(it[3]), S(it[4]), dxfattribs=at)
                elif it[0] == "poly":            # an angular dimension's arc
                    msp.add_lwpolyline([S(q) for q in it[3]], dxfattribs=at)
                elif it[0] == "tri":
                    msp.add_solid([S(it[3]), S(it[4]), S(it[5])], dxfattribs=at)
                elif it[0] == "text":
                    t = msp.add_text(it[4], height=it[5] * k, rotation=it[6], dxfattribs={**at, "style": "Standard"})
                    t.set_placement(S(it[3]), align=align.get((it[7], it[8]), TextEntityAlignment.LEFT))
    out.saveas(path)


def _ezdxf_dim(doc, msp, a, k, S, f, vs, full_size):
    """One dimension as a real DXF dimension. S / f: where its view's paper points and lengths go (see
    _dxf_mapping); vs: the scale its view is drawn at. A DXF dimension measures what's drawn, so DIMLFAC turns
    that back into model size: 1 / the view's scale on paper (not the sheet's — a detail view, or a view with its
    own scale, read wrong before), 1 at full size, where every view is drawn 1:1."""
    g = doc.dim_geometry(a)
    if g is None:
        return
    kind, data, value = g
    lost = any(isinstance(a.get(x), dict) and a[x].get("lost") for x in ("a", "a2", "b", "b2"))
    ov = {"dimlfac": 1.0 if full_size else 1.0 / vs, "dimtxt": TEXT_H * k, "dimasz": ARROW_L * k,
          "dimexo": GAP * k, "dimexe": OVERSHOOT * k, "dimgap": 0.8 * k, "dimtad": 1, "dimtih": 0, "dimtoh": 0,
          "dimtxsty": "Standard", "dimclrd": 0, "dimclre": 0, "dimclrt": 0, "dimdsep": ord("."),
          "dimtmove": 1}
    if a.get("dp") is None:
        ov.update(dimdec=3, dimzin=8)            # up to 3 places, no trailing zeros (like on screen)
    else:
        ov.update(dimdec=int(a["dp"]), dimzin=0)
    tol_suf = doc._tol_suffix(a, value)            # (a real DXF dimension shows it inline, after the value)
    if a.get("text"):
        text = a["text"] + tol_suf
    else:
        text = f"{a.get('prefix', '')}<>{a.get('suffix', '')}{tol_suf}"
    at = {"layer": "DIM_LOST" if lost else "DIM"}
    pos = np.asarray(a.get("pos", [0, 0]), float)
    if kind == "lin":
        A, B, o = (np.asarray(x, float) if not isinstance(x, str) else x for x in data)
        if o in ("h", "v"):
            d = msp.add_linear_dim(base=S(pos), p1=S(A), p2=S(B), angle=0 if o == "h" else 90, text=text,
                                   dimstyle="Standard", override=ov, dxfattribs=at)
        else:
            if (B[0] < A[0] - 1e-9) or (abs(B[0] - A[0]) <= 1e-9 and B[1] < A[1]):
                A, B = B, A                      # run left to right (or upwards) so the text reads the right way
            u = _unit(B - A)
            n = np.array([-u[1], u[0]])
            dist = float((pos - A) @ n) * f
            d = msp.add_aligned_dim(p1=S(A), p2=S(B), distance=dist, text=text, dimstyle="Standard",
                                    override=ov, dxfattribs=at)
    else:
        C, R = data
        C = np.asarray(C, float)
        v = pos - C
        ang = math.degrees(math.atan2(v[1], v[0])) if np.linalg.norm(v) > 1e-9 else 45.0
        if kind == "dia":
            d = msp.add_diameter_dim(center=S(C), radius=R * f, angle=ang, location=S(pos), text=text,
                                     dimstyle="Standard", override=ov, dxfattribs=at)
        else:
            if not a.get("text"):
                text = f"{a.get('prefix', '')}R<>{a.get('suffix', '')}{tol_suf}"
            d = msp.add_radius_dim(center=S(C), radius=R * f, angle=ang, location=S(pos), text=text,
                                   dimstyle="Standard", override=ov, dxfattribs=at)
    d.render()


def _export_dxf_r12(doc: DrawingDoc, path, full_size=False):
    """Plain AutoCAD R12 DXF (used if ezdxf isn't installed)."""
    from .dxf import DxfWriter
    mapping, k = _dxf_mapping(doc, full_size)
    w = DxfWriter()
    for name, (_wd, _dash, col, lt) in LAYER_STYLE.items():
        if name == "TRIM":
            continue
        w.layer(name, col, lt)
    for name in {it[1] for it in doc.items() if it[1].startswith("SK:")}:
        lay = doc.layer(name[3:])
        if lay is not None:
            w.layer(_sk_dxf_name(name), _aci_color(lay.get("color")),
                    str(lay.get("linetype", "Continuous")).upper())
    for it in doc.items():
        kind, layer = it[0], it[1]
        if layer == "TRIM":
            continue
        layer = _sk_dxf_name(layer)
        S, f, _vs = mapping(it[2])
        if kind == "line":
            w.line(layer, S(it[3]), S(it[4]))
        elif kind == "circle":
            w.circle(layer, S(it[3]), it[4] * f)
        elif kind == "arc":
            w.arc(layer, S(it[3]), it[4] * f, it[5], it[6])
        elif kind == "poly":
            w.polyline(layer, [S(q) for q in it[3]])
        elif kind == "tri":
            w.solid(layer, S(it[3]), S(it[4]), S(it[5]))
        elif kind == "text":
            _k, _l, _o, pos, txt, h, ang, ha, va = it[:9]
            w.text(layer, S(pos), txt, h * k, ang, ha, va)
    W, H = doc.sheet_size()
    w.save(path, (0, 0), (W * k, H * k), ltscale=k)
