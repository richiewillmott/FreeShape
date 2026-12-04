"""Hole (#79, #80): holes at sketch points picked one by one from any sketches, each drilled into the material
(or flipped), your own counterbore / countersink sizes for ISO holes, and hex / square nut pockets."""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from freeshape import kernel as K  # noqa: E402
from freeshape import features as F  # noqa: E402
from freeshape.document import Document  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402


def _sketch(doc, plane, build):
    s = Sketch()
    build(s)
    s.solve()
    f = doc.make_feature("sketch")
    f["params"].update(plane=plane, sketch=s.to_dict())
    doc.add_feature(f)
    return f["id"]


def _plate(depth=10.0):
    """A 60 x 40 plate, `depth` thick, on Top (z 0 .. depth)."""
    doc = Document()

    def rect(s):
        p = [s.add_point(0, 0), s.add_point(60, 0), s.add_point(60, 40), s.add_point(0, 40)]
        for a, b in zip(p, p[1:] + p[:1]):
            s.add_line(a, b)
    sk = _sketch(doc, {"kind": "std", "name": "Top"}, rect)
    ex = doc.make_feature("extrude")
    ex["params"].update(regions=[F.region_ref(doc.state, sk, doc.state.sketches[sk].regions[0])], depth=depth,
                        op="new")
    doc.add_feature(ex)
    return doc, next(iter(doc.state.parts))


def _point_sketch(doc, pts, z=None):
    ids = {}

    def build(s):
        for x, y in pts:
            ids[(x, y)] = s.add_point(x, y)
            s.add_point_entity(ids[(x, y)])
    plane = {"kind": "std", "name": "Top"}
    if z is not None:
        pl = doc.make_feature("plane")
        pl["params"].update(type="offset", refs=[{"k": "plane", "ref": {"kind": "std", "name": "Top"}}], offset=z)
        doc.add_feature(pl)
        plane = {"kind": "plane", "fid": pl["id"]}
    fid = _sketch(doc, plane, build)
    sr = doc.state.sketches[fid]
    return fid, {k: F.sketch_point_ref(sr, fid, v) for k, v in ids.items()}


def _hole(doc, **params):
    h = doc.make_feature("hole")
    h["params"].update(params)
    doc.add_feature(h)
    return h


def test_new_hole_takes_no_sketch_by_itself():
    """#79: nothing is picked for a new hole — before, the latest sketch with points was used."""
    assert F.default_params("hole", None)["sketch"] is None
    doc, pid = _plate()
    h = _hole(doc, end="through")
    assert "Pick sketch points" in doc.errors.get(h["id"], "")


def test_points_from_two_sketches():
    doc, pid = _plate()
    v0 = K.volume(doc.state.parts[pid].shape)
    _a, refs_a = _point_sketch(doc, [(10, 10), (20, 10)])               # on the plate's bottom face
    _b, refs_b = _point_sketch(doc, [(40, 30), (50, 30)], z=10.0)       # on its top face
    pts = [refs_a[(10, 10)], refs_b[(40, 30)], refs_b[(50, 30)]]      # three of the four, from both sketches
    h = _hole(doc, points=pts, standard="custom", diameter=4.0, end="through")
    assert not doc.errors, doc.errors
    gone = v0 - K.volume(doc.state.parts[pid].shape)
    assert abs(gone - 3 * math.pi * 2.0 ** 2 * 10.0) < 1e-3              # three through holes, not four


def test_each_blind_hole_goes_into_the_material_and_can_be_flipped():
    doc, pid = _plate(10.0)
    v0 = K.volume(doc.state.parts[pid].shape)
    _a, low = _point_sketch(doc, [(10, 10)])                 # bottom face: drills up
    _b, high = _point_sketch(doc, [(40, 30)], z=10.0)        # top face: drills down
    _hole(doc, points=[low[(10, 10)], high[(40, 30)]], standard="custom", diameter=4.0, end="blind", depth=6.0,
          tip=False)
    assert not doc.errors, doc.errors
    gone = v0 - K.volume(doc.state.parts[pid].shape)
    assert abs(gone - 2 * math.pi * 4.0 * 6.0) < 1e-3
    # flipping the top one turns it away from the plate: it cuts nothing
    doc2, pid2 = _plate(10.0)
    _a, low = _point_sketch(doc2, [(10, 10)])
    _b, high = _point_sketch(doc2, [(40, 30)], z=10.0)
    _hole(doc2, points=[low[(10, 10)], high[(40, 30)]], flip_points=[high[(40, 30)]], standard="custom",
          diameter=4.0, end="blind", depth=6.0, tip=False)
    assert not doc2.errors, doc2.errors
    gone = v0 - K.volume(doc2.state.parts[pid2].shape)
    back = 4.0 * 0.02                     # (every hole starts a hair behind its point, for a clean cut)
    assert abs(gone - math.pi * 4.0 * (6.0 + back)) < 1e-2


def test_own_counterbore_size_and_countersink_angle():
    assert F.hole_dims({"standard": "clearance", "size": "M4", "style": "counterbore"})[1] == F.COUNTERBORE["M4"]
    got = F.hole_dims({"standard": "clearance", "size": "M4", "style": "counterbore", "own_dims": True,
                       "counterbore_dia": 12.0, "counterbore_depth": 5.0})
    assert got[0] == F.CLEARANCE["M4"][1] and got[1] == (12.0, 5.0)
    doc, pid = _plate(10.0)
    v0 = K.volume(doc.state.parts[pid].shape)
    _b, top = _point_sketch(doc, [(30, 20)], z=10.0)
    _hole(doc, points=[top[(30, 20)]], standard="custom", diameter=4.0, style="countersink", countersink_dia=10.0,
          countersink_angle=60.0, end="through")
    assert not doc.errors, doc.errors
    h = 3.0 / math.tan(math.radians(30))                          # 60°: deeper than a 90° one
    cone = math.pi * h / 3 * (5.0 ** 2 + 5.0 * 2.0 + 2.0 ** 2) - math.pi * 4.0 * h
    gone = v0 - K.volume(doc.state.parts[pid].shape)
    assert abs(gone - (math.pi * 4.0 * 10.0 + cone)) < 1e-2


def test_hex_nut_pocket_at_the_far_end_and_square_at_the_start():
    doc, pid = _plate(10.0)
    v0 = K.volume(doc.state.parts[pid].shape)
    _b, top = _point_sketch(doc, [(30, 20)], z=10.0)
    _hole(doc, points=[top[(30, 20)]], standard="clearance", size="M3", end="through", nut="hex", nut_from="end",
          nut_offset=0.0, nut_depth_mode="nut")
    assert not doc.errors, doc.errors
    w, t = F.HEX_NUT["M3"]
    hexa = math.sqrt(3) / 2 * w * w                              # area of a hexagon w across the flats
    hole = math.pi * (F.CLEARANCE["M3"][1] / 2) ** 2
    gone = v0 - K.volume(doc.state.parts[pid].shape)
    assert abs(gone - (hole * (10.0 - t) + hexa * t)) < 1e-3
    shape = doc.state.parts[pid].shape
    lo, hi = K.bbox(K.common(shape, K.cylinder((30, 20, -1), (0, 0, 1), w, 0.5 + 1)))   # pocket opens at z = 0
    assert lo[2] < 1e-6
    # a square nut 2 mm in from where the hole goes in, 3 mm deep, with clearance
    doc, pid = _plate(10.0)
    _b, top = _point_sketch(doc, [(30, 20)], z=10.0)
    _hole(doc, points=[top[(30, 20)]], standard="custom", diameter=3.0, end="through", nut="square",
          nut_width=6.0, nut_thickness=2.5, nut_clearance=0.25, nut_from="start", nut_offset=2.0,
          nut_depth_mode="blind", nut_depth=3.0)
    assert not doc.errors, doc.errors
    gone = v0 - K.volume(doc.state.parts[pid].shape)
    hole = math.pi * 1.5 ** 2
    assert abs(gone - (hole * (10.0 - 3.0) + 6.5 * 6.5 * 3.0)) < 1e-3
    # "out to that face": from the end, offset 2 → a pocket from the bottom face up to 2 + the nut's thickness
    doc, pid = _plate(10.0)
    _b, top = _point_sketch(doc, [(30, 20)], z=10.0)
    _hole(doc, points=[top[(30, 20)]], standard="custom", diameter=3.0, end="through", nut="square", nut_width=6.0,
          nut_thickness=2.5, nut_from="end", nut_offset=2.0, nut_depth_mode="through")
    assert not doc.errors, doc.errors
    gone = v0 - K.volume(doc.state.parts[pid].shape)
    assert abs(gone - (hole * (10.0 - 4.5) + 36.0 * 4.5)) < 1e-3


def test_old_hole_on_a_whole_sketch_still_works():
    doc, pid = _plate(10.0)
    v0 = K.volume(doc.state.parts[pid].shape)
    sk, _refs = _point_sketch(doc, [(10, 10), (50, 30)], z=10.0)
    _hole(doc, sketch=sk, standard="custom", diameter=4.0, end="through")
    assert not doc.errors, doc.errors
    assert abs(v0 - K.volume(doc.state.parts[pid].shape) - 2 * math.pi * 4.0 * 10.0) < 1e-3
