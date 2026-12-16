"""Sketch fixes:
#167 — a Tangent with the circle picked before the line was quietly ignored.
#170 / #168 — Delete on a curve's end or centre point deleted the curve; and lines drawn joined share one point, with
no constraint to delete to pull them apart. Now Delete on such a point takes its constraints away and pulls apart the
curves that meet there, and the curves stay.
#141 — Equal (Parallel, Perpendicular, Concentric, Tangent too) changes the second pick to suit the first, as Onshape,
instead of both meeting half way."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402
import pytest  # noqa: E402

from freeshape.sketch import ORIGIN, Sketch  # noqa: E402
from test_drag_point_snap_117 import VP, _Ev, _screen, _sketcher  # noqa: E402


# ---- #167

def _gap(sk, ln, circ):
    """How far the circle is from touching the line (drawn on and on): 0 when tangent."""
    a, b = sk.P(sk.entities[ln]["p1"]), sk.P(sk.entities[ln]["p2"])
    c = sk.P(sk.entities[circ]["c"])
    d = b - a
    dist = abs(d[0] * (c - a)[1] - d[1] * (c - a)[0]) / np.linalg.norm(d)
    return abs(dist - sk.radius(circ))


@pytest.mark.parametrize("circle_first", [True, False])
def test_tangent_works_whichever_is_picked_first(circle_first):
    sk = Sketch()
    ln = sk.add_line(sk.add_point(-20, -20), sk.add_point(-20, 20))
    circ = sk.add_circle(sk.add_point(10, 10), 5)
    s = _sketcher(sk)
    assert s._apply_constraint("tangent", [circ, ln] if circle_first else [ln, circ])
    assert _gap(s.sk, ln, circ) < 1e-6 and not s.sk.status.get("bad")


def test_a_saved_circle_first_tangent_is_met_when_solved():
    sk = Sketch()
    ln = sk.add_line(sk.add_point(-20, -20), sk.add_point(-20, 20))
    circ = sk.add_circle(sk.add_point(10, 10), 5)
    sk.add_constraint("tangent", circ, ln)                      # (as files made with the circle first have it)
    assert sk.solve()
    assert _gap(sk, ln, circ) < 1e-6


# ---- #170 / #168: as Onshape, Delete on a curve's end or centre point does nothing (no curve or constraint goes);
# hovering the point shows its Coincident / Point-on badges and, where curves meet, a join badge — deleting that pulls
# them apart, deleting a Coincident badge takes away just that one

def _chain():
    """Two lines drawn with the line tool, joined at (10, 0): one shared point, H and V constraints."""
    s = _sketcher(Sketch())
    s.set_tool("line")
    for uv in ((0, 0), (10, 0), (10, 10)):
        s.mouse_press(VP, *_screen(uv), _Ev())
        s.mouse_release(VP, *_screen(uv), _Ev(), False)
    s.escape()
    s.set_tool("select")
    lines = [k for k, e in s.sk.entities.items() if e["type"] == "line"]
    corner = s.sk.entities[lines[0]]["p2"]
    assert s.sk.entities[lines[1]]["p1"] == corner
    return s, lines, corner


def _badges(s, hover):
    """Draw the sketch with the mouse over `hover`: the ids of the badges drawn."""
    from PySide6.QtGui import QImage, QPainter
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    s.hover = hover
    s._glyph_rects = []
    img = QImage(800, 600, QImage.Format_ARGB32)
    p = QPainter(img)
    s.draw_overlay(_DrawVP(), p)
    p.end()
    return [cid for _r, cid in s._glyph_rects]


class _DrawVP:
    """Enough of a view to draw a sketch's overlay on (10 px per mm, origin at (400, 300))."""
    from test_drag_point_snap_117 import _Cam as _C
    cam = _C()
    cam.scale = 0.1

    def width(self):
        return 800

    def height(self):
        return 600

    def ray_plane(self, x, y, plane):
        return ((x - 400) / 10, (300 - y) / 10, 0)

    def __getattr__(self, name):
        return lambda *a, **k: None


def test_deleting_a_lines_end_point_does_nothing():
    sk = Sketch()
    a, b = sk.add_point(0, 0), sk.add_point(10, 0)
    ln = sk.add_line(a, b)
    on_origin = sk.add_constraint("coincident", a, ORIGIN)
    s = _sketcher(sk)
    s._last_vp = VP
    s.selection = [a]
    s.delete_selection()
    assert ln in s.sk.entities and on_origin in s.sk.constraints       # nothing went …
    assert s.flashed and not s.undo_stack                               # … and it said how to
    s.selection = [ln]
    s.delete_selection()
    assert ln not in s.sk.entities                                      # (the line itself still goes)


def test_deleting_a_circles_centre_does_nothing():
    sk = Sketch()
    c = sk.add_point(0, 0)
    circ = sk.add_circle(c, 5)
    k = sk.add_constraint("coincident", c, ORIGIN)
    s = _sketcher(sk)
    s.selection = [c]
    s.delete_selection()
    assert circ in s.sk.entities and k in s.sk.constraints


def test_hovering_a_joined_corner_shows_its_join_and_deleting_that_pulls_the_lines_apart():
    from freeshape.ui.sketcher import JOIN
    s, lines, corner = _chain()
    fix = s.sk.add_constraint("fix", corner, value=[10.0, 0.0])        # (a constraint on the corner: it stays)
    assert JOIN + corner not in _badges(s, None)                        # not drawn at every corner …
    assert JOIN + corner in _badges(s, corner)                          # … but for the corner under the mouse
    assert JOIN + corner in _badges(s, JOIN + corner)                   # (and still once the mouse is on it)
    s.selection = [JOIN + corner]
    s.delete_selection()
    e0, e1 = (s.sk.entities[k] for k in lines)
    assert e0["p2"] != e1["p1"] and s.sk.P(e0["p2"]) == pytest.approx(s.sk.P(e1["p1"]))
    assert fix in s.sk.constraints
    assert sorted(c["type"] for c in s.sk.constraints) == ["fix", "horizontal", "vertical"]
    s.undo()
    assert s.sk.entities[lines[0]]["p2"] == s.sk.entities[lines[1]]["p1"]   # undo joins them again


def test_a_coincident_badge_shows_on_hover_and_deletes_alone():
    sk = Sketch()
    a, b = sk.add_point(0, 0), sk.add_point(10, 0)
    ln = sk.add_line(a, b)
    k = sk.add_constraint("coincident", a, ORIGIN)
    h = sk.add_constraint("horizontal", ln)
    s = _sketcher(sk)
    assert k["id"] not in _badges(s, None) and k["id"] in _badges(s, a)
    s.selection = [k["id"]]
    s.delete_selection()
    assert k not in s.sk.constraints and h in s.sk.constraints and ln in s.sk.entities


# ---- #141

@pytest.mark.parametrize("small_first", [True, False])
def test_equal_gives_the_second_the_first_ones_size(small_first):
    sk = Sketch()
    c1 = sk.add_circle(sk.add_point(0, 0), 5)
    c2 = sk.add_circle(sk.add_point(30, 0), 10)
    s = _sketcher(sk)
    s._apply_constraint("equal", [c1, c2] if small_first else [c2, c1])
    want = 5.0 if small_first else 10.0
    assert s.sk.radius(c1) == pytest.approx(want, abs=1e-6) and s.sk.radius(c2) == pytest.approx(want, abs=1e-6)


def test_parallel_turns_the_second_line_not_the_first():
    sk = Sketch()
    a = sk.add_line(sk.add_point(0, 0), sk.add_point(10, 2))
    b = sk.add_line(sk.add_point(0, 10), sk.add_point(10, 18))
    s = _sketcher(sk)
    before = np.concatenate([s.sk.P(q) for q in s.sk.entity_points(a)])
    s._apply_constraint("parallel", [a, b])
    after = np.concatenate([s.sk.P(q) for q in s.sk.entity_points(a)])
    assert after == pytest.approx(before, abs=1e-3)
    d1 = s.sk.P(s.sk.entities[a]["p2"]) - s.sk.P(s.sk.entities[a]["p1"])
    d2 = s.sk.P(s.sk.entities[b]["p2"]) - s.sk.P(s.sk.entities[b]["p1"])
    assert abs(d1[0] * d2[1] - d1[1] * d2[0]) < 1e-6


def test_a_points_badges_stay_while_the_mouse_crosses_its_curve_to_them():
    """#168 follow-up: on its way from the corner to its join badge the mouse crosses a line; the badge stayed only
    while the mouse was on the corner or the badge, so it vanished there and the line lit up instead."""
    from freeshape.ui.sketcher import JOIN
    s, lines, corner = _chain()
    assert JOIN + corner in _badges(s, corner)                          # on the corner (at (500, 300) on screen)
    s._mouse_xy = (506, 306)                                            # between it and its badge, on the line
    assert JOIN + corner in _badges(s, lines[0])                        # the badge stays
    s._mouse_xy = (450, 300)                                            # further along the line
    assert JOIN + corner not in _badges(s, lines[0])                    # now it goes
    _badges(s, corner)
    vp = _DrawVP()
    vp.sketches, vp.hover_pick = [], None
    s._mouse_move(vp, 506, 306, None)
    assert s.hover is None                                              # the line doesn't light up on the way …
    s._mouse_move(vp, 450, 301, None)
    assert s.hover in lines                                             # … but does further along
