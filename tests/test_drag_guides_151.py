"""#151: a point dragged with Select and let go on a yellow horizontal / vertical guide is constrained to the point
the guide comes from, as a point drawn there is; and while it is dragged its marker sits on the point itself, not on
the mouse, when its constraints keep it from going there."""
import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
from test_drag_point_snap_117 import VP, _drag, _Ev, _ids, _new, _screen, _sketcher  # noqa: E402

import numpy as np  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402

from freeshape.sketch import ORIGIN, Sketch  # noqa: E402


def _two_circles():
    """Equal circles centred on a (10, 10) and b (30, 18)."""
    sk = Sketch()
    a, b = sk.add_point(10, 10), sk.add_point(30, 18)
    c1, c2 = sk.add_circle(a, 5), sk.add_circle(b, 3)
    sk.add_constraint("diameter", c1, value=10)
    sk.add_constraint("equal", c1, c2)
    return sk, a, b, c1


def _drag_awake(s, ref, frm, to):
    """Drag from frm to `to` with the guides of `ref` already awake, as if the mouse had just passed over it."""
    s.set_tool("select")
    s._acquire_source(ref)
    s.mouse_press(VP, *_screen(frm), _Ev())
    s.mouse_drag(VP, *_screen(to), _Ev())
    shown = list(s.infer_hits)
    s.mouse_release(VP, *_screen(to), _Ev(), True)
    return shown


OVER_A = [(20, 14), (10.1, 10.1)]                        # (passing over a's centre wakes its guides)


@pytest.mark.parametrize("to, ctype, k", [((28, 10.2), "horizontal", 1), ((10.2, 28), "vertical", 0)])
def test_let_go_on_a_guide_the_centre_is_constrained(to, ctype, k):
    sk, a, b, _c = _two_circles()
    s = _sketcher(sk)
    before = _ids(s)
    _drag(s, (30, 18), to, via=OVER_A)
    assert _new(s, before) == [(ctype, [a, b])]
    assert not s.sk.status.get("bad")
    _drag(s, s.sk.points[b], (25, 26))                   # it stays level (or above) when dragged again
    assert abs(s.sk.points[a][k] - s.sk.points[b][k]) < 1e-5


def test_on_two_guides_both_are_added_and_one_undo_takes_them_back():
    sk, a, b, _c = _two_circles()
    q = sk.add_point(28, 25)
    sk.add_point_entity(q)
    s = _sketcher(sk)
    before = _ids(s)
    _drag(s, (30, 18), (28.2, 10.2), via=OVER_A + [(20, 20), (28.1, 24.9), (28.1, 18)])
    assert sorted(_new(s, before)) == [("horizontal", [a, b]), ("vertical", [q, b])]
    s.undo()
    assert _ids(s) == before
    assert np.allclose(s.sk.points[b], [30, 18], atol=1e-6)


def test_off_the_guides_or_with_shift_nothing_is_added():
    for to, ev in (((28, 14), _Ev()), ((28, 10.2), _Ev(Qt.ShiftModifier))):
        sk, _a, _b, _c = _two_circles()
        s = _sketcher(sk)
        before = _ids(s)
        _drag(s, (30, 18), to, ev=ev, via=OVER_A)
        assert _new(s, before) == []


def test_already_level_it_isnt_constrained_twice():
    sk, a, b, _c = _two_circles()
    sk.add_constraint("fix", a, value=[10, 10])
    sk.add_constraint("horizontal", a, b)
    s = _sketcher(sk)
    before = _ids(s)
    assert _drag_awake(s, a, s.sk.points[b], (35, 10.2))             # the guide does show
    assert _new(s, before) == []
    assert not s.sk.status.get("bad")


def test_a_guide_the_point_cant_reach_shows_and_adds_nothing():
    """b is held level with the origin; the guide from q, 15 up, isn't one it can follow."""
    sk = Sketch()
    b = sk.add_point(30, 0)
    sk.add_circle(b, 3)
    sk.add_constraint("horizontal", ORIGIN, b)
    q = sk.add_point(10, 15)
    sk.add_point_entity(q)
    s = _sketcher(sk)
    before = _ids(s)
    assert _drag_awake(s, q, (30, 0), (35, 15.2)) == []
    assert _new(s, before) == []
    assert abs(s.sk.points[b][1]) < 1e-6


def test_the_marker_stays_on_a_point_held_by_its_constraints():
    sk = Sketch()
    b = sk.add_point(30, 0)
    sk.add_circle(b, 3)
    sk.add_constraint("horizontal", ORIGIN, b)
    s = _sketcher(sk)
    s.set_tool("select")
    s.mouse_press(VP, *_screen((30, 0)), _Ev())
    s.mouse_drag(VP, *_screen((36, 15)), _Ev())
    assert np.allclose(s.cursor_uv, s.sk.points[b]) and np.allclose(s.cursor_uv, [36, 0], atol=1e-3)


def test_a_point_isnt_lined_up_with_itself():
    sk, _a, b, _c = _two_circles()
    s = _sketcher(sk)
    before = _ids(s)
    assert _drag_awake(s, b, (30, 18), (40, 18.2)) == []
    assert _new(s, before) == []


def test_level_with_a_lines_middle_holds_it_to_the_midpoint():
    sk, _a, b, _c = _two_circles()
    p, q = sk.add_point(50, 20), sk.add_point(50, 40)
    line = sk.add_line(p, q)
    s = _sketcher(sk)
    before = _ids(s)
    assert _drag_awake(s, ("mid", line), (30, 18), (32, 30.2))
    new = _new(s, before)
    mid = next(refs[0] for t, refs in new if t == "midpoint")
    assert ("horizontal", [mid, b]) in new and len(new) == 2
    assert abs(s.sk.points[b][1] - (s.sk.points[p][1] + s.sk.points[q][1]) / 2) < 1e-5
