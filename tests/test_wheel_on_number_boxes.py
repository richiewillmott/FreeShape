"""#75: the mouse wheel over a number box in a feature dialog steps its value (Shift x10, Ctrl x0.1)."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))


def _wheel(w, notches, mods=None):
    from PySide6.QtCore import QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtWidgets import QApplication
    mods = mods if mods is not None else Qt.NoModifier
    ev = QWheelEvent(QPointF(5, 5), QPointF(w.mapToGlobal(QPoint(5, 5))), QPoint(0, 0), QPoint(0, 120 * notches),
                     Qt.NoButton, mods, Qt.NoScrollPhase, False)
    QApplication.sendEvent(w, ev)


def test_wheel_steps_depth_and_count():
    from PySide6.QtCore import Qt
    from test_nav import _window
    from PySide6.QtWidgets import QApplication
    app, w, vp = _window()
    while QApplication.activePopupWidget() is not None:      # (a popup another test left open takes the wheel)
        QApplication.activePopupWidget().close()
    e = w.doc.features[1]
    w.edit_feature(e["id"])
    app.processEvents()
    d = w.dialog
    ed = d.widgets["depth"]
    _wheel(ed, 1)
    assert d.feature["params"]["depth"] == 11.0 and ed.text() == "11"
    _wheel(ed, -2)
    assert d.feature["params"]["depth"] == 9.0
    _wheel(ed, 1, Qt.ShiftModifier)
    assert d.feature["params"]["depth"] == 19.0
    _wheel(ed, -1, Qt.ControlModifier)
    assert abs(d.feature["params"]["depth"] - 18.9) < 1e-9
    for _ in range(30):
        _wheel(ed, -1)
    assert d.feature["params"]["depth"] > 0                  # never below the box's smallest value
    ed.setText("#nope * 2")
    _wheel(ed, 1)
    assert ed.text() == "#nope * 2"                           # an expression is left as typed
    w.cancel_dialog()
