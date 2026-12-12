"""#117: a sketch point dragged with Select snaps to points, curves and midpoints as a point being drawn does, and is
held there when let go: coincident with a point, on a curve, at a midpoint. Shift drags without snapping; a point
never snaps to its own curves; and nothing is added where the sketch's other constraints won't allow it."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402

from freeshape import kernel as K  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402
from freeshape.ui.sketcher import Sketcher  # noqa: E402


class _Cam:
    scale = 1.0

    def to_screen(self, w):                      # 10 px per mm, origin at (400, 300), y up
        return (w[0] * 10 + 400, 300 - w[1] * 10, 0)


class _ViewportStub:
    cam = _Cam()

    def ray_plane(self, x, y, plane):
        return ((x - 400) / 10, (300 - y) / 10, 0)


VP = _ViewportStub()


class _Ev:
    def __init__(self, mods=Qt.NoModifier):
        self.mods = mods

    def modifiers(self):
        return self.mods


def _screen(uv):
    return 400 + uv[0] * 10, 300 - uv[1] * 10


def _sketcher(sk):
    sk.solve()
    s = Sketcher(K.std_plane("Top"), sk, "f1", lambda *a: None)
    s._offer_dims = lambda *a, **k: None
    s.flashed = []
    s._flash = lambda vp, msg: s.flashed.append(msg)
    return s


def _drag(s, frm, to, ev=None, via=()):
    """Press on frm, move through `via` (uv points) to `to`, and let go there."""
    ev = ev or _Ev()
    s.set_tool("select")
    s.mouse_press(VP, *_screen(frm), ev)
    for q in list(via) + [to]:
        s.mouse_drag(VP, *_screen(q), ev)
    s.mouse_release(VP, *_screen(to), ev, True)


def _new(s, before):
    return [(c["type"], c["refs"]) for c in s.sk.constraints if c["id"] not in before]


def _ids(s):
    return {c["id"] for c in s.sk.constraints}


def _line_and_arc():
    """A line from (0, 5) to (20, 5) (clear of the sketch origin), and a separate arc (centre (40, 20), ends (50, 20) and (30, 20))."""
    sk = Sketch()
    a, b = sk.add_point(0, 5), sk.add_point(20, 5)
    line = sk.add_line(a, b)
    c, p1, p2 = sk.add_point(40, 20), sk.add_point(50, 20), sk.add_point(30, 20)
    arc = sk.add_arc(c, p1, p2)
    return sk, dict(a=a, b=b, line=line, c=c, p1=p1, p2=p2, arc=arc)


def test_an_arc_end_dragged_onto_a_line_end_is_coincident_with_it():
    sk, i = _line_and_arc()
    s = _sketcher(sk)
    before = _ids(s)
    _drag(s, (30, 20), (20.3, 5.2))                   # let go a few pixels from the line's end
    assert _new(s, before) == [("coincident", [i["p2"], i["b"]])]
    assert np.allclose(s.sk.points[i["p2"]], s.sk.points[i["b"]], atol=1e-4)
    assert not s.sk.status.get("bad")


def test_it_snaps_while_dragging_not_only_on_let_go():
    sk, i = _line_and_arc()
    s = _sketcher(sk)
    s.set_tool("select")
    s.mouse_press(VP, *_screen((30, 20)), _Ev())
    s.mouse_drag(VP, *_screen((20.3, 5.2)), _Ev())
    assert s._dragging_point() and s.snap_info == ("point", i["b"])
    assert np.allclose(s.sk.points[i["p2"]], [20, 5], atol=1e-4)        # sits on it, not a few pixels off
    s.mouse_release(VP, *_screen((20.3, 5.2)), _Ev(), True)
    assert s.snap_info is None and not s._dragging_point()


def test_dragged_onto_a_curve_it_stays_on_it():
    sk, i = _line_and_arc()
    s = _sketcher(sk)
    before = _ids(s)
    _drag(s, (30, 20), (4, 5.2))                     # on the line, away from its ends and middle
    assert _new(s, before) == [("point_on", [i["p2"], i["line"]])]
    assert abs(s.sk.points[i["p2"]][1] - 5) < 1e-4
    # it's held there: moving the line keeps the arc's end on it
    _drag(s, (16, 5), (16, 10))
    q = np.array(s.sk.points[i["p2"]])
    a, b = np.array(s.sk.points[i["a"]]), np.array(s.sk.points[i["b"]])
    d = b - a
    assert abs(d[0] * (q - a)[1] - d[1] * (q - a)[0]) / np.linalg.norm(d) < 1e-4


def test_dragged_onto_a_lines_middle_it_is_held_at_the_midpoint():
    sk, i = _line_and_arc()
    s = _sketcher(sk)
    before = _ids(s)
    _drag(s, (30, 20), (10.2, 5.2))
    assert _new(s, before) == [("midpoint", [i["p2"], i["line"]])]
    assert np.allclose(s.sk.points[i["p2"]], [10, 5], atol=1e-4)


def test_let_go_in_empty_space_nothing_is_added():
    sk, i = _line_and_arc()
    s = _sketcher(sk)
    before = _ids(s)
    _drag(s, (30, 20), (30, 35))
    assert _new(s, before) == []
    assert np.allclose(s.sk.points[i["p2"]][1], 35, atol=0.5)


def test_shift_drags_without_snapping():
    sk, i = _line_and_arc()
    s = _sketcher(sk)
    before = _ids(s)
    _drag(s, (30, 20), (20.3, 5.2), ev=_Ev(Qt.ShiftModifier))
    assert _new(s, before) == []
    assert not np.allclose(s.sk.points[i["p2"]], s.sk.points[i["b"]], atol=1e-3)


def test_a_point_doesnt_snap_to_its_own_curve():
    sk, i = _line_and_arc()
    s = _sketcher(sk)
    before = _ids(s)
    _drag(s, (20, 5), (0.2, 5.2))                    # the line's end onto its own start: not joined
    assert _new(s, before) == []
    _drag(s, (50, 20), (40.2, 20.1))                 # an arc's end onto its own centre: not joined
    assert _new(s, before) == []


def test_not_joined_where_the_other_constraints_dont_allow_it():
    """The line is horizontal from a fixed (0, 0); a fixed point sits above its end. Dropped there, the end can't
    meet it: no coincident is added, and the sketch still solves."""
    sk = Sketch()
    a, b = sk.add_point(0, 0), sk.add_point(20, 0)
    line = sk.add_line(a, b)
    sk.add_constraint("horizontal", line)
    sk.add_constraint("fix", a, value=[0, 0])
    q = sk.add_point_entity(sk.add_point(30, 10))
    qp = sk.entities[q]["p"] if "p" in sk.entities[q] else sk.entity_points(q)[0]
    sk.add_constraint("fix", qp, value=[30, 10])
    s = _sketcher(sk)
    before = _ids(s)
    _drag(s, (20, 0), (30, 10.1))
    assert _new(s, before) == []
    assert s.flashed and "constraints" in s.flashed[-1]
    assert not s.sk.status.get("bad")


def test_one_undo_takes_back_the_drag_and_the_join():
    sk, i = _line_and_arc()
    s = _sketcher(sk)
    before = _ids(s)
    _drag(s, (30, 20), (20.3, 5.2))
    assert _new(s, before)
    s.undo()
    assert _ids(s) == before
    assert np.allclose(s.sk.points[i["p2"]], [30, 20], atol=1e-4)


def test_drawing_still_snaps_and_joins_as_before():
    """(_point_at was split to share the snapping with drags.)"""
    sk, i = _line_and_arc()
    s = _sketcher(sk)
    s.set_tool("line")
    for q in ((4, 5.2), (4, 15)):
        s.mouse_move(VP, *_screen(q), _Ev())
        s.mouse_press(VP, *_screen(q), _Ev())
    start = next(e["p1"] for eid, e in s.sk.entities.items() if e["type"] == "line" and eid != i["line"])
    assert ("point_on", [start, i["line"]]) in [(c["type"], c["refs"]) for c in s.sk.constraints]
