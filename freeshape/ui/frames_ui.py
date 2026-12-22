"""The interface of the Frame tools: dialog schemas (Frame, Frame trim, Gusset, End cap, Tag profile, Cut list),
picking corners on screen in the Frame dialog, and the Cut list table window.

The geometry and the table calculation are in freeshape/frames.py; only the Qt side is here."""
from __future__ import annotations

import math

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QFormLayout, QHBoxLayout, QHeaderView, QLabel,
                               QLineEdit, QMenu, QMessageBox, QPushButton, QTableWidget, QTableWidgetItem,
                               QVBoxLayout, QWidget)

from ..i18n import N_, filled, tr
from .. import frames as FR
from .. import profile_library as PL
from .. import units as U
from . import theme

FEATURES = ("frame", "frame_trim", "gusset", "end_cap", "tag_profile", "cut_list")


# ---------------------------------------------------------------------------------------------------------
# Dialog schemas
# ---------------------------------------------------------------------------------------------------------
def schemas(num, choice, check, flip, sel, segments):
    """Dialog rows of the six features. The row builders are passed in from dialogs.py (no circular import)."""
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
            return library(p) and FR.library_size(p) == "custom" and key in PL.custom_keys(fam)
        return visible

    def families(dlg):
        out = [(k, v["label"]) for k, v in PL.families().items()]
        kept = FR.kept_entry(dlg.feature["params"])       # (its own copy of a family the library no longer has)
        if kept is not None and kept["family"] not in PL.families():
            out.append((kept["family"], kept.get("label") or kept["family"]))
        return out

    def sizes(dlg):
        p = dlg.feature["params"]
        fam = PL.families().get(p.get("family", "shs"))
        names = list(fam["sizes"]) if fam else []
        kept = FR.kept_entry(p)                           # (… or of a size it no longer has)
        if kept is not None and kept["name"] not in names:
            names.append(kept["name"])
        return [(name, name) for name in names] + ([("custom", "Custom…")] if fam and fam.get("custom") else [])

    def kept_note(p):
        state, kept = FR.entry_state(p), FR.kept_entry(p)
        if state == "changed":
            return (f"{kept['short']} {kept['name']} is different in the profile library now. This frame keeps "
                    "the sizes it was made with.")
        if state == "gone":
            return (f"{kept['short']} {kept['name']} isn't in the profile library any more. This frame keeps the "
                    "sizes it was made with.")
        return ""

    def renew(dlg):
        FR.keep_entry(dlg.feature["params"], renew=True)
        dlg._sync_visibility()
        dlg.schedule_preview()

    def overrides(p):
        return bool(p.get("overrides"))

    def limits(p):
        return bool(p.get("limit"))

    frame = [
        segments("source", [("library", "Library"), ("sketch", "Sketch profile")], "library"),
        # (live: the families and sizes are the profile library's, which may have changed since the last look)
        {**choice("family", "Type", families, visible=library), "live": True},
        {**choice("size", "Size", sizes, visible=library), "live": True,
         "fallback": lambda dlg: FR.library_size({**dlg.feature["params"], "size": None})},
        info("_kept", kept_note),
        {"t": "button", "key": "_renew", "label": "Use the library's sizes", "on": renew,
         "visible": lambda p: FR.entry_state(p) == "changed"},
        info("_library", lambda p: f"Your profile library isn't used: {PL.user_error()}"
             if library(p) and PL.user_error() else ""),
        num("c_w", "Width / diameter", visible=custom("c_w"), minimum=0.01),
        num("c_h", "Height", visible=custom("c_h"), minimum=0.01),
        num("c_t", "Wall / web thickness", visible=custom("c_t"), minimum=0.01),
        num("c_tf", "Flange thickness", visible=custom("c_tf"), minimum=0.01),
        num("c_lip", "Lip length", visible=custom("c_lip"), minimum=0.01),
        num("c_r", "Corner radius", visible=custom("c_r"), minimum=0),
        sel("profile", "Sketch profile (closed sketch region)", {"region"}, visible=lambda p: not library(p)),
        {"t": "button", "key": "_save_profile", "label": "Save to library…", "on": save_profile,
         "visible": lambda p: not library(p) and bool(p.get("profile"))},
        # (edge_only + face + part: a face or a part stays one pick, and the frame follows its edges; "sketch": a
        #  sketch clicked in the feature list is one pick too, and the frame follows all of its curves)
        sel("path", "Sketches, sketch curves, edges, faces, parts and vertices to follow",
            {"edge_only", "face", "part", "vertex", "sketch_edge", "sketch"}),
        # the profile as it sits on the path, with every alignment point on it (corners numbered); click to choose
        {"t": "widget", "key": "_picture", "make": ProfilePicture,
         "visible": lambda p: library(p) or bool(p.get("profile"))},
        # (live: the points of a tagged sketch profile and the corners of the profile chosen are listed too)
        {**choice("align", "Alignment", lambda dlg: [(v, tr(lab)) for v, lab in FR.align_options(
                dlg.base_state, dlg.feature["params"])],
                  visible=lambda p: library(p) or not p.get("align_at")), "live": True},
        sel("align_at", "Or align at a sketch point of the profile (optional)", {"sketch_vertex"}, multi=False,
            visible=lambda p: not library(p)),
        check("align_offset", "Offset from the alignment point"),
        num("align_dx", "Offset X", visible=lambda p: bool(p.get("align_offset"))),
        num("align_dy", "Offset Y", visible=lambda p: bool(p.get("align_offset"))),
        check("lock", "Lock profile faces"),
        sel("lock_faces", "Faces the profile stays square to", {"face"}, visible=lambda p: bool(p.get("lock"))),
        check("merge", "Merge tangent segments"),
        # (the angle is measured from the reference: no reference, no turn — so its box comes with the reference)
        sel("ref", "Angle reference (edge, axis or plane; optional)", {"axis", "plane"}, multi=False),
        num("angle", "Angle", unit="deg", visible=lambda p: bool(p.get("ref"))),
        check("mirror", "Mirror across Y axis"),
        choice("corner", "Default corner type", FR.CORNERS),
        flip("flip", "Flip corner", inline="corner", visible=lambda p: p.get("corner") in ("butt", "coped")),
        check("overrides", "Corner overrides"),
    ]
    for key, label in (("ov_miter", "Miter at (corners)"), ("ov_butt", "Butt at (corners)"),
                       ("ov_coped", "Coped butt at (corners)"), ("ov_none", "None at (corners)"),
                       ("ov_flip", "Flip corner at (corners)")):
        frame.append(sel(key, label, {"corner"}, visible=overrides))    # (see corner_click)
    frame += [
        info("_corners", lambda p: "Click one of the corner boxes, then the corner points on the path."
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
        label = "Group 1 — trims the groups after it" if i == 1 else filled(N_("Group {i} — trimmed by the groups before it"), i=i)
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
        tag += [text(f"col_{i}_header", filled(N_("Column {i} header"), i=i), "e.g. Material", shown),
                text(f"col_{i}_value", filled(N_("Column {i} value"), i=i), "e.g. S235", shown)]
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
            text(f"ov_{i}_column", filled(N_("Override {i}: column"), i=i), "e.g. Material", shown),
            text(f"ov_{i}_value", filled(N_("Override {i}: value"), i=i), "e.g. S355", shown),
            check(f"ov_{i}_all", filled(N_("Override {i}: all frames"), i=i), shown),
            sel(f"ov_{i}_frames", filled(N_("Override {i}: frames"), i=i), {"part"},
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


class SaveProfile(QDialog):
    """Frame's "Save to library…": the sketch profile chosen goes to your profile library, to be had from the
    Library list in any document. It asks for the family (one of yours, or the name of a new one) and the size's
    name. A sketch whose dimensions follow variables can go as a parametric family — the sketch itself, with a size
    table whose columns are its variables — or, like any other, as its outline as it is now."""

    def __init__(self, dialog):
        super().__init__(dialog)
        self.dialog, self.saved = dialog, None             # saved: (family id, size name) once it is in the library
        self.setWindowTitle("Save profile to library")
        p = dialog.feature["params"]
        self.entry = FR.sketch_entry(dialog.base_state, p)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.family = QComboBox()
        self.family.setEditable(True)
        self.family.setToolTip("One of your families of this kind, or the name of a new one")
        self.kind = QComboBox()
        self.kind.setToolTip("Parametric: the family keeps the sketch, and each size is a row of values for its "
                             "variables — more sizes are added in the Profile library window.\n"
                             "Outline: the section as it is now.")
        par = self.entry["parametric"]
        if par:
            self.kind.addItem("Parametric: sizes from " + ", ".join("#" + n for n in par["values"]), PL.SKETCH)
        self.kind.addItem("Outline: the section as it is now", PL.CONTOUR)
        self.kind.currentIndexChanged.connect(lambda _i: self._families())
        self._families()
        self.name = QLineEdit()
        self.name.setToolTip("What the section is called in the family: the Size in the Frame dialog")
        sketch = dialog.main.doc.feature(FR.profile_sketch(p)) or {}
        self.name.setText(self.entry["description"] or sketch.get("name") or "")
        if par:
            form.addRow("Keep as", self.kind)
        form.addRow("Family", self.family)
        form.addRow("Name", self.name)
        lay.addLayout(form)
        self.note = QLabel("")
        self.note.setWordWrap(True)
        self.note.setStyleSheet(f"color:{theme.ERROR};")
        lay.addWidget(self.note)
        row = QHBoxLayout()
        row.addStretch(1)
        ok, cancel = QPushButton("Save"), QPushButton("Cancel")
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        cancel.clicked.connect(self.reject)
        row.addWidget(ok)
        row.addWidget(cancel)
        lay.addLayout(row)

    def _families(self):
        """The families of the kind chosen, to choose from. A name that was typed stays."""
        offered = [self.family.itemText(i) for i in range(self.family.count())]
        typed = self.family.currentText()
        mine = [f["label"] for f in PL.user().values() if f["shape"] == self.kind.currentData()]
        self.family.clear()
        self.family.addItems(mine or ["My profiles"])
        if typed and typed not in offered:
            self.family.setEditText(typed)

    def accept(self):
        """Save: put it in the library; if that can't be done the window stays and says why."""
        label, name = self.family.currentText().strip(), self.name.text().strip()
        try:
            if self.kind.currentData() == PL.SKETCH:
                par = self.entry["parametric"]
                fid, replaced = PL.add_parametric(label, name, par["sketch"], par["regions"], par["values"],
                                                  self.entry["standard"])
                was = " (its sketch in place of the family's; the sizes it had are kept)" if replaced else ""
            else:
                fid, replaced = PL.add_sketched(label, name, self.entry["faces"], self.entry["standard"])
                was = " (in place of the one that was there)" if replaced else ""
        except PL.LibraryError as e:
            self.note.setText(str(e))
            return
        self.saved = (fid, name)
        main = self.dialog.main
        main.status.showMessage(f"{label} {name} is in your profile library" + was
                                + f" — choose it under Library, Type: {PL.families()[fid]['label']}", 8000)
        window = getattr(main, "_profile_library", None)
        if window is not None and window.isVisible():
            window.library_changed(fid)
        super().accept()


def save_profile(dialog):
    """The Frame dialog's "Save to library…" button."""
    try:
        ask = SaveProfile(dialog)
    except Exception as e:                                 # (no region chosen yet, or one that isn't flat)
        dialog.main.status.showMessage(str(e), 6000)
        return None
    ask.exec()
    return ask.saved


class ProfilePicture(QWidget):
    """The profile picture in the Frame dialog: the profile as it will be placed on the path (X right, Y up; mirroring
    applied), with every point of the "Alignment" list on it — corners with their numbers in the list — and the
    chosen one. If an offset is given, the place the path passes through is shown with a plus sign. Clicking a point
    chooses it in the list."""
    HEIGHT, MARGIN, REACH = 136, 20, 9.0
    DOT, DOT_PICKED = 3.5, 5.5

    def __init__(self, dialog):
        super().__init__()
        self.dialog, self.data, self.hover = dialog, None, None
        self.setFixedHeight(self.HEIGHT)
        self.setMouseTracking(True)
        self.refresh()

    def refresh(self):
        d = self.dialog
        try:
            self.data = FR.profile_picture(d.base_state, d.feature["params"])
        except Exception:                                  # the picture is an aid: it never stops the dialog
            self.data = None
        self.hover = None
        self.update()

    def clickable(self):
        """Whether the points can be clicked: if a point was picked in the sketch, that is the alignment, and the
        list (and the picture) does not choose."""
        return self.data is not None and not self.data["picked"]

    def _mapper(self):
        data = self.data
        every = list(data["loops"]) + [np.array([xy for _v, _l, xy in data["points"]], float).reshape(-1, 2)]
        if data["path"] is not None:
            every.append(np.array([data["path"], data["at"]], float))
        pts = np.vstack(every)
        lo, hi = pts.min(axis=0), pts.max(axis=0)
        span = np.maximum(hi - lo, 1e-9)
        k = min((self.width() - 2 * self.MARGIN) / span[0], (self.height() - 2 * self.MARGIN) / span[1])
        mid, cx, cy = (lo + hi) / 2, self.width() / 2, self.height() / 2
        return lambda q: QPointF(cx + (q[0] - mid[0]) * k, cy - (q[1] - mid[1]) * k)

    def position(self, value):
        """Where an "Alignment" option is in the picture (QPointF); None if it is not there."""
        if self.data is None:
            return None
        to = self._mapper()
        return next((to(xy) for v, _l, xy in self.data["points"] if v == value), None)

    def _at(self, pos):
        """The point under the cursor: (option, its name) or None. Where points coincide, corners and tag points
        come first."""
        if self.data is None:
            return None
        to, best = self._mapper(), (self.REACH, None)
        for value, label, xy in reversed(self.data["points"]):
            q = to(xy)
            d = float(np.hypot(q.x() - pos.x(), q.y() - pos.y()))
            if d < best[0] - 1e-9:
                best = (d, (value, label))
        return best[1]

    def mouseMoveEvent(self, e):
        hit = self._at(e.position())
        self.hover = hit[0] if hit else None
        self.setToolTip(hit[1] if hit else "")
        self.setCursor(Qt.PointingHandCursor if hit and self.clickable() else Qt.ArrowCursor)
        self.update()

    def leaveEvent(self, _e):
        self.hover = None
        self.update()

    def mousePressEvent(self, e):
        hit = self._at(e.position())
        if e.button() != Qt.LeftButton or hit is None or not self.clickable():
            return
        cb = self.dialog.widgets.get("align")
        i = cb.findData(hit[0]) if cb is not None else -1
        if i >= 0:
            cb.setCurrentIndex(i)                          # (the dialog's own route: setting, preview, refresh)

    def _label_spot(self, q, shape, taken):
        """Where a point's number goes: of the eight directions around it, the one farthest from the other points
        and numbers, preferably outside the profile and inside the picture."""
        best = (-1e9, q)
        for k in range(8):
            a = math.pi / 4 * k
            c = QPointF(q.x() + 12 * math.cos(a), q.y() - 12 * math.sin(a))
            score = min(math.hypot(c.x() - t.x(), c.y() - t.y()) for t in taken if t is not q)
            score -= 6 if shape.contains(c) else 0
            score -= 40 if not (8 <= c.x() <= self.width() - 8 and 7 <= c.y() <= self.height() - 7) else 0
            if score > best[0] + 1e-9:
                best = (score, c)
        return best[1]

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(theme.BORDER), 1))
        p.setBrush(QColor(theme.PANEL_ALT))
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 4, 4)
        data = self.data
        if data is None:
            p.setPen(QColor(theme.TEXT_MUTED))
            p.drawText(self.rect(), Qt.AlignCenter, "No profile to show")
            return
        to = self._mapper()
        rgb = lambda c: QColor.fromRgbF(*c)                # noqa: E731
        shape = QPainterPath()
        shape.setFillRule(Qt.OddEvenFill)                  # inner outlines become holes
        for loop in data["loops"]:
            shape.addPolygon(QPolygonF([to(q) for q in loop]))
            shape.closeSubpath()
        p.setPen(QPen(QColor(theme.TEXT), 1.2))
        p.setBrush(QColor(theme.ACCENT_SOFT))
        p.drawPath(shape)
        font = QFont(self.font())
        font.setPointSizeF(max(6.5, font.pointSizeF() - 1.5))
        p.setFont(font)
        rim = QPen(rgb(theme.EDGE), 1)
        at = data["at"]
        current = None if data["picked"] else self.dialog.feature["params"].get("align") or "origin"
        taken = [to(xy) for _v, _l, xy in data["points"]]  # what the numbers must not overlap
        for value, _label, xy in data["points"]:
            q, chosen = to(xy), value == current
            r = self.DOT_PICKED if chosen else self.DOT
            p.setPen(rim)
            p.setBrush(rgb(theme.SELECT) if chosen else rgb(theme.HOVER) if value == self.hover and self.clickable()
                       else rgb(theme.SKETCH_FREE))
            p.drawEllipse(q, r, r)
            text = ""
            if value.startswith("corner:"):                # "Corner 3" in the list → 3
                text = str(int(value[7:]) + 1)
            elif value.startswith("tag:"):                 # the tag's "Profile point 2" → P2
                text = "P" + str(int(value[4:]) + 1)
            if text:
                c = self._label_spot(q, shape, taken)
                taken.append(c)
                p.setPen(QColor(theme.TEXT))
                p.drawText(QRectF(c.x() - 12, c.y() - 8, 24, 16), Qt.AlignCenter, text)
        if data["picked"] and at is not None:              # the point picked in the sketch
            p.setPen(rim)
            p.setBrush(rgb(theme.SELECT))
            p.drawEllipse(to(at), self.DOT_PICKED, self.DOT_PICKED)
        path = data["path"]
        if path is not None and at is not None and tuple(path) != tuple(at):      # offset: where the path passes
            a, b = to(at), to(path)
            p.setPen(QPen(QColor(theme.TEXT_MUTED), 1, Qt.DashLine))
            p.drawLine(a, b)
            p.setPen(QPen(QColor(theme.ERROR), 1.6))
            p.drawLine(QPointF(b.x() - 6, b.y()), QPointF(b.x() + 6, b.y()))
            p.drawLine(QPointF(b.x(), b.y() - 6), QPointF(b.x(), b.y() + 6))


def cut_list_summary(dialog):
    """The info row of the Cut list dialog: how many rows and how many parts the table will have."""
    try:
        table = FR.cut_list(dialog.base_state, dialog.feature["params"])
    except Exception:                                   # incomplete selection: the error row says so already
        return ""
    parts = sum(len(row["parts"]) for row in table["rows"])
    rows = len(table["rows"])
    return ((tr("{n} row") if rows == 1 else tr("{n} rows")).format(n=rows) + ", "
            + (tr("{n} part") if parts == 1 else tr("{n} parts")).format(n=parts) + ". "
            + tr("The table opens when you accept (later: Frame ▾ → Cut list table)."))


# ---------------------------------------------------------------------------------------------------------
# Frame dialog: path highlights and picking corners on screen
# ---------------------------------------------------------------------------------------------------------
# FeatureDialog calls these functions:
#
#   frame_overlays  Highlights the face, part (object) and sketch selections in the path box by their edges: Frame
#                   follows their edges. With "Corner overrides" on, it puts a point of fixed screen size, like the
#                   points in a sketch, on every corner of the path; the point of a corner selected in a corner box
#                   is in the selection colour and a little larger. While a corner box is active the other
#                   highlights are only shown (not clickable).
#   through_highlight  turns a click on the highlight of an inactive box into a click on the geometry underneath.
#   corner_click    adds a click on a corner point to the active corner box as a corner; removes it if the corner is
#                   already in that box. While a corner box is active nothing else is selected (the selection kind
#                   of the boxes is "corner": it makes nothing in the model selectable).
#
# The corners come from the engine's own path network (frames.Network): the nodes where a segment end meets another
# end or a segment passing through it. The joint of curves that merge tangentially into one segment is not a corner.
TYPE_BOXES = ("ov_miter", "ov_butt", "ov_coped", "ov_none")
CORNER_BOXES = TYPE_BOXES + ("ov_flip",)
MARK = "_frame_corner"                              # highlight key of the corner points
DOT, DOT_PICKED = 7.0, 9.0                          # pixels on screen (like sketch points)
WHOLE = ("face", "part", "sketch")                  # path items that stay one pick, their edges followed
_TOL = 10 * FR.NODE_TOL


def _path_items(dialog):
    return [tuple(it) for it in dialog.fields["path"].items]


def _corners(dialog):
    """The corner positions of the path. Not recomputed unless the path or "Merge tangent segments" changes."""
    items = _path_items(dialog)
    merge = bool(dialog.feature["params"].get("merge", True))
    key = (id(dialog.base_state), repr(items), merge)
    cached = dialog.__dict__.get("_frame_net")
    if cached is not None and cached[0] == key:
        return cached[1]
    corners = []
    if items:
        try:
            ctx = FR._ctx(dialog.base_state, {"id": dialog.feature["id"], "params": {"path": items}})
            net = FR.Network(FR.path_edges(ctx), merge)
            corners = [np.asarray(net.pos[n], float) for n in range(len(net.pos))
                       if net.ends[n] and len(net.ends[n]) + len(net.through[n]) >= 2]
        except Exception:                               # incomplete / broken selection: the error row says so already
            corners = []
    dialog._frame_net = (key, corners)
    return corners


def _corner_item(dialog, point):
    """The corner at `point` as a corner box selection: the sketch point at that position of one of the path's
    sketches (it follows the sketch), otherwise the vertex at that position of one of the path's parts.
    ("vertex", ref) or None."""
    from .. import features as F
    from .. import kernel as K
    state = dialog.base_state
    sketches, parts = [], []
    for kind, ref in _path_items(dialog):
        if kind == "sketch":
            sketches.append(ref)
        elif kind == "part":
            parts.append(ref)
        elif isinstance(ref, dict):
            if ref.get("sketch") is not None:
                sketches.append(ref["sketch"])
            elif ref.get("part") is not None:
                parts.append(ref["part"])
    for sid in dict.fromkeys(sketches):
        sr = state.sketches.get(sid)
        if sr is None:
            continue
        for point_id, uv in sr.sketch.points.items():
            if np.linalg.norm(np.asarray(sr.plane.to_world(*uv), float) - point) < FR.NODE_TOL:
                return ("vertex", F.sketch_point_ref(sr, sid, point_id))
    for pid in dict.fromkeys(parts):
        part = state.parts.get(pid)
        if part is None:
            continue
        every = np.asarray(K.vertex_points(part.shape), float).reshape(-1, 3)
        if len(every) and float(np.linalg.norm(every - point, axis=1).min()) < FR.NODE_TOL:
            return ("vertex", F.make_vertex_ref(pid, point, part.shape))
    return None


def _toggle_corner(dialog, box, item):
    """Adds the corner to the box (removes it if it is there). A corner has one type only: if it is in another type
    box it is taken out of it."""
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
    for old in list(box.items):                         # same corner by another pick (part vertex / sketch point)
        if np.linalg.norm(np.asarray(old[1].get("c", here + 1.0), float) - here) < FR.NODE_TOL:
            box.toggle(old)
            return
    box.toggle(item)


def on_corner_box(dialog):
    active = dialog.active_field
    return dialog.ftype == "frame" and active is not None and active.key in CORNER_BOXES


def corner_click(dialog, pick):
    """A click on a corner point in the Frame dialog; True: handled (or ignored while a corner box is active:
    corner boxes take corners only)."""
    if dialog.ftype != "frame":
        return False
    on_box = on_corner_box(dialog)
    if pick.kind == "overlay" and isinstance(pick.key, tuple) and pick.key[0] == MARK:
        corners = dialog.__dict__.get("_frame_corners", [])
        if not on_box:
            dialog.main.status.showMessage(
                "Click one of the corner boxes first (Miter at, Butt at…), then the corner.", 6000)
        elif pick.key[1] < len(corners):
            _toggle_corner(dialog, dialog.active_field, _corner_item(dialog, corners[pick.key[1]]))
        return True
    return on_box


def through_highlight(dialog, pick):
    """In the Frame dialog a click on another box's highlight does not change that box: the click goes to the
    geometry under the highlight — to what the active box can take. (In FreeShape clicking a highlight removes the
    selection from its box; with "Angle reference" active, clicking a line in the path would remove the line from
    the path.) Returns: the pick to handle, or None (nothing underneath that the active box would take: ignored)."""
    if dialog.ftype != "frame" or pick.kind != "overlay" or not isinstance(pick.key, tuple):
        return pick
    box, active = dialog.fields.get(pick.key[0]), dialog.active_field
    if box is None or active is None or box is active or not dialog._field_shown(active):
        return pick
    vp = dialog.main.viewport
    xy = getattr(vp, "last_click", None)
    if xy is None:
        return None
    return vp.pick(xy[0], xy[1], kinds=set(vp.select_filter or ()))    # (with kinds given, highlights are skipped)


def frame_overlays(dialog, overlays):
    """The highlights of the Frame dialog: face and part selections by their edges, corners as fixed-size points."""
    dialog.__dict__.pop("_frame_corners", None)
    if dialog.ftype != "frame":
        return overlays
    from .. import kernel as K
    from . import theme
    state, items = dialog.base_state, _path_items(dialog)
    marked = bool(dialog.feature["params"].get("overrides"))
    passive = on_corner_box(dialog)
    out = []
    for key, g in overlays:
        if isinstance(key, tuple) and key[0] in CORNER_BOXES and marked:
            continue                                    # selected corners: the points below
        if isinstance(key, tuple) and key[0] == "path" and key[1] < len(items) and items[key[1]][0] in WHOLE:
            continue                                    # below, by their edges
        out.append((None if passive else key, g))
    for i, (kind, ref) in enumerate(items):
        if kind not in WHOLE:
            continue
        try:
            edges = FR.item_edges(state, kind, ref)
        except Exception:                               # lost face / part / sketch: the error row says so
            continue
        for e in edges:
            out.append((None if passive else ("path", i), ("poly", K.discretize_edge(e))))
    if not marked:
        return out
    corners = _corners(dialog)
    chosen = [np.asarray(ref["c"], float) for box in CORNER_BOXES if box in dialog.fields
              for _kind, ref in dialog.fields[box].items if isinstance(ref, dict) and "c" in ref]
    for k, p in enumerate(corners):
        picked = any(np.linalg.norm(c - p) < _TOL for c in chosen)
        out.append(((MARK, k), ("point", (p, DOT_PICKED if picked else DOT,
                                          theme.SELECT if picked else theme.SKETCH_FREE))))
    dialog._frame_corners = corners
    return out


# ---------------------------------------------------------------------------------------------------------
# Cut list table
# ---------------------------------------------------------------------------------------------------------
class CutListTable(QDialog):
    """The Cut list table window (Frame ▾ → Cut list table). It stays open while you work and follows the model.
    Right-click a column header: move left / right, hide, show the hidden ones — these are stored in the Cut list
    feature (undoable). Clicking a row selects that row's parts in the model."""

    def __init__(self, main, fid=None):
        super().__init__(main, Qt.Tool)
        self.main = main
        self.doc = main.doc
        self.fid = fid
        self.setWindowTitle(tr("Cut list — {name}").format(name=self.doc.name))
        self.resize(720, 360)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        self.which = QComboBox()
        self.which.setToolTip(tr("The Cut list feature shown"))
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
        hh.setToolTip(tr("Right-click a column for: move left, move right, hide, show hidden columns"))
        lay.addWidget(self.table, 1)
        row = QHBoxLayout()
        self.b_edit = QPushButton(tr("Edit…"))
        self.b_edit.setToolTip(tr("Open the Cut list feature (which frames it lists, column overrides)"))
        self.b_edit.clicked.connect(self.edit_feature)
        row.addWidget(self.b_edit)
        self.b_show = QPushButton(tr("Show all columns"))
        self.b_show.clicked.connect(lambda: self.set_columns(hidden=[]))
        row.addWidget(self.b_show)
        row.addStretch(1)
        self.b_copy = QPushButton(tr("Copy table"))
        self.b_copy.setToolTip(tr("Copy as a table you can paste into a spreadsheet"))
        self.b_copy.clicked.connect(self.copy_table)
        row.addWidget(self.b_copy)
        self.b_csv = QPushButton(tr("Export CSV…"))
        self.b_csv.clicked.connect(self._export)
        row.addWidget(self.b_csv)
        close = QPushButton(tr("Close"))
        close.clicked.connect(self.close)
        row.addWidget(close)
        lay.addLayout(row)
        self._filling = False
        self._listener = lambda: self.refresh()
        self.doc.listeners.append(self._listener)
        self.refresh()

    # ---- content
    def data(self):
        """The data of the table shown (what frames.cut_list returns), or None."""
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
                                     tr("No cut list yet — make one with Frame ▾ → Cut list."))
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
            hidden = " · " + tr("hidden: {names}").format(names=", ".join(t["hidden"])) if t["hidden"] else ""
            self.summary.setText(tr("{n} row(s), {parts} part(s)").format(n=len(t["rows"]), parts=parts) + hidden)
        finally:
            self._filling = False

    def _rows_selected(self):
        """The parts of the selected rows are selected in the model."""
        t = self.data()
        if self._filling or t is None or self.main.mode != "idle":
            return
        from .viewport import Pick
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        pids = [pid for r in rows if r < len(t["rows"]) for pid in t["rows"][r]["parts"]
                if pid in self.doc.state.parts]
        self.main.viewport.set_selection([Pick("part", (pid,)) for pid in pids])

    # ---- columns
    def _header_menu(self, pos):
        t = self.data()
        if t is None:
            return
        hh = self.table.horizontalHeader()
        c = hh.logicalIndexAt(pos)
        m = QMenu(self)
        if 0 <= c < len(t["columns"]):
            name = t["columns"][c]
            a = m.addAction(tr("Move left"), lambda: self.move_column(name, -1))
            a.setEnabled(c > 0)
            a = m.addAction(tr("Move right"), lambda: self.move_column(name, 1))
            a.setEnabled(c < len(t["columns"]) - 1)
            a = m.addAction(tr("Hide column"), lambda: self.hide_column(name))
            a.setEnabled(len(t["columns"]) > 1)
        if t["hidden"]:
            m.addSeparator()
            for name in t["hidden"]:
                m.addAction(tr("Show {name}").format(name=name), lambda name=name: self.show_column(name))
            m.addAction(tr("Show all columns"), lambda: self.set_columns(hidden=[]))
        m.addSeparator()
        m.addAction(tr("Copy table"), self.copy_table)
        m.exec(hh.mapToGlobal(pos))

    def set_columns(self, order=None, hidden=None):
        """Writes the column order / the hidden columns to the Cut list feature (an undoable edit)."""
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
        """Swaps the column with its visible neighbour (step: -1 left, +1 right)."""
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

    # ---- export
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
