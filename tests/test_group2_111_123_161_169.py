"""Small follow-ups: #169 hovering a badge lights its points too; #161 a curve fixed with the Fix tool has one badge,
not one per end; #123 a projected / intersected badge names its part and lights its edge in the model; #111 a
selection box's right-click Remove lost picks, and a lost pick stays red when its row is selected."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from freeshape.sketch import Sketch  # noqa: E402
from freeshape.ui import theme  # noqa: E402
from test_drag_point_snap_117 import _sketcher  # noqa: E402
from test_sketch_group1_141_167_168_170 import _badges  # noqa: E402


def test_169_hovering_a_midpoint_badge_lights_its_point():
    sk = Sketch()
    ln = sk.add_line(sk.add_point(0, 0), sk.add_point(10, 0))
    m = sk.add_point(5, 3)
    sk.add_point_entity(m)
    c = sk.add_constraint("midpoint", m, ln)
    s = _sketcher(sk)
    s.hover = c["id"]
    assert m in s._hover_refs() and s._color(m) == theme.HOVER and s._color(ln) == theme.HOVER


def test_161_a_fixed_line_has_one_badge_and_deleting_it_frees_the_line():
    sk = Sketch()
    ln = sk.add_line(sk.add_point(0, 0), sk.add_point(10, 0))
    other = sk.add_line(sk.add_point(0, 5), sk.add_point(10, 8))
    s = _sketcher(sk)
    assert s._apply_constraint("fix", [ln])
    fixes = [c["id"] for c in s.sk.constraints if c["type"] == "fix"]
    assert len(fixes) == 2
    drawn = [b for b in _badges(s, None) if b in fixes]
    assert len(drawn) == 1                                       # one badge for the line, not one per end
    s.selection = drawn
    s.delete_selection()
    assert not [c for c in s.sk.constraints if c["type"] == "fix"] and other in s.sk.entities


def test_161_a_single_fixed_point_keeps_its_own_badge():
    sk = Sketch()
    a, b = sk.add_point(0, 0), sk.add_point(10, 0)
    sk.add_line(a, b)
    k = sk.add_constraint("fix", a, value=[0.0, 0.0])
    s = _sketcher(sk)
    assert k["id"] in _badges(s, None)


def test_123_a_projected_badge_names_its_part_and_lights_its_edge():
    from test_sketch_badges_160_161_162 import _draw, _window_with_projected_line
    app, w, s, ln = _window_with_projected_line()
    vp = w.viewport
    _draw(w)
    badge = next(cid for _r, cid in s._glyph_rects
                 if any(c["id"] == cid and c["type"] == "fix" for c in s.sk.constraints))
    c = next(k for k in s.sk.constraints if k["id"] == badge)
    text = s._link_text(c)
    assert "Part 1" in text and "Extrude" in text                # which part, and what made it
    s.hover = badge
    s._show_source(vp)
    assert vp.overlay_focus and vp.overlay_focus[0][0] == "poly"  # its model edge, lit
    s.hover = None
    s._show_source(vp)
    assert vp.overlay_focus == []
    w.cancel_sketch()


def _box_with_lost():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from freeshape.ui.dialogs import SelectionField
    f = SelectionField("edges", "Edges", {"edge"})
    f.items = [("edge", {"c": [0, 0, 0]}), ("edge", {"c": [1, 0, 0]}), ("edge", {"c": [2, 0, 0]})]
    f.broken = lambda i: i in (0, 2)
    f.refresh(None)
    return f


def test_111_remove_lost_picks_takes_out_just_those():
    f = _box_with_lost()
    seen = []
    f.changed.connect(lambda: seen.append(1))
    assert f.lost_picks() == [0, 2]
    f.remove_lost()
    assert f.items == [("edge", {"c": [1, 0, 0]})] and seen


def test_111_a_lost_pick_stays_red_when_its_row_is_selected():
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QApplication
    from freeshape.ui import theme
    f = _box_with_lost()
    app = QApplication.instance()
    old = app.styleSheet()
    app.setStyleSheet(theme.stylesheet())        # the app's own sheet, which colours a selected row's text (it won)
    f.resize(260, 120)
    f.list.setCurrentRow(0)
    f.list.item(0).setSelected(True)
    img = QImage(f.list.viewport().size(), QImage.Format_ARGB32)
    img.fill(0xFFFFFFFF)
    f.list.viewport().render(img)
    rect = f.list.visualItemRect(f.list.item(0))
    reds = 0
    for x in range(rect.left(), rect.right() - 25):
        for y in range(rect.top(), rect.bottom()):
            c = img.pixelColor(x, y)
            if c.red() > 150 and c.green() < 110 and c.blue() < 110:
                reds += 1
    app.setStyleSheet(old)
    assert reds > 5
