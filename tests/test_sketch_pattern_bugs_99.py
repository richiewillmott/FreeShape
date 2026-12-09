"""#99 follow-ups on live sketch patterns: the filled areas follow a drag; with the pattern line's length deleted,
dragging the original, a copy or the line keeps the pattern whole; a click on one of the lines being patterned
places the start point there instead of taking it as the direction; the count box steps with the mouse wheel."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402

from freeshape import sketch_ops as OPS  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402


def _rect(s, x, y, w, h):
    p = [s.add_point(x, y), s.add_point(x + w, y), s.add_point(x + w, y + h), s.add_point(x, y + h)]
    ls = [s.add_line(a, b) for a, b in zip(p, p[1:] + p[:1])]
    for i, t in enumerate(("horizontal", "vertical", "horizontal", "vertical")):
        s.add_constraint(t, ls[i])
    return ls


def _pattern_whole(s, line):
    """Every copied point sits its number of steps along the pattern line from its original."""
    e = s.entities[line]
    step = s.P(e["p2"]) - s.P(e["p1"])
    return max(float(np.linalg.norm(s.P(k["refs"][1]) - s.P(k["refs"][0]) - k["value"][0] * step))
               for k in s.constraints if k["type"] == "pattern")


def _drag(s, pid, to):
    s.points[pid] = [float(v) for v in to]
    return s.solve(weights={(pid, 0): 1e3, (pid, 1): 1e3})


def _pattern_without_length():
    s = Sketch()
    src = _rect(s, 0, 0, 20, 30)
    s.solve()
    OPS.linear_pattern(s, src, (0, -1), 3, 40.0)
    (line,) = OPS.pattern_lines(s)
    s.delete([next(k["id"] for k in s.constraints if k["type"] == "distance" and k["refs"] == [line])])
    assert s.solve()
    return s, src, line


def test_with_its_length_deleted_dragging_the_line_end_or_a_copy_moves_the_pattern():
    s, src, line = _pattern_without_length()
    e = s.entities[line]
    assert _drag(s, e["p2"], s.P(e["p2"]) + [30, -10]) and _pattern_whole(s, line) < 1e-6
    assert np.allclose(s.P(e["p2"]) - s.P(e["p1"]), [30, -50], atol=0.05)
    cp = OPS.pattern_lines(s)[line]["copies"][0]
    corner = s.entities[cp]["p1"]
    before = s.P(e["p2"]) - s.P(e["p1"])
    assert _drag(s, corner, s.P(corner) + [10, 0]) and _pattern_whole(s, line) < 1e-6
    assert np.linalg.norm((s.P(e["p2"]) - s.P(e["p1"])) - before) > 5      # (before, a copy wouldn't move at all)


def test_with_its_length_deleted_dragging_the_original_keeps_the_pattern_whole():
    s, src, line = _pattern_without_length()
    e = s.entities[line]
    step0 = s.P(e["p2"]) - s.P(e["p1"])
    assert _drag(s, s.entities[src[0]]["p1"], [5, 5]) and _pattern_whole(s, line) < 1e-6
    assert np.linalg.norm((s.P(e["p2"]) - s.P(e["p1"])) - step0) < 3     # the step barely changes


def test_a_big_new_spacing_still_solves_and_leaves_the_original():
    s = Sketch()
    c = s.add_circle(s.add_point(20, 0), 3.0)
    OPS.linear_pattern(s, [c], (1, 0), 4, 10)
    next(k for k in s.constraints if k["type"] == "distance")["value"] = 200
    assert s.solve()
    assert np.linalg.norm(s.P(s.entities[c]["c"]) - [20, 0]) < 0.01


def test_a_line_being_patterned_is_not_taken_as_the_direction():
    from test_sketch_quick_tools import _sketcher
    sk = _sketcher()
    src = _rect(sk.sk, 0, 0, 20, 30)
    other = sk.sk.add_line(sk.sk.add_point(50, 0), sk.sk.add_point(50, 30))
    sel = list(src)
    assert sk._line_direction(src[1], np.array([20.0, 15.0]), sel) is None
    assert sk._line_direction(other, np.array([50.0, 40.0]), sel) is not None


def test_the_count_box_steps_with_the_mouse_wheel():
    from PySide6.QtWidgets import QApplication
    from freeshape.ui.sketcher import _ValueBox, step_wheel
    QApplication.instance() or QApplication([])
    ed = _ValueBox()
    ed.wheel_step, ed.wheel_min = 1, 2
    seen = []
    ed.textEdited.connect(seen.append)
    ed.setText("3")
    step_wheel(ed, 120)
    assert ed.text() == "4" and seen == ["4"]
    for _ in range(5):
        step_wheel(ed, -120)
    assert ed.text() == "2"                                   # never below the minimum


def test_the_filled_areas_follow_a_drag():
    from test_nav import _window
    app, w, vp = _window()
    fid = next(f["id"] for f in w.doc.features if f["type"] == "sketch")
    w.start_sketch(edit_fid=fid)
    app.processEvents()
    sk = w.sketcher
    before = next(ms for f_, _sr, ms in vp.sketches if f_ == fid)
    corner = next(k for k, v in sk.sk.points.items() if k != "origin" and np.allclose(v, [40, 30]))
    sk.sk.points[corner] = [60.0, 50.0]
    sk.sk.solve(weights={(corner, 0): 1e3, (corner, 1): 1e3})
    w._live_regions_next = 0.0
    w._sketch_changed(False)                                  # (a drag step: not the final one)
    after = next(ms for f_, _sr, ms in vp.sketches if f_ == fid)
    assert after is not before
    assert max(float(m.verts[:, :2].max()) for m in after) > max(float(m.verts[:, :2].max()) for m in before) + 5
