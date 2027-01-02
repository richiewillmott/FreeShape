"""Drag a free Surface finish symbol (placed on an empty spot) on the sheet."""
import os
import sys
import types

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__)))

import numpy as np  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from freeshape.drawing import DIRECTIONS  # noqa: E402
from freeshape.ui.drawing_ui import DrawingController  # noqa: E402
from test_drawing import plate, drawing  # noqa: E402


class _Ev:
    def __init__(self, pos=None):
        self._pos = pos

    def modifiers(self):
        return Qt.NoModifier

    def position(self):
        return self._pos

    def button(self):
        return Qt.LeftButton

    def globalPosition(self):
        return self._pos


def _setup(tool="surf"):
    QApplication.instance() or QApplication([])
    g = drawing([plate()])
    g.add_view(*DIRECTIONS["Front"], (150, 250), checkpoint=False)
    g.changed(notify=False)
    ctl = DrawingController(types.SimpleNamespace(doc=g))
    ctl.canvas.resize(900, 700)
    ctl.canvas.fit()
    paper_pt = np.array([100.0, 60.0])
    a = g.add_annot({"type": "surf", "pos": list(paper_pt),
                     "value": "Ra 1.6", "symbol": "basic", "height": 8.0})
    ctl.tool = tool
    return ctl, a, paper_pt


def _drag(ctl, paper_pt, delta):
    screen = ctl.canvas.to_screen(paper_pt)
    ctl.canvas.mousePressEvent(_Ev(screen))
    P2 = paper_pt + delta
    s2 = ctl.canvas.to_screen(P2)
    for i in range(1, 11):
        mid = screen + (s2 - screen) * i / 10.0
        ctl.canvas.mouseMoveEvent(_Ev(mid))
    moved, delta_move = ctl._drag["moved"], ctl._drag.get("delta")
    ids, delta_moving = ctl.moving()
    ctl.canvas.mouseReleaseEvent(_Ev(s2))
    return moved, delta_move, ids, delta_moving


def test_free_surface_finish_drags_with_surf_tool():
    ctl, a, paper_pt = _setup("surf")
    delta = np.array([-30.0, 20.0])
    moved, delta_move, ids, delta_moving = _drag(ctl, paper_pt, delta)
    assert moved
    assert np.allclose(delta_move, delta)
    assert ids == {a["id"]} and np.allclose(delta_moving, delta)
    assert np.allclose(a["pos"], paper_pt + delta)


def test_free_surface_finish_drags_with_select_tool():
    ctl, a, paper_pt = _setup("select")
    delta = np.array([30.0, -15.0])
    moved, delta_move, ids, delta_moving = _drag(ctl, paper_pt, delta)
    assert moved
    assert np.allclose(delta_move, delta)
    assert ids == {a["id"]} and np.allclose(delta_moving, delta)
    assert np.allclose(a["pos"], paper_pt + delta)

