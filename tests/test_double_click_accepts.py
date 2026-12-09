"""#107, as Onshape: while a sketch or feature is being edited, double-clicking another feature in the list accepts
the edit (as its ✓ does) and opens that feature — change a sketch, double-click its Extrude, and pick the new area
straight away."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))


def _open():
    from test_nav import _window
    app, w, vp = _window()
    sk = next(f["id"] for f in w.doc.features if f["type"] == "sketch")
    ex = next(f["id"] for f in w.doc.features if f["type"] == "extrude")
    return app, w, sk, ex


def test_from_a_changed_sketch_straight_into_its_extrude():
    app, w, sk, ex = _open()
    w.start_sketch(edit_fid=sk)
    app.processEvents()
    s = w.sketcher
    s.sk.add_circle(s.sk.add_point(60, 15), 5.0)              # a second area, beside the rectangle
    s.changed(True)
    w.edit_feature(ex)                                         # (the double-click)
    app.processEvents()
    assert w.mode == "dialog" and w.dialog.ftype == "extrude" and w.dialog.feature["id"] == ex
    assert len(w.doc.state.sketches[sk].regions) == 2          # the sketch was accepted, circle and all
    w.cancel_dialog()


def test_from_one_feature_dialog_into_another_feature():
    """The issue's second case: change the Extrude, double-click the Fillet after it, carry on there."""
    from freeshape import features as F, kernel as K
    app, w, sk, ex = _open()
    doc = w.doc
    pid = next(iter(doc.state.parts))
    shape = doc.state.parts[pid].shape
    edge = next(e for e in K.edges(shape) if K.edge_info(e)["type"] == 0)
    fl = doc.make_feature("fillet")
    fl["params"].update(edges=[F.make_ref(pid, edge, "edge", shape)], radius=1.0)
    doc.add_feature(fl)
    w._populate_lists()
    w.edit_feature(ex)
    app.processEvents()
    w.dialog._set("depth", 25.0)
    w.edit_feature(fl["id"])
    app.processEvents()
    assert w.mode == "dialog" and w.dialog.ftype == "fillet" and w.dialog.feature["id"] == fl["id"]
    assert doc.feature(ex)["params"]["depth"] == 25.0         # the Extrude's change was kept
    w.cancel_dialog()


def test_an_extrude_picking_areas_takes_a_double_clicked_sketch_as_a_pick():
    """With the Extrude's area box active, a click on a sketch in the list adds its areas: a double-click there
    stays a pick rather than accepting the Extrude."""
    app, w, sk, ex = _open()
    w.edit_feature(ex)
    app.processEvents()
    d = w.dialog
    assert "region" in d.active_field.want
    w.edit_feature(sk)
    assert w.dialog is d and w.mode == "dialog"
    w.cancel_dialog()


def test_the_one_being_edited_or_a_dialog_that_cant_be_accepted_stays_open():
    app, w, sk, ex = _open()
    w.edit_feature(ex)
    app.processEvents()
    d = w.dialog
    w.edit_feature(ex)                                         # the same feature: nothing happens
    assert w.dialog is d and w.mode == "dialog"
    d._field_errors = {"depth": "Type a number"}               # a box it can't use: ✓ wouldn't accept either
    w.edit_feature(sk)
    assert w.dialog is d and w.mode == "dialog"
    d._field_errors = {}
    w.cancel_dialog()


def test_a_dialog_picking_features_from_the_list_keeps_the_double_click_as_a_pick():
    app, w, sk, ex = _open()
    w.start_feature("linear_pattern")
    app.processEvents()
    d = w.dialog
    d._set("type", "features")
    app.processEvents()
    d.activate(d.fields["features"])
    w.edit_feature(ex)                                         # Extrude double-clicked to be patterned
    assert w.dialog is d and w.mode == "dialog"
    w.cancel_dialog()
