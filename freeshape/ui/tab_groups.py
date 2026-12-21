"""Tab groups: groups that sit in the bottom tab strip, next to the + button (like Onshape's tab folders).

A group keeps the chosen ones of the open tabs (Part Studio, Assembly, Drawing) together:

- + menu → "Create Group…" makes an empty group; the group is a button in the strip (folder icon, name, tab count).
- The tabs of a group take no room in the strip: only the one open at the moment shows. The others are reached from
  the group's button.
- Clicking the button opens the group's popup window: a search box at the top (it filters both the tabs in the group
  and those that can be added), the group's tabs under "In this group" (click: open; ×: take out of the group), the
  other tabs under "Add a tab" (click or +: add to the group), and at the bottom the buttons that create a new
  Part Studio / Assembly / Drawing inside the group.
- Right-click a tab → "Move to group" / "Take out of the group"; right-click a group button → rename, delete
  (the tabs do not close, they return to the strip).

Groups live with the session (like open tabs): they go when FreeShape closes. A tab is in at most one group.
"""
from __future__ import annotations

from PySide6.QtCore import QObject, QPoint, Qt
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMenu, QScrollArea, QSizePolicy,
                               QToolButton, QVBoxLayout, QWidget)

from ..i18n import N_, tr
from .icons import icon

BUTTON_CSS = ("QToolButton { color: #3b4250; border: none; border-right: 1px solid #d5d9de; border-radius: 0;"
              " border-bottom: 3px solid transparent; background: #eef0f3; padding: 4px 10px 2px 8px; }"
              "QToolButton:hover { background: #e3e8ef; }"
              "QToolButton:checked { background: #ffffff; border-bottom: 3px solid #1f6fd1; }")
ROW_CSS = ("QToolButton { color: #1f2328; border: none; border-radius: 4px; padding: 4px 6px; text-align: left;"
           " background: transparent; }"
           "QToolButton:hover { background: #e3eefb; }")
SIDE_CSS = ("QToolButton { color: #6a737d; border: none; border-radius: 4px; background: transparent;"
            " font-size: 14px; }"
            "QToolButton:hover { background: #e3e8ef; color: #1f2328; }")


class Group:
    """A group: its name and the keys of the tabs in it (MainWindow.docs keys), in the order they were added."""

    def __init__(self, name):
        self.name = name
        self.keys = []


class GroupPopup(QFrame):
    """A group's popup window: search, the tabs in the group, the tabs that can be added, a new tab in the group."""

    def __init__(self, groups, group):
        super().__init__(groups.main, Qt.Popup)
        self.groups, self.group = groups, group
        self.setObjectName("groupPopup")
        self.setStyleSheet("QFrame#groupPopup { background: #ffffff; border: 1px solid #d5d9de;"
                           " border-radius: 6px; }")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 8, 8, 8)
        lay.setSpacing(6)
        self.title = QLabel()
        self.title.setStyleSheet("color: #1f2328; font-weight: 600;")
        lay.addWidget(self.title)
        self.search = QLineEdit()
        self.search.setPlaceholderText(tr("Search tabs…"))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self._filter)
        lay.addWidget(self.search)
        self.area = QScrollArea()
        self.area.setWidgetResizable(True)
        self.area.setFrameShape(QFrame.NoFrame)
        self.area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.area.setStyleSheet("QScrollArea { background: transparent; }"
                                " QWidget#groupRows { background: transparent; }")
        lay.addWidget(self.area, 1)
        self.empty = QLabel()
        self.empty.setWordWrap(True)
        self.empty.setStyleSheet("color: #6a737d;")
        lay.addWidget(self.empty)
        new = QHBoxLayout()
        new.setSpacing(4)
        self.new_buttons = {}
        for kind, name, label in (("studio", "part", N_("Part Studio")), ("assembly", "assembly", N_("Assembly")),
                                  ("drawing", "drawing", N_("Drawing…"))):
            b = QToolButton()
            b.setIcon(icon(name, 16))
            b.setText("+ " + tr(label))
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            b.setToolTip(tr("Create a new {kind} in this group").format(kind=tr(label).rstrip("…")))
            b.setStyleSheet(ROW_CSS)
            b.clicked.connect(lambda _=False, k=kind: self._create(k))
            new.addWidget(b)
            self.new_buttons[kind] = b
        new.addStretch(1)
        lay.addLayout(new)
        self.rows = []              # [(tab key, in the group?, row, name button, side button)]
        self.setMinimumWidth(320)
        self.rebuild()

    # ---------------------------------------------------------------------------------------- rows
    def rebuild(self):
        main, group = self.groups.main, self.group
        self.title.setText(group.name)
        body = QWidget()
        body.setObjectName("groupRows")
        col = QVBoxLayout(body)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(1)
        self.rows, self.heads = [], {}
        others = [k for k in self.groups.tab_keys() if k not in group.keys]
        for member, keys, text in ((True, list(group.keys), N_("In this group")), (False, others, N_("Add a tab"))):
            head = QLabel(tr(text))
            head.setStyleSheet("color: #6a737d; font-size: 11px; padding: 4px 2px 0 2px;")
            col.addWidget(head)
            self.heads[member] = head
            for key in keys:
                doc = main.docs.get(key)
                if doc is None:
                    continue
                row = QWidget()
                h = QHBoxLayout(row)
                h.setContentsMargins(0, 0, 0, 0)
                h.setSpacing(2)
                name = QToolButton()
                name.setIcon(main._tab_icon(doc))
                where = self.groups.group_of(key)
                name.setText(doc.name + ("   " + tr("(in {name})").format(name=where.name) if where is not None and not member else ""))
                name.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
                name.setStyleSheet(ROW_CSS)
                name.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                side = QToolButton()
                side.setFixedSize(24, 24)
                side.setStyleSheet(SIDE_CSS)
                if member:
                    name.setToolTip(tr("Open {name}").format(name=doc.name))
                    name.clicked.connect(lambda _=False, k=key: self._open(k))
                    side.setText("×")
                    side.setToolTip(tr("Take {name} out of the group (the tab stays open)").format(name=doc.name))
                    side.clicked.connect(lambda _=False, k=key: self._take_out(k))
                else:
                    name.setToolTip(tr("Add {name} to the group").format(name=doc.name))
                    name.clicked.connect(lambda _=False, k=key: self._add(k))
                    side.setText("+")
                    side.setToolTip(tr("Add {name} to the group").format(name=doc.name))
                    side.clicked.connect(lambda _=False, k=key: self._add(k))
                h.addWidget(name, 1)
                h.addWidget(side)
                col.addWidget(row)
                self.rows.append((key, member, row, name, side))
        col.addStretch(1)
        self.area.setWidget(body)
        adapt = getattr(main, "_adapt_tree", None)
        if adapt is not None:
            adapt(self)
        self._filter(self.search.text())

    def _filter(self, text):
        """Search: the tabs whose name contains the text stay (those in the group and those that can be added)."""
        main, want = self.groups.main, text.strip().lower()
        shown = {True: 0, False: 0}
        for key, member, row, _name, _side in self.rows:
            doc = main.docs.get(key)
            ok = doc is not None and want in doc.name.lower()
            row.setVisible(ok)
            shown[member] += bool(ok)
        for member, head in self.heads.items():
            head.setVisible(shown[member] > 0)
        if shown[True] or shown[False]:
            self.empty.hide()
        else:
            self.empty.setText(tr("No tab is called “{name}”.").format(name=text.strip()) if want else
                               tr("This group is empty, and there is no other tab to add."))
            self.empty.show()
        rows = min(12, shown[True] + shown[False]) * 30 + sum(22 for h in self.heads.values() if h.isVisibleTo(self))
        self.area.setFixedHeight(max(30, rows + 6))
        self.adjustSize()
        self.groups.place(self)

    def visible_rows(self):
        """[(tab name, in the group?)] — the rows that pass the search, in order."""
        main = self.groups.main
        return [(main.docs[key].name, member) for key, member, row, _n, _s in self.rows if row.isVisibleTo(self)]

    # ---------------------------------------------------------------------------------------- actions
    def _open(self, key):
        self.close()
        self.groups.open_tab(key)

    def _add(self, key):
        self.groups.add(self.group, key)
        self.rebuild()

    def _take_out(self, key):
        self.groups.take_out(key)
        self.rebuild()

    def _create(self, kind):
        self.close()
        self.groups.create_in(self.group, kind)


class TabGroups(QObject):
    """The main window's tab groups: the data (groups), the buttons in the strip (strip) and tab visibility."""

    def __init__(self, main):
        super().__init__(main)
        self.main = main
        self.groups = []
        self.buttons = []
        self.popup = None
        self._counter = 0
        self.strip = QWidget()
        self.strip.setObjectName("groupStrip")
        self._lay = QHBoxLayout(self.strip)
        self._lay.setContentsMargins(0, 0, 0, 0)
        self._lay.setSpacing(0)
        main.tabs.currentChanged.connect(lambda _i: self.sync())
        main.tabs.tabsChanged.connect(self.sync)

    # ---------------------------------------------------------------------------------------- queries
    def tab_keys(self):
        tabs = self.main.tabs
        return [tabs.tabData(i) for i in range(tabs.count()) if tabs.tabData(i) in self.main.docs]

    def group_of(self, key):
        return next((g for g in self.groups if key in g.keys), None)

    def by_name(self, name):
        return next((g for g in self.groups if g.name == name), None)

    # ---------------------------------------------------------------------------------------- groups
    def new_group(self, name=None, keys=()):
        """A new group. If no name is given it is asked for (returns None if cancelled); keys: the tabs to put in
        it straight away."""
        if name is None:
            self._counter += 1
            name, ok = QInputDialog.getText(self.main, "Create group", "Group name:", text=f"Group {self._counter}")
            if not ok:
                self._counter -= 1
                return None
        else:
            self._counter += 1
        group = Group(self._free_name(name.strip() or f"Group {self._counter}"))
        self.groups.append(group)
        for key in keys:
            self.add(group, key, sync=False)
        self.sync()
        self.main.status.showMessage(f"Group “{group.name}” — click it to add tabs to it, or right-click a tab → "
                                     "Move to group", 8000)
        return group

    def _free_name(self, name, but=None):
        taken = {g.name for g in self.groups if g is not but}
        if name not in taken:
            return name
        n = 2
        while f"{name} ({n})" in taken:
            n += 1
        return f"{name} ({n})"

    def rename(self, group, name=None):
        if name is None:
            name, ok = QInputDialog.getText(self.main, "Rename group", "Group name:", text=group.name)
            if not ok:
                return
        if name.strip():
            group.name = self._free_name(name.strip(), but=group)
            self.sync()

    def delete(self, group):
        """Deletes the group; its tabs do not close, they return to the strip."""
        if group in self.groups:
            self.groups.remove(group)
            self.sync()

    # ---------------------------------------------------------------------------------------- membership
    def add(self, group, key, sync=True):
        """Puts the tab in the group (taking it out of another group if it is in one)."""
        if key not in self.main.docs or group not in self.groups:
            return
        for g in self.groups:
            if key in g.keys:
                g.keys.remove(key)
        group.keys.append(key)
        if sync:
            self.sync()

    def take_out(self, key):
        for g in self.groups:
            if key in g.keys:
                g.keys.remove(key)
        self.sync()

    def open_tab(self, key):
        tabs = self.main.tabs
        for i in range(tabs.count()):
            if tabs.tabData(i) == key:
                tabs.setTabVisible(i, True)
                tabs.setCurrentIndex(i)
                return

    def create_in(self, group, kind):
        """Creates a new Part Studio / Assembly / Drawing inside the group (a cancelled Drawing does nothing)."""
        main = self.main
        before = set(main.docs)
        {"studio": main.new_doc, "assembly": main.new_assembly, "drawing": main.new_drawing}[kind]()
        for key in main.docs:
            if key not in before:
                self.add(group, key, sync=False)
        self.sync()

    # ---------------------------------------------------------------------------------------- view
    def sync(self):
        """Drops closed tabs from the groups; hides the tabs of a group (except the open one) from the strip;
        refreshes the group buttons."""
        main, tabs = self.main, self.main.tabs
        alive = set(self.tab_keys())
        for g in self.groups:
            g.keys = [k for k in g.keys if k in alive]
        current = tabs.tabData(tabs.currentIndex()) if tabs.currentIndex() >= 0 else None
        for i in range(tabs.count()):
            key = tabs.tabData(i)
            show = key == current or self.group_of(key) is None
            if tabs.isTabVisible(i) != show:
                tabs.setTabVisible(i, show)
        while len(self.buttons) > len(self.groups):
            b = self.buttons.pop()
            self._lay.removeWidget(b)
            b.deleteLater()
        while len(self.buttons) < len(self.groups):
            b = QToolButton()
            b.setCheckable(True)
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            b.setFixedHeight(32)
            b.setContextMenuPolicy(Qt.CustomContextMenu)
            b.clicked.connect(lambda _=False, btn=b: self._clicked(btn))
            b.customContextMenuRequested.connect(lambda pos, btn=b: self._context(btn, pos))
            self._lay.addWidget(b)
            self.buttons.append(b)
        for b, g in zip(self.buttons, self.groups):
            b.setIcon(icon("folder", 16))
            b.setText(f"{g.name} ({len(g.keys)})")
            b.setChecked(current in g.keys)                 # checked when the open tab is in this group
            names = [main.docs[k].name for k in g.keys]
            b.setToolTip((tr("Group “{name}”: {tabs}").format(name=g.name, tabs=", ".join(names)) if names else
                          tr("Group “{name}” — empty").format(name=g.name)) + "\n"
                         + tr("Click to open, add or take out its tabs · right-click to rename or delete"))
            b.setProperty("light_css", None)
            b.setStyleSheet(BUTTON_CSS)
        adapt = getattr(main, "_adapt_tree", None)
        if adapt is not None:
            adapt(self.strip)

    def _group_at(self, button):
        return self.groups[self.buttons.index(button)]

    def _clicked(self, button):
        group = self._group_at(button)
        button.setChecked(self.main.tabs.tabData(self.main.tabs.currentIndex()) in group.keys)
        self.show_popup(group)

    def show_popup(self, group):
        """Opens the group's popup window above its button."""
        if self.popup is not None:
            self.popup.close()
            self.popup.deleteLater()
        self.popup = GroupPopup(self, group)
        self.place(self.popup)
        self.popup.show()
        self.popup.search.setFocus()
        return self.popup

    def place(self, popup):
        if popup.group not in self.groups:
            return
        button = self.buttons[self.groups.index(popup.group)] if len(self.buttons) == len(self.groups) else None
        if button is not None:
            popup.move(button.mapToGlobal(QPoint(0, -popup.sizeHint().height() - 2)))

    def _context(self, button, pos):
        group = self._group_at(button)
        m = QMenu(self.main)
        m.addAction(tr("Rename…"), lambda: self.rename(group))
        m.addAction(tr("Delete group (its tabs stay open)"), lambda: self.delete(group))
        m.exec(button.mapToGlobal(pos))

    def fill_tab_menu(self, menu, key):
        """Adds the group rows to a tab's right-click menu."""
        here = self.group_of(key)
        sub = menu.addMenu(icon("folder", 16), tr("Move to group"))
        for g in self.groups:
            a = sub.addAction(g.name, lambda g=g: self.add(g, key))
            a.setEnabled(g is not here)
        if self.groups:
            sub.addSeparator()
        sub.addAction(tr("New group…"), lambda: self.new_group(keys=[key]))
        if here is not None:
            menu.addAction(tr("Take out of “{name}”").format(name=here.name), lambda: self.take_out(key))
