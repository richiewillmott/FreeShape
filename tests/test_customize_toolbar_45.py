"""#45: put the toolbar's tools in the order you want (to lay them out as Onshape does, say, or bring the Sketch
toolbar's Extrude in from its far right end), on the Part Studio, Sketch, Assembly and Drawing toolbars.

As in Onshape: right-click a toolbar, Customize toolbar…; while that is open, drag tools along the toolbar (or in its
list) to move them, untick them to take them off; Reset to default puts the toolbar back. Each toolbar's order is
saved in the settings."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import json  # noqa: E402

import pytest  # noqa: E402

from freeshape.ui import toolbar_layout as TL  # noqa: E402


@pytest.fixture
def win(tmp_path):
    from PySide6.QtCore import QSettings
    from test_nav import _window
    app, w, vp = _window()
    w.settings = QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat)    # don't touch the real settings
    yield app, w
    d = getattr(w, "_toolbar_dialog", None)
    if d is not None:
        d.close()
    app.processEvents()


def _laid_out(tl):
    """The toolbar's keys in the order its layout has them now (the space too)."""
    out = []
    for i in range(tl.lay.count()):
        w = tl.lay.itemAt(i).widget()
        out.append(TL.SPACE if w is None else w.property("toolbar_key"))
    return out


def _shown(tl):
    return [k for k in _laid_out(tl) if k == TL.SPACE or not tl.widgets[k].isHidden()]


def test_every_toolbar_has_its_tools_dividers_and_space_as_they_come(win):
    app, w = win
    assert list(w.toolbar_layouts) == ["studio", "sketch", "assembly", "drawing"]
    for name, tl in w.toolbar_layouts.items():
        assert len(set(tl.default)) == len(tl.default)
        assert tl.order == tl.default == _laid_out(tl) and tl.is_default()
        assert tl.default.count(TL.SPACE) == 1 and any(k.startswith("divider") for k in tl.default)
        assert tl.default[:2] == ["undo", "redo"]
    studio, sketch = w.toolbar_layouts["studio"], w.toolbar_layouts["sketch"]
    assert studio.default[3:6] == ["sketch", "divider2", "extrude"]
    assert {"linear_pattern", "thicken", "configurations"} <= set(studio.default)    # ▾ buttons by their first tool
    assert "circular_pattern" not in studio.default
    assert sketch.default[3] == "select" and sketch.default[-2:] == ["extrude", "finish_sketch"]
    assert "(and 2 more under ▾)" in sketch.label("extrude") and sketch.label("extrude").startswith("Extrude")


def test_moving_a_tool_moves_it_on_the_toolbar_and_is_kept_for_next_time(win):
    app, w = win
    tl = w.toolbar_layouts["sketch"]
    tl.move("extrude", tl.order.index("select") + 1)        # Extrude in from the far right, after Select
    tl.save(w.settings)
    assert _laid_out(tl)[3:5] == ["select", "extrude"] and tl.order == _laid_out(tl)
    assert json.loads(w.settings.value("toolbar/sketch"))["order"][4] == "extrude"
    assert w.settings.value("toolbar/studio") is None                        # the others: as they come
    # next time FreeShape starts
    from test_nav import _window
    _app, w2, _vp = _window()
    tl2 = w2.toolbar_layouts["sketch"]
    assert tl2.is_default()                                                  # (the tests don't load yours)
    tl2.load(w.settings)
    assert tl2.order == tl.order and _laid_out(tl2) == tl.order


def test_tools_can_be_taken_off_and_put_back(win):
    app, w = win
    tl = w.toolbar_layouts["studio"]
    tl.apply(hidden={"draft", "rib", "divider9"})
    assert tl.widgets["draft"].isHidden() and tl.widgets["rib"].isHidden() and tl.widgets["divider9"].isHidden()
    assert "draft" not in _shown(tl) and "chamfer" in _shown(tl)
    tl.apply(hidden={"rib"})
    assert not tl.widgets["draft"].isHidden() and tl.widgets["rib"].isHidden()
    tl.apply(hidden={"finish_sketch", "configurations", TL.SPACE, "nothing"})  # these can't be: nothing happens
    assert tl.hidden == set()


def test_the_configuration_list_still_shows_itself_only_with_configurations(win):
    app, w = win
    tl = w.toolbar_layouts["studio"]
    box = tl.widgets["configurations"]
    assert box is w.config_box and box.isHidden()
    tl.move("configurations", 0)
    tl.apply(hidden=set(tl.widgets))
    assert box.isHidden()                                   # not shown by being moved, nor hidden by Customize


def test_a_tool_added_in_a_later_version_goes_next_to_the_one_before_it(win):
    app, w = win
    tl = w.toolbar_layouts["studio"]
    saved = [k for k in tl.default if k not in ("helix", "variable")] + ["gone_tool"]
    saved.remove("plane")
    saved.insert(0, "plane")                                # moved to the left end in an older version
    got = tl.complete(saved)
    assert "gone_tool" not in got and sorted(got) == sorted(tl.default)
    assert got[:2] == ["plane", "helix"]                    # new: after the one before it by default, where it is
    assert got[got.index("divider9") + 1] == "variable"


def test_saved_orders_that_cant_be_read_are_ignored(win):
    app, w = win
    tl = w.toolbar_layouts["drawing"]
    for bad in ("not json", json.dumps([1, 2]), json.dumps({"order": ["pdf", "pdf", "xx"], "hidden": ["dim"]})):
        w.settings.setValue("toolbar/drawing", bad)
        tl.load(w.settings)
        assert sorted(tl.order) == sorted(tl.default)
    assert tl.order == tl.default and tl.hidden == {"dim"}          # (the rest of the tools round PDF, as they come)


def test_anything_put_on_a_toolbar_later_stays_on_it(win):
    from PySide6.QtWidgets import QToolButton
    app, w = win
    tl = w.toolbar_layouts["assembly"]
    extra = QToolButton()
    tl.lay.addWidget(extra)
    tl.move("bom", 0)
    assert tl.lay.indexOf(extra) == tl.lay.count() - 1


# ---------------------------------------------------------------------------------------- right-click, the window

def test_right_clicking_a_toolbar_offers_customize_and_reset(win):
    app, w = win
    m = TL.toolbar_menu(w, 1)
    acts = [a for a in m.actions() if not a.isSeparator()]
    assert [a.text() for a in acts] == ["Customize toolbar…", "Reset toolbar to default"]
    assert not acts[1].isEnabled()                          # nothing to reset yet
    tl = w.toolbar_layouts["sketch"]
    tl.move("extrude", 0)
    tl.save(w.settings)
    m = TL.toolbar_menu(w, 1)
    acts = [a for a in m.actions() if not a.isSeparator()]
    assert acts[1].isEnabled()
    acts[1].trigger()
    assert tl.is_default() and _laid_out(tl) == tl.default and w.settings.value("toolbar/sketch") is None
    acts[0].trigger()
    d = w._toolbar_dialog
    assert d.isVisible() and d.which.currentData() == "sketch" and d.keys() == tl.order
    strip = w.tool_stack.widget(1)
    assert strip.menu_hook is not None and strip.menu_hook().actions()[0].text() == "Customize toolbar…"


def test_the_list_runs_left_to_right_with_a_tick_for_each_tool(win):
    from PySide6.QtCore import Qt
    app, w = win
    d = TL.customize(w, "studio")
    tl = w.toolbar_layouts["studio"]
    assert d.keys() == tl.order
    rows = {d.list.item(i).data(Qt.UserRole): d.list.item(i) for i in range(d.list.count())}
    assert rows["fillet"].checkState() == Qt.Checked and rows["fillet"].text().startswith("Fillet")
    assert rows["divider1"].text() == "Divider" and rows[TL.SPACE].text().startswith("Space")
    for k in ("configurations", TL.SPACE):
        assert not rows[k].flags() & Qt.ItemIsUserCheckable and rows[k].toolTip().startswith("Can't be taken off")
    rows["shell"].setCheckState(Qt.Unchecked)               # untick: off the toolbar, and saved
    assert tl.widgets["shell"].isHidden() and "shell" in json.loads(w.settings.value("toolbar/studio"))["hidden"]
    d.list.item(d.keys().index("shell")).setCheckState(Qt.Checked)
    assert not tl.widgets["shell"].isHidden()
    assert w.settings.value("toolbar/studio") is None       # as it came: nothing kept


def test_dragging_in_the_list_moves_the_tool_on_the_toolbar(win):
    from PySide6.QtCore import QModelIndex
    app, w = win
    d = TL.customize(w, "sketch")
    tl = w.toolbar_layouts["sketch"]
    src = d.keys().index("extrude")
    assert d.list.model().moveRow(QModelIndex(), src, QModelIndex(), 4)
    assert d.keys()[4] == "extrude" and tl.order == d.keys() == _laid_out(tl)
    assert json.loads(w.settings.value("toolbar/sketch"))["order"] == tl.order


def test_move_up_and_down_buttons(win):
    app, w = win
    d = TL.customize(w, "drawing")
    tl = w.toolbar_layouts["drawing"]
    d.select("pdf")
    i = tl.order.index("pdf")
    d.b_up.click()
    assert tl.order.index("pdf") == i - 1 and d.current_key() == "pdf" and _laid_out(tl) == tl.order
    d.b_down.click()
    d.b_down.click()
    assert tl.order.index("pdf") == i + 1
    d.select("undo")
    d.b_up.click()                                          # already at the left end
    assert tl.order[0] == "undo"
    d.reset()
    assert tl.is_default() and d.keys() == tl.default and not d.b_reset.isEnabled()


def test_switching_toolbars_in_the_window(win):
    from PySide6.QtWidgets import QToolButton
    app, w = win
    view = next(b for b in w.findChildren(QToolButton) if b.objectName() == "menuButton" and b.text() == "View")
    assert "Customize toolbar…" in [a.text() for a in view.menu().actions()]
    d = w.customize_toolbar()                               # View → Customize toolbar…: the toolbar shown
    assert d.which.currentData() == "studio"
    d.which.setCurrentIndex(2)
    assert d.layout_ is w.toolbar_layouts["assembly"] and d.keys() == w.toolbar_layouts["assembly"].order
    assert TL.customize(w, "drawing") is d and d.which.currentData() == "drawing"


def test_dragging_a_tool_along_the_toolbar(win):
    """While Customize toolbar is open, a tool dragged along the toolbar follows the mouse, and clicking a tool picks
    it in the list rather than starting it."""
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    app, w = win
    w.show()
    app.processEvents()
    tl = w.toolbar_layouts["studio"]
    d = TL.customize(w, "studio")
    app.processEvents()
    fillet, extrude = tl.widgets["fillet"], tl.widgets["extrude"]
    QTest.mouseClick(fillet, Qt.LeftButton)
    app.processEvents()
    assert w.dialog is None and d.current_key() == "fillet"     # picked in the list, not started
    # drag Fillet to just left of Extrude
    x = extrude.geometry().left() + 2
    QTest.mousePress(fillet, Qt.LeftButton, Qt.NoModifier, QPoint(5, 5))
    QTest.mouseMove(fillet, fillet.mapFrom(tl.inner, QPoint(x, 10)))
    QTest.mouseRelease(fillet, Qt.LeftButton, Qt.NoModifier, fillet.mapFrom(tl.inner, QPoint(x, 10)))
    app.processEvents()
    if tl.order.index("fillet") != tl.order.index("extrude") - 1:      # (a platform whose QTest moves don't drag)
        d.drag_to("fillet", x)
    assert tl.order.index("fillet") == tl.order.index("extrude") - 1 and _laid_out(tl) == tl.order
    assert d.keys() == tl.order
    # into the gap the space makes: just past the last tool on the left stays on the left; past its middle, right
    last_left = max((tl.widgets[k] for k in tl.order[:tl.order.index(TL.SPACE)]
                     if tl.widgets[k] is not None and tl.widgets[k].isVisible()), key=lambda b: b.geometry().right())
    first_right = tl.widgets["section"]
    if first_right.geometry().left() - last_left.geometry().right() > 40:
        d.drag_to("fillet", last_left.geometry().right() + 10)
        assert tl.order.index("fillet") < tl.order.index(TL.SPACE)
        d.drag_to("fillet", first_right.geometry().left() - 10)
        assert tl.order.index(TL.SPACE) < tl.order.index("fillet") < tl.order.index("section")
    d.close()
    app.processEvents()
    assert w._toolbar_dialog is None
    assert TL.customize(w, "studio").isVisible()            # (opens again once closed)
    w._toolbar_dialog.close()
    app.processEvents()
    fillet.click()                                          # closed: the tools work again
    app.processEvents()
    assert w.dialog is not None and w.dialog.ftype == "fillet"
    w.cancel_dialog()
