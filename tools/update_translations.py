"""Keep the language files (freeshape/locale) in step with the text in the code.

    python tools/update_translations.py             collect new text into every .ts, and make the .qm files
    python tools/update_translations.py --add de    start a new language
    python tools/update_translations.py --check     change nothing: what's missing or wrong, per language

It finds text in three ways: inside tr() or N_(); what the menu, toolbar and dialog helpers are given (SHOWN), which
translate it themselves; and the tables they list choices from (TABLES). So a new tool or dialog box needs no
marking. Run it after adding or rewording any of that, and after editing a .ts file. New text arrives in the .ts
marked unfinished, and shows in English until it's translated. The check fails for a file that's out of step with
the code or would break a message, and for text in a translated window that would never be (DONE), but not for text
still to translate."""
from __future__ import annotations

import argparse
import ast
import functools
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOCALE = ROOT / "freeshape" / "locale"
UI = ROOT / "freeshape" / "ui"

# helpers that translate what they're given: {file: {helper: which arguments are text}}
SHOWN = {
    "mainwindow.py": {"_add_action": (1,), "_tb": (2,), "_tb_group": (1,), "_sk_group": (1,), "submenu": (1,),
                      "check": (1,), "C": (1, 2, 5)},
    "assembly_ui.py": {"submenu": (1,)},
    "frames_ui.py": {"text": (1, 2), "button": (1,), "info": (1,)},
}
# tables of what's shown, read from the running code: {module: names}
TABLES = {
    "freeshape.units": ("NAMES",),
    "freeshape.features": ("FEATURE_LABELS", "PLANE_TYPES"),
    "freeshape.frames": ("ALIGNMENTS",),
    "freeshape.assembly": ("MATE_TYPES",),
    "freeshape.sketch": ("CONSTRAINT_LABELS",),
    "freeshape.ui.sketcher": ("CONSTRAINT_TOOLS",),
    "freeshape.ui.navstyles": ("STYLES", "ZOOM_SPEEDS"),
    "freeshape.ui.mainwindow": ("RENDER_MODES", "HIDDEN_EDGES", "TANGENT_EDGES"),
    "freeshape.ui.dialogs": ("SCHEMAS",),
}
SIZE = re.compile(r"[A-Z]?[\d.]+(x[\d.]+)*|[A-Z]{2,4} ?\d+|mm|cm|m|in|ft|deg|rad|g/cm³")     # nothing to translate

# windows whose text is all translated, and the Qt calls that put text on them: a plain string there is a mistake
DONE = ("mainwindow.py", "dialogs.py", "home.py", "panels.py", "palette.py", "shortcut_menu.py", "toolbar_layout.py",
        "tab_groups.py", "frames_ui.py", "section.py", "splash.py", "menus.py", "layers_ui.py")
QT_TEXT = {"setText", "setToolTip", "setWindowTitle", "setPlaceholderText", "setTitle", "addAction", "addSection",
           "addRow", "QLabel", "QPushButton", "QCheckBox", "QRadioButton", "QAction", "SelectionField"}
NAMES_ONLY = {"freeshape"}                       # the logo


def _tool(name):
    """Qt's own program, from the same environment as this Python (or the PATH)."""
    here = Path(sys.executable).parent
    return shutil.which(name, path=str(here)) or shutil.which(name)


def have_tools() -> bool:
    return bool(_tool("pyside6-lupdate") and _tool("pyside6-lrelease"))


def _run(name, *args):
    exe = _tool(name)
    if not exe:
        raise SystemExit(f"{name} not found: run this with FreeShape's own Python (.venv)")
    r = subprocess.run([exe, *map(str, args)], cwd=ROOT, capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    if r.returncode:
        raise SystemExit(f"{name} failed:\n{r.stdout}{r.stderr}")


def _words(s) -> bool:
    return isinstance(s, str) and bool(re.search(r"[A-Za-z]{2}", s)) and not SIZE.fullmatch(s)


def _reads_as_text(s) -> bool:
    """Whether a string among code is something to read, not a name in the code ("extrude", "op")."""
    return _words(s) and (" " in s or not s[0].islower())


def _called(n) -> str:
    return getattr(n.func, "attr", getattr(n.func, "id", ""))


def _strings(node, inside_lambdas=False):
    """The text in an argument: the string itself, or those in a list of choices."""
    if isinstance(node, ast.Constant):
        if _reads_as_text(node.value):
            yield node.value
    elif not isinstance(node, ast.JoinedStr) and not (isinstance(node, ast.Lambda) and not inside_lambdas):
        for c in ast.iter_child_nodes(node):
            yield from _strings(c, inside_lambdas)


def given_to_helpers() -> list[str]:
    out = []
    for name, helpers in SHOWN.items():
        for n in ast.walk(ast.parse((UI / name).read_text(encoding="utf-8"))):
            if isinstance(n, ast.Call) and _called(n) in helpers:
                for i in helpers[_called(n)]:
                    if i < len(n.args):
                        out += _strings(n.args[i], inside_lambdas=_called(n) == "info")
    # a dialog's notes are worked out as you go: {"t": "info", "text": lambda p: …}
    for n in ast.walk(ast.parse((UI / "dialogs.py").read_text(encoding="utf-8"))):
        if isinstance(n, ast.Dict):
            for k, v in zip(n.keys, n.values):
                if isinstance(k, ast.Constant) and k.value == "text" and isinstance(v, ast.Lambda):
                    out += _strings(v, inside_lambdas=True)
    return out


def in_tables() -> list[tuple[str, str]]:
    """[(text, its note)]"""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path.insert(0, str(ROOT))
    out = []

    def add(x):
        x = getattr(x, "text", x)                              # (i18n.filled: the text before its values)
        if _words(x):
            out.append((str(x), getattr(x, "note", "")))

    def choices(opts):
        for o in opts:
            if isinstance(o[1], str):
                add(o[1])
            else:
                choices([o[1]])
    for module, names in TABLES.items():
        for name in names:
            table = getattr(importlib.import_module(module), name)
            if name == "SCHEMAS":
                for row in (r for rows in table.values() for r in rows):
                    add(row.get("label"))
                    add(row.get("placeholder"))
                    if isinstance(row.get("options"), (list, tuple)):
                        choices(row["options"])
            elif isinstance(table, dict):
                for v in table.values():
                    for x in ([v] if isinstance(v, str) else [v["label"]] if isinstance(v, dict) else v):
                        add(x)
            else:
                choices(table)
    return out


def untranslated_in_code() -> list[str]:
    """Plain text put straight on a window that's meant to be translated."""
    out = []

    def plain(a):
        if isinstance(a, ast.IfExp):
            return plain(a.body) + plain(a.orelse)
        if isinstance(a, ast.BinOp):
            return plain(a.left) + plain(a.right)
        if isinstance(a, ast.JoinedStr):
            text = re.sub(r"<[^>]*>", "", "".join(v.value for v in a.values if isinstance(v, ast.Constant)))
            return [text] if re.search(r"[A-Za-z]{3}", text) else []
        return [a.value] if isinstance(a, ast.Constant) and _reads_as_text(a.value) and a.value not in NAMES_ONLY \
            and not a.value.startswith("\t") else []              # (a menu entry's keys)
    for name in DONE:
        for n in ast.walk(ast.parse((UI / name).read_text(encoding="utf-8"))):
            if isinstance(n, ast.Call) and _called(n) in QT_TEXT:
                for a in n.args[:2]:
                    out += [f"ui/{name}:{n.lineno}: {t!r} isn't inside tr()" for t in plain(a)]
            elif isinstance(n, ast.Call) and _called(n) in SHOWN.get(name, {}):
                for i in SHOWN[name][_called(n)]:
                    if i < len(n.args) and isinstance(n.args[i], ast.JoinedStr):
                        out += [f"ui/{name}:{n.lineno}: {t!r} has values in it: use tr(…).format(…)"
                                for t in plain(n.args[i])]
    return out


@functools.lru_cache(maxsize=None)
def _found() -> list[tuple[str, str]]:
    return list(dict.fromkeys([(t, "") for t in given_to_helpers()] + in_tables()))


def collect(ts: Path, language: str):
    """Bring `ts` up to date with the code: new text added, text no longer used dropped."""
    found = _found()
    with tempfile.TemporaryDirectory() as d:
        extra = Path(d) / "found.py"
        extra.write_text("".join(f"N_({', '.join(json.dumps(x, ensure_ascii=False) for x in t if x)})\n"
                                 for t in found), encoding="utf-8")
        _lupdate(ts, language, extra)


def _lupdate(ts: Path, language: str, extra: Path):
    files = sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / "freeshape").rglob("*.py"))
    # (no guessing: a reworded text must come back to the translator, not keep its old translation)
    _run("pyside6-lupdate", "-tr-function-alias", "tr+=N_", "-locations", "none", "-no-obsolete",
         "-disable-heuristic", "sametext", "-disable-heuristic", "similartext",
         "-source-language", "en", "-target-language", language, *files, extra, "-ts", ts)


def compile_(ts: Path, qm: Path):
    _run("pyside6-lrelease", "-nounfinished", ts, "-qm", qm)


def entries(ts: Path) -> dict:
    """{(English, its note): (translation, finished?)}"""
    out = {}
    for m in ET.parse(ts).getroot().iter("message"):
        t = m.find("translation")
        out[m.findtext("source") or "", m.findtext("comment") or ""] = (t.text or "", t.get("type") is None)
    return out


def stale(ts: Path) -> bool:
    """Whether the .qm doesn't say what the .ts does (compared by what it gives: the file itself varies with Qt)."""
    from PySide6.QtCore import QTranslator
    t = QTranslator()
    return not t.load(str(ts.with_suffix(".qm"))) or any(
        (t.translate("", src, note or None) or "") != (text if done else "") for (src, note), (text, done) in entries(ts).items())


def problems(ts: Path) -> list[str]:
    """Finished translations that would break the app: a {value} lost or misspelt, or a "(Shift+F)" key hint
    changed (the S menu reads the key from it)."""
    out = []
    for (src, _note), (text, done) in entries(ts).items():
        if not done:
            continue
        if not text.strip():
            out.append(f"marked finished but empty: {src!r}")
            continue
        if sorted(re.findall(r"\{[^{}]*\}", src)) != sorted(re.findall(r"\{[^{}]*\}", text)):
            out.append(f"the {{values}} differ: {src!r} -> {text!r}")
        for hint in re.findall(r"\((?:(?:Ctrl|Shift|Alt)\+)+[^()\s]+\)|\([A-Z]\)", src):
            if hint not in text:
                out.append(f"the key hint {hint} is missing: {src!r} -> {text!r}")
    return out


def check() -> tuple[list[str], list[str]]:
    """(what's wrong, how far each language has got)"""
    wrong, progress = untranslated_in_code(), []
    for ts in sorted(LOCALE.glob("*.ts")):
        with tempfile.TemporaryDirectory() as d:
            copy = Path(d) / ts.name
            shutil.copyfile(ts, copy)
            collect(copy, ts.stem)
            now, want = entries(ts), entries(copy)
            if now != want:
                wrong.append(f"{ts.name} is out of step with the code: run tools/update_translations.py")
            if stale(ts):
                wrong.append(f"{ts.stem}.qm is out of step with {ts.name}: run tools/update_translations.py")
        wrong += [f"{ts.name}: {p}" for p in problems(ts)]
        progress.append(f"{ts.name}: {sum(done for _t, done in want.values())} of {len(want)} translated")
    return wrong, progress


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="report only, change nothing")
    ap.add_argument("--add", metavar="CODE", help="start a language: de, fr, pt_BR …")
    a = ap.parse_args()
    if not a.check:
        targets = sorted(LOCALE.glob("*.ts"))
        if a.add:
            targets.append(LOCALE / f"{a.add}.ts")
        for ts in dict.fromkeys(targets):
            collect(ts, ts.stem)
            compile_(ts, ts.with_suffix(".qm"))
    wrong, progress = check()
    print("\n".join(progress + wrong))
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
