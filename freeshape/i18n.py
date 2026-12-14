"""The interface's language. English is written in the code; each other language is a Qt translation file in
freeshape/locale (ja.ts to edit, ja.qm made from it for the app to read). A language needs no code: its .qm being
there puts it in View ▸ Language. Anything a file doesn't translate shows in English.

    tr("Save part")                       the text in the chosen language
    tr("{n} faces").format(n=3)           put values in after translating, never with an f-string inside tr()
    N_("Extrude")                         marks text in a table so it's collected; tr() it where it's shown
    N_("Close", "a fit")                  the same for a word with two meanings: the note tells them apart

Only what's shown is translated: never ids, settings, shortcuts, or anything written to a document.
See docs/TRANSLATING.md. The approach is from mirivlad's Russian translation (PR #58)."""
from __future__ import annotations

import os
from pathlib import Path

SOURCE = "en"
SETTING = "language"
CHECKED = ()                     # languages a native speaker has been through; the rest say "(unchecked)" in the menu
LOCALE = Path(__file__).resolve().parent / "locale"

_language = SOURCE               # the one in use now
_translators = []                # installed on the app (Qt doesn't keep them alive itself)


class _noted(str):
    note = ""


def N_(text: str, note: str = "") -> str:
    """Marks `text` to be translated later, where it's shown; the text itself stays in English. note: what it means,
    for a word that means two things ("Close" a window, or a close fit), so each gets its own translation."""
    if not note:
        return text
    s = _noted(text)
    s.note = note
    return s


class filled(str):
    """Text with values put in, for a table made before it's shown: filled(N_("Group {i}"), i=2). It reads as the
    English, "Group 2", and tr() translates the "Group {i}" part."""

    def __new__(cls, text, **values):
        s = super().__new__(cls, text.format(**values))
        s.text, s.values = text, values
        return s


def tr(text: str) -> str:
    """`text` in the interface's language (itself when that's English, or it has no translation)."""
    if _language == SOURCE or not text:
        return text
    if isinstance(text, filled):
        return tr(text.text).format(**text.values)
    from PySide6.QtCore import QCoreApplication
    return QCoreApplication.translate("", text, getattr(text, "note", "") or None)


def languages() -> list[str]:
    """The languages to choose from: English, then every one with a .qm file."""
    return [SOURCE] + sorted(p.stem for p in LOCALE.glob("*.qm") if p.stem != SOURCE)


def language_name(code: str) -> str:
    """A language's own name for itself, so you can find yours whatever the interface is in."""
    if code == SOURCE:
        return "English"
    from PySide6.QtCore import QLocale
    name = {"es": "español"}.get(code) or QLocale(code).nativeLanguageName()      # (Qt: "español de España")
    return name[:1].upper() + name[1:] if name else code


def menu_name(code: str) -> str:
    """A language as View ▸ Language lists it, saying so if no native speaker has checked it yet."""
    return language_name(code) + ("" if code == SOURCE or code in CHECKED else " (unchecked)")


def language() -> str:
    """The language the interface is in now."""
    return _language


def chosen(settings=None) -> str:
    """The language to start in: FREESHAPE_LANG if it's set (for testing), else the one picked in View ▸ Language,
    else English. One that isn't there (any more) is English."""
    code = os.environ.get("FREESHAPE_LANG", "").strip()
    if not code:
        if settings is None:
            from PySide6.QtCore import QSettings
            settings = QSettings("FreeShape", "FreeShape")
        code = str(settings.value(SETTING, SOURCE) or SOURCE)
    return code if code in languages() else SOURCE


def choose(settings, code: str):
    """Remember the language for the next start."""
    settings.setValue(SETTING, code)


def install(app, code: str | None = None) -> str:
    """Put the interface in `code` (default: the chosen one). Call it before any window is made: text already on
    the screen isn't changed. Returns the language in use, English if the file couldn't be read."""
    global _language
    from PySide6.QtCore import QLibraryInfo, QTranslator
    for t in _translators:
        app.removeTranslator(t)
    _translators.clear()
    _language = SOURCE
    code = chosen() if code is None else code
    if code == SOURCE:
        return _language
    ours = QTranslator()
    if not ours.load(str(LOCALE / f"{code}.qm")) or ours.isEmpty():
        return _language
    qt = QTranslator()               # Qt's own texts: OK, Cancel, the colour and print dialogs …
    if qt.load(f"qtbase_{code}", QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(qt)
        _translators.append(qt)
    app.installTranslator(ours)
    _translators.append(ours)
    _language = code
    return _language


def check_files() -> str:
    """For the packaged app's self-test: "" if the language files are there and can be read, else what's wrong."""
    from PySide6.QtCore import QTranslator
    codes = [c for c in languages() if c != SOURCE]
    if not codes:
        return "no language files in " + str(LOCALE)
    for code in codes:
        t = QTranslator()
        if not t.load(str(LOCALE / f"{code}.qm")) or t.isEmpty():
            return f"language file {code}.qm can't be read"
    return ""
