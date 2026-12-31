"""Centre lines ("axis" annotations) placed directly on drawing views and on sketches drawn on the sheet."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__)))

import numpy as np  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402

from freeshape import kernel as K  # noqa: E402
from freeshape.drawing import DIRECTIONS, DrawingDoc  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402


class _Ev:
    def modifiers(self):
        return Qt.NoModifier


def _plate(holes=((30, 20, 5, 4),)):
    """60x40x10 plate with blind holes from the top face: (x, y, r, bottom z)."""
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    shape = BRepPrimAPI_MakeBox(60.0, 40.0, 10.0).Shape()
    for x, y, r, zb in holes:
        shape = K.cut(shape, K.cylinder((x, y, zb), (0, 0, 1), r, 20))
    return shape


def _setup(holes=((30, 20, 5, 4),)):
    from test_nav import _window
    _app, w, _vp = _window()
    shape = [_plate(holes)]
    g = DrawingDoc()
    g.source = {"kind": "studio"}
    g.resolver = lambda src: shape[0]
    g.refresh(notify=False)
    w._add_tab(g)
    front = g.add_view(*DIRECTIONS["Front"], (100, 150), checkpoint=False)
    top = g.add_view(*DIRECTIONS["Top"], (100, 75), checkpoint=False)
    return w, g, front, top


def _click(ctl, g, v, uv):
    q = g.to_paper(v, uv)
    p = ctl.canvas.to_screen((float(q[0]), float(q[1])))
    ctl.hover(p.x(), p.y(), _Ev())
    ctl.press(p.x(), p.y(), _Ev())
    ctl.release(p.x(), p.y(), _Ev(), False)


def _segments(g, aid):
    return [(it[3], it[4]) for it in g.items_by_owner()[aid] if it[0] == "line" and it[1] == "CENTER"]


def test_circle_axis_crosshair_on_top_and_line_on_front():
    w, g, front, top = _setup()
    ctl = w.dwg
    ctl.start_axis_tool("circle")
    _click(ctl, g, top, (30, 20))                          # the hole's centre, seen from above: a crosshair
    assert len(g.annots) == 1 and g.annots[0]["kind"] == "circle"
    segs = _segments(g, g.annots[0]["id"])
    cen = g.to_paper(top, (30, 20))
    assert any(abs(p[1] - cen[1]) < 1e-6 and abs(q[1] - cen[1]) < 1e-6 for p, q in segs)   # horizontal arm
    assert any(abs(p[0] - cen[0]) < 1e-6 and abs(q[0] - cen[0]) < 1e-6 for p, q in segs)   # vertical arm
    _click(ctl, g, front, (30, 4))                         # the hole's bottom centre from the front: a vertical line
    assert len(g.annots) == 2
    segs = _segments(g, g.annots[1]["id"])
    assert segs
    for p, q in segs:
        up, uq = g.from_paper(front, p), g.from_paper(front, q)
        assert abs(up[0] - 30) < 1e-6 and abs(uq[0] - 30) < 1e-6          # straight down the hole's axis…
        assert min(up[1], uq[1]) < 4 and max(up[1], uq[1]) > 10          # …past the part, both ends


def test_middle_axis_between_two_holes_on_a_view():
    w, g, front, top = _setup(holes=((15, 20, 4, 4), (45, 20, 4, 4)))
    ctl = w.dwg
    ctl.start_axis_tool("middle")
    _click(ctl, g, top, (15, 20))
    assert g.annots == []                                  # one pick is not an axis yet
    _click(ctl, g, top, (45, 20))
    assert len(g.annots) == 1 and g.annots[0]["kind"] == "middle"
    segs = _segments(g, g.annots[0]["id"])
    assert segs
    p, q = segs[0]
    up, uq = g.from_paper(top, p), g.from_paper(top, q)
    assert abs(up[1] - 20) < 1e-6 and abs(uq[1] - 20) < 1e-6             # through both centres…
    assert min(up[0], uq[0]) < 15 and max(up[0], uq[0]) > 45             # …extended past them


def test_middle_axis_between_two_parallel_lines_runs_parallel_between_them():
    w, g, front, top = _setup()
    ctl = w.dwg
    ctl.start_axis_tool("middle")
    _click(ctl, g, front, (10, 10))                        # the plate's top front edge (clear of the hole)
    _click(ctl, g, front, (10, 0))                         # its bottom front edge
    assert len(g.annots) == 1 and g.annots[0]["kind"] == "middle_lines"
    segs = _segments(g, g.annots[0]["id"])
    assert segs
    p, q = segs[0]
    up, uq = g.from_paper(front, p), g.from_paper(front, q)
    assert abs(up[1] - 5) < 1e-6 and abs(uq[1] - 5) < 1e-6        # midway, running along the lines…
    assert min(up[0], uq[0]) < 0 and max(up[0], uq[0]) > 60          # …past both ends, not across them


def test_axis_length_is_adjustable():
    from freeshape.ui.drawing_ui import AxisDialog
    w, g, front, top = _setup()
    ctl = w.dwg
    ctl.start_axis_tool("circle")
    _click(ctl, g, top, (30, 20))
    a = g.annots[0]
    dlg = AxisDialog(None, a)
    assert dlg.auto.isChecked()                            # a fresh axis: auto length
    dlg.auto.setChecked(False)
    dlg.ext.setValue(10.0)
    clone = dict(a)
    dlg.apply_to(clone)
    assert clone["ext"] == 10.0
    a["ext"] = 10.0
    segs = _segments(g, a["id"])                           # crosshair arms now reach r5 + 10 mm past the hole
    cen = g.to_paper(top, (30, 20))
    s = g.view_scale(top)
    assert any(abs(abs(p[0] - cen[0]) - 15 * s) < 1e-6 for p, q in segs)
    dlg.auto.setChecked(True)
    dlg.apply_to(clone)
    assert "ext" not in clone                              # back to auto


def test_axis_length_dragged_on_the_sheet():
    w, g, front, top = _setup()
    ctl = w.dwg
    ctl.start_axis_tool("circle")
    _click(ctl, g, top, (30, 20))
    a = g.annots[0]
    segs = _segments(g, a["id"])
    horiz = max(segs, key=lambda s: abs(s[1][0] - s[0][0]))
    end = np.asarray(max(horiz, key=lambda p: p[0]), float)          # the crosshair's right arm end
    p = ctl.canvas.to_screen((float(end[0]), float(end[1])))
    ctl.set_tool("select")
    ctl.press(p.x(), p.y(), _Ev())                                   # grab the axis at its end…
    assert ctl.selection == [a["id"]] and ctl._ax_drag is not None
    q = ctl.canvas.to_screen((float(end[0] + 12), float(end[1])))   # …and pull it 12 mm further out
    left_before = min(s[0][0] for s in segs)
    ctl.drag(q.x(), q.y(), _Ev(), True)
    assert a.get("ext") is None and abs(a["ext_b"] - 15.0) < 1e-6    # only the grabbed end: 3 (auto) + 12
    ctl.release(q.x(), q.y(), _Ev(), True)
    segs2 = _segments(g, a["id"])
    assert max(abs(s[1][0] - s[0][0]) for s in segs2) > max(abs(s[1][0] - s[0][0]) for s in segs)
    assert min(s[0][0] for s in segs2) == left_before                # the other end stayed put
    g.undo()                                                         # the whole drag is one undo step
    assert g.annots[0].get("ext_b") is None


def test_sheet_sketch_circle_axis_follows_the_sketch():
    w, g, front, top = _setup()
    sk = Sketch()
    c = sk.add_point(20, 20)
    sk.add_circle(c, 6)
    entry = {"id": g.new_id("sk"), "pos": [10.0, 10.0], "sketch": sk.to_dict()}
    g.sketches.append(entry)
    ctl = w.dwg
    ctl.start_axis_tool("circle")
    p = ctl.canvas.to_screen((30, 30))                     # the circle's centre on the sheet (20+10, 20+10)
    ctl.hover(p.x(), p.y(), _Ev())
    ctl.press(p.x(), p.y(), _Ev())
    ctl.release(p.x(), p.y(), _Ev(), False)
    assert len(g.annots) == 1 and g.annots[0]["kind"] == "sk_circle"
    segs = _segments(g, g.annots[0]["id"])
    assert any(abs((p[0] + q[0]) / 2 - 30) < 1e-6 and abs((p[1] + q[1]) / 2 - 30) < 1e-6 for p, q in segs)
    entry["pos"] = [25.0, 10.0]                            # move the sketch: the axis follows
    g.changed()
    segs = _segments(g, g.annots[0]["id"])
    assert any(abs((p[0] + q[0]) / 2 - 45) < 1e-6 for p, q in segs)
    g.delete([entry["id"]])                                # deleting the sketch deletes its axis
    assert g.annots == []


def test_axis_exports_on_the_center_layer(tmp_path):
    w, g, front, top = _setup()
    ctl = w.dwg
    ctl.start_axis_tool("circle")
    _click(ctl, g, top, (30, 20))
    from freeshape import drawing as DW
    path = str(tmp_path / "axis.dxf")
    DW.export_dxf(g, path)
    try:
        import ezdxf
        dxf = ezdxf.readfile(path)
        assert any(e.dxf.layer == "CENTER" for e in dxf.modelspace())
    except ImportError:
        pass
    p12 = str(tmp_path / "axis12.dxf")
    DW._export_dxf_r12(g, p12)
    assert "CENTER" in open(p12, encoding="ascii").read()
