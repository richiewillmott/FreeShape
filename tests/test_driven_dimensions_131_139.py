"""#139 / #131: driven (reference) dimensions, as Onshape. A dimension that repeats a size the sketch already sets goes
in driven — grey, showing the size and following it, holding nothing — instead of locking the sketch; right-click
switches a dimension between driving and driven. And a repeated dimension no longer counts as fixing one more
freedom (the sketch said "fully defined" with its height still free)."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402
import pytest  # noqa: E402

from freeshape.sketch import Sketch  # noqa: E402
from test_drag_point_snap_117 import VP, _Ev, _screen, _sketcher  # noqa: E402


def _rectangle():
    """The issue's steps 1: a corner rectangle drawn with the rectangle tool from (0, 0) to (40, 30)."""
    s = _sketcher(Sketch())
    s.set_tool("rect")
    for uv in ((0, 0), (40, 30)):
        s.mouse_press(VP, *_screen(uv), _Ev())
        s.mouse_release(VP, *_screen(uv), _Ev(), False)
    lines = {k: e for k, e in s.sk.entities.items() if e["type"] == "line"}

    def mid(k):
        return (s.sk.P(lines[k]["p1"]) + s.sk.P(lines[k]["p2"])) / 2
    bottom = min(lines, key=lambda k: mid(k)[1])
    top = max(lines, key=lambda k: mid(k)[1])
    return s, bottom, top


def _width(sk):
    xs = [v[0] for k, v in sk.points.items() if k != "origin"]
    return max(xs) - min(xs)


def test_the_issues_steps_the_second_width_goes_in_driven_and_the_first_still_resizes():
    s, bottom, top = _rectangle()
    c1 = s._create_dimension(bottom, None, np.array([20.0, -5.0]))
    assert c1 is not None and not c1.get("driven")
    s.flashed.clear()
    c2 = s._create_dimension(top, None, np.array([20.0, 35.0]), VP)
    assert c2 is not None and c2["driven"] and s.flashed                  # in, as a reference, and said so
    assert s.sk.status["dof"] == 1                                        # the height is still free
    c1["value"] = 60.0                                                    # step 4: type 60 in the bottom one
    assert s.sk.solve() and not s.sk.status.get("bad")
    assert _width(s.sk) == pytest.approx(60)
    assert c2["value"] == pytest.approx(60)                               # the grey one follows


def test_a_repeated_dimension_no_longer_says_fully_defined():
    s, bottom, top = _rectangle()
    s.sk.add_constraint("distance", bottom, value=40.0)
    s.sk.add_constraint("distance", top, value=40.0)                      # (as files made before this have)
    s.sk.solve()
    assert s.sk.status["dof"] == 1


def test_right_click_switches_driving_and_driven():
    s, bottom, top = _rectangle()
    c1 = s._create_dimension(bottom, None, np.array([20.0, -5.0]))
    c2 = s._create_dimension(top, None, np.array([20.0, 35.0]), VP)
    s.flashed.clear()
    assert not s.set_driven(c2["id"], False, VP) and c2["driven"] and s.flashed   # bottom still drives: refused
    assert s.set_driven(c1["id"], True, VP) and c1["driven"]
    assert s.set_driven(c2["id"], False, VP) and not c2.get("driven")            # now the top one can drive
    c2["value"] = 25.0
    assert s.sk.solve() and _width(s.sk) == pytest.approx(25) and c1["value"] == pytest.approx(25)
    s.undo()
    s.undo()
    k1 = next(k for k in s.sk.constraints if k["id"] == c1["id"])
    assert not k1.get("driven")                                                  # undo puts it back


def test_a_driven_dimension_cant_be_typed_into():
    s, bottom, top = _rectangle()
    s._create_dimension(bottom, None, np.array([20.0, -5.0]))
    c2 = s._create_dimension(top, None, np.array([20.0, 35.0]), VP)
    s.flashed.clear()
    s.edit_dimension(VP, c2)
    assert s._editor is None and s.flashed


def test_driven_dimensions_measure_every_kind():
    sk = Sketch()
    a, b = sk.add_point(0, 0), sk.add_point(30, 40)
    ln = sk.add_line(a, b)
    circ = sk.add_circle(sk.add_point(5, 5), 7)
    cs = [sk.add_constraint("distance", ln, value=1.0), sk.add_constraint("hdistance", a, b, value=1.0),
          sk.add_constraint("vdistance", a, b, value=1.0), sk.add_constraint("diameter", circ, value=1.0),
          sk.add_constraint("radius", circ, value=1.0)]
    for c in cs:
        c["driven"] = True
    assert sk.solve()
    assert [c["value"] for c in cs] == pytest.approx([50, 30, 40, 14, 7])
    assert sk.points[b] == [30.0, 40.0]                                   # nothing moved
