"""Languages (#148): the files, the View ▸ Language menu, and ids that don't change with the words on a button."""
import importlib.util
import os
from pathlib import Path

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QMessageBox, QToolButton

from freeshape import i18n

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def app(monkeypatch):
    monkeypatch.delenv("FREESHAPE_LANG", raising=False)
    a = QApplication.instance() or QApplication([])
    yield a
    i18n.install(a, "en")


@pytest.fixture
def settings(tmp_path):
    return QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat)


def _tool():
    spec = importlib.util.spec_from_file_location("update_translations", ROOT / "tools" / "update_translations.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_every_language_file_loads_and_translates(app):
    assert i18n.check_files() == ""
    ut = _tool()
    for code in i18n.languages()[1:]:
        assert i18n.install(app, code) == code
        for (src, note), (text, done) in ut.entries(i18n.LOCALE / f"{code}.ts").items():
            assert i18n.tr(i18n.N_(src, note)) == (text if done else src)


def test_untranslated_text_and_unknown_languages_are_english(app):
    i18n.install(app, "ja")
    assert i18n.tr("Not in any file") == "Not in any file" and i18n.tr("") == ""
    assert i18n.install(app, "xx") == "en" == i18n.language()
    assert i18n.tr("Ready") == "Ready"


def test_qts_own_buttons_follow(app):
    from PySide6.QtCore import QCoreApplication
    i18n.install(app, "ja")
    assert QCoreApplication.translate("QPlatformTheme", "Cancel") == "キャンセル"
    i18n.install(app, "en")
    assert QCoreApplication.translate("QPlatformTheme", "Cancel") == "Cancel"


def test_the_choice_is_kept_and_english_is_the_default(app, settings, monkeypatch):
    assert i18n.chosen(settings) == "en"
    i18n.choose(settings, "ja")
    assert i18n.chosen(settings) == "ja"
    i18n.choose(settings, "gone")                        # a language that's no longer there
    assert i18n.chosen(settings) == "en"
    monkeypatch.setenv("FREESHAPE_LANG", "ja")
    assert i18n.chosen(settings) == "ja"


def test_language_menu(app, settings, monkeypatch):
    from test_nav import _window
    _app, w, _vp = _window()
    try:
        said = []
        monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: said.append(a[2])))
        w.settings = settings
        assert list(w.language_actions) == i18n.languages()
        assert w.language_actions["ja"].text() == "日本語" + ("" if "ja" in i18n.CHECKED else " (unchecked)")
        w.language_actions["ja"].trigger()
        assert i18n.chosen(settings) == "ja" and len(said) == 1 and "日本語" in said[0]
        w.language_actions["en"].trigger()                # back to the one in use: nothing to say
        assert i18n.chosen(settings) == "en" and len(said) == 1
    finally:
        w.close()


def test_buttons_with_words_keep_their_ids(app, monkeypatch):
    """The S menu and saved toolbar layouts know "✓ Finish sketch" and Sketch by id, whatever they say."""
    from freeshape.ui import shortcut_menu as S
    from freeshape.ui.mainwindow import MainWindow
    from test_nav import _window

    def in_japanese(build):
        def f(self):
            page = build(self)
            for b in page.findChildren(QToolButton):
                if b.text():
                    b.setText("✓  スケッチ")
                    b.setToolTip("")
            return page
        return f
    for name in ("_build_sketch_toolbar", "_build_feature_toolbar"):
        monkeypatch.setattr(MainWindow, name, in_japanese(getattr(MainWindow, name)))
    _app, w, _vp = _window()
    try:
        for ctx, cid in (("sketch", "finish_sketch"), ("studio", "sketch")):
            assert cid in w.toolbar_layouts[ctx].keys()
            got = {c["id"]: c for c in S.commands(w, ctx)}[cid]
            assert got["label"] == "スケッチ" and not got["icon"].isNull()
    finally:
        w.close()


def test_a_word_with_two_meanings_gets_two_translations(app):
    i18n.install(app, "ja")
    assert i18n.tr("Close") == "閉じる" and i18n.tr(i18n.N_("Close", "hole fit")) != "閉じる"
    g = i18n.filled(i18n.N_("Group {i} — trimmed by the groups before it"), i=3)
    assert g == "Group 3 — trimmed by the groups before it"
    assert "3" in i18n.tr(g) and "trimmed" not in i18n.tr(g)


def test_the_window_in_japanese(app):
    """Menus, toolbars and every tool's dialog: translated, and working as they do in English."""
    from PySide6.QtWidgets import QLabel
    from freeshape.ui import dialogs as D, shortcut_menu as S
    from freeshape.ui.palette import search_commands
    from test_nav import _window
    i18n.install(app, "ja")
    _app, w, _vp = _window()
    try:
        assert w.act_planes.text() == "平面を表示"
        studio = {c["id"]: c for c in S.commands(w, "studio")}
        assert studio["fillet"]["label"] == "フィレット" and studio["fillet"]["key"] == "Shift+F"
        assert "line_mid" in {c["id"] for c in S.commands(w, "sketch")}
        for word in ("extrude", "押し出し"):                       # found by either name
            assert search_commands(w._palette_commands(), word)[0].key == "extrude"
        for ftype in D.SCHEMAS:
            w.start_feature(ftype)
            app.processEvents()
            assert w.dialog is not None and w.dialog.ftype == ftype
            w.dialog.reject()
            app.processEvents()
        w.start_feature("extrude")
        assert any(x.text() == "深さ" for x in w.dialog.findChildren(QLabel))
        end = w.dialog.widgets["end"]
        assert end.itemText(end.findData("through")) == "全貫通"      # what's kept is the choice, not its words
        assert w.dialog.feature["name"].startswith("Extrude")        # saved in the document: as it's always been
        w.dialog.reject()
    finally:
        w.close()


@pytest.mark.parametrize("code", i18n.languages())
def test_dialog_text_fits(app, code):
    """Long labels wrap and tick boxes get the width they need, in every language (some were cut off in English)."""
    from PySide6.QtWidgets import QCheckBox, QLabel
    from test_nav import _window
    i18n.install(app, code)
    _app, w, _vp = _window()
    try:
        for ftype in ("fillet", "compound", "sm_base", "sm_hem", "frame_trim", "curve_pattern", "extrude"):
            w.start_feature(ftype)
            app.processEvents()
            d = w.dialog
            widest = max((cb.sizeHint().width() for cb in d.findChildren(QCheckBox)), default=0)
            assert widest < d.width() or d.width() == 500, (code, ftype)      # (500: as wide as one opens)
            labels = [x for x in d.findChildren(QLabel) if len(x.text()) > 30]
            assert all(x.wordWrap() for x in labels), [x.text() for x in labels if not x.wordWrap()]
            d.reject()
            app.processEvents()
    finally:
        w.close()


def test_text_that_would_stay_english_is_found(tmp_path, monkeypatch):
    ut = _tool()
    (tmp_path / "new.py").write_text('QLabel("Width")\nQLabel(tr("Height"))\nx.setText(f"{n} parts")\n'
                                     'x.setText("✕")\n', encoding="utf-8")
    monkeypatch.setattr(ut, "UI", tmp_path)
    monkeypatch.setattr(ut, "DONE", ("new.py",))
    assert len(ut.untranslated_in_code()) == 2


def test_files_are_in_step_with_the_code(app):
    ut = _tool()
    if not ut.have_tools():
        pytest.skip("Qt's translation tools aren't installed")
    wrong, _progress = ut.check()
    assert wrong == []


def test_check_finds_translations_that_would_break(tmp_path):
    ut = _tool()
    ts = tmp_path / "xx.ts"
    row = "<message><source>{}</source><translation{}>{}</translation></message>"
    ts.write_text("<TS><context>" + "".join((
        row.format("{n} faces", "", "{m} men"), row.format("Fillet (Shift+F) — round", "", "Runden （Shift+F）"),
        row.format("Save", "", ""), row.format("Open {file}", ' type="unfinished"', ""),
        row.format("Trim (M)", "", "Stutzen (M)"))) + "</context></TS>", encoding="utf-8")
    assert len(ut.problems(ts)) == 3


def test_packaged_with_the_app():
    assert "locale/*.qm" in (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert '"locale", "*.qm"' in (ROOT / "packaging" / "freeshape.spec").read_text(encoding="utf-8")
