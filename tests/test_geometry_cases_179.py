"""#179: cases from Tanops' second list. Up to next / part half covered (1), a pocket patterned with the boss in it (2),
Move face right through a part (4), a fillet on inside and outside corners at once (5), and
depths and angles too small to make anything (11)."""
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

COVERS = "covers only part of the profile"


def _rect(x, y, w, h):
    def draw(s):
        p = [s.add_point(x, y), s.add_point(x + w, y), s.add_point(x + w, y + h), s.add_point(x, y + h)]
        for a, b in zip(p, p[1:] + p[:1]):
            s.add_line(a, b)
    return draw


def _circle(x, y, r):
    return lambda s: s.add_circle(s.add_point(x, y), r)


def _add(doc, typ, **params):
    f = doc.make_feature(typ)
    f["params"].update(params)
    doc.add_feature(f)
    return f


def _sketch(doc, *draw, z=0.0):
    s = Sketch()
    for d in draw:
        d(s)
    s.solve()
    f = doc.make_feature("sketch")
    f["params"]["sketch"] = s.to_dict()
    if z:
        pl = _add(doc, "plane", type="offset", offset=z)
        f["params"]["plane"] = {"kind": "plane", "fid": pl["id"]}
    doc.add_feature(f)
    return f


def _regions(doc, f):
    return [F.region_ref(doc.state, f["id"], r) for r in doc.state.sketches[f["id"]].regions]


def _extrude(doc, draw, z=0.0, **params):
    return _add(doc, "extrude", regions=_regions(doc, _sketch(doc, draw, z=z)), **params)


def _refs(doc, kind, test):
    pid, part = next(iter(doc.state.parts.items()))
    subs, info = (K.faces, K.face_info) if kind == "face" else (K.edges, K.edge_info)
    return [F.make_ref(pid, x, kind, part.shape) for x in subs(part.shape) if test(info(x)["c"])]


def _volumes(doc):
    assert not doc.errors, doc.errors
    assert all(K.is_valid(p.shape) for p in doc.state.parts.values())
    return [round(K.volume(p.shape), 2) for p in doc.state.parts.values()]


# ---------------------------------------------------------------- 1: the next part covers only some of the profile

def _under_a_plate(plate_from, end, **params):
    """A Ø10 circle at x = 20 on a base, and a plate 20 mm above that starts at x = plate_from."""
    doc = Document()
    _extrude(doc, _rect(0, 0, 40, 30), depth=10.0, op="new")
    _extrude(doc, _rect(plate_from, 0, 60, 30), z=30.0, depth=5.0, op="new")
    if end == "up_to_part":
        params["up_to"] = {"kind": "part", "id": list(doc.state.parts)[1]}
    f = _extrude(doc, _circle(20, 15, 5), z=10.0, op="new", end=end, **params)
    return doc, f


@pytest.mark.parametrize("end", ["up_to_next", "up_to_part"])
@pytest.mark.parametrize("plate_from", [15.1, 20, 24.9])
def test_up_to_a_part_that_covers_some_of_the_profile_is_an_error(plate_from, end):
    doc, f = _under_a_plate(plate_from, end)
    assert COVERS in doc.errors.get(f["id"], "")
    assert len(doc.state.parts) == 2


@pytest.mark.parametrize("end", ["up_to_next", "up_to_part"])
def test_up_to_a_part_that_covers_it_all_still_stops_there(end):
    doc, _f = _under_a_plate(10, end)
    assert _volumes(doc)[2] == round(math.pi * 25 * 20, 2)
    doc, _f = _under_a_plate(10, end, offset=5.0)
    assert _volumes(doc)[2] == round(math.pi * 25 * 15, 2)


@pytest.mark.parametrize("plate_from, ok", [(10, True), (20, False)])
def test_a_surface_goes_up_to_a_part_only_if_that_stops_all_of_it(plate_from, ok):
    doc = Document()
    _extrude(doc, _rect(plate_from, 0, 60, 30), z=30.0, depth=5.0, op="new")
    s = _sketch(doc, _circle(20, 15, 5))
    wire = K.edges(doc.state.sketches[s["id"]].regions[0])[0]
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeWire
    wire = BRepBuilderAPI_MakeWire(wire).Wire()
    p = {"end": "up_to_next"}
    if ok:
        lo, hi = K.bbox(F._sweep_up_to(doc.state, p, wire, "extrude", [0, 0, 1]))
        assert hi[2] == pytest.approx(30, abs=1e-3)
    else:
        with pytest.raises(K.KernelError, match=COVERS):
            F._sweep_up_to(doc.state, p, wire, "extrude", [0, 0, 1])


@pytest.mark.parametrize("block_from, ok", [(0, True), (15, False)])
def test_a_revolve_goes_up_to_a_part_only_if_that_stops_all_of_it(block_from, ok):
    """A square from x = 10 to 20 turned about Z meets a block standing on the YZ plane."""
    doc = Document()
    _extrude(doc, _rect(-10, block_from, 10, 40), depth=30.0, op="new")
    face = K.faces(K.extrude([_square()], np.array([0, 1.0, 0]), 1.0))
    face = min(face, key=lambda q: K.face_info(q)["c"][1])                     # (the square itself, at y = 0)
    go = lambda: F._sweep_up_to(doc.state, {"end": "up_to_next"}, face, "revolve", ([0, 0, 0], [0, 0, 1]))
    if ok:
        assert K.volume(go()) == pytest.approx(100 * 15 * math.pi / 2, rel=1e-6)            # a quarter turn
    else:
        with pytest.raises(K.KernelError, match=COVERS):
            go()


def _square():
    from freeshape import api as fs
    box = fs.box(10, 1, 10, at=(10, 0, 5))
    return min(K.faces(box), key=lambda q: K.face_info(q)["c"][1])


# ---------------------------------------------------------------- 2: a pocket and the boss in it, repeated

@pytest.mark.parametrize("boss_first", [False, True])
@pytest.mark.parametrize("how", ["linear_pattern", "mirror", "circular_pattern"])
def test_a_pocket_is_repeated_with_the_boss_in_it(how, boss_first):
    doc = Document()
    _extrude(doc, _rect(-50, -15, 100, 30), depth=10.0, op="new")
    pocket = _extrude(doc, _rect(-45, -5, 10, 10), z=5.0, depth=5.0, op="remove")
    boss = _extrude(doc, _circle(-40, 0, 2), z=5.0, depth=5.0, op="add")
    ids = [boss["id"], pocket["id"]] if boss_first else [pocket["id"], boss["id"]]
    one = 500 - 20 * math.pi
    assert _volumes(doc) == [round(30000 - one, 2)]
    params, n = {"linear_pattern": (dict(count=3, spacing=30.0), 3),
                 "mirror": (dict(plane={"kind": "std", "name": "Right"}), 2),
                 "circular_pattern": (dict(count=2), 2)}[how]
    _add(doc, how, type="features", features=ids, **params)
    assert _volumes(doc) == [round(30000 - n * one, 2)]


# ---------------------------------------------------------------- 4: Move face right through the part

@pytest.mark.parametrize("dist", [-10.0, -12.0])
def test_move_face_through_the_part_is_an_error_and_leaves_it_alone(dist):
    doc = Document()
    _extrude(doc, _rect(0, 0, 40, 30), depth=10.0, op="new")
    top = _refs(doc, "face", lambda c: abs(c[2] - 10) < 1e-6)
    f = _add(doc, "move_face", faces=top, distance=dist)
    assert "leaves nothing" in doc.errors.get(f["id"], "")
    assert [round(K.volume(p.shape), 2) for p in doc.state.parts.values()] == [12000.0]


def test_move_face_most_of_the_way_still_works():
    doc = Document()
    _extrude(doc, _rect(0, 0, 40, 30), depth=10.0, op="new")
    _add(doc, "move_face", faces=_refs(doc, "face", lambda c: abs(c[2] - 10) < 1e-6), distance=-9.0)
    assert _volumes(doc) == [1200.0]


# ---------------------------------------------------------------- 5: as many inside corners as outside ones

@pytest.mark.parametrize("r", [0.3, 1.0, 2.0])
def test_a_fillet_on_as_many_inside_as_outside_corners(r):
    doc = Document()
    _extrude(doc, _rect(0, 0, 60, 40), depth=10.0, op="new")
    _extrude(doc, _rect(20, 10, 20, 20), depth=10.0, op="remove")
    edges = _refs(doc, "edge", lambda c: abs(c[2] - 5) < 1e-6)
    assert len(edges) == 8
    _add(doc, "fillet", edges=edges, radius=r)
    assert _volumes(doc) == [20000.0]                                   # what the outside loses, the inside gains
    shape = next(iter(doc.state.parts.values())).shape
    rounds = [K.face_info(q)["r"] for q in K.faces(shape) if "r" in K.face_info(q)]
    assert rounds == pytest.approx([r] * 8)


# ---------------------------------------------------------------- 11: too small to make anything

def test_a_depth_or_angle_of_almost_nothing_says_so_plainly():
    doc = Document()
    refs = _regions(doc, _sketch(doc, _rect(5, 0, 10, 10)))
    a = _add(doc, "extrude", regions=refs, depth=1e-7, op="new")
    b = _add(doc, "revolve", regions=refs, axis={"kind": "std", "name": "Y"}, end="angle", angle=0.0, op="new")
    assert "too small" in doc.errors[a["id"]]
    assert "more than 0" in doc.errors[b["id"]]
