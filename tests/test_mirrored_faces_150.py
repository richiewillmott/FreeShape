"""#150: on the flat faces of a mirrored part, sketches, extrudes, planes and directions picked now go out of the part,
as on any other face; before, they went into it. What was saved before is left as it was, so no file changes shape: a
face pick made since carries "out", and only those go by the way the face really looks."""
import json
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(__file__))
from test_geometry_cases_150 import _add, _block, _parts, _rect  # noqa: E402

import numpy as np  # noqa: E402
import pytest  # noqa: E402

from freeshape import features as F  # noqa: E402
from freeshape import kernel as K  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402

ENDS = pytest.mark.parametrize("x", [60, -60], ids=["as drawn", "mirrored"])


def _mirrored():
    """A 60 × 30 × 8 block mirrored across Right and joined: x from -60 to 60."""
    doc = _block(60, 30, 8)
    pid = next(iter(doc.state.parts))
    _add(doc, "mirror", parts=[pid], plane={"kind": "std", "name": "Right"}, op="add")
    return doc, pid


def _end(doc, pid, x, saved_before=False):
    shape = doc.state.parts[pid].shape
    i, face = next((i, f) for i, f in enumerate(K.faces(shape)) if abs(K.face_info(f)["c"][0] - x) < 1e-6)
    ref = json.loads(json.dumps(F.make_ref(pid, face, "face", shape)))
    if saved_before:
        ref.pop("out")
    return i, ref


def _reach(doc):
    lo, hi = K.bbox(K.compound([p.shape for p in doc.state.parts.values()]))
    return [round(float(lo[0]), 4), round(float(hi[0]), 4)]


@ENDS
def test_a_face_extruded_goes_out(x):
    doc, pid = _mirrored()
    _add(doc, "extrude", faces=[_end(doc, pid, x)[1]], regions=[], depth=5.0, op="add")
    assert _parts(doc) == [28800 + 1200]
    assert _reach(doc) == ([-60, 65] if x > 0 else [-65, 60])


@ENDS
def test_a_face_cut_goes_in(x):
    doc, pid = _mirrored()
    _add(doc, "extrude", faces=[_end(doc, pid, x)[1]], regions=[], depth=5.0, op="remove")
    assert _parts(doc) == [28800 - 1200]


@ENDS
def test_a_plane_and_a_direction_from_it_go_out(x):
    doc, pid = _mirrored()
    ref = _end(doc, pid, x)[1]
    f = _add(doc, "plane", type="offset", refs=[{"k": "face", "ref": ref}], offset=5.0)
    assert not doc.errors
    pl = doc.state.planes[f["id"]]
    assert pl.origin[0] == pytest.approx(x * 65 / 60) and pl.normal[0] == pytest.approx(np.sign(x))
    _p, d = F.resolve_axis(doc.state, {"kind": "face_normal", "face": ref})
    assert d[0] == pytest.approx(np.sign(x))


@ENDS
def test_a_sketch_on_it_faces_out_and_extrudes_out(x):
    """Picked as the Sketch dialog picks it."""
    from freeshape.ui.dialogs import pick_to_item
    from freeshape.ui.viewport import Pick
    doc, pid = _mirrored()
    i, _ref = _end(doc, pid, x)
    view = type("View", (), {"part_shapes": {pid: doc.state.parts[pid].shape}, "sketches": []})()
    kind, ref = pick_to_item(view, Pick("face", (pid, i)), {"plane", "sketch_plane"})
    s = Sketch()
    _rect(s, 5, 2, 4, 4)
    s.solve()
    f = _add(doc, "sketch", plane=json.loads(json.dumps(ref)), sketch=s.to_dict())
    sr = doc.state.sketches[f["id"]]
    assert kind == "plane" and np.allclose(sr.plane.normal, [np.sign(x), 0, 0])
    _add(doc, "extrude", regions=[F.region_ref(sr, f["id"], sr.regions[0])], depth=5.0, op="new")
    lo, hi = K.bbox(list(doc.state.parts.values())[-1].shape)
    assert not doc.errors and abs(hi[0] + lo[0]) / 2 == pytest.approx(62.5, abs=1e-4)


def test_what_was_saved_before_is_left_as_it_was():
    doc, pid = _mirrored()
    ref = _end(doc, pid, -60, saved_before=True)[1]
    plane = {"kind": "face", "face": ref, "origin": [-60, 0, 0], "xdir": [0, 1, 0]}
    assert np.allclose(F.resolve_plane(doc.state, plane).normal, [1, 0, 0])
    _p, d = F.resolve_axis(doc.state, {"kind": "face_normal", "face": ref})
    assert np.allclose(d, [1, 0, 0])
    _add(doc, "extrude", faces=[ref], regions=[], depth=5.0, op="add", flip=True)     # (the way round it then)
    assert _parts(doc) == [28800 + 1200] and _reach(doc) == [-65, 60]


def test_faces_that_arent_mirrored_are_the_same_either_way():
    shape = next(iter(_block(60, 30, 8).state.parts.values())).shape
    for f in K.faces(shape):
        a, b = K.planar_face_plane(f), K.planar_face_plane(f, outward=True)
        assert all(np.allclose(getattr(a, k), getattr(b, k)) for k in ("origin", "xdir", "normal"))
