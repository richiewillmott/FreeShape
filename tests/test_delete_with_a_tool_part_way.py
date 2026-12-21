"""Delete with a sketch tool part-way through (Ctrl+A selects with any tool): the tool starts again, as after Esc,
instead of going on from what was just deleted. Before, the Line tool looked for its deleted start on every mouse move,
paint and click (a KeyError); the other tools drew from a point that was gone, which left a sketch that no longer
solved; and a line held with the mouse went on being dragged. (A curve's end held with the mouse isn't deleted
at all since #168, so it stays held.)

The keys are handed over as the app gets them: Delete is a shortcut of the window (MainWindow._delete_key), while
Ctrl+A and Backspace (the delete key of a Mac) come to the view. QTest's key clicks aren't used for them: they go by
whichever window is active, which on a real display can be one that an earlier test left open."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtCore import QEvent, Qt  # noqa: E402
from PySide6.QtGui import QImage, QKeyEvent, QPainter  # noqa: E402

from freeshape.sketch import ORIGIN  # noqa: E402
from test_line_cancel_116 import _click, _counts, _sketch  # noqa: E402


class _Ev:
    def modifiers(self):
        return Qt.NoModifier


def _with_a_line(tool="line"):
    """A sketch on Top with one line drawn, from (60, 10) to (90, 10), and `tool` ready."""
    app, w, vp, s = _sketch()
    _click(app, vp, s, (60, 10))
    _click(app, vp, s, (90, 10))
    s.escape()
    s.set_tool(tool)
    app.processEvents()
    return app, w, vp, s


def _xy(vp, uv):
    x, y, _z = vp.cam.to_screen(np.array([uv[0], uv[1], 0.0]))
    return float(x), float(y)


def _key(vp, key, mods=Qt.NoModifier):
    """A key that comes to the view."""
    vp.keyPressEvent(QKeyEvent(QEvent.KeyPress, key, mods))


def _select_all_and_delete(app, w, vp):
    _key(vp, Qt.Key_A, Qt.ControlModifier)
    w._delete_key()                                         # (what the window's Delete shortcut runs)
    app.processEvents()


def _move_and_paint(vp, s, uv):
    """The mouse moves on and the view paints its overlay: both read what the tool has begun."""
    s.mouse_move(vp, *_xy(vp, uv), _Ev())
    img = QImage(vp.width(), vp.height(), QImage.Format_ARGB32)
    p = QPainter(img)
    try:
        s.draw_overlay(vp, p)
    finally:
        p.end()


def _three_clicks(app, vp, s):
    """Three clicks in empty space (as many as any tool here takes); what is in the sketch, and held, after them."""
    for uv in ((100, 60), (130, 80), (120, 100)):
        _move_and_paint(vp, s, uv)
        _click(app, vp, s, uv)
    return _counts(s), len(s.temp)


def _lone_points(s):
    used = {ORIGIN}
    for eid in s.sk.entities:
        used.update(s.sk.entity_points(eid))
    return [pid for pid in s.sk.points if pid not in used]


def _sound(s):
    """Every curve's points are there, and the sketch solves."""
    assert all(pid in s.sk.points for eid in s.sk.entities for pid in s.sk.entity_points(eid))
    s.sk.solve()


def test_delete_with_a_line_begun_ends_it_and_the_next_clicks_draw_a_new_line():
    app, w, vp, s = _with_a_line()
    _click(app, vp, s, (60, 40))                            # a line begun
    assert s.chain_anchor in s.sk.points
    _select_all_and_delete(app, w, vp)
    assert not s.sk.entities and list(s.sk.points) == [ORIGIN]
    _move_and_paint(vp, s, (100, 60))                       # (nothing looks for the start that went)
    _click(app, vp, s, (100, 60))
    _click(app, vp, s, (120, 80))
    assert s.tool == "line"                                 # still the Line tool, which started again:
    assert len(s.sk.entities) == 1 and len(s.sk.points) == 3                # one new line, between the new clicks
    _sound(s)


def test_undoing_that_delete_brings_the_drawing_back_without_the_lines_start():
    app, w, vp, s = _with_a_line()
    before, undo = _counts(s), len(s.undo_stack)
    _click(app, vp, s, (60, 40))
    _select_all_and_delete(app, w, vp)
    w.undo()
    assert _counts(s) == before and not _lone_points(s)     # (the line that was there, and no start point left over)
    assert len(s.undo_stack) == undo                        # (Delete was one step: the click's own went with the click)


def test_delete_with_a_chain_going_on_ends_the_chain():
    app, w, vp, s = _with_a_line()
    _click(app, vp, s, (60, 40))
    _click(app, vp, s, (80, 40))                            # a segment drawn: the next would go on from its end
    assert s.chain_anchor in s.sk.points
    _select_all_and_delete(app, w, vp)
    _move_and_paint(vp, s, (100, 60))
    _click(app, vp, s, (100, 60))
    _click(app, vp, s, (120, 80))
    assert len(s.sk.entities) == 1 and len(s.sk.points) == 3                # (one new line, between the new clicks)
    _sound(s)


@pytest.mark.parametrize("tool, first", [("rect", (90, 10)), ("center_rect", (90, 10)), ("rect3", (90, 10)),
                                          ("circle", (90, 10)), ("arc3", (90, 10)), ("arc_tan", (90, 10)),
                                          ("line_mid", (75, 10))])
def test_a_tool_begun_on_something_that_is_deleted_starts_again(tool, first):
    """Its first click snapped to the line's end (the midpoint line's: to the line's middle), which then goes. The
    clicks that follow draw just what they draw in an empty sketch."""
    app, w, vp, s = _with_a_line(tool)
    _click(app, vp, s, first)
    assert s.temp                                           # (the tool holds its first click)
    _select_all_and_delete(app, w, vp)
    drawn = _three_clicks(app, vp, s)
    _sound(s)
    app, w, vp, s = _sketch()
    s.set_tool(tool)
    assert drawn == _three_clicks(app, vp, s)


def test_deleting_only_what_the_lines_first_click_made_is_no_undo_step():
    """Sketching on a face, a first click on the face's edge makes a construction copy of that edge. Select all and
    Delete then has nothing to delete but that copy, which goes with the click."""
    app, w, vp, s = _sketch(on_face=True)
    before, undo = _counts(s), len(s.undo_stack)
    _click(app, vp, s, (13, 0), z=10)                       # on the face's front edge
    assert len(s.sk.entities) == before[1] + 1
    _select_all_and_delete(app, w, vp)
    assert _counts(s) == before and len(s.undo_stack) == undo
    assert s.chain_anchor is None and not s.selection
    w.cancel_sketch()


def _held(at):
    """The line, with Select; the mouse pressed on `at` (which selects what is there) and not let go."""
    app, w, vp, s = _with_a_line("select")
    x, y = _xy(vp, at)
    s.mouse_move(vp, x, y, _Ev())
    s.mouse_press(vp, x, y, _Ev())
    return app, w, vp, s, x, y


def test_delete_while_the_mouse_holds_a_line_lets_go_of_it():
    app, w, vp, s, x, y = _held((75, 10))
    undo = len(s.undo_stack)
    _key(vp, Qt.Key_Backspace)
    assert not s.sk.entities and len(s.undo_stack) == undo + 1
    s.mouse_drag(vp, x + 40, y + 30, _Ev())                 # the mouse moves on, still pressed
    s.mouse_release(vp, x + 40, y + 30, _Ev(), True)
    assert len(s.undo_stack) == undo + 1                    # (no drag of what is gone, and no undo step for one)
    _sound(s)


def test_delete_while_the_mouse_holds_a_lines_end_keeps_it_held():
    """A curve's end isn't deleted on its own (#168): Backspace does nothing to the sketch, and the end goes on
    following the mouse."""
    app, w, vp, s, x, y = _held((90, 10))
    before, undo = _counts(s), len(s.undo_stack)
    (end,) = [pid for pid in s.sk.points if np.allclose(s.sk.points[pid], (90, 10), atol=1e-6)]
    _key(vp, Qt.Key_Backspace)
    assert _counts(s) == before and len(s.undo_stack) == undo                # (the line stays; no undo step)
    s.mouse_drag(vp, x + 40, y + 30, _Ev())                 # the mouse moves on, still pressed
    assert np.hypot(*np.subtract(_xy(vp, s.sk.points[end]), (x + 40, y + 30))) < 2.0      # (the end came along)
    s.mouse_release(vp, x + 40, y + 30, _Ev(), True)
    assert _counts(s) == before
    _sound(s)


def test_delete_with_select_and_nothing_begun_is_as_before():
    app, w, vp, s = _with_a_line("select")
    before, undo = _counts(s), len(s.undo_stack)
    s.selection = list(s.sk.entities)
    _key(vp, Qt.Key_Delete)
    assert not s.sk.entities and not s.selection and len(s.undo_stack) == undo + 1
    w.undo()
    assert _counts(s) == before
