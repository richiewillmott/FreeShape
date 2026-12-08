"""Sketch patterns (issue #65): pick any number of curves, then place with a preview; two points or a line for a linear
direction, and a second direction. Box selection in the pick-first sketch tools (issue #66)."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402

from test_sketch_quick_tools import VP, _Ev, _sketcher, _type  # noqa: E402


class _Key:
    def __init__(self, key):
        self._k = key

    def key(self):
        return self._k

    def modifiers(self):
        return Qt.NoModifier


def _px(u, v):
    return 400 + u * 10, 300 - v * 10


def _move(s, u, v):
    s.mouse_move(VP, *_px(u, v), _Ev())


def _click(s, u, v):
    _move(s, u, v)
    s.mouse_press(VP, *_px(u, v), _Ev())
    s.mouse_release(VP, *_px(u, v), _Ev(), False)


def _drag(s, a, b):
    s.mouse_press(VP, *_px(*a), _Ev())
    s.mouse_drag(VP, *_px(*b), _Ev())
    s.mouse_release(VP, *_px(*b), _Ev(), True)


def _line(sk, a, b):
    return sk.add_line(sk.add_point(*a), sk.add_point(*b))


def _circles(s):
    return sorted(tuple(np.round(s.sk.P(e["c"]), 4) + 0.0) for e in s.sk.entities.values() if e["type"] == "circle")


def _with_circles(*centres):
    s = _sketcher()
    ids = [s.sk.add_circle(s.sk.add_point(*c), 1.0) for c in centres]
    return s, ids


@pytest.mark.parametrize("tool", ["sk_mirror", "sk_lpattern", "sk_cpattern", "sk_transform", "sk_copy"])
def test_box_selection_adds_in_the_pick_first_tools(tool):
    s, (a, b, c) = _with_circles((5, 5), (10, 5), (20, 5))
    s.set_tool(tool)
    _drag(s, (3, 8), (12, 2))                                   # left to right: what is enclosed
    assert s.selection == [a, b] and s.tool == tool and s._editor is None
    _drag(s, (25, 8), (20.5, 2))                                # right to left: what it touches, added
    assert s.selection == [a, b, c]
    assert s._box is None and not s.undo_stack


def test_lines_are_added_to_the_selection_until_empty_space_is_clicked():
    s = _sketcher()
    a, b = _line(s.sk, (5, 5), (10, 5)), _line(s.sk, (5, 8), (10, 8))
    s.set_tool("sk_lpattern")
    _click(s, 7, 5)
    _click(s, 7, 8)                                             # not taken as the direction
    assert s.selection == [a, b] and s._editor is None and not s._placing()
    _click(s, 7, 8)                                             # a second click drops it
    assert s.selection == [a]
    _click(s, 30, -10)
    assert s._placing() and len(s.sk.entities) == 2
    s.key_press(VP, _Key(Qt.Key_Escape))                        # back to selecting
    assert not s._placing() and s.selection == [a] and s.tool == "sk_lpattern"
    s.key_press(VP, _Key(Qt.Key_Return))
    assert s._placing()


def test_circular_preview_follows_the_mouse_and_a_click_places_it():
    s, ids = _with_circles((10, 0))
    s.selection = list(ids)
    s.set_tool("sk_cpattern")
    assert s._placing()                                         # picked beforehand: straight to placing
    _move(s, 15, 3)
    g1 = s._pattern_ghost()
    _move(s, 18, -6)
    g2 = s._pattern_ghost()
    assert len(g1) == len(g2) == 5 and not np.allclose(g1[0], g2[0])
    assert len(s.sk.entities) == 1                              # only drawn: the sketch isn't touched
    _click(s, 18, -6)
    assert s._pattern_ghost() == []                             # (the real thing now)
    _type(s, "4")
    _type(s, "360")
    assert len(_circles(s)) == 4 and s.tool == "select"
    c = np.array([18, -6])
    assert all(abs(np.linalg.norm(np.array(q) - c) - 10) < 1e-3 for q in _circles(s))
    s.undo()
    assert len(_circles(s)) == 1


def test_the_centre_snaps_to_a_point_of_the_sketch():
    s, ids = _with_circles((10, 0))
    s.sk.add_point(20, 7)
    s.selection = list(ids)
    s.set_tool("sk_cpattern")
    _click(s, 20.3, 7.2)
    _type(s, "2")
    _type(s, "360")
    assert _circles(s) == [(10, 0), (30, 14)]


def test_linear_by_two_points_then_a_second_direction_is_one_undo():
    s, ids = _with_circles((5, 5))
    s.selection = list(ids)
    s.set_tool("sk_lpattern")
    _click(s, 20, -10)
    _move(s, 24, -10)
    assert len(s._pattern_ghost()) == 2
    _click(s, 24, -10)                                          # 4 mm along X
    _type(s, "3")
    _type(s, "4")
    assert _circles(s) == [(5, 5), (9, 5), (13, 5)]
    assert s._placing() and s._pat["step"] == "second"
    _click(s, 20, -10)
    _move(s, 20, -7)
    assert len(s._pattern_ghost()) == 3                         # the first row, a step on
    _click(s, 20, -7)
    _type(s, "2")
    _type(s, "3")
    assert _circles(s) == [(5, 5), (5, 8), (9, 5), (9, 8), (13, 5), (13, 8)]
    assert s.tool == "select"
    s.undo()
    assert _circles(s) == [(5, 5)]


@pytest.mark.parametrize("key", [Qt.Key_Return, Qt.Key_Escape])
def test_enter_or_escape_keeps_just_the_first_direction(key):
    s, ids = _with_circles((5, 5))
    _line(s.sk, (20, -10), (30, -10))
    s.selection = list(ids)
    s.set_tool("sk_lpattern")
    _click(s, 25, -10)                                          # a line: copies go towards the click
    _type(s, "2")
    _type(s, "6")
    s.key_press(VP, _Key(key))
    assert s.tool == "select" and _circles(s) == [(5, 5), (11, 5)]


def test_an_edit_before_the_second_direction_is_not_undone_by_it():
    s, ids = _with_circles((5, 5))
    s.selection = list(ids)
    s.set_tool("sk_lpattern")
    _click(s, 20, -10)
    _click(s, 24, -10)
    _type(s, "2")
    _type(s, "4")
    _line(s.sk, (40, 0), (50, 0))                               # (the sketch changes some other way)
    n = len(s.sk.entities)
    _click(s, 20, -10)
    assert s.tool == "select" and len(s.sk.entities) == n


def test_real_enter_key_goes_on_to_the_second_direction():
    from PySide6.QtTest import QTest
    from test_nav import _window
    app, w, vp = _window()
    sk = next(f for f in w.doc.features if f["type"] == "sketch")
    w.show()
    w.edit_feature(sk["id"])
    for _ in range(30):
        app.processEvents()
        QTest.qWait(20)
    s = vp.sketcher
    ids = list(s.sk.entities)
    n = len(ids)

    def start():
        s.selection = list(ids)
        s.set_tool("sk_lpattern")
        assert s._placing() and s.cursor() == Qt.CrossCursor
        s._linear_prompt(vp, list(ids), np.array([1.0, 0.0]), 100.0, np.zeros(2))
        assert s.cursor() == Qt.ArrowCursor                     # (typing a number)

    def enter(key=Qt.Key_Return):
        QTest.keyClick(s._editor, key)
        app.processEvents()
    start()
    enter()
    enter(Qt.Key_Enter)
    # (each direction also adds its construction line, which drives the live pattern)
    assert s._pat_step() == "second" and s._editor is None and len(s.sk.entities) == 3 * n + 1
    s._linear_prompt(vp, list(ids), np.array([0.0, 1.0]), 100.0, np.zeros(2))
    enter()
    enter()
    assert s.tool == "select" and len(s.sk.entities) == 6 * n + 2
    s.undo()
    assert len(s.sk.entities) == n
    start()                                                     # a real click away: the box's value is kept
    QTest.mouseClick(vp, Qt.LeftButton, Qt.NoModifier, vp.rect().center())
    app.processEvents()
    assert s._pat_step() == "second" and len(s.sk.entities) == 3 * n + 1
    QTest.keyClick(vp, Qt.Key_Return)
    assert s.tool == "select" and s.cursor() == Qt.ArrowCursor
    w.close()


def test_clicking_away_from_the_box_still_offers_the_second_direction():
    s, ids = _with_circles((5, 5))
    s.selection = list(ids)
    s.set_tool("sk_lpattern")
    _click(s, 20, -10)
    _click(s, 24, -10)
    _click(s, 40, -20)                                          # only closes the box: not a start point
    assert s._pat_step() == "second" and _circles(s) == [(5, 5), (9, 5), (13, 5)]
    _click(s, 20, -10)
    assert s._pat_step() == "second_end"
    _click(s, 20, -7)
    _type(s, "2")
    _type(s, "3")
    assert len(_circles(s)) == 6 and s.tool == "select"
    s.undo()
    assert _circles(s) == [(5, 5)]


def test_leaving_the_tool_with_the_box_open_keeps_the_first_direction():
    s, ids = _with_circles((5, 5))
    s.selection = list(ids)
    s.set_tool("sk_lpattern")
    _click(s, 20, -10)
    _click(s, 24, -10)
    s.set_tool("line")
    assert s.tool == "line" and not s._placing() and len(_circles(s)) == 3
    _click(s, 30, 0)
    assert s.temp or s.chain_anchor is not None                 # (this click isn't lost)


def test_the_label_by_the_mouse():
    from PySide6.QtGui import QImage, QPainter

    class View:
        def width(self):
            return 800

        def height(self):
            return 600

    def drawn(s):
        img = QImage(800, 600, QImage.Format_RGB32)
        img.fill(0)
        p = QPainter(img)
        s._draw_pattern_tag(View(), p)
        p.end()
        blank = QImage(800, 600, QImage.Format_RGB32)
        blank.fill(0)
        return img != blank
    s, ids = _with_circles((10, 0))
    s.scr = lambda vp, uv: np.array([790.0, 595.0])             # (the corner: it must still be inside)
    s.set_tool("sk_cpattern")
    _move(s, 5, 5)
    assert not drawn(s)
    s.selection = list(ids)
    assert drawn(s)
    _click(s, 30, 10)
    assert s._pat_step() == "place" and drawn(s)
    s.set_tool("select")
    assert not drawn(s)


def test_real_mouse_box_and_ghost_drawing_in_the_window():
    from PySide6.QtCore import QPoint
    from PySide6.QtTest import QTest
    from test_nav import _window
    app, w, vp = _window()
    sk = next(f for f in w.doc.features if f["type"] == "sketch")
    w.show()
    w.edit_feature(sk["id"])
    for _ in range(50):
        app.processEvents()
        QTest.qWait(20)
    s = vp.sketcher
    s.set_tool("sk_cpattern")
    a, b = QPoint(8, 60), QPoint(vp.width() - 8, vp.height() - 8)
    QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, a)
    for i in range(1, 6):
        QTest.mouseMove(vp, a + (b - a) * i / 5)
        app.processEvents()
        QTest.qWait(10)
    QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, b)
    assert set(s.selection) == set(s.sk.entities)
    QTest.mouseClick(vp, Qt.LeftButton, Qt.NoModifier, a)
    assert s._placing()
    s.mouse_move(vp, 60, 120, None)
    from PySide6.QtGui import QImage, QPainter
    img = QImage(vp.width(), vp.height(), QImage.Format_RGB32)
    img.fill(0)
    p = QPainter(img)
    s._draw_pattern_ghost(vp, p)
    p.end()
    blank = QImage(vp.width(), vp.height(), QImage.Format_RGB32)
    blank.fill(0)
    assert img != blank
    w.close()
