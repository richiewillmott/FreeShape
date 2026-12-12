"""The sketch grid while zooming and turning the view (reported by otaolafranc on #134): the squares' size changed in
sudden jumps of ten (zoom in one notch past a threshold and the screen filled with squares ten times smaller), and a
plane seen at a slant was crowded with lines a few pixels apart. Now the coarse lines always show and the fine ones
(a tenth of the step) fade in as they spread out on screen, and how far apart they are is measured as the plane is
seen."""
import math
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402

from freeshape import kernel as K  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402
from freeshape.ui.camera import Camera, STANDARD_VIEWS, basis  # noqa: E402
from freeshape.ui.sketcher import Sketcher  # noqa: E402


class _VP:
    def __init__(self, cam):
        self.cam = cam

    def width(self):
        return self.cam.w

    def height(self):
        return self.cam.h


def _sketcher():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    return Sketcher(K.std_plane("Top"), Sketch(), "f1", lambda *a: None)


def _camera(tilt_deg=0.0):
    cam = Camera()
    cam.R = basis(*STANDARD_VIEWS["Top"])
    t = math.radians(tilt_deg)
    cam.R = cam.R @ np.array([[1, 0, 0], [0, math.cos(t), -math.sin(t)], [0, math.sin(t), math.cos(t)]]).T
    return cam


def _step(lines):
    """The step between the lines along one direction (lines of constant u)."""
    us = sorted({round(float(a[0]), 9) for a, b in lines if abs(a[0] - b[0]) < 1e-9})
    return min(q - p for p, q in zip(us, us[1:]))


def _looks(s, vp):
    """What the grid looks like: {screen gap between lines, in pixels: how strongly drawn}, the lines of constant u."""
    out = {}
    px = s._grid_spacing(vp, s.plane.to_local(vp.cam.target))
    for lines, alpha in s.grid_layers(vp):
        out[round(px * _step(lines), 3)] = alpha
    return out


def test_zooming_in_notch_by_notch_never_jumps():
    """Zoom in by small steps through ten times: the grid's look (each line size's gap on screen and strength)
    changes only a little from one step to the next."""
    s = _sketcher()
    cam = _camera()
    vp = _VP(cam)
    scale = cam.scale
    prev = None
    for i in range(41):
        cam.scale = scale * 10 ** (-i / 20)                   # 20 steps per tenfold zoom, like wheel notches
        # what the eye sees: how many lines per pixel, each counted as strongly as it is drawn (the fine layer
        # leaves out every tenth line, where a coarse one is)
        look = sorted(_looks(s, vp).items())
        seen = sum(a * (0.9 if len(look) > 1 and g == look[0][0] else 1.0) / g for g, a in look)
        if prev is not None:
            assert 0.6 < seen / prev < 1.6, (i, prev, seen, look)
        prev = seen


def _gap_on_screen(s, cam, lines):
    """Pixels between neighbouring grid lines on screen at the middle of the view: the closer of the two directions."""
    u, v = s.plane.to_local(cam.target)

    def sc(a, b):
        return np.asarray(cam.to_screen(s.plane.to_world(a, b)), float)[:2]

    gaps = []
    for axis in (0, 1):
        vals = sorted({round(float(p[axis]), 9) for p, q in lines if abs(p[axis] - q[axis]) < 1e-9})
        step = min(y - x for x, y in zip(vals, vals[1:]))
        o = sc(u, v)
        along = sc(u, v + 1.0) - o if axis == 0 else sc(u + 1.0, v) - o        # (the lines' own direction)
        across = (sc(u + step, v) if axis == 0 else sc(u, v + step)) - o
        n = np.array([-along[1], along[0]]) / np.hypot(*along)
        gaps.append(abs(float(across @ n)))
    return min(gaps)


def test_lines_drawn_are_never_crowded():
    """Turned and zoomed every which way, the grid's lines are never drawn a few pixels apart."""
    s = _sketcher()
    for tilt in (0, 30, 60, 75, 85):
        cam = _camera(tilt)
        vp = _VP(cam)
        for i in range(12):
            cam.scale = 0.25 * 10 ** (-i / 6)
            lines = s.grid_lines(vp)
            gap = _gap_on_screen(s, cam, lines)
            assert gap >= 8 - 1e-6, (tilt, i, gap)                 # (Sketcher.GRID_MIN_PX)


def test_fine_lines_fade_in_as_they_spread_out():
    s = _sketcher()
    cam = _camera()
    vp = _VP(cam)
    seen = []
    for i in range(21):
        cam.scale = 0.25 * 10 ** (-i / 20)
        layers = s.grid_layers(vp)
        assert layers[0][1] == Sketcher.GRID_ALPHA            # the coarse lines: always fully drawn
        seen.append(layers[1][1] if len(layers) > 1 else 0.0)
    assert min(seen) < 0.2 * Sketcher.GRID_ALPHA and max(seen) == Sketcher.GRID_ALPHA
    assert any(0 < a < Sketcher.GRID_ALPHA for a in seen)     # in between: part drawn, not on or off


def test_a_slanted_plane_keeps_square_steps_and_fewer_lines():
    """At a steep slant, the plane's squares get a larger step instead of a smear of lines a few pixels apart."""
    s = _sketcher()
    flat, steep = _camera(0), _camera(80)
    flat.scale = steep.scale = 0.1
    fine_flat = min(_step(g) for g, a in s.grid_layers(_VP(flat)))
    fine_steep = min(_step(g) for g, a in s.grid_layers(_VP(steep)))
    assert fine_steep > fine_flat
    lines = s.grid_lines(_VP(steep))
    us = {round(float(a[0]), 9) for a, b in lines if abs(a[0] - b[0]) < 1e-9}
    vs = {round(float(a[1]), 9) for a, b in lines if abs(a[1] - b[1]) < 1e-9}
    assert _step(lines) == min(q - p for p, q in zip(sorted(vs), sorted(vs)[1:])) and len(us) > 1
