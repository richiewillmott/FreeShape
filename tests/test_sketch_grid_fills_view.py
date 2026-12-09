"""#108: the sketch grid covers all of the sketch plane the view shows — tilted and zoomed out too — instead of a
square around the middle of the screen that left the corners empty."""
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


def _covers(s, vp):
    """Does the grid reach every screen corner's spot on the sketch plane (where the plane is in view there)?"""
    lines = s.grid_lines(vp)
    pts = lines.reshape(-1, 2)
    lo, hi = pts.min(0), pts.max(0)
    cam = vp.cam
    for x, y in ((0, 0), (cam.w, 0), (cam.w, cam.h), (0, cam.h)):
        w = None
        o, d = cam.ray(x, y)
        den = float(d @ s.plane.normal)
        if abs(den) > 1e-9:
            t = float((s.plane.origin - o) @ s.plane.normal) / den
            if not cam.perspective or t > 0:
                w = o + t * d
        if w is None:
            continue
        u, v = s.plane.to_local(w)
        if not (lo[0] - 1e-6 <= u <= hi[0] + 1e-6 and lo[1] - 1e-6 <= v <= hi[1] + 1e-6):
            return False, lines
    return True, lines


def test_square_on_it_fills_the_screen():
    s = _sketcher()
    cam = Camera()
    cam.R = basis(*STANDARD_VIEWS["Top"])
    ok, lines = _covers(s, _VP(cam))
    assert ok and 20 < len(lines) <= Sketcher.GRID_MAX_LINES + 4


def test_tilted_and_zoomed_out_it_still_reaches_the_corners():
    """The view in the issue: looking at the sketch plane at a steep slant, zoomed out."""
    s = _sketcher()
    cam = Camera()
    cam.R = basis(*STANDARD_VIEWS["Top"])
    cam.orbit(0, 150)                                          # about 70° over
    cam.orbit(60, 0)
    cam.scale *= 4
    ok, lines = _covers(s, _VP(cam))
    assert ok and len(lines) <= Sketcher.GRID_MAX_LINES + 4


def test_seen_in_perspective_to_the_horizon_it_stays_a_sensible_size():
    s = _sketcher()
    cam = Camera()
    cam.perspective = True
    cam.R = basis(*STANDARD_VIEWS["Front"])                    # looking along the Top plane: the horizon is on screen
    cam.orbit(0, 20)
    lines = s.grid_lines(_VP(cam))
    assert lines is not None and len(lines) <= Sketcher.GRID_MAX_LINES + 4
    span = np.ptp(lines.reshape(-1, 2), axis=0)
    assert span.max() > 60 * cam.scale * 20                    # well past the old square
