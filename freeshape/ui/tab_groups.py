"""Sekme grupları: alttaki sekme şeridinde, + düğmesinin yanında duran gruplar (Onshape'in sekme klasörleri gibi).

Bir grup, açık sekmelerden (Part Studio, Assembly, Drawing) istenenleri bir arada tutar:

- + menüsü → "Create Group…" boş bir grup açar; grup şeritte bir düğmedir (klasör simgesi, adı, sekme sayısı).
- Gruptaki sekmeler şeritte yer tutmaz: yalnızca o an açık olan görünür. Öbürlerine grubun düğmesinden gidilir.
- Düğmeye tıklayınca grubun penceresi açılır: üstte arama kutusu (gruptakileri ve eklenebilecekleri süzer),
  "In this group" altında gruptaki sekmeler (tıkla: aç; ×: gruptan çıkar), "Add a tab" altında öteki sekmeler
  (tıkla ya da +: gruba ekle), en altta grubun içinde yeni Part Studio / Assembly / Drawing açan düğmeler.
- Bir sekmeye sağ tık → "Move to group" / "Take out of the group"; grup düğmesine sağ tık → yeniden adlandır, sil
  (sekmeler kapanmaz, şeride döner).

Gruplar oturumla yaşar (açık sekmeler gibi): FreeShape kapanınca gider. Bir sekme en çok bir grupta olur.
"""
from __future__ import annotations

from PySide6.QtCore import QObject, QPoint, Qt
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMenu, QScrollArea, QSizePolicy,
                               QToolButton, QVBoxLayout, QWidget)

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
    """Bir grup: adı ve içindeki sekmelerin anahtarları (MainWindow.docs anahtarları), eklenme sırasıyla."""

    def __init__(self, name):
        self.name = name
        self.keys = []


class GroupPopup(QFrame):
    """Bir grubun penceresi: arama, gruptaki sekmeler, eklenebilecek sekmeler, grubun içinde yeni sekme."""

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
        self.search.setPlaceholderText("Search tabs…")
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
        for kind, name, label in (("studio", "part", "Part Studio"), ("assembly", "assembly", "Assembly"),
                                  ("drawing", "drawing", "Drawing…")):
            b = QToolButton()
            b.setIcon(icon(name, 16))
            b.setText("+ " + label)
            b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            b.setToolTip(f"Create a new {label.rstrip('…')} in this group")
            b.setStyleSheet(ROW_CSS)
            b.clicked.connect(lambda _=False, k=kind: self._create(k))
            new.addWidget(b)
            self.new_buttons[kind] = b
        new.addStretch(1)
        lay.addLayout(new)
        self.rows = []              # [(sekme anahtarı, grupta mı, satır, ad düğmesi, yan düğme)]
        self.setMinimumWidth(320)
        self.rebuild()

    # ---------------------------------------------------------------------------------------- satırlar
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
        for member, keys, text in ((True, list(group.keys), "In this group"), (False, others, "Add a tab")):
            head = QLabel(text)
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
                name.setText(doc.name + (f"   (in {where.name})" if where is not None and not member else ""))
                name.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
                name.setStyleSheet(ROW_CSS)
                name.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
                side = QToolButton()
                side.setFixedSize(24, 24)
                side.setStyleSheet(SIDE_CSS)
                if member:
                    name.setToolTip(f"Open {doc.name}")
                    name.clicked.connect(lambda _=False, k=key: self._open(k))
                    side.setText("×")
                    side.setToolTip(f"Take {doc.name} out of the group (the tab stays open)")
                    side.clicked.connect(lambda _=False, k=key: self._take_out(k))
                else:
                    name.setToolTip(f"Add {doc.name} to the group")
                    name.clicked.connect(lambda _=False, k=key: self._add(k))
                    side.setText("+")
                    side.setToolTip(f"Add {doc.name} to the group")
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
        """Arama: adı metni içeren sekmeler kalır (gruptakiler de, eklenebilecekler de)."""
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
            self.empty.setText(f"No tab is called “{text.strip()}”." if want else
                               "This group is empty, and there is no other tab to add.")
            self.empty.show()
        rows = min(12, shown[True] + shown[False]) * 30 + sum(22 for h in self.heads.values() if h.isVisibleTo(self))
        self.area.setFixedHeight(max(30, rows + 6))
        self.adjustSize()
        self.groups.place(self)

    def visible_rows(self):
        """[(sekme adı, grupta mı)] — aramadan geçen satırlar, sırayla."""
        main = self.groups.main
        return [(main.docs[key].name, member) for key, member, row, _n, _s in self.rows if row.isVisibleTo(self)]

    # ---------------------------------------------------------------------------------------- eylemler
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
    """Ana pencerenin sekme grupları: veri (groups), şeritteki düğmeler (strip) ve sekmelerin görünürlüğü."""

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

    # ---------------------------------------------------------------------------------------- sorgular
    def tab_keys(self):
        tabs = self.main.tabs
        return [tabs.tabData(i) for i in range(tabs.count()) if tabs.tabData(i) in self.main.docs]

    def group_of(self, key):
        return next((g for g in self.groups if key in g.keys), None)

    def by_name(self, name):
        return next((g for g in self.groups if g.name == name), None)

    # ---------------------------------------------------------------------------------------- gruplar
    def new_group(self, name=None, keys=()):
        """Yeni grup. Ad verilmezse sorulur (vazgeçilirse None döner); keys: hemen içine alınacak sekmeler."""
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
        """Grubu siler; sekmeleri kapanmaz, şeride döner."""
        if group in self.groups:
            self.groups.remove(group)
            self.sync()

    # ---------------------------------------------------------------------------------------- üyelik
    def add(self, group, key, sync=True):
        """Sekmeyi gruba alır (başka bir gruptaysa oradan çıkar)."""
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
        """Grubun içinde yeni bir Part Studio / Assembly / Drawing açar (Drawing'de vazgeçilirse bir şey olmaz)."""
        main = self.main
        before = set(main.docs)
        {"studio": main.new_doc, "assembly": main.new_assembly, "drawing": main.new_drawing}[kind]()
        for key in main.docs:
            if key not in before:
                self.add(group, key, sync=False)
        self.sync()

    # ---------------------------------------------------------------------------------------- görünüm
    def sync(self):
        """Kapanan sekmeleri gruplardan düşürür; gruptaki sekmeleri (açık olan dışında) şeritten gizler; grup
        düğmelerini yeniler."""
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
            b.setChecked(current in g.keys)                 # açık sekme bu gruptaysa düğmesi işaretli
            names = [main.docs[k].name for k in g.keys]
            b.setToolTip(f"Group “{g.name}”" + (": " + ", ".join(names) if names else " — empty") +
                         "\nClick to open, add or take out its tabs · right-click to rename or delete")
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
        """Grubun penceresini düğmesinin üstünde açar."""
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
        m.addAction("Rename…", lambda: self.rename(group))
        m.addAction("Delete group (its tabs stay open)", lambda: self.delete(group))
        m.exec(button.mapToGlobal(pos))

    def fill_tab_menu(self, menu, key):
        """Bir sekmenin sağ tık menüsüne grup satırlarını ekler."""
        here = self.group_of(key)
        sub = menu.addMenu(icon("folder", 16), "Move to group")
        for g in self.groups:
            a = sub.addAction(g.name, lambda g=g: self.add(g, key))
            a.setEnabled(g is not here)
        if self.groups:
            sub.addSeparator()
        sub.addAction("New group…", lambda: self.new_group(keys=[key]))
        if here is not None:
            menu.addAction(f"Take out of “{here.name}”", lambda: self.take_out(key))
