"""The view cube menu's display options, as in Onshape: dimetric / trimetric views, previous view, zoom to window,
named views, perspective, render modes, hidden / tangent edges, high quality and boundary edges."""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402
import pytest  # noqa: E402

from freeshape import kernel as K  # noqa: E402
from freeshape.document import Document  # noqa: E402
from freeshape.ui.camera import Camera, STANDARD_VIEWS, basis  # noqa: E402


def test_edge_classes_tangent_and_boundary():
    from OCP.BRepFilletAPI import BRepFilletAPI_MakeFillet
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    box = BRepPrimAPI_MakeBox(20, 10, 5).Shape()
    mk = BRepFilletAPI_MakeFillet(box)
    mk.Add(2.0, K.edges(box)[0])
    cls = K.edge_classes(mk.Shape())
    assert len(cls) == len(K.edges(mk.Shape()))
    assert cls.count("tangent") == 2 and "boundary" not in cls       # the fillet's two edges meet smoothly
    assert K.edge_classes(K.faces(box)[0]) == ["boundary"] * 4      # a lone face: all its edges are open


@pytest.mark.parametrize("persp", [False, True])
def test_screen_point_and_ray_agree(persp):
    """A world point drawn at (sx, sy) lies on the pick ray through (sx, sy), in both projections."""
    c = Camera()
    c.w, c.h, c.scale = 800, 600, 0.2
    c.R = basis(np.array(STANDARD_VIEWS["Trimetric"][0], float), np.array([0, 0, 1.0]))
    c.target = np.array([5.0, -3.0, 2.0])
    c.perspective = persp
    for p in (np.array([10.0, 4.0, 7.0]), np.array([-20.0, 15.0, -4.0])):
        sx, sy, z = c.to_screen(p)
        o, d = c.ray(sx, sy)
        t = float((p - o) @ d)
        assert np.linalg.norm(o + t * d - p) < 1e-6
        assert c.view_z_of_t(t, d) == pytest.approx(z, abs=1e-6)
    if persp:          # things nearer the eye look bigger
        near, far = c.target + c.R[2] * 20, c.target - c.R[2] * 20
        off = c.R[0] * 10
        w_near = c.to_screen(near + off)[0] - c.to_screen(near)[0]
        w_far = c.to_screen(far + off)[0] - c.to_screen(far)[0]
        assert w_near > w_far


def _window():
    from test_ui_fixes import _cross_doc, _window as win
    doc, _ = _cross_doc()
    app, w = win(doc)
    for k, v in w.DISPLAY_DEFAULTS.items():          # don't depend on display settings saved on this machine
        w.set_display(k, v, save=False)
    return app, w, doc


def test_cube_menu_has_the_onshape_options():
    from PySide6.QtWidgets import QMenu
    app, w, _doc = _window()
    m = QMenu()
    w._fill_cube_menu(m)
    texts = [a.text() for a in m.actions() if a.text()]
    for t in ("Isometric", "Dimetric", "Trimetric", "Graphics preferences…", "Named views…", "Previous view",
              "Zoom to fit", "Zoom to window", "Perspective view", "Orient normal to sketch on edit",
              "Shaded with edges", "Hidden edges removed", "Tangent edges visible", "View in high quality",
              "Highlight boundary edges", "Show seam edges", "Section view…"):
        assert t in texts, t
    render = next(a.menu() for a in m.actions() if a.text() == "Shaded with edges")
    assert [a.text() for a in render.actions()] == ["Shaded with edges", "Shaded without edges", "Unshaded",
                                                    "Translucent"]
    w.set_display("render_mode", "translucent", save=False)
    m2 = QMenu()
    w._fill_cube_menu(m2)
    texts2 = [a.text() for a in m2.actions()]
    assert "Translucent" in texts2 and "Hidden edges removed" not in texts2      # as Onshape: no hidden edges
    w.set_display("render_mode", "shaded_edges", save=False)


def test_display_options_set_the_viewport_and_regroup_edges():
    app, w, _doc = _window()
    vp = w.viewport
    for key, val in (("render_mode", "unshaded"), ("hidden_edges", "visible"), ("tangent_edges", "phantom"),
                     ("highlight_boundary", True)):
        w.set_display(key, val, save=False)
        assert getattr(vp, key) == val
    b = vp._batch
    assert b["nedge"] > 0 and {"Et", "Eb", "nEt", "nEb"} <= set(b)
    w.set_display("perspective", True, save=False)
    assert vp.cam.perspective
    w.set_display("orient_on_sketch", False, save=False)
    assert w.orient_on_sketch is False
    n0 = vp._batch["ntri"]
    w.set_display("high_quality", True, save=False)
    assert vp._batch["ntri"] >= n0
    for key, val in w.DISPLAY_DEFAULTS.items():
        w.set_display(key, val, save=False)


def test_seam_edges_are_kept_apart_and_shown_on_request(tmp_path, monkeypatch):
    """#119: a cylinder's seam isn't drawn or pickable, but View ▸ Display ▸ Show seam edges draws it."""
    cyl = K.cylinder(np.zeros(3), np.array([0, 0, 1.0]), 10, 20)
    seams = K.seam_edge_indices(cyl)
    assert len(seams) == 1
    m = K.tessellate(cyl)
    (i,) = seams
    assert len(m.edge_polys[i]) == 0                               # still not an edge you can pick
    assert set(m.seam_polys) == {i} and len(m.seam_polys[i]) >= 2
    sp = m.seam_polys[i]
    assert np.allclose(np.hypot(sp[:, 0], sp[:, 1]), 10, atol=1e-3)   # on the round face, top to bottom
    assert np.ptp(sp[:, 2]) == pytest.approx(20, abs=1e-3)
    M = np.hstack([np.eye(3), [[5.0], [0], [0]]])
    assert np.allclose(K._moved_mesh(m, M).seam_polys[i], sp + [5, 0, 0])   # a moved copy moves them too
    K.save_meshes([m], str(tmp_path / "x.mesh.npz"))                # a STEP file's saved meshes keep them
    (back,) = K.load_step_meshes(str(tmp_path / "x"), [(cyl,)])
    assert set(back.seam_polys) == {i} and np.allclose(back.seam_polys[i], sp)
    from freeshape.ui.viewport import Viewport
    groups = Viewport._edge_groups(m)
    assert len(groups["Es"]) == 2 * (len(sp) - 1) and len(groups["E"]) > 0

    app, w, _doc = _window()
    vp = w.viewport
    assert vp.show_seams is False
    drawn = []
    real = vp._draw_edge_batch
    vp._draw_edge_batch = lambda key="E", keep=None: drawn.append(key)
    import freeshape.ui.viewport as VPM

    class NoGL:                                                    # only which edge kinds it draws matters here
        def __getattr__(self, name):
            return 0 if name.startswith("GL_") else (lambda *a: None)
    monkeypatch.setattr(VPM, "GL", NoGL())
    try:
        vp._draw_model_edges()
        assert "Es" not in drawn
        w.set_display("show_seams", True, save=False)
        assert vp.show_seams
        drawn.clear()
        vp._draw_model_edges()
        assert "Es" in drawn
    finally:
        vp._draw_edge_batch = real
        w.set_display("show_seams", False, save=False)


def test_previous_view_and_zoom_to_window():
    import time
    app, w, _doc = _window()
    vp = w.viewport

    def settle():
        for _ in range(200):
            app.processEvents()
            if vp._anim is None:
                return
            time.sleep(0.01)
    end = time.time() + 0.3                                    # let the window's start-up view settle
    while time.time() < end:
        app.processEvents()
        time.sleep(0.01)
    vp.set_standard_view("Front", animate=False)
    front = vp.cam.state()
    vp.set_standard_view("Top", animate=False)
    top = vp.cam.state()
    vp.zoom_to_rect(100, 100, 300, 250, animate=False)
    assert vp.cam.scale < top[2]                               # zoomed in on the box
    assert vp.previous_view()
    settle()
    assert np.allclose(vp.cam.R, top[1]) and vp.cam.scale == pytest.approx(top[2])
    assert vp.previous_view()
    settle()
    assert np.allclose(vp.cam.R, front[1])


def test_named_views_are_saved_in_the_file():
    doc = Document()
    doc.named_views["Detail"] = {"target": [1.0, 2.0, 3.0], "R": np.eye(3).tolist(), "scale": 0.1,
                                 "perspective": True}
    path = os.path.join(tempfile.mkdtemp(), "nv.fshape")
    doc.save(path)
    assert Document.load(path).named_views == doc.named_views
