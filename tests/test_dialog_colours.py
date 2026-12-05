"""Issue #103: on a dark desktop theme (KDE, Wayland) the Save / Open dialogs had dark text on dark lists. Qt's own
dialogs take their backgrounds and button icons from the system, under FreeShape's text colour."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import pytest  # noqa: E402


def _contrast(a, b):
    def lum(c):
        def ch(v):
            v /= 255.0
            return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
        return 0.2126 * ch(c.red()) + 0.7152 * ch(c.green()) + 0.0722 * ch(c.blue())
    hi, lo = sorted((lum(a), lum(b)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


@pytest.mark.parametrize("mode", ["light", "dark"])
def test_file_dialog_text_stands_out_whatever_the_desktop(mode):
    from PySide6.QtGui import QColor, QPalette
    from PySide6.QtWidgets import QApplication, QFileDialog, QListView
    from test_nav import _window
    app, w, vp = _window()
    dark_desktop = QPalette()                        # what KDE's dark scheme hands Qt
    for role in (QPalette.Window, QPalette.Base, QPalette.Button):
        dark_desktop.setColor(role, QColor("#232629"))
    app.setPalette(dark_desktop)
    w.set_theme(mode, save=False)
    dlg = QFileDialog(w, "Import")
    dlg.setOption(QFileDialog.DontUseNativeDialog)
    files = dlg.findChild(QListView, "listView")
    assert files is not None
    pal = files.palette()
    from freeshape.ui import theme
    text = QColor(theme.TEXT)                        # what the stylesheet colours every widget's text
    assert _contrast(text, pal.color(QPalette.Base)) > 4.5
    assert _contrast(text, dlg.palette().color(QPalette.Window)) > 4.5
    dlg.deleteLater()
    w.set_theme("light", save=False)


def test_icon_theme_follows_freeshape_theme(tmp_path, monkeypatch):
    from PySide6.QtGui import QIcon
    from freeshape.ui import theme
    for name in ("breeze", "breeze-dark"):
        (tmp_path / name).mkdir()
    old_name, old_paths = QIcon.themeName(), QIcon.themeSearchPaths()
    try:
        QIcon.setThemeSearchPaths([str(tmp_path)])
        QIcon.setThemeName("breeze-dark")                # a dark desktop
        monkeypatch.setattr(theme, "_SYSTEM_ICON_THEME", None)
        theme.match_icon_theme("light")
        assert QIcon.themeName() == "breeze"             # dark glyphs on FreeShape's light panels
        theme.match_icon_theme("dark")
        assert QIcon.themeName() == "breeze-dark"
        monkeypatch.setattr(theme, "_SYSTEM_ICON_THEME", None)
        QIcon.setThemeName("Papirus")                    # no -dark variant installed: left alone
        theme.match_icon_theme("dark")
        assert QIcon.themeName() == "Papirus"
    finally:
        QIcon.setThemeSearchPaths(old_paths)
        QIcon.setThemeName(old_name)
