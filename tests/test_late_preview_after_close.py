"""A feature dialog queues its preview 90 ms after each change. Closed before that ran (Cancel, ✓, or opening another
feature), the queued preview used to run anyway and draw the closed feature over the view: its picks and
see-through parts came back after Cancel, or the Extrude just made drew over the Boolean opened next. (It showed as
the occasional failure of tests that close one dialog and open another on a busy machine.)"""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from freeshape import features as F  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402
from test_face_edge_names import _add, _block, _rect  # noqa: E402
from test_preview_slider_94 import _open, _window  # noqa: E402


def _wait(app, ms=250):
    """Long enough for anything a dialog queued to run."""
    end = time.monotonic() + ms / 1000.0
    while time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


def _model():
    doc, *_ = _block(_rect)
    s = Sketch()
    s.add_circle(s.add_point(20.0, 15.0), 5.0)
    s.solve()
    sk = _add(doc, "sketch", sketch=s.to_dict())
    sr = doc.state.sketches[sk["id"]]
    return doc, F.region_ref(sr, sk["id"], sr.regions[0])


def test_a_preview_queued_before_cancel_doesnt_come_back():
    doc, region = _model()
    app, w, vp = _window(doc)
    d = _open(app, w, "extrude", {"profiles": [("region", region)]}, op="remove", end="through", flip=True)
    assert vp.see_through and vp.overlays
    d.schedule_preview()                 # a change just made: its preview is due in 90 ms
    w.cancel_dialog()
    _wait(app)
    assert w.dialog is None
    assert vp.see_through == set() and vp.replaced == set() and vp.overlays == [] and vp.preview == []


def test_the_feature_just_made_doesnt_draw_over_the_next_one():
    doc, region = _model()
    app, w, vp = _window(doc)
    block = next(iter(w.doc.state.parts))
    d = _open(app, w, "extrude", {"profiles": [("region", region)]}, op="new", depth=30.0)
    w.commit_dialog()
    app.processEvents()
    pin = next(p for p in w.doc.state.parts if p != block)
    b = _open(app, w, "boolean", {"targets": [("part", block)], "tools": [("part", pin)]}, op="subtract")
    assert vp.replaced == {block, pin}
    try:
        d._do_preview()           # the Extrude's preview arriving late (as on a busy machine): it must do nothing
    except RuntimeError:
        pass                      # (or Qt has deleted it already: nothing drawn either)
    _wait(app)
    assert w.dialog is b
    assert vp.replaced == {block, pin}                # still the Boolean's view, not the Extrude's
    w.cancel_dialog()


def test_a_closed_dialogs_preview_does_nothing():
    doc, region = _model()
    app, w, vp = _window(doc)
    d = _open(app, w, "extrude", {"profiles": [("region", region)]}, op="remove", end="through", flip=True)
    w.cancel_dialog()
    app.processEvents()
    d._do_preview()                                   # (as its timer would, had it still been running)
    assert vp.see_through == set() and vp.overlays == []
