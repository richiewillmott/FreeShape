"""Save image: the 3D view as a PNG, with a transparent background if wanted, and sharper than the screen."""
from __future__ import annotations

from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QVBoxLayout

SIZES = (1, 2, 3)


class ImageDialog(QDialog):
    def __init__(self, main):
        super().__init__(main)
        self.setWindowTitle("Save image")
        self.settings = main.settings
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.size = QComboBox()
        w, h = main.viewport.image_size(1)
        for k in SIZES:
            self.size.addItem(f"{w * k} × {h * k}" + (" (as on screen)" if k == 1 else ""), k)
        try:
            k = int(self.settings.value("image/size", 2))
        except (TypeError, ValueError):
            k = 2
        self.size.setCurrentIndex(max(0, self.size.findData(k)))
        form.addRow("Size (pixels)", self.size)
        lay.addLayout(form)
        self.transparent = QCheckBox("Transparent background")
        self.clean = QCheckBox("Parts only (no planes, sketches or axes)")
        for box, key in ((self.transparent, "transparent"), (self.clean, "clean")):
            box.setChecked(str(self.settings.value("image/" + key, "true")).lower() != "false")
            lay.addWidget(box)
        bb = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)

    def accept(self):
        self.settings.setValue("image/size", self.size.currentData())
        for box, key in ((self.transparent, "transparent"), (self.clean, "clean")):
            self.settings.setValue("image/" + key, "true" if box.isChecked() else "false")
        super().accept()
