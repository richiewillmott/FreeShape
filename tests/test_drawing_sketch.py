"""Sketches drawn straight on the drawing sheet: storage in DrawingDoc, undo, files and exports."""
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from freeshape import drawing as DW  # noqa: E402
from freeshape.drawing import DrawingDoc, export_dxf  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402


def rect_sketch(w=50.0, h=30.0):
    sk = Sketch()
    a = sk.add_point(0, 0)
    b = sk.add_point(w, 0)
    c = sk.add_point(w, h)
    d = sk.add_point(0, h)
    for p, q in ((a, b), (b, c), (c, d), (d, a)):
        sk.add_line(p, q)
    return sk


def add_sketch(g, pos=(100.0, 80.0), sk=None):
    entry = {"id": g.new_id("sk"), "pos": list(pos), "sketch": (sk or rect_sketch()).to_dict()}
    g.sketches.append(entry)
    return entry


def test_sheet_sketch_is_stored_and_counts_as_content():
    g = DrawingDoc()
    assert g.sketches == [] and g.is_empty()
    e = add_sketch(g)
    assert not g.is_empty()
    assert g.sketch(e["id"]) == e
    assert g.sketch("nope") is None


def test_sketch_ids_do_not_collide_with_views_or_annots():
    g = DrawingDoc()
    g.sketches.append({"id": "sk1", "pos": [0, 0], "sketch": {}})
    assert g.new_id("sk") != "sk1"
    ids = {g.new_id("sk"), g.new_id("v"), g.new_id("a")}
    assert len(ids) == 3 and "sk1" not in {g.new_id("sk")}


def test_sketch_survives_save_and_reopen(tmp_path):
    g = DrawingDoc()
    e = add_sketch(g)
    path = str(tmp_path / "sheet_sketch.fdwg")
    g.save(path)
    g2 = DrawingDoc.load(path)
    assert len(g2.sketches) == 1
    assert g2.sketches[0]["id"] == e["id"]
    assert g2.sketches[0]["pos"] == [100.0, 80.0]          # back at the same place on the sheet
    assert g2.sketches[0]["sketch"] == e["sketch"]
    # the id counter was restored past the sketch's number
    assert g2.new_id("sk") != e["id"]


def test_old_file_without_sketches_opens():
    g = DrawingDoc()
    add_sketch(g)
    d = json.loads(g.to_json())
    del d["sketches"]                                      # a drawing saved before sheet sketches existed
    g2 = DrawingDoc.from_dict(d, refresh=False)
    assert g2.sketches == [] and g2.is_empty()
    # and an old in-memory undo snapshot (no "sketches" key) restores too
    g3 = DrawingDoc()
    add_sketch(g3)
    g3._restore(json.dumps({"sheet": g3.sheet, "title": g3.title, "views": [], "annots": [], "source": None}))
    assert g3.sketches == []


def test_sketch_undo_redo_and_delete():
    g = DrawingDoc()
    g.checkpoint()
    add_sketch(g)                                          # (the controller checkpoints when the sketch is closed)
    assert len(g.sketches) == 1
    g.undo()
    assert g.sketches == [] and g.is_empty()
    g.redo()
    assert len(g.sketches) == 1
    sid = g.sketches[0]["id"]
    g.delete([sid])                                        # delete() checkpoints itself, so it comes back
    assert g.sketches == []
    g.undo()
    assert [s["id"] for s in g.sketches] == [sid]


def test_moving_a_sketch_changes_only_its_position():
    g = DrawingDoc()
    e = add_sketch(g)
    before = json.loads(json.dumps(e["sketch"]))
    e["pos"] = (np.asarray(e["pos"], float) + np.array([7.0, -3.0])).tolist()
    assert e["sketch"] == before
    items = g.items_by_owner()[e["id"]]
    xs = [x for it in items for x, _y in it[3]]
    assert abs(min(xs) - 107.0) < 1e-9


def test_sketch_items_are_printable_geometry_at_the_sheet_position():
    g = DrawingDoc()
    sk = rect_sketch()
    c = sk.add_point(25, 15)
    sk.add_circle(c, 10)
    a = sk.add_point(-20, -20)
    b = sk.add_point(70, 60)
    sk.add_line(a, b, construction=True)                   # construction: never printed
    sk.add_point_entity(sk.add_point(5, 5))                # a sketch point: never printed
    e = add_sketch(g, sk=sk)
    by = g.items_by_owner()
    assert e["id"] in by
    items = by[e["id"]]
    assert items and all(it[0] == "poly" and it[1] == "SKETCH" and it[2] == e["id"] for it in items)
    assert len(items) == 5                                 # the rectangle's 4 lines and the circle
    pts = np.array([p for it in items for p in it[3]])
    assert np.allclose(pts.min(axis=0), [100.0, 80.0])     # offset by the sketch's position
    assert np.allclose(pts.max(axis=0), [150.0, 110.0])
    assert e["id"] in {it[2] for it in g.items()}          # the flattened list (exports, thumbnail) has it too


def _dxf_points(doc):
    """(x, y) of every vertex of the entities on the SKETCH layer."""
    pts = []
    for e in doc.modelspace():
        if e.dxf.layer != "SKETCH":
            continue
        if e.dxftype() in ("LINE", "ARC"):
            pts += [tuple(e.dxf.start)[:2], tuple(e.dxf.end)[:2]]
        elif e.dxftype() == "LWPOLYLINE":
            pts += [tuple(q)[:2] for q in e.get_points("xy")]
        elif e.dxftype() in ("POLYLINE",):
            pts += [tuple(v.dxf.location)[:2] for v in e.vertices]
    return pts


def test_sketch_exports_to_dxf_in_the_right_size(tmp_path):
    g = DrawingDoc()
    add_sketch(g)                                          # a 50x30 rectangle at (100, 80) on the paper
    p12 = str(tmp_path / "sheet12.dxf")
    DW._export_dxf_r12(g, p12)                             # the plain R12 writer (used without ezdxf)
    txt = open(p12, encoding="ascii").read().replace("\r\n", "\n")
    assert "SKETCH" in txt
    try:
        import ezdxf
    except ImportError:
        return
    path = str(tmp_path / "sheet.dxf")
    export_dxf(g, path)                                    # paper millimetres, as the sheet prints
    doc = ezdxf.readfile(path)
    assert "SKETCH" in [layer.dxf.name for layer in doc.layers]
    pts = np.array(_dxf_points(doc))
    assert len(pts)
    assert np.allclose(pts.min(axis=0), [100.0, 80.0], atol=1e-6)
    assert np.allclose(pts.max(axis=0), [150.0, 110.0], atol=1e-6)
