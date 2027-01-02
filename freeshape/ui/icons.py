"""Toolbar / tree icons drawn with QPainter, so the app needs no image assets."""
from __future__ import annotations

import math
from functools import lru_cache

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap, QPolygonF, QBrush, QFont

INK = QColor("#3b4250")


def set_ink(hex_color):
    """Recolour line work for the current theme (then clear the icon cache)."""
    INK.setNamedColor(hex_color) if hasattr(INK, "setNamedColor") else INK.setRgb(QColor(hex_color).rgb())
    BLUE.setRgb(QColor("#4b95ee" if INK.lightness() > 128 else "#1f6fd1").rgb())   # a brighter accent on dark
    icon.cache_clear()
BLUE = QColor("#1f6fd1")       # the one accent: what a tool makes or changes, the points you click
GREEN = QColor("#2e9e44")
RED = QColor("#d93025")


def _pen(c=INK, w=1.7, style=Qt.SolidLine):
    p = QPen(c, w, style)
    p.setCapStyle(Qt.RoundCap)
    p.setJoinStyle(Qt.RoundJoin)
    return p


def _arrow(p, x1, y1, x2, y2, c=BLUE, w=1.8):
    p.setPen(_pen(c, w))
    p.drawLine(QPointF(x1, y1), QPointF(x2, y2))
    a = math.atan2(y2 - y1, x2 - x1)
    s = 4.5
    pts = [QPointF(x2, y2), QPointF(x2 - s * math.cos(a - 0.5), y2 - s * math.sin(a - 0.5)),
           QPointF(x2 - s * math.cos(a + 0.5), y2 - s * math.sin(a + 0.5))]
    p.setBrush(c)
    p.setPen(Qt.NoPen)
    p.drawPolygon(QPolygonF(pts))


def _dot(p, x, y, c=BLUE, r=2.4):
    p.setPen(Qt.NoPen)
    p.setBrush(c)
    p.drawEllipse(QPointF(x, y), r, r)


def _text(p, s, c=INK, size=12, bold=True, rect=QRectF(0, 0, 32, 32)):
    f = QFont()
    f.setPixelSize(size)
    f.setBold(bold)
    p.setFont(f)
    p.setPen(c)
    p.drawText(rect, Qt.AlignCenter, s)


# ---------------------------------------------------------------------- isometric solids
# The house style: solids in true isometric (30°), pale neutral faces lit from above, and blue only on what the
# tool makes or changes (the face pushed, the rounded edge, the copies). Sketch tools stay flat, with the points
# you click in blue.
_C30 = math.cos(math.pi / 6)


def _dark() -> bool:
    return INK.lightness() > 128          # light ink = dark theme


def _tones(kind="grey"):
    """(top, left, right, edge) colours for a solid's faces: 'grey' for what's there, 'blue' for what the tool
    makes or changes."""
    if kind == "blue":
        if _dark():
            return QColor("#5b93d9"), QColor("#4479bd"), QColor("#33639f"), QColor("#a9cff8")
        return QColor("#d6e7fc"), QColor("#a9c9f1"), QColor("#82ade4"), BLUE
    if _dark():
        return QColor("#6f7a8b"), QColor("#586272"), QColor("#474f5d"), INK
    return QColor("#f1f3f6"), QColor("#d0d6df"), QColor("#adb7c5"), INK


class _Iso:
    """Model (x, y, z) → icon (u, v): x runs down to the right, y down to the left, z up; (0, 0, 0) lands on
    (ox, oy). s scales."""

    def __init__(self, ox, oy, s=1.0):
        self.ox, self.oy, self.s = ox, oy, s

    def __call__(self, x, y, z=0.0):
        return QPointF(self.ox + (x - y) * _C30 * self.s, self.oy + ((x + y) * 0.5 - z) * self.s)

    def poly(self, pts):
        return QPolygonF([self(*q) for q in pts])


def _face(p, iso, pts, fill, edge, w=1.15):
    p.setPen(_pen(edge, w))
    p.setBrush(fill)
    p.drawPolygon(iso.poly(pts))


def _iso_block(p, iso, x0, y0, z0, X, Y, Z, kind="grey", blue=(), alpha=255):
    """A box from (x0, y0, z0) of size X × Y × Z showing its top, left (+y) and right (+x) faces; any face named
    in `blue` is drawn in the blue tones."""
    g, b = _tones(kind), _tones("blue")
    x1, y1, z1 = x0 + X, y0 + Y, z0 + Z
    edge = g[3]

    def tone(c):
        c = QColor(c)
        c.setAlpha(alpha)
        return c
    _face(p, iso, [(x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)], tone((b if "left" in blue else g)[1]), edge)
    _face(p, iso, [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)], tone((b if "right" in blue else g)[2]), edge)
    _face(p, iso, [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], tone((b if "top" in blue else g)[0]), edge)


def _iso_fit(lo, hi, size=26.0, cx=16.0, cy=16.0):
    """An _Iso that fits the box lo..hi (model corners) to `size` icon units, centred on (cx, cy), so every solid
    icon fills the same area."""
    probe = _Iso(0, 0)
    pts = [probe(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
    us, vs = [q.x() for q in pts], [q.y() for q in pts]
    s = size / max(max(us) - min(us), max(vs) - min(vs))
    return _Iso(cx - s * (min(us) + max(us)) / 2, cy - s * (min(vs) + max(vs)) / 2, s)


def _tube_end(p, iso, x, y0, z0, Y, Z, wall=1.4):
    """The open end of a tube on the face at x (its +x end): the hollow, dark."""
    c = QColor(INK)
    c.setAlpha(150)
    _face(p, iso, [(x, y0 + wall, z0 + wall), (x, y0 + Y - wall, z0 + wall), (x, y0 + Y - wall, z0 + Z - wall),
                   (x, y0 + wall, z0 + Z - wall)], c, _tones()[3], 0.8)


def _cube(p, cx, cy, s, kind="grey", blue=()):
    """A cube of side s centred on (cx, cy): 1.73 s wide, 2 s tall."""
    _iso_block(p, _Iso(cx, cy), 0, 0, 0, s, s, s, kind, blue)


def _ring(R, t0, t1, z, cx=0.0, cy=0.0, n=16):
    """Points round a horizontal circle (model units), from angle t0 to t1 in degrees."""
    return [(cx + R * math.cos(math.radians(t0 + (t1 - t0) * k / n)),
             cy + R * math.sin(math.radians(t0 + (t1 - t0) * k / n)), z) for k in range(n + 1)]


def _ring_x(R, t0, t1, x, cy=0.0, cz=0.0, n=16):
    """Points round a circle across the x axis (for a rod lying along x)."""
    return [(x, cy + R * math.cos(math.radians(t0 + (t1 - t0) * k / n)),
             cz + R * math.sin(math.radians(t0 + (t1 - t0) * k / n))) for k in range(n + 1)]


def _cyl(p, iso, cx, cy, z0, R, H, kind="grey", top=None):
    """An upright cylinder: its near side, then its top (top='blue' for a blue top)."""
    t = _tones(kind)
    _face(p, iso, _ring(R, -45, 135, z0 + H, cx, cy) + _ring(R, -45, 135, z0, cx, cy)[::-1], t[1], t[3])
    _face(p, iso, _ring(R, 0, 360, z0 + H, cx, cy, 32), _tones(top or kind)[0], t[3])


def _rod(p, iso, x0, x1, R, cy=0.0, cz=0.0, kind="grey"):
    """A cylinder lying along x from x0 to x1: its near side and its near (+x) end."""
    t = _tones(kind)
    _face(p, iso, _ring_x(R, -45, 135, x0, cy, cz) + _ring_x(R, -45, 135, x1, cy, cz)[::-1], t[0], t[3])
    _face(p, iso, _ring_x(R, 0, 360, x1, cy, cz, 32), t[2], t[3])


def _ghost_block(p, iso, x0, y0, z0, X, Y, Z):
    """The visible edges of a box, dashed: where something was."""
    x1, y1, z1 = x0 + X, y0 + Y, z0 + Z
    p.setPen(_pen(INK, 1.0, Qt.DashLine))
    p.setBrush(Qt.NoBrush)
    for f in ([(x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1)],
              [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)],
              [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]):
        p.drawPolygon(iso.poly(f))


def _result_bands():
    """A simulation result's colours, low to high: pale to deep blue (on a dark theme: slate to bright blue)."""
    if _dark():
        return [QColor(c) for c in ("#5d6f88", "#4f7fbf", "#5d9ef0", "#a6d0ff")]
    return [QColor(c) for c in ("#eef3fa", "#b4d0f4", "#6ea2e6", "#1f63c4")]


def _banded_bracket(p, iso, L, T, Y, H):
    """An L-bracket (base L long, upright H tall, both T thick, Y deep) coloured in four result bands, highest at
    the inside corner."""
    cs = _result_bands()

    def fill(pts, c, side="top"):
        c = QColor(c).darker({"top": 100, "left": 112, "right": 126}[side])
        p.setPen(c)
        p.setBrush(c)
        p.drawPolygon(iso.poly(pts))
    zs = [T + (H - T) * k / 4 for k in range(5)]
    xs = [T + (L - T) * k / 4 for k in range(5)]
    for k in range(4):
        c = cs[3 - k]
        fill([(0, Y, zs[k]), (T, Y, zs[k]), (T, Y, zs[k + 1]), (0, Y, zs[k + 1])], c, "left")      # upright
        fill([(T, 0, zs[k]), (T, Y, zs[k]), (T, Y, zs[k + 1]), (T, 0, zs[k + 1])], c, "right")
        fill([(xs[k], Y, 0), (xs[k + 1], Y, 0), (xs[k + 1], Y, T), (xs[k], Y, T)], c, "left")      # base
        fill([(xs[k], 0, T), (xs[k + 1], 0, T), (xs[k + 1], Y, T), (xs[k], Y, T)], c)
    fill([(0, 0, H), (T, 0, H), (T, Y, H), (0, Y, H)], cs[0])
    fill([(0, Y, 0), (T, Y, 0), (T, Y, T), (0, Y, T)], cs[3], "left")
    fill([(L, 0, 0), (L, Y, 0), (L, Y, T), (L, 0, T)], cs[0], "right")
    p.setPen(_pen(_tones()[3], 1.15))
    p.setBrush(Qt.NoBrush)
    for f in ([(0, Y, 0), (L, Y, 0), (L, Y, T), (T, Y, T), (T, Y, H), (0, Y, H)],
              [(L, 0, 0), (L, Y, 0), (L, Y, T), (L, 0, T)], [(T, 0, T), (L, 0, T), (L, Y, T), (T, Y, T)],
              [(T, 0, T), (T, Y, T), (T, Y, H), (T, 0, H)], [(0, 0, H), (T, 0, H), (T, Y, H), (0, Y, H)]):
        p.drawPolygon(iso.poly(f))


def _open_box(p, iso, X, Y, Z, t, outer="grey", inner="blue"):
    """A box hollowed out through its top, wall thickness t."""
    g, b = _tones(outer), _tones(inner)
    _face(p, iso, [(0, Y, 0), (X, Y, 0), (X, Y, Z), (0, Y, Z)], g[1], g[3])
    _face(p, iso, [(X, 0, 0), (X, Y, 0), (X, Y, Z), (X, 0, Z)], g[2], g[3])
    _face(p, iso, [(0, 0, Z), (X, 0, Z), (X, Y, Z), (0, Y, Z)], g[0], g[3])
    hole = iso.poly([(t, t, Z), (X - t, t, Z), (X - t, Y - t, Z), (t, Y - t, Z)])
    p.save()
    clip = QPainterPath()
    clip.addPolygon(hole)
    p.setClipPath(clip)
    _face(p, iso, [(t, t, Z), (t, Y - t, Z), (t, Y - t, t), (t, t, t)], b[2], b[3], 1.0)
    _face(p, iso, [(t, t, Z), (X - t, t, Z), (X - t, t, t), (t, t, t)], b[1], b[3], 1.0)
    _face(p, iso, [(t, t, t), (X - t, t, t), (X - t, Y - t, t), (t, Y - t, t)], b[0], b[3], 1.0)
    p.restore()
    p.setPen(_pen(g[3], 1.15))
    p.setBrush(Qt.NoBrush)
    p.drawPolygon(hole)


def _translucent(c, a):
    c = QColor(c)
    c.setAlpha(a)
    return c


def _paper():
    """A page's colour: white, or a dark grey in the dark theme."""
    return QColor("#3b4049") if _dark() else QColor("#ffffff")


def _doc(p, x, y, w, h, fold=5.0):
    """A page with a folded corner."""
    p.setPen(_pen(INK, 1.4))
    p.setBrush(_paper())
    p.drawPolygon(QPolygonF([QPointF(x, y), QPointF(x + w - fold, y), QPointF(x + w, y + fold), QPointF(x + w, y + h),
                             QPointF(x, y + h)]))
    p.setPen(_pen(INK, 1.0))
    p.setBrush(Qt.NoBrush)
    p.drawPolyline(QPolygonF([QPointF(x + w - fold, y), QPointF(x + w - fold, y + fold), QPointF(x + w, y + fold)]))


def _sheet(p, x, y, w, h):
    """A plain sheet (a drawing, a table)."""
    p.setPen(_pen(INK, 1.4))
    p.setBrush(_paper())
    p.drawRect(QRectF(x, y, w, h))
    p.setBrush(Qt.NoBrush)


def _badge(p, s, rect, c):
    p.setPen(Qt.NoPen)
    p.setBrush(c)
    p.drawRoundedRect(rect, 2, 2)
    _text(p, s, QColor("white"), 8, True, rect)


def _plus(p, x, y, r=4.5, c=BLUE, w=2.4):
    p.setPen(_pen(c, w))
    p.drawLine(QPointF(x - r, y), QPointF(x + r, y))
    p.drawLine(QPointF(x, y - r), QPointF(x, y + r))


def _cross(p, x, y, r=4.0, c=RED, w=2.4):
    p.setPen(_pen(c, w))
    p.drawLine(QPointF(x - r, y - r), QPointF(x + r, y + r))
    p.drawLine(QPointF(x + r, y - r), QPointF(x - r, y + r))


def _ring_pt(p, x, y, r=2.7):
    """A special point (a midpoint, a tangency, a control point): a blue ring."""
    p.setPen(_pen(BLUE, 1.6))
    p.setBrush(_paper())
    p.drawEllipse(QPointF(x, y), r, r)
    p.setBrush(Qt.NoBrush)


def _iarrow(p, iso, a, b, c=BLUE, w=1.6):
    pa, pb = iso(*a), iso(*b)
    _arrow(p, pa.x(), pa.y(), pb.x(), pb.y(), c, w)


def _polyarrow(p, pts, c=BLUE, w=1.6):
    """A curved arrow along icon points, its head at the last one."""
    p.setPen(_pen(c, w))
    p.setBrush(Qt.NoBrush)
    p.drawPolyline(QPolygonF(pts[:-1]))
    _arrow(p, pts[-2].x(), pts[-2].y(), pts[-1].x(), pts[-1].y(), c, w)


def _iso_edge_cut(p, iso, X, Y, Z, r, round_=True):
    """A box with the edge between its top and right faces rounded (fillet) or bevelled (chamfer): the new
    surface blue, the profile showing on the left face."""
    g, b = _tones(), _tones("blue")
    n = 10 if round_ else 1
    arc = [(X - r + r * math.cos(math.pi / 2 * k / n), Z - r + r * math.sin(math.pi / 2 * k / n)) for k in range(n + 1)]
    _face(p, iso, [(X, 0, 0), (X, Y, 0), (X, Y, Z - r), (X, 0, Z - r)], g[2], g[3])
    _face(p, iso, [(x, 0, z) for x, z in arc] + [(x, Y, z) for x, z in reversed(arc)], b[2], b[3])
    _face(p, iso, [(0, 0, Z), (X - r, 0, Z), (X - r, Y, Z), (0, Y, Z)], g[0], g[3])
    _face(p, iso, [(0, Y, 0), (X, Y, 0)] + [(x, Y, z) for x, z in arc] + [(0, Y, Z)], g[1], g[3])


def _pencil(p, tip, angle=-50, length=17, w=5.6):
    """A plain pencil in the solid's grey tones, its point at `tip`, leaning up to the right."""
    g = _tones()
    p.save()
    p.translate(tip)
    p.rotate(angle)
    h = w / 2
    p.setPen(_pen(INK, 1.2))
    p.setBrush(g[1])
    p.drawPolygon(QPolygonF([QPointF(5.5, -h), QPointF(length, -h), QPointF(length, h), QPointF(5.5, h)]))
    p.setPen(_pen(INK, 0.9))
    p.drawLine(QPointF(5.5, 0), QPointF(length, 0))                    # the facet down the body
    p.setPen(_pen(INK, 1.2))
    p.setBrush(g[0])
    p.drawPolygon(QPolygonF([QPointF(5.5, -h), QPointF(0, 0), QPointF(5.5, h)]))
    p.setBrush(INK)
    p.setPen(Qt.NoPen)
    p.drawPolygon(QPolygonF([QPointF(2, -h * 2 / 5.5), QPointF(0, 0), QPointF(2, h * 2 / 5.5)]))
    p.restore()


def draw(name: str, p: QPainter):
    p.setBrush(Qt.NoBrush)
    if name.startswith("plugin:"):
        name = "plugin"
    if name == "undo" or name == "redo":
        if name == "redo":
            p.translate(32, 0)
            p.scale(-1, 1)
        # a hooked arrow, as in most apps: from the lower right, up and round, pointing back to the left
        path = QPainterPath()
        path.moveTo(12, 24)
        path.lineTo(19, 24)
        path.cubicTo(24.5, 24, 27, 20.5, 27, 16.75)
        path.cubicTo(27, 13, 24.5, 9.5, 19, 9.5)
        path.lineTo(10, 9.5)
        p.setPen(_pen(INK, 2.2))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        p.setBrush(INK)
        p.setPen(_pen(INK, 1.0))
        p.drawPolygon(QPolygonF([QPointF(4, 9.5), QPointF(11, 4.5), QPointF(11, 14.5)]))
    elif name == "sketch":
        # a sketch plane in isometric with a closed profile drawn on it (its vertices blue), and the pencil
        iso = _Iso(13, 12)
        g = _tones()
        _face(p, iso, [(0, 0, 0), (18, 0, 0), (18, 18, 0), (0, 18, 0)], g[0], g[3], 1.1)
        prof = [(3, 4), (10, 4)] + [(10 + 5 * math.sin(math.pi * k / 12), 9 - 5 * math.cos(math.pi * k / 12))
                                    for k in range(1, 12)] + [(10, 14), (3, 14)]
        p.setPen(_pen(INK, 1.7))
        p.setBrush(Qt.NoBrush)
        p.drawPolygon(iso.poly([(x, y, 0) for x, y in prof]))
        for q in ((3, 4), (10, 4), (10, 14), (3, 14)):
            pt = iso(*q)
            _dot(p, pt.x(), pt.y(), BLUE, 1.9)
        _pencil(p, iso(15, 9))
    elif name == "extrude":
        # a block pushed up from its profile: the pushed face blue
        iso = _Iso(16, 16)
        _iso_block(p, iso, 0, 0, 0, 13, 13, 7, blue=("top",))
        _arrow(p, 16, 14.5, 16, 2.5, BLUE, 1.8)
    elif name == "revolve":
        # a cylinder with the front quarter not yet swept: the two profile faces blue, the axis dashed
        iso = _Iso(16, 19.5)
        g, b = _tones(), _tones("blue")
        R, H = 10, 10

        def ring(t0, t1, z, n=12):
            return [(R * math.cos(math.radians(t0 + (t1 - t0) * k / n)), R * math.sin(math.radians(t0 + (t1 - t0) * k / n)), z)
                    for k in range(n + 1)]
        _face(p, iso, ring(-45, 0, H, 4) + ring(-45, 0, 0, 4)[::-1], g[2], g[3])
        _face(p, iso, ring(90, 135, H, 4) + ring(90, 135, 0, 4)[::-1], g[1], g[3])
        _face(p, iso, [(0, 0, 0), (0, R, 0), (0, R, H), (0, 0, H)], b[2], b[3])
        _face(p, iso, [(0, 0, 0), (R, 0, 0), (R, 0, H), (0, 0, H)], b[1], b[3])
        _face(p, iso, [(0, 0, H)] + ring(90, 360, H, 30), g[0], g[3])
        p.setPen(_pen(INK, 1.2, Qt.DashLine))
        p.drawLine(iso(0, 0, -4), iso(0, 0, H + 5.5))
    elif name == "fillet":
        _iso_edge_cut(p, _Iso(17.7, 14.5), 12, 16, 11, 7, round_=True)
    elif name == "chamfer":
        _iso_edge_cut(p, _Iso(17.7, 14.5), 12, 16, 11, 6, round_=False)
    elif name == "shell":
        # a block hollowed out through its top: the new inside walls blue
        _open_box(p, _Iso(16, 14), 15, 15, 10, 2.2)
    # ----- part studio: solids, in isometric
    elif name == "delete_face":
        iso = _iso_fit((0, 0, 0), (14, 14, 9))
        _iso_block(p, iso, 0, 0, 0, 14, 14, 9)
        p.setPen(_pen(RED, 1.3, Qt.DashLine))
        p.setBrush(QColor(217, 48, 37, 55))
        p.drawPolygon(iso.poly([(0, 0, 9), (14, 0, 9), (14, 14, 9), (0, 14, 9)]))
        c = iso(7, 7, 9)
        _cross(p, c.x(), c.y(), 3.2, RED, 2.2)
    elif name == "move_face":
        iso = _iso_fit((0, 0, 0), (19, 13, 10))
        _iso_block(p, iso, 0, 0, 0, 12, 13, 10)
        p.setPen(_pen(BLUE, 1.0, Qt.DashLine))
        for y, z in ((0, 10), (13, 10), (13, 0)):
            p.drawLine(iso(12, y, z), iso(19, y, z))
        _face(p, iso, [(19, 0, 0), (19, 13, 0), (19, 13, 10), (19, 0, 10)], _translucent(_tones("blue")[2], 215), BLUE, 1.3)
        _iarrow(p, iso, (12.5, 6.5, 5), (18, 6.5, 5), BLUE, 1.5)
    elif name == "offset_surface":
        iso = _iso_fit((0, 0, 0), (14, 14, 14))
        _iso_block(p, iso, 0, 0, 0, 14, 14, 7)
        p.setPen(_pen(BLUE, 1.0, Qt.DashLine))
        for x, y in ((14, 0), (14, 14), (0, 14)):
            p.drawLine(iso(x, y, 7), iso(x, y, 13))
        _face(p, iso, [(0, 0, 13), (14, 0, 13), (14, 14, 13), (0, 14, 13)], _translucent(_tones("blue")[0], 225), BLUE, 1.3)
    elif name == "hole":
        # a block with a bore in its top: the bore's wall blue
        iso = _iso_fit((0, 0, 0), (15, 15, 9))
        _iso_block(p, iso, 0, 0, 0, 15, 15, 9)
        b = _tones("blue")
        rim = iso.poly(_ring(4.4, 0, 360, 9, 7.5, 7.5, 32))
        p.save()
        clip = QPainterPath()
        clip.addPolygon(rim)
        p.setClipPath(clip)
        p.setPen(Qt.NoPen)
        p.setBrush(b[2])
        p.drawPolygon(rim)
        _face(p, iso, _ring(4.4, 135, 315, 9, 7.5, 7.5) + _ring(4.4, 135, 315, 4, 7.5, 7.5)[::-1], b[1], b[3], 1.0)
        p.restore()
        p.setPen(_pen(INK, 1.2))
        p.setBrush(Qt.NoBrush)
        p.drawPolygon(rim)
    elif name == "thread":
        # a shank with the thread wound round its near side in blue
        iso = _iso_fit((-6, -6, 0), (6, 6, 22))
        _cyl(p, iso, 0, 0, 0, 6, 22)
        p.setPen(_pen(BLUE, 1.5))
        p.setBrush(Qt.NoBrush)
        for k in range(5):
            z0 = 2.5 + k * 3.6
            p.drawPolyline(iso.poly([(6 * math.cos(math.radians(t)), 6 * math.sin(math.radians(t)), z0 + 3.6 * (t + 45) / 360)
                                     for t in range(-45, 136, 10)]))
    elif name == "plane":
        # a new plane (blue) set off above a reference plane (dashed)
        iso = _Iso(16, 7.5)
        p.setPen(_pen(INK, 1.1, Qt.DashLine))
        p.setBrush(Qt.NoBrush)
        p.drawPolygon(iso.poly([(0, 0, -9), (15, 0, -9), (15, 15, -9), (0, 15, -9)]))
        _face(p, iso, [(0, 0, 0), (15, 0, 0), (15, 15, 0), (0, 15, 0)], _translucent(_tones("blue")[0], 225), BLUE, 1.4)
        _arrow(p, 16, 20.5, 16, 12, BLUE, 1.5)
    elif name == "mirror":
        # a block, the mirror plane, and its blue mirror image beyond
        iso = _Iso(12, 12.5)
        _iso_block(p, iso, 0, 2, 0, 5, 5, 8)
        _face(p, iso, [(8.5, -3, -2), (8.5, 12, -2), (8.5, 12, 12), (8.5, -3, 12)], _translucent(_tones("blue")[0], 140),
              BLUE, 1.2)
        _iso_block(p, iso, 12, 2, 0, 5, 5, 8, kind="blue")
    elif name == "linear_pattern":
        # the first block and two blue copies along the direction
        iso = _Iso(10.5, 11.5)
        _iso_block(p, iso, 0, 0, 0, 5, 5, 7)
        _iso_block(p, iso, 8.5, 0, 0, 5, 5, 7, kind="blue")
        _iso_block(p, iso, 17, 0, 0, 5, 5, 7, kind="blue")
        _iarrow(p, iso, (0, 9.5, 0), (22, 9.5, 0), BLUE, 1.5)
    elif name == "circular_pattern":
        # posts round a circle: the first grey, its copies blue
        iso = _iso_fit((-12, -12, 0), (12, 12, 3.5))
        p.setPen(_pen(INK, 1.0, Qt.DashLine))
        p.setBrush(Qt.NoBrush)
        p.drawPolygon(iso.poly(_ring(9.5, 0, 360, 0, n=40)))
        c = iso(0, 0, 0)
        _dot(p, c.x(), c.y(), INK, 1.5)
        spots = [(9.5 * math.cos(math.radians(a)), 9.5 * math.sin(math.radians(a)), i)
                 for i, a in enumerate(range(225, 225 + 360, 60))]
        for x, y, i in sorted(spots, key=lambda s: s[0] + s[1]):
            _cyl(p, iso, x, y, 0, 2.0, 3.5, "grey" if i == 0 else "blue")
    elif name == "curve_pattern":
        # blocks along a curve: the first grey, its copies blue
        iso = _iso_fit((-2, -2, 0), (21, 21, 5))
        ctrl = ((0, 19), (0, 3), (3, 0), (19, 0))

        def bez(t):
            u = 1 - t
            return tuple(u ** 3 * ctrl[0][i] + 3 * u * u * t * ctrl[1][i] + 3 * u * t * t * ctrl[2][i] + t ** 3 * ctrl[3][i]
                         for i in (0, 1))
        p.setPen(_pen(INK, 1.2))
        p.setBrush(Qt.NoBrush)
        p.drawPolyline(iso.poly([bez(k / 24) + (0,) for k in range(25)]))
        spots = [bez(t) + (i,) for i, t in enumerate((0.0, 0.36, 0.64, 1.0))]
        for x, y, i in sorted(spots, key=lambda s: s[0] + s[1]):
            _iso_block(p, iso, x - 2, y - 2, 0, 4, 4, 5, "grey" if i == 0 else "blue")
    elif name == "point_pattern":
        # blocks set on scattered sketch points: the first grey, its copies blue
        iso = _iso_fit((0, 0, 0), (19, 19, 5))
        p.setPen(_pen(INK, 1.0, Qt.DashLine))
        p.setBrush(Qt.NoBrush)
        p.drawPolygon(iso.poly([(0, 0, 0), (19, 0, 0), (19, 19, 0), (0, 19, 0)]))
        for x, y, i in sorted(((1.5, 1.5, 0), (12.5, 2.5, 1), (2.5, 12.5, 2), (12, 11.5, 3)), key=lambda s: s[0] + s[1]):
            _iso_block(p, iso, x, y, 0, 5, 5, 6, "grey" if i == 0 else "blue")
    elif name == "boolean":
        iso = _iso_fit((0, 0, 0), (17, 17, 13))
        _iso_block(p, iso, 0, 0, 0, 11, 11, 8)
        _iso_block(p, iso, 6, 6, 5, 11, 11, 8, kind="blue")
    elif name in ("import", "export"):
        _doc(p, 3, 3, 18, 26)
        if name == "import":
            _arrow(p, 30, 16, 12, 16, BLUE, 2.0)
        else:
            _arrow(p, 11, 16, 30, 16, BLUE, 2.0)
    elif name == "section":
        # the block cut by a plane: the cut face blue
        iso = _iso_fit((0, -3, -2), (16, 17, 14))
        _face(p, iso, [(8, -3, -2), (8, 17, -2), (8, 17, 14), (8, -3, 14)], _translucent(_tones("blue")[0], 130), BLUE, 1.2)
        _iso_block(p, iso, 0, 0, 0, 8, 14, 11, blue=("right",))
    elif name == "sweep":
        # a profile (ring) swept along a path (dashed): the swept body blue
        path = QPainterPath()
        path.moveTo(7, 26)
        path.cubicTo(7, 12, 14, 7, 27, 7)
        b = _tones("blue")
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(b[3], 9, Qt.SolidLine, Qt.FlatCap))
        p.drawPath(path)
        p.setPen(QPen(b[1], 6.4, Qt.SolidLine, Qt.FlatCap))
        p.drawPath(path)
        p.setPen(_pen(INK, 1.0, Qt.DashLine))
        p.drawPath(path)
        p.setPen(_pen(b[3], 1.2))
        p.setBrush(b[2])
        p.drawEllipse(QPointF(27, 7), 2.0, 4.5)
        p.setPen(_pen(INK, 1.5))
        p.setBrush(_tones()[0])
        p.drawEllipse(QPointF(7, 26), 4.5, 2.0)
    elif name == "loft":
        # a body (blue) blended from a square up to a circle
        iso = _iso_fit((-7, -7, 0), (7, 7, 15))
        g, b = _tones(), _tones("blue")
        _face(p, iso, [(-7, 7, 0), (7, 7, 0), (7, -7, 0)] + _ring(4.5, -45, 135, 15), b[1], b[3])
        p.setPen(_pen(b[3], 0.9))
        p.drawLine(iso(7, 7, 0), iso(*_ring(4.5, 45, 45, 15, n=1)[0]))
        p.setPen(_pen(INK, 1.0, Qt.DashLine))
        p.setBrush(Qt.NoBrush)
        p.drawPolyline(iso.poly([(-7, 7, 0), (-7, -7, 0), (7, -7, 0)]))
        p.setPen(_pen(INK, 1.5))
        p.drawPolyline(iso.poly([(-7, 7, 0), (7, 7, 0), (7, -7, 0)]))
        _face(p, iso, _ring(4.5, 0, 360, 15, n=32), g[0], INK, 1.5)
    elif name == "draft":
        # a block whose sides lean in (blue), the dashed upright showing the angle
        iso = _iso_fit((0, 0, 0), (16, 16, 11))
        g, b = _tones(), _tones("blue")
        _face(p, iso, [(0, 16, 0), (16, 16, 0), (13, 13, 11), (3, 13, 11)], b[1], b[3])
        _face(p, iso, [(16, 0, 0), (16, 16, 0), (13, 13, 11), (13, 3, 11)], b[2], b[3])
        _face(p, iso, [(3, 3, 11), (13, 3, 11), (13, 13, 11), (3, 13, 11)], g[0], g[3])
        p.setPen(_pen(INK, 1.1, Qt.DashLine))
        p.drawLine(iso(16, 16, 0), iso(16, 16, 11))
    elif name == "split":
        # a block parted by a plane into two
        iso = _iso_fit((-3, -3, 0), (17, 17, 17))
        _iso_block(p, iso, 0, 0, 0, 14, 14, 6)
        _face(p, iso, [(-3, -3, 8.5), (17, -3, 8.5), (17, 17, 8.5), (-3, 17, 8.5)], _translucent(_tones("blue")[0], 170),
              BLUE, 1.2)
        _iso_block(p, iso, 0, 0, 11, 14, 14, 6)
    elif name == "move":
        # a block moved (blue) from where it was (dashed)
        iso = _iso_fit((0, -1, 0), (18, 9, 14))
        _ghost_block(p, iso, 0, 0, 0, 8, 8, 8)
        _iarrow(p, iso, (4, 4, 4), (9.5, 4, 8.5), BLUE, 1.6)
        _iso_block(p, iso, 10, 0, 6, 8, 8, 8, kind="blue")
    elif name == "thicken":
        # a surface given thickness: the new sides blue
        iso = _iso_fit((0, 0, 0), (17, 17, 13))
        _iso_block(p, iso, 0, 0, 0, 17, 17, 4, blue=("left", "right"))
        _iarrow(p, iso, (8.5, 8.5, 4), (8.5, 8.5, 13), BLUE, 1.7)
    elif name == "enclose":
        # a solid (blue, see-through) closing round a part
        iso = _iso_fit((0, 0, 0), (16, 16, 13))
        _cyl(p, iso, 8, 8, 0, 4.5, 10)
        _iso_block(p, iso, 0, 0, 0, 16, 16, 13, kind="blue", alpha=95)
    elif name == "bounding_box":
        # a part inside its dashed box
        iso = _iso_fit((0, 0, 0), (16, 16, 13))
        _cyl(p, iso, 8, 8, 0, 4.5, 10)
        p.setPen(_pen(BLUE, 1.1, Qt.DashLine))
        p.setBrush(Qt.NoBrush)
        for a, b in (((0, 0, 0), (16, 0, 0)), ((0, 0, 0), (0, 16, 0)), ((0, 0, 0), (0, 0, 13)),
                     ((16, 0, 0), (16, 16, 0)), ((16, 0, 0), (16, 0, 13)), ((0, 16, 0), (16, 16, 0)),
                     ((0, 16, 0), (0, 16, 13)), ((16, 16, 0), (16, 16, 13)), ((0, 0, 13), (16, 0, 13)),
                     ((0, 0, 13), (0, 16, 13)), ((16, 0, 13), (16, 16, 13)), ((0, 16, 13), (16, 16, 13))):
            p.drawLine(iso(*a), iso(*b))
    elif name == "fill":
        # a patch (blue) filling a loop of edges
        path = QPainterPath(QPointF(5, 20))
        path.cubicTo(QPointF(8, 6), QPointF(24, 4), QPointF(27, 14))
        path.cubicTo(QPointF(29, 24), QPointF(12, 30), QPointF(5, 20))
        p.setPen(Qt.NoPen)
        p.setBrush(_tones("blue")[0])
        p.drawPath(path)
        p.setPen(_pen(BLUE, 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawArc(QRectF(8, 10, 18, 10), 20 * 16, 140 * 16)
        p.setPen(_pen(INK, 1.9))
        p.drawPath(path)
    elif name == "constrained_surface":
        # a surface (blue) drawn through scattered points
        path = QPainterPath(QPointF(3, 22))
        path.cubicTo(QPointF(10, 10), QPointF(20, 26), QPointF(29, 12))
        path.lineTo(QPointF(29, 18))
        path.cubicTo(QPointF(20, 32), QPointF(10, 16), QPointF(3, 28))
        path.closeSubpath()
        p.setPen(_pen(BLUE, 1.2))
        p.setBrush(_tones("blue")[0])
        p.drawPath(path)
        for x, y in ((6, 19), (12, 16), (18, 20), (24, 17), (28, 13), (9, 24), (21, 25)):
            _dot(p, x, y, INK, 1.7)
    elif name == "rib":
        # an L bracket with a blue rib in its corner
        iso = _iso_fit((0, 0, 0), (16, 6, 15))
        b = _tones("blue")
        _iso_block(p, iso, 0, 0, 0, 16, 6, 3)
        _iso_block(p, iso, 0, 0, 3, 3, 6, 12)
        _face(p, iso, [(13, 2, 3), (3, 2, 13), (3, 4, 13), (13, 4, 3)], b[0], b[3])
        _face(p, iso, [(3, 4, 3), (13, 4, 3), (3, 4, 13)], b[1], b[3])
    elif name == "delete_part":
        iso = _iso_fit((0, 0, 0), (13, 13, 10), 22, 14, 18)
        _iso_block(p, iso, 0, 0, 0, 13, 13, 10)
        _cross(p, 25, 7, 4.0, RED, 2.6)
    elif name == "helix":
        # a coil round an upright axis: the near turns full strength, the far ones faint
        iso = _iso_fit((-8, -8, 0), (8, 8, 20))
        T = 3.25 * 360
        prev = None
        for t in range(0, int(T) + 1, 10):
            q = (8 * math.cos(math.radians(t)), 8 * math.sin(math.radians(t)), 20 * t / T)
            if prev is not None:
                m = math.radians(t - 5)
                near = math.cos(m) + math.sin(m) > 0
                p.setPen(_pen(BLUE if near else _translucent(BLUE, 110), 1.8 if near else 1.2))
                p.drawLine(iso(*prev), iso(*q))
            prev = q
    elif name == "compound":
        # two parts joined into one: side by side, the second blue
        iso = _iso_fit((0, 0, 0), (18, 10, 10))
        _iso_block(p, iso, 0, 0, 0, 9, 10, 10)
        _iso_block(p, iso, 9, 0, 0, 9, 10, 10, kind="blue")
    elif name == "explode_part":
        # a compound pulled apart
        iso = _iso_fit((0, 0, 0), (22, 10, 10))
        _iso_block(p, iso, 0, 0, 0, 7, 10, 10)
        _iarrow(p, iso, (11, 10, 5), (7.6, 10, 5), BLUE, 1.5)
        _iarrow(p, iso, (11, 10, 5), (14.4, 10, 5), BLUE, 1.5)
        _iso_block(p, iso, 15, 0, 0, 7, 10, 10, kind="blue")
    elif name == "measure":
        g = _tones()
        p.save()
        p.translate(16, 16)
        p.rotate(-35)
        p.setPen(_pen(INK, 1.3))
        p.setBrush(g[0])
        p.drawRect(QRectF(-13, -4.5, 26, 9))
        for i in range(-10, 12, 4):
            p.drawLine(QPointF(i, -4.5), QPointF(i, -1.5 if i % 8 else 0.5))
        p.restore()
    elif name == "measure_value":
        p.setPen(_pen(INK, 1.2))
        p.setBrush(_tones()[0])
        p.drawRect(QRectF(3, 20, 26, 8))
        for i in range(6, 28, 4):
            p.drawLine(QPointF(i, 20), QPointF(i, 23 if i % 8 else 25))
        _text(p, "#", BLUE, 14, True, QRectF(4, 1, 24, 18))
    elif name == "simulation":
        # simulation, stress and heat: an L-bracket in result bands, deepest blue at the inside corner where the
        # stress gathers, pale at its ends; pushed down (blue arrow) at the end of its base
        iso = _iso_fit((0, 0, 0), (20, 9, 13), 29, 16, 17.5)
        _banded_bracket(p, iso, L=20, T=3.5, Y=9, H=13)
        a = iso(17.5, 4.5, 3.5)
        _arrow(p, a.x(), a.y() - 10, a.x(), a.y() - 0.8, BLUE, 2.0)
    elif name == "use":
        # a part's edges brought into the sketch: blue
        iso = _iso_fit((0, 0, 0), (14, 14, 10))
        _iso_block(p, iso, 0, 0, 0, 14, 14, 10)
        p.setPen(_pen(BLUE, 2.4))
        p.setBrush(Qt.NoBrush)
        p.drawPolygon(iso.poly([(0, 0, 10), (14, 0, 10), (14, 14, 10), (0, 14, 10)]))
    elif name == "use_intersect":
        # where the sketch plane (dashed) cuts the part: blue
        iso = _iso_fit((-3, -3, 0), (17, 17, 10))
        _iso_block(p, iso, 0, 0, 0, 14, 14, 10)
        p.setPen(_pen(BLUE, 1.0, Qt.DashLine))
        p.setBrush(Qt.NoBrush)
        p.drawPolygon(iso.poly([(-3, -3, 5), (17, -3, 5), (17, 17, 5), (-3, 17, 5)]))
        p.setPen(_pen(BLUE, 2.4))
        p.drawPolyline(iso.poly([(0, 14, 5), (14, 14, 5), (14, 0, 5)]))
    # ----- sketch tools: the geometry in ink, the points you click (and what the tool adds) in blue
    elif name == "line":
        p.setPen(_pen(INK, 1.8))
        p.drawLine(QPointF(6, 26), QPointF(26, 6))
        _dot(p, 6, 26)
        _dot(p, 26, 6)
    elif name == "rect":
        p.setPen(_pen(INK, 1.8))
        p.drawRect(QRectF(5, 9, 22, 15))
        _dot(p, 5, 24)
        _dot(p, 27, 9)
    elif name == "center_rect":
        p.setPen(_pen(INK, 1.8))
        p.drawRect(QRectF(5, 9, 22, 15))
        p.setPen(_pen(INK, 1, Qt.DashLine))
        p.drawLine(QPointF(5, 24), QPointF(27, 9))
        _dot(p, 16, 16.5)
        _dot(p, 27, 9)
    elif name == "rect3":
        pts = [QPointF(4, 17), QPointF(17, 4), QPointF(28, 15), QPointF(15, 28)]
        p.setPen(_pen(INK, 1.8))
        p.drawPolygon(QPolygonF(pts))
        for q in pts[:3]:
            _dot(p, q.x(), q.y())
    elif name == "hexagon":
        p.setPen(_pen(INK, 1.8))
        pts = [QPointF(16 + 11 * math.cos(math.radians(a)), 16 + 11 * math.sin(math.radians(a)))
               for a in range(0, 360, 60)]
        p.drawPolygon(QPolygonF(pts))
        _dot(p, 16, 16)
        _dot(p, 27, 16)
    elif name in ("polygon", "polygon_out"):
        R = 11 if name == "polygon" else 12.5
        pts = [QPointF(16 + R * math.cos(math.radians(a)), 16.5 - R * math.sin(math.radians(a)))
               for a in range(90, 450, 72)]
        p.setPen(_pen(INK, 1, Qt.DashLine))
        r = R if name == "polygon" else R * math.cos(math.pi / 5)
        p.drawEllipse(QPointF(16, 16.5), r, r)
        p.setPen(_pen(INK, 1.8))
        p.drawPolygon(QPolygonF(pts))
        _dot(p, 16, 16.5)
        if name == "polygon":
            _dot(p, pts[0].x(), pts[0].y())
        else:
            m = (pts[0] + pts[1]) / 2
            _dot(p, m.x(), m.y())
    elif name == "line_mid":
        p.setPen(_pen(INK, 1.8))
        p.drawLine(QPointF(5, 26), QPointF(27, 6))
        _dot(p, 27, 6)
        _ring_pt(p, 16, 16, 3)
    elif name == "circle":
        p.setPen(_pen(INK, 1.8))
        p.drawEllipse(QPointF(16, 16), 10, 10)
        _dot(p, 16, 16)
    elif name == "ellipse":
        p.setPen(_pen(INK, 1.8))
        p.drawEllipse(QPointF(16, 16), 13, 8)
        p.setPen(_pen(INK, 1, Qt.DashLine))
        p.drawLine(QPointF(16, 16), QPointF(29, 16))
        _dot(p, 16, 16)
        _dot(p, 29, 16)
    elif name == "ellipse_arc":
        p.setPen(_pen(INK, 1, Qt.DashLine))
        p.drawEllipse(QRectF(3, 9, 26, 14))
        p.setPen(_pen(INK, 1.8))
        p.drawArc(QRectF(3, 9, 26, 14), 0, 180 * 16)
        _dot(p, 29, 16)
        _dot(p, 3, 16)
    elif name == "arc3":
        p.setPen(_pen(INK, 1.8))
        p.drawArc(QRectF(5, 8, 22, 22), 20 * 16, 140 * 16)
        _dot(p, 26.3, 15.2)
        _dot(p, 5.7, 15.2)
        _dot(p, 16, 8)
    elif name == "arc_center":
        p.setPen(_pen(INK, 1.8))
        p.drawArc(QRectF(5, 6, 22, 22), 0, 120 * 16)
        p.setPen(_pen(INK, 1, Qt.DashLine))
        p.drawLine(QPointF(16, 17), QPointF(27, 17))
        _dot(p, 16, 17)
        _dot(p, 27, 17)
    elif name == "arc_tan":
        p.setPen(_pen(INK, 1.8))
        p.drawLine(QPointF(3, 24), QPointF(14, 24))
        p.drawArc(QRectF(4, 6, 20, 20), 270 * 16, 180 * 16)
        _ring_pt(p, 14, 24)
        _dot(p, 14, 6)
    elif name == "conic":
        p.setPen(_pen(INK, 1, Qt.DashLine))
        p.drawPolyline(QPolygonF([QPointF(4, 26), QPointF(16, 5), QPointF(28, 26)]))
        p.setPen(_pen(INK, 1.8))
        path = QPainterPath(QPointF(4, 26))
        path.quadTo(QPointF(16, 3), QPointF(28, 26))
        p.drawPath(path)
        _dot(p, 4, 26)
        _dot(p, 28, 26)
        _ring_pt(p, 16, 5)
    elif name == "spline":
        p.setPen(_pen(INK, 1.8))
        path = QPainterPath(QPointF(4, 24))
        path.cubicTo(QPointF(10, 2), QPointF(18, 30), QPointF(28, 8))
        p.drawPath(path)
        for x, y in ((4, 24), (12, 13), (20, 19), (28, 8)):
            _dot(p, x, y)
    elif name == "spline_cp":
        p.setPen(_pen(INK, 1, Qt.DashLine))
        ctrl = [QPointF(4, 26), QPointF(10, 4), QPointF(22, 28), QPointF(28, 6)]
        p.drawPolyline(QPolygonF(ctrl))
        p.setPen(_pen(INK, 1.8))
        path = QPainterPath(ctrl[0])
        path.cubicTo(ctrl[1], ctrl[2], ctrl[3])
        p.drawPath(path)
        for q in ctrl:
            p.setPen(_pen(BLUE, 1.4))
            p.setBrush(_paper())
            p.drawRect(QRectF(q.x() - 2.2, q.y() - 2.2, 4.4, 4.4))
        p.setBrush(Qt.NoBrush)
    elif name == "slot":
        p.setPen(_pen(INK, 1.8))
        p.drawRoundedRect(QRectF(3, 10, 26, 12), 6, 6)
        p.setPen(_pen(INK, 1, Qt.DashLine))
        p.drawLine(QPointF(9, 16), QPointF(23, 16))
        _dot(p, 9, 16)
        _dot(p, 23, 16)
    elif name == "point":
        p.setPen(_pen(INK, 1))
        p.drawLine(QPointF(9, 16), QPointF(23, 16))
        p.drawLine(QPointF(16, 9), QPointF(16, 23))
        _dot(p, 16, 16, BLUE, 3.4)
    elif name == "construction":
        p.setPen(_pen(INK, 1.8, Qt.DashLine))
        p.drawLine(QPointF(5, 26), QPointF(27, 6))
    elif name == "dimension":
        p.setPen(_pen(INK, 1.3))
        p.drawLine(QPointF(5, 8), QPointF(5, 26))
        p.drawLine(QPointF(27, 8), QPointF(27, 26))
        _arrow(p, 16, 20, 6, 20, INK, 1.3)
        _arrow(p, 16, 20, 26, 20, INK, 1.3)
        _text(p, "10", BLUE, 10, True, QRectF(0, 5, 32, 12))
    elif name == "sk_text":
        f = QFont("Times New Roman")
        f.setPixelSize(24)
        f.setBold(True)
        p.setFont(f)
        p.setPen(INK)
        p.drawText(QRectF(0, 0, 32, 30), Qt.AlignCenter, "A")
        p.setPen(_pen(BLUE, 1.6))
        p.drawLine(QPointF(5, 28), QPointF(27, 28))
    elif name == "sk_fillet":
        p.setPen(_pen(INK, 1, Qt.DashLine))
        p.drawPolyline(QPolygonF([QPointF(5, 15), QPointF(5, 5), QPointF(15, 5)]))
        p.setPen(_pen(INK, 1.8))
        p.drawLine(QPointF(5, 27), QPointF(5, 16))
        p.drawLine(QPointF(16, 5), QPointF(27, 5))
        path = QPainterPath(QPointF(5, 16))
        path.cubicTo(QPointF(5, 10), QPointF(10, 5), QPointF(16, 5))
        p.setPen(_pen(BLUE, 2.2))
        p.drawPath(path)
    elif name == "sk_chamfer":
        p.setPen(_pen(INK, 1, Qt.DashLine))
        p.drawPolyline(QPolygonF([QPointF(5, 14), QPointF(5, 5), QPointF(14, 5)]))
        p.setPen(_pen(INK, 1.8))
        p.drawLine(QPointF(5, 27), QPointF(5, 14))
        p.drawLine(QPointF(14, 5), QPointF(27, 5))
        p.setPen(_pen(BLUE, 2.2))
        p.drawLine(QPointF(5, 14), QPointF(14, 5))
    elif name == "sk_split":
        p.setPen(_pen(INK, 1.8))
        p.drawLine(QPointF(4, 24), QPointF(13.5, 15.5))
        p.drawLine(QPointF(18.5, 11.5), QPointF(28, 4))
        p.setPen(_pen(BLUE, 1.6))
        p.drawLine(QPointF(12, 8), QPointF(20, 19))
        _dot(p, 16, 13.5, BLUE, 2.3)
    elif name == "trim":
        p.setPen(_pen(INK, 1.8))
        p.drawLine(QPointF(4, 16), QPointF(16, 16))
        p.drawLine(QPointF(16, 4), QPointF(16, 28))
        p.setPen(_pen(RED, 1.3, Qt.DashLine))
        p.drawLine(QPointF(16, 16), QPointF(29, 16))
        _cross(p, 23, 22, 2.8, RED, 1.8)
    elif name == "sk_extend":
        p.setPen(_pen(INK, 1.8))
        p.drawLine(QPointF(4, 18), QPointF(15, 18))
        p.drawLine(QPointF(26, 5), QPointF(26, 28))
        p.setPen(_pen(BLUE, 1.8, Qt.DashLine))
        p.drawLine(QPointF(15, 18), QPointF(25, 18))
        _dot(p, 15, 18)
    elif name == "offset":
        p.setPen(_pen(INK, 1.8))
        p.drawRoundedRect(QRectF(10, 10, 12, 12), 2, 2)
        p.setPen(_pen(BLUE, 1.8))
        p.drawRoundedRect(QRectF(4, 4, 24, 24), 6, 6)
    elif name == "sk_mirror":
        p.setPen(_pen(INK, 1.2, Qt.DashLine))
        p.drawLine(QPointF(16, 3), QPointF(16, 29))
        p.setPen(_pen(INK, 1.8))
        p.drawPolyline(QPolygonF([QPointF(13, 7), QPointF(5, 14), QPointF(13, 25)]))
        p.setPen(_pen(BLUE, 1.8))
        p.drawPolyline(QPolygonF([QPointF(19, 7), QPointF(27, 14), QPointF(19, 25)]))
    elif name == "sk_lpattern":
        for i, x in enumerate((6, 16, 26)):
            p.setPen(_pen(INK if i == 0 else BLUE, 1.8))
            p.drawEllipse(QPointF(x, 19), 3.5, 3.5)
        _arrow(p, 4, 9, 28, 9, INK, 1.3)
    elif name == "sk_cpattern":
        for k in range(6):
            a = k * math.pi / 3
            p.setPen(_pen(INK if k == 0 else BLUE, 1.6))
            p.drawEllipse(QPointF(16 + 10 * math.cos(a), 16 + 10 * math.sin(a)), 3, 3)
        _dot(p, 16, 16, INK, 1.8)
    elif name in ("sk_transform", "sk_copy"):
        p.setPen(_pen(INK, 1.3, Qt.DashLine) if name == "sk_transform" else _pen(INK, 1.8))
        p.drawRect(QRectF(4, 15, 12, 12))
        p.setPen(_pen(BLUE if name == "sk_copy" else INK, 1.8))
        p.save()
        p.translate(21, 11)
        p.rotate(-20)
        p.drawRect(QRectF(-6, -6, 12, 12))
        p.restore()
        _arrow(p, 10, 21, 17.5, 13.5, BLUE, 1.5)
    elif name == "sk_scale":
        p.setPen(_pen(INK, 1.8))
        p.drawRect(QRectF(4, 14, 11, 11))
        p.setPen(_pen(BLUE, 1.8))
        p.drawRect(QRectF(13, 5, 15, 15))
        _arrow(p, 12, 20, 21, 10.5, BLUE, 1.5)
    elif name == "plus":
        _plus(p, 16, 16, 9, BLUE, 3.0)
    elif name in ("insert_dxf", "insert_image"):
        _doc(p, 3, 3, 19, 25)
        if name == "insert_dxf":
            _text(p, "DXF", BLUE, 7, True, QRectF(3, 7, 19, 10))
            p.setPen(_pen(INK, 1.4))
            p.drawLine(QPointF(6, 23), QPointF(18, 23))
            p.drawArc(QRectF(6, 17, 8, 8), 0, 180 * 16)
        else:
            p.setPen(Qt.NoPen)
            p.setBrush(_tones()[2])
            p.drawPolygon(QPolygonF([QPointF(5, 25), QPointF(11, 15), QPointF(15, 21), QPointF(17, 18), QPointF(20, 25)]))
            _dot(p, 15, 10, BLUE, 2.4)
        _plus(p, 25.5, 23, 4.5, BLUE, 2.4)
    elif name in ("dir_normal", "dir_flipped"):
        # the direction arrow on Extrude, Revolve …: up normally, down when flipped
        p.setPen(_pen(INK, 1.2))
        p.setBrush(_tones()[0])
        p.drawPolygon(QPolygonF([QPointF(6, 24.5), QPointF(16, 19.5), QPointF(26, 24.5), QPointF(16, 29.5)]))
        up = name == "dir_normal"
        tip, tail = (3.0, 21.0) if up else (19.5, 3.0)
        p.setPen(_pen(BLUE, 2.6))
        p.drawLine(QPointF(16, tail), QPointF(16, tip + (3 if up else -3)))
        p.setPen(Qt.NoPen)
        p.setBrush(BLUE)
        d = 1 if up else -1
        p.drawPolygon(QPolygonF([QPointF(16, tip), QPointF(10.5, tip + 7 * d), QPointF(21.5, tip + 7 * d)]))
        p.setBrush(Qt.NoBrush)
    elif name == "breakout":
        # a freehand (wavy) closed contour with hatching in its lower corner
        p.setPen(_pen(INK, 1.8))
        p.setBrush(Qt.NoBrush)
        path = QPainterPath()
        for i in range(25):
            t = i * math.pi / 12
            rr = 10 + 1.6 * math.sin(t * 6)
            q = QPointF(16 + rr * math.cos(t) * 1.15, 15 + rr * math.sin(t))
            path.moveTo(q) if i == 0 else path.lineTo(q)
        path.closeSubpath()
        p.drawPath(path)
        for x0, y0 in ((9, 20), (13, 22), (17, 23)):
            p.drawLine(QPointF(x0, y0), QPointF(x0 + 4, y0 + 4))
    elif name == "breakout_rect":
        p.setPen(_pen(INK, 1.8))
        p.setBrush(Qt.NoBrush)
        p.drawRect(QRectF(6, 8, 20, 16))
        for x0 in (9, 14, 19):
            p.drawLine(QPointF(x0, 24), QPointF(x0 + 4, 19))
    elif name == "breakout_circle":
        p.setPen(_pen(INK, 1.8))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(16, 16), 10, 10)
        for x0, y0 in ((10, 20), (14, 22), (18, 20)):
            p.drawLine(QPointF(x0, y0), QPointF(x0 + 3, y0 + 3))
    elif name == "axis":
        p.setPen(_pen(INK, 1.8))
        for a, b in ((7, 25), (12, 20), (17, 15), (22, 10)):      # dash-dot diagonal
            p.drawLine(QPointF(a, b), QPointF(a + 2.5, b - 2.5))
        _dot(p, 16, 16, BLUE, 2.2)
    elif name == "axis_mid":
        p.setPen(_pen(INK, 2.0))
        p.drawLine(QPointF(9, 6), QPointF(9, 26))
        p.drawLine(QPointF(23, 6), QPointF(23, 26))
        p.setPen(_pen(BLUE, 1.8, Qt.DashLine))
        p.drawLine(QPointF(16, 4), QPointF(16, 28))
    elif name == "axis_circle":
        p.setPen(_pen(INK, 1.8))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(16, 16), 10, 10)
        p.setPen(_pen(BLUE, 1.8, Qt.DashLine))
        p.drawLine(QPointF(16, 3), QPointF(16, 29))
        p.drawLine(QPointF(3, 16), QPointF(29, 16))
    elif name == "finish_sketch":
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#1e8e3e"))
        p.drawEllipse(QPointF(16, 16), 12, 12)
        p.setPen(_pen(QColor("white"), 3))
        p.drawPolyline(QPolygonF([QPointF(10, 16.5), QPointF(14.5, 21), QPointF(22.5, 11.5)]))
    elif name == "delete":
        _cross(p, 16, 16, 8, RED, 2.4)
    elif name == "fix":
        # an anchor (fix a part or a sketch point in place)
        p.setPen(_pen(INK, 1.9))
        p.setBrush(Qt.NoBrush)
        p.drawLine(QPointF(16, 8), QPointF(16, 26))
        p.drawLine(QPointF(11, 12), QPointF(21, 12))
        path = QPainterPath()
        path.moveTo(6.5, 18)
        path.quadTo(7.5, 27, 16, 27)
        path.quadTo(24.5, 27, 25.5, 18)
        p.drawPath(path)
        p.setPen(_pen(BLUE, 1.8))
        p.setBrush(_paper())
        p.drawEllipse(QPointF(16, 5.5), 2.6, 2.6)
        p.setBrush(Qt.NoBrush)
    elif name in CONSTRAINT_GLYPHS:
        _constraint_icon(name, p)
    # ----- tree items and views
    elif name in ("part", "instance", "iso"):
        _cube(p, 16, 16, 12)
    elif name == "origin":
        _arrow(p, 16, 17, 26, 22.8, RED, 1.7)
        _arrow(p, 16, 17, 6, 22.8, GREEN, 1.7)
        _arrow(p, 16, 17, 16, 4, BLUE, 1.7)
        _dot(p, 16, 17, INK, 1.8)
    elif name == "fit":
        p.setPen(_pen(INK, 1.8))
        for (x, y, dx, dy) in ((4, 4, 1, 1), (28, 4, -1, 1), (4, 28, 1, -1), (28, 28, -1, -1)):
            p.drawLine(QPointF(x, y), QPointF(x + 6 * dx, y))
            p.drawLine(QPointF(x, y), QPointF(x, y + 6 * dy))
        _cube(p, 16, 16, 6.5)
    elif name == "normal_to":
        # look straight at a face: the face square on, blue
        p.setPen(_pen(BLUE, 1.5))
        p.setBrush(_tones("blue")[0])
        p.drawRect(QRectF(7, 7, 18, 18))
        p.setPen(_pen(INK, 1.4))
        p.drawLine(QPointF(16, 12.5), QPointF(16, 19.5))
        p.drawLine(QPointF(12.5, 16), QPointF(19.5, 16))
    elif name == "search":
        p.setPen(_pen(INK, 2.2))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(14, 14), 8, 8)
        p.drawLine(QPointF(20, 20), QPointF(27, 27))
    elif name == "history":
        p.setPen(_pen(INK, 1.5))
        p.setBrush(_paper())
        p.drawEllipse(QPointF(17, 17), 11, 11)
        p.setPen(_pen(BLUE, 1.9))
        p.drawLine(QPointF(17, 17), QPointF(17, 10))
        p.drawLine(QPointF(17, 17), QPointF(22, 20))
        _arrow(p, 9, 9, 5, 5, INK, 1.4)
    elif name == "derived":
        # a part brought in (blue) from another part studio
        _cube(p, 10, 10, 7)
        _cube(p, 21.5, 20.5, 8.5, "blue")
        _polyarrow(p, [QPointF(5, 19), QPointF(5.5, 23), QPointF(8, 25.5), QPointF(12.5, 26)], BLUE, 1.6)
    elif name == "configs":
        _sheet(p, 4, 6, 24, 20)
        p.setPen(_pen(INK, 1.0))
        for y in (12, 19):
            p.drawLine(QPointF(4, y), QPointF(28, y))
        p.drawLine(QPointF(13, 6), QPointF(13, 26))
        p.setPen(Qt.NoPen)
        p.setBrush(BLUE)
        p.drawRect(QRectF(13.5, 12.5, 14, 6))
    elif name == "variable":
        p.setPen(_pen(INK, 1.8))
        p.setBrush(Qt.NoBrush)
        p.drawArc(QRectF(3, 5, 10, 22), 100 * 16, 160 * 16)
        p.drawArc(QRectF(19, 5, 10, 22), -80 * 16, 160 * 16)
        _text(p, "x", BLUE, 15, True, QRectF(6, 4, 20, 22))
    elif name == "variables_table":
        _sheet(p, 4, 5, 24, 22)
        p.setPen(_pen(INK, 1.4))
        p.setBrush(_tones("blue")[0])
        p.drawRect(QRectF(4, 5, 24, 6))
        p.setBrush(Qt.NoBrush)
        for y in (16.5, 22):
            p.drawLine(QPointF(4, y), QPointF(28, y))
        p.drawLine(QPointF(13, 5), QPointF(13, 27))
        _text(p, "#", BLUE, 9, True, QRectF(4, 11, 9, 16))
    elif name == "plugin":
        # a jigsaw piece
        path = QPainterPath()
        path.moveTo(6, 10)
        path.lineTo(12, 10)
        path.cubicTo(10, 4, 20, 4, 18, 10)
        path.lineTo(24, 10)
        path.lineTo(24, 15)
        path.cubicTo(30, 13, 30, 23, 24, 21)
        path.lineTo(24, 27)
        path.lineTo(6, 27)
        path.closeSubpath()
        p.setPen(_pen(BLUE, 1.4))
        p.setBrush(_tones("blue")[0])
        p.drawPath(path)
    # ----- sheet metal: thin plates, the new bend or flange blue
    elif name == "sm_base":
        iso = _iso_fit((0, 0, 0), (18, 15, 2.5))
        _iso_block(p, iso, 0, 0, 0, 18, 15, 2.5, kind="blue")
    elif name == "sm_flange":
        iso = _iso_fit((0, 0, 0), (17, 15, 14))
        _iso_block(p, iso, 0, 0, 0, 17, 15, 2.5)
        _iso_block(p, iso, 0, 0, 2.5, 2.5, 15, 11.5, kind="blue")
    elif name == "sm_hem":
        iso = _iso_fit((0, 0, 0), (19, 14, 7))
        _iso_block(p, iso, 0, 0, 0, 16, 14, 2.5)
        _iso_block(p, iso, 9, 0, 4.5, 7, 14, 2.5, kind="blue")
        _iso_block(p, iso, 16, 0, 0, 2.5, 14, 7, kind="blue")
    elif name == "sm_jog":
        iso = _iso_fit((0, 0, 0), (20, 14, 8))
        _iso_block(p, iso, 0, 0, 0, 8, 14, 2.5)
        _iso_block(p, iso, 8, 0, 0, 2.5, 14, 8, kind="blue")
        _iso_block(p, iso, 10.5, 0, 5.5, 9.5, 14, 2.5)
    elif name == "sm_tab":
        iso = _iso_fit((0, 0, 0), (20, 15, 2.5))
        _iso_block(p, iso, 0, 0, 0, 14, 15, 2.5)
        _iso_block(p, iso, 14, 4.5, 0, 6, 6, 2.5, kind="blue")
    elif name == "sm_convert":
        # a part turned to sheet metal: its walls become blue plates
        _open_box(p, _iso_fit((0, 0, 0), (15, 15, 10)), 15, 15, 10, 1.6, outer="blue", inner="grey")
    elif name == "flat":
        # a box folded flat: the bend lines dashed blue
        pts = [(11, 4), (21, 4), (21, 11), (28, 11), (28, 21), (21, 21), (21, 28), (11, 28), (11, 21), (4, 21), (4, 11), (11, 11)]
        p.setPen(_pen(INK, 1.4))
        p.setBrush(_paper())
        p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in pts]))
        p.setPen(_pen(BLUE, 1.3, Qt.DashLine))
        p.drawRect(QRectF(11, 11, 10, 10))
    elif name == "flat_dxf":
        pts = [(12, 3), (19, 3), (19, 8), (25, 8), (25, 15), (6, 15), (6, 8), (12, 8)]
        p.setPen(_pen(INK, 1.3))
        p.setBrush(_paper())
        p.drawPolygon(QPolygonF([QPointF(x, y) for x, y in pts]))
        p.setPen(_pen(BLUE, 1.1, Qt.DashLine))
        p.drawLine(QPointF(12, 8), QPointF(19, 8))
        p.drawLine(QPointF(12, 8), QPointF(12, 15))
        p.drawLine(QPointF(19, 8), QPointF(19, 15))
        _badge(p, "DXF", QRectF(3, 18, 24, 11), BLUE)
    elif name == "nest":
        _sheet(p, 3, 5, 26, 22)
        p.setPen(_pen(BLUE, 1.4))
        p.setBrush(_tones("blue")[0])
        p.drawRect(QRectF(6, 8, 9, 7))
        p.drawRect(QRectF(17, 8, 9, 7))
        p.drawRect(QRectF(6, 17, 13, 7))
        p.drawPolygon(QPolygonF([QPointF(21, 17), QPointF(26, 17), QPointF(26, 24)]))
    # ----- assembly
    elif name == "assembly":
        _cube(p, 21, 12, 8.5)
        _cube(p, 11.5, 19.5, 8.5, "blue")
    elif name == "insert":
        _cube(p, 13, 18.5, 10)
        _plus(p, 25, 7, 4.5, BLUE, 2.6)
    elif name in ("m_fastened", "mate"):
        # two parts mated at a connector (blue)
        iso = _iso_fit((0, 0, 0), (16, 16, 13))
        _iso_block(p, iso, 0, 0, 0, 16, 16, 4)
        _iso_block(p, iso, 3, 3, 4, 10, 10, 4)
        c, t = iso(8, 8, 8), iso(8, 8, 13)
        p.setPen(_pen(BLUE, 1.8))
        p.drawLine(c, t)
        _dot(p, c.x(), c.y(), BLUE, 2.6)
    elif name == "m_revolute":
        iso = _iso_fit((0, 0, 0), (16, 16, 14))
        _iso_block(p, iso, 0, 0, 0, 16, 16, 3)
        _cyl(p, iso, 8, 8, 3, 3, 8)
        _polyarrow(p, [iso(*q) for q in _ring(7.5, -60, 210, 13, 8, 8, 28)], BLUE, 1.8)
    elif name == "m_slider":
        iso = _iso_fit((0, 0, 0), (22, 14, 13))
        _iso_block(p, iso, 0, 4, 0, 22, 6, 3)
        _iso_block(p, iso, 7, 3, 3, 7, 8, 5)
        _iarrow(p, iso, (11, 7, 12), (21, 7, 12), BLUE, 1.6)
        _iarrow(p, iso, (11, 7, 12), (1, 7, 12), BLUE, 1.6)
    elif name == "m_cylindrical":
        iso = _iso_fit((0, -5, -5), (22, 5, 9))
        _rod(p, iso, 0, 7, 2.4)
        _rod(p, iso, 7, 15, 5)
        _rod(p, iso, 15, 22, 2.4)
        _iarrow(p, iso, (11, 0, 8.5), (20, 0, 8.5), BLUE, 1.5)
        _iarrow(p, iso, (11, 0, 8.5), (2, 0, 8.5), BLUE, 1.5)
    elif name == "m_planar":
        iso = _iso_fit((0, 0, 0), (18, 18, 7))
        _iso_block(p, iso, 0, 0, 0, 18, 18, 3)
        _iso_block(p, iso, 5, 5, 3, 6, 6, 4)
        _iarrow(p, iso, (11.5, 8, 3), (17.5, 8, 3), BLUE, 1.6)
        _iarrow(p, iso, (8, 11.5, 3), (8, 17.5, 3), BLUE, 1.6)
    elif name == "m_ball":
        g = _tones()
        p.setPen(_pen(INK, 1.3))
        p.setBrush(g[1])
        p.drawRect(QRectF(13, 19, 6, 10))
        p.setBrush(g[0])
        p.drawEllipse(QRectF(8, 6, 16, 16))
        p.setPen(Qt.NoPen)
        p.setBrush(g[1])
        p.drawEllipse(QRectF(15, 13, 7, 7))
        p.setBrush(Qt.NoBrush)
        p.setPen(_pen(BLUE, 1.6))
        p.drawArc(QRectF(3.5, 1.5, 25, 25), 30 * 16, 120 * 16)
    elif name == "mate_connector":
        # the connector's own axes, coloured like the view triad
        _arrow(p, 14, 18, 27, 18, RED, 1.9)
        _arrow(p, 14, 18, 7, 28, GREEN, 1.9)
        _arrow(p, 14, 18, 14, 4, BLUE, 1.9)
        _dot(p, 14, 18, INK, 2.6)
    elif name == "interference":
        # two parts overlapping: where they clash, red
        iso = _iso_fit((0, 0, 0), (16, 16, 16))
        _iso_block(p, iso, 0, 0, 0, 10, 10, 10)
        _iso_block(p, iso, 5, 5, 5, 11, 11, 11, kind="blue", alpha=110)
        p.setPen(_pen(RED, 1.0))
        p.setBrush(QColor(217, 48, 37, 200))
        for f in ([(5, 10, 5), (10, 10, 5), (10, 10, 10), (5, 10, 10)], [(10, 5, 5), (10, 10, 5), (10, 10, 10), (10, 5, 10)],
                  [(5, 5, 10), (10, 5, 10), (10, 10, 10), (5, 10, 10)]):
            p.drawPolygon(iso.poly(f))
    elif name == "relation":
        p.setPen(_pen(INK, 1.4))
        p.setBrush(_tones()[1])
        for cx, cy, r, n in ((11, 13, 7, 8), (23, 21, 5, 6)):
            p.drawEllipse(QPointF(cx, cy), r, r)
            for k in range(n):
                a = 2 * math.pi * k / n
                p.drawLine(QPointF(cx + r * math.cos(a), cy + r * math.sin(a)),
                           QPointF(cx + (r + 2.2) * math.cos(a), cy + (r + 2.2) * math.sin(a)))
        _dot(p, 11, 13)
        _dot(p, 23, 21)
    elif name == "bom":
        _doc(p, 6, 3, 20, 26)
        for y in (11, 16, 21):
            _dot(p, 10.5, y, BLUE, 1.6)
            p.setPen(_pen(INK, 1.4))
            p.drawLine(QPointF(14, y), QPointF(22, y))
    elif name == "explode":
        _cube(p, 9.5, 21, 7)
        _cube(p, 22.5, 10, 7, "blue")
        _arrow(p, 13.5, 13.5, 17, 10.5, BLUE, 1.6)
    # ----- drawings: sheets, views in blue
    elif name == "drawing":
        _sheet(p, 4, 6, 24, 20)
        p.setPen(_pen(INK, 1.0))
        p.drawRect(QRectF(17, 20, 11, 6))
        p.setPen(_pen(BLUE, 1.6))
        p.drawRect(QRectF(7, 9, 7, 6))
        p.drawRect(QRectF(16, 9, 4, 6))
        p.drawRect(QRectF(7, 17, 7, 3))
    elif name == "base_view":
        _sheet(p, 3, 4, 26, 24)
        _cube(p, 16, 16, 7, "blue")
    elif name == "proj_view":
        _sheet(p, 3, 5, 26, 22)
        p.setPen(_pen(INK, 1.5))
        p.setBrush(_tones()[1])
        p.drawRect(QRectF(6, 9, 8, 8))
        p.setPen(_pen(BLUE, 1.6))
        p.setBrush(_tones("blue")[0])
        p.drawRect(QRectF(19.5, 9, 6, 8))
        _arrow(p, 14.5, 13, 18.5, 13, BLUE, 1.4)
    elif name == "iso_view":
        _sheet(p, 3, 4, 26, 24)
        _cube(p, 16, 16, 7)
    elif name == "section_view":
        _sheet(p, 5, 9, 22, 14)
        p.save()
        p.setClipRect(QRectF(5, 9, 22, 14))
        p.setPen(_pen(INK, 0.9))
        for k in range(-16, 30, 4):
            p.drawLine(QPointF(5 + k, 23), QPointF(19 + k, 9))
        p.restore()
        p.setPen(_pen(BLUE, 1.8))
        p.drawLine(QPointF(3, 4), QPointF(29, 4))
        _arrow(p, 4, 4, 4, 8, BLUE, 1.4)
        _arrow(p, 28, 4, 28, 8, BLUE, 1.4)
    elif name == "detail_view":
        _sheet(p, 3, 12, 14, 14)
        p.setPen(_pen(BLUE, 1.4))
        p.setBrush(Qt.NoBrush)
        p.drawEllipse(QPointF(11, 19), 3.5, 3.5)
        p.setBrush(_tones("blue")[0])
        p.drawEllipse(QPointF(23, 11), 7.5, 7.5)
        p.drawLine(QPointF(13.5, 16.5), QPointF(17.2, 14.3))
    elif name == "dim":
        p.setPen(_pen(INK, 1.3))
        p.drawLine(QPointF(5, 8), QPointF(5, 26))
        p.drawLine(QPointF(27, 8), QPointF(27, 26))
        p.setPen(_pen(BLUE, 1.6))
        p.drawLine(QPointF(7, 21), QPointF(25, 21))
        p.setPen(Qt.NoPen)
        p.setBrush(BLUE)
        p.drawPolygon(QPolygonF([QPointF(5.5, 21), QPointF(10, 19), QPointF(10, 23)]))
        p.drawPolygon(QPolygonF([QPointF(26.5, 21), QPointF(22, 19), QPointF(22, 23)]))
        _text(p, "25", INK, 9, True, QRectF(0, 7, 32, 12))
    elif name == "dim_h":            # horizontal dimension: side to side (the "dim" glyph, on its own)
        p.setPen(_pen(INK, 1.3))
        p.drawLine(QPointF(5, 8), QPointF(5, 26))
        p.drawLine(QPointF(27, 8), QPointF(27, 26))
        p.setPen(_pen(BLUE, 1.6))
        p.drawLine(QPointF(7, 21), QPointF(25, 21))
        p.setPen(Qt.NoPen)
        p.setBrush(BLUE)
        p.drawPolygon(QPolygonF([QPointF(5.5, 21), QPointF(10, 19), QPointF(10, 23)]))
        p.drawPolygon(QPolygonF([QPointF(26.5, 21), QPointF(22, 19), QPointF(22, 23)]))
        _text(p, "25", INK, 9, True, QRectF(0, 7, 32, 12))
    elif name == "dim_v":            # vertical dimension: top to bottom
        p.setPen(_pen(INK, 1.3))
        p.drawLine(QPointF(8, 5), QPointF(26, 5))
        p.drawLine(QPointF(8, 27), QPointF(26, 27))
        p.setPen(_pen(BLUE, 1.6))
        p.drawLine(QPointF(21, 7), QPointF(21, 25))
        p.setPen(Qt.NoPen)
        p.setBrush(BLUE)
        p.drawPolygon(QPolygonF([QPointF(21, 5.5), QPointF(19, 10), QPointF(23, 10)]))
        p.drawPolygon(QPolygonF([QPointF(21, 26.5), QPointF(19, 22), QPointF(23, 22)]))
        _text(p, "25", INK, 9, True, QRectF(0, 10, 15, 12))
    elif name == "dim_ang":          # angular dimension: an arc between two edges from a corner
        p.setPen(_pen(INK, 1.6))
        p.drawLine(QPointF(6, 26), QPointF(28, 26))
        p.drawLine(QPointF(6, 26), QPointF(22, 6))
        p.setPen(_pen(BLUE, 1.6))
        cx, cy, rr = 6.0, 26.0, 13.0
        p.drawPolyline(QPolygonF([QPointF(cx + rr * math.cos(math.radians(-51 + i * 3)),
                                          cy + rr * math.sin(math.radians(-51 + i * 3))) for i in range(18)]))
    elif name == "surf_finish":      # surface texture: unequal legs (short left, long right) at 60 degrees, arm and the value
        p.setPen(_pen(INK, 1.8))
        p.drawLine(QPointF(4, 19), QPointF(9, 28))
        p.drawLine(QPointF(9, 28), QPointF(18, 10))
        p.drawLine(QPointF(18, 10), QPointF(28, 10))
        _text(p, "Ra", BLUE, 8, True, QRectF(15, 1, 17, 9))
    elif name == "note":
        p.setPen(_pen(BLUE, 1.6))
        p.drawLine(QPointF(9, 21), QPointF(3, 28))
        _sheet(p, 7, 4, 22, 17)
        _text(p, "A", INK, 13, True, QRectF(7, 4, 22, 17))
    elif name in ("balloon", "auto_balloon"):
        p.setPen(_pen(BLUE, 1.6))
        p.setBrush(_paper())
        p.drawEllipse(QPointF(19, 12), 8, 8)
        p.drawLine(QPointF(13.5, 17.5), QPointF(5, 27))
        _text(p, "1", BLUE, 10, True, QRectF(11, 4, 16, 16))
        if name == "auto_balloon":
            p.setPen(_pen(INK, 1.2))
            p.setBrush(_paper())
            p.drawEllipse(QPointF(7, 7), 4, 4)
    elif name == "sheet":
        _sheet(p, 5, 4, 22, 24)
        p.setPen(_pen(INK, 1.0))
        p.drawRect(QRectF(13, 21, 14, 7))
        p.drawLine(QPointF(13, 24.5), QPointF(27, 24.5))
        p.drawLine(QPointF(20, 21), QPointF(20, 28))
    elif name == "pdf":
        _doc(p, 7, 3, 19, 26)
        _badge(p, "PDF", QRectF(3, 15, 22, 10), QColor("#5d6878"))
    elif name == "dxf":
        _doc(p, 7, 3, 19, 26)
        _badge(p, "DXF", QRectF(3, 15, 22, 10), BLUE)
    # ----- files
    elif name == "folder":
        p.setPen(_pen(INK, 1.6))
        p.setBrush(_paper())
        path = QPainterPath()
        path.moveTo(4, 9)
        path.lineTo(12, 9)
        path.lineTo(15, 12)
        path.lineTo(28, 12)
        path.lineTo(28, 25)
        path.lineTo(4, 25)
        path.closeSubpath()
        p.drawPath(path)
    elif name == "frame":
        # a portal of square tubes: two posts and a beam across them, all made by the tool
        iso = _iso_fit((0, 0, 0), (20, 5, 17))
        _iso_block(p, iso, 0, 0, 0, 5, 5, 17, "blue")
        _iso_block(p, iso, 15, 0, 0, 5, 5, 12, "blue")
        _iso_block(p, iso, 5, 0, 12, 15, 5, 5, "blue")
        _tube_end(p, iso, 20, 0, 12, 5, 5)
    elif name == "frame_trim":
        # a member cut back either side of the one that runs through it; red: the cuts
        iso = _iso_fit((0, 0, 0), (20, 18, 5))
        _iso_block(p, iso, 8, 0, 0, 5, 6, 5, "blue")
        _iso_block(p, iso, 0, 6, 0, 20, 6, 5)
        _tube_end(p, iso, 20, 6, 0, 6, 5)
        _iso_block(p, iso, 8, 12, 0, 5, 6, 5, "blue")
        p.setPen(_pen(RED, 2.0))
        for y in (6, 12):
            p.drawLine(iso(8, y, 5), iso(13, y, 5))
    elif name == "gusset":
        # two tubes meeting at a corner, a blue triangular plate across the inside of it
        iso = _iso_fit((0, 0, 0), (19, 6, 18))
        b = _tones("blue")
        _iso_block(p, iso, 0, 0, 0, 5, 6, 18)
        _iso_block(p, iso, 5, 0, 0, 14, 6, 5)
        _tube_end(p, iso, 19, 0, 0, 6, 5)
        _face(p, iso, [(14, 2, 5), (5, 2, 14), (5, 4, 14), (14, 4, 5)], b[0], b[3])
        _face(p, iso, [(5, 4, 5), (14, 4, 5), (5, 4, 14)], b[1], b[3])
    elif name == "end_cap":
        # a tube and the blue plate that closes its end, drawn just off it
        iso = _iso_fit((0, 0, 0), (20, 9, 9))
        _iso_block(p, iso, 0, 0, 0, 13, 9, 9)
        _tube_end(p, iso, 13, 0, 0, 9, 9, 2.0)
        _iso_block(p, iso, 17, 0, 0, 3, 9, 9, "blue")
    elif name == "tag_profile":
        # a tube's cross-section with a label tied to it
        p.setPen(_pen(INK, 1.6))
        p.setBrush(_tones()[1])
        p.drawRoundedRect(QRectF(4, 10, 18, 18), 2.5, 2.5)
        p.setBrush(_paper())
        p.drawRoundedRect(QRectF(8, 14, 10, 10), 1.2, 1.2)
        p.setPen(_pen(BLUE, 1.4))
        p.setBrush(_tones("blue")[0])
        p.drawPolygon(QPolygonF([QPointF(14, 8.5), QPointF(18.5, 3.5), QPointF(29, 3.5), QPointF(29, 13.5),
                                 QPointF(18.5, 13.5)]))
        p.setBrush(_paper())
        p.drawEllipse(QPointF(18.6, 8.5), 1.4, 1.4)
        p.drawLine(QPointF(22, 8.5), QPointF(26.5, 8.5))
    elif name in ("cut_list", "cut_list_table"):
        # a table of lengths to cut: a bar per row, each a different length (the table window: its grid)
        _sheet(p, 4, 5, 24, 22)
        p.setPen(_pen(INK, 1.4))
        p.setBrush(_tones("blue")[0])
        p.drawRect(QRectF(4, 5, 24, 6))
        p.setBrush(Qt.NoBrush)
        for y in (16.5, 22):
            p.drawLine(QPointF(4, y), QPointF(28, y))
        if name == "cut_list_table":
            for x in (11, 20):
                p.drawLine(QPointF(x, 5), QPointF(x, 27))
            p.setPen(_pen(BLUE, 1.8))
            p.drawRect(QRectF(4, 16.5, 24, 5.5))
        else:
            p.setPen(_pen(BLUE, 2.6))
            for y, x1 in ((13.8, 24), (19.3, 17), (24.6, 21)):
                p.drawLine(QPointF(7.5, y), QPointF(x1, y))
    elif name == "new_folder":
        draw("folder", p)
        _plus(p, 16, 18.5, 4, BLUE, 2.2)
    elif name == "error":
        p.setPen(Qt.NoPen)
        p.setBrush(RED)
        p.drawEllipse(QPointF(16, 16), 11, 11)
        _text(p, "!", QColor("white"), 16)
    # ----- Customize toolbar (#45): its menu entries and window
    elif name == "tb_customize":
        # a toolbar strip with three tools, the middle one (blue) being moved along it
        p.setPen(_pen(INK, 1.5))
        p.setBrush(_paper())
        p.drawRoundedRect(QRectF(3, 7, 26, 12), 3, 3)
        p.setPen(_pen(INK, 1.3))
        p.setBrush(_tones()[0])
        for x in (6.5, 22):
            p.drawRect(QRectF(x, 10, 6, 6))
        p.setPen(_pen(BLUE, 1.4))
        p.setBrush(_tones("blue")[0])
        p.drawRect(QRectF(13.5, 10, 6, 6))
        _arrow(p, 16.5, 24.5, 26.5, 24.5, BLUE, 1.6)
        _arrow(p, 16.5, 24.5, 6.5, 24.5, BLUE, 1.6)
    elif name == "tb_reset":
        # a turning arrow: back as it came
        p.setPen(_pen(INK, 2.1))
        p.setBrush(Qt.NoBrush)
        p.drawArc(QRectF(6, 6, 20, 20), 120 * 16, 270 * 16)
        a = math.radians(120)
        tip = QPointF(16 + 10 * math.cos(a), 16 - 10 * math.sin(a))
        p.setPen(Qt.NoPen)
        p.setBrush(INK)
        p.drawPolygon(QPolygonF([tip + QPointF(-5.2, -1.2), tip + QPointF(1.6, -4.4), tip + QPointF(1.4, 3.6)]))
    elif name in ("tb_move_up", "tb_move_down"):
        # a tool and the way it goes in the list (up: to the left on the toolbar)
        if name == "tb_move_down":
            p.translate(0, 32)
            p.scale(1, -1)
        p.setPen(_pen(BLUE, 1.4))
        p.setBrush(_tones("blue")[0])
        p.drawRect(QRectF(11, 17, 10, 10))
        _arrow(p, 16, 14, 16, 3.5, BLUE, 2.0)
    elif name in ("tb_group", "tb_ungroup"):
        # a ▾ button and a tool (blue) going into it, or coming out of it
        p.setPen(_pen(INK, 1.5))
        p.setBrush(_paper())
        p.drawRoundedRect(QRectF(13, 6, 16, 20), 3, 3)
        p.setPen(Qt.NoPen)
        p.setBrush(INK)
        p.drawPolygon(QPolygonF([QPointF(22.5, 21), QPointF(26.5, 21), QPointF(24.5, 23.5)]))
        p.setPen(_pen(BLUE, 1.3))
        p.setBrush(_tones("blue")[0])
        if name == "tb_group":
            p.drawRect(QRectF(2.5, 12.5, 7, 7))
            _arrow(p, 10.5, 16, 19.5, 16, BLUE, 1.6)
        else:
            p.drawRect(QRectF(16.5, 9.5, 7, 7))
            _arrow(p, 15, 13, 5.5, 13, BLUE, 1.6)
            p.setPen(_pen(INK, 1.0))
            p.drawLine(QPointF(17, 19.5), QPointF(23, 19.5))
    elif name == "tb_divider":
        # the line between groups of tools
        p.setPen(_pen(INK, 1.3))
        p.setBrush(_tones()[0])
        p.drawRect(QRectF(4, 12, 7, 7))
        p.drawRect(QRectF(21, 12, 7, 7))
        p.setPen(_pen(BLUE, 2.2))
        p.drawLine(QPointF(16, 5), QPointF(16, 27))
    elif name == "tb_space":
        # the space that pushes the tools after it to the right end
        p.setPen(_pen(INK, 1.6))
        p.drawLine(QPointF(4, 9), QPointF(4, 23))
        p.drawLine(QPointF(28, 9), QPointF(28, 23))
        _arrow(p, 16, 16, 25.5, 16, BLUE, 1.7)
        _arrow(p, 16, 16, 6.5, 16, BLUE, 1.7)
    else:
        _text(p, name[:2].upper())


def _constraint_icon(name, p: QPainter):
    """The sketch constraint tools, drawn rather than typed (a font may lack ⚓ or ⋈): the geometry in ink, what the
    constraint holds in blue."""
    p.setBrush(Qt.NoBrush)
    ink = _pen(INK, 1.8)
    if name == "coincident":
        p.setPen(ink)
        p.drawLine(QPointF(4, 25), QPointF(16, 14))
        p.drawLine(QPointF(16, 14), QPointF(28, 19))
        _dot(p, 16, 14, BLUE, 3.4)
    elif name == "horizontal":
        p.setPen(ink)
        p.drawLine(QPointF(5, 23), QPointF(27, 23))
        _dot(p, 5, 23)
        _dot(p, 27, 23)
        _text(p, "H", BLUE, 12, True, QRectF(0, 3, 32, 14))
    elif name == "vertical":
        p.setPen(ink)
        p.drawLine(QPointF(23, 5), QPointF(23, 27))
        _dot(p, 23, 5)
        _dot(p, 23, 27)
        _text(p, "V", BLUE, 12, True, QRectF(3, 9, 14, 14))
    elif name == "parallel":
        p.setPen(ink)
        p.drawLine(QPointF(5, 22), QPointF(17, 6))
        p.setPen(_pen(BLUE, 1.8))
        p.drawLine(QPointF(15, 26), QPointF(27, 10))
    elif name == "perpendicular":
        p.setPen(ink)
        p.drawLine(QPointF(4, 26), QPointF(28, 26))
        p.setPen(_pen(INK, 1.0))
        p.drawPolyline(QPolygonF([QPointF(16, 21), QPointF(21, 21), QPointF(21, 26)]))
        p.setPen(_pen(BLUE, 1.8))
        p.drawLine(QPointF(16, 26), QPointF(16, 4))
    elif name == "tangent":
        p.setPen(ink)
        p.drawEllipse(QPointF(16, 19.5), 8.5, 8.5)
        p.setPen(_pen(BLUE, 1.8))
        p.drawLine(QPointF(3, 11), QPointF(29, 11))
        _dot(p, 16, 11, BLUE, 2.4)
    elif name == "equal":
        p.setPen(ink)
        p.drawLine(QPointF(6, 10), QPointF(26, 10))
        p.setPen(_pen(BLUE, 1.8))
        p.drawLine(QPointF(6, 22), QPointF(26, 22))
        p.setPen(_pen(INK, 1.2))
        for y in (10, 22):
            p.drawLine(QPointF(14.5, y - 3), QPointF(14.5, y + 3))
            p.drawLine(QPointF(17.5, y - 3), QPointF(17.5, y + 3))
    elif name == "midpoint":
        p.setPen(ink)
        p.drawLine(QPointF(4, 25), QPointF(28, 7))
        _dot(p, 4, 25, INK, 1.8)
        _dot(p, 28, 7, INK, 1.8)
        _ring_pt(p, 16, 16, 3.2)
    elif name == "arc_midpoint":
        p.setPen(ink)
        p.drawArc(QRectF(5, 9, 22, 22), 20 * 16, 140 * 16)
        _ring_pt(p, 16, 9, 3.2)
    elif name == "concentric":
        p.setPen(ink)
        p.drawEllipse(QPointF(16, 16), 11.5, 11.5)
        p.setPen(_pen(BLUE, 1.8))
        p.drawEllipse(QPointF(16, 16), 6, 6)
        _dot(p, 16, 16, INK, 1.8)
    elif name == "point_on":
        p.setPen(ink)
        path = QPainterPath(QPointF(4, 24))
        path.cubicTo(QPointF(11, 6), QPointF(21, 6), QPointF(28, 20))
        p.drawPath(path)
        _dot(p, 16, 11, BLUE, 3.2)
    elif name == "symmetric":
        p.setPen(_pen(INK, 1.2, Qt.DashLine))
        p.drawLine(QPointF(16, 3), QPointF(16, 29))
        p.setPen(_pen(INK, 1.0))
        p.drawLine(QPointF(8, 16), QPointF(24, 16))
        _dot(p, 7, 16, BLUE, 3.0)
        _dot(p, 25, 16, BLUE, 3.0)
    elif name == "normal":
        p.setPen(ink)
        p.drawArc(QRectF(2, 14, 28, 28), 30 * 16, 120 * 16)
        p.setPen(_pen(INK, 1.0))
        p.drawPolyline(QPolygonF([QPointF(16, 9.5), QPointF(20.5, 9.5), QPointF(20.5, 14)]))
        p.setPen(_pen(BLUE, 1.8))
        p.drawLine(QPointF(16, 14), QPointF(16, 3))
    else:
        draw_constraint(name, p, QRectF(2, 2, 28, 28))


CONSTRAINT_GLYPHS = {
    "coincident": "●", "horizontal": "H", "vertical": "V", "parallel": "∥", "perpendicular": "⊥",
    "tangent": "◡", "equal": "=", "midpoint": "M", "arc_midpoint": "M", "concentric": "◎", "fix": "⚓", "projected": "⇩", "intersected": "∩", "point_on": "●",
    "symmetric": "⋈", "normal": "⊾",
}

# Projected and intersected geometry is badged with the icon of the tool that made it (#160), so there is one
# icon for each, and yours from the icons folder (use.png, use_intersect.png) is the badge too.
BADGE_ICONS = {"projected": "use", "intersected": "use_intersect"}


# Every icon draw() makes (tests/test_user_icons.py checks this list is complete), so "Save the built-in icons"
# writes them all — the direction arrows (dir_normal / dir_flipped) and others no toolbar shows — and the
# constraint glyphs
BUILTIN_NAMES = (
    "arc3", "arc_center", "arc_tan", "assembly", "auto_balloon", "balloon", "base_view", "bom", "boolean",
    "axis", "axis_circle", "axis_mid", "bounding_box", "breakout", "breakout_circle", "breakout_rect",
    "center_rect", "chamfer", "circle",
    "circular_pattern", "compound", "configs", "conic",
    "constrained_surface", "construction", "curve_pattern", "delete", "delete_face", "delete_part", "derived",
    "detail_view", "dim", "dim_ang", "dim_h", "dim_v", "dimension", "dir_flipped", "dir_normal", "draft", "drawing", "dxf", "ellipse",
    "ellipse_arc", "enclose", "end_cap", "error", "explode", "explode_part", "export", "extrude", "fill", "fillet",
    "finish_sketch", "fit", "fix", "flat", "flat_dxf", "folder", "frame", "frame_trim", "gusset", "helix",
    "hexagon", "history", "hole", "cut_list", "cut_list_table", "tag_profile",
    "import", "insert", "insert_dxf", "insert_image", "instance", "interference", "iso", "iso_view", "line",
    "line_mid", "linear_pattern", "loft", "m_ball", "m_cylindrical", "m_fastened", "m_planar", "m_revolute",
    "m_slider", "mate", "mate_connector", "measure", "measure_value", "mirror", "move", "move_face", "nest",
    "new_folder", "normal_to", "note", "offset", "offset_surface", "origin", "part", "pdf", "plane", "plugin",
    "surf_finish",
    "point", "point_pattern", "plus", "polygon", "polygon_out", "proj_view", "rect", "rect3", "redo", "relation",
    "revolve", "rib", "search", "section", "section_view", "sheet", "shell", "sk_chamfer", "sk_copy",
    "sk_cpattern", "sk_extend", "sk_fillet", "sk_lpattern", "sk_mirror", "sk_scale", "sk_split", "sk_text", "sk_transform",
    "simulation", "sketch", "slot", "sm_base", "sm_convert", "sm_flange", "sm_hem", "sm_jog", "sm_tab", "spline",
    "spline_cp",
    "split", "sweep", "thicken", "thread", "trim", "undo", "use", "use_intersect", "variable", "variables_table",
    # Customize toolbar's menu entries and window (#45)
    "tb_customize", "tb_divider", "tb_group", "tb_move_down", "tb_move_up", "tb_reset", "tb_space", "tb_ungroup",
)


def builtin_names():
    """Every built-in icon name: the drawings and the sketch constraint glyphs."""
    return set(BUILTIN_NAMES) | (set(CONSTRAINT_GLYPHS) - set(BADGE_ICONS))


def draw_constraint(name, p: QPainter, rect: QRectF):
    s = CONSTRAINT_GLYPHS.get(name, "?")
    f = QFont()
    f.setPixelSize(int(rect.height() * 0.62))
    f.setBold(True)
    p.setFont(f)
    p.setPen(INK)
    p.drawText(rect, Qt.AlignCenter, s)


def user_icons_dir() -> str:
    """Your own icons: $FREESHAPE_ICONS, or an 'icons' folder in FreeShape's data folder (next to 'plugins')."""
    import os
    env = os.environ.get("FREESHAPE_ICONS")
    if env:
        return env
    base = None
    try:
        from PySide6.QtCore import QStandardPaths
        g = QStandardPaths.writableLocation(QStandardPaths.GenericDataLocation)
        base = os.path.join(g, "FreeShape") if g else None
    except Exception:
        pass
    return os.path.normpath(os.path.join(base or os.path.expanduser("~/.freeshape"), "icons"))


def file_stem(name: str) -> str:
    """The file name for an icon: 'extrude', 'plugin_gridfinity' (for 'plugin:gridfinity') …"""
    return name.replace(":", "_")


def user_icon_path(name: str):
    """Your icon for `name` (an .svg or .png in the icons folder), or None."""
    import os
    d = user_icons_dir()
    for ext in (".svg", ".png"):
        path = os.path.join(d, file_stem(name) + ext)
        if os.path.isfile(path):
            return path
    return None


def builtin_icon(name: str, size: int = 32) -> QIcon:
    ic = QIcon()
    for scale in (1, 2):
        pm = QPixmap(size * scale, size * scale)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(size * scale / 32, size * scale / 32)
        draw(name, p)
        p.end()
        pm.setDevicePixelRatio(scale)
        ic.addPixmap(pm)
    return ic


@lru_cache(maxsize=None)
def icon(name: str, size: int = 32) -> QIcon:
    """The icon for a tool: yours from the icons folder if there is one, otherwise the built-in drawing. A plugin
    feature without its own icon gets the jigsaw piece."""
    path = user_icon_path(name)
    if path:
        ic = QIcon(path)
        if not ic.isNull():
            return ic
    return builtin_icon(name, size)


def constraint_badge(name: str, px: int = 14):
    """A sketch constraint's badge in the sketch (#160): its icon — yours, if the icons folder has one — as a pixmap
    px across; None if there is nothing to draw it from (it is then written as its glyph)."""
    if not name:
        return None
    name = BADGE_ICONS.get(name, name)
    try:
        ic = icon(name)
    except Exception:
        return None
    if ic.isNull():
        return None
    pm = ic.pixmap(px, px)
    return None if pm.isNull() else pm


def export_builtin(names, folder, size=64) -> int:
    """Write the built-in icons as PNGs (a starting point for your own); returns how many were written."""
    import os
    os.makedirs(folder, exist_ok=True)
    n = 0
    for name in sorted(set(names)):
        pm = builtin_icon(name, size).pixmap(size, size)
        if pm.save(os.path.join(folder, file_stem(name) + ".png")):
            n += 1
    with open(os.path.join(folder, "names.txt"), "w", encoding="utf-8") as fh:
        fh.write("Icon file names (add .svg or .png):\n\n" + "\n".join(file_stem(x) for x in sorted(set(names))) + "\n")
    return n



# ---------------------------------------------------------------------- a dialog's ✓ and ✕ (drawn, not font glyphs)
def _dialog_mark(kind: str, size: int) -> QIcon:
    """A clean tick (green) or cross (red) for a dialog's Accept / Cancel button, in the theme's colours: one
    smooth stroke with round ends, the same weight on every screen and font (the ✓ / ✕ characters weren't)."""
    from . import theme
    col = QColor(theme.OK_GREEN if kind == "ok" else theme.ERROR)
    ic = QIcon()
    for scale in (1, 2, 3):
        pm = QPixmap(size * scale, size * scale)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(size * scale / 24, size * scale / 24)
        pen = QPen(col, 2.6 if kind == "ok" else 2.4)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        if kind == "ok":
            path = QPainterPath(QPointF(5.0, 12.6))
            path.lineTo(QPointF(9.8, 17.2))
            path.lineTo(QPointF(19.0, 7.0))
            p.drawPath(path)
        else:
            p.drawLine(QPointF(6.5, 6.5), QPointF(17.5, 17.5))
            p.drawLine(QPointF(17.5, 6.5), QPointF(6.5, 17.5))
        p.end()
        pm.setDevicePixelRatio(scale)
        ic.addPixmap(pm)
    return ic


def dialog_button(btn, kind: str, size: int = 18):
    """Make a QToolButton a dialog's Accept ("ok") or Cancel ("cancel") button: the drawn tick / cross, a round
    tinted hover (see theme: #okButton / #cancelButton)."""
    from PySide6.QtCore import QSize
    btn.setObjectName("okButton" if kind == "ok" else "cancelButton")
    btn.setText("")
    btn.setIcon(_dialog_mark(kind, size))
    btn.setIconSize(QSize(size, size))
    btn.setFixedSize(size + 12, size + 12)
    btn.setAutoRaise(True)
    btn.setCursor(Qt.PointingHandCursor)
    return btn
