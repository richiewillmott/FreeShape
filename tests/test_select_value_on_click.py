"""As in Onshape: a click into a number box selects its whole value, so typing replaces it; a second click (or
Left / Right) puts the cursor in it to edit part of it."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import pytest  # noqa: E402

_SHOWN = []                     # the main windows these tests show (and make active)


@pytest.fixture(autouse=True)
def _close_shown_windows():
    """Each window a test here shows is closed when the test ends. Left open, it stayed the active window for the
    rest of the run, so on a real display later tests' keys (a window shortcut such as Delete) went to it."""
    yield
    from PySide6.QtWidgets import QApplication
    while _SHOWN:
        w = _SHOWN.pop()
        for doc in w.docs.values():
            doc.dirty = False               # (nothing to save: closing doesn't stop to ask)
        w.close()
        w.deleteLater()
    app = QApplication.instance()
    if app is not None:
        app.processEvents()


def _click(app, w, x=6):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    QTest.mouseClick(w, Qt.LeftButton, Qt.NoModifier, QPoint(x, w.height() // 2))
    app.processEvents()


def _active(app, w):
    """Show w and wait until it is the active window: on a real display a click that lands before that gives the
    box its focus only once the window turns active, not from the mouse."""
    from PySide6.QtTest import QTest
    w.show()
    w.raise_()
    w.activateWindow()
    assert QTest.qWaitForWindowActive(w)
    app.processEvents()


def _shown(app):
    from test_nav import _window
    app, w, vp = _window()
    _SHOWN.append(w)
    _active(app, w)
    return app, w, vp


def test_a_click_in_the_depth_box_takes_the_whole_value_and_typing_replaces_it():
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    app, w, vp = _shown(None)
    w.edit_feature(w.doc.features[1]["id"])
    app.processEvents()
    d = w.dialog
    ed = d.widgets["depth"]
    assert ed.text() == "10" and not ed.hasFocus()
    _click(app, ed, ed.width() - 6)
    assert ed.hasFocus() and ed.selectedText() == "10"        # the whole value, wherever the click was
    QTest.keyClicks(ed, "25")
    app.processEvents()
    assert ed.text() == "25" and d.feature["params"]["depth"] == 25.0
    _click(app, ed, ed.width() - 6)                          # (already in it: the click puts the cursor there)
    assert not ed.hasSelectedText()
    vp.setFocus()
    app.processEvents()
    _click(app, ed)
    assert ed.selectedText() == "25"
    QTest.keyClick(ed, Qt.Key_Left)                          # an arrow key lets go of the selection too
    assert not ed.hasSelectedText()
    w.cancel_dialog()


def test_every_number_box_in_a_feature_dialog_does_it_and_the_variable_value_box():
    app, w, vp = _shown(None)
    w.edit_feature(w.doc.features[1]["id"])
    app.processEvents()
    d = w.dialog
    boxes = [d.widgets[s["key"]] for s in d.schema if s.get("t") == "num" and s["key"] in d.widgets]
    assert len(boxes) >= 2
    assert all(b.property("select_on_click") for b in boxes)
    w.cancel_dialog()
    w.start_feature("variable")
    app.processEvents()
    d = w.dialog
    assert d.widgets["expr"].property("select_on_click")         # a value
    assert not d.widgets["name"].property("select_on_click")     # a name is left as Qt has it
    w.cancel_dialog()


def test_a_drag_across_part_of_the_value_keeps_just_that_part():
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication, QLineEdit, QVBoxLayout, QWidget
    from freeshape.ui.valuebox import select_on_click
    app = QApplication.instance() or QApplication([])
    top = QWidget()
    lay = QVBoxLayout(top)
    other, ed = QLineEdit("x"), select_on_click(QLineEdit("123456"))
    lay.addWidget(other)
    lay.addWidget(ed)
    _active(app, top)
    other.setFocus()
    app.processEvents()
    y = ed.height() // 2
    QTest.mousePress(ed, Qt.LeftButton, Qt.NoModifier, QPoint(4, y))
    QTest.mouseMove(ed, QPoint(18, y))
    QTest.mouseRelease(ed, Qt.LeftButton, Qt.NoModifier, QPoint(18, y))
    app.processEvents()
    assert ed.hasSelectedText() and ed.selectedText() != "123456"
    top.close()


def test_spin_boxes_and_the_section_offset_do_it_too():
    from PySide6.QtWidgets import QApplication, QDoubleSpinBox, QLineEdit, QVBoxLayout, QWidget
    from freeshape.ui.valuebox import select_on_click
    app = QApplication.instance() or QApplication([])
    top = QWidget()
    lay = QVBoxLayout(top)
    other, sb = QLineEdit("x"), select_on_click(QDoubleSpinBox())
    sb.setValue(12.5)
    lay.addWidget(other)
    lay.addWidget(sb)
    _active(app, top)
    other.setFocus()
    app.processEvents()
    _click(app, sb.lineEdit(), 4)
    assert sb.hasFocus() and sb.lineEdit().selectedText() == sb.lineEdit().text()
    _click(app, sb.lineEdit(), 4)
    assert not sb.lineEdit().hasSelectedText()
    top.close()
    app, w, vp = _shown(None)
    w.toggle_section()
    app.processEvents()
    assert w.section_panel.offset.property("select_on_click")
    w.toggle_section()
