"""Sketches with many dimensions stay quick to zoom, pan and drag in: the short cuts give what the long way did."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np  # noqa: E402
import pytest  # noqa: E402

from freeshape import kernel as K  # noqa: E402
from test_nav import _window  # noqa: E402


def _editing():
    app, w, vp = _window()
    w.edit_feature(next(f["id"] for f in w.doc.features if f["type"] == "sketch"))
    app.processEvents()
    return w, vp, w.sketcher


def test_what_is_drawn_is_kept_until_something_changes():
    from PySide6.QtGui import QImage, QPainter
    w, vp, sk = _editing()
    vp.set_standard_view("Top", animate=False)
    vp.fit(animate=False)
    made = []
    old = sk._dimension_shapes
    sk._dimension_shapes = lambda *a: made.append(1) or old(*a)
    line = next(i for i, e in sk.sk.entities.items() if e["type"] == "line")
    d = sk.sk.add_constraint("distance", line, value=40.0)
    d["pos"] = [20.0, -8.0]

    def draw():
        im = QImage(vp.width(), vp.height(), QImage.Format_ARGB32_Premultiplied)
        im.fill(0)
        p = QPainter(im)
        sk.draw_overlay(vp, p)
        p.end()
        return sk._dim_rects[d["id"]].center()
    a = draw()
    assert np.allclose((a.x(), a.y()), sk.scr(vp, (20, -8)), atol=1e-6)
    n = len(made)
    vp.cam.zoom(0.5, 300, 200)                        # the view moves: placed anew, not worked out anew
    b = draw()
    assert len(made) == n and b != a
    assert np.allclose((b.x(), b.y()), sk.scr(vp, (20, -8)), atol=1e-6)
    vp.cam.perspective = True
    b = draw()
    assert np.allclose((b.x(), b.y()), sk.scr(vp, (20, -8)), atol=1e-6)
    d["pos"] = [20.0, -12.0]                          # moved by hand, by picking and by hovering: noticed
    draw()
    sk.selection = type(sk.selection)([d["id"]])
    draw()
    sk.hover = line
    draw()
    assert len(made) > n + 2
    del d["pos"]                                      # not placed yet: its distance follows the zoom
    draw()
    n = len(made)
    draw()
    assert len(made) == n
    vp.cam.zoom(0.5, 300, 200)
    draw()
    assert len(made) > n


def test_hit_finds_each_curve_and_nothing_between_them():
    w, vp, sk = _editing()
    vp.set_standard_view("Top", animate=False)
    vp.fit(animate=False)
    c = sk.sk.add_circle(sk.sk.add_point(20, 15), 5)
    lines = [(i, e) for i, e in sk.sk.entities.items() if e["type"] == "line"]
    for i, e in lines:
        x, y = sk.scr(vp, sk.sk.P(e["p1"]) * 0.7 + sk.sk.P(e["p2"]) * 0.3)
        assert sk.hit(vp, x + 2, y + 2, ("entity",)) == ("entity", i)
    x, y = sk.scr(vp, (25, 15))
    assert sk.hit(vp, x, y, ("entity",)) == ("entity", c)
    x, y = sk.scr(vp, (32, 22))                       # (between the circle and the lines: not on a join of the two)
    assert sk.hit(vp, x, y, ("entity",)) is None


def test_live_areas_follow_a_change_and_keep_the_rest():
    w, vp, sk = _editing()
    s = sk.sk
    s.add_circle(s.add_point(10, 15), 4)
    moving = s.add_circle(s.add_point(30, 15), 4)

    def areas():
        w._live_regions_next = 0.0
        w._live_regions()
        ms = next(m for f, _sr, m in vp.sketches if f == sk.fid)
        size = lambda m: 0.5 * np.linalg.norm(np.cross(m.verts[m.tris[:, 1]] - m.verts[m.tris[:, 0]],
                                                      m.verts[m.tris[:, 2]] - m.verts[m.tris[:, 0]]), axis=1).sum()
        return {id(m): float(size(m)) for m in ms}, ms
    before, keep = areas()
    assert areas()[1] is keep                         # nothing moved: nothing worked out again
    s.entities[moving]["r"] = 6
    after, _ms = areas()
    assert len(before) == len(after) == 3
    assert len(set(before) & set(after)) == 1         # the circle that stayed put
    assert max(after.values()) < max(before.values())
    assert any(a == pytest.approx(np.pi * 36, rel=0.02) for a in after.values())


def test_areas_drawn_together_keep_their_triangles():
    w, vp, sk = _editing()
    for u in (10, 30):
        sk.sk.add_circle(sk.sk.add_point(u, 15), 4)
    w._live_regions_next = 0.0
    w._live_regions()
    ms = next(m for f, _sr, m in vp.sketches if f == sk.fid)
    one = vp._joined(ms)
    assert len(ms) == 3 and vp._joined(ms) is one
    assert np.allclose(one.verts[one.tris].reshape(-1, 3), np.concatenate([m.verts[m.tris].reshape(-1, 3) for m in ms]))


def test_outline_key_tells_arcs_apart():
    from freeshape import api as fs
    ends = [f for f in K.faces(fs.cylinder(5, 10)) if K.planar_face_plane(f) is not None]
    other = [f for f in K.faces(fs.cylinder(6, 10)) if K.planar_face_plane(f) is not None]
    keys = [K.outline_key(f) for f in ends + other]
    assert len(set(keys)) == 4 and K.outline_key(ends[0]) == keys[0]


def test_areas_catch_up_in_goes_while_dragging():
    w, vp, sk = _editing()
    c = sk.sk.add_circle(sk.sk.add_point(20, 15), 4)
    sk.sk.add_circle(sk.sk.add_point(33, 15), 2)
    sk._drag = {"id": c}
    w._live_regions_next = 0.0
    before = next(m for f, _sr, m in vp.sketches if f == sk.fid)
    goes = 0
    while next(m for f, _sr, m in vp.sketches if f == sk.fid) is before:
        w._live_regions_next = 0.0
        w._live_regions(1e-9 if goes == 0 else 1e-5)  # (hardly any time: an area or none at a go)
        goes += 1
        assert goes < 50
    assert goes > 1 and len(next(m for f, _sr, m in vp.sketches if f == sk.fid)) == 3
    sk.sk.entities[c]["r"] = 6                       # moved on, and the mouse stops: the timer finishes it
    w._live_regions(1e-9)
    from PySide6.QtTest import QTest
    for _ in range(40):
        QTest.qWait(50)
        areas = [0.5 * np.linalg.norm(np.cross(m.verts[m.tris[:, 1]] - m.verts[m.tris[:, 0]],
                                               m.verts[m.tris[:, 2]] - m.verts[m.tris[:, 0]]), axis=1).sum()
                 for m in next(m for f, _sr, m in vp.sketches if f == sk.fid)]
        if any(a == pytest.approx(np.pi * 36, rel=0.02) for a in areas):
            break
    else:
        raise AssertionError(areas)


def test_a_copied_sketch_shares_nothing():
    from freeshape.sketch import Sketch
    s = Sketch()
    a, b = s.add_point(0, 0), s.add_point(5, 5)
    line = s.add_line(a, b)
    c = s.add_constraint("distance", line, value=7.0)
    c["pos"] = [1.0, 2.0]
    d = s.to_dict()
    t = Sketch.from_dict(d)
    assert t.to_dict() == d == s.to_dict()
    t.points[a][0] = 9.0
    t.entities[line]["construction"] = True
    t.constraints[0]["pos"][0] = 5.0
    assert s.to_dict() == d and Sketch.from_dict(d).to_dict() == d
