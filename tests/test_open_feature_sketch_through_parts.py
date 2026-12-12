"""While a feature is open, the view shows the parts as they were before it, solid, and that is what clicks land on
(#109). A cut whose sketch is on a plane inside the block it cuts then had its circle covered by the block: it could
be neither seen nor clicked, so it couldn't be unpicked and picked again (a click there took the block's top face).

Now the sketches the open feature uses are seen through the parts in front of them, and their regions, curves and
points can be clicked through them. Other sketches are hidden by the parts as before. A sketch whose picks have all
been taken out stays shown (and clickable) until the feature is closed, so it can be picked again."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402

from freeshape import features as F, kernel as K  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402
from freeshape.ui.mainwindow import sketches_used  # noqa: E402
from freeshape.ui.viewport import Pick  # noqa: E402
from test_face_edge_names import _add, _block, _rect  # noqa: E402

CENTRE = np.array([20.0, 15.0, 5.0])          # the circle's centre: in the middle of the 10 high block


def _sketch_on_mid_plane(doc, plane, x=20.0, y=15.0, r=5.0, index=None):
    s = Sketch()
    s.add_circle(s.add_point(x, y), r)
    s.solve()
    sk = doc.make_feature("sketch")
    sk["params"].update(sketch=s.to_dict(), plane={"kind": "plane", "fid": plane["id"]})
    doc.add_feature(sk, index)
    assert not doc.errors, doc.errors
    return sk


def _model(cut=True):
    """A 40 x 30 x 10 block, a plane 5 up from Top (inside it), a circle on that plane, and a cut from it up
    through the top. As after making the cut, its sketch is hidden."""
    doc, base_sketch, *_ = _block(_rect)
    doc.hidden_features.add(base_sketch["id"])
    plane = _add(doc, "plane", type="offset", refs=[{"k": "plane", "ref": {"kind": "std", "name": "Top"}}],
                 offset=5.0)
    sk = _sketch_on_mid_plane(doc, plane)
    if not cut:
        return doc, sk, None
    sr = doc.state.sketches[sk["id"]]
    ex = _add(doc, "extrude", regions=[F.region_ref(sr, sk["id"], sr.regions[0])], op="remove", depth=5.0)
    assert abs(sum(K.volume(p.shape) for p in doc.state.parts.values()) - (12000 - np.pi * 25 * 5)) < 1e-3
    doc.hidden_features.add(sk["id"])
    return doc, sk, ex


def _edit(doc, fid):
    from test_nav import _window
    app, w, vp = _window()
    w._add_tab(doc)
    app.processEvents()
    w.edit_feature(fid)
    app.processEvents()
    d = w.dialog
    d.activate(d.fields["profiles"])
    d._do_preview()
    app.processEvents()
    vp.set_standard_view("Isometric", animate=False)
    vp.fit(animate=False)
    return app, w, vp, d


def _at(vp, p):
    x, y, _z = vp.cam.to_screen(np.asarray(p, float))
    return float(x), float(y)


def _click(app, d, vp, p):
    pk = vp.pick(*_at(vp, p))
    d.handle_pick(pk)
    app.processEvents()
    d._do_preview()
    app.processEvents()
    return pk


def test_a_cuts_circle_inside_the_block_can_be_unpicked_and_picked_again():
    doc, sk, cut = _model()
    app, w, vp, d = _edit(doc, cut["id"])
    assert set(vp.part_shapes) == set(d.base_state.parts)               # the block before the cut: solid
    assert sk["id"] in vp.xray_sketches
    assert len(d.fields["profiles"].items) == 1
    pk = _click(app, d, vp, CENTRE)
    assert pk.kind == "overlay"                                         # its pick, seen through the block
    assert d.fields["profiles"].items == []
    assert sk["id"] in {fid for fid, _sr, _m in vp.sketches}           # still shown with nothing picked in it
    pk = _click(app, d, vp, CENTRE)
    assert pk.kind == "region" and pk.key[0] == sk["id"]               # not the block's top face
    (item,) = d.fields["profiles"].items
    assert item[0] == "region" and item[1]["sketch"] == sk["id"]
    w.cancel_dialog()


def test_with_another_box_active_a_click_there_takes_the_blocks_face():
    """Richard on #113: with another box active (Direction, say), a click on the top face where the circle shows
    through takes the face, as on master; it doesn't unpick the circle from the profiles box. The circle is clicked
    through the block only for the box holding it (or that held it while the cut is open)."""
    doc, sk, cut = _model()
    app, w, vp, d = _edit(doc, cut["id"])
    d._set("own_direction", True)
    app.processEvents()
    d.activate(d.fields["dir_sel"])
    app.processEvents()
    assert vp.overlay_box == "dir_sel" and vp.xray_pick == set() and sk["id"] in vp.xray_sketches
    pk = vp.pick(*_at(vp, CENTRE))
    assert pk is not None and pk.kind == "face"              # the block's top face, not the circle
    d.handle_pick(pk)
    app.processEvents()
    assert len(d.fields["profiles"].items) == 1 and len(d.fields["dir_sel"].items) == 1
    d.fields["dir_sel"].clear()                             # (its face's highlight would be clicked first)
    app.processEvents()
    d.activate(d.fields["profiles"])                        # back to the profiles box: the circle again
    app.processEvents()
    assert vp.overlay_box == "profiles" and vp.xray_pick == {sk["id"]}
    assert _click(app, d, vp, CENTRE).kind == "overlay" and d.fields["profiles"].items == []
    d.activate(d.fields["dir_sel"])
    app.processEvents()
    assert vp.xray_pick == set()
    d.activate(d.fields["profiles"])                        # (it held the circle while open: still clicked through)
    app.processEvents()
    assert _click(app, d, vp, CENTRE).kind == "region" and len(d.fields["profiles"].items) == 1
    w.cancel_dialog()
    app.processEvents()
    assert vp.xray_pick == set() and vp.overlay_box is None


def test_its_curves_and_points_can_be_clicked_through_the_block_too():
    """(A click that could take a face too, so the faces in front count.)"""
    doc, sk, cut = _model()
    app, w, vp, d = _edit(doc, cut["id"])
    edge = CENTRE + np.array([5.0, 0.0, 0.0])                         # on the circle

    def picked(p, kind):
        got = vp.pick(*_at(vp, p), kinds={kind, "face"})
        return got.kind if got is not None and got.kind == "face" else got and (got.kind, got.key[0])
    assert picked(edge, "sketch_line") == ("sketch_line", sk["id"])
    assert picked(CENTRE, "sketch_point") == ("sketch_point", sk["id"])
    assert picked(CENTRE, "region") == ("region", sk["id"])
    w.cancel_dialog()
    app.processEvents()
    doc.hidden_features.discard(sk["id"])          # shown with nothing open, the block before the cut hides it
    w._show_state(doc.state_before(doc.feature_index(cut["id"])))
    app.processEvents()
    assert vp.xray_sketches == set() and sk["id"] in {fid for fid, _sr, _m in vp.sketches}
    assert picked(edge, "sketch_line") == "face"
    assert picked(CENTRE, "sketch_point") == "face"
    assert picked(CENTRE, "region") == "face"


def test_a_sketch_the_open_feature_doesnt_use_is_still_hidden_by_the_block():
    """A second circle on the same plane, shown but not picked in the cut, is behind the block as usual: a click there
    takes the block's top face, not that circle."""
    doc, sk, cut = _model()
    plane = next(f for f in doc.features if f["type"] == "plane")
    other = _sketch_on_mid_plane(doc, plane, x=8.0, y=8.0, r=3.0, index=doc.feature_index(cut["id"]))
    app, w, vp, d = _edit(doc, cut["id"])
    assert other["id"] not in vp.xray_sketches
    assert other["id"] in {fid for fid, _sr, _m in vp.sketches}
    pk = vp.pick(*_at(vp, (8.0, 8.0, 5.0)))
    assert pk is not None and pk.kind == "face"
    w.cancel_dialog()


def test_closing_the_feature_puts_things_back():
    doc, sk, cut = _model()
    app, w, vp, d = _edit(doc, cut["id"])
    assert vp.xray_sketches
    w.cancel_dialog()
    app.processEvents()
    assert vp.xray_sketches == set()
    assert sk["id"] not in {fid for fid, _sr, _m in vp.sketches}       # hidden again, as it was
    pk = vp.pick(*_at(vp, CENTRE))
    assert pk is None or pk.kind != "region"


def test_a_new_extrude_from_the_circle_sees_it_through_the_block():
    """A new cut with the circle picked (as Extrude from the sketch toolbar opens it): the same."""
    doc, sk, _ = _model(cut=False)
    from test_nav import _window
    app, w, vp = _window()
    w._add_tab(doc)
    app.processEvents()
    vp.set_selection([Pick("region", (sk["id"], 0))])
    w.start_feature("extrude")
    app.processEvents()
    d = w.dialog
    d._do_preview()
    app.processEvents()
    assert len(d.fields["profiles"].items) == 1 and sk["id"] in vp.xray_sketches
    vp.set_standard_view("Isometric", animate=False)
    vp.fit(animate=False)
    assert _click(app, d, vp, CENTRE).kind == "overlay" and d.fields["profiles"].items == []
    assert _click(app, d, vp, CENTRE).kind == "region" and len(d.fields["profiles"].items) == 1
    w.cancel_dialog()


def test_sketches_used_finds_every_sketch_a_feature_picks_from():
    sketches = {"S1": None, "S2": None, "S3": None, "S4": None}
    params = {
        "regions": [{"sketch": "S1", "region": 0}],
        "axis": {"kind": "sketch_line", "sketch": "S2", "entity": "e1"},
        "path": [{"kind": "sketch_chain", "sketch": "S3", "entity": "e2"}],
        "profiles": [{"kind": "region", "ref": {"sketch": "S4"}}],
        "sketch": "S9",                                  # not a sketch in this model: left out
        "points": [{"kind": "vertex", "part": "p"}],
        "depth": 10.0,
    }
    assert sketches_used(params, sketches) == {"S1", "S2", "S3", "S4"}
    assert sketches_used({"sketch": "S1"}, sketches) == {"S1"}          # a hole's own sketch
    assert sketches_used({"sketch": {"entities": {}}}, sketches) == set()
