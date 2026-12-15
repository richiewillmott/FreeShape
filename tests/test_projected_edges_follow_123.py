"""#123: an edge projected into a sketch (the Use tool) follows the part when the part changes, as in Onshape — the
issue's steps: a 10 x 10 square extruded, a second sketch projecting one of its edges, then the square made 15 x 15."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np  # noqa: E402
import pytest  # noqa: E402

from freeshape import features as F, kernel as K  # noqa: E402
from freeshape.document import Document  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402
from freeshape.sketch_links import follow_links, project_edge  # noqa: E402
from freeshape.ui.viewport import Pick  # noqa: E402


def _window(make_sketch):
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication.instance() or QApplication([])
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.No)
    os.environ["FREESHAPE_NO_PLUGINS"] = "1"
    from freeshape.ui.mainwindow import MainWindow
    doc = Document()
    f = doc.make_feature("sketch")
    f["params"]["sketch"] = make_sketch().to_dict()
    doc.add_feature(f)
    sr = doc.state.sketches[f["id"]]
    e = doc.make_feature("extrude")
    e["params"].update(regions=[F.region_ref(sr, f["id"], sr.regions[0])], depth=10, op="new")
    doc.add_feature(e)
    doc.hidden_features |= {"Top", "Front", "Right"}
    w = MainWindow()
    w.resize(1200, 800)
    w._add_tab(doc)
    app.processEvents()
    return app, w, w.viewport, doc, f


def _square(size=10.0):
    s = Sketch()
    p = [s.add_point(0, 0), s.add_point(size, 0), s.add_point(size, size), s.add_point(0, size)]
    for a, b in zip(p, p[1:] + p[:1]):
        s.add_line(a, b)
    s.solve()
    return s


def _disc(r=5.0):
    s = Sketch()
    s.add_circle(s.add_point(20, 20), r)
    s.solve()
    return s


def _edge_at(vp, c):
    for pid, shape in vp.part_shapes.items():
        for i, e in enumerate(K.edges(shape)):
            if np.allclose(K.edge_info(e)["c"], c, atol=1e-6):
                return pid, i
    raise AssertionError(f"no edge at {c}")


def _project(w, vp, centre):
    """A new sketch on Top with the edge whose middle is at `centre` projected into it, finished."""
    vp.set_selection([Pick("plane", ("std", "Top"))])
    w.start_sketch()
    s = w.sketcher
    out = s._use_edge(vp, Pick("edge", _edge_at(vp, centre)))
    assert out is not None
    w.finish_sketch()
    return w.doc.features[-1]


def _resize(doc, f, make_sketch):
    f1 = dict(f, params=dict(f["params"], sketch=make_sketch().to_dict()))
    doc.replace_feature(f1)


def _fixed_points(doc, fid):
    sk = doc.state.sketches[fid].sketch
    return sorted(tuple(np.round(c["value"], 6)) for c in sk.constraints if c["type"] == "fix")


def test_the_issues_steps_a_projected_edge_grows_with_its_square():
    app, w, vp, doc, f = _window(_square)
    sk2 = _project(w, vp, [5, 10, 10])                  # the square's back top edge, 0..10 along x at y = 10
    assert _fixed_points(doc, sk2["id"]) == [(0, 10), (10, 10)]
    _resize(doc, f, lambda: _square(15))
    assert not doc.errors
    assert _fixed_points(doc, sk2["id"]) == [(0, 15), (15, 15)]
    _resize(doc, f, lambda: _square(10))                # … and back
    assert _fixed_points(doc, sk2["id"]) == [(0, 10), (10, 10)]


def test_what_is_attached_to_a_projected_edge_comes_too():
    app, w, vp, doc, f = _window(_square)
    vp.set_selection([Pick("plane", ("std", "Top"))])
    w.start_sketch()
    s = w.sketcher
    ln = s._use_edge(vp, Pick("edge", _edge_at(vp, [5, 10, 10])))
    end = max(s.sk.entities[ln]["p1"], s.sk.entities[ln]["p2"], key=lambda q: s.sk.points[q][0])
    far = s.sk.add_point(30, 30)
    mine = s.sk.add_line(s.sk.add_point(10, 10), far)
    s.sk.add_constraint("coincident", s.sk.entities[mine]["p1"], end)
    s.sk.add_constraint("fix", far, value=[30.0, 30.0])
    s.sk.solve()
    s.changed(True)
    w.finish_sketch()
    sk2 = doc.features[-1]
    _resize(doc, f, lambda: _square(15))
    assert not doc.errors
    res = doc.state.sketches[sk2["id"]].sketch
    assert res.points[res.entities[mine]["p1"]] == pytest.approx([15, 15], abs=1e-6)


def test_a_projected_circle_follows_its_size_and_place():
    app, w, vp, doc, f = _window(_disc)
    sk2 = _project(w, vp, [20, 20, 10])                  # the top rim (a circle's "c" is its centre)
    _resize(doc, f, lambda: _disc(8))
    assert not doc.errors
    res = doc.state.sketches[sk2["id"]].sketch
    circ = next(e for e in res.entities.values() if e["type"] == "circle")
    assert circ["r"] == pytest.approx(8)
    assert res.points[circ["c"]] == pytest.approx([20, 20], abs=1e-6)


def test_editing_the_sketch_again_shows_where_the_edge_is_now():
    app, w, vp, doc, f = _window(_square)
    sk2 = _project(w, vp, [5, 10, 10])
    _resize(doc, f, lambda: _square(15))
    w.start_sketch(edit_fid=sk2["id"])
    pts = sorted(tuple(np.round(c["value"], 6)) for c in w.sketcher.sk.constraints if c["type"] == "fix")
    assert pts == [(0, 15), (15, 15)]
    w.cancel_sketch()


def test_a_sketch_saved_before_this_stays_put():
    app, w, vp, doc, f = _window(_square)
    sk2 = _project(w, vp, [5, 10, 10])
    old = dict(sk2, params=dict(sk2["params"]))
    d = Sketch.from_dict(old["params"]["sketch"]).to_dict()
    for c in d["constraints"]:
        c.pop("src", None)
    old["params"]["sketch"] = d
    doc.replace_feature(old)
    _resize(doc, f, lambda: _square(15))
    assert _fixed_points(doc, sk2["id"]) == [(0, 10), (10, 10)]


def test_an_edge_that_is_gone_leaves_the_projection_where_it_was():
    sk = Sketch()
    q = sk.add_point(1, 2)
    sk.add_constraint("fix", q, value=[1.0, 2.0])["src"] = {
        "ref": {"part": "nope", "c": [0, 0, 0], "L": 1.0, "type": "line"}, "kind": "point", "role": "p"}
    doc = Document()
    assert follow_links(sk, doc.state, K.std_plane("Top")) is False
    assert sk.points[q] == [1, 2]


def test_a_line_keeps_its_ends_in_order():
    """The projected line's "a" end is the one nearer the edge's start, whichever way the line is measured."""
    plane = K.std_plane("Top")
    box = K.box(10, 10, 10) if hasattr(K, "box") else None
    from freeshape import api as fs
    box = fs.box(10, 10, 10)
    e = next(e for e in K.edges(box) if np.allclose(K.edge_info(e)["c"], [5, 10, 10]))
    g = project_edge(e, plane)
    start = np.asarray(K.discretize_edge(e), float)[0][:2]
    assert g["kind"] == "line" and np.allclose(g["a"], start)
