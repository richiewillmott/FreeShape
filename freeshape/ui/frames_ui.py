"""Frame araçlarının arayüzü: diyalog şemaları (Frame, Frame trim, Gusset, End cap, Tag profile, Cut list),
Frame diyaloğunda köşeleri ekrandan seçme ve Cut list tablo penceresi.

Geometri ve tablo hesabı freeshape/frames.py'dedir; burada yalnızca Qt tarafı bulunur."""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QHBoxLayout, QHeaderView, QLabel, QMenu,
                               QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QVBoxLayout)

from .. import frames as FR
from .. import units as U

FEATURES = ("frame", "frame_trim", "gusset", "end_cap", "tag_profile", "cut_list")


# ---------------------------------------------------------------------------------------------------------
# Diyalog şemaları
# ---------------------------------------------------------------------------------------------------------
def schemas(num, choice, check, flip, sel, segments):
    """Altı özelliğin diyalog satırları. Satır kurucuları dialogs.py'den verilir (döngüsel içe aktarma olmasın)."""
    def button(key, label, count, step, lo, hi, boxes, visible):
        return {"t": "button", "key": key, "label": label, "on": "_count_step",
                "args": (count, step, lo, hi, tuple(boxes)), "visible": visible}

    def text(key, label, placeholder="", visible=None):
        return {"t": "text", "key": key, "label": label, "placeholder": placeholder, "visible": visible}

    def info(key, fn, dialog=False):
        return {"t": "info", "key": key, "text": fn, "dialog": dialog}

    def count(key, least=0):
        return lambda p: int(p.get(key, least) or least)

    # ---- Frame
    def library(p):
        return p.get("source", "library") == "library"

    def custom(key):
        def visible(p):
            fam = p.get("family", "shs")
            return library(p) and p.get("size_" + fam) == "custom" and key in FR.FAMILIES[fam]["uses"]
        return visible

    def overrides(p):
        return bool(p.get("overrides"))

    def limits(p):
        return bool(p.get("limit"))

    frame = [
        segments("source", [("library", "Library"), ("sketch", "Sketch profile")], "library"),
        choice("family", "Type", [(k, v["label"]) for k, v in FR.FAMILIES.items()], visible=library),
    ]
    for key, spec in FR.FAMILIES.items():
        options = [(label, label) for label, _dims in spec["sizes"]] + [("custom", "Custom…")]
        frame.append(choice("size_" + key, "Size", options,
                            visible=lambda p, key=key: library(p) and p.get("family", "shs") == key))
    frame += [
        num("c_w", "Width / diameter", visible=custom("c_w"), minimum=0.01),
        num("c_h", "Height", visible=custom("c_h"), minimum=0.01),
        num("c_t", "Wall / web thickness", visible=custom("c_t"), minimum=0.01),
        num("c_tf", "Flange thickness", visible=custom("c_tf"), minimum=0.01),
        num("c_r", "Corner radius", visible=custom("c_r"), minimum=0),
        sel("profile", "Sketch profile (closed sketch region)", {"region"}, visible=lambda p: not library(p)),
        sel("path", "Sketch curves, edges, faces and vertices to follow", {"edge", "vertex", "sketch_edge"}),
        {**choice("align", "Alignment", lambda dlg: FR.align_options(dlg.base_state, dlg.feature["params"])),
         "live": True},
        check("lock", "Lock profile faces"),
        sel("lock_faces", "Faces the profile stays square to", {"face"}, visible=lambda p: bool(p.get("lock"))),
        check("merge", "Merge tangent segments"),
        num("angle", "Angle", unit="deg"),
        sel("ref", "Angle reference (edge, axis or plane; optional)", {"axis", "plane"}, multi=False),
        check("mirror", "Mirror across Y axis"),
        choice("corner", "Default corner type", FR.CORNERS),
        flip("flip", "Flip corner", inline="corner", visible=lambda p: p.get("corner") in ("butt", "coped")),
        check("overrides", "Corner overrides"),
    ]
    for key, label in (("ov_miter", "Miter at"), ("ov_butt", "Butt at"), ("ov_coped", "Coped butt at"),
                       ("ov_none", "None at"), ("ov_flip", "Flip corner at")):
        frame.append(sel(key, label + " (corners)", {"vertex"}, visible=overrides))
    frame += [
        info("_corners", lambda p: "Click one of the corner boxes, then the corner markers on the path."
             if overrides(p) else ""),
        check("limit", "Limit frame ends"),
        sel("limit_start", "Start limit (plane, face or part)", {"plane", "face", "part"}, multi=False,
            visible=limits),
        sel("limit_end", "End limit (plane, face or part)", {"plane", "face", "part"}, multi=False, visible=limits),
    ]

    # ---- Frame trim
    def groups(p):
        return p.get("mode", "groups") == "groups"

    n_groups = count("n_groups", 2)
    trim = [segments("mode", [("groups", "Ordered groups"), ("face", "Face")], "groups")]
    for i in range(1, FR.MAX_GROUPS + 1):
        label = "Group 1 — trims the groups after it" if i == 1 else f"Group {i} — trimmed by the groups before it"
        trim.append(sel(f"group_{i}", label, {"part"}, visible=lambda p, i=i: groups(p) and i <= n_groups(p)))
    trim += [
        button("_add_group", "+ Add group", "n_groups", 1, 2, FR.MAX_GROUPS, ["group_{}"],
               lambda p: groups(p) and n_groups(p) < FR.MAX_GROUPS),
        button("_del_group", "− Remove last group", "n_groups", -1, 2, FR.MAX_GROUPS, ["group_{}"],
               lambda p: groups(p) and n_groups(p) > 2),
        sel("parts", "Parts to trim", {"part"}, visible=lambda p: not groups(p)),
        sel("face", "Face or plane to trim to", {"face", "plane"}, multi=False, visible=lambda p: not groups(p)),
        flip("flip", "Side to keep", visible=lambda p: not groups(p)),
        check("bounded", "Trim to face boundaries", visible=lambda p: not groups(p)),
        check("keep_all", "Keep all pieces (off: only the largest)"),
    ]

    # ---- Gusset
    def aligned(p):
        return p.get("position", "centered") == "aligned"

    gusset = [
        sel("edges", "Straight edges where two members meet", {"edge_only"}),
        segments("type", [("triangle", "Triangle"), ("rectangle", "Rectangle")], "triangle"),
        num("length", "Length", minimum=1e-6),
        num("thickness", "Thickness", minimum=1e-6),
        segments("position", [("centered", "Centered"), ("aligned", "Aligned")], "centered"),
        sel("align_to", "Alignment entity (vertex, edge or face; none: an end of the edge)",
            {"vertex", "edge_only", "face"}, multi=False, visible=aligned),
        flip("flip", "Other side", visible=aligned),
        num("offset", "Offset"),
    ]

    # ---- End cap
    def kind(p):
        return p.get("type", "match")

    end_cap = [
        sel("faces", "End faces of frame segments", {"face"}),
        choice("type", "Cap", [("match", "Match profile"), ("rectangle", "Rectangle"), ("circle", "Circle"),
                               ("internal", "Internal")]),
        num("thickness", "Thickness", minimum=1e-6),
        flip("flip", "Cap goes into the segment (the segment is shortened)", inline="thickness",
             visible=lambda p: kind(p) != "internal"),
        num("offset", "Offset", minimum=0),
        flip("offset_flip", "Offset inwards (smaller cap)", inline="offset",
             visible=lambda p: kind(p) != "internal"),
        choice("corner", "Corners", [("none", "Sharp"), ("fillet", "Fillet"), ("chamfer", "Chamfer")],
               visible=lambda p: kind(p) == "rectangle"),
        num("corner_size", "Corner size", minimum=1e-6,
            visible=lambda p: kind(p) == "rectangle" and p.get("corner", "none") != "none"),
        num("inset", "Distance from the end", minimum=0, visible=lambda p: kind(p) == "internal"),
        info("_cap", lambda p: "Internal: the cap fits inside the tube; Offset is the gap to the wall."
             if kind(p) == "internal" else ""),
    ]

    # ---- Tag profile
    n_columns = count("n_columns")
    tag = [
        sel("profile", "Sketch profile to tag (closed sketch region)", {"region"}, multi=False),
        text("standard", "Standard", "e.g. EN 10219"),
        text("description", "Description", "e.g. SHS 40x40x3"),
        check("default_points", "Show default points"),
        sel("points", "Additional alignment points (sketch points)", {"sketch_vertex"}),
    ]
    for i in range(1, FR.MAX_COLUMNS + 1):
        shown = lambda p, i=i: i <= n_columns(p)                       # noqa: E731
        tag += [text(f"col_{i}_header", f"Column {i} header", "e.g. Material", shown),
                text(f"col_{i}_value", f"Column {i} value", "e.g. S235", shown)]
    tag += [
        button("_add_column", "+ Add column", "n_columns", 1, 0, FR.MAX_COLUMNS,
               ["col_{}_header", "col_{}_value"], lambda p: n_columns(p) < FR.MAX_COLUMNS),
        button("_del_column", "− Remove last column", "n_columns", -1, 0, FR.MAX_COLUMNS,
               ["col_{}_header", "col_{}_value"], lambda p: n_columns(p) > 0),
        info("_tag", lambda p: "Frames made with this profile take the description, the standard and the columns "
                               "into the cut list."),
    ]

    # ---- Cut list
    n_overrides = count("n_overrides")
    cut_list = [
        check("all", "Select all frames"),
        sel("frames", "Frames", {"part"}, visible=lambda p: not p.get("all", True)),
    ]
    for i in range(1, FR.MAX_OVERRIDES + 1):
        shown = lambda p, i=i: i <= n_overrides(p)                     # noqa: E731
        cut_list += [
            text(f"ov_{i}_column", f"Override {i}: column", "e.g. Material", shown),
            text(f"ov_{i}_value", f"Override {i}: value", "e.g. S355", shown),
            check(f"ov_{i}_all", f"Override {i}: all frames", shown),
            sel(f"ov_{i}_frames", f"Override {i}: frames", {"part"},
                visible=lambda p, i=i: i <= n_overrides(p) and not p.get(f"ov_{i}_all", True)),
        ]
    rows = ["ov_{}_column", "ov_{}_value", "ov_{}_frames"]
    cut_list += [
        button("_add_override", "+ Add column override", "n_overrides", 1, 0, FR.MAX_OVERRIDES, rows,
               lambda p: n_overrides(p) < FR.MAX_OVERRIDES),
        button("_del_override", "− Remove last override", "n_overrides", -1, 0, FR.MAX_OVERRIDES, rows,
               lambda p: n_overrides(p) > 0),
        info("_table", lambda p, dlg: cut_list_summary(dlg), dialog=True),
    ]
    return {"frame": frame, "frame_trim": trim, "gusset": gusset, "end_cap": end_cap, "tag_profile": tag,
            "cut_list": cut_list}


def cut_list_summary(dialog):
    """Cut list diyaloğunun bilgi satırı: tablo kaç satır, kaç parça olacak."""
    try:
        table = FR.cut_list(dialog.base_state, dialog.feature["params"])
    except Exception:                                   # eksik seçim: hata satırı zaten söyler
        return ""
    parts = sum(len(row["parts"]) for row in table["rows"])
    return (f"{len(table['rows'])} row{'s' if len(table['rows']) != 1 else ''}, {parts} "
            f"part{'s' if parts != 1 else ''}. The table opens when you accept "
            "(later: Frame ▾ → Cut list table).")


# ---------------------------------------------------------------------------------------------------------
# Frame diyaloğu: köşeleri ekrandan seçmek
# ---------------------------------------------------------------------------------------------------------
# FreeShape, diyalogdaki seçimleri ekranda vurgular ve bir vurguya tıklamayı "bu seçimi kaldır" sayar. Yolun
# köşeleri seçili eğrilerin tam üzerindedir; bu yüzden bir köşe kutusu ("Miter at", "Flip corner at"…) etkinken
# köşeye tıklamak köşeyi seçmek yerine yol eğrisini seçimden çıkarırdı. FeatureDialog bu iki işlevi çağırır:
#
#   with_corner_markers  "Corner overrides" açıkken yolun her köşesine bir işaret (tel kafes elmas) koyar ve yol
#                        vurgularını köşelerde biraz kısaltır. İşaretler FreeShape'in kendi vurgularıdır: fare
#                        üzerine gelince renk değiştirir, tıklanabilir.
#   corner_click         bir köşe işaretine (ya da yol eğrisinin ucuna) tıklamayı etkin köşe kutusuna köşe olarak
#                        ekler; köşe zaten o kutudaysa çıkarır. Çizim gizliyken de çalışır.
TYPE_BOXES = ("ov_miter", "ov_butt", "ov_coped", "ov_none")
CORNER_BOXES = TYPE_BOXES + ("ov_flip",)
CORNER_RADIUS = 14.0                                # ekranda piksel: yol eğrisinin ucu sayılacak uzaklık
MARK = "_frame_corner"                              # köşe işaretlerinin vurgu anahtarı
_TOL = 10 * FR.NODE_TOL


def _vertex_item(state, ref, point):
    """Bir yol seçiminin (çizim eğrisi ya da parça kenarı) `point` ucundaki köşe: ("vertex", ref) ya da None."""
    from .. import features as F
    if ref.get("kind") == "sketch_curve":
        sr = state.sketches[ref["sketch"]]
        for point_id, uv in sr.sketch.points.items():
            if np.linalg.norm(np.asarray(sr.plane.to_world(*uv), float) - point) < FR.NODE_TOL:
                return ("vertex", F.sketch_point_ref(sr, ref["sketch"], point_id))
        return None
    part = state.parts[ref["part"]]
    return ("vertex", F.make_vertex_ref(part.id, point, part.shape))


def _corner_item(dialog, item, xy):
    """Seçili bir yol eğrisinin tıklamaya yakın ucu, köşe seçimi olarak: ("vertex", ref) ya da None."""
    from .. import features as F
    kind, ref = item
    if kind != "edge":
        return None
    state, cam = dialog.base_state, dialog.main.viewport.cam
    _part, shape = F.resolve(state, ref, "edge")
    best, best_d = None, CORNER_RADIUS
    for sub in FR._edges(shape):
        edge = FR.Edge(sub)
        if edge.closed:
            continue
        for p in (edge.p0, edge.p1):
            sx, sy = cam.to_screen(np.array([p], float))[0][:2]
            d = math.hypot(float(sx) - xy[0], float(sy) - xy[1])
            if d < best_d:
                best, best_d = p, d
    return None if best is None else _vertex_item(state, ref, best)


def _toggle_corner(dialog, box, item):
    """Köşeyi kutuya ekler (oradaysa çıkarır). Bir köşenin tek tipi olur: başka tip kutusundaysa oradan alınır."""
    if item is None:
        return
    here = np.asarray(item[1]["c"], float)
    if box.key in TYPE_BOXES:
        for key in TYPE_BOXES:
            other = dialog.fields.get(key)
            if other is None or other is box:
                continue
            for old in list(other.items):
                if np.linalg.norm(np.asarray(old[1].get("c", here + 1.0), float) - here) < FR.NODE_TOL:
                    other.toggle(old)
    box.toggle(item)


def corner_click(dialog, pick):
    """Köşe işaretine ya da (köşe kutusu etkinken) yol vurgusuna gelen tıklama; True: işlendi."""
    if dialog.ftype != "frame" or pick.kind != "overlay":
        return False
    active = dialog.active_field
    on_box = active is not None and active.key in CORNER_BOXES
    if pick.key[0] == MARK:
        if on_box:
            ref, point = dialog.__dict__.get("_frame_corners", [])[pick.key[1]]
            _toggle_corner(dialog, active, _vertex_item(dialog.base_state, ref, point))
        else:
            dialog.main.status.showMessage(
                "Click one of the corner boxes first (Miter at, Butt at…), then the corner.", 6000)
        return True
    if on_box and pick.key[0] in CORNER_BOXES and pick.key[0] != active.key:
        # başka bir köşe kutusunda seçili köşe: etkin kutuya geçer (yoksa ikisinde birden kalırdı)
        _toggle_corner(dialog, active, dialog.fields[pick.key[0]].items[pick.key[1]])
        return True
    if on_box and pick.key[0] == "path":
        _toggle_corner(dialog, active, _corner_item(dialog, dialog.fields["path"].items[pick.key[1]],
                                                    dialog.main.viewport.last_click))
        return True
    return False


def _marker(point, r, picked=False):
    """Köşe işareti: `point` çevresinde r yarıçaplı tel kafes sekiz yüzlü (her yönden elmas görünür). Bir köşe
    kutusunda seçili köşeninki iç içe iki elmastır: daha büyük ve dolu görünür."""
    x, y, z = np.eye(3) * r
    wire = [x, y, -x, -y, x, z, -x, -z, x, y, z, -y, -z, y]
    if picked:
        wire = [d * 1.5 for d in wire] + [y * 1.5] + wire
    return np.array([point + d for d in wire])


def _shorten(poly, at_end, gap):
    """Çoklu çizginin başından (ya da sonundan) `gap` kadarını atar; çizgi bunun için fazla kısaysa dokunmaz."""
    pts = poly[::-1] if at_end else poly
    steps = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    along = np.concatenate([[0.0], np.cumsum(steps)])
    if along[-1] < 4.0 * gap:
        return poly
    k = int(np.searchsorted(along, gap, side="right"))
    start = pts[k - 1] + (pts[k] - pts[k - 1]) * ((gap - along[k - 1]) / max(steps[k - 1], 1e-12))
    pts = np.vstack([start, pts[k:]])
    return pts[::-1] if at_end else pts


def with_corner_markers(dialog, overlays):
    """"Corner overrides" açıkken Frame diyaloğunun vurgularına yolun köşe işaretlerini ekler."""
    dialog.__dict__.pop("_frame_corners", None)
    if dialog.ftype != "frame" or not dialog.feature["params"].get("overrides"):
        return overlays
    out, nodes = list(overlays), []                     # düğümler: [konum, [(vurgu no, sonu mu)]]
    for n, (key, (kind, g)) in enumerate(out):
        if not (isinstance(key, tuple) and key[0] == "path" and kind == "poly" and len(g) >= 2):
            continue
        g = np.asarray(g, float)
        if np.linalg.norm(g[0] - g[-1]) < _TOL:
            continue                                    # kapalı eğri: ucu yok
        for at_end in (False, True):
            p = g[-1] if at_end else g[0]
            node = next((nd for nd in nodes if np.linalg.norm(nd[0] - p) < _TOL), None)
            if node is None:
                nodes.append([p, [(n, at_end)]])
            else:
                node[1].append((n, at_end))
    corners = [nd for nd in nodes if len(nd[1]) >= 2]   # en az iki ucun buluştuğu düğümler
    if not corners:
        return overlays
    every = np.vstack([np.asarray(out[n][1][1], float) for nd in nodes for n, _e in nd[1]])
    r = float(min(max(0.012 * np.linalg.norm(every.max(0) - every.min(0)), 2.0), 25.0))
    marks, picks = [], []
    items = dialog.fields["path"].items
    chosen = [np.asarray(ref["c"], float) for box in CORNER_BOXES if box in dialog.fields
              for _kind, ref in dialog.fields[box].items if "c" in ref]
    for k, (p, members) in enumerate(corners):
        for n, at_end in members:
            key, (kind, g) = out[n]
            out[n] = (key, (kind, _shorten(np.asarray(g, float), at_end, 1.6 * r)))
        picked = any(np.linalg.norm(c - p) < _TOL for c in chosen)
        marks.append(((MARK, k), ("poly", _marker(p, r, picked))))
        picks.append((items[out[members[0][0]][0][1]][1], p))
    dialog._frame_corners = picks
    return marks + out                                  # işaretler önde: eşit uzaklıkta tıklamayı onlar alır


# ---------------------------------------------------------------------------------------------------------
# Cut list tablosu
# ---------------------------------------------------------------------------------------------------------
class CutListTable(QDialog):
    """Cut list tablo penceresi (Frame ▾ → Cut list table). Çalışırken açık kalır ve modeli izler. Sütun
    başlığına sağ tık: sola / sağa taşı, gizle, gizlenenleri göster — bunlar Cut list özelliğinde saklanır
    (geri alınabilir). Bir satıra tıklamak o satırın parçalarını modelde seçer."""

    def __init__(self, main, fid=None):
        super().__init__(main, Qt.Tool)
        self.main = main
        self.doc = main.doc
        self.fid = fid
        self.setWindowTitle(f"Cut list — {self.doc.name}")
        self.resize(720, 360)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.which = QComboBox()
        self.which.setToolTip("The Cut list feature shown")
        self.which.activated.connect(lambda _i: self._choose(self.which.currentData()))
        top.addWidget(self.which)
        self.summary = QLabel("")
        self.summary.setStyleSheet("color:#5f6b7a;")
        top.addWidget(self.summary, 1)
        lay.addLayout(top)
        self.table = QTableWidget(0, 0)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.itemSelectionChanged.connect(self._rows_selected)
        hh = self.table.horizontalHeader()
        hh.setContextMenuPolicy(Qt.CustomContextMenu)
        hh.customContextMenuRequested.connect(self._header_menu)
        hh.setToolTip("Right-click a column for: move left, move right, hide, show hidden columns")
        lay.addWidget(self.table, 1)
        row = QHBoxLayout()
        self.b_edit = QPushButton("Edit…")
        self.b_edit.setToolTip("Open the Cut list feature (which frames it lists, column overrides)")
        self.b_edit.clicked.connect(self.edit_feature)
        row.addWidget(self.b_edit)
        self.b_show = QPushButton("Show all columns")
        self.b_show.clicked.connect(lambda: self.set_columns(hidden=[]))
        row.addWidget(self.b_show)
        row.addStretch(1)
        self.b_copy = QPushButton("Copy table")
        self.b_copy.setToolTip("Copy as a table you can paste into a spreadsheet")
        self.b_copy.clicked.connect(self.copy_table)
        row.addWidget(self.b_copy)
        self.b_csv = QPushButton("Export CSV…")
        self.b_csv.clicked.connect(self._export)
        row.addWidget(self.b_csv)
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        row.addWidget(close)
        lay.addLayout(row)
        self._filling = False
        self._listener = lambda: self.refresh()
        self.doc.listeners.append(self._listener)
        self.refresh()

    # ---- içerik
    def data(self):
        """Gösterilen tablonun verisi (frames.cut_list'in döndürdüğü) ya da None."""
        return getattr(self.doc.state, "cut_lists", {}).get(self.fid)

    def _choose(self, fid):
        self.fid = fid
        self.refresh()

    def refresh(self):
        tables = getattr(self.doc.state, "cut_lists", {})
        if self.fid not in tables:
            self.fid = next(reversed(tables), None) if tables else None
        self._filling = True
        try:
            self.which.clear()
            for fid, t in tables.items():                # (the feature's name now: a rename doesn't rebuild)
                self.which.addItem((self.doc.feature(fid) or {}).get("name") or t["name"], fid)
            self.which.setCurrentIndex(max(0, self.which.findData(self.fid)))
            self.which.setVisible(len(tables) > 1)
            t = self.data()
            for b in (self.b_edit, self.b_copy, self.b_csv):
                b.setEnabled(t is not None)
            self.b_show.setVisible(bool(t and t["hidden"]))
            if t is None:
                self.table.setRowCount(0)
                self.table.setColumnCount(0)
                broken = [f for f in self.doc.features if f["type"] == "cut_list" and f["id"] in self.doc.errors]
                self.summary.setText(f"⚠ {broken[-1]['name']}: {self.doc.errors[broken[-1]['id']]}" if broken else
                                     "No cut list yet — make one with Frame ▾ → Cut list.")
                return
            columns = t["columns"]
            self.table.setColumnCount(len(columns))
            self.table.setHorizontalHeaderLabels(
                [f"{c} ({U.unit()})" if c == FR.LENGTH else c for c in columns])
            self.table.setRowCount(len(t["rows"]))
            for r, line in enumerate(t["rows"]):
                names = ", ".join(self.doc.state.parts[pid].name for pid in line["parts"]
                                  if pid in self.doc.state.parts)
                for c, header in enumerate(columns):
                    it = QTableWidgetItem(FR.cell_text(header, line["cells"].get(header)))
                    if header in FR.FIXED:
                        it.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                    it.setToolTip(names)
                    self.table.setItem(r, c, it)
            hh = self.table.horizontalHeader()
            for c, header in enumerate(columns):
                hh.setSectionResizeMode(c, QHeaderView.Stretch if header == FR.DESCRIPTION
                                        else QHeaderView.ResizeToContents)
            parts = sum(len(line["parts"]) for line in t["rows"])
            hidden = f" · hidden: {', '.join(t['hidden'])}" if t["hidden"] else ""
            self.summary.setText(f"{len(t['rows'])} row(s), {parts} part(s){hidden}")
        finally:
            self._filling = False

    def _rows_selected(self):
        """Seçili satırların parçaları modelde seçilir."""
        t = self.data()
        if self._filling or t is None or self.main.mode != "idle":
            return
        from .viewport import Pick
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        pids = [pid for r in rows if r < len(t["rows"]) for pid in t["rows"][r]["parts"]
                if pid in self.doc.state.parts]
        self.main.viewport.set_selection([Pick("part", (pid,)) for pid in pids])

    # ---- sütunlar
    def _header_menu(self, pos):
        t = self.data()
        if t is None:
            return
        hh = self.table.horizontalHeader()
        c = hh.logicalIndexAt(pos)
        m = QMenu(self)
        if 0 <= c < len(t["columns"]):
            name = t["columns"][c]
            a = m.addAction("Move left", lambda: self.move_column(name, -1))
            a.setEnabled(c > 0)
            a = m.addAction("Move right", lambda: self.move_column(name, 1))
            a.setEnabled(c < len(t["columns"]) - 1)
            a = m.addAction("Hide column", lambda: self.hide_column(name))
            a.setEnabled(len(t["columns"]) > 1)
        if t["hidden"]:
            m.addSeparator()
            for name in t["hidden"]:
                m.addAction(f"Show {name}", lambda name=name: self.show_column(name))
            m.addAction("Show all columns", lambda: self.set_columns(hidden=[]))
        m.addSeparator()
        m.addAction("Copy table", self.copy_table)
        m.exec(hh.mapToGlobal(pos))

    def set_columns(self, order=None, hidden=None):
        """Sütun sırasını / gizlenenleri Cut list özelliğine yazar (geri alınabilir bir düzenleme)."""
        f = self.doc.feature(self.fid) if self.fid else None
        if f is None:
            return False
        if self.main.mode != "idle":
            QMessageBox.information(self, "Cut list", "Finish or cancel the feature or sketch you're editing first.")
            return False
        import copy
        f = copy.deepcopy(f)
        if order is not None:
            f["params"]["order"] = list(order)
        if hidden is not None:
            f["params"]["hidden"] = list(hidden)
        self.doc.replace_feature(f)
        return True

    def move_column(self, name, step):
        """Sütunu görünen komşusuyla yer değiştirir (step: -1 sola, +1 sağa)."""
        t = self.data()
        if t is None or name not in t["columns"]:
            return False
        shown = t["columns"]
        k = shown.index(name) + step
        if not 0 <= k < len(shown):
            return False
        order = list(t["all_columns"])
        i, j = order.index(name), order.index(shown[k])
        order[i], order[j] = order[j], order[i]
        return self.set_columns(order=order)

    def hide_column(self, name):
        t = self.data()
        if t is None or name not in t["columns"] or len(t["columns"]) < 2:
            return False
        return self.set_columns(order=t["all_columns"], hidden=t["hidden"] + [name])

    def show_column(self, name):
        t = self.data()
        if t is None or name not in t["hidden"]:
            return False
        return self.set_columns(hidden=[c for c in t["hidden"] if c != name])

    # ---- dışarı
    def text(self, sep="\t"):
        t = self.data()
        return "" if t is None else FR.table_text(t, sep)

    def copy_table(self):
        QGuiApplication.clipboard().setText(self.text("\t"))
        self.main.status.showMessage("Cut list copied — paste it into a spreadsheet", 4000)

    def _export(self):
        from . import filedlg
        t = self.data()
        if t is None:
            return
        path, _ = filedlg.getSaveFileName(self, "Export cut list", "cut_list.csv", "CSV (*.csv)")
        if path:
            self.export_csv(path)

    def export_csv(self, path):
        if not path.lower().endswith(".csv"):
            path += ".csv"
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(self.text(","))
        return path

    def edit_feature(self):
        if self.fid and self.main.mode == "idle":
            self.main.start_feature("cut_list", edit_fid=self.fid)

    def closeEvent(self, e):
        try:
            self.doc.listeners.remove(self._listener)
        except ValueError:
            pass
        super().closeEvent(e)
