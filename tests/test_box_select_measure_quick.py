"""Box-selecting a whole part is quick: the corner bar's headline (the measurement its (x) button turns into a variable)
is worked out only for picks that make one — two picks, parts, faces, edges, or one vertex. A box round a threaded
part picks ~740 of its vertices, edges and faces; making a reference for each and resolving them all again, only to
find they make no single measurement, froze the window for ~30 s."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from freeshape import features as F, kernel as K, measure_value as MV  # noqa: E402
from test_measure_value import _box  # noqa: E402


def _counting(monkeypatch):
    """Count the references made and the times references are resolved."""
    calls = {"make_ref": 0, "resolve_items": 0}
    real_ref, real_resolve = F.make_ref, MV.resolve_items

    def make_ref(*a, **k):
        calls["make_ref"] += 1
        return real_ref(*a, **k)

    def resolve_items(*a, **k):
        calls["resolve_items"] += 1
        return real_resolve(*a, **k)

    monkeypatch.setattr(F, "make_ref", make_ref)
    monkeypatch.setattr(MV, "resolve_items", resolve_items)
    return calls


def test_headline_of_picks_that_make_no_measurement_resolves_nothing(monkeypatch):
    doc, _e, pid = _box()
    shape = doc.state.parts[pid].shape
    faces, edges = K.faces(shape), K.edges(shape)
    mixed = [("face", F.make_ref(pid, faces[0], "face", shape)), ("face", F.make_ref(pid, faces[1], "face", shape)),
             ("edge", F.make_ref(pid, edges[0], "edge", shape))]
    all_faces = [("face", F.make_ref(pid, f, "face", shape)) for f in faces]
    calls = _counting(monkeypatch)
    assert MV.headline(doc.state, mixed) is None                  # two faces and an edge: no single measurement
    assert calls["resolve_items"] == 0
    # controls, on the same model: these picks still make their measurements
    assert MV.headline(doc.state, all_faces)[:2] == ("Area", "700 mm²")
    assert MV.headline(doc.state, mixed[:2])[0] == "Min dist"
    assert calls["resolve_items"] >= 2


def test_box_selecting_a_whole_part_builds_no_references(monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from test_ui_fixes import _window
    doc, _e, pid = _box()
    app, w = _window(doc)
    vp = w.viewport
    calls = _counting(monkeypatch)
    vp._box_select(-1e5, -1e5, 1e5, 1e5, False)                  # a window box (left to right) round the whole model
    app.processEvents()
    on_part = [pk for pk in vp.selection if pk.key[0] == pid]
    assert sorted({pk.kind for pk in on_part}) == ["edge", "face", "vertex"] and len(on_part) == 8 + 12 + 6
    assert calls == {"make_ref": 0, "resolve_items": 0}
    assert not w.measure.isHidden() and w.measure.value.isHidden()   # the details show, with no headline
    # control: the same box with only faces selectable still gives the area headline
    vp.user_filter = {"face"}
    vp._box_select(-1e5, -1e5, 1e5, 1e5, False)
    app.processEvents()
    assert [pk.kind for pk in vp.selection] == ["face"] * 6
    assert not w.measure.value.isHidden() and "Area:" in w.measure.value.text()
    assert calls["make_ref"] >= 6 and calls["resolve_items"] >= 1


def test_box_selection_lists_a_parts_faces_edges_and_vertices_once(monkeypatch):
    """The corner bar's details look each pick up in its part's lists of faces, edges and vertices: making those
    lists once per part, not once per pick (2.7 s for the ~1,500 picks of a box round a splined part)."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from test_ui_fixes import _window
    doc, _e, pid = _box()
    app, w = _window(doc)
    vp = w.viewport
    vp._box_select(-1e5, -1e5, 1e5, 1e5, False)
    app.processEvents()
    sel = list(vp.selection)
    assert len([pk for pk in sel if pk.key[0] == pid]) == 8 + 12 + 6             # it ran: the whole part is picked
    listed = {"faces": 0, "edges": 0, "vertex_points": 0}
    for name in listed:
        real = getattr(K, name)

        def counting(*a, _real=real, _name=name, **k):
            listed[_name] += 1
            return _real(*a, **k)
        monkeypatch.setattr(K, name, counting)
    text = w._measure_text(sel)
    assert text                                                                   # the details were written
    assert listed == {"faces": 1, "edges": 1, "vertex_points": 1}, listed
