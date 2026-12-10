"""Frame trim, Gusset, End cap, Tag profile ve Cut list: her özellik ve her seçeneği (çekirdek seviyesinde)."""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402
import pytest  # noqa: E402

from freeshape import features as F, frames as FR, kernel as K, units as U  # noqa: E402

from frame_helpers import (SHARP_AREA, SHARP_TUBE, add, add_box, add_frame, add_sketch, bbox, curve,  # noqa: E402
                           edge_ref, face_towards, new_doc, parts_of, polyline, sketch_vertex)

TUBE = "SHS 40x40x4"


def name(label, length):
    return f"{label} - {U.length(length, 1)}"


def member(doc, a, b, **params):
    """a'dan b'ye tek bir eleman (kendi Frame özelliğiyle); parçasını döndürür."""
    fid, (lines, _) = add_sketch(doc, polyline([a, b]))
    _f, parts = add_frame(doc, [curve(fid, lines[0])], **{**SHARP_TUBE, **params})
    return parts[0]


def part(doc, pid):
    return doc.state.parts[pid]


def rec(doc, pid):
    return doc.state.frames[pid]


def vol(doc, pid):
    return K.volume(part(doc, pid).shape)


def sel(*parts):
    return [["part", p.id if hasattr(p, "id") else p] for p in parts]


def cross(doc, second=((200, -150), (200, 150))):
    """Yatay bir eleman ve onu delip geçen ikinci eleman."""
    return member(doc, (0, 0), (400, 0)), member(doc, *second)


# ------------------------------------------------------------------------------------------- kayıtlar
def test_frame_segments_carry_a_record_of_profile_length_and_end_angles():
    doc = new_doc()
    fid, (lines, _) = add_sketch(doc, polyline([(0, 0), (400, 0), (400, 300)]))
    _f, parts = add_frame(doc, [curve(fid, l) for l in lines], family="shs", size_shs="40x40x3")
    a, b = (rec(doc, p.id) for p in parts)
    assert a["kind"] == "segment" and a["profile"] == "SHS 40x40x3" and a["standard"] == "EN 10219"
    assert a["length"] == pytest.approx(420) and b["length"] == pytest.approx(320)
    assert sorted(a["angles"]) == pytest.approx([0, 45]) and sorted(b["angles"]) == pytest.approx([0, 45])
    origin, direction, length = FR.axis_of(a)
    assert length == pytest.approx(420) and abs(direction[0]) == pytest.approx(1)
    outer = a["outer"]()                                   # dolu dış gövde: delik yok
    assert K.volume(outer) > K.volume(parts[0].shape) * 2


def test_butt_and_square_ends_have_no_cut_angle():
    doc = new_doc()
    fid, (lines, _) = add_sketch(doc, polyline([(0, 0), (400, 0), (400, 300)]))
    _f, parts = add_frame(doc, [curve(fid, l) for l in lines], corner="butt", **SHARP_TUBE)
    assert [rec(doc, p.id)["angles"] for p in parts] == [[0, 0], [0, 0]]


# ------------------------------------------------------------------------------------------- Frame trim: gruplar
def test_trim_groups_cut_the_later_group_with_the_earlier_one():
    doc = new_doc()
    h, v = cross(doc)
    f, _ = add(doc, "frame_trim", group_1=sel(h), group_2=sel(v))
    pieces = [v] + parts_of(doc, f)
    assert len(pieces) == 2                                # ikiye bölündü: ikisi de kalır
    for p in pieces:
        assert vol(doc, p.id) == pytest.approx(SHARP_AREA * 130, rel=1e-6)       # 150 - 20
        assert part(doc, p.id).name == name(TUBE, 130)
        assert rec(doc, p.id)["length"] == pytest.approx(130) and rec(doc, p.id)["angles"] == [0, 0]
    assert vol(doc, h.id) == pytest.approx(SHARP_AREA * 400, rel=1e-6)           # ilk grup olduğu gibi kalır
    los = sorted(float(bbox(part(doc, p.id).shape)[0][1]) for p in pieces)
    assert los == pytest.approx([-150, 20])                # borunun içinde dil kalmaz: dış yüzeyde biter


def test_trim_order_decides_which_member_is_cut():
    doc = new_doc()
    h, v = cross(doc)
    f, _ = add(doc, "frame_trim", group_1=sel(v), group_2=sel(h))
    assert vol(doc, v.id) == pytest.approx(SHARP_AREA * 300, rel=1e-6)
    assert sorted(rec(doc, p.id)["length"] for p in [h] + parts_of(doc, f)) == pytest.approx([180, 180])


def test_trim_can_keep_only_the_largest_piece():
    doc = new_doc()
    h, v = cross(doc, ((200, -60), (200, 150)))            # kısa uç: 60 - 20 = 40, uzun uç: 130
    f, _ = add(doc, "frame_trim", group_1=sel(h), group_2=sel(v), keep_all=False)
    assert not parts_of(doc, f)
    assert rec(doc, v.id)["length"] == pytest.approx(130) and part(doc, v.id).name == name(TUBE, 130)
    assert float(bbox(part(doc, v.id).shape)[0][1]) == pytest.approx(20)


def test_trim_records_the_angle_of_an_oblique_cut():
    doc = new_doc()
    h, v = cross(doc, ((100, -100), (300, 100)))           # 45 derece çapraz
    f, _ = add(doc, "frame_trim", group_1=sel(h), group_2=sel(v))
    for p in [v] + parts_of(doc, f):
        angles = rec(doc, p.id)["angles"]
        assert sorted(angles) == pytest.approx([0, 45], abs=1e-6)


def test_three_groups_trim_in_order():
    doc = new_doc()
    a = member(doc, (0, 0), (400, 0))
    b = member(doc, (200, -150), (200, 150))
    c = member(doc, (100, -100), (100, 100))
    f, _ = add(doc, "frame_trim", n_groups=3, group_1=sel(a), group_2=sel(b), group_3=sel(c), keep_all=False)
    assert rec(doc, b.id)["length"] == pytest.approx(130) and rec(doc, c.id)["length"] == pytest.approx(80)
    # sayaç iki gruba indirilirse üçüncü kutu dikkate alınmaz
    doc2 = new_doc()
    a, b, c = (member(doc2, *ends) for ends in (((0, 0), (400, 0)), ((200, -150), (200, 150)),
                                                 ((100, -100), (100, 100))))
    add(doc2, "frame_trim", n_groups=2, group_1=sel(a), group_2=sel(b), group_3=sel(c), keep_all=False)
    assert rec(doc2, c.id)["length"] == pytest.approx(200)


def test_trim_group_errors():
    doc = new_doc()
    h, v = cross(doc)
    far = member(doc, (0, 500), (400, 500))
    assert "at least two groups" in add(doc, "frame_trim", expect_error=True, group_1=sel(h))[1]
    doc.delete_features([doc.features[-1]["id"]])
    assert "two groups" in add(doc, "frame_trim", expect_error=True, group_1=sel(h, v), group_2=sel(v))[1]
    doc.delete_features([doc.features[-1]["id"]])
    assert "nothing to trim" in add(doc, "frame_trim", expect_error=True, group_1=sel(h), group_2=sel(far))[1]


def test_trim_works_on_a_plain_part_too():
    doc = new_doc()
    h = member(doc, (0, 0), (400, 0))
    box = add_box(doc, 180, -100, 220, 100, 10)           # çerçeve olmayan bir parça: z 0..10
    add(doc, "frame_trim", group_1=sel(h), group_2=sel(box), keep_all=False)
    assert K.volume(part(doc, box.id).shape) == pytest.approx(40 * 80 * 10, rel=1e-6)
    assert box.id not in doc.state.frames


# ------------------------------------------------------------------------------------------- Frame trim: yüz
def wall(doc):
    """x = 300'de duran, elemanın yalnızca üst yarısını (z > 0) karşılayan bir kutu."""
    return add_box(doc, 300, -50, 350, 50, 60)


def test_trim_to_a_face_keeps_the_side_the_face_looks_at():
    doc = new_doc()
    h, box = member(doc, (0, 0), (400, 0)), None
    box = wall(doc)
    face = face_towards(doc, box, (-1, 0, 0))             # x = 300'deki yüz, -x'e bakar
    add(doc, "frame_trim", mode="face", parts=sel(h), face=[face], bounded=False)
    assert rec(doc, h.id)["length"] == pytest.approx(300) and part(doc, h.id).name == name(TUBE, 300)
    assert vol(doc, h.id) == pytest.approx(SHARP_AREA * 300, rel=1e-6)


def test_trim_to_face_boundaries_only_cuts_what_is_behind_the_face():
    doc = new_doc()
    h = member(doc, (0, 0), (400, 0))
    face = face_towards(doc, wall(doc), (-1, 0, 0))
    add(doc, "frame_trim", mode="face", parts=sel(h), face=[face], bounded=True)
    # yüz elemanın yalnızca üst yarısının önünde: alt yarı 400'e kadar kalır
    assert vol(doc, h.id) == pytest.approx(SHARP_AREA * 300 + SHARP_AREA / 2 * 100, rel=1e-6)
    assert rec(doc, h.id)["length"] == pytest.approx(400)


def test_trim_to_a_face_flipped_keeps_the_other_side():
    doc = new_doc()
    h = member(doc, (0, 0), (400, 0))
    face = face_towards(doc, wall(doc), (-1, 0, 0))
    add(doc, "frame_trim", mode="face", parts=sel(h), face=[face], bounded=False, flip=True)
    assert rec(doc, h.id)["length"] == pytest.approx(100)
    assert float(bbox(part(doc, h.id).shape)[0][0]) == pytest.approx(300)


def test_trim_to_a_plane_and_its_cut_angle():
    doc = new_doc()
    h = member(doc, (-200, 0), (200, 0))
    add(doc, "frame_trim", mode="face", parts=sel(h), face=[["plane", {"kind": "std", "name": "Right"}]])
    lo, hi = bbox(part(doc, h.id).shape)
    assert (float(lo[0]), float(hi[0])) == pytest.approx((0, 200))       # Right düzleminin normali +x: o taraf kalır
    assert rec(doc, h.id)["angles"] == [0, 0]
    # eğik eleman: düzlem ucu 45 derece keser
    d = member(doc, (-100, -100), (100, 100))
    add(doc, "frame_trim", mode="face", parts=sel(d), face=[["plane", {"kind": "std", "name": "Right"}]])
    assert sorted(rec(doc, d.id)["angles"]) == pytest.approx([0, 45])


def test_trim_to_face_errors():
    doc = new_doc()
    h = member(doc, (0, 0), (400, 0))
    face = face_towards(doc, wall(doc), (-1, 0, 0))
    assert "parts to trim" in add(doc, "frame_trim", expect_error=True, mode="face", face=[face])[1]
    doc.delete_features([doc.features[-1]["id"]])
    assert "face or plane" in add(doc, "frame_trim", expect_error=True, mode="face", parts=sel(h))[1]
    doc.delete_features([doc.features[-1]["id"]])
    away = face_towards(doc, add_box(doc, 0, 500, 50, 600, 60), (-1, 0, 0))    # elemanın önünde durmayan bir yüz
    assert "doesn't cut" in add(doc, "frame_trim", expect_error=True, mode="face", parts=sel(h), face=[away])[1]


def test_a_curved_face_trims_only_within_its_boundaries():
    doc = new_doc()
    h = member(doc, (0, 0), (400, 0))
    pipe = member(doc, (200, -100), (200, 100), family="chs", size_chs="88.9x4")
    round_face = next(f for f in K.faces(part(doc, pipe.id).shape) if K.planar_face_plane(f) is None)
    ref = ["face", F.make_ref(pipe.id, round_face, "face", part(doc, pipe.id).shape)]
    _f, why = add(doc, "frame_trim", expect_error=True, mode="face", parts=sel(h), face=[ref], bounded=False)
    assert "flat face" in why


# ------------------------------------------------------------------------------------------- Gusset
def corner(doc, kind="butt", **params):
    """(0,0) → (300,0) → (300,200) köşesi; iç köşe kenarı (280, 20, ±20) noktaları arasındadır."""
    fid, (lines, _) = add_sketch(doc, polyline([(0, 0), (300, 0), (300, 200)]))
    _f, parts = add_frame(doc, [curve(fid, l) for l in lines], corner=kind, **{**SHARP_TUBE, **params})
    return parts


def inner_edge(doc, parts):
    return edge_ref(doc, parts[1], (280, 20, -20), (280, 20, 20))


@pytest.mark.parametrize("kind", ["butt", "miter", "coped"])
def test_triangle_gusset_sits_in_the_inside_corner(kind):
    doc = new_doc()
    parts = corner(doc, kind)
    f, _ = add(doc, "gusset", edges=[inner_edge(doc, parts)], length=50.0, thickness=5.0)
    (g,) = parts_of(doc, f)
    assert K.is_valid(g.shape) and K.volume(g.shape) == pytest.approx(0.5 * 50 * 50 * 5, rel=1e-6)
    lo, hi = bbox(g.shape)
    assert lo == pytest.approx([230, 20, -2.5], abs=1e-6) and hi == pytest.approx([280, 70, 2.5], abs=1e-6)
    assert g.name == "Triangle gusset 50x50x5" and rec(doc, g.id)["kind"] == "gusset"
    for p in parts:                                        # elemanların içine girmez
        assert K.volume(K.common(g.shape, part(doc, p.id).shape)) < 1e-6


def test_rectangle_gusset():
    doc = new_doc()
    parts = corner(doc)
    f, _ = add(doc, "gusset", edges=[inner_edge(doc, parts)], type="rectangle", length=40.0, thickness=6.0)
    (g,) = parts_of(doc, f)
    assert K.volume(g.shape) == pytest.approx(40 * 40 * 6, rel=1e-6) and g.name == "Rectangle gusset 40x40x6"
    lo, hi = bbox(g.shape)
    assert lo == pytest.approx([240, 20, -3], abs=1e-6) and hi == pytest.approx([280, 60, 3], abs=1e-6)


def z_range(doc, f):
    lo, hi = bbox(parts_of(doc, f)[0].shape)
    return float(lo[2]), float(hi[2])


def test_gusset_offset_moves_it_along_the_edge():
    doc = new_doc()
    parts = corner(doc)
    edge = inner_edge(doc, parts)
    f, _ = add(doc, "gusset", edges=[edge], thickness=5.0, offset=4.0)
    g, _ = add(doc, "gusset", edges=[edge], thickness=5.0, offset=-4.0)
    assert sum(sorted([z_range(doc, f), z_range(doc, g)]), ()) == pytest.approx((-6.5, -1.5, 1.5, 6.5))


def test_gusset_aligned_with_an_end_of_the_edge_and_flipped():
    doc = new_doc()
    parts = corner(doc)
    edge = inner_edge(doc, parts)
    a, _ = add(doc, "gusset", edges=[edge], thickness=5.0, position="aligned")
    b, _ = add(doc, "gusset", edges=[edge], thickness=5.0, position="aligned", flip=True)
    assert sum(sorted([z_range(doc, a), z_range(doc, b)]), ()) == pytest.approx((-20, -15, 15, 20))
    c, _ = add(doc, "gusset", edges=[edge], thickness=5.0, position="aligned", offset=3.0)
    assert z_range(doc, c) in (pytest.approx((-17, -12)), pytest.approx((12, 17)))
    assert z_range(doc, c)[0] * z_range(doc, a)[0] > 0     # aynı uçtan, içeri doğru kaymış


def test_gusset_aligned_with_a_picked_entity():
    doc = new_doc()
    parts = corner(doc)
    edge = inner_edge(doc, parts)
    shape = part(doc, parts[1].id).shape
    top = ["vertex", F.make_vertex_ref(parts[1].id, [280, 20, 20], shape)]
    f, _ = add(doc, "gusset", edges=[edge], thickness=5.0, position="aligned", align_to=[top])
    assert z_range(doc, f) == pytest.approx((15, 20))
    f, _ = add(doc, "gusset", edges=[edge], thickness=5.0, position="aligned", align_to=[top], offset=5.0)
    assert z_range(doc, f) == pytest.approx((10, 15))
    side = face_towards(doc, parts[1], (0, 0, -1))        # elemanın z = -20 yüzü
    f, _ = add(doc, "gusset", edges=[edge], thickness=5.0, position="aligned", align_to=[side])
    assert z_range(doc, f) == pytest.approx((-20, -15))
    _f, why = add(doc, "gusset", expect_error=True, edges=[edge], thickness=5.0, position="aligned",
                  align_to=[top], flip=True)
    assert "off the end" in why


def test_gusset_on_several_edges_and_errors():
    doc = new_doc()
    fid, (lines, _) = add_sketch(doc, polyline([(0, 0), (300, 0), (300, 200), (0, 200)], closed=True))
    _f, parts = add_frame(doc, [curve(fid, l) for l in lines], corner="butt", **SHARP_TUBE)
    edges = [edge_ref(doc, parts[1], (280, 20, -20), (280, 20, 20)),
             edge_ref(doc, parts[2], (280, 180, -20), (280, 180, 20))]     # bu köşede üstteki eleman dayanır
    f, _ = add(doc, "gusset", edges=edges)
    assert len(parts_of(doc, f)) == 2
    assert "Select a straight edge" in add(doc, "gusset", expect_error=True)[1]
    doc.delete_features([doc.features[-1]["id"]])
    assert "more than 0" in add(doc, "gusset", expect_error=True, edges=edges[:1], thickness=0.0)[1]
    doc.delete_features([doc.features[-1]["id"]])
    outside = edge_ref(doc, parts[0], (-20, -20, -20), (-20, -20, 20))        # dış köşe: guse konmaz
    assert "inside corner" in add(doc, "gusset", expect_error=True, edges=[outside])[1]


def test_gusset_needs_flat_faces_and_a_joined_corner():
    doc = new_doc()
    fid, (lines, _) = add_sketch(doc, polyline([(0, 0), (300, 0), (300, 200)]))
    _f, parts = add_frame(doc, [curve(fid, l) for l in lines], corner="butt", family="chs", size_chs="48.3x3.2")
    ring = next(e for e in K.edges(part(doc, parts[1].id).shape) if K.edge_line(e) is None)
    ref = ["edge", F.make_ref(parts[1].id, ring, "edge", part(doc, parts[1].id).shape)]
    assert "straight edge" in add(doc, "gusset", expect_error=True, edges=[ref])[1]
    doc2 = new_doc()
    parts = corner(doc2, "none")                           # köşe tipi None: elemanlar birbirine dayanmaz
    loose = edge_ref(doc2, parts[1], (280, 0, -20), (280, 0, 20))
    assert "inside corner" in add(doc2, "gusset", expect_error=True, edges=[loose])[1]


# ------------------------------------------------------------------------------------------- End cap
def bar(doc, **params):
    p = member(doc, (0, 0), (300, 0), **params)
    return p, face_towards(doc, p, (1, 0, 0))


def cap_of(doc, f):
    (c,) = parts_of(doc, f)
    return c


def x_range(shape):
    lo, hi = bbox(shape)
    return float(lo[0]), float(hi[0])


def test_end_cap_matches_the_profile():
    doc = new_doc()
    p, end = bar(doc)
    f, _ = add(doc, "end_cap", faces=[end], thickness=3.0)
    c = cap_of(doc, f)
    assert K.volume(c.shape) == pytest.approx(40 * 40 * 3, rel=1e-6) and x_range(c.shape) == pytest.approx((300, 303))
    assert c.name == "End cap 40x40x3" and rec(doc, c.id)["kind"] == "end_cap"
    assert rec(doc, p.id)["length"] == pytest.approx(300)              # eleman olduğu gibi kalır


def test_end_cap_offset_larger_and_smaller():
    doc = new_doc()
    _p, end = bar(doc)
    big, _ = add(doc, "end_cap", faces=[end], thickness=3.0, offset=2.0)
    small, _ = add(doc, "end_cap", faces=[end], thickness=3.0, offset=2.0, offset_flip=True)
    assert K.volume(cap_of(doc, big).shape) == pytest.approx((1600 + 4 * 40 * 2 + math.pi * 4) * 3, rel=1e-4)
    assert K.volume(cap_of(doc, small).shape) == pytest.approx(36 * 36 * 3, rel=1e-6)
    assert cap_of(doc, big).name == "End cap 44x44x3" and cap_of(doc, small).name == "End cap 36x36x3"
    assert "negative" in add(doc, "end_cap", expect_error=True, faces=[end], offset=-1.0)[1]


def test_end_cap_flipped_goes_into_the_segment_and_shortens_it():
    doc = new_doc()
    p, end = bar(doc)
    f, _ = add(doc, "end_cap", faces=[end], thickness=3.0, flip=True)
    assert x_range(cap_of(doc, f).shape) == pytest.approx((297, 300))
    assert x_range(part(doc, p.id).shape) == pytest.approx((0, 297))
    assert rec(doc, p.id)["length"] == pytest.approx(297) and part(doc, p.id).name == name(TUBE, 297)
    assert K.volume(K.common(cap_of(doc, f).shape, part(doc, p.id).shape)) < 1e-6


@pytest.mark.parametrize("corner, size, area", [
    ("none", 0.0, 48.3 ** 2), ("fillet", 5.0, 48.3 ** 2 - (4 - math.pi) * 25), ("chamfer", 5.0, 48.3 ** 2 - 50)])
def test_rectangle_end_cap_and_its_corner_treatments(corner, size, area):
    doc = new_doc()
    _p, end = bar(doc, family="chs", size_chs="48.3x3.2")
    f, _ = add(doc, "end_cap", faces=[end], type="rectangle", thickness=4.0, corner=corner, corner_size=size or 3.0)
    c = cap_of(doc, f)
    assert K.volume(c.shape) == pytest.approx(area * 4, rel=1e-5) and c.name == "End cap 48.3x48.3x4"
    lo, hi = bbox(c.shape)
    assert lo == pytest.approx([300, -24.15, -24.15], abs=1e-6) and hi == pytest.approx([304, 24.15, 24.15], abs=1e-6)


def test_rectangle_end_cap_rejects_a_corner_that_does_not_fit():
    doc = new_doc()
    _p, end = bar(doc)
    _f, why = add(doc, "end_cap", expect_error=True, faces=[end], type="rectangle", corner="fillet",
                  corner_size=25.0)
    assert "corner size" in why


def test_circle_end_cap_covers_the_profile():
    doc = new_doc()
    _p, end = bar(doc)
    f, _ = add(doc, "end_cap", faces=[end], type="circle", thickness=3.0)
    r = math.hypot(20, 20)
    assert K.volume(cap_of(doc, f).shape) == pytest.approx(math.pi * r * r * 3, rel=1e-5)
    g, _ = add(doc, "end_cap", faces=[end], type="circle", thickness=3.0, offset=2.0, offset_flip=True)
    assert K.volume(cap_of(doc, g).shape) == pytest.approx(math.pi * (r - 2) ** 2 * 3, rel=1e-5)


def test_internal_end_cap_plugs_the_tube():
    doc = new_doc()
    p, end = bar(doc)
    f, _ = add(doc, "end_cap", faces=[end], type="internal", thickness=3.0, offset=0.5, inset=2.0)
    c = cap_of(doc, f)
    assert K.volume(c.shape) == pytest.approx(31 * 31 * 3, rel=1e-6) and x_range(c.shape) == pytest.approx((295, 298))
    assert c.name == "Internal end cap 31x31x3"
    assert K.volume(K.common(c.shape, part(doc, p.id).shape)) < 1e-6           # boşluğun içinde, duvara değmeden
    g, _ = add(doc, "end_cap", faces=[end], type="internal", thickness=3.0)   # boşluksuz, uçla aynı hizada
    assert K.volume(cap_of(doc, g).shape) == pytest.approx(32 * 32 * 3, rel=1e-6)
    assert x_range(cap_of(doc, g).shape) == pytest.approx((297, 300))


def test_end_cap_errors():
    doc = new_doc()
    solid, end = bar(doc, family="square", size_square="20")
    assert "end faces" in add(doc, "end_cap", expect_error=True)[1]
    doc.delete_features([doc.features[-1]["id"]])
    assert "hollow profile" in add(doc, "end_cap", expect_error=True, faces=[end], type="internal")[1]
    doc.delete_features([doc.features[-1]["id"]])
    assert "more than 0" in add(doc, "end_cap", expect_error=True, faces=[end], thickness=0.0)[1]
    doc.delete_features([doc.features[-1]["id"]])
    pipe = member(doc, (0, 200), (300, 200), family="chs", size_chs="48.3x3.2")
    wall_face = next(f for f in K.faces(part(doc, pipe.id).shape) if K.planar_face_plane(f) is None)
    ref = ["face", F.make_ref(pipe.id, wall_face, "face", part(doc, pipe.id).shape)]
    assert "flat end faces" in add(doc, "end_cap", expect_error=True, faces=[ref])[1]


def test_end_caps_on_both_ends_and_on_a_mitred_end():
    doc = new_doc()
    p = member(doc, (0, 0), (300, 0))
    ends = [face_towards(doc, p, (1, 0, 0)), face_towards(doc, p, (-1, 0, 0))]
    f, _ = add(doc, "end_cap", faces=ends, thickness=3.0, flip=True)
    assert len(parts_of(doc, f)) == 2 and rec(doc, p.id)["length"] == pytest.approx(294)
    doc2 = new_doc()
    a, b = corner(doc2, "miter")
    miter = face_towards(doc2, a, (1, 1, 0))               # gönye yüzü
    g, _ = add(doc2, "end_cap", faces=[miter], thickness=2.0)
    assert K.volume(cap_of(doc2, g).shape) == pytest.approx(40 * 40 * math.sqrt(2) * 2, rel=1e-5)


# ------------------------------------------------------------------------------------------- Tag profile
def profile_sketch(doc):
    """Front düzleminde 30x20 dolu dikdörtgen profil; (çizim no, bölge öğesi, nokta numaraları)."""
    fid, (_lines, pts) = add_sketch(doc, polyline([(0, 0), (30, 0), (30, 20), (0, 20)], closed=True), plane="Front")
    sr = doc.state.sketches[fid]
    return fid, ["region", F.region_ref(sr, fid, sr.regions[0])], pts


def tagged(doc, **params):
    fid, region, pts = profile_sketch(doc)
    tag, _ = add(doc, "tag_profile", profile=[region], **params)
    path, (lines, _) = add_sketch(doc, polyline([(100, 100), (200, 100)]))
    return fid, region, pts, tag, [curve(path, lines[0])]


def test_tag_gives_the_profile_its_name_standard_and_columns():
    doc = new_doc()
    fid, region, _pts, _tag, path = tagged(
        doc, standard="ACME 30x20", description="Solid bar 30x20", n_columns=2,
        col_1_header="Material", col_1_value="S235", col_2_header="Finish", col_2_value="Galvanised")
    assert doc.state.profile_tags[fid]["columns"] == [["Material", "S235"], ["Finish", "Galvanised"]]
    _f, parts = add_frame(doc, path, source="sketch", profile=[region])
    r = rec(doc, parts[0].id)
    assert parts[0].name == name("Solid bar 30x20", 100) and r["profile"] == "Solid bar 30x20"
    assert r["standard"] == "ACME 30x20" and r["columns"] == {"Material": "S235", "Finish": "Galvanised"}


def test_untagged_and_partly_tagged_profiles():
    doc = new_doc()
    fid, region, _pts = profile_sketch(doc)
    path, (lines, _) = add_sketch(doc, polyline([(100, 100), (200, 100)]))
    _f, parts = add_frame(doc, [curve(path, lines[0])], source="sketch", profile=[region])
    assert parts[0].name == name("Custom profile", 100) and rec(doc, parts[0].id)["standard"] == ""
    doc2 = new_doc()
    _fid, region, _pts, _tag, path = tagged(doc2, standard="ACME 30x20")           # tanım boş: standart ad olur
    _f, parts = add_frame(doc2, path, source="sketch", profile=[region])
    assert parts[0].name == name("ACME 30x20", 100)


def test_tag_alignment_points_and_hidden_default_points():
    doc = new_doc()
    fid, region, pts = profile_sketch(doc)
    corner_pt = sketch_vertex(doc, fid, pts[2])            # çizimde (30, 20)
    add(doc, "tag_profile", profile=[region], points=[corner_pt], default_points=False)
    assert doc.state.profile_tags[fid]["points"] == [pytest.approx([30, 20])]
    path, (lines, _) = add_sketch(doc, polyline([(100, 100), (200, 100)]))
    path = [curve(path, lines[0])]
    params = dict(source="sketch", profile=[region])
    assert [v for v, _l in FR.align_options(doc.state, params)] == ["origin", "centroid", "tag:0"]
    assert FR.align_options(doc.state, dict(source="library"))[2][0] == "tl"
    _f, parts = add_frame(doc, path, align="tag:0", **params)
    lo, hi = bbox(parts[0].shape)                          # profilin (30, 20) köşesi yolda: gövde yolun bir yanında
    assert sorted(np.round(hi - lo, 6).tolist()) == [20, 30, 100]
    spans = sorted([(round(float(lo[k] - c), 6), round(float(hi[k] - c), 6)) for k, c in ((1, 100), (2, 0))])
    assert spans == [(-30.0, 0.0), (-20.0, 0.0)]
    _f, why = add_frame(doc, path, expect_error=True, align="tl", **params)
    assert "hides the default alignment points" in why
    doc.delete_features([doc.features[-1]["id"]])
    _f, why = add_frame(doc, path, expect_error=True, align="corner:0", **params)      # köşeler de gizlenir
    assert "hides the default alignment points" in why
    doc.delete_features([doc.features[-1]["id"]])
    _f, why = add_frame(doc, path, expect_error=True, align="tag:3", **params)
    assert "alignment point" in why


def test_alignment_at_a_picked_sketch_point_of_the_profile():
    doc = new_doc()
    fid, region, pts = profile_sketch(doc)
    path, (lines, _) = add_sketch(doc, polyline([(100, 100), (200, 100)]))
    path = [curve(path, lines[0])]
    params = dict(source="sketch", profile=[region])
    corner_pt = sketch_vertex(doc, fid, pts[2])                                # çizimde (30, 20)

    def spans(parts):
        lo, hi = bbox(parts[0].shape)
        return sorted([(round(float(lo[k] - c), 6) + 0.0, round(float(hi[k] - c), 6) + 0.0)
                       for k, c in ((1, 100), (2, 0))])

    labels = [lab for v, lab in FR.align_options(doc.state, params) if v.startswith("corner:")]
    assert labels == ["Corner 1 (0, 20)", "Corner 2 (30, 20)", "Corner 3 (0, 0)", "Corner 4 (30, 0)"]
    _f, parts = add_frame(doc, path, align="corner:1", **params)               # listeden: (30, 20) köşesi yolda
    assert spans(parts) == [(-30.0, 0.0), (-20.0, 0.0)]
    _f, parts = add_frame(doc, path, align="bl", align_at=[corner_pt], **params)   # seçilen nokta listedekinin yerine
    assert spans(parts) == [(-30.0, 0.0), (-20.0, 0.0)]
    _f, parts = add_frame(doc, path, align_at=[corner_pt], align_offset=True, align_dx=30.0, align_dy=20.0, **params)
    assert spans(parts) == [(0.0, 20.0), (0.0, 30.0)]                          # ofsetle köşe yerine orijin yolda
    _f, mirrored = add_frame(doc, path, align_at=[corner_pt], mirror=True, **params)
    _f, by_box = add_frame(doc, path, align="tl", mirror=True, **params)       # aynalı kesitte o köşe sol üstte
    assert np.allclose(bbox(mirrored), bbox(by_box), atol=1e-6)
    # kütüphane profilinde seçilen nokta kullanılmaz
    _f, a = add_frame(doc, path, align_at=[corner_pt], **SHARP_TUBE)
    _f, b = add_frame(doc, path, **SHARP_TUBE)
    assert np.allclose(bbox(a), bbox(b), atol=1e-6)
    other, (_l, opts) = add_sketch(doc, polyline([(0, 0), (5, 5)]), plane="Top")
    _f, why = add_frame(doc, path, expect_error=True, align_at=[sketch_vertex(doc, other, opts[1])], **params)
    assert "isn't on the profile's sketch plane" in why


def test_default_points_stay_available_with_a_tag():
    doc = new_doc()
    fid, region, pts, _tag, path = tagged(doc, description="Bar")
    params = dict(source="sketch", profile=[region])
    values = [v for v, _l in FR.align_options(doc.state, params)]
    assert "tl" in values and "mc" in values and not any(v.startswith("tag:") for v in values)
    _f, parts = add_frame(doc, path, align="bl", **params)
    lo, hi = bbox(parts[0].shape)
    assert float(lo[2]) == pytest.approx(0) and float(hi[2]) == pytest.approx(20)


def test_tag_errors():
    doc = new_doc()
    fid, region, pts = profile_sketch(doc)
    assert "sketch profile to tag" in add(doc, "tag_profile", expect_error=True)[1]
    doc.delete_features([doc.features[-1]["id"]])
    _f, why = add(doc, "tag_profile", expect_error=True, profile=[region], n_columns=2, col_1_header="A",
                  col_1_value="1", col_2_header="a", col_2_value="2")
    assert "twice" in why
    doc.delete_features([doc.features[-1]["id"]])
    _f, why = add(doc, "tag_profile", expect_error=True, profile=[region], n_columns=1, col_1_value="1")
    assert "no header" in why
    doc.delete_features([doc.features[-1]["id"]])
    _f, why = add(doc, "tag_profile", expect_error=True, profile=[region], n_columns=1, col_1_header="Length",
                  col_1_value="1")
    assert "own columns" in why
    doc.delete_features([doc.features[-1]["id"]])
    other, (_l, opts) = add_sketch(doc, polyline([(0, 0), (5, 5)]), plane="Top")
    off = sketch_vertex(doc, other, opts[1])               # başka düzlemde bir nokta
    _f, why = add(doc, "tag_profile", expect_error=True, profile=[region], points=[off])
    assert "sketch plane" in why
    doc.delete_features([doc.features[-1]["id"]])
    add(doc, "tag_profile", profile=[region], n_columns=3, col_1_header="A", col_1_value="1")   # boş satırlar atlanır
    assert doc.state.profile_tags[fid]["columns"] == [["A", "1"]]


# ------------------------------------------------------------------------------------------- Cut list
RECT = [(0, 0), (400, 0), (400, 300), (0, 300)]


def rect_frame(doc, **params):
    fid, (lines, _pts) = add_sketch(doc, polyline(RECT, closed=True))
    return add_frame(doc, [curve(fid, l) for l in lines], **params)


def table(doc, f):
    return doc.state.cut_lists[f["id"]]


def cells(doc, f, column):
    return [row["cells"].get(column) for row in table(doc, f)["rows"]]


def test_cut_list_groups_equal_segments():
    doc = new_doc()
    _f, parts = rect_frame(doc, family="shs", size_shs="40x40x3")
    f, _ = add(doc, "cut_list")
    t = table(doc, f)
    assert t["name"] == f["name"] == "Cut list 1"
    assert t["columns"] == ["Item", "Qty", "Length", "Angle 1", "Angle 2", "Description", "Standard"]
    assert cells(doc, f, "Item") == [1, 2] and cells(doc, f, "Qty") == [2, 2]
    assert cells(doc, f, "Length") == pytest.approx([440, 340])
    assert cells(doc, f, "Angle 1") == [45, 45] and cells(doc, f, "Angle 2") == [45, 45]
    assert cells(doc, f, "Description") == ["SHS 40x40x3"] * 2 and cells(doc, f, "Standard") == ["EN 10219"] * 2
    assert [sorted(row["parts"]) for row in t["rows"]] == [sorted([parts[0].id, parts[2].id]),
                                                          sorted([parts[1].id, parts[3].id])]


def test_cut_list_leaves_out_columns_nobody_filled_in():
    doc = new_doc()
    rect_frame(doc, **SHARP_TUBE)                          # özel ölçü: standardı yok
    f, _ = add(doc, "cut_list")
    assert table(doc, f)["columns"] == ["Item", "Qty", "Length", "Angle 1", "Angle 2", "Description"]


def test_cut_list_of_selected_frames_only():
    doc = new_doc()
    _f, parts = rect_frame(doc, **SHARP_TUBE)
    f, _ = add(doc, "cut_list", all=False, frames=sel(parts[0], parts[1]))
    assert cells(doc, f, "Qty") == [1, 1] and cells(doc, f, "Length") == pytest.approx([440, 340])
    assert "Select the frames" in add(doc, "cut_list", expect_error=True, all=False)[1]
    assert "no frames" in add(new_doc(), "cut_list", expect_error=True)[1]


def test_cut_list_includes_gussets_end_caps_and_tag_columns():
    doc = new_doc()
    fid, region, _pts, _tag, path = tagged(doc, description="Bar 30x20", standard="ACME", n_columns=1,
                                           col_1_header="Material", col_1_value="S235")
    _f, bars = add_frame(doc, path, source="sketch", profile=[region])
    parts = corner(doc)
    add(doc, "gusset", edges=[inner_edge(doc, parts)])
    add(doc, "end_cap", faces=[face_towards(doc, parts[1], (0, 1, 0))], thickness=3.0)
    f, _ = add(doc, "cut_list")
    t = table(doc, f)
    assert t["columns"][-1] == "Material" and "Standard" in t["columns"]
    by = {row["cells"]["Description"]: row["cells"] for row in t["rows"]}
    assert by["Bar 30x20"]["Material"] == "S235" and by["Bar 30x20"]["Standard"] == "ACME"
    assert by["Triangle gusset 50x50x5"]["Material"] == "Not set" and "Length" not in by["Triangle gusset 50x50x5"]
    assert by["End cap 40x40x3"]["Qty"] == 1 and by["End cap 40x40x3"]["Standard"] == "Not set"
    assert by[TUBE]["Qty"] == 1 if TUBE in by else True
    text = FR.table_text(t)
    assert text.splitlines()[0].split("\t")[:3] == ["Item", "Qty", "Length (mm)"]
    assert "Triangle gusset 50x50x5" in text and "\t\t" in text          # guse'nin boyu boş


def test_cut_list_column_overrides():
    doc = new_doc()
    _f, parts = rect_frame(doc, **SHARP_TUBE)
    f, _ = add(doc, "cut_list", n_overrides=1, ov_1_column="Material", ov_1_value="S355")
    assert table(doc, f)["columns"][-1] == "Material" and cells(doc, f, "Material") == ["S355", "S355"]
    # yalnızca seçilen eleman: ötekiler "Not set" olur ve satırı ayrılır
    g, _ = add(doc, "cut_list", n_overrides=1, ov_1_column="Material", ov_1_value="S355", ov_1_all=False,
               ov_1_frames=sel(parts[0]))
    assert cells(doc, g, "Material") == ["S355", "Not set", "Not set"] and cells(doc, g, "Qty") == [1, 2, 1]
    # yerleşik bir metin sütunu da değiştirilebilir (başlık büyük-küçük harfe bakmaz)
    h, _ = add(doc, "cut_list", n_overrides=2, ov_1_column="description", ov_1_value="Rail",
               ov_2_column="Standard", ov_2_value="In-house")
    assert cells(doc, h, "Description") == ["Rail", "Rail"] and cells(doc, h, "Standard") == ["In-house"] * 2
    # değeri olmayan sütun gösterilmez; sayaçtan sonraki satırlar dikkate alınmaz
    k, _ = add(doc, "cut_list", n_overrides=1, ov_1_column="Note", ov_1_value="", ov_2_column="X", ov_2_value="1")
    assert table(doc, k)["columns"] == ["Item", "Qty", "Length", "Angle 1", "Angle 2", "Description"]
    for column in ("Length", "qty", "Angle 1", "Item"):
        _f, why = add(doc, "cut_list", expect_error=True, n_overrides=1, ov_1_column=column, ov_1_value="1")
        assert "can't be overridden" in why
        doc.delete_features([doc.features[-1]["id"]])
    _f, why = add(doc, "cut_list", expect_error=True, n_overrides=1, ov_1_value="1")
    assert "no column" in why


def test_cut_list_column_order_and_hidden_columns():
    doc = new_doc()
    rect_frame(doc, family="shs", size_shs="40x40x3")
    f, _ = add(doc, "cut_list", order=["Description", "Item", "Nope"], hidden=["Angle 2", "Standard"])
    t = table(doc, f)
    assert t["all_columns"] == ["Description", "Item", "Qty", "Length", "Angle 1", "Angle 2", "Standard"]
    assert t["columns"] == ["Description", "Item", "Qty", "Length", "Angle 1"] and t["hidden"] == ["Angle 2", "Standard"]
    lines = FR.table_text(t, ",").splitlines()
    assert lines[0] == "Description,Item,Qty,Length (mm),Angle 1" and lines[1] == "SHS 40x40x3,1,2,440,45°"
    assert FR.table_text(t, ",", "in").splitlines()[0].endswith("Length (in),Angle 1")
    assert FR.cell_text("Length", 254.0, "in") == "10"


def test_cut_list_follows_trims_and_end_caps():
    doc = new_doc()
    h, v = cross(doc)
    add(doc, "frame_trim", group_1=sel(h), group_2=sel(v))
    add(doc, "end_cap", faces=[face_towards(doc, h, (1, 0, 0))], thickness=5.0, flip=True)
    f, _ = add(doc, "cut_list")
    rows = {row["cells"]["Description"] + str(row["cells"].get("Length")): row["cells"]["Qty"]
            for row in table(doc, f)["rows"]}
    assert rows == {f"{TUBE}395.0": 1, f"{TUBE}130.0": 2, "End cap 40x40x5None": 1}


# ------------------------------------------------------------------------------------------- kayıtların taşınması
def test_moved_copied_mirrored_and_patterned_members_stay_frames():
    doc = new_doc()
    h = member(doc, (0, 0), (400, 0))
    add(doc, "move", parts=[h.id], dx=0.0, dy=100.0, dz=0.0)
    origin, direction, length = FR.axis_of(rec(doc, h.id))
    assert origin[1] == pytest.approx(100) and length == pytest.approx(400)       # eksen parçayla taşındı
    cp, _ = add(doc, "move", parts=[h.id], dx=0.0, dy=100.0, dz=0.0, copy=True)
    (copy,) = parts_of(doc, cp)
    assert rec(doc, copy.id)["length"] == pytest.approx(400) and FR.axis_of(rec(doc, copy.id))[0][1] == pytest.approx(200)
    mr, _ = add(doc, "mirror", parts=[h.id], plane={"kind": "std", "name": "Front"}, op="new")
    (mirrored,) = parts_of(doc, mr)
    assert mirrored.name == name(TUBE, 400) and FR.axis_of(rec(doc, mirrored.id))[0][1] == pytest.approx(-100)
    pt, _ = add(doc, "linear_pattern", parts=[h.id], direction={"kind": "std", "name": "Z"}, count=3, spacing=100.0,
                op="new")
    assert len(parts_of(doc, pt)) == 2 and all(p.id in doc.state.frames for p in parts_of(doc, pt))
    f, _ = add(doc, "cut_list")
    assert cells(doc, f, "Qty") == [5] and cells(doc, f, "Length") == pytest.approx([400])


def test_a_moved_member_trims_from_where_it_is_now():
    doc = new_doc()
    h, v = cross(doc)
    add(doc, "move", parts=[h.id], dx=0.0, dy=50.0, dz=0.0)            # yatay eleman y = 50'ye taşındı
    f, _ = add(doc, "frame_trim", group_1=sel(h), group_2=sel(v))
    lengths = sorted(rec(doc, p.id)["length"] for p in [v] + parts_of(doc, f))
    assert lengths == pytest.approx([80, 180])             # 150 - 70 ve 150 + 30
    assert vol(doc, v.id) + vol(doc, parts_of(doc, f)[0].id) == pytest.approx(SHARP_AREA * 260, rel=1e-6)


def test_cut_list_measures_a_member_another_feature_shortened():
    doc = new_doc()
    h = member(doc, (0, 0), (400, 0))
    box = add_box(doc, 350, -50, 450, 50, 60)
    cut = doc.make_feature("boolean")
    cut["params"].update(op="subtract", tools=[box.id], targets=[h.id])
    doc.add_feature(cut)
    assert not doc.errors, doc.errors
    f, _ = add(doc, "cut_list")
    assert cells(doc, f, "Length") == pytest.approx([400])             # alt yarısı hâlâ 400'e uzanıyor
    sid, _ = add_sketch(doc, polyline([(300, -50), (500, -50), (500, 50), (300, 50)], closed=True), plane="Top")
    sr = doc.state.sketches[sid]
    ex = doc.make_feature("extrude")
    ex["params"].update(regions=[F.region_ref(sr, sid, sr.regions[0])], end="through", second=True, end2="through",
                        op="remove", scope=[h.id])
    doc.add_feature(ex)
    assert not doc.errors, doc.errors
    g, _ = add(doc, "cut_list")
    assert cells(doc, g, "Length") == pytest.approx([300])


def test_frame_tools_survive_save_and_load(tmp_path):
    doc = new_doc()
    h, v = cross(doc)
    add(doc, "frame_trim", group_1=sel(h), group_2=sel(v))
    add(doc, "end_cap", faces=[face_towards(doc, h, (1, 0, 0))])
    f, _ = add(doc, "cut_list", n_overrides=1, ov_1_column="Material", ov_1_value="S235")
    before = FR.table_text(table(doc, f))
    path = str(tmp_path / "frame.fshape")
    doc.save(path)
    from freeshape.document import Document
    again = Document.load(path)
    assert not again.errors and FR.table_text(again.state.cut_lists[f["id"]]) == before
    assert sorted(p.name for p in again.state.parts.values()) == sorted(p.name for p in doc.state.parts.values())
