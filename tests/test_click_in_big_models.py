"""Clicking a face or edge in a big model is quick: finding the feature that made it reads the before / after pair
each feature already left in the model, instead of replaying the history up to every feature (a 1,100-feature
model took ~40 s a click), and a partial replay no longer throws away the whole rebuild cache."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402

from freeshape import document as D, features as F, kernel as K  # noqa: E402
from freeshape.document import Document  # noqa: E402
from freeshape.ui.viewport import Pick  # noqa: E402


def _model():
    """The test box with a filleted edge, a second box made by its own sketch and extrude, and a boss joined to the
    top of the first box: features that make parts, change a part, and leave a part alone."""
    from test_feature_selection_like_onshape import _filleted
    from test_plane_pick_resize import _square
    app, w, vp, fillet = _filleted()
    doc = w.doc
    s2 = doc.make_feature("sketch")
    s2["params"]["sketch"] = _square(4, at=(40.0, 0.0)).to_dict()
    doc.add_feature(s2)
    sr = doc.state.sketches[s2["id"]]
    e2 = doc.make_feature("extrude")
    e2["params"].update(regions=[F.region_ref(sr, s2["id"], sr.regions[0])], depth=6, op="new")
    doc.add_feature(e2)
    s3 = doc.make_feature("sketch")
    s3["params"]["sketch"] = _square(3).to_dict()
    doc.add_feature(s3)
    sr = doc.state.sketches[s3["id"]]
    e3 = doc.make_feature("extrude")
    e3["params"].update(regions=[F.region_ref(sr, s3["id"], sr.regions[0])], depth=16, op="add")
    doc.add_feature(e3)
    app.processEvents()
    assert not doc.errors and len(doc.state.parts) == 2
    return app, w, vp, {"fillet": fillet, "second": e2["id"], "boss": e3["id"]}


def _all_picks(w):
    picks = []
    for pid, part in w.doc.state.parts.items():
        picks += [Pick("face", (pid, i)) for i in range(len(K.faces(part.shape)))]
        picks += [Pick("edge", (pid, i)) for i in range(len(K.edges(part.shape)))]
    return picks


def _old_answer(w, pk):
    """What _feature_of_pick gave before the change: with no before / after pairs it falls back to replaying the
    history for every feature, which is the old code path."""
    doc = w.doc
    saved = doc.state.history
    doc.state.history = {}
    w._hl_cache.clear()                                      # (its geometry is cached per model state)
    try:
        return w._feature_of_pick(pk)
    finally:
        doc.state.history = saved
        w._hl_cache.clear()


def test_every_face_and_edge_gives_the_same_feature_as_before():
    app, w, vp, ids = _model()
    picks = _all_picks(w)
    new = {pk: w._feature_of_pick(pk) for pk in picks}
    old = {pk: _old_answer(w, pk) for pk in picks}
    assert new == old
    made = set(new.values())
    assert {ids["fillet"], ids["second"], ids["boss"]} <= made     # each feature owns some of what you can click


def test_a_click_replays_nothing(monkeypatch):
    app, w, vp, ids = _model()
    calls = []
    real = w.doc.state_before
    monkeypatch.setattr(w.doc, "state_before", lambda i: calls.append(i) or real(i))
    for pk in _all_picks(w):
        w._feature_of_pick(pk)
    assert calls == []


def test_the_second_part_is_its_own_extrudes_and_not_the_others():
    app, w, vp, ids = _model()
    pid = next(p for p in w.doc.state.parts if str(p).startswith(ids["second"]))
    part = w.doc.state.parts[pid]
    top = next(i for i, f in enumerate(K.faces(part.shape))
               if (n := K.face_info(f).get("n")) is not None and n[2] > 0.9)
    assert w._feature_of_pick(Pick("face", (pid, top))) == ids["second"]
    box = next(p for p in w.doc.state.parts if p != pid)
    shape = w.doc.state.parts[box].shape
    boss_top = next(i for i, f in enumerate(K.faces(shape))
                    if (n := K.face_info(f).get("n")) is not None and n[2] > 0.9
                    and np.isclose(K.face_info(f)["c"][2], 16))
    assert w._feature_of_pick(Pick("face", (box, boss_top))) == ids["boss"]


def test_a_partial_replay_keeps_the_cache_of_a_big_model(monkeypatch):
    """More than 400 features: state_before() (a partial replay) used to replace the whole cache with its own
    entries, so the next full rebuild ran every feature again."""
    doc = Document()
    for k in range(450):
        v = doc.make_feature("variable")
        v["params"].update(name=f"v{k}", expr=str(k))
        doc.features.append(v)
    from test_plane_pick_resize import _square
    f = doc.make_feature("sketch")
    f["params"]["sketch"] = _square(10).to_dict()
    doc.add_feature(f)
    sr = doc.state.sketches[f["id"]]
    e = doc.make_feature("extrude")
    e["params"].update(regions=[F.region_ref(sr, f["id"], sr.regions[0])], depth=10, op="new")
    doc.add_feature(e)
    assert len(doc.state.parts) == 1
    doc.state_before(10)
    runs = []
    real = D.RUNNERS["extrude"]
    monkeypatch.setitem(D.RUNNERS, "extrude", lambda st, f: runs.append(1) or real(st, f))
    doc.compute(doc.features)
    assert runs == []                                            # all from the cache
