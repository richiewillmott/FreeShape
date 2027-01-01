"""Drag a dimension on the sheet: the side extension lines stay anchored on the part
while the dimension line (and its label) move."""
import os
import sys
import types

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__)))

import json

import numpy as np  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from freeshape.drawing import DIRECTIONS, DrawingDoc  # noqa: E402
from freeshape.ui.drawing_ui import DrawingController  # noqa: E402
from test_drawing import plate, drawing  # noqa: E402


class _Ev:
    def modifiers(self):
        return Qt.NoModifier


def _controller(doc):
    QApplication.instance() or QApplication([])
    return DrawingController(types.SimpleNamespace(doc=doc))


def _lin_dim():
    g = drawing([plate()])
    front = g.add_view(*DIRECTIONS["Front"], (150, 250), checkpoint=False)
    snaps = g.snap_points(front)
    verts = [(P, ex) for kind, P, _xy, ex in snaps if kind == "vertex"]
    lo = min(verts, key=lambda t: (t[0][0], t[0][2]))          # (0, *, 0)
    hi = max(verts, key=lambda t: (t[0][0], -t[0][2]))         # (60, *, 0)
    end = lambda t: {"kind": "vertex", "p": [float(c) for c in t[0]], "i": t[1]["i"], "n": t[1]["n"]}
    a = g.add_annot({"type": "lin", "view": front["id"], "a": end(lo), "b": end(hi), "orient": "h",
                     "pos": [150, 230]})
    g.changed(notify=False)
    return g, a


def _dim_line_startend(items):
    lines = [(it[3], it[4]) for it in items if it[0] == "line"]
    # the dimension line spans the whole part length; extension lines span gap->dim only
    span = max(np.linalg.norm(np.subtract(B, A)) for A, B in lines)
    return [(np.asarray(A, float), np.asarray(B, float)) for A, B in lines if np.linalg.norm(np.subtract(B, A)) < span - 1.0]


def test_dimension_drag_keeps_extension_lines_anchored_on_the_part():
    g, a = _lin_dim()
    ctl = _controller(g)
    items = g.items_by_owner()[a["id"]]
    ext_before = _dim_line_startend(items)
    assert len(ext_before) == 2

    # press on the dimension line, away from the label, then drag downwards (away from the part)
    dim_line = max(((it[3], it[4]) for it in items if it[0] == "line"),
                   key=lambda AB: np.linalg.norm(np.subtract(AB[1], AB[0])))
    A, B = dim_line
    t = 0.15
    pt = np.asarray(A, float) + (np.asarray(B, float) - np.asarray(A, float)) * t

    start_pos = list(a["pos"])
    p = ctl.canvas.to_screen(pt)
    ctl.hover(p.x(), p.y(), _Ev())
    ctl.press(p.x(), p.y(), _Ev())
    assert ctl._drag is not None and ctl._drag["id"] == a["id"]

    delta = np.array([0.0, -25.0])                # away from the part (paper y up, part is above)
    P2 = np.asarray(pt, float) + delta
    p2 = ctl.canvas.to_screen(P2)
    ctl.drag(p2.x(), p2.y(), _Ev(), True)
    assert ctl.moving() == (set(), (0.0, 0.0))
    assert abs(a["pos"][1] - (start_pos[1] + delta[1])) < 1e-9  # the dimension follows the drag

    ctl.release(p2.x(), p2.y(), _Ev(), True)
    # the extension-line part-side starts are unchanged
    items_after = g.items_by_owner()[a["id"]]
    ext_after = _dim_line_startend(items_after)
    assert len(ext_after) == 2
    for (s0, _e0), (s1, _e1) in zip(ext_before, ext_after):
        assert np.allclose(s0, s1, atol=1e-6), f"extension start moved: {s0} -> {s1}"
    # the undo snapshot holds the original position
    snap = json.loads(g._undo[-1])
    assert np.allclose(snap["annots"][0]["pos"], start_pos)
