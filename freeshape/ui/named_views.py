"""Named views: saved in the file (exactly as they were), or shared by every file on this computer (the direction you
look from; going to one fits the model). Drawings can use both."""
from __future__ import annotations

import json

import numpy as np
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QInputDialog, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout

KEY = "shared_views"


def _rotation(v):
    """A view's 3 × 3 rotation (rows: right, up, towards the viewer), or None if it isn't a proper one."""
    try:
        R = np.asarray(v["R"], float)
    except (KeyError, TypeError, ValueError):
        return None
    if R.shape != (3, 3) or not np.all(np.isfinite(R)) or not np.allclose(R @ R.T, np.eye(3), atol=1e-4):
        return None
    return R


def shared(settings) -> dict:
    """name -> {"R", "perspective"} of the views every file has."""
    try:
        d = json.loads(str(settings.value(KEY, "{}")))
    except ValueError:
        return {}
    return {str(n): v for n, v in d.items() if _rotation(v) is not None} if isinstance(d, dict) else {}


def set_shared(settings, views):
    settings.setValue(KEY, json.dumps(views))


def directions(views) -> dict:
    """name -> (direction towards the viewer, up): how a drawing looks from these views."""
    out = {}
    for name, v in (views or {}).items():
        R = _rotation(v)
        if R is not None:
            out[name] = (tuple(float(x) for x in R[2]), tuple(float(x) for x in R[1]))
    return out


def for_drawing(doc_views, settings) -> dict:
    """label -> (direction, up) of everything a drawing can look from besides the standard views."""
    out = dict(directions(doc_views))
    for name, d in directions(shared(settings)).items():
        out[name if name not in out else f"{name} (all files)"] = d
    return out


class NamedViewsDialog(QDialog):
    def __init__(self, main):
        super().__init__(main)
        self.main, self.doc, self.vp = main, main.doc, main.viewport
        self.setWindowTitle("Named views")
        lay = QVBoxLayout(self)
        self.list = QListWidget()
        self.list.setToolTip("Double-click a view to go to it")
        lay.addWidget(self.list)
        row = QHBoxLayout()
        self.buttons = {}
        for text, fn in (("Save current view…", self.add), ("Go to", self.go), ("Use in all files", self.share),
                         ("Delete", self.delete), ("Close", self.accept)):
            b = self.buttons[text] = QPushButton(text)
            b.setAutoDefault(False)
            b.clicked.connect(lambda _=False, f=fn: f())
            row.addWidget(b)
        self.buttons["Use in all files"].setToolTip("Every file on this computer gets this view's direction; going "
                                                    "to it fits the model")
        lay.addLayout(row)
        self.list.itemDoubleClicked.connect(lambda _it: self.go())
        self.list.currentItemChanged.connect(lambda *_a: self._sync())
        self.resize(520, 300)
        self.fill()

    def fill(self, select=None):
        self.list.clear()
        rows = [("file", n) for n in self.doc.named_views] + [("shared", n) for n in shared(self.main.settings)]
        for scope, name in rows:
            it = QListWidgetItem(name if scope == "file" else f"{name}  (all files)")
            it.setData(Qt.UserRole, (scope, name))
            self.list.addItem(it)
            if select == (scope, name):
                self.list.setCurrentItem(it)
        self._sync()

    def current(self):
        it = self.list.currentItem()
        return tuple(it.data(Qt.UserRole)) if it is not None else (None, None)

    def _sync(self):
        scope, _name = self.current()
        self.buttons["Go to"].setEnabled(scope is not None)
        self.buttons["Delete"].setEnabled(scope is not None)
        self.buttons["Use in all files"].setEnabled(scope == "file")

    def add(self):
        name, ok = QInputDialog.getText(self, "Named views", "Name for the current view:",
                                        text=f"View {len(self.doc.named_views) + 1}")
        name = name.strip()
        if not ok or not name:
            return
        t, R, sc = self.vp.cam.state()
        self.doc.named_views[name] = {"target": [float(x) for x in t], "R": [[float(x) for x in r] for r in R],
                                      "scale": float(sc), "perspective": bool(self.vp.cam.perspective)}
        self.doc.dirty = True
        self.fill(("file", name))

    def go(self):
        scope, name = self.current()
        if scope == "file":
            v = self.doc.named_views[name]
            state = (np.array(v["target"], float), np.array(v["R"], float), float(v["scale"]))
        elif scope == "shared":
            v = shared(self.main.settings)[name]
            R = _rotation(v)
            lo, hi = self.vp.model_bounds()
            fitted = self.vp.cam.fit_target(lo, hi, R) if np.all(np.isfinite([lo, hi])) else \
                (self.vp.cam.target, self.vp.cam.scale)
            state = (np.array(fitted[0], float), R, float(fitted[1]))
        else:
            return
        self.main.set_display("perspective", bool(v.get("perspective", False)))
        self.vp.animate_to(state)

    def share(self):
        scope, name = self.current()
        if scope != "file":
            return
        v, views = self.doc.named_views[name], shared(self.main.settings)
        new, k = name, 2
        while new in views:                              # never over another file's view of the same name
            new, k = f"{name} ({k})", k + 1
        views[new] = {"R": v["R"], "perspective": bool(v.get("perspective", False))}
        set_shared(self.main.settings, views)
        self.fill(("shared", new))

    def delete(self):
        scope, name = self.current()
        if scope == "file":
            del self.doc.named_views[name]
            self.doc.dirty = True
        elif scope == "shared":
            views = shared(self.main.settings)
            views.pop(name, None)
            set_shared(self.main.settings, views)
        self.fill()
