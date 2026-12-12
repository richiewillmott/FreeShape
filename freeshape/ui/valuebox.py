"""Number boxes take their whole value when clicked into, as in Onshape: type to replace it, or click again
(or press Left / Right) to put the cursor in it and edit part of it. Tab into a box already selects it (Qt)."""
from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import QAbstractSpinBox


class _SelectOnClick(QObject):
    def __init__(self, box):
        super().__init__(box)
        self.box = box
        self.edit = box.lineEdit() if isinstance(box, QAbstractSpinBox) else box
        self._fresh = False                 # the click going on is the one that brought the box into focus
        box.installEventFilter(self)
        if self.edit is not box:
            self.edit.installEventFilter(self)  # (a spin box's clicks land on its line edit)

    def eventFilter(self, obj, ev):
        t = ev.type()
        if t == QEvent.FocusIn:
            self._fresh = ev.reason() == Qt.MouseFocusReason
        elif t == QEvent.FocusOut:
            self._fresh = False
        elif t == QEvent.MouseButtonRelease and self._fresh and ev.button() == Qt.LeftButton:
            self._fresh = False
            if not self.edit.hasSelectedText():     # (a drag across part of it keeps what it took)
                QTimer.singleShot(0, self._select)
        return False

    def _select(self):
        try:
            if self.edit.hasFocus() or self.box.hasFocus():
                self.edit.selectAll()
        except RuntimeError:                        # (the box was closed meanwhile)
            pass


def select_on_click(box):
    """Make a QLineEdit or spin box select its whole value when a click brings it into focus."""
    if box.property("select_on_click"):
        return box
    box.setProperty("select_on_click", True)
    _SelectOnClick(box)
    return box
