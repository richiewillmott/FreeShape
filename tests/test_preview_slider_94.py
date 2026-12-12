"""#94: the Preview slider, as Onshape's, at the foot of every feature's dialog: how the view shows the feature, from
the model before it (left end) to the model after it (right end).

It starts in the middle, the look the dialogs had: the feature's result drawn see-through over the parts as they were
before it (#109). Towards Before the result fades away; towards After the parts it changes or removes fade out and its
result turns solid. Clicks land on the parts before the feature wherever it is. Each dialog starts it in the middle
again, and double-clicking it puts it back there."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402
import pytest  # noqa: E402

from freeshape import features as F, kernel as K  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402
from freeshape.ui.dialogs import SCHEMAS, PreviewSlider  # noqa: E402
from freeshape.ui.viewport import Pick, Viewport  # noqa: E402
from test_face_edge_names import _add, _block, _rect  # noqa: E402


def _window(doc=None):
    from test_nav import _window as win
    app, w, vp = win()
    if doc is not None:
        w._add_tab(doc)
        app.processEvents()
    return app, w, vp


def _open(app, w, ftype, picks=None, **params):
    """Open a feature with these picks ({box: items}) and settings, and its preview shown."""
    w.start_feature(ftype)
    app.processEvents()
    d = w.dialog
    for key, items in (picks or {}).items():
        d.fields[key].items = list(items)
    d._fields_changed()
    for key, value in params.items():
        d._set(key, value)
    d._do_preview()
    app.processEvents()
    return d


def test_the_slider_runs_from_before_to_after_with_the_usual_look_in_the_middle():
    vp = Viewport.__new__(Viewport)            # (just the arithmetic)
    vp.preview_mix = Viewport.DEFAULT_PREVIEW_MIX
    a = Viewport.PREVIEW_ALPHA
    assert Viewport.DEFAULT_PREVIEW_MIX == 0.5
    assert vp.preview_alphas(0.0) == (1.0, 0.0)                  # before: the parts before it, nothing of the result
    assert vp.preview_alphas(0.5) == (1.0, a)                    # the middle: the look the dialogs have had (#109)
    assert vp.preview_alphas(1.0) == (0.0, 1.0)                  # after: the result alone, solid
    assert vp.preview_alphas() == (1.0, a)
    before, after = vp.preview_alphas(0.75)
    assert before == pytest.approx(0.5) and after == pytest.approx(a + (1 - a) / 2)
    assert vp.preview_alphas(0.25) == (1.0, pytest.approx(a / 2))
    assert vp.preview_alphas(-1) == (1.0, 0.0) and vp.preview_alphas(7) == (0.0, 1.0)
    alphas = [vp.preview_alphas(m / 20) for m in range(21)]       # the result only grows, the parts before only fade
    assert all(x[1] <= y[1] and x[0] >= y[0] for x, y in zip(alphas, alphas[1:]))


@pytest.mark.parametrize("ftype", sorted(SCHEMAS))
def test_every_feature_dialog_has_the_slider(ftype):
    app, w, vp = _window()
    w.start_feature(ftype)
    app.processEvents()
    d = w.dialog
    if d is None:                              # (a tool that opens something else)
        return
    ps = d.preview_slider
    assert isinstance(ps, PreviewSlider) and ps.isVisibleTo(d)
    assert ps.slider.minimum() == 0 and ps.slider.maximum() == PreviewSlider.STEPS
    assert ps.slider.value() == PreviewSlider.STEPS // 2
    assert (ps.before.text(), ps.after.text()) == ("Before", "After")
    w.cancel_dialog()


def test_sliding_it_changes_the_view_and_each_dialog_starts_in_the_middle():
    app, w, vp = _window()
    d = _open(app, w, "fillet")
    ps = d.preview_slider
    ps.slider.setValue(100)
    assert vp.preview_mix == 1.0 and vp.preview_alphas() == (0.0, 1.0)
    ps.slider.setValue(0)
    assert vp.preview_mix == 0.0
    ps.slider.setValue(30)
    assert vp.preview_mix == pytest.approx(0.3)
    from PySide6.QtCore import QEvent, QPointF, Qt
    from PySide6.QtGui import QMouseEvent
    from PySide6.QtWidgets import QApplication
    dbl = QMouseEvent(QEvent.MouseButtonDblClick, QPointF(5, 5), QPointF(5, 5), Qt.LeftButton, Qt.LeftButton,
                      Qt.NoModifier)
    QApplication.sendEvent(ps.slider, dbl)                 # double-click: back to the middle
    assert ps.slider.value() == 50 and vp.preview_mix == 0.5
    ps.slider.setValue(90)
    w.cancel_dialog()
    app.processEvents()
    assert vp.preview_mix == vp.DEFAULT_PREVIEW_MIX          # closed: the view as usual
    d = _open(app, w, "chamfer")
    assert d.preview_slider.slider.value() == 50 and vp.preview_mix == 0.5
    w.cancel_dialog()


def test_the_parts_a_feature_changes_or_removes_are_the_ones_that_fade():
    """A cut changes the block; a Boolean subtract changes one part and uses up the other; a new block from a sketch
    beside it changes nothing that was there (only its new part comes in)."""
    doc, *_ = _block(_rect)
    s = Sketch()
    s.add_circle(s.add_point(20.0, 15.0), 5.0)
    s.solve()
    sk = _add(doc, "sketch", sketch=s.to_dict())
    sr = doc.state.sketches[sk["id"]]
    region = F.region_ref(sr, sk["id"], sr.regions[0])
    app, w, vp = _window(doc)
    block = next(iter(w.doc.state.parts))
    d = _open(app, w, "extrude", {"profiles": [("region", region)]}, op="remove", end="through", flip=True)
    assert vp.replaced == {block} and vp.see_through == {block}
    w.cancel_dialog()
    app.processEvents()
    assert vp.replaced == set()
    d = _open(app, w, "extrude", {"profiles": [("region", region)]}, op="new", depth=30.0)
    assert vp.replaced == set() and len(vp.see_through) == 1 and block not in vp.see_through
    w.commit_dialog()
    app.processEvents()
    pin = next(p for p in w.doc.state.parts if p != block)
    d = _open(app, w, "boolean", {"targets": [("part", block)], "tools": [("part", pin)]}, op="subtract")
    st, err = w.doc.preview(d.feature, d.index)
    assert err is None and pin not in st.parts             # the pin is used up by the subtract
    assert vp.replaced == {block, pin}
    w.cancel_dialog()


def test_clicks_land_on_the_parts_before_it_wherever_the_slider_is():
    app, w, vp = _window()
    pid = next(iter(w.doc.state.parts))
    d = _open(app, w, "fillet")
    for v in (0, 50, 100):
        d.preview_slider.slider.setValue(v)
        app.processEvents()
        assert vp.part_shapes[pid].IsSame(d.base_state.parts[pid].shape)
    faces = K.faces(d.base_state.parts[pid].shape)
    top = max(range(len(faces)), key=lambda i: K.face_info(faces[i])["c"][2])
    d.handle_pick(Pick("face", (pid, top)))
    app.processEvents()
    assert len(d.fields["edges"].items) == 4                # the top's four edges, as the block was before it
    w.cancel_dialog()


def test_batch_runs_skip_the_parts_left_out():
    """The view draws all the parts but the ones fading in one go where it can: runs of the parts kept."""
    from freeshape import kernel as K
    vp = Viewport.__new__(Viewport)

    def mesh(n):
        return K.Mesh(np.zeros((0, 3), np.float32), np.zeros((0, 3), np.float32), np.zeros((n, 3), np.uint32),
                      np.zeros(n, np.int32))
    vp._batch = {"ranges": {"a": (0, mesh(10), None), "b": (10, mesh(5), None), "c": (15, mesh(7), None),
                            "d": (22, mesh(0), None)},
                 "eranges": {"a": {"E": (0, 8)}, "b": {"E": (8, 4), "Et": (0, 2)}, "c": {"E": (12, 6)}}}
    assert vp._runs(lambda p: True) == [(0, 22)]
    assert vp._runs(lambda p: p != "b") == [(0, 10), (15, 7)]
    assert vp._runs(lambda p: p == "b") == [(10, 5)]
    assert vp._runs(lambda p: p != "a") == [(10, 12)]
    assert vp._runs(lambda p: p != "b", "E") == [(0, 8), (12, 6)]
    assert vp._runs(lambda p: p == "b", "Et") == [(0, 2)] and vp._runs(lambda p: p != "b", "Et") == []


def test_the_sliders_words_are_readable_in_the_dark_theme():
    """Richard on #115: in the dark theme the Preview / Before / After words stayed their light-theme greys. Their
    colours are now ones theme.INLINE_MAP turns into dark-theme ones, as the rest of the dialogs' are."""
    import re
    from freeshape.ui import theme
    from PySide6.QtWidgets import QLabel
    app, w, vp = _window()
    w.set_theme("dark", save=False)
    try:
        d = _open(app, w, "fillet")
        labels = [lab for lab in d.preview_slider.findChildren(QLabel)]
        assert {lab.text() for lab in labels} == {"Preview", "Before", "After"}
        for lab in labels:
            light = re.findall(r"#[0-9a-fA-F]{6}", lab.property("light_css") or "")
            assert light and all(c.lower() in theme.INLINE_MAP for c in light)
            dark = re.findall(r"#[0-9a-fA-F]{6}", lab.styleSheet())
            assert dark == [theme.INLINE_MAP[c.lower()] for c in light]
        w.cancel_dialog()
    finally:
        w.set_theme("light", save=False)
