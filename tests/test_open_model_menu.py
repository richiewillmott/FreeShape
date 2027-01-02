"""Open model: right-click on a view in the drawing menu, and the open_model action."""
import os
import sys
import types

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from freeshape import kernel as K  # noqa: E402
from freeshape.drawing import DrawingDoc, DIRECTIONS  # noqa: E402
from freeshape.ui import drawing_ui as DUI  # noqa: E402
from freeshape.ui.drawing_ui import DrawingController  # noqa: E402


def _drawing_with_view():
    QApplication.instance() or QApplication([])
    g = DrawingDoc()
    b = BRepPrimAPI_MakeBox(60, 40, 10).Shape()
    g.source = {"kind": "studio", "uid": "u1", "path": None}
    g.resolver = lambda src: b
    v = g.add_view(*DIRECTIONS["Front"], (100, 100), checkpoint=False)
    return g, v


def _fake_window(doc, studio=None, asm=None):
    class Tabs:
        def __init__(self):
            self.current = -1

        def setCurrentIndex(self, i):
            self.current = i

    class W(types.SimpleNamespace):
        def __init__(self):
            super().__init__(doc=doc)
            self.tabs = Tabs()
            self._studio = studio
            self._asm = asm
            self.studio_calls = []
            self.file_opened = None

        def _tab_index(self, d):
            return 0 if d is self._studio else (1 if d is self._asm else -1)

        def studio_by_uid(self, uid, path=None, load=False, show=False):
            self.studio_calls.append((uid, path, load, show))
            return self._studio

        def _drawing_assembly(self, src):
            return self._asm

        def open_file(self, path):
            self.file_opened = path

    return W()


def _menu_texts(monkeypatch, ctl, vid):
    captured = []

    class FakeMenu:
        def __init__(self, parent=None):
            pass

        def addAction(self, *args):
            texts = [a for a in args if isinstance(a, str)]
            if texts:
                captured.append(texts[0])
            return types.SimpleNamespace(setCheckable=lambda *a: None, setChecked=lambda *a: None,
                                          triggered=types.SimpleNamespace(connect=lambda *a: None))

        def addSeparator(self):
            captured.append("---")

        def exec(self, *args, **kwargs):
            return None

    monkeypatch.setattr(DUI, "QMenu", FakeMenu)
    ctl._menu_for(vid, None)
    return captured


def test_view_menu_has_open_model_row_under_view_properties(monkeypatch):
    g, v = _drawing_with_view()
    ctl = DrawingController(_fake_window(g))
    texts = _menu_texts(monkeypatch, ctl, v["id"])
    i = texts.index("View properties…")
    assert texts[i - 1] == "Open model"


def test_open_model_switches_via_studio_tab():
    g, v = _drawing_with_view()
    fw = _fake_window(g, studio=object())
    ctl = DrawingController(fw)
    ctl.open_model()
    assert fw.studio_calls == [("u1", None, True, True)]


def test_open_model_blank_drawing_flashes():
    g, v = _drawing_with_view()
    g.source = {"kind": "blank"}
    fw = _fake_window(g)
    ctl = DrawingController(fw)
    ctl.open_model()
    assert fw.studio_calls == []
    assert "no model" in ctl.hint


def test_open_model_assembly_switches_tab():
    g, v = _drawing_with_view()
    g.source = {"kind": "assembly", "uid": "a1", "path": None}
    asm = object()
    fw = _fake_window(g, asm=asm)
    ctl = DrawingController(fw)
    ctl.open_model()
    assert fw.tabs.current == 1


def test_open_model_assembly_not_open_flashes():
    g, v = _drawing_with_view()
    g.source = {"kind": "assembly", "uid": "a1", "path": None}
    fw = _fake_window(g, asm=None)
    ctl = DrawingController(fw)
    ctl.open_model()
    assert fw.tabs.current == -1
    assert "isn't open" in ctl.hint


def test_open_model_studio_not_open_flashes():
    g, v = _drawing_with_view()
    fw = _fake_window(g, studio=None)
    ctl = DrawingController(fw)
    ctl.open_model()
    assert "isn't open" in ctl.hint
