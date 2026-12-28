"""Customize toolbar (#45): put each toolbar's tools where you want them, as in Onshape. Right-click a toolbar and pick
Customize toolbar… (or View ▸ Customize toolbar…). While its window is open:

- drag tools along the toolbar: a line shows where one will go, and it goes there when you let go; let go of one
  over the middle of another (it's outlined) and they share a ▾ button;
- open a ▾ (its arrow) and drag its tools up or down in it, a line showing where;
- drag a tool off the toolbar onto the window to take it off, and a row from the window's list onto the toolbar to
  put it there; dividers are dragged as tools are, and new ones dragged from the window (or added with its button);
- in the window's list (the toolbar from its left end to its right end, a ▾'s tools under it), drag rows to move them,
  drag a tool onto another to share a ▾, or out of its ▾ to give it a button of its own; untick a row to take it off
  the toolbar. The buttons under the list do the same from the keyboard.

Reset to default puts a toolbar back as it came. The Part Studio, Sketch, Assembly and Drawing toolbars each keep their
own layout, saved in the settings, so it lasts between sessions.

A toolbar is a row of entries: tool buttons (a ▾ button is one entry holding several tools; the first is the one it
shows to start with), group dividers, and the space that pushes what follows to the right end. A ▾ holds sketch tools
or commands, not both, and a few buttons stay on their own (Sketch, Select, Construction, Finish sketch, Undo / Redo,
the on / off ones such as Flat pattern, Plugins): other code reaches them. A tool added in a later FreeShape version
goes into its own ▾ if that is still there, otherwise next to the one before it on the default toolbar."""
from __future__ import annotations

import json
import os
import re

from PySide6.QtCore import Qt, QEvent, QMimeData, QObject, QSize, QTimer, Signal
from PySide6.QtGui import QDrag
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QComboBox, QDialog, QFrame, QHBoxLayout, QLabel,
                               QMenu, QPushButton, QToolButton, QTreeWidget, QTreeWidgetItem, QVBoxLayout)

from ..i18n import N_, tr
from . import theme
from .icons import icon

# (key, name shown) for each page of the main window's toolbar stack, in page order
TOOLBARS = [("studio", N_("Part Studio")), ("sketch", N_("Sketch")), ("assembly", N_("Assembly")),
            ("drawing", N_("Drawing")), ("dwg_sketch", N_("Drawing sketch"))]
NAMES = dict(TOOLBARS)
SETTINGS_KEY = "toolbar/"
SPACE = "space"
FIXED = {"finish_sketch": N_("always on the Sketch toolbar: it is how a sketch ends"),
         "dwg_finish_sketch": N_("shown only while a sketch on the drawing sheet is being edited"),
         "configurations": N_("shown by itself when the Part Studio has configurations"),
         SPACE: N_("keeps the tools after it at the right end")}
ROLE = Qt.UserRole
# the icons the Customize toolbar window and menu draw (built-in, so they're saved and can be replaced like the rest)
ICONS = ("tb_customize", "tb_reset", "tb_move_up", "tb_move_down", "tb_group", "tb_ungroup", "tb_divider", "tb_space")


NEW_DIVIDER = re.compile(r"divider_new\d+")         # dividers added in Customize toolbar (#122)
DIVIDER_MIME = "application/x-freeshape-toolbar-divider"


def is_new_divider(key):
    return isinstance(key, str) and NEW_DIVIDER.fullmatch(key) is not None


def styled(w, light_css):
    """Give a widget a style written with light-theme colours (ones theme.INLINE_MAP knows), as the window's own
    are: shown in the theme's colours now, and again when the theme changes (MainWindow._adapt_tree). "" clears it."""
    w.setProperty("light_css", light_css or None)
    w.setStyleSheet(theme.adapt(light_css) if light_css else "")


def _label(tip: str) -> str:
    return (tip or "").split(" — ")[0].strip()


def _key(entry):
    return entry[0] if isinstance(entry, list) else entry


class ToolbarLayout:
    """One toolbar: its entries as they come, and as they are now (order, ▾ groups, which are taken off)."""

    def __init__(self, inner, name, win=None):
        self.inner, self.name, self.win = inner, name, win
        self.lay = inner.layout()
        self.tools = {}                  # tool name -> {"name", "tip", "run" or "sk", "groupable", "widget"}
        self.fixed_widgets = {}          # divider / space / configurations / finish_sketch -> widget (space: None)
        self._made = {}                  # tuple of tool names -> the button showing them (as built, or made since)
        self.default = []                # entries: [tool names] for a button, a key for the rest
        specs = getattr(win, "_tool_specs", {}) if win is not None else {}
        sk_of = {}                       # button -> its sketch tool, for single sketch-tool buttons
        special = set()                  # buttons other code reaches: they stay as they are
        if win is not None:
            for k, b in getattr(win, "_sketch_buttons", {}).items():
                if k in ("select", "construction"):
                    special.add(b)
                else:
                    sk_of.setdefault(b, k)
            special |= {v for v in vars(win).values() if isinstance(v, QToolButton)}
            special |= set(getattr(win, "_dwg_buttons", {}).values())
        dividers = 0
        for i in range(self.lay.count()):
            w = self.lay.itemAt(i).widget()
            if w is None:
                key = SPACE
            elif isinstance(w, QFrame) and w.objectName() == "sep":
                dividers += 1
                key = f"divider{dividers}"
            elif isinstance(w, QComboBox):
                key = "configurations"
            elif isinstance(w, QToolButton) and w in specs and not w.text():
                self.default.append(self._add_button(w, specs[w], sk_of.get(w), w in special))
                continue
            elif isinstance(w, QToolButton):
                # (by its id, not its words: those change with the language, and your layout is saved by this)
                key = w.property("command_id") or w.property("icon_name") or f"item{i}"
            else:
                key = w.objectName() or f"item{i}"
            while key in self.fixed_widgets or key in self.tools:
                key += "+"
            self.fixed_widgets[key] = w
            if w is not None:
                w.setProperty("toolbar_owned", True)
            self.default.append(key)
        self.entries = [list(e) if isinstance(e, list) else e for e in self.default]
        self.hidden = set()
        self.in_use = {}                 # entry key -> its widget on the toolbar now (space: None)
        self.apply()

    def _add_button(self, w, specs, sk, special):
        """A tool button as built: its tools (one, or a ▾'s), named by their icons (a lone one by its icon now:
        Select is drawn as an arrow)."""
        names = []
        lone = len(specs) == 1
        for s in specs:
            spec = dict(s)
            if lone:
                nm = w.property("icon_name") or spec["name"]
                spec["name"] = "select" if nm == "__arrow" else nm
                if sk is not None:
                    spec["sk"] = sk
            name = spec["name"]
            while name in self.tools or name in self.fixed_widgets:
                name += "+"
            spec["name"] = name
            # (on / off buttons and those with a menu of their own stay alone, as do the ones other code reaches)
            spec["groupable"] = not special and w.popupMode() != QToolButton.InstantPopup and \
                (not w.isCheckable() or "sk" in spec) and not name.startswith("__")
            spec["widget"] = w
            self.tools[name] = spec
            names.append(name)
        self._made[tuple(names)] = w
        w.setProperty("toolbar_owned", True)
        return names

    # ------------------------------------------------------------------ the model
    def kind(self, name):
        return "sketch" if "sk" in self.tools[name] else "command"

    def entry(self, key):
        return next((e for e in self.entries if _key(e) == key), None)

    def keys(self):
        return [_key(e) for e in self.entries]

    def entry_of(self, tool):
        """The entry (button) a tool is on now."""
        return next((e for e in self.entries if isinstance(e, list) and tool in e), None)

    def label(self, key):
        """What a row of the window's list says for an entry (a ▾: its first tool and how many more)."""
        if key == SPACE:
            return tr("Space (the tools after it go to the right end)")
        if key.startswith("divider"):
            return tr("Divider")
        if key == "configurations":
            return tr("Configuration list")
        e = self.entry(key)
        if isinstance(e, list):
            more = len(e) - 1
            return self.tool_label(e[0]) + ("  " + tr("▾ and {n} more").format(n=more) if more else "")
        w = self.fixed_widgets.get(key)
        if isinstance(w, QToolButton):                  # (Sketch, Finish sketch: buttons with words)
            return _label(w.toolTip()) or w.text().replace("✓", "").strip() or key
        return key

    def tool_label(self, name):
        return _label(self.tools[name]["tip"]) or name

    def icon(self, key):
        if key == SPACE:
            return icon("tb_space")
        if key.startswith("divider"):
            return icon("tb_divider")
        if key in ("configurations", "finish_sketch"):
            return icon("configs" if key == "configurations" else "finish_sketch")
        w = self.fixed_widgets.get(key)
        if isinstance(w, QToolButton):
            return icon(w.property("icon_name")) if w.property("icon_name") else None
        return self.tool_icon(key)

    def tool_icon(self, name):
        if name == "select" and self.win is not None and hasattr(self.win, "_arrow_icon"):
            return self.win._arrow_icon()
        return icon(name)

    def fixed(self, key):
        """Why an entry can't be taken off the toolbar, or None if it can."""
        return FIXED.get(key)

    def can_group(self, a, b):
        """Can tool a share a ▾ with tool b (both may be in one, and they're of the same kind)?"""
        ta, tb = self.tools.get(a), self.tools.get(b)
        return bool(ta and tb and a != b and ta["groupable"] and tb["groupable"] and self.kind(a) == self.kind(b))

    def can_join(self, key, target):
        """Can the entry `key` (all its tools) go into the ▾ of the entry `target`?"""
        e, t = self.entry(key), self.entry(target)
        return isinstance(e, list) and isinstance(t, list) and key != target and \
            all(self.can_group(n, t[0]) for n in e)

    def normalize(self, entries):
        """`entries` with unknown tools and keys dropped, each tool once, and the tools that can't share a ▾ with the
        first one in theirs put after it, together as far as they can be (a ▾ of commands dropped into sketch tools'
        comes back out whole)."""
        out, seen = [], set()
        for e in entries:
            if isinstance(e, str):
                if (e in self.fixed_widgets or is_new_divider(e)) and e not in seen:
                    if e not in self.fixed_widgets:
                        self._divider(e)
                    out.append(e)
                    seen.add(e)
                continue
            if not isinstance(e, (list, tuple)):
                continue
            names = [str(n) for n in e]
            names = [n for i, n in enumerate(names) if n in self.tools and n not in seen and n not in names[:i]]
            seen |= set(names)
            while names:                                # (what can't go with the first: a ▾ of its own, after it)
                lead = [names[0]] + [n for n in names[1:] if self.can_group(n, names[0])]
                out.append(lead)
                names = [n for n in names if n not in lead]
        return out

    def complete(self, entries):
        """`entries` normalized, with anything missing put back: a tool into its own ▾ if that is still there
        (after the one before it in it), otherwise as it comes, next to the entry before it on the default toolbar
        (or first)."""
        out = self.normalize(entries)
        have_tools = {n for e in out if isinstance(e, list) for n in e}
        have_keys = {e for e in out if isinstance(e, str)}

        def where(d):
            for i, e in enumerate(out):
                if (isinstance(d, str) and e == d) or (isinstance(d, list) and isinstance(e, list) and
                                                       any(n in e for n in d)):
                    return i
            return None

        for i, d in enumerate(self.default):
            if isinstance(d, str):
                missing = None if d in have_keys else d
            else:
                gone = [n for n in d if n not in have_tools]
                home = next((e for e in out if isinstance(e, list) and any(n in e for n in d)), None)
                if gone and home is not None and all(self.can_group(n, home[0]) for n in gone):
                    for n in gone:
                        pos = len(home)
                        for prev in reversed(d[:d.index(n)]):
                            if prev in home:
                                pos = home.index(prev) + 1
                                break
                        home.insert(pos, n)
                    have_tools |= set(gone)
                    continue
                missing = gone or None
            if missing is None:
                continue
            pos = 0
            for prev in reversed(self.default[:i]):
                j = where(prev)
                if j is not None:
                    pos = j + 1
                    break
            out.insert(pos, missing)
            if isinstance(missing, str):
                have_keys.add(missing)
            else:
                have_tools |= set(missing)
        return out

    # ------------------------------------------------------------------ on the toolbar
    def widget_for(self, entry):
        if isinstance(entry, str):
            return self.fixed_widgets[entry]
        t = tuple(entry)
        if t not in self._made:
            self._made[t] = self._build(t)
        return self._made[t]

    def _build(self, names):
        """A button for tools that weren't on one together: the main window's own toolbar builders make it, so it
        works as the built ones do (a sketch tool's button lights up while it's in use, a ▾ shows the last pick)."""
        win = self.win
        specs = [self.tools[n] for n in names]
        tmp = QHBoxLayout()
        if len(specs) == 1:
            s = specs[0]
            if "sk" in s:
                b = win._tb(tmp, s["name"], s["tip"], lambda _=False, k=s["sk"]: win._sk_tool(k), checkable=True)
                win._tool_specs[b] = [dict(win._tool_specs[b][0], sk=s["sk"])]
            else:
                b = win._tb(tmp, s["name"], s["tip"], s["run"], checkable=bool(s.get("checkable")))
        elif "sk" in specs[0]:
            b = win._sk_group(tmp, [(s["sk"], s["tip"]) for s in specs])
        else:
            b = win._tb_group(tmp, [(s["name"], s["tip"], s["run"]) for s in specs])
        tmp.removeWidget(b)
        b.setParent(self.inner)
        b.hide()
        b.setProperty("toolbar_owned", True)
        return b

    def apply(self, entries=None, hidden=None):
        """Lay the toolbar out as `entries` say, with the `hidden` entries taken off."""
        self.entries = self.complete(self.entries if entries is None else entries)
        keys = self.keys()
        self.hidden = {k for k in (self.hidden if hidden is None else hidden) if k in keys and not self.fixed(k)}
        others = []                                     # (anything put on the toolbar since: kept, at the end)
        while self.lay.count():
            w = self.lay.takeAt(0).widget()
            if w is not None and not w.property("toolbar_owned"):
                others.append(w)
        self.in_use = {}
        for e in self.entries:
            k = _key(e)
            w = self.widget_for(e)
            self.in_use[k] = w
            if w is None:
                self.lay.addStretch(1)
                continue
            self.lay.addWidget(w)
            w.setProperty("toolbar_key", k)
            if k not in ("configurations", "dwg_finish_sketch"):
                # (those show themselves: configurations when there are any, Close sketch while a sheet sketch is open)
                w.setVisible(k not in self.hidden)
        used = {id(w) for w in self.in_use.values() if w is not None}
        for w in list(self._made.values()) + list(self.fixed_widgets.values()):
            if w is not None and id(w) not in used:
                w.hide()
                w.setProperty("toolbar_key", None)
        for w in others:
            self.lay.addWidget(w)
        self._sketch_buttons()
        self.inner.updateGeometry()

    def _sketch_buttons(self):
        """Point the main window's sketch tools at the buttons they're on now (they light up while in use)."""
        win = self.win
        if win is None or not hasattr(win, "_sketch_buttons"):
            return
        mine = False
        for e in self.entries:
            if isinstance(e, list):
                for n in e:
                    sk = self.tools[n].get("sk")
                    if sk is not None:
                        win._sketch_buttons[sk] = self.in_use[e[0]]
                        mine = True
        if not mine:
            return
        on = {id(b) for b in win._sketch_buttons.values()}
        for w in self._made.values():
            if w.isCheckable() and id(w) not in on:
                w.setChecked(False)
        sk = getattr(win, "sketcher", None)
        if sk is not None and hasattr(win, "_sketch_tool_changed"):
            win._sketch_tool_changed(sk.tool)

    def _divider(self, key):
        """The widget for a divider added in Customize toolbar: a divider as the built-in ones are."""
        from .mainwindow import _sep
        w = _sep()
        w.setParent(self.inner)
        w.hide()
        w.setProperty("toolbar_owned", True)
        self.fixed_widgets[key] = w
        return w

    # ------------------------------------------------------------------ changes
    def add_divider(self, before=None):
        """A new divider, put before the entry `before` (None: at the end). Its key."""
        n = 1 + max([int(k[len("divider_new"):]) for k in self.fixed_widgets if is_new_divider(k)] or [0])
        key = f"divider_new{n}"
        self._divider(key)
        entries = list(self.entries)
        keys = self.keys()
        entries.insert(keys.index(before) if before in keys else len(entries), key)
        self.apply(entries)
        return key

    def remove(self, key):
        """Take a divider added in Customize toolbar away (the built-in entries can only be taken off)."""
        if not is_new_divider(key) or key not in self.keys():
            return False
        self.apply([e for e in self.entries if e != key], self.hidden - {key})
        return True

    def move(self, key, index):
        """Move an entry to `index` in the order."""
        e = self.entry(key)
        entries = [x for x in self.entries if _key(x) != key]
        entries.insert(max(0, min(index, len(entries))), e)
        self.apply(entries)

    def join(self, key, target):
        """Put the tools of entry `key` into the ▾ of entry `target` (after its tools). False if they can't."""
        if not self.can_join(key, target):
            return False
        moving = self.entry(key)
        entries = [e + moving if _key(e) == target else e for e in self.entries if _key(e) != key]
        self.apply(entries, set(self.hidden) - {key})
        return True

    def split(self, tool):
        """Give a tool in a ▾ a button of its own, right after that ▾. False if it is on its own already."""
        e = self.entry_of(tool)
        if e is None or len(e) < 2:
            return False
        entries = []
        for x in self.entries:
            entries += [[n for n in x if n != tool], [tool]] if x is e else [x]
        hidden = set(self.hidden)
        if e[0] in hidden and e[0] == tool:              # (a ▾ that was off stays off, under its new first tool)
            hidden.add(e[1])
        self.apply(entries, hidden)
        return True

    def move_in_group(self, tool, step):
        """Move a tool one place earlier (-1) or later (+1) in its ▾ (the first is the one it shows)."""
        e = self.entry_of(tool)
        if e is None or not 0 <= e.index(tool) + step < len(e):
            return False
        return self.reorder_group(tool, e.index(tool) + step)

    def reorder_group(self, tool, index):
        """Move a tool to `index` among the others in its ▾ (0: first, the one it shows). False if that's where it
        is."""
        e = self.entry_of(tool)
        if e is None:
            return False
        new = [n for n in e if n != tool]
        new.insert(max(0, min(index, len(new))), tool)
        if new == e:
            return False
        hidden = {new[0] if k == e[0] else k for k in self.hidden}
        self.apply([new if x is e else x for x in self.entries], hidden)
        return True

    def is_default(self):
        return self.entries == self.default and not self.hidden

    # ------------------------------------------------------------------ saved between sessions
    def load(self, settings):
        raw = settings.value(SETTINGS_KEY + self.name)
        try:
            data = json.loads(raw) if raw else {}
        except (TypeError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        items = data.get("items")
        if not isinstance(items, list):
            items = [list(e) if isinstance(e, list) else e for e in self.default]
        hidden = data.get("hidden") if isinstance(data.get("hidden"), list) else []
        self.apply(items, {str(k) for k in hidden})

    def save(self, settings):
        if self.is_default():
            settings.remove(SETTINGS_KEY + self.name)
        else:
            settings.setValue(SETTINGS_KEY + self.name, json.dumps({"items": self.entries,
                                                                    "hidden": sorted(self.hidden)}))

    def reset(self, settings=None):
        self.apply([list(e) if isinstance(e, list) else e for e in self.default], set())
        if settings is not None:
            self.save(settings)


def load_all(win):
    """Read the window's toolbars as built and lay them out as they were saved (not in the tests:
    FREESHAPE_DEFAULT_TOOLBARS)."""
    win.toolbar_layouts = {}
    for page, (name, _n) in enumerate(TOOLBARS):
        strip = win.tool_stack.widget(page)
        tl = ToolbarLayout(getattr(strip, "inner", strip), name, win)
        win.toolbar_layouts[name] = tl
        if not os.environ.get("FREESHAPE_DEFAULT_TOOLBARS"):
            tl.load(win.settings)


def toolbar_menu(win, page):
    """A toolbar's right-click menu: Customize toolbar…, Reset toolbar to default."""
    from PySide6.QtWidgets import QMenu
    name = TOOLBARS[page][0]
    tl = win.toolbar_layouts[name]
    m = QMenu(win)
    m.addAction(icon("tb_customize"), tr("Customize toolbar…"), lambda: customize(win, name))
    a = m.addAction(icon("tb_reset"), tr("Reset toolbar to default"), lambda: (tl.reset(win.settings), refresh_dialog(win)))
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
        if hasattr(win, "_adapt_tree"):
            win._adapt_tree(d)                          # (its colours in the theme's, as the other dialogs')
        d.show()
    else:
        d.set_toolbar(name)
    d.raise_()
    d.activateWindow()
    return d


def refresh_dialog(win):
    """The window's list again (after a reset from the right-click menu, or new icons)."""
    d = getattr(win, "_toolbar_dialog", None)
    if d is not None and d.isVisible():
        d.fill()


# ---------------------------------------------------------------------- with the mouse, on the toolbar
class _DragAlong(QObject):
    """While the Customize toolbar window is open, the toolbar's tools are moved with the mouse, as in Onshape (a click
    doesn't run one then, it picks it in the window's list):

    - hold a tool and drag it: a line between two tools (or before the first, after the last) shows where it will go,
      and it goes there when you let go;
    - over the middle of another tool, that one is outlined instead: let go and they share a ▾;
    - over the window: let go and it comes off the toolbar;
    - click a ▾ button's arrow: its menu opens; hold a tool in it and drag it up or down, a line shows where it will
      go in the ▾, and it goes there when you let go.

    The toolbar also takes rows dragged onto it from the window's list, with the same line."""

    def __init__(self, dialog):
        super().__init__(dialog)
        self.dialog = dialog
        self.key = None                                 # the entry being dragged along the toolbar
        self.start = None
        self.target = None                              # the entry a let-go would join, under one ▾
        self.before = None                              # the entry a let-go would put it before (None: the end)
        self.line = None                                # the line showing where
        self.menu_drag = None                           # (menu, the tool held in it, where the press was)
        self.menu_line = None

    # ------------------------------------------------------------------ events
    def eventFilter(self, obj, e):
        d = self.dialog
        tl = d.layout_
        if tl is None:
            return False
        if obj is tl.inner:
            return self._list_drop(e)
        if isinstance(obj, QMenu):
            return self._menu_event(obj, e)
        t = e.type()
        key = obj.property("toolbar_key")
        if key is None or tl.in_use.get(key) is not obj:
            return False
        if t in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick) and e.button() == Qt.LeftButton:
            if on_arrow(obj, e.position().toPoint()):
                d.select(key)
                return False                            # (the ▾ opens its menu, to move tools in it)
            # (a press soon after a click comes as a double-click: it starts a drag all the same)
            self.key, self.start, self.before = key, e.globalPosition().toPoint(), None
            obj.setCursor(Qt.ClosedHandCursor)
            d.select(key)
            return True
        if t == QEvent.MouseMove and self.key is not None:
            gp = e.globalPosition().toPoint()
            if (gp - self.start).manhattanLength() >= QApplication.startDragDistance():
                self.moved(gp)
            return True
        if t == QEvent.MouseButtonRelease and self.key is not None:
            self.let_go(e.globalPosition().toPoint())
            obj.setCursor(Qt.OpenHandCursor)
            return True
        return t in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick, QEvent.ContextMenu)

    # ------------------------------------------------------------------ along the toolbar
    def moved(self, gp):
        """The tool being dragged is at gp (on the screen): over the window, over another tool's middle, or between
        two tools."""
        d, tl = self.dialog, self.dialog.layout_
        over = d.frameGeometry().contains(gp)
        d.drop_hint(over)
        p = tl.inner.mapFromGlobal(gp)
        if over or not -30 <= p.y() <= tl.inner.height() + 30:
            self._mark(None)
            self._show_line(False)
            return
        under = next((k for k, w in tl.in_use.items() if k != self.key and w is not None and w.isVisible() and
                      w.geometry().left() <= p.x() <= w.geometry().right()), None)
        if under is not None and tl.can_join(self.key, under):
            g = tl.in_use[under].geometry()
            if abs(p.x() - g.center().x()) <= g.width() * 0.25:
                self._mark(under)
                self._show_line(False)
                return
        self._mark(None)
        self.before = d._entry_at(p.x(), {self.key})
        self._show_line(True, self.key)

    def let_go(self, gp):
        d = self.dialog
        key, target, before = self.key, self.target, self.before
        shown = self.line is not None and self.line.isVisible()
        self.key = None
        self._mark(None)
        self._show_line(False)
        d.drop_hint(False)
        if d.frameGeometry().contains(gp):
            d.take_off(key)
        elif target is not None:
            d.join(key, target)
        elif shown and d._put_before(key, before):
            d._done(key)

    def _mark(self, key):
        """Outline the button a let-go would share a ▾ with (or none)."""
        if key == self.target:
            return
        tl = self.dialog.layout_
        old = tl.in_use.get(self.target) if self.target is not None else None
        if old is not None:
            styled(old, "")
        self.target = key
        if key is not None:
            styled(tl.in_use[key], "QToolButton { border: 2px solid #1f6fd1; border-radius: 4px; }")

    def line_x(self, before, leaving=None):
        """Where the line goes for a drop before the entry `before` (None: after the last): between the two shown
        tools it falls between."""
        tl = self.dialog.layout_
        keys = [k for k in tl.keys() if k != leaving]
        stop = keys.index(before) if before in keys else len(keys)
        if before is not None and before != SPACE and tl.in_use.get(before) is not None:
            return tl.in_use[before].geometry().left() - 2
        prev = [tl.in_use[k] for k in keys[:stop] if tl.in_use.get(k) is not None and tl.in_use[k].isVisible()]
        return prev[-1].geometry().right() + 1 if prev else 1

    def _show_line(self, on, leaving=None):
        tl = self.dialog.layout_
        if self.line is not None and self.line.parent() is not tl.inner:
            self.line.deleteLater()
            self.line = None
        if not on:
            if self.line is not None:
                self.line.hide()
            return
        if self.line is None:
            self.line = QFrame(tl.inner)
            self.line.setObjectName("toolbarDropLine")
            self.line.setAttribute(Qt.WA_TransparentForMouseEvents)
        styled(self.line, "QFrame#toolbarDropLine { background: #1f6fd1; border-radius: 1px; }")
        x = self.line_x(self.before, leaving)
        self.line.setGeometry(max(0, x - 1), 3, 3, max(10, tl.inner.height() - 6))
        self.line.raise_()
        self.line.show()

    # ------------------------------------------------------------------ rows from the list
    def _list_drop(self, e):
        """A row of the window's list dragged onto the toolbar: a line shows where, and it goes there (and on, if it
        was off) when dropped."""
        d = self.dialog
        t = e.type()
        if t == QEvent.DragLeave:
            self._show_line(False)
            return False
        if t not in (QEvent.DragEnter, QEvent.DragMove, QEvent.Drop):
            return False
        if e.mimeData() is not None and e.mimeData().hasFormat(DIVIDER_MIME):     # a new divider (#122)
            e.setDropAction(Qt.CopyAction)
            e.accept()
            x = int(e.position().x())
            self.before = d._entry_at(x)
            if t == QEvent.Drop:
                self._show_line(False)
                before = self.before
                QTimer.singleShot(0, lambda: d.add_divider(before))
            else:
                self._show_line(True)
            return True
        if e.source() is not d.tree:
            return False
        e.setDropAction(Qt.CopyAction)                  # (so the list doesn't take the row out itself)
        e.accept()
        it = d.tree.currentItem()
        if it is None:
            return True
        kind, val = it.data(0, ROLE)
        x = int(e.position().x())
        if t == QEvent.Drop:
            self._show_line(False)
            QTimer.singleShot(0, lambda: d.drop_from_list(kind, val, x))
        else:
            self.before = d._entry_at(x, {val})
            self._show_line(True, val)
        return True

    # ------------------------------------------------------------------ inside a ▾
    def _menu_event(self, menu, e):
        """A ▾ button's menu, open while customizing: its tools are moved up and down with the mouse (a click picks
        one in the list rather than starting it)."""
        d, tl = self.dialog, self.dialog.layout_
        button = menu.parent()
        key = button.property("toolbar_key") if isinstance(button, QToolButton) else None
        entry = tl.entry(key) if key is not None else None
        if entry is None or len(entry) != len(menu.actions()):
            return False
        t = e.type()
        if t in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick) and e.button() == Qt.LeftButton:
            a = menu.actionAt(e.position().toPoint())
            if a is None:
                return False
            name = entry[menu.actions().index(a)]
            self.menu_drag = (menu, name, e.position().toPoint(), False)
            d.select(("tool", name))
            return True
        if t == QEvent.MouseMove and self.menu_drag is not None and self.menu_drag[0] is menu:
            m, name, start, moving = self.menu_drag
            if moving or (e.position().toPoint() - start).manhattanLength() >= QApplication.startDragDistance():
                self.menu_drag = (m, name, start, True)
                self._show_menu_line(menu, self.menu_index(menu, e.position().y(), name))
            return True
        if t == QEvent.MouseButtonRelease and self.menu_drag is not None and self.menu_drag[0] is menu:
            m, name, _start, moving = self.menu_drag
            self.menu_drag = None
            self._show_menu_line(menu, None)
            if moving:
                index = self.menu_index(menu, e.position().y(), name)
                menu.close()
                QTimer.singleShot(0, lambda: d.reorder_in_group(name, index))    # (once the menu has closed)
            return True
        if t == QEvent.KeyPress and e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            return True                                 # (nor from the keyboard)
        return False

    def menu_index(self, menu, y, name):
        """Where in its ▾ a tool let go of at y (in the menu) goes: among the others, by their middles."""
        acts = menu.actions()
        tl = self.dialog.layout_
        entry = tl.entry_of(name) or []
        others = [(menu.actionGeometry(a), n) for a, n in zip(acts, entry) if n != name]
        return sum(1 for g, _n in others if g.center().y() < y)

    def _show_menu_line(self, menu, index):
        """The line in a ▾'s menu showing where the tool held goes (index among the others; None: no line)."""
        if self.menu_line is not None and self.menu_line.parent() is not menu:
            self.menu_line.deleteLater()
            self.menu_line = None
        if index is None:
            if self.menu_line is not None:
                self.menu_line.hide()
            return
        if self.menu_line is None:
            self.menu_line = QFrame(menu)
            self.menu_line.setObjectName("menuDropLine")
            self.menu_line.setAttribute(Qt.WA_TransparentForMouseEvents)
        styled(self.menu_line, "QFrame#menuDropLine { background: #1f6fd1; border-radius: 1px; }")
        name = self.menu_drag[1] if self.menu_drag else None
        tl = self.dialog.layout_
        entry = tl.entry_of(name) or []
        geos = [menu.actionGeometry(a) for a, n in zip(menu.actions(), entry) if n != name]
        if not geos:
            return
        y = geos[index].top() if index < len(geos) else geos[-1].bottom() + 1
        self.menu_line.setGeometry(4, max(0, y - 1), menu.width() - 8, 3)
        self.menu_line.raise_()
        self.menu_line.show()


def on_arrow(button, pos):
    """Is pos (in the button) on a ▾ button's arrow, the part that opens its menu?"""
    if not isinstance(button, QToolButton) or button.menu() is None or \
            button.popupMode() != QToolButton.MenuButtonPopup:
        return False
    from PySide6.QtWidgets import QStyle, QStyleOptionToolButton
    opt = QStyleOptionToolButton()
    button.initStyleOption(opt)
    r = button.style().subControlRect(QStyle.CC_ToolButton, opt, QStyle.SC_ToolButtonMenu, button)
    return r.contains(pos)


# ---------------------------------------------------------------------- the window
class _DividerChip(QLabel):
    """A divider to drag onto the toolbar (#122): it goes where the line shows when let go."""

    def __init__(self):
        super().__init__()
        self.setObjectName("dividerChip")
        self.setText(tr("Drag a new divider onto the toolbar"))
        self.setToolTip(tr("Drag onto the toolbar: a new divider goes where the line shows"))
        self.setCursor(Qt.OpenHandCursor)
        self.start = None

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.start = e.position().toPoint()

    def mouseMoveEvent(self, e):
        if self.start is None or (e.position().toPoint() - self.start).manhattanLength() < \
                QApplication.startDragDistance():
            return
        self.start = None
        drag = QDrag(self)
        data = QMimeData()
        data.setData(DIVIDER_MIME, b"1")
        drag.setMimeData(data)
        drag.setPixmap(icon("tb_divider").pixmap(24, 24))
        drag.exec(Qt.CopyAction)

    def mouseReleaseEvent(self, e):
        self.start = None


class _Tree(QTreeWidget):
    """The window's list: tells the window when a row has been dropped in it."""
    dropped = Signal()

    def dropEvent(self, e):
        super().dropEvent(e)
        self.dropped.emit()


def _button(text, icon_name, tip, slot, shortcut=None):
    b = QToolButton()
    b.setText(text)
    b.setProperty("icon_name", icon_name)              # (View ▸ Icons ▸ Reload icons refreshes it, as the toolbars)
    b.setIcon(icon(icon_name))
    b.setIconSize(QSize(18, 18))
    b.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
    b.setToolTip(tip + (f" ({shortcut})" if shortcut else ""))
    if shortcut:
        b.setShortcut(shortcut)
    b.clicked.connect(slot)
    return b


class CustomizeToolbarDialog(QDialog):
    """Customize toolbar: the toolbar's entries as a list from its left end to its right end, a ▾'s tools under it.
    Changes show on the toolbar at once and are saved."""

    def __init__(self, win, name):
        super().__init__(win)
        self.win = win
        self.layout_ = None
        self._filling = False
        self.setWindowTitle(tr("Customize toolbar"))
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.resize(470, 660)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        top.addWidget(QLabel(tr("Toolbar:")))
        self.which = QComboBox()
        for k, n in TOOLBARS:
            self.which.addItem(tr(n), k)
        self.which.currentIndexChanged.connect(lambda _i: self.set_toolbar(self.which.currentData()))
        top.addWidget(self.which, 1)
        lay.addLayout(top)
        hint = QLabel(tr("Drag tools and dividers along the toolbar: a line shows where one will go when you let go. "
                      "Let go over the middle of another tool to share its ▾, or over this window to take it off. "
                      "Open a ▾ with its arrow to drag its tools up or down. In the list (its top is the toolbar's "
                      "left end), drag rows to move them, a tool onto another to share a ▾ or out of one to give it "
                      "its own button, and untick what you don't want on the toolbar. While this window is open, "
                      "clicking a tool picks it here instead of starting it."))
        hint.setWordWrap(True)
        lay.addWidget(hint)
        self.tree = _Tree()
        self.tree.setHeaderHidden(True)
        self.tree.setIconSize(QSize(22, 22))
        self.tree.setDragDropMode(QAbstractItemView.InternalMove)
        self.tree.setDefaultDropAction(Qt.MoveAction)
        self.tree.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tree.setAccessibleName(tr("Toolbar entries, left to right; a ▾'s tools under it"))
        self.tree.dropped.connect(self._from_tree)
        self.tree.itemChanged.connect(lambda _it, _c: self._from_tree())
        self.tree.currentItemChanged.connect(lambda *_a: self._buttons_state())
        lay.addWidget(self.tree, 1)
        self.note = QLabel("")
        self.note.setWordWrap(True)
        styled(self.note, "QLabel { background: #fff4dc; color: #1f2328; border-radius: 4px; padding: 4px 6px; }")
        self.note.hide()
        lay.addWidget(self.note)
        self.drop = QLabel(tr("Drop a tool here to take it off the toolbar"))
        self.drop.setAlignment(Qt.AlignCenter)
        self.drop.setObjectName("toolbarDropZone")
        self.drop_hint(False)
        lay.addWidget(self.drop)
        row = QHBoxLayout()                             # new dividers (#122): dragged onto the toolbar, or added
        self.chip = _DividerChip()
        styled(self.chip, "QLabel#dividerChip { border: 1px solid #d5d9de; border-radius: 4px; padding: 5px 8px; "
                          "background: #f5f6f8; color: #3b4250; }")
        row.addWidget(self.chip, 1)
        self.b_divider = _button("Add divider", "tb_divider", "A new divider after the row picked (or before the "
                                 "space that keeps the last tools at the right end)", self._add_divider, "Alt+D")
        row.addWidget(self.b_divider)
        lay.addLayout(row)
        row = QHBoxLayout()
        self.b_up = _button("Up", "tb_move_up", "Up the list: left on the toolbar, or earlier in its ▾ (the first "
                            "is the one it shows)", lambda: self._step(-1), "Alt+Up")
        self.b_down = _button("Down", "tb_move_down", "Down the list: right on the toolbar, or later in its ▾",
                              lambda: self._step(1), "Alt+Down")
        self.b_in = _button("Into ▾ above", "tb_group", "Put it in the ▾ of the tool above it", self._into_above,
                            "Alt+Right")
        self.b_out = _button("Out of ▾", "tb_ungroup", "Give a tool in a ▾ a button of its own", self._out_of_group,
                             "Alt+Left")
        for b in (self.b_up, self.b_down, self.b_in, self.b_out):
            row.addWidget(b)
        lay.addLayout(row)
        row = QHBoxLayout()
        self.b_reset = _button("Reset to default", "tb_reset", "Put this toolbar back as it came", self.reset)
        row.addWidget(self.b_reset)
        row.addStretch(1)
        close = QPushButton(tr("Close"))
        close.setAutoDefault(False)
        close.clicked.connect(self.close)
        row.addWidget(close)
        lay.addLayout(row)
        self.drag = _DragAlong(self)
        self.set_toolbar(name)

    # ------------------------------------------------------------------ which toolbar
    def set_toolbar(self, name):
        self._watch(False)
        self.layout_ = self.win.toolbar_layouts[name]
        if self.which.currentData() != name:
            self.which.blockSignals(True)
            self.which.setCurrentIndex([k for k, _n in TOOLBARS].index(name))
            self.which.blockSignals(False)
        self._watch(True)
        self.fill()

    def _watch(self, on):
        """Let the toolbar's buttons be dragged, and the toolbar take rows from the list (or stop)."""
        tl = self.layout_
        if tl is None:
            return
        for w in list(tl._made.values()) + list(tl.fixed_widgets.values()):
            if w is None:
                continue
            if isinstance(w, QFrame) and w.objectName() == "sep":
                # (dividers are dragged too, #122: wider, in the accent colour, while customizing)
                w.setProperty("customizing", bool(on))
                w.style().unpolish(w)
                w.style().polish(w)
            menu = w.menu() if isinstance(w, QToolButton) and w.popupMode() == QToolButton.MenuButtonPopup else None
            if on:
                w.installEventFilter(self.drag)
                w.setCursor(Qt.OpenHandCursor)
                if menu is not None:
                    menu.installEventFilter(self.drag)
            else:
                w.removeEventFilter(self.drag)
                w.unsetCursor()
                if menu is not None:
                    menu.removeEventFilter(self.drag)
        tl.lay.invalidate()                             # (the dividers' new width: laid out again)
        tl.inner.updateGeometry()
        tl.inner.setAcceptDrops(on)
        if on:
            tl.inner.installEventFilter(self.drag)
        else:
            tl.inner.removeEventFilter(self.drag)

    # ------------------------------------------------------------------ the list
    def fill(self):
        tl = self.layout_
        self._filling = True
        cur = self.current()
        self.tree.clear()
        for e in tl.entries:
            k = _key(e)
            it = QTreeWidgetItem([tl.label(k)])
            ic = tl.icon(k)
            if ic is not None:
                it.setIcon(0, ic)
            flags = Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsDragEnabled
            why = tl.fixed(k)
            if why:
                it.setToolTip(0, tr("Can't be taken off: {why}").format(why=tr(why)))
            else:
                flags |= Qt.ItemIsUserCheckable
            if isinstance(e, list):
                if all(tl.tools[n]["groupable"] for n in e):
                    flags |= Qt.ItemIsDropEnabled               # (drop a tool on it: they share a ▾)
                else:
                    it.setToolTip(0, tr("Stays on a button of its own"))
                if len(e) > 1:
                    it.setData(0, ROLE, ("group", k))
                    it.setToolTip(0, tr("A ▾ button: {tools}").format(tools=", ".join(tl.tool_label(n) for n in e)))
                    for n in e:
                        c = QTreeWidgetItem([tl.tool_label(n)])
                        c.setIcon(0, tl.tool_icon(n))
                        c.setData(0, ROLE, ("tool", n))
                        c.setFlags(Qt.ItemIsEnabled | Qt.ItemIsSelectable | Qt.ItemIsDragEnabled)
                        it.addChild(c)
                else:
                    it.setData(0, ROLE, ("tool", e[0]))
            else:
                it.setData(0, ROLE, ("item", k))
            it.setFlags(flags)
            if not why:
                it.setCheckState(0, Qt.Unchecked if k in tl.hidden else Qt.Checked)
            self.tree.addTopLevelItem(it)
            it.setExpanded(True)
        self._filling = False
        self.b_reset.setEnabled(not tl.is_default())
        if cur is not None:
            self.select(cur)
        self._buttons_state()

    def keys(self):
        """The entries' keys, as the list has them."""
        return [self._row_key(self.tree.topLevelItem(i)) for i in range(self.tree.topLevelItemCount())]

    def current(self):
        """The row picked: an entry's key, or ("tool", name) for a tool in a ▾."""
        it = self.tree.currentItem()
        if it is None:
            return None
        if it.parent() is not None:
            return ("tool", it.data(0, ROLE)[1])
        return self._row_key(it)

    @staticmethod
    def _row_key(it):
        return it.data(0, ROLE)[1]

    def select(self, key):
        """Pick an entry's row, or a tool's row in its ▾ (key ("tool", name))."""
        tool = key[1] if isinstance(key, tuple) else None
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            if tool is None and self._row_key(top) == key:
                self.tree.setCurrentItem(top)
                return
            if tool is not None:
                if top.childCount() == 0 and top.data(0, ROLE) == ("tool", tool):
                    self.tree.setCurrentItem(top)
                    return
                for j in range(top.childCount()):
                    if top.child(j).data(0, ROLE) == ("tool", tool):
                        self.tree.setCurrentItem(top.child(j))
                        return

    def _from_tree(self):
        """Read the list back after a drop or a tick: rows in order; a ▾ is a row with tools under it; what was
        dropped inside something it can't go in comes out after it."""
        if self._filling:
            return
        tl = self.layout_
        entries, hidden = [], set()

        def under(item, tools, others):
            for j in range(item.childCount()):
                c = item.child(j)
                kind, val = c.data(0, ROLE)
                if kind == "tool":
                    tools.append(val)
                elif kind == "item":
                    others.append(val)
                under(c, tools, others)

        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            kind, val = top.data(0, ROLE)
            off = bool(top.flags() & Qt.ItemIsUserCheckable) and top.checkState(0) == Qt.Unchecked
            tools, others = ([val] if kind == "tool" else []), []
            under(top, tools, others)
            if kind == "item":
                entries.append(val)
                if off:
                    hidden.add(val)
                entries += [[n] for n in tools]
            elif tools:
                entries.append(tools)
                if off:
                    hidden.add(tools[0])
            entries += others
        asked = [list(e) for e in entries if isinstance(e, list)]
        tl.apply(entries, hidden)
        kept = [e for e in tl.entries if isinstance(e, list)]
        self.say("Sketch tools and commands can't share a ▾, and a few buttons stay on their own: those went onto "
                 "buttons of their own." if any(e not in kept for e in asked) else "")
        self._saved()
        sel = self.current()
        QTimer.singleShot(0, lambda: self._refill(sel))      # (not while the list is still handling the drop)

    def _refill(self, sel=None):
        if self.layout_ is None:
            return
        self.fill()
        if sel is not None:
            self.select(sel)
        self._watch(True)

    def say(self, text):
        self.note.setText(text)
        self.note.setVisible(bool(text))

    def _buttons_state(self):
        tl = self.layout_
        it = self.tree.currentItem()
        child = it is not None and it.parent() is not None
        self.b_out.setEnabled(child)
        ok_in = False
        if it is not None and not child:
            i = self.tree.indexOfTopLevelItem(it)
            ok_in = i > 0 and tl.can_join(self._row_key(it), self._row_key(self.tree.topLevelItem(i - 1)))
        self.b_in.setEnabled(ok_in)
        self.b_up.setEnabled(it is not None)
        self.b_down.setEnabled(it is not None)

    # ------------------------------------------------------------------ the buttons, and what the mouse does
    def _step(self, d):
        cur = self.current()
        if cur is None:
            return
        tl = self.layout_
        if isinstance(cur, tuple):                       # a tool in a ▾: earlier or later in it
            if tl.move_in_group(cur[1], d):
                self._done(cur)
            return
        i = tl.keys().index(cur)
        if 0 <= i + d < len(tl.entries):
            tl.move(cur, i + d)
            self._done(cur)

    def _into_above(self):
        cur = self.current()
        if not isinstance(cur, str):
            return
        keys = self.layout_.keys()
        i = keys.index(cur)
        if i > 0:
            self.join(cur, keys[i - 1])

    def _out_of_group(self):
        cur = self.current()
        if isinstance(cur, tuple) and self.layout_.split(cur[1]):
            self._done(cur[1])

    def join(self, key, target):
        """Put entry `key`'s tools in the ▾ of entry `target`."""
        if self.layout_.join(key, target):
            self.say("")
            self._done(target)
            return True
        self.say("Those can't share a ▾: sketch tools and commands don't mix, and a few buttons stay on their own.")
        return False

    def reorder_in_group(self, name, index):
        """A tool moved within its ▾ (index among the others; 0: first, the one the button shows)."""
        if self.layout_.reorder_group(name, index):
            self._done(("tool", name))

    def take_off(self, key):
        """Take an entry off the toolbar (it stays in the list, unticked; a divider added here goes)."""
        tl = self.layout_
        if tl.fixed(key) or key not in tl.keys():
            self.say(f"{tl.label(key)} can't be taken off the toolbar.")
            return False
        if tl.remove(key):
            self._done()
            return True
        tl.apply(hidden=tl.hidden | {key})
        self._done(key)
        return True

    def add_divider(self, before=None):
        """A new divider before the entry `before` (None: at the end)."""
        key = self.layout_.add_divider(before)
        self._done(key)
        return key

    def _add_divider(self):
        """Add divider: after the row picked (a tool in a ▾: after its ▾), or before the space."""
        tl = self.layout_
        cur = self.current()
        if isinstance(cur, tuple):
            e = tl.entry_of(cur[1])
            cur = e[0] if e else None
        keys = tl.keys()
        if cur in keys:
            i = keys.index(cur) + 1
            before = keys[i] if i < len(keys) else None
        else:
            before = SPACE if SPACE in keys else None
        return self.add_divider(before)

    def drop_from_list(self, kind, val, x):
        """A row of the list dropped on the toolbar at x: its entry goes there (and on, if it was off); a tool in a
        ▾ gets a button of its own there."""
        tl = self.layout_
        before = self._entry_at(x, {val})               # (where it goes, as the toolbar is now)
        if kind == "tool" and tl.entry(val) is None and not tl.split(val):
            return
        if val not in tl.keys():
            return
        tl.apply(hidden=tl.hidden - {val})
        self._put_before(val, before)
        self._done(val)

    def drag_to(self, key, x):
        """An entry dragged along the toolbar to `x` (in the toolbar's coordinates): it goes between the shown
        entries the mouse is between."""
        if self._put_before(key, self._entry_at(x, {key})):
            self._done(key)

    def _entry_at(self, x, leave_out=()):
        """The entry something let go of at x goes before (None: the end), by the middles of the entries shown. The
        space counts as being in the middle of the gap it makes."""
        tl = self.layout_
        rest = [k for k in tl.keys() if k not in leave_out]
        shown = {k: tl.in_use[k].geometry() for k in rest if tl.in_use.get(k) is not None and
                 tl.in_use[k].isVisible()}
        at = {k: g.center().x() for k, g in shown.items()}
        if SPACE in rest:
            i = rest.index(SPACE)
            left = [shown[k].right() for k in rest[:i] if k in shown]
            right = [shown[k].left() for k in rest[i + 1:] if k in shown]
            at[SPACE] = ((left[-1] if left else 0) + (right[0] if right else tl.inner.width())) / 2
        return next((k for k in rest if k in at and x < at[k]), None)

    def _put_before(self, key, before):
        """Move an entry to just before another (None: to the end). False if it is there already."""
        tl = self.layout_
        rest = [k for k in tl.keys() if k != key]
        index = rest.index(before) if before in rest else len(rest)
        if rest[:index] + [key] + rest[index:] == tl.keys():
            return False
        tl.move(key, index)
        return True

    def _done(self, sel=None):
        self._saved()
        self.fill()
        if sel is not None:
            self.select(sel)
        self._watch(True)                               # (buttons made since can be dragged too)

    def _saved(self):
        self.layout_.save(self.win.settings)
        self.b_reset.setEnabled(not self.layout_.is_default())

    def reset(self):
        self.layout_.reset(self.win.settings)
        self.say("")
        self._done()

    def drop_hint(self, on):
        """Light up the drop zone while a tool dragged off the toolbar is over the window."""
        styled(self.drop, "QLabel#toolbarDropZone { border: 2px dashed %s; border-radius: 6px; padding: 10px; "
                          "color: %s; background: %s; }" % (("#1f6fd1", "#1f6fd1", "#e3eefb") if on else
                                                            ("#d5d9de", "#6a737d", "transparent")))

    def closeEvent(self, e):
        self.drag._mark(None)
        self.drag._show_line(False)
        self._watch(False)
        if getattr(self.win, "_toolbar_dialog", None) is self:
            self.win._toolbar_dialog = None          # (it is deleted once closed)
        super().closeEvent(e)
