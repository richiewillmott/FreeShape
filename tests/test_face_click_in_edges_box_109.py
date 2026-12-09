"""#109: clicking a face in a Fillet's (or Chamfer's) edges box while it is open. The view shows the fillet made, so
the face clicked was the rounded one, whose edges run where the rounds meet it, set in from the part's edges by the
radius. Those were looked up in the part before the fillet by position, and with a bigger radius they were too far
off: "Missing edge reference". Clearing the box (so the view showed the part without the fillet) and clicking again
was the only way round. It showed most after an edit upstream: a rectangle added to the sketch, so the face grew and
the fillet had to be told about its new edges.

Now the face clicked is found in the part before the fillet (by its name, or for a face without one by the surface it
lies on) and its edges are taken from there. A face click adds the edges the box hasn't got, matching the picks
already in it by the edge each finds now, rather than toggling each edge on its own (which swapped the picked ones
for the others); a face the box has all of is taken out, as in Onshape."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import pytest  # noqa: E402

from freeshape import features as F, kernel as K, naming as N  # noqa: E402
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


def _bottom(shape):
    return next(f for f in K.faces(shape) if abs(K.face_info(f)["c"][2]) < 1e-6)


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


# ---------------------------------------------------------------------------------------------- the model side

def _block_and_fillet(doc_and_part):
    """The part before and after a fillet on every edge of its top face."""
    doc, pid, shape = doc_and_part
    top = K.faces(shape)[_top(shape)]
    _add(doc, "fillet", edges=[F.make_ref(pid, e, "edge", shape) for e in K.edges(top)], radius=R)
    return shape, doc.state.parts[pid].shape


def _extruded():
    doc, *_ = _block(_rect)
    (pid,) = doc.state.parts
    return doc, pid, doc.state.parts[pid].shape


def _imported_doc(nurbs):
    doc = Document()
    _imported(doc, _box(nurbs))
    (pid,) = doc.state.parts
    return doc, pid, doc.state.parts[pid].shape


@pytest.mark.parametrize("make", [_extruded, lambda: _imported_doc(False), lambda: _imported_doc(True)],
                         ids=["extruded (named faces)", "imported", "imported, freeform faces"])
def test_face_before_finds_the_face_a_fillet_trimmed(make):
    before, after = _block_and_fillet(make())
    top_before = K.faces(before)[_top(before)]
    got = N.face_before(after, K.faces(after)[_top(after)], before)
    assert got is not None and got.IsSame(top_before)
    assert N.face_before(after, _bottom(after), before).IsSame(_bottom(before))    # one the fillet didn't touch
    # the rounds: between the sides (now 0 to 10 - R high) and the top
    rounds = [f for f in K.faces(after) if 10 - R + 1e-6 < K.face_info(f)["c"][2] < 10 - 1e-6]
    assert rounds
    assert all(N.face_before(after, f, before) is None for f in rounds)   # made by the fillet: none before it


def test_refs_finding_matches_an_old_pick_by_the_edge_it_finds_now():
    doc, f, e, _ = _block(_rect)
    (pid,) = doc.state.parts
    shape = doc.state.parts[pid].shape
    right = next(x for x in K.edges(K.faces(shape)[_top(shape)]) if abs(K.edge_info(x)["c"][0] - 40) < 1e-6)
    old = F.make_ref(pid, right, "edge", shape)                     # the top's right edge, 30 long
    gone = dict(old, name="nothing|here", c=[500.0, 500.0, 500.0])  # a pick whose edge is no longer there
    _edit_sketch(doc, f, _t_rectangle)
    sr = doc.state.sketches[f["id"]]
    ex = doc.feature(e["id"])
    doc.replace_feature(dict(ex, params=dict(ex["params"], regions=[F.region_ref(sr, f["id"], r)
                                                                       for r in sr.regions])))
    assert not doc.errors, doc.errors
    shape = doc.state.parts[pid].shape
    edges = K.edges(K.faces(shape)[_top(shape)])
    found = F.refs_finding(doc.state, [old, gone], edges)
    pieces = [i for i in range(len(edges)) if found[i]]
    assert len(pieces) == 2 and all(found[i] == {0} for i in pieces)  # the T splits it: both pieces are that pick
    assert all(abs(K.edge_info(edges[i])["c"][0] - 40) < 1e-6 for i in pieces)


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


def _shows_it_made(w, vp, pid):
    """Does the view show the open feature made (the part different from the part before it)?"""
    return not vp.part_shapes[pid].IsSame(w.dialog.base_state.parts[pid].shape)


def _click(app, w, vp, face_index, made):
    """Click a face as the view shows it, once the dialog's preview has run (as it has by the time anyone clicks),
    checking first whether the view shows the feature made: when it does, the face clicked is the rounded one."""
    w.dialog._do_preview()
    app.processEvents()
    pid = _pid(w)
    assert _shows_it_made(w, vp, pid) == made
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
    _click_top(app, w, vp, made=True)              # (the top as shown: those two edges rounded)
    assert _picked(w) == 4                         # it used to give 6: rounded face's edges, found again by place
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
    _click_top(app, w, vp, made=True)              # (the top as shown, its old edges rounded)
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
def test_face_before_tells_apart_faces_on_one_plane(make):
    doc = make()
    (pid,) = doc.state.parts
    before = doc.state.parts[pid].shape
    island, frame = (K.faces(before)[i] for i in _tops(before))
    _add(doc, "fillet", edges=[F.make_ref(pid, e, "edge", before) for e in K.edges(island)], radius=2.0)
    after = doc.state.parts[pid].shape
    island2, frame2 = (K.faces(after)[i] for i in _tops(after))
    assert N.face_before(after, island2, before).IsSame(island)      # it used to give the frame's top
    assert N.face_before(after, frame2, before).IsSame(frame)


def test_clicking_the_island_doesnt_pick_the_frame_round_it():
    app, w, vp = _window(_frame_and_island())
    w.start_feature("fillet")
    app.processEvents()
    w.dialog._set("radius", 2.0)
    _click(app, w, vp, lambda sh: _tops(sh)[0], made=False)
    assert _picked(w) == 4
    _click(app, w, vp, lambda sh: _tops(sh)[0], made=True)      # (the island's top as shown, rounded)
    assert _picked(w) == 0                     # the island's edges taken out; it used to add the frame's 8 instead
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
    _click(app, w, vp, top, made=True)          # (the sheet as shown, with the flange on that edge)
    assert _picked(w) == 4                     # it used to give 3, then 9 on a second click
    _click(app, w, vp, top, made=True)
    assert _picked(w) == 0
    w.cancel_dialog()

