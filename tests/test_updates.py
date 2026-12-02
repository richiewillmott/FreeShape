"""The update notice: version comparison, when it shows, and what its buttons do. Never touches the network."""
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import io  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtCore import QSettings  # noqa: E402

from freeshape import __version__, updates  # noqa: E402
from freeshape.ui import update_ui  # noqa: E402


def test_versions_compare_as_numbers_and_odd_ones_never_count_as_newer():
    assert updates.is_newer("v2.10.0", "2.9.9") and updates.is_newer("2.7.0.1", "2.7.0")
    for same_or_older in ("2.7.0", "v2.7", "2.6.9"):
        assert not updates.is_newer(same_or_older, "2.7.0")
    for odd in (None, "", "latest", "3.0.0-beta1", "3.0 <b>", "9" * 5000):
        assert updates.parse_version(odd) is None and not updates.is_newer(odd, "2.7.0")


def test_reads_the_tag_and_refuses_anything_else(monkeypatch):
    import urllib.request
    asked = []

    def answer(body):
        def urlopen(req, timeout=None, context=None):
            asked.append((req.full_url, dict(req.header_items())))
            return io.BytesIO(body)
        monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    answer(b'{"tag_name": "v9.1.0"}')
    assert updates.latest_version() == "9.1.0"
    url, headers = asked[0]
    assert url == updates.API and headers["User-agent"] == "FreeShape"       # nothing about the user
    for bad in (b"{}", b"[]", b"not json", b'{"tag_name": "nightly"}'):
        answer(bad)
        with pytest.raises(ValueError):
            updates.latest_version()


@pytest.fixture
def win(tmp_path, monkeypatch):
    from test_nav import _window
    app, w, vp = _window()
    w.settings = QSettings(str(tmp_path / "s.ini"), QSettings.IniFormat)
    monkeypatch.delenv("FREESHAPE_NO_UPDATE_CHECK", raising=False)
    said, opened = [], []
    monkeypatch.setattr(update_ui.QMessageBox, "information", lambda *a: said.append(a[2]))
    monkeypatch.setattr(update_ui.QDesktopServices, "openUrl", lambda u: opened.append(u.toString()))

    def latest(v):
        def f(*a):
            if isinstance(v, Exception):
                raise v
            return v
        monkeypatch.setattr(updates, "latest_version", f)
    yield app, w.updates, latest, said, opened
    if w.updates.box is not None:
        w.updates.box.close()


def _run(app, up, call):
    call()
    end = time.time() + 5
    while up._busy and time.time() < end:
        app.processEvents()
        time.sleep(0.01)
    assert not up._busy


def _press(up, label):
    next(b for b in up.box.buttons() if b.text().replace("&", "") == label).click()


def test_a_newer_release_is_offered_with_both_version_numbers(win):
    app, up, latest, _said, opened = win
    latest("99.1.0")
    _run(app, up, up.check_at_startup)
    assert up.box.isVisible() and not up.box.isModal()
    assert "99.1.0" in up.box.text() and __version__ in up.box.text()
    assert opened == []                                            # nothing until you choose
    _press(up, "View release")
    assert opened == [updates.RELEASES]


def test_skip_is_quiet_until_the_next_version_and_later_asks_again(win):
    app, up, latest, _said, opened = win
    latest("99.1.0")
    _run(app, up, up.check_at_startup)
    _press(up, "Later")
    assert not up.box.isVisible()
    _run(app, up, up.check_at_startup)
    assert up.box.isVisible()
    _press(up, "Skip this version")
    up.box = None
    _run(app, up, up.check_at_startup)
    assert up.box is None
    _run(app, up, up.check_now)                                    # asked for: shown even if skipped
    assert up.box.isVisible()
    up.box.close()
    up.box = None
    latest("99.2.0")
    _run(app, up, up.check_at_startup)
    assert "99.2.0" in up.box.text() and opened == []


@pytest.mark.parametrize("answer", [__version__, "0.1.0", OSError("offline")])
def test_startup_says_nothing_when_there_is_nothing_new_or_no_connection(win, answer):
    app, up, latest, said, _opened = win
    latest(answer)
    _run(app, up, up.check_at_startup)
    assert up.box is None and said == []
    _run(app, up, up.check_now)                                    # but asking always gets an answer
    assert up.box is None and len(said) == 1
    assert ("Couldn't" in said[0]) == isinstance(answer, OSError)


def test_the_startup_check_can_be_turned_off(win, monkeypatch):
    app, up, latest, _said, _opened = win
    latest("99.1.0")
    _run(app, up, up.check_at_startup)
    up.box.checkBox().setChecked(False)
    assert not up.enabled()
    up.box.close()
    up.box = None
    _run(app, up, up.check_at_startup)
    assert up.box is None
    up.set_enabled(True)
    monkeypatch.setenv("FREESHAPE_NO_UPDATE_CHECK", "1")
    _run(app, up, up.check_at_startup)
    assert up.box is None
