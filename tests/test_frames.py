"""Frame: profile library, path selection, placement, corner types and end limits."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import math

import numpy as np
import pytest

from freeshape import features as F, frames as FR, kernel as K, profile_library as PL, units as U
from freeshape.document import Document

from frame_helpers import (add_box, add_frame, add_sketch, bbox, curve, edge_ref, face_towards, frame_parts,
                           new_doc, polyline, SHARP_AREA, SHARP_TUBE, sketch_vertex, union_volume, volumes)

def name(label, length):
    """A member's automatic name: profile and cut length (in the document's unit)."""
    return f"{label} - {U.length(length, 1)}"


Z_AXIS = ["axis", {"kind": "std", "name": "Z"}]
RECT = [(0, 0), (400, 0), (400, 300), (0, 300)]       # closed rectangular path: edges 400, 300, 400, 300


def rect_frame(doc, **params):
    fid, (lines, _pts) = add_sketch(doc, polyline(RECT, closed=True))
    return add_frame(doc, [curve(fid, l) for l in lines], **{**SHARP_TUBE, **params})


# ------------------------------------------------------------------------------------------- loading, library
def test_frame_is_a_core_feature():
    assert F.FEATURE_LABELS["frame"] == "Frame" and F.RUNNERS["frame"] is FR.run_frame
    defaults = F.default_params("frame")
    for key in ("source", "family", "path", "align", "lock", "merge", "angle", "ref", "mirror", "corner", "flip",
                "overrides", "limit", "limit_start", "limit_end"):
        assert key in defaults
    assert {"c_w", "c_h", "c_t", "c_tf", "c_lip", "c_r"} <= F.EXTRA_NUMERIC["frame"] and "angle" in F.NUMERIC_KEYS
    for ftype in ("frame_trim", "gusset", "end_cap", "tag_profile", "cut_list"):
        assert ftype in F.RUNNERS and ftype in F.FEATURE_LABELS and F.default_params(ftype)


# Section areas (mm²), values from the manufacturers' tables
@pytest.mark.parametrize("family, size, area", [
    ("shs", "40x40x3", 421), ("rhs", "60x40x3", 541), ("chs", "48.3x3.2", 453), ("angle", "40x40x4", 308),
    ("upn", "100", 1350), ("ipe", "100", 1032), ("ipe", "200", 2848), ("hea", "100", 2124), ("heb", "200", 7808),
    ("flat", "40x5", 200), ("square", "20", 400), ("round", "20", 314.16),
    ("hem", "100", 5324), ("hem", "300", 30310), ("upe", "100", 1250), ("upe", "200", 2900),
    ("angle_unequal", "100x65x7", 1120), ("angle_unequal", "150x100x10", 2420),
    ("ipn", "80", 758), ("ipn", "200", 3340), ("ipn", "300", 6900),
    ("t_section", "30", 225.6), ("t_section", "50", 565.4), ("t_section", "140", 3985),
    ("ipe", "600", 15599), ("hea", "400", 15900), ("heb", "400", 19800), ("hem", "280", 24020),
    ("upn", "300", 5880), ("upe", "300", 5660),
    ("ipea", "80", 638), ("ipea", "300", 4653), ("ipea", "600", 13700),
    ("ipeo", "180", 2710), ("ipeo", "300", 6283), ("ipeo", "600", 19680),
    ("heaa", "100", 1560), ("heaa", "200", 4413), ("heaa", "400", 11770),
    ("uap", "80", 1068), ("uap", "150", 2284), ("uap", "300", 5856),
])
def test_library_profiles_match_the_standard_section_areas(family, size, area):
    faces = FR.entry_faces(PL.entry(family, size))
    assert sum(K.face_info(f)["area"] for f in faces) == pytest.approx(area, rel=0.02)


# Cold-formed sections are a strip of one thickness: its straight runs, and quarter bends at their middle radius
@pytest.mark.parametrize("family, size, straight, bends", [
    ("cold_u", "100x50x3", (100 - 12) + 2 * (50 - 6), 2),
    ("cold_c", "100x50x15x2", (100 - 8) + 2 * (50 - 8) + 2 * (15 - 4), 4),
    ("cold_z", "100x50x15x2", (100 - 8) + 2 * (50 - 8) + 2 * (15 - 4), 4),
    ("cold_omega", "50x40x20x2", (50 - 8) + 2 * (40 - 8) + 2 * (20 - 2), 4),
])
def test_cold_formed_sections_are_a_bent_strip(family, size, straight, bends):
    entry = PL.entry(family, size)
    t, r = entry["dims"]["t"], entry["dims"]["r"]
    faces = FR.entry_faces(entry)
    area = t * (straight + bends * math.pi / 2 * (r + t / 2))
    assert len(faces) == 1 and K.face_info(faces[0])["area"] == pytest.approx(area, rel=1e-6)
    with pytest.raises(Exception, match="bends and thickness don't fit"):       # (lips that would meet)
        FR.entry_faces(PL.custom_entry("cold_c", dict(c_w=60, c_h=30, c_t=2.5, c_lip=18, c_r=3)))


def test_every_library_size_builds():
    for fam in PL.families().values():
        assert fam["default"] in fam["sizes"]
        for size in fam["sizes"]:
            faces = FR.entry_faces(PL.entry(fam["id"], size))
            assert len(faces) == 1 and K.face_info(faces[0])["area"] > 0


# The sections as they were when code built them: what the library's sketches must still give (mm²)
@pytest.mark.parametrize("family, size, area", [
    ("shs", "40x40x3", 420.823002), ("shs", "100x100x8", 2724.247719), ("rhs", "60x40x3", 540.823002),
    ("chs", "48.3x3.2", 453.394652), ("angle", "40x40x4", 310.015712), ("angle", "100x100x10", 1920.21545),
    ("upn", "100", 1348.172148), ("upn", "200", 3223.782386), ("ipe", "200", 2848.410658), ("heb", "200", 7808.12398),
])
def test_the_library_sketches_give_the_sections_they_always_did(family, size, area):
    faces = FR.entry_faces(PL.entry(family, size))
    assert sum(FR._area(f) for f in faces) == pytest.approx(area, abs=1e-5)


def test_a_parametric_section_is_its_sketch_solved_for_the_size():
    flat = PL.entry("flat", "40x5")
    sketch, regions = flat["sketch"], flat["regions"]
    assert FR._area(FR.sketch_faces(sketch, regions, dict(w=7, h=3))[0]) == pytest.approx(21)
    big = FR.sketch_faces(sketch, regions, dict(w=4000, h=0.5))               # far from the size it was drawn at
    assert FR._area(big[0]) == pytest.approx(2000) and np.allclose(bbox(big)[0], (-2000, -0.25, 0), atol=1e-9)
    assert FR.sketch_faces(sketch, regions, dict(w=7, h=3)) is FR.sketch_faces(sketch, regions, dict(w=7, h=3))
    # what it can't be made from says so
    with pytest.raises(Exception, match="uses #h, which the size doesn't give"):
        FR.sketch_faces(sketch, regions, dict(w=7))
    with pytest.raises(Exception, match="No thinner than this"):
        FR.sketch_faces(sketch, regions, dict(w=7, h=3), [["#h - 5", "No thinner than this"]])
    with pytest.raises(Exception, match="doesn't close into its section"):
        FR.sketch_faces(sketch, [["no such curve"]], dict(w=7, h=3))
    with pytest.raises(Exception, match="The profile's sizes must be more than 0"):
        FR.entry_faces(dict(flat, dims=dict(w=40, h=0)))
    with pytest.raises(Exception, match="Unknown profile shape: flat_bar"):
        FR.entry_faces(dict(flat, shape="flat_bar"))
    # radii of nothing, and more than fits: the corners are sharp, or as round as the tube allows
    shs = PL.entry("shs", "40x40x3")
    sharp = FR.entry_faces(dict(shs, dims=dict(a=40, t=4, r=0)))
    assert FR._area(sharp[0]) == pytest.approx(SHARP_AREA, rel=1e-9)
    assert [len(loop) for loop in FR.face_contours(sharp)[0]] == [5, 5]            # (a start and four lines each)
    assert FR._area(FR.entry_faces(dict(shs, dims=dict(a=40, t=4, r=-2)))[0]) == pytest.approx(SHARP_AREA, rel=1e-9)
    full = FR.entry_faces(dict(shs, dims=dict(a=40, t=4, r=500)))
    assert FR._area(full[0]) < 0.8 * SHARP_AREA


# ------------------------------------------------------------------------------------------- single member
def test_single_line_makes_one_named_member():
    doc = new_doc()
    fid, (lines, _) = add_sketch(doc, polyline([(0, 0), (500, 0)]))
    f, parts = add_frame(doc, [curve(fid, lines[0])])
    assert f["name"] == "Frame 1" and len(parts) == 1
    assert parts[0].name == name("SHS 40x40x3", 500)
    assert K.is_valid(parts[0].shape)
    assert K.volume(parts[0].shape) == pytest.approx(420.83 * 500, rel=1e-3)
    lo, hi = bbox(parts)
    assert lo == pytest.approx([0, -20, -20], abs=1e-6) and hi == pytest.approx([500, 20, 20], abs=1e-6)


def test_feature_fails_with_a_message_when_nothing_is_selected():
    _f, error = add_frame(new_doc(), [], expect_error=True)
    assert "Select the path" in error


def test_custom_size_and_bad_sizes():
    doc = new_doc()
    fid, (lines, _) = add_sketch(doc, polyline([(0, 0), (100, 0)]))
    _f, parts = add_frame(doc, [curve(fid, lines[0])], **SHARP_TUBE)
    assert parts[0].name == name("SHS 40x40x4", 100.0)
    assert K.volume(parts[0].shape) == pytest.approx(SHARP_AREA * 100, rel=1e-9)
    _f, error = add_frame(doc, [curve(fid, lines[0])], expect_error=True, **{**SHARP_TUBE, "c_t": 25.0})
    assert "wall thickness" in error


# ------------------------------------------------------------------------------------------- placement
def test_alignment_point_moves_the_profile_on_the_path():
    doc = new_doc()
    fid, (lines, _) = add_sketch(doc, polyline([(0, 0), (100, 0)]))
    path = [curve(fid, lines[0])]
    # X line on the Top plane: profile Y is world Z, profile X = Y × tangent = Z × X = world Y
    for align, y_range, z_range in (("origin", (-20, 20), (-20, 20)), ("bl", (0, 40), (0, 40)),
                                    ("tr", (-40, 0), (-40, 0)), ("tc", (-20, 20), (-40, 0)),
                                    ("ml", (0, 40), (-20, 20)), ("centroid", (-20, 20), (-20, 20))):
        _f, parts = add_frame(doc, path, align=align, **SHARP_TUBE)
        lo, hi = bbox(parts)
        assert (lo[1], hi[1]) == pytest.approx(y_range, abs=1e-6), align
        assert (lo[2], hi[2]) == pytest.approx(z_range, abs=1e-6), align


def test_alignment_offset_shifts_the_profile_in_its_own_axes():
    doc = new_doc()
    fid, (lines, _) = add_sketch(doc, polyline([(0, 0), (100, 0)]))
    path = [curve(fid, lines[0])]
    shift = dict(align_offset=True, align_dx=10.0, align_dy=-5.0)
    for params, y_range, z_range in (
            (shift, (-10, 30), (-25, 15)),                                    # profile X is world Y, its Y is world Z
            (dict(shift, align="bl"), (10, 50), (-5, 35)),                    # measured from the alignment point
            (dict(shift, align_offset=False), (-20, 20), (-20, 20)),          # ignored while the box is unchecked
            (dict(shift, mirror=True), (-10, 30), (-25, 15)),                 # mirrored section shifts the same way
            (dict(shift, align_dy=0.0, angle=90, ref=[Z_AXIS]), (-20, 20), (-10, 30))):  # angle turns shifted section
        _f, parts = add_frame(doc, path, **{**SHARP_TUBE, **params})
        lo, hi = bbox(parts)
        assert (lo[1], hi[1]) == pytest.approx(y_range, abs=1e-6), params
        assert (lo[2], hi[2]) == pytest.approx(z_range, abs=1e-6), params
        assert K.volume(parts[0].shape) == pytest.approx(SHARP_AREA * 100, rel=1e-9)


def test_alignment_at_a_corner_of_the_profile():
    doc = new_doc()
    fid, (lines, _) = add_sketch(doc, polyline([(0, 0), (100, 0)]))
    path = [curve(fid, lines[0])]
    options = FR.align_options(doc.state, {**FR.DEFAULTS["frame"], **SHARP_TUBE})
    assert options[:len(FR.ALIGNMENTS)] == list(FR.ALIGNMENTS)
    assert options[len(FR.ALIGNMENTS):] == [                                  # top to bottom, left to right
        ("corner:0", "Corner 1 (-20, 20)"), ("corner:1", "Corner 2 (20, 20)"),
        ("corner:2", "Corner 3 (-20, -20)"), ("corner:3", "Corner 4 (20, -20)")]
    # standard tube with rounded corners and round bar: no sharp corners
    assert FR.align_options(doc.state, dict(FR.DEFAULTS["frame"])) == list(FR.ALIGNMENTS)
    assert FR.align_options(doc.state, dict(FR.DEFAULTS["frame"], family="round")) == list(FR.ALIGNMENTS)
    for corner, box_point in (("corner:0", "tl"), ("corner:1", "tr"), ("corner:2", "bl"), ("corner:3", "br")):
        _f, a = add_frame(doc, path, align=corner, **SHARP_TUBE)
        _f, b = add_frame(doc, path, align=box_point, **SHARP_TUBE)
        assert np.allclose(bbox(a), bbox(b), atol=1e-6), corner
    # when mirrored the corner is mirrored too: the top left corner moves to the top right
    _f, a = add_frame(doc, path, align="corner:0", mirror=True, **SHARP_TUBE)
    _f, b = add_frame(doc, path, align="tr", **SHARP_TUBE)
    assert np.allclose(bbox(a), bbox(b), atol=1e-6)
    _f, error = add_frame(doc, path, expect_error=True, align="corner:9", **SHARP_TUBE)
    assert "no such corner" in error


def test_profile_corners_include_inside_corners_but_not_tangent_joins():
    doc = new_doc()
    # L section (from a sketch): six corners, including the inside corner (5, 5)
    outline = [(0, 0), (30, 0), (30, 5), (5, 5), (5, 20), (0, 20)]
    pid, _ = add_sketch(doc, polyline(outline, closed=True), plane="Front")
    fid, (lines, _) = add_sketch(doc, polyline([(0, 0), (100, 0)]))
    sr = doc.state.sketches[pid]
    params = dict(source="sketch", profile=[["region", F.region_ref(sr, pid, sr.regions[0])]])
    labels = [lab for v, lab in FR.align_options(doc.state, params) if v.startswith("corner:")]
    assert labels == ["Corner 1 (0, 20)", "Corner 2 (5, 20)", "Corner 3 (5, 5)", "Corner 4 (30, 5)",
                      "Corner 5 (0, 0)", "Corner 6 (30, 0)"]
    _f, parts = add_frame(doc, [curve(fid, lines[0])], align="corner:2", **params)       # inside corner on the path
    lo, hi = bbox(parts)
    assert (lo[1], hi[1], lo[2], hi[2]) == pytest.approx((-5, 25, -5, 15), abs=1e-6)
    # no corners are offered while no profile is selected
    assert FR.align_options(doc.state, dict(source="sketch", profile=[])) == list(FR.ALIGNMENTS)


def test_angle_turns_the_profile_about_the_path_from_the_reference():
    doc = new_doc()
    fid, (lines, _) = add_sketch(doc, polyline([(0, 0), (100, 0)]))
    # Z axis as reference: profile Y is still world Z (same as with no reference), the angle is measured from it
    _f, parts = add_frame(doc, [curve(fid, lines[0])], angle=45.0, ref=[Z_AXIS], **SHARP_TUBE)
    lo, hi = bbox(parts)
    half = 20 * math.sqrt(2)
    assert (lo[1], hi[1], lo[2], hi[2]) == pytest.approx((-half, half, -half, half), abs=1e-6)
    # a rectangular box turned 90° swaps its width and height
    kw = dict(family="rhs", size_rhs="60x40x3")
    _f, flat = add_frame(doc, [curve(fid, lines[0])], ref=[Z_AXIS], **kw)
    _f, tall = add_frame(doc, [curve(fid, lines[0])], angle=90.0, ref=[Z_AXIS], **kw)
    assert bbox(flat)[1][1:] == pytest.approx([30, 20], abs=1e-6)
    assert bbox(tall)[1][1:] == pytest.approx([20, 30], abs=1e-6)
    # plane reference: Y looks along Front's normal (world Y); the angle is measured from there
    front = [["plane", {"kind": "std", "name": "Front"}]]
    _f, turned = add_frame(doc, [curve(fid, lines[0])], angle=90.0, ref=front, **kw)
    assert bbox(turned)[1][1:] == pytest.approx([30, 20], abs=1e-6)


def test_angle_has_no_effect_without_a_reference():
    doc = new_doc()
    fid, (lines, _) = add_sketch(doc, polyline([(0, 0), (100, 0)]))
    kw = dict(family="rhs", size_rhs="60x40x3")
    _f, plain = add_frame(doc, [curve(fid, lines[0])], **kw)
    for angle in (30.0, 90.0, -45.0):
        _f, parts = add_frame(doc, [curve(fid, lines[0])], angle=angle, **kw)
        assert np.allclose(bbox(parts), bbox(plain), atol=1e-9), angle
    assert bbox(plain)[1][1:] == pytest.approx([30, 20], abs=1e-6)


def test_mirror_flips_the_profile_across_its_y_axis():
    doc = new_doc()
    fid, (lines, _) = add_sketch(doc, polyline([(0, 0), (100, 0)]))
    path = [curve(fid, lines[0])]
    kw = dict(family="angle", size_angle="40x40x4", align="bl")
    _f, a = add_frame(doc, path, **kw)
    _f, b = add_frame(doc, path, mirror=True, **kw)
    assert K.volume(a[0].shape) == pytest.approx(K.volume(b[0].shape), rel=1e-9)
    ca, cb = K.mass_props(a[0].shape)["centroid"], K.mass_props(b[0].shape)["centroid"]
    # mirroring: the alignment point (bottom left) stays on the path, the section moves to the other side in
    # profile X (world Y)
    assert bbox(a)[0][1] == pytest.approx(0, abs=1e-6) and bbox(b)[0][1] == pytest.approx(0, abs=1e-6)
    assert abs(ca[1] - cb[1]) > 5 and ca[2] == pytest.approx(cb[2], abs=1e-6)


def test_profile_y_axis_follows_the_plane_of_the_path():
    # 60x40 box: Y (40) looks along the normal of the path's plane
    for plane, normal_axis in (("Top", 2), ("Front", 1), ("Right", 0)):
        doc = new_doc()
        fid, (lines, _) = add_sketch(doc, polyline(RECT, closed=True), plane=plane)
        _f, parts = add_frame(doc, [curve(fid, l) for l in lines], family="rhs", size_rhs="60x40x3")
        lo, hi = bbox(parts)
        assert (lo[normal_axis], hi[normal_axis]) == pytest.approx((-20, 20), abs=1e-6), plane
        assert len(parts) == 4 and union_volume(parts) == pytest.approx(sum(volumes(parts)), rel=1e-6)


def test_angle_reference_sets_the_direction_of_the_profile_y_axis():
    doc = new_doc()
    fid, (lines, _) = add_sketch(doc, polyline([(0, 0), (100, 0)]))
    kw = dict(family="rhs", size_rhs="60x40x3")
    _f, parts = add_frame(doc, [curve(fid, lines[0])], ref=[["plane", {"kind": "std", "name": "Front"}]], **kw)
    assert bbox(parts)[1][1:] == pytest.approx([20, 30], abs=1e-6)        # Y is now Front's normal (world Y)
    _f, parts = add_frame(doc, [curve(fid, lines[0])], ref=[["axis", {"kind": "std", "name": "Z"}]], **kw)
    assert bbox(parts)[1][1:] == pytest.approx([30, 20], abs=1e-6)


def test_a_member_along_the_angle_reference_stands_as_its_neighbour_does():
    # the reference is the path's own first line: that member can't face it, so it takes the reference from the
    # member round the corner, turned with the path — both stand the same way to the path's plane
    doc = new_doc()
    fid, (lines, _) = add_sketch(doc, polyline([(0, 0), (200, 0), (200, 150)]))
    along = [["axis", {"kind": "sketch_line", "sketch": fid, "line": lines[0]}]]
    _f, parts = add_frame(doc, [curve(fid, ln) for ln in lines[:2]], ref=along, family="rhs", size_rhs="60x40x3")
    assert len(parts) == 2
    for part in parts:                                                    # (the 60 side up on both, not on one)
        lo, hi = bbox([part])
        assert (lo[2], hi[2]) == pytest.approx((-30, 30), abs=1e-6)
    assert union_volume(parts) == pytest.approx(sum(volumes(parts)), rel=1e-6)   # (and the miter closes)


def test_round_a_closed_loop_the_angle_turns_each_member_from_how_it_stands_there():
    # one direction can't be the same thing to the four sides of a loop (up is out of the loop at the top, into it
    # at the bottom): the members stand by the loop, reference or not, and the angle turns each of them from there
    doc = new_doc()
    fid, (lines, _pts) = add_sketch(doc, polyline(RECT, closed=True))
    path = [curve(fid, ln) for ln in lines]
    along = [["axis", {"kind": "sketch_line", "sketch": fid, "line": lines[0]}]]
    kw = dict(family="upn", size_upn="100")                               # (a section with two different sides)
    _f, plain = add_frame(doc, path, **kw)
    _f, same = add_frame(doc, path, ref=along, **kw)
    assert np.allclose(np.array(bbox(same)), np.array(bbox(plain)), atol=1e-6)
    assert sorted(volumes(same)) == pytest.approx(sorted(volumes(plain)), rel=1e-9)
    _f, turned = add_frame(doc, path, ref=along, angle=30.0, **kw)
    a, b, c, d = volumes(turned)                                          # opposite sides are the same member,
    assert a == pytest.approx(c, rel=1e-6) and b == pytest.approx(d, rel=1e-6)
    assert union_volume(turned) == pytest.approx(sum(volumes(turned)), rel=1e-6)     # and the miters close
    assert not np.allclose(np.array(bbox(turned)), np.array(bbox(plain)), atol=1e-3)


# ------------------------------------------------------------------------------------------- corners
def test_miter_corners_meet_on_the_bisector_without_overlap():
    doc = new_doc()
    _f, parts = rect_frame(doc, corner="miter")
    assert len(parts) == 4 and all(K.is_valid(p.shape) for p in parts)
    # mitred member: volume = area × axis length; the length in the name is the long edge (axis + 2 × 20)
    assert volumes(parts) == pytest.approx([SHARP_AREA * n for n in (400, 300, 400, 300)], rel=1e-6)
    assert [p.name for p in parts] == [name("SHS 40x40x4", n) for n in (440, 340, 440, 340)]
    assert union_volume(parts) == pytest.approx(SHARP_AREA * 1400, rel=1e-6)
    lo, hi = bbox(parts)
    assert lo == pytest.approx([-20, -20, -20], abs=1e-6) and hi == pytest.approx([420, 320, 20], abs=1e-6)


def test_butt_corners_run_the_first_member_through():
    doc = new_doc()
    _f, parts = rect_frame(doc, corner="butt")
    # at corners the member selected first runs through: 0 runs through at both ends, 3 butts at both ends
    lengths = [v / SHARP_AREA for v in volumes(parts)]
    assert lengths == pytest.approx([440, 300, 400, 260], abs=1e-4)
    assert [p.name for p in parts] == [name("SHS 40x40x4", n) for n in (440, 300, 400, 260)]
    assert union_volume(parts) == pytest.approx(sum(volumes(parts)), rel=1e-6)
    lo, hi = bbox(parts)
    assert lo == pytest.approx([-20, -20, -20], abs=1e-6) and hi == pytest.approx([420, 320, 20], abs=1e-6)


def test_flip_corner_swaps_which_member_runs_through():
    doc = new_doc()
    _f, parts = rect_frame(doc, corner="butt", flip=True)
    lengths = [v / SHARP_AREA for v in volumes(parts)]
    assert lengths == pytest.approx([360, 300, 400, 340], abs=1e-4)
    assert union_volume(parts) == pytest.approx(sum(volumes(parts)), rel=1e-6)


def test_none_leaves_the_corners_open():
    doc = new_doc()
    _f, parts = rect_frame(doc, corner="none")
    assert volumes(parts) == pytest.approx([SHARP_AREA * n for n in (400, 300, 400, 300)], rel=1e-9)
    assert union_volume(parts) < sum(volumes(parts)) - 1000             # the ends overlap at the corner


def test_coped_butt_cuts_the_member_to_the_outside_of_the_other():
    doc = new_doc()
    fid, (lines, _) = add_sketch(doc, polyline([(0, 0), (300, 0), (300, 200)]))
    path = [curve(fid, l) for l in lines]
    kw = dict(family="chs", size_chs="48.3x3.2")
    _f, butt = add_frame(doc, path, corner="butt", **kw)
    _f, coped = add_frame(doc, path, corner="coped", **kw)
    area = math.pi * (24.15 ** 2 - 20.95 ** 2)
    for parts in (butt, coped):
        assert len(parts) == 2 and all(K.is_valid(p.shape) for p in parts)
        assert K.volume(parts[0].shape) == pytest.approx(area * (300 + 24.15), rel=1e-4)    # the through member
    assert K.volume(butt[1].shape) == pytest.approx(area * (200 - 24.15), rel=1e-4)
    # coped butt: the tube sits on the outer surface of the tube that runs through (fish mouth); it is longer than
    # the square-cut one and does not go into it
    assert K.volume(coped[1].shape) > K.volume(butt[1].shape) + 100
    assert union_volume(coped) == pytest.approx(sum(volumes(coped)), rel=1e-5)
    solid_through = K.cylinder(np.array([0.0, 0, 0]), np.array([1.0, 0, 0]), 24.15, 300 + 24.15)
    assert K.volume(K.common(coped[1].shape, solid_through)) == pytest.approx(0, abs=1e-3)
    assert K.bbox(coped[1].shape)[0][1] < 20                            # its end comes down to the side of the tube


def test_corner_overrides_change_single_corners():
    doc = new_doc()
    fid, (lines, pts) = add_sketch(doc, polyline(RECT, closed=True))
    path = [curve(fid, l) for l in lines]
    _f, parts = add_frame(doc, path, corner="miter", overrides=True,
                          ov_none=[sketch_vertex(doc, fid, pts[1])], **SHARP_TUBE)       # corner (400, 0) is open
    lo0, hi0 = bbox(parts[0])
    assert hi0[0] == pytest.approx(400, abs=1e-6) and lo0[0] == pytest.approx(-20, abs=1e-6)
    assert bbox(parts[1])[0][1] == pytest.approx(0, abs=1e-6)
    _f, parts = add_frame(doc, path, corner="miter", overrides=True, ov_butt=[sketch_vertex(doc, fid, pts[1])],
                          ov_flip=[sketch_vertex(doc, fid, pts[1])], **SHARP_TUBE)
    # corner (400, 0) butt and flipped: member 1 runs through (down to y = -20), member 0 butts against it (x = 380)
    assert bbox(parts[0])[1][0] == pytest.approx(380, abs=1e-6)
    assert bbox(parts[1])[0][1] == pytest.approx(-20, abs=1e-6)
    _f, error = add_frame(doc, path, expect_error=True, overrides=True,
                          ov_butt=[["vertex", {"kind": "sketch_point", "sketch": fid, "point": "nope"}]])
    assert error


def test_three_members_at_a_corner_are_mitred_against_each_other():
    doc = new_doc()
    fid, (lines, _) = add_sketch(doc, polyline([(200, 0), (0, 0), (0, 200)]))
    fid2, (up, _) = add_sketch(doc, polyline([(0, 0), (0, 200)]), plane="Front")        # Front: (u, v) → (x, z)
    _f, parts = add_frame(doc, [curve(fid, lines[0]), curve(fid, lines[1]), curve(fid2, up[0])], **SHARP_TUBE)
    assert len(parts) == 3 and all(K.is_valid(p.shape) for p in parts)
    assert union_volume(parts) == pytest.approx(sum(volumes(parts)), rel=1e-6)


# ------------------------------------------------------------------------------------------- tangent merging
def _slot_path(s):
    """Line - half circle - line: a U-shaped path whose ends are joined tangentially."""
    a, b, c, d, m = (s.add_point(*p) for p in ((0, 0), (200, 0), (200, 100), (0, 100), (200, 50)))
    return [s.add_line(a, b), s.add_arc(m, b, c), s.add_line(c, d)]


def test_tangent_segments_merge_into_one_member():
    doc = new_doc()
    fid, ids = add_sketch(doc, _slot_path)
    path = [curve(fid, e) for e in ids]
    length = 200 + math.pi * 50 + 200
    _f, merged = add_frame(doc, path, merge=True, **SHARP_TUBE)
    assert len(merged) == 1 and K.is_valid(merged[0].shape)
    assert K.volume(merged[0].shape) == pytest.approx(SHARP_AREA * length, rel=1e-4)
    assert merged[0].name == name("SHS 40x40x4", length)
    lo, hi = bbox(merged)
    assert lo == pytest.approx([0, -20, -20], abs=1e-4) and hi == pytest.approx([270, 120, 20], abs=1e-4)
    _f, separate = add_frame(doc, path, merge=False, **SHARP_TUBE)
    assert len(separate) == 3
    assert sum(volumes(separate)) == pytest.approx(SHARP_AREA * length, rel=1e-4)


def test_closed_circle_makes_a_ring():
    doc = new_doc()
    fid, circle = add_sketch(doc, lambda s: s.add_circle(s.add_point(0, 0), 150))
    _f, parts = add_frame(doc, [curve(fid, circle)], family="chs", size_chs="48.3x3.2")
    area = math.pi * (24.15 ** 2 - 20.95 ** 2)
    assert len(parts) == 1 and K.is_valid(parts[0].shape)
    assert K.volume(parts[0].shape) == pytest.approx(area * 2 * math.pi * 150, rel=1e-4)


def test_branch_butts_against_a_member_that_runs_through():
    def tee(s):
        a, b, c, d = (s.add_point(*p) for p in ((0, 0), (200, 0), (400, 0), (200, 300)))
        return [s.add_line(a, b), s.add_line(b, c), s.add_line(b, d)]

    doc = new_doc()
    fid, ids = add_sketch(doc, tee)
    path = [curve(fid, e) for e in ids]
    for merge, count in ((True, 2), (False, 3)):
        for corner in ("miter", "butt", "coped"):
            _f, parts = add_frame(doc, path, merge=merge, corner=corner, **SHARP_TUBE)
            assert len(parts) == count, (merge, corner)
            branch = parts[-1]
            assert K.volume(branch.shape) == pytest.approx(SHARP_AREA * 280, rel=1e-6), (merge, corner)
            assert bbox(branch)[0][1] == pytest.approx(20, abs=1e-6)
            assert sum(volumes(parts)) == pytest.approx(SHARP_AREA * 680, rel=1e-6)
            assert union_volume(parts) == pytest.approx(sum(volumes(parts)), rel=1e-6)


# ------------------------------------------------------------------------------------------- path selection
def test_path_from_part_edges_faces_and_vertices():
    doc = new_doc()
    box = add_box(doc, 0, 0, 300, 200, 100)
    top = next(f for f in K.faces(box.shape) if K.face_info(f)["c"][2] == pytest.approx(100))
    kw = dict(family="square", size_square="10")
    # a face: its four edges
    face_item = ["edges", [F.make_ref(box.id, e, "edge", box.shape) for e in K.edges(top)]]
    _f, parts = add_frame(doc, [face_item], **kw)
    assert len(parts) == 4 and sum(volumes(parts)) == pytest.approx(100 * 1000, rel=1e-6)
    assert bbox(parts)[0][2] == pytest.approx(95, abs=1e-6)
    # single edge
    edge = next(e for e in K.edges(box.shape) if K.edge_info(e)["c"] == pytest.approx([150, 0, 100]))
    _f, parts = add_frame(doc, [["edge", F.make_ref(box.id, edge, "edge", box.shape)]], **kw)
    assert len(parts) == 1 and K.volume(parts[0].shape) == pytest.approx(100 * 300, rel=1e-6)
    # a vertex: the three edges that touch it
    _f, parts = add_frame(doc, [["vertex", F.make_vertex_ref(box.id, [0, 0, 100], box.shape)]], **kw)
    # triple miter: the three members share the 10 mm cube at the corner between them (no gap, no overlap)
    assert len(parts) == 3 and sum(volumes(parts)) == pytest.approx(100 * (600 - 15) + 1000, rel=1e-6)
    assert union_volume(parts) == pytest.approx(sum(volumes(parts)), rel=1e-6)
    lo, hi = bbox(parts)
    assert lo == pytest.approx([-5, -5, 0], abs=1e-6) and hi == pytest.approx([300, 200, 105], abs=1e-6)


def test_sketch_vertex_selects_the_curves_that_meet_there():
    doc = new_doc()
    fid, (lines, pts) = add_sketch(doc, polyline([(0, 0), (200, 0), (200, 150), (0, 150)]))
    _f, parts = add_frame(doc, [sketch_vertex(doc, fid, pts[1])], **SHARP_TUBE)
    assert len(parts) == 2 and sum(volumes(parts)) == pytest.approx(SHARP_AREA * 350, rel=1e-6)
    # even if the same curve is selected twice (itself + its vertex) it makes one member
    _f, parts = add_frame(doc, [curve(fid, lines[0]), sketch_vertex(doc, fid, pts[0])], **SHARP_TUBE)
    assert len(parts) == 1


def test_profile_from_a_sketch_region_keeps_the_sketch_axes():
    doc = new_doc()
    # profile: a 30 x 10 rectangle off the origin (x: 5…35, y: 0…10), path: an X line on Top
    pid, _ = add_sketch(doc, polyline([(5, 0), (35, 0), (35, 10), (5, 10)], closed=True), plane="Front")
    fid, (lines, _) = add_sketch(doc, polyline([(0, 0), (100, 0)]))
    sr = doc.state.sketches[pid]
    region = ["region", F.region_ref(sr, pid, sr.regions[0])]
    _f, parts = add_frame(doc, [curve(fid, lines[0])], source="sketch", profile=[region])
    assert parts[0].name == name("Custom profile", 100.0)
    assert K.volume(parts[0].shape) == pytest.approx(300 * 100, rel=1e-9)
    lo, hi = bbox(parts)
    # the sketch's X is the profile's X (world Y), the sketch's Y is the profile's Y (world Z)
    assert (lo[1], hi[1], lo[2], hi[2]) == pytest.approx((5, 35, 0, 10), abs=1e-6)
    _f, error = add_frame(doc, [curve(fid, lines[0])], expect_error=True, source="sketch")
    assert "sketch region" in error


# ------------------------------------------------------------------------------------------- end limits
def test_limit_frame_ends_trims_and_extends_to_planes_and_parts():
    doc = new_doc()
    wall = add_box(doc, 600, -100, 650, 100, 200)                        # a wall between x = 600…650
    # the path is on the Front plane, at height z = 100: (u, v) → (x, 0, z)
    fid, (lines, _) = add_sketch(doc, polyline([(-100, 100), (500, 100)]), plane="Front")
    path = [curve(fid, lines[0])]
    right = ["plane", {"kind": "std", "name": "Right"}]                   # the x = 0 plane
    _f, parts = add_frame(doc, path, limit=True, limit_start=[right], **SHARP_TUBE)
    lo, hi = bbox(parts)
    assert (lo[0], hi[0]) == pytest.approx((0, 500), abs=1e-6)            # the start got shorter
    assert parts[0].name == name("SHS 40x40x4", 500.0)
    near = next(f for f in K.faces(wall.shape) if K.face_info(f)["c"][0] == pytest.approx(600))
    face = ["face", F.make_ref(wall.id, near, "face", wall.shape)]
    _f, parts = add_frame(doc, path, limit=True, limit_start=[right], limit_end=[face], **SHARP_TUBE)
    lo, hi = bbox(parts)
    assert (lo[0], hi[0]) == pytest.approx((0, 600), abs=1e-6)            # the end extended up to the wall's face
    assert K.volume(parts[0].shape) == pytest.approx(SHARP_AREA * 600, rel=1e-6)
    _f, parts = add_frame(doc, path, limit=True, limit_end=[["part", wall.id]], **SHARP_TUBE)
    lo, hi = bbox(parts)
    assert (lo[0], hi[0]) == pytest.approx((-100, 600), abs=1e-6)         # up to the part
    top = ["plane", {"kind": "std", "name": "Top"}]
    _f, error = add_frame(doc, path, expect_error=True, limit=True, limit_end=[top], **SHARP_TUBE)
    assert "parallel" in error


def test_limit_plane_at_an_angle_cuts_the_end_obliquely():
    doc = new_doc()
    fid, (lines, _) = add_sketch(doc, polyline([(-300, -300), (-100, -100)]))
    right = ["plane", {"kind": "std", "name": "Right"}]
    _f, parts = add_frame(doc, [curve(fid, lines[0])], limit=True, limit_end=[right], **SHARP_TUBE)
    # 45° oblique cut: the axis extends to (0, 0); volume = area × axis length, no point crosses the plane
    assert K.volume(parts[0].shape) == pytest.approx(SHARP_AREA * 300 * math.sqrt(2), rel=1e-6)
    assert bbox(parts)[1][0] == pytest.approx(0, abs=1e-6)
    assert parts[0].name == name("SHS 40x40x4", 300 * math.sqrt(2) + 20)       # long edge


def test_crossing_members_only_one_runs_through():
    """X joint: two tangent pairs at the same node. The one selected first runs through, the other butts against it
    as two pieces."""
    doc = new_doc()

    def cross(s):
        p = [s.add_point(*xy) for xy in [(-200, 0), (0, 0), (200, 0), (0, -150), (0, 150)]]
        return [s.add_line(p[0], p[1]), s.add_line(p[1], p[2]), s.add_line(p[3], p[1]), s.add_line(p[1], p[4])], p

    fid, (lines, _) = add_sketch(doc, cross)
    path = [curve(fid, l) for l in lines]
    for corner in ("miter", "butt", "coped"):
        _f, parts = add_frame(doc, path, corner=corner, **SHARP_TUBE)
        assert [p.name for p in parts] == [name("SHS 40x40x4", 400.0), name("SHS 40x40x4", 130.0),
                                           name("SHS 40x40x4", 130.0)], corner
        assert union_volume(parts) == pytest.approx(sum(volumes(parts)), rel=1e-6)      # no overlap
    _f, parts = add_frame(doc, path, merge=False, corner="butt", **SHARP_TUBE)
    assert sorted(volumes(parts)) == pytest.approx(sorted(SHARP_AREA * n for n in (200, 200, 130, 130)), rel=1e-6)
    assert union_volume(parts) == pytest.approx(sum(volumes(parts)), rel=1e-6)
    # if the second line is selected first, it runs through
    _f, parts = add_frame(doc, path[2:] + path[:2], corner="butt", **SHARP_TUBE)
    assert parts[0].name == name("SHS 40x40x4", 300.0) and len(parts) == 3


# ------------------------------------------------------------------------------------------- locking to a surface
def test_lock_profile_faces_keeps_the_profile_normal_to_the_face():
    doc = new_doc()
    fid, circle = add_sketch(doc, lambda s: s.add_circle(s.add_point(0, 0), 200))
    sr = doc.state.sketches[fid]
    e = doc.make_feature("extrude")
    e["params"].update(regions=[F.region_ref(sr, fid, sr.regions[0])], depth=100, op="new")
    doc.add_feature(e)
    drum = next(iter(doc.state.parts.values()))
    side = next(f for f in K.faces(drum.shape) if K.planar_face_plane(f) is None)
    rim = next(ed for ed in K.edges(drum.shape) if K.edge_info(ed)["c"][2] == pytest.approx(100)
               and K.edge_line(ed) is None)
    path = [["edge", F.make_ref(drum.id, rim, "edge", drum.shape)]]
    kw = dict(family="rhs", size_rhs="60x40x3")
    _f, free = add_frame(doc, path, **kw)
    _f, locked = add_frame(doc, path, lock=True,
                           lock_faces=[["face", F.make_ref(drum.id, side, "face", drum.shape)]], **kw)
    # unlocked: Y (40) looks along the normal of the circle's plane → height 40, radius 200 ± 30
    assert bbox(free)[1] == pytest.approx([230, 230, 120], abs=1e-3)
    # locked: Y looks along the surface normal (the radial direction) → radius 200 ± 20, height 60
    assert bbox(locked)[1] == pytest.approx([220, 220, 130], abs=1e-3)
    assert K.volume(locked[0].shape) == pytest.approx(K.volume(free[0].shape), rel=1e-3)


# ------------------------------------------------------------------------------------------- document
def test_frame_survives_save_and_load_and_follows_the_sketch(tmp_path):
    doc = new_doc()
    f, parts = rect_frame(doc, corner="miter")
    before = sorted(volumes(parts))
    path = str(tmp_path / "frame.fshape")
    doc.save(path)
    again = Document.load(path)
    assert not again.errors
    assert sorted(volumes(frame_parts(again, f))) == pytest.approx(before, rel=1e-9)
    assert [p.name for p in frame_parts(again, f)] == [p.name for p in parts]
    # when a dimension changes the frame is rebuilt
    again.replace_feature(dict(again.feature(f["id"]), params=dict(f["params"], c_t=2.0)))
    assert not again.errors
    assert sum(volumes(frame_parts(again, f))) == pytest.approx((1600 - 36 * 36) * 1400, rel=1e-6)


def test_path_from_a_face_or_a_part_uses_their_edges():
    """If a face or an object (part) is selected for the path its edges are used; shared edges once."""
    doc = new_doc()
    box = add_box(doc, 0, 0, 300, 200, 100)
    top, side = face_towards(doc, box, (0, 0, 1)), face_towards(doc, box, (1, 0, 0))
    tube = dict(family="shs", size_shs="20x20x2")
    _f, parts = add_frame(doc, [top], **tube)
    assert sorted(p.name for p in parts) == sorted(name("SHS 20x20x2", n) for n in (320, 320, 220, 220))
    lo, hi = bbox(parts)
    assert np.allclose(lo, (-10, -10, 90), atol=1e-6) and np.allclose(hi, (310, 210, 110), atol=1e-6)
    _f, parts = add_frame(doc, [top, side], **tube)                      # two adjacent faces: 4 + 4 - 1 shared edge
    assert len(parts) == 7 and all(K.is_valid(p.shape) for p in parts)
    _f, parts = add_frame(doc, [["part", box.id]], **tube)               # object: all twelve edges
    assert len(parts) == 12 and all(K.is_valid(p.shape) for p in parts)
    lo, hi = bbox(parts)
    assert np.allclose(lo, (-10, -10, -10), atol=1e-6) and np.allclose(hi, (310, 210, 110), atol=1e-6)
    # even if a face, its own edge and its part are selected together, each edge is used once
    _f, parts = add_frame(doc, [top, edge_ref(doc, box, (0, 0, 100), (300, 0, 100)), ["part", box.id]], **tube)
    assert len(parts) == 12
    _f, error = add_frame(doc, [["part", "nope"]], expect_error=True, **tube)
    assert "missing" in error


def lines_between(pairs):
    """Lines each drawn in the given (start, end) direction — their directions may not follow one another."""
    def build(s):
        ids = {}
        for a, b in pairs:
            for q in (a, b):
                if q not in ids:
                    ids[q] = s.add_point(*q)
        return [s.add_line(ids[a], ids[b]) for a, b in pairs]
    return build


def test_members_around_a_face_all_turn_the_same_way():
    """The edges of a face lie in arbitrary directions in the body; in the frame they all flow the same way: the
    section's +X looks into the face, its +Y out of the face — on opposite faces too."""
    doc = new_doc()
    box = add_box(doc, 0, 0, 300, 200, 100)
    tube = dict(SHARP_TUBE, align="bl")  # bottom left corner on the path: the section stays on the +X and +Y side
    for direction, lo_want, hi_want in (
            ((0, -1, 0), (0, -40, 0), (300, 0, 100)), ((0, 1, 0), (0, 200, 0), (300, 240, 100)),
            ((1, 0, 0), (300, 0, 0), (340, 200, 100)), ((-1, 0, 0), (-40, 0, 0), (0, 200, 100)),
            ((0, 0, 1), (0, 0, 100), (300, 200, 140)), ((0, 0, -1), (0, 0, -40), (300, 200, 0))):
        _f, parts = add_frame(doc, [face_towards(doc, box, direction)], **tube)
        assert len(parts) == 4 and all(K.is_valid(p.shape) for p in parts)
        lo, hi = bbox(parts)                                  # within the face's bounds, 40 outwards from the face
        assert np.allclose(lo, lo_want, atol=1e-6) and np.allclose(hi, hi_want, atol=1e-6), direction
        assert union_volume(parts) == pytest.approx(sum(volumes(parts)), rel=1e-6)       # the miters do not overlap
        doc.delete_features([doc.features[-1]["id"]])
    # directions in the network: each member starts where the previous one ends, +X looks to the middle of the face
    f = doc.make_feature("frame")
    f["params"].update(path=[face_towards(doc, box, (0, -1, 0))], **tube)
    ctx = FR._ctx(doc.state, f)
    net = FR.Network(FR.path_edges(ctx), True, FR.path_ups(ctx))
    FR.set_frames(net, None, [])
    centre = np.array([150.0, 0.0, 50.0])
    for seg in net.segments:
        assert np.allclose(seg.y, (0, -1, 0)) and float(seg.x @ (centre - seg.point(0))) > 0
        assert sum(np.allclose(seg.point(1), other.point(0)) for other in net.segments) == 1


def test_members_along_the_edges_of_a_part_follow_the_normals_of_its_faces():
    """When an object (part) is selected the section's axes look along the outward normals of the two faces that meet
    at the edge: +Y out of one, +X out of the other — on all twelve edges. A section whose corner sits on the path
    stays on the same side of both faces: the cage closes (bottom left: outside, top right: inside, middle:
    centred)."""
    doc = new_doc()
    box = add_box(doc, 0, 0, 300, 200, 100)
    path, low, high = [["part", box.id]], np.zeros(3), np.array([300.0, 200.0, 100.0])
    centre = (low + high) / 2

    def frames(**params):
        f = doc.make_feature("frame")
        f["params"].update(path=path, **SHARP_TUBE, **params)
        ctx = FR._ctx(doc.state, f)
        reference = FR._reference_direction(ctx)
        net = FR.Network(FR.path_edges(ctx), True, FR.path_ups(ctx, reference))
        FR.set_frames(net, reference, [])
        assert len(net.segments) == 12
        return [(seg, (seg.point(0) + seg.point(1)) / 2 - centre) for seg in net.segments]

    for seg, out in frames():
        assert float(seg.y @ out) > 0 and float(seg.x @ out) > 0
        horizontal = abs(seg.travel(0)[2]) < 1e-9             # horizontal edge: top/bottom face, vertical: ±Y face
        assert np.allclose(np.abs(seg.y), (0, 0, 1) if horizontal else (0, 1, 0))
    for seg, out in frames(ref=[Z_AXIS]):                      # reference: Y always +Z; X still out of the other face
        if abs(seg.travel(0)[2]) < 1e-9:
            assert np.allclose(seg.y, (0, 0, 1))
        assert float(seg.x @ out) > 0
    for params, lo_want, hi_want in ((dict(align="tr"), low, high), (dict(align="bl"), low - 40, high + 40),
                                     (dict(align="mc"), low - 20, high + 20),
                                     (dict(align="tr", mirror=True), low, high),
                                     (dict(align="tl"), (-40, -40, 0), (340, 240, 100)),
                                     (dict(align="bl", ref=[Z_AXIS]), low - 40, high + 40)):
        _f, parts = add_frame(doc, path, **SHARP_TUBE, **params)
        assert len(parts) == 12 and all(K.is_valid(p.shape) for p in parts), params
        lo, hi = bbox(parts)
        assert np.allclose(lo, lo_want, atol=1e-6) and np.allclose(hi, hi_want, atol=1e-6), params
        if params["align"] != "tl" and "ref" not in params:    # closed cage: members do not run into each other
            assert union_volume(parts) == pytest.approx(sum(volumes(parts)), rel=1e-6), params
        doc.delete_features([doc.features[-1]["id"]])
    # a part selected together with a face: on shared edges the first selected (the face) wins; it makes no
    # difference for a centred section
    _f, parts = add_frame(doc, [face_towards(doc, box, (0, 0, 1))] + path, align="mc", **SHARP_TUBE)
    assert len(parts) == 12 and np.allclose(bbox(parts), (low - 20, high + 20), atol=1e-6)


def test_members_around_adjacent_faces_stand_on_the_face_picked_first():
    """When adjacent faces are selected together three edges meet at the corners and no loop remains; each edge still
    stands relative to its face: +Y out of its face that was selected first, +X into that face."""
    doc = new_doc()
    box = add_box(doc, 0, 0, 300, 200, 100)
    top, side = face_towards(doc, box, (0, 0, 1)), face_towards(doc, box, (1, 0, 0))
    f = doc.make_feature("frame")
    f["params"].update(path=[top, side], **SHARP_TUBE)
    ctx = FR._ctx(doc.state, f)
    net = FR.Network(FR.path_edges(ctx), True, FR.path_ups(ctx))
    FR.set_frames(net, None, [])
    assert len(net.segments) == 7
    for seg in net.segments:
        mid = (seg.point(0) + seg.point(1)) / 2
        on_top = abs(mid[2] - 100) < 1e-6  # the top face's four edges (the shared one too): relative to the top face
        assert np.allclose(seg.y, (0, 0, 1) if on_top else (1, 0, 0))
        assert float(seg.x @ ((np.array([150.0, 100, 100]) if on_top else np.array([300.0, 100, 50])) - mid)) > 0


def test_members_around_a_round_part_turn_the_same_way():
    """The two circles of a cylinder: the section stands on the bottom and the top face, +X looks out of the side
    face on both."""
    doc = new_doc()
    fid, _circle = add_sketch(doc, lambda s: s.add_circle(s.add_point(0, 0), 150))
    sr = doc.state.sketches[fid]
    e = doc.make_feature("extrude")
    e["params"].update(regions=[F.region_ref(sr, fid, sr.regions[0])], depth=80, op="new")
    doc.add_feature(e)
    disc = next(p for p in doc.state.parts.values() if p.id.startswith(e["id"] + ":"))
    _f, parts = add_frame(doc, [["part", disc.id]], align="tr", **SHARP_TUBE)       # both inside the cylinder
    assert len(parts) == 2
    lo, hi = bbox(parts)
    assert np.allclose(lo, (-150, -150, 0), atol=1e-3) and np.allclose(hi, (150, 150, 80), atol=1e-3)
    _f, parts = add_frame(doc, [["part", disc.id]], align="bl", **SHARP_TUBE)       # both outside it
    lo, hi = bbox(parts)
    assert np.allclose(lo, (-190, -190, -40), atol=1e-3) and np.allclose(hi, (190, 190, 120), atol=1e-3)


def test_closed_sketch_loops_turn_the_same_way_however_they_were_drawn():
    """In a closed loop the section's +X always looks into the loop: whether drawn clockwise or in mixed
    directions."""
    corners = [(0, 0), (400, 0), (400, 300), (0, 300)]
    ccw = list(zip(corners, corners[1:] + corners[:1]))
    mixed = [ccw[0], ccw[1][::-1], ccw[2], ccw[3][::-1]]
    boxes = []
    for pairs in (ccw, [(b, a) for a, b in ccw], mixed, mixed[::-1]):
        doc = new_doc()
        fid, lines = add_sketch(doc, lines_between(pairs))
        _f, parts = add_frame(doc, [curve(fid, line) for line in lines], align="bl", **SHARP_TUBE)
        assert len(parts) == 4 and union_volume(parts) == pytest.approx(sum(volumes(parts)), rel=1e-6)
        boxes.append(np.round(np.array(bbox(parts)), 6))
    assert np.allclose(boxes[0], [(0, 0, 0), (400, 300, 40)])            # inside (+X) and up (+Y)
    assert all(np.allclose(b, boxes[0]) for b in boxes[1:])


def test_an_open_chain_follows_the_direction_of_its_first_member():
    """In an open chain the direction spreads from the member selected first: even if the next line is drawn
    reversed the section stays on the same side."""
    results = []
    for second in (((100, 0), (100, 80)), ((100, 80), (100, 0))):
        doc = new_doc()
        fid, lines = add_sketch(doc, lines_between([((0, 0), (100, 0)), second]))
        _f, parts = add_frame(doc, [curve(fid, line) for line in lines], align="bl", **SHARP_TUBE)
        results.append(np.round(np.array(bbox(parts)), 6))
    assert np.allclose(results[0], [(0, 0, 0), (100, 80, 40)])            # on the inner side of the turn
    assert np.allclose(results[1], results[0])
    # with merging off, a tangent neighbour drawn reversed also flows the same way and its ends stay square
    doc = new_doc()
    fid, lines = add_sketch(doc, lines_between([((0, 0), (100, 0)), ((200, 0), (100, 0))]))
    _f, parts = add_frame(doc, [curve(fid, line) for line in lines], align="bl", merge=False, **SHARP_TUBE)
    assert sorted(p.name for p in parts) == [name("SHS 40x40x4", 100.0)] * 2
    assert np.allclose(np.array(bbox(parts)), [(0, 0, 0), (200, 40, 40)], atol=1e-6)
    assert union_volume(parts) == pytest.approx(SHARP_AREA * 200, rel=1e-6)


def test_path_from_a_round_part_skips_the_seam():
    """A cylinder's edges are two circles: the seam line where the face closes on itself does not count as an
    edge."""
    doc = new_doc()
    fid, _circle = add_sketch(doc, lambda s: s.add_circle(s.add_point(0, 0), 150))
    sr = doc.state.sketches[fid]
    e = doc.make_feature("extrude")
    e["params"].update(regions=[F.region_ref(sr, fid, sr.regions[0])], depth=80, op="new")
    doc.add_feature(e)
    disc = next(p for p in doc.state.parts.values() if p.id.startswith(e["id"] + ":"))
    _f, parts = add_frame(doc, [["part", disc.id]], family="chs", size_chs="48.3x3.2")
    assert len(parts) == 2
    assert sorted(round(float(bbox(p)[0][2] + bbox(p)[1][2]) / 2, 6) for p in parts) == [0.0, 80.0]


def test_path_from_a_whole_sketch_uses_its_curves_and_follows_the_sketch():
    """If the sketch itself is selected for the path all of its (non-construction) curves are used; a curve added
    to the sketch later is followed too."""
    doc = new_doc()

    def build(s):
        lines, pts = polyline(RECT, closed=True)(s)
        helper = s.add_line(pts[0], pts[2])
        s.entities[helper]["construction"] = True                       # construction line: not a path
        return lines, pts
    fid, (lines, pts) = add_sketch(doc, build)
    f, parts = add_frame(doc, [["sketch", fid]], family="shs", size_shs="40x40x3")
    assert [p.name for p in parts] == [name("SHS 40x40x3", n) for n in (440, 340, 440, 340)]
    # if a single curve of the sketch is also selected separately, that curve is used once
    _g, both = add_frame(doc, [["sketch", fid], curve(fid, lines[0])], family="shs", size_shs="40x40x3")
    assert len(both) == 4
    # when a line is added to the sketch the Frame gains a member too
    sk = doc.feature(fid)
    from freeshape.sketch import Sketch
    s = Sketch.from_dict(sk["params"]["sketch"])
    s.add_line(s.add_point(400, 150), s.add_point(700, 150))
    s.solve()
    import copy
    new = copy.deepcopy(sk)
    new["params"]["sketch"] = s.to_dict()
    doc.replace_feature(new)
    assert not doc.errors, doc.errors
    assert len(frame_parts(doc, f)) == 5
    _f, error = add_frame(doc, [["sketch", "nope"]], expect_error=True)
    assert "missing" in error


# ------------------------------------------------------------------------- a frame's own copy of its library entry

@pytest.fixture()
def own_library(tmp_path, monkeypatch):
    """write(families) puts them in your own profile library's file (None: takes the file away)."""
    import json
    path = tmp_path / "profiles.json"
    monkeypatch.setenv("FREESHAPE_PROFILES", str(path))

    def write(families):
        if families is None:
            path.unlink()
        else:
            path.write_text(json.dumps({"version": 1, "families": families}), encoding="utf-8")
    return write


def _tee(*sizes):
    return dict(PL.family_data(PL.builtin()["flat"]), id="tee", label="Tee bar", short="T", standard="EN 10055",
                sizes=[list(s) for s in sizes])


def test_a_frame_with_its_own_copy_of_the_entry_stays_as_it_is_when_the_library_changes(own_library):
    own_library([_tee(("40x5", 40, 5))])
    doc = new_doc()
    fid, (lines, _pts) = add_sketch(doc, polyline([(0, 0), (300, 0)]))
    kw = dict(family="tee", size="40x5")
    FR.keep_entry(kw)                                       # (what the dialog does)
    assert kw["entry"] == PL.entry("tee", "40x5") and FR.entry_state(kw) == "same"
    f, parts = add_frame(doc, [curve(fid, lines[0])], **kw)
    assert parts[0].name.startswith("T 40x5") and K.volume(parts[0].shape) == pytest.approx(40 * 5 * 300)
    own_library([_tee(("40x5", 40, 8))])                    # the library's 40x5 is thicker now
    assert FR.entry_state(f["params"]) == "changed"
    doc.rebuild()
    part = frame_parts(doc, f)[0]
    assert not doc.errors and K.volume(part.shape) == pytest.approx(40 * 5 * 300)
    own_library(None)                                       # no library of your own at all: still built
    assert FR.entry_state(f["params"]) == "gone"
    doc.rebuild()
    part = frame_parts(doc, f)[0]
    assert not doc.errors and K.volume(part.shape) == pytest.approx(40 * 5 * 300)
    assert doc.state.frames[part.id]["standard"] == "EN 10055"
    own_library([_tee(("40x5", 40, 8))])                    # taking the library's again
    FR.keep_entry(f["params"], renew=True)
    doc.replace_feature(f)
    assert K.volume(frame_parts(doc, f)[0].shape) == pytest.approx(40 * 8 * 300)


def test_the_copy_counts_only_for_the_type_and_size_it_was_made_for(own_library):
    own_library([_tee(("40x5", 40, 5), ("30x4", 30, 4))])
    kw = dict(family="tee", size="40x5")
    FR.keep_entry(kw)
    kept = dict(kw["entry"])
    assert FR.kept_entry(dict(kw, size="30x4")) is None and FR.kept_entry(dict(kw, family="shs")) is None
    assert FR.kept_entry(dict(kw, source="sketch")) is None
    kw["size"] = "30x4"                                     # another size chosen: its copy is that size's
    FR.keep_entry(kw)
    assert kw["entry"]["name"] == "30x4" and kw["entry"] != kept
    kw["size"] = "custom"                                   # a custom size keeps none
    FR.keep_entry(kw)
    assert "entry" not in kw and FR.entry_state(kw) is None
    doc = new_doc()
    fid, (lines, _pts) = add_sketch(doc, polyline([(0, 0), (300, 0)]))
    stale = dict(family="tee", size="30x4", entry=kept)     # a copy of another size is not used
    _f, parts = add_frame(doc, [curve(fid, lines[0])], **stale)
    assert K.volume(parts[0].shape) == pytest.approx(30 * 4 * 300)


def test_a_frame_without_a_copy_follows_the_library(own_library):
    """As scripts and older documents have it: the size is looked up when the frame is built."""
    own_library([_tee(("40x5", 40, 5))])
    doc = new_doc()
    fid, (lines, _pts) = add_sketch(doc, polyline([(0, 0), (300, 0)]))
    f, parts = add_frame(doc, [curve(fid, lines[0])], family="tee", size_tee="40x5")
    assert "entry" not in f["params"] and K.volume(parts[0].shape) == pytest.approx(40 * 5 * 300)
    own_library(None)
    doc.rebuild()
    assert "Unknown profile type: tee" in doc.errors[f["id"]]


# ------------------------------------------------------------------------- sketched sections in the library

def _plate_with_hole(doc):
    """A 30 x 10 plate (x: 5…35) with a round hole of radius 3, drawn on Front: (sketch id, the plate's region)."""
    def build(s):
        polyline([(5, 0), (35, 0), (35, 10), (5, 10)], closed=True)(s)
        s.add_circle(s.add_point(20, 5), 3)
    pid, _ = add_sketch(doc, build, plane="Front")
    sr = doc.state.sketches[pid]
    refs = [F.region_ref(sr, pid, r) for r in sr.regions]
    plate = max(refs, key=lambda ref: FR._area(F.resolve_regions(doc.state, [ref])[0]))
    return pid, ["region", plate]


def test_a_sketch_profile_goes_to_the_library_and_makes_the_same_frame(own_library):
    own_library([])
    doc = new_doc()
    pid, region = _plate_with_hole(doc)
    fid, (lines, _pts) = add_sketch(doc, polyline([(0, 0), (100, 0)]))
    area = 300 - math.pi * 9
    f1, drawn = add_frame(doc, [curve(fid, lines[0])], source="sketch", profile=[region])
    assert K.volume(drawn[0].shape) == pytest.approx(area * 100, rel=1e-9)
    got = FR.sketch_entry(doc.state, f1["params"])
    assert got["standard"] == "" and len(got["faces"]) == 1 and len(got["faces"][0]) == 2
    assert got["parametric"] is None                                               # (no variables in the sketch)
    outer, hole = got["faces"][0]
    assert sorted(map(tuple, outer))[0] == (5.0, 0.0) and all(len(item) == 2 for item in outer)   # lines, as drawn
    assert [len(item) for item in hole] == [2, 4, 4]                               # the circle: two arcs
    faces = FR.contour_faces(got["faces"])
    assert sum(FR._area(face) for face in faces) == pytest.approx(area, rel=1e-9)  # (arcs, not short lines)
    assert PL.add_sketched("Plates", "30x10", got["faces"]) == ("plates", False)
    kw = dict(family="plates", size="30x10")
    FR.keep_entry(kw)
    f2, made = add_frame(doc, [curve(fid, lines[0])], **kw)
    assert made[0].name.startswith("Plates 30x10 - ") and not doc.errors
    assert K.volume(made[0].shape) == pytest.approx(area * 100, rel=1e-9)
    assert np.allclose(bbox(made[0]), bbox(drawn[0]), atol=1e-6)                   # the sketch's axes are kept
    own_library(None)                                                              # the copy builds it anywhere
    doc.rebuild()
    assert not doc.errors and K.volume(frame_parts(doc, f2)[0].shape) == pytest.approx(area * 100, rel=1e-9)
    _f, error = add_frame(doc, [curve(fid, lines[0])], expect_error=True, family="plates", size="30x10")
    assert "Unknown profile type: plates" in error


def _strip(doc, w=30, t=4):
    """Variables #w and #t, and a w x t rectangle drawn on Front whose dimensions follow them (its lower left
    corner at the sketch's origin): (sketch id, the rectangle's region)."""
    for name, expr in (("w", str(w)), ("t", str(t))):
        v = doc.make_feature("variable")
        v["params"].update(name=name, expr=expr)
        doc.add_feature(v)

    def build(s):
        _lines, pts = polyline([(0, 0), (w, 0), (w, t), (0, t)], closed=True)(s)
        s.add_constraint("fix", pts[0], value=[0, 0])
        for p, x, y in ((pts[1], "#w", "0"), (pts[2], "#w", "#t"), (pts[3], "0", "#t")):
            for kind, expr in (("hdistance", x), ("vdistance", y)):
                at = float(expr.replace("#w", str(w)).replace("#t", str(t)))
                s.add_constraint(kind, pts[0], p, value=at)["expr"] = expr
    pid, _ = add_sketch(doc, build, plane="Front")
    sr = doc.state.sketches[pid]
    return pid, ["region", F.region_ref(sr, pid, sr.regions[0])]


def test_a_sketch_that_follows_variables_goes_to_the_library_as_a_parametric_family(own_library):
    own_library([])
    doc = new_doc()
    pid, region = _strip(doc)
    fid, (lines, _pts) = add_sketch(doc, polyline([(0, 0), (100, 0)]))
    f1, drawn = add_frame(doc, [curve(fid, lines[0])], source="sketch", profile=[region])
    assert K.volume(drawn[0].shape) == pytest.approx(30 * 4 * 100)
    par = FR.sketch_entry(doc.state, f1["params"])["parametric"]
    assert par["values"] == dict(w=30.0, t=4.0) and len(par["regions"]) == 1 and len(par["regions"][0]) == 4
    assert PL.add_parametric("Strips", "30x4", par["sketch"], par["regions"], par["values"]) == ("strips", False)
    kw = dict(family="strips", size="30x4")
    FR.keep_entry(kw)
    _f2, made = add_frame(doc, [curve(fid, lines[0])], **kw)
    assert made[0].name.startswith("Strips 30x4 - ") and np.allclose(bbox(made[0]), bbox(drawn[0]), atol=1e-6)
    # another size is a row of values for the sketch's variables (the Profile library window's table)
    fam = PL.user()["strips"]
    PL.save_user({"strips": dict(fam, sizes={**fam["sizes"], "50x6": dict(w=50.0, t=6.0)})})
    kw = dict(family="strips", size="50x6")
    FR.keep_entry(kw)
    f3, wide = add_frame(doc, [curve(fid, lines[0])], **kw)
    assert K.volume(wide[0].shape) == pytest.approx(50 * 6 * 100, rel=1e-9)
    assert np.allclose(bbox(wide[0])[1] - bbox(made[0])[1], (0, 20, 2), atol=1e-6)     # (it grows from the origin)
    own_library(None)                                       # the frame's copy has the sketch: built anywhere
    doc.rebuild()
    assert not doc.errors and K.volume(frame_parts(doc, f3)[0].shape) == pytest.approx(50 * 6 * 100, rel=1e-9)
    # the variables of the document it came from have no say in it
    doc.replace_feature(dict(doc.features[0], params={"name": "w", "expr": "80"}))
    assert not doc.errors and K.volume(frame_parts(doc, f3)[0].shape) == pytest.approx(50 * 6 * 100, rel=1e-9)
    assert K.volume(frame_parts(doc, f1)[0].shape) == pytest.approx(80 * 4 * 100, rel=1e-9)
    _f, error = add_frame(doc, [curve(fid, lines[0])], expect_error=True, family="strips", size="custom")
    assert "Unknown profile type: strips" in error


def test_outlines_keep_arcs_and_take_other_curves_as_short_lines(own_library):
    own_library([])
    # a slot: two lines and two half circles, then an ellipse (not a circle: short lines)
    slot = [[[[0, 0], [20, 0], [25, 5, 20, 10], [0, 10], [-5, 5, 0, 0]]]]
    faces = FR.contour_faces(slot)
    assert FR._area(faces[0]) == pytest.approx(200 + math.pi * 25, rel=1e-12)
    assert [len(item) for item in FR.face_contours(faces)[0][0]].count(4) == 2     # (the arcs are arcs still)
    again = FR.contour_faces(FR.face_contours(faces))
    assert FR._area(again[0]) == pytest.approx(200 + math.pi * 25, rel=1e-9)
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakeWire
    from OCP.gp import gp_Ax2, gp_Dir, gp_Elips, gp_Pnt
    wire = BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(gp_Elips(gp_Ax2(gp_Pnt(0, 0, 0), gp_Dir(0, 0, 1)),
                                                                    20, 10)).Edge()).Wire()
    oval = FR.face_contours([BRepBuilderAPI_MakeFace(wire, True).Face()])
    assert len(oval[0][0]) == 33 and all(len(item) == 2 for item in oval[0][0])
    assert FR._area(FR.contour_faces(oval)[0]) == pytest.approx(math.pi * 200, rel=0.01)
    with pytest.raises(Exception, match="has no custom size"):
        PL.add_sketched("Slots", "20", slot)
        doc = new_doc()
        fid, (lines, _pts) = add_sketch(doc, polyline([(0, 0), (100, 0)]))
        ctx = FR._ctx(doc.state, {"id": "", "params": dict(family="slots", size="custom")})
        FR._library_profile(ctx)
