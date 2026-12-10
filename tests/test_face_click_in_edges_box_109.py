"""#109: clicking a face in a Fillet's (or Chamfer's) edges box while it is open. The view showed the fillet made,
and clicks landed on what it showed: the face clicked was the rounded one, whose edges run where the rounds meet it,
set in from the part's edges by the radius. Those were looked up in the part before the fillet by position, and with
a bigger radius they were too far off: "Missing edge reference". Clearing the box (so the view showed the part
without the fillet) and clicking again was the only way round. It showed most after an edit upstream: a rectangle
added to the sketch, so the face grew and the fillet had to be told about its new edges.

The cause was wider than fillets: while a feature is open, clicks landed on what the feature is making (a point
pattern's open dialog could pick corners of the copies it had just made). Now, as in Onshape, the view shows the
parts as they were before the open feature, and that is what clicks land on; the feature's result is drawn over them,
see-through. A face clicked in an edges box is the face before the feature, and its edges are the right ones as they
are. A face click adds the edges the box hasn't got rather than toggling each on its own (which swapped the picked
ones for the others); a face the box has all of is taken out, as in Onshape."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import pytest  # noqa: E402

from freeshape import features as F, kernel as K  # noqa: E402
from freeshape.document import Document  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402
from freeshape.ui.viewport import Pick  # noqa: E402
from test_face_edge_names import _add, _block, _edit_sketch, _rect  # noqa: E402

R = 5.0                               # half the block's height: the rounds' edges are well in from the part's
SIZE = {"fillet": "radius", "chamfer": "distance"}


def _top(shape):
    """Index of the top face (the biggest face centred at z = 10)."""
    fs = [(i, f) for i, f in enumerate(K.faces(shape)) if abs(K.face_info(f)["c"][2] - 10) < 1e-6]
    return max(fs, key=lambda t: K.face_info(t[1])["area"])[0]


def _box(nurbs=False):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    box = BRepPrimAPI_MakeBox(40, 30, 10).Shape()
    if nurbs:                         # every face a freeform surface (no plane to compare by)
        from OCP.BRepBuilderAPI import BRepBuilderAPI_NurbsConvert
        box = BRepBuilderAPI_NurbsConvert(box, True).Shape()
    return box


def _imported(doc, shape):
    """The shape brought in as an Import: its faces have no names."""
    imp = doc.make_feature("import")
    brep, meta = K.pack_import([(shape, None, None, {})])
    imp["params"].update(brep=brep, meta=meta)
    doc.add_feature(imp)
    assert not doc.errors, doc.errors


def _t_rectangle(s):
    """A 46 x 16 rectangle against the block's right side: with the block, a T."""
    _rect(s, x=40, y=7, w=46, h=16)


def test_a_face_click_without_the_model_adds_what_the_box_hasnt_got():
    from PySide6.QtWidgets import QApplication
    from freeshape.ui.dialogs import SelectionField
    QApplication.instance() or QApplication([])
    refs = [{"part": "p", "type": 0, "c": [float(i), 0.0, 0.0]} for i in range(4)]
    fld = SelectionField("edges", "Edges or faces to fillet", {"edge"})
    fld.toggle(("edge", refs[1]))
    fld.toggle(("edge", refs[2]))
    fld.toggle(("edges", refs))
    assert [r for _k, r in fld.items] == [refs[1], refs[2], refs[0], refs[3]]
    fld.toggle(("edges", refs))
    assert fld.items == []


# ---------------------------------------------------------------------------------------------- in the dialog

def _window(doc=None):
    from test_nav import _window as win
    app, w, vp = win()                 # a 40 x 30 block, 10 high, from a rectangle on the Top plane
    if doc is not None:
        w._add_tab(doc)
        app.processEvents()
    return app, w, vp


def _pid(w):
    (pid,) = w.doc.state.parts
    return pid


def _picks_the_part_before(w, vp, pid):
    """Do clicks land on the part as it was before the open feature (what the view shows solid)?"""
    return vp.part_shapes[pid].IsSame(w.dialog.base_state.parts[pid].shape)


def _shows_it_made(vp, pid):
    """Is the open feature's result drawn over the part, see-through?"""
    return pid in vp.see_through and any(p == pid for p, _m, _c in vp.preview)


def _click(app, w, vp, face_index, made):
    """Click a face, once the dialog's preview has run (as it has by the time anyone clicks), checking first that
    the click lands on the part before the feature, and whether the feature's result is drawn over it."""
    w.dialog._do_preview()
    app.processEvents()
    pid = _pid(w)
    assert _picks_the_part_before(w, vp, pid)
    assert _shows_it_made(vp, pid) == made
    w.dialog.handle_pick(Pick("face", (pid, face_index(vp.part_shapes[pid]))))
    app.processEvents()


def _click_top(app, w, vp, made):
    _click(app, w, vp, _top, made)


def _picked(w):
    return len(w.dialog.fields["edges"].items)


def _preview_error(w):
    d = w.dialog
    return w.doc.preview(d.feature, d.index)[1]


def _volume(state):
    return sum(K.volume(p.shape) for p in state.parts.values())


def _whole_top(doc, feat):
    """The model with `feat` on every edge of the top face as it is before it: a fresh pick."""
    idx = doc.feature_index(feat["id"]) if doc.feature(feat["id"]) else len(doc.features)
    base = doc.state_before(idx)
    pid = next(iter(base.parts))
    shape = base.parts[pid].shape
    edges = [F.make_ref(pid, e, "edge", shape) for e in K.edges(K.faces(shape)[_top(shape)])]
    st, err = doc.preview(dict(feat, params=dict(feat["params"], edges=edges)), idx)
    assert err is None, err
    return st


@pytest.mark.parametrize("ftype", ["fillet", "chamfer"])
@pytest.mark.parametrize("imported", [False, True], ids=["extruded", "imported"])
def test_two_edges_then_the_face_gives_all_four_and_a_second_click_takes_the_face_out(ftype, imported):
    doc = None
    if imported:
        doc = Document()
        _imported(doc, _box(nurbs=True))
    app, w, vp = _window(doc)
    pid = _pid(w)
    shape = vp.part_shapes[pid]
    w.start_feature(ftype)
    app.processEvents()
    d = w.dialog
    d._set(SIZE[ftype], R)
    for e in [e for e in K.edges(K.faces(shape)[_top(shape)]) if abs(K.edge_info(e)["c"][0] - 20) < 1e-6]:
        d.handle_pick(Pick("edge", (pid, next(i for i, x in enumerate(K.edges(shape)) if x.IsSame(e)))))
    app.processEvents()
    assert _picked(w) == 2
    _click_top(app, w, vp, made=True)              # (the top, those two edges rounded over it)
    assert _picked(w) == 4                         # it used to give 6: the rounded face's edges, found again by place
    assert _preview_error(w) is None
    assert abs(_volume(w.doc.preview(d.feature, d.index)[0]) - _volume(_whole_top(w.doc, d.feature))) < 1e-6
    _click_top(app, w, vp, made=True)
    assert _picked(w) == 0                         # a face the box has all of: a second click takes it out
    w.cancel_dialog()


def test_clicking_a_face_that_grew_upstream_fillets_all_of_it():
    """The report: fillet a face, add a rectangle to the sketch so the face grows, open the fillet, click the face."""
    app, w, vp = _window()
    w.start_feature("fillet")
    app.processEvents()
    w.dialog._set("radius", R)
    _click_top(app, w, vp, made=False)             # (nothing picked yet: nothing to show)
    fid = w.dialog.feature["id"]
    w.commit_dialog()
    app.processEvents()
    assert not w.doc.errors, w.doc.errors
    sk, ex = w.doc.features[0], w.doc.features[1]
    _edit_sketch(w.doc, sk, _t_rectangle)
    sr = w.doc.state.sketches[sk["id"]]
    ex = w.doc.feature(ex["id"])
    w.doc.replace_feature(dict(ex, params=dict(ex["params"], regions=[F.region_ref(sr, sk["id"], r)
                                                                         for r in sr.regions])))
    app.processEvents()
    assert not w.doc.errors, w.doc.errors
    want = _volume(_whole_top(w.doc, w.doc.feature(fid)))
    assert abs(_volume(w.doc.state) - want) > 1.0  # the fillet still rounds only the block's old edges

    w.edit_feature(fid)
    app.processEvents()
    w.dialog.activate(w.dialog.fields["edges"])
    _click_top(app, w, vp, made=True)              # (the top, its old edges rounded over it)
    w.commit_dialog()
    app.processEvents()
    assert not w.doc.errors, w.doc.errors          # it used to be "Missing edge reference"
    assert abs(_volume(w.doc.state) - want) < 1e-6  # every edge of the T-shaped top rounded, none left sharp


# ---------------------------------------------------------------------------------- faces lying on one plane

def _frame_and_island():
    """A frame round an island, both 10 high, a groove 5 deep between them. One Extrude makes both tops, so both
    are named "<extrude>|end", and they lie on one plane."""
    doc = Document()
    s = Sketch()
    _rect(s, 0, 0, 40, 30)
    _rect(s, 5, 5, 30, 20)
    _rect(s, 12, 10, 16, 10)
    s.solve()
    sk = _add(doc, "sketch", sketch=s.to_dict())
    sr = doc.state.sketches[sk["id"]]
    regions = sorted(sr.regions, key=lambda r: -K.face_info(r)["area"])          # frame, groove, island
    _add(doc, "extrude", regions=[F.region_ref(sr, sk["id"], r) for r in regions], depth=5.0, op="new")
    _add(doc, "extrude", regions=[F.region_ref(sr, sk["id"], r) for r in (regions[0], regions[2])], depth=10.0,
         op="add")
    return doc


def _imported_frame_and_island():
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt
    groove = BRepAlgoAPI_Cut(BRepPrimAPI_MakeBox(gp_Pnt(5, 5, 5), gp_Pnt(35, 25, 11)).Shape(),
                             BRepPrimAPI_MakeBox(gp_Pnt(12, 10, 4), gp_Pnt(28, 20, 12)).Shape()).Shape()
    doc = Document()
    _imported(doc, BRepAlgoAPI_Cut(_box(), groove).Shape())
    return doc


def _tops(shape):
    """(index of the island's top, index of the frame's top): the smallest and biggest faces at z = 10."""
    fs = [(i, f) for i, f in enumerate(K.faces(shape)) if abs(K.face_info(f)["c"][2] - 10) < 1e-6]
    fs.sort(key=lambda t: K.face_info(t[1])["area"])
    return fs[0][0], fs[-1][0]


@pytest.mark.parametrize("make", [_frame_and_island, _imported_frame_and_island], ids=["extruded", "imported"])
def test_clicking_the_island_doesnt_pick_the_frame_round_it(make):
    """Both tops lie on one plane (and from one Extrude have one name): a click on the island is the island."""
    app, w, vp = _window(make())
    w.start_feature("fillet")
    app.processEvents()
    w.dialog._set("radius", 2.0)
    _click(app, w, vp, lambda sh: _tops(sh)[0], made=False)
    assert _picked(w) == 4
    _click(app, w, vp, lambda sh: _tops(sh)[0], made=True)      # (the island's top, rounded over it)
    assert _picked(w) == 0                     # the island's edges taken out
    w.cancel_dialog()


# ---------------------------------------------------------------------------------- sheet metal's edge boxes

@pytest.mark.parametrize("ftype", ["sm_flange", "sm_hem", "sm_jog"])
def test_a_face_click_in_a_sheet_metal_edges_box(ftype):
    """Flange, Hem and Jog take edges the same way: one edge picked, then the sheet's top face as shown."""
    doc = Document()
    s = Sketch()
    _rect(s, 0, 0, 80, 50)
    s.solve()
    sk = _add(doc, "sketch", sketch=s.to_dict())
    sr = doc.state.sketches[sk["id"]]
    _add(doc, "sm_base", regions=[F.region_ref(sr, sk["id"], sr.regions[0])], thickness=1.5, radius=1.5, k=0.44)
    app, w, vp = _window(doc)
    pid = _pid(w)
    shape = vp.part_shapes[pid]

    def top(sh):
        fs = [(i, f) for i, f in enumerate(K.faces(sh)) if abs(K.face_info(f)["c"][2] - 1.5) < 1e-6]
        return max(fs, key=lambda t: K.face_info(t[1])["area"])[0]
    front = next(i for i, e in enumerate(K.edges(shape)) if K.edge_line(e) is not None
                 and abs(K.edge_info(e)["c"][1]) < 1e-9 and abs(K.edge_info(e)["c"][2] - 1.5) < 1e-9)
    w.start_feature(ftype)
    app.processEvents()
    w.dialog.handle_pick(Pick("edge", (pid, front)))
    app.processEvents()
    assert _picked(w) == 1
    _click(app, w, vp, top, made=True)          # (the sheet, with the flange on that edge drawn over it)
    assert _picked(w) == 4                     # it used to give 3, then 9 on a second click
    _click(app, w, vp, top, made=True)
    assert _picked(w) == 0
    w.cancel_dialog()



# ---------------------------------------------------------------------------------- any feature, while it's open

def _corner_on_screen(vp, shape):
    """Where a box-shaped part's corner nearest the viewer is on screen."""
    import itertools
    import numpy as np
    lo, hi = K.bbox(shape)
    corners = [np.array([(lo, hi)[i][0], (lo, hi)[j][1], (lo, hi)[k][2]], float)
               for i, j, k in itertools.product((0, 1), repeat=3)]
    scr = max((vp.cam.to_screen(c) for c in corners), key=lambda q: q[2])
    return float(scr[0]), float(scr[1])


def test_an_open_pattern_cant_pick_the_copies_it_makes():
    """While a Point pattern is open, the corners of the copies it has just made can't be picked, say as more
    points for it: they aren't there before it. (They used to be: the view's clicks landed on its preview.)"""
    doc, *_ = _block(_rect)
    s = Sketch()
    for x, y in ((100.0, 0.0), (100.0, 80.0), (0.0, 80.0)):
        s.add_point_entity(s.add_point(x, y))
    s.solve()
    sk = _add(doc, "sketch", sketch=s.to_dict())
    sr = doc.state.sketches[sk["id"]]
    locs = [{"kind": "sketch_point", "sketch": sk["id"], "point": e["p"]}
            for e in sr.sketch.entities.values() if e["type"] == "point"]
    app, w, vp = _window(doc)
    seed = _pid(w)
    w.start_feature("point_pattern")
    app.processEvents()
    d = w.dialog
    d.fields["parts"].items = [("part", seed)]
    d.fields["locations"].items = [("vertex", r) for r in locs]
    d._fields_changed()
    d._do_preview()
    app.processEvents()
    st, err = w.doc.preview(d.feature, d.index)
    assert err is None, err
    copies = [pid for pid in st.parts if pid not in d.base_state.parts]
    assert len(copies) == 3
    assert all(_shows_it_made(vp, pid) for pid in copies)                 # drawn, see-through
    assert set(vp.part_shapes) == set(d.base_state.parts)                # but not what clicks land on
    vp.fit(animate=False)
    d.activate(d.fields["locations"])
    for pid in copies:
        x, y = _corner_on_screen(vp, st.parts[pid].shape)
        got = vp.pick(x, y, kinds={"vertex"})
        assert got is None or got.key[0] not in copies
        n = len(d.fields["locations"].items)
        if got is not None:
            d.handle_pick(got)
        assert all(not (k == "vertex" and r.get("part") in copies) for k, r in d.fields["locations"].items)
        assert len(d.fields["locations"].items) >= n - 1
    # the Parts list shows the copies it would make (#98), but clicking one there doesn't pick it either
    w._part_clicked(copies[0], None)
    assert d.fields["parts"].items == [("part", seed)]
    w.cancel_dialog()


@pytest.mark.parametrize("op", ["remove", "add"])
def test_editing_an_extrude_picks_the_part_before_it(op):
    """Editing a cut (or a boss): the view shows the block as it was before it, with the cut drawn over it, and a click
    on the top is the top of the block before the cut, whole."""
    doc, *_ = _block(_rect)
    s = Sketch()
    s.add_circle(s.add_point(20.0, 15.0), 5.0)
    s.solve()
    sk = _add(doc, "sketch", sketch=s.to_dict())
    sr = doc.state.sketches[sk["id"]]
    params = dict(regions=[F.region_ref(sr, sk["id"], sr.regions[0])], op=op, depth=5.0)
    if op == "remove":
        params.update(end="through", flip=True)
    else:
        params.update(offset_start=None)
    ex = _add(doc, "extrude", **params)
    app, w, vp = _window(doc)
    pid = _pid(w)
    w.edit_feature(ex["id"])
    app.processEvents()
    _click_top(app, w, vp, made=True)
    shown = vp.part_shapes[pid]
    before = w.dialog.base_state.parts[pid].shape
    assert shown.IsSame(before)
    top = K.faces(shown)[_top(shown)]
    assert abs(K.face_info(top)["area"] - 40 * 30) < 1e-6               # the whole top: no hole in it yet
    w.cancel_dialog()


@pytest.mark.parametrize("ftype", sorted(__import__("freeshape.ui.dialogs", fromlist=["SCHEMAS"]).SCHEMAS))
def test_every_feature_dialog_picks_the_parts_before_it(ftype):
    """Whatever feature is open, clicks land on the parts as they were before it, and its result (if it has one
    yet) is drawn over them, see-through."""
    app, w, vp = _window()
    w.start_feature(ftype)
    app.processEvents()
    d = w.dialog
    if d is None:
        pytest.skip(f"{ftype} has no dialog of this kind")
    d._do_preview()
    app.processEvents()
    base = d.base_state.parts
    shown = {pid for pid in base if pid not in w.doc.hidden_parts}
    assert set(vp.part_shapes) == shown
    assert all(vp.part_shapes[pid].IsSame(base[pid].shape) for pid in shown)
    assert {pid for pid, _m, _c in vp.preview} <= vp.see_through
    w.cancel_dialog()
    assert not vp.preview and not vp.see_through
