"""#150 cases 4–7: a Draft next to fillets / chamfers, and a part joined to its mirror image, gave broken or wrong
solids without a word. Now a draft is repaired when that works and is checked against what a draft of that angle can
do — otherwise it's an error, and the part is left as it was; and a join with a broken face at the seam is
repaired."""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np  # noqa: E402
import pytest  # noqa: E402

from freeshape import api as fs, kernel as K  # noqa: E402


def _edges(shape, test):
    return [e for e in K.edges(shape) if test(np.asarray(K.edge_info(e)["c"], float))]


def _face(shape, c, n):
    return next(f for f in K.faces(shape) if "n" in K.face_info(f)
                and np.allclose(K.face_info(f)["c"], c, atol=1e-6) and abs(np.dot(K.face_info(f)["n"], n)) > 0.999)


def test_case_5_draft_next_to_a_chamfer_is_a_good_solid():
    box = fs.box(40, 30, 8)
    top = _edges(box, lambda c: abs(c[2] - 8) < 1e-6)
    ch = K.chamfer(box, top, 0.5)
    front = next(f for f in K.faces(ch) if "n" in K.face_info(f) and abs(K.face_info(f)["n"][1]) > 0.999
                 and K.face_info(f)["c"][1] < 1e-6)
    out = K.draft(ch, [front], [0, 0, 1], 1.0, K.std_plane("Top"))
    assert K.is_valid(out) and len(K.solids(out)) == 1
    # leaning in by 1°: 0.122 in at z = 7, nothing at z = 0
    assert not K.material_at(out, [20, 0.10, 7.0]) and K.material_at(out, [20, 0.15, 7.0])


def _rounded(dx, dy):
    b = fs.box(dx, dy, 8)
    return K.fillet(b, _edges(b, lambda c: abs(c[2] - 4) < 1e-6), 0.5)


def test_case_4_a_draft_that_goes_wrong_beside_mirrored_fillets_is_an_error_not_a_wrong_solid():
    part = _rounded(30, 30)
    whole = K.fuse(part, K.mirror(part, K.std_plane("Front")))
    front = next(f for f in K.faces(whole) if "n" in K.face_info(f) and abs(K.face_info(f)["n"][1]) > 0.999
                 and abs(K.face_info(f)["c"][1] + 30) < 1e-6)
    v0 = K.volume(whole)
    try:
        out = K.draft(whole, [front], [0, 0, 1], 3.0, K.std_plane("Top"))
    except K.KernelError as e:
        assert "draft" in str(e).lower()
        assert K.is_valid(whole) and K.volume(whole) == pytest.approx(v0)      # the part as it was, untouched
        return
    # (if OpenCascade gets it right one day: it must be a sensible draft)
    assert K.is_valid(out) and abs(K.volume(out) - v0) <= 232 * 8 * math.tan(math.radians(3)) * 1.25


def test_case_6_draft_beside_mirrored_fillets_leaves_the_part_alone_when_it_fails():
    part = _rounded(60, 30)
    whole = K.fuse(part, K.mirror(part, K.std_plane("Right")))
    v0 = K.volume(whole)
    front = next(f for f in K.faces(whole) if "n" in K.face_info(f) and abs(K.face_info(f)["n"][1]) > 0.999
                 and abs(K.face_info(f)["c"][1]) < 1e-6)
    try:
        out = K.draft(whole, [front], [0, 0, 1], 3.0, K.std_plane("Top"))
        assert K.is_valid(out)
        lo, _hi = K.bbox(out)
        assert lo[2] > -1e-6                                                  # (not reaching 19 mm below it)
    except K.KernelError:
        pass
    assert K.is_valid(whole) and K.volume(whole) == pytest.approx(v0)


def test_case_7_a_part_joined_to_its_mirror_image_is_a_good_solid():
    b = fs.box(60, 30, 20)
    side = next(f for f in K.faces(b) if "n" in K.face_info(f) and abs(K.face_info(f)["n"][1]) > 0.999
                and K.face_info(f)["c"][1] < 1e-6)
    drafted = K.draft(b, [side], [0, 0, 1], 1.0, K.std_plane("Top"))
    joined = K.fuse(drafted, K.mirror(drafted, K.std_plane("Right")))
    assert K.is_valid(joined) and len(K.solids(joined)) == 1
    assert K.volume(joined) == pytest.approx(2 * K.volume(drafted), rel=1e-6)


# ---- case 9: a fillet on smooth joins (where an earlier round meets a flat face) did nothing and said it worked

def _doc_box_rounded():
    from freeshape import features as F
    from freeshape.document import Document
    from freeshape.sketch import Sketch
    doc = Document()
    s = Sketch()
    p = [s.add_point(0, 0), s.add_point(60, 0), s.add_point(60, 20), s.add_point(0, 20)]
    for a, b in zip(p, p[1:] + p[:1]):
        s.add_line(a, b)
    s.solve()
    sk = doc.make_feature("sketch")
    sk["params"]["sketch"] = s.to_dict()
    doc.add_feature(sk)
    sr = doc.state.sketches[sk["id"]]
    ex = doc.make_feature("extrude")
    ex["params"].update(regions=[F.region_ref(sr, sk["id"], sr.regions[0])], depth=10, op="new")
    doc.add_feature(ex)
    pid, shape = next(iter((k, q.shape) for k, q in doc.state.parts.items()))
    vert = _edges(shape, lambda c: abs(c[2] - 5) < 1e-6)
    fi = doc.make_feature("fillet")
    fi["params"].update(edges=[F.make_ref(pid, e, "edge", shape) for e in vert], radius=0.5)
    doc.add_feature(fi)
    assert not doc.errors
    return doc


def _smooth_and_sharp(doc):
    from freeshape import features as F
    pid, shape = next(iter((k, q.shape) for k, q in doc.state.parts.items()))
    flags = K.smooth_edges(shape, K.edges(shape))
    smooth = [e for e, sm in zip(K.edges(shape), flags) if sm and abs(K.edge_info(e)["c"][2] - 5) < 1e-6]
    sharp = _edges(shape, lambda c: np.allclose(c, [30, 0, 10], atol=1e-6))
    return pid, shape, smooth, sharp, F


def test_case_9_a_fillet_on_only_smooth_joins_is_an_error():
    doc = _doc_box_rounded()
    pid, shape, smooth, _sharp, F = _smooth_and_sharp(doc)
    assert len(smooth) == 8                                    # either side of each of the four R0.5 rounds
    fi = doc.make_feature("fillet")
    fi["params"].update(edges=[F.make_ref(pid, e, "edge", shape) for e in smooth], radius=2.0)
    doc.add_feature(fi)
    assert "smooth joins" in doc.errors.get(fi["id"], "")


def test_case_9_with_a_sharp_edge_too_it_rounds_that_and_says_what_it_left_out():
    doc = _doc_box_rounded()
    pid, shape, smooth, sharp, F = _smooth_and_sharp(doc)
    v0 = K.volume(shape)
    fi = doc.make_feature("fillet")
    fi["params"].update(edges=[F.make_ref(pid, e, "edge", shape) for e in smooth[:2] + sharp], radius=2.0)
    doc.add_feature(fi)
    assert fi["id"] not in doc.errors and "2 of the 3" in doc.warnings.get(fi["id"], "")
    assert K.volume(next(iter(doc.state.parts.values())).shape) < v0


# ---- case 11: a shell thicker than the part's corner rounds failed ("Shell failed")

def test_case_11_a_shell_thicker_than_the_corner_rounds_gets_sharp_inside_corners():
    b = fs.box(60, 30, 8)
    rounded = K.fillet(b, _edges(b, lambda c: abs(c[2] - 4) < 1e-6), 2.0)
    top = max(K.faces(rounded), key=lambda f: K.face_info(f)["c"][2])
    tray = K.shell(rounded, [top], 2.15)
    assert K.is_valid(tray) and len(K.solids(tray)) == 1
    cavity = (60 - 4.3) * (30 - 4.3) * (8 - 2.15)                # sharp inside corners
    assert K.volume(tray) == pytest.approx(K.volume(rounded) - cavity, rel=1e-6)
    assert not K.material_at(tray, [30, 15, 4]) and K.material_at(tray, [30, 1, 4]) and K.material_at(tray, [30, 15, 1])
