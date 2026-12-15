"""Test-wide setup: the windows the tests open must never autosave into (or offer to recover from) your own
FreeShape folder — a test run used to leave "Part Studio 1" documents there for FreeShape to offer next time."""
import os
import tempfile

_AUTOSAVE = tempfile.mkdtemp(prefix="freeshape-test-autosave-")
os.environ["FREESHAPE_AUTOSAVE_DIR"] = _AUTOSAVE
os.environ["FREESHAPE_NO_RECOVERY"] = "1"
os.environ.setdefault("FREESHAPE_NO_PLUGINS", "1")
os.environ["FREESHAPE_NO_UPDATE_CHECK"] = "1"
os.environ["FREESHAPE_PROFILES"] = os.path.join(_AUTOSAVE, "profiles.json")    # no profile library of your own
os.environ["FREESHAPE_DEFAULT_TOOLBARS"] = "1"        # the toolbars as they come, whatever order yours are in

# FreeShape's own settings (QSettings("FreeShape", "FreeShape"), the Windows registry) aren't touched by tests either:
# while they run, it reads and writes a settings file of its own here
from PySide6 import QtCore as _QtCore  # noqa: E402

_SETTINGS = os.path.join(tempfile.mkdtemp(prefix="freeshape-test-settings-"), "settings.ini")
_RealQSettings = _QtCore.QSettings


class _TestSettings(_RealQSettings):
    def __init__(self, *args, **kwargs):
        if len(args) == 2 and all(isinstance(a, str) for a in args) and not kwargs:
            super().__init__(_SETTINGS, _RealQSettings.IniFormat)
        else:
            super().__init__(*args, **kwargs)


_QtCore.QSettings = _TestSettings

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def _no_remembered_sizes():
    """Each test starts from the defaults: no fillet / chamfer size remembered from another test (#164)."""
    s = _TestSettings("FreeShape", "FreeShape")
    s.remove("last")
    from freeshape.ui import sketcher as _sk
    getattr(_sk.Sketcher, "LAST_SIZES", {}).clear()
    yield
