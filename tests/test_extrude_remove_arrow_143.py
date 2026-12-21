"""#143: Extrude Remove from a sketch on a part's top face: the cut goes down into the part (a cut that misses
everything is turned round, as in Onshape), and now the arrow and the preview show it going that way too — the
dialog turns its "Opposite direction" on, so what is saved says where the cut goes."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402
import pytest  # noqa: E402

from freeshape import features as F, kernel as K  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402


def _circle_on_top(w):
    """A circle (r 5 at 20, 15) sketched on the 40 x 30 x 10 block's top face."""
    doc = w.doc
    pid, shape = next(iter((k, p.shape) for k, p in doc.state.parts.items()))
    top = max(K.faces(shape), key=lambda f: K.face_info(f)["c"][2])
    s = Sketch()
    s.add_circle(s.add_point(0, 0), 5)
    s.solve()
    f = doc.make_feature("sketch")
    f["params"]["plane"] = {"kind": "face", "face": F.make_ref(pid, top, "face", shape)}
    plane = F.resolve_plane(doc.state, f["params"]["plane"])
    c = plane.to_local(np.array([20.0, 15.0, 10.0]))
    sk = Sketch()
    sk.add_circle(sk.add_point(*c), 5)
    sk.solve()
    f["params"]["sketch"] = sk.to_dict()
    doc.add_feature(f)
    sr = doc.state.sketches[f["id"]]
    return f["id"], min(sr.regions, key=lambda r: K.face_info(r)["area"])


def _remove_dialog(w, app):
    fid, region = _circle_on_top(w)
    w.start_feature("extrude")
    app.processEvents()
    d = w.dialog
    fld = d.fields["profiles"]
    fld.items = [("region", F.region_ref(d.base_state, fid, region))]
    fld.refresh(w.doc)
    fld.changed.emit()
    app.processEvents()
    d._set("op", "remove")
    d._do_preview()
    app.processEvents()
    return d


def _volume(st):
    return sum(K.volume(p.shape) for p in st.parts.values())


def test_the_arrow_turns_into_the_part_with_the_cut():
    from test_nav import _window
    app, w, vp = _window()
    d = _remove_dialog(w, app)
    p = d.feature["params"]
    assert p["op"] == "remove" and p["flip"] is True              # "Opposite direction" now says it
    arrow = vp.manipulators[0]
    way = np.asarray(arrow["dir"], float) * np.sign(arrow["value"])
    assert way[2] < -0.99                                         # pointing down, into the block
    st, err = w.doc.preview(d.feature, d.index)
    assert not err and _volume(st) == pytest.approx(40 * 30 * 10 - np.pi * 25 * 10, rel=1e-6)
    assert d.feature["id"] not in st.turned                       # (nothing left to turn round)


def test_what_is_saved_cuts_the_same_way():
    from test_nav import _window
    app, w, vp = _window()
    d = _remove_dialog(w, app)
    fid = d.feature["id"]
    w.commit_dialog()
    app.processEvents()
    f = next(f for f in w.doc.features if f["id"] == fid)
    assert f["params"]["flip"] is True and not w.doc.errors
    assert _volume(w.doc.state) == pytest.approx(40 * 30 * 10 - np.pi * 25 * 10, rel=1e-6)


def test_a_cut_turned_by_hand_out_of_the_part_turns_back():
    """With nothing to cut that way, it goes into the part again (as Onshape): the arrow follows."""
    from test_nav import _window
    app, w, vp = _window()
    d = _remove_dialog(w, app)
    assert d.feature["params"]["flip"] is True
    d._toggle_flip()                                              # out of the part: misses
    assert d.feature["params"]["flip"] is False
    d._do_preview()
    app.processEvents()
    assert d.feature["params"]["flip"] is True
    arrow = vp.manipulators[0]
    assert (np.asarray(arrow["dir"], float) * np.sign(arrow["value"]))[2] < -0.99
