"""The update notice: checks for a newer release in the background and, if there is one, offers a link to it. Updating is
always up to you."""
from __future__ import annotations

import os
import threading

from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QCheckBox, QMessageBox

from .. import __version__, updates

CHECK, SKIP = "updates/check", "updates/skip"


class UpdateChecker(QObject):
    """One per window. `start()` asks on a background thread, so it never holds up the window."""
    _answer = Signal(object, bool)               # version text or None, asked for by the user

    def __init__(self, main):
        super().__init__(main)
        self.main = main
        self.box = None
        self._busy = False
        self._manual = False
        self._answer.connect(self._show, Qt.QueuedConnection)

    def enabled(self):
        return str(self.main.settings.value(CHECK, "true")).lower() != "false"

    def set_enabled(self, on):
        self.main.settings.setValue(CHECK, "true" if on else "false")

    def check_at_startup(self):
        if self.enabled() and not os.environ.get("FREESHAPE_NO_UPDATE_CHECK"):
            self.start(False)

    def check_now(self):
        self.main.status.showMessage("Checking for updates…", 8000)
        self.start(True)

    def start(self, manual):
        self._manual = self._manual or manual    # (asked for while the startup check is still going: say the answer)
        if not self._busy:
            self._busy = True
            threading.Thread(target=self._ask, daemon=True).start()

    def _ask(self):
        try:
            got = updates.latest_version()
        except Exception:                        # offline, a firewall, GitHub busy … : just no answer
            got = None
        try:
            self._answer.emit(got, self._manual)
        except RuntimeError:                     # the window closed meanwhile
            pass

    def _show(self, version, manual):
        manual = manual or self._manual
        self._busy = self._manual = False
        if version is not None and updates.is_newer(version, __version__):
            if manual or str(self.main.settings.value(SKIP, "")) != version:
                self._offer(version)
        elif manual:
            QMessageBox.information(self.main, "FreeShape updates", (
                f"You have FreeShape {__version__}, the latest version." if version is not None else
                "Couldn't check for updates. Check your internet connection and try again."))

    def _offer(self, version):
        if self.box is not None:
            self.box.close()
        box = self.box = QMessageBox(self.main)
        box.setIcon(QMessageBox.Information)
        box.setWindowTitle("Update available")
        box.setTextFormat(Qt.PlainText)
        box.setText(f"FreeShape {version} is available. You have {__version__}.")
        box.setInformativeText("View release opens its page in your browser. Nothing is downloaded until you choose to.")
        view = box.addButton("View release", QMessageBox.AcceptRole)
        skip = box.addButton("Skip this version", QMessageBox.DestructiveRole)
        later = box.addButton("Later", QMessageBox.RejectRole)
        box.setDefaultButton(later)
        box.setEscapeButton(later)
        tick = self._tick = QCheckBox("Check for updates when FreeShape starts", box)
        tick.setChecked(self.enabled())
        tick.toggled.connect(self.set_enabled)
        box.setCheckBox(tick)

        def clicked(b):
            if b is view:
                QDesktopServices.openUrl(QUrl(updates.RELEASES))
            elif b is skip:
                self.main.settings.setValue(SKIP, version)
        box.buttonClicked.connect(clicked)
        box.setModal(False)                      # carry on working with it open
        box.setAttribute(Qt.WA_ShowWithoutActivating)
        box.show()
