"""Live circular sketch patterns: two construction lines from the centre (to the first item, and one step further
round) with an angle dimension between them drive the copies, each tied to its original by a "cpattern"
constraint. Change the angle, the count, the original or the centre and the copies follow — and the original
stays where it is (for linear patterns too)."""
import math
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402

from freeshape import sketch_ops as OPS  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402
from test_sketch_pattern_live import _paint, _rect, _regions  # noqa: E402
from test_sketch_quick_tools import VP, _Ev, _sketcher, _type  # noqa: E402


def _angles(sk, ids, centre=(0.0, 0.0)):
    out = []
    for e in ids:
        q = sk.P(sk.entities[e]["c"]) - np.asarray(centre, float)
        out.append(round(math.degrees(math.atan2(q[1], q[0]))) % 360)
    return sorted(out)


def _pattern(count=6, angle=360.0):
    sk = Sketch()
    c = sk.add_circle(sk.add_point(20, 0), 3.0)
    new = OPS.circular_pattern(sk, [c], (0, 0), count, angle)
    (line,) = OPS.pattern_lines(sk)
    return sk, c, new, line


def _angle_dim(sk):
    return next(k for k in sk.constraints if k["type"] == "angle")


def _copies(sk, line):
    return OPS.pattern_lines(sk)[line]["copies"]


def test_six_round_evenly_driven_by_an_angle_between_two_lines():
    sk, c, new, line = _pattern()
    assert len(new) == 5 and sk.status["ok"]
    assert _angles(sk, [c] + new) == [0, 60, 120, 180, 240, 300]
    pat = OPS.pattern_lines(sk)[line]
    assert pat["kind"] == "circular" and pat["count"] == 6 and pat["full"]
    assert sk.entities[line]["construction"] and sk.entities[pat["line2"]]["construction"]
    assert abs(_angle_dim(sk)["value"] - 60) < 1e-9
    assert sum(k["type"] == "cpattern" for k in sk.constraints) == 5


def test_changing_the_angle_turns_the_copies_and_the_original_stays():
    for target, want in ((30.0, [30, 60, 90, 120, 150]), (170.0, [130, 150, 170, 320, 340])):
        sk, c, new, line = _pattern()
        _angle_dim(sk)["value"] = target
        sk.solve()
        assert sk.status["ok"]
        assert np.linalg.norm(sk.P(sk.entities[c]["c"]) - [20, 0]) < 0.01
        assert _angles(sk, new) == want


def test_a_new_count_keeps_the_angle_it_spans():
    sk, c, new, line = _pattern()
    OPS.set_pattern_counts(sk, line, count=4)                    # all the way round: 90° apart
    assert _angles(sk, [c] + _copies(sk, line)) == [0, 90, 180, 270] and sk.status["ok"]
    assert abs(_angle_dim(sk)["value"] - 90) < 1e-6
    sk, c, new, line = _pattern(count=4, angle=90.0)             # 0, 30, 60, 90
    assert _angles(sk, [c] + new) == [0, 30, 60, 90]
    OPS.set_pattern_counts(sk, line, count=3)                    # still over 90°: 45° apart
    assert _angles(sk, [c] + _copies(sk, line)) == [0, 45, 90]


def test_the_copies_follow_the_original():
    sk, c, new, line = _pattern()
    pc = sk.entities[c]["c"]
    sk.points[pc] = [30.0, 0.0]
    sk.solve(weights={(pc, 0): 1e3, (pc, 1): 1e3})              # (as dragging it does)
    assert np.allclose(sk.P(pc), [30, 0], atol=1e-6) and sk.status["ok"]
    assert all(abs(np.linalg.norm(sk.P(sk.entities[e]["c"])) - 30) < 1e-4 for e in new)
    assert _angles(sk, new) == [60, 120, 180, 240, 300]
    sk.entities[c]["r"] = 5.0                                    # (a new radius: the copies take it, not the
    sk.solve()                                                   # other way round)
    assert abs(sk.entities[c]["r"] - 5.0) < 0.01
    assert all(abs(sk.entities[e]["r"] - sk.entities[c]["r"]) < 1e-6 for e in new)


def test_a_centre_on_a_sketch_point_is_used_and_moving_it_turns_the_copies_about_it():
    sk = Sketch()
    hub = sk.add_circle(sk.add_point(50, 50), 10.0)
    centre = sk.entities[hub]["c"]
    bolt = sk.add_circle(sk.add_point(70, 50), 2.0)
    new = OPS.circular_pattern(sk, [bolt], (50, 50), 4, 360, centre_point=centre)
    (line,) = OPS.pattern_lines(sk)
    assert sk.entities[line]["p1"] == centre
    sk.points[centre] = [0.0, 0.0]
    sk.solve(weights={(centre, 0): 1e3, (centre, 1): 1e3})
    assert sk.status["ok"]
    # the original bolt stays at (70, 50); its copies are it turned about the centre where it is now
    assert np.allclose(sk.P(sk.entities[bolt]["c"]), [70, 50], atol=0.01)
    assert sorted(tuple(np.round(sk.P(sk.entities[e]["c"]), 1) + 0.0) for e in new) == \
        [(-70.0, -50.0), (-50.0, 70.0), (50.0, -70.0)]


def test_spokes_from_the_centre_and_a_rectangle_round_it():
    sk = Sketch()
    spoke = sk.add_line(sk.add_point(0, 0), sk.add_point(10, 0))
    new = OPS.circular_pattern(sk, [spoke], (0, 0), 4, 360)
    ends = sorted(tuple(np.round(sk.P(sk.entities[e]["p2"]), 3) + 0.0) for e in new)
    assert ends == [(-10.0, 0.0), (0.0, -10.0), (0.0, 10.0)]
    sk = Sketch()
    _rect(sk, 20, -2, 6, 4)
    OPS.circular_pattern(sk, [e for e in sk.entities if sk.entities[e]["type"] == "line"], (0, 0), 8, 360)
    assert sk.status["ok"] and _regions(sk) == 8


def test_clockwise_over_part_of_a_turn():
    sk = Sketch()
    c = sk.add_circle(sk.add_point(10, 0), 1.0)
    new = OPS.circular_pattern(sk, [c], (0, 0), 3, -90)
    assert _angles(sk, [c] + new) == [0, 270, 315]


def test_it_survives_save_and_the_count_can_still_change():
    sk, c, new, line = _pattern()
    again = Sketch.from_dict(sk.to_dict())
    assert OPS.pattern_lines(again)[line]["kind"] == "circular"
    OPS.set_pattern_counts(again, line, count=3)
    assert _angles(again, [c] + _copies(again, line)) == [0, 120, 240]


def test_deleting_a_line_leaves_free_copies():
    sk, c, new, line = _pattern()
    sk.delete([line])
    assert not OPS.pattern_lines(sk) and all(e in sk.entities for e in new)
    assert not any(k["type"] == "cpattern" for k in sk.constraints)


def test_a_linear_patterns_original_stays_when_its_spacing_changes():
    sk = Sketch()
    c = sk.add_circle(sk.add_point(20, 0), 3.0)
    new = OPS.linear_pattern(sk, [c], (1, 0), 4, 10)
    next(k for k in sk.constraints if k["type"] == "distance")["value"] = 20
    sk.solve()
    assert np.linalg.norm(sk.P(sk.entities[c]["c"]) - [20, 0]) < 0.01
    assert [round(float(sk.P(sk.entities[e]["c"])[0]), 2) for e in new] == [40, 60, 80]


def test_the_count_label_sits_past_the_second_line_and_a_click_changes_it():
    s = _sketcher()
    c = s.sk.add_circle(s.sk.add_point(20, 0), 3.0)
    OPS.circular_pattern(s.sk, [c], (0, 0), 6, 360)
    (line,) = OPS.pattern_lines(s.sk)
    _paint(s)
    assert sorted(k for k in s._dim_rects if k.startswith("pat:")) == [f"pat:{line}:1"]
    assert not any(str(rid).startswith("cpat") for _r, rid in s._glyph_rects)
    r = s._dim_rects[f"pat:{line}:1"]
    s.mouse_press(VP, r.center().x(), r.center().y(), _Ev())
    assert s._editor is not None
    _type(s, "4")
    assert len([e for e in s.sk.entities.values() if e["type"] == "circle"]) == 4
    assert _angles(s.sk, [c] + OPS.pattern_lines(s.sk)[line]["copies"]) == [0, 90, 180, 270]
