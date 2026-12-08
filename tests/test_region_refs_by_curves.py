"""A sketch region picked for a feature is found again by the sketch curves around its outside (their ids survive
edits), so drawing holes in it afterwards — or resizing it — keeps the feature on the same region, as in Onshape.
Before, regions were found by position and size only: a big hole or two made the Extrude take a hole's disc, or
fail with "Missing sketch region"."""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402

from freeshape import features as F  # noqa: E402
from freeshape import kernel as K  # noqa: E402
from freeshape.document import Document  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402


def _rect(s, x, y, w, h):
    p = [s.add_point(x, y), s.add_point(x + w, y), s.add_point(x + w, y + h), s.add_point(x, y + h)]
    return [s.add_line(a, b) for a, b in zip(p, p[1:] + p[:1])]


def _doc(build, pick=lambda regions: regions):
    """A sketch and an Extrude (10 deep) of the regions `pick` chooses."""
    doc = Document()
    s = Sketch()
    build(s)
    s.solve()
    f = doc.make_feature("sketch")
    f["params"]["sketch"] = s.to_dict()
    doc.add_feature(f)
    sr = doc.state.sketches[f["id"]]
    e = doc.make_feature("extrude")
    e["params"].update(regions=[F.region_ref(doc.state, f["id"], r) for r in pick(sr.regions)], depth=10.0, op="new")
    doc.add_feature(e)
    assert not doc.errors, doc.errors
    return doc, f, e


def _edit(doc, f, change):
    s = Sketch.from_dict(f["params"]["sketch"])
    change(s)
    s.solve()
    doc.replace_feature(dict(f, params=dict(f["params"], sketch=s.to_dict())))


def _volume(doc):
    return sum(K.volume(p.shape) for p in doc.state.parts.values())


HOLES = [
    ("big hole", lambda s: s.add_circle(s.add_point(20, 15), 12.0), 1200 - math.pi * 144),
    ("two holes", lambda s: [s.add_circle(s.add_point(x, 15), 4.0) for x in (10, 30)], 1200 - 2 * math.pi * 16),
    ("five holes", lambda s: [s.add_circle(s.add_point(x, 15), 2.0) for x in (5, 12, 20, 28, 35)],
     1200 - 5 * math.pi * 4),
    ("square hole", lambda s: _rect(s, 5, 5, 30, 20), 600),
]


@pytest.mark.parametrize("name,add,area", HOLES, ids=[h[0] for h in HOLES])
def test_holes_drawn_later_go_through_the_extrude(name, add, area):
    doc, f, e = _doc(lambda s: _rect(s, 0, 0, 40, 30))
    assert e["params"]["regions"][0]["outer"]                    # the four lines' ids
    _edit(doc, f, add)
    assert not doc.errors, doc.errors
    assert abs(_volume(doc) - area * 10) < 1e-3 * area * 10


def test_only_the_picked_rectangle_of_two():
    """Holes drawn in the other rectangle don't bring it into the Extrude, nor push this one out."""
    left = {}

    def build(s):
        left["ids"] = sorted(_rect(s, 0, 0, 20, 20))
        _rect(s, 50, 0, 20, 20)
    doc, f, e = _doc(build, pick=lambda regions: [min(regions, key=lambda r: K.face_info(r)["c"][0])])
    assert e["params"]["regions"][0]["outer"] == left["ids"]
    _edit(doc, f, lambda s: [s.add_circle(s.add_point(60, 10), r) for r in (8.0,)])
    _edit(doc, f, lambda s: s.add_circle(s.add_point(10, 10), 3.0))
    assert not doc.errors and abs(_volume(doc) - (400 - math.pi * 9) * 10) < 1e-2


def test_a_disc_becomes_a_ring_when_a_circle_is_drawn_inside():
    doc, f, e = _doc(lambda s: s.add_circle(s.add_point(0, 0), 10.0))
    _edit(doc, f, lambda s: s.add_circle(s.add_point(0, 0), 4.0))
    assert not doc.errors and abs(_volume(doc) - math.pi * (100 - 16) * 10) < 1e-2


def test_regions_sharing_a_boundary_still_go_by_position():
    """Two overlapping circles: the lens and both crescents run along the same two circles, so position picks."""
    def build(s):
        s.add_circle(s.add_point(0, 0), 10.0)
        s.add_circle(s.add_point(12, 0), 10.0)
    doc, f, e = _doc(build, pick=lambda regions: [min(regions, key=lambda r: K.face_info(r)["c"][0])])
    v0 = _volume(doc)
    lens = [i for i in doc.state.sketches[f["id"]].region_info if len(i["outer"]) == 2]
    assert len(lens) >= 2                                        # (crescents and lens alike)
    _edit(doc, f, lambda s: None)
    assert not doc.errors and abs(_volume(doc) - v0) < 1e-6


def test_a_reference_from_an_older_file_is_found_by_position():
    doc, f, e = _doc(lambda s: _rect(s, 0, 0, 40, 30))
    e2 = dict(e, params=dict(e["params"], regions=[{k: v for k, v in r.items() if k != "outer"}
                                                    for r in e["params"]["regions"]]))
    doc.replace_feature(e2)
    assert not doc.errors and abs(_volume(doc) - 12000) < 1e-6


def test_outer_ids_are_quick_on_a_big_sketch():
    import time
    s = Sketch()
    _rect(s, 0, 0, 400, 400)
    for i in range(20):
        for j in range(20):
            s.add_circle(s.add_point(10 + 20 * i, 10 + 20 * j), 4.0)
    pl = K.std_plane("Top")
    regions = K.sketch_regions(pl, s.curves())
    t = time.time()
    outs = F.region_outers(s, pl, regions)
    assert time.time() - t < 2.0
    assert sorted(o[0] for o in outs if len(o) == 1)[:1] and any(len(o) == 4 for o in outs)
    assert not any(o is None for o in outs)


def _holes(s):
    for x in (10, 30):
        s.add_circle(s.add_point(x, 15), 4.0)


def _fillet_corners(s):
    from freeshape import sketch_ops as OPS
    corners = [k for k, v in s.points.items() if k != "origin" and v in ([0.0, 0.0], [40.0, 0.0], [40.0, 30.0],
                                                                         [0.0, 30.0])]
    for q in corners:
        OPS.fillet_corner(s, q, 5.0)


OUTLINE = [
    ("notch and holes", lambda s: (s.add_circle(s.add_point(20, 0), 10.0), _holes(s)),
     1200 - math.pi * 50 - 2 * math.pi * 16),
    ("filleted corners and holes", lambda s: (_fillet_corners(s), _holes(s)),
     1200 - 4 * (25 - math.pi * 25 / 4) - 2 * math.pi * 16),
    ("square over a corner", lambda s: _rect(s, 35, 25, 10, 10), 1200 - 25),
]


@pytest.mark.parametrize("name,change,area", OUTLINE, ids=[c[0] for c in OUTLINE])
def test_outline_changed_the_region_still_runs_along_its_old_curves(name, change, area):
    """Before, a notch or filleted corners together with new holes lost the region or took a hole's disc."""
    doc, f, e = _doc(lambda s: _rect(s, 0, 0, 40, 30))
    _edit(doc, f, change)
    assert not doc.errors, doc.errors
    assert abs(_volume(doc) - area * 10) < 1e-3 * area * 10


def _line(s, a, b):
    return s.add_line(s.add_point(*a), s.add_point(*b))


SPLITS = [
    ("one line across", lambda s: _line(s, (20, -5), (20, 35)), 1200),
    ("two lines across", lambda s: [_line(s, (x, 0), (x, 30)) for x in (10, 25)], 1200),
    ("diagonal", lambda s: _line(s, (-5, -5), (45, 35)), 1200),
    ("line across and two holes", lambda s: (_line(s, (20, -5), (20, 35)),
                                             [s.add_circle(s.add_point(x, 15), 4.0) for x in (8, 32)]),
     1200 - 2 * math.pi * 16),
]


@pytest.mark.parametrize("name,change,area", SPLITS, ids=[c[0] for c in SPLITS])
def test_a_line_drawn_across_keeps_the_whole_region(name, change, area):
    """The pieces a line cuts the region into are all kept, joined back into one face: still one part, with no
    seam where the line runs."""
    doc, f, e = _doc(lambda s: _rect(s, 0, 0, 40, 30))
    _edit(doc, f, change)
    assert not doc.errors, doc.errors
    assert abs(_volume(doc) - area * 10) < 1e-3 * area * 10
    (part,) = doc.state.parts.values()
    tops = [x for x in K.faces(part.shape) if abs(K.face_info(x)["c"][2] - 10.0) < 1e-6]
    assert len(tops) == 1


def test_a_neighbour_sharing_an_edge_stays_out_of_a_split():
    def neighbour(s):
        pts = {tuple(v): k for k, v in s.points.items()}
        a, b = pts[(40.0, 0.0)], pts[(40.0, 30.0)]
        c, d = s.add_point(70, 0), s.add_point(70, 30)
        s.add_line(a, c), s.add_line(c, d), s.add_line(d, b)
        _line(s, (20, -5), (20, 35))
    doc, f, e = _doc(lambda s: _rect(s, 0, 0, 40, 30))
    _edit(doc, f, neighbour)
    assert not doc.errors and abs(_volume(doc) - 12000) < 1e-3


def test_picking_one_half_after_the_split_keeps_just_that_half():
    doc, f, e = _doc(lambda s: (_rect(s, 0, 0, 40, 30), _line(s, (20, 0), (20, 30))),
                     pick=lambda regions: [min(regions, key=lambda r: K.face_info(r)["c"][0])])
    _edit(doc, f, lambda s: s.add_circle(s.add_point(10, 15), 3.0))
    assert not doc.errors and abs(_volume(doc) - (600 - math.pi * 9) * 10) < 1e-2
