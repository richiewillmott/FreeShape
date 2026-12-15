"""#140 / #163: Enter accepts the open feature even when the 3D view has the keyboard, and Shift+Enter accepts it
and starts another of the same type with the same settings but nothing picked. #164: a new Fillet / Chamfer starts
with the sizes of the last one made (sketch fillets and chamfers too)."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402
from PySide6.QtCore import QEvent, Qt  # noqa: E402
from PySide6.QtGui import QKeyEvent  # noqa: E402

from freeshape import kernel as K  # noqa: E402
from freeshape.ui.viewport import Pick  # noqa: E402
from test_nav import _window  # noqa: E402


def _key(vp, key, mods=Qt.NoModifier):
    vp.keyPressEvent(QKeyEvent(QEvent.KeyPress, key, mods))


def _fillet_with_edge(w, vp, app, radius=None):
    w.start_feature("fillet")
    app.processEvents()
    d = w.dialog
    pid, shape = next(iter(vp.part_shapes.items()))
    ei = next(i for i, e in enumerate(K.edges(shape)) if np.allclose(K.edge_info(e)["c"], [20, 0, 10]))
    d.handle_pick(Pick("edge", (pid, ei)))
    if radius is not None:
        d._set("radius", radius)
    return d


def test_enter_in_the_view_accepts_the_feature():
    app, w, vp = _window()
    n = len(w.doc.features)
    _fillet_with_edge(w, vp, app)
    _key(vp, Qt.Key_Return)
    app.processEvents()
    assert w.dialog is None and len(w.doc.features) == n + 1 and w.doc.features[-1]["type"] == "fillet"


def test_shift_enter_accepts_and_starts_another_with_the_same_settings():
    app, w, vp = _window()
    d = _fillet_with_edge(w, vp, app, radius=3.0)
    d._set("tangent", False)
    _key(vp, Qt.Key_Return, Qt.ShiftModifier)
    app.processEvents()
    app.processEvents()
    assert w.doc.features[-1]["type"] == "fillet"
    d2 = w.dialog
    assert d2 is not None and d2 is not d and d2.ftype == "fillet" and d2.is_new
    p = d2.feature["params"]
    assert p["radius"] == 3.0 and p["tangent"] is False and p["edges"] == []      # same settings, nothing picked
    w.cancel_dialog()


def test_a_new_fillet_starts_with_the_last_ones_size():
    app, w, vp = _window()
    _fillet_with_edge(w, vp, app, radius=2.5)
    w.dialog.accept()
    app.processEvents()
    w.start_feature("fillet")
    assert w.dialog.feature["params"]["radius"] == 2.5 and w.dialog.feature["params"]["edges"] == []
    w.cancel_dialog()
    w.start_feature("chamfer")                                  # (a chamfer has its own: still the default)
    assert w.dialog.feature["params"]["distance"] != 2.5
    w.cancel_dialog()


def test_a_sketch_fillet_starts_with_the_last_radius_typed():
    from test_drag_point_snap_117 import VP, _Ev, _screen, _sketcher
    from freeshape.sketch import Sketch
    from freeshape.ui.sketcher import Sketcher
    sk = Sketch()
    a, b, c = sk.add_point(0, 0), sk.add_point(20, 0), sk.add_point(20, 20)
    sk.add_line(a, b)
    sk.add_line(b, c)
    s = _sketcher(sk)
    prompts = []
    s._prompt = lambda vp, uv, label, initial, apply, **k: prompts.append((initial, apply))
    s.set_tool("sk_fillet")
    s.mouse_press(VP, *_screen((20, 0)), _Ev())
    first = prompts[-1][0]
    prompts[-1][1](1.75)                                        # typed 1.75
    assert Sketcher.LAST_SIZES["sk_fillet"] == 1.75 and first != 1.75
    s.mouse_press(VP, *_screen((0, 0)), _Ev())
    assert prompts[-1][0] == 1.75
