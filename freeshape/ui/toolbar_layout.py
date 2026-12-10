"""Customize toolbar (#45): put each toolbar's tools in the order you want, as in Onshape. Right-click a toolbar and
pick Customize toolbar…: while it is open, drag tools along the toolbar (or in its list) to move them, and untick
tools to take them off. Reset to default puts the toolbar back as it came. The Part Studio, Sketch, Assembly and
Drawing toolbars each keep their own order, saved in the settings, so it lasts between sessions.

A toolbar's items are its tools (a ▾ button counts as one, with all its tools), its group dividers, and the space
that pushes the tools after it to the right end. Each has a key that stays the same from one run to the next; a tool
added in a later FreeShape version goes in next to the one before it on the default toolbar."""
from __future__ import annotations

import json
import os

from PySide6.QtCore import Qt, QEvent, QObject, QSize
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QDialogButtonBox, QFrame, QHBoxLayout, QLabel,
                               QListWidget, QListWidgetItem, QPushButton, QToolButton, QVBoxLayout, QApplication)

# (key, name shown) for each page of the main window's toolbar stack, in page order
TOOLBARS = [("studio", "Part Studio"), ("sketch", "Sketch"), ("assembly", "Assembly"), ("drawing", "Drawing")]
NAMES = dict(TOOLBARS)
SETTINGS_KEY = "toolbar/"
SPACE = "space"
FIXED = {"finish_sketch": "always on the Sketch toolbar: it is how a sketch ends",
         "configurations": "shown by itself when the Part Studio has configurations",
         SPACE: "keeps the tools after it at the right end"}


def _label(tip: str) -> str:
    return (tip or "").split(" — ")[0].strip()


class ToolbarLayout:
    """One toolbar: its items in their default order, and their order and which are taken off now."""

    def __init__(self, inner, name):
        self.inner, self.name = inner, name
        self.lay = inner.layout()
        self.widgets = {}                               # key -> widget (None: the space)
        self.default = []
        dividers = 0
        for i in range(self.lay.count()):
            it = self.lay.itemAt(i)
            w = it.widget()
            if w is None:
                key = SPACE
            elif w.objectName() == "sep":
                dividers += 1
                key = f"divider{dividers}"
            elif isinstance(w, QComboBox):
                key = "configurations"
            elif isinstance(w, QToolButton):
                # (a ▾ button by the tool it shows at first; "✓ Finish sketch" by its words, as the S menu has it)
                key = w.property("icon_name") or "_".join(w.text().replace("✓", "").lower().split())
                key = "select" if key == "__arrow" else key or f"item{i}"
            else:
                key = w.objectName() or f"item{i}"
            while key in self.widgets:
                key += "+"
            if w is not None:
                w.setProperty("toolbar_key", key)
            self.widgets[key] = w
            self.default.append(key)
        self.order = list(self.default)
        self.hidden = set()

    # ------------------------------------------------------------------ the model
    def label(self, key):
        w = self.widgets[key]
        if key == SPACE:
            return "Space (the tools after it go to the right end)"
        if key.startswith("divider"):
            return "Divider"
        if key == "configurations":
            return "Configuration list"
        if isinstance(w, QToolButton):
            name = _label(w.toolTip()) or w.text().replace("✓", "").strip()
            group = w.property("group") or ([] if w.property("tips") is None else list(w.property("tips")))
            return name + (f" (and {len(group) - 1} more under ▾)" if len(group) > 1 else "")
        return key

    def icon(self, key):
        w = self.widgets[key]
        return w.icon() if isinstance(w, QToolButton) else None

    def fixed(self, key):
        """Why a key can't be taken off the toolbar, or None if it can."""
        return FIXED.get(key)

    def complete(self, order):
        """`order` with unknown keys dropped and any missing ones put back next to the one before them on the
        default toolbar (or first)."""
        out = []
        for k in order:
            if k in self.widgets and k not in out:
                out.append(k)
        for i, k in enumerate(self.default):
            if k in out:
                continue
            pos = 0
            for p in reversed(self.default[:i]):
                if p in out:
                    pos = out.index(p) + 1
                    break
            out.insert(pos, k)
        return out

    def apply(self, order=None, hidden=None):
        """Lay the toolbar out in `order`, with the `hidden` tools taken off."""
        self.order = self.complete(self.order if order is None else order)
        self.hidden = {k for k in (self.hidden if hidden is None else hidden) if k in self.widgets and not
                       self.fixed(k)}
        others = []                                     # (anything put on the toolbar since: kept, at the end)
        while self.lay.count():
            w = self.lay.takeAt(0).widget()
            if w is not None and w.property("toolbar_key") is None:
                others.append(w)
        for k in self.order:
            w = self.widgets[k]
            if w is None:
                self.lay.addStretch(1)
                continue
            self.lay.addWidget(w)
            if k != "configurations":                   # (that one shows itself when there are configurations)
                w.setVisible(k not in self.hidden)
        for w in others:
            self.lay.addWidget(w)
        self.inner.updateGeometry()

    def move(self, key, index):
        """Move a tool to `index` in the order."""
        order = [k for k in self.order if k != key]
        order.insert(max(0, min(index, len(order))), key)
        self.apply(order)

    def is_default(self):
        return self.order == self.default and not self.hidden

    # ------------------------------------------------------------------ saved between sessions
    def load(self, settings):
        raw = settings.value(SETTINGS_KEY + self.name)
        try:
            data = json.loads(raw) if raw else {}
        except (TypeError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        self.apply([str(k) for k in data.get("order") or self.default], {str(k) for k in data.get("hidden") or ()})

    def save(self, settings):
        if self.is_default():
            settings.remove(SETTINGS_KEY + self.name)
        else:
            settings.setValue(SETTINGS_KEY + self.name, json.dumps({"order": self.order,
                                                                    "hidden": sorted(self.hidden)}))

    def reset(self, settings=None):
        self.apply(list(self.default), set())
        if settings is not None:
            self.save(settings)


def load_all(win):
    """Lay out the window's toolbars as they were saved (not in the tests: FREESHAPE_DEFAULT_TOOLBARS)."""
    win.toolbar_layouts = {}
    for page, (name, _n) in enumerate(TOOLBARS):
        strip = win.tool_stack.widget(page)
        tl = ToolbarLayout(getattr(strip, "inner", strip), name)
        win.toolbar_layouts[name] = tl
        if not os.environ.get("FREESHAPE_DEFAULT_TOOLBARS"):
            tl.load(win.settings)


def toolbar_menu(win, page):
    """A toolbar's right-click menu: Customize toolbar…, Reset toolbar to default."""
    from PySide6.QtWidgets import QMenu
    name = TOOLBARS[page][0]
    tl = win.toolbar_layouts[name]
    m = QMenu(win)
    m.addAction("Customize toolbar…", lambda: customize(win, name))
    a = m.addAction("Reset toolbar to default", lambda: (tl.reset(win.settings), _refresh_dialog(win)))
    a.setEnabled(not tl.is_default())
    return m


def customize(win, name=None):
    """Open (or bring forward) the Customize toolbar window, on the toolbar shown (or `name`)."""
    if name is None:
        name = TOOLBARS[win.tool_stack.currentIndex()][0]
    d = getattr(win, "_toolbar_dialog", None)
    if d is None or not d.isVisible():
        d = CustomizeToolbarDialog(win, name)
        win._toolbar_dialog = d
        d.show()
    else:
        d.set_toolbar(name)
    d.raise_()
    d.activateWindow()
    return d


def _refresh_dialog(win):
    d = getattr(win, "_toolbar_dialog", None)
    if d is not None and d.isVisible():
        d.fill()


class _DragAlong(QObject):
    """While the Customize toolbar window is open, a toolbar's tools are moved by dragging them along it (they
    don't run when clicked then): what is dragged follows the mouse, landing between the tools it passes."""

    def __init__(self, dialog):
        super().__init__(dialog)
        self.dialog = dialog
        self.key = None
        self.start = None

    def eventFilter(self, obj, e):
        t = e.type()
        key = obj.property("toolbar_key") if hasattr(obj, "property") else None
        tl = self.dialog.layout_
        if key is None or tl is None or tl.widgets.get(key) is not obj:
            return False
        if t == QEvent.MouseButtonPress and e.button() == Qt.LeftButton:
            self.key, self.start = key, e.globalPosition().toPoint()
            obj.setCursor(Qt.ClosedHandCursor)
            self.dialog.select(key)
            return True
        if t == QEvent.MouseMove and self.key is not None:
            if (e.globalPosition().toPoint() - self.start).manhattanLength() >= QApplication.startDragDistance():
                x = tl.inner.mapFromGlobal(e.globalPosition().toPoint()).x()
                self.dialog.drag_to(self.key, x)
            return True
        if t == QEvent.MouseButtonRelease and self.key is not None:
            obj.setCursor(Qt.OpenHandCursor)
            self.key = None
            return True
        if t in (QEvent.MouseButtonDblClick, QEvent.ContextMenu):
            return True
        return False


class CustomizeToolbarDialog(QDialog):
    """Customize toolbar: the toolbar's items as a list from its left end to its right end. Drag them (in the list
    or along the toolbar itself) to move them, untick tools to take them off. Changes show on the toolbar at once
    and are saved."""

    def __init__(self, win, name):
        super().__init__(win)
        self.win = win
        self.layout_ = None
        self._filling = False
        self.setWindowTitle("Customize toolbar")
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.resize(430, 560)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel("Toolbar:"))
        self.which = QComboBox()
        for k, n in TOOLBARS:
            self.which.addItem(n, k)
        self.which.currentIndexChanged.connect(lambda _i: self.set_toolbar(self.which.currentData()))
        top.addWidget(self.which, 1)
        lay.addLayout(top)
        hint = QLabel("Drag tools along the toolbar, or up and down this list (its top is the toolbar's left end), "
                      "to move them. Untick a tool to take it off the toolbar. While this window is open, clicking "
                      "a tool on the toolbar picks it here instead of starting it.")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        self.list = QListWidget()
        self.list.setDragDropMode(QAbstractItemView.InternalMove)
        self.list.setDefaultDropAction(Qt.MoveAction)
        self.list.setIconSize(QSize(22, 22))
        self.list.model().rowsMoved.connect(lambda *_a: self._from_list())
        self.list.itemChanged.connect(lambda _it: self._from_list())
        self.list.setAccessibleName("Toolbar items, left to right")
        lay.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.b_up, self.b_down = QPushButton("Move up (left)"), QPushButton("Move down (right)")
        self.b_up.setShortcut("Alt+Up")
        self.b_down.setShortcut("Alt+Down")
        self.b_up.clicked.connect(lambda: self._step(-1))
        self.b_down.clicked.connect(lambda: self._step(1))
        row.addWidget(self.b_up)
        row.addWidget(self.b_down)
        lay.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.Close | QDialogButtonBox.Reset)
        self.b_reset = bb.button(QDialogButtonBox.Reset)
        self.b_reset.setText("Reset to default")
        self.b_reset.clicked.connect(self.reset)
        bb.rejected.connect(self.close)
        lay.addWidget(bb)
        self.drag = _DragAlong(self)
        self.set_toolbar(name)

    # ------------------------------------------------------------------ which toolbar
    def set_toolbar(self, name):
        self._watch(False)
        self.layout_ = self.win.toolbar_layouts[name]
        page = [k for k, _n in TOOLBARS].index(name)
        if self.which.currentData() != name:
            self.which.blockSignals(True)
            self.which.setCurrentIndex(page)
            self.which.blockSignals(False)
        self._watch(True)
        self.fill()

    def _watch(self, on):
        tl = self.layout_
        if tl is None:
            return
        for w in tl.widgets.values():
            if w is None or isinstance(w, QFrame) and w.objectName() == "sep":
                continue
            if on:
                w.installEventFilter(self.drag)
                w.setCursor(Qt.OpenHandCursor)
            else:
                w.removeEventFilter(self.drag)
                w.unsetCursor()

    # ------------------------------------------------------------------ the list
    def fill(self):
        tl = self.layout_
        self._filling = True
        cur = self.current_key()
        self.list.clear()
        for k in tl.order:
            it = QListWidgetItem(tl.label(k))
            ic = tl.icon(k)
            if ic is not None:
                it.setIcon(ic)
            it.setData(Qt.UserRole, k)
            flags = Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsDragEnabled
            why = tl.fixed(k)
            if why:
                it.setToolTip(f"Can't be taken off: {why}")
            else:
                flags |= Qt.ItemIsUserCheckable
                it.setCheckState(Qt.Unchecked if k in tl.hidden else Qt.Checked)
            it.setFlags(flags)
            self.list.addItem(it)
        self._filling = False
        self.b_reset.setEnabled(not tl.is_default())
        if cur is not None:
            self.select(cur)

    def keys(self):
        return [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())]

    def current_key(self):
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it is not None else None

    def select(self, key):
        for i in range(self.list.count()):
            if self.list.item(i).data(Qt.UserRole) == key:
                self.list.setCurrentRow(i)
                return

    def _from_list(self):
        if self._filling:
            return
        hidden = {self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())
                  if self.list.item(i).flags() & Qt.ItemIsUserCheckable and
                  self.list.item(i).checkState() == Qt.Unchecked}
        self.layout_.apply(self.keys(), hidden)
        self._saved()

    def _step(self, d):
        row = self.list.currentRow()
        if row < 0 or not 0 <= row + d < self.list.count():
            return
        key = self.current_key()
        self.layout_.move(key, row + d)
        self._saved()
        self.fill()
        self.select(key)

    def drag_to(self, key, x):
        """A tool dragged along the toolbar to `x` (in the toolbar's coordinates): it goes between the shown items
        the mouse is between. (The space counts as being in the middle of the gap it makes.)"""
        tl = self.layout_
        rest = [k for k in tl.order if k != key]
        shown = {k: tl.widgets[k].geometry() for k in rest if tl.widgets[k] is not None and
                 tl.widgets[k].isVisible()}
        at = {k: g.center().x() for k, g in shown.items()}
        if SPACE in rest:
            i = rest.index(SPACE)
            left = [shown[k].right() for k in rest[:i] if k in shown]
            right = [shown[k].left() for k in rest[i + 1:] if k in shown]
            at[SPACE] = ((left[-1] if left else 0) + (right[0] if right else tl.inner.width())) / 2
        index = next((rest.index(k) for k in rest if k in at and x < at[k]), len(rest))
        if rest[:index] + [key] + rest[index:] != tl.order:
            tl.move(key, index)
            self._saved()
            self.fill()
            self.select(key)

    def _saved(self):
        self.layout_.save(self.win.settings)
        self.b_reset.setEnabled(not self.layout_.is_default())

    def reset(self):
        self.layout_.reset(self.win.settings)
        self.fill()

    def closeEvent(self, e):
        self._watch(False)
        if getattr(self.win, "_toolbar_dialog", None) is self:
            self.win._toolbar_dialog = None          # (it is deleted once closed)
        super().closeEvent(e)
