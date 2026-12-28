"""Sketches drawn straight on the drawing sheet: storage in DrawingDoc, undo, files and exports, and editing one
with the Sketcher through the sheet adapter."""
import json
import os
import sys
import types

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__)))

import numpy as np  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from freeshape import drawing as DW  # noqa: E402
from freeshape import kernel as K  # noqa: E402
from freeshape.drawing import DrawingDoc, export_dxf  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402
from freeshape.ui.drawing_ui import DrawingController, SheetViewport  # noqa: E402


def rect_sketch(w=50.0, h=30.0):
    sk = Sketch()
    a = sk.add_point(0, 0)
    b = sk.add_point(w, 0)
    c = sk.add_point(w, h)
    d = sk.add_point(0, h)
    for p, q in ((a, b), (b, c), (c, d), (d, a)):
        sk.add_line(p, q)
    return sk


def add_sketch(g, pos=(100.0, 80.0), sk=None):
    entry = {"id": g.new_id("sk"), "pos": list(pos), "sketch": (sk or rect_sketch()).to_dict()}
    g.sketches.append(entry)
    return entry


def test_sheet_sketch_is_stored_and_counts_as_content():
    g = DrawingDoc()
    assert g.sketches == [] and g.is_empty()
    e = add_sketch(g)
    assert not g.is_empty()
    assert g.sketch(e["id"]) == e
    assert g.sketch("nope") is None


def test_sketch_ids_do_not_collide_with_views_or_annots():
    g = DrawingDoc()
    g.sketches.append({"id": "sk1", "pos": [0, 0], "sketch": {}})
    assert g.new_id("sk") != "sk1"
    ids = {g.new_id("sk"), g.new_id("v"), g.new_id("a")}
    assert len(ids) == 3 and "sk1" not in {g.new_id("sk")}


def test_sketch_survives_save_and_reopen(tmp_path):
    g = DrawingDoc()
    e = add_sketch(g)
    path = str(tmp_path / "sheet_sketch.fdwg")
    g.save(path)
    g2 = DrawingDoc.load(path)
    assert len(g2.sketches) == 1
    assert g2.sketches[0]["id"] == e["id"]
    assert g2.sketches[0]["pos"] == [100.0, 80.0]          # back at the same place on the sheet
    assert g2.sketches[0]["sketch"] == e["sketch"]
    # the id counter was restored past the sketch's number
    assert g2.new_id("sk") != e["id"]


def test_old_file_without_sketches_opens():
    g = DrawingDoc()
    add_sketch(g)
    d = json.loads(g.to_json())
    del d["sketches"]                                      # a drawing saved before sheet sketches existed
    g2 = DrawingDoc.from_dict(d, refresh=False)
    assert g2.sketches == [] and g2.is_empty()
    # and an old in-memory undo snapshot (no "sketches" key) restores too
    g3 = DrawingDoc()
    add_sketch(g3)
    g3._restore(json.dumps({"sheet": g3.sheet, "title": g3.title, "views": [], "annots": [], "source": None}))
    assert g3.sketches == []


def test_sketch_undo_redo_and_delete():
    g = DrawingDoc()
    g.checkpoint()
    add_sketch(g)                                          # (the controller checkpoints when the sketch is closed)
    assert len(g.sketches) == 1
    g.undo()
    assert g.sketches == [] and g.is_empty()
    g.redo()
    assert len(g.sketches) == 1
    sid = g.sketches[0]["id"]
    g.delete([sid])                                        # delete() checkpoints itself, so it comes back
    assert g.sketches == []
    g.undo()
    assert [s["id"] for s in g.sketches] == [sid]


def test_moving_a_sketch_changes_only_its_position():
    g = DrawingDoc()
    e = add_sketch(g)
    before = json.loads(json.dumps(e["sketch"]))
    e["pos"] = (np.asarray(e["pos"], float) + np.array([7.0, -3.0])).tolist()
    assert e["sketch"] == before
    items = g.items_by_owner()[e["id"]]
    xs = [x for it in items for x, _y in it[3]]
    assert abs(min(xs) - 107.0) < 1e-9


def test_sketch_items_are_printable_geometry_at_the_sheet_position():
    g = DrawingDoc()
    sk = rect_sketch()
    c = sk.add_point(25, 15)
    sk.add_circle(c, 10)
    a = sk.add_point(-20, -20)
    b = sk.add_point(70, 60)
    sk.add_line(a, b, construction=True)                   # construction: never printed
    sk.add_point_entity(sk.add_point(5, 5))                # a sketch point: never printed
    e = add_sketch(g, sk=sk)
    by = g.items_by_owner()
    assert e["id"] in by
    items = by[e["id"]]
    assert items and all(it[0] == "poly" and it[1] == "SKETCH" and it[2] == e["id"] for it in items)
    assert len(items) == 5                                 # the rectangle's 4 lines and the circle
    pts = np.array([p for it in items for p in it[3]])
    assert np.allclose(pts.min(axis=0), [100.0, 80.0])     # offset by the sketch's position
    assert np.allclose(pts.max(axis=0), [150.0, 110.0])
    assert e["id"] in {it[2] for it in g.items()}          # the flattened list (exports, thumbnail) has it too


def _dxf_points(doc):
    """(x, y) of every vertex of the entities on the SKETCH layer."""
    pts = []
    for e in doc.modelspace():
        if e.dxf.layer != "SKETCH":
            continue
        if e.dxftype() in ("LINE", "ARC"):
            pts += [tuple(e.dxf.start)[:2], tuple(e.dxf.end)[:2]]
        elif e.dxftype() == "LWPOLYLINE":
            pts += [tuple(q)[:2] for q in e.get_points("xy")]
        elif e.dxftype() in ("POLYLINE",):
            pts += [tuple(v.dxf.location)[:2] for v in e.vertices]
    return pts


# ---------------------------------------------------------------------- editing on the sheet
class _Ev:
    def modifiers(self):
        return Qt.NoModifier


def _controller(doc):
    QApplication.instance() or QApplication([])
    return DrawingController(types.SimpleNamespace(doc=doc))


def _click(ctl, paper_xy):
    p = ctl.canvas.to_screen(paper_xy)
    ctl.hover(p.x(), p.y(), _Ev())
    ctl.press(p.x(), p.y(), _Ev())
    ctl.release(p.x(), p.y(), _Ev(), False)


def _key(k):
    return types.SimpleNamespace(key=lambda: k, modifiers=lambda: Qt.NoModifier)


def test_sheet_adapter_maps_paper_coordinates():
    ctl = _controller(DrawingDoc())
    vp = SheetViewport(ctl.canvas, ctl)
    plane = K.Plane(origin=np.array([100.0, 80.0, 0.0]), xdir=np.array([1.0, 0, 0]),
                    normal=np.array([0.0, 0, 1.0]))
    p = ctl.canvas.to_screen((110.0, 90.0))
    assert np.allclose(plane.to_local(vp.ray_plane(p.x(), p.y(), plane)), (10.0, 10.0))
    assert np.allclose(vp.cam.to_screen(np.array([110.0, 90.0, 0.0]))[:2], (p.x(), p.y()))
    assert vp.cam.scale == 1.0 / ctl.canvas.z and not vp.cam.perspective
    assert vp.cam.to_screen(np.array([[110.0, 90.0, 0.0]])).shape == (1, 3)
    assert vp.pick(p.x(), p.y()) is None and vp.part_shapes == {}


def test_line_sketch_on_empty_sheet_then_close():
    g = DrawingDoc()
    ctl = _controller(g)
    ctl.start_sketch_on_sheet("line")
    assert ctl.sketch_edit is not None
    _click(ctl, (10, 10))
    _click(ctl, (60, 10))
    _click(ctl, (60, 40))
    ctl.finish_sketch_edit()
    assert ctl.sketch_edit is None and len(g.sketches) == 1
    sk = Sketch.from_dict(g.sketches[0]["sketch"])
    lines = [e for e in sk.entities.values() if e["type"] == "line" and not e.get("construction")]
    assert len(lines) == 2
    pts = np.array([q for it in g.items_by_owner()[g.sketches[0]["id"]] for q in it[3]])
    assert np.allclose(pts.min(axis=0), [10.0, 10.0]) and np.allclose(pts.max(axis=0), [60.0, 40.0])
    g.undo()                                               # one sheet undo takes the whole sketch away
    assert g.sketches == []


def test_circle_sketch_and_empty_close_creates_nothing():
    g = DrawingDoc()
    ctl = _controller(g)
    ctl.start_sketch_on_sheet("circle")
    _click(ctl, (100, 100))
    _click(ctl, (130, 100))
    ctl.finish_sketch_edit()
    assert len(g.sketches) == 1
    sk = Sketch.from_dict(g.sketches[0]["sketch"])
    circles = [e for e in sk.entities.values() if e["type"] == "circle"]
    assert len(circles) == 1 and abs(circles[0]["r"] - 30.0) < 1e-9
    undo_depth = len(g._undo)
    ctl.start_sketch_on_sheet("line")
    ctl.finish_sketch_edit()                               # closed empty: nothing created, no undo step
    assert len(g.sketches) == 1 and len(g._undo) == undo_depth


def test_escape_inside_sheet_sketch_does_not_close_it():
    g = DrawingDoc()
    ctl = _controller(g)
    ctl.start_sketch_on_sheet("line")
    _click(ctl, (10, 10))                                  # a line begun, not drawn to
    assert ctl.key(_key(Qt.Key_Escape))
    assert ctl.sketch_edit is not None                     # still editing…
    assert ctl.sketch_edit["sketcher"].chain_anchor is None   # …the half line is just dropped
    assert ctl.key(_key(Qt.Key_Escape))
    assert ctl.sketch_edit["sketcher"].tool == "select"    # second Esc: back to Select, still not closed
    ctl.finish_sketch_edit()
    assert g.sketches == []


def test_saving_mid_edit_keeps_what_was_drawn(tmp_path):
    g = DrawingDoc()
    ctl = _controller(g)
    ctl.start_sketch_on_sheet("line")
    _click(ctl, (5, 5))
    _click(ctl, (45, 5))
    path = str(tmp_path / "mid_edit.fdwg")
    g.save(path)                                           # saved while still editing
    g2 = DrawingDoc.load(path)
    assert len(g2.sketches) == 1
    sk = Sketch.from_dict(g2.sketches[0]["sketch"])
    assert any(e["type"] == "line" and not e.get("construction") for e in sk.entities.values())
    ctl.finish_sketch_edit()


# ---------------------------------------------------------------------- a closed sketch on the sheet
def _closed_line_sketch():
    """A drawing with one closed 2-segment sketch on it, made through the controller like a user would."""
    g = DrawingDoc()
    ctl = _controller(g)
    ctl.start_sketch_on_sheet("line")
    _click(ctl, (10, 10))
    _click(ctl, (60, 10))
    _click(ctl, (60, 40))
    ctl.finish_sketch_edit()
    return g, ctl, g.sketches[0]["id"]


def test_closed_sketch_is_hit_selected_and_dragged_whole():
    g, ctl, sid = _closed_line_sketch()
    p = ctl.canvas.to_screen((30, 20))                     # inside the sketch's box, on no line
    ctl.press(p.x(), p.y(), _Ev())
    assert ctl.selection == [sid]
    q = ctl.canvas.to_screen((45, 30))
    ctl.drag(q.x(), q.y(), _Ev(), True)
    assert ctl.moving()[0] == {sid}                        # drawn moved as one piece while dragging
    ctl.release(q.x(), q.y(), _Ev(), True)
    entry = g.sketch(sid)
    assert entry["pos"] == [15.0, 10.0]                    # only the position changed…
    assert Sketch.from_dict(entry["sketch"]).entities      # …the geometry itself is untouched
    pts = np.array([pt for it in g.items_by_owner()[sid] for pt in it[3]])
    assert np.allclose(pts.min(axis=0), [25.0, 20.0]) and np.allclose(pts.max(axis=0), [75.0, 50.0])
    g.undo()                                               # one undo puts it back where it was
    assert g.sketch(sid)["pos"] == [0.0, 0.0]


def test_closed_sketch_delete_key_and_undo():
    g, ctl, sid = _closed_line_sketch()
    p = ctl.canvas.to_screen((30, 20))
    ctl.press(p.x(), p.y(), _Ev())
    assert ctl.key(_key(Qt.Key_Delete))
    assert g.sketches == [] and ctl.selection == []
    g.undo()
    assert [s["id"] for s in g.sketches] == [sid]
    assert ctl.key(_key(Qt.Key_Backspace)) is False        # nothing selected now


def test_double_click_reopens_a_closed_sketch_for_editing():
    g, ctl, sid = _closed_line_sketch()
    p = ctl.canvas.to_screen((30, 20))
    ctl.double_click(p.x(), p.y())
    assert ctl.sketch_edit is not None and ctl.sketch_edit["id"] == sid
    ctl.sketch_edit["sketcher"].set_tool("line")
    _click(ctl, (60, 40))
    _click(ctl, (90, 40))
    ctl.finish_sketch_edit()
    assert g.sketch(sid)["pos"] == [0.0, 0.0]
    sk = Sketch.from_dict(g.sketch(sid)["sketch"])
    lines = [e for e in sk.entities.values() if e["type"] == "line" and not e.get("construction")]
    assert len(lines) == 3                                 # the two old segments and the new one


def test_panel_lists_the_sketch_and_double_click_edits_it():
    from freeshape.ui.drawing_ui import ROLE_ID
    g, ctl, sid = _closed_line_sketch()
    ctl.panel.populate(g, [sid])
    found = []

    def walk(item):
        if item.data(0, ROLE_ID) == sid:
            found.append(item)
        for i in range(item.childCount()):
            walk(item.child(i))

    for i in range(ctl.panel.tree.topLevelItemCount()):
        walk(ctl.panel.tree.topLevelItem(i))
    assert found and found[0].isSelected()
    ctl._panel_double(sid)
    assert ctl.sketch_edit is not None and ctl.sketch_edit["id"] == sid
    ctl.finish_sketch_edit()                               # opened and closed unchanged: still one undo step only
    assert len(g.sketches) == 1


# ---------------------------------------------------------------------- MODIFY tools and the + menu
def test_scale_tool_on_the_sheet():
    g, ctl, sid = _closed_line_sketch()
    ctl.start_sketch_on_sheet(sid=sid)
    sk = ctl.sketch_edit["sketcher"]
    _click(ctl, (35, 10))                                  # select the long line
    sel = [i for i in sk.selection if i in sk.sk.entities]
    assert len(sel) == 1 and sk.sk.entities[sel[0]]["type"] == "line"
    sk.set_tool("sk_scale")                                # (the selection is kept, like Transform/Copy)
    assert sk.selection == sel
    _click(ctl, (10, 10))                                  # scale about the line's start point
    ed = sk._editor
    assert ed is not None
    ed.setText("2")
    ed.textEdited.emit("2")
    ed.returnPressed.emit()
    QApplication.processEvents()
    pts = [sk.sk.P(p) for p in sk.sk.entity_points(sel[0])]
    assert any(np.allclose(q, (10.0, 10.0), atol=1e-3) for q in pts)
    assert any(np.allclose(q, (110.0, 10.0), atol=1e-3) for q in pts)   # doubled about (10, 10)
    ctl.finish_sketch_edit()


def test_erase_tool_on_the_sheet():
    g, ctl, sid = _closed_line_sketch()
    ctl.start_sketch_on_sheet(sid=sid)
    sk = ctl.sketch_edit["sketcher"]
    before = len([e for e in sk.sk.entities.values() if e["type"] == "line"])
    sk.set_tool("sk_erase")
    _click(ctl, (35, 10))                                  # on the long line
    after = len([e for e in sk.sk.entities.values() if e["type"] == "line" and not e.get("construction")])
    assert after == before - 1
    ctl.finish_sketch_edit()


def test_plus_menu_creates_and_switches_tools():
    from test_nav import _window
    app, w, vp = _window()
    g = DrawingDoc()
    w._add_tab(g)
    assert w.is_dwg and w.tool_stack.currentIndex() == 3
    close_btn = w._dwg_close_sketch_btn
    assert close_btn.isHidden()                            # Close sketch is only there while sketching
    w.toolbar_layouts["drawing"].apply()
    assert close_btn.isHidden()                            # …and stays hidden when the toolbar is laid out again
    btn = w.toolbar_layouts["drawing"].tools["plus"]["widget"]
    menu = w._dwg_plus_menu(btn)
    acts = {a.text(): a for a in menu.actions() if not a.isSeparator() and a.text()}
    for label in ("Line", "Circle", "Polyline", "Rectangle", "3-point arc", "Ellipse", "Spline",
                  "Polygon", "Point", "Move", "Copy", "Rotate", "Mirror", "Scale", "Offset", "Trim",
                  "Extend", "Erase", "Fillet", "Chamfer", "Dimension"):
        assert label in acts, label
    assert not acts["Mirror"].isEnabled() and not acts["Dimension"].isEnabled()   # no sketch open yet
    acts["Rectangle"].trigger()                            # CREATE: a new sketch, Rectangle already on
    assert w.dwg.sketch_edit is not None
    assert w.dwg.sketch_edit["sketcher"].tool == "rect"
    assert not close_btn.isHidden()                        # Close sketch appears while sketching
    assert w.tool_stack.currentIndex() == 4                # the sheet sketch's toolbar
    assert w._dwg_sketch_buttons["rect"].isChecked()
    menu2 = w._dwg_plus_menu(btn)                          # inside the sketch, MODIFY is on
    acts2 = {a.text(): a for a in menu2.actions() if not a.isSeparator() and a.text()}
    assert acts2["Mirror"].isEnabled() and acts2["Dimension"].isEnabled()
    acts2["Mirror"].trigger()
    assert w.dwg.sketch_edit["sketcher"].tool == "sk_mirror"
    w.finish_sketch()                                      # the empty rectangle sketch was never created
    assert w.dwg.sketch_edit is None and w.tool_stack.currentIndex() == 3 and g.sketches == []
    assert close_btn.isHidden()                            # …and Close sketch goes away again
    # and CREATE really draws: Line through the + menu, then Close
    menu3 = w._dwg_plus_menu(btn)
    acts3 = {a.text(): a for a in menu3.actions() if not a.isSeparator() and a.text()}
    acts3["Line"].trigger()
    _click(w.dwg, (10, 10))
    _click(w.dwg, (70, 10))
    w.finish_sketch()
    assert len(g.sketches) == 1
    sk = Sketch.from_dict(g.sketches[0]["sketch"])
    assert any(e["type"] == "line" and not e.get("construction") for e in sk.entities.values())


def test_sketch_reaches_pdf_and_the_thumbnail(tmp_path):
    from freeshape.ui.drawing_ui import build_groups, export_pdf, render_sheet_image
    g = DrawingDoc()
    _controller(g)                                         # (a QApplication for the painter)
    sid = add_sketch(g)["id"]                              # a 50x30 rectangle at (100, 80), clear of the border
    groups = build_groups(g.items())                       # what the PDF and the thumbnail draw
    assert sid in groups and groups[sid].box is not None
    path = str(tmp_path / "sheet.pdf")
    export_pdf(g, path, groups)
    assert os.path.getsize(path) > 0
    img = render_sheet_image(g, 480, 300, groups=groups)   # the home-page thumbnail
    W, H = g.sheet_size()
    k = min((480 - 20) / W, (300 - 20) / H)
    ox, oy = (480 - W * k) / 2, (300 + H * k) / 2
    cx, cy = int(round(ox + 125 * k)), int(round(oy - 110 * k))   # midway along its top edge
    dark = [img.pixelColor(x, y) for x in range(cx - 3, cx + 4) for y in range(cy - 3, cy + 4)]
    assert any(p.red() < 80 and p.green() < 80 and p.blue() < 80 for p in dark)


def test_dimension_value_can_be_typed_on_the_sheet():
    """Placing a dimension on a sheet sketch opens its value box on the canvas (not on the adapter, which crashed
    _ValueBox), and typed digits really change the dimension."""
    from PySide6.QtTest import QTest
    from freeshape.sketch import DIMENSIONS
    g, ctl, sid = _closed_line_sketch()
    ctl.start_sketch_on_sheet(sid=sid)
    sk = ctl.sketch_edit["sketcher"]
    sk.set_tool("dimension")
    _click(ctl, (35, 10))                                  # the long line
    _click(ctl, (35, 26))                                  # where the dimension goes: its value box opens
    ed = sk._editor
    assert ed is not None and ed.parentWidget() is ctl.canvas
    QTest.keyClicks(ed, "42")
    assert ed.text().strip() == "42"
    QTest.keyClick(ed, Qt.Key_Return)
    QApplication.processEvents()
    dims = [c for c in sk.sk.constraints if c["type"] in DIMENSIONS and not c.get("driven")]
    assert len(dims) == 1 and abs(dims[0]["value"] - 42.0) < 1e-6
    ctl.finish_sketch_edit()


# ---------------------------------------------------------------------- dimensions on a closed sketch
def test_sheet_dimension_on_a_closed_sketch():
    g, ctl, sid = _closed_line_sketch()
    ctl.set_tool("dim")
    _click(ctl, (35, 10))                                  # the sketch's long line
    _click(ctl, (35, 30))                                  # where the dimension goes
    assert len(g.annots) == 1
    a = g.annots[0]
    assert a["type"] == "skdim" and a["kind"] == "lin" and a["sketch"] == sid
    kind, data, value = g.dim_geometry(a)
    assert kind == "lin" and abs(value - 50.0) < 1e-9
    texts = [it[4] for it in g.items_by_owner()[a["id"]] if it[0] == "text"]
    assert texts == ["50"]
    g.undo()                                               # one undo takes the dimension away
    assert g.annots == []
    g.redo()
    assert len(g.annots) == 1


def test_sheet_dimension_follows_the_sketch_when_moved_and_dies_with_it():
    g, ctl, sid = _closed_line_sketch()
    ctl.set_tool("dim")
    _click(ctl, (35, 10))
    _click(ctl, (35, -6))                                  # below the line, clear of the sketch itself
    a = g.annots[0]
    ctl.set_tool("select")
    p = ctl.canvas.to_screen((60, 35))                     # on the sketch's upright, clear of the dimension
    ctl.press(p.x(), p.y(), _Ev())
    q = ctl.canvas.to_screen((65, 40))
    ctl.drag(q.x(), q.y(), _Ev(), True)
    ctl.release(q.x(), q.y(), _Ev(), True)
    assert g.sketch(sid)["pos"] == [5.0, 5.0]
    assert a["pos"] == [40.0, -1.0]                        # the dimension's placement moved with it
    _kind, (A, B, _o), value = g.dim_geometry(a)
    assert np.allclose(A, [15.0, 15.0]) and np.allclose(B, [65.0, 15.0]) and abs(value - 50.0) < 1e-9
    g.delete([sid])                                        # deleting the sketch deletes its dimensions
    assert g.annots == []


def test_sheet_diameter_dimension_on_a_closed_sketch():
    g = DrawingDoc()
    ctl = _controller(g)
    ctl.start_sketch_on_sheet("circle")
    _click(ctl, (100, 100))
    _click(ctl, (130, 100))
    ctl.finish_sketch_edit()
    sid = g.sketches[0]["id"]
    ctl.set_tool("dim")
    _click(ctl, (130, 100))                                # on the circle itself
    _click(ctl, (160, 130))                                # where Ø should go
    assert len(g.annots) == 1
    a = g.annots[0]
    assert a["kind"] == "dia"
    assert abs(g.dim_geometry(a)[2] - 60.0) < 1e-9
    texts = [it[4] for it in g.items_by_owner()[a["id"]] if it[0] == "text"]
    assert texts == ["Ø60"]


def test_sketch_exports_to_dxf_in_the_right_size(tmp_path):
    g = DrawingDoc()
    add_sketch(g)                                          # a 50x30 rectangle at (100, 80) on the paper
    p12 = str(tmp_path / "sheet12.dxf")
    DW._export_dxf_r12(g, p12)                             # the plain R12 writer (used without ezdxf)
    txt = open(p12, encoding="ascii").read().replace("\r\n", "\n")
    assert "SKETCH" in txt
    try:
        import ezdxf
    except ImportError:
        return
    path = str(tmp_path / "sheet.dxf")
    export_dxf(g, path)                                    # paper millimetres, as the sheet prints
    doc = ezdxf.readfile(path)
    assert "SKETCH" in [layer.dxf.name for layer in doc.layers]
    pts = np.array(_dxf_points(doc))
    assert len(pts)
    assert np.allclose(pts.min(axis=0), [100.0, 80.0], atol=1e-6)
    assert np.allclose(pts.max(axis=0), [150.0, 110.0], atol=1e-6)
