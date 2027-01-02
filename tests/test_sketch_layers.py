"""Sketch layers: the document's layer table, entities' "layer", display colour and the Layer ▸ menu.
(Drawings and sheet sketches have no layers — see test_drawing_sketch.py for those.)"""
import json
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__)))

import numpy as np  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication, QLineEdit, QMenu  # noqa: E402

from freeshape import kernel as K  # noqa: E402
from freeshape.document import Document  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402
from freeshape.ui import theme  # noqa: E402
from freeshape.ui.sketcher import Sketcher  # noqa: E402


# ---------------------------------------------------------------------- the document table
def _doc_with_sketch():
    doc = Document()
    f = doc.make_feature("sketch")
    sk = Sketch()
    a = sk.add_point(0, 0)
    b = sk.add_point(10, 0)
    e = sk.add_line(a, b)
    sk.entities[e]["layer"] = "Red"
    f["params"]["sketch"] = sk.to_dict()
    doc.features.append(f)
    return doc, f, e


def test_default_layer_and_table_api():
    doc = Document()
    assert [l["name"] for l in doc.layers] == ["0"] and doc.current_layer == "0"
    assert doc.layer("0")["linetype"] == "Continuous"
    red = doc.add_layer("Red", color="#ff0000", linetype="Dashed", width=0.5)
    assert doc.layer("Red") is red
    with pytest.raises(ValueError):
        doc.add_layer("Red")
    with pytest.raises(ValueError):
        doc.add_layer("0")
    auto = doc.add_layer()
    assert auto["name"] == "Layer 1"
    doc.rename_layer("Red", "Crimson")
    assert doc.layer("Red") is None and doc.layer("Crimson") is red
    with pytest.raises(ValueError):
        doc.rename_layer("0", "Zero")
    doc.current_layer = "Crimson"
    doc.delete_layer("Crimson")
    assert doc.current_layer == "0"
    with pytest.raises(ValueError):
        doc.delete_layer("0")


def test_rename_and_delete_update_entities():
    doc, f, e = _doc_with_sketch()
    doc.add_layer("Red")
    doc.rename_layer("Red", "Crimson")
    assert f["params"]["sketch"]["entities"][e]["layer"] == "Crimson"
    doc.delete_layer("Crimson")
    assert "layer" not in f["params"]["sketch"]["entities"][e]      # back to layer 0 (no key)


def test_layers_survive_save_load_and_undo(tmp_path):
    doc, f, e = _doc_with_sketch()
    doc.add_layer("Red", color="#ff0000", width=0.5)
    doc.current_layer = "Red"
    path = str(tmp_path / "layers.fshape")
    doc.save(path, version=False)
    doc2 = Document.load(path)
    assert [l["name"] for l in doc2.layers] == ["0", "Red"]
    assert doc2.layer("Red")["color"] == "#ff0000" and doc2.layer("Red")["width"] == 0.5
    assert doc2.current_layer == "Red"
    assert doc2.features[0]["params"]["sketch"]["entities"][e]["layer"] == "Red"
    # undo: a checkpointed change to the table itself rolls back too
    doc2.checkpoint()
    doc2.add_layer("Blue")
    doc2.undo()
    assert doc2.layer("Blue") is None


def test_old_file_without_layers_opens_with_layer_zero():
    doc, f, e = _doc_with_sketch()
    d = json.loads(doc.to_json())
    d.pop("layers", None)
    d.pop("current_layer", None)
    doc2 = Document.from_dict(d)
    assert [l["name"] for l in doc2.layers] == ["0"] and doc2.current_layer == "0"
    # an entity naming a missing layer reads as layer 0
    assert doc2.entity_layer_name({"layer": "Red"}) == "0"
    assert doc2.entity_layer_name({}) == "0"


# ---------------------------------------------------------------------- in the sketcher
class _Cam:
    scale = 0.1
    perspective = False

    def to_screen(self, w):                      # 10 px per mm, origin at (400, 300), y up
        w = np.asarray(w, float)
        return np.stack([w[..., 0] * 10 + 400, 300 - w[..., 1] * 10, np.zeros(w.shape[:-1])], axis=-1)


class _VP:
    cam = _Cam()

    def ray_plane(self, x, y, plane):
        return ((x - 400) / 10, (300 - y) / 10, 0)

    def update(self):
        pass

    def setFocus(self):
        pass


class _Ev:
    def modifiers(self):
        return Qt.NoModifier


LAYERS = [{"name": "0", "color": "", "visible": True, "locked": False, "linetype": "Continuous", "width": 0.0},
          {"name": "Red", "color": "#ff0000", "visible": True, "locked": False, "linetype": "Continuous",
           "width": 0.0}]


def _sketcher():
    QApplication.instance() or QApplication([])
    s = Sketcher(K.std_plane("Top"), Sketch(), "f1", lambda *a: None)
    s._make_editor = lambda _vp, x, y, text: QLineEdit(text)
    s._offer_dims = lambda *a, **k: None
    s.layers = lambda: LAYERS
    s.current_layer = "Red"
    s._sync_default_layer()
    return s


def _line(s):
    s.set_tool("line")
    for x, y in ((400, 300), (600, 300)):
        s.mouse_move(_VP(), x, y, _Ev())
        s.mouse_press(_VP(), x, y, _Ev())
    s.escape()
    return next(i for i, e in s.sk.entities.items() if e["type"] == "line")


def test_new_geometry_takes_the_current_layer():
    s = _sketcher()
    e = _line(s)
    assert s.sk.entities[e]["layer"] == "Red"
    s2 = Sketcher(K.std_plane("Top"), Sketch(), "f1", lambda *a: None)      # no layer table: nothing written
    assert "layer" not in s2.sk.add_line(s2.sk.add_point(0, 0), s2.sk.add_point(1, 0)) \
        or s2.sk.entities[next(iter(s2.sk.entities))].get("layer") is None


def test_layer_colour_and_priority():
    s = _sketcher()
    e = _line(s)
    s.selection, s.hover = [], None
    assert s._color(e) == (1.0, 0.0, 0.0)                   # the layer's red
    s.selection = [e]
    assert s._color(e) == theme.SELECT                      # selection wins over the layer
    s.selection = []
    s.hover = e
    assert s._color(e) == theme.HOVER                       # hover wins too


def test_set_entity_layers_and_undo():
    s = _sketcher()
    e = _line(s)
    s.set_entity_layers([e], "0")
    assert s.sk.entities[e]["layer"] == "0"
    s.undo()
    assert s.sk.entities[e]["layer"] == "Red"


# ---------------------------------------------------------------------- the Layer ▸ submenu (real window)
def _sketch_on_top():
    from freeshape.ui.viewport import Pick
    from test_nav import _window
    app, w, vp = _window()
    pid = next(iter(w.doc.state.parts))
    shape = w.doc.state.parts[pid].shape
    fi = max((i for i, f in enumerate(K.faces(shape)) if K.planar_face_plane(f) is not None),
             key=lambda i: K.face_info(K.faces(shape)[i])["c"][2])
    vp.set_selection([Pick("face", (pid, fi))])
    w.start_sketch()
    vp.set_standard_view("Top", animate=False)
    vp.fit(animate=False)
    app.processEvents()
    return app, w, vp, w.sketcher


def _scr(vp, sk, u, v):
    s = vp.cam.to_screen(sk.plane.to_world(u, v))
    return float(s[0]), float(s[1])


def _draw_line(vp, sk, p, q):
    sk.set_tool("line")
    for uv in (p, q):
        x, y = _scr(vp, sk, *uv)
        sk.mouse_move(vp, x, y, _Ev())
        sk.mouse_press(vp, x, y, _Ev())
    sk.escape()


def test_layer_submenu_moves_curve_and_selection():
    _app, w, vp, sk = _sketch_on_top()
    assert sk.layers is not None and sk.current_layer == "0"
    w.doc.add_layer("Red", color="#ff0000")
    w.doc.add_layer("Blue", color="#0000ff")
    _draw_line(vp, sk, (0, 0), (20, 0))
    _draw_line(vp, sk, (0, 10), (20, 10))
    lines = [i for i, e in sk.sk.entities.items() if e["type"] == "line" and not e.get("construction")]
    assert len(lines) == 2
    # right-click the first line (not selected): the submenu changes only it, checking its current layer
    sk.selection, sk.hover = [], lines[0]
    m = QMenu(w)
    sub = w._add_sketch_layer_menu(m, sk)
    assert sub is not None
    acts = {a.text(): a for a in sub.actions()}
    assert acts["0"].isChecked() and not acts["Red"].isChecked()
    acts["Red"].trigger()
    assert sk.sk.entities[lines[0]]["layer"] == "Red"
    assert sk.sk.entities[lines[1]].get("layer", "0") == "0"
    # with the curve in the selection, the whole selection moves
    sk.selection = list(lines)
    sk.hover = lines[1]
    m2 = QMenu(w)
    sub2 = w._add_sketch_layer_menu(m2, sk)
    acts2 = {a.text(): a for a in sub2.actions()}
    assert acts2["0"].isChecked()
    acts2["Blue"].trigger()
    assert all(sk.sk.entities[i]["layer"] == "Blue" for i in lines)
    sk.undo()
    assert sk.sk.entities[lines[0]]["layer"] == "Red"
    # no submenu for a dimension hover
    c = sk.sk.add_constraint("distance", lines[0], value=20.0)
    sk.hover = c["id"]
    assert w._add_sketch_layer_menu(QMenu(w), sk) is None
    sk.hover = None
    assert w._add_sketch_layer_menu(QMenu(w), sk) is None     # …nor for empty space


# ---------------------------------------------------------------------- the Layer Manager
def _row_named(dlg, name):
    for r in range(dlg.table.rowCount()):
        if dlg.table.item(r, 1).text() == name:
            return r
    return None


def test_layer_manager_new_current_rename_delete_undo():
    from freeshape.ui.layers_ui import LayerManagerDialog
    from test_nav import _window
    _app, w, _vp = _window()
    doc = w.doc
    f = doc.make_feature("sketch")
    sk = Sketch()
    a = sk.add_point(0, 0)
    b = sk.add_point(10, 0)
    e = sk.add_line(a, b)
    f["params"]["sketch"] = sk.to_dict()
    doc.features.append(f)

    dlg = LayerManagerDialog(w, doc)
    assert dlg.table.rowCount() == 1 and dlg.table.item(0, 1).text() == "0"
    dlg._new_row()
    r = _row_named(dlg, "Layer 1")
    assert r is not None
    dlg.table.item(r, 1).setText("Red")
    dlg._rows[r]["color"].setProperty("color", "#ff0000")
    dlg._rows[r]["spin"].setValue(0.5)
    dlg._rows[r]["radio"].setChecked(True)
    dlg._apply()
    assert doc.layer("Red")["color"] == "#ff0000" and doc.layer("Red")["width"] == 0.5
    assert doc.current_layer == "Red"
    doc.undo()
    assert doc.layer("Red") is None and doc.current_layer == "0"

    # rename Red -> Crimson (the entity on it follows), then delete it (the entity falls back to 0)
    doc.add_layer("Red")
    doc.features[[x["id"] for x in doc.features].index(f["id"])]["params"]["sketch"]["entities"][e]["layer"] = "Red"
    doc.current_layer = "Red"
    dlg2 = LayerManagerDialog(w, doc)
    dlg2.table.item(_row_named(dlg2, "Red"), 1).setText("Crimson")
    dlg2._apply()
    f2 = next(x for x in doc.features if x["id"] == f["id"])
    assert f2["params"]["sketch"]["entities"][e]["layer"] == "Crimson"
    assert doc.current_layer == "Crimson"
    dlg3 = LayerManagerDialog(w, doc)
    dlg3.table.setCurrentCell(_row_named(dlg3, "Crimson"), 1)
    dlg3._delete_row()
    assert _row_named(dlg3, "Crimson") is None
    dlg3._apply()
    f3 = next(x for x in doc.features if x["id"] == f["id"])
    assert doc.layer("Crimson") is None and "layer" not in f3["params"]["sketch"]["entities"][e]
    assert doc.current_layer == "0"
    doc.undo()                                             # the delete was one undo step
    assert doc.layer("Crimson") is not None


def test_layer_manager_cancel_changes_nothing():
    from freeshape.ui.layers_ui import LayerManagerDialog
    from test_nav import _window
    _app, w, _vp = _window()
    doc = w.doc
    dlg = LayerManagerDialog(w, doc)
    dlg._new_row()
    dlg.table.item(_row_named(dlg, "Layer 1"), 1).setText("Never")
    dlg.reject()
    assert doc.layer("Never") is None
    assert [l["name"] for l in doc.layers] == ["0"]


# ---------------------------------------------------------------------- visibility, locking, operations
def _red_sketch():
    sk = Sketch()
    a = sk.add_point(0, 0)
    b = sk.add_point(20, 0)
    c = sk.add_point(20, 10)
    l1 = sk.add_line(a, b)
    l2 = sk.add_line(b, c)
    for e in (l1, l2):
        sk.entities[e]["layer"] = "Red"
    return sk, l1, l2, b


def test_split_fillet_offset_mirror_pattern_paste_keep_the_layer():
    from freeshape import sketch_ops as OPS
    # split: both halves stay on the source's layer
    sk, l1, _l2, _b = _red_sketch()
    halves = OPS.split(sk, l1, (10, 0))
    assert all(sk.entities[h]["layer"] == "Red" for h in halves)
    # fillet: the new arc takes a corner line's layer
    sk, l1, l2, b = _red_sketch()
    arc = OPS.fillet_corner(sk, b, 3.0)
    assert sk.entities[arc]["layer"] == "Red"
    # offset: the offset copy of a circle and of a line keep the layer
    sk, l1, _l2, _b = _red_sketch()
    cen = sk.add_point(0, 20)
    circ = sk.add_circle(cen, 5)
    sk.entities[circ]["layer"] = "Red"
    assert sk.entities[OPS.offset(sk, circ, 2.0)[0]]["layer"] == "Red"
    assert sk.entities[OPS.offset(sk, l1, 3.0)[0]]["layer"] == "Red"
    # mirror and linear pattern go through _copy: the copies keep the layer
    sk2, m1, _m2, _mb = _red_sketch()
    p1 = sk2.add_point(30, -10)
    p2 = sk2.add_point(30, 20)
    axis = sk2.add_line(p1, p2)
    mirrored = OPS.mirror(sk2, [m1], axis)
    assert mirrored and all(sk2.entities[i]["layer"] == "Red" for i in mirrored)
    sk3, p1e, _p2e, _pb = _red_sketch()
    made = OPS.linear_pattern(sk3, [p1e], (1.0, 0.0), 3, 30.0)
    assert made and all(sk3.entities[i].get("layer") == "Red" for i in made if i in sk3.entities)
    # copy/paste into a fresh sketch: the pasted copy keeps the source's layer
    src, s1, _s2, _sb = _red_sketch()
    clip = OPS.copy_for_clipboard(src, [s1])
    dst = Sketch()
    pasted = OPS.paste(dst, clip, (100, 100))
    assert pasted and all(dst.entities[i].get("layer") == "Red" for i in pasted)


def _layered_sketcher(visible=True, locked=False):
    s = _sketcher()
    lays = [dict(LAYERS[0]), dict(LAYERS[1], visible=visible, locked=locked)]
    s.layers = lambda: lays
    return s


def test_hidden_layer_not_drawn_or_picked_but_still_extrudes():
    s = _layered_sketcher(visible=False)
    e = _line(s)
    curves, _virtual, _points = s._uv_shapes()
    assert all(e not in str(look) for look, _polys in curves) and curves == []
    assert s.hit(_VP(), 500, 300, kinds=("entity",)) is None          # midpoint of the hidden line
    _uv, snap = s.snap(_VP(), 500, 300)
    assert snap is None                                               # …and not a snap target either
    # …but the geometry is all there for constraints, regions and features
    assert any(c["type"] == "line" for c in s.sk.curves())
    sk = Sketch()
    a = sk.add_point(0, 0)
    b = sk.add_point(20, 0)
    c = sk.add_point(20, 10)
    d = sk.add_point(0, 10)
    for p, q in ((a, b), (b, c), (c, d), (d, a)):
        sk.entities[sk.add_line(p, q)]["layer"] = "Red"               # the whole rectangle on the hidden layer
    solid = K.extrude(K.sketch_regions(K.std_plane("Top"), sk.curves()), (0, 0, 1), 5.0)
    assert K.volume(solid) > 0


def test_locked_layer_visible_and_snappable_but_not_editable():
    s = _layered_sketcher(locked=True)
    e = _line(s)
    curves, _v, _p = s._uv_shapes()
    assert curves, "a locked layer is still drawn"
    _uv, snap = s.snap(_VP(), 500, 300)                               # midpoint of the locked line
    assert snap is not None and snap[1] == e                          # …and still snappable
    s.set_tool("select")
    s.mouse_press(_VP(), 500, 300, _Ev())
    assert s.selection == []                                          # not selectable
    assert s.hit(_VP(), 500, 300, kinds=("entity",))[1] == e          # (hit still finds it, for snapping)
    s.selection = [e]
    s.delete_selection()
    assert e in s.sk.entities                                         # not deletable
    pts_before = {k: list(v) for k, v in s.sk.points.items()}
    s._drag = {"id": e, "kind": "entity", "start": np.array([10.0, 0.0]), "pushed": False, "toggle": False}
    s.mouse_drag(_VP(), 560, 300, _Ev())                              # would drag it right by 6 mm
    assert {k: list(v) for k, v in s.sk.points.items()} == pts_before
    s.set_tool("trim")
    s.mouse_press(_VP(), 500, 300, _Ev())
    assert set(s.sk.entities) == {e}                                  # not trimmable


def test_open_layer_manager_shows_once_and_raises():
    from test_nav import _window
    _app, w, _vp = _window()
    w.open_layer_manager()
    dlg = w._layer_dlg
    assert dlg is not None and dlg.isVisible()
    fg, scr = dlg.frameGeometry(), dlg.screen().availableGeometry()
    assert fg.x() >= scr.x() and fg.y() >= scr.y() and fg.right() <= scr.right() and fg.bottom() <= scr.bottom()
    w.open_layer_manager()                                   # again: the same dialog, raised — not a second one
    assert w._layer_dlg is dlg
    dlg.reject()
    _app.processEvents()
    assert getattr(w, "_layer_dlg", None) is None


def test_layer_manager_opens_for_the_drawing_itself():
    from freeshape.drawing import DrawingDoc
    from freeshape.ui.layers_ui import LayerManagerDialog
    from test_nav import _window
    _app, w, _vp = _window()
    studio = w.doc
    g = DrawingDoc()
    g.source = {"kind": "studio", "uid": studio.uid, "part": "*"}
    w._add_tab(g)
    assert w.doc is g
    w.open_layer_manager()                                   # stays on the drawing, manages its own layers
    assert w.doc is g and w._layer_dlg is not None and w._layer_dlg.isVisible()
    assert isinstance(w._layer_dlg, LayerManagerDialog) and w._layer_dlg.doc is g
    w._layer_dlg._new_row()
    w._layer_dlg.table.item(_row_named(w._layer_dlg, "Layer 1"), 1).setText("Red")
    w._layer_dlg._apply()
    assert g.layer("Red") is not None and studio.layer("Red") is None


def _click_paper(ctl, xy):
    p = ctl.canvas.to_screen(xy)
    ctl.hover(p.x(), p.y(), _Ev())
    ctl.press(p.x(), p.y(), _Ev())
    ctl.release(p.x(), p.y(), _Ev(), False)


def test_closed_sheet_sketch_keeps_its_layer_style(tmp_path):
    """After Close, a sheet sketch keeps its layer's colour/width/linetype on the sheet (and in exports) —
    it does not fall back to the plain SKETCH style."""
    from freeshape import drawing as DW
    from freeshape.drawing import DrawingDoc, sketch_layer_style
    from freeshape.ui.drawing_ui import render_sheet_image
    QApplication.instance() or QApplication([])
    g = DrawingDoc()
    g.add_layer("Red", color="#ff0000", width=0.5, linetype="Dashed")
    sk = Sketch()
    a = sk.add_point(0, 0)
    b = sk.add_point(50, 0)
    c = sk.add_point(50, 30)
    d = sk.add_point(0, 30)
    for p, q in ((a, b), (b, c), (c, d), (d, a)):
        sk.entities[sk.add_line(p, q)]["layer"] = "Red"
    entry = {"id": g.new_id("sk"), "pos": [100.0, 80.0], "sketch": sk.to_dict()}
    g.sketches.append(entry)
    items = g.items_by_owner()[entry["id"]]
    assert items and all(it[1] == "SK:Red" for it in items)
    assert sketch_layer_style(g, "Red") == (0.5, (3.0, 1.5), "#ff0000")
    img = render_sheet_image(g, 480, 300)                    # the thumbnail draws it red, not black
    W, H = g.sheet_size()
    k = min((480 - 20) / W, (300 - 20) / H)
    ox, oy = (480 - W * k) / 2, (300 + H * k) / 2
    cx, cy = int(round(ox + 125 * k)), int(round(oy - 110 * k))   # midway along the top edge
    px = [img.pixelColor(x, y) for x in range(cx - 3, cx + 4) for y in range(cy - 3, cy + 4)]
    assert any(p.red() > 150 and p.green() < 100 and p.blue() < 100 for p in px)
    path = str(tmp_path / "sheet_layers.dxf")                # …and the DXF layer carries the colour
    DW.export_dxf(g, path)
    try:
        import ezdxf
        dxf = ezdxf.readfile(path)
        assert "SK_Red" in [l.dxf.name for l in dxf.layers]
        assert any(e.dxf.layer == "SK_Red" for e in dxf.modelspace())
    except ImportError:
        pass
    g.layer("Red")["visible"] = False                        # hidden: gone from the sheet too
    g.changed()
    assert g.items_by_owner()[entry["id"]] == []


def test_sheet_sketch_uses_the_drawing_layers():
    from freeshape.drawing import DrawingDoc
    _app, w, vp, sk = _sketch_on_top()
    w.finish_sketch()
    g = DrawingDoc()
    w._add_tab(g)                                            # now on a drawing sheet
    g.add_layer("Red", color="#ff0000")
    g.current_layer = "Red"
    w.dwg.start_sketch_on_sheet("line")
    ctl = w.dwg
    sctl = ctl.sketch_edit["sketcher"]
    assert sctl.layers is not None and sctl.current_layer == "Red"
    _click_paper(ctl, (10, 10))
    _click_paper(ctl, (60, 10))
    lines = [i for i, e in sctl.sk.entities.items() if e["type"] == "line" and not e.get("construction")]
    assert len(lines) == 1 and sctl.sk.entities[lines[0]]["layer"] == "Red"     # drawn on the current layer
    # right-click Layer ▸ in the sheet sketch (the controller's menu builder)
    sctl.hover = lines[0]
    m = QMenu(w)
    sub = w._add_sketch_layer_menu(m, sctl, g.layers)
    assert sub is not None
    acts = {a.text(): a for a in sub.actions()}
    assert acts["Red"].isChecked()
    acts["0"].trigger()
    assert sctl.sk.entities[lines[0]]["layer"] == "0"
    w.dwg.finish_sketch_edit()
    assert g.sketches[0]["sketch"]["entities"][lines[0]]["layer"] == "0"


def test_drawing_layers_persist_and_old_files():
    import json as _json
    from freeshape.drawing import DrawingDoc
    g = DrawingDoc()
    g.add_layer("Red", color="#ff0000", width=0.5)
    g.current_layer = "Red"
    sk = Sketch()
    a = sk.add_point(0, 0)
    b = sk.add_point(10, 0)
    e = sk.add_line(a, b)
    sk.entities[e]["layer"] = "Red"
    g.sketches.append({"id": "sk1", "pos": [5, 5], "sketch": sk.to_dict()})
    g2 = DrawingDoc.from_dict(_json.loads(g.to_json()), refresh=False)
    assert g2.layer("Red")["width"] == 0.5 and g2.current_layer == "Red"
    assert g2.sketches[0]["sketch"]["entities"][e]["layer"] == "Red"
    g.checkpoint()
    g.add_layer("Blue")
    g.undo()
    assert g.layer("Blue") is None                           # layer changes undo with the drawing
    d = _json.loads(g.to_json())
    d.pop("layers", None)
    d.pop("current_layer", None)                             # a drawing saved before layers existed
    g3 = DrawingDoc.from_dict(d, refresh=False)
    assert [l["name"] for l in g3.layers] == ["0"] and g3.current_layer == "0"
