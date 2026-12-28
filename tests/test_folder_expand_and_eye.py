"""Feature-list folders: Expand all / Collapse all folders (right-click empty space in the list, a folder or a
feature), and an eye on each folder that shows or hides everything its features made — their parts, or, in a folder
that made no parts, its sketches and planes."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from PySide6.QtCore import Qt, QPoint  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QMenu  # noqa: E402

from freeshape.ui.panels import ROLE_EYE, ROLE_ID, ROLE_KIND, eye_rect  # noqa: E402


def _folders():
    """A sketch of two squares, two extrudes (a part each), three variables; folders "Sketch" (the sketch alone),
    "First" (extrude 1), "Second" (extrude 2) and "Vars" (the variables)."""
    from test_185 import _doc
    doc, v = _doc(nvars=3, nparts=2)
    sk, e1, e2 = (f["id"] for f in doc.features[:3])
    fos = {"sketch": doc.make_folder([sk], "Sketch"), "first": doc.make_folder([e1], "First"),
           "second": doc.make_folder([e2], "Second"), "vars": doc.make_folder(v, "Vars")}
    parts = {k: [p for p in doc.state.parts if p.startswith(f + ":")] for k, f in (("first", e1), ("second", e2))}
    assert len(parts["first"]) == 1 and len(parts["second"]) == 1
    return doc, fos, parts, sk


def _window(doc):
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication.instance() or QApplication([])
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.No)
    from freeshape.ui.mainwindow import MainWindow
    w = MainWindow()
    w.resize(1200, 800)
    w._add_tab(doc)
    w.show()
    app.processEvents()
    return app, w


def _row(lst, kind, ident):
    return next(lst.item(i) for i in range(lst.count())
                if lst.item(i).data(ROLE_KIND) == kind and lst.item(i).data(ROLE_ID) == ident)


class _Menus:
    """Stands in for the main window's menus (as test_check_interference does): records each menu's entries
    instead of showing it and, if asked, triggers one of them."""

    def __init__(self, monkeypatch, choose=None):
        from freeshape.ui import mainwindow as MW
        self.seen, self.choose = [], choose
        menus = self

        class _Menu(QMenu):
            def exec(self, *a, **k):
                acts = {x.text(): x for x in self.actions() if x.text()}
                menus.seen.append({t: x.isEnabled() for t, x in acts.items()})
                if menus.choose in acts:
                    acts[menus.choose].trigger()
        monkeypatch.setattr(MW, "QMenu", _Menu)


# ------------------------------------------------------------------ the document side
def test_what_a_folders_eye_covers():
    doc, fos, parts, sk = _folders()
    assert doc.folder_shown_items(fos["first"]) == ("parts", parts["first"])
    assert doc.folder_shown_items(fos["sketch"]) == ("features", [sk])      # no parts: its sketch
    assert doc.folder_hidden(fos["vars"]) is None                           # nothing to show or hide


def test_hiding_a_folder_hides_only_what_it_made():
    doc, fos, parts, sk = _folders()
    assert doc.folder_hidden(fos["first"]) is False
    doc.set_folder_hidden(fos["first"], True)
    assert doc.hidden_parts == set(parts["first"]) and doc.folder_hidden(fos["first"]) is True
    assert doc.folder_hidden(fos["second"]) is False
    doc.set_parts_hidden(parts["first"], False)                             # any of it showing: not hidden
    assert doc.folder_hidden(fos["first"]) is False
    doc.set_folder_hidden(fos["sketch"], True)
    assert doc.hidden_features == {sk} and doc.folder_hidden(fos["sketch"]) is True
    doc.set_folder_hidden(fos["sketch"], False)
    assert not doc.hidden_features


def test_expanding_or_collapsing_all_folders_redraws_once():
    doc, fos, parts, sk = _folders()
    calls = []
    doc.listeners.append(lambda: calls.append(1))
    doc.dirty = False
    doc.set_folders_open(list(doc.folders), False)
    assert calls == [1] and doc.dirty
    assert not any(info["open"] for info in doc.folders.values())
    doc.dirty = False
    doc.set_folders_open(list(doc.folders), False)                          # nothing to change: no redraw
    assert calls == [1] and not doc.dirty
    doc.set_folders_open(list(doc.folders), True)
    assert calls == [1, 1] and all(info["open"] for info in doc.folders.values())


# ------------------------------------------------------------------ the feature list
def test_the_eye_on_a_folder_row_hides_and_shows_its_parts():
    doc, fos, parts, sk = _folders()
    app, w = _window(doc)
    lst = w.left.features
    assert _row(lst, "folder", fos["vars"]).data(ROLE_EYE) is None          # a folder of variables has no eye

    def click_eye():
        it = _row(lst, "folder", fos["first"])
        lst.scrollToItem(it)
        r = eye_rect(lst.visualItemRect(it), lst.viewport().rect().right())
        QTest.mouseClick(lst.viewport(), Qt.LeftButton, Qt.NoModifier, r.center())
        app.processEvents()
        return _row(lst, "folder", fos["first"]).data(ROLE_EYE)

    assert _row(lst, "folder", fos["first"]).data(ROLE_EYE) == "shown"
    assert click_eye() == "hidden"
    assert w.doc.hidden_parts == set(parts["first"])
    assert click_eye() == "shown"
    assert not w.doc.hidden_parts


def test_the_folder_menu_shows_or_hides_its_contents(monkeypatch):
    doc, fos, parts, sk = _folders()
    app, w = _window(doc)
    menus = _Menus(monkeypatch, choose="Hide contents")
    w._tree_context(f"folder:{fos['first']}", QPoint(0, 0))
    assert w.doc.hidden_parts == set(parts["first"])
    menus.choose = "Show contents"
    w._tree_context(f"folder:{fos['first']}", QPoint(0, 0))
    assert not w.doc.hidden_parts
    assert {"Expand all folders", "Collapse all folders"} <= set(menus.seen[0])
    w._tree_context(f"folder:{fos['vars']}", QPoint(0, 0))                 # nothing to hide: no entry
    assert "Hide contents" not in menus.seen[-1] and "Show contents" not in menus.seen[-1]


def test_right_click_on_empty_space_expands_and_collapses_all_folders(monkeypatch):
    doc, fos, parts, sk = _folders()
    app, w = _window(doc)
    lst = w.left.features
    below = QPoint(20, lst.visualItemRect(lst.item(lst.count() - 1)).bottom() + 30)
    assert lst.itemAt(below) is None                                        # empty space under the rows
    menus = _Menus(monkeypatch, choose="Collapse all folders")
    lst.customContextMenuRequested.emit(below)
    app.processEvents()
    assert menus.seen[-1] == {"Expand all folders": True, "Collapse all folders": True}
    assert not any(info["open"] for info in w.doc.folders.values())
    assert all(_row(lst, "feature", f).isHidden() for fo in fos.values() for f in w.doc.folder_members(fo))
    menus.choose = "Expand all folders"
    lst.customContextMenuRequested.emit(below)
    app.processEvents()
    assert all(info["open"] for info in w.doc.folders.values())
    assert not any(_row(lst, "feature", f).isHidden() for fo in fos.values() for f in w.doc.folder_members(fo))


def test_a_feature_rows_menu_has_them_too_and_they_are_greyed_without_folders(monkeypatch):
    doc, fos, parts, sk = _folders()
    app, w = _window(doc)
    menus = _Menus(monkeypatch)
    w._tree_context(f"feature:{sk}", QPoint(0, 0))
    assert menus.seen[-1].get("Expand all folders") is True
    for fo in list(w.doc.folders):
        w.doc.ungroup_folder(fo)
    app.processEvents()
    w._tree_context("list:", QPoint(0, 0))
    assert menus.seen[-1] == {"Expand all folders": False, "Collapse all folders": False}
