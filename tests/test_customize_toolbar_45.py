"""#45: lay each toolbar out the way you want (as Onshape's default, say, or with the Sketch toolbar's Extrude in from
its far right end), on the Part Studio, Sketch, Assembly and Drawing toolbars.

As in Onshape: right-click a toolbar, Customize toolbar…; while its window is open, drag tools along the toolbar, onto
another to share its ▾, or onto the window to take them off; in the window's list, drag rows to move them, tools
into and out of ▾ buttons, untick what you don't want. Reset to default puts the toolbar back. Each toolbar's layout
is saved in the settings. The icons the window shows are FreeShape's own, saved with the rest and replaceable."""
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
    """The toolbar's entry keys in the order its layout has them now (the space too)."""
    out = []
    for i in range(tl.lay.count()):
        w = tl.lay.itemAt(i).widget()
        out.append(TL.SPACE if w is None else w.property("toolbar_key"))
    return out


def _shown(tl):
    return [k for k in _laid_out(tl) if k == TL.SPACE or not tl.in_use[k].isHidden()]


def _saved(w, name):
    raw = w.settings.value("toolbar/" + name)
    return json.loads(raw) if raw else None


# ------------------------------------------------------------------------------------------------- the entries

def test_every_toolbar_has_its_buttons_dividers_and_space_as_they_come(win):
    app, w = win
    assert list(w.toolbar_layouts) == ["studio", "sketch", "assembly", "drawing", "dwg_sketch"]
    for name, tl in w.toolbar_layouts.items():
        assert tl.entries == tl.default and tl.is_default() and tl.keys() == _laid_out(tl)
        assert len(set(tl.keys())) == len(tl.keys())
        assert tl.keys().count(TL.SPACE) == 1 and any(k.startswith("divider") for k in tl.keys())
        assert tl.keys()[:2] == ["undo", "redo"]
    studio, sketch = w.toolbar_layouts["studio"], w.toolbar_layouts["sketch"]
    assert studio.keys()[3:6] == ["sketch", "divider2", "extrude"]
    assert studio.entry("linear_pattern") == ["linear_pattern", "circular_pattern", "curve_pattern", "point_pattern"]
    assert sketch.entry("line") == ["line", "line_mid"] and sketch.keys()[3] == "select"
    assert sketch.keys()[-2:] == ["extrude", "finish_sketch"]
    assert sketch.entry("extrude") == ["extrude", "revolve", "sweep"]
    assert sketch.label("extrude").startswith("Extrude") and sketch.label("extrude").endswith("▾ and 2 more")


def test_buttons_other_code_reaches_stay_on_their_own(win):
    app, w = win
    studio, sketch = w.toolbar_layouts["studio"], w.toolbar_layouts["sketch"]
    for tl, name in ((sketch, "select"), (sketch, "construction"), (studio, "undo"), (studio, "flat"),
                     (studio, "simulation"), (studio, "plugin"), (studio, "section")):
        assert not tl.tools[name]["groupable"], name
    assert sketch.tools["dimension"]["groupable"] and sketch.tools["coincident"]["groupable"]
    assert studio.tools["mirror"]["groupable"] and studio.tools["enclose"]["groupable"]
    assert not sketch.can_join("construction", "line") and not sketch.can_join("line", "select")
    assert not studio.can_join("undo", "redo") and not studio.can_join("mirror", "flat")
    assert not sketch.can_join("extrude", "line")              # a command and sketch tools: not under one ▾


# ------------------------------------------------------------------------------------- moving, grouping, saving

def test_moving_a_tool_moves_it_on_the_toolbar_and_is_kept_for_next_time(win):
    app, w = win
    tl = w.toolbar_layouts["sketch"]
    tl.move("extrude", tl.keys().index("select") + 1)        # Extrude in from the far right, after Select
    tl.save(w.settings)
    assert _laid_out(tl)[3:5] == ["select", "extrude"] and tl.keys() == _laid_out(tl)
    assert _saved(w, "sketch")["items"][4] == ["extrude", "revolve", "sweep"]
    assert _saved(w, "studio") is None                       # the others: as they come
    from test_nav import _window                             # next time FreeShape starts
    _app, w2, _vp = _window()
    tl2 = w2.toolbar_layouts["sketch"]
    assert tl2.is_default()                                  # (the tests don't load yours)
    tl2.load(w.settings)
    assert tl2.entries == tl.entries and _laid_out(tl2) == tl.keys()


def test_a_tool_comes_out_of_its_dropdown_onto_its_own_button(win):
    """otaolafranc's example: Line and Midpoint line share a ▾; Midpoint line can have a button of its own."""
    app, w = win
    tl = w.toolbar_layouts["sketch"]
    shared = tl.in_use["line"]
    assert tl.split("line_mid")
    assert tl.entry("line") == ["line"] and tl.entry("line_mid") == ["line_mid"]
    assert tl.keys().index("line_mid") == tl.keys().index("line") + 1 and tl.keys() == _laid_out(tl)
    lone = tl.in_use["line_mid"]
    assert lone is not shared and lone.property("icon_name") == "line_mid" and lone.menu() is None
    assert w._sketch_buttons["line_mid"] is lone and w._sketch_buttons["line"] is tl.in_use["line"]
    started = []
    w._sk_tool = lambda t: started.append(t)
    lone.click()
    tl.in_use["line"].click()
    assert started == ["line_mid", "line"]
    w._sketch_tool_changed("line_mid")                       # it lights up while in use, as built buttons do
    assert lone.isChecked() and not tl.in_use["line"].isChecked()
    assert not tl.split("line_mid")                          # (on its own already)


def test_tools_go_into_another_dropdown(win):
    app, w = win
    tl = w.toolbar_layouts["sketch"]
    assert tl.join("circle", "line")                         # Circle's ▾ (Circle, Ellipse) into Line's
    assert tl.entry("line") == ["line", "line_mid", "circle", "ellipse"] and tl.entry("circle") is None
    b = tl.in_use["line"]
    assert [a.text() for a in b.menu().actions()] == ["Line (L)", "Midpoint line", "Circle (C)", "Ellipse"]
    started = []
    w._sk_tool = lambda t: started.append(t)
    b.menu().actions()[2].trigger()
    assert started == ["circle"]
    w._sketch_tool_changed("ellipse")
    assert b.isChecked() and b.property("icon_name") == "ellipse"    # the ▾ shows the one in use, as built ones do
    studio = w.toolbar_layouts["studio"]                     # commands too: Mirror under the patterns' ▾
    assert studio.join("mirror", "linear_pattern")
    assert studio.entry("linear_pattern")[-1] == "mirror"
    begun = []
    w.start_feature = lambda t: begun.append(t)
    studio.in_use["linear_pattern"].menu().actions()[-1].trigger()
    assert begun == ["mirror"]
    assert not tl.join("extrude", "line") and tl.entry("extrude") == ["extrude", "revolve", "sweep"]


def test_order_in_a_dropdown_and_the_one_it_shows(win):
    app, w = win
    tl = w.toolbar_layouts["sketch"]
    assert tl.move_in_group("line_mid", -1)
    assert tl.entry("line_mid") == ["line_mid", "line"] and tl.in_use["line_mid"].property("icon_name") == "line_mid"
    assert not tl.move_in_group("line_mid", -1)              # first already
    tl.apply(hidden={"line_mid"})
    assert tl.move_in_group("line_mid", 1)                   # a ▾ that was off stays off under its new first tool
    assert tl.entry("line") == ["line", "line_mid"] and tl.hidden == {"line"}


def test_dropdowns_are_saved_and_come_back_and_reset_puts_back_the_buttons_as_built(win):
    app, w = win
    tl = w.toolbar_layouts["sketch"]
    built = dict(tl.in_use)
    tl.split("line_mid")
    tl.join("circle", "rect")
    tl.save(w.settings)
    assert ["rect", "center_rect", "rect3", "circle", "ellipse"] in _saved(w, "sketch")["items"]
    from test_nav import _window
    _app, w2, _vp = _window()
    tl2 = w2.toolbar_layouts["sketch"]
    tl2.load(w.settings)
    assert tl2.entries == tl.entries
    assert [a.text() for a in tl2.in_use["rect"].menu().actions()][-2:] == ["Circle (C)", "Ellipse"]
    tl.reset(w.settings)
    assert tl.is_default() and _saved(w, "sketch") is None
    assert all(tl.in_use[k] is built[k] for k in tl.keys())   # the buttons as built, not copies
    assert w._sketch_buttons["line_mid"] is built["line"] and w._sketch_buttons["circle"] is built["circle"]
    assert not any(not b.isHidden() and b.property("toolbar_key") is None for b in tl._made.values())


def test_tools_can_be_taken_off_and_put_back(win):
    app, w = win
    tl = w.toolbar_layouts["studio"]
    tl.apply(hidden={"draft", "rib", "divider9"})
    assert tl.in_use["draft"].isHidden() and tl.in_use["rib"].isHidden() and tl.in_use["divider9"].isHidden()
    assert "draft" not in _shown(tl) and "chamfer" in _shown(tl)
    tl.apply(hidden={"rib"})
    assert not tl.in_use["draft"].isHidden() and tl.in_use["rib"].isHidden()
    tl.apply(hidden={"configurations", TL.SPACE, "nothing"})  # these can't be: nothing happens
    assert tl.hidden == set()
    sketch = w.toolbar_layouts["sketch"]
    sketch.apply(hidden={"finish_sketch"})
    assert sketch.hidden == set() and not sketch.in_use["finish_sketch"].isHidden()


def test_the_configuration_list_still_shows_itself_only_with_configurations(win):
    app, w = win
    tl = w.toolbar_layouts["studio"]
    box = tl.in_use["configurations"]
    assert box is w.config_box and box.isHidden()
    tl.move("configurations", 0)
    tl.apply(hidden=set(tl.keys()))
    assert box.isHidden()                                   # not shown by being moved, nor hidden by Customize


def test_tools_added_in_a_later_version_go_into_their_dropdown_or_next_to_the_one_before(win):
    app, w = win
    tl = w.toolbar_layouts["studio"]
    saved = [e for e in tl.default if e not in (["helix"], ["variable", "variables_table"])]
    saved = [[n for n in e if n != "enclose"] if isinstance(e, list) else e for e in saved]
    saved.remove(["plane"])
    saved.insert(0, ["plane"])                              # moved to the left end in an older version
    saved.append(["gone_tool"])
    saved.append("gone_divider")
    got = tl.complete(saved)
    assert sorted(map(str, got)) == sorted(map(str, tl.default))
    assert got[0] == ["plane"] and got[got.index(["axis_circle"]) + 1] == ["helix"]   # helix after the one before it
    assert ["thicken", "enclose"] in got                     # back in its own ▾
    assert got[got.index("divider9") + 1] == ["variable", "variables_table"]


def test_saved_layouts_that_cant_be_read_are_ignored(win):
    app, w = win
    tl = w.toolbar_layouts["drawing"]
    for bad in ("not json", json.dumps([1, 2]), json.dumps({"items": "x"}),
                json.dumps({"items": [["pdf"], ["pdf", "xx"], 7, "zz"], "hidden": ["dim", 3]})):
        w.settings.setValue("toolbar/drawing", bad)
        tl.load(w.settings)
        assert sorted(map(str, tl.entries)) == sorted(map(str, tl.default))
    assert tl.entries[0] == ["undo"] and tl.hidden == {"dim"}
    w.settings.setValue("toolbar/sketch", json.dumps({"items": [["line", "select", "extrude", "circle"]]}))
    sk = w.toolbar_layouts["sketch"]
    sk.load(w.settings)                                     # what can't share a ▾ is given buttons of its own
    assert sk.entry("line") == ["line", "line_mid", "circle", "ellipse"] and sk.entry("select") == ["select"]
    assert sk.entry("extrude") == ["extrude", "revolve", "sweep"]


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
    assert not acts[1].isEnabled() and not acts[0].icon().isNull()
    tl = w.toolbar_layouts["sketch"]
    tl.move("extrude", 0)
    tl.save(w.settings)
    acts = [a for a in TL.toolbar_menu(w, 1).actions() if not a.isSeparator()]
    assert acts[1].isEnabled()
    acts[1].trigger()
    assert tl.is_default() and _laid_out(tl) == tl.keys() and _saved(w, "sketch") is None
    acts[0].trigger()
    d = w._toolbar_dialog
    assert d.isVisible() and d.which.currentData() == "sketch" and d.keys() == tl.keys()
    strip = w.tool_stack.widget(1)
    assert strip.menu_hook is not None and strip.menu_hook().actions()[0].text() == "Customize toolbar…"


def _rows(d):
    return {d.tree.topLevelItem(i).data(0, TL.ROLE)[1]: d.tree.topLevelItem(i)
            for i in range(d.tree.topLevelItemCount())}


def test_the_list_runs_left_to_right_with_dropdowns_under_their_button(win):
    from PySide6.QtCore import Qt
    app, w = win
    d = TL.customize(w, "sketch")
    tl = w.toolbar_layouts["sketch"]
    assert d.keys() == tl.keys()
    rows = _rows(d)
    line = rows["line"]
    assert line.data(0, TL.ROLE) == ("group", "line") and line.text(0).startswith("Line (L)")
    assert [line.child(j).text(0) for j in range(line.childCount())] == ["Line (L)", "Midpoint line"]
    assert rows["point"].childCount() == 0 and rows["point"].data(0, TL.ROLE) == ("tool", "point")
    assert rows["divider1"].text(0) == "Divider" and rows[TL.SPACE].text(0).startswith("Space")
    assert rows["line"].flags() & Qt.ItemIsDropEnabled and not rows["select"].flags() & Qt.ItemIsDropEnabled
    assert not rows["divider1"].flags() & Qt.ItemIsDropEnabled
    for k in ("finish_sketch", TL.SPACE):
        assert not rows[k].flags() & Qt.ItemIsUserCheckable and rows[k].toolTip(0).startswith("Can't be taken off")
    assert not any(r.icon(0).isNull() for r in rows.values())
    rows["sk_text"].setCheckState(0, Qt.Unchecked)          # untick: off the toolbar, and saved
    assert tl.in_use["sk_text"].isHidden() and "sk_text" in _saved(w, "sketch")["hidden"]
    app.processEvents()
    _rows(d)["sk_text"].setCheckState(0, Qt.Checked)
    assert not tl.in_use["sk_text"].isHidden() and _saved(w, "sketch") is None


def _drop(app, d, item, parent=None, index=None):
    """Move a row of the list as a drag and drop in it does, and let the window read it back."""
    tree = d.tree
    old = item.parent()
    if old is not None:
        old.removeChild(item)
    else:
        tree.takeTopLevelItem(tree.indexOfTopLevelItem(item))
    if parent is None:
        tree.insertTopLevelItem(index if index is not None else tree.topLevelItemCount(), item)
    else:
        parent.insertChild(index if index is not None else parent.childCount(), item)
    tree.setCurrentItem(item)
    tree.dropped.emit()
    app.processEvents()


def test_dragging_in_the_list(win):
    app, w = win
    d = TL.customize(w, "sketch")
    tl = w.toolbar_layouts["sketch"]

    def row(key):
        return _rows(d)[key]
    _drop(app, d, row("extrude"), index=4)                   # a row up the list: left on the toolbar
    assert tl.keys()[4] == "extrude" and d.keys() == tl.keys() == _laid_out(tl)
    _drop(app, d, row("line").child(1), index=d.keys().index("line") + 1)    # out of its ▾
    assert tl.entry("line") == ["line"] and tl.entry("line_mid") == ["line_mid"]
    _drop(app, d, row("circle"), parent=row("line"))         # a ▾'s row onto a tool: one ▾ with them all
    assert tl.entry("line") == ["line", "circle", "ellipse"]
    assert [a.text() for a in tl.in_use["line"].menu().actions()] == ["Line (L)", "Circle (C)", "Ellipse"]
    assert not d.note.isVisible()
    _drop(app, d, row("extrude"), parent=row("line"))        # a command into sketch tools' ▾: its own again
    assert tl.entry("extrude") == ["extrude", "revolve", "sweep"] and d.note.isVisible()
    _drop(app, d, row("divider2"), parent=row("rect"))       # a divider can't go in a ▾: it comes out after it
    assert tl.keys()[tl.keys().index("rect") + 1] == "divider2"
    assert tl.entry("rect") == ["rect", "center_rect", "rect3"]
    assert _saved(w, "sketch")["items"] == tl.entries and d.keys() == tl.keys()


def test_the_buttons_under_the_list(win):
    app, w = win
    d = TL.customize(w, "sketch")
    tl = w.toolbar_layouts["sketch"]
    d.select("point")
    i = tl.keys().index("point")
    d.b_up.click()
    assert tl.keys().index("point") == i - 1 and d.current() == "point" and _laid_out(tl) == tl.keys()
    d.b_down.click()
    d.b_down.click()
    assert tl.keys().index("point") == i + 1
    d.select(("tool", "line_mid"))                          # a tool in a ▾: up and down in it, then out of it
    assert d.b_out.isEnabled() and not d.b_in.isEnabled()
    d.b_up.click()
    assert tl.entry("line_mid") == ["line_mid", "line"] and d.current() == ("tool", "line_mid")
    d.b_out.click()
    assert tl.entry("line") == ["line"] and d.current() == "line_mid"
    d.select("rect")                                         # into the ▾ above it
    assert tl.keys()[tl.keys().index("rect") - 1] == "line_mid" and d.b_in.isEnabled()
    d.b_in.click()
    assert tl.entry("line_mid") == ["line_mid", "rect", "center_rect", "rect3"] and d.current() == "line_mid"
    d.select("divider2")
    assert not d.b_in.isEnabled()
    d.select("undo")
    d.b_up.click()                                           # already at the left end
    assert tl.keys()[0] == "undo"
    d.reset()
    assert tl.is_default() and d.keys() == tl.keys() and not d.b_reset.isEnabled()


def test_switching_toolbars_in_the_window_and_the_view_menu(win):
    from PySide6.QtWidgets import QToolButton
    app, w = win
    view = next(b for b in w.findChildren(QToolButton) if b.objectName() == "menuButton" and b.text() == "View")
    assert "Customize toolbar…" in [a.text() for a in view.menu().actions()]
    d = w.customize_toolbar()                               # View ▸ Customize toolbar…: the toolbar shown
    assert d.which.currentData() == "studio"
    d.which.setCurrentIndex(2)
    assert d.layout_ is w.toolbar_layouts["assembly"] and d.keys() == w.toolbar_layouts["assembly"].keys()
    assert TL.customize(w, "drawing") is d and d.which.currentData() == "drawing"


# ---------------------------------------------------------------------------------------- the mouse on the toolbar

def _shown_window(app, w, name):
    w.show()
    app.processEvents()
    d = TL.customize(w, name)
    d.move(w.geometry().right() + 50, w.geometry().bottom() + 50)   # (out of the toolbar's way)
    for _ in range(3):
        app.processEvents()                                 # (dividers are wider while customizing: laid out again)
    return w.toolbar_layouts[name], d


def _drag(app, button, to_global):
    """Press on a toolbar button, move to a point on the screen, let go there."""
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    QTest.mousePress(button, Qt.LeftButton, Qt.NoModifier, QPoint(5, 5))
    QTest.mouseMove(button, button.mapFromGlobal(to_global))
    QTest.mouseRelease(button, Qt.LeftButton, Qt.NoModifier, button.mapFromGlobal(to_global))
    app.processEvents()


def test_dragging_a_tool_along_the_toolbar(win):
    """While Customize toolbar is open, a tool dragged along the toolbar follows the mouse, and clicking a tool picks
    it in the list rather than starting it."""
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    app, w = win
    tl, d = _shown_window(app, w, "studio")
    fillet, extrude = tl.in_use["fillet"], tl.in_use["extrude"]
    QTest.mouseClick(fillet, Qt.LeftButton)
    app.processEvents()
    assert w.dialog is None and d.current() == "fillet"     # picked in the list, not started
    QTest.mouseDClick(fillet, Qt.LeftButton)                # (nor by a double-click)
    app.processEvents()
    assert w.dialog is None and tl.keys() == _laid_out(tl)
    _drag(app, fillet, tl.inner.mapToGlobal(QPoint(extrude.geometry().left() + 2, 10)))   # (pressed again quickly)
    assert tl.keys().index("fillet") == tl.keys().index("extrude") - 1 and _laid_out(tl) == tl.keys()
    assert d.keys() == tl.keys()
    # into the gap the space makes: just past the last tool on the left stays on the left; past its middle, right
    left = [tl.in_use[k] for k in tl.keys()[:tl.keys().index(TL.SPACE)] if tl.in_use[k] is not None and
            tl.in_use[k].isVisible()]
    last_left = max(left, key=lambda b: b.geometry().right())
    first_right = tl.in_use["section"]
    if first_right.geometry().left() - last_left.geometry().right() > 40:
        d.drag_to("fillet", last_left.geometry().right() + 10)
        assert tl.keys().index("fillet") < tl.keys().index(TL.SPACE)
        d.drag_to("fillet", first_right.geometry().left() - 10)
        assert tl.keys().index(TL.SPACE) < tl.keys().index("fillet") < tl.keys().index("section")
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


def test_a_line_shows_where_a_dragged_tool_will_go_and_it_goes_there_when_let_go(win):
    """otaolafranc on #114: while a tool is dragged, a line between two tools (or before the first, after the last)
    shows where it will go; nothing moves until the mouse is let go, and then it goes there."""
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    app, w = win
    tl, d = _shown_window(app, w, "studio")
    line = lambda: d.drag.line                              # noqa: E731

    def hold(button, x, y=10):
        QTest.mousePress(button, Qt.LeftButton, Qt.NoModifier, QPoint(5, 5))
        QTest.mouseMove(button, button.mapFrom(tl.inner, QPoint(x, y)))
        app.processEvents()

    def let_go(button, x, y=10):
        QTest.mouseRelease(button, Qt.LeftButton, Qt.NoModifier, button.mapFrom(tl.inner, QPoint(x, y)))
        app.processEvents()
    fillet, revolve = tl.in_use["fillet"], tl.in_use["revolve"]
    before = tl.keys()
    x = revolve.geometry().left() + 2                       # between Extrude and Revolve
    hold(fillet, x)
    assert tl.keys() == before and _laid_out(tl) == before   # nothing moves while it's held
    assert line().isVisible() and d.drag.before == "revolve"
    assert abs(line().geometry().center().x() - (revolve.geometry().left() - 2)) <= 2
    assert tl.in_use["extrude"].geometry().right() <= line().geometry().center().x() <= revolve.geometry().left()
    let_go(fillet, x)
    assert not line().isVisible()
    assert tl.keys().index("fillet") == tl.keys().index("revolve") - 1 and _laid_out(tl) == tl.keys()
    assert _saved(w, "studio")["items"][tl.keys().index("fillet")] == ["fillet"]
    app.processEvents()
    hold(fillet, 1)                                         # before the first
    assert d.drag.before == "undo" and line().isVisible() and line().geometry().right() < tl.in_use["undo"].x()
    let_go(fillet, 1)
    assert tl.keys()[0] == "fillet"
    app.processEvents()
    end = tl.inner.width() - 2
    hold(fillet, end)                                       # after the last
    assert d.drag.before is None and line().geometry().left() >= tl.in_use["iso"].geometry().right() - 1
    let_go(fillet, end)
    assert tl.keys()[-1] == "fillet"
    app.processEvents()
    chamfer = tl.in_use["chamfer"]                          # over the middle of a tool: outlined, no line
    hold(fillet, chamfer.geometry().center().x())
    assert d.drag.target == "chamfer" and chamfer.styleSheet() != "" and not line().isVisible()
    hold(fillet, chamfer.geometry().center().x(), 400)      # (moved well away: neither)
    assert d.drag.target is None and not line().isVisible() and chamfer.styleSheet() == ""
    keys = tl.keys()
    let_go(fillet, chamfer.geometry().center().x(), 400)    # let go there: nothing changes
    assert tl.keys() == keys


def test_tools_move_up_and_down_inside_an_open_dropdown(win):
    """otaolafranc on #114: click a ▾ and hold one of its tools: dragged up or down, a line shows where it will go in
    the ▾, and it goes there when let go. Clicks in it don't start tools while customizing."""
    from PySide6.QtCore import QPoint, Qt
    from PySide6.QtTest import QTest
    app, w = win
    tl, d = _shown_window(app, w, "studio")
    begun = []
    w.start_feature = lambda t: begun.append(t)
    button = tl.in_use["linear_pattern"]
    assert TL.on_arrow(button, QPoint(button.width() - 4, button.height() // 2))
    assert not TL.on_arrow(button, QPoint(6, button.height() // 2))
    assert not TL.on_arrow(tl.in_use["fillet"], QPoint(tl.in_use["fillet"].width() - 4, 10))
    menu = button.menu()
    menu.popup(button.mapToGlobal(QPoint(0, button.height())))
    app.processEvents()
    acts = menu.actions()
    assert [a.text() for a in acts] == ["Linear pattern", "Circular pattern", "Curve pattern", "Point pattern"]
    QTest.mouseClick(menu, Qt.LeftButton, Qt.NoModifier, menu.actionGeometry(acts[1]).center())
    app.processEvents()
    assert begun == [] and d.current() == ("tool", "circular_pattern")    # picked in the list, not started
    menu.setActiveAction(acts[2])
    QTest.keyClick(menu, Qt.Key_Return)
    app.processEvents()
    assert begun == []                                      # (nor from the keyboard)
    QTest.mousePress(menu, Qt.LeftButton, Qt.NoModifier, menu.actionGeometry(acts[3]).center())   # Point pattern
    top = menu.actionGeometry(acts[0]).top() + 2
    QTest.mouseMove(menu, QPoint(30, top))
    app.processEvents()
    mline = d.drag.menu_line
    assert mline is not None and mline.isVisible() and abs(mline.geometry().center().y() - menu.actionGeometry(
        acts[0]).top()) <= 2
    assert tl.entry("linear_pattern")[0] == "linear_pattern"     # nothing moves while it's held
    QTest.mouseRelease(menu, Qt.LeftButton, Qt.NoModifier, QPoint(30, top))
    for _ in range(3):
        app.processEvents()
    assert begun == [] and not menu.isVisible() and not mline.isVisible()
    assert tl.entry("point_pattern") == ["point_pattern", "linear_pattern", "circular_pattern", "curve_pattern"]
    assert tl.in_use["point_pattern"].property("icon_name") == "point_pattern"   # the one it shows now
    assert d.current() == ("tool", "point_pattern") and _saved(w, "studio") is not None
    b2 = tl.in_use["point_pattern"]                         # and to the end, in the new button's menu
    m2 = b2.menu()
    m2.popup(b2.mapToGlobal(QPoint(0, b2.height())))
    app.processEvents()
    a2 = m2.actions()
    QTest.mousePress(m2, Qt.LeftButton, Qt.NoModifier, m2.actionGeometry(a2[0]).center())
    bottom = m2.actionGeometry(a2[-1]).bottom() - 2
    QTest.mouseMove(m2, QPoint(30, bottom))
    QTest.mouseRelease(m2, Qt.LeftButton, Qt.NoModifier, QPoint(30, bottom))
    for _ in range(3):
        app.processEvents()
    assert tl.entry("linear_pattern") == ["linear_pattern", "circular_pattern", "curve_pattern", "point_pattern"]
    d.close()                                               # closed: the menu's tools start again
    app.processEvents()
    b3 = tl.in_use["linear_pattern"]
    m3 = b3.menu()
    m3.popup(b3.mapToGlobal(QPoint(0, b3.height())))
    app.processEvents()
    QTest.mouseClick(m3, Qt.LeftButton, Qt.NoModifier, m3.actionGeometry(m3.actions()[1]).center())
    app.processEvents()
    assert begun == ["circular_pattern"]


def test_letting_go_of_a_tool_on_another_puts_them_under_one_dropdown(win):
    app, w = win
    tl, d = _shown_window(app, w, "studio")
    chamfer, fillet = tl.in_use["chamfer"], tl.in_use["fillet"]
    _drag(app, chamfer, tl.inner.mapToGlobal(fillet.geometry().center()))
    assert tl.entry("fillet") == ["fillet", "chamfer"] and tl.entry("chamfer") is None
    assert [a.text() for a in tl.in_use["fillet"].menu().actions()] == ["Fillet (Shift+F)", "Chamfer"]
    assert fillet.styleSheet() == "" and tl.in_use["fillet"].styleSheet() == ""   # (no outline left)
    assert _saved(w, "studio")["items"][tl.keys().index("fillet")] == ["fillet", "chamfer"]
    flat, sim = tl.in_use["flat"], tl.in_use["simulation"]  # on / off buttons stay on their own: it just moves
    _drag(app, flat, tl.inner.mapToGlobal(sim.geometry().center()))
    assert tl.entry("flat") == ["flat"] and tl.entry("simulation") == ["simulation"]


def test_dropping_a_tool_on_the_window_takes_it_off_and_a_row_dropped_on_the_toolbar_puts_it_back(win):
    from PySide6.QtCore import Qt
    app, w = win
    tl, d = _shown_window(app, w, "studio")
    draft = tl.in_use["draft"]
    _drag(app, draft, d.frameGeometry().center())
    assert "draft" in tl.hidden and draft.isHidden() and "draft" in _saved(w, "studio")["hidden"]
    assert _rows(d)["draft"].checkState(0) == Qt.Unchecked
    d.drop_from_list("tool", "draft", tl.in_use["extrude"].geometry().left() + 2)   # back on, before Extrude
    assert "draft" not in tl.hidden and not draft.isHidden()
    assert tl.keys().index("draft") == tl.keys().index("extrude") - 1
    app.processEvents()
    d.drop_from_list("tool", "circular_pattern", tl.in_use["fillet"].geometry().left() + 2)    # out of its ▾
    assert tl.entry("circular_pattern") == ["circular_pattern"]
    assert tl.keys().index("circular_pattern") == tl.keys().index("fillet") - 1
    app.processEvents()
    d.drop_from_list("group", "linear_pattern", tl.in_use["draft"].geometry().left() + 2)       # a whole ▾
    assert tl.keys().index("linear_pattern") == tl.keys().index("draft") - 1
    assert not d.take_off("configurations") and d.note.isVisible() and tl.in_use["configurations"].isHidden()


# ---------------------------------------------------------------------------------------------------- icons

def test_the_windows_icons_are_freeshapes_own_saved_and_replaceable(win, tmp_path, monkeypatch):
    """otaolafranc: the window's new icons should be in View ▸ Icons ▸ Save the built-in icons, so they can be
    changed like the others."""
    from PySide6.QtWidgets import QPushButton, QToolButton
    from freeshape.ui import icons as I
    app, w = win
    names = set(w.icon_names())
    assert set(TL.ICONS) <= set(I.BUILTIN_NAMES) and set(TL.ICONS) <= names
    I.export_builtin(names, str(tmp_path / "built-in"))
    assert {n + ".png" for n in TL.ICONS} <= set(os.listdir(tmp_path / "built-in"))
    d = TL.customize(w, "sketch")
    buttons = [b for b in d.findChildren(QToolButton) if b.property("icon_name")]
    assert {b.property("icon_name") for b in buttons} == {"tb_move_up", "tb_move_down", "tb_group", "tb_ungroup",
                                                         "tb_reset", "tb_divider"}
    assert all(not b.icon().isNull() for b in buttons)
    assert all(b.icon().isNull() for b in d.findChildren(QPushButton))     # Close: words only, no style's icon
    # your own icon replaces the built-in one in the window too, once the icons are reloaded
    svg = '<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32"><rect width="32" height="32" fill="#f00"/></svg>'
    mine = tmp_path / "mine"
    mine.mkdir()
    for n in ("tb_reset", "tb_divider", "tb_customize"):
        (mine / f"{n}.svg").write_text(svg)
    monkeypatch.setenv("FREESHAPE_ICONS", str(mine))
    w.reload_icons()

    def red(ic):
        c = ic.pixmap(32, 32).toImage().pixelColor(16, 16)
        return (c.red(), c.green(), c.blue()) == (255, 0, 0)
    assert red(d.b_reset.icon()) and red(_rows(d)["divider1"].icon(0))
    assert red(TL.toolbar_menu(w, 1).actions()[0].icon())
    monkeypatch.delenv("FREESHAPE_ICONS")
    I.icon.cache_clear()
