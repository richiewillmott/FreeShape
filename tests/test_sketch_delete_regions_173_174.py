"""#173: deleting one projected corner (a point standing on its own) took every other one with it.
#174: a sketch on a tilted plane had an extra region — the piece outside all its curves."""
import numpy as np

from freeshape import kernel as K
from freeshape.sketch import Sketch


def _corner(sk, u, v):
    """A part's corner projected into the sketch, as the sketcher's Use makes one: a point and a fix on it."""
    p = sk.add_point(u, v)
    sk.add_constraint("fix", p, value=[u, v])
    return p


def test_deleting_a_projected_corner_leaves_the_others():
    sk = Sketch()
    a, b = _corner(sk, 0, 0), _corner(sk, 50, 20)
    sk.delete([a])
    assert a not in sk.points and b in sk.points
    assert [c["refs"] for c in sk.constraints] == [[b]]          # its fix stays, the deleted one's goes


def test_deleting_a_curve_leaves_projected_corners():
    sk = Sketch()
    a = _corner(sk, 0, 0)
    q1, q2 = sk.add_point(10, 10), sk.add_point(30, 10)
    line = sk.add_line(q1, q2)
    sk.delete([line])
    assert a in sk.points and q1 not in sk.points and q2 not in sk.points
    assert len(sk.constraints) == 1


def test_deleting_a_curve_keeps_the_points_others_still_use():
    sk = Sketch()
    q1, q2, q3 = sk.add_point(0, 0), sk.add_point(10, 0), sk.add_point(10, 10)
    l1, l2 = sk.add_line(q1, q2), sk.add_line(q2, q3)
    sk.delete([l1])
    assert q1 not in sk.points and q2 in sk.points and q3 in sk.points and l2 in sk.entities


def _plane_through(a, b, c):
    a, b, c = (np.asarray(p, float) for p in (a, b, c))
    x = (b - a) / np.linalg.norm(b - a)
    n = np.cross(b - a, c - a)
    return K.Plane(a, x, n / np.linalg.norm(n))


def test_a_circle_on_a_tilted_plane_is_one_region():
    # the 3-point plane of the issue's file: three corners of a 189 x 138 x 144 box
    pl = _plane_through([-90.76, -94.52, 144.0], [-90.76, 43.02, 0.0], [98.28, -94.52, 0.0])
    sk = Sketch()
    sk.add_circle(sk.add_point(99.57, 83.65), 130.04)
    regions = K.sketch_regions(pl, sk.curves())
    assert len(regions) == 1
    assert abs(K.face_info(regions[0])["area"] - np.pi * 130.04 ** 2) < 1.0


def test_a_rectangle_on_a_tilted_plane_is_one_region():
    pl = _plane_through([0, 0, 0], [1, 1, 1], [1, -2, 0.5])
    sk = Sketch()
    pts = [sk.add_point(*uv) for uv in ((0, 0), (40, 0), (40, 25), (0, 25))]
    for i in range(4):
        sk.add_line(pts[i], pts[(i + 1) % 4])
    regions = K.sketch_regions(pl, sk.curves())
    assert len(regions) == 1
    assert abs(K.face_info(regions[0])["area"] - 1000.0) < 1e-3
