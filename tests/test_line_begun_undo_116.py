"""#116, the ways a begun line's start point could still come back: Undo with a line begun kept the click as a step
to redo, and a double-click on a dimension with the Line tool edited it with a line begun, so the edit's undo step had
the lone start in it. Now Undo drops a begun line first (and then takes the last change back, as in Onshape, and as
with any other tool's first click), and the double-click's first click is taken back before the dimension's box
opens."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QImage, QPainter  # noqa: E402

from freeshape.sketch import ORIGIN  # noqa: E402
from test_line_cancel_116 import _click, _counts, _sketch  # noqa: E402


class _Ev:
    def modifiers(self):
        return Qt.NoModifier


def _with_a_line():
    """A sketch on Top with one line drawn, from (60, 10) to (90, 10), and the Line tool ready for the next."""
    app, w, vp, s = _sketch()
    _click(app, vp, s, (60, 10))
    _click(app, vp, s, (90, 10))
    s.escape()
    s.set_tool("line")
    app.processEvents()
    return app, w, vp, s


def _lone_points(s):
    used = {ORIGIN}
    for eid in s.sk.entities:
        used.update(s.sk.entity_points(eid))
    return [pid for pid in s.sk.points if pid not in used]


def test_undo_with_a_line_begun_drops_it_and_takes_the_last_change_back():
    app, w, vp, s = _sketch()
    empty = _counts(s)
    _click(app, vp, s, (60, 10))
    _click(app, vp, s, (90, 10))
    s.escape()
    s.set_tool("line")
    drawn = _counts(s)
    _click(app, vp, s, (60, 40))                            # the next line begun
    w.undo()
    assert _counts(s) == empty and not s.undo_stack         # (the begun line, and the line drawn before it)
    assert s.chain_anchor is None and s.tool == "line"
    w.redo()
    assert _counts(s) == drawn and not _lone_points(s)      # redo: the drawn line, and no start point with it
    assert not s.redo_stack


def test_undo_with_nothing_but_a_line_begun_just_drops_it():
    app, w, vp, s = _sketch()
    empty = _counts(s)
    _click(app, vp, s, (60, 40))
    w.undo()
    assert _counts(s) == empty and not s.undo_stack and not s.redo_stack    # (and nothing to redo)
    w.redo()
    assert _counts(s) == empty


def test_undo_with_a_chain_going_on_takes_its_last_line_back_as_before():
    app, w, vp, s = _with_a_line()
    drawn = _counts(s)
    _click(app, vp, s, (60, 40))
    _click(app, vp, s, (80, 40))                            # a segment drawn: the chain goes on from its end
    w.undo()
    assert _counts(s) == drawn and not _lone_points(s)
    w.redo()
    assert len(s.sk.entities) == 2 and not _lone_points(s)


def test_a_double_click_on_a_dimension_with_the_line_tool_begins_no_line():
    app, w, vp, s = _with_a_line()
    lid = next(iter(s.sk.entities))
    c = s.sk.add_constraint("distance", lid, value=30.0)
    c["pos"] = [75.0, 20.0]
    s.sk.solve()
    img = QImage(vp.width(), vp.height(), QImage.Format_ARGB32)
    p = QPainter(img)
    try:
        s.draw_overlay(vp, p)                               # (a paint lays out the dimension's label)
    finally:
        p.end()
    at = s._dim_rects[c["id"]].center()
    x, y = at.x(), at.y()
    before, undo = _counts(s), len(s.undo_stack)
    s.mouse_move(vp, x, y, _Ev())                           # a double-click, as Qt hands it over: a press, a let-go,
    s.mouse_press(vp, x, y, _Ev())                          # the double-click, a let-go
    s.mouse_release(vp, x, y, _Ev(), False)
    assert s.chain_anchor is not None                       # (its first click begins a line, as any click does)
    s.double_click(vp, x, y, _Ev())
    s.mouse_release(vp, x, y, _Ev(), False)
    app.processEvents()
    assert s._editor is not None                            # the dimension's box is open, with no line begun:
    assert s.chain_anchor is None and _counts(s) == before and len(s.undo_stack) == undo
    s._editor.setText("40")
    s._editor.returnPressed.emit()
    app.processEvents()
    ends = [s.sk.P(s.sk.entities[lid][k]) for k in ("p1", "p2")]
    assert abs(abs(ends[1][0] - ends[0][0]) - 40) < 1e-6    # (the line is 40 long now)
    assert len(s.undo_stack) == undo + 1
    w.undo()                                                # undoing the edit brings back no start point
    assert _counts(s) == before and not _lone_points(s)
    assert next(k for k in s.sk.constraints if k["id"] == c["id"])["value"] == 30.0
