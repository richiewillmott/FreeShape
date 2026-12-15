"""#138: an angle dimension measures the angle of the corner it is placed in, as Onshape — in the issue's triangle,
placed inside near the origin it reads 37° (not the 143° between the lines' drawn directions), and typing 30 turns
the slanted line to 30°. Dragged into another corner it reads that corner's angle. It is drawn as an arc."""
import math
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402
import pytest  # noqa: E402

from freeshape.sketch import ORIGIN, Sketch  # noqa: E402
from test_drag_point_snap_117 import VP, _sketcher  # noqa: E402


def _triangle():
    """The issue's triangle, drawn with the line tool: (0,0) → (40,0) → (40,30) → back to (0,0), the bottom
    horizontal and the right side vertical, the start on the origin."""
    sk = Sketch()
    a, b, c = sk.add_point(0, 0), sk.add_point(40, 0), sk.add_point(40, 30)
    b2, c2, a2 = sk.add_point(40, 0), sk.add_point(40, 30), sk.add_point(0, 0)
    bottom, right, slant = sk.add_line(a, b), sk.add_line(b2, c), sk.add_line(c2, a2)
    for p, q in ((b, b2), (c, c2), (a2, a)):
        sk.add_constraint("coincident", p, q)
    sk.add_constraint("horizontal", bottom)
    sk.add_constraint("vertical", right)
    sk.add_constraint("coincident", a, ORIGIN)
    sk.add_constraint("distance", bottom, value=40.0)
    assert sk.solve()
    return sk, bottom, slant


def _angle_now(sk, c):
    s1, s2 = c.get("sides", [1, 1])
    e1, e2 = sk.entities[c["refs"][0]], sk.entities[c["refs"][1]]
    u1 = s1 * (sk.P(e1["p2"]) - sk.P(e1["p1"]))
    u2 = s2 * (sk.P(e2["p2"]) - sk.P(e2["p1"]))
    return math.degrees(math.acos(u1 @ u2 / np.linalg.norm(u1) / np.linalg.norm(u2)))


def test_the_issues_steps_it_reads_37_and_typing_30_works():
    sk, bottom, slant = _triangle()
    s = _sketcher(sk)
    c = s._create_dimension(bottom, slant, np.array([8.0, 2.0]))      # inside the triangle, near the origin
    assert c is not None and c["value"] == pytest.approx(math.degrees(math.atan2(30, 40)))   # 36.87°
    c["value"] = 30.0
    assert s.sk.solve() and not s.sk.status.get("bad")
    assert _angle_now(s.sk, c) == pytest.approx(30.0, abs=1e-6)
    pts = s.sk.points
    tip = max((pts[q] for q in pts), key=lambda q: q[1])
    assert tip[0] == pytest.approx(40) and tip[1] == pytest.approx(40 * math.tan(math.radians(30)))


def test_placed_in_the_other_corner_it_reads_that_angle():
    sk, bottom, slant = _triangle()
    s = _sketcher(sk)
    c = s._create_dimension(bottom, slant, np.array([-8.0, -2.0]))    # below left of the origin: the lines extended
    assert c["value"] == pytest.approx(math.degrees(math.atan2(30, 40)))
    c["value"] = 20.0
    assert s.sk.solve() and not s.sk.status.get("bad")
    assert _angle_now(s.sk, c) == pytest.approx(20.0, abs=1e-6)


def test_dragging_the_label_into_another_corner_reads_that_corner():
    from test_drag_point_snap_117 import _Ev, _screen
    sk, bottom, slant = _triangle()
    s = _sketcher(sk)
    c = s._create_dimension(bottom, slant, np.array([-8.0, 2.0]))     # 143°, left of the origin
    before = {k: list(v) for k, v in s.sk.points.items()}
    s.set_tool("select")
    s._drag = {"kind": "constraint", "id": c["id"], "start": np.array([-8.0, 2.0]), "pushed": False}
    s.mouse_drag(VP, *_screen((8.0, 2.0)), _Ev())                     # into the triangle
    k = next(k for k in s.sk.constraints if k["id"] == c["id"])
    assert k["value"] == pytest.approx(math.degrees(math.atan2(30, 40)))
    assert {q: list(v) for q, v in s.sk.points.items()} == before      # the geometry didn't move


def test_an_angle_saved_before_has_no_sides_and_keeps_its_meaning():
    sk, bottom, slant = _triangle()
    c = sk.add_constraint("angle", bottom, slant, value=143.13010235)  # (what older FreeShape measured)
    assert sk.solve() and not sk.status.get("bad")
    assert _angle_now(sk, c) == pytest.approx(143.13010235, abs=1e-6)


def test_it_is_drawn_as_an_arc_in_its_corner():
    from PySide6.QtGui import QFont, QFontMetricsF, QImage, QPainter
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    sk, bottom, slant = _triangle()
    s = _sketcher(sk)
    c = s._create_dimension(bottom, slant, np.array([8.0, 2.0]))

    def drawn(cc):
        img = QImage(800, 600, QImage.Format_RGB32)
        img.fill(0xFFFFFF)
        p = QPainter(img)
        s._draw_dimension(VP, p, cc, QFontMetricsF(QFont()))
        p.end()
        return img
    img = drawn(c)
    # a pixel of the arc: on the circle round the origin through the label, half way across the corner
    r = math.hypot(8, 2)
    half = math.radians(30)                                        # (clear of the label, at 13°)
    x, y = 400 + 10 * r * math.cos(half), 300 - 10 * r * math.sin(half)
    near = [img.pixelColor(int(x) + dx, int(y) + dy).lightness() for dx in range(-3, 4) for dy in range(-3, 4)]
    assert min(near) < 160
