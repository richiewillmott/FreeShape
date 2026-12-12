"""#122: in Customize toolbar, new dividers can be made, and dividers are moved with the mouse as tools are.

While the window is open the dividers are drawn wider, in the accent colour, so they can be grabbed: drag one along
the toolbar and the drop line shows where it goes; let go of one over the window and it comes off (a new one goes
altogether). New dividers are dragged from the window onto the toolbar (the line shows where), or added after the
row picked with Add divider (Alt+D). They're saved with the toolbar and gone after Reset to default.

The window's colours are written as theme.INLINE_MAP knows them, so the dark theme has its own (as #115's review asked
for the Preview slider)."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import json  # noqa: E402
import re  # noqa: E402

import pytest  # noqa: E402

from freeshape.ui import toolbar_layout as TL  # noqa: E402


@pytest.fixture
def win(tmp_path):
    from PySide6.QtCore import QSettings
    from test_nav import _window
    app, w, vp = _window()
    w.settings = QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat)    # don't touch the real settings
    w.show()
    app.processEvents()
    yield app, w
    d = getattr(w, "_toolbar_dialog", None)
    if d is not None:
        d.close()
    app.processEvents()


def _window_open(app, w, name):
    d = TL.customize(w, name)
    d.move(w.geometry().right() + 50, w.geometry().bottom() + 50)   # (out of the toolbar's way)
    for _ in range(3):
        app.processEvents()                                 # (dividers are wider while customizing: laid out again)
    return w.toolbar_layouts[name], d


def _laid_out(tl):
    out = []
    for i in range(tl.lay.count()):
        x = tl.lay.itemAt(i).widget()
        out.append(TL.SPACE if x is None else x.property("toolbar_key"))
    return out


def _saved(w, name):
    raw = w.settings.value("toolbar/" + name)
    return json.loads(raw) if raw else None


def test_add_divider_puts_a_new_one_after_the_row_picked(win):
    app, w = win
    tl, d = _window_open(app, w, "sketch")
    d.select("extrude")
    key = d._add_divider()
    assert TL.is_new_divider(key) and tl.keys()[tl.keys().index("extrude") + 1] == key
    sep = tl.in_use[key]
    assert sep.objectName() == "sep" and not sep.isHidden() and sep.property("customizing")
    assert d.current() == key and tl.label(key) == "Divider" and _laid_out(tl) == tl.keys()
    assert key in _saved(w, "sketch")["items"]
    d.select(("tool", "line_mid"))                          # a tool in a ▾: after its ▾
    k2 = d._add_divider()
    assert tl.keys()[tl.keys().index("line") + 1] == k2 and k2 != key
    d.tree.setCurrentItem(None)                             # nothing picked: before the space (left of the right end)
    k3 = d._add_divider()
    assert tl.keys()[tl.keys().index(TL.SPACE) - 1] == k3
    from test_nav import _window                            # next time: there, as saved
    _app, w2, _vp = _window()
    tl2 = w2.toolbar_layouts["sketch"]
    tl2.load(w.settings)
    assert tl2.keys() == tl.keys() and tl2.in_use[key].objectName() == "sep"
    d.reset()                                               # Reset to default: gone
    assert tl.is_default() and not any(TL.is_new_divider(k) for k in tl.keys()) and sep.isHidden()


def test_a_new_divider_dragged_from_the_window_onto_the_toolbar(win):
    """The window's "drag a new divider" piece, dropped on the toolbar: a line shows where while it's over it, and
    the divider goes there."""
    from PySide6.QtCore import QMimeData, QPointF, Qt
    from PySide6.QtGui import QDragMoveEvent, QDropEvent
    app, w = win
    tl, d = _window_open(app, w, "studio")
    data = QMimeData()
    data.setData(TL.DIVIDER_MIME, b"1")
    revolve = tl.in_use["revolve"]
    pos = QPointF(revolve.geometry().left() + 2, 10)
    # (what the toolbar does with the drag's events: Qt delivers made-up drag events only during a real drag)
    move = QDragMoveEvent(pos.toPoint(), Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier)
    assert d.drag.eventFilter(tl.inner, move) and move.isAccepted()
    assert d.drag.line.isVisible() and d.drag.before == "revolve"
    drop = QDropEvent(pos, Qt.CopyAction, data, Qt.LeftButton, Qt.NoModifier)
    assert d.drag.eventFilter(tl.inner, drop) and drop.isAccepted()
    for _ in range(3):
        app.processEvents()
    keys = tl.keys()
    new = keys[keys.index("revolve") - 1]
    assert TL.is_new_divider(new) and keys[keys.index(new) - 1] == "extrude" and not d.drag.line.isVisible()
    assert d.chip.text().startswith("Drag a new divider")


def test_dividers_are_dragged_along_the_toolbar_and_off_it(win):
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    app, w = win
    tl, d = _window_open(app, w, "studio")
    sep = tl.in_use["divider2"]                             # between Sketch and Extrude
    assert sep.width() >= 13                                # (wider while customizing, to be grabbed)
    fillet = tl.in_use["fillet"]
    x = fillet.geometry().left() + 2
    QTest.mousePress(sep, Qt.LeftButton, Qt.NoModifier, QPoint(sep.width() // 2, 10))
    QTest.mouseMove(sep, sep.mapFrom(tl.inner, QPoint(x, 10)))
    app.processEvents()
    assert d.drag.line.isVisible() and d.drag.before == "fillet" and tl.keys().index("divider2") == 4   # not yet
    QTest.mouseRelease(sep, Qt.LeftButton, Qt.NoModifier, sep.mapFrom(tl.inner, QPoint(x, 10)))
    app.processEvents()
    assert tl.keys()[tl.keys().index("fillet") - 1] == "divider2" and _laid_out(tl) == tl.keys()
    off = sep.mapFromGlobal(d.frameGeometry().center())     # a built-in one onto the window: off (unticked)
    QTest.mousePress(sep, Qt.LeftButton, Qt.NoModifier, QPoint(sep.width() // 2, 10))
    QTest.mouseMove(sep, off)
    QTest.mouseRelease(sep, Qt.LeftButton, Qt.NoModifier, off)
    app.processEvents()
    assert "divider2" in tl.hidden and sep.isHidden()
    d.select("chamfer")
    key = d._add_divider()                                  # a new one onto the window: gone
    app.processEvents()
    new = tl.in_use[key]
    off = new.mapFromGlobal(d.frameGeometry().center())
    QTest.mousePress(new, Qt.LeftButton, Qt.NoModifier, QPoint(new.width() // 2, 10))
    QTest.mouseMove(new, off)
    QTest.mouseRelease(new, Qt.LeftButton, Qt.NoModifier, off)
    app.processEvents()
    assert key not in tl.keys() and key not in tl.hidden and new.isHidden()
    assert key not in d.keys()
    d.close()                                               # closed: dividers as they were
    app.processEvents()
    assert not tl.in_use["divider3"].property("customizing") and tl.in_use["divider3"].width() < 13


def test_the_windows_colours_follow_the_theme(win):
    """Every inline colour the Customize toolbar window uses is one theme.INLINE_MAP knows, so in the dark theme
    it has the dark theme's colour; and they change back with the theme."""
    from PySide6.QtWidgets import QWidget
    from freeshape.ui import theme
    app, w = win
    w.set_theme("dark", save=False)
    try:
        tl, d = _window_open(app, w, "sketch")
        d.say("a note")
        d.drop_hint(True)
        d.drag._mark("circle")
        styled = [x for x in [d] + d.findChildren(QWidget) + [tl.in_use["circle"]] if x.styleSheet()]
        assert len(styled) >= 4
        for x in styled:
            light = re.findall(r"#[0-9a-fA-F]{6}", x.property("light_css") or x.styleSheet())
            assert all(c.lower() in theme.INLINE_MAP for c in light), (x.objectName(), light)
            assert not any(c.lower() in theme.INLINE_MAP for c in re.findall(r"#[0-9a-fA-F]{6}", x.styleSheet()))
        d.drag._mark(None)
        d.drop_hint(False)
        w.set_theme("light", save=False)
        assert "#1f2328" in d.note.styleSheet() and "#d5d9de" in d.drop.styleSheet()
    finally:
        w.set_theme("light", save=False)
