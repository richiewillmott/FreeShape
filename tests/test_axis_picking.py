"""Issue #67: an axis can be a round face or a mate connector; a new circular pattern asks for its axis; Translate by
line takes two points."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402

from freeshape import features as F, kernel as K  # noqa: E402
from freeshape.document import Document  # noqa: E402
from freeshape.feature_clipboard import copy_features, paste  # noqa: E402
from freeshape.ui.dialogs import pick_to_item  # noqa: E402
from freeshape.ui.viewport import Pick  # noqa: E402
from test_20_stage1 import _circ, _extrude, _rect, _sketch  # noqa: E402


def _post_and_box():
    """A post (radius 5) at (30, 0) and a small box at (40..44, -2..2)."""
    doc = Document()
    sid, sr = _sketch(doc, _circ(30, 0, 5))
    e = _extrude(doc, sid, sr, depth=10, op="new")
    post = next(p for p in doc.state.parts if p.startswith(e["id"]))
    sid, sr = _sketch(doc, _rect(40, -2, 44, 2))
    e = _extrude(doc, sid, sr, depth=5, op="new")
    box = next(p for p in doc.state.parts if p.startswith(e["id"]))
    return doc, post, box


def _round_face(doc, pid):
    shape = doc.state.parts[pid].shape
    i = next(i for i, f in enumerate(K.faces(shape)) if K.face_axis(f) is not None)
    return i, F.make_ref(pid, K.faces(shape)[i], "face", shape)


def _pattern(doc, box, axis):
    f = doc.make_feature("circular_pattern")
    f["params"].update(parts=[box], axis=axis, count=2, angle=360, op="new")
    doc.add_feature(f)
    return f


def _min_x(doc):
    return min(K.bbox(p.shape)[0][0] for p in doc.state.parts.values())


def test_round_faces_have_an_axis_and_flat_ones_and_spheres_do_not():
    from OCP.BRepPrimAPI import (BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCone, BRepPrimAPI_MakeSphere,
                                 BRepPrimAPI_MakeTorus)

    def axes(shape):
        return [a for a in map(K.face_axis, K.faces(shape)) if a is not None]
    for shape in (BRepPrimAPI_MakeCone(5, 2, 8).Shape(), BRepPrimAPI_MakeTorus(10, 2).Shape()):
        (_p, d), = axes(shape)
        assert np.allclose(np.abs(d), (0, 0, 1))
    assert axes(BRepPrimAPI_MakeBox(1, 2, 3).Shape()) == [] and axes(BRepPrimAPI_MakeSphere(3).Shape()) == []


def test_circular_pattern_about_a_round_face():
    doc, post, box = _post_and_box()
    _i, ref = _round_face(doc, post)
    _pattern(doc, box, {"kind": "face", "face": ref})
    assert not doc.errors, doc.errors
    assert abs(_min_x(doc) - 16) < 1e-6                    # 44 turned half way round x = 30


def test_circular_pattern_and_rotate_about_a_mate_connector_and_its_copy():
    doc, post, box = _post_and_box()
    _i, ref = _round_face(doc, post)
    mc = doc.make_feature("mate_connector")
    mc["params"].update(on={"kind": "face", "ref": ref})
    doc.add_feature(mc)
    cp = _pattern(doc, box, {"kind": "mate_connector", "fid": mc["id"]})
    assert not doc.errors and abs(_min_x(doc) - 16) < 1e-6, doc.errors
    out = paste(doc, copy_features(doc, [mc["id"], cp["id"]]))
    assert out[1]["params"]["axis"]["fid"] == out[0]["id"]               # the copy uses the copied connector
    doc.delete_features([mc["id"], out[0]["id"], out[1]["id"]])
    assert "mate connector is gone" in doc.errors[cp["id"]]


def test_translate_by_line_with_two_points():
    doc, _post, box = _post_and_box()
    pts = K.vertex_points(doc.state.parts[box].shape)
    a, b = min(pts, key=sum), max(pts, key=sum)
    shape = doc.state.parts[box].shape
    f = doc.make_feature("move")
    f["params"].update(parts=[box], type="line", from_point=F.make_vertex_ref(box, a, shape),
                       to_point=F.make_vertex_ref(box, b, shape), flip=True)
    doc.add_feature(f)
    assert not doc.errors, doc.errors
    assert np.allclose(K.bbox(doc.state.parts[box].shape)[0], np.array([40, -2, 0]) - (b - a), atol=1e-6)


def _window():
    from test_nav import _window as win
    app, w, vp = win()
    sid, sr = _sketch(w.doc, _circ(80, 0, 5))
    e = _extrude(w.doc, sid, sr, depth=10, op="new")
    app.processEvents()
    return app, w, vp, next(p for p in w.doc.state.parts if p.startswith(e["id"]))


def test_new_circular_pattern_asks_for_an_axis_and_a_round_face_click_gives_it():
    app, w, vp, post = _window()
    w.start_feature("circular_pattern")
    d = w.dialog
    assert d.feature["params"]["axis"] == {}
    d.activate(d.fields["axis_sel"])
    assert "face" in vp.select_filter
    i, _ref = _round_face(w.doc, post)
    flat = next(k for k, f in enumerate(K.faces(vp.part_shapes[post])) if K.face_axis(f) is None)
    d.handle_pick(Pick("face", (post, flat)))
    assert d.fields["axis_sel"].items == [] and d.feature["params"]["axis"] == {}
    d._set("axis_std", "Y")
    assert d.feature["params"]["axis"] == {"kind": "std", "name": "Y"}
    d.widgets["axis_std"].setCurrentIndex(2)
    d.handle_pick(Pick("face", (post, i)))
    assert d.feature["params"]["axis"]["kind"] == "face"
    assert d.widgets["axis_std"].currentData() == ""                     # the world axis box let go
    w.cancel_dialog()


def test_an_old_pattern_keeps_its_world_axis_when_edited():
    app, w, vp, post = _window()
    f = _pattern(w.doc, post, {"kind": "std", "name": "Z"})
    f = w.doc.feature(f["id"])
    f["params"].pop("axis_std", None)
    w.edit_feature(f["id"])
    d = w.dialog
    assert d.widgets["axis_std"].currentData() == "Z"
    d._fields_changed()
    assert d.feature["params"]["axis"] == {"kind": "std", "name": "Z"}
    w.cancel_dialog()


def test_mate_connectors_are_offered_as_axes_and_stay_chosen():
    app, w, vp, post = _window()
    _i, ref = _round_face(w.doc, post)
    mc = w.doc.make_feature("mate_connector")
    mc["params"].update(on={"kind": "face", "ref": ref})
    w.doc.add_feature(mc)
    f = _pattern(w.doc, post, {"kind": "std", "name": "X"})
    for ftype in ("circular_pattern", "revolve", "move"):
        w.start_feature(ftype)
        assert w.dialog.widgets["axis_std"].findData(mc["id"]) > 0
        w.cancel_dialog()
    w.edit_feature(f["id"])
    d = w.dialog
    d._set("axis_std", mc["id"])
    want = {"kind": "mate_connector", "fid": mc["id"]}
    assert d.feature["params"]["axis"] == want and d.fields["axis_sel"].items == []
    w.commit_dialog()
    app.processEvents()
    w.edit_feature(f["id"])
    d = w.dialog
    assert d.widgets["axis_std"].currentData() == mc["id"] and d.fields["axis_sel"].items == []
    d._fields_changed()
    assert d.feature["params"]["axis"] == want
    w.cancel_dialog()


def test_a_transform_reopened_keeps_its_mate_connector_axis():
    app, w, vp, post = _window()
    _i, ref = _round_face(w.doc, post)
    mc = w.doc.make_feature("mate_connector")
    mc["params"].update(on={"kind": "face", "ref": ref})
    w.doc.add_feature(mc)
    want = {"kind": "mate_connector", "fid": mc["id"]}
    f = w.doc.make_feature("move")
    f["params"].update(parts=[post], type="rotate", rotate=30.0, axis=dict(want))     # (as a script would)
    w.doc.add_feature(f)
    w.edit_feature(f["id"])
    w.dialog._fields_changed()
    assert w.dialog.feature["params"]["axis"] == want
    w.cancel_dialog()


def test_translate_by_line_takes_a_line_or_points_not_both():
    """#97: one box takes a line or the point to move from; only a point opens a second box, for a point only."""
    app, w, vp, post = _window()
    w.start_feature("move")
    d = w.dialog
    d._set("type", "line")
    boxes = ("axis_sel", "from_sel", "to_sel", "line_sel", "line_to_sel")
    shown = lambda: [k for k in boxes if d._field_shown(d.fields[k])]          # noqa: E731
    assert shown() == ["line_sel"]
    assert d.fields["line_sel"].want == {"axis", "vertex"} and d.fields["line_to_sel"].want == {"vertex"}
    shape = vp.part_shapes[post]
    straight = next(i for i, e in enumerate(K.edges(shape)) if K.edge_line(e) is not None)
    d.activate(d.fields["line_sel"])
    d.handle_pick(Pick("edge", (post, straight)))
    app.processEvents()
    assert d.feature["params"]["axis"]["kind"] == "edge" and shown() == ["line_sel"]
    d.activate(d.fields["line_sel"])
    d.handle_pick(Pick("vertex", (post, 0)))                                  # a point instead of the line
    app.processEvents()
    p = d.feature["params"]
    assert p["from_point"] and p["axis"] is None
    assert shown() == ["line_sel", "line_to_sel"] and d.active_field is d.fields["line_to_sel"]
    d.handle_pick(Pick("edge", (post, straight)))                             # the second box takes points only
    assert not d.fields["line_to_sel"].items
    d.handle_pick(Pick("vertex", (post, 1)))
    assert p["from_point"] and p["to_point"]
    d.activate(d.fields["line_sel"])
    d.handle_pick(Pick("edge", (post, straight)))                             # back to a line: the point goes
    app.processEvents()
    assert not d.fields["line_to_sel"].items and p["from_point"] is None and p["to_point"] is None
    assert shown() == ["line_sel"]
    w.cancel_dialog()


def test_translate_by_line_from_an_older_file_shows_in_the_new_boxes():
    from freeshape.ui.dialogs import params_to_fields
    a, b = {"part": "P1", "v": 0}, {"part": "P1", "v": 1}
    f = params_to_fields("move", {"type": "line", "axis": {"kind": "std", "name": "Z"}, "from_point": a,
                                  "to_point": b})
    assert f["line_sel"] == [("vertex", a)] and f["line_to_sel"] == [("vertex", b)]
    line = {"kind": "edge", "edge": {"part": "P1"}}
    f = params_to_fields("move", {"type": "line", "axis": line})
    assert f["line_sel"] == [("axis", line)] and f["line_to_sel"] == []


def test_a_face_still_picks_as_itself_where_faces_are_wanted():
    app, w, vp, post = _window()
    i, _ref = _round_face(w.doc, post)
    pk = Pick("face", (post, i))
    assert pick_to_item(vp, pk, {"axis"})[0] == "axis"
    assert pick_to_item(vp, pk, {"edge", "face", "axis"})[0] == "face"   # (Helix: a cylinder is its own thing)
