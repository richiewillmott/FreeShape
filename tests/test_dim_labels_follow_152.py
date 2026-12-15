"""#152: a dimension's label comes along when what it measures is moved or resized."""
import numpy as np
import pytest

from freeshape.sketch import Sketch


def _circle(d=40.0, at=(0.0, 0.0)):
    sk = Sketch()
    c = sk.add_point(*at)
    circ = sk.add_circle(c, d / 2)
    dim = sk.add_constraint("diameter", circ, value=d)
    dim["pos"] = [at[0] + 30.0, at[1] + 30.0]
    sk.solve()
    return sk, c, circ, dim


def test_label_moves_with_its_circle():
    sk, c, circ, dim = _circle()
    sk.points[c] = [100.0, -50.0]
    sk.solve()
    assert dim["pos"] == pytest.approx([130.0, -20.0])


def test_label_keeps_its_gap_when_the_circle_shrinks():
    sk, c, circ, dim = _circle()
    gap = np.hypot(30, 30) - 20.0
    dim["value"] = 0.02
    sk.solve()
    pos = np.array(dim["pos"])
    assert np.linalg.norm(pos) == pytest.approx(0.01 + gap, abs=1e-6)
    assert pos[0] == pytest.approx(pos[1])          # still on the same side


def test_label_inside_the_circle_scales_with_it():
    sk, c, circ, dim = _circle()
    dim["pos"] = [5.0, 0.0]
    sk.solve()
    dim["value"] = 80.0
    sk.solve()
    assert dim["pos"] == pytest.approx([10.0, 0.0])


def test_distance_label_moves_with_its_line():
    sk = Sketch()
    a, b = sk.add_point(0, 0), sk.add_point(50, 0)
    ln = sk.add_line(a, b)
    dim = sk.add_constraint("hdistance", a, b, value=50.0)
    dim["pos"] = [25.0, 15.0]
    sk.solve()
    sk.points[a] = [0.0, 40.0]
    sk.points[b] = [50.0, 40.0]
    sk.solve()
    assert dim["pos"] == pytest.approx([25.0, 55.0])
    assert ln in sk.entities


def test_an_old_file_keeps_its_labels_where_they_were():
    sk, c, circ, dim = _circle(at=(10.0, 10.0))
    d = sk.to_dict()
    for k in d["constraints"]:
        k.pop("at", None)                          # saved before #152
    old = Sketch.from_dict(d)
    old.solve()
    k = next(k for k in old.constraints if k["type"] == "diameter")
    assert k["pos"] == pytest.approx([40.0, 40.0])
    old.points[c] = [20.0, 10.0]                   # … and from then on they follow
    old.solve()
    assert k["pos"] == pytest.approx([50.0, 40.0])


def test_a_label_that_was_never_placed_is_left_alone():
    sk = Sketch()
    c = sk.add_point(0, 0)
    circ = sk.add_circle(c, 10.0)
    dim = sk.add_constraint("radius", circ, value=10.0)
    sk.points[c] = [5.0, 5.0]
    sk.solve()
    assert "pos" not in dim and "at" not in dim


def test_dragging_a_circle_in_the_sketcher_brings_its_label():
    import os
    import sys
    sys.path.insert(0, os.path.dirname(__file__))
    from test_drag_point_snap_117 import _drag, _sketcher
    sk = Sketch()
    c = sk.add_point(10, 10)
    circ = sk.add_circle(c, 5)
    dim = sk.add_constraint("diameter", circ, value=10)
    dim["pos"] = [20.0, 20.0]
    s = _sketcher(sk)
    _drag(s, (10, 10), (30, 14))                     # the centre
    k = next(k for k in s.sk.constraints if k["id"] == dim["id"])
    C = np.array(s.sk.points[c])
    assert np.array(k["pos"]) - C == pytest.approx([10.0, 10.0], abs=1e-6)
    s.undo()
    k = next(k for k in s.sk.constraints if k["id"] == dim["id"])
    assert k["pos"] == pytest.approx([20.0, 20.0])
