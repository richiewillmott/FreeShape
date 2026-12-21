"""#175: Fix added what the sketch already held — a circle with a diameter got a radius too, and a sketch already fully
defined took a fix (and a radius) with no word. Now Fix adds only what holds something more; when nothing would, it
adds nothing, makes no undo step and says why."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from freeshape.sketch import ORIGIN  # noqa: E402
from test_line_cancel_116 import _sketch  # noqa: E402


def _select_then_fix(s, picks):
    """As from the toolbar: the picks selected, then the Fix tool."""
    s.set_tool("select")
    s.selection = list(picks)
    s.set_tool("fix")


def _cons(s):
    return sorted((c["type"], tuple(c["refs"])) for c in s.sk.constraints)


def _circle(s, centre=None, diameter=True):
    c = centre or s.sk.add_point(-60, 20)
    e = s.sk.add_circle(c, 33.3434)
    if diameter:
        s.sk.add_constraint("diameter", e, value=66.6867)
    s.sk.solve()
    return c, e


def test_a_circle_with_a_diameter_gets_its_centre_fixed_and_no_radius():
    app, w, vp, s = _sketch()
    c, e = _circle(s)
    undo = len(s.undo_stack)
    _select_then_fix(s, [e])
    assert _cons(s) == [("diameter", (e,)), ("fix", (c,))]
    assert s.sk.status["dof"] == 0 and len(s.undo_stack) == undo + 1
    assert s.tool == "select" and not s.selection


def test_a_free_circle_still_gets_a_fix_and_a_radius():
    app, w, vp, s = _sketch()
    c, e = _circle(s, diameter=False)
    _select_then_fix(s, [e])
    assert _cons(s) == [("fix", (c,)), ("radius", (e,))]
    assert s.sk.status["dof"] == 0


def test_fix_on_a_fully_defined_circle_adds_nothing_and_says_so():
    app, w, vp, s = _sketch()
    s._last_vp = vp
    c, e = _circle(s, centre=ORIGIN)                     # centred on the origin, with a diameter: fully defined
    assert s.sk.status["dof"] == 0
    before, undo = _cons(s), len(s.undo_stack)
    _select_then_fix(s, [e])
    assert _cons(s) == before and len(s.undo_stack) == undo
    assert "Fix adds nothing" in s._prompt_label
    assert s.tool == "select" and not s.selection


def test_fix_twice_adds_nothing_the_second_time():
    app, w, vp, s = _sketch()
    c, e = _circle(s)
    _select_then_fix(s, [e])
    once, undo = _cons(s), len(s.undo_stack)
    _select_then_fix(s, [e])
    assert _cons(s) == once and len(s.undo_stack) == undo


def test_a_line_with_one_end_fixed_gets_the_other_end_fixed():
    app, w, vp, s = _sketch()
    a, b = s.sk.add_point(0, 0), s.sk.add_point(20, 5)
    line = s.sk.add_line(a, b)
    s.sk.add_constraint("fix", a, value=[0.0, 0.0])
    s.sk.solve()
    _select_then_fix(s, [line])
    assert _cons(s) == [("fix", (a,)), ("fix", (b,))]
    assert s.sk.status["dof"] == 0


def test_undo_takes_back_the_whole_fix():
    app, w, vp, s = _sketch()
    c, e = _circle(s)
    before = _cons(s)
    _select_then_fix(s, [e])
    w.undo()
    assert _cons(s) == before
