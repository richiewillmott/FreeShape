"""Broken-out (local) sections on a drawing view: geometry, storage, undo and files (no interface yet)."""
import json
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox  # noqa: E402

from freeshape import kernel as K  # noqa: E402
from freeshape.drawing import DIRECTIONS, DrawingDoc  # noqa: E402


def plate_with_blind_hole():
    """60x40x10 plate with a blind hole from the top face (axis vertical, centre (30, 20), r5, bottom at z=4)."""
    box = BRepPrimAPI_MakeBox(60.0, 40.0, 10.0).Shape()
    return K.cut(box, K.cylinder((30, 20, 4), (0, 0, 1), 5, 8))


def drawing(shape_box):
    g = DrawingDoc()
    g.source = {"kind": "studio"}
    g.resolver = lambda src: shape_box[0]
    g.refresh(notify=False)
    return g


# front view: uv = (x, z). Contour around the hole; depth plane y=20 (the hole's centre) -> s = -20 along d=(0,-1,0).
RECT = {"kind": "rect", "pts": [[20, 2], [40, 2], [40, 9], [20, 9]]}
DEPTH_S = -20.0


def setup():
    shape = [plate_with_blind_hole()]
    g = drawing(shape)
    front = g.add_view(*DIRECTIONS["Front"], (100, 150), checkpoint=False)
    return g, shape[0], front


def test_breakout_removes_material_inside_the_contour():
    g, shape, front = setup()
    before = K.volume(shape)
    bo = g.add_breakout(front, RECT, DEPTH_S)
    assert bo["depth_ref"]["s"] == DEPTH_S and front["breakouts"] == [bo]
    cut_shape = g.view_shape(front)
    assert cut_shape is not shape
    removed = before - K.volume(cut_shape)
    # the front slab inside the contour (20 wide, 7 high, 20 deep) minus the hole's void in it
    assert 2000 < removed < 2800
    # the original model is untouched, and a view without breakouts still shows it whole
    assert abs(K.volume(shape) - before) < 1e-6
    top = g.add_view(*DIRECTIONS["Top"], (100, 60), checkpoint=False)
    assert g.view_shape(top) is shape


def test_breakout_reveals_the_hole_inside():
    g, shape, front = setup()
    plain = [c for c in g.curves(front)["visible"] if c[0] == "line"]
    g.add_breakout(front, RECT, DEPTH_S)
    vis = [c for c in g.curves(front)["visible"] if c[0] == "line"]
    # the hole's bottom (z=4, x 25..35) was hidden inside the part; the cut shows its edge
    def hole_bottom(curves):
        return any(abs(min(c[1][1], c[2][1]) - 4) < 0.1 and abs(max(c[1][1], c[2][1]) - 4) < 0.1
                   and abs(c[2][0] - c[1][0]) > 3 for c in curves)
    assert hole_bottom(vis) and not hole_bottom(plain)


def test_tool_wall_edges_are_not_drawn():
    g, shape, front = setup()
    g.add_breakout(front, RECT, DEPTH_S)
    poly = np.asarray(g.breakout_uv_points(front["breakouts"][0]), float)

    def on_contour(q):
        q = np.asarray(q, float)
        A, B = poly, np.roll(poly, -1, axis=0)
        AB = B - A
        t = np.clip(((q - A) * AB).sum(axis=1) / np.maximum((AB * AB).sum(axis=1), 1e-18), 0, 1)
        return float(np.min(np.linalg.norm(A + AB * t[:, None] - q, axis=1))) <= 0.05

    for layer in ("visible", "hidden"):
        for c in g.curves(front)[layer]:
            if c[0] == "line":
                mid = (np.asarray(c[1], float) + np.asarray(c[2], float)) / 2
                assert not (on_contour(c[1]) and on_contour(c[2]) and on_contour(mid)), (layer, c)


def test_breakout_survives_save_reopen_move_and_scale(tmp_path):
    g, shape, front = setup()
    g.add_breakout(front, RECT, DEPTH_S)
    vol = K.volume(g.view_shape(front))
    path = str(tmp_path / "breakout.fdwg")
    g.save(path)
    g2 = DrawingDoc.load(path)
    f2 = g2.views[0]
    assert f2["breakouts"] == front["breakouts"]
    assert abs(K.volume(g2.view_shape(f2)) - vol) < 1e-3
    # moving the view on the paper does not move the cut (contour is in model coordinates)…
    doc2 = g2
    doc2.move_view(f2, np.array([15.0, -10.0]))
    assert abs(K.volume(doc2.view_shape(f2)) - vol) < 1e-3
    # …but changing its scale is a different picture (the view key knows)
    k1 = doc2._view_key(f2)
    f2["scale"] = 2.0
    assert doc2._view_key(f2) != k1


def test_invalid_contours_and_depths_are_refused():
    g, shape, front = setup()
    with pytest.raises(ValueError):
        g.add_breakout(front, {"kind": "rect", "pts": [[0, 0], [10, 0]]}, DEPTH_S)          # not closed
    with pytest.raises(ValueError):
        g.add_breakout(front, {"kind": "spline", "pts": [[0, 0], [10, 10], [10, 0], [0, 10]]}, DEPTH_S)  # bow-tie
    with pytest.raises(ValueError):
        g.add_breakout(front, RECT, 5.0)                                                   # in front of the part
    with pytest.raises(ValueError):
        g.add_breakout(front, RECT, -45.0)                                                 # behind the part
    with pytest.raises(ValueError):
        g.add_breakout(front, {"kind": "circle", "c": [30, 5], "r": 0}, DEPTH_S)
    assert not front.get("breakouts")


def test_multiple_breakouts_delete_and_undo():
    g, shape, front = setup()
    b1 = g.add_breakout(front, RECT, DEPTH_S)
    b2 = g.add_breakout(front, {"kind": "circle", "c": [10, 5], "r": 4}, -10.0)
    assert len(front["breakouts"]) == 2
    vol2 = K.volume(g.view_shape(front))
    g.delete([f"{front['id']}:{b1['id']}"])                  # by its boundary pseudo-id, one undo step
    assert [b["id"] for b in front["breakouts"]] == [b2["id"]]
    assert K.volume(g.view_shape(front)) > vol2
    g.undo()
    front = g.views[0]                                     # (undo restores fresh view dicts)
    assert [b["id"] for b in front["breakouts"]] == [b1["id"], b2["id"]]
    g.delete([front["id"]])                                  # deleting the view takes its breakouts with it
    assert g.views == []


def test_update_breakout_and_old_files():
    g, shape, front = setup()
    bo = g.add_breakout(front, RECT, DEPTH_S)
    g.update_breakout(front, bo["id"], {"kind": "circle", "c": [30, 5], "r": 6}, -15.0)
    assert front["breakouts"][0]["contour"]["kind"] == "circle"
    assert front["breakouts"][0]["depth_ref"]["s"] == -15.0
    g.undo()
    front = g.views[0]                                     # (undo restores fresh view dicts)
    assert front["breakouts"][0]["contour"] == RECT
    # a drawing saved before breakouts existed opens with none
    d = json.loads(g.to_json())
    for v in d["views"]:
        v.pop("breakouts", None)
    g2 = DrawingDoc.from_dict(d, refresh=False)
    assert all(not v.get("breakouts") for v in g2.views)


# ---------------------------------------------------------------------- drawing (items, exports)
def test_breakout_hatch_lies_inside_the_contour():
    g, shape, front = setup()
    g.add_breakout(front, RECT, DEPTH_S)
    items = g.items_by_owner()[front["id"]]
    hatch = [it for it in items if it[1] == "HATCH"]
    assert hatch, "the cut face must be hatched"
    for _k, _l, _o, p, q in hatch:
        mid = g.from_paper(front, (np.asarray(p) + np.asarray(q)) / 2)
        assert 20 - 1e-6 <= mid[0] <= 40 + 1e-6 and 2 - 1e-6 <= mid[1] <= 9 + 1e-6, (p, q)


def test_boundary_is_straight_and_only_on_the_part():
    g, shape, front = setup()
    # a contour reaching past the plate's left (x<0) and bottom (z<0) edges
    bo = g.add_breakout(front, {"kind": "rect", "pts": [[-10, -2], [30, -2], [30, 9], [-10, 9]]}, DEPTH_S)
    runs = g.breakout_boundary_runs(front, bo)
    assert runs
    pts_uv = [g.from_paper(front, q) for run in runs for q in run]
    # straight: every point lies on the rectangle's edges
    P = np.array(bo["contour"]["pts"], float)

    def dist(q):
        q = np.asarray(q, float)
        A, B = P, np.roll(P, -1, axis=0)
        AB = B - A
        t = np.clip(((q - A) * AB).sum(axis=1) / np.maximum((AB * AB).sum(axis=1), 1e-18), 0, 1)
        return float(np.min(np.linalg.norm(A + AB * t[:, None] - q, axis=1)))

    assert max(dist(q) for q in pts_uv) < 1e-6
    # clipped: nothing outside the plate's front silhouette (x 0..60, z 0..10)
    assert all(-0.01 <= q[0] <= 60.01 and -0.01 <= q[1] <= 10.01 for q in pts_uv)
    assert all(q[0] >= -0.01 for q in pts_uv)              # the part past x<0 draws no boundary
    items = g.items_by_owner()[front["id"]]
    bnd = [it for it in items if it[1] == "BREAKOUT"]
    assert len(bnd) == len(runs) and all(it[0] == "poly" for it in bnd)


def test_breakout_exports_to_dxf_and_pdf(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from freeshape import drawing as DW
    from freeshape.ui.drawing_ui import export_pdf
    g, shape, front = setup()
    g.add_breakout(front, RECT, DEPTH_S)
    p12 = str(tmp_path / "bo12.dxf")
    DW._export_dxf_r12(g, p12)
    txt = open(p12, encoding="ascii").read().replace("\r\n", "\n")
    assert "BREAKOUT" in txt and "HATCH" in txt
    path = str(tmp_path / "bo.dxf")
    DW.export_dxf(g, path)
    try:
        import ezdxf
        doc = ezdxf.readfile(path)
        layers = {l.dxf.name for l in doc.layers}
        assert {"BREAKOUT", "HATCH"} <= layers
    except ImportError:
        pass
    pdf = str(tmp_path / "bo.pdf")
    export_pdf(g, pdf)
    assert os.path.getsize(pdf) > 0


# ---------------------------------------------------------------------- the tool
class _Ev:
    def modifiers(self):
        from PySide6.QtCore import Qt
        return Qt.NoModifier


def _key(k, text=""):
    import types
    from PySide6.QtCore import Qt
    return types.SimpleNamespace(key=lambda: k, text=lambda: text, modifiers=lambda: Qt.NoModifier)


def _click(ctl, paper_xy):
    p = ctl.canvas.to_screen(paper_xy)
    ctl.hover(p.x(), p.y(), _Ev())
    ctl.press(p.x(), p.y(), _Ev())
    ctl.release(p.x(), p.y(), _Ev(), False)


def _window_with_plate():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path.insert(0, os.path.join(os.path.dirname(__file__)))
    from test_nav import _window
    app, w, vp = _window()
    shape = [plate_with_blind_hole()]
    g = DrawingDoc()
    g.source = {"kind": "studio"}
    g.resolver = lambda src: shape[0]
    g.refresh(notify=False)
    w._add_tab(g)
    front = g.add_view(*DIRECTIONS["Front"], (100, 150), checkpoint=False)
    top = g.add_view(*DIRECTIONS["Top"], (100, 60), checkpoint=False)
    return app, w, g, front, top


def _paper(g, v, uv):
    q = g.to_paper(v, uv)
    return float(q[0]), float(q[1])


def test_breakout_tool_rect_typed_depth_and_cancel():
    from PySide6.QtCore import Qt
    _app, w, g, front, top = _window_with_plate()
    ctl = w.dwg
    ctl.start_breakout("rect")
    assert ctl._bo is not None and ctl._bo["phase"] == "contour"
    assert ctl._bo["dlg"].parentWidget() is ctl.canvas    # embedded panel, not a top-level window
    _click(ctl, _paper(g, front, (20, 2)))
    assert ctl._bo["phase"] == "contour" and len(ctl._bo["pts"]) == 1
    _click(ctl, _paper(g, front, (40, 9)))
    assert ctl._bo["phase"] == "depth"
    # the front view itself looks along the same direction: its depth can't be picked there
    _click(ctl, _paper(g, front, (30, 5)))
    assert ctl._bo["phase"] == "depth" and ctl._bo["s"] is None
    # type the depth: 20 mm from the front face (front plane s=0) -> s=-20
    for ch in "20":
        assert ctl.key(_key(ord(ch.upper()) if ch.isalpha() else ord(ch), ch))
    assert ctl.key(_key(Qt.Key_Return))
    assert abs(ctl._bo["s"] - (-20.0)) < 1e-6 and ctl._bo["phase"] == "fixed"
    ctl._bo_ok()
    assert ctl._bo is None and len(front["breakouts"]) == 1
    assert abs(front["breakouts"][0]["depth_ref"]["s"] - (-20.0)) < 1e-6
    assert K.volume(g.view_shape(front)) < K.volume(g.shape)
    # Esc cancels a fresh start without changing anything
    ctl.start_breakout("rect")
    _click(ctl, _paper(g, front, (10, 0)))
    _click(ctl, _paper(g, front, (50, 10)))
    assert ctl.key(_key(Qt.Key_Escape))
    assert ctl._bo is None and len(front["breakouts"]) == 1


def test_breakout_tool_depth_by_clicking_the_linked_view():
    _app, w, g, front, top = _window_with_plate()
    ctl = w.dwg
    ctl.start_breakout("rect")
    _click(ctl, _paper(g, front, (20, 2)))
    _click(ctl, _paper(g, front, (40, 9)))
    _click(ctl, _paper(g, top, (30, 20)))                  # the hole's centre on the top view: depth y=20
    assert ctl._bo["phase"] == "fixed"
    assert abs(ctl._bo["s"] - (-20.0)) < 1e-6
    ctl._bo_ok()
    assert len(front["breakouts"]) == 1


def test_breakout_double_click_edits_and_delete_removes():
    from PySide6.QtCore import Qt
    _app, w, g, front, top = _window_with_plate()
    bo = g.add_breakout(front, RECT, DEPTH_S)
    ctl = w.dwg
    edge = _paper(g, front, (20, 5.5))                     # midway down the contour's left edge
    p = ctl.canvas.to_screen(edge)
    ctl.double_click(p.x(), p.y())
    assert ctl._bo is not None and ctl._bo["edit"] == bo["id"] and ctl._bo["phase"] == "contour"
    ctl._bo_ok()                                           # finish the (unchanged) contour…
    assert ctl._bo["phase"] == "depth"
    ctl._bo_ok()                                           # …and build it back at the same depth
    assert ctl._bo is None and len(front["breakouts"]) == 1 and front["breakouts"][0]["id"] == bo["id"]
    # select the boundary and delete it
    p = ctl.canvas.to_screen(edge)
    ctl.press(p.x(), p.y(), _Ev())
    assert ctl.selection == [f"{front['id']}:{bo['id']}"]
    assert ctl.key(_key(Qt.Key_Delete))
    assert front["breakouts"] == []


def test_breakout_from_a_sheet_sketch():
    """Draw a closed sketch on the sheet over the front view, close it, select it, press Broken-out
    section, pick the depth on the top view — done (no contour drawing in the breakout tool itself)."""
    from test_drawing_axis import _click, _setup
    w, g, front, top = _setup()
    ctl = w.dwg
    ctl.start_sketch_on_sheet("rect")
    _click(ctl, g, front, (20, 2))
    _click(ctl, g, front, (40, 9))
    ctl.finish_sketch_edit()
    assert len(g.sketches) == 1
    sid = g.sketches[0]["id"]
    ctl.selection = [sid]
    ctl.start_breakout_from_sketch()
    assert ctl._bo is not None and ctl._bo["phase"] == "depth" and ctl._bo["view"] == front["id"]
    _click(ctl, g, top, (30, 20))                                    # depth at the hole's centre
    assert ctl._bo["phase"] == "fixed"
    ctl._bo_ok()
    assert len(front["breakouts"]) == 1 and front["breakouts"][0]["contour"]["kind"] == "rect"   # not smoothed away
    assert K.volume(g.view_shape(front)) < K.volume(g.shape)


def test_breakout_from_a_circular_sheet_sketch_stays_a_circle():
    from test_drawing_axis import _click, _setup
    w, g, front, top = _setup()
    ctl = w.dwg
    ctl.start_sketch_on_sheet("circle")
    _click(ctl, g, front, (30, 5))
    _click(ctl, g, front, (38, 5))
    ctl.finish_sketch_edit()
    ctl.selection = [g.sketches[0]["id"]]
    ctl.start_breakout_from_sketch()
    assert ctl._bo is not None and ctl._bo["contour"]["kind"] == "circle"
    assert abs(ctl._bo["contour"]["r"] - 8.0) < 0.1
    ctl._bo_abort()


def test_breakout_from_a_line_sketch_started_at_any_corner():
    from test_drawing_axis import _click, _setup
    w, g, front, top = _setup()
    ctl = w.dwg
    ctl.start_sketch_on_sheet("line")                      # rectangle drawn with the Line tool, from the top-right
    for uv in ((40, 9), (40, 2), (20, 2), (20, 9), (40, 9)):
        _click(ctl, g, front, uv)
    ctl.finish_sketch_edit()
    ctl.selection = [g.sketches[0]["id"]]
    ctl.start_breakout_from_sketch()                       # (must not report a crossing contour)
    assert ctl._bo is not None and ctl._bo["phase"] == "depth"
    ctl._bo_abort()


def test_breakout_contour_preview_is_filled_while_creating():
    from PySide6.QtGui import QColor, QImage, QPainter
    from test_drawing_axis import _click, _setup
    w, g, front, top = _setup()
    ctl = w.dwg
    ctl.start_breakout("rect")
    _click(ctl, g, front, (20, 2))
    _click(ctl, g, front, (40, 9))                                   # contour done, depth phase
    img = QImage(ctl.canvas.width(), ctl.canvas.height(), QImage.Format_ARGB32)
    img.fill(QColor("white"))
    p = QPainter(img)
    p.setTransform(ctl.canvas.T())
    ctl._bo_overlay(p, ctl.canvas.z, ctl.canvas.to_paper(ctl.canvas.width() / 2, ctl.canvas.height() / 2))
    p.end()
    c = ctl.canvas.to_screen(g.to_paper(front, (30, 5)))             # inside the contour
    px = img.pixelColor(int(c.x()), int(c.y()))
    assert px.alpha() > 0 and (px.red(), px.green(), px.blue()) != (255, 255, 255)   # tinted: the cut area shows
    ctl._bo_abort()


def test_kernel_breakout_cut_directly():
    shape = plate_with_blind_hole()
    r, u, d = K.view_axes((0, -1, 0), (0, 0, 1))
    pts = [(20, 2), (40, 2), (40, 9), (20, 9)]
    out = K.breakout_cut(shape, r, u, d, pts, DEPTH_S)
    assert 0 < K.volume(out) < K.volume(shape)
    with pytest.raises(Exception):
        K.breakout_cut(shape, r, u, d, pts, 10.0)            # plane outside the part
