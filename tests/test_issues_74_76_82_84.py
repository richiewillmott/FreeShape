"""Sketch keys after a dimension box (#74), selection boxes as Onshape's (#76), P for all planes (#82) and Fillet's
Tangent propagation (#84)."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402

from freeshape import kernel as K  # noqa: E402
from freeshape import features as F  # noqa: E402


def _key(w, app, widget, key, mods=None):
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    QTest.keyClick(widget, key, mods if mods is not None else Qt.NoModifier)
    app.processEvents()


def test_closing_a_value_box_gives_the_keys_back_to_the_view():
    """#74: Esc on the box that pops up after drawing left the keyboard elsewhere, so D did nothing."""
    from test_nav import _window
    app, w, vp = _window()
    w.show()
    sk = w.doc.features[0]
    w.edit_feature(sk["id"])
    app.processEvents()
    s = vp.sketcher
    assert s is not None
    ed = s._make_editor(vp, 100, 100, "10")
    s._editor = ed
    ed.show()
    ed.setFocus()
    app.processEvents()
    s.escape()                                            # what Esc in the box does
    app.processEvents()
    assert s._editor is None and vp.hasFocus()
    w.cancel_sketch() if hasattr(w, "cancel_sketch") else None


def test_selection_boxes_like_onshape():
    from PySide6.QtCore import Qt, QPoint
    from PySide6.QtTest import QTest
    from test_nav import _window
    app, w, vp = _window()
    w.show()
    e = w.doc.features[1]
    w.edit_feature(e["id"])
    app.processEvents()
    d = w.dialog
    d._set("end", "up_to_vertex")
    app.processEvents()
    prof, vert = d.fields["profiles"], d.fields["upto_vertex"]
    d.activate(prof)
    assert not vert.items and not vert.list.isVisibleTo(vert) and not vert.clear_btn.isVisibleTo(vert)
    assert prof.items and prof.list.isVisibleTo(prof)    # a box with picks shows them
    # a click on the box (its title or anywhere in it) makes it the one being picked for
    QTest.mouseClick(vert, Qt.LeftButton, Qt.NoModifier, QPoint(10, 5))
    app.processEvents()
    assert d.active_field is vert
    d.activate(prof)
    QTest.mouseClick(prof.list.viewport(), Qt.LeftButton, Qt.NoModifier, QPoint(10, 5))   # on a pick's row
    app.processEvents()
    assert d.active_field is prof and prof.items
    # Space empties the box being picked for (from the view)
    vp.setFocus()
    _key(w, app, vp, Qt.Key_Space)
    assert not prof.items and not d.feature["params"]["regions"]
    w.cancel_dialog()


def test_p_hides_your_planes_too():
    from PySide6.QtCore import Qt
    from test_nav import _window
    app, w, vp = _window()
    w.show()
    pl = w.doc.make_feature("plane")
    pl["params"].update(type="offset", refs=[{"k": "plane", "ref": {"kind": "std", "name": "Top"}}], offset=30.0)
    w.doc.add_feature(pl)
    w.doc.hidden_features -= {"Top", "Front", "Right"}
    w.doc.notify()
    app.processEvents()
    vp.setFocus()
    _key(w, app, vp, Qt.Key_P)
    assert {"Top", "Front", "Right", pl["id"]} <= w.doc.hidden_features and not w.act_planes.isChecked()
    _key(w, app, vp, Qt.Key_P)
    assert not ({"Top", "Front", "Right", pl["id"]} & w.doc.hidden_features) and w.act_planes.isChecked()


def test_fillet_without_tangent_propagation():
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    box = BRepPrimAPI_MakeBox(40, 30, 20).Shape()

    def edge_at(shape, pt):
        return min(K.edges(shape), key=lambda e: K._dist_point_shape(pt, e))
    b1 = K.fillet(box, [edge_at(box, (40, 30, 10))], 5)     # a round corner the top edge runs into
    top = edge_at(b1, (20, 30, 20))
    full = K.fillet(b1, [top], 2)
    only = K.fillet(b1, [top], 2, propagate=False)
    assert K.is_valid(only)
    assert K.volume(b1) - K.volume(only) < K.volume(b1) - K.volume(full)     # less is rounded
    assert abs((K.volume(b1) - K.volume(only)) - (4 - np.pi) * 35) < 2.0     # about just that straight edge
    assert F.default_params("fillet", None)["tangent"] is True


def test_a_picked_point_clicked_with_another_box_active_goes_into_that_box():
    """Found testing #80: clicking a hole's point (already in Hole points) with "Drill these the other way" active took
    it out of Hole points instead of flipping it."""
    from freeshape.ui.viewport import Pick
    from test_nav import _window
    app, w, vp = _window()
    doc = w.doc
    sk = doc.features[0]
    sr = doc.state.sketches[sk["id"]]
    pid = next(iter(sr.sketch.points))
    ref = F.sketch_point_ref(sr, sk["id"], pid)
    w.start_feature("hole")
    app.processEvents()
    d = w.dialog
    d.fields["points"].toggle(("vertex", ref))
    app.processEvents()
    d.activate(d.fields["flip_points"])
    d.handle_pick(Pick("overlay", ("points", 0)))          # a click on the point's highlight
    assert d.fields["points"].items and d.fields["flip_points"].items
    assert d.feature["params"]["flip_points"] and d.feature["params"]["points"]
    d.activate(d.fields["points"])
    d.handle_pick(Pick("overlay", ("points", 0)))          # in its own box: a click takes it out, as before
    assert not d.fields["points"].items
    w.cancel_dialog()
