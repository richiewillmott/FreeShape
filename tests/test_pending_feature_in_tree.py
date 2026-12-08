"""#98: a feature (or sketch) being made shows in the feature list where it will go, and the parts it makes show in
Parts straight away — as Onshape does — and both go back to normal on cancel."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402

from freeshape import features as F  # noqa: E402
from freeshape.ui.panels import ROLE_KIND, ROLE_ID  # noqa: E402
from test_auto_op import _second_sketch, _dialog_with  # noqa: E402


def _rows(lst):
    return [(lst.item(i).data(ROLE_KIND), lst.item(i).text()) for i in range(lst.count())]


def _far(sr):
    return max(sr.regions, key=lambda r: np.mean(F.K.bbox(r)[0][0]))


def _feature_rows(w):
    return [r for r in _rows(w.left.features) if r[0] in ("feature", "pending", "rollback")]


def test_new_extrude_shows_in_the_tree_and_its_part_in_parts():
    from test_nav import _window
    app, w, vp = _window()
    fid, sr = _second_sketch(w)
    w._populate_lists()
    before = _feature_rows(w)
    parts_before = w.left.parts.count()
    d = _dialog_with(w, app, fid, _far(sr))                # the far square: a new part
    rows = _feature_rows(w)
    assert len(rows) == len(before) + 1
    assert rows[-1][0] == "pending" or rows[-2][0] == "pending"
    pend = next(w.left.features.item(i) for i in range(w.left.features.count())
                if w.left.features.item(i).data(ROLE_KIND) == "pending")
    assert pend.text() == d.feature["name"] and pend.font().bold()
    # the new part is listed, in italics, while the dialog is open (once its preview has run)
    d._do_preview()
    app.processEvents()
    assert w.left.parts.count() > parts_before
    made = [w.left.parts.item(i) for i in range(w.left.parts.count()) if w.left.parts.item(i).font().italic()]
    assert len(made) == 1 and made[0].data(ROLE_ID) not in w.doc.state.parts
    n = len(w.doc.state.parts)
    assert w.left.parts_header.text() == f"Parts ({n + 1})"
    # a rename in the dialog follows in the list
    d.title.setText("Far block")
    d._do_preview()
    app.processEvents()
    assert pend.text() == "Far block"
    w.cancel_dialog()
    app.processEvents()
    assert _feature_rows(w) == before and w.left.parts.count() == parts_before
    assert w.left.parts_header.text() == f"Parts ({n})"


def test_commit_turns_the_pending_row_into_a_real_one():
    from test_nav import _window
    app, w, vp = _window()
    fid, sr = _second_sketch(w)
    d = _dialog_with(w, app, fid, _far(sr))
    name = d.feature["name"]
    d.accept()
    app.processEvents()
    rows = _feature_rows(w)
    assert ("pending", name) not in rows and ("feature", name) in rows
    assert not any(w.left.parts.item(i).font().italic() for i in range(w.left.parts.count()))


def test_new_sketch_shows_in_the_tree_while_drawn():
    from test_nav import _window
    app, w, vp = _window()
    n = len(_feature_rows(w))
    w.start_feature("sketch") if not hasattr(w, "start_sketch") else w.start_sketch()
    app.processEvents()
    rows = _feature_rows(w)
    assert len(rows) == n + 1 and any(k == "pending" for k, _ in rows)
    w.cancel_sketch()
    app.processEvents()
    assert len(_feature_rows(w)) == n
