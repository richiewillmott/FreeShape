"""With the mouse over a pick's row in a feature dialog's selection box, that pick stands out in the view (drawn in
red over everything else), so it is plain what the row's × will take out."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402
from PySide6.QtCore import QEvent, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QMouseEvent  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from freeshape.ui.viewport import Pick  # noqa: E402


def _over_row(app, field, i, at=None):
    """Move the mouse over row i of a selection box (at: a point in the row); None: move it out of the box.
    (The event is sent straight to the list: headless, a move sent through the window system doesn't always
    arrive.)"""
    lst = field.list
    if i is None:
        QApplication.sendEvent(lst, QEvent(QEvent.Leave))
    else:
        pos = QPointF(at if at is not None else lst.visualItemRect(lst.item(i)).center())
        move = QMouseEvent(QEvent.MouseMove, pos, lst.viewport().mapToGlobal(pos), Qt.NoButton, Qt.NoButton,
                           Qt.NoModifier)
        QApplication.sendEvent(lst.viewport(), move)
    app.processEvents()


def _dialog(ftype):
    from test_select_other_keys import _win
    app, w, vp = _win()
    pid = next(iter(w.doc.state.parts))
    w.start_feature(ftype)
    app.processEvents()
    return app, w, vp, pid, w.dialog


def _kinds(vp):
    return [kind for kind, _g in vp.overlay_focus]


def test_the_edge_under_the_mouse_stands_out_and_follows_the_rows():
    app, w, vp, pid, d = _dialog("fillet")
    for ei in (0, 1, 2):
        d.handle_pick(Pick("edge", (pid, ei)))
    app.processEvents()
    fld = d.active_field
    assert len(fld.items) == 3 and vp.overlay_focus == []
    _over_row(app, fld, 1)
    assert _kinds(vp) == ["poly"]
    second = np.asarray(vp.overlay_focus[0][1])
    _over_row(app, fld, 2)
    third = np.asarray(vp.overlay_focus[0][1])
    assert _kinds(vp) == ["poly"] and not (second.shape == third.shape and np.allclose(second, third))
    vp.grab()                                                   # (the view draws with a highlight in it)
    _over_row(app, fld, None)                                   # out of the box: nothing stands out
    assert vp.overlay_focus == []
    # the × of the second row: that pick goes, the mouse stays where it is, and the pick of the row that moves
    # up under it (the third) stands out
    x = fld.list._x_rect(1).center()
    _over_row(app, fld, 1, x)
    QTest.mouseClick(fld.list.viewport(), Qt.LeftButton, Qt.NoModifier, x)
    app.processEvents()
    assert len(fld.items) == 2
    assert _kinds(vp) == ["poly"] and np.allclose(np.asarray(vp.overlay_focus[0][1]), third)
    d._do_preview()                                             # a preview refreshes the rows: it stays
    assert _kinds(vp) == ["poly"] and np.allclose(np.asarray(vp.overlay_focus[0][1]), third)
    w.cancel_dialog()                                           # closing the dialog clears it
    assert vp.overlay_focus == []


def test_faces_edges_and_vertices_each_show_as_what_they_are():
    app, w, vp, pid, d = _dialog("plane")
    fld = d.fields["refs_sel"]
    d.activate(fld)
    d.handle_pick(Pick("face", (pid, 0)))
    d.handle_pick(Pick("edge", (pid, 0)))
    d.handle_pick(Pick("vertex", (pid, 0)))
    app.processEvents()
    assert [k for k, _r in fld.items] == ["face", "edge", "vertex"]
    _over_row(app, fld, 0)
    assert _kinds(vp) == ["mesh"]
    _over_row(app, fld, 1)
    assert _kinds(vp) == ["poly"]
    _over_row(app, fld, 2)                                      # a vertex: a dot of a fixed size on screen
    ((kind, (at, size, _rgb)),) = vp.overlay_focus
    assert kind == "point" and len(at) == 3 and size > 9
    vp.grab()
    w.cancel_dialog()
    assert vp.overlay_focus == []


def test_a_part_shows_whole_and_another_boxs_rows_leave_the_highlight_alone():
    app, w, vp, pid, d = _dialog("boolean")
    boxes = [f for f in d.fields.values() if "part" in f.want]
    fld = boxes[0]
    d.activate(fld)
    d.handle_pick(Pick("part", (pid,)))
    app.processEvents()
    assert [k for k, _r in fld.items] == ["part"]
    _over_row(app, fld, 0)
    assert _kinds(vp) == ["mesh"]
    for other in d.fields.values():                             # another box's rows are rebuilt: not its to clear
        if other is not fld:
            other.refresh(w.doc)
    assert _kinds(vp) == ["mesh"]
    w.cancel_dialog()
    assert vp.overlay_focus == []
