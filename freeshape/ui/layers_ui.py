"""Layer Manager (View ▸ Layer Manager…): the document's sketch layer table — names, colours, visibility,
locking, line types and widths, and which layer is current for new geometry. Apply is one undo step."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (QColorDialog, QComboBox, QDialog, QDoubleSpinBox, QHBoxLayout, QHeaderView,
                               QLabel, QMessageBox, QPushButton, QRadioButton, QTableWidget, QTableWidgetItem,
                               QVBoxLayout)

from ..i18n import tr

ROLE_ORIG = Qt.UserRole + 7          # a row's layer name as it was when the dialog opened ("" for a new layer)


class LayerManagerDialog(QDialog):
    def __init__(self, win, doc):
        super().__init__(win)
        self.win, self.doc = win, doc
        self.setWindowTitle(tr("Layer Manager"))
        self.resize(660, 430)
        self.setMinimumSize(560, 360)
        lay = QVBoxLayout(self)
        hint = QLabel(tr("Tick Current for the layer new geometry is drawn on. Edit a row (name, colour, "
                        "visibility, lock, line type, width), then Apply — one Undo step. Cancel discards."))
        hint.setWordWrap(True)
        lay.addWidget(hint)
        self.table = QTableWidget(0, 7)
        self.table.setHorizontalHeaderLabels([tr("Current"), tr("Name"), tr("Color"), tr("Visible"),
                                              tr("Lock"), tr("Line type"), tr("Width mm")])
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        hdr = self.table.horizontalHeader()
        hdr.setSectionResizeMode(1, QHeaderView.Stretch)
        for col in (0, 2, 3, 4, 5, 6):
            hdr.setSectionResizeMode(col, QHeaderView.ResizeToContents)
        lay.addWidget(self.table, 1)
        row = QHBoxLayout()
        self.new_btn = QPushButton(tr("New layer"))
        self.new_btn.clicked.connect(self._new_row)
        self.delete_btn = QPushButton(tr("Delete"))
        self.delete_btn.clicked.connect(self._delete_row)
        row.addWidget(self.new_btn)
        row.addWidget(self.delete_btn)
        row.addStretch(1)
        self.apply_btn = QPushButton(tr("Apply"))
        self.apply_btn.setDefault(True)
        self.apply_btn.clicked.connect(self._apply)
        cancel = QPushButton(tr("Cancel"))
        cancel.clicked.connect(self.reject)
        row.addWidget(self.apply_btn)
        row.addWidget(cancel)
        lay.addLayout(row)
        self._rows = []              # per table row: {"radio", "color", "spin", "combo"}
        self._deleted = []           # original names of layers deleted in this session (applied on Apply)
        self._current = doc.current_layer
        for entry in doc.layers:
            self._add_row(dict(entry), entry["name"])
        self._current_row = next((row for r, row in enumerate(self._rows)
                                  if (self.table.item(r, 1).data(ROLE_ORIG) or "") == self._current),
                                self._rows[0] if self._rows else None)

    # ------------------------------------------------------------------ rows
    def _add_row(self, entry, orig):
        r = self.table.rowCount()
        self.table.insertRow(r)
        radio = QRadioButton()
        radio.setChecked(entry["name"] == self._current)
        radio.toggled.connect(lambda on, b=radio: self._pick_current(b) if on else None)
        cell = QTableWidgetItem()
        cell.setFlags(cell.flags() & ~Qt.ItemIsSelectable)
        self.table.setCellWidget(r, 0, radio)
        name_item = QTableWidgetItem(entry["name"])
        name_item.setData(ROLE_ORIG, orig)
        if orig == "0":
            name_item.setFlags(name_item.flags() & ~Qt.ItemIsEditable)
        self.table.setItem(r, 1, name_item)
        color_btn = QPushButton()
        color_btn.setToolTip(tr("Layer colour"))
        color_btn.clicked.connect(lambda _=False, b=color_btn, rr=r: self._pick_color(b))
        self._paint_color(color_btn, entry.get("color", ""))
        self.table.setCellWidget(r, 2, color_btn)
        for col, key in ((3, "visible"), (4, "locked")):
            it = QTableWidgetItem()
            it.setFlags(it.flags() & ~Qt.ItemIsEditable)
            it.setCheckState(Qt.Checked if entry.get(key, key == "visible") else Qt.Unchecked)
            it.setTextAlignment(Qt.AlignCenter)
            self.table.setItem(r, col, it)
        combo = QComboBox()
        for lt in ("Continuous", "Dashed", "Center"):
            combo.addItem(tr(lt), lt)
        i = combo.findData(entry.get("linetype", "Continuous"))
        combo.setCurrentIndex(i if i >= 0 else 0)
        self.table.setCellWidget(r, 5, combo)
        spin = QDoubleSpinBox()
        spin.setDecimals(2)
        spin.setMinimum(0.0)
        spin.setMaximum(1000.0)
        spin.setSingleStep(0.1)
        spin.setValue(float(entry.get("width") or 0.0))
        self.table.setCellWidget(r, 6, spin)
        self._rows.append({"radio": radio, "color": color_btn, "combo": combo, "spin": spin})

    @staticmethod
    def _paint_color(btn, hex_color):
        btn.setProperty("color", hex_color or "")
        if hex_color:
            btn.setText("")
            btn.setStyleSheet(f"background:{hex_color}; border:1px solid #888888;")
        else:
            btn.setText(tr("Auto"))
            btn.setStyleSheet("background:#ffffff; border:1px solid #888888; color:#444444;")

    def _pick_color(self, btn):
        cur = QColor(btn.property("color") or "#ffffff")
        c = QColorDialog.getColor(cur, self, tr("Layer colour"))
        if c.isValid():
            self._paint_color(btn, c.name())

    def _pick_current(self, btn):
        for row in self._rows:
            if row["radio"] is not btn:
                row["radio"].setChecked(False)
            else:
                self._current_row = row           # (by row, so a rename in the table follows it)

    def _row_entry(self, r):
        w = self._rows[r]
        return {"name": self.table.item(r, 1).text().strip(),
                "orig": self.table.item(r, 1).data(ROLE_ORIG) or "",
                "color": w["color"].property("color") or "",
                "visible": self.table.item(r, 3).checkState() == Qt.Checked,
                "locked": self.table.item(r, 4).checkState() == Qt.Checked,
                "linetype": w["combo"].currentData(),
                "width": float(w["spin"].value())}

    def _new_row(self):
        names = {self._row_entry(r)["name"] for r in range(len(self._rows))}
        n = 1
        while f"Layer {n}" in names:
            n += 1
        self._add_row({"name": f"Layer {n}", "color": "", "visible": True, "locked": False,
                       "linetype": "Continuous", "width": 0.0}, "")
        r = len(self._rows) - 1
        self.table.setCurrentCell(r, 1)
        self.table.editItem(self.table.item(r, 1))

    def _delete_row(self):
        r = self.table.currentRow()
        if r < 0 or r >= len(self._rows):
            return
        orig = self.table.item(r, 1).data(ROLE_ORIG) or ""
        if orig == "0":
            QMessageBox.warning(self, tr("Layer Manager"), tr("Layer 0 can't be deleted."))
            return
        was_current = self._rows[r]["radio"].isChecked()
        if orig:
            self._deleted.append(orig)
        self.table.removeRow(r)
        del self._rows[r]
        if was_current:
            for i, row in enumerate(self._rows):
                if (self.table.item(i, 1).data(ROLE_ORIG) or "") == "0":
                    row["radio"].setChecked(True)
                    break

    # ------------------------------------------------------------------ apply
    def _apply(self):
        entries = [self._row_entry(r) for r in range(len(self._rows))]
        names = [e["name"] for e in entries]
        if any(not n for n in names):
            QMessageBox.warning(self, tr("Layer Manager"), tr("Every layer needs a name."))
            return
        if len(set(names)) != len(names):
            QMessageBox.warning(self, tr("Layer Manager"), tr("Layer names have to be unique."))
            return
        if "0" not in names:
            QMessageBox.warning(self, tr("Layer Manager"), tr("Layer 0 is always there."))
            return
        doc = self.doc
        doc.checkpoint()
        # renames first, in two phases so two layers can swap names
        renames = [(e["orig"], e["name"]) for e in entries if e["orig"] and e["orig"] != e["name"]]
        for i, (old, _new) in enumerate(renames):
            doc.rename_layer(old, f"__layer_tmp_{i}__")
        for i, (_old, new) in enumerate(renames):
            doc.rename_layer(f"__layer_tmp_{i}__", new)
        for name in self._deleted:                     # takes its entities back to layer 0
            if doc.layer(name) is not None:
                doc.delete_layer(name)
        for e in entries:
            lay = doc.layer(e["name"])
            if lay is None:
                lay = doc.add_layer(e["name"])
            lay.update(color=e["color"], visible=e["visible"], locked=e["locked"],
                       linetype=e["linetype"], width=e["width"])
        doc.current_layer = entries[self._rows.index(self._current_row)]["name"] \
            if self._current_row in self._rows else "0"
        if doc.current_layer not in names:
            doc.current_layer = "0"
        # an open sketch (in the Part Studio, or on the drawing sheet): its entities follow renames/deletes,
        # and new geometry takes the new current layer
        targets = []
        sk = getattr(self.win, "sketcher", None)
        if sk is not None:
            targets.append(sk)
        dwg = getattr(self.win, "dwg", None)
        ed = getattr(dwg, "sketch_edit", None) if dwg is not None else None
        if ed:
            targets.append(ed["sketcher"])
        for sk in targets:
            final = {old: new for old, new in renames}
            for ent in sk.sk.entities.values():
                ln = ent.get("layer")
                if ln in final:
                    ent["layer"] = final[ln]
                elif ln in self._deleted:
                    ent.pop("layer", None)
            sk.current_layer = doc.current_layer
            sk._sync_default_layer()
            sk.changed(True)
        doc.dirty = True
        doc.notify()
        self.accept()
