"""#106: in the dimension tool the pointer is a cross with a dimension mark, and the line, circle or point a click
would dimension lights up as the mouse goes over it, as Onshape does. Drawing tools show a plain cross."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QCursor  # noqa: E402

from freeshape.ui.sketcher import dimension_cursor  # noqa: E402
from test_sketch_quick_tools import VP, _Ev, _sketcher  # noqa: E402


def test_each_tool_has_its_pointer():
    s = _sketcher()
    assert s.cursor() == Qt.ArrowCursor                       # selecting
    s.set_tool("line")
    assert s.cursor() == Qt.CrossCursor
    s.set_tool("dimension")
    cur = s.cursor()
    assert isinstance(cur, QCursor) and cur is dimension_cursor() and not cur.pixmap().isNull()
    assert cur.hotSpot().x() == 8 and cur.hotSpot().y() == 8


def test_the_line_a_click_would_dimension_lights_up():
    s = _sketcher()
    line = s.sk.add_line(s.sk.add_point(0, 0), s.sk.add_point(40, 0))
    s.set_tool("dimension")
    had = "pick" in vars(VP)
    VP.pick = lambda x, y, kinds=None: None                   # (no parts in the view to pick edges of)
    try:
        x, y = s.scr(VP, np.array([20.0, 0.0]))
        s.mouse_move(VP, x, y, _Ev())
        assert s.hover == line
        x, y = s.scr(VP, np.array([20.0, 30.0]))              # off it: nothing lit
        s.mouse_move(VP, x, y, _Ev())
        assert s.hover is None
    finally:
        if not had:
            del VP.pick


def test_the_cross_stays_while_drawing_on_past_an_offered_dimension():
    """After a line, a box offers its length; drawing carries on past it, so the pointer stays a cross (it used
    to turn into an arrow from the second line on)."""
    s = _sketcher()
    s._make_editor = lambda vp, x, y, text: _box(text)
    s.set_tool("line")
    line = s.sk.add_line(s.sk.add_point(0, 0), s.sk.add_point(40, 0))
    from freeshape.ui.sketcher import Sketcher
    Sketcher._offer_dims(s, VP, [("distance", [line], 40.0, np.array([20.0, 5.0]))])    # (the real one)
    assert s._editor is not None and s.cursor() == Qt.CrossCursor
    s._close_editor()
    s._prompt(VP, np.array([0.0, 0.0]), "Number of instances", 3, lambda v: None, integer=True, minimum=1)
    assert s.cursor() == Qt.ArrowCursor                       # a value it asks for: an arrow while you type


def _box(text):
    from PySide6.QtWidgets import QLineEdit
    ed = QLineEdit(text)
    return ed
