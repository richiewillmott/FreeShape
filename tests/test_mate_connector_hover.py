"""#87: the Mate connector dialog, as Onshape's — the face under the mouse shows every place a connector can go
on it; a click on the face puts it at the place nearest the click; Shift over a face locks it so you can move to a
place and click it."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402

from freeshape import kernel as K  # noqa: E402


def _open():
    from test_nav import _window
    app, w, vp = _window()
    w.show()
    pid = next(iter(w.doc.state.parts))
    shape = w.doc.state.parts[pid].shape
    top = next(i for i, f in enumerate(K.faces(shape)) if K.face_info(f).get("n") and K.face_info(f)["n"][2] > .99)
    w.start_feature("mate_connector")
    app.processEvents()
    return app, w, vp, w.dialog, pid, top


def test_hovering_a_face_shows_its_places_and_a_click_takes_the_nearest():
    from freeshape.ui.viewport import Pick
    app, w, vp, d, pid, top = _open()
    d._mc_hovered(Pick("face", (pid, top)))
    hov = [k for (k, _g) in d.overlays() if k[0] == "_mc_hover"]
    assert len(hov) >= 5                                   # corners, edge middles, centre … of the top face
    on, cands = d._mc_hover
    # a click on the face near its corner at (40, 30): the connector goes on that corner, not the default place
    want = min(range(len(cands)), key=lambda k: np.linalg.norm(cands[k]["o"] - np.array([40, 30, 10.0])))
    sx, sy, _ = vp.cam.to_screen(np.array([39.0, 29.0, 10.0]))
    vp.last_click = (float(sx), float(sy))
    d.handle_pick(Pick("face", (pid, top)))
    p = d.feature["params"]
    assert p["on"]["kind"] == "face" and p["point"] == want
    assert np.allclose(d._mc_candidates()[p["point"]]["o"], [40, 30, 10])
    w.cancel_dialog()


def test_shift_locks_the_hovered_face_and_a_place_can_be_clicked():
    from PySide6.QtCore import QEvent, Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtWidgets import QApplication
    from freeshape.ui.viewport import Pick
    app, w, vp, d, pid, top = _open()
    d._mc_hovered(Pick("face", (pid, top)))
    vp.underMouse = lambda: True                           # (the mouse is over the view)
    QApplication.sendEvent(vp, QKeyEvent(QEvent.KeyPress, Qt.Key_Shift, Qt.ShiftModifier))
    assert d._mc_lock
    d._mc_hovered(None)                                    # moving off the face doesn't lose it while locked
    assert d._mc_hover is not None
    d.handle_pick(Pick("overlay", ("_mc_hover", 2)))
    assert d.feature["params"]["on"]["kind"] == "face" and d.feature["params"]["point"] == 2
    QApplication.sendEvent(vp, QKeyEvent(QEvent.KeyRelease, Qt.Key_Shift, Qt.NoModifier))
    app.processEvents()
    assert not d._mc_lock
    w.cancel_dialog()
