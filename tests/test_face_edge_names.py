"""Faces and edges keep their names through edits, as in Onshape. An Extrude names each side face after the
sketch curve it came from and its two caps start and end; an edge is named after the two faces it runs between.
A later feature that changes a face (a fillet trimming it, a cut through it) passes the name on. So a fillet or
chamfer stays on its edge however much the sketch or the extrude depth changes; before, those were found again by
position and size only, and a deeper extrude or a bigger hole gave "Missing edge reference"."""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np  # noqa: E402

from freeshape import features as F  # noqa: E402
from freeshape import kernel as K  # noqa: E402
from freeshape import naming as N  # noqa: E402
from freeshape.document import Document  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402

CORNER = 9 - math.pi * 9 / 4          # what a radius-3 fillet takes off a square corner, per unit length


def _rect(s, x=0, y=0, w=40, h=30):
    p = [s.add_point(x, y), s.add_point(x + w, y), s.add_point(x + w, y + h), s.add_point(x, y + h)]
    return [s.add_line(a, b) for a, b in zip(p, p[1:] + p[:1])]


def _block(build, depth=10.0, pick=None):
    doc = Document()
    s = Sketch()
    out = build(s)
    s.solve()
    f = doc.make_feature("sketch")
    f["params"]["sketch"] = s.to_dict()
    doc.add_feature(f)
    sr = doc.state.sketches[f["id"]]
    regions = pick(sr.regions) if pick else sr.regions
    e = doc.make_feature("extrude")
    e["params"].update(regions=[F.region_ref(doc.state, f["id"], r) for r in regions], depth=depth, op="new")
    doc.add_feature(e)
    assert not doc.errors, doc.errors
    return doc, f, e, out


def _outer(regions):
    return [max(regions, key=lambda r: K.face_info(r)["area"])]


def _edit_sketch(doc, f, change):
    f = next(x for x in doc.features if x["id"] == f["id"])
    s = Sketch.from_dict(f["params"]["sketch"])
    change(s)
    s.solve()
    doc.replace_feature(dict(f, params=dict(f["params"], sketch=s.to_dict())))


def _set(doc, feat, **kw):
    feat = next(x for x in doc.features if x["id"] == feat["id"])
    doc.replace_feature(dict(feat, params=dict(feat["params"], **kw)))


def _part(doc):
    (pid,) = doc.state.parts
    return pid, doc.state.parts[pid].shape


def _edge(doc, test):
    pid, sh = _part(doc)
    e = next(e for e in K.edges(sh) if test(K.edge_info(e)))
    return F.make_ref(pid, e, "edge", sh)


def _add(doc, typ, **params):
    g = doc.make_feature(typ)
    g["params"].update(params)
    doc.add_feature(g)
    assert not doc.errors, doc.errors
    return g


def _volume(doc):
    return sum(K.volume(p.shape) for p in doc.state.parts.values())


def _near(a, b, tol=1e-6):
    return np.linalg.norm(np.asarray(a, float) - np.asarray(b, float)) < tol


def _move_points(s, fn):
    for k, v in list(s.points.items()):
        if k != "origin":
            s.points[k] = list(fn(*v))


def test_extrude_names_sides_after_their_curves_and_the_caps():
    doc, f, e, lines = _block(_rect)
    pid, sh = _part(doc)
    names = sorted(N.face_name(sh, x) for x in K.faces(sh))
    sid = f["id"]
    assert names == sorted([f"{e['id']}|end", f"{e['id']}|start"] + [f"{e['id']}|{sid}.{i}" for i in lines])
    ref = _edge(doc, lambda i: i["type"] == 0 and _near(i["c"], [40, 30, 5]))
    assert ref["name"] == "&".join(sorted([f"{e['id']}|{sid}.{lines[1]}", f"{e['id']}|{sid}.{lines[2]}"]))


def test_deeper_extrude_keeps_the_fillet_on_its_vertical_edge():
    doc, f, e, _ = _block(_rect)
    _add(doc, "fillet", edges=[_edge(doc, lambda i: i["type"] == 0 and _near(i["c"], [40, 30, 5]))], radius=3.0)
    _set(doc, e, depth=40.0)
    assert not doc.errors, doc.errors
    assert abs(_volume(doc) - (1200 - CORNER) * 40) < 1e-3


def test_bigger_hole_keeps_its_chamfer():
    def build(s):
        _rect(s, w=60, h=40)
        return s.add_circle(s.add_point(30, 20), 4.0)
    doc, f, e, circle = _block(build, pick=_outer)
    _add(doc, "chamfer", edges=[_edge(doc, lambda i: i["type"] == 1 and abs(i["r"] - 4) < 1e-6
                                      and abs(i["c"][2] - 10) < 1e-6)], distance=1.0)

    def bigger(s):
        s.entities[circle]["r"] = 12.0
    _edit_sketch(doc, f, bigger)
    assert not doc.errors, doc.errors
    _pid, sh = _part(doc)
    cones = [x for x in K.faces(sh) if K.face_info(x)["type"] == 2]
    assert len(cones) == 1 and abs(K.face_info(cones[0])["c"][2] - 9.5) < 0.1


def test_reshaped_rectangle_keeps_the_fillet_on_its_top_edge():
    doc, f, e, _ = _block(_rect)
    _add(doc, "fillet", edges=[_edge(doc, lambda i: i["type"] == 0 and _near(i["c"], [40, 15, 10]))], radius=1.0)
    _edit_sketch(doc, f, lambda s: _move_points(s, lambda u, v: (10.0 if u == 40 else u, 80.0 if v == 30 else v)))
    assert not doc.errors, doc.errors
    assert abs(_volume(doc) - (800 * 10 - (1 - math.pi / 4) * 80)) < 1e-3


def test_a_notch_across_a_filleted_edge_keeps_both_pieces():
    doc, f, e, _ = _block(_rect)
    _add(doc, "fillet", edges=[_edge(doc, lambda i: i["type"] == 0 and _near(i["c"], [20, 0, 10]))], radius=1.0)
    _edit_sketch(doc, f, lambda s: s.add_circle(s.add_point(20, 0), 5.0))
    assert not doc.errors, doc.errors
    _pid, sh = _part(doc)
    rounds = [x for x in K.faces(sh) if K.face_info(x)["type"] == 1 and abs(K.face_info(x)["r"] - 1) < 1e-6]
    assert len(rounds) == 2


def test_names_pass_through_a_fillet_to_the_next_feature():
    """Fillet one vertical edge, then chamfer a top edge on a face the fillet trimmed: the extrude made deeper
    keeps both."""
    doc, f, e, _ = _block(_rect)
    _add(doc, "fillet", edges=[_edge(doc, lambda i: i["type"] == 0 and _near(i["c"], [40, 30, 5]))], radius=3.0)
    top = _edge(doc, lambda i: i["type"] == 0 and _near(i["c"], [40, 13.5, 10]))
    assert top.get("name"), top
    _add(doc, "chamfer", edges=[top], distance=1.0)
    v10 = _volume(doc)
    _set(doc, e, depth=40.0)
    assert not doc.errors, doc.errors
    assert abs(_volume(doc) - (v10 + (1200 - CORNER) * 30)) < 1e-3


def test_a_cut_names_its_walls_after_its_own_sketch():
    """A round cut's wall keeps its name in the block, so a chamfer on its rim follows a bigger cut circle."""
    doc, f, e, _ = _block(_rect)
    s2 = Sketch()
    c = s2.add_circle(s2.add_point(20, 15), 3.0)
    s2.solve()
    g = doc.make_feature("sketch")
    g["params"].update(plane={"kind": "std", "name": "Top"}, sketch=s2.to_dict())
    doc.add_feature(g)
    cut = doc.make_feature("extrude")
    cut["params"].update(regions=[F.region_ref(doc.state, g["id"], doc.state.sketches[g["id"]].regions[0])],
                         depth=10.0, op="remove", flip=False)
    doc.add_feature(cut)
    assert not doc.errors, doc.errors
    rim = _edge(doc, lambda i: i["type"] == 1 and abs(i["c"][2]) < 1e-6)
    assert rim.get("name") and f"{cut['id']}|{g['id']}.{c}" in rim["name"]
    _add(doc, "chamfer", edges=[rim], distance=0.5)

    def bigger(s):
        s.entities[c]["r"] = 9.0
    _edit_sketch(doc, g, bigger)
    assert not doc.errors, doc.errors
    _pid, sh = _part(doc)
    cones = [K.face_info(x) for x in K.faces(sh) if K.face_info(x)["type"] == 2]
    assert len(cones) == 1 and abs(cones[0]["c"][2]) < 0.5


def test_a_moved_part_keeps_its_names():
    doc, f, e, _ = _block(_rect)
    pid, sh = _part(doc)
    before = sorted(N.face_name(sh, x) for x in K.faces(sh))
    _add(doc, "move", parts=[pid], type="xyz", dx=100.0)
    pid, sh = _part(doc)
    assert sorted(N.face_name(sh, x) or "" for x in K.faces(sh)) == before


def test_a_reference_without_a_name_is_found_by_position():
    doc, f, e, _ = _block(_rect)
    ref = _edge(doc, lambda i: i["type"] == 0 and _near(i["c"], [40, 15, 10]))
    ref.pop("name")
    _add(doc, "fillet", edges=[ref], radius=1.0)
    assert abs(_volume(doc) - (12000 - (1 - math.pi / 4) * 30)) < 1e-3


def test_a_revolve_names_its_faces_and_keeps_a_fillet_on_the_rim():
    """A rectangle beside the Y axis turned a full turn: every face (both cylinders and both end rings) is named
    after its line, so the fillet on the outer top rim stays there when the rectangle grows."""
    doc = Document()
    s = Sketch()
    _rect(s, 5, 0, 10, 20)
    s.solve()
    f = doc.make_feature("sketch")
    f["params"]["sketch"] = s.to_dict()
    doc.add_feature(f)
    r = doc.make_feature("revolve")
    r["params"].update(regions=[F.region_ref(doc.state, f["id"], doc.state.sketches[f["id"]].regions[0])],
                       axis={"kind": "std", "name": "Y"}, op="new")
    doc.add_feature(r)
    assert not doc.errors, doc.errors
    pid, sh = _part(doc)
    assert all(N.face_name(sh, x) for x in K.faces(sh))
    rim = _edge(doc, lambda i: i["type"] == 1 and abs(i["r"] - 15) < 1e-6 and abs(i["center"][1] - 20) < 1e-6)
    assert rim.get("name")
    _add(doc, "fillet", edges=[rim], radius=1.0)
    _edit_sketch(doc, f, lambda s: _move_points(s, lambda u, v: (25.0 if u == 15 else u, 40.0 if v == 20 else v)))
    assert not doc.errors, doc.errors
    _pid, sh = _part(doc)
    tori = [K.face_info(x)["c"] for x in K.faces(sh) if K.face_info(x)["type"] == 4]
    assert len(tori) == 1 and tori[0][1] > 38
