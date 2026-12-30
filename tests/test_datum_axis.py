"""Datum axes: middle axis between two faces/holes, circle axis of a round face, rejection of bad pairs,
persistence, and using a datum axis for a circular pattern (Part A)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(os.path.dirname(__file__)))

import numpy as np  # noqa: E402
import pytest  # noqa: E402

from freeshape import features as F  # noqa: E402
from freeshape import kernel as K  # noqa: E402
from freeshape.document import Document  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402
from test_20_stage1 import _circ, _extrude, _rect, _sketch  # noqa: E402


def _block(w=100.0, d=40.0, h=20.0):
    doc = Document()
    sid, sr = _sketch(doc, _rect(0, 0, w, d))
    _extrude(doc, sid, sr, depth=h, op="new")
    return doc


def _face_ref(doc, pred):
    for part in doc.state.parts.values():
        for f in K.faces(part.shape):
            if pred(f):
                return {"k": "face", "ref": F.make_ref(part.id, f, "face", part.shape)}
    raise AssertionError("face not found")


def _axis_feature(doc, refs, **kw):
    f = doc.make_feature("axis")
    f["params"].update(refs=refs, **kw)
    return f


def _built(doc, f):
    """(state, error) of previewing feature f at the end, like the plane tests."""
    return doc.preview(f, doc.insert_index())


def test_middle_axis_between_top_and_bottom_faces_runs_along_the_long_side():
    doc = _block()                                          # 100 x 40 x 20
    top = _face_ref(doc, lambda f: K.planar_face_plane(f) is not None and abs(K.face_info(f)["c"][2] - 20) < 1e-6)
    bot = _face_ref(doc, lambda f: K.planar_face_plane(f) is not None and abs(K.face_info(f)["c"][2]) < 1e-6)
    f = _axis_feature(doc, [top, bot], type="middle")
    st, err = _built(doc, f)
    assert err is None, err
    pt, dr = st.axes[f["id"]]
    assert abs(abs(dr[0]) - 1) < 1e-6                       # along the 100 mm side
    assert abs(pt[2] - 10) < 1e-6 and abs(pt[1] - 20) < 1e-6   # halfway up, through the faces' middles
    f["params"]["turn90"] = True
    st, err = _built(doc, f)
    assert err is None and abs(abs(st.axes[f["id"]][1][1]) - 1) < 1e-6   # turned: along the 40 mm side


def test_middle_axis_between_two_holes():
    doc = Document()
    sid, sr = _sketch(doc, _rect(-30, -30, 30, 30))
    _extrude(doc, sid, sr, depth=5, op="new")
    sid, sr = _sketch(doc, _circ(10, 0, 3))
    _extrude(doc, sid, sr, end="through", op="remove")
    sid, sr = _sketch(doc, _circ(30, 0, 3))
    _extrude(doc, sid, sr, end="through", op="remove")

    def hole_face(x):
        return _face_ref(doc, lambda f: K.face_axis(f) is not None
                         and abs(K.face_axis(f)[0][0] - x) < 1e-6 and abs(K.face_axis(f)[0][1]) < 1e-6)

    f = _axis_feature(doc, [hole_face(10), hole_face(30)], type="auto")
    st, err = _built(doc, f)
    assert err is None, err
    pt, dr = st.axes[f["id"]]
    assert abs(pt[0] - 20) < 1e-6 and abs(pt[1]) < 1e-6     # halfway between the holes' axes
    assert abs(abs(dr[2]) - 1) < 1e-6                       # parallel to them


def test_circle_axis_from_a_cylinder_drives_a_circular_pattern():
    from test_axis_picking import _min_x, _post_and_box, _round_face
    doc, post, box = _post_and_box()
    _i, ref = _round_face(doc, post)
    f = _axis_feature(doc, [{"k": "face", "ref": ref}], type="circle")
    doc.add_feature(f)
    assert not doc.errors, doc.errors
    pt, dr = F.resolve_axis(doc.state, {"kind": "axis", "fid": f["id"]})
    assert abs(pt[0] - 30) < 1e-6 and abs(pt[1]) < 1e-6 and abs(abs(dr[2]) - 1) < 1e-6   # the post's own axis (vertical)
    pat = doc.make_feature("circular_pattern")
    pat["params"].update(parts=[box], axis={"kind": "axis", "fid": f["id"]}, count=2, angle=360, op="new")
    doc.add_feature(pat)
    assert not doc.errors, doc.errors
    assert abs(_min_x(doc) - 16) < 1e-6                     # the box turned half way round the datum axis


def test_bad_pairs_are_rejected():
    doc = _block()

    def err_of(refs, **kw):
        f = _axis_feature(doc, refs, **kw)
        _st, err = _built(doc, f)
        return err

    top = _face_ref(doc, lambda f: K.planar_face_plane(f) is not None and abs(K.face_info(f)["c"][2] - 20) < 1e-6)
    front = _face_ref(doc, lambda f: K.planar_face_plane(f) is not None and abs(K.face_info(f)["c"][1]) < 1e-6)
    assert err_of([top, front], type="middle") is not None      # not parallel
    assert err_of([top], type="middle") is not None             # middle needs two
    assert err_of([top], type="auto") is not None               # one flat face is neither
    assert err_of([top], type="circle") is not None             # not round
    assert err_of([], type="auto") is not None                  # nothing picked
    assert F.axis_type({"type": "auto", "refs": [top]}) is None
    assert F.axis_type({"type": "auto", "refs": [top, front]}) == "middle"   # (roles say middle; build_axis checks parallel)


def test_axis_persists_and_a_lost_reference_is_an_error_not_a_crash(tmp_path):
    doc = _block()
    top = _face_ref(doc, lambda f: K.planar_face_plane(f) is not None and abs(K.face_info(f)["c"][2] - 20) < 1e-6)
    bot = _face_ref(doc, lambda f: K.planar_face_plane(f) is not None and abs(K.face_info(f)["c"][2]) < 1e-6)
    f = _axis_feature(doc, [top, bot], type="middle")
    doc.add_feature(f)
    assert not doc.errors
    path = str(tmp_path / "axis.fshape")
    doc.save(path, version=False)
    doc2 = Document.load(path)
    assert f["id"] in doc2.state.axes
    pt1, dr1 = doc.state.axes[f["id"]]
    pt2, dr2 = doc2.state.axes[f["id"]]
    assert np.allclose(pt1, pt2) and np.allclose(dr1, dr2)
    with pytest.raises(K.KernelError):
        F.resolve_axis(doc2.state, {"kind": "axis", "fid": "nope"})
    # break its references (as if the faces had changed beyond recognition): preview errors, no crash
    f2 = doc2.feature(f["id"])
    f2["params"]["refs"] = [{"k": "face", "ref": {"part": "gone", "type": 0, "sig": {}}}]
    _st, err = doc2.preview(f2, doc2.feature_index(f["id"]))
    assert err


def test_axis_buttons_on_the_drawing_switch_to_the_studio(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QMessageBox
    from freeshape.drawing import DrawingDoc
    from test_nav import _window
    seen = []
    monkeypatch.setattr(QMessageBox, "information",
                        staticmethod(lambda *a, **k: seen.append(a[-1]) or QMessageBox.Ok))
    _app, w, _vp = _window()
    studio = w.doc
    g = DrawingDoc()
    g.source = {"kind": "studio", "uid": studio.uid, "part": "*"}
    w._add_tab(g)
    assert w.is_dwg
    w.start_datum_axis("circle")                           # from the drawing: switch, then start the feature
    assert w.doc is studio and w.dialog is not None and w.dialog.ftype == "axis"
    assert w.dialog.feature["params"]["type"] == "circle"
    w.cancel_dialog()
    blank = DrawingDoc()                                   # a blank drawing: nowhere to make an axis
    w._add_tab(blank)
    w.start_datum_axis("middle")
    assert w.dialog is None and seen and "Part Studio" in seen[-1]


def test_axis_button_opens_the_studio_from_the_drawing_source(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from freeshape.drawing import DrawingDoc
    from test_nav import _window
    _app, w, _vp = _window()
    studio = w.doc
    path = str(tmp_path / "model.fshape")
    studio.save(path, version=False)
    g = DrawingDoc()
    g.source = {"kind": "studio", "uid": studio.uid, "path": studio.path, "part": "*"}
    w._add_tab(g)
    w.close_tab(w._tab_index(studio))                      # the studio tab is closed: only the file is left
    assert all(d is not studio for d in w.docs.values())
    w.start_datum_axis("middle")                           # reopens the studio from the drawing's source
    assert w.doc is not None and getattr(w.doc, "kind", "") == "studio" and w.doc.uid == studio.uid
    assert w.dialog is not None and w.dialog.ftype == "axis"
    w.cancel_dialog()


def test_axis_pick_converts_to_a_datum_axis_ref():
    from freeshape.ui.dialogs import pick_to_item
    from freeshape.ui.viewport import Pick
    got = pick_to_item(None, Pick("axis", ("axis", "F9")), {"axis"})
    assert got == ("axis", {"kind": "axis", "fid": "F9"})
