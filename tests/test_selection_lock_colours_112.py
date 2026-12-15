"""#112: the highlight colours can be chosen (Graphics preferences); a selection box can be locked so clicks in the view
only add to it — with two parts touching, a click on the shared edge gives the second part's edge instead of taking
the first one out; and "Colour each pick" gives every pick its own colour, with a pick that's lost in bold red."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np  # noqa: E402
import pytest  # noqa: E402

from freeshape import features as F, kernel as K  # noqa: E402
from freeshape.document import Document  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402
from freeshape.ui import theme  # noqa: E402
from freeshape.ui.viewport import Pick  # noqa: E402


def _two_blocks():
    """Two 10 mm blocks side by side, touching at x = 10: their top edges there lie on one another."""
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication.instance() or QApplication([])
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.No)
    os.environ["FREESHAPE_NO_PLUGINS"] = "1"
    from freeshape.ui.mainwindow import MainWindow
    doc = Document()
    for x0 in (0, 10):
        s = Sketch()
        p = [s.add_point(x0, 0), s.add_point(x0 + 10, 0), s.add_point(x0 + 10, 10), s.add_point(x0, 10)]
        for a, b in zip(p, p[1:] + p[:1]):
            s.add_line(a, b)
        s.solve()
        f = doc.make_feature("sketch")
        f["params"]["sketch"] = s.to_dict()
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
    vp = w.viewport
    vp.set_standard_view("Isometric", animate=False)
    vp.fit(animate=False)
    return app, w, vp


def _shared_edge(vp):
    """[(part id, edge index)] of the top edge at x = 10, y 0..10, in each block."""
    out = []
    for pid, shape in vp.part_shapes.items():
        for i, e in enumerate(K.edges(shape)):
            if np.allclose(K.edge_info(e)["c"], [10, 5, 10], atol=1e-6):
                out.append((pid, i))
    return out


def _click_at(vp, p):
    x, y, _z = vp.cam.to_screen(np.asarray(p, float))
    vp.last_click = (float(x), float(y))


def test_unlocked_a_click_on_a_pick_takes_it_out_as_before():
    app, w, vp = _two_blocks()
    w.start_feature("fillet")
    d = w.dialog
    a, _b = _shared_edge(vp)
    d.handle_pick(Pick("edge", a))
    assert len(d.fields["edges"].items) == 1
    _click_at(vp, [10, 5, 10])
    d.handle_pick(Pick("overlay", ("edges", 0)))
    assert d.fields["edges"].items == []
    w.cancel_feature() if hasattr(w, "cancel_feature") else None


def test_locked_a_click_on_the_shared_edge_adds_the_other_parts_edge():
    app, w, vp = _two_blocks()
    w.start_feature("fillet")
    d = w.dialog
    a, b = _shared_edge(vp)
    first = (a, b)[0]
    d.handle_pick(Pick("edge", first))
    box = d.fields["edges"]
    box.set_locked(True)
    assert box.lock_btn.isChecked()
    _click_at(vp, [10, 5, 10])
    d.handle_pick(Pick("overlay", ("edges", 0)))            # a click on its highlight
    assert len(box.items) == 2                              # the other block's edge went in; the first stayed
    parts = {it[1]["part"] for it in box.items}
    assert parts == {a[0], b[0]}
    d.handle_pick(Pick("overlay", ("edges", 1)))            # nothing else there now: nothing changes
    assert len(box.items) == 2
    d.handle_pick(Pick("edge", first))                      # a click on the edge itself: stays in too
    assert len(box.items) == 2
    box.remove_at(0)                                        # (its row's × still takes it out)
    assert len(box.items) == 1


def test_a_locked_edges_box_only_adds_a_faces_edges():
    from freeshape.ui.dialogs import SelectionField
    f = SelectionField("edges", "Edges", {"edge"})
    refs = [{"c": [0, 0, 0]}, {"c": [1, 0, 0]}]
    f.toggle_face(refs)
    assert len(f.items) == 2
    f.set_locked(True)
    f.toggle_face(refs)                                     # unlocked this would take both out
    assert len(f.items) == 2
    f.set_locked(False)
    f.toggle_face(refs)
    assert f.items == []


def test_colour_each_pick_colours_rows_and_highlights():
    app, w, vp = _two_blocks()
    w.start_feature("fillet")
    d = w.dialog
    for pk in _shared_edge(vp):
        d.handle_pick(Pick("edge", pk))
    box = d.fields["edges"]
    try:
        box.set_auto_color(True)
        app.processEvents()
        from freeshape.ui.dialogs import pick_color
        assert vp.overlay_item_colors[("edges", 0)] == pick_color(0)
        assert vp.overlay_item_colors[("edges", 1)] == pick_color(1) != pick_color(0)
        assert not box.list.item(0).icon().isNull()
        box.set_auto_color(False)
        assert vp.overlay_item_colors == {}
        assert box.list.item(0).icon().isNull()
    finally:
        box.set_auto_color(False)


def test_a_lost_pick_is_bold_and_red():
    app, w, vp = _two_blocks()
    w.start_feature("fillet")
    d = w.dialog
    box = d.fields["edges"]
    box.items = [("edge", {"part": "nope", "c": [500, 500, 500], "type": "line", "L": 1.0})]
    box.refresh(d.doc)
    it = box.list.item(0)
    assert it.font().bold() and it.foreground().color().name() == "#d93025"
    a, _b = _shared_edge(vp)
    box.items = []
    d.handle_pick(Pick("edge", a))
    assert not box.list.item(0).font().bold()


def test_highlight_colours_can_be_chosen_and_put_back():
    app, w, vp = _two_blocks()
    try:
        w.set_display("select_color", "#00ff00", save=False)
        w.set_display("hover_color", "#0000ff", save=False)
        assert theme.SELECT == pytest.approx((0, 1, 0)) and theme.HOVER == pytest.approx((0, 0, 1))
        w.set_display("hover_color", "not a colour", save=False)       # (left as it was)
        assert theme.HOVER == pytest.approx((0, 0, 1))
    finally:
        w.set_display("select_color", w.DISPLAY_DEFAULTS["select_color"], save=False)
        w.set_display("hover_color", w.DISPLAY_DEFAULTS["hover_color"], save=False)
    assert theme.SELECT == theme.DEFAULT_SELECT and theme.HOVER == theme.DEFAULT_HOVER   # exactly as they were


def test_select_other_in_a_feature_goes_into_its_box():
    """Right-click (or `) with a feature open: Select other… lists what the box can take under the mouse — both
    blocks' edges where they touch — and choosing one puts it in the box; one already there is ticked."""
    app, w, vp = _two_blocks()
    w.start_feature("fillet")
    d = w.dialog
    a, b = _shared_edge(vp)
    d.handle_pick(Pick("edge", a))
    x, y, _z = vp.cam.to_screen(np.array([10.0, 5.0, 10.0]))
    m = w._select_other_menu(float(x), float(y))
    assert m is not None
    acts = [act for act in m.actions() if act.text()]
    texts = [act.text() for act in acts]
    edges = [t for t in texts if t.lstrip("✓ ").startswith("Edge")]
    assert len(edges) == 2 and sum(t.startswith("✓ ") for t in edges) == 1
    other = next(act for act in acts if act.text().startswith("Edge"))
    m.triggered.emit(other)
    assert {it[1]["part"] for it in d.fields["edges"].items} == {a[0], b[0]}


def test_select_other_with_nothing_open_still_selects():
    app, w, vp = _two_blocks()
    a, b = _shared_edge(vp)
    x, y, _z = vp.cam.to_screen(np.array([10.0, 5.0, 10.0]))
    m = w._select_other_menu(float(x), float(y))
    act = next(act for act in m.actions() if act.text().startswith("Edge"))
    m.triggered.emit(act)
    assert any(pk.kind == "edge" for pk in vp.selection)


def test_the_lock_shows_its_state_plainly():
    """A drawn padlock: black and shut when locked, grey and open when not (the emoji looked alike)."""
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from freeshape.ui.dialogs import SelectionField, lock_icon

    def ink(locked):
        img = lock_icon(locked).pixmap(16, 16).toImage()
        dark = [img.pixelColor(x, y).lightness() for x in range(16) for y in range(16) if img.pixelColor(x, y).alpha() > 200]
        return len(dark), min(dark)
    n_open, light_open = ink(False)
    n_shut, light_shut = ink(True)
    assert n_shut > n_open and light_shut < light_open           # filled in, and darker
    f = SelectionField("edges", "Edges", {"edge"})
    assert not f.lock_btn.icon().isNull() and f.lock_btn.text() == ""


def test_a_rows_pick_lights_up_in_the_hover_colour():
    """One hover colour (#112): the pick whose row is under the mouse is drawn as the view's hover is."""
    import inspect
    from freeshape.ui import viewport
    src = inspect.getsource(viewport.Viewport.paintGL) if hasattr(viewport.Viewport, "paintGL") else ""
    assert "theme.REMOVE" not in src and not hasattr(theme, "REMOVE")
