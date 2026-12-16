"""#166: a feature dialog taller than the view (a plugin feature with twenty settings on a small screen) couldn't be
seen to the bottom. Its settings now scroll, with the title, ✓ / ✕, message and Preview slider staying put; a
dialog that fits doesn't scroll. And while a feature is open, its picked faces fade as the Preview slider goes
towards After, so what it makes can be seen through them."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import pytest  # noqa: E402

from test_nav import _window  # noqa: E402


def _open(w, app, h):
    w.show()                                                   # (laid out only once shown)
    w.resize(1200, h)
    app.processEvents()
    w.start_feature("hole")
    app.processEvents()
    return w.dialog


def test_a_dialog_taller_than_the_view_scrolls_and_fits():
    app, w, vp = _window()
    d = _open(w, app, 520)
    par = d.parentWidget()
    assert d.y() + d.height() <= par.height()                      # all of it on screen …
    assert d._scroll.verticalScrollBar().maximum() > 0             # … the settings scroll
    assert d.preview_slider.isVisibleTo(d) and d.title.isVisibleTo(d)
    w.cancel_dialog()
    w.hide()


def test_a_dialog_that_fits_doesnt_scroll():
    app, w, vp = _window()
    d = _open(w, app, 1600)
    assert d._scroll.verticalScrollBar().maximum() == 0
    assert d._scroll.height() >= d._body.sizeHint().height()
    w.cancel_dialog()
    w.hide()


def test_making_the_window_smaller_refits_it():
    app, w, vp = _window()
    d = _open(w, app, 1600)
    w.resize(1200, 520)
    app.processEvents()
    app.processEvents()
    assert d.y() + d.height() <= d.parentWidget().height()
    assert d._scroll.verticalScrollBar().maximum() > 0
    w.cancel_dialog()
    w.hide()


def test_picks_fade_as_the_preview_goes_to_after():
    app, w, vp = _window()
    assert vp.pick_fill() == pytest.approx(0.85)                    # nothing open: as before
    w.start_feature("fillet")
    app.processEvents()
    vp.set_preview_mix(0.0)
    assert vp.pick_fill() == pytest.approx(0.85)
    vp.set_preview_mix(0.5)
    assert vp.pick_fill() == pytest.approx(0.475)
    vp.set_preview_mix(1.0)
    assert vp.pick_fill() == pytest.approx(0.10)
    w.cancel_dialog()
    w.hide()
