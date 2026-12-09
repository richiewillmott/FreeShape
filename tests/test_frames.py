"""Frame: profil kütüphanesi, yol seçimi, yerleşim, köşe tipleri ve uç sınırları."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import math

import numpy as np
import pytest

from freeshape import features as F, frames as FR, kernel as K, units as U
from freeshape.document import Document

from frame_helpers import (SHARP_AREA, SHARP_TUBE, add_box, add_frame, add_sketch, bbox, curve, frame_parts, new_doc,
                     polyline, sketch_vertex, union_volume, volumes)

def name(label, length):
    """Bir elemanın otomatik adı: profil ve kesim boyu (belgenin biriminde)."""
    return f"{label} - {U.length(length, 1)}"


RECT = [(0, 0), (400, 0), (400, 300), (0, 300)]       # kapalı dikdörtgen yol: kenarlar 400, 300, 400, 300


def rect_frame(doc, **params):
    fid, (lines, _pts) = add_sketch(doc, polyline(RECT, closed=True))
    return add_frame(doc, [curve(fid, l) for l in lines], **{**SHARP_TUBE, **params})


# ------------------------------------------------------------------------------------------- yükleme, kütüphane
def test_frame_is_a_core_feature():
    assert F.FEATURE_LABELS["frame"] == "Frame" and F.RUNNERS["frame"] is FR.run_frame
    defaults = F.default_params("frame")
    for key in ("source", "family", "path", "align", "lock", "merge", "angle", "ref", "mirror", "corner", "flip",
                "overrides", "limit", "limit_start", "limit_end"):
        assert key in defaults
    assert {"c_w", "c_h", "c_t", "c_tf", "c_r"} <= F.EXTRA_NUMERIC["frame"] and "angle" in F.NUMERIC_KEYS
    for ftype in ("frame_trim", "gusset", "end_cap", "tag_profile", "cut_list"):
        assert ftype in F.RUNNERS and ftype in F.FEATURE_LABELS and F.default_params(ftype)


# Kesit alanları (mm²), üretici tablolarındaki değerler
@pytest.mark.parametrize("family, size, area", [
    ("shs", "40x40x3", 421), ("rhs", "60x40x3", 541), ("chs", "48.3x3.2", 453), ("angle", "40x40x4", 308),
    ("upn", "100", 1350), ("ipe", "100", 1032), ("ipe", "200", 2848), ("hea", "100", 2124), ("heb", "200", 7808),
    ("flat", "40x5", 200), ("square", "20", 400), ("round", "20", 314.16),
])
def test_library_profiles_match_the_standard_section_areas(family, size, area):
    spec = FR.FAMILIES[family]
    faces = spec["make"](*dict(spec["sizes"])[size])
    assert sum(K.face_info(f)["area"] for f in faces) == pytest.approx(area, rel=0.02)


def test_every_library_size_builds():
    for spec in FR.FAMILIES.values():
        assert spec["default"] in dict(spec["sizes"])
        for _label, dims in spec["sizes"]:
            faces = spec["make"](*dims)
            assert len(faces) == 1 and K.face_info(faces[0])["area"] > 0


# ------------------------------------------------------------------------------------------- tek eleman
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


# ------------------------------------------------------------------------------------------- yerleşim
def test_alignment_point_moves_the_profile_on_the_path():
    doc = new_doc()
    fid, (lines, _) = add_sketch(doc, polyline([(0, 0), (100, 0)]))
    path = [curve(fid, lines[0])]
    # Top düzlemindeki X doğrusu: profil Y'si dünya Z'si, profil X'i = Y × teğet = Z × X = dünya Y'si
    for align, y_range, z_range in (("origin", (-20, 20), (-20, 20)), ("bl", (0, 40), (0, 40)),
                                    ("tr", (-40, 0), (-40, 0)), ("tc", (-20, 20), (-40, 0)),
                                    ("ml", (0, 40), (-20, 20)), ("centroid", (-20, 20), (-20, 20))):
        _f, parts = add_frame(doc, path, align=align, **SHARP_TUBE)
        lo, hi = bbox(parts)
        assert (lo[1], hi[1]) == pytest.approx(y_range, abs=1e-6), align
        assert (lo[2], hi[2]) == pytest.approx(z_range, abs=1e-6), align


def test_angle_turns_the_profile_about_the_path():
    doc = new_doc()
    fid, (lines, _) = add_sketch(doc, polyline([(0, 0), (100, 0)]))
    _f, parts = add_frame(doc, [curve(fid, lines[0])], angle=45.0, **SHARP_TUBE)
    lo, hi = bbox(parts)
    half = 20 * math.sqrt(2)
    assert (lo[1], hi[1], lo[2], hi[2]) == pytest.approx((-half, half, -half, half), abs=1e-6)
    # dikdörtgen kutu 90° dönünce genişliği ile yüksekliği yer değiştirir
    _f, flat = add_frame(doc, [curve(fid, lines[0])], family="rhs", size_rhs="60x40x3")
    _f, tall = add_frame(doc, [curve(fid, lines[0])], family="rhs", size_rhs="60x40x3", angle=90.0)
    assert bbox(flat)[1][1:] == pytest.approx([30, 20], abs=1e-6)
    assert bbox(tall)[1][1:] == pytest.approx([20, 30], abs=1e-6)


def test_mirror_flips_the_profile_across_its_y_axis():
    doc = new_doc()
    fid, (lines, _) = add_sketch(doc, polyline([(0, 0), (100, 0)]))
    path = [curve(fid, lines[0])]
    kw = dict(family="angle", size_angle="40x40x4", align="bl")
    _f, a = add_frame(doc, path, **kw)
    _f, b = add_frame(doc, path, mirror=True, **kw)
    assert K.volume(a[0].shape) == pytest.approx(K.volume(b[0].shape), rel=1e-9)
    ca, cb = K.mass_props(a[0].shape)["centroid"], K.mass_props(b[0].shape)["centroid"]
    # aynalama: hizalama noktası (alt sol) yolda kalır, kesit profilin X'inde (dünya Y'si) öbür tarafa geçer
    assert bbox(a)[0][1] == pytest.approx(0, abs=1e-6) and bbox(b)[0][1] == pytest.approx(0, abs=1e-6)
    assert abs(ca[1] - cb[1]) > 5 and ca[2] == pytest.approx(cb[2], abs=1e-6)


def test_profile_y_axis_follows_the_plane_of_the_path():
    # 60x40 kutu: Y (40) yolun düzleminin normaline bakar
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
    assert bbox(parts)[1][1:] == pytest.approx([20, 30], abs=1e-6)        # Y artık Front'un normali (dünya Y'si)
    _f, parts = add_frame(doc, [curve(fid, lines[0])], ref=[["axis", {"kind": "std", "name": "Z"}]], **kw)
    assert bbox(parts)[1][1:] == pytest.approx([30, 20], abs=1e-6)


# ------------------------------------------------------------------------------------------- köşeler
def test_miter_corners_meet_on_the_bisector_without_overlap():
    doc = new_doc()
    _f, parts = rect_frame(doc, corner="miter")
    assert len(parts) == 4 and all(K.is_valid(p.shape) for p in parts)
    # gönyeli eleman: hacim = alan × eksen boyu; ad içindeki boy ise uzun kenar (eksen + 2 × 20)
    assert volumes(parts) == pytest.approx([SHARP_AREA * n for n in (400, 300, 400, 300)], rel=1e-6)
    assert [p.name for p in parts] == [name("SHS 40x40x4", n) for n in (440, 340, 440, 340)]
    assert union_volume(parts) == pytest.approx(SHARP_AREA * 1400, rel=1e-6)
    lo, hi = bbox(parts)
    assert lo == pytest.approx([-20, -20, -20], abs=1e-6) and hi == pytest.approx([420, 320, 20], abs=1e-6)


def test_butt_corners_run_the_first_member_through():
    doc = new_doc()
    _f, parts = rect_frame(doc, corner="butt")
    # köşelerde önce seçilen eleman geçer: 0 iki ucunda da geçer, 3 iki ucunda da dayanır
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
    assert union_volume(parts) < sum(volumes(parts)) - 1000             # uçlar köşede üst üste biner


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
        assert K.volume(parts[0].shape) == pytest.approx(area * (300 + 24.15), rel=1e-4)    # geçen eleman
    assert K.volume(butt[1].shape) == pytest.approx(area * (200 - 24.15), rel=1e-4)
    # oyuk alın: boru, geçen borunun dış yüzeyine oturur (balık ağzı); düz kesilenden uzundur ve ona girmez
    assert K.volume(coped[1].shape) > K.volume(butt[1].shape) + 100
    assert union_volume(coped) == pytest.approx(sum(volumes(coped)), rel=1e-5)
    solid_through = K.cylinder(np.array([0.0, 0, 0]), np.array([1.0, 0, 0]), 24.15, 300 + 24.15)
    assert K.volume(K.common(coped[1].shape, solid_through)) == pytest.approx(0, abs=1e-3)
    assert K.bbox(coped[1].shape)[0][1] < 20                            # ucu borunun yanına kadar iner


def test_corner_overrides_change_single_corners():
    doc = new_doc()
    fid, (lines, pts) = add_sketch(doc, polyline(RECT, closed=True))
    path = [curve(fid, l) for l in lines]
    _f, parts = add_frame(doc, path, corner="miter", overrides=True,
                          ov_none=[sketch_vertex(doc, fid, pts[1])], **SHARP_TUBE)       # (400, 0) köşesi açık
    lo0, hi0 = bbox(parts[0])
    assert hi0[0] == pytest.approx(400, abs=1e-6) and lo0[0] == pytest.approx(-20, abs=1e-6)
    assert bbox(parts[1])[0][1] == pytest.approx(0, abs=1e-6)
    _f, parts = add_frame(doc, path, corner="miter", overrides=True, ov_butt=[sketch_vertex(doc, fid, pts[1])],
                          ov_flip=[sketch_vertex(doc, fid, pts[1])], **SHARP_TUBE)
    # (400, 0) köşesi alın ve ters: 1. eleman geçer (y = -20'ye iner), 0. eleman ona dayanır (x = 380)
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


# ------------------------------------------------------------------------------------------- teğet birleştirme
def _slot_path(s):
    """Doğru - yarım çember - doğru: uçları teğet bağlı U biçimli yol."""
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


# ------------------------------------------------------------------------------------------- yol seçimi
def test_path_from_part_edges_faces_and_vertices():
    doc = new_doc()
    box = add_box(doc, 0, 0, 300, 200, 100)
    top = next(f for f in K.faces(box.shape) if K.face_info(f)["c"][2] == pytest.approx(100))
    kw = dict(family="square", size_square="10")
    # bir yüz: dört kenarı
    face_item = ["edges", [F.make_ref(box.id, e, "edge", box.shape) for e in K.edges(top)]]
    _f, parts = add_frame(doc, [face_item], **kw)
    assert len(parts) == 4 and sum(volumes(parts)) == pytest.approx(100 * 1000, rel=1e-6)
    assert bbox(parts)[0][2] == pytest.approx(95, abs=1e-6)
    # tek kenar
    edge = next(e for e in K.edges(box.shape) if K.edge_info(e)["c"] == pytest.approx([150, 0, 100]))
    _f, parts = add_frame(doc, [["edge", F.make_ref(box.id, edge, "edge", box.shape)]], **kw)
    assert len(parts) == 1 and K.volume(parts[0].shape) == pytest.approx(100 * 300, rel=1e-6)
    # bir köşe: ona değen üç kenar
    _f, parts = add_frame(doc, [["vertex", F.make_vertex_ref(box.id, [0, 0, 100], box.shape)]], **kw)
    # üçlü gönye: üç eleman köşedeki 10 mm'lik küpü aralarında paylaşır (boşluk da çakışma da yok)
    assert len(parts) == 3 and sum(volumes(parts)) == pytest.approx(100 * (600 - 15) + 1000, rel=1e-6)
    assert union_volume(parts) == pytest.approx(sum(volumes(parts)), rel=1e-6)
    lo, hi = bbox(parts)
    assert lo == pytest.approx([-5, -5, 0], abs=1e-6) and hi == pytest.approx([300, 200, 105], abs=1e-6)


def test_sketch_vertex_selects_the_curves_that_meet_there():
    doc = new_doc()
    fid, (lines, pts) = add_sketch(doc, polyline([(0, 0), (200, 0), (200, 150), (0, 150)]))
    _f, parts = add_frame(doc, [sketch_vertex(doc, fid, pts[1])], **SHARP_TUBE)
    assert len(parts) == 2 and sum(volumes(parts)) == pytest.approx(SHARP_AREA * 350, rel=1e-6)
    # aynı eğri iki kez seçilse de (kendisi + köşesi) tek eleman olur
    _f, parts = add_frame(doc, [curve(fid, lines[0]), sketch_vertex(doc, fid, pts[0])], **SHARP_TUBE)
    assert len(parts) == 1


def test_profile_from_a_sketch_region_keeps_the_sketch_axes():
    doc = new_doc()
    # profil: orijinden kaçık 30 x 10 dikdörtgen (x: 5…35, y: 0…10), yol: Top'ta X doğrusu
    pid, _ = add_sketch(doc, polyline([(5, 0), (35, 0), (35, 10), (5, 10)], closed=True), plane="Front")
    fid, (lines, _) = add_sketch(doc, polyline([(0, 0), (100, 0)]))
    sr = doc.state.sketches[pid]
    region = ["region", F.region_ref(sr, pid, sr.regions[0])]
    _f, parts = add_frame(doc, [curve(fid, lines[0])], source="sketch", profile=[region])
    assert parts[0].name == name("Custom profile", 100.0)
    assert K.volume(parts[0].shape) == pytest.approx(300 * 100, rel=1e-9)
    lo, hi = bbox(parts)
    # çizimin X'i profilin X'i (dünya Y'si), çizimin Y'si profilin Y'si (dünya Z'si)
    assert (lo[1], hi[1], lo[2], hi[2]) == pytest.approx((5, 35, 0, 10), abs=1e-6)
    _f, error = add_frame(doc, [curve(fid, lines[0])], expect_error=True, source="sketch")
    assert "sketch region" in error


# ------------------------------------------------------------------------------------------- uç sınırları
def test_limit_frame_ends_trims_and_extends_to_planes_and_parts():
    doc = new_doc()
    wall = add_box(doc, 600, -100, 650, 100, 200)                        # x = 600…650 arasında bir duvar
    # yol Front düzleminde, z = 100 yüksekliğinde: (u, v) → (x, 0, z)
    fid, (lines, _) = add_sketch(doc, polyline([(-100, 100), (500, 100)]), plane="Front")
    path = [curve(fid, lines[0])]
    right = ["plane", {"kind": "std", "name": "Right"}]                   # x = 0 düzlemi
    _f, parts = add_frame(doc, path, limit=True, limit_start=[right], **SHARP_TUBE)
    lo, hi = bbox(parts)
    assert (lo[0], hi[0]) == pytest.approx((0, 500), abs=1e-6)            # baş kısaldı
    assert parts[0].name == name("SHS 40x40x4", 500.0)
    near = next(f for f in K.faces(wall.shape) if K.face_info(f)["c"][0] == pytest.approx(600))
    face = ["face", F.make_ref(wall.id, near, "face", wall.shape)]
    _f, parts = add_frame(doc, path, limit=True, limit_start=[right], limit_end=[face], **SHARP_TUBE)
    lo, hi = bbox(parts)
    assert (lo[0], hi[0]) == pytest.approx((0, 600), abs=1e-6)            # son, duvarın yüzüne kadar uzadı
    assert K.volume(parts[0].shape) == pytest.approx(SHARP_AREA * 600, rel=1e-6)
    _f, parts = add_frame(doc, path, limit=True, limit_end=[["part", wall.id]], **SHARP_TUBE)
    lo, hi = bbox(parts)
    assert (lo[0], hi[0]) == pytest.approx((-100, 600), abs=1e-6)         # parçaya kadar
    top = ["plane", {"kind": "std", "name": "Top"}]
    _f, error = add_frame(doc, path, expect_error=True, limit=True, limit_end=[top], **SHARP_TUBE)
    assert "parallel" in error


def test_limit_plane_at_an_angle_cuts_the_end_obliquely():
    doc = new_doc()
    fid, (lines, _) = add_sketch(doc, polyline([(-300, -300), (-100, -100)]))
    right = ["plane", {"kind": "std", "name": "Right"}]
    _f, parts = add_frame(doc, [curve(fid, lines[0])], limit=True, limit_end=[right], **SHARP_TUBE)
    # 45° eğik kesim: eksen (0, 0)'a kadar uzar; hacim = alan × eksen boyu, hiçbir nokta düzlemi geçmez
    assert K.volume(parts[0].shape) == pytest.approx(SHARP_AREA * 300 * math.sqrt(2), rel=1e-6)
    assert bbox(parts)[1][0] == pytest.approx(0, abs=1e-6)
    assert parts[0].name == name("SHS 40x40x4", 300 * math.sqrt(2) + 20)       # uzun kenar


def test_crossing_members_only_one_runs_through():
    """X birleşimi: aynı düğümde iki teğet çift. Önce seçilen geçer, öteki iki parça olarak ona dayanır."""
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
        assert union_volume(parts) == pytest.approx(sum(volumes(parts)), rel=1e-6)      # çakışma yok
    _f, parts = add_frame(doc, path, merge=False, corner="butt", **SHARP_TUBE)
    assert sorted(volumes(parts)) == pytest.approx(sorted(SHARP_AREA * n for n in (200, 200, 130, 130)), rel=1e-6)
    assert union_volume(parts) == pytest.approx(sum(volumes(parts)), rel=1e-6)
    # ikinci çizgi önce seçilirse o geçer
    _f, parts = add_frame(doc, path[2:] + path[:2], corner="butt", **SHARP_TUBE)
    assert parts[0].name == name("SHS 40x40x4", 300.0) and len(parts) == 3


# ------------------------------------------------------------------------------------------- yüzeye kilitleme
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
    # kilitsiz: Y (40) çemberin düzlem normaline bakar → yükseklik 40, yarıçap 200 ± 30
    assert bbox(free)[1] == pytest.approx([230, 230, 120], abs=1e-3)
    # kilitli: Y yüzeyin normaline (yarıçap yönüne) bakar → yarıçap 200 ± 20, yükseklik 60
    assert bbox(locked)[1] == pytest.approx([220, 220, 130], abs=1e-3)
    assert K.volume(locked[0].shape) == pytest.approx(K.volume(free[0].shape), rel=1e-3)


# ------------------------------------------------------------------------------------------- belge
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
    # ölçü değişince çerçeve yeniden kurulur
    again.replace_feature(dict(again.feature(f["id"]), params=dict(f["params"], c_t=2.0)))
    assert not again.errors
    assert sum(volumes(frame_parts(again, f))) == pytest.approx((1600 - 36 * 36) * 1400, rel=1e-6)
