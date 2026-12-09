"""Trim on a circle or arc cut by other curves trims the clicked piece out instead of deleting the whole curve.
What's left keeps the curve's centre, radius, construction and dimensions, and an arc's pieces keep its own end
points, so they stay joined to the lines they met (a fillet's, say)."""
import math
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402

from freeshape import sketch_ops as OPS  # noqa: E402
from test_sketch_quick_tools import _sketcher  # noqa: E402


def _arcs(sk):
    return [k for k, v in sk.entities.items() if v["type"] == "arc"]


def _circle_cut_by_line(construction=False):
    s = _sketcher()
    sk = s.sk
    cid = sk.add_circle(sk.add_point(0, 0), 10.0, construction)
    sk.add_line(sk.add_point(-20, 0), sk.add_point(20, 0))
    return s, cid


def test_trim_circle_click_top_keeps_bottom_arc():
    s, cid = _circle_cut_by_line()
    s._trim(cid, np.array([0.0, 10.0]))
    (arc,) = _arcs(s.sk)
    assert cid not in s.sk.entities
    a1, a2 = s.sk.arc_angles(arc)
    assert abs(a1 - math.pi) < 1e-6 and abs((a2 - a1) - math.pi) < 1e-6      # kept pi..2pi
    assert abs(s.sk.radius(arc) - 10.0) < 1e-6
    assert np.linalg.norm(s.sk.P(s.sk.entities[arc]["c"])) < 1e-9


def test_trim_circle_click_bottom_keeps_top_arc():
    s, cid = _circle_cut_by_line()
    s._trim(cid, np.array([0.0, -10.0]))
    a1, a2 = s.sk.arc_angles(_arcs(s.sk)[0])
    assert abs(a1) < 1e-6 and abs((a2 - a1) - math.pi) < 1e-6                 # kept 0..pi


def test_trim_circle_keeps_construction():
    s, cid = _circle_cut_by_line(construction=True)
    s._trim(cid, np.array([0.0, 10.0]))
    assert s.sk.entities[_arcs(s.sk)[0]]["construction"] is True


def test_with_nothing_crossing_it_the_circle_is_deleted():
    s = _sketcher()
    cid = s.sk.add_circle(s.sk.add_point(0, 0), 10.0)
    s._trim(cid, np.array([0.0, 10.0]))
    assert cid not in s.sk.entities and not _arcs(s.sk)


def test_two_crossing_lines_two_trims():
    s = _sketcher()
    sk = s.sk
    cid = sk.add_circle(sk.add_point(0, 0), 10.0)
    sk.add_line(sk.add_point(-20, 0), sk.add_point(20, 0))
    sk.add_line(sk.add_point(0, -20), sk.add_point(0, 20))
    s._trim(cid, np.array([7.0, 7.0]))                                       # 1st: a three-quarter arc
    (aid,) = _arcs(sk)
    s._trim(aid, np.array([7.0, -7.0]))                                      # 2nd: on the arc
    assert len(_arcs(sk)) == 1
    a1, a2 = sk.arc_angles(_arcs(sk)[0])
    assert abs((a2 - a1) - math.pi) < 1e-6                                   # half a circle left


def test_trim_arc_middle_click_keeps_two_pieces():
    s = _sketcher()
    sk = s.sk
    aid = sk.add_arc(sk.add_point(0, 0), sk.add_point(10, 0), sk.add_point(-10, 0))   # 0..pi
    sk.add_line(sk.add_point(-20, -20), sk.add_point(20, 20))                         # crosses at pi/4
    sk.add_line(sk.add_point(-20, 20), sk.add_point(20, -20))                         # crosses at 3pi/4
    s._trim(aid, np.array([0.0, 10.0]))
    spans = sorted((round(sk.arc_angles(a)[0], 4), round(sk.arc_angles(a)[1], 4)) for a in _arcs(sk))
    assert spans == [(0.0, round(math.pi / 4, 4)), (round(3 * math.pi / 4, 4), round(math.pi, 4))]


def _filleted_rect():
    """A 40 x 30 rectangle with its (40, 30) corner filleted R10: the arc shares its end points with the lines."""
    s = _sketcher()
    sk = s.sk
    p = [sk.add_point(0, 0), sk.add_point(40, 0), sk.add_point(40, 30), sk.add_point(0, 30)]
    for a, b in zip(p, p[1:] + p[:1]):
        sk.add_line(a, b)
    arc = OPS.fillet_corner(sk, p[2], 10.0)
    sk.solve()
    return s, arc


def _line_ends(sk):
    return {q for v in sk.entities.values() if v["type"] == "line" for q in (v["p1"], v["p2"])}


def test_an_arcs_pieces_keep_its_end_points_so_they_stay_joined():
    s, arc = _filleted_rect()
    sk = s.sk
    e = sk.entities[arc]
    ends = {e["p1"], e["p2"]}
    assert ends <= _line_ends(sk)
    top = next(q for q in ends if np.linalg.norm(sk.P(q) - [30, 30]) < 1e-6)     # its end on the top line
    side = (ends - {top}).pop()                                                  # its end on the right side
    sk.add_line(sk.add_point(25, 15), sk.add_point(45, 35))       # crosses the fillet at its middle (45°)
    s._trim(arc, np.array([30 + 10 * math.cos(math.radians(20)), 20 + 10 * math.sin(math.radians(20))]))
    (kept,) = _arcs(sk)                                            # the piece from 45° up to the top line
    assert top in (sk.entities[kept]["p1"], sk.entities[kept]["p2"])
    assert side not in (sk.entities[kept]["p1"], sk.entities[kept]["p2"])
    assert sk.solve() or sk.status["ok"]


def test_trimming_the_middle_of_an_arc_keeps_both_of_its_ends():
    s, arc = _filleted_rect()
    sk = s.sk
    e = sk.entities[arc]
    for deg in (30, 60):                                           # two cuts through the fillet
        a = math.radians(deg)
        q = np.array([30 + 10 * math.cos(a), 20 + 10 * math.sin(a)])
        sk.add_line(sk.add_point(*(q - [0, 3])), sk.add_point(*(q + [0, 3])))
    s._trim(arc, np.array([30 + 10 * math.cos(math.radians(45)), 20 + 10 * math.sin(math.radians(45))]))
    pieces = _arcs(sk)
    assert len(pieces) == 2
    kept_ends = {q for a in pieces for q in (sk.entities[a]["p1"], sk.entities[a]["p2"])}
    assert {e["p1"], e["p2"]} <= kept_ends


def test_a_circles_dimension_moves_to_the_arc():
    s, cid = _circle_cut_by_line()
    sk = s.sk
    sk.add_constraint("diameter", cid, value=20.0)
    other = sk.add_circle(sk.add_point(40, 0), 10.0)
    sk.add_constraint("equal", cid, other)
    s._trim(cid, np.array([0.0, 10.0]))
    (arc,) = _arcs(sk)
    kinds = {(k["type"], tuple(r if r != arc else "ARC" for r in k["refs"])) for k in sk.constraints}
    assert ("diameter", ("ARC",)) in kinds and ("equal", ("ARC", other)) in kinds
    sk.constraints[[k["type"] for k in sk.constraints].index("diameter")]["value"] = 30.0
    sk.solve()
    assert abs(sk.radius(arc) - 15.0) < 1e-6 and abs(sk.radius(other) - 15.0) < 1e-6


def test_undo_brings_the_circle_back():
    s, cid = _circle_cut_by_line()
    s._trim(cid, np.array([0.0, 10.0]))
    assert cid not in s.sk.entities
    s.undo()
    assert cid in s.sk.entities and not _arcs(s.sk)
