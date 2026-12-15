"""The Profile library window (Frame ▾ → Profile library): the families the Frame tool offers and their size tables,
to look through and to change.

A family is a parametric sketch with a table of sizes — a column for each of the sketch's variables — or a set of
outlines saved from sketches. A new family starts as a copy of one here (Duplicate), or comes from a sketch of
your own (the Frame dialog's Save to library). Every family can be edited. A built-in one that you change, and
any family you add, goes to your own library file (profile_library.user_path()) when you Save; a built-in family
left as it is stays out of the file, so it follows FreeShape. Families and size tables come in from, and go out
to, library files (JSON) and spreadsheets (CSV)."""
from __future__ import annotations

import json
import os

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QGuiApplication, QKeySequence, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (QAbstractItemView, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from .. import frames as FR
from .. import profile_library as PL
from . import theme


def _text(v):
    return str(int(v)) if float(v).is_integer() else repr(float(v))


def working(fam):
    """A family as the window edits it: its texts as typed, its size table as rows of cells ([name, a cell for
    each of its `dims`]; a family of outlines has one, not shown: the size's outline as JSON), and `more`: what a
    sketch family has besides (its sketch and what goes with it), which the window leaves as it is — but for the
    limits, which are edited as text (`limits`: a line each, as profile_library.limit_text() writes one)."""
    cell = json.dumps if fam["shape"] == PL.CONTOUR else _text
    return dict(id=fam["id"], label=fam["label"], short=fam["short"], shape=fam["shape"], standard=fam["standard"],
                default=fam["default"], builtin=fam["id"] in PL.builtin(), dims=list(fam["dims"]),
                more={k: fam[k] for k in PL.EXTRAS if k in fam and k != "limits"},
                limits="\n".join(PL.limit_text(lim) for lim in fam.get("limits") or ()),
                rows=[[name] + [cell(v[c]) for c in fam["dims"]] for name, v in fam["sizes"].items()])


def row_dims(w, row):
    """{name: value} of one row of a working copy's table. LibraryError if the row isn't a size yet."""
    if w["shape"] == PL.CONTOUR:
        try:
            return {"faces": PL.read_contour(json.loads(row[1]))}
        except ValueError:
            raise PL.LibraryError("its outline can't be read") from None
    return dict(zip(w["dims"], PL.read_size_table(w["dims"], [row], comma=True)[0][1:]))


def limits(w):
    """The limits typed for a working copy. LibraryError if a line isn't one."""
    return [PL.read_limit(line, w["dims"]) for line in w["limits"].splitlines() if line.strip()]


def family(w):
    """The family a working copy stands for. LibraryError (saying what is wrong) if it can't be one yet."""
    fid = w["id"].strip()
    more = dict(w["more"])
    try:
        if w["shape"] == PL.SKETCH:
            more["limits"] = limits(w)
        if w["shape"] == PL.CONTOUR:
            if not all(row[0] for row in w["rows"]):
                raise PL.LibraryError("A size needs a name")
            sizes = [[row[0], row_dims(w, row)["faces"]] for row in w["rows"]]
        else:
            sizes = PL.read_size_table(w["dims"], w["rows"], comma=True)
    except PL.LibraryError as e:
        raise PL.LibraryError(f"{w['label'].strip() or fid}: {e}") from None
    return PL.read_family(dict(id=fid, label=w["label"].strip(), short=w["short"].strip(), shape=w["shape"],
                               standard=w["standard"].strip(), default=w["default"], dims=w["dims"], sizes=sizes,
                               **more))


def unbuilt(fam) -> str:
    """Why a size of the family can't be made into a section ("" if every one can): what the Frame tool would say
    of it. (A section already made is remembered, so only what changed is made again.)"""
    for name in fam["sizes"]:
        try:
            FR.entry_faces(PL.family_entry(fam, name))
        except Exception as e:
            return f"{fam['label']}: {name}: {e}"
    return ""


class SizeTable(QTableWidget):
    """A family's size table. Ctrl+V pastes cells copied from a spreadsheet (more rows are added as needed), Ctrl+C
    copies the selected ones, Delete empties them."""
    edited = Signal()

    def __init__(self):
        super().__init__(0, 0)
        self.fixed = False                                 # whether rows can only be renamed and removed
        self.verticalHeader().setVisible(False)
        self.setSelectionBehavior(QAbstractItemView.SelectItems)
        self.itemChanged.connect(lambda _i: self.edited.emit())

    def rows(self):
        return [[(self.item(r, c).text() if self.item(r, c) else "").strip() for c in range(self.columnCount())]
                for r in range(self.rowCount())]

    def fill(self, rows):
        self.blockSignals(True)
        try:
            self.setRowCount(len(rows))
            for r, row in enumerate(rows):
                for c in range(self.columnCount()):
                    self.setItem(r, c, QTableWidgetItem(row[c] if c < len(row) else ""))
        finally:
            self.blockSignals(False)

    def selection_text(self):
        cells = sorted((i.row(), i.column()) for i in self.selectedIndexes())
        lines = {}
        for r, c in cells:
            lines.setdefault(r, []).append(self.item(r, c).text() if self.item(r, c) else "")
        return "\n".join("\t".join(line) for line in lines.values())

    def paste(self, text):
        """Put a block of cells (lines of tab separated text) at the current cell, or after the last row."""
        block = [line.split("\t") for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]
        while block and not any(c.strip() for c in block[-1]):
            block.pop()
        if not block:
            return
        r0, c0 = (self.currentRow(), self.currentColumn()) if self.currentRow() >= 0 else (self.rowCount(), 0)
        rows = self.rows()
        shown = len([c for c in range(self.columnCount()) if not self.isColumnHidden(c)])
        if self.fixed:                                     # (sizes that can't be typed: nothing past the last row)
            block = block[:max(0, len(rows) - r0)]
        rows += [[""] * self.columnCount() for _ in range(r0 + len(block) - len(rows))]
        for dr, line in enumerate(block):
            for dc, cell in enumerate(line[:max(0, shown - c0)]):
                rows[r0 + dr][c0 + dc] = cell.strip()
        self.fill(rows)
        self.edited.emit()

    def clear_selected(self):
        self.blockSignals(True)
        for i in self.selectedIndexes():
            if self.item(i.row(), i.column()) is not None:
                self.item(i.row(), i.column()).setText("")
        self.blockSignals(False)
        self.edited.emit()

    def keyPressEvent(self, e):
        if e.matches(QKeySequence.Paste):
            self.paste(QGuiApplication.clipboard().text())
        elif e.matches(QKeySequence.Copy):
            QGuiApplication.clipboard().setText(self.selection_text())
        elif e.key() in (Qt.Key_Delete, Qt.Key_Backspace) and self.state() != QAbstractItemView.EditingState:
            self.clear_selected()
        else:
            super().keyPressEvent(e)


class SectionPicture(QWidget):
    """The section of the size being looked at, drawn to fit; or why it can't be made."""
    MARGIN = 14

    def __init__(self):
        super().__init__()
        self.loops, self.message = [], ""
        self.setFixedSize(150, 150)

    def show_section(self, entry):
        """entry: the size as a library entry ({shape, dims, …}), or None when the row isn't a size yet."""
        self.loops, self.message = [], ""
        if entry is not None:
            try:
                self.loops = FR.section_loops(entry)
            except Exception as e:                         # (the engine's own words: "The wall thickness must …")
                self.message = str(e)
        self.setToolTip(self.message)
        self.update()

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(theme.BORDER), 1))
        p.setBrush(QColor(theme.PANEL_ALT))
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 4, 4)
        if not self.loops:
            p.setPen(QColor(theme.ERROR if self.message else theme.TEXT_MUTED))
            p.drawText(self.rect().adjusted(8, 8, -8, -8), Qt.AlignCenter | Qt.TextWordWrap,
                       self.message or "No size to show")
            return
        pts = np.vstack(self.loops)
        lo, hi = pts.min(axis=0), pts.max(axis=0)
        span = np.maximum(hi - lo, 1e-9)
        k = min((self.width() - 2 * self.MARGIN) / span[0], (self.height() - 2 * self.MARGIN) / span[1])
        mid, cx, cy = (lo + hi) / 2, self.width() / 2, self.height() / 2
        path = QPainterPath()
        path.setFillRule(Qt.OddEvenFill)
        for loop in self.loops:
            path.moveTo(QPointF(cx + (loop[0][0] - mid[0]) * k, cy - (loop[0][1] - mid[1]) * k))
            for q in loop[1:]:
                path.lineTo(QPointF(cx + (q[0] - mid[0]) * k, cy - (q[1] - mid[1]) * k))
            path.closeSubpath()
        fill = QColor(theme.ACCENT)
        fill.setAlpha(70)
        p.setPen(QPen(QColor(theme.ACCENT), 1.4))
        p.setBrush(fill)
        p.drawPath(path)


class ProfileLibrary(QDialog):
    """The Profile library window. It stays open while you work; nothing is written until Save."""

    def __init__(self, main):
        super().__init__(main, Qt.Tool)
        self.main = main
        self.setWindowTitle("Profile library")
        self.resize(900, 620)
        self._filling = False
        self._said = ""                                    # what the last action has to say (shown until the next)
        self.fams = []                                     # the working copies, in the order of the list
        lay = QVBoxLayout(self)
        body = QHBoxLayout()
        lay.addLayout(body, 1)

        left = QVBoxLayout()
        self.list = QListWidget()
        self.list.setMinimumWidth(230)
        self.list.currentRowChanged.connect(lambda _r: self._show())
        left.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.b_copy = QPushButton("Duplicate")
        self.b_copy.setToolTip("A family of your own that starts as a copy of this one: the same sketch, with a "
                               "size table of its own.\nA family of another shape comes from a sketch: draw it, "
                               "use it as a Frame's profile and Save to library there.")
        self.b_copy.clicked.connect(lambda: self.duplicate())
        row.addWidget(self.b_copy)
        self.b_delete = QPushButton("Delete")
        self.b_delete.clicked.connect(lambda: self.delete())
        row.addWidget(self.b_delete)
        left.addLayout(row)
        body.addLayout(left)

        right = QVBoxLayout()
        top = QHBoxLayout()
        form = QFormLayout()
        self.e_label, self.e_short, self.e_standard, self.e_id = QLineEdit(), QLineEdit(), QLineEdit(), QLineEdit()
        self.e_label.setToolTip("The family's name in the Frame tool's Type list")
        self.e_short.setToolTip("What a frame part's name starts with: \"SHS\" gives \"SHS 40x40x3 - 500 mm\"")
        self.e_standard.setToolTip("The standard the sizes are from; the cut list's Standard column")
        self.e_id.setToolTip("What frames and scripts know the family by. Frames made with another id keep the "
                             "sizes they were made with.")
        self.l_shape = QLabel("")
        self.c_default = QComboBox()
        self.c_default.setToolTip("The size a new frame of this family starts with")
        form.addRow("Name", self.e_label)
        form.addRow("In part names", self.e_short)
        form.addRow("Standard", self.e_standard)
        form.addRow("Id", self.e_id)
        form.addRow("Kind", self.l_shape)
        form.addRow("Default size", self.c_default)
        for e in (self.e_label, self.e_short, self.e_standard, self.e_id):
            e.textEdited.connect(lambda _t: self._edited())
        self.c_default.activated.connect(lambda _i: self._edited(default=True))
        top.addLayout(form, 1)
        self.picture = SectionPicture()
        top.addWidget(self.picture)
        right.addLayout(top)
        self.table = SizeTable()
        self.table.setToolTip("A size to a row: its name and the sketch's variables (lengths in mm). Paste rows "
                              "copied from a spreadsheet with Ctrl+V.")
        self.table.edited.connect(self._edited)
        self.table.currentCellChanged.connect(lambda *_a: self._picture())
        right.addWidget(self.table, 1)
        self.legend = QLabel("")
        self.legend.setWordWrap(True)
        self.legend.setStyleSheet(f"color:{theme.TEXT_MUTED};")
        right.addWidget(self.legend)
        self.l_limits = QLabel("Limits the sizes must keep")
        right.addWidget(self.l_limits)
        self.e_limits = QPlainTextEdit()
        self.e_limits.setFixedHeight(64)
        self.e_limits.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.e_limits.setToolTip("A limit to a line: two expressions of the sketch's variables with < or > between "
                                 "them and, after a colon, what to say of a size that doesn't keep it.\n"
                                 "    #t < #w / 2 : The wall must be less than half the width\n"
                                 "A size that breaks a limit isn't saved, and a custom size in the Frame dialog "
                                 "is refused with the same words.")
        self.e_limits.textChanged.connect(lambda: self._edited())
        right.addWidget(self.e_limits)
        row = QHBoxLayout()
        self.b_add = QPushButton("Add size")
        self.b_add.clicked.connect(lambda: self.add_size())
        row.addWidget(self.b_add)
        self.b_remove = QPushButton("Remove size")
        self.b_remove.setToolTip("Take out the rows selected")
        self.b_remove.clicked.connect(lambda: self.remove_sizes())
        row.addWidget(self.b_remove)
        row.addStretch(1)
        right.addLayout(row)
        body.addLayout(right, 1)

        self.note = QLabel("")
        self.note.setWordWrap(True)
        lay.addWidget(self.note)
        row = QHBoxLayout()
        self.b_import = QPushButton("Import")
        menu = QMenu(self.b_import)
        menu.addAction("Families from a library file (JSON)…", lambda: self.import_library())
        menu.addAction("This family's sizes from a spreadsheet (CSV)…", lambda: self.import_sizes())
        self.b_import.setMenu(menu)
        row.addWidget(self.b_import)
        self.b_export = QPushButton("Export")
        menu = QMenu(self.b_export)
        menu.addAction("This family's sizes for a spreadsheet (CSV)…", lambda: self.export_sizes())
        menu.addAction("This family as a library file (JSON)…", lambda: self.export_family())
        menu.addAction("Your library as a library file (JSON)…", lambda: self.export_library())
        self.b_export.setMenu(menu)
        row.addWidget(self.b_export)
        row.addStretch(1)
        self.b_save = QPushButton("Save")
        self.b_save.setToolTip("Write your library; the Frame tool offers it straight away")
        self.b_save.clicked.connect(lambda: self.save())
        row.addWidget(self.b_save)
        close = QPushButton("Close")
        close.clicked.connect(self.close)
        row.addWidget(close)
        lay.addLayout(row)
        self.reload()

    # ---- the working copies
    def reload(self):
        """Start again from the library as it is on disk."""
        self.fams = [working(f) for f in PL.families().values()]
        self._fill_list(0)

    def current(self):
        r = self.list.currentRow()
        return self.fams[r] if 0 <= r < len(self.fams) else None

    def changed(self, w):
        """Whether a built-in family's working copy differs from the built-in one."""
        try:
            return family(w) != PL.builtin().get(w["id"])
        except PL.LibraryError:
            return True

    def own(self):
        """The families Save would write: the ones you added, and the built-in ones you changed. LibraryError if
        one of the working copies can't be a family yet, or has a size that can't be made into a section."""
        out = {}
        for w in self.fams:
            fam = family(w)
            if fam["id"] in out or (not w["builtin"] and fam["id"] in PL.builtin()):
                raise PL.LibraryError(f"The family id {fam['id']!r} is used twice")
            out[fam["id"]] = fam
        own = [fam for w, fam in zip(self.fams, out.values()) if not w["builtin"] or fam != PL.builtin()[fam["id"]]]
        why = next(filter(None, (unbuilt(fam) for fam in own)), "")
        if why:
            raise PL.LibraryError(why)
        return own

    def error(self):
        try:
            self.own()
        except PL.LibraryError as e:
            return str(e)
        return ""

    def unsaved(self):
        """Whether the working copies differ from your library as it was read."""
        try:
            own = {f["id"]: f for f in self.own()}
        except PL.LibraryError:
            return True
        return own != PL.user()

    def dirty(self):
        """Whether Save would change your library file (a file that can't be used is replaced)."""
        return bool(PL.user_error()) or self.unsaved()

    # ---- showing
    def _title(self, w):
        tag = "yours" if not w["builtin"] else "changed" if self.changed(w) else ""
        return (w["label"].strip() or w["id"]) + (f"  —  {tag}" if tag else "")

    def _fill_list(self, row=None):
        row = self.list.currentRow() if row is None else row
        self._filling = True
        try:
            self.list.clear()
            self.list.addItems([self._title(w) for w in self.fams])
            self.list.setCurrentRow(max(0, min(row, len(self.fams) - 1)))
        finally:
            self._filling = False
        self._show()

    def _show(self):
        """Put the family chosen in the list into the boxes and the table."""
        w = self.current()
        if self._filling or w is None:
            return
        self._filling = True
        try:
            cols = w["dims"]
            self.e_label.setText(w["label"])
            self.e_short.setText(w["short"])
            self.e_standard.setText(w["standard"])
            self.e_id.setText(w["id"])
            self.e_id.setReadOnly(w["builtin"])
            self.e_id.setEnabled(not w["builtin"])
            self.l_shape.setText(PL.SHAPE_LABELS[w["shape"]])
            self.table.setColumnCount(len(cols) + 1)
            self.table.setHorizontalHeaderLabels(["Name"] + cols)
            labels = w["more"].get("labels") or {}
            for i, c in enumerate(cols):
                self.table.horizontalHeaderItem(i + 1).setToolTip(labels.get(c) or f"The sketch's variable #{c}")
            sketched = w["shape"] == PL.CONTOUR
            self.table.setColumnHidden(1, sketched)
            self.table.fixed = sketched
            self.table.fill(w["rows"])
            self.table.setCurrentCell(-1, -1)
            self.legend.setText("Sections saved from sketches (the Frame dialog's Save to library). They can be "
                                "renamed and removed here; a new one comes from a sketch." if sketched else
                                " · ".join(f"{c}: {labels[c]}" for c in cols if labels.get(c))
                                or "The columns are the variables of the family's sketch: "
                                + ", ".join("#" + c for c in cols))
            self.b_add.setEnabled(not sketched)
            self.e_limits.setPlainText(w["limits"])
            self.e_limits.setVisible(not sketched)
            self.l_limits.setVisible(not sketched)
        finally:
            self._filling = False
        self._refresh()

    def _refresh(self):
        """What follows from the working copies: the default size's list, the picture, the buttons and the note."""
        w = self.current()
        if w is None:
            return
        self._filling = True
        try:
            names = [r[0] for r in w["rows"] if r[0]]
            self.c_default.clear()
            self.c_default.addItems(names)
            if w["default"] not in names:
                w["default"] = names[0] if names else ""
            self.c_default.setCurrentIndex(names.index(w["default"]) if names else -1)
            item = self.list.currentItem()
            if item is not None:
                item.setText(self._title(w))
        finally:
            self._filling = False
        self.b_delete.setText("Restore" if w["builtin"] else "Delete")
        self.b_delete.setToolTip("Put the built-in family back as FreeShape has it" if w["builtin"] else
                                 "Take this family out of your library")
        self.b_delete.setEnabled(not w["builtin"] or self.changed(w))
        self._picture()
        error, lost = self.error(), PL.user_error()
        self.b_save.setEnabled(not error and self.dirty())
        if error:
            text = error
        elif lost:
            text = (f"Your library file can't be used ({lost}). Saving here starts a new one; the old file is kept "
                    f"as {os.path.basename(PL.user_path())}.bak.")
        else:
            text = self._said or ("Changes not saved yet." if self.unsaved() else f"Your library: {PL.user_path()}")
        self.note.setText(text)
        self.note.setStyleSheet(f"color:{theme.ERROR if error or lost else theme.TEXT_MUTED};")

    def _picture(self):
        w = self.current()
        if w is None or self._filling:
            return
        r = self.table.currentRow()
        if not 0 <= r < len(w["rows"]):
            r = next((i for i, row in enumerate(w["rows"]) if row[0] == w["default"]), 0)
        entry = None
        if r < len(w["rows"]):
            try:
                entry = dict(w["more"], shape=w["shape"], dims=row_dims(w, w["rows"][r]), limits=limits(w))
            except PL.LibraryError:
                pass
        self.picture.show_section(entry)

    # ---- editing
    def _edited(self, default=False):
        """Something was typed (default: the default size was chosen): take the boxes and the table into the
        working copy."""
        w = self.current()
        if self._filling or w is None:
            return
        w["label"], w["short"], w["standard"] = self.e_label.text(), self.e_short.text(), self.e_standard.text()
        if not w["builtin"]:
            w["id"] = self.e_id.text()
        w["rows"] = self.table.rows()
        if w["shape"] == PL.SKETCH:
            w["limits"] = self.e_limits.toPlainText()
        if default:
            w["default"] = self.c_default.currentText()
        self._said = ""
        self._refresh()

    def _free_id(self, base):
        taken = {w["id"] for w in self.fams} | set(PL.builtin())
        return next(c for c in [base] + [f"{base}_{i}" for i in range(2, 1000)] if c not in taken)

    def _add(self, w):
        self.fams.append(w)
        self._said = ""
        self._fill_list(len(self.fams) - 1)
        return w

    def duplicate(self):
        """A family of your own that starts as a copy of the one shown."""
        w = self.current()
        if w is None:
            return None
        return self._add(dict(w, id=self._free_id(w["id"]), label=w["label"].strip() + " copy", builtin=False,
                              rows=[list(r) for r in w["rows"]]))

    def delete(self):
        """Take your family out; a built-in one goes back to what FreeShape has."""
        w, r = self.current(), self.list.currentRow()
        if w is None:
            return
        if w["builtin"]:
            self.fams[r] = working(PL.builtin()[w["id"]])
        else:
            del self.fams[r]
        self._said = ""
        self._fill_list(r)

    def add_size(self):
        w = self.current()
        if w is None or w["shape"] == PL.CONTOUR:
            return
        w["rows"] = self.table.rows() + [[""] * self.table.columnCount()]
        self.table.fill(w["rows"])
        self.table.setCurrentCell(len(w["rows"]) - 1, 0)
        self.table.editItem(self.table.item(len(w["rows"]) - 1, 0))
        self._said = ""
        self._refresh()

    def remove_sizes(self):
        w = self.current()
        gone = {i.row() for i in self.table.selectedIndexes()} or {self.table.currentRow()}
        if w is None or not gone - {-1}:
            return
        w["rows"] = [row for r, row in enumerate(self.table.rows()) if r not in gone]
        self.table.fill(w["rows"])
        self.table.setCurrentCell(-1, -1)
        self._said = ""
        self._refresh()

    # ---- saving
    def save(self):
        """Write your library. False (and the note says why) if it can't be written."""
        try:
            own = self.own()
            path = PL.user_path()
            if PL.user_error() and os.path.exists(path):
                os.replace(path, path + ".bak")            # (a file that couldn't be read is kept, not written over)
            PL.save_user(own)
        except (PL.LibraryError, OSError) as e:
            self._say(str(e), error=True)
            return False
        self.fams = [working(f) for f in PL.families().values()]
        self._said = "Saved."
        self._fill_list()
        self._follow()
        return True

    def _follow(self):
        """Let what is open follow the library: an open Frame dialog's lists, and the frames that take their size
        from the library when they are built (the ones made in the dialog keep their own copy)."""
        main = self.main
        d = getattr(main, "dialog", None)
        if d is not None:
            if getattr(d, "ftype", "") == "frame":
                d._sync_visibility()
                d.schedule_preview()
            return
        doc = getattr(main, "doc", None)
        if getattr(doc, "kind", "") == "studio" and any(f.get("type") == "frame" for f in doc.features):
            doc.rebuild()

    def library_changed(self, fid):
        """Your library was written elsewhere (the Frame dialog's Save to library): take the family `fid` as it is
        there now, leaving what is being changed here as it is."""
        fam = PL.user().get(fid)
        if fam is None:
            return
        at = next((i for i, w in enumerate(self.fams) if w["id"] == fid), None)
        if at is None:
            self.fams.append(working(fam))
        else:
            self.fams[at] = working(fam)
        self._fill_list()

    def _say(self, text, error=False):
        self._said = "" if error else text
        self._refresh()
        if error:
            self.note.setText(text)
            self.note.setStyleSheet(f"color:{theme.ERROR};")

    def ask_unsaved(self):
        """"save", "discard" or "cancel": what to do with changes not saved when the window is closed."""
        box = QMessageBox(QMessageBox.Question, "Profile library", "Save the changes to your profile library?",
                          QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, self)
        return {QMessageBox.Save: "save", QMessageBox.Discard: "discard"}.get(box.exec(), "cancel")

    def closeEvent(self, e):
        if self.unsaved():
            answer = self.ask_unsaved()
            if answer == "cancel" or (answer == "save" and not self.save()):
                e.ignore()
                return
        super().closeEvent(e)

    # ---- in and out
    def _open(self, path, title, filt):
        if path is None:
            from . import filedlg
            path, _ = filedlg.getOpenFileName(self, title, "", filt)
        return path

    def _save_as(self, path, title, name, filt):
        if path is None:
            from . import filedlg
            path, _ = filedlg.getSaveFileName(self, title, name, filt)
        if path and not os.path.splitext(path)[1]:
            path += os.path.splitext(name)[1]
        return path

    def import_library(self, path=None):
        """Take the families of a library file: one with the id of a family here takes its place."""
        path = self._open(path, "Import a profile library", "Profile library (*.json)")
        if not path:
            return False
        try:
            fams = PL.load_file(path)
        except PL.LibraryError as e:
            self._say(str(e), error=True)
            return False
        at = {w["id"]: i for i, w in enumerate(self.fams)}
        row = None
        for fam in fams.values():
            w = working(fam)
            if fam["id"] in at:
                self.fams[at[fam["id"]]] = w
            else:
                at[fam["id"]] = len(self.fams)
                self.fams.append(w)
            row = at[fam["id"]] if row is None else row
        new = len([f for f in fams if f not in PL.families()])
        self._said = (f"{len(fams)} families from {os.path.basename(path)}: {new} new, {len(fams) - new} in place of "
                      "the ones here. Not saved yet.")
        self._fill_list(row)
        return True

    def import_sizes(self, path=None):
        """Make a CSV file's size table the size table of the family shown."""
        w = self.current()
        if w is not None and w["shape"] == PL.CONTOUR:
            self._say(PL.NO_TABLE + ": they go in and out as library files.", error=True)
            return False
        path = self._open(path, "Import a size table", "Size table (*.csv *.txt)") if w is not None else None
        if not path:
            return False
        try:
            with open(path, "rb") as fh:
                raw = fh.read()
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = raw.decode("latin-1")
            sizes = PL.read_sizes_csv(text, w["dims"])
        except OSError as e:
            self._say(f"{os.path.basename(path)} can't be read: {e}", error=True)
            return False
        except PL.LibraryError as e:
            self._say(f"{os.path.basename(path)}: {e}", error=True)
            return False
        w["rows"] = [[s[0]] + [_text(v) for v in s[1:]] for s in sizes]
        self._said = f"{len(sizes)} sizes from {os.path.basename(path)}. Not saved yet."
        self._show()
        return True

    def _write(self, path, write):
        try:
            write(path)
        except (PL.LibraryError, OSError) as e:
            self._say(str(e), error=True)
            return None
        self._say(f"Written: {path}")
        return path

    def export_sizes(self, path=None):
        """The size table of the family shown, as CSV."""
        w = self.current()
        try:
            fam = family(w)
            PL.sizes_csv(fam)                              # (a sketched family has no table: said before asking)
        except PL.LibraryError as e:
            self._say(str(e), error=True)
            return None
        path = self._save_as(path, "Export the size table", fam["id"] + ".csv", "Size table (*.csv)")
        if not path:
            return None

        def write(p):
            with open(p, "w", encoding="utf-8", newline="") as fh:
                fh.write(PL.sizes_csv(fam))
        return self._write(path, write)

    def export_family(self, path=None):
        """The family shown, as a library file of its own."""
        try:
            fam = family(self.current())
        except PL.LibraryError as e:
            self._say(str(e), error=True)
            return None
        path = self._save_as(path, "Export the family", fam["id"] + ".json", "Profile library (*.json)")
        return self._write(path, lambda p: PL.save_file(p, [fam])) if path else None

    def export_library(self, path=None):
        """Your families (as Save would write them), as a library file."""
        try:
            own = self.own()
        except PL.LibraryError as e:
            self._say(str(e), error=True)
            return None
        if not own:
            self._say("Your library has no families of its own yet.", error=True)
            return None
        path = self._save_as(path, "Export your profile library", "profiles.json", "Profile library (*.json)")
        return self._write(path, lambda p: PL.save_file(p, own)) if path else None
