"""Drawing tab interface: the sheet canvas, the list of views and annotations, and the tools —
inserting base / projected / isometric views, dimensions, notes, sheet setup, and DXF / PDF export."""
from __future__ import annotations

import math
import os

import numpy as np
from PySide6.QtCore import QEvent, QMarginsF, QPointF, QRectF, QSize, QSizeF, Qt, Signal
from PySide6.QtGui import (QBrush, QColor, QCursor, QFont, QFontMetricsF, QImage, QPageLayout, QPageSize, QPainter,
                           QPainterPath, QPdfWriter, QPen, QPolygonF, QTransform)
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QColorDialog, QDialog, QDialogButtonBox,
                               QDoubleSpinBox, QFileDialog, QFormLayout, QFrame, QGridLayout, QHBoxLayout,
                               QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox, QPlainTextEdit, QPushButton,
                               QSpinBox, QTreeWidget, QTreeWidgetItem, QVBoxLayout, QWidget)

from .. import drawing as DW
from .. import iso286
from .. import kernel as K
from ..sketch import Sketch, ORIGIN
from ..i18n import tr
from ..drawing import DIRECTIONS, LAYER_STYLE, SCALES, SHEETS, TITLE_FIELDS, scale_label
from . import filedlg, theme
from .icons import icon

ROLE_ID = Qt.UserRole + 1
ACCENT = QColor(31, 111, 209)
HOVER = QColor(240, 138, 36)
SNAP_PX = 9

LAYER_COLOR = {
    "TRIM": QColor(190, 194, 200), "BORDER": QColor(20, 22, 26), "BORDER_THIN": QColor(20, 22, 26),
    "BORDER_TEXT": QColor(40, 44, 50), "TITLE": QColor(20, 22, 26), "TITLE_THIN": QColor(40, 44, 50),
    "TITLE_LABEL": QColor(120, 126, 134), "TITLE_TEXT": QColor(20, 22, 26), "VISIBLE": QColor(14, 16, 20),
    "HIDDEN": QColor(70, 76, 86), "TANGENT": QColor(140, 146, 154), "CENTER": QColor(70, 76, 86),
    "DIM": QColor(14, 16, 20), "DIM_LOST": QColor(217, 48, 37), "NOTE": QColor(14, 16, 20),
    "BEND": QColor(200, 40, 40), "HATCH": QColor(70, 76, 86), "CUT": QColor(14, 16, 20),
    "CUT_THICK": QColor(14, 16, 20), "DETAIL": QColor(14, 16, 20), "BOM": QColor(14, 16, 20),
    "BOM_THICK": QColor(14, 16, 20), "BALLOON": QColor(14, 16, 20), "SKETCH": QColor(14, 16, 20),
    "BREAKOUT": QColor(60, 64, 72),
}


# =========================================================================== painting the sheet
class _Group:
    """One owner's items (a view, a dimension, the border …) turned into painter paths, per layer."""

    def __init__(self):
        self.paths = {}     # layer -> QPainterPath (strokes)
        self.fills = {}     # layer -> QPainterPath (filled triangles)
        self.texts = []     # (layer, pos, text, h, angle, ha, va)
        self.box = None     # paper bounds [x0, y0, x1, y1]

    def grow(self, pts):
        a = np.asarray(pts, float).reshape(-1, 2)
        lo, hi = a.min(axis=0), a.max(axis=0)
        if self.box is None:
            self.box = [lo[0], lo[1], hi[0], hi[1]]
        else:
            self.box = [min(self.box[0], lo[0]), min(self.box[1], lo[1]), max(self.box[2], hi[0]),
                        max(self.box[3], hi[1])]


def build_groups(items):
    groups = {}
    for it in items:
        kind, layer, owner = it[0], it[1], it[2]
        g = groups.setdefault(owner, _Group())
        if kind == "text":
            _k, _l, _o, pos, txt, h, ang, ha, va = it[:9]
            g.texts.append((layer, pos, txt, h, ang, ha, va, *it[9:]))
            w = max(len(txt), 1) * h * 0.62
            g.grow([(pos[0] - w, pos[1] - h * 1.4), (pos[0] + w, pos[1] + h * 1.4)])
            continue
        if kind == "tri":
            path = g.fills.setdefault(layer, QPainterPath())
            path.addPolygon(QPolygonF([QPointF(*it[3]), QPointF(*it[4]), QPointF(*it[5])]))
            path.closeSubpath()
            g.grow([it[3], it[4], it[5]])
            continue
        path = g.paths.setdefault(layer, QPainterPath())
        if kind == "line":
            path.moveTo(QPointF(*it[3]))
            path.lineTo(QPointF(*it[4]))
            g.grow([it[3], it[4]])
        elif kind in ("circle", "arc"):
            c, r = it[3], it[4]
            a0, a1 = (0.0, 360.0) if kind == "circle" else (it[5], it[6])
            if a1 < a0:
                a1 += 360.0
            n = max(12, int((a1 - a0) / 4))
            pts = [(c[0] + r * math.cos(math.radians(a0 + (a1 - a0) * i / n)),
                    c[1] + r * math.sin(math.radians(a0 + (a1 - a0) * i / n))) for i in range(n + 1)]
            path.moveTo(QPointF(*pts[0]))
            for q in pts[1:]:
                path.lineTo(QPointF(*q))
            g.grow([(c[0] - r, c[1] - r), (c[0] + r, c[1] + r)])
        elif kind == "poly":
            pts = it[3]
            path.moveTo(QPointF(*pts[0]))
            for q in pts[1:]:
                path.lineTo(QPointF(*q))
            g.grow(pts)
    return groups


_FONT = None


def _font():
    global _FONT
    if _FONT is None:
        f = QFont("Arial")
        f.setPixelSize(100)
        _FONT = (f, QFontMetricsF(f))
    return _FONT


def _font_for(family, bold=False, italic=False):
    f = QFont(family or "Arial")
    f.setPixelSize(100)
    f.setBold(bool(bold))
    f.setItalic(bool(italic))
    return f, QFontMetricsF(f)


def draw_text(p, pos, txt, h, ang, ha, va, color, family=None, bold=False, italic=False):
    """Text in paper space (y up), `h` = capital height in mm, like DXF text."""
    if family or bold or italic:
        f, fm = _font_for(family, bold, italic)
    else:
        f, fm = _font()
    cap = fm.capHeight() or 70.0
    k = h / cap
    w = fm.horizontalAdvance(txt)
    dx = {"left": 0.0, "center": -w / 2, "right": -w}.get(ha, 0.0)
    dy = {"baseline": 0.0, "bottom": -fm.descent(), "middle": cap / 2, "top": cap}.get(va, 0.0)
    p.save()
    p.translate(pos[0], pos[1])
    p.rotate(ang)
    p.scale(k, -k)
    p.setFont(f)
    p.setPen(color)
    p.drawText(QPointF(dx, dy), txt)
    p.restore()


def paint_groups(p, groups, px_per_mm, colors=None, only=None, override=None, print_mode=False, doc=None):
    """Draw cached groups with the painter already mapping paper mm (y up) to the device.
    override: QColor to draw everything in (highlights). `doc` resolves sheet-sketch layer styles ("SK:<name>")."""
    for owner, g in groups.items():
        if only is not None and owner not in only:
            continue
        for layer, path in g.paths.items():
            if layer == "TRIM" and print_mode:
                continue
            dyn = DW.sketch_layer_style(doc, layer[3:]) if layer.startswith("SK:") else None
            if dyn is not None:
                wd, dash, hexcol = dyn
                col = override or (QColor(hexcol) if hexcol else (colors or LAYER_COLOR).get("SKETCH", QColor(0, 0, 0)))
            else:
                wd, dash, _c, _lt = LAYER_STYLE.get(layer, (0.25, None, 7, ""))
                col = override or (colors or LAYER_COLOR).get(layer, QColor(0, 0, 0))
            min_w = 0.0 if print_mode else 1.0 / px_per_mm
            w = max(wd, min_w) if override is None else max(wd, min_w) + 1.6 / px_per_mm
            pen = QPen(col, w)
            pen.setCapStyle(Qt.FlatCap if dash else Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            if dash:
                pen.setDashPattern([max(x / w, 0.5) for x in dash])
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawPath(path)
        for layer, path in g.fills.items():
            col = override or (colors or LAYER_COLOR).get(layer, QColor(0, 0, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawPath(path)
        for (layer, pos, txt, h, ang, ha, va, *extras) in g.texts:
            col = override or (colors or LAYER_COLOR).get(layer, QColor(0, 0, 0))
            family = extras[0] if len(extras) > 0 else None
            bold = bool(extras[1]) if len(extras) > 1 else False
            italic = bool(extras[2]) if len(extras) > 2 else False
            hexcol = extras[3] if len(extras) > 3 else None
            if hexcol:
                col = QColor(hexcol)
            draw_text(p, pos, txt, h, ang, ha, va, col, family, bold, italic)


def render_sheet_image(doc, w=480, h=300, groups=None):
    """A picture of the sheet (for the home page)."""
    groups = groups or build_groups(doc.items())
    W, H = doc.sheet_size()
    img = QImage(w, h, QImage.Format_ARGB32)
    img.fill(QColor(236, 238, 241))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing, True)
    k = min((w - 20) / W, (h - 20) / H)
    ox, oy = (w - W * k) / 2, (h + H * k) / 2
    p.setTransform(QTransform(k, 0, 0, -k, ox, oy))
    p.fillRect(QRectF(0, 0, W, H), QColor("white"))
    paint_groups(p, groups, k, doc=doc)
    p.end()
    return img


def export_pdf(doc, path, groups=None):
    groups = groups or build_groups(doc.items())
    W, H = doc.sheet_size()
    pdf = QPdfWriter(path)
    pdf.setResolution(1200)
    pdf.setPageLayout(QPageLayout(QPageSize(QSizeF(W, H), QPageSize.Millimeter, doc.sheet.get("size", "")),
                                  QPageLayout.Portrait, QMarginsF(0, 0, 0, 0)))
    pdf.setTitle(doc.title_value("title"))
    pdf.setCreator("FreeShape")
    p = QPainter(pdf)
    p.setRenderHint(QPainter.Antialiasing, True)
    dpmm = pdf.resolution() / 25.4
    p.setTransform(QTransform(dpmm, 0, 0, -dpmm, 0, H * dpmm))
    paint_groups(p, groups, dpmm, print_mode=True, doc=doc)
    p.end()


# =========================================================================== a Sketcher on the sheet
class _SheetCam:
    """The camera-shaped slice of the 3D view the Sketcher uses, over a DrawingCanvas: paper mm to screen px."""

    perspective = False

    def __init__(self, canvas):
        self._canvas = canvas

    @property
    def scale(self):                                    # world mm per pixel, as Camera.scale
        return 1.0 / self._canvas.z

    @property
    def w(self):
        return self._canvas.width()

    @property
    def h(self):
        return self._canvas.height()

    def to_screen(self, p):
        v = np.asarray(p, float)
        flat = v.reshape(-1, 3)
        c = self._canvas
        out = np.column_stack([c.off.x() + flat[:, 0] * c.z, c.off.y() - flat[:, 1] * c.z, np.zeros(len(flat))])
        return out[0] if v.ndim == 1 else out.reshape(v.shape)


class SheetViewport:
    """The 3D-view interface Sketcher expects (ray_plane, cam, pick, prompts' widget…), backed by a
    DrawingCanvas. The sketch plane is the sheet itself — paper millimetres, 1:1, origin at the sketch's paper
    position — so the Sketch's own coordinates never change when it is moved on the sheet. There is no model
    behind a sheet sketch: pick() finds nothing, and the tools that project part edges simply do nothing."""

    def __init__(self, canvas, ctl):
        self.widget = canvas
        self.canvas = canvas
        self.ctl = ctl
        self.cam = _SheetCam(canvas)
        self.part_shapes = {}
        self.selection = []
        self.hover = None
        self.overlay_focus = []

    @property
    def status_text(self):
        return self.ctl.hint

    @status_text.setter
    def status_text(self, value):
        self.ctl.hint = value

    def ray_plane(self, x, y, plane):
        P = self.canvas.to_paper(x, y)
        return np.array([P[0], P[1], 0.0])

    def pick(self, x, y, kinds=None, skip=None):
        return None

    def toggle(self, pick):
        pass

    def width(self):
        return self.canvas.width()

    def height(self):
        return self.canvas.height()

    def update(self):
        self.canvas.update()

    def setFocus(self):
        self.canvas.setFocus()

    def window(self):
        return self.canvas.window()


# =========================================================================== the canvas
class DrawingCanvas(QWidget):
    def __init__(self, ctl):
        super().__init__()
        self.ctl = ctl
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.z = 2.0                 # pixels per mm
        self.off = QPointF(40, 600)  # screen position of the paper origin
        self._groups = None
        self._groups_for = None
        self._press = None
        self._fitted_for = None
        self._zoom_timer = None
        self._pic = None

    # ------------------------------------------------------------------ coordinates
    def T(self):
        return QTransform(self.z, 0, 0, -self.z, self.off.x(), self.off.y())

    def to_screen(self, xy):
        return QPointF(self.off.x() + xy[0] * self.z, self.off.y() - xy[1] * self.z)

    def to_paper(self, x, y):
        return np.array([(x - self.off.x()) / self.z, (self.off.y() - y) / self.z])

    def fit(self):
        doc = self.ctl.doc
        if doc is None:
            return
        W, H = doc.sheet_size()
        k = min((self.width() - 40) / W, (self.height() - 40) / H)
        self.z = max(k, 0.05)
        self.off = QPointF((self.width() - W * self.z) / 2, (self.height() + H * self.z) / 2)
        self.update()

    def groups(self):
        """Painter paths per owner — rebuilt only for owners whose items changed."""
        doc = self.ctl.doc
        key = (id(doc), doc.version)
        if self._groups_for != key:
            old = getattr(self, "_gcache", {}) if getattr(self, "_gcache_doc", None) is doc else {}
            new, groups = {}, {}
            for owner, lst in doc.items_by_owner().items():
                hit = old.get(owner)
                if hit is not None and hit[0] is lst:
                    grp = hit[1]
                else:
                    grp = build_groups(lst).get(owner, _Group())
                new[owner] = (lst, grp)
                groups[owner] = grp
            self._gcache, self._gcache_doc = new, doc
            self._groups = groups
            self._groups_for = key
        return self._groups

    # ------------------------------------------------------------------ painting
    def _sheet_picture(self, doc, moving):
        """The sheet (everything but what's being dragged) drawn once into a picture, redrawn only when
        something changes or the zoom settles. Panning just slides it."""
        from PySide6.QtGui import QPixmap
        dpr = self.devicePixelRatioF()
        W, H = doc.sheet_size()
        key = (id(doc), doc.version, round(self.z, 9), tuple(sorted(map(str, moving))), self.width(), self.height(),
               dpr)
        pic = getattr(self, "_pic", None)
        if pic is not None and pic["key"] == key:
            # same picture; usable as long as the visible area is inside what it covers
            dx, dy = self.off.x() - pic["off"].x(), self.off.y() - pic["off"].y()
            if abs(dx) <= pic["mx"] and abs(dy) <= pic["my"]:
                return pic
        mx, my = self.width() * 0.5, self.height() * 0.5             # margin so panning doesn't redraw at once
        pw, ph = int((self.width() + 2 * mx) * dpr), int((self.height() + 2 * my) * dpr)
        pm = QPixmap(max(pw, 1), max(ph, 1))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setTransform(QTransform(self.z, 0, 0, -self.z, self.off.x() + mx, self.off.y() + my))
        p.fillRect(QRectF(0, 0, W, H), QColor("white"))
        groups = self.groups()
        if moving:
            paint_groups(p, {k: g for k, g in groups.items() if k not in moving}, self.z, doc=doc)
        else:
            paint_groups(p, groups, self.z, doc=doc)
        p.end()
        self._pic = {"key": key, "pm": pm, "off": QPointF(self.off), "mx": mx, "my": my, "z": self.z}
        return self._pic

    def paintEvent(self, _e):
        doc = self.ctl.doc
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(226, 229, 233))
        if doc is None or getattr(doc, "kind", "") != "drawing":
            p.end()
            return
        if self._fitted_for != id(doc):
            self._fitted_for = id(doc)
            self.fit()
        p.setRenderHint(QPainter.Antialiasing, True)
        W, H = doc.sheet_size()
        r = QRectF(self.to_screen((0, H)), self.to_screen((W, 0)))
        for i, a in enumerate((26, 16, 8)):
            p.fillRect(r.adjusted(-1 + i, 2 + i * 1.5, 3 + i * 1.5, 4 + i * 2), QColor(0, 0, 0, a))
        ctl = self.ctl
        moving, delta = ctl.moving()
        edit_id = ctl.sketch_edit["id"] if getattr(ctl, "sketch_edit", None) else None
        pic = getattr(self, "_pic", None)
        zooming = self._zoom_timer is not None and self._zoom_timer.isActive() and pic is not None \
            and pic["key"][0] == id(doc) and pic["key"][1] == doc.version
        if zooming and abs(pic["z"] - self.z) > 1e-12:
            # mid-zoom: stretch the last picture; a sharp one is drawn when the wheel stops
            k = self.z / pic["z"]
            p.save()
            p.translate(self.off.x(), self.off.y())
            p.scale(k, k)
            p.translate(-pic["off"].x() - pic["mx"], -pic["off"].y() - pic["my"])
            p.drawPixmap(QPointF(0, 0), pic["pm"])
            p.restore()
        else:
            pic = self._sheet_picture(doc, moving | {edit_id} if edit_id else moving)
            p.drawPixmap(QPointF(self.off.x() - pic["off"].x() - pic["mx"], self.off.y() - pic["off"].y() - pic["my"]),
                         pic["pm"])
        p.setTransform(self.T())
        groups = self.groups()
        if moving:
            p.save()
            p.translate(delta[0], delta[1])
            paint_groups(p, {k: g for k, g in groups.items() if k in moving}, self.z, doc=doc)
            p.restore()
        # highlights: hovered / selected views and annotations
        hl = {}
        for oid in ctl.selection:
            hl[oid] = ACCENT
        if ctl.hover_id and ctl.hover_id not in hl:
            hl[ctl.hover_id] = HOVER
        for oid, col in hl.items():
            off_ = delta if oid in moving else (0.0, 0.0)
            if doc.annot(oid) is not None or (getattr(doc, "sketch", None) and doc.sketch(oid) is not None):
                p.save()
                p.translate(*off_)
                paint_groups(p, groups, self.z, only={oid}, override=QColor(col), doc=doc)
                p.restore()
            v = doc.view(oid)
            if v is not None:
                x0, y0, x1, y1 = doc.view_box(v)
                p.setPen(QPen(col, 1.2 / self.z, Qt.DashLine))
                p.setBrush(QColor(col.red(), col.green(), col.blue(), 14))
                p.drawRect(QRectF(x0 - 3 + off_[0], y0 - 3 + off_[1], x1 - x0 + 6, y1 - y0 + 6))
            if ":" in str(oid):                            # a breakout boundary, selected or hovered
                vid, bid = str(oid).split(":", 1)
                vv = doc.view(vid)
                bo = doc.breakout(vv, bid) if vv is not None and getattr(doc, "breakout", None) else None
                if bo is not None:
                    p.setPen(QPen(QColor(col), 1.8 / self.z))
                    p.setBrush(Qt.NoBrush)
                    for run in doc.breakout_boundary_runs(vv, bo):
                        pts = [QPointF(q[0] + off_[0], q[1] + off_[1]) for q in run]
                        if len(pts) >= 2:
                            p.drawPolyline(QPolygonF(pts))
        ctl.draw_tool_overlay(p, self)
        if edit_id:
            ctl.draw_sketch(p, self)                    # the sketch being edited, in paper coordinates
        p.resetTransform()
        if edit_id:
            # its dimensions, constraint badges and box: the Sketcher's overlay works in screen pixels
            ed = ctl.sketch_edit
            ed["sketcher"].draw_overlay(ed["adapter"], p)
        if ctl.hint:
            f = QFont()
            f.setPixelSize(12)
            p.setFont(f)
            warn = ctl.hint.startswith("⚠")
            p.setPen(QColor(217, 48, 37) if warn else QColor(90, 96, 106))
            p.drawText(QRectF(12, self.height() - 26, self.width() - 24, 18), Qt.AlignLeft | Qt.AlignVCenter,
                       ctl.hint)
        top = "⚠ " + doc.error if doc.error else ("Working out the exact views…" if ctl.busy() else "")
        if top:
            f = QFont()
            f.setPixelSize(12)
            p.setFont(f)
            p.setPen(QColor(217, 48, 37) if doc.error else QColor(90, 96, 106))
            p.drawText(QRectF(12, 8, self.width() - 24, 18), Qt.AlignLeft | Qt.AlignVCenter, top)
        p.end()

    # ------------------------------------------------------------------ input
    def wheelEvent(self, e):
        f = 1.0015 ** e.angleDelta().y()
        pos = e.position()
        before = self.to_paper(pos.x(), pos.y())
        self.z = float(np.clip(self.z * f, 0.05, 200))
        self.off = QPointF(pos.x() - before[0] * self.z, pos.y() + before[1] * self.z)
        if self._zoom_timer is None:
            from PySide6.QtCore import QTimer
            self._zoom_timer = QTimer(self)
            self._zoom_timer.setSingleShot(True)
            self._zoom_timer.timeout.connect(self.update)
        self._zoom_timer.start(140)
        self.update()

    def mousePressEvent(self, e):
        pos = e.position()
        self._press = (pos.x(), pos.y(), e.button())
        self._last = (pos.x(), pos.y())
        self._moved = False
        if e.button() == Qt.LeftButton:
            self.ctl.press(pos.x(), pos.y(), e)
        self.setFocus()

    def mouseMoveEvent(self, e):
        pos = e.position()
        x, y = pos.x(), pos.y()
        if self._press is not None:
            if abs(x - self._press[0]) + abs(y - self._press[1]) > 3:
                self._moved = True
            if self._press[2] in (Qt.MiddleButton, Qt.RightButton) and self._moved:
                self.off += QPointF(x - self._last[0], y - self._last[1])
                self._last = (x, y)
                self.setCursor(Qt.ClosedHandCursor)
                self.update()
                return
            if self._press[2] == Qt.LeftButton:
                self.ctl.drag(x, y, e, self._moved)
            self._last = (x, y)
            return
        self.ctl.hover(x, y, e)

    def mouseReleaseEvent(self, e):
        pos = e.position()
        press, self._press = self._press, None
        self.setCursor(Qt.ArrowCursor)
        if press is None:
            return
        if press[2] == Qt.RightButton and not self._moved:
            self.ctl.context(pos.x(), pos.y(), e.globalPosition().toPoint())
            return
        if press[2] == Qt.LeftButton:
            self.ctl.release(pos.x(), pos.y(), e, self._moved)

    def mouseDoubleClickEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.ctl.double_click(e.position().x(), e.position().y(), e)

    def keyPressEvent(self, e):
        if not self.ctl.key(e):
            super().keyPressEvent(e)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if self.ctl.doc is not None and getattr(self.ctl.doc, "kind", "") == "drawing" and \
                self._fitted_for == id(self.ctl.doc) and e.oldSize().width() > 0:
            # keep the sheet centred
            dx = (e.size().width() - e.oldSize().width()) / 2
            dy = (e.size().height() - e.oldSize().height()) / 2
            self.off += QPointF(dx, dy)


# =========================================================================== left panel
class DrawingPanel(QWidget):
    itemClicked = Signal(str)
    itemDouble = Signal(str)
    itemContext = Signal(str, object)

    def __init__(self):
        super().__init__()
        self.setObjectName("leftpanel")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        h = QLabel("Drawing")
        h.setObjectName("sectionHeader")
        lay.addWidget(h)
        self.source = QLabel("")
        self.source.setWordWrap(True)
        self.source.setObjectName("muted")
        self.source.setContentsMargins(10, 4, 10, 6)
        lay.addWidget(self.source)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setIconSize(QSize(16, 16))
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._ctx)
        self.tree.itemClicked.connect(lambda it: self.itemClicked.emit(it.data(0, ROLE_ID) or ""))
        self.tree.itemDoubleClicked.connect(lambda it: self.itemDouble.emit(it.data(0, ROLE_ID) or ""))
        lay.addWidget(self.tree, 1)
        self.status = QLabel("")
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        self.status.setContentsMargins(10, 6, 10, 8)
        lay.addWidget(self.status)
        self.setMinimumWidth(220)

    def _ctx(self, pos):
        it = self.tree.itemAt(pos)
        if it is not None and it.data(0, ROLE_ID):
            self.itemContext.emit(it.data(0, ROLE_ID), self.tree.viewport().mapToGlobal(pos))

    def populate(self, doc, selection=()):
        self.tree.blockSignals(True)
        self.tree.clear()
        self.source.setText("Shows: " + doc.source_label())
        sheet = QTreeWidgetItem([f"Sheet  {doc.sheet.get('size')} · {scale_label(doc.sheet.get('scale', 1))}"
                                 f" · {'first' if doc.sheet.get('projection') == 'first' else 'third'} angle"])
        sheet.setIcon(0, icon("sheet", 16))
        sheet.setData(0, ROLE_ID, "__sheet")
        self.tree.addTopLevelItem(sheet)
        vh = QTreeWidgetItem([f"Views ({len(doc.views)})"])
        vh.setFlags(Qt.ItemIsEnabled)
        self.tree.addTopLevelItem(vh)
        names = {k: n for n, (d, _u) in DIRECTIONS.items() for k in [tuple(np.round(DW._unit(d), 6))]}
        for v in doc.views:
            nm = names.get(tuple(np.round(DW._unit(v["d"]), 6)))
            kind = {"base": "Base view", "projected": "Projected view", "iso": "Isometric view"}.get(v["type"], "View")
            label = f"{kind}" + (f" — {nm}" if nm and nm != "Isometric" else "")
            if v.get("named"):
                label = f"Named view — {v['named']}"
            if v.get("scale"):
                label += f"  ({scale_label(v['scale'])})"
            it = QTreeWidgetItem([label])
            it.setIcon(0, icon("iso_view" if v["type"] == "iso" else "proj_view" if v["type"] == "projected"
                               else "base_view", 16))
            it.setData(0, ROLE_ID, v["id"])
            vh.addChild(it)
            it.setSelected(v["id"] in selection)
            for bo in v.get("breakouts") or []:
                bit = QTreeWidgetItem([tr("Broken-out section")])
                bit.setIcon(0, icon("breakout", 16))
                bit.setData(0, ROLE_ID, f"{v['id']}:{bo['id']}")
                it.addChild(bit)
                bit.setSelected(f"{v['id']}:{bo['id']}" in selection)
        ah = QTreeWidgetItem([f"Dimensions & notes ({len(doc.annots)})"])
        ah.setFlags(Qt.ItemIsEnabled)
        self.tree.addTopLevelItem(ah)
        for a in doc.annots:
            if a["type"] == "note":
                label = "Note: " + str(a.get("text", "")).split("\n")[0][:30]
                ic = "note"
            elif a["type"] == "bom":
                label, ic = f"Parts list ({len(doc.bom)} rows)", "bom"
            elif a["type"] == "balloon":
                label, ic = f"Balloon {a.get('item')}", "balloon"
            elif a["type"] == "surf":
                label = "Surface finish" if a.get("symbol") == "nop" else \
                    f"Surface finish {a.get('value', '')}".rstrip()
                ic = "surf_finish"
            elif a["type"] == "axis":
                label, ic = tr("Axis"), "axis"
            else:
                g = doc.dim_geometry(a)
                label = doc.dim_text(a, g[2]) if g else "?"
                if any(isinstance(a.get(k), dict) and a[k].get("lost") for k in ("a", "a2", "b", "b2")):
                    label += "  (lost its edge)"
                ic = "dim"
            it = QTreeWidgetItem([label])
            it.setIcon(0, icon(ic, 16))
            it.setData(0, ROLE_ID, a["id"])
            ah.addChild(it)
            it.setSelected(a["id"] in selection)
        sketches = getattr(doc, "sketches", [])
        sh = QTreeWidgetItem([tr("Sketches ({n})").format(n=len(sketches))])
        sh.setFlags(Qt.ItemIsEnabled)
        self.tree.addTopLevelItem(sh)
        for s in sketches:
            n = len((s.get("sketch") or {}).get("entities", {}))
            it = QTreeWidgetItem([tr("Sketch ({n} items)").format(n=n)])
            it.setIcon(0, icon("sketch", 16))
            it.setData(0, ROLE_ID, s["id"])
            sh.addChild(it)
            it.setSelected(s["id"] in selection)
        self.tree.expandAll()
        self.tree.blockSignals(False)
        st = []
        if doc.error:
            st.append("⚠ " + doc.error)
        if not doc.exact_ready() and any(not K.hlr_is_quick(doc.view_shape(v)) for v in doc.views):
            # (a simple part's views are exact as soon as they're drawn)
            st.append("Working out the exact views in the background — round edges look a little faceted "
                      "until then.")
        self.status.setText("\n".join(st) or "Drag views to move them · right-click for options · "
                                             "D dimension · N note · F fit")


# =========================================================================== dialogs
def _combo(items, current=None):
    c = QComboBox()
    for label, data in items:
        c.addItem(label, data)
    if current is not None:
        i = c.findData(current)
        if i >= 0:
            c.setCurrentIndex(i)
    return c


def _scale_items(include_sheet=False):
    out = [("Same as the sheet", None)] if include_sheet else []
    return out + [(scale_label(s), s) for s in SCALES]


class NewDrawingDialog(QDialog):
    """Pick what to draw, the sheet size and the projection standard."""

    def __init__(self, parent, sources, preselect=None, settings=None):
        super().__init__(parent)
        self.setWindowTitle("New drawing")
        self.setMinimumWidth(460)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("<b>What should the drawing show?</b>"))
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setMinimumHeight(220)
        lay.addWidget(self.tree)
        self._sources = []
        first = None
        for group_label, ic, entries in sources:
            top = QTreeWidgetItem([group_label])
            top.setIcon(0, icon(ic, 16))
            self.tree.addTopLevelItem(top)
            for label, src in entries:
                it = QTreeWidgetItem([label])
                it.setIcon(0, icon("part" if src.get("kind") == "studio" else "assembly", 16))
                it.setData(0, ROLE_ID, len(self._sources))
                self._sources.append(src)
                top.addChild(it)
                if first is None or (preselect is not None and _same_source(src, preselect)):
                    first = it
        # a blank drawing: an empty sheet with no model behind it (notes and the title block still work,
        # and the file saves and reopens fine — its source stays None)
        blank_top = QTreeWidgetItem(["No model"])
        blank_top.setIcon(0, icon("drawing", 16))
        self.tree.addTopLevelItem(blank_top)
        blank_item = QTreeWidgetItem(["Blank drawing — empty sheet"])
        blank_item.setIcon(0, icon("drawing", 16))
        blank_src = {"kind": "blank"}
        blank_item.setData(0, ROLE_ID, len(self._sources))
        self._sources.append(blank_src)
        blank_top.addChild(blank_item)
        if first is None:
            first = blank_item
        self.tree.expandAll()
        if first is not None:
            self.tree.setCurrentItem(first)
        f = QFormLayout()
        s = settings
        items = [(f"{k}  ({int(w)} × {int(h)} mm)", k) for k, (w, h) in SHEETS.items()] + [("Custom", "custom")]
        self.size = _combo(items, (s.value("dwg_size", "A3") if s else "A3"))
        self.orient = _combo([("Landscape", False), ("Portrait", True)])
        self.proj = _combo([("First angle (ISO / BS 8888 — UK & Europe)", "first"),
                            ("Third angle (ANSI — USA)", "third")], (s.value("dwg_proj", "first") if s else "first"))
        self.custom_w = QDoubleSpinBox()
        self.custom_w.setRange(10.0, 5000.0)
        self.custom_w.setDecimals(1)
        self.custom_w.setValue(float(s.value("dwg_custom_w", 297.0) if s else 297.0))
        self.custom_h = QDoubleSpinBox()
        self.custom_h.setRange(10.0, 5000.0)
        self.custom_h.setDecimals(1)
        self.custom_h.setValue(float(s.value("dwg_custom_h", 210.0) if s else 210.0))
        self.views = QCheckBox("Add the standard views (front, plan, side and isometric) at a scale that fits")
        self.views.setChecked(True)
        self.drawn = QLineEdit(s.value("dwg_drawn", "") if s else "")
        self.drawn.setPlaceholderText("Your name or initials")
        self.company = QLineEdit(s.value("dwg_company", "") if s else "")
        f.addRow("Sheet", self.size)
        f.addRow("", self.orient)
        f.addRow("Projection", self.proj)
        f.addRow("Drawn by", self.drawn)
        f.addRow("Company", self.company)
        lay.addLayout(f)
        custom_row = QWidget()
        cr = QHBoxLayout(custom_row)
        cr.setContentsMargins(0, 0, 0, 0)
        cr.addWidget(QLabel("Custom width (mm):"))
        cr.addWidget(self.custom_w)
        cr.addWidget(QLabel("Custom height (mm):"))
        cr.addWidget(self.custom_h)
        custom_row.setVisible(self.size.currentData() == "custom")
        self.size.currentIndexChanged.connect(lambda _i: custom_row.setVisible(self.size.currentData() == "custom"))
        lay.addWidget(custom_row)
        lay.addWidget(self.views)
        self.tree.currentItemChanged.connect(lambda _c, _p: self._sync_views_box())
        self._sync_views_box()
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Create drawing")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.tree.itemDoubleClicked.connect(lambda it: self.accept() if it.data(0, ROLE_ID) is not None else None)

    def _sync_views_box(self):
        """The standard views come from a model, so a blank drawing can't have them."""
        src = self.chosen()
        blank = src is not None and src.get("kind") == "blank"
        self.views.setEnabled(not blank)
        if blank:
            self.views.setChecked(False)

    def chosen(self):
        it = self.tree.currentItem()
        if it is None or it.data(0, ROLE_ID) is None:
            return None
        return self._sources[int(it.data(0, ROLE_ID))]


def _same_source(a, b):
    if a.get("kind") != b.get("kind"):
        return False
    if a.get("kind") == "studio":
        return a.get("uid") == b.get("uid") and a.get("part") == b.get("part") and \
            bool(a.get("flat")) == bool(b.get("flat"))
    return a.get("uid") == b.get("uid")


class SheetDialog(QDialog):
    def __init__(self, parent, doc):
        super().__init__(parent)
        self.setWindowTitle("Sheet and title block")
        lay = QVBoxLayout(self)
        g = QGridLayout()
        items = [(k, k) for k in SHEETS] + [("Custom", "custom")]
        self.size = _combo(items, doc.sheet.get("size"))
        self.orient = _combo([("Landscape", False), ("Portrait", True)], bool(doc.sheet.get("portrait")))
        self.scale = _combo(_scale_items(), float(doc.sheet.get("scale", 1.0)))
        self.proj = _combo([("First angle (ISO)", "first"), ("Third angle (ANSI)", "third")],
                           doc.sheet.get("projection", "first"))
        self.custom_w = QDoubleSpinBox()
        self.custom_w.setRange(10.0, 5000.0)
        self.custom_w.setDecimals(1)
        self.custom_w.setValue(float(doc.sheet.get("custom_w", 297.0)))
        self.custom_h = QDoubleSpinBox()
        self.custom_h.setRange(10.0, 5000.0)
        self.custom_h.setDecimals(1)
        self.custom_h.setValue(float(doc.sheet.get("custom_h", 210.0)))
        g.addWidget(QLabel("Size"), 0, 0)
        g.addWidget(self.size, 0, 1)
        g.addWidget(self.orient, 0, 2)
        g.addWidget(QLabel("Scale"), 1, 0)
        g.addWidget(self.scale, 1, 1)
        g.addWidget(QLabel("Projection"), 2, 0)
        g.addWidget(self.proj, 2, 1, 1, 2)
        lay.addLayout(g)
        custom_row = QWidget()
        cr = QHBoxLayout(custom_row)
        cr.setContentsMargins(0, 0, 0, 0)
        cr.addWidget(QLabel("Custom width (mm):"))
        cr.addWidget(self.custom_w)
        cr.addWidget(QLabel("Custom height (mm):"))
        cr.addWidget(self.custom_h)
        custom_row.setVisible(doc.sheet.get("size") == "custom")
        self.size.currentIndexChanged.connect(lambda _i: custom_row.setVisible(self.size.currentData() == "custom"))
        lay.addWidget(custom_row)
        lay.addWidget(QLabel("<b>Title block</b>"))
        f = QFormLayout()
        self.fields = {}
        for key, label in TITLE_FIELDS:
            e = QLineEdit(str(doc.title.get(key, "")))
            if key == "title":
                e.setPlaceholderText(doc.name)
            self.fields[key] = e
            f.addRow(label, e)
        lay.addLayout(f)
        note = QLabel("Changing the projection re-points the projected views. Changing the scale resizes every view "
                      "that uses the sheet scale.")
        note.setWordWrap(True)
        note.setObjectName("muted")
        lay.addWidget(note)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)


def _is_iso(name, d):
    """Is this a pictorial view (Isometric, or a named view from an angle) rather than one square to the model?"""
    return name == "Isometric" or (str(name).startswith("named:") and float(np.max(np.abs(DW._unit(d)))) < 1 - 1e-6)


class ViewDialog(QDialog):
    def __init__(self, parent, doc, v, new=False):
        super().__init__(parent)
        # what it can look from: the standard views, then the model's named views and the ones all files share
        self.dirs = {n: (d, up, "") for n, (d, up) in DIRECTIONS.items()}
        named = parent.drawing_views(doc.source) if hasattr(parent, "drawing_views") else {}
        for n, (d, up) in named.items():
            self.dirs["named:" + n] = (d, up, n)
        self.setWindowTitle("Insert a view" if new else "View properties")
        lay = QVBoxLayout(self)
        f = QFormLayout()
        cur = None
        for n, (d, _u) in DIRECTIONS.items():
            if v is not None and np.allclose(DW._unit(d), DW._unit(v["d"]), atol=1e-6):
                cur = n
        if v is not None and (v.get("named") or cur is None):
            cur = next((key for key, (d, up, nm) in self.dirs.items() if nm and nm == v.get("named")
                        and np.allclose(K.view_axes(d, up), K.view_axes(v["d"], v["up"]), atol=1e-5)), None)
        self.dir = _combo([(nm or key, key) for key, (_d, _up, nm) in self.dirs.items()], cur or "Front")
        if named:
            self.dir.insertSeparator(len(DIRECTIONS))
        self.dir.setEnabled(new or (v is not None and v["type"] != "projected"))
        if v is not None and cur is None:
            self.dir.insertItem(0, "(as it is)", None)
            self.dir.setCurrentIndex(0)
        self.scale = _combo(_scale_items(True), v.get("scale") if v else None)
        self.hidden = QCheckBox("Show hidden edges (dashed)")
        self.hidden.setChecked(bool(v.get("hidden", True)) if v else True)
        self.tangent = QCheckBox("Show tangent edges (where rounded faces meet)")
        self.tangent.setChecked(bool(v.get("tangent", False)) if v else False)
        self.marks = QCheckBox("Centre marks on holes and round edges")
        self.marks.setChecked(bool(v.get("centre_marks", True)) if v else True)
        self.label = QLineEdit(v.get("label", "") if v else "")
        self.label.setPlaceholderText("e.g. VIEW A  (optional)")
        f.addRow("Looking from", self.dir)
        f.addRow("Scale", self.scale)
        f.addRow("Label", self.label)
        lay.addLayout(f)
        for w in (self.hidden, self.tangent, self.marks):
            lay.addWidget(w)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        if new:
            bb.button(QDialogButtonBox.Ok).setText("Place on the sheet")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)


class SectionEditDialog(QDialog):
    """Edit a section view's title (text + height) and the letter on its cutting line (and its height)."""

    def __init__(self, parent, doc, v):
        super().__init__(parent)
        self.setWindowTitle("Section view")
        self._doc = doc
        self._v = v
        cl = v.get("cut_line") or {}
        letter = cl.get("letter") or v.get("letter") or "A"
        self.letter = QLineEdit(str(letter))
        self.letter.setMaxLength(2)
        self.letter.setFixedWidth(60)
        self.letter.setPlaceholderText("A")
        self.title_text = QLineEdit(v.get("title_text") or "")
        self.title_text.setPlaceholderText(f"SECTION {letter}-{letter}")
        self.title_h = QDoubleSpinBox()
        self.title_h.setDecimals(2)
        self.title_h.setRange(1.0, 60.0)
        self.title_h.setSingleStep(0.5)
        self.title_h.setValue(float(v.get("title_h") or DW.TEXT_H))
        self.letter_h = QDoubleSpinBox()
        self.letter_h.setDecimals(2)
        self.letter_h.setRange(1.0, 60.0)
        self.letter_h.setSingleStep(0.5)
        self.letter_h.setValue(float(cl.get("letter_h") or DW.TEXT_H * 1.4))
        f = QFormLayout()
        f.addRow("Letter", self.letter)
        f.addRow("Title", self.title_text)
        f.addRow("Title height (mm)", self.title_h)
        f.addRow("Letter height (mm)", self.letter_h)
        lay = QVBoxLayout(self)
        lay.addLayout(f)
        lay.addWidget(QLabel("<i>Leave the title empty to keep “SECTION X-X” (or “DETAIL X”).</i>"))
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def apply_to(self, v):
        letter = self.letter.text().strip().upper() or "A"
        cl = v.get("cut_line")
        if cl is not None:
            cl["letter"] = letter
            cl["letter_h"] = float(self.letter_h.value())
        v["letter"] = letter
        txt = self.title_text.text().strip()
        v["title_text"] = txt if txt else None
        v["title_h"] = float(self.title_h.value())
        if cl is not None:
            self._doc.sync_cut_line(v)


class DimDialog(QDialog):
    def __init__(self, parent, doc, a):
        super().__init__(parent)
        self._doc = doc
        self.setWindowTitle("Dimension")
        g = doc.dim_geometry(a)
        lay = QVBoxLayout(self)
        unit = "°" if a["type"] == "ang" else "mm"
        lay.addWidget(QLabel(f"Measured: <b>{DW.fmt_value(g[2], 4) if g else '?'}</b> {unit}"))
        f = QFormLayout()
        self.dp = _combo([("Automatic", None)] + [(str(i), i) for i in range(0, 5)], a.get("dp"))
        self.prefix = QLineEdit(a.get("prefix", ""))
        self.prefix.setPlaceholderText("e.g. 4×  ")
        self.suffix = QLineEdit(a.get("suffix", ""))
        self.suffix.setPlaceholderText("e.g.  ±0.1  or  THRU")
        self.text = QLineEdit(a.get("text", ""))
        self.text.setPlaceholderText("Leave empty to show the measured value")
        self._last_field = None     # the text field the cursor was last in (for the symbol buttons below)
        for e in (self.prefix, self.suffix, self.text):
            e.installEventFilter(self)
        f.addRow("Decimal places", self.dp)
        f.addRow("Before the value", self.prefix)
        f.addRow("After the value", self.suffix)
        # symbols that are awkward to type, offered as buttons under "After the value": they go into the field
        # the cursor was last in (Ø and R default to Before the value, ° to After it), at the cursor
        sym_row = QWidget()
        sh = QHBoxLayout(sym_row)
        sh.setContentsMargins(0, 0, 0, 0)
        for label, sym, default in (("Ø Diameter", "Ø", self.prefix), ("R Radius", "R", self.prefix),
                                    ("° Degrees", "°", self.suffix)):
            b = QPushButton(label)
            b.setToolTip(f"Insert “{sym}” at the cursor (in the field you were typing in)")
            b.clicked.connect(lambda _on=False, s=sym, d=default: self._insert_symbol(s, d))
            sh.addWidget(b)
        sh.addStretch(1)
        f.addRow("", sym_row)
        f.addRow("Replace the text", self.text)
        # tolerances: symmetric ±, upper/lower deviations, or an ISO fit class on the measured size
        self._a, self._measured = a, (g[2] if g else None)
        tol_items = [(tr("None"), "none"), (tr("Symmetric (±)"), "sym"), (tr("Deviations"), "dev")]
        if a["type"] not in ("rad", "ang"):            # ISO fits are for linear/diameter sizes only
            tol_items.append((tr("ISO fit"), "iso"))
        self.tol_mode = _combo(tol_items, a.get("tol_mode"))
        f.addRow(tr("Tolerance"), self.tol_mode)

        def _spin(v, signed=False):
            sb = QDoubleSpinBox()
            sb.setDecimals(4)
            sb.setRange(-10000.0 if signed else 0.0, 10000.0)
            sb.setSingleStep(0.1 if a["type"] == "ang" else 0.001)
            sb.setValue(float(v or 0.0))
            sb.setMinimumWidth(110)
            return sb

        self.tol_sym = _spin(a.get("tol_sym"))
        f.addRow(tr("Symmetric ±"), self.tol_sym)
        self.tol_up = _spin(a.get("tol_up"), signed=True)
        f.addRow(tr("Upper deviation"), self.tol_up)
        self.tol_lo = _spin(a.get("tol_lo"), signed=True)
        f.addRow(tr("Lower deviation"), self.tol_lo)
        self.tol_class = QComboBox()
        self.tol_class.setEditable(True)
        # every ISO fit class the tables support (all hole/shaft codes × IT1-IT18 that resolve at 25 mm;
        # typing any other class still works — the preview just stays empty if the tables don't cover it)
        _codes = list(dict.fromkeys(iso286.HOLE_CODES + iso286.HOLE_CODES_PZC + iso286.HOLE_CODES_KMN
                                    + ["J", "Js", "JS"] + iso286.SHAFT_CODES + ["j", "js", "k"]))
        for cls in (f"{c}{g}" for c in _codes for g in range(1, 19)):
            if iso286.limits(25, cls) is not None:
                self.tol_class.addItem(cls)
        self.tol_class.setCurrentText(a.get("tol_class") or "H7")
        f.addRow(tr("ISO class"), self.tol_class)
        self.tol_show = _combo([(tr("Class only"), "class"), (tr("Deviations only"), "dev"),
                                (tr("Class and deviations"), "both")], a.get("tol_show", "both"))
        f.addRow(tr("ISO shows"), self.tol_show)
        self.tol_preview = QLabel("")
        f.addRow("", self.tol_preview)
        self.tol_mode.currentIndexChanged.connect(lambda *_: self._tol_sync())
        for sb in (self.tol_sym, self.tol_up, self.tol_lo):
            sb.valueChanged.connect(lambda *_: self._tol_preview())
        self.tol_class.currentTextChanged.connect(lambda *_: self._tol_preview())
        self.tol_show.currentIndexChanged.connect(lambda *_: self._tol_preview())
        self._tol_sync()
        if a["type"] == "lin":
            self.orient = _combo([("Aligned with the points", "a"), ("Horizontal", "h"), ("Vertical", "v")],
                                 a.get("orient", "a"))
            f.addRow("Direction", self.orient)
        elif a["type"] == "clin":
            self.orient = _combo([("Horizontal (width across)", "h"), ("Vertical (height across)", "v")],
                                 a.get("orient", "h"))
            f.addRow("Direction", self.orient)
        lay.addLayout(f)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def eventFilter(self, obj, ev):
        if ev.type() == QEvent.FocusIn and obj in (self.prefix, self.suffix, self.text):
            self._last_field = obj
        return super().eventFilter(obj, ev)

    def _insert_symbol(self, sym, default):
        field = self._last_field if self._last_field is not None else default
        pos = field.cursorPosition()
        field.setText(field.text()[:pos] + sym + field.text()[pos:])
        field.setCursorPosition(pos + len(sym))
        field.setFocus()

    def _tol_sync(self):
        mode = self.tol_mode.currentData()
        self.tol_sym.setEnabled(mode == "sym")
        self.tol_up.setEnabled(mode == "dev")
        self.tol_lo.setEnabled(mode == "dev")
        self.tol_class.setEnabled(mode == "iso")
        self.tol_show.setEnabled(mode == "iso")
        self._tol_preview()

    def apply_to(self, a):
        """Write the dialog's tolerance fields onto annot `a` (clearing any it had)."""
        for k in ("tol_mode", "tol_sym", "tol_up", "tol_lo", "tol_class", "tol_show"):
            a.pop(k, None)
        mode = self.tol_mode.currentData()
        if not mode or mode == "none":
            return
        a["tol_mode"] = mode
        if mode == "sym":
            a["tol_sym"] = float(self.tol_sym.value())
        elif mode == "dev":
            a["tol_up"], a["tol_lo"] = float(self.tol_up.value()), float(self.tol_lo.value())
        elif mode == "iso":
            a["tol_class"] = self.tol_class.currentText().strip()
            a["tol_show"] = self.tol_show.currentData()

    def _tol_preview(self):
        if self._measured is None:
            self.tol_preview.setText("")
            return
        fake = dict(self._a)
        self.apply_to(fake)
        txt = self._doc.dim_text(fake, self._measured)
        self.tol_preview.setText(tr("Preview: {text}").format(text=txt) if txt else "")


class AxisDialog(QDialog):
    """How far a centre line runs past what it belongs to (its extension in mm; Auto = 3 mm past it)."""

    def __init__(self, parent, a):
        super().__init__(parent)
        self.setWindowTitle(tr("Axis"))
        lay = QVBoxLayout(self)
        f = QFormLayout()
        self.auto = QCheckBox(tr("Auto (fit the part)"))
        self.auto.setChecked(a.get("ext") is None)
        f.addRow("", self.auto)
        self.ext = QDoubleSpinBox()
        self.ext.setDecimals(1)
        self.ext.setRange(0.0, 500.0)
        self.ext.setSingleStep(0.5)
        self.ext.setValue(float(a.get("ext") if a.get("ext") is not None else 3.0))
        self.ext.setMinimumWidth(110)
        f.addRow(tr("Extension beyond the element (mm)"), self.ext)
        self.auto.toggled.connect(lambda on: self.ext.setEnabled(not on))
        self.ext.setEnabled(not self.auto.isChecked())
        lay.addLayout(f)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def apply_to(self, a):
        a.pop("ext_a", None)
        a.pop("ext_b", None)
        if self.auto.isChecked():
            a.pop("ext", None)
        else:
            a["ext"] = float(self.ext.value())


SURF_VALUES = ["Ra 0.1", "Ra 0.2", "Ra 0.4", "Ra 0.8", "Ra 1.6", "Ra 3.2", "Ra 6.3", "Ra 12.5",
               "Rz 6.3", "Rz 12.5", "Rz 25", "Rz 50"]
SURF_SYMBOLS = [("No treatment specified", "basic"), ("Material removal required", "remove"),
                ("Material removal prohibited", "nop")]


class SurfaceFinishDialog(QDialog):
    """Surface finish settings: the value written by the symbol (a standard pick or a custom one), the symbol
    type, whether it is mirrored to the other side, and the symbol's height on the paper."""

    def __init__(self, parent, a):
        super().__init__(parent)
        self.setWindowTitle("Surface finish settings")
        lay = QVBoxLayout(self)
        f = QFormLayout()
        lay.addWidget(QLabel("<b>Surface finish</b>"))
        self.value = _combo([(v, v) for v in SURF_VALUES], a.get("value", "Ra 1.6"))
        if self.value.currentIndex() < 0:
            self.value.addItem(str(a.get("value", "Ra 1.6")), a.get("value", "Ra 1.6"))
            self.value.setCurrentIndex(self.value.count() - 1)
        self.custom = QLineEdit(str(a.get("value", "Ra 1.6")))
        self.custom.setPlaceholderText("e.g. Ra 1.6")
        self.value.currentTextChanged.connect(self.custom.setText)   # picking a standard value fills the custom one
        self.symbol = _combo(SURF_SYMBOLS, a.get("symbol", "basic"))

        def _value_enabled(*_a):                   # "material removal prohibited" is drawn with no value at all
            on = self.symbol.currentData() != "nop"
            self.value.setEnabled(on)
            self.custom.setEnabled(on)
        self.symbol.currentIndexChanged.connect(_value_enabled)
        _value_enabled()
        self.mirror = QCheckBox("Mirror symbol to the other side")
        self.mirror.setChecked(bool(a.get("mirror")))
        self.angle = QDoubleSpinBox()
        self.angle.setRange(-360.0, 360.0)
        self.angle.setDecimals(1)
        self.angle.setSuffix(" °")
        self.angle.setValue(float(a.get("angle", 0.0) or 0.0))
        self.angle.setToolTip("Rotate the symbol around its point, in degrees")
        self.height = QDoubleSpinBox()
        self.height.setRange(3.0, 40.0)
        self.height.setDecimals(1)
        self.height.setValue(float(a.get("height", 8.0) or 8.0))
        self.height.setToolTip("Symbol height on the paper, in millimetres")
        for sb in (self.angle, self.height):
            sb.setMinimumWidth(110)
        f.addRow("Value", self.value)
        f.addRow("Custom value", self.custom)
        f.addRow("Symbol type", self.symbol)
        f.addRow("", self.mirror)
        f.addRow("Rotation angle", self.angle)
        f.addRow("Symbol height", self.height)
        lay.addLayout(f)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Apply symbol")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def settings(self):
        return {"value": self.custom.text().strip() or self.value.currentText(),
                "symbol": self.symbol.currentData() or "basic",
                "mirror": self.mirror.isChecked(), "angle": float(self.angle.value()),
                "height": float(self.height.value())}


# =========================================================================== controller


class NoteDialog(QDialog):
    """Note dialog: multi-line text plus font, size (px 1..50), bold / italic and color."""

    FONTS = ["Arial", "Times New Roman", "Courier New", "Verdana", "Georgia", "Tahoma", "Helvetica", "Calibri"]

    def __init__(self, parent=None, a=None):
        super().__init__(parent)
        self.setWindowTitle("Note")
        a = a or {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 12, 12, 12)
        lay.setSpacing(8)
        self.txt = QPlainTextEdit()
        self.txt.setPlainText(str(a.get("text", "")))
        self.txt.setMinimumHeight(90)
        lay.addWidget(QLabel("Text:"))
        lay.addWidget(self.txt)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.font = QComboBox()
        self.font.addItems(self.FONTS)
        cur_font = a.get("font") or "Arial"
        idx = self.font.findText(cur_font)
        self.font.setCurrentIndex(idx if idx >= 0 else 0)
        row.addWidget(QLabel("Font:"))
        row.addWidget(self.font, 2)
        self.height = QComboBox()
        for px in range(1, 51):
            self.height.addItem(f"{px}px", px)
        cur_h = float(a.get("height", 3.5)) if a.get("height") is not None else 3.5
        idx = min(range(self.height.count()), key=lambda i: abs(self.height.itemData(i) - cur_h))
        self.height.setCurrentIndex(idx)
        row.addWidget(QLabel("Height:"))
        row.addWidget(self.height, 1)
        lay.addLayout(row)
        row2 = QHBoxLayout()
        row2.setSpacing(6)
        self.bold = QPushButton("B")
        self.bold.setCheckable(True)
        self.bold.setChecked(bool(a.get("bold", False)))
        self.italic = QPushButton("I")
        self.italic.setCheckable(True)
        self.italic.setChecked(bool(a.get("italic", False)))
        bold_style = "font-weight: bold; font-family: serif; font-size: 13px; padding: 6px 0;"
        italic_style = "font-style: italic; font-family: serif; font-size: 13px; padding: 6px 0;"
        self.bold.setFixedSize(52, 34)
        self.italic.setFixedSize(52, 34)
        self.bold.setStyleSheet(bold_style)
        self.italic.setStyleSheet(italic_style)
        self.bold.toggled.connect(lambda: self._refresh())
        self.italic.toggled.connect(lambda: self._refresh())
        row2.addWidget(self.bold)
        row2.addWidget(self.italic)
        self.color_btn = QPushButton()
        self.color_btn.setFixedWidth(46)
        self.color_btn.setToolTip("Colour")
        self.color = a.get("color") or "#0e1014"
        self.color_btn.setStyleSheet(f"background-color: {self.color}; color: #ffffff;")
        self.color_btn.clicked.connect(self._pick_color)
        row2.addWidget(self.color_btn)
        self.color_label = QLabel(self.color.upper())
        row2.addWidget(self.color_label)
        self.preview = QLabel(str(a.get("text", "Text") or "Text"))
        self.preview.setObjectName("note_preview")
        self.preview.setStyleSheet("font-size: 14px;")
        self._refresh()
        lay.addLayout(row2)
        lay.addWidget(self.preview)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.txt.textChanged.connect(self._refresh)
        self.font.currentTextChanged.connect(self._refresh)
        self.height.currentIndexChanged.connect(self._refresh)
        self.resize(360, 300)

    def _pick_color(self):
        c = QColorDialog.getColor(QColor(self.color), self, "Text colour")
        if c.isValid():
            self.color = c.name()
            self.color_btn.setStyleSheet(f"background-color: {self.color}; color: #ffffff;")
            self.color_label.setText(self.color.upper())
            self._refresh()

    def _refresh(self):
        txt = self.txt.toPlainText().strip() or "Text"
        h = self.height.itemData(self.height.currentIndex()) or 1
        family = self.font.currentText()
        bold = self.bold.isChecked()
        italic = self.italic.isChecked()
        css = f"font-family: '{family}'; font-size: {min(h, 32)}px; color: {self.color};"
        if bold:
            css += " font-weight: bold;"
        if italic:
            css += " font-style: italic;"
        self.preview.setStyleSheet(css)
        self.preview.setText(txt.split(chr(10))[0])

    def settings(self):
        return {
            "text": self.txt.toPlainText().strip(),
            "font": self.font.currentText(),
            "height": float(self.height.itemData(self.height.currentIndex()) or 3.5),
            "bold": self.bold.isChecked(),
            "italic": self.italic.isChecked(),
            "color": self.color,
        }



class DrawingController:
    """Everything the main window does while a Drawing tab is current."""

    def __init__(self, w):
        self.w = w
        self.panel = DrawingPanel()
        self.canvas = DrawingCanvas(self)
        self.selection = []
        self.hover_id = None
        self.tool = "select"
        self.hint = ""
        self._drag = None
        self.sketch_edit = None    # {"id", "entry", "sketcher", "adapter", "snap", "is_new", "pos"} while a sheet sketch is open
        self._snap = None          # current snap target under the mouse (dimension tool)
        self._picks = []           # dimension picks so far
        self._sk_picks = []        # …the same, for a dimension on a closed sheet sketch
        self._ax_picks = []        # centre-line picks for the axis tool (on views or a closed sheet sketch)
        self._ax_mode = "circle"
        self._ax_drag = None       # dragging a centre line's end to adjust its length: {"id", "start", "u", ...}
        self._bo = None            # broken-out section being drawn/edited: {"phase", "view", "kind", "pts", ...}
        self._sec_place = False    # a complex section's path (from a sheet sketch) is waiting for its placement click
        self._dim_orient = None    # "h"/"v" forced with H/V while placing a linear dimension (None = by placement)
        self._dim_mode_orient = None   # "h"/"v" picked from the Dimension button's menu: stays for this tool visit
        self._dim_mode = None          # "ang" when the Angular entry was picked: only two edges at an angle count
        self._place = None         # view waiting to be placed: {"kind": "base"/"projected", ...}
        self._cursor = None        # paper position of the mouse
        self._jobs = {}            # exact views being worked out: key -> (QProcess, shape, d, up, out path)
        self._queue = []
        self._breps = {}           # id(shape) -> (shape, temp .brep file) for the workers
        self._tmp = None
        p = self.panel
        p.itemClicked.connect(self._panel_clicked)
        p.itemDouble.connect(self._panel_double)
        p.itemContext.connect(lambda oid, gpos: self._menu_for(oid, gpos))

    @property
    def doc(self):
        d = self.w.doc
        return d if getattr(d, "kind", "") == "drawing" else None

    # ------------------------------------------------------------------ exact views in the background
    def request_exact(self, doc, v):
        shape = doc.view_shape(v) if hasattr(doc, "view_shape") else doc.shape
        if shape is None:
            return
        key = K._hlr_key(shape, v["d"], v["up"])
        if key in self._jobs or any(q[0] == key for q in self._queue):
            return
        self._queue.append((key, shape, [float(x) for x in v["d"]], [float(x) for x in v["up"]]))
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, self._pump_jobs)

    def busy(self):
        return len(self._jobs) + len(self._queue)

    def _brep_file(self, shape):
        import tempfile
        hit = self._breps.get(id(shape))
        if hit is not None and hit[0] is shape:
            return hit[1]
        if self._tmp is None:
            self._tmp = tempfile.mkdtemp(prefix="freeshape_views_")
        path = os.path.join(self._tmp, f"m{len(self._breps)}_{id(shape)}.brep")
        with open(path, "wb") as fh:
            fh.write(K.shape_to_brep(shape))
        self._breps[id(shape)] = (shape, path)
        return path

    def _pump_jobs(self):
        import sys
        from PySide6.QtCore import QProcess
        from .progress import ROOT
        limit = max(1, min(4, (os.cpu_count() or 2) - 1))
        while self._queue and len(self._jobs) < limit:
            key, shape, d, up = self._queue.pop(0)
            if K.hlr_cached(shape, d, up) is not None:
                continue
            try:
                brep = self._brep_file(shape)
            except Exception:
                K.hlr_store(shape, d, up, K.hlr_project(shape, d, up, fast=True))
                continue
            out = os.path.join(self._tmp, f"v{abs(hash(key))}.json")
            proc = QProcess(self.canvas)
            proc.setWorkingDirectory(ROOT)
            if sys.platform == "win32":
                try:
                    def no_window(args):
                        args.flags |= 0x08000000           # CREATE_NO_WINDOW
                    proc.setCreateProcessArgumentsModifier(no_window)
                except Exception:
                    pass
            args = [brep, ",".join(map(repr, d)), ",".join(map(repr, up)), out]
            proc.finished.connect(lambda *_a, k=key: self._job_done(k))
            proc.errorOccurred.connect(lambda *_a, k=key: self._job_done(k))
            self._jobs[key] = (proc, shape, d, up, out)
            if getattr(sys, "frozen", False):
                proc.start(sys.executable, ["--hlr-worker"] + args)
            else:
                proc.start(sys.executable, ["-m", "freeshape.hlr_worker"] + args)
        self._show_busy()

    def _job_done(self, key):
        job = self._jobs.pop(key, None)
        if job is None:
            return
        _proc, shape, d, up, out = job
        try:
            import json
            with open(out) as fh:
                res = json.load(fh)
            os.remove(out)
        except Exception:
            # the helper couldn't do it: work it out here instead (slower, but it gets done)
            try:
                res = K.hlr_project(shape, d, up)
            except Exception:
                res = K.hlr_project(shape, d, up, fast=True)
        K.hlr_store(shape, d, up, res)
        for doc in list(self.w.docs.values()):
            if getattr(doc, "kind", "") == "drawing" and doc.shape is shape:
                doc.changed(notify=doc is self.doc)
        self._pump_jobs()

    def _show_busy(self):
        n = self.busy()
        if self.doc is not None:
            self.panel.populate(self.doc, self.selection)
        self.canvas.update()
        return n

    def wait_exact(self):
        """Before exporting: make sure every view is the exact one (waits for the background work)."""
        doc = self.doc
        if doc is None or doc.shape is None:
            return True
        for v in doc.views:
            doc.curves(v)
        if doc.exact_ready():
            return True
        from PySide6.QtWidgets import QApplication, QProgressDialog
        import time
        dlg = QProgressDialog("Working out the exact views…", "Cancel", 0, 0, self.w)
        dlg.setWindowTitle("FreeShape")
        dlg.setMinimumDuration(0)
        dlg.show()
        while not doc.exact_ready():
            QApplication.processEvents()
            if dlg.wasCanceled():
                dlg.close()
                return False
            time.sleep(0.03)
            if not self._jobs and not self._queue:
                for v in doc.views:                 # nothing running: finish here
                    if K.hlr_cached(doc.shape, v["d"], v["up"]) is None:
                        K.hlr_store(doc.shape, v["d"], v["up"], K.hlr_project(doc.shape, v["d"], v["up"]))
        dlg.close()
        doc.changed()
        return True

    # ------------------------------------------------------------------ refresh
    def on_changed(self):
        doc = self.doc
        if doc is None:
            return
        def _alive(s):
            if doc.view(s) or doc.annot(s) or (getattr(doc, "sketch", None) and doc.sketch(s)):
                return True
            if isinstance(s, str) and ":" in s and getattr(doc, "breakout", None):   # a breakout boundary
                vid, bid = s.split(":", 1)
                vv = doc.view(vid)
                return vv is not None and doc.breakout(vv, bid) is not None
            return False
        self.selection = [s for s in self.selection if _alive(s)]
        self.panel.populate(doc, self.selection)
        self.canvas.update()

    def activate(self):
        if self.sketch_edit:
            return
        self.set_tool("select")
        self.canvas._fitted_for = None
        self.on_changed()

    def leave(self):
        if self.sketch_edit:
            self.finish_sketch_edit()        # switching away commits the sketch instead of losing it
            return
        self.set_tool("select")

    # ------------------------------------------------------------------ sketches on the sheet
    def _after_sketch_event(self):
        ed = self.sketch_edit
        if ed:
            self.hint = ed["sketcher"].hint()
            self.canvas.setCursor(ed["sketcher"].cursor())
            self.canvas.update()

    def _sketch_tool_changed(self, tool):
        self._after_sketch_event()
        hook = getattr(self.w, "_dwg_sketch_tool_changed", None)
        if hook is not None:
            hook(tool)

    def start_sketch_on_sheet(self, tool=None, sid=None):
        """Open a sheet sketch for editing (a new one, or the stored sketch `sid`, e.g. on a double-click), with
        `tool` already active. The sketch's dict is kept in step with the drawing as it is drawn, so saving or
        switching tabs mid-edit loses nothing; the undo step is the snapshot taken here, pushed on Close."""
        doc = self.doc
        if doc is None:
            return
        if self.sketch_edit:
            self.finish_sketch_edit()
        self._drag = None                  # (a double-click's first press may have begun a sheet drag)
        from .sketcher import Sketcher
        snap = doc._snapshot()
        entry = doc.sketch(sid) if sid else None
        is_new = entry is None
        if is_new:
            entry = {"id": doc.new_id("sk"), "pos": [0.0, 0.0], "sketch": Sketch().to_dict()}
            doc.sketches.append(entry)
        pos = np.asarray(entry.get("pos") or [0.0, 0.0], float)
        plane = K.Plane(origin=np.array([pos[0], pos[1], 0.0]), xdir=np.array([1.0, 0, 0]),
                        normal=np.array([0.0, 0, 1.0]))
        sketcher = None

        def on_change(final, entry=entry):
            if sketcher is not None:
                entry["sketch"] = sketcher.sk.to_dict()
            self.canvas.update()

        sketcher = Sketcher(plane, Sketch.from_dict(entry.get("sketch") or {}), entry["id"], on_change,
                            self._sketch_tool_changed)
        sketcher.variables = {}
        sketcher.variable_kinds = {}
        sketcher.layers = lambda: doc.layers          # sheet sketches have the drawing's own layer table
        sketcher.current_layer = doc.current_layer
        sketcher._sync_default_layer()
        self.sketch_edit = {"id": entry["id"], "entry": entry, "sketcher": sketcher,
                            "adapter": SheetViewport(self.canvas, self), "snap": snap, "is_new": is_new,
                            "pos": pos.copy()}
        if tool:
            sketcher.set_tool(tool)
        self._after_sketch_event()
        self.canvas.setFocus()
        hook = getattr(self.w, "_dwg_sketch_edit_changed", None)
        if hook is not None:
            hook(True)

    def finish_sketch_edit(self):
        """Close the sketch being edited: keep it on the sheet as one object (one undo step for the whole edit),
        or nothing at all if nothing printable was drawn."""
        ed = self.sketch_edit
        if not ed:
            return
        self.sketch_edit = None
        sk = ed["sketcher"]
        entry = ed["entry"]
        doc = self.doc
        sk._close_editor()
        sk.drop_unused_line_start()
        entry["sketch"] = sk.sk.to_dict()
        skip = sk.sk.helper_ids()
        printable = any(not e.get("construction") and eid not in skip and e["type"] not in ("point", "image")
                        for eid, e in sk.sk.entities.items())
        if doc is not None:
            if not printable:
                doc.sketches = [s for s in doc.sketches if s["id"] != entry["id"]]
                if not ed["is_new"]:
                    doc._undo.append(ed["snap"])
                    doc._redo.clear()
            elif doc._snapshot() != ed["snap"]:
                doc._undo.append(ed["snap"])
                doc._redo.clear()
            doc.changed()
        self.hint = ""
        self.canvas.setCursor(Qt.ArrowCursor)
        hook = getattr(self.w, "_dwg_sketch_edit_changed", None)
        if hook is not None:
            hook(False)
        self.canvas.update()

    def draw_sketch(self, p, canvas):
        """The sketch being edited, drawn in paper coordinates (the painter has the sheet transform set up):
        its geometry as the 3D view draws it, the rubber-band preview and the snap marker."""
        ed = self.sketch_edit
        if not ed:
            return
        from .sketcher import DRAW_TOOLS
        sk = ed["sketcher"]
        pos = ed["pos"]
        z = canvas.z

        def qcol(c):
            return QColor(c) if isinstance(c, str) else QColor.fromRgbF(float(c[0]), float(c[1]), float(c[2]))

        def path_of(pts, closed=False):
            pts = np.asarray(pts, float) + pos
            path = QPainterPath()
            if not len(pts):
                return path
            path.moveTo(QPointF(pts[0][0], pts[0][1]))
            for q in pts[1:]:
                path.lineTo(QPointF(q[0], q[1]))
            if closed:
                path.closeSubpath()
            return path

        curves, virtual, points = sk._uv_shapes()
        for (stipple, width, col), polys in curves:
            pen = QPen(qcol(col), -width if width < 0 else max(width, 1.0) / z)   # (a layer width is already mm)
            if stipple:
                pen.setDashPattern([3.0, 2.0])
            pen.setCapStyle(Qt.RoundCap)
            pen.setJoinStyle(Qt.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            for pts in polys:
                if len(pts) >= 2:
                    p.drawPath(path_of(pts))
        for (size, col), uvs in points:
            p.setPen(QPen(qcol(col), 1.0 / z))
            p.setBrush(qcol(col))
            r = max(size, 1.0) * 0.5 / z
            for uv in uvs:
                q = np.asarray(uv, float) + pos
                p.drawEllipse(QPointF(q[0], q[1]), r, r)
        if virtual:
            p.setPen(QPen(qcol(theme.SKETCH_CONSTRUCTION), 1.0 / z))
            p.setBrush(Qt.NoBrush)
            k = 4.0 / z
            for uv in virtual:
                q = np.asarray(uv, float) + pos
                p.drawLine(QPointF(q[0] - k, q[1] - k), QPointF(q[0] + k, q[1] + k))
                p.drawLine(QPointF(q[0] - k, q[1] + k), QPointF(q[0] + k, q[1] - k))
        pen = QPen(qcol(theme.SKETCH_FREE), 1.6 / z)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        for pts, closed, dashed in sk._preview_strips():
            if len(pts) < 2:
                continue
            p.setPen(QPen(qcol(theme.SKETCH_FREE), 1.6 / z, Qt.DashLine if (dashed or sk.construction)
                          else Qt.SolidLine))
            p.drawPath(path_of(pts, closed))
        if sk.infer_hits and sk.cursor_uv is not None and (sk.tool in DRAW_TOOLS or sk.tool == "slot"
                                                           or sk._dragging_point()):
            p.setPen(QPen(QColor(0.96, 0.78, 0.08), 1.4 / z, Qt.DashLine))
            cur = np.asarray(sk.cursor_uv, float) + pos
            for s_uv, _axis in sk.infer_hits:
                s = np.asarray(s_uv, float) + pos
                p.drawLine(QPointF(s[0], s[1]), QPointF(cur[0], cur[1]))
        if sk.cursor_uv is not None and (sk.tool in DRAW_TOOLS or sk.tool in ("dimension", "slot")
                                         or sk._dragging_point()):
            cur = np.asarray(sk.cursor_uv, float) + pos
            p.setPen(Qt.NoPen)
            p.setBrush(qcol(theme.HOVER if sk.snap_info else theme.SKETCH_FREE))
            r = 4.0 / z
            p.drawEllipse(QPointF(cur[0], cur[1]), r, r)

    # ------------------------------------------------------------------ tools
    def set_tool(self, tool, **kw):
        if self.sketch_edit:
            return                       # the sheet's own tools wait while a sketch is being edited
        if getattr(self, "_bo", None) and tool != "breakout":
            self._bo_abort()             # leaving the tool (Esc, another tool…) cancels the section, unchanged
        self.tool = tool
        self._picks = []
        self._sec_place = False
        self._sk_picks = []
        self._ax_picks = []
        if tool == "axis":
            self._ax_mode = kw.get("mode", "circle")
        self._dim_orient = None
        self._dim_mode_orient = kw.get("orient") if tool == "dim" else None
        self._dim_mode = kw.get("mode") if tool == "dim" else None
        self._snap = None
        self._place = kw.get("place")
        self.hint = {
            "select": "",
            "dim": "Dimension: click an edge, a circle (Ø/R — or click a second point, circle or edge for a linear "
                   "distance from its centre), two points (corners / hole centres), or two edges (the angle "
                   "between them) — then click where it should go. While placing a linear dimension, H or V "
                   "forces it horizontal or vertical (on a circle on its own: its width or height across). "
                   "Esc to stop.",
            "note": "Note: click where the note should go.",
            "projected": "Projected view: click the view to project from.",
            "place": "Click on the sheet to place the view. Esc to cancel.",
            "section": "Section view: click two points on a view for the cutting line (horizontal, vertical or inclined "
                       "at any angle; it snaps level / upright when nearly so), then click beside it to place the "
                       "section — you look from that side.",
            "detail": "Detail view: click the middle of the area to enlarge, click again for the circle's size, "
                      "then click where the enlarged view goes.",
            "balloon": "Balloon: click a part in a view, then click where its numbered balloon goes.",
            "axis": "Axis: click a round edge or a hole centre on a view (or on a closed sheet sketch).",
        }.get(tool, "")
        if tool == "dim" and self._dim_mode == "ang":
            self.hint = "Angular dimension: click two edges that aren't parallel, then click where the arc " \
                        "should go. Esc to stop."
        elif tool == "dim" and self._dim_mode_orient:
            side = "horizontal (side to side)" if self._dim_mode_orient == "h" else "vertical (top to bottom)"
            self.hint = f"{side.capitalize()} dimension: click an edge, a circle, or two points — then click " \
                        f"where it should go. Esc to stop."
        elif tool == "surf":
            self.hint = "Surface finish: click a straight edge, or an empty spot on the sheet, to place the symbol. Double-click it to change its settings. Esc to stop."
        if tool == "projected" and self.selection and self.doc and self.doc.view(self.selection[0]):
            self._place = {"kind": "projected", "parent": self.selection[0]}
            self.hint = "Move to the side of the view and click to place the projected view (off a corner gives " \
                        "an isometric view). Esc to cancel."
        self.canvas.setCursor(Qt.CrossCursor if tool != "select" else Qt.ArrowCursor)
        self.canvas.update()
        hook = getattr(self.w, "dwg_tool_changed", None)
        if hook is not None:
            hook(tool)

    def flash(self, msg):
        self.hint = "⚠ " + msg
        self.canvas.update()

    def insert_view(self):
        doc = self.doc
        if doc is None:
            return
        if doc.shape is None and not self._attach_a_model(doc):
            return          # cancelled, or the model couldn't be loaded: stay on the blank sheet
        dlg = ViewDialog(self.w, doc, None, new=True)
        if dlg.exec() != QDialog.Accepted:
            return
        name = dlg.dir.currentData() or "Front"
        d, up, named = dlg.dirs[name]
        self.set_tool("place", place={"kind": "base", "d": d, "up": up, "iso": _is_iso(name, d), "named": named,
                                      "scale": dlg.scale.currentData(), "hidden": dlg.hidden.isChecked(),
                                      "tangent": dlg.tangent.isChecked(), "marks": dlg.marks.isChecked(),
                                      "label": dlg.label.text().strip()})

    def _attach_a_model(self, doc):
        """A drawing with no model (a blank sheet, or its linked model can't be found): offer the models already
        open and opening one from a file, attach the choice as this drawing's source, and load it.
        False if the user cancelled or it still has no shape."""
        src = self._pick_a_model(doc)
        if not src:
            return False
        doc.checkpoint()
        doc.source = dict(src)
        new_name = src.get("part_name") or src.get("name") or src.get("studio_name")
        if new_name and doc.name.startswith("Drawing ") and doc.name[8:].isdigit():
            if doc.title.get("title") == doc.name:       # still the auto-made name: follow the model
                doc.title["title"] = new_name
            doc.name = new_name
        doc.refresh()
        self.canvas.update()
        if doc.shape is None:
            self.flash(f"That model couldn't be loaded{': ' + doc.error if doc.error else ''}")
            return False
        return True

    def _pick_a_model(self, doc):
        """The source to attach: a model that's open (menu), or one opened from a file (Part Studio, Assembly,
        STEP, BREP or STL — opened in its own tab first, then linked from here). None if cancelled."""
        w = self.w
        menu = QMenu(w)
        menu.addAction("Open a model — choose one to show in this drawing").setEnabled(False)
        by_action = {}
        try:
            sources = w.drawing_sources()
        except Exception:
            sources = []
        for group_label, _ic, entries in sources:
            sub = menu.addMenu(group_label)
            for label, src in entries:
                by_action[sub.addAction(label)] = dict(src)
        if sources:
            menu.addSeparator()
        open_act = menu.addAction("Open a model file…")
        act = self._exec_menu(menu)
        if act is None:
            return None
        if act is not open_act:
            return by_action.get(act)
        return self._open_a_model_file(doc)

    def _exec_menu(self, menu):
        return menu.exec(QCursor.pos())

    def _open_a_model_file(self, doc):
        """Open a model file from anywhere on disk, then a source for it (the drawing's tab is restored first)."""
        w = self.w
        path, _ = filedlg.getOpenFileName(
            w, "Open model", "", "Part Studios (*.fshape *.fcad);;Assemblies (*.fasm);;"
            "STEP files (*.step *.stp);;BREP files (*.brep *.brp);;STL meshes (*.stl);;All files (*)")
        if not path:
            return None
        ext = os.path.splitext(path)[1].lower()
        if ext not in (".fshape", ".fcad", ".fasm", ".step", ".stp", ".brep", ".brp", ".stl"):
            self.flash("Choose a model file — a Part Studio, an Assembly, or a STEP, BREP or STL file.")
            return None
        model = None
        doc.dirty = True        # opening the model in a tab must not reuse (and close) this drawing's tab
        try:
            if ext in (".step", ".stp", ".brep", ".brp", ".stl"):
                before = set(w.docs)
                w.import_step_file(path)              # opens the imported part in a new tab (and switches to it)
                new = [d for k, d in w.docs.items() if k not in before]
                model = new[0] if new else None
            else:
                model = w.open_file(path)             # a Part Studio / Assembly (switches to its tab)
        finally:
            i = w._tab_index(doc)                     # back to this drawing, whatever was opened
            if i >= 0:
                w.tabs.setCurrentIndex(i)
        if model is None or getattr(model, "kind", "") not in ("studio", "assembly"):
            if model is not None:
                self.flash("That file didn't open as a model.")
            return None
        # the same source a drawing made from this tab would carry (see MainWindow.drawing_sources)
        src = {"kind": model.kind, "uid": model.uid,
               "path": os.path.abspath(model.path) if getattr(model, "path", None) else None}
        if model.kind == "assembly":
            if not getattr(model, "instances", None):
                self.flash(f"“{model.name}” has nothing in it yet to draw.")
                return None
            src["name"] = model.name
            return src
        parts = list(getattr(model.state, "parts", {}).values())
        if not parts:
            self.flash(f"“{model.name}” has no parts yet to draw.")
            return None
        src["studio_name"] = model.name
        if len(parts) == 1:
            src.update(part=parts[0].id, part_name=parts[0].name)
        else:
            src["part"] = "*"
        return src

    def sheet_setup(self):
        doc = self.doc
        if doc is None:
            return
        dlg = SheetDialog(self.w, doc)
        if dlg.exec() != QDialog.Accepted:
            return
        doc.checkpoint()
        old_proj = doc.sheet.get("projection")
        old_scale = float(doc.sheet.get("scale", 1.0))
        doc.sheet["size"] = dlg.size.currentData()
        if dlg.size.currentData() == "custom":
            doc.sheet["custom_w"] = float(dlg.custom_w.value())
            doc.sheet["custom_h"] = float(dlg.custom_h.value())
        doc.sheet["portrait"] = bool(dlg.orient.currentData())
        doc.sheet["projection"] = dlg.proj.currentData()
        new_scale = float(dlg.scale.currentData())
        if abs(new_scale - old_scale) > 1e-12:
            # resize views about their centres
            for v in doc.views:
                if v.get("scale"):
                    continue
                x0, y0, x1, y1 = doc.view_box(v)
                c = np.array([(x0 + x1) / 2, (y0 + y1) / 2])
                o = np.asarray(v["o"], float)
                v["o"] = (c + (o - c) * new_scale / old_scale).tolist()
            doc.sheet["scale"] = new_scale
            for v in doc.views:
                doc._line_up(v)
        if old_proj != doc.sheet["projection"]:
            self._reproject()
        for key, e in dlg.fields.items():
            doc.title[key] = e.text().strip()
        s = self.w.settings
        if doc.title.get("drawn"):
            s.setValue("dwg_drawn", doc.title["drawn"])
        if doc.title.get("company"):
            s.setValue("dwg_company", doc.title["company"])
        doc.changed()

    def _reproject(self):
        """The projection standard changed: projected views now show the opposite side."""
        doc = self.doc
        for v in doc.views:
            p = doc.view(v.get("parent")) if v.get("parent") else None
            if p is None:
                continue
            pb, vb = doc.view_box(p), doc.view_box(v)
            side = np.array([(vb[0] + vb[2]) / 2 - (pb[0] + pb[2]) / 2, (vb[1] + vb[3]) / 2 - (pb[1] + pb[3]) / 2])
            nd, nup, al = doc.projected_dir(p, side)
            c = np.array([(vb[0] + vb[2]) / 2, (vb[1] + vb[3]) / 2])
            v["d"], v["up"], v["align"] = [float(x) for x in nd], [float(x) for x in nup], al
            lo, hi = doc.model_extent(v["d"], v["up"])
            v["o"] = (c - doc.view_scale(v) * (lo + hi) / 2).tolist()
            doc._line_up(v)

    def add_note(self, at=None):
        doc = self.doc
        if doc is None:
            return
        if at is None:
            self.set_tool("note")
            return
        dlg = NoteDialog(self.w)
        if dlg.exec() == QDialog.Accepted:
            s = dlg.settings()
            if s["text"]:
                doc.add_annot({"type": "note", "text": s["text"], "pos": [float(at[0]), float(at[1])],
                               "height": s["height"], "font": s["font"], "bold": s["bold"],
                               "italic": s["italic"], "color": s["color"]})

    # ------------------------------------------------------------------ hit testing
    def _hit(self, x, y):
        """What's under the mouse: an annotation id, else a view id, else None."""
        doc = self.doc
        P = self.canvas.to_paper(x, y)
        tol = 4.0 / self.canvas.z
        groups = self.canvas.groups()
        best = None
        for a in reversed(doc.annots):
            g = groups.get(a["id"])
            if g is None or g.box is None:
                continue
            x0, y0, x1, y1 = g.box
            if x0 - tol <= P[0] <= x1 + tol and y0 - tol <= P[1] <= y1 + tol:
                area = (x1 - x0) * (y1 - y0)
                if best is None or area < best[0]:
                    best = (area, a["id"])
        for s in reversed(getattr(doc, "sketches", [])):
            g = groups.get(s["id"])
            if g is None or g.box is None:
                continue
            x0, y0, x1, y1 = g.box
            if x0 - tol <= P[0] <= x1 + tol and y0 - tol <= P[1] <= y1 + tol:
                area = (x1 - x0) * (y1 - y0)
                if best is None or area < best[0]:
                    best = (area, s["id"])
        if best:
            return best[1]
        bo_hit = self._breakout_at(x, y) if getattr(doc, "views", None) else None
        if bo_hit:
            return bo_hit
        for v in reversed(doc.views):
            x0, y0, x1, y1 = doc.view_box(v)
            if x0 - 3 <= P[0] <= x1 + 3 and y0 - 3 <= P[1] <= y1 + 3:
                return v["id"]
        return None

    def _dim_text_hit(self, x, y):
        """The annotation id whose dimension text is under the mouse (else None)."""
        doc = self.doc
        P = self.canvas.to_paper(x, y)
        tol = 3.0 / self.canvas.z
        for a in reversed(doc.annots):
            if a.get("type") in ("note", "surf", "bom", "balloon", "section", "detail"):
                continue
            anch = doc.dim_text_anchor(a)
            if anch is None:
                continue
            at, ang, text = anch
            L = len(text) * DW.TEXT_H * 0.62
            w = max(L / 2 + 1.0, 2.0)
            h = DW.TEXT_H * 0.9
            rd = np.array([math.cos(math.radians(ang)), math.sin(math.radians(ang))])
            up = np.array([-rd[1], rd[0]])
            d = P - at
            # text is drawn with ha="center", va="bottom": local coords along the text
            dx = float(d @ rd)
            dy = float(d @ up)
            if abs(dx) <= w and -1.0 <= dy <= h:
                return a["id"]
        return None

    def _section_title_hit(self, x, y):
        """The section view whose title text is under the mouse (else None)."""
        doc = self.doc
        P = self.canvas.to_paper(x, y)
        tol = 4.0 / self.canvas.z
        for v in reversed(doc.views):
            if v.get("type") != "section":
                continue
            pos = doc.section_title_pos(v)
            if pos is None:
                continue
            tx, ty, h, text = pos
            if not text:
                continue
            w = max(len(text) * h * 0.62 / 2 + 1.5, 2.0)
            if abs(P[0] - tx) <= w and abs(P[1] - ty) <= h * 1.4 + tol:
                return v
        return None

    def _cut_line_hit(self, x, y):
        """(section view, kind) for the cut line on its parent — kind in
        'line' | 'a' | 'b' | 'letter_a' | 'letter_b' | 'arrow_a' | 'arrow_b'.

        Priority per section (topmost first): the letter glyphs, then the line's end handles, then the
        arrow shafts, then the chain line itself. The ends must outrank the arrows and the line: by
        default the arrow tip sits exactly on the end point (and the line passes through it), so a plain
        nearest-distance contest would hand every grab at an end to the arrow or the whole line."""
        doc = self.doc
        P = self.canvas.to_paper(x, y)
        tol = 5.0 / self.canvas.z
        for v in reversed(doc.views):
            if v.get("type") != "section":
                continue
            parent = doc.view(v.get("parent"))
            if parent is None:
                continue
            tail = doc.cut_line_tail(v)
            paper = doc.cut_line_paper(v)
            if tail is None or paper is None:
                continue
            A, B, letter, letter_h = paper
            nd = tail["a"]["nd"]
            # letters at each end: the glyph is drawn upright (angle 0, centred) from letter_pos —
            # va=bottom (glyph above the anchor) when nd points up, else va=top (glyph below it)
            dy_lo, dy_hi = ((-1.5, letter_h + 1.5) if nd[1] >= 0 else (-(letter_h + 1.5), 1.5))
            for key in ("a", "b"):
                lp = tail[key]["letter_pos"]
                w = max(len(letter) * letter_h * 0.62 / 2 + 1.5, 2.0)
                if abs(float(P[0] - lp[0])) <= w and dy_lo <= float(P[1] - lp[1]) <= dy_hi:
                    return v, f"letter_{key}"
            # end handles (the two end points of the chain line)
            d, kind = min((float(np.linalg.norm(P - E)), k) for E, k in ((A, "a"), (B, "b")))
            if d <= tol + 1.5:
                return v, kind
            # arrows at each end (tail segment + arrowhead)
            best = None
            for key in ("a", "b"):
                t = tail[key]
                tip, th = t["arrow_tip"], t["tail"]
                AB = th - tip
                L2 = float(AB @ AB)
                if L2 > 1e-18:
                    tt = float(np.clip(((P - tip) @ AB) / L2, 0.0, 1.0))
                    d = float(np.linalg.norm(tip + AB * tt - P))
                else:
                    d = float(np.linalg.norm(tip - P))
                if d <= tol + 1.5 and (best is None or d < best[0]):
                    best = (d, f"arrow_{key}")
            if best is not None:
                return v, best[1]
            # the chain line (every segment of a complex section's path)
            got = doc.cut_line_paper_pts(v)
            chain = got[0] if got else [A, B]
            for X, Y in zip(chain, chain[1:]):
                AB = Y - X
                L2 = float(AB @ AB)
                if L2 > 1e-18:
                    t = float(np.clip(((P - X) @ AB) / L2, 0.0, 1.0))
                    if float(np.linalg.norm(X + AB * t - P)) <= tol:
                        return v, "line"
        return None

    def _view_at(self, P, pad=8.0):
        doc = self.doc
        for v in reversed(doc.views):
            x0, y0, x1, y1 = doc.view_box(v)
            if x0 - pad <= P[0] <= x1 + pad and y0 - pad <= P[1] <= y1 + pad:
                return v
        return None

    @staticmethod
    def _drawn_near(sd, P, tol):
        """The nearest point on the view's drawn lines, if one is within tol of P (else None)."""
        A, B = sd["SA"], sd["SB"]
        if not len(A):
            return None
        AB = B - A
        L2 = np.maximum((AB * AB).sum(axis=1), 1e-24)
        t = np.clip(((P - A) * AB).sum(axis=1) / L2, 0, 1)
        Q = A + AB * t[:, None]
        dd = np.linalg.norm(Q - P, axis=1)
        i = int(np.argmin(dd))
        return (Q[i], A[i], B[i]) if dd[i] <= tol else None

    def _sketch_snap(self, P):
        """Dimension tool on a closed sheet sketch: the sketch's point / line / circle under the mouse, in paper
        coordinates and by the sketch's own ids (so the dimension follows the sketch when it moves or is edited)."""
        doc = self.doc
        tol = SNAP_PX / self.canvas.z
        best = (tol, None)
        for entry in reversed(getattr(doc, "sketches", [])):
            sk = Sketch.from_dict(entry.get("sketch") or {})
            base = np.asarray(entry.get("pos") or [0.0, 0.0], float)
            sid = entry["id"]

            def paper(q):
                return np.asarray(q, float) + base

            for pid, q in sk.points.items():
                if pid == ORIGIN:
                    continue
                d = float(np.linalg.norm(paper(q) - P))
                if d < best[0]:
                    best = (d, {"type": "point", "sketch": sid, "pid": pid, "xy": paper(q)})
            skip = sk.helper_ids()
            for eid, e in sk.entities.items():
                if eid in skip or e.get("construction"):
                    continue
                if e["type"] == "line":
                    A, B = paper(sk.P(e["p1"])), paper(sk.P(e["p2"]))
                    AB = B - A
                    L2 = float(AB @ AB)
                    t = 0.0 if L2 < 1e-18 else float(np.clip(((P - A) @ AB) / L2, 0, 1))
                    d = float(np.linalg.norm(A + AB * t - P))
                    if d < best[0]:
                        best = (d, {"type": "line", "sketch": sid, "eid": eid, "a": A, "b": B,
                                    "p1": e["p1"], "p2": e["p2"]})
                elif e["type"] in ("circle", "arc"):
                    C = paper(sk.P(e["c"]))
                    R = float(e["r"]) if e["type"] == "circle" else float(sk.radius(eid))
                    d = abs(float(np.linalg.norm(P - C)) - R)
                    if d < best[0]:
                        best = (d, {"type": "circle", "sketch": sid, "eid": eid, "c": C, "R": R,
                                    "cid": e["c"], "full": e["type"] == "circle"})
        return best[1]

    def _find_snap(self, x, y):
        """Dimension tool: the point / edge / circle under the mouse, in the view under it (vectorised over
        cached per-view arrays, so it stays quick on big models). A closed sheet sketch under the mouse wins —
        it is drawn on top of the views."""
        doc = self.doc
        P = self.canvas.to_paper(x, y)
        if self.tool in ("dim", "axis"):
            ss = self._sketch_snap(P)
            if ss is not None:
                return ss
        v = self._view_at(P)
        if v is None:
            return None
        tol = SNAP_PX / self.canvas.z
        sd = doc.snap_data(v)
        s = doc.view_scale(v)
        nc = len(doc._snapdata()[1])
        # corners and hole centres
        if len(sd["xy"]):
            dd = np.linalg.norm(sd["xy"] - P, axis=1) - sd["centre"] * 1e-9      # a centre wins a tie
            i = int(np.argmin(dd))
            if dd[i] <= tol:
                kind, P3, xy, extra = sd["items"][i]
                return {"type": "point", "view": v["id"], "kind": kind, "p": P3, "xy": np.asarray(xy, float),
                        "r": extra.get("r"), "i": extra["i"], "n": extra["n"]}
        # round edges and holes seen end-on (also holes drilled across a round part, whose rims aren't flat)
        best_c = None
        near = self._drawn_near(sd, P, tol) if len(sd["cC"]) else None
        if near is not None:
            # a round edge / hole from the model — but only where it's actually drawn under the mouse, and the
            # drawn piece there runs along that circle (not just crosses it): a gear's tooth flanks are arcs, and
            # their full circles mustn't be clickable all the way round
            Q, SA_, SB_ = near
            on = np.ones(len(sd["cC"]), bool)
            # how close "on the circle" is: the drawing's own accuracy, not the mouse's (curves that merely run
            # near a circle — like a gear's tooth outlines past its flank arcs — don't count)
            tight = 0.02 + 2e-3 * sd["cR"]
            for q in (Q, SA_, SB_, (SA_ + SB_) / 2):
                on &= np.abs(np.linalg.norm(sd["cC"] - q, axis=1) - sd["cR"]) <= tight
            dd = np.where(on, np.abs(np.linalg.norm(sd["cC"] - P, axis=1) - sd["cR"]), np.inf)
            i = int(np.argmin(dd))
            if dd[i] <= tol:
                P3, r, C, ci = sd["circ"][i]
                best_c = (float(dd[i]), {"type": "circle", "view": v["id"], "c": C, "R": r * s, "p": P3, "r": r,
                                         "full": doc._snapdata()[1][ci][3], "i": ci, "n": nc})
        # straight edges
        cand = None
        A, B = sd["LA"], sd["LB"]
        if len(A):
            AB = B - A
            L2 = np.maximum((AB * AB).sum(axis=1), 1e-24)
            t = np.clip(((P - A) * AB).sum(axis=1) / L2, 0, 1)
            dd = np.linalg.norm(A + AB * t[:, None] - P, axis=1)
            i = int(np.argmin(dd))
            if dd[i] <= tol:
                cand = (float(dd[i]), ("line", A[i], B[i]))
        for C, R, a0, a1 in sd["hc"]:
            dd = abs(float(np.linalg.norm(P - C)) - R)
            if dd > tol or (cand is not None and dd >= cand[0]):
                continue
            full = a1 - a0 >= 2 * math.pi - 1e-6
            if not full and (math.atan2(P[1] - C[1], P[0] - C[0]) - a0) % (2 * math.pi) > (a1 - a0) + 1e-6:
                continue
            cand = (dd, ("circle", C, R, full))
        if best_c is not None and (cand is None or best_c[0] <= cand[0] + 1e-9 or cand[1][0] == "circle"):
            return best_c[1]
        if cand is None:
            return None
        geo = cand[1]
        if geo[0] == "line":
            ends = []
            vx = [(i, q) for i, q in enumerate(sd["items"]) if q[0] == "vertex"]
            vxy = np.array([q[2] for _i, q in vx], float).reshape(-1, 2)
            for q in (geo[1], geo[2]):
                m = None
                if len(vxy):
                    dd = np.linalg.norm(vxy - q, axis=1)
                    j = int(np.argmin(dd))
                    if dd[j] < 1e-3 * max(s, 1e-9) + 1e-6:
                        _k, P3, _xy, extra = vx[j][1]
                        m = {"kind": "vertex", "p": [float(c) for c in P3], "i": extra["i"], "n": extra["n"]}
                if m is None:
                    # the outline of a round face (e.g. a cylinder from the side): no corner there, so keep the
                    # point where the edge ends in this view
                    m = {"kind": "uv", "uv": [float(c) for c in doc.from_paper(v, q)]}
                ends.append(m)
            return {"type": "line", "view": v["id"], "a": geo[1], "b": geo[2], "p3": ends}
        C, R = geo[1], geo[2]
        for P3, r, xy, ci in sd["circ"]:
            if np.linalg.norm(xy - C) < 1e-3 + 1e-4 * R and abs(r * s - R) < 1e-3 + 1e-4 * R:
                return {"type": "circle", "view": v["id"], "c": C, "R": R, "p": P3, "r": r, "full": geo[3],
                        "i": ci, "n": nc}
        return {"type": "circle", "view": v["id"], "c": C, "R": R, "p": None, "r": R / s, "full": geo[3]}

    # ------------------------------------------------------------------ mouse
    def press(self, x, y, e):
        doc = self.doc
        if doc is None:
            return
        if self.sketch_edit:
            ed = self.sketch_edit
            ed["sketcher"].mouse_press(ed["adapter"], x, y, e)
            self._after_sketch_event()
            return
        if self.hint.startswith("⚠"):
            self.hint = ""
        P = self.canvas.to_paper(x, y)
        if self._bo:
            self._bo_click(P, x, y)
            return
        if self.tool == "axis":
            self._axis_click(x, y, P)
            return
        if self.tool == "select" and self._axis_drag_begin(x, y, P):
            return
        if self.tool in ("section", "detail"):
            self._cut_tool_click(P)
            return
        if self.tool == "balloon":
            self._balloon_click(P)
            return
        if self.tool == "place" or (self.tool == "projected" and self._place):
            self._place_view(P)
            return
        if self.tool == "projected":
            v = self._view_at(P, pad=2)
            if v is not None:
                self.selection = [v["id"]]
                self._place = {"kind": "projected", "parent": v["id"]}
                self.hint = "Move to the side of the view and click to place it (off a corner gives an isometric " \
                            "view). Esc to cancel."
                self.on_changed()
            return
        if self.tool == "note":
            self.set_tool("select")
            self.add_note(P)
            return
        if self.tool == "surf":
            hit = self._hit(x, y)
            hit_a = self.doc.annot(hit) if hit else None
            if not (hit_a is not None and hit_a.get("type") == "surf"):
                self._surf_click(x, y, P)
                return
            # clicked an existing symbol: fall through so it can be selected/dragged

        if self.tool == "dim":
            self._dim_click(x, y, P)
            return
        if self.tool == "select":
            title_hit = self._section_title_hit(x, y)
            if title_hit is not None:
                self.selection = [title_hit["id"]]
                self._drag = {"id": title_hit["id"], "title": True, "start": P,
                              "start_off": list(title_hit.get("title_off") or [0.0, 0.0]),
                              "snap": doc._snapshot(), "moved": False}
                self.on_changed()
                return
            cl_hit = self._cut_line_hit(x, y)
            if cl_hit is not None:
                v, kind = cl_hit
                self.selection = [v["id"]]
                if kind.startswith("letter_") or kind.startswith("arrow_"):
                    key = kind.split("_", 1)[1]
                    store = "letter_off" if kind.startswith("letter_") else "arrow_off"
                    self._drag = {"id": v["id"], "cut_line": kind, "start": P,
                                  "start_off": list((v.get(store) or {}).get(key) or [0.0, 0.0]),
                                  "snap": doc._snapshot(), "moved": False}
                elif kind in ("line", "a", "b"):
                    cl = v.get("cut_line") or {}
                    start_pts = [list(map(float, q)) for q in (cl.get("pts") or
                                 [cl.get("a") or [0.0, 0.0], cl.get("b") or [0.0, 0.0]])]
                    self._drag = {"id": v["id"], "cut_line": kind, "start": P,
                                  "start_a_uv": list(cl.get("a") or [0.0, 0.0]),
                                  "start_b_uv": list(cl.get("b") or [0.0, 0.0]),
                                  "start_pts_uv": start_pts,
                                  "snap": doc._snapshot(), "moved": False}
                else:
                    self._drag = None
                self.on_changed()
                return
        text_id = self._dim_text_hit(x, y)
        hit = text_id if text_id is not None else self._hit(x, y)
        mods = e.modifiers()
        if hit is None:
            if not (mods & (Qt.ShiftModifier | Qt.ControlModifier)):
                self.selection = []
            self.on_changed()
            self._drag = None
            return
        if mods & (Qt.ShiftModifier | Qt.ControlModifier):
            if hit in self.selection:
                self.selection.remove(hit)
            else:
                self.selection.append(hit)
        elif hit not in self.selection:
            self.selection = [hit]
        target = doc.view(hit) or doc.annot(hit) or doc.sketch(hit)
        movable = isinstance(target, dict) and (doc.view(hit) is not None or "pos" in target
                                                or target.get("type") == "surf")
        if text_id is not None:
            a = doc.annot(text_id)
            if a is not None and "pos" in a:
                self._drag = {"id": text_id, "text": True, "start": P,
                              "start_off": list(a.get("text_off", [0.0, 0.0])), "snap": doc._snapshot(), "moved": False}
            else:
                self._drag = None
        elif movable:
            self._drag = {"id": hit, "start": P, "delta": np.zeros(2), "snap": doc._snapshot(), "moved": False}
        else:
            self._drag = None
        self.on_changed()

    def _axis_drag_begin(self, x, y, P):
        """Press on a centre line: grab it to adjust its length by dragging along it. (annot, segment) nearest
        the press, or False. The grabbed half's outward direction drives the extension from then on."""
        doc = self.doc
        tol = 6.0 / self.canvas.z
        P = np.asarray(P, float)
        best = None
        for a in doc.annots:
            if a.get("type") != "axis":
                continue
            items = []
            try:
                doc._axis_items(items, a)
            except Exception:
                continue
            for it in items:
                if it[0] != "line":
                    continue
                A, B = np.asarray(it[3], float), np.asarray(it[4], float)
                AB = B - A
                L2 = float(AB @ AB)
                t = 0.0 if L2 < 1e-18 else float(np.clip(((P - A) @ AB) / L2, 0, 1))
                d = float(np.linalg.norm(A + AB * t - P))
                if d <= tol and (best is None or d < best[0]):
                    best = (d, a, A, B)
        if best is None:
            return False
        _d, a, A, B = best
        u = DW._unit(B - A)
        if float((P - (A + B) / 2) @ u) < 0:
            u = -u
        v = doc.view(a.get("view")) if a.get("view") else None
        ext0 = float(a["ext"]) if a.get("ext") is not None else 3.0
        ea0 = float(a["ext_a"]) if a.get("ext_a") is not None else ext0
        eb0 = float(a["ext_b"]) if a.get("ext_b") is not None else ext0
        mode = "both"                                    # (grabbed near an end: only that end stretches)
        sa = self.canvas.to_screen((float(A[0]), float(A[1])))
        sb = self.canvas.to_screen((float(B[0]), float(B[1])))
        da, db = math.hypot(sa.x() - x, sa.y() - y), math.hypot(sb.x() - x, sb.y() - y)
        if min(da, db) < 14.0:
            mode = "a" if da < db else "b"
            u = DW._unit(A - B) if mode == "a" else DW._unit(B - A)
        self._ax_drag = {"id": a["id"], "start": P.copy(), "u": u, "mode": mode,
                         "ext0": ext0, "ea0": ea0, "eb0": eb0,
                         "scale": doc.view_scale(v) if v is not None else 1.0,
                         "snap": doc._snapshot(), "moved": False}
        self.selection = [a["id"]]
        self.canvas.setCursor(Qt.SizeAllCursor)
        return True

    def _axis_drag_move(self, x, y, moved=True):
        if not moved:
            return
        d = self._ax_drag
        a = self.doc.annot(d["id"]) if self.doc else None
        if a is None:
            self._ax_drag = None
            return
        P = self.canvas.to_paper(x, y)
        delta = float((np.asarray(P, float) - d["start"]) @ d["u"]) / d["scale"]
        if d["mode"] == "both":
            targets = {"ext": min(500.0, max(0.0, d["ext0"] + delta))}
            a.pop("ext_a", None)
            a.pop("ext_b", None)
        elif d["mode"] == "a":
            targets = {"ext_a": min(500.0, max(0.0, d["ea0"] + delta)), "ext_b": d["eb0"]}
        else:
            targets = {"ext_b": min(500.0, max(0.0, d["eb0"] + delta)), "ext_a": d["ea0"]}
        if any(a.get(k) != v for k, v in targets.items()):
            a.update(targets)
            d["moved"] = True
            self.doc.dirty = True
            self.doc.changed(notify=False)
            self.canvas.update()

    def drag(self, x, y, e, moved):
        if self._ax_drag:
            self._axis_drag_move(x, y, moved)
            return
        if self.sketch_edit:
            ed = self.sketch_edit
            ed["sketcher"].mouse_drag(ed["adapter"], x, y, e)
            self._after_sketch_event()
            return
        d = self._drag
        doc = self.doc
        if d is None or doc is None or not moved:
            return
        P = self.canvas.to_paper(x, y)
        if d.get("title"):
            v = doc.view(d["id"])
            if v is not None:
                v["title_off"] = (np.asarray(d["start_off"], float) + (P - d["start"])).tolist()
                d["moved"] = True
                doc.dirty = True
                doc.changed(notify=False)
                self.canvas.update()
            return
        if d.get("cut_line"):
            v = doc.view(d["id"])
            if v is not None:
                kind = d["cut_line"]
                if kind.startswith("letter_") or kind.startswith("arrow_"):
                    key = kind.split("_", 1)[1]
                    store = "letter_off" if kind.startswith("letter_") else "arrow_off"
                    off = v.get(store) or {}
                    off[key] = (np.asarray(d["start_off"], float) + (P - d["start"])).tolist()
                    v[store] = off
                    d["moved"] = True
                    doc.dirty = True
                    doc.changed(notify=False)
                    self.canvas.update()
                    return
                parent = doc.view(v.get("parent"))
                cl = v.get("cut_line")
                if parent is not None and cl is not None:
                    start_pts = [np.asarray(q, float) for q in d.get("start_pts_uv") or
                                 [d["start_a_uv"], d["start_b_uv"]]]
                    if kind == "line":
                        delta_uv = (P - d["start"]) / doc.view_scale(parent)
                        start_pts = [q + delta_uv for q in start_pts]
                    elif kind == "a":
                        start_pts[0] = np.asarray(doc.from_paper(parent, P), float)
                    elif kind == "b":
                        start_pts[-1] = np.asarray(doc.from_paper(parent, P), float)
                    cl["a"], cl["b"] = [float(c) for c in start_pts[0]], [float(c) for c in start_pts[-1]]
                    if len(start_pts) > 2 or cl.get("pts"):
                        cl["pts"] = [[float(c) for c in q] for q in start_pts]
                    doc.sync_cut_line(v)
                    d["moved"] = True
                    doc.dirty = True
                    doc.changed(notify=False)
                    self.canvas.update()
            return
        if d.get("text"):
            a = doc.annot(d["id"])
            if a is not None:
                a["text_off"] = (np.asarray(d["start_off"], float) + (P - d["start"])).tolist()
                d["moved"] = True
                doc.dirty = True
                doc.changed(notify=False)
                self.canvas.update()
            return
        v = doc.view(d["id"])
        if v is not None:
            delta = P - d["start"]
            if v.get("parent") and v.get("align"):
                delta = np.array([delta[0], 0.0]) if v["align"] == "h" else np.array([0.0, delta[1]])
            d["delta"] = delta
            d["moved"] = True
            self.canvas.update()
            return
        a = doc.annot(d["id"])
        if a is not None and a.get("type") in ("lin", "clin", "pl", "ang", "dia", "rad", "skdim"):
            # a dimension: move only its position live, so the extension lines stay anchored on the
            # part (they grow/shrink to reach the new dimension line) instead of being dragged rigidly
            if d.get("start_pos") is None:
                d["start_pos"] = np.asarray(a.get("pos", [0.0, 0.0]), float).tolist()
            a["pos"] = (np.asarray(d["start_pos"], float) + (P - d["start"])).tolist()
            d["moved"] = True
            d["live"] = True
            doc.dirty = True
            doc.changed(notify=False)
            self.canvas.update()
            return
        if a is not None and a.get("type") == "surf" and "pos" not in a:
            av = doc.view(a.get("view"))
            if av is not None and isinstance(a.get("a"), dict) and isinstance(a.get("b"), dict):
                A = doc.to_paper(av, doc.end_uv(av, a["a"]))
                B = doc.to_paper(av, doc.end_uv(av, a["b"]))
                AB = B - A
                L2 = float(AB @ AB)
                if L2 > 1e-18:
                    a["t"] = float(np.clip(((P - A) @ AB) / L2, 0.0, 1.0))
                    d["moved"] = True
                    doc.dirty = True
                    doc.changed(notify=False)
                    self.canvas.update()
            return
        delta = P - d["start"]
        d["delta"] = delta
        d["moved"] = True
        self.canvas.update()

    def moving(self):
        """(ids being dragged, paper offset) — drawn moved on top of the cached sheet until the mouse is let go."""
        d = self._drag
        doc = self.doc
        if d is None or doc is None or not d.get("moved"):
            return set(), (0.0, 0.0)
        # title and cutting-line changes are applied live (no paper offset)
        if d.get("title") or d.get("cut_line"):
            return set(), (0.0, 0.0)
        # surface-finish symbols and dimension text are moved live (no delta offset)
        ann = doc.annot(d["id"])
        if ann is not None and ann.get("type") == "surf" and "pos" not in ann:
            return set(), (0.0, 0.0)
        if d.get("text") or d.get("live"):
            return set(), (0.0, 0.0)
        ids = {d["id"]}
        if doc.view(d["id"]) is not None:
            grow = True
            while grow:                              # its projected views come along
                grow = False
                for v in doc.views:
                    if v.get("parent") in ids and v["id"] not in ids:
                        ids.add(v["id"])
                        grow = True
            ids |= {a["id"] for a in doc.annots if a.get("view") in ids}
        return ids, (float(d["delta"][0]), float(d["delta"][1]))

    def release(self, x, y, e, moved):
        if self._ax_drag:
            d, self._ax_drag = self._ax_drag, None
            self.canvas.setCursor(Qt.ArrowCursor)
            if d["moved"] and self.doc is not None:
                self.doc._undo.append(d["snap"])
                self.doc._redo.clear()
                self.doc.dirty = True
                self.doc.notify()
            self.canvas.update()
            return
        if self.sketch_edit:
            ed = self.sketch_edit
            ed["sketcher"].mouse_release(ed["adapter"], x, y, e, moved)
            self._after_sketch_event()
            return
        d, self._drag = self._drag, None
        doc = self.doc
        if d is None or doc is None:
            return
        if d.get("moved"):
            a = doc.annot(d["id"])
            v = doc.view(d["id"])
            if d.get("title") or d.get("cut_line"):
                doc._undo.append(d["snap"])
                doc._redo.clear()
                doc.dirty = True
                if d.get("cut_line") and v is not None:
                    doc.sync_cut_line(v)
                doc.notify()
            elif d.get("text"):
                # text was moved live during drag; commit the snapshot
                doc._undo.append(d["snap"])
                doc._redo.clear()
                doc.dirty = True
                doc.notify()
            elif a is not None and a.get("type") == "surf" and "pos" not in a:
                # position was updated live during drag (constrained to the edge); commit the snapshot
                doc._undo.append(d["snap"])
                doc._redo.clear()
                doc.dirty = True
                doc.notify()
            elif d.get("live"):
                # the dimension's pos was updated live during drag; commit the snapshot
                doc._undo.append(d["snap"])
                doc._redo.clear()
                doc.dirty = True
                doc.notify()
            elif np.linalg.norm(d["delta"]) > 0:
                doc._undo.append(d["snap"])
                doc._redo.clear()
                doc.dirty = True
                if v is not None:
                    doc.move_view(v, d["delta"])
                else:
                    s = doc.sketch(d["id"])
                    if s is not None:
                        s["pos"] = (np.asarray(s["pos"], float) + d["delta"]).tolist()
                        for a2 in doc.annots:            # its sheet dimensions come along
                            if a2.get("sketch") == s["id"] and "pos" in a2:
                                a2["pos"] = (np.asarray(a2["pos"], float) + d["delta"]).tolist()
                        doc.changed(notify=False)
                    elif a is not None and "pos" in a:
                        a["pos"] = (np.asarray(a["pos"], float) + d["delta"]).tolist()
                        doc.changed(notify=False)
                doc.notify()
        self.canvas.update()

    def hover(self, x, y, e=None):
        doc = self.doc
        if doc is None:
            return
        self._cursor = self.canvas.to_paper(x, y)
        if self.sketch_edit:
            ed = self.sketch_edit
            if ed["sketcher"].mouse_move(ed["adapter"], x, y, e):
                self.canvas.update()
            self.canvas.setCursor(ed["sketcher"].cursor())
            return
        if self.tool in ("dim", "surf", "axis"):
            self._snap = self._find_snap(x, y)
            self.canvas.update()
            return
        if self.tool in ("place", "projected", "note", "section", "detail", "balloon", "breakout"):
            self.canvas.update()
            return
        # a section's title and cutting-line letters/arrows/ends can sit just outside the parent view's
        # box, where _hit (view boxes) misses them; they drag like a view, so they get the move cursor too
        h = None
        if self.tool == "select":
            title_hit = self._section_title_hit(x, y)
            cl_hit = None if title_hit is not None else self._cut_line_hit(x, y)
            if title_hit is not None:
                h = title_hit["id"]
            elif cl_hit is not None:
                h = cl_hit[0]["id"]
        if h is None:
            h = self._hit(x, y)
        if h != self.hover_id:
            self.hover_id = h
            self.canvas.update()
        self.canvas.setCursor(Qt.SizeAllCursor if h else Qt.ArrowCursor)

    def double_click(self, x, y, e=None):
        if self.sketch_edit:
            ed = self.sketch_edit
            ed["sketcher"].double_click(ed["adapter"], x, y, e)
            self._after_sketch_event()
            return
        if self._bo and self._bo["phase"] == "contour" and self._bo["kind"] == "spline":
            pts = self._bo["pts"]
            if len(pts) >= 2 and np.linalg.norm(np.asarray(pts[-1], float) - np.asarray(pts[-2], float)) < 1.0:
                pts.pop()                                  # (the second click of the double landed here)
            self._bo_finish_contour()
            return
        if self.tool != "select":
            return
        title_hit = self._section_title_hit(x, y)
        if title_hit is not None:
            self._edit_section(title_hit)
            return
        cl_hit = self._cut_line_hit(x, y)
        if cl_hit is not None and (cl_hit[1].startswith("letter_") or cl_hit[1].startswith("arrow_")):
            self._edit_section(cl_hit[0])
            return
        h = self._hit(x, y)
        if h:
            self.edit(h)

    def context(self, x, y, gpos):
        if self.sketch_edit:
            # right-click in a sheet sketch: Layer ▸ for the curve under the mouse, and stepping back
            sk_ = self.sketch_edit["sketcher"]
            m = QMenu(self.w)
            helper = getattr(self.w, "_add_sketch_layer_menu", None)
            if helper is not None:
                helper(m, sk_, getattr(self.doc, "layers", None))
            m.addAction(tr("Back (Esc)"), lambda: (sk_.escape(), self._after_sketch_event()))
            m.exec(gpos)
            return
        if self.tool != "select":
            self.set_tool("select")
            return
        h = self._hit(x, y)
        if h and h not in self.selection:
            self.selection = [h]
            self.on_changed()
        self._menu_for(h or "__sheet", gpos, at=self.canvas.to_paper(x, y))

    def key(self, e):
        k = e.key()
        if self.sketch_edit:
            ed = self.sketch_edit
            if ed["sketcher"].key_press(ed["adapter"], e):
                self._after_sketch_event()
                return True
            if k == Qt.Key_F and not e.modifiers():
                self.canvas.fit()
                return True
            return False                   # the sketch keeps its keys (D is its Dimension, not the sheet's)
        if self._bo:
            st = self._bo
            if st["phase"] in ("depth", "fixed"):
                txt = e.text() if hasattr(e, "text") else ""
                if txt and len(txt) == 1 and txt in "0123456789.-":
                    st["typed"] += txt
                    self.canvas.update()
                    return True
                if k == Qt.Key_Backspace:
                    st["typed"] = st["typed"][:-1]
                    self.canvas.update()
                    return True
                if k in (Qt.Key_Return, Qt.Key_Enter):
                    if st["typed"]:
                        doc = self.doc
                        vA = doc.view(st["view"])
                        rng = doc._depth_range(vA) if vA is not None else None
                        try:
                            dist = float(st["typed"])
                        except ValueError:
                            self.flash("Type a distance in millimetres, then Enter.")
                            return True
                        if rng is None or not (rng[0] + 1e-9 < rng[1] - dist < rng[1] - 1e-9):
                            self.flash("That depth is outside the part.")
                            return True
                        st["s"], st["phase"], st["typed"] = rng[1] - dist, "fixed", ""
                        self._bo_hint()
                        self.canvas.update()
                    else:
                        self._bo_ok()
                    return True
            if st["phase"] == "contour":
                if k == Qt.Key_Backspace and st["pts"]:
                    st["pts"].pop()
                    self.canvas.update()
                    return True
                if k in (Qt.Key_Return, Qt.Key_Enter):
                    self._bo_ok()
                    return True
        if k == Qt.Key_Escape:
            if self.tool != "select":
                self.set_tool("select")
            else:
                self.selection = []
                self.on_changed()
            return True
        if k in (Qt.Key_Delete, Qt.Key_Backspace) and self.selection and self.tool == "select":
            self.doc.delete(self.selection)
            self.selection = []
            return True
        if self.tool == "dim" and (self._picks or self._sk_picks) and k in (Qt.Key_H, Qt.Key_V) and not e.modifiers():
            want = "h" if k == Qt.Key_H else "v"
            self._dim_orient = None if self._dim_orient == want else want   # press again to let placement decide
            self.hint = ("Dimension: horizontal." if self._dim_orient == "h" else
                         "Dimension: vertical." if self._dim_orient == "v" else
                         "Dimension: orientation by where you place it.")
            self.canvas.update()
            return True
        if k == Qt.Key_F and not e.modifiers():
            self.canvas.fit()
            return True
        if k == Qt.Key_D and not e.modifiers():
            self.set_tool("dim")
            return True
        if k == Qt.Key_N and not e.modifiers():
            self.set_tool("note")
            return True
        return False

    # ------------------------------------------------------------------ menus & editing
    def _menu_for(self, oid, gpos, at=None):
        doc = self.doc
        if doc is None:
            return
        m = QMenu(self.w)
        v, a = doc.view(oid), doc.annot(oid)
        s = doc.sketch(oid) if getattr(doc, "sketch", None) else None
        if isinstance(oid, str) and ":" in oid:
            vid, bid = oid.split(":", 1)
            vv = doc.view(vid)
            if vv is not None and getattr(doc, "breakout", None) and doc.breakout(vv, bid) is not None:
                m.addAction(icon("breakout", 16), tr("Edit broken-out section"), lambda: self.edit(oid))
                m.addAction(tr("Delete broken-out section"), lambda: doc.delete([oid]))
                m.exec(gpos)
                return
        if v is not None:
            m.addAction("Open model", lambda: self.open_model())
            if v.get("type") == "section":
                m.addAction("Edit section line / title…", lambda: self._edit_section(v))
            m.addAction("View properties…", lambda: self.edit(oid))
            m.addAction("Projected view from this…", lambda: (setattr(self, "selection", [oid]),
                                                                self.set_tool("projected")))
            m.addAction(icon("section_view", 16), "Section view…", lambda: self.set_tool("section"))
            m.addAction(icon("detail_view", 16), "Detail view…", lambda: self.set_tool("detail"))
            if doc.bom:
                m.addAction(icon("balloon", 16), "Auto balloon this view", lambda: self.auto_balloon(oid))
            act = m.addAction("Hidden edges")
            act.setCheckable(True)
            act.setChecked(bool(v.get("hidden")))
            act.triggered.connect(lambda on: self._set_view(v, "hidden", on))
            act = m.addAction("Centre marks")
            act.setCheckable(True)
            act.setChecked(bool(v.get("centre_marks", True)))
            act.triggered.connect(lambda on: self._set_view(v, "centre_marks", on))
            m.addSeparator()
            m.addAction("Delete view", lambda: doc.delete([oid]))
        elif s is not None:
            m.addAction(icon("sketch", 16), tr("Edit sketch"), lambda: self.edit(oid))
            m.addAction(icon("section_view", 16), "Section view…", lambda: self.start_section())
            m.addAction(icon("dim", 16), tr("Dimension"), lambda: self.set_tool("dim"))
            m.addAction(tr("Delete sketch"), lambda: doc.delete([oid]))
        elif a is not None:
            if a["type"] in ("skdim", "axis"):
                m.addAction("Delete", lambda: doc.delete([oid]))
            else:
                label = "Surface finish settings…" if a["type"] == "surf" else "Edit…"
                m.addAction(label, lambda: self.edit(oid))
                m.addAction("Delete", lambda: doc.delete([oid]))
        else:
            m.addAction(icon("base_view", 16), "Insert view…", self.insert_view)
            m.addAction(icon("dim", 16), "Dimension (D)", lambda: self.set_tool("dim"))
            m.addAction(icon("surf_finish", 16), "Surface finish", lambda: self.set_tool("surf"))
            if at is not None:
                m.addAction(icon("note", 16), "Note here…", lambda: self.add_note(at))
            m.addSeparator()
            m.addAction(icon("sheet", 16), "Sheet and title block…", self.sheet_setup)
            m.addAction("Zoom to fit (F)", self.canvas.fit)
        m.exec(gpos)

    def open_model(self):
        """Switch to the model this drawing shows (a Part Studio or an Assembly)."""
        doc = self.doc
        if doc is None:
            return
        src = doc.source
        if not src or src.get("kind") in (None, "blank"):
            self.flash("This drawing has no model to open.")
            return
        w = self.w
        kind = src.get("kind")
        if kind == "assembly":
            asm = None
            try:
                asm = w._drawing_assembly(src)
            except Exception:
                asm = None
            idx = w._tab_index(asm) if asm is not None else -1
            if idx >= 0:
                w.tabs.setCurrentIndex(idx)
                return
            if src.get("path") and os.path.exists(src["path"]):
                w.open_file(src["path"])
                return
            self.flash("That assembly isn't open.")
            return
        try:
            studio = w.studio_by_uid(src.get("uid"), src.get("path"), load=True, show=True)
        except Exception as e:
            self.flash(str(e))
            return
        if studio is None:
            self.flash("That model isn't open.")

    def _set_view(self, v, key, value):
        self.doc.checkpoint()
        v[key] = bool(value)
        self.doc.changed()

    def _edit_section(self, v):
        """Edit a section view's title and cutting-line letter/height."""
        doc = self.doc
        if v is None:
            return
        dlg = SectionEditDialog(self.w, doc, v)
        if dlg.exec() != QDialog.Accepted:
            return
        doc.checkpoint()
        dlg.apply_to(v)
        doc.changed()

    def edit(self, oid):
        doc = self.doc
        if oid == "__sheet":
            self.sheet_setup()
            return
        if isinstance(oid, str) and ":" in oid:
            vid, bid = oid.split(":", 1)
            vv = doc.view(vid)
            if vv is not None and getattr(doc, "breakout", None) and doc.breakout(vv, bid) is not None:
                self.start_breakout(vid=vid, bid=bid)
                return
        v, a = doc.view(oid), doc.annot(oid)
        if v is not None:
            dlg = ViewDialog(self.w, doc, v)
            if dlg.exec() != QDialog.Accepted:
                return
            doc.checkpoint()
            x0, y0, x1, y1 = doc.view_box(v)
            c = np.array([(x0 + x1) / 2, (y0 + y1) / 2])
            name = dlg.dir.currentData()
            if name and dlg.dir.isEnabled():
                d, up, named = dlg.dirs[name]
                v["d"], v["up"] = [float(x) for x in DW._unit(d)], list(up)
                v["type"] = "iso" if _is_iso(name, d) else ("base" if v["type"] == "iso" else v["type"])
                v.pop("named", None)
                if named:
                    v["named"] = named
            v["scale"] = dlg.scale.currentData()
            v["hidden"] = dlg.hidden.isChecked()
            v["tangent"] = dlg.tangent.isChecked()
            v["centre_marks"] = dlg.marks.isChecked()
            v["label"] = dlg.label.text().strip()
            lo, hi = doc.model_extent(v["d"], v["up"])
            v["o"] = (c - doc.view_scale(v) * (lo + hi) / 2).tolist()
            for ch in doc.views:
                if ch.get("parent") == v["id"]:
                    if not ch.get("scale") or ch.get("scale") == v.get("scale"):
                        ch["scale"] = v["scale"]
                    doc._line_up(ch)
            doc._line_up(v)
            doc.changed()
            return
        if getattr(doc, "sketch", None) and doc.sketch(oid) is not None:
            self.start_sketch_on_sheet(sid=oid)          # a closed sheet sketch, opened again for editing
            return
        if a is None:
            return
        if a["type"] == "axis":
            dlg = AxisDialog(self.w, a)
            if dlg.exec() != QDialog.Accepted:
                return
            doc.checkpoint()
            dlg.apply_to(a)
            doc.changed()
            return
        if a["type"] in ("bom", "balloon", "skdim"):
            return                       # (a sheet sketch's dimension has no dialog: drag its text, or delete it)
        if a["type"] == "note":
            dlg = NoteDialog(self.w, a)
            if dlg.exec() != QDialog.Accepted:
                return
            doc.checkpoint()
            s = dlg.settings()
            if s["text"]:
                a.update({"text": s["text"], "height": s["height"], "font": s["font"], "bold": s["bold"],
                          "italic": s["italic"], "color": s["color"]})
            doc.changed()
            return
        if a["type"] == "surf":
            dlg = SurfaceFinishDialog(self.w, a)
            if dlg.exec() != QDialog.Accepted:
                return
            doc.checkpoint()
            a.update(dlg.settings())
            doc.changed()
            return
        dlg = DimDialog(self.w, doc, a)
        if dlg.exec() != QDialog.Accepted:
            return
        doc.checkpoint()
        a["dp"] = dlg.dp.currentData()
        for k in ("prefix", "suffix", "text"):
            val = getattr(dlg, k).text()
            if val.strip():
                a[k] = val
            else:
                a.pop(k, None)
        if a["type"] in ("lin", "clin"):
            a["orient"] = dlg.orient.currentData()
        dlg.apply_to(a)
        doc.changed()

    def _panel_clicked(self, oid):
        if not oid:
            return
        if oid == "__sheet":
            self.selection = []
        else:
            self.selection = [oid]
        self.canvas.update()

    def _panel_double(self, oid):
        if oid:
            self.edit(oid)

    # ------------------------------------------------------------------ placing views
    def _ghost(self, P):
        """(paper box, label) of the view that a click at P would place."""
        doc = self.doc
        pl = self._place
        if pl is None:
            return None
        if pl["kind"] == "base":
            sc = pl.get("scale") or doc.sheet.get("scale", 1.0)
            lo, hi = doc.model_extent(pl["d"], pl["up"])
            w, h = (hi - lo) * sc
            return (P[0] - w / 2, P[1] - h / 2, P[0] + w / 2, P[1] + h / 2), ""
        parent = doc.view(pl["parent"])
        if parent is None:
            return None
        box = doc.view_box(parent)
        c = np.array([(box[0] + box[2]) / 2, (box[1] + box[3]) / 2])
        side = P - c
        if np.linalg.norm(side) < 1e-6:
            return None
        diag = min(abs(side[0]), abs(side[1])) > 0.5 * max(abs(side[0]), abs(side[1]))
        sc = doc.view_scale(parent)
        if diag:
            r, u, d = doc.axes(parent)
            nd = d + r * np.sign(side[0]) + u * np.sign(side[1])
            lo, hi = doc.model_extent(nd, u)
            w, h = (hi - lo) * sc
            return (P[0] - w / 2, P[1] - h / 2, P[0] + w / 2, P[1] + h / 2), "Isometric"
        nd, nup, al = doc.projected_dir(parent, side)
        lo, hi = doc.model_extent(nd, nup)
        w, h = (hi - lo) * sc
        cx, cy = (P[0], c[1]) if al == "h" else (c[0], P[1])
        name = next((n for n, (dd, _u) in DIRECTIONS.items() if np.allclose(DW._unit(dd), nd, atol=1e-6)), "")
        return (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2), name

    def _place_view(self, P):
        doc = self.doc
        pl = self._place
        if pl is None:
            return
        if pl["kind"] == "base":
            doc.checkpoint()
            v = doc.add_view(pl["d"], pl["up"], P, kind="iso" if pl.get("iso") else "base", checkpoint=False)
            if pl.get("named"):
                v["named"] = pl["named"]
            v["scale"] = pl.get("scale")
            v["hidden"], v["tangent"], v["centre_marks"] = pl["hidden"], pl["tangent"], pl["marks"]
            v["label"] = pl.get("label", "")
            lo, hi = doc.model_extent(v["d"], v["up"])
            v["o"] = (np.asarray(P, float) - doc.view_scale(v) * (lo + hi) / 2).tolist()
            doc.changed()
            self.selection = [v["id"]]
            self.set_tool("select")
            return
        parent = doc.view(pl["parent"])
        if parent is None:
            self.set_tool("select")
            return
        v = doc.add_projected(parent, P)
        if v is not None:
            self.selection = [v["id"]]
        self._place = {"kind": "projected", "parent": pl["parent"]}   # keep placing more from the same view
        self.on_changed()

    # ------------------------------------------------------------------ dimensions
    def _dim_click(self, x, y, P):
        s = self._find_snap(x, y)
        if (s is not None and s.get("sketch")) or (self._sk_picks and self._sk_picks[0].get("sketch")):
            self._skdim_click(s, P)
            return
        picks = self._picks
        if picks and picks[-1].get("ready"):
            self._create_dim(P)                 # placement click
            return
        if s is None:
            if len(picks) == 1 and picks[0]["type"] in ("line", "circle"):
                if self._dim_mode == "ang":
                    self.flash("Angular dimension: click a second edge.")
                else:
                    self._create_dim(P)         # one edge / circle, then empty space: its length / Ø or R
            return
        if picks and s.get("view") != picks[0].get("view"):
            self.flash("Both ends of a dimension have to be in the same view")
            return
        if self._dim_mode == "ang" and s["type"] != "line":
            self.flash("Angular dimension: click two edges — points and circles don't make an angle here.")
            return
        place = "Click where the dimension should go."
        if s["type"] == "circle":
            if s["p"] is None:
                self.flash("That curve isn't a circle facing this view — pick its centre or edges instead")
                return
            if not picks:
                picks.append(s)       # not ready yet: a second click on a point / circle / edge makes it a
                self.hint = "Click where the diameter should go — or click a second point, circle or edge " \
                            "for a linear distance from this circle's centre."
                self.canvas.update()
                return
            if picks[0].get("p") is not None and np.linalg.norm(
                    np.asarray(s["p"], float) - np.asarray(picks[0]["p"], float)) < 1e-9:
                return                # the same centre again
            picks.append({"type": "point", "view": s["view"], "kind": "centre", "p": s["p"], "xy": s["c"],
                          "r": s["r"], "i": s["i"], "n": s["n"], "ready": True})
            self.hint = place
        elif s["type"] == "line":
            if not picks:
                picks.append(s)
                self.hint = ("Now click a second edge that isn't parallel to the first."
                             if self._dim_mode == "ang" else
                             "Click where the length should go — or click another edge (distance between them) "
                             "or a point.")
            else:
                if picks[0]["type"] == "line":
                    a1, b1 = np.asarray(picks[0]["a"], float), np.asarray(picks[0]["b"], float)
                    a2, b2 = np.asarray(s["a"], float), np.asarray(s["b"], float)
                    if np.allclose(a1, a2) and np.allclose(b1, b2) or np.allclose(a1, b2) and np.allclose(b1, a2):
                        return        # the same edge again
                    d1 = DW._unit(b1 - a1)
                    d2 = DW._unit(b2 - a2)
                    if abs(d1[0] * d2[1] - d1[1] * d2[0]) > 1e-3:
                        picks.append({**s, "ready": True})   # not parallel: the angle between the two edges
                        self.hint = "Click where the angle arc should go (on the side whose angle you want)."
                        self.canvas.update()
                        return
                    if self._dim_mode == "ang":
                        self.flash("Those edges are parallel — an angular dimension needs two edges at an angle.")
                        return
                picks.append({**s, "ready": True})
                self.hint = place
        else:   # a point
            if not picks:
                picks.append(s)
                self.hint = "Now click a second point or an edge."
            else:
                if picks[0]["type"] in ("point", "circle") and picks[0].get("p") is not None and \
                        np.linalg.norm(np.asarray(s["p"], float) - np.asarray(picks[0]["p"], float)) < 1e-9:
                    return
                picks.append({**s, "ready": True})
                self.hint = place
        self.canvas.update()

    # ----- centre lines ("axis" annotations) on views and closed sheet sketches
    def start_axis_tool(self, mode="circle"):
        self.set_tool("axis", mode=mode)
        self._ax_mode = mode
        self._ax_picks = []
        self.hint = tr("Axis: click a round edge or a hole centre on a view, or on a closed sheet sketch.") \
            if mode == "circle" else \
            tr("Middle axis: click two round elements, or two parallel lines, on a view or a closed sheet sketch.")
        self.canvas.update()

    def _axis_snap_dir(self, snap):
        ci = snap.get("i") if isinstance(snap, dict) else None
        if ci is None:
            return None
        try:
            axv = self.doc._snapdata()[1][ci][1]
            return [float(x) for x in axv]
        except Exception:
            return None

    def _axis_element(self, s):
        """Normalize a snap (view or sheet sketch) to an axis element {cat: circle|line, src: view|sketch, …}."""
        doc = self.doc
        if s is None:
            return None
        if s.get("sketch"):
            sid = s["sketch"]
            entry = doc.sketch(sid)
            if entry is None:
                return None
            sk = Sketch.from_dict(entry.get("sketch") or {})
            pos = np.asarray(entry.get("pos") or [0.0, 0.0], float)

            def ref(pid):
                return {"pid": pid, "snap": [float(x) for x in sk.points[pid]]} if pid in sk.points else {"pid": pid, "snap": [0.0, 0.0]}

            if s["type"] == "circle":
                return {"cat": "circle", "src": "sketch", "key": ("eid", s["eid"]), "sketch": sid,
                        "a": ref(s["cid"]), "eid": s["eid"], "r": float(s["R"]), "snap": s}
            if s["type"] == "point":
                for eid, e in sk.entities.items():
                    if e["type"] in ("circle", "arc") and e.get("c") == s["pid"]:
                        R = float(e["r"]) if e["type"] == "circle" else float(sk.radius(eid))
                        return {"cat": "circle", "src": "sketch", "key": ("eid", eid), "sketch": sid,
                                "a": ref(s["pid"]), "eid": eid, "r": R, "snap": s}
                return None
            if s["type"] == "line":
                return {"cat": "line", "src": "sketch", "key": ("eid", s["eid"]), "sketch": sid,
                        "a": ref(s["p1"]), "b": ref(s["p2"]), "pa": np.asarray(s["a"], float),
                        "pb": np.asarray(s["b"], float), "snap": s}
            return None
        if s["type"] == "circle":
            centre = {"kind": "centre", "p": [float(x) for x in np.asarray(s["c"], float)],
                      "r": float(s["r"]), "i": s.get("i"), "n": s.get("n")}
            return {"cat": "circle", "src": "view", "view": s["view"], "centre": centre,
                    "dir": self._axis_snap_dir(s), "snap": s,
                    "key": ("cen", s.get("i"), centre["p"][0], centre["p"][1], centre["p"][2])}
        if s["type"] == "point" and s.get("kind") == "centre":
            centre = {"kind": "centre", "p": [float(x) for x in np.asarray(s["p"], float)],
                      "r": float(s.get("r") or 0), "i": s.get("i"), "n": s.get("n")}
            return {"cat": "circle", "src": "view", "view": s["view"], "centre": centre,
                    "dir": self._axis_snap_dir(s), "snap": s,
                    "key": ("cen", s.get("i"), centre["p"][0], centre["p"][1], centre["p"][2])}
        if s["type"] == "line":
            return {"cat": "line", "src": "view", "view": s["view"], "ends": [dict(s["p3"][0]), dict(s["p3"][1])],
                    "pa": np.asarray(s["a"], float), "pb": np.asarray(s["b"], float), "snap": s,
                    "key": ("line", s["view"], tuple(np.round(np.asarray(s["a"], float), 3)),
                            tuple(np.round(np.asarray(s["b"], float), 3)))}
        return None

    def _axis_click(self, x, y, P):
        s = self._find_snap(x, y)
        el = self._axis_element(s) if s is not None else None
        if el is None:
            self.flash(tr("Click a round edge, a hole centre or a line on a view — or on a closed sheet sketch."))
            return
        if self._ax_mode == "circle":
            if el["cat"] != "circle":
                self.flash(tr("Circle axis: click a round edge or its centre."))
                return
            self._ax_create([el])
            return
        picks = self._ax_picks
        if picks:
            f = picks[0]
            same_src = el["src"] == f["src"] and (el.get("view") == f.get("view") if el["src"] == "view"
                                                  else el.get("sketch") == f.get("sketch"))
            if not same_src:
                self.flash(tr("Both picks have to be on the same view or sketch."))
                return
            if el["cat"] != f["cat"]:
                self.flash(tr("Middle axis: pick two round elements, or two parallel lines."))
                return
            if el["key"] == f["key"]:
                picks.pop(0)
                self.hint = tr("Middle axis: click two round elements, or two parallel lines, on a view or a "
                               "closed sheet sketch.")
                self.canvas.update()
                return
            if el["cat"] == "line":
                d1 = DW._unit(f["pb"] - f["pa"])
                d2 = DW._unit(el["pb"] - el["pa"])
                if abs(float(d1[0] * d2[1] - d1[1] * d2[0])) > 0.01:
                    self.flash(tr("Those lines aren't parallel."))
                    return
        picks.append(el)
        if len(picks) == 2:
            els, self._ax_picks = list(picks), []
            self._ax_create(els)
            return
        self.hint = tr("Now click the second element.")
        self.canvas.update()

    def _ax_create(self, els):
        doc = self.doc
        if self._ax_mode == "circle":
            el = els[0]
            if el["src"] == "view":
                a = {"type": "axis", "kind": "circle", "view": el["view"], "a": el["centre"],
                     "dir": el["dir"] or [0, 0, 1]}
            else:
                a = {"type": "axis", "kind": "sk_circle", "sketch": el["sketch"], "a": el["a"],
                     "eid": el["eid"], "r": el["r"]}
        else:
            e1, e2 = els
            if e1["cat"] == "circle":
                if e1["src"] == "view":
                    a = {"type": "axis", "kind": "middle", "view": e1["view"], "a": e1["centre"], "b": e2["centre"]}
                else:
                    a = {"type": "axis", "kind": "sk_middle", "sketch": e1["sketch"], "a": e1["a"], "b": e2["a"],
                         "eid1": e1["eid"], "eid2": e2["eid"], "r1": e1["r"], "r2": e2["r"]}
            elif e1["src"] == "view":
                a = {"type": "axis", "kind": "middle_lines", "view": e1["view"],
                     "a": e1["ends"][0], "b": e1["ends"][1], "c": e2["ends"][0], "d": e2["ends"][1]}
            else:
                a = {"type": "axis", "kind": "sk_middle_lines", "sketch": e1["sketch"],
                     "a": e1["a"], "b": e1["b"], "c": e2["a"], "d": e2["b"]}
        doc.add_annot(a)
        self.hint = tr("Axis added. Click the next element — Esc to stop.")
        self.canvas.update()

    # ----- dimensions on a closed sheet sketch (written as ordinary sheet dimensions, type "skdim")
    def _skdim_click(self, s, P):
        picks = self._sk_picks
        if picks and picks[-1].get("ready"):
            self._create_skdim(P)
            return
        if s is None:
            if len(picks) == 1 and picks[0]["type"] in ("line", "circle"):
                self._create_skdim(P)                  # one edge / circle, then empty space: its length / Ø or R
            return
        if picks and s.get("sketch") != picks[0].get("sketch"):
            self.flash("Both ends of a dimension have to be in the same sketch")
            return
        if not picks:
            picks.append(s)
            self.hint = "Click where the dimension should go — or click a second point or edge."
            self.canvas.update()
            return
        # a second pick: a circle contributes its centre
        if s["type"] == "circle":
            s = {"type": "point", "sketch": s["sketch"], "pid": s["cid"], "xy": s["c"]}
        first = picks[0]
        if first["type"] == "point" and s["type"] == "point" and first["pid"] == s["pid"]:
            return                                     # the same point again
        if first["type"] == "line" and s["type"] == "line":
            if first["eid"] == s["eid"]:
                return                                 # the same edge again
            d1 = DW._unit(np.asarray(first["b"], float) - np.asarray(first["a"], float))
            d2 = DW._unit(np.asarray(s["b"], float) - np.asarray(s["a"], float))
            if abs(d1[0] * d2[1] - d1[1] * d2[0]) > 1e-3:
                self.flash("Angular dimensions on a sheet sketch aren't supported — pick two points, or a point "
                           "and an edge.")
                return
        picks.append({**s, "ready": True})
        self.hint = "Click where the dimension should go."
        self.canvas.update()

    def _skdim_annot(self, picks, P):
        """The "skdim" annotation the current sheet-sketch picks would make if placed at P (None until ready)."""
        if not picks:
            return None
        if not picks[-1].get("ready") and not (len(picks) == 1 and picks[0]["type"] in ("line", "circle")):
            return None
        doc = self.doc
        first = picks[0]
        entry = doc.sketch(first["sketch"])
        if entry is None:
            return None
        sk = Sketch.from_dict(entry.get("sketch") or {})

        def ref(pid):
            return {"pid": pid, "snap": [float(x) for x in sk.points[pid]]}

        def ptref(pk):
            return ref(pk["cid"]) if pk["type"] == "circle" else ref(pk["pid"])

        def xy(pk):
            return np.asarray(pk["xy"] if pk["type"] == "point" else pk["c"] if pk["type"] == "circle"
                              else pk["a"], float)

        a = {"type": "skdim", "sketch": first["sketch"], "pos": [float(P[0]), float(P[1])]}
        forced = self._dim_orient or self._dim_mode_orient
        if len(picks) == 1:
            if first["type"] == "line":
                a.update(kind="lin", a=ref(first["p1"]), b=ref(first["p2"]),
                         orient=forced or self._orient(np.asarray(first["a"], float),
                                                        np.asarray(first["b"], float), P))
                return a
            if first["type"] == "circle":
                a.update(kind="dia" if first.get("full", True) else "rad", eid=first["eid"],
                         a=ref(first["cid"]), r=float(first["R"]))
                return a
            return None
        second = picks[1]
        if first["type"] == "line" or second["type"] == "line":
            # a point (or the end of another edge) and an edge: the square distance to that edge
            line, other = (first, second) if first["type"] == "line" else (second, first)
            if other["type"] == "line":
                other_ref = ref(other["p1"])
            elif other["type"] == "circle":
                other_ref = ref(other["cid"])
            else:
                other_ref = ref(other["pid"])
            a.update(kind="pl", a=other_ref, b=ref(line["p1"]), b2=ref(line["p2"]))
            return a
        a.update(kind="lin", a=ptref(first), b=ptref(second),
                 orient=forced or self._orient(xy(first), xy(second), P))
        return a

    def _create_skdim(self, P):
        a = self._skdim_annot(self._sk_picks, P)
        self._sk_picks = []
        self._dim_orient = None
        if a is None:
            return
        self.doc.add_annot(a)
        self.hint = "Dimension added. Click the next edge or point — Esc to stop."
        self.canvas.update()

    def _spec(self, P):
        """The annotation the current picks would make if placed at P."""
        picks = self._picks
        if not picks:
            return None
        if not picks[-1].get("ready") and not (len(picks) == 1 and picks[0]["type"] in ("line", "circle")):
            return None
        v = self.doc.view(picks[0]["view"])

        def end(pk):
            if pk["type"] == "circle":       # a circle picked by its edge contributes its centre
                return {"kind": "centre", "p": [float(c) for c in pk["p"]], "r": float(pk["r"]),
                        "i": pk.get("i"), "n": pk.get("n")}
            return {"kind": pk["kind"], "p": [float(c) for c in pk["p"]], "i": pk.get("i"), "n": pk.get("n"),
                    **({"r": float(pk["r"])} if pk.get("kind") == "centre" and pk.get("r") else {})}

        xy = lambda pk: np.asarray(pk["xy"] if pk["type"] == "point" else pk["c"], float)
        a = {"view": v["id"], "pos": [float(P[0]), float(P[1])]}
        first = picks[0]
        forced = self._dim_orient or self._dim_mode_orient   # H/V key for this one, else the menu's Horizontal/Vertical
        if len(picks) == 1 and first["type"] == "circle":
            centre = {"kind": "centre", "p": [float(c) for c in first["p"]], "r": float(first["r"]),
                      "i": first.get("i"), "n": first.get("n")}
            if forced and first.get("full", True):
                # Horizontal/Vertical picked (menu or H/V key): the circle's size across, as a linear dimension (not Ø)
                a.update(type="clin", a=centre, orient=forced)
            else:
                a.update(type="dia" if first.get("full", True) else "rad", a=centre)
            return a
        if len(picks) == 1 and first["type"] == "line":
            A, B = dict(first["p3"][0]), dict(first["p3"][1])
            xa, xb = np.asarray(first["a"]), np.asarray(first["b"])
            a.update(type="lin", a=A, b=B, orient=forced or self._orient(xa, xb, P))
            return a
        second = picks[1]
        if first["type"] == "line" and second["type"] == "line":
            d1 = DW._unit(np.asarray(first["b"], float) - np.asarray(first["a"], float))
            d2 = DW._unit(np.asarray(second["b"], float) - np.asarray(second["a"], float))
            if abs(d1[0] * d2[1] - d1[1] * d2[0]) > 1e-3:      # two edges at an angle to each other
                a.update(type="ang", a=dict(first["p3"][0]), a2=dict(first["p3"][1]),
                         b=dict(second["p3"][0]), b2=dict(second["p3"][1]))
                return a
        if "line" in (first["type"], second["type"]):
            # a point (or the end of the other edge) and an edge: the square distance to that edge
            line, other = (second, first) if second["type"] == "line" else (first, second)
            pt = dict(other["p3"][0]) if other["type"] == "line" else end(other)
            a.update(type="pl", a=pt, b=dict(line["p3"][0]), b2=dict(line["p3"][1]))
            if other["type"] == "line" and self._is_cylinder_width(v, other, line):
                a["prefix"] = "Ø"            # the two outline edges of a round part: it's a diameter
            return a
        a.update(type="lin", a=end(first), b=end(second),
                 orient=forced or self._orient(xy(first), xy(second), P))
        return a

    def _is_cylinder_width(self, v, l1, l2):
        """Are two parallel edges in a view the two sides of the same cylinder (seen from the side)?"""
        doc = self.doc
        a1, b1 = doc.from_paper(v, l1["a"]), doc.from_paper(v, l1["b"])
        a2 = doc.from_paper(v, l2["a"])
        d = DW._unit(b1 - a1)
        n = np.array([-d[1], d[0]])
        gap = abs(float((a2 - a1) @ n))
        if gap < 1e-9:
            return False
        mid = float((a1 @ n + a2 @ n) / 2)
        tol = 1e-4 * doc._size() + 1e-6
        _r, _u, vd = doc.axes(v)
        for c, ax, r, _full, _ff in doc._snapdata()[1]:
            if abs(2 * r - gap) > tol or abs(float(np.dot(DW._unit(ax), vd))) > 1e-6:
                continue
            uv = doc.project(v, c)
            if abs(float(uv @ n) - mid) < tol and abs(float(np.dot(DW._unit(doc.project(v, np.asarray(c) + ax)
                                                                         - uv), n))) < 1e-6:
                return True
        return False

    @staticmethod
    def _orient(A, B, P):
        if abs(A[1] - B[1]) < 1e-6:
            return "h"
        if abs(A[0] - B[0]) < 1e-6:
            return "v"
        lo, hi = np.minimum(A, B), np.maximum(A, B)
        if lo[0] <= P[0] <= hi[0] and not (lo[1] <= P[1] <= hi[1]):
            return "h"
        if lo[1] <= P[1] <= hi[1] and not (lo[0] <= P[0] <= hi[0]):
            return "v"
        return "a"

    def _surf_click(self, x, y, P):
        doc = self.doc
        P = np.asarray(P, float)
        s = self._find_snap(x, y)
        if s is None or s.get("type") != "line":
            # no straight edge under the mouse: place the symbol free on the sheet (no edge it follows)
            a = {"type": "surf", "pos": [float(P[0]), float(P[1])],
                 "value": "Ra 1.6", "symbol": "basic", "height": 8.0}
            doc.add_annot(a)
            self.selection = [a["id"]]
            self.hint = "Surface finish placed. Double-click it to change its settings. Esc to stop."
            self.canvas.update()
            return
        A, B = np.asarray(s["a"], float), np.asarray(s["b"], float)
        AB = B - A
        L2 = float(AB @ AB)
        t = float(np.clip(((P - A) @ AB) / L2, 0.0, 1.0)) if L2 > 1e-18 else 0.5
        a = {"type": "surf", "view": s["view"], "a": dict(s["p3"][0]), "b": dict(s["p3"][1]),
             "t": t, "value": "Ra 1.6", "symbol": "basic", "height": 8.0}
        doc.add_annot(a)
        self.selection = [a["id"]]
        self.hint = "Surface finish placed. Click another edge for one more, or double-click it to change its settings. Esc to stop."
        self.canvas.update()

    def _create_dim(self, P):
        a = self._spec(P)
        self._picks = []
        self._dim_orient = None
        if a is None:
            return
        self.doc.add_annot(a)
        self.hint = "Dimension added. Click the next edge or point — Esc to stop."
        self.canvas.update()

    # ------------------------------------------------------------------ parts list and balloons
    def add_parts_list(self):
        doc = self.doc
        if doc is None:
            return
        try:
            doc.add_bom_table()
        except ValueError as e:
            self.flash(str(e))

    def auto_balloon(self, vid=None):
        doc = self.doc
        if doc is None or not doc.views:
            return
        v = doc.view(vid) if vid else None
        if v is None:
            sel = [doc.view(i) for i in self.selection if doc.view(i)]
            v = sel[0] if sel else next((x for x in doc.views if x.get("type") == "iso"), doc.views[0])
        try:
            n = doc.auto_balloons(v)
        except ValueError as e:
            self.flash(str(e))
            return
        if not n:
            self.flash("Every part seen in that view already has a balloon there.")

    def _balloon_click(self, P):
        doc = self.doc
        if not self._picks:
            v = self._view_at(P, pad=1)
            hit = doc.part_at(v, P) if v is not None else None
            if hit is None:
                self.flash("Click on a part inside a view." if doc.bom else
                           "This drawing's model has no parts list (draw an assembly or all the parts of a studio).")
                return
            ri, q = hit
            self._picks = [{"view": v["id"], "item": doc.bom[ri]["item"], "anchor": q, "xy": P}]
            self.hint = f"Item {doc.bom[ri]['item']}: {doc.bom[ri]['name']} — click where the balloon goes."
            self.canvas.update()
            return
        pk = self._picks[0]
        doc.add_balloon(doc.view(pk["view"]), pk["item"], pk["anchor"], P)
        self._picks = []
        self.hint = "Balloon: click another part, or Esc to stop."
        self.canvas.update()

    # ------------------------------------------------------------------ section / detail tools
    def _section_end(self, P):
        """The cutting line's second point: snapped level or upright with the first when it is nearly so."""
        a = np.asarray(self._picks[0]["xy"], float)
        d = np.asarray(P, float) - a
        if abs(d[1]) < abs(d[0]) * 0.09:
            return np.array([P[0], a[1]])
        if abs(d[0]) < abs(d[1]) * 0.09:
            return np.array([a[0], P[1]])
        return np.asarray(P, float)

    def _cut_tool_click(self, P):
        doc = self.doc
        if doc is None or P is None:
            return
        P = np.asarray(P, float)
        if self.tool == "section" and getattr(self, "_sec_place", False):
            # a complex section's path is already drawn (from a sheet sketch): this click places it,
            # and the side it is placed on is the side you look from
            parent = doc.view(self._picks[0]["view"]) if self._picks else None
            pts = [pk["xy"] for pk in self._picks]
            try:
                v = doc.add_section_path(parent, pts, P)
            except ValueError as ex:
                self.flash(str(ex))
                self.set_tool("select")
                return
            self.selection = [v["id"]]
            self.set_tool("select")
            return
        if not self._picks:
            # a cutting line usually starts just outside the part, so a click near a view counts
            v = self._view_at(P, pad=2) or (self._view_at(P, pad=30) if self.tool == "section" else None)
            if v is None or v.get("type") == "iso":
                self.flash("Click in or just beside a view (not an isometric one).")
                return
            self._picks = [{"view": v["id"], "xy": P}]
            self.hint = ("Click the other end of the cutting line." if self.tool == "section"
                         else "Click to set the size of the circle.")
        elif len(self._picks) == 1:
            q = self._section_end(P) if self.tool == "section" else P
            if np.linalg.norm(q - self._picks[0]["xy"]) < 0.5:
                return
            self._picks.append({"xy": q})
            self.hint = "Click where the view goes."
        else:
            parent = doc.view(self._picks[0]["view"])
            a, b = self._picks[0]["xy"], self._picks[1]["xy"]
            try:
                if self.tool == "section":
                    v = doc.add_section(parent, a, b, P)
                else:
                    v = doc.add_detail(parent, a, float(np.linalg.norm(b - a)), P)
            except ValueError as ex:
                self.flash(str(ex))
                self._picks = []
                return
            self.selection = [v["id"]]
            self.set_tool("select")
            return
        self.canvas.update()

    def _draw_cut_preview(self, p, z, P):
        if not self._picks or P is None:
            return
        a = np.asarray(self._picks[0]["xy"], float)
        pen = QPen(ACCENT, 1.6 / z, Qt.DashDotLine)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        if self.tool == "section" and getattr(self, "_sec_place", False) and len(self._picks) >= 2:
            pts = [np.asarray(pk["xy"], float) for pk in self._picks]
            for X, Y in zip(pts, pts[1:]):
                p.drawLine(QPointF(*X), QPointF(*Y))
            i = int(np.argmax([float(np.linalg.norm(Y - X)) for X, Y in zip(pts, pts[1:])]))
            d = pts[i + 1] - pts[i]
            n = np.array([-d[1], d[0]]) / max(np.linalg.norm(d), 1e-9)
            if (np.asarray(P) - (pts[i] + pts[i + 1]) / 2) @ n < 0:
                n = -n
            for e in (pts[0], pts[-1]):                # arrows: you look from the side the view is placed on
                p.drawLine(QPointF(*(e + n * 8)), QPointF(*e))
        elif self.tool == "section":
            b = self._section_end(P) if len(self._picks) == 1 else self._picks[1]["xy"]
            p.drawLine(QPointF(*a), QPointF(*b))
            if len(self._picks) == 2:
                d = b - a
                n = np.array([-d[1], d[0]]) / max(np.linalg.norm(d), 1e-9)
                if (np.asarray(P) - (a + b) / 2) @ n < 0:
                    n = -n
                for e in (a, b):                      # arrows: you look from the side the view is placed on
                    p.drawLine(QPointF(*(e + n * 8)), QPointF(*e))
        else:
            r = float(np.linalg.norm((P if len(self._picks) == 1 else self._picks[1]["xy"]) - a))
            p.drawEllipse(QPointF(*a), r, r)
            if len(self._picks) == 2:
                p.drawEllipse(QPointF(*P), r * 2, r * 2)          # where the enlarged (2×) view will go

    def start_section(self):
        """The Section view button/menu: a selected (or the only) sheet sketch that is an open polyline
        becomes the cutting path — then click where the section goes, and that side is the side you look
        from. With no such sketch, the straight cutting-line tool starts as before (any angle)."""
        doc = self.doc
        if doc is None:
            return
        sid = next((s for s in self.selection if doc.sketch(s)), None)
        explicit = sid is not None
        if sid is None and len(getattr(doc, "sketches", []) or []) == 1:
            sid = doc.sketches[0]["id"]
        if sid is not None and self._start_section_from_sketch(sid, explicit):
            return
        if explicit:
            return                                       # the sketch was selected but isn't a usable path
        self.set_tool("section")

    def _start_section_from_sketch(self, sid, loud=True):
        """Begin a complex section along the open polyline of sheet sketch `sid`, over the view under it:
        store its points as the tool's picks in placement mode (nothing is cut until the placement click)."""
        doc = self.doc
        entry = doc.sketch(sid) if doc is not None else None
        if entry is None:
            return False
        pts, err = self._sketch_polyline(entry)
        if err is not None:
            if loud:
                QMessageBox.information(self.w, "FreeShape", tr(err))
            return False
        cen = np.mean(pts, axis=0)
        cand = []
        for v in doc.views:
            if v.get("type") == "iso":
                continue
            b = doc.view_box(v)
            if b[0] - 5 <= cen[0] <= b[2] + 5 and b[1] - 5 <= cen[1] <= b[3] + 5:
                cand.append(v)
        if not cand:                                     # centre outside every view: any point over one counts
            for v in doc.views:
                if v.get("type") == "iso":
                    continue
                b = doc.view_box(v)
                if any(b[0] - 5 <= q[0] <= b[2] + 5 and b[1] - 5 <= q[1] <= b[3] + 5 for q in pts):
                    cand.append(v)
        if not cand:
            if loud:
                QMessageBox.information(self.w, "FreeShape", tr(
                    "Draw the sketch over a view — the section is cut in that view."))
            return False
        v = min(cand, key=lambda vv: (lambda b: (b[2] - b[0]) * (b[3] - b[1]))(doc.view_box(vv)))
        self.set_tool("section")
        self._picks = [{"view": v["id"], "xy": pts[0]}] + [{"xy": q} for q in pts[1:]]
        self._sec_place = True
        self.hint = "Section view: click where the section goes — you look at it from that side. Esc to cancel."
        self.canvas.update()
        return True

    @staticmethod
    def _sketch_polyline(entry):
        """The open polyline (paper points) chained from a sheet sketch's straight lines, or (None, why not):
        a section path must be one continuous open chain — not a closed loop, not branching, not broken."""
        sk = Sketch.from_dict(entry.get("sketch") or {})
        off = np.asarray(entry.get("pos") or [0.0, 0.0], float)
        skip = sk.helper_ids()
        segs = []
        for eid, e in sk.entities.items():
            if e.get("type") != "line" or eid in skip or e.get("construction"):
                continue
            if e.get("p1") not in sk.points or e.get("p2") not in sk.points:
                continue
            a, b = sk.P(e["p1"]) + off, sk.P(e["p2"]) + off
            if np.linalg.norm(b - a) > 1e-9:
                segs.append((a, b))
        if not segs:
            return None, "Draw an open polyline on the sheet over a view, close the sketch, select it, " \
                         "then click Section view."
        a0, b0 = segs.pop(0)
        pts = [a0, b0]
        while segs:
            end = pts[-1]
            j = min(range(len(segs)), key=lambda k: min(np.linalg.norm(segs[k][0] - end),
                                                       np.linalg.norm(segs[k][1] - end)))
            a, b = segs[j]
            da, db = float(np.linalg.norm(a - end)), float(np.linalg.norm(b - end))
            if min(da, db) > 1e-4:
                return None, "That sketch is not one continuous polyline — its lines must all join " \
                             "end to end. Fix the sketch, then click Section view again."
            segs.pop(j)
            pts.append(b if da <= db else a)
        if np.linalg.norm(pts[-1] - pts[0]) <= 1e-4:
            return None, "That sketch is a closed loop — a section path is an open polyline " \
                         "(draw it without closing it back to the start)."
        clean = []
        for i, q in enumerate(pts):                      # drop collinear points along a straight run
            if 0 < i < len(pts) - 1:
                v1, v2 = q - pts[i - 1], pts[i + 1] - q
                if abs(float(v1[0] * v2[1] - v1[1] * v2[0])) <= 1e-9 * np.linalg.norm(v1) * np.linalg.norm(v2) \
                        and float(v1 @ v2) > 0:
                    continue
            clean.append(q)
        if len(clean) < 2:
            return None, "Draw an open polyline on the sheet over a view, close the sketch, select it, " \
                         "then click Section view."
        return clean, None

    # ------------------------------------------------------------------ broken-out section tool
    def start_breakout(self, kind="rect", vid=None, bid=None, contour=None):
        """Start (or, with vid/bid, re-edit) a broken-out section: pick contour points on view A, then the depth
        plane on a linked view B. Nothing is stored until OK."""
        doc = self.doc
        if doc is None:
            return
        if self._bo:
            self._bo_abort()
        self.set_tool("breakout")
        view = doc.view(vid) if vid else None
        bo = doc.breakout(view, bid) if view is not None and bid else None
        st = {"phase": "contour", "view": view["id"] if view else None, "kind": kind, "pts": [],
              "contour": None, "s": None, "viewB": None, "typed": "", "edit": bid if bo else None,
              "dlg": None, "label": None}
        if bo is not None:
            c = bo["contour"]
            st["kind"] = c["kind"]
            if c["kind"] == "circle":
                cen = np.asarray(doc.to_paper(view, c["c"]), float)
                edge = cen + np.array([float(c["r"]) * doc.view_scale(view), 0.0])
                st["pts"] = [cen, edge]
            elif c["kind"] == "rect":
                st["pts"] = [np.asarray(doc.to_paper(view, c["pts"][0]), float),
                             np.asarray(doc.to_paper(view, c["pts"][2]), float)]
            else:
                st["pts"] = [np.asarray(doc.to_paper(view, q), float) for q in c["pts"]]
            st["contour"] = c
            st["s"] = float(bo["depth_ref"]["s"])
        elif contour is not None:                        # (a contour already drawn, e.g. a sheet sketch: depth next)
            st["contour"] = contour
            st["phase"] = "depth"
        self._bo = st
        self._bo_dialog()
        self._bo_hint()
        self.canvas.update()

    def start_breakout_from_sketch(self):
        """Broken-out section from a sketch already drawn on the sheet: take its largest closed contour, find
        the view under it, and go straight to picking the depth on a linked view."""
        doc = self.doc
        if doc is None:
            return
        sid = next((s for s in self.selection if doc.sketch(s)), None)
        if sid is None and len(getattr(doc, "sketches", [])) == 1:
            sid = doc.sketches[0]["id"]
        entry = doc.sketch(sid) if sid else None
        if entry is None:
            QMessageBox.information(self.w, "FreeShape", tr(
                "Draw a closed sketch on the sheet over a view, close it, select it, then click "
                "Broken-out section."))
            return
        sk = Sketch.from_dict(entry.get("sketch") or {})
        plane = K.Plane(np.zeros(3), np.array([1.0, 0, 0]), np.array([0.0, 0, 1.0]))
        try:
            faces = K.sketch_regions(plane, sk.curves())
        except Exception:
            faces = []
        if not faces:
            QMessageBox.information(self.w, "FreeShape", tr(
                "That sketch has no closed contour to cut along — close its outline and try again."))
            return
        from OCP.BRepTools import BRepTools_WireExplorer
        from OCP.TopAbs import TopAbs_WIRE
        from OCP.TopExp import TopExp_Explorer
        face = max(faces, key=lambda f: K.face_info(f).get("area", 0))
        off = np.asarray(entry.get("pos") or [0.0, 0.0], float)
        # the face's outer loop as one ordered ring: chain the edges end to end (their order/orientation in the
        # wire need not be sequential, and a reversed edge would otherwise zigzag the loop into a crossing)
        runs = []
        exp = TopExp_Explorer(face, TopAbs_WIRE)
        if exp.More():
            we = BRepTools_WireExplorer(K._caster("Wire")(exp.Current()))
            while we.More():
                epts = [tuple(np.asarray(q, float)[:2] + off) for q in K.discretize_edge(we.Current())]
                if len(epts) >= 2:
                    runs.append(epts)
                we.Next()
        pts = []
        while runs:
            if not pts:
                pts = list(runs.pop(0))
                continue
            end = np.asarray(pts[-1], float)
            j = min(range(len(runs)),
                    key=lambda i: min(np.linalg.norm(np.asarray(runs[i][0]) - end),
                                      np.linalg.norm(np.asarray(runs[i][-1]) - end)))
            epts = runs.pop(j)
            if np.linalg.norm(np.asarray(epts[-1]) - end) < np.linalg.norm(np.asarray(epts[0]) - end):
                epts = epts[::-1]
            for q in epts:
                if np.linalg.norm(np.asarray(q) - np.asarray(pts[-1])) > 1e-9:
                    pts.append(q)
        if len(pts) > 1 and np.linalg.norm(np.asarray(pts[0]) - np.asarray(pts[-1])) < 1e-9:
            pts.pop()
        if len(pts) < 3:
            QMessageBox.information(self.w, "FreeShape", tr(
                "That sketch has no closed contour to cut along — close its outline and try again."))
            return
        cen = np.mean(pts, axis=0)
        cand = []
        for v in doc.views:
            b = doc.view_box(v)
            if b[0] - 5 <= cen[0] <= b[2] + 5 and b[1] - 5 <= cen[1] <= b[3] + 5:
                cand.append(v)
        if not cand:
            QMessageBox.information(self.w, "FreeShape", tr(
                "Draw the sketch over a view — the section is cut in that view."))
            return
        v = min(cand, key=lambda vv: (lambda b: (b[2] - b[0]) * (b[3] - b[1]))(doc.view_box(vv)))
        # (a rectangle or a circle in the sketch stays a rectangle/circle — only a genuinely freeform loop
        # becomes a spline, whose smoothing would otherwise round a rectangle's corners away)
        simp = []
        for i, q in enumerate(pts):
            prev = np.asarray(pts[i - 1], float)
            cur = np.asarray(q, float)
            nxt = np.asarray(pts[(i + 1) % len(pts)], float)
            v1, v2 = cur - prev, nxt - cur
            if np.linalg.norm(v1) < 1e-12 or np.linalg.norm(v2) < 1e-12 \
                    or abs(float(v1[0] * v2[1] - v1[1] * v2[0])) > 1e-6 * np.linalg.norm(v1) * np.linalg.norm(v2):
                simp.append(q)
        if len(simp) < 3:
            simp = pts
        contour = None
        if len(simp) >= 12:                                # a circle: every point the same distance out
            cen = np.mean(simp, axis=0)
            rs = [float(np.linalg.norm(np.asarray(q, float) - cen)) for q in simp]
            if rs and max(rs) - min(rs) < 0.01 * max(1e-9, float(np.mean(rs))):
                cuv = doc.from_paper(v, cen)
                contour = {"kind": "circle", "c": [float(cuv[0]), float(cuv[1])],
                           "r": float(np.mean(rs)) / doc.view_scale(v)}
        if contour is None and len(simp) == 4:             # a rectangle: four corners, opposite sides parallel
            P = [np.asarray(q, float) for q in simp]
            ds = [DW._unit(P[(i + 1) % 4] - P[i]) for i in range(4)]
            def _par(a, b):
                return abs(float(a[0] * b[1] - a[1] * b[0])) < 1e-3
            if _par(ds[0], ds[2]) and _par(ds[1], ds[3]):
                contour = {"kind": "rect",
                           "pts": [[float(x), float(y)] for x, y in
                                   (doc.from_paper(v, q) for q in simp)]}
        if contour is not None:
            try:
                contour = doc._validate_contour(contour)
            except ValueError:
                contour = None
        if contour is None:
            for step in (1, 2, 3, 5, 8, 13):               # (thinning must not invent a crossing)
                dec = pts[::step]
                if len(dec) < 3:
                    continue
                cand_c = {"kind": "spline",
                          "pts": [[float(x), float(y)] for x, y in (doc.from_paper(v, np.asarray(q, float)) for q in dec)]}
                try:
                    contour = doc._validate_contour(cand_c)
                    break
                except ValueError:
                    continue
        if contour is None:
            QMessageBox.information(self.w, "FreeShape", tr(
                "That sketch's contour crosses itself — double-click the sketch, fix the crossing lines, close "
                "it again, then click Broken-out section."))
            return
        self.start_breakout("spline", vid=v["id"], contour=contour)

    def _bo_dialog(self):
        # (an embedded panel on the canvas, not a top-level dialog: placing a real window here kept drawing
        # Qt's "Unable to set geometry" warning when it resized for its label near a screen edge)
        st = self._bo
        dlg = QFrame(self.canvas)
        dlg.setObjectName("boPanel")
        dlg.setStyleSheet("QFrame#boPanel { background:#f4f6f8; border:1px solid #9aa4b1; border-radius:6px; }")
        dlg.setMinimumWidth(300)
        lay = QVBoxLayout(dlg)
        label = QLabel("")
        label.setWordWrap(True)
        lay.addWidget(label)
        row = QHBoxLayout()
        cancel = QPushButton(tr("Cancel"))
        ok = QPushButton(tr("OK"))
        ok.setDefault(True)
        cancel.clicked.connect(lambda: (self._bo_abort(), self.set_tool("select")))
        ok.clicked.connect(self._bo_ok)
        row.addWidget(cancel)
        row.addWidget(ok)
        lay.addLayout(row)
        st["dlg"], st["label"] = dlg, label
        dlg.move(12, 54)
        dlg.show()
        dlg.raise_()

    def _bo_abort(self):
        st = self._bo
        self._bo = None
        if st and st.get("dlg") is not None:
            st["dlg"].hide()
            st["dlg"].deleteLater()
        self.canvas.update()

    def _bo_hint(self):
        st = self._bo
        if not st:
            return
        doc = self.doc
        if st["phase"] == "contour":
            txt = {"spline": "Click points around the area to cut away on the view (Backspace takes the last "
                             "point); click the first point again, double-click or press Enter to close it, then OK.",
                   "rect": "Click two opposite corners of the rectangle on the view, then OK.",
                   "circle": "Click the centre, then a point on the circle, then OK."}[st["kind"]]
            if st.get("edit"):
                txt += " You are editing an existing section — OK keeps the changes, Cancel leaves it as it was."
        elif st["s"] is None:
            txt = "Now, on a linked view, move to the depth (the line follows the mouse and snaps to corners, " \
                  "edges and centres — or type a distance from the front face and press Enter), click to fix " \
                  "it, then OK."
        else:
            txt = "Depth fixed — OK builds the section, click the linked view again to change it, Esc cancels."
        self.hint = txt
        if st.get("label") is not None:
            st["label"].setText(txt)

    def _bo_click(self, P, x, y):
        st = self._bo
        doc = self.doc
        P = np.asarray(P, float)
        if st["phase"] == "contour":
            if not st["view"]:
                v = self._view_at(P, pad=2)
                if v is None or v.get("type") == "iso":
                    self.flash("Click in a view (not an isometric one) to draw the contour on it.")
                    return
                st["view"] = v["id"]
            if st["kind"] == "spline":
                if len(st["pts"]) >= 3 and np.linalg.norm(P - st["pts"][0]) < 3.0:
                    self._bo_finish_contour()
                    return
                st["pts"].append(P.copy())
            else:
                if len(st["pts"]) >= 2:
                    st["pts"] = []
                st["pts"].append(P.copy())
                if len(st["pts"]) == 2:
                    self._bo_finish_contour()
            self.canvas.update()
            return
        res = self._bo_depth_at(x, y, P)
        if res is None:
            self.flash("Move over a linked view to pick the depth.")
            return
        vB, s = res
        if s is None:
            self.flash("That view looks along the same direction — pick a linked view that shows the depth.")
            return
        vA = doc.view(st["view"])
        rng = doc._depth_range(vA)
        if rng is not None and not (rng[0] + 1e-9 < s < rng[1] - 1e-9):
            self.flash("That depth is outside the part.")
            return
        st["viewB"], st["s"], st["phase"], st["typed"] = vB["id"], float(s), "fixed", ""
        self._bo_hint()
        self.canvas.update()

    def _bo_depth_at(self, x, y, P):
        """On the view under paper point P: (view, depth-plane position s along view A's direction) — snapped to
        a corner / edge / centre under the mouse when there is one. (view, None) if that view looks along A's
        direction (the depth isn't visible there), None off any view."""
        doc = self.doc
        st = self._bo
        vB = self._view_at(P, pad=30)
        if vB is None or vB.get("type") == "iso":
            return None
        vA = doc.view(st["view"])
        if vA is None:
            return None
        _r, _u, dA = doc.axes(vA)
        rB, uB, dB = doc.axes(vB)
        if abs(float(dB @ dA)) > 0.999:
            return (vB, None)
        if x is not None and y is not None:
            snap = self._find_snap(x, y)
            if snap is not None and snap.get("view") == vB["id"]:
                if snap["type"] == "point" and snap.get("p") is not None:
                    return (vB, float(np.asarray(snap["p"], float) @ dA))
                if snap["type"] == "circle" and snap.get("p") is not None:
                    return (vB, float(np.asarray(snap["p"], float) @ dA))
                if snap["type"] == "line" and snap.get("p3"):
                    for e in snap["p3"]:
                        if isinstance(e, dict) and e.get("p") is not None:
                            return (vB, float(np.asarray(e["p"], float) @ dA))
        uv = doc.from_paper(vB, P)
        Q = rB * float(uv[0]) + uB * float(uv[1])
        return (vB, float(Q @ dA))

    def _bo_finish_contour(self):
        st = self._bo
        doc = self.doc
        v = doc.view(st["view"])
        if v is None:
            self.flash("Click in a view first.")
            return False
        pts = st["pts"]
        if st["kind"] == "circle":
            if len(pts) < 2:
                self.flash("Click the centre, then a point on the circle.")
                return False
            c = doc.from_paper(v, pts[0])
            contour = {"kind": "circle", "c": [float(c[0]), float(c[1])],
                       "r": float(np.linalg.norm(np.asarray(pts[1], float) - np.asarray(pts[0], float)))
                       / doc.view_scale(v)}
        elif st["kind"] == "rect":
            if len(pts) < 2:
                self.flash("Click two opposite corners.")
                return False
            a, b = doc.from_paper(v, pts[0]), doc.from_paper(v, pts[1])
            contour = {"kind": "rect", "pts": [[float(a[0]), float(a[1])], [float(b[0]), float(a[1])],
                                               [float(b[0]), float(b[1])], [float(a[0]), float(b[1])]]}
        else:
            if len(pts) < 3:
                self.flash("Keep clicking around the area — the contour needs at least three points.")
                return False
            contour = {"kind": "spline",
                       "pts": [[float(q[0]), float(q[1])] for q in (doc.from_paper(v, p) for p in pts)]}
        try:
            validated = doc._validate_contour(contour)
        except ValueError as ex:
            self.flash(str(ex))
            return False
        st["contour"] = validated
        st["phase"] = "depth"
        st["typed"] = ""
        self._bo_hint()
        self.canvas.update()
        return True

    def _bo_ok(self):
        st = self._bo
        if not st:
            return
        if st["phase"] == "contour":
            self._bo_finish_contour()
            return
        if st["s"] is None:
            self.flash("Pick the depth on a linked view first (or type a distance).")
            return
        doc = self.doc
        v = doc.view(st["view"])
        try:
            if st.get("edit"):
                bo = doc.update_breakout(v, st["edit"], st["contour"], st["s"])
            else:
                bo = doc.add_breakout(v, st["contour"], st["s"])
        except ValueError as ex:
            self.flash(str(ex))
            return
        bid, vid = bo["id"], v["id"]
        dlg = st.get("dlg")
        self._bo = None
        if dlg is not None:
            dlg.hide()
            dlg.deleteLater()
        self.set_tool("select")
        self.selection = [f"{vid}:{bid}"]
        self.hint = "Broken-out section added. Double-click its boundary to change it, Delete to remove it."
        self.canvas.update()

    def _bo_overlay(self, p, z, P):
        st = self._bo
        doc = self.doc
        if st["phase"] == "contour":
            pts = st["pts"]
            if not pts:
                return
            p.setPen(QPen(ACCENT, 1.4 / z))
            p.setBrush(QColor(31, 111, 209, 55))          # (the area that will be cut away, shown while drawing)
            path = QPainterPath()
            path.moveTo(QPointF(pts[0][0], pts[0][1]))
            for q in pts[1:]:
                path.lineTo(QPointF(q[0], q[1]))
            if P is not None:
                path.lineTo(QPointF(P[0], P[1]))
            p.drawPath(path)
            return
        vA = doc.view(st["view"])
        if vA is None:
            return
        if st.get("contour"):                             # (the area being cut, while the depth is picked)
            cpts = [doc.to_paper(vA, q) for q in doc.breakout_uv_points({"contour": st["contour"]})]
            if len(cpts) >= 3:
                path = QPainterPath()
                path.moveTo(QPointF(cpts[0][0], cpts[0][1]))
                for q in cpts[1:]:
                    path.lineTo(QPointF(q[0], q[1]))
                path.closeSubpath()
                p.setBrush(QColor(31, 111, 209, 55))
                p.setPen(QPen(ACCENT, 1.2 / z))
                p.drawPath(path)
                p.setBrush(Qt.NoBrush)
        _r, _u, dA = doc.axes(vA)
        rng = doc._depth_range(vA)
        vB, s = None, None
        if P is not None:
            res = self._bo_depth_at(None, None, np.asarray(P, float))
            if res is not None and res[1] is not None:
                vB, s = res
        if vB is None and st.get("viewB") and st.get("s") is not None:
            vB, s = doc.view(st["viewB"]), st["s"]
        if vB is None or s is None:
            return
        rB, uB, _dB = doc.axes(vB)
        a, b = float(rB @ dA), float(uB @ dA)
        den = a * a + b * b
        if den < 1e-12:
            return
        x0, y0, x1, y1 = doc.view_box(vB)
        corners = [doc.from_paper(vB, (x0, y0)), doc.from_paper(vB, (x1, y0)),
                   doc.from_paper(vB, (x1, y1)), doc.from_paper(vB, (x0, y1))]
        lo = np.min(corners, axis=0)
        hi = np.max(corners, axis=0)
        q0 = np.array([a * s / den, b * s / den])          # the point of the line nearest the uv origin
        dq = np.array([-b, a])
        dq = dq / max(np.linalg.norm(dq), 1e-12)
        tlo, thi = -1e18, 1e18
        for k in (0, 1):
            if abs(dq[k]) < 1e-12:
                if not (lo[k] - 1e-9 <= q0[k] <= hi[k] + 1e-9):
                    return
                continue
            t1 = (lo[k] - q0[k]) / dq[k]
            t2 = (hi[k] - q0[k]) / dq[k]
            tlo, thi = max(tlo, min(t1, t2)), min(thi, max(t1, t2))
        if thi < tlo:
            return
        A = doc.to_paper(vB, q0 + dq * tlo)
        B = doc.to_paper(vB, q0 + dq * thi)
        p.setPen(QPen(ACCENT, 1.6 / z, Qt.DashDotLine))
        p.setBrush(Qt.NoBrush)
        p.drawLine(QPointF(A[0], A[1]), QPointF(B[0], B[1]))
        dist = (rng[1] - s) if rng else 0.0
        txt = st["typed"] + " mm" if st.get("typed") else f"{DW.fmt_value(dist)} mm"
        at = np.asarray(P, float) if P is not None else (np.asarray(A, float) + np.asarray(B, float)) / 2
        draw_text(p, (at[0] + 2, at[1] + 2), txt, 3.5, 0.0, "left", "top", ACCENT)

    def _breakout_at(self, x, y):
        """The "<view>:<breakout>" pseudo-id whose boundary is under the mouse, or None."""
        doc = self.doc
        P = self.canvas.to_paper(x, y)
        tol = 6.0 / self.canvas.z
        for v in reversed(doc.views):
            for bo in reversed(v.get("breakouts") or []):
                for run in doc.breakout_boundary_runs(v, bo):
                    pts = [np.asarray(q, float) for q in run]
                    for a, b in zip(pts, pts[1:]):
                        ab = b - a
                        L2 = float(ab @ ab)
                        t = 0.0 if L2 < 1e-18 else float(np.clip(((P - a) @ ab) / L2, 0, 1))
                        if float(np.linalg.norm(a + ab * t - P)) <= tol:
                            return f"{v['id']}:{bo['id']}"
        return None

    # ------------------------------------------------------------------ overlay (tool feedback)
    def draw_tool_overlay(self, p, canvas):
        doc = self.doc
        z = canvas.z
        P = self._cursor
        if self.tool in ("section", "detail"):
            self._draw_cut_preview(p, z, P)
        if self.tool == "breakout" and self._bo:
            self._bo_overlay(p, z, P)
        if self.tool == "balloon" and self._picks and P is not None:
            a = np.asarray(self._picks[0]["xy"], float)
            p.setPen(QPen(ACCENT, 1.4 / z))
            p.setBrush(Qt.NoBrush)
            p.drawLine(QPointF(*a), QPointF(*P))
            p.drawEllipse(QPointF(*P), 4.5, 4.5)
        if self.tool == "surf":
            if self._snap is not None and self._snap["type"] == "line":
                self._draw_pick(p, self._snap, z, HOVER)
        if self.tool == "axis":
            for pk in self._ax_picks:
                if pk.get("snap") is not None:
                    self._draw_pick(p, pk["snap"], z, ACCENT)
            if self._snap is not None:
                self._draw_pick(p, self._snap, z, HOVER)
        if self.tool == "dim":
            for pk in self._picks:
                self._draw_pick(p, pk, z, ACCENT)
            if self._snap is not None and not (self._picks and self._picks[-1].get("ready")):  # what a click picks
                self._draw_pick(p, self._snap, z, HOVER)
            placing = self._picks and (self._picks[-1].get("ready") or (
                len(self._picks) == 1 and self._picks[0]["type"] in ("line", "circle") and self._snap is None))
            if P is not None and placing:
                a = self._spec(P)
                if a is not None:
                    a["id"] = "__preview"
                    items = []
                    try:
                        doc._dim_items(items, a)
                    except Exception:
                        items = []
                    paint_groups(p, build_groups(items), z, override=QColor(ACCENT))
            if self._sk_picks:
                for pk in self._sk_picks:
                    self._draw_pick(p, pk, z, ACCENT)
                if P is not None:
                    a = self._skdim_annot(self._sk_picks, P)
                    if a is not None:
                        a["id"] = "__preview"
                        items = []
                        try:
                            doc._dim_items(items, a)
                        except Exception:
                            items = []
                        paint_groups(p, build_groups(items), z, override=QColor(ACCENT))
        if P is not None and (self.tool == "place" or (self.tool == "projected" and self._place)):
            gh = self._ghost(P)
            if gh is not None:
                (x0, y0, x1, y1), name = gh
                p.setPen(QPen(ACCENT, 1.4 / z, Qt.DashLine))
                p.setBrush(QColor(31, 111, 209, 22))
                p.drawRect(QRectF(x0, y0, x1 - x0, y1 - y0))
                if name:
                    draw_text(p, ((x0 + x1) / 2, y1 + 2.5), name, 3.0, 0.0, "center", "bottom", ACCENT)
        if self.tool == "note" and P is not None:
            draw_text(p, (P[0] + 2, P[1] - 2), "Note", 3.5, 0.0, "left", "top", QColor(31, 111, 209, 140))

    def _draw_pick(self, p, pk, z, col):
        r = 4.5 / z
        if pk["type"] == "point":
            xy = pk["xy"]
            p.setPen(QPen(col, 2.0 / z))
            p.setBrush(QColor(col.red(), col.green(), col.blue(), 60))
            if pk.get("kind") == "centre":
                p.drawEllipse(QPointF(*xy), r, r)
                p.drawLine(QPointF(xy[0] - r * 1.6, xy[1]), QPointF(xy[0] + r * 1.6, xy[1]))
                p.drawLine(QPointF(xy[0], xy[1] - r * 1.6), QPointF(xy[0], xy[1] + r * 1.6))
            else:
                p.drawRect(QRectF(xy[0] - r, xy[1] - r, 2 * r, 2 * r))
        elif pk["type"] == "line":
            p.setPen(QPen(col, 3.0 / z, Qt.SolidLine, Qt.RoundCap))
            p.drawLine(QPointF(*pk["a"]), QPointF(*pk["b"]))
        elif pk["type"] == "circle":
            p.setPen(QPen(col, 3.0 / z, Qt.SolidLine, Qt.RoundCap))
            p.setBrush(Qt.NoBrush)
            if pk.get("full", True):
                p.drawEllipse(QPointF(*pk["c"]), pk["R"], pk["R"])
            else:
                # an arc: light up only the drawn pieces that lie on it
                v = self.doc.view(pk["view"])
                sd = self.doc.snap_data(v) if v is not None else None
                if sd is not None and len(sd["SA"]):
                    C, R = np.asarray(pk["c"], float), float(pk["R"])
                    tol = 0.02 + 2e-3 * R
                    ok = (np.abs(np.linalg.norm(sd["SA"] - C, axis=1) - R) <= tol) & \
                         (np.abs(np.linalg.norm(sd["SB"] - C, axis=1) - R) <= tol)
                    for a_, b_ in zip(sd["SA"][ok], sd["SB"][ok]):
                        p.drawLine(QPointF(*a_), QPointF(*b_))

    # ------------------------------------------------------------------ export
    def export(self, fmt_=None):
        doc = self.doc
        if doc is None:
            return
        base = (doc.title.get("number") or doc.name).replace(" ", "_")
        if fmt_ is None:
            m = QMenu(self.w)
            m.addAction(icon("dxf", 16), "DXF (AutoCAD)…", lambda: self.export("dxf"))
            m.addAction(icon("pdf", 16), "PDF…", lambda: self.export("pdf"))
            from PySide6.QtGui import QCursor
            m.exec(QCursor.pos())
            return
        if not self.wait_exact():
            return
        if fmt_ == "pdf":
            path, _ = filedlg.getSaveFileName(self.w, "Export PDF", base + ".pdf", "PDF (*.pdf)")
            if not path:
                return
            if not path.lower().endswith(".pdf"):
                path += ".pdf"
            try:
                export_pdf(doc, path, self.canvas.groups())
                self.w.status.showMessage(f"Exported {path}", 5000)
            except Exception as e:
                QMessageBox.critical(self.w, "FreeShape", f"Export failed:\n{e}")
            return
        dlg = QDialog(self.w)
        dlg.setWindowTitle("Export DXF")
        lay = QVBoxLayout(dlg)
        lay.addWidget(QLabel("How should the drawing be sized in the DXF?"))
        c1 = QCheckBox(f"Views at true size (1:1) — everything scaled by {DW.fmt_value(1 / doc.sheet.get('scale', 1))}×")
        c1.setToolTip("Best for working on the geometry in AutoCAD: a 50 mm edge measures 50 mm.\n"
                      "Leave it off to get the sheet exactly as it prints (paper millimetres).")
        sc = float(doc.sheet.get("scale", 1.0))
        c1.setChecked(False)
        c1.setEnabled(abs(sc - 1.0) > 1e-12)
        lay.addWidget(c1)
        info = QLabel("AutoCAD 2010 DXF: real AutoCAD dimensions (grip-edit them, change their style), Arial text, "
                      "and layers VISIBLE, HIDDEN (dashed), CENTER, DIM, NOTE, BORDER, TITLE… Opens in AutoCAD / "
                      "AutoCAD LT, DraftSight, LibreCAD and laser-cutter software.")
        info.setWordWrap(True)
        info.setObjectName("muted")
        lay.addWidget(info)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        if abs(sc - 1.0) > 1e-12 and dlg.exec() != QDialog.Accepted:
            return
        path, _ = filedlg.getSaveFileName(self.w, "Export DXF", base + ".dxf", "DXF (*.dxf)")
        if not path:
            return
        if not path.lower().endswith(".dxf"):
            path += ".dxf"
        try:
            DW.export_dxf(doc, path, full_size=c1.isChecked())
            self.w.status.showMessage(f"Exported {path}", 5000)
        except Exception as e:
            QMessageBox.critical(self.w, "FreeShape", f"Export failed:\n{e}")

    def thumbnail(self):
        doc = self.doc
        if doc is None:
            return None
        return render_sheet_image(doc, groups=self.canvas.groups())
