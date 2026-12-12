"""Tab groups: "Create Group…" on the + menu, adding / removing tabs to and from a group, searching in the group's
window, hiding the group's tabs on the strip, opening a new tab inside the group, renaming and deleting."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import pytest  # noqa: E402

from freeshape import features as F  # noqa: E402
from freeshape.document import Document  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402


def box_doc():
    """A Part Studio with a 100 x 100 x 50 box in it."""
    doc = Document()
    s = Sketch()
    pts = [s.add_point(*p) for p in ((0, 0), (100, 0), (100, 100), (0, 100))]
    for a, b in zip(pts, pts[1:] + pts[:1]):
        s.add_line(a, b)
    s.solve()
    f = doc.make_feature("sketch")
    f["params"]["plane"] = {"kind": "std", "name": "Top"}
    f["params"]["sketch"] = s.to_dict()
    doc.add_feature(f)
    sr = doc.state.sketches[f["id"]]
    e = doc.make_feature("extrude")
    e["params"].update(regions=[F.region_ref(sr, f["id"], sr.regions[0])], depth=50, op="new")
    doc.add_feature(e)
    assert not doc.errors, doc.errors
    return doc


@pytest.fixture()
def win():
    """A window with three tabs: "Parts" with a box in it, the empty "Bracket" and the "Asm" assembly."""
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication.instance() or QApplication([])
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.No)
    from freeshape.ui.mainwindow import MainWindow
    w = MainWindow()
    w.resize(1200, 800)
    doc = box_doc()
    doc.name = "Parts"
    w._add_tab(doc)
    w.new_doc()
    w.doc.name = "Bracket"
    w.new_assembly()
    w.doc.name = "Asm"
    app.processEvents()
    yield w
    w.asm.insert_panel.hide() if hasattr(w.asm, "insert_panel") and w.asm.insert_panel is not None else None
    for d in w.docs.values():
        d.dirty = False
    w.close()


def key_of(w, name):
    return next(k for k, d in w.docs.items() if d.name == name)


def strip(w):
    """The names of the tabs visible on the strip."""
    t = w.tabs
    return [w.docs[t.tabData(i)].name for i in range(t.count()) if t.isTabVisible(i)]


def test_the_plus_menu_creates_a_group(win, monkeypatch):
    from PySide6.QtWidgets import QInputDialog
    tg = win.tab_groups
    create = next(a for a in win._plus_menu.actions() if a.text() == "Create Group…")
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("Steel", True)))
    create.trigger()
    assert [g.name for g in tg.groups] == ["Steel"] and [b.text() for b in tg.buttons] == ["Steel (0)"]
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: (k.get("text", ""), False)))
    create.trigger()                                                   # if cancelled, no group is created
    assert len(tg.groups) == 1
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("Steel", True)))
    create.trigger()                                                   # same name: made distinct
    assert [g.name for g in tg.groups] == ["Steel", "Steel (2)"]


def test_tabs_go_into_a_group_and_come_out(win):
    tg = win.tab_groups
    names = [n for n in strip(win)]
    assert {"Parts", "Bracket", "Asm"} <= set(names)
    g = tg.new_group("Steel work")
    tg.add(g, key_of(win, "Parts"))
    tg.add(g, key_of(win, "Asm"))                                      # open tab: in the group but shown on the strip
    assert [win.docs[k].name for k in g.keys] == ["Parts", "Asm"]
    assert "Parts" not in strip(win) and "Asm" in strip(win) and "Bracket" in strip(win)
    assert tg.buttons[0].text() == "Steel work (2)" and tg.buttons[0].isChecked()
    win.tabs.setCurrentIndex(win._tab_index(win.docs[key_of(win, "Bracket")]))
    assert "Asm" not in strip(win) and "Parts" not in strip(win) and not tg.buttons[0].isChecked()
    tg.open_tab(key_of(win, "Parts"))                                  # tab opened from the group shows on the strip
    assert win.doc.name == "Parts" and "Parts" in strip(win) and tg.buttons[0].isChecked()
    other = tg.new_group("Other")
    tg.add(other, key_of(win, "Asm"))                                  # a tab is in one group only: it moves
    assert [win.docs[k].name for k in g.keys] == ["Parts"] and [win.docs[k].name for k in other.keys] == ["Asm"]
    tg.take_out(key_of(win, "Asm"))
    assert other.keys == [] and "Asm" in strip(win)
    win.docs[key_of(win, "Parts")].dirty = False
    win.close_tab(win._tab_index(win.docs[key_of(win, "Parts")]))      # a closed tab drops out of the group
    assert g.keys == [] and tg.buttons[0].text() == "Steel work (0)"


def test_the_group_window_lists_searches_adds_and_removes(win):
    from PySide6.QtWidgets import QApplication
    tg = win.tab_groups
    g = tg.new_group("Steel work", keys=[key_of(win, "Parts")])
    win.show()
    tg.buttons[0].click()
    pop = tg.popup
    QApplication.processEvents()
    assert pop.isVisible() and pop.title.text() == "Steel work"
    rows = pop.visible_rows()
    assert rows[0] == ("Parts", True) and ("Bracket", False) in rows and ("Asm", False) in rows
    pop.search.setText("br")                                           # search: names containing the text stay
    assert pop.visible_rows() == [("Bracket", False)]
    pop.search.setText("zzz")
    assert pop.visible_rows() == [] and not pop.empty.isHidden() and "zzz" in pop.empty.text()
    pop.search.setText("")
    add = next(side for key, member, _row, _name, side in pop.rows if key == key_of(win, "Bracket"))
    assert add.text() == "+"
    add.click()                                                        # + : adds to the group, the window stays open
    assert [win.docs[k].name for k in g.keys] == ["Parts", "Bracket"] and pop.isVisible()
    assert pop.visible_rows()[:2] == [("Parts", True), ("Bracket", True)]
    out = next(side for key, member, _row, _name, side in pop.rows if key == key_of(win, "Parts"))
    assert out.text() == "×"
    out.click()                                                        # × : takes out of the group, tab stays open
    assert [win.docs[k].name for k in g.keys] == ["Bracket"] and "Parts" in strip(win)
    name = next(name for key, member, _row, name, _side in pop.rows if key == key_of(win, "Bracket"))
    name.click()                                                       # name click opens the tab, closes the window
    assert win.doc.name == "Bracket" and not pop.isVisible()


def test_new_tabs_can_be_created_inside_a_group(win):
    tg = win.tab_groups
    g = tg.new_group("Steel work")
    count = win.tabs.count()
    tg.create_in(g, "studio")
    assert win.tabs.count() == count + 1 and g.keys == [id(win.doc)] and win.doc.kind == "studio"
    tg.create_in(g, "assembly")
    assert win.doc.kind == "assembly" and len(g.keys) == 2
    win.show()
    pop = tg.show_popup(g)
    assert set(pop.new_buttons) == {"studio", "assembly", "drawing"}
    pop.new_buttons["studio"].click()
    assert len(g.keys) == 3 and not pop.isVisible()


def test_groups_are_renamed_deleted_and_offered_on_the_tab_menu(win, monkeypatch):
    from PySide6.QtWidgets import QInputDialog, QMenu
    tg = win.tab_groups
    g = tg.new_group("Steel work", keys=[key_of(win, "Parts")])
    tg.rename(g, "Steel")
    assert tg.buttons[0].text() == "Steel (1)"
    m = QMenu()
    tg.fill_tab_menu(m, key_of(win, "Bracket"))
    move = next(a for a in m.actions() if a.text() == "Move to group").menu()
    assert [a.text() for a in move.actions() if a.text()] == ["Steel", "New group…"]
    next(a for a in move.actions() if a.text() == "Steel").trigger()
    assert [win.docs[k].name for k in g.keys] == ["Parts", "Bracket"]
    m = QMenu()
    tg.fill_tab_menu(m, key_of(win, "Bracket"))
    next(a for a in m.actions() if a.text() == "Take out of “Steel”").trigger()
    assert [win.docs[k].name for k in g.keys] == ["Parts"]
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("Loose", True)))
    m = QMenu()
    tg.fill_tab_menu(m, key_of(win, "Asm"))
    move = next(a for a in m.actions() if a.text() == "Move to group").menu()
    next(a for a in move.actions() if a.text() == "New group…").trigger()
    assert [x.name for x in tg.groups] == ["Steel", "Loose"] and tg.groups[1].keys == [key_of(win, "Asm")]
    tg.delete(g)                                                       # a deleted group's tabs return to the strip
    assert [x.name for x in tg.groups] == ["Loose"] and "Parts" in strip(win) and len(tg.buttons) == 1
    assert win.tabs.count() >= 3
