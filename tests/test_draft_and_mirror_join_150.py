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
