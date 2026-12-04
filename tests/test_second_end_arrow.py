"""Extrude with a second end position: a second arrow, the other way to the first, drags the Second depth."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402


def _open(second, end2="blind", flip=False):
    from test_nav import _window
    app, w, vp = _window()
    e = w.doc.features[1]
    w.edit_feature(e["id"])
    app.processEvents()
    d = w.dialog
    d.feature["params"].update(second=second, end2=end2, depth2=7.0, flip=flip)
    return app, w, d


def test_second_end_has_its_own_arrow_the_other_way():
    app, w, d = _open(True)
    arrows = d.manipulators()
    assert len(arrows) == 2
    first, second = arrows
    assert np.allclose(np.asarray(second["dir"]), -np.asarray(first["dir"]))   # opposite ways
    assert second["value"] == 7.0 and second.get("drag", True)
    second["on_drag"](12.0)                                    # what a drag of the arrow calls
    assert d.feature["params"]["depth2"] == 12.0 and d.feature["params"]["depth"] == 10
    assert second["label"].startswith("12")
    first["on_drag"](-10.0)              # flipping the first end leaves the second where it is (#72) …
    p = d.feature["params"]
    assert p["flip"] and p["flip2"]                        # … so both ends are now on the same side
    first, second = d.manipulators()
    tip1 = np.asarray(first["dir"]) * first["value"]
    tip2 = np.asarray(second["dir"]) * second["value"]
    assert float(tip1 @ tip2) > 0
    w.cancel_dialog()


def test_second_arrow_click_turns_only_the_second_end():
    """#72: a click on the second end's arrow (in the view or its button) turns the second end round, and the first
    end's arrow turns only the first end."""
    app, w, d = _open(True)
    first, second = d.manipulators()
    assert second.get("on_click") is not None
    second["on_click"]()
    p = d.feature["params"]
    assert p["flip2"] and not p["flip"]
    assert d.widgets["flip2"].isChecked()                 # its arrow button in the dialog shows it
    first, second = d.manipulators()
    assert np.allclose(np.asarray(second["dir"]), np.asarray(first["dir"]))      # both go the same way now
    d.widgets["flip"].click()                             # the first end's arrow button
    assert p["flip"] and not p["flip2"]                    # the second end didn't move: it's still on the +n side
    first, second = d.manipulators()
    tip1 = np.asarray(first["dir"]) * first["value"]
    assert float(tip1 @ np.asarray(second["dir"])) < 0
    w.cancel_dialog()


def test_second_end_same_side_makes_the_slab_between():
    """Both ends on one side (the second end's own Opposite direction): the extrusion runs from the nearer end to
    the further one — 10 and 7 deep: a 3 mm slab 7 mm off the sketch."""
    from freeshape import kernel as K
    app, w, d = _open(True)
    e = w.doc.features[1]
    e["params"].update(second=True, end2="blind", depth=10.0, depth2=7.0, flip2=True)
    w.cancel_dialog()
    w.doc.rebuild()
    shape = next(iter(w.doc.state.parts.values())).shape
    lo, hi = K.bbox(shape)
    assert abs(K.volume(shape) - 40 * 30 * 3) < 1e-6
    assert abs(lo[2] - 7.0) < 1e-6 and abs(hi[2] - 10.0) < 1e-6
    e["params"]["depth2"] = 10.0                              # both ends in the same place: says so
    w.doc.rebuild()
    assert "same place" in w.doc.errors.get(e["id"], "")


def test_no_second_arrow_without_a_blind_second_end():
    app, w, d = _open(False)
    assert len(d.manipulators()) == 1
    w.cancel_dialog()
    app, w, d = _open(True, end2="through")
    assert len(d.manipulators()) == 1
    w.cancel_dialog()
    app, w, d = _open(True, flip=True)                         # flipped first end: the second still goes opposite
    first, second = d.manipulators()
    assert first["value"] < 0
    tip1 = np.asarray(first["dir"]) * first["value"]
    tip2 = np.asarray(second["dir"]) * second["value"]
    assert float(tip1 @ tip2) < 0
    w.cancel_dialog()
