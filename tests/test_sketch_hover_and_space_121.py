"""#121 follow-up (otaolafranc): inside a sketch, with Select,
- what a click would pick lights up yellow under the mouse first, as the sketch's curves do: one of its areas, or a
  part's corner, edge or face;
- Space deselects everything: the picked areas and parts' edges / corners / faces too, not just curves and points."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from freeshape.ui import theme  # noqa: E402
from freeshape.ui.viewport import Pick  # noqa: E402
from test_sketch_select_areas_and_use_121 import _at, _click, _picked_area_xs, _sketch_two_squares  # noqa: E402


def _move(app, vp, s, p):
    x, y = _at(vp, p)
    s.mouse_move(vp, x, y, None)
    app.processEvents()


def _area_x(vp, s, pk):
    import numpy as np
    return round(float(np.asarray(s._area_meshes(vp)[pk.key[1]].verts)[:, 0].mean()))


def test_an_area_under_the_mouse_lights_up():
    app, w, vp, s = _sketch_two_squares()
    _move(app, vp, s, (75, 5, 0))
    pk = vp.hover
    assert pk is not None and pk.kind == "region" and pk.key[0] == s.fid and _area_x(vp, s, pk) == 75
    assert vp._sel_color(pk) == theme.HOVER                  # (how the area is drawn: the hover colour)
    _move(app, vp, s, (65, 30, 0))                           # empty space: nothing
    assert vp.hover is None
    w.cancel_sketch()


def test_a_parts_edge_and_face_under_the_mouse_light_up():
    app, w, vp, s = _sketch_two_squares()
    _move(app, vp, s, (20, 0, 10))                           # the block's top edge at y = 0
    assert vp.hover is not None and vp.hover.kind == "edge"
    _move(app, vp, s, (20, 15, 10))                          # its top face
    assert vp.hover is not None and vp.hover.kind == "face"
    w.cancel_sketch()


def test_a_sketch_curve_lights_up_as_before_and_not_the_area_behind_it():
    app, w, vp, s = _sketch_two_squares()
    _move(app, vp, s, (55, 0, 0))                            # the first square's bottom line
    assert s.hover in s.sk.entities and vp.hover is None
    w.cancel_sketch()


def test_no_area_hover_with_a_drawing_tool():
    app, w, vp, s = _sketch_two_squares()
    _move(app, vp, s, (75, 5, 0))
    assert vp.hover is not None
    s.set_tool("line")
    _move(app, vp, s, (75, 6, 0))
    assert vp.hover is None
    w.cancel_sketch()


def test_space_deselects_areas_and_part_picks_too():
    app, w, vp, s = _sketch_two_squares()
    _click(app, vp, s, (55, 5, 0))                           # an area
    _click(app, vp, s, (20, 0, 10))                          # the block's edge
    _click(app, vp, s, (70, 5, 0))                           # a sketch line (the second square's left side)
    assert _picked_area_xs(vp, s) == [55] and len(s.model_picks(vp)) == 1 and len(s.selection) == 1
    vp.setFocus()
    QTest.keyClick(vp, Qt.Key_Space)
    app.processEvents()
    assert s.area_picks == [] and s.model_picks(vp) == [] and s.selection == []
    assert w.mode == "sketch"                                # (still in the sketch)
    w.cancel_sketch()


def test_space_with_only_an_area_picked():
    app, w, vp, s = _sketch_two_squares()
    _click(app, vp, s, (75, 5, 0))
    QTest.keyClick(vp, Qt.Key_Space)
    app.processEvents()
    assert s.area_picks == []
    assert Pick("region", (s.fid, 0)) not in vp.selection
    w.cancel_sketch()
