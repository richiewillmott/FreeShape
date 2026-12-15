"""Dialogs of the Frame tools in a real FreeShape window (headless): rows and conditional visibility,
picking from the screen, corner marks, the + Add / − Remove buttons, preview, commit, re-editing and the Cut list
table."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402
import pytest  # noqa: E402

from freeshape import features as F, frames as FR, kernel as K, units as U  # noqa: E402

from frame_helpers import (SHARP_TUBE, add, add_box, add_frame, add_sketch, bbox, curve, edge_ref,  # noqa: E402
                           face_towards, frame_parts, new_doc, parts_of, polyline, sketch_vertex)

RECT = [(0, 0), (400, 0), (400, 300), (0, 300)]


def name(label, length):
    return f"{label} - {U.length(length, 1)}"


def open_window(doc):
    from PySide6.QtWidgets import QApplication, QMessageBox
    from freeshape.ui.viewport import Pick  # noqa: F401
    app = QApplication.instance() or QApplication([])
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.No)
    from freeshape.ui.mainwindow import MainWindow
    win = MainWindow()
    win.resize(1200, 800)
    win._add_tab(doc)
    app.processEvents()
    return app, win


@pytest.fixture()
def windows():
    """open(doc) → (app, window); when the test ends, open dialogs and windows are closed."""
    made = []

    def make(doc):
        app, win = open_window(doc)
        made.append(win)
        return app, win
    yield make
    for win in made:
        if win.dialog is not None:
            win.cancel_dialog()
        table = getattr(win, "_cut_list_table", None)
        if table is not None:
            table.close()
        library = getattr(win, "_profile_library", None)
        if library is not None:
            library.ask_unsaved = lambda: "discard"
            library.close()
        win.close()


@pytest.fixture()
def window(windows):
    """Main window opened with a document containing a box and a rectangular sketch."""
    doc = new_doc()
    box = add_box(doc, 500, 0, 600, 100, 50)
    fid, (lines, pts) = add_sketch(doc, polyline(RECT, closed=True))
    app, win = windows(doc)
    return app, win, doc, dict(sketch=fid, lines=lines, points=pts, box=box)


def pick(kind, *key):
    from freeshape.ui.viewport import Pick
    return Pick(kind, tuple(key))


def spec_of(dialog, key):
    return next(sp for sp, _w in dialog.rows + dialog._inline if sp.get("key") == key)


def options(dialog, key):
    """The values a drop-down list offers."""
    w = dialog.widgets[key]
    return [w.itemData(i) for i in range(w.count())]


def shown(dialog, key):
    spec = spec_of(dialog, key)
    return spec.get("visible") is None or bool(spec["visible"](dialog.feature["params"]))


def row(dialog, key):
    return next(w for sp, w in dialog.rows + dialog._inline if sp.get("key") == key)


def choose(dialog, key, value):
    """Pick from a drop-down list or a button row."""
    w = dialog.widgets[key]
    if hasattr(w, "buttons"):
        next(b for b in w.buttons if b.property("value") == value).click()
    else:
        w.setCurrentIndex(w.findData(value))
    assert dialog.feature["params"][key] == value


def type_in(dialog, key, text):
    ed = dialog.widgets[key]
    ed.setText(text)
    ed.textEdited.emit(text)


def sub_index(doc, item, kind):
    """Index of a selection item (face / edge) within its part: the key of an on-screen click."""
    pid, sub = F.resolve(doc.state, item[1], kind)
    every = K.faces(doc.state.parts[pid].shape) if kind == "face" else K.edges(doc.state.parts[pid].shape)
    return pid, next(i for i, s in enumerate(every) if s.IsSame(sub))


def vertex_index(doc, part, point):
    pts = K.vertex_points(doc.state.parts[part.id].shape)
    return int(np.argmin([np.linalg.norm(np.asarray(q, float) - np.asarray(point, float)) for q in pts]))


def kinds(field):
    return [k for k, _r in field.items]


# ------------------------------------------------------------------------------------------- Frame
def test_frame_dialog_shows_the_rows_for_the_current_choices(window):
    _app, win, _doc, _ids = window
    win.start_feature("frame")
    d = win.dialog
    assert d is not None and d.ftype == "frame" and d.feature["name"] == "Frame 1"
    assert {"path", "profile", "lock_faces", "ref", "ov_miter", "ov_flip", "limit_start",
            "limit_end"} <= set(d.fields)
    # library: the size list of the selected family; custom dimensions and the sketch region are hidden
    assert shown(d, "family") and shown(d, "size") and options(d, "size")[:2] == ["20x20x2", "25x25x2"]
    assert d.feature["params"]["size"] == "40x40x3" and d.widgets["size"].currentData() == "40x40x3"
    assert not shown(d, "c_w") and not shown(d, "profile") and not shown(d, "flip")
    assert not shown(d, "lock_faces") and not shown(d, "ov_butt") and not shown(d, "limit_start")
    choose(d, "family", "ipe")                 # the sizes follow the type; the size is the type's usual one
    assert options(d, "size") == ["80", "100", "120", "140", "160", "180", "200", "220", "240", "270", "300",
                                  "330", "360", "400", "450", "500", "550", "600", "custom"]
    assert d.feature["params"]["size"] == "100" and d.widgets["size"].currentData() == "100"
    choose(d, "size", "custom")
    assert all(shown(d, k) for k in ("c_w", "c_h", "c_t", "c_tf", "c_r")) and not shown(d, "c_lip")
    choose(d, "family", "round")               # (Custom… is every type's: it stays)
    assert d.feature["params"]["size"] == "custom"
    assert shown(d, "c_w") and not any(shown(d, k) for k in ("c_h", "c_t", "c_tf", "c_r"))
    choose(d, "source", "sketch")
    assert shown(d, "profile") and not shown(d, "family") and not shown(d, "size") and not shown(d, "c_w")
    choose(d, "corner", "butt")
    assert shown(d, "flip")
    for key, fields in (("lock", ["lock_faces"]), ("overrides", ["ov_miter", "ov_butt", "ov_coped", "ov_none"]),
                        ("limit", ["limit_start", "limit_end"])):
        d.widgets[key].setChecked(True)
        assert d.feature["params"][key] is True and all(shown(d, f) for f in fields)
    # the dialog rows are really hidden and shown; the corner flip is FreeShape's arrow button
    d._sync_visibility()
    assert not row(d, "family").isVisibleTo(d) and row(d, "profile").isVisibleTo(d)
    flip = d.widgets["flip"]
    assert flip.isVisibleTo(d) and flip.objectName() == "flipButton"
    flip.click()
    assert d.feature["params"]["flip"] is True
    assert d.widgets["_corners"].text().startswith("Click one of the corner boxes")


def test_frame_path_is_picked_from_sketch_curves_edges_faces_and_vertices(window):
    app, win, doc, ids = window
    win.start_feature("frame")
    d, vp = win.dialog, win.viewport
    path = d.fields["path"]
    assert d.active_field is path                                                  # the first click goes to the path
    assert {"sketch_line", "edge", "face", "part", "vertex", "sketch_point"} <= set(vp.select_filter)
    for line in ids["lines"]:
        d.handle_pick(pick("sketch_line", ids["sketch"], line))
    assert kinds(path) == ["edge"] * 4
    assert all(r["kind"] == "sketch_curve" and r["sketch"] == ids["sketch"] for _k, r in path.items)
    d.handle_pick(pick("sketch_line", ids["sketch"], ids["lines"][0]))             # clicking again removes it
    assert len(path.items) == 3
    d.handle_pick(pick("sketch_line", ids["sketch"], ids["lines"][0]))
    box = ids["box"]
    d.handle_pick(pick("face", box.id, 0))                                 # a face: one pick, its edges are followed
    assert kinds(path)[4:] == ["face"] and path.items[4][1]["part"] == box.id
    d.handle_pick(pick("face", box.id, 0))                                         # clicking again removes it
    assert len(path.items) == 4
    d.handle_pick(pick("part", box.id))                                            # an object from the Parts list
    assert path.items[4:] == [("part", box.id)]
    d.handle_pick(pick("part", box.id))
    assert len(path.items) == 4
    d.handle_pick(pick("edge", box.id, 0))
    d.handle_pick(pick("vertex", box.id, 0))
    d.handle_pick(pick("sketch_point", ids["sketch"], ids["points"][0]))
    assert kinds(path)[4:] == ["edge", "vertex", "vertex"]
    assert path.items[-1][1]["kind"] == "sketch_point"
    app.processEvents()


def test_frame_is_previewed_committed_and_edited_in_the_window(window):
    app, win, doc, ids = window
    win.start_feature("frame")
    d = win.dialog
    for line in ids["lines"]:
        d.handle_pick(pick("sketch_line", ids["sketch"], line))
    choose(d, "family", "rhs")
    d._do_preview()
    assert not d.err.isVisibleTo(d) or not d.err.text()
    assert len(win.viewport.see_through) == 4                                      # four parts in the preview
    win.commit_dialog()
    f = next(f for f in doc.features if f["type"] == "frame")
    assert not doc.errors, doc.errors
    parts = frame_parts(doc, f)
    assert [p.name for p in parts] == [name("RHS 60x40x3", 460), name("RHS 60x40x3", 360)] * 2
    assert all(K.is_valid(p.shape) for p in parts)
    assert ids["sketch"] not in doc.hidden_features                                # the path sketch stays visible
    # editing: the dialog opens with the stored values; changing the corner type rebuilds the parts
    win.start_feature("frame", edit_fid=f["id"])
    d = win.dialog
    assert d is not None and not d.is_new and len(d.fields["path"].items) == 4
    assert d.widgets["family"].currentData() == "rhs"
    choose(d, "corner", "butt")
    win.commit_dialog()
    assert not doc.errors, doc.errors
    names = [p.name for p in frame_parts(doc, doc.feature(f["id"]))]
    assert names == [name("RHS 60x40x3", n) for n in (460, 300, 400, 240)]
    doc.undo()
    assert [p.name for p in frame_parts(doc, f)] == [name("RHS 60x40x3", 460), name("RHS 60x40x3", 360)] * 2


def test_frame_number_boxes_take_the_document_unit_and_expressions(window):
    _app, win, doc, ids = window
    win.start_feature("frame")
    d = win.dialog
    for line in ids["lines"][:1]:
        d.handle_pick(pick("sketch_line", ids["sketch"], line))
    choose(d, "size", "custom")
    type_in(d, "c_w", "25*2")
    type_in(d, "c_t", "5 mm")
    type_in(d, "angle", "45")
    assert d.feature["params"]["c_w"] == pytest.approx(50) and d.feature["params"]["c_t"] == pytest.approx(5)
    assert d.feature["params"]["angle"] == pytest.approx(45)
    type_in(d, "c_t", "0")                                                         # minimum is 0.01: rejected
    assert "c_t" in d._field_errors
    type_in(d, "c_t", "5")
    win.commit_dialog()
    assert not doc.errors, doc.errors
    f = next(f for f in doc.features if f["type"] == "frame")
    assert frame_parts(doc, f)[0].name == name("SHS 50x50x5", 400)


def test_frame_sizes_follow_variables():
    from freeshape import variables as V
    doc = new_doc()
    V.add(doc, "w", expr="60")
    fid, (lines, _) = add_sketch(doc, polyline([(0, 0), (300, 0)]))
    _f, parts = add_frame(doc, [curve(fid, lines[0])], family="shs", size_shs="custom", c_w="#w", c_t="#w / 20",
                          c_r=0.0)
    assert parts[0].name == name("SHS 60x60x3", 300)
    g, _ = add(doc, "gusset", expect_error=True, length="#w", thickness="#w / 10")
    assert "straight edge" in _                                    # the numbers resolved: what is missing is the pick


def test_frame_region_and_limit_boxes_take_their_picks(window):
    app, win, doc, ids = window
    win.start_feature("frame")
    d = win.dialog
    choose(d, "source", "sketch")
    d.activate(d.fields["profile"])
    d.handle_pick(pick("region", ids["sketch"], 0))
    assert kinds(d.fields["profile"]) == ["region"]
    d.widgets["limit"].setChecked(True)
    d.activate(d.fields["limit_start"])
    d.handle_pick(pick("plane", "std", "Right"))
    assert d.fields["limit_start"].items == [("plane", {"kind": "std", "name": "Right"})]
    d.activate(d.fields["limit_end"])
    d.handle_pick(pick("face", ids["box"].id, 0))
    assert kinds(d.fields["limit_end"]) == ["face"]
    d.activate(d.fields["ref"])
    d.handle_pick(pick("sketch_line", ids["sketch"], ids["lines"][0]))
    assert kinds(d.fields["ref"]) == ["axis"]
    d.handle_pick(pick("plane", "std", "Front"))                       # single-pick box: the new one replaces the old
    assert kinds(d.fields["ref"]) == ["plane"]
    p = d.feature["params"]                                                        # boxes are stored as [kind, item]
    assert p["limit_start"] == [["plane", {"kind": "std", "name": "Right"}]] and p["profile"][0][0] == "region"


def click(win, point):
    """Click a model point on screen: FreeShape's own picking route (viewport.pick → dialog)."""
    vp = win.viewport
    sx, sy = (float(v) for v in vp.cam.to_screen(np.array([point], float))[0][:2])
    vp.last_click = (sx, sy)
    got = vp.pick(sx, sy)
    assert got is not None, f"nothing under the click at {point}"
    vp.pick_handler(got)
    return got


def hover(win, point):
    """Move the mouse over a model point; returns what FreeShape would highlight."""
    vp = win.viewport
    vp._hover_xy = tuple(float(v) for v in vp.cam.to_screen(np.array([point], float))[0][:2])
    vp._do_hover()
    return vp.hover


def frame_dialog(win, ids, overrides=True):
    win.viewport.set_standard_view("Isometric", animate=False)
    win.viewport.fit(animate=False)
    win.start_feature("frame")
    d = win.dialog
    d.activate(d.fields["path"])
    for line in ids["lines"]:
        d.handle_pick(pick("sketch_line", ids["sketch"], line))
    d.widgets["overrides"].setChecked(overrides)
    d._show_overlays()
    return d


def under(win, point, dx=0.0, dy=0.0):
    """What a click at a model point on screen (offset by dx, dy pixels) would pick; None if nothing."""
    vp = win.viewport
    sx, sy = (float(v) for v in vp.cam.to_screen(np.array([point], float))[0][:2])
    return vp.pick(sx + dx, sy + dy)


def marks(win):
    return [key for key, _g in win.viewport.overlays if key is not None and key[0] == "_frame_corner"]


def dots(win):
    """Corner points: {(x, y): (size in pixels, color)}."""
    return {tuple(int(round(v)) for v in g[0][:2]): (g[1], g[2]) for key, (kind, g) in win.viewport.overlays
            if key is not None and key[0] == "_frame_corner" and kind == "point"}


def test_frame_corners_are_marked_and_highlight_under_the_mouse(window):
    """"Corner overrides" on: every corner of the path has a mark that is highlighted under the mouse."""
    app, win, doc, ids = window
    d = frame_dialog(win, ids, overrides=False)
    assert marks(win) == [] and hover(win, (400, 300, 0)).key[0] == "path"
    d.widgets["overrides"].setChecked(True)
    d._show_overlays()
    assert len(marks(win)) == 4                                         # the four corners of the rectangle
    for corner in RECT:
        h = hover(win, (*corner, 0))
        assert h.kind == "overlay" and h.key[0] == "_frame_corner"      # FreeShape draws it in the hover color
    assert len({hover(win, (*c, 0)).key for c in RECT}) == 4
    assert hover(win, (200, 0, 0)).key[0] == "path"                     # middle of the curve: the path itself
    d.activate(d.fields["path"])
    click(win, (200, 0, 0))                                             # with one edge removed, two corners remain
    d._show_overlays()
    assert len(d.fields["path"].items) == 3 and len(marks(win)) == 2
    d.widgets["overrides"].setChecked(False)
    d._show_overlays()
    assert marks(win) == []


def test_frame_corner_overrides_are_picked_by_clicking_the_corners(window):
    """The corners lie on the selected path curves. With a corner box active, clicking a corner must pick the
    corner and must not deselect the path curve."""
    app, win, doc, ids = window
    d = frame_dialog(win, ids)
    click(win, (400, 300, 0))                                          # path box active: the corner mark does nothing
    assert len(d.fields["path"].items) == 4 and not any(d.fields[k].items for k in d.fields if k.startswith("ov_"))
    assert "corner boxes first" in win.status.currentMessage()
    d.activate(d.fields["ov_butt"])
    assert click(win, (400, 300, 0)).key[0] == "_frame_corner"
    assert len(d.fields["path"].items) == 4                             # the path is unchanged
    assert [(k, r["kind"]) for k, r in d.fields["ov_butt"].items] == [("vertex", "sketch_point")]
    d.activate(d.fields["ov_none"])
    d._show_overlays()
    click(win, (0, 0, 0))
    assert len(d.fields["ov_none"].items) == 1 and len(d.fields["path"].items) == 4
    d._show_overlays()
    from freeshape.ui import theme
    got = dots(win)
    assert len(got) == 4                                                # all are fixed-size points
    assert got[(400, 300)] == got[(0, 0)] == (9.0, theme.SELECT)     # selected corners: selection color, a bit larger
    assert got[(400, 0)] == got[(0, 300)] == (7.0, theme.SKETCH_FREE)
    # selected corners are shown only by their points (no model-sized plus marks)
    assert not any(key is not None and key[0].startswith("ov_") for key, _g in win.viewport.overlays)
    win.commit_dialog()
    assert not doc.errors, doc.errors
    f = next(f for f in doc.features if f["type"] == "frame")
    # corner (0,0) is "None": both ends stop at the node; corner (400,300) is butt; the other two are miter
    assert [p.name for p in frame_parts(doc, f)] == [name("SHS 40x40x3", n) for n in (420, 340, 400, 320)]
    # corners can be picked while editing too. Clicking the same corner again removes it from the box
    doc.hidden_features.add(ids["sketch"])                              # also while the sketch is hidden
    win.start_feature("frame", edit_fid=f["id"])
    d = win.dialog
    d._show_overlays()
    assert len(marks(win)) == 4
    d.activate(d.fields["ov_butt"])
    click(win, (400, 300, 0))
    assert d.fields["ov_butt"].items == [] and len(d.fields["path"].items) == 4
    assert under(win, (400, 150, 0)) is None                            # mid-curve is not a corner: cannot be picked
    assert d.fields["ov_butt"].items == [] and len(d.fields["path"].items) == 4
    click(win, (400, 0, 0))
    assert [r["c"] for _k, r in d.fields["ov_butt"].items] == [[400.0, 0.0, 0.0]]
    # a corner has one type: clicked in another type box it moves there; "Flip corner at" is kept separately
    d.activate(d.fields["ov_coped"])
    d._show_overlays()
    click(win, (400, 0, 0))
    assert d.fields["ov_butt"].items == [] and len(d.fields["ov_coped"].items) == 1
    d.activate(d.fields["ov_flip"])
    d._show_overlays()
    click(win, (400, 0, 0))
    assert len(d.fields["ov_coped"].items) == 1 and len(d.fields["ov_flip"].items) == 1
    d.activate(d.fields["path"])
    click(win, (200, 0, 0))                                             # in the path box, FreeShape's own behavior
    assert len(d.fields["path"].items) == 3


def test_corner_boxes_take_only_corners(window):
    """With a corner box active only the path's corner points can be picked: the model, the sketch and the other
    highlights do not react to the mouse; picks arriving by other routes do not enter the box either."""
    app, win, doc, ids = window
    d = frame_dialog(win, ids)
    vp, box, path = win.viewport, ids["box"], d.fields["path"]
    for key in ("ov_miter", "ov_butt", "ov_coped", "ov_none", "ov_flip"):
        d.activate(d.fields[key])
        assert vp.select_filter == set(), key                           # nothing in the model can be picked
        assert vp.overlays and all(k is None or k[0] == "_frame_corner" for k, _g in vp.overlays)
        assert under(win, (200, 0, 0)) is None                          # path curve
        assert under(win, (550, 50, 50)) is None                        # top face of the box
        assert under(win, (600, 100, 50)) is None                       # corner of the box
        for stray in (pick("sketch_point", ids["sketch"], ids["points"][0]), pick("vertex", box.id, 0),
                      pick("edge", box.id, 0), pick("face", box.id, 0), pick("part", box.id),
                      pick("sketch_line", ids["sketch"], ids["lines"][0]), pick("overlay", "path", 0)):
            d.handle_pick(stray)
        assert d.fields[key].items == [] and len(path.items) == 4, key
        assert hover(win, (400, 0, 0)).key[0] == "_frame_corner"
        click(win, (400, 0, 0))
        assert [r["c"] for _k, r in d.fields[key].items] == [[400.0, 0.0, 0.0]], key
        d._show_overlays()
        click(win, (400, 0, 0))                                         # clicking again removes it
        assert d.fields[key].items == []
    d.activate(path)                                                    # in the path box everything is as before
    assert {"face", "edge", "part", "vertex", "sketch_line"} <= set(vp.select_filter)
    assert all(k is not None for k, _g in vp.overlays)
    assert hover(win, (200, 0, 0)).key[0] == "path" and under(win, (550, 50, 50)).kind == "face"


def test_corner_points_are_only_at_real_corners_and_keep_their_size_on_screen(windows):
    """The joint of curves that merge tangentially into one member is not a corner. Like sketch points, the points
    have a fixed size on screen: they do not grow when zooming in and are clicked from a few pixels away."""
    doc = new_doc()
    fid, (lines, pts) = add_sketch(doc, polyline([(0, 0), (200, 0), (400, 0), (400, 300)]))
    app, win = windows(doc)
    d = frame_dialog(win, dict(sketch=fid, lines=lines))
    vp = win.viewport
    assert set(dots(win)) == {(400, 0)}                                 # (200, 0): the two lines become one member
    d.widgets["merge"].setChecked(False)
    d._show_overlays()
    assert set(dots(win)) == {(200, 0), (400, 0)}                       # merge off: two ends meet there as well
    d.widgets["merge"].setChecked(True)
    d.activate(d.fields["ov_butt"])
    for zoom in (1.0, 0.2, 5.0):
        vp.cam.scale *= zoom
        d._show_overlays()
        assert dots(win) == {(400, 0): (7.0, __import__("freeshape.ui.theme", fromlist=["x"]).SKETCH_FREE)}
        for dx, dy in ((6, 0), (-6, 0), (0, 6), (0, -6)):
            assert under(win, (400, 0, 0), dx, dy).key[0] == "_frame_corner", (zoom, dx, dy)
        for dx, dy in ((12, 0), (-12, 0), (0, 12), (0, -12)):
            assert under(win, (400, 0, 0), dx, dy) is None, (zoom, dx, dy)
    click(win, (400, 0, 0))
    win.commit_dialog()
    assert not doc.errors, doc.errors
    f = next(f for f in doc.features if f["type"] == "frame")
    assert [p.name for p in frame_parts(doc, f)] == [name("SHS 40x40x3", n) for n in (420, 280)]


def test_frame_follows_the_edges_of_a_picked_face_or_part(window):
    """When a face or an object is picked for the path, Frame uses its edges; the highlight is the edges too, and
    the corners are their corners."""
    app, win, doc, ids = window
    box = ids["box"]                                                    # x 500..600, y 0..100, z 0..50
    win.viewport.set_standard_view("Isometric", animate=False)
    win.viewport.fit(animate=False)
    win.start_feature("frame")
    d, vp = win.dialog, win.viewport
    path = d.fields["path"]
    choose(d, "size", "20x20x2")
    top, side = face_towards(doc, box, (0, 0, 1)), face_towards(doc, box, (1, 0, 0))
    d.handle_pick(pick("face", *sub_index(doc, top, "face")))
    d._do_preview()
    assert kinds(path) == ["face"] and not d.err.text() and len(vp.see_through) == 4
    shown_as = [kind for key, (kind, _g) in vp.overlays if key == ("path", 0)]
    assert shown_as == ["poly"] * 4                                     # four edge lines (not a face fill)
    d.handle_pick(pick("face", *sub_index(doc, side, "face")))          # adjacent face: shared edge is used once
    d._do_preview()
    assert kinds(path) == ["face", "face"] and not d.err.text() and len(vp.see_through) == 7
    got = click(win, (550, 0, 50))                                    # clicking the edge highlight deselects the face
    assert got.kind == "overlay" and got.key == ("path", 0) and len(path.items) == 1
    d.handle_pick(pick("face", *sub_index(doc, side, "face")))
    assert path.items == []
    d.handle_pick(pick("part", box.id))                                 # object: all its edges
    d._do_preview()
    assert path.items == [("part", box.id)] and not d.err.text() and len(vp.see_through) == 12
    assert [kind for key, (kind, _g) in vp.overlays if key == ("path", 0)] == ["poly"] * 12
    d.handle_pick(pick("part", box.id))
    # the face's corners become corner points too; the picked corner is the part's vertex
    d.handle_pick(pick("face", *sub_index(doc, top, "face")))
    d.widgets["overrides"].setChecked(True)
    d._show_overlays()
    assert set(dots(win)) == {(500, 0), (600, 0), (600, 100), (500, 100)}
    d.activate(d.fields["ov_butt"])
    click(win, (600, 100, 50))
    assert [(k, r["kind"], r["part"]) for k, r in d.fields["ov_butt"].items] == [("vertex", "vertex", box.id)]
    win.commit_dialog()
    assert not doc.errors, doc.errors
    f = next(f for f in doc.features if f["type"] == "frame")
    assert f["params"]["path"][0][0] == "face"
    assert sorted(p.name for p in frame_parts(doc, f)) == sorted(
        name("SHS 20x20x2", n) for n in (120, 120, 120, 100))  # three miter corners, a butt joint at (600, 100)


def test_a_sketch_clicked_in_the_feature_list_becomes_the_path(window):
    """With the path box active, clicking a sketch in the feature list puts the sketch into the path as one pick:
    Frame follows all its curves. Its corners become corner points too."""
    app, win, doc, ids = window
    win.viewport.set_standard_view("Isometric", animate=False)
    win.viewport.fit(animate=False)
    win.start_feature("frame")
    d, vp = win.dialog, win.viewport
    path = d.fields["path"]
    win._tree_plane_clicked("feature:" + ids["sketch"])
    assert path.items == [("sketch", ids["sketch"])]
    assert path.list.item(0).text().strip().startswith(doc.feature(ids["sketch"])["name"])
    d._do_preview()
    assert not d.err.text() and len(vp.see_through) == 4
    assert [kind for key, (kind, _g) in vp.overlays if key == ("path", 0)] == ["poly"] * 4
    win._tree_plane_clicked("feature:" + ids["sketch"])                 # clicking again removes it
    assert path.items == []
    win._tree_plane_clicked("feature:" + ids["sketch"])
    d.widgets["overrides"].setChecked(True)
    d._show_overlays()
    assert set(dots(win)) == set(RECT)
    d.activate(d.fields["ov_butt"])
    win._tree_plane_clicked("feature:" + ids["sketch"])                 # a corner box does not take a sketch
    assert d.fields["ov_butt"].items == [] and len(path.items) == 1
    click(win, (400, 300, 0))
    assert [(k, r["kind"]) for k, r in d.fields["ov_butt"].items] == [("vertex", "sketch_point")]
    win.commit_dialog()
    assert not doc.errors, doc.errors
    f = next(f for f in doc.features if f["type"] == "frame")
    assert f["params"]["path"] == [["sketch", ids["sketch"]]]
    # corner (400, 300) is butt: one runs to the corner (300 + 20 + 20), the other butts against it (400 + 20 - 20)
    assert [p.name for p in frame_parts(doc, f)] == [name("SHS 40x40x3", n) for n in (440, 340, 400, 340)]
    # a sketch that comes later cannot go into the path; when editing, the selection stays in place
    later, _ = add_sketch(doc, polyline([(0, 500), (300, 500)]))
    win.start_feature("frame", edit_fid=f["id"])
    d = win.dialog
    assert d.fields["path"].items == [("sketch", ids["sketch"])]
    d.activate(d.fields["path"])
    win._tree_plane_clicked("feature:" + later)
    assert len(d.fields["path"].items) == 1 and "above this feature" in win.status.currentMessage()


def test_a_click_on_the_path_highlight_goes_to_the_active_box(window):
    """With another box active ("Angle reference", "Limit…"), clicking a curve on the path or another box's
    highlight does not change that box: the geometry underneath goes into the active box."""
    app, win, doc, ids = window
    d = frame_dialog(win, ids, overrides=False)
    path, ref = d.fields["path"], d.fields["ref"]
    before = list(path.items)
    d.activate(ref)
    assert click(win, (200, 0, 0)).key[0] == "path"                     # the click lands on the path highlight
    assert path.items == before                                         # the path is unchanged
    assert [(k, r["kind"], r["line"]) for k, r in ref.items] == [("axis", "sketch_line", ids["lines"][0])]
    d._show_overlays()
    click(win, (400, 150, 0))                                 # single-pick box: the new one replaces the old
    assert path.items == before and [r["line"] for _k, r in ref.items] == [ids["lines"][1]]
    d._show_overlays()
    click(win, (400, 150, 0))                                # clicking the same one again removes it from the box
    assert path.items == before and ref.items == []
    click(win, (400, 150, 0))
    d._show_overlays()
    # with the path box active, clicking the reference's highlight also changes the path, not the reference
    d.activate(path)
    click(win, (400, 150, 0))                                          # the line is in both boxes: it leaves the path
    d._show_overlays()
    assert len(ref.items) == 1 and len(path.items) == 3
    click(win, (400, 150, 0))                                           # now only the reference line is there
    d._show_overlays()
    assert len(ref.items) == 1 and len(path.items) == 4                 # the reference stays, the line joins the path
    # a highlight over something the active box cannot take: nothing changes
    d.widgets["limit"].setChecked(True)
    d.activate(d.fields["limit_start"])
    d._show_overlays()
    click(win, (200, 0, 0))
    assert len(path.items) == 4 and d.fields["limit_start"].items == []
    # the box's own highlight: FreeShape's own behavior (it is deselected)
    d.activate(path)
    d._show_overlays()
    click(win, (200, 0, 0))
    assert len(path.items) == 3
    win.commit_dialog()
    assert not doc.errors, doc.errors


def test_a_corner_with_two_override_types_is_reported():
    doc = new_doc()
    fid, (lines, pts) = add_sketch(doc, polyline(RECT, closed=True))
    corner = sketch_vertex(doc, fid, pts[1])
    _f, error = add_frame(doc, [curve(fid, l) for l in lines], expect_error=True, overrides=True,
                          ov_butt=[corner], ov_none=[corner], family="shs", size_shs="40x40x3")
    assert "two override types" in error


def test_other_dialogs_keep_their_own_picking(window):
    """Corner picking exists only in the Frame dialog: in another feature, clicking the highlight still removes
    the pick."""
    _app, win, doc, ids = window
    win.start_feature("delete_part")
    d = win.dialog
    d.handle_pick(pick("part", ids["box"].id))
    assert len(d.fields["parts"].items) == 1
    d.handle_pick(pick("overlay", "parts", 0))
    assert d.fields["parts"].items == [] and [k for k, _g in d.overlays() if k[0] == "_frame_corner"] == []


# ------------------------------------------------------------------------------------------- Tag profile + Alignment
def profile_doc():
    doc = new_doc()
    prof, (_l, pts) = add_sketch(doc, polyline([(0, 0), (30, 0), (30, 20), (0, 20)], closed=True), plane="Front")
    path, (lines, _p) = add_sketch(doc, polyline([(100, 100), (200, 100)]))
    return doc, dict(profile=prof, points=pts, path=path, lines=lines)


def test_tag_profile_dialog(windows):
    doc, ids = profile_doc()
    app, win = windows(doc)
    win.start_feature("tag_profile")
    d, vp = win.dialog, win.viewport
    assert d.active_field is d.fields["profile"] and {"region", "sketch_line"} <= set(vp.select_filter)
    d.handle_pick(pick("region", ids["profile"], 0))
    assert kinds(d.fields["profile"]) == ["region"]
    d.activate(d.fields["points"])
    assert set(vp.select_filter) == {"sketch_point"}                               # sketch points only
    d.handle_pick(pick("sketch_point", ids["profile"], ids["points"][2]))
    assert [r["kind"] for _k, r in d.fields["points"].items] == ["sketch_point"]
    type_in(d, "standard", "ACME 30x20")
    type_in(d, "description", "Solid bar 30x20")
    # columns: + Add column opens a row, − Remove last column clears and closes the last one
    assert not shown(d, "col_1_header") and not shown(d, "_del_column") and shown(d, "_add_column")
    d.widgets["_add_column"].click()
    d.widgets["_add_column"].click()
    assert d.feature["params"]["n_columns"] == 2 and shown(d, "col_2_value") and not shown(d, "col_3_header")
    type_in(d, "col_1_header", "Material")
    type_in(d, "col_1_value", "S235")
    type_in(d, "col_2_header", "Finish")
    type_in(d, "col_2_value", "Painted")
    d.widgets["_del_column"].click()
    assert d.feature["params"]["n_columns"] == 1 and d.feature["params"]["col_2_header"] == ""
    assert d.widgets["col_2_header"].text() == "" and not shown(d, "col_2_header")
    for _ in range(FR.MAX_COLUMNS + 2):                                            # at most 6 columns
        d.widgets["_add_column"].click()
    assert d.feature["params"]["n_columns"] == FR.MAX_COLUMNS and not shown(d, "_add_column")
    for _ in range(FR.MAX_COLUMNS - 1):
        d.widgets["_del_column"].click()
    assert d.widgets["default_points"].isChecked()
    win.commit_dialog()
    assert not doc.errors, doc.errors
    tag = doc.state.profile_tags[ids["profile"]]
    assert tag["standard"] == "ACME 30x20" and tag["description"] == "Solid bar 30x20"
    assert tag["columns"] == [["Material", "S235"]] and len(tag["points"]) == 1 and tag["default_points"] is True
    # editing again: the values come back
    f = next(f for f in doc.features if f["type"] == "tag_profile")
    win.start_feature("tag_profile", edit_fid=f["id"])
    d = win.dialog
    assert d.widgets["standard"].text() == "ACME 30x20" and d.widgets["col_1_header"].text() == "Material"
    assert shown(d, "col_1_header") and len(d.fields["points"].items) == 1
    d.widgets["default_points"].setChecked(False)
    win.commit_dialog()
    assert doc.state.profile_tags[ids["profile"]]["default_points"] is False


def options(dialog, key):
    cb = dialog.widgets[key]
    return [cb.itemData(i) for i in range(cb.count())]


def test_frame_alignment_lists_the_points_of_a_tagged_profile(windows):
    doc, ids = profile_doc()
    sr = doc.state.sketches[ids["profile"]]
    region = ["region", F.region_ref(sr, ids["profile"], sr.regions[0])]
    add(doc, "tag_profile", profile=[region], points=[sketch_vertex(doc, ids["profile"], ids["points"][2])],
        description="Bar 30x20")
    app, win = windows(doc)
    win.start_feature("frame")
    d = win.dialog
    assert options(d, "align") == [v for v, _l in FR.ALIGNMENTS]
    d.handle_pick(pick("sketch_line", ids["path"], ids["lines"][0]))
    choose(d, "source", "sketch")
    d.activate(d.fields["profile"])
    d.handle_pick(pick("region", ids["profile"], 0))
    n = len(FR.ALIGNMENTS)                                                         # the tag's point, then the corners
    assert options(d, "align")[n:] == ["tag:0"] + [f"corner:{k}" for k in range(4)]
    assert d.widgets["align"].itemText(n) == "Profile point 1"
    choose(d, "align", "tag:0")
    d.handle_pick(pick("region", ids["profile"], 0))                             # profile removed: the point goes too
    assert options(d, "align") == [v for v, _l in FR.ALIGNMENTS]
    assert d.feature["params"]["align"] == "origin" and d.widgets["align"].currentData() == "origin"
    d.handle_pick(pick("region", ids["profile"], 0))
    choose(d, "align", "tag:0")
    win.commit_dialog()
    assert not doc.errors, doc.errors
    f = next(f for f in doc.features if f["type"] == "frame")
    (part,) = frame_parts(doc, f)
    assert part.name == name("Bar 30x20", 100)
    lo, hi = bbox(part.shape)
    assert (float(hi[1]), float(hi[2])) == pytest.approx((100, 0))                 # corner (30, 20) is on the path
    win.start_feature("frame", edit_fid=f["id"])                                   # option still there when editing
    assert win.dialog.widgets["align"].currentData() == "tag:0"


def test_frame_alignment_offset_corners_and_a_picked_point(windows):
    doc, ids = profile_doc()
    app, win = windows(doc)
    win.start_feature("frame")
    d, n = win.dialog, len(FR.ALIGNMENTS)
    d.handle_pick(pick("sketch_line", ids["path"], ids["lines"][0]))
    # offset: X / Y rows once the box is checked
    assert shown(d, "align_offset") and not shown(d, "align_dx") and not shown(d, "align_dy")
    d.widgets["align_offset"].setChecked(True)
    assert shown(d, "align_dx") and shown(d, "align_dy") and row(d, "align_dx").isVisibleTo(d)
    type_in(d, "align_dx", "10")
    type_in(d, "align_dy", "-5")
    # library: a rounded standard tube has no corners; a sharp custom tube adds four corners to the list
    assert options(d, "align") == [v for v, _l in FR.ALIGNMENTS] and not shown(d, "align_at")
    choose(d, "size", "custom")
    assert options(d, "align")[n:] == [f"corner:{k}" for k in range(4)]
    assert d.widgets["align"].itemText(n) == "Corner 1 (-20, 20)"
    choose(d, "align", "corner:0")
    type_in(d, "c_r", "5")                                                     # rounded corners: the option goes
    assert options(d, "align") == [v for v, _l in FR.ALIGNMENTS] and d.feature["params"]["align"] == "origin"
    type_in(d, "c_r", "0")
    choose(d, "align", "corner:0")
    win.commit_dialog()
    assert not doc.errors, doc.errors
    f = next(f for f in doc.features if f["type"] == "frame")
    lo, hi = bbox(frame_parts(doc, f)[0].shape)                           # top-left on the path, then shifts (10, -5)
    assert (lo[1] - 100, hi[1] - 100, lo[2], hi[2]) == pytest.approx((10, 50, -45, -5), abs=1e-6)
    # sketch profile: a corner from the list or a point clicked in the sketch
    win.start_feature("frame", edit_fid=f["id"])
    d = win.dialog
    assert d.widgets["align_offset"].isChecked() and d.widgets["align"].currentData() == "corner:0"
    d.widgets["align_offset"].setChecked(False)
    choose(d, "source", "sketch")
    assert shown(d, "align_at") and row(d, "align_at").isVisibleTo(d)
    d.activate(d.fields["profile"])
    d.handle_pick(pick("region", ids["profile"], 0))
    assert d.widgets["align"].itemText(n + 1) == "Corner 2 (30, 20)"
    d.activate(d.fields["align_at"])
    assert "sketch_point" in win.viewport.select_filter
    d.handle_pick(pick("sketch_point", ids["profile"], ids["points"][2]))      # (30, 20) in the sketch
    assert kinds(d.fields["align_at"]) == ["vertex"] and not shown(d, "align")  # picked point replaces list
    d.handle_pick(pick("sketch_point", ids["profile"], ids["points"][0]))  # one point: new replaces the old
    assert len(d.fields["align_at"].items) == 1
    d.handle_pick(pick("sketch_point", ids["profile"], ids["points"][2]))
    win.commit_dialog()
    assert not doc.errors, doc.errors
    lo, hi = bbox(frame_parts(doc, f)[0].shape)
    assert (float(hi[1]), float(hi[2])) == pytest.approx((100, 0))             # corner (30, 20) is on the path
    win.start_feature("frame", edit_fid=f["id"])                               # point released: the list is back
    d = win.dialog
    assert not shown(d, "align") and len(d.fields["align_at"].items) == 1
    d.activate(d.fields["align_at"])
    d.handle_pick(pick("sketch_point", ids["profile"], ids["points"][2]))
    assert d.fields["align_at"].items == [] and shown(d, "align")


def test_the_bodies_a_frame_is_making_cannot_be_picked(window):
    """The faces, edges and vertices of the new members in the preview cannot be picked; they do not enter the path
    from the part list either (while the dialog is open the view shows the parts from before the feature, and the
    new members are drawn transparent on top of them: #109)."""
    _app, win, doc, ids = window
    win.start_feature("frame")
    d, vp = win.dialog, win.viewport
    d.handle_pick(pick("sketch_line", ids["sketch"], ids["lines"][0]))         # (0, 0) → (400, 0), SHS 40
    d._do_preview()
    made = {pid for pid in win._preview_parts[0].parts if pid not in d.base_state.parts}
    assert len(made) == 1 and {pid for pid, _m, _c in vp.preview} == made
    assert made.isdisjoint(pid for pid, _m, _c in vp.parts)                     # not in the scene: unpickable
    solid = {"face", "edge", "vertex", "part"}
    spots = [(200, 10, 20), (200, 20, 20), (0, 20, 20), (400, -20, 20)]         # top face, edge, corners
    for spot in spots:
        sx, sy = (float(v) for v in vp.cam.to_screen(np.array([spot], float))[0][:2])
        assert vp.pick(sx, sy, kinds=solid) is None, spot
        got = vp.pick(sx, sy)                                                   # with the active box's filter too
        assert got is None or got.kind in ("overlay", "sketch_line", "sketch_point"), (spot, got)
        assert not any(pk.key and pk.key[0] in made for pk in vp.pick_all(sx, sy))
    before = list(d.fields["path"].items)
    win._part_clicked(next(iter(made)), None)                                   # clicking in the part list
    assert d.fields["path"].items == before
    assert vp.glass == set()                                                    # (path in a sketch: no glass part)
    win._part_clicked(ids["box"].id, None)                                      # existing part: joins the path
    assert kinds(d.fields["path"])[-1] == "part"
    d._do_preview()
    assert vp.glass == {ids["box"].id}       # the path's part is drawn transparent: the member inside it shows
    win._part_clicked(ids["box"].id, None)
    assert d.fields["path"].items == before
    win.commit_dialog()
    assert not doc.errors, doc.errors
    assert vp.preview == [] and vp.glass == set()             # once the dialog closes everything is as before
    sx, sy = (float(v) for v in vp.cam.to_screen(np.array([spots[0]], float))[0][:2])
    assert vp.pick(sx, sy, kinds=solid) is not None


def test_frame_dialog_offers_the_families_and_sizes_of_your_own_profile_library(window, tmp_path, monkeypatch):
    import json
    from freeshape import profile_library as PL
    app, win, doc, ids = window
    path = tmp_path / "profiles.json"
    monkeypatch.setenv("FREESHAPE_PROFILES", str(path))
    tee = dict(PL.family_data(PL.builtin()["flat"]), id="tee", label="Tee bar", short="T", standard="EN 10055",
               default="40x5", sizes=[["30x4", 30, 4], ["40x5", 40, 5]])
    path.write_text(json.dumps({"version": 1, "families": [tee]}), encoding="utf-8")
    win.start_feature("frame")
    d = win.dialog
    assert options(d, "family")[-2:] == ["round", "tee"] and d.widgets["_library"].text() == ""
    choose(d, "family", "tee")
    assert options(d, "size") == ["30x4", "40x5", "custom"] and d.feature["params"]["size"] == "40x5"
    d.handle_pick(pick("sketch_line", ids["sketch"], ids["lines"][0]))             # (0, 0) → (400, 0)
    win.commit_dialog()
    assert not doc.errors, doc.errors
    made = next(f for f in doc.features if f["type"] == "frame")
    part = frame_parts(doc, made)[-1]
    assert part.name == name("T 40x5", 400) and K.volume(part.shape) == pytest.approx(40 * 5 * 400)
    assert doc.state.frames[part.id]["standard"] == "EN 10055"
    # the library changed while the dialog was shut: the lists are the library's as it is now
    tee["sizes"].append(["50x6", 50, 6])
    path.write_text(json.dumps({"version": 1, "families": [tee]}), encoding="utf-8")
    win.edit_feature(made["id"])
    d = win.dialog
    assert d.widgets["family"].currentData() == "tee" and d.widgets["size"].currentData() == "40x5"
    assert options(d, "size") == ["30x4", "40x5", "50x6", "custom"]
    # a file that can't be used: the built-in library alone, and the dialog says why
    path.write_text("{ not json", encoding="utf-8")
    d._sync_visibility()
    assert "can't be read" in d.widgets["_library"].text() and PL.user_error()
    assert options(d, "family")[-1] == "tee" and "isn't in the profile library" in d.widgets["_kept"].text()
    win.cancel_dialog()
    win.start_feature("frame")                             # (a new frame: the built-in families only)
    assert "tee" not in options(win.dialog, "family")
    win.cancel_dialog()


def test_a_frame_made_in_the_dialog_keeps_its_own_copy_of_the_library_profile(window, tmp_path, monkeypatch):
    import json
    from freeshape import profile_library as PL
    app, win, doc, ids = window
    path = tmp_path / "profiles.json"
    monkeypatch.setenv("FREESHAPE_PROFILES", str(path))

    def library(*sizes):
        tee = dict(PL.family_data(PL.builtin()["flat"]), id="tee", label="Tee bar", short="T", standard="",
                   sizes=[list(s) for s in sizes])
        path.write_text(json.dumps({"version": 1, "families": [tee]}), encoding="utf-8")

    library(("40x5", 40, 5), ("30x4", 30, 4))
    win.start_feature("frame")
    d = win.dialog
    choose(d, "family", "tee")
    choose(d, "size", "30x4")
    d.handle_pick(pick("sketch_line", ids["sketch"], ids["lines"][0]))             # (0, 0) → (400, 0)
    win.commit_dialog()
    made = next(f for f in doc.features if f["type"] == "frame")
    assert made["params"]["entry"] == PL.entry("tee", "30x4") and not doc.errors
    assert K.volume(frame_parts(doc, made)[0].shape) == pytest.approx(30 * 4 * 400)
    # the library's 30x4 changes: the frame doesn't, its dialog says so and offers the library's sizes
    library(("40x5", 40, 5), ("30x4", 30, 6))
    doc.rebuild()
    assert K.volume(frame_parts(doc, made)[0].shape) == pytest.approx(30 * 4 * 400)
    win.edit_feature(made["id"])
    d = win.dialog
    assert "different in the profile library" in d.widgets["_kept"].text() and shown(d, "_renew")
    d._do_preview()
    assert d.feature["params"]["entry"]["dims"] == {"w": 30.0, "h": 4.0}           # (looking doesn't change it)
    d.widgets["_renew"].click()
    assert d.feature["params"]["entry"]["dims"] == {"w": 30.0, "h": 6.0}
    assert d.widgets["_kept"].text() == "" and not shown(d, "_renew")
    win.commit_dialog()
    made = next(f for f in doc.features if f["type"] == "frame")
    assert K.volume(frame_parts(doc, made)[0].shape) == pytest.approx(30 * 6 * 400)
    # the size is taken out of the library: the frame keeps it, and its dialog still lists it
    library(("40x5", 40, 5))
    win.edit_feature(made["id"])
    d = win.dialog
    assert options(d, "size") == ["40x5", "30x4", "custom"] and d.widgets["size"].currentData() == "30x4"
    assert "isn't in the profile library any more" in d.widgets["_kept"].text() and not shown(d, "_renew")
    choose(d, "size", "40x5")                                                       # choosing another lets it go
    d._do_preview()
    assert options(d, "size") == ["40x5", "custom"] and d.feature["params"]["entry"]["name"] == "40x5"
    win.cancel_dialog()
    # the whole family gone (the file is taken away): still built, still shown as it is
    path.unlink()
    doc.rebuild()
    assert not doc.errors and K.volume(frame_parts(doc, made)[0].shape) == pytest.approx(30 * 6 * 400)
    win.edit_feature(made["id"])
    d = win.dialog
    assert options(d, "family")[-1] == "tee" and d.widgets["family"].currentData() == "tee"
    assert d.widgets["family"].currentText() == "Tee bar" and d.widgets["size"].currentData() == "30x4"
    win.cancel_dialog()


def test_a_sketch_profile_is_saved_to_the_library_from_the_frame_dialog(window, tmp_path, monkeypatch):
    from freeshape import profile_library as PL
    from freeshape.ui.frames_ui import SaveProfile
    app, win, doc, ids = window
    monkeypatch.setenv("FREESHAPE_PROFILES", str(tmp_path / "profiles.json"))
    # the profile: a 30 x 10 rectangle drawn on Front, called "Rail 30"
    pid, _ = add_sketch(doc, polyline([(5, 0), (35, 0), (35, 10), (5, 10)], closed=True), plane="Front")
    doc.rename_feature(pid, "Rail 30")
    sr = doc.state.sketches[pid]
    win.start_feature("frame")
    d = win.dialog
    assert not shown(d, "_save_profile")                                           # (the library: nothing to save)
    d.feature["params"]["source"] = "sketch"
    d._sync_visibility()
    assert not shown(d, "_save_profile")                                           # (no profile chosen yet)
    d.feature["params"]["profile"] = [["region", F.region_ref(sr, pid, sr.regions[0])]]
    d._sync_visibility()
    assert shown(d, "_save_profile") and d.widgets["_save_profile"].text() == "Save to library…"
    ask = SaveProfile(d)
    assert ask.family.currentText() == "My profiles" and ask.name.text() == "Rail 30"
    assert [ask.kind.itemText(i) for i in range(ask.kind.count())] == ["Outline: the section as it is now"]
    ask.name.setText(" ")
    ask.accept()
    assert ask.saved is None and ask.note.text() == "The profile needs a family and a name"
    ask.family.setEditText("Rails")
    ask.name.setText("30x10")
    library = win.show_profile_library()                                           # (open meanwhile: it follows)
    ask.accept()
    assert ask.saved == ("rails", "30x10") and "Rails 30x10 is in your profile library" in win.status.currentMessage()
    assert [w["id"] for w in library.fams][-1] == "rails" and not library.unsaved()
    again = SaveProfile(d)                                                         # your families are offered now
    assert again.family.currentText() == "Rails"
    again.name.setText("30x10")
    again.accept()
    assert "in place of the one that was there" in win.status.currentMessage()
    # the Frame dialog offers it under Library, without a custom size, and makes the same member
    d.feature["params"]["source"] = "library"
    d._sync_visibility()
    choose(d, "family", "rails")
    assert options(d, "size") == ["30x10"] and d.feature["params"]["size"] == "30x10"
    d.handle_pick(pick("sketch_line", ids["sketch"], ids["lines"][0]))             # (0, 0) → (400, 0)
    win.commit_dialog()
    made = next(f for f in doc.features if f["type"] == "frame")
    part = frame_parts(doc, made)[-1]
    assert not doc.errors and part.name == name("Rails 30x10", 400)
    assert K.volume(part.shape) == pytest.approx(300 * 400, rel=1e-9)
    assert made["params"]["entry"]["shape"] == "contour"


def test_frame_dialog_shows_the_size_an_older_document_or_a_script_gave(window):
    app, win, doc, ids = window
    f, parts = add_frame(doc, [curve(ids["sketch"], ids["lines"][0])], family="rhs", size_rhs="80x40x3")
    assert "size" not in f["params"] and parts[0].name == name("RHS 80x40x3", 400)
    win.edit_feature(f["id"])
    d = win.dialog
    assert d.widgets["size"].currentData() == "80x40x3" and d.feature["params"]["size"] == "80x40x3"
    choose(d, "size", "60x40x3")
    win.commit_dialog()
    assert not doc.errors and frame_parts(doc, f)[-1].name == name("RHS 60x40x3", 400)


def test_frame_angle_box_comes_with_the_reference(window):
    """The angle is measured from the reference: with no reference its box is hidden and its value has no effect."""
    _app, win, doc, ids = window
    win.start_feature("frame")
    d = win.dialog
    d.handle_pick(pick("sketch_line", ids["sketch"], ids["lines"][0]))
    choose(d, "size", "custom")
    assert shown(d, "ref") and not shown(d, "angle") and not row(d, "angle").isVisibleTo(d)
    type_in(d, "angle", "45")                                                  # (hidden box: the value is kept)
    win.commit_dialog()
    assert not doc.errors, doc.errors
    f = next(f for f in doc.features if f["type"] == "frame")
    lo, hi = bbox(frame_parts(doc, f)[0].shape)
    assert (lo[2], hi[2]) == pytest.approx((-20, 20), abs=1e-6)                # not rotated
    win.start_feature("frame", edit_fid=f["id"])
    d = win.dialog
    d.activate(d.fields["ref"])
    d.handle_pick(pick("sketch_line", ids["sketch"], ids["lines"][1]))         # reference: the line along Y
    assert kinds(d.fields["ref"]) == ["axis"] and shown(d, "angle") and row(d, "angle").isVisibleTo(d)
    assert d.widgets["angle"].text() == "45"
    win.commit_dialog()
    assert not doc.errors, doc.errors
    lo, hi = bbox(frame_parts(doc, f)[0].shape)
    half = 20 * np.sqrt(2)
    assert (lo[2], hi[2]) == pytest.approx((-half, half), abs=1e-6)            # now rotated 45°
    win.start_feature("frame", edit_fid=f["id"])                               # reference released: the box goes
    d = win.dialog
    d.activate(d.fields["ref"])
    d.handle_pick(pick("sketch_line", ids["sketch"], ids["lines"][1]))
    assert d.fields["ref"].items == [] and not shown(d, "angle")


def test_a_sketch_that_follows_variables_is_saved_as_a_parametric_family(window, tmp_path, monkeypatch):
    from freeshape import profile_library as PL
    from freeshape.ui.frames_ui import SaveProfile
    app, win, doc, ids = window
    monkeypatch.setenv("FREESHAPE_PROFILES", str(tmp_path / "profiles.json"))
    for var, expr in (("w", "30"), ("t", "4")):
        v = doc.make_feature("variable")
        v["params"].update(name=var, expr=expr)
        doc.add_feature(v)

    def build(s):                                          # a #w x #t rectangle, a corner at the sketch's origin
        _lines, pts = polyline([(0, 0), (30, 0), (30, 4), (0, 4)], closed=True)(s)
        s.add_constraint("fix", pts[0], value=[0, 0])
        for p, x, y in ((pts[1], "#w", "0"), (pts[2], "#w", "#t"), (pts[3], "0", "#t")):
            for kind, expr in (("hdistance", x), ("vdistance", y)):
                s.add_constraint(kind, pts[0], p, value=float(expr.replace("#w", "30").replace("#t", "4")))[
                    "expr"] = expr
    pid, _ = add_sketch(doc, build, plane="Front")
    doc.rename_feature(pid, "Strip")
    sr = doc.state.sketches[pid]
    win.start_feature("frame")
    d = win.dialog
    d.feature["params"].update(source="sketch", profile=[["region", F.region_ref(sr, pid, sr.regions[0])]])
    d._sync_visibility()
    ask = SaveProfile(d)
    assert [ask.kind.itemText(i) for i in range(ask.kind.count())] == [
        "Parametric: sizes from #w, #t", "Outline: the section as it is now"]
    assert ask.kind.currentData() == PL.SKETCH and ask.name.text() == "Strip"
    ask.family.setEditText("Strips")
    ask.name.setText("30x4")
    ask.accept()
    assert ask.saved == ("strips", "30x4") and "Strips 30x4 is in your profile library" in win.status.currentMessage()
    fam = PL.user()["strips"]
    assert fam["shape"] == PL.SKETCH and fam["dims"] == ("w", "t") and fam["sizes"] == {"30x4": dict(w=30.0, t=4.0)}
    again = SaveProfile(d)                                 # the families offered are those of the kind chosen
    assert again.family.currentText() == "Strips"
    again.kind.setCurrentIndex(1)
    assert again.family.currentText() == "My profiles"
    again.kind.setCurrentIndex(0)
    again.name.setText("as drawn")
    again.accept()
    assert "the sizes it had are kept" in win.status.currentMessage()
    assert list(PL.user()["strips"]["sizes"]) == ["30x4", "as drawn"]
    # under Library it has its sizes and no custom one, and makes the member the sketch does
    d.feature["params"]["source"] = "library"
    d._sync_visibility()
    choose(d, "family", "strips")
    assert options(d, "size") == ["30x4", "as drawn"]
    d.handle_pick(pick("sketch_line", ids["sketch"], ids["lines"][0]))             # (0, 0) → (400, 0)
    win.commit_dialog()
    made = next(f for f in doc.features if f["type"] == "frame")
    part = frame_parts(doc, made)[-1]
    assert not doc.errors and part.name == name("Strips 30x4", 400)
    assert K.volume(part.shape) == pytest.approx(30 * 4 * 400, rel=1e-9)


def test_frame_profile_picture_shows_the_alignment_points_and_takes_clicks(windows):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    doc, ids = profile_doc()
    app, win = windows(doc)
    win.start_feature("frame")
    d = win.dialog
    pic = d.widgets["_picture"]

    def points():
        return {v: xy for v, _l, xy in pic.data["points"]}

    def click_on(value):
        QTest.mouseClick(pic, Qt.LeftButton, Qt.NoModifier, pic.position(value).toPoint())

    # the points in the picture are those in the "Alignment" list; a standard (rounded) tube has no corners
    assert shown(d, "_picture") and list(points()) == options(d, "align")
    assert len(pic.data["loops"]) == 2 and not pic.grab().isNull()             # outer and inner outline
    choose(d, "size", "custom")
    assert list(points()) == options(d, "align") and points()["corner:0"] == (-20, 20)
    assert points()["corner:3"] == (20, -20) and points()["origin"] == (0, 0) and points()["tc"] == (0, 20)
    assert pic.data["at"] == (0, 0) and pic.data["path"] == (0, 0) and not pic.data["picked"]
    # clicking a point selects it in the list (the corner, if a corner and a box point coincide)
    click_on("corner:3")
    assert d.feature["params"]["align"] == "corner:3" and d.widgets["align"].currentData() == "corner:3"
    assert pic.data["at"] == (20, -20)
    click_on("tc")
    assert d.feature["params"]["align"] == "tc" and pic.data["at"] == (0, 20)
    QTest.mouseClick(pic, Qt.LeftButton, Qt.NoModifier, (pic.position("tc") + pic.position("origin")).toPoint() / 2)
    assert d.feature["params"]["align"] == "tc"                                # clicking empty space picks nothing
    # offset: where the path passes moves away from the alignment point
    d.widgets["align_offset"].setChecked(True)
    type_in(d, "align_dx", "10")
    type_in(d, "align_dy", "-5")
    assert pic.data["at"] == (0, 20) and pic.data["path"] == (-10, 25) and not pic.grab().isNull()
    d.widgets["align_offset"].setChecked(False)
    assert pic.data["path"] == (0, 20)
    # sketch profile: no picture until it is picked; corners are in the sketch's axes and flip with the section
    # when mirrored
    choose(d, "source", "sketch")
    assert not shown(d, "_picture") and pic.data is None and not pic.grab().isNull()
    d.activate(d.fields["profile"])
    d.handle_pick(pick("region", ids["profile"], 0))
    assert shown(d, "_picture") and len(pic.data["loops"]) == 1 and points()["corner:1"] == (30, 20)
    assert points()["tl"] == (0, 20)
    d.widgets["mirror"].setChecked(True)
    assert points()["corner:1"] == (-30, 20) and points()["tl"] == (-30, 20)
    # a point picked in the sketch is the alignment: the picture shows it, a click does not change the list
    d.activate(d.fields["align_at"])
    d.handle_pick(pick("sketch_point", ids["profile"], ids["points"][2]))      # (30, 20) in the sketch
    assert pic.data["picked"] and pic.data["at"] == (-30, 20) and not pic.clickable()
    before = d.feature["params"]["align"]
    click_on("corner:2")
    assert d.feature["params"]["align"] == before and not pic.grab().isNull()


# ------------------------------------------------------------------------------------------- Frame trim
def cross_doc():
    doc = new_doc()
    out = []
    for a, b in (((0, 0), (400, 0)), ((200, -150), (200, 150)), ((100, -100), (100, 100))):
        fid, (lines, _) = add_sketch(doc, polyline([a, b]))
        _f, parts = add_frame(doc, [curve(fid, lines[0])], **SHARP_TUBE)
        out.append(parts[0])
    wall = add_box(doc, 300, -50, 350, 50, 60)
    return doc, out, wall


def test_frame_trim_dialog_groups(windows):
    doc, (h, v, w), _wall = cross_doc()
    app, win = windows(doc)
    win.start_feature("frame_trim")
    d, vp = win.dialog, win.viewport
    assert d.active_field is d.fields["group_1"] and set(vp.select_filter) == {"part"}
    assert shown(d, "group_1") and shown(d, "group_2") and not shown(d, "group_3")
    assert not shown(d, "parts") and not shown(d, "face") and not shown(d, "flip") and not shown(d, "bounded")
    assert shown(d, "_add_group") and not shown(d, "_del_group") and d.widgets["keep_all"].isChecked()
    d.handle_pick(pick("part", h.id))
    d.activate(d.fields["group_2"])
    d.handle_pick(pick("part", v.id))
    # + Add group: a new box opens and takes the next click
    d.widgets["_add_group"].click()
    assert d.feature["params"]["n_groups"] == 3 and shown(d, "group_3") and shown(d, "_del_group")
    assert d.active_field is d.fields["group_3"] and row(d, "group_3").isVisibleTo(d)
    d.handle_pick(pick("part", w.id))
    assert d.feature["params"]["group_3"] == [["part", w.id]]
    d._do_preview()
    assert not d.err.text()
    # − Remove last group: the box is cleared and closed; the active box moves to a visible one
    d.widgets["_del_group"].click()
    assert d.feature["params"]["n_groups"] == 2 and d.feature["params"]["group_3"] == []
    assert not shown(d, "group_3") and not shown(d, "_del_group") and d.active_field is not d.fields["group_3"]
    for _ in range(FR.MAX_GROUPS + 2):
        d.widgets["_add_group"].click()
    assert d.feature["params"]["n_groups"] == FR.MAX_GROUPS and not shown(d, "_add_group")
    for _ in range(FR.MAX_GROUPS - 2):
        d.widgets["_del_group"].click()
    win.commit_dialog()
    assert not doc.errors, doc.errors
    f = next(f for f in doc.features if f["type"] == "frame_trim")
    assert f["name"] == "Frame trim 1"
    pieces = [doc.state.parts[v.id]] + parts_of(doc, f)
    assert [p.name for p in pieces] == [name("SHS 40x40x4", 130)] * 2
    # editing: keep only the largest piece
    win.start_feature("frame_trim", edit_fid=f["id"])
    d = win.dialog
    assert kinds(d.fields["group_1"]) == ["part"] and kinds(d.fields["group_2"]) == ["part"]
    d.widgets["keep_all"].setChecked(False)
    win.commit_dialog()
    assert not doc.errors and parts_of(doc, doc.feature(f["id"])) == []


def test_frame_trim_dialog_face(windows):
    doc, (h, _v, _w), wall = cross_doc()
    app, win = windows(doc)
    win.start_feature("frame_trim")
    d, vp = win.dialog, win.viewport
    choose(d, "mode", "face")
    assert shown(d, "parts") and shown(d, "face") and shown(d, "flip") and shown(d, "bounded")
    assert not shown(d, "group_1") and not shown(d, "_add_group") and d.widgets["bounded"].isChecked()
    d.handle_pick(pick("part", h.id))                              # active box got hidden: first visible one takes it
    assert d.active_field is d.fields["parts"] and kinds(d.fields["parts"]) == ["part"]
    d.activate(d.fields["face"])
    assert {"face", "plane"} <= set(vp.select_filter)
    d.handle_pick(pick("plane", "std", "Right"))
    assert kinds(d.fields["face"]) == ["plane"]
    d.handle_pick(pick("face", *sub_index(doc, face_towards(doc, wall, (-1, 0, 0)), "face")))
    assert kinds(d.fields["face"]) == ["face"]                                     # single-pick box
    d.widgets["bounded"].setChecked(False)
    win.commit_dialog()
    assert not doc.errors, doc.errors
    assert doc.state.frames[h.id]["length"] == pytest.approx(300)
    f = next(f for f in doc.features if f["type"] == "frame_trim")
    win.start_feature("frame_trim", edit_fid=f["id"])
    d = win.dialog
    assert d.widgets["flip"].objectName() == "flipButton" and not d.widgets["flip"].isChecked()
    d.widgets["flip"].click()                                                      # keep the other side
    win.commit_dialog()
    assert not doc.errors and doc.state.frames[h.id]["length"] == pytest.approx(100)


# ------------------------------------------------------------------------------------------- Gusset
def corner_doc(**params):
    doc = new_doc()
    fid, (lines, _) = add_sketch(doc, polyline([(0, 0), (300, 0), (300, 200)]))
    _f, parts = add_frame(doc, [curve(fid, l) for l in lines], corner="butt", **{**SHARP_TUBE, **params})
    return doc, parts


def test_gusset_dialog(windows):
    doc, parts = corner_doc()
    app, win = windows(doc)
    win.start_feature("gusset")
    d, vp = win.dialog, win.viewport
    edges = d.fields["edges"]
    assert d.active_field is edges and set(vp.select_filter) == {"edge"}           # no faces: edges only
    pid, face = sub_index(doc, face_towards(doc, parts[1], (-1, 0, 0)), "face")
    d.handle_pick(pick("face", pid, face))
    assert edges.items == []
    d.handle_pick(pick("edge", *sub_index(doc, edge_ref(doc, parts[1], (280, 20, -20), (280, 20, 20)), "edge")))
    assert kinds(edges) == ["edge"]
    assert not shown(d, "align_to") and not shown(d, "flip")
    type_in(d, "length", "30")
    type_in(d, "thickness", "4")
    d._do_preview()
    assert not d.err.text() and len(win.viewport.see_through) == 1
    win.commit_dialog()
    assert not doc.errors, doc.errors
    f = next(f for f in doc.features if f["type"] == "gusset")
    (g,) = parts_of(doc, f)
    assert g.name == "Triangle gusset 30x30x4" and f["name"] == "Gusset 1"
    # editing: rectangle, aligned to a vertex, offset
    win.start_feature("gusset", edit_fid=f["id"])
    d = win.dialog
    choose(d, "type", "rectangle")
    choose(d, "position", "aligned")
    assert shown(d, "align_to") and shown(d, "flip") and row(d, "align_to").isVisibleTo(d)
    d.activate(d.fields["align_to"])
    assert {"vertex", "edge", "face"} <= set(vp.select_filter)
    d.handle_pick(pick("vertex", parts[1].id, vertex_index(doc, parts[1], (280, 20, 20))))
    assert kinds(d.fields["align_to"]) == ["vertex"]
    type_in(d, "offset", "2")
    win.commit_dialog()
    assert not doc.errors, doc.errors
    (g,) = parts_of(doc, doc.feature(f["id"]))
    lo, hi = bbox(g.shape)
    assert g.name == "Rectangle gusset 30x30x4" and (float(lo[2]), float(hi[2])) == pytest.approx((14, 18))
    # the alignment box takes a face too; the arrow button flips to the other side (here it falls off the edge:
    # an error is shown)
    win.start_feature("gusset", edit_fid=f["id"])
    d = win.dialog
    d.activate(d.fields["align_to"])
    d.handle_pick(pick("face", *sub_index(doc, face_towards(doc, parts[1], (0, 0, -1)), "face")))
    assert kinds(d.fields["align_to"]) == ["face"]
    d.widgets["flip"].click()
    d._do_preview()
    assert "off the end" in d.err.text()
    win.cancel_dialog()


# ------------------------------------------------------------------------------------------- End cap
def test_end_cap_dialog(windows):
    doc = new_doc()
    fid, (lines, _) = add_sketch(doc, polyline([(0, 0), (300, 0)]))
    _f, (bar,) = add_frame(doc, [curve(fid, lines[0])], **SHARP_TUBE)
    app, win = windows(doc)
    win.start_feature("end_cap")
    d, vp = win.dialog, win.viewport
    assert d.active_field is d.fields["faces"] and "face" in vp.select_filter
    d.handle_pick(pick("face", *sub_index(doc, face_towards(doc, bar, (1, 0, 0)), "face")))
    assert kinds(d.fields["faces"]) == ["face"]
    # rows by type
    assert shown(d, "flip") and shown(d, "offset_flip") and not shown(d, "corner") and not shown(d, "inset")
    choose(d, "type", "rectangle")
    assert shown(d, "corner") and not shown(d, "corner_size")
    choose(d, "corner", "fillet")
    assert shown(d, "corner_size") and row(d, "corner_size").isVisibleTo(d)
    choose(d, "type", "circle")
    assert not shown(d, "corner") and not shown(d, "corner_size")
    choose(d, "type", "internal")
    assert shown(d, "inset") and not shown(d, "flip") and not shown(d, "offset_flip")
    assert not d.widgets["flip"].isVisibleTo(d) and d.widgets["_cap"].text().startswith("Internal")
    choose(d, "type", "match")
    assert d.widgets["_cap"].text() == "" and d.widgets["flip"].isVisibleTo(d)
    type_in(d, "thickness", "4")
    d.widgets["flip"].click()                                                      # cap goes inside the member
    d._do_preview()
    assert not d.err.text()
    win.commit_dialog()
    assert not doc.errors, doc.errors
    f = next(f for f in doc.features if f["type"] == "end_cap")
    (cap,) = parts_of(doc, f)
    assert cap.name == "End cap 40x40x4" and doc.state.parts[bar.id].name == name("SHS 40x40x4", 296)
    win.start_feature("end_cap", edit_fid=f["id"])
    d = win.dialog
    assert d.widgets["flip"].isChecked() and d.widgets["type"].currentData() == "match"
    choose(d, "type", "internal")
    type_in(d, "offset", "0.5")
    type_in(d, "inset", "2")
    win.commit_dialog()
    assert not doc.errors, doc.errors
    (cap,) = parts_of(doc, doc.feature(f["id"]))
    assert cap.name == "Internal end cap 31x31x4" and doc.state.parts[bar.id].name == name("SHS 40x40x4", 300)


# ------------------------------------------------------------------------------------------- Cut list
def rect_doc():
    doc = new_doc()
    fid, (lines, _pts) = add_sketch(doc, polyline(RECT, closed=True))
    _f, parts = add_frame(doc, [curve(fid, l) for l in lines], family="shs", size_shs="40x40x3")
    return doc, parts


def header(table):
    return [table.table.horizontalHeaderItem(c).text() for c in range(table.table.columnCount())]


def cells(table, r):
    return [table.table.item(r, c).text() for c in range(table.table.columnCount())]


def test_cut_list_dialog_and_table(windows, tmp_path, monkeypatch):
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QMessageBox
    doc, parts = rect_doc()
    app, win = windows(doc)
    win.start_feature("cut_list")
    d = win.dialog
    assert d.widgets["all"].isChecked() and not shown(d, "frames") and not shown(d, "ov_1_column")
    assert d.widgets["_table"].text().startswith("2 rows, 4 parts")
    # + Add column override
    d.widgets["_add_override"].click()
    assert shown(d, "ov_1_column") and shown(d, "ov_1_value") and shown(d, "ov_1_all") and not shown(d, "ov_1_frames")
    type_in(d, "ov_1_column", "Material")
    type_in(d, "ov_1_value", "S355")
    d.widgets["ov_1_all"].setChecked(False)                                        # only the selected members
    assert shown(d, "ov_1_frames") and row(d, "ov_1_frames").isVisibleTo(d)
    d.activate(d.fields["ov_1_frames"])
    d.handle_pick(pick("part", parts[0].id))
    d._sync_visibility()
    assert d.widgets["_table"].text().startswith("3 rows, 4 parts")
    d.widgets["ov_1_all"].setChecked(True)
    d.widgets["_add_override"].click()
    d.widgets["_del_override"].click()
    assert d.feature["params"]["n_overrides"] == 1 and shown(d, "_del_override")
    win.commit_dialog()
    assert not doc.errors, doc.errors
    f = next(f for f in doc.features if f["type"] == "cut_list")
    # accepting a new Cut list opens its table
    t = win._cut_list_table
    assert t.isVisible() and t.fid == f["id"] and not t.which.isVisibleTo(t)
    assert header(t) == ["Item", "Qty", "Length (mm)", "Angle 1", "Angle 2", "Description", "Standard", "Material"]
    assert cells(t, 0) == ["1", "2", "440", "45°", "45°", "SHS 40x40x3", "EN 10219", "S355"]
    assert cells(t, 1)[:3] == ["2", "2", "340"] and t.summary.text() == "2 row(s), 4 part(s)"
    # move / hide / show a column: stored in the feature, undoable
    assert t.move_column("Material", -1) and header(t)[-2:] == ["Material", "Standard"]
    assert doc.feature(f["id"])["params"]["order"][-2:] == ["Material", "Standard"]
    assert not t.move_column("Item", -1) and t.move_column("Item", 1) and header(t)[:2] == ["Qty", "Item"]
    assert t.hide_column("Angle 2") and "Angle 2" not in header(t) and t.b_show.isVisibleTo(t)
    assert doc.feature(f["id"])["params"]["hidden"] == ["Angle 2"] and "hidden: Angle 2" in t.summary.text()
    assert t.text(",").splitlines()[0] == "Qty,Item,Length (mm),Angle 1,Description,Material,Standard"
    assert t.show_column("Angle 2") and "Angle 2" in header(t) and not t.b_show.isVisibleTo(t)
    doc.undo()
    assert "Angle 2" not in header(t)                                              # the table follows the document
    doc.redo()
    # copy and CSV
    t.copy_table()
    assert QGuiApplication.clipboard().text() == FR.table_text(doc.state.cut_lists[f["id"]])
    path = t.export_csv(str(tmp_path / "list"))
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    assert path.endswith("list.csv") and lines[0].startswith("Qty,Item,Length (mm)") and len(lines) == 3
    assert lines[1] == "2,1,440,45°,45°,SHS 40x40x3,S355,EN 10219"
    # clicking a row selects that row's parts
    t.table.selectRow(1)
    assert sorted(pk.key[0] for pk in win.viewport.selection) == sorted([parts[1].id, parts[3].id])
    # when the model changes so does the table (the list sees the features before it in the history)
    import copy
    frame = copy.deepcopy(next(g for g in doc.features if g["type"] == "frame"))
    frame["params"].update(size_shs="50x50x4", corner="butt")
    doc.replace_feature(frame)
    assert t.table.rowCount() == 4 and cells(t, 0) == ["1", "1", "450", "0°", "0°", "SHS 50x50x4", "S355", "EN 10219"]
    doc.undo()
    assert t.table.rowCount() == 2 and "SHS 40x40x3" in cells(t, 0)
    # Edit…: the feature's dialog opens; limiting it to selected members shrinks the table
    t.edit_feature()
    d = win.dialog
    assert d is not None and d.ftype == "cut_list" and not d.is_new and d.widgets["ov_1_column"].text() == "Material"
    d.widgets["all"].setChecked(False)
    assert shown(d, "frames")
    d.activate(d.fields["frames"])
    d.handle_pick(pick("part", parts[0].id))
    told = []
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: told.append(a[2])))
    assert t.hide_column("Qty") is False and "Qty" in header(t)  # the table changes nothing while a dialog is open
    assert told and "Finish or cancel" in told[0]
    win.commit_dialog()
    assert not doc.errors and t.table.rowCount() == 1 and cells(t, 0)[header(t).index("Qty")] == "1"


def test_cut_list_table_with_several_lists_and_none(windows):
    doc, parts = rect_doc()
    app, win = windows(doc)
    t = win.show_cut_list()
    assert t.table.rowCount() == 0 and "No cut list yet" in t.summary.text() and not t.b_copy.isEnabled()
    a, _ = add(doc, "cut_list")
    assert t.table.rowCount() == 2 and t.fid == a["id"] and t.b_copy.isEnabled()   # first list shows by itself
    b, _ = add(doc, "cut_list", all=False, frames=[["part", parts[0].id]])
    assert t.which.isVisibleTo(t) and t.which.count() == 2 and t.fid == a["id"]
    assert win.show_cut_list(b["id"]) is t and t.fid == b["id"] and t.table.rowCount() == 1
    t.which.setCurrentIndex(0)
    t.which.activated.emit(0)
    assert t.fid == a["id"] and t.table.rowCount() == 2
    doc.delete_features([a["id"]])
    assert t.fid == b["id"] and t.table.rowCount() == 1
    # a list with an error: it says why it is empty
    doc.delete_features([b["id"]])
    add(doc, "cut_list", expect_error=True, all=False)
    assert t.table.rowCount() == 0 and "Select the frames" in t.summary.text()
    t.close()
    assert win.show_cut_list() is not t                                            # once closed, a new one opens


def test_length_column_follows_the_document_unit(windows):
    doc, _parts = rect_doc()
    add(doc, "cut_list")
    app, win = windows(doc)
    t = win.show_cut_list()
    old = U.unit()
    try:
        U.set_unit("in")
        t.refresh()
        assert header(t)[2] == "Length (in)" and cells(t, 0)[2] == U.num(440.0, 2)
        assert t.text(",").splitlines()[0].split(",")[2] == "Length (in)"
    finally:
        U.set_unit(old)


# ------------------------------------------------------------------------------------------- toolbar, search, icons
TOOLS = ["frame", "frame_trim", "gusset", "end_cap", "tag_profile", "cut_list", "cut_list_table", "profile_library"]


def test_frame_tools_are_on_the_toolbar_and_in_the_search(window):
    from PySide6.QtWidgets import QToolButton
    _app, win, _doc, _ids = window
    groups = [b.property("group") for b in win.findChildren(QToolButton) if b.property("group")]
    assert TOOLS in groups
    button = next(b for b in win.findChildren(QToolButton) if b.property("group") == TOOLS)
    assert button.property("icon_name") == "frame" and button.toolTip().startswith("Frame — ")
    assert [a.text() for a in button.menu().actions()] == ["Frame", "Frame trim", "Gusset", "End cap", "Tag profile",
                                                           "Cut list", "Cut list table", "Profile library"]
    button.click()                                                                 # button: Frame
    assert win.dialog is not None and win.dialog.ftype == "frame"
    win.cancel_dialog()
    button.menu().actions()[2].trigger()                                           # Gusset from the ▾ menu
    assert win.dialog.ftype == "gusset" and button.property("icon_name") == "gusset"
    win.cancel_dialog()
    from freeshape.ui.palette import search_commands
    commands = win._palette_commands()
    assert set(TOOLS) <= {c.key for c in commands}
    for text, key in (("weldment", "frame"), ("frame trim", "frame_trim"), ("gusset", "gusset"),
                      ("end cap", "end_cap"), ("tag profile", "tag_profile"), ("cut list", "cut_list")):
        assert key in [c.key for c in search_commands(commands, text)][:7], text
    next(c for c in commands if c.key == "end_cap").action()
    assert win.dialog.ftype == "end_cap"


def test_frame_tools_have_their_own_icons():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from freeshape.ui import icons as I

    def image(icon_name):
        img = I.builtin_icon(icon_name, 32).pixmap(32, 32).toImage()
        return bytes(img.constBits())
    drawn = {n: image(n) for n in TOOLS}
    assert len(set(drawn.values())) == len(TOOLS)                                  # all of them differ
    for n in TOOLS:
        assert n in I.BUILTIN_NAMES and drawn[n] != image("no_such_icon_" + n)     # not 2-letter fallback icon


def test_feature_list_offers_the_cut_list_table(windows):
    doc, _parts = rect_doc()
    f, _ = add(doc, "cut_list")
    app, win = windows(doc)
    assert win.show_cut_list(f["id"]).fid == f["id"]
    assert doc.feature(f["id"])["name"] == "Cut list 1" and doc.state.cut_lists[f["id"]]["name"] == "Cut list 1"
    doc.rename_feature(f["id"], "Saw list")
    assert win._cut_list_table.which.itemText(0) == "Saw list"
