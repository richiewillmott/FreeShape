"""#150: cases from Tanops' list where the geometry came out wrong. Slots resized after being cut (1, 2), overlapping
sketch shapes extruded together (3, 10), and Move Face on the mirrored half of a part (8)."""
import json
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np  # noqa: E402
import pytest  # noqa: E402

from freeshape import features as F  # noqa: E402
from freeshape import kernel as K  # noqa: E402
from freeshape.document import Document  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402

HALF_DISC = math.pi * 2.75 ** 2 / 2


def _rect(s, x, y, w, h):
    p = [s.add_point(x, y), s.add_point(x + w, y), s.add_point(x + w, y + h), s.add_point(x, y + h)]
    return [s.add_line(a, b) for a, b in zip(p, p[1:] + p[:1])]


def _sketch(doc, s):
    s.solve()
    f = doc.make_feature("sketch")
    f["params"]["sketch"] = s.to_dict()
    doc.add_feature(f)
    return f


def _add(doc, typ, **params):
    f = doc.make_feature(typ)
    f["params"].update(params)
    doc.add_feature(f)
    return f


def _refs(doc, f, pick=lambda regions: regions):
    return [F.region_ref(doc.state, f["id"], r) for r in pick(doc.state.sketches[f["id"]].regions)]


def _block(w, h, depth):
    doc, s = Document(), Sketch()
    _rect(s, 0, 0, w, h)
    f = _sketch(doc, s)
    _add(doc, "extrude", regions=_refs(doc, f), depth=depth, op="new")
    return doc


def _parts(doc):
    assert not doc.errors, doc.errors
    assert all(K.is_valid(p.shape) for p in doc.state.parts.values())
    return [round(K.volume(p.shape), 2) for p in doc.state.parts.values()]


# ---------------------------------------------------------------- 1, 2: a slot with a round end, resized

def _slot(length):
    """A slot from x = 10 to 10 + length, 5.5 wide: a rectangle and a circle over its right end, so the round end is
    two half discs bounded by the same two curves."""
    s = Sketch()
    _rect(s, 10, 12.25, length, 5.5)
    s.add_circle(s.add_point(10 + length, 15), 2.75)
    return s


def _resize(doc, f, length):
    s = Sketch.from_dict(f["params"]["sketch"])
    big = _slot(length)
    s.points = {k: list(v) for k, v in big.points.items()}
    s.solve()
    doc.replace_feature(dict(f, params=dict(f["params"], sketch=s.to_dict())))


@pytest.mark.parametrize("notes", [True, False], ids=["new file", "older file"])
@pytest.mark.parametrize("start, end", [(20, 10), (10, 20), (20, 4), (6, 45)])
def test_a_resized_slot_is_cut_whole(start, end, notes):
    doc = _block(60, 30, 5)
    f = _sketch(doc, _slot(start))
    refs = _refs(doc, f)
    assert sum("twins" in r for r in refs) == 2
    if not notes:                                        # (as saved before the twins were noted down)
        refs = [{k: v for k, v in r.items() if k not in ("twins", "twin")} for r in refs]
    _add(doc, "extrude", regions=json.loads(json.dumps(refs)), depth=5.0, op="remove", end="through")
    want = lambda n: [round(5 * (1800 - 5.5 * n - HALF_DISC), 2)]
    assert _parts(doc) == want(start)
    _resize(doc, f, end)
    assert _parts(doc) == want(end)


@pytest.mark.parametrize("side", [-1, 1], ids=["inside the slot", "outside it"])
def test_one_half_of_the_round_end_stays_that_half(side):
    doc = Document()
    f = _sketch(doc, _slot(20))
    halves = [r for r, i in zip(doc.state.sketches[f["id"]].regions, doc.state.sketches[f["id"]].region_info)
              if abs(i["area"] - HALF_DISC) < 1e-3 and (i["c"][0] - 30) * side > 0]
    ref = json.loads(json.dumps(F.region_ref(doc.state, f["id"], halves[0])))
    for length in (4, 10, 20, 45):
        _resize(doc, f, length)
        x = K.face_info(F.resolve_regions(doc.state, [ref])[0])["c"][0]
        assert (x - (10 + length)) * side == pytest.approx(4 * 2.75 / (3 * math.pi), abs=1e-3)


# ---------------------------------------------------------------- 3, 10: overlapping circles and a rectangle

def _overlapping():
    s = Sketch()
    s.add_circle(s.add_point(20.706, 19.837), 6.333)
    s.add_circle(s.add_point(23.105, 21.205), 3.347)
    _rect(s, 15.417, 20.658, 14.492, 4.109)
    return s


def _case(**params):
    doc = _block(40, 40, 20)
    f = _sketch(doc, _overlapping())
    area = sum(i["area"] for i in doc.state.sketches[f["id"]].region_info)
    assert len(doc.state.sketches[f["id"]].regions) == 7 and area == pytest.approx(142.16, abs=0.01)
    _add(doc, "extrude", regions=_refs(doc, f), **params)
    return doc, area


def test_overlapping_shapes_extrude_as_one_part():
    doc, area = _case(depth=5.0, op="new")
    assert _parts(doc) == [32000.0, round(area * 5, 2)]


def test_overlapping_shapes_cut_through():
    doc, area = _case(op="remove", end="through")
    assert _parts(doc) == [round(32000 - area * 20, 2)]


def test_overlapping_shapes_extrude_up_to_a_face():
    doc = _block(40, 40, 20)
    pid, part = next(iter(doc.state.parts.items()))
    top = max(K.faces(part.shape), key=lambda f: K.face_info(f)["c"][2])
    ref = F.make_ref(pid, top, "face", part.shape)
    f = _sketch(doc, _overlapping())
    _add(doc, "extrude", regions=_refs(doc, f), op="new", end="up_to_face", up_to={"kind": "face", "ref": ref})
    area = sum(i["area"] for i in doc.state.sketches[f["id"]].region_info)
    assert _parts(doc) == [32000.0, round(area * 20, 2)]


def test_overlapping_shapes_revolve():
    doc = Document()
    f = _sketch(doc, _overlapping())
    sr = doc.state.sketches[f["id"]]
    body = K.revolve(sr.regions, [0, 0, 0], [0, 1, 0], 90.0)
    assert K.is_valid(body) and len(K.solids(body)) == 1
    assert K.volume(body) == pytest.approx(sum(i["area"] * i["c"][0] for i in sr.region_info) * math.pi / 2)


def test_profiles_that_overlap_are_not_counted_twice():
    """Two 10 × 10 squares, 5 of each over the other: the solid is what they cover, once."""
    squares = []
    for x in (0, 5):
        s = Sketch()
        _rect(s, x, 0, 10, 10)
        doc = Document()
        f = _sketch(doc, s)
        squares.append(doc.state.sketches[f["id"]].regions[0])
    assert K.volume(K.extrude(squares, np.array([0, 0, 1.0]), 2.0)) == pytest.approx(300)


# ---------------------------------------------------------------- 8: Move Face after Mirror

@pytest.mark.parametrize("x", [-60, 60])
@pytest.mark.parametrize("dist", [2.0, -2.0])
def test_move_face_on_either_end_of_a_mirrored_part(x, dist):
    doc = _block(60, 30, 8)
    pid = next(iter(doc.state.parts))
    _add(doc, "mirror", parts=[pid], plane={"kind": "std", "name": "Right"}, op="add")
    shape = doc.state.parts[pid].shape
    end = next(f for f in K.faces(shape) if abs(K.face_info(f)["c"][0] - x) < 1e-6)
    assert np.allclose(K.outward_normal(end), [math.copysign(1, x), 0, 0])
    _add(doc, "move_face", faces=[F.make_ref(pid, end, "face", shape)], distance=dist)
    assert _parts(doc) == [28800 + 240 * dist]
    lo, hi = K.bbox(doc.state.parts[pid].shape)
    assert (lo[0] if x < 0 else hi[0]) == pytest.approx(x + math.copysign(dist, x * dist), abs=1e-5)


def test_outward_normal_points_out_all_round():
    doc = _block(60, 30, 8)
    shape = next(iter(doc.state.parts.values())).shape
    for s in (shape, K.mirror(shape, K.std_plane("Right")), K.mirror(shape, K.std_plane("Top"))):
        mid = np.mean(K.bbox(s), axis=0)
        for f in K.faces(s):
            assert float(K.outward_normal(f) @ (np.array(K.face_info(f)["c"]) - mid)) > 0
