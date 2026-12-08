"""Live sketch linear patterns (issue #99): a construction line drives the direction and spacing, every copy is held
to its original by a pattern constraint, and the count ("×N" beside the line) can be changed afterwards."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402
from PySide6.QtGui import QImage, QPainter  # noqa: E402

from freeshape import kernel as K  # noqa: E402
from freeshape import sketch_ops as OPS  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402
from test_sketch_quick_tools import VP, _Ev, _sketcher, _type  # noqa: E402


def _rect(sk, x, y, w, h):
    p = [sk.add_point(x, y), sk.add_point(x + w, y), sk.add_point(x + w, y + h), sk.add_point(x, y + h)]
    return [sk.add_line(a, b) for a, b in zip(p, p[1:] + p[:1])]


def _regions(sk):
    return len(K.sketch_regions(K.std_plane("Top"), sk.curves()))


def _centres(sk, ids):
    return [tuple(np.round(sk.P(sk.entities[e]["c"]), 4) + 0.0) for e in ids]


def _length(sk, line):
    e = sk.entities[line]
    return float(np.linalg.norm(sk.P(e["p2"]) - sk.P(e["p1"])))


def _spacing_dim(sk, line):
    return next(c for c in sk.constraints if c["type"] == "distance" and c["refs"] == [line])


def test_the_direction_line_drives_the_copies():
    sk = Sketch()
    c = sk.add_circle(sk.add_point(0, 0), 2.0)
    sk.add_constraint("fix", sk.entities[c]["c"], value=[0.0, 0.0])
    new = OPS.linear_pattern(sk, [c], (1, 0), 3, 10.0)
    assert sk.status["ok"] and _centres(sk, new) == [(10.0, 0.0), (20.0, 0.0)]
    (line, pat), = OPS.pattern_lines(sk).items()
    assert sk.entities[line]["construction"] and pat["count"] == 3 and pat["copies"] == new
    assert abs(_length(sk, line) - 10.0) < 1e-9                  # its length is dimensioned
    _spacing_dim(sk, line)["value"] = 15.0
    sk.points[sk.entities[line]["p2"]] = [8.0, 6.0]               # (as if dragged round a little first)
    sk.add_constraint("vertical", line)
    sk.solve()
    assert sk.status["ok"]
    got = _centres(sk, new)
    assert got == [(0.0, 15.0), (0.0, 30.0)], got
    sk.add_constraint("radius", c, value=3.0)
    sk.solve()
    assert all(abs(sk.entities[e]["r"] - 3.0) < 1e-6 for e in new)


def test_dimension_between_copies_instead_of_the_line():
    sk = Sketch()
    c = sk.add_circle(sk.add_point(0, 0), 1.0)
    sk.add_constraint("fix", sk.entities[c]["c"], value=[0.0, 0.0])
    new = OPS.linear_pattern(sk, [c], (1, 0), 3, 10.0)
    line = next(iter(OPS.pattern_lines(sk)))
    sk.constraints.remove(_spacing_dim(sk, line))
    sk.add_constraint("horizontal", line)
    sk.add_constraint("distance", sk.entities[c]["c"], sk.entities[new[1]]["c"], value=16.0)
    sk.solve()
    assert sk.status["ok"] and abs(_length(sk, line) - 8.0) < 1e-6
    assert _centres(sk, new)[0] in ((8.0, 0.0), (-8.0, 0.0))


def test_counts_can_be_changed_and_a_direction_dropped():
    sk = Sketch()
    src = _rect(sk, 0, 0, 4, 2)
    OPS.linear_pattern(sk, src, (1, 0), 3, 10.0, direction2=(0, 1), count2=2, spacing2=5.0)
    line, pat = next(iter(OPS.pattern_lines(sk).items()))
    assert len(pat["copies"]) == 4 * 5 and _regions(sk) == 6
    OPS.set_pattern_counts(sk, line, count=4)
    assert _regions(sk) == 8 and sk.status["ok"]
    OPS.set_pattern_counts(sk, line, count2=1)                    # 1: the second row goes
    assert _regions(sk) == 4
    OPS.set_pattern_counts(sk, line, count=1, count2=3)           # just the second direction now
    assert _regions(sk) == 3 and sk.status["ok"]
    for bad in (0, -2):
        try:
            OPS.set_pattern_counts(sk, line, count=bad)
        except ValueError:
            continue
        raise AssertionError("accepted a count below 1")


def test_a_clicked_line_keeps_the_pattern_parallel_and_it_survives_save():
    sk = Sketch()
    guide = sk.add_line(sk.add_point(0, -5), sk.add_point(10, 5))
    c = sk.add_circle(sk.add_point(0, 0), 1.0)
    OPS.linear_pattern(sk, [c], (1, 1), 2, 5.0, along=guide)
    line = next(iter(OPS.pattern_lines(sk)))
    assert any(k["type"] == "parallel" and set(k["refs"]) == {line, guide} for k in sk.constraints)
    again = Sketch.from_dict(sk.to_dict())
    assert OPS.pattern_lines(again)[line]["count"] == 2
    OPS.set_pattern_counts(again, line, count=5)
    assert len([e for e in again.entities.values() if e["type"] == "circle"]) == 5


def test_deleting_the_line_leaves_free_copies():
    sk = Sketch()
    c = sk.add_circle(sk.add_point(0, 0), 1.0)
    new = OPS.linear_pattern(sk, [c], (1, 0), 3, 10.0)
    line = next(iter(OPS.pattern_lines(sk)))
    sk.delete([line])
    assert not OPS.pattern_lines(sk) and all(e in sk.entities for e in new)
    assert not any(k["type"] == "pattern" for k in sk.constraints)


def _paint(s):
    img = QImage(800, 600, QImage.Format_ARGB32)
    p = QPainter(img)
    s.draw_overlay(VP, p)
    p.end()


def test_the_count_label_is_drawn_and_a_click_changes_it():
    s = _sketcher()
    c = s.sk.add_circle(s.sk.add_point(0, 0), 1.0)
    OPS.linear_pattern(s.sk, [c], (1, 0), 3, 10.0, direction2=(0, 1), count2=2, spacing2=5.0)
    line = next(iter(OPS.pattern_lines(s.sk)))
    _paint(s)
    labels = sorted(k for k in s._dim_rects if k.startswith("pat:"))
    assert labels == [f"pat:{line}:1", f"pat:{line}:2"]
    r = s._dim_rects[f"pat:{line}:1"]
    assert s.hit(VP, r.center().x(), r.center().y()) == ("constraint", f"pat:{line}:1")
    assert not any(rid.startswith("pat") for _r, rid in s._glyph_rects)   # no glyph clutter per copy
    s.mouse_press(VP, r.center().x(), r.center().y(), _Ev())
    assert s._editor is not None and s.selection == []
    _type(s, "5")
    assert len([e for e in s.sk.entities.values() if e["type"] == "circle"]) == 5 * 2
    assert OPS.pattern_lines(s.sk)[line]["count"] == 5
    s.undo()
    assert len([e for e in s.sk.entities.values() if e["type"] == "circle"]) == 3 * 2
