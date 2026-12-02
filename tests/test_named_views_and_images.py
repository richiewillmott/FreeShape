"""Named views in drawings and shared by all files (#70); pictures with a transparent background (#69)."""
import os
import sys

import numpy as np
import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from freeshape import kernel as K  # noqa: E402
from freeshape.drawing import DrawingDoc  # noqa: E402
from freeshape.ui import named_views as NV  # noqa: E402
from freeshape.ui.camera import basis  # noqa: E402


class FakeSettings(dict):
    """Never the settings of the person running the tests."""

    def value(self, key, default=None, **_k):
        return self.get(key, default)

    def setValue(self, key, value):
        self[key] = value


def view(back, up=(0, 0, 1), **kw):
    return {"target": [1.0, 2.0, 3.0], "R": np.asarray(basis(back, up)).tolist(), "scale": 0.2, "perspective": False, **kw}


@pytest.fixture
def window(monkeypatch):
    from PySide6.QtWidgets import QMessageBox
    question = QMessageBox.question
    from test_nav import _window
    app, w, vp = _window()
    w.settings = FakeSettings()
    yield app, w, vp
    QMessageBox.question = question


def test_shared_views_survive_bad_settings():
    s = FakeSettings({NV.KEY: "not json"})
    assert NV.shared(s) == {}
    s[NV.KEY] = "[1, 2]"
    assert NV.shared(s) == {}
    s[NV.KEY] = '{"bad": {"R": [[1]]}, "flat": {"R": [[0,0,0],[0,0,0],[0,0,0]]}, "odd": 5}'
    assert NV.shared(s) == {}
    NV.set_shared(s, {"Mine": view((1, 1, 1))})
    assert list(NV.shared(s)) == ["Mine"]


def test_same_name_in_the_file_and_shared():
    s = FakeSettings()
    NV.set_shared(s, {"A": view((1, 0, 0)), "B": view((0, 1, 0))})
    d = NV.for_drawing({"A": view((0, 0, 1), (0, 1, 0))}, s)
    assert list(d) == ["A", "A (all files)", "B"]
    assert np.allclose(d["A"][0], (0, 0, 1)) and np.allclose(d["A (all files)"][0], (1, 0, 0))


def test_dialog_shares_goes_to_and_deletes(window):
    app, w, vp = window
    w.doc.named_views["Detail"] = view((1, 2, 3))
    dlg = NV.NamedViewsDialog(w)
    assert not dlg.buttons["Use in all files"].isEnabled()          # nothing picked yet
    dlg.fill(("file", "Detail"))
    dlg.share()
    assert dlg.current() == ("shared", "Detail") and not dlg.buttons["Use in all files"].isEnabled()
    dlg.fill(("file", "Detail"))
    dlg.share()                                                     # never over the one there already
    assert list(NV.shared(w.settings)) == ["Detail", "Detail (2)"]
    states = []
    vp.animate_to = states.append
    dlg.go()                                                        # shared: fits the model
    lo, hi = vp.model_bounds()
    target, scale = vp.cam.fit_target(lo, hi, np.asarray(basis((1, 2, 3), (0, 0, 1))))
    assert np.allclose(states[-1][0], target) and states[-1][2] == pytest.approx(scale)
    dlg.fill(("file", "Detail"))
    dlg.go()                                                        # the file's: exactly as it was
    assert np.allclose(states[-1][0], (1, 2, 3)) and states[-1][2] == pytest.approx(0.2)
    dlg.delete()
    assert not w.doc.named_views and len(NV.shared(w.settings)) == 2
    dlg.fill(("shared", "Detail"))
    dlg.delete()
    assert list(NV.shared(w.settings)) == ["Detail (2)"]


def test_shared_view_of_an_empty_file(window):
    _app, w, vp = window
    NV.set_shared(w.settings, {"V": view((1, 1, 1))})
    vp.parts, vp.sketches = [], []
    states = []
    vp.animate_to = states.append
    dlg = NV.NamedViewsDialog(w)
    dlg.fill(("shared", "V"))
    dlg.go()
    assert np.all(np.isfinite(states[0][0])) and np.isfinite(states[0][2])


def test_drawing_lists_the_models_named_views(window):
    from freeshape.ui.drawing_ui import ViewDialog, _is_iso
    _app, w, _vp = window
    w.doc.named_views["Angle"] = view((1, 2, 3))
    w.doc.named_views["Rolled"] = view((0, -1, 0), (1, 0, 0))       # the front, turned a quarter
    NV.set_shared(w.settings, {"Everywhere": view((-1, -1, 1))})
    src = {"kind": "studio", "uid": w.doc.uid}
    assert list(w.drawing_views(src)) == ["Angle", "Rolled", "Everywhere"]
    assert w.drawing_views({**src, "flat": True}) == {}
    assert list(w.drawing_views({"kind": "studio", "uid": "gone", "path": "/no/such.fshape"})) == ["Everywhere"]
    g = DrawingDoc()
    g.source = src
    dlg = ViewDialog(w, g, None, new=True)
    labels = [dlg.dir.itemText(i) for i in range(dlg.dir.count())]
    assert dlg.dir.currentData() == "Front" and {"Angle", "Rolled", "Everywhere"} <= set(labels)
    d, up, name = dlg.dirs["named:Angle"]
    assert name == "Angle" and np.allclose(K.view_axes(d, up)[0], basis((1, 2, 3), (0, 0, 1))[0])
    assert _is_iso("named:Angle", d) and not _is_iso("named:Rolled", dlg.dirs["named:Rolled"][0])

    # opened again: the same view is picked, so OK doesn't turn it
    d, up, _n = dlg.dirs["named:Rolled"]
    v = {"id": "1", "type": "base", "d": list(d), "up": list(up), "named": "Rolled"}
    assert ViewDialog(w, g, v).dir.currentData() == "named:Rolled"
    # the named view has since been deleted, or saved again from elsewhere: the drawing's is left as it is
    del w.doc.named_views["Rolled"]
    assert ViewDialog(w, g, v).dir.currentData() is None
    w.doc.named_views["Rolled"] = view((1, 0, 0))
    assert ViewDialog(w, g, v).dir.currentData() is None
    assert ViewDialog(w, g, {**v, "named": None, "up": [0, 0, 1]}).dir.currentData() == "Front"


def test_transparent_image_keeps_colour_and_opacity():
    from freeshape.ui.viewport import transparent_image
    # background, solid, half see-through (300 rows: more than one strip)
    rgba = np.array([[0, 0, 0, 0.0], [200, 100, 50, 1.0], [200, 100, 50, 0.5]])
    black = np.empty((300, 3, 3), np.uint8)
    white = np.empty((300, 3, 3), np.uint8)
    for i, (r, g, b, a) in enumerate(rgba):
        black[:, i] = np.round(np.array([r, g, b]) * a)
        white[:, i] = np.round(np.array([r, g, b]) * a + 255 * (1 - a))
    img = transparent_image(black, white)
    assert (img.width(), img.height()) == (3, 300) and img.hasAlphaChannel()
    for y in (0, 299):
        assert img.pixelColor(0, y).alpha() == 0
        assert img.pixelColor(1, y).getRgb() == (200, 100, 50, 255)
        c = img.pixelColor(2, y).getRgb()
        assert np.allclose(c, (200, 100, 50, 128), atol=2)


@pytest.mark.parametrize("quick", [True, False])
def test_drawing_says_its_working_only_for_parts_done_in_the_background(window, monkeypatch, quick):
    _app, w, _vp = window
    g = DrawingDoc()
    g.source = {"kind": "studio", "uid": w.doc.uid}
    g.resolver = w._resolve_drawing_source
    g.refresh(notify=False)
    g.auto_layout()
    monkeypatch.setattr(DrawingDoc, "exact_ready", lambda self: False)          # not drawn yet
    monkeypatch.setattr(K, "hlr_is_quick", lambda shape: quick)
    w.dwg.panel.populate(g)
    assert ("Working out" in w.dwg.panel.status.text()) is not quick
