"""#67, Onshape's implicit mate connector: where a feature asks for a mate connector or an axis (Revolve, Circular
pattern, Transform), "New mate connector…" makes one right there, on a face, edge or vertex picked in the dialog.
It is kept in the feature (params["new_mc"]), not as a Mate connector feature of its own."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402
import pytest  # noqa: E402

from freeshape import features as F, kernel as K  # noqa: E402
from freeshape.ui import dialogs as D  # noqa: E402
from test_axis_picking import _min_x, _pattern, _post_and_box, _round_face  # noqa: E402


def _top(doc, pid):
    shape = doc.state.parts[pid].shape
    i = next(i for i, f in enumerate(K.faces(shape)) if K.face_info(f).get("n") and K.face_info(f)["n"][2] > .99)
    return i, F.make_ref(pid, K.faces(shape)[i], "face", shape)


def test_a_new_mate_connector_on_a_round_face_is_the_pattern_axis():
    doc, post, box = _post_and_box()
    _i, face = _round_face(doc, post)
    mc = {"on": {"kind": "face", "ref": face}, "point": 0, "flip": False}
    _pattern(doc, box, {"kind": "mate_connector", "inline": mc})
    assert not doc.errors, doc.errors
    assert abs(_min_x(doc) - 16.0) < 1e-6                 # the box turned half round the post's axis (x = 30)


def test_without_a_pick_it_says_so():
    doc, post, box = _post_and_box()
    f = _pattern(doc, box, {"kind": "mate_connector", "inline": {"on": None, "point": 0}})
    assert "new mate connector" in doc.errors[f["id"]]


def test_transform_from_one_new_mate_connector_to_another():
    """The box's top face (place 0: its middle) onto the post's top face, both made in the Transform."""
    doc, post, box = _post_and_box()
    _i, box_top = _top(doc, box)
    _i, post_top = _top(doc, post)
    t = doc.make_feature("move")
    t["params"].update(type="mates", parts=[box], from_mc="new", to_mc="new",
                       new_mc={"from_mc": {"on": {"kind": "face", "ref": box_top}, "point": 0},
                               "to_mc": {"on": {"kind": "face", "ref": post_top}, "point": 0}})
    doc.add_feature(t)
    assert not doc.errors, doc.errors
    lo, hi = K.bbox(doc.state.parts[box].shape)
    assert np.allclose((lo + hi)[:2] / 2, [30, 0], atol=1e-6) and abs(hi[2] - 10) < 1e-6


def _dialog(ftype):
    from test_nav import _window
    app, w, vp = _window()
    w.show()
    pid = next(iter(w.doc.state.parts))
    w.start_feature(ftype)
    app.processEvents()
    return app, w, w.dialog, pid


def test_the_axis_choice_offers_a_new_mate_connector_and_its_box_takes_the_next_click():
    from freeshape.ui.viewport import Pick
    app, w, d, pid = _dialog("circular_pattern")
    assert D.NEW_MC in [v for v, _label in D._axis_options(d)]
    d._set("axis_std", D.NEW_MC)
    app.processEvents()
    assert d.active_field is d.fields["axis_std_mc_sel"]
    top, _ref = _top(w.doc, pid)
    d.handle_pick(Pick("face", (pid, top)))
    p = d.feature["params"]
    mc = p["new_mc"]["axis_std"]
    assert mc["on"]["kind"] == "face" and p["axis"] == {"kind": "mate_connector", "inline": mc}
    assert np.allclose(F.resolve_axis(d.base_state, p["axis"])[1], [0, 0, 1])
    assert any(k == ("_mc_new", "axis_std") for k, _g in d.overlays())       # drawn as a mate connector
    assert "At:" in D._new_mc_info(p, d, "axis_std")
    before = p["axis"]["inline"]["point"]
    d._mc_next_point("axis_std")                          # the Next point button
    assert p["new_mc"]["axis_std"]["point"] == before + 1 == p["axis"]["inline"]["point"]
    d._set("axis_std_mc_flip", True)
    assert np.allclose(F.resolve_axis(d.base_state, p["axis"])[1], [0, 0, -1])
    w.cancel_dialog()


def test_it_is_kept_in_the_feature_and_shown_again_when_edited():
    """Saved in a Circular pattern; editing it again shows "New mate connector…" with its face in the box, and no
    Mate connector feature was added."""
    app, w, d, pid = _dialog("circular_pattern")
    w.cancel_dialog()
    doc = w.doc
    _top_i, top = _top(doc, pid)
    f = doc.make_feature("circular_pattern")
    f["params"].update(parts=[pid], count=2, angle=90.0, op="new", axis_std=D.NEW_MC,
                       new_mc={"axis_std": {"on": {"kind": "face", "ref": top}, "point": 0, "flip": False}},
                       axis={"kind": "mate_connector",
                             "inline": {"on": {"kind": "face", "ref": top}, "point": 0, "flip": False}})
    doc.add_feature(f)
    assert not doc.errors, doc.errors
    assert len(doc.state.parts) == 2 and not doc.state.connectors
    w.edit_feature(f["id"])
    app.processEvents()
    d = w.dialog
    assert d.feature["params"]["axis_std"] == D.NEW_MC
    assert d.fields["axis_std_mc_sel"].items and d.fields["axis_sel"].items == []
    assert d.widgets["axis_std"].currentData() == D.NEW_MC
    w.cancel_dialog()


def test_picking_an_axis_drops_the_new_mate_connector():
    p = {"axis_std": "", "new_mc": {"axis_std": {"on": {"kind": "face", "ref": {}}, "point": 0}}}
    D.fields_to_params("circular_pattern", {"axis_sel": [("axis", {"kind": "std", "name": "X"})]}, p)
    assert "new_mc" not in p and p["axis"] == {"kind": "std", "name": "X"}


@pytest.mark.parametrize("ftype", ["revolve", "circular_pattern", "move"])
def test_each_feature_has_the_boxes(ftype):
    keys = {s.get("key") for s in D.SCHEMAS[ftype]}
    for slot in D.MC_SLOTS[ftype]:
        assert f"{slot}_mc_sel" in keys and f"{slot}_mc_flip" in keys
