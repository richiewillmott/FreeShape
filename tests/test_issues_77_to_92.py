"""Second round of otaolafranc's reports: #77 (start offset / draft with a Direction), #80 (hole head and nut pocket
on a curved face), #84 (fillet without tangent propagation, Boolean keep tools / offset), #87 (mate connector
realign), #89 (plane from a sketch line and point), #90 (no stray edge on a split circle), #91 (a plane or flat face
as a direction)."""
import math
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np  # noqa: E402

from freeshape import kernel as K  # noqa: E402
from freeshape import features as F  # noqa: E402
from freeshape.document import Document  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402


def _sketch(doc, plane, build):
    s = Sketch()
    out = build(s)
    s.solve()
    f = doc.make_feature("sketch")
    f["params"].update(plane=plane, sketch=s.to_dict())
    doc.add_feature(f)
    return f["id"], out


def _square(s, x0=0, y0=0, w=20):
    p = [s.add_point(x0, y0), s.add_point(x0 + w, y0), s.add_point(x0 + w, y0 + w), s.add_point(x0, y0 + w)]
    for a, b in zip(p, p[1:] + p[:1]):
        s.add_line(a, b)


def _extrude(doc, sk, **kw):
    e = doc.make_feature("extrude")
    sr = doc.state.sketches[sk]
    e["params"].update(regions=[F.region_ref(sr, sk, r) for r in kw.pop("regions", sr.regions[:1])], **kw)
    doc.add_feature(e)
    return e


def _slanted_line(doc):
    fid, lid = _sketch(doc, {"kind": "std", "name": "Front"},
                       lambda s: s.add_line(s.add_point(0, 0), s.add_point(10, 10)))
    return {"kind": "sketch_line", "sketch": fid, "line": lid}


# ---------------------------------------------------------------- #77 / #91 extrude direction
def test_start_offset_slides_along_the_direction():
    doc = Document()
    sk, _ = _sketch(doc, {"kind": "std", "name": "Top"}, _square)
    d = _slanted_line(doc)
    _extrude(doc, sk, op="new", depth=25.0, own_direction=True, direction=d, start_offset=True, start_dist=5.0)
    assert not doc.errors, doc.errors
    lo, hi = K.bbox(next(iter(doc.state.parts.values())).shape)
    s = 5 / math.sqrt(2)                            # 5 along a 45° line: as much across as up
    assert abs(lo[2] - s) < 1e-6 and abs(lo[0] - s) < 1e-6


def test_draft_works_with_a_direction():
    doc = Document()
    sk, _ = _sketch(doc, {"kind": "std", "name": "Top"}, _square)
    _extrude(doc, sk, op="new", depth=25.0, own_direction=True, direction=_slanted_line(doc), draft=True,
             draft_angle=5.0)
    assert not doc.errors, doc.errors
    v = K.volume(next(iter(doc.state.parts.values())).shape)
    assert 0 < v < 20 * 20 * 25 / math.sqrt(2)     # narrowed by the draft


def test_a_plane_or_flat_face_is_a_direction():
    doc = Document()
    sk, _ = _sketch(doc, {"kind": "std", "name": "Top"}, _square)
    e = _extrude(doc, sk, op="new", depth=10.0, own_direction=True,
                 direction={"kind": "plane_normal", "plane": {"kind": "std", "name": "Top"}})
    assert not doc.errors, doc.errors
    lo, hi = K.bbox(next(iter(doc.state.parts.values())).shape)
    assert abs(hi[2] - lo[2] - 10) < 1e-6
    pid = next(iter(doc.state.parts))
    shape = doc.state.parts[pid].shape
    top = next(f for f in K.faces(shape) if np.allclose(K.face_info(f).get("n", [0, 0, 0]), [0, 0, 1]))
    _a, d = F.resolve_axis(doc.state, {"kind": "face_normal", "face": F.make_ref(pid, top, "face", shape)})
    assert np.allclose(np.abs(d), [0, 0, 1])
    # a plane in the sketch plane's own direction set can't be used: Front's normal lies in Top
    doc.remove_feature(e["id"]) if hasattr(doc, "remove_feature") else None
    doc2 = Document()
    sk2, _ = _sketch(doc2, {"kind": "std", "name": "Top"}, _square)
    _extrude(doc2, sk2, op="new", depth=10.0, own_direction=True,
             direction={"kind": "plane_normal", "plane": {"kind": "std", "name": "Front"}})
    assert doc2.errors


# ---------------------------------------------------------------- #80 hole on a curved face
def _disc_with_side_point(**hole):
    doc = Document()
    _sketch(doc, {"kind": "std", "name": "Top"}, lambda s: s.add_circle(s.add_point(0, 0), 40))
    sk = doc.features[-1]["id"]
    _extrude(doc, sk, op="new", depth=10.0)
    pl = doc.make_feature("plane")
    pl["params"].update(type="offset", refs=[{"k": "plane", "ref": {"kind": "std", "name": "Right"}}], offset=50.0)
    doc.add_feature(pl)

    def pt(s):
        q = s.add_point(0, 5)
        s.add_point_entity(q)
        return q
    fid, q = _sketch(doc, {"kind": "plane", "fid": pl["id"]}, pt)
    sr = doc.state.sketches[fid]
    h = doc.make_feature("hole")
    h["params"].update(points=[F.sketch_point_ref(sr, fid, q)], **hole)
    doc.add_feature(h)
    return doc, next(iter(doc.state.parts.values())).shape


def test_counterbore_starts_where_the_hole_goes_into_a_curved_part():
    doc, shape = _disc_with_side_point(style="counterbore")
    assert not doc.errors, doc.errors
    # M4 counterbore: 8 across, 4.4 deep — from where all of it is in the disc (x = √(40² − 4²) ≈ 39.8)
    inner = math.sqrt(40 ** 2 - 4 ** 2)
    assert not K.material_at(shape, np.array([inner - 4.0, 3.5, 5.0]))
    assert K.material_at(shape, np.array([inner - 5.0, 3.5, 5.0]))
    # and nothing is left closed in over it
    assert not K.material_at(shape, np.array([39.85, 3.5, 5.0]))


def test_start_from_sketch_plane_keeps_the_old_way():
    doc, shape = _disc_with_side_point(style="counterbore", start_from_sketch=True)
    assert not doc.errors, doc.errors
    assert K.material_at(shape, np.array([37.0, 3.5, 5.0]))      # the counterbore stayed out in the air


def test_nut_pocket_at_the_far_end_is_a_whole_nut_deep():
    doc, shape = _disc_with_side_point(nut="hex", nut_from="end")
    assert not doc.errors, doc.errors
    # M4 hex nut 7 across the flats, 3.2 thick: its corners are 4.04 out, and there the disc is √(40² − 4.04²) in
    inner = math.sqrt(40 ** 2 - (7 / math.sqrt(3)) ** 2)
    assert not K.material_at(shape, np.array([-(inner - 3.1), 3.0, 5.0]))
    assert K.material_at(shape, np.array([-(inner - 3.4), 3.0, 5.0]))
    assert not K.material_at(shape, np.array([-39.85, 3.0, 5.0]))    # open to the outside


# ---------------------------------------------------------------- #84 fillet without tangent propagation
def _bent_bar():
    doc = Document()

    def build(s):
        P = s.add_point
        a, b, c, d = P(0, 0), P(60, 0), P(80, 20), P(80, 60)
        e, f, g, h = P(77, 60), P(77, 20), P(60, 3), P(0, 3)
        cc = P(60, 20)
        s.add_line(a, b)
        s.add_arc(cc, b, c)
        s.add_line(c, d)
        s.add_line(d, e)
        s.add_line(e, f)
        s.add_arc(cc, g, f)
        s.add_line(g, h)
        s.add_line(h, a)
    sk, _ = _sketch(doc, {"kind": "std", "name": "Front"}, build)
    _extrude(doc, sk, op="new", depth=10.0)
    return doc


def _fillet_straight_edge(z):
    doc = _bent_bar()
    pid = next(iter(doc.state.parts))
    shape = doc.state.parts[pid].shape
    e = next(e for e in K.edges(shape) if "p0" in K.edge_info(e)
             and abs(abs(K.edge_info(e)["p0"][0] - K.edge_info(e)["p1"][0]) - 60) < 1e-6
             and abs(K.edge_info(e)["p0"][2] - z) < 1e-6 and abs(K.edge_info(e)["p0"][1]) < 1e-6)
    f = doc.make_feature("fillet")
    f["params"].update(edges=[F.make_ref(pid, e, "edge", shape)], radius=2.0, tangent=False)
    doc.add_feature(f)
    return doc, K.volume(shape) - K.volume(doc.state.parts[pid].shape)


def test_no_propagation_fails_where_the_edge_bends_back_into_the_part_as_onshape():
    doc, _gone = _fillet_straight_edge(0.0)          # the outside of the bend
    assert doc.errors


def test_no_propagation_rounds_just_the_straight_edge_on_the_inside_of_the_bend():
    doc, gone = _fillet_straight_edge(3.0)
    assert not doc.errors, doc.errors
    assert abs(gone - (4 - math.pi) * 60) < 1e-3     # the round's corner along the straight 60 mm only


# ---------------------------------------------------------------- #84 boolean
def _two_blocks():
    doc = Document()
    sk, _ = _sketch(doc, {"kind": "std", "name": "Top"}, lambda s: _square(s, 0, 0, 40))
    _extrude(doc, sk, op="new", depth=10.0)
    sk, _ = _sketch(doc, {"kind": "std", "name": "Top"}, lambda s: _square(s, 10, 10, 10))
    _extrude(doc, sk, op="new", depth=20.0)
    return doc, list(doc.state.parts)


def test_union_keep_tools():
    doc, ids = _two_blocks()
    b = doc.make_feature("boolean")
    b["params"].update(op="union", tools=ids, keep_tools=True)
    doc.add_feature(b)
    assert not doc.errors, doc.errors
    vols = sorted(round(K.volume(p.shape)) for p in doc.state.parts.values())
    assert vols == [2000, 16000, 17000]


def test_subtract_with_an_offset():
    doc, ids = _two_blocks()
    b = doc.make_feature("boolean")
    b["params"].update(op="subtract", tools=[ids[1]], targets=[ids[0]], offset=True, offset_all=True,
                       offset_dist=1.0)
    doc.add_feature(b)
    assert not doc.errors, doc.errors
    gone = 16000 - K.volume(doc.state.parts[ids[0]].shape)
    assert 1400 < gone < 1440                        # 12 x 12 x 10, less its rounded corners


# ---------------------------------------------------------------- #87 mate connector realign
def test_mate_connector_axes_realign():
    doc = Document()
    mc = doc.make_feature("mate_connector")
    mc["params"].update(align_z={"kind": "std", "name": "X"},
                        align_x={"kind": "plane_normal", "plane": {"kind": "std", "name": "Front"}})
    doc.add_feature(mc)
    assert not doc.errors, doc.errors
    fr = doc.state.connectors[mc["id"]]
    assert np.allclose(fr["z"], [1, 0, 0])
    assert np.allclose(np.abs(fr["x"]), [0, 1, 0])


# ---------------------------------------------------------------- #89 plane from a sketch line and a point
def test_plane_through_a_sketch_line_and_point():
    doc = Document()
    ids = {}

    def build(s):
        ids["l"] = s.add_line(s.add_point(0, 0), s.add_point(30, 10))
        ids["p"] = s.add_point(10, 20)
        s.add_point_entity(ids["p"])
    fid, _ = _sketch(doc, {"kind": "std", "name": "Top"}, build)
    sr = doc.state.sketches[fid]
    pl = doc.make_feature("plane")
    pl["params"].update(refs=[
        {"k": "edge", "ref": {"kind": "sketch_curve", "sketch": fid, "entity": ids["l"], "type": int(K.GeomAbs_Line)}},
        {"k": "vertex", "ref": F.sketch_point_ref(sr, fid, ids["p"])}])
    doc.add_feature(pl)
    assert not doc.errors, doc.errors
    n = doc.state.planes[pl["id"]].normal
    assert abs(abs(float(n @ np.array([30, 10, 0]) / math.hypot(30, 10))) - 1) < 1e-6


# ---------------------------------------------------------------- #90 a circle's start point isn't an edge
def test_split_circle_wall_is_one_face():
    doc = Document()

    def build(s):
        s.add_circle(s.add_point(0, 0), 40)
        for x in (-10, 10):
            s.add_line(s.add_point(x, -50), s.add_point(x, 50))
    sk, _ = _sketch(doc, {"kind": "std", "name": "Front"}, build)
    sr = doc.state.sketches[sk]
    _extrude(doc, sk, op="new", depth=10.0, separate=True, regions=sr.regions)
    assert not doc.errors, doc.errors
    for part in doc.state.parts.values():
        round_faces = [f for f in K.faces(part.shape) if K.face_axis(f) is not None]
        assert len(round_faces) == (1 if len(K.faces(part.shape)) == 4 else 2)


# ---------------------------------------------------------------- the dialogs (#86 Split, #88 sketch plane)
def test_split_dialog_takes_several_tools():
    sys.path.insert(0, os.path.dirname(__file__))
    from test_nav import _window
    from freeshape.ui.viewport import Pick
    app, w, vp = _window()
    w.start_feature("split")
    app.processEvents()
    d = w.dialog
    d.handle_pick(Pick("part", (next(iter(w.doc.state.parts)),)))
    d.activate(d.fields["tools"])
    for name in ("Top", "Right"):
        vp.pick_handler(Pick("plane", ("std", name)))
        app.processEvents()
    assert [t["ref"]["name"] for t in d.feature["params"]["tools"]] == ["Top", "Right"]
    w.cancel_dialog()


def test_sketch_plane_can_be_picked_again_after_its_x():
    sys.path.insert(0, os.path.dirname(__file__))
    from test_nav import _window
    from freeshape.ui.viewport import Pick
    app, w, vp = _window()
    vp.set_selection([Pick("plane", ("std", "Top"))])
    w.start_sketch()
    app.processEvents()
    assert w.sketcher is not None
    fld = w.dialog.plane_field
    fld.clear()                                       # the ✕
    app.processEvents()
    assert w.sketcher is None and vp.pick_handler is not None
    vp.pick_handler(Pick("plane", ("std", "Right")))
    app.processEvents()
    assert w.sketcher is not None
    assert w.sk_ctx["feature"]["params"]["plane"] == {"kind": "std", "name": "Right"}
    w.cancel_sketch()


# ---------------------------------------------------------------- after 2.9.0: hidden parts (#80, #96), #93, #95
def test_auto_merge_leaves_hidden_parts_alone():
    sys.path.insert(0, os.path.dirname(__file__))
    from test_nav import _window
    app, w, vp = _window()
    pid = next(iter(w.doc.state.parts))
    w.doc.hidden_parts = {pid}
    sk = w.doc.features[0]["id"]
    sr = w.doc.state.sketches[sk]
    w.start_feature("extrude")
    app.processEvents()
    d = w.dialog
    d.fields["profiles"].toggle(("region", F.region_ref(sr, sk, sr.regions[0])))
    app.processEvents()
    d._auto_op()
    assert d.feature["params"]["op"] == "new" and not d.feature["params"].get("scope")
    w.cancel_dialog()


def test_hole_drills_and_measures_only_its_parts():
    doc = Document()
    sk, _ = _sketch(doc, {"kind": "std", "name": "Top"}, lambda s: _square(s, -20, -20, 40))
    _extrude(doc, sk, op="new", depth=25.0)                                # the taller one
    _extrude(doc, sk, op="new", depth=20.0)                                # the one to drill
    tall, short = list(doc.state.parts)

    def pt(s):
        q = s.add_point(5, 5)
        s.add_point_entity(q)
        return q
    fid, q = _sketch(doc, {"kind": "std", "name": "Top"}, pt)
    h = doc.make_feature("hole")
    h["params"].update(points=[F.sketch_point_ref(doc.state.sketches[fid], fid, q)], nut="hex", nut_from="end",
                       scope=[short])
    doc.add_feature(h)
    assert not doc.errors, doc.errors
    assert K.material_at(doc.state.parts[tall].shape, np.array([8.0, 5.0, 18.0]))     # not drilled
    s_ = doc.state.parts[short].shape
    assert not K.material_at(s_, np.array([8.0, 5.0, 17.0]))         # a whole M4 nut (3.2) down from its top
    assert K.material_at(s_, np.array([8.0, 5.0, 16.6]))


def test_new_hole_drills_the_visible_parts():
    sys.path.insert(0, os.path.dirname(__file__))
    from test_nav import _window
    app, w, vp = _window()
    pid = next(iter(w.doc.state.parts))
    sk = w.doc.features[0]["id"]
    e = w.doc.make_feature("extrude")
    sr = w.doc.state.sketches[sk]
    e["params"].update(regions=[F.region_ref(sr, sk, sr.regions[0])], depth=12, op="new")
    w.doc.add_feature(e)
    other = next(i for i in w.doc.state.parts if i != pid)
    w.doc.hidden_parts = {pid}
    w.start_feature("hole")
    app.processEvents()
    assert w.dialog.feature["params"]["scope"] == [other]
    w.cancel_dialog()


def test_feature_preview_does_not_hide_lines_from_picking():
    sys.path.insert(0, os.path.dirname(__file__))
    from test_nav import _window
    app, w, vp = _window()
    sk = w.doc.features[0]["id"]
    sr = w.doc.state.sketches[sk]
    w.start_feature("extrude")
    app.processEvents()
    d = w.dialog
    d.fields["profiles"].toggle(("region", F.region_ref(sr, sk, sr.regions[0])))
    d._do_preview()
    app.processEvents()
    assert vp.see_through == set(w.doc.state.parts)               # the part it adds to (made or changed by it)
    w.cancel_dialog()
    assert vp.see_through == set()


def test_sketch_on_a_face_has_its_origin_where_the_world_origin_is():
    sys.path.insert(0, os.path.dirname(__file__))
    from test_nav import _window
    from freeshape.ui.viewport import Pick
    from freeshape.ui.dialogs import pick_to_item
    app, w, vp = _window()
    pid = next(iter(w.doc.state.parts))
    shape = w.doc.state.parts[pid].shape
    top = next(i for i, f in enumerate(K.faces(shape)) if np.allclose(K.face_info(f).get("n", [0, 0, 0]), [0, 0, 1]))
    item = pick_to_item(vp, Pick("face", (pid, top)), {"plane", "sketch_plane"})
    assert np.allclose(item[1]["origin"], [0, 0, 10])              # above the origin, not the face's middle
    item = pick_to_item(vp, Pick("face", (pid, top)), {"plane"})
    assert np.allclose(item[1]["origin"], [20, 15, 10])            # other planes: still the face's middle


# ---------------------------------------------------------------- #102: a whole part as a Split tool
def test_split_with_a_surface_part_inside_the_solid():
    for keep in (True, False):
        doc = Document()
        sk, _ = _sketch(doc, {"kind": "std", "name": "Top"}, lambda s: _square(s, 0, 0, 40))
        _extrude(doc, sk, op="new", depth=20.0)
        box = next(iter(doc.state.parts))
        shape = doc.state.parts[box].shape
        bottom = next(f for f in K.faces(shape) if np.allclose(K.face_info(f).get("n", [0, 0, 0]), [0, 0, -1]))
        off = doc.make_feature("offset_surface")
        off["params"].update(faces=[F.make_ref(box, bottom, "face", shape)], distance=2.0, flip=True)
        doc.add_feature(off)
        surf = next(i for i in doc.state.parts if i != box)
        sp = doc.make_feature("split")
        sp["params"].update(type="part", parts=[box], tools=[{"kind": "part", "ref": surf, "both": True}],
                            keep_tools=keep)
        doc.add_feature(sp)
        assert not doc.errors, doc.errors
        vols = sorted(round(K.volume(p.shape)) for p in doc.state.parts.values() if K.solids(p.shape))
        assert vols == [3200, 28800]                   # a 2 mm slab and the rest
        assert (surf in doc.state.parts) == keep       # Keep tools off: the surface is used up


def test_split_dialog_takes_a_part_from_the_parts_list():
    sys.path.insert(0, os.path.dirname(__file__))
    from test_nav import _window
    from freeshape.ui.viewport import Pick
    app, w, vp = _window()
    pid = next(iter(w.doc.state.parts))
    w.start_feature("split")
    app.processEvents()
    d = w.dialog
    d.activate(d.fields["tools"])
    w._part_clicked(pid, None)
    app.processEvents()
    assert d.feature["params"]["tools"][0]["kind"] == "part" and d.feature["params"]["tools"][0]["ref"] == pid
    w.cancel_dialog()
