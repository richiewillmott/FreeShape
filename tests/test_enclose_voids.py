"""#101: Enclose on solid parts gives the spaces they close off — a hollow part's voids, or a pocket closed off by a
plane across it — each a solid of its own, leaving the parts' own material out. Enclose features from before keep
the old result."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import pytest  # noqa: E402

from freeshape import kernel as K  # noqa: E402
from freeshape.document import Document  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402
from test_more_features import _add, _extrude, _rect, _sketch  # noqa: E402


def _sketch_on(doc, plane_fid, build):
    s = Sketch()
    build(s)
    s.solve()
    sk = doc.make_feature("sketch")
    sk["params"].update(sketch=s.to_dict(), plane={"kind": "plane", "fid": plane_fid})
    doc.add_feature(sk)
    return sk["id"]


def _offset_plane(doc, z):
    return _add(doc, "plane", refs=[{"k": "plane", "ref": {"kind": "std", "name": "Top"}}], offset=float(z))["id"]


def _block(doc):
    """A 40 x 30 x 20 block."""
    sid, _ = _sketch(doc, _rect(0, 0, 40, 30))
    _extrude(doc, sid, depth=20.0, op="new")
    (pid,) = doc.state.parts
    return pid


def _hollow(doc):
    """The block with a closed 30 x 20 x 10 void inside it (z 5..15)."""
    pid = _block(doc)
    sid = _sketch_on(doc, _offset_plane(doc, 5), _rect(5, 5, 35, 25))
    _extrude(doc, sid, depth=10.0, op="remove")
    assert not doc.errors, doc.errors
    assert K.volume(doc.state.parts[pid].shape) == pytest.approx(24000 - 6000)
    return pid


def _volumes(doc):
    return sorted(round(K.volume(p.shape), 3) for p in doc.state.parts.values())


def test_a_hollow_part_gives_its_void():
    doc = Document()
    pid = _hollow(doc)
    _add(doc, "enclose", items=[["part", pid]], voids=True, keep_tools=True)
    assert not doc.errors, doc.errors
    assert _volumes(doc) == [6000, 18000]                 # the void, as a new part; the part itself stays


def test_a_pocket_closed_off_by_a_plane():
    doc = Document()
    pid = _block(doc)
    sid = _sketch_on(doc, _offset_plane(doc, 20), _rect(5, 5, 35, 25))
    _extrude(doc, sid, depth=15.0, op="remove", flip=True)          # an open-topped 30 x 20 x 15 pocket
    assert not doc.errors, doc.errors
    assert K.volume(doc.state.parts[pid].shape) == pytest.approx(24000 - 9000)
    rim = _offset_plane(doc, 18)                                     # across it, 2 below the rim
    _add(doc, "enclose", items=[["part", pid], ["plane", {"kind": "plane", "fid": rim}]], voids=True,
         keep_tools=True)
    assert not doc.errors, doc.errors
    assert _volumes(doc) == [30 * 20 * 13, 15000]


def test_a_part_with_nothing_closed_off_says_so():
    doc = Document()
    pid = _block(doc)
    f = _add(doc, "enclose", items=[["part", pid]], voids=True)
    assert "No space is closed off" in doc.errors[f["id"]]


def test_an_enclose_from_before_keeps_the_part_material_in():
    doc = Document()
    pid = _hollow(doc)
    f = doc.make_feature("enclose")
    f["params"] = {"items": [["part", pid]], "keep_tools": False, "op": "new", "scope": None}     # no "voids"
    doc.add_feature(f)
    assert not doc.errors, doc.errors
    assert _volumes(doc) == [18000, 24000]           # as before: the whole block, the void filled, material and all


def test_new_encloses_fill_voids_and_the_dialog_says_keep_tools():
    from freeshape.ui import dialogs as D
    assert Document().make_feature("enclose")["params"]["voids"] is True
    spec = {s.get("key"): s for s in D.SCHEMAS["enclose"]}
    assert spec["keep_tools"]["label"] == "Keep tools"
    assert spec["items"]["label"].startswith("Parts, surfaces")


def test_the_space_between_two_halves_of_a_case():
    """Two separate parts that meet all round (a case's bottom and lid) close off the space between them."""
    doc = Document()
    sid, _ = _sketch(doc, _rect(0, 0, 40, 30))
    _extrude(doc, sid, depth=10.0, op="new")                                     # bottom, z 0..10
    _extrude(doc, _sketch_on(doc, _offset_plane(doc, 10), _rect(5, 5, 35, 25)), depth=5.0, op="remove", flip=True)
    _extrude(doc, _sketch_on(doc, _offset_plane(doc, 10), _rect(0, 0, 40, 30)), depth=10.0, op="new")   # lid
    _extrude(doc, _sketch_on(doc, _offset_plane(doc, 10), _rect(5, 5, 35, 25)), depth=5.0, op="remove")
    assert not doc.errors and _volumes(doc) == [9000, 9000]
    _add(doc, "enclose", items=[["part", p] for p in doc.state.parts], voids=True, keep_tools=True)
    assert not doc.errors, doc.errors
    assert _volumes(doc) == [6000, 9000, 9000]


def test_keep_tools_off_uses_the_solid_parts_up():
    """Keep tools off: the picked parts go, leaving just the spaces they enclosed (as surfaces always did)."""
    doc = Document()
    pid = _hollow(doc)
    _add(doc, "enclose", items=[["part", pid]], voids=True, keep_tools=False)
    assert not doc.errors, doc.errors
    assert pid not in doc.state.parts and _volumes(doc) == [6000]


def test_picking_a_solid_ticks_keep_tools_unless_you_set_it():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from test_nav import _window
    app, w, vp = _window()
    pid = next(iter(w.doc.state.parts))
    w.start_feature("enclose")
    app.processEvents()
    d = w.dialog
    assert not d.feature["params"]["keep_tools"]
    d.fields["items"].items = [("part", pid)]
    d.fields["items"].changed.emit()
    assert d.feature["params"]["keep_tools"] and d.widgets["keep_tools"].isChecked()
    w.cancel_dialog()
    w.start_feature("enclose")
    app.processEvents()
    d = w.dialog
    d.widgets["keep_tools"].setChecked(True)
    d.widgets["keep_tools"].setChecked(False)              # you turned it off yourself
    d.fields["items"].items = [("part", pid)]
    d.fields["items"].changed.emit()
    assert not d.feature["params"]["keep_tools"]
    w.cancel_dialog()
