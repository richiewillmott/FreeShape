"""#145: Ctrl+C / Ctrl+V in a sketch, as Onshape: the selected curves are copied, and a paste puts a copy under the
mouse that follows it until a click puts it down (Esc takes it away). The copy keeps its own shape constraints and
dimensions, not those tying it to the rest, and can be pasted into another sketch."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402
import pytest  # noqa: E402

from freeshape.sketch import ORIGIN, Sketch  # noqa: E402
from freeshape.ui.sketcher import Sketcher  # noqa: E402
from test_drag_point_snap_117 import VP, _Ev, _screen, _sketcher  # noqa: E402


def _square():
    """A 10 mm square from the origin, its sides horizontal / vertical, its bottom 10 long, tied to the origin."""
    sk = Sketch()
    p = [sk.add_point(0, 0), sk.add_point(10, 0), sk.add_point(10, 10), sk.add_point(0, 10)]
    L = [sk.add_line(a, b) for a, b in zip(p, p[1:] + p[:1])]
    for ln, t in zip(L, ["horizontal", "vertical", "horizontal", "vertical"]):
        sk.add_constraint(t, ln)
    for a, b in zip(L, L[1:] + L[:1]):
        sk.add_constraint("coincident", sk.entities[a]["p2"], sk.entities[b]["p1"])
    sk.add_constraint("distance", L[0], value=10.0)
    sk.add_constraint("coincident", p[0], ORIGIN)
    return sk, L


def _move(s, uv):
    s.mouse_move(VP, *_screen(uv), _Ev())


def _click(s, uv):
    s.mouse_press(VP, *_screen(uv), _Ev())
    s.mouse_release(VP, *_screen(uv), _Ev(), False)


def _lines(sk):
    return [k for k, e in sk.entities.items() if e["type"] == "line"]


def _middle(sk, ids):
    pts = np.array([sk.P(q) for i in ids for q in sk.entity_points(i)])
    return (pts.min(axis=0) + pts.max(axis=0)) / 2


def test_copy_paste_follows_the_mouse_and_a_click_puts_it_down():
    sk, L = _square()
    s = _sketcher(sk)
    s.set_tool("select")
    s.selection = list(L)
    assert s.copy_selection() == 4
    _move(s, (30, 20))
    assert s.paste(VP) == 4
    new = [k for k in _lines(s.sk) if k not in L]
    assert len(new) == 4 and sorted(s.selection) == sorted(new)
    assert _middle(s.sk, new) == pytest.approx([30, 20])          # its middle under the mouse
    _move(s, (40, 25))
    assert _middle(s.sk, new) == pytest.approx([40, 25])          # … and following it
    _click(s, (40, 25))
    _move(s, (60, 60))
    assert _middle(s.sk, new) == pytest.approx([40, 25])          # put down: stays
    assert _middle(s.sk, L) == pytest.approx([5, 5])              # the original hasn't moved


def test_the_copy_keeps_its_shape_but_not_its_ties():
    sk, L = _square()
    s = _sketcher(sk)
    s.selection = list(L)
    s.copy_selection()
    _move(s, (30, 20))
    s.paste(VP)
    _click(s, (30, 20))
    new = set(_lines(s.sk)) - set(L)
    cons = [c for c in s.sk.constraints if any(r in new or any(r in s.sk.entity_points(n) for n in new)
                                               for r in c["refs"])]
    kinds = sorted(c["type"] for c in cons)
    assert kinds.count("horizontal") == 2 and kinds.count("vertical") == 2 and kinds.count("coincident") == 4
    assert kinds.count("distance") == 1                           # its size came too
    assert not any(ORIGIN in c["refs"] for c in cons)             # not its tie to the origin
    assert not s.sk.status.get("bad")


def test_esc_takes_a_paste_away_and_undo_steps_over_it():
    sk, L = _square()
    s = _sketcher(sk)
    s.selection = list(L)
    s.copy_selection()
    _move(s, (30, 20))
    s.paste(VP)
    s.escape()
    assert sorted(_lines(s.sk)) == sorted(L) and not s.redo_stack
    s.paste(VP)
    _click(s, (30, 20))
    s.undo()
    assert sorted(_lines(s.sk)) == sorted(L)


def test_paste_into_another_sketch():
    sk, L = _square()
    s = _sketcher(sk)
    s.selection = list(L)
    s.copy_selection()
    other = Sketch()
    c = other.add_circle(other.add_point(-20, -20), 3)
    t = _sketcher(other)
    _move(t, (50, 50))
    assert t.paste(VP) == 4
    _click(t, (50, 50))
    assert len(_lines(t.sk)) == 4 and c in t.sk.entities
    assert _middle(t.sk, _lines(t.sk)) == pytest.approx([50, 50])


def test_nothing_selected_copies_nothing():
    sk, L = _square()
    s = _sketcher(sk)
    Sketcher.CLIP = None
    s.selection = []
    assert s.copy_selection() == 0 and s.paste(VP) == 0


def test_ctrl_c_and_v_in_the_window_go_to_the_sketch():
    from freeshape.ui.viewport import Pick
    from test_nav import _window
    app, w, vp = _window()
    vp.set_selection([Pick("plane", ("std", "Top"))])
    w.start_sketch()
    s = w.sketcher
    a, b = s.sk.add_point(50, 0), s.sk.add_point(60, 0)
    ln = s.sk.add_line(a, b)
    s.changed(True)
    s.set_tool("select")
    s.selection = [ln]
    w.copy_features()
    w.paste_features()
    assert len(_lines(s.sk)) == 2 and s._paste is not None
    s.escape()
    assert len(_lines(s.sk)) == 1
    w.cancel_sketch()
