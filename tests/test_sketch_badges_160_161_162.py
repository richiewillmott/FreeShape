"""#162: hovering a constraint's badge lights up what it applies to. #161: a projected / intersected curve has one
badge, on the curve, not one on each fixed end; deleting it takes the whole link. #160: badges are drawn from the
constraint's icon — yours, if the icons folder has one."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402

from freeshape.sketch import Sketch  # noqa: E402
from freeshape.ui import theme  # noqa: E402
from freeshape.ui.viewport import Pick  # noqa: E402


def _draw(w):
    from PySide6.QtGui import QImage, QPainter
    vp = w.viewport
    img = QImage(max(vp.width(), 200), max(vp.height(), 200), QImage.Format_ARGB32)
    p = QPainter(img)
    w.sketcher.draw_overlay(vp, p)
    p.end()
    return img


def _window_with_projected_line():
    from test_projected_edges_follow_123 import _edge_at, _square, _window
    app, w, vp, doc, f = _window(_square)
    vp.set_selection([Pick("plane", ("std", "Top"))])
    w.start_sketch()
    s = w.sketcher
    ln = s._use_edge(vp, Pick("edge", _edge_at(vp, [5, 10, 10])))
    return app, w, s, ln


def test_one_badge_per_projected_curve_and_hovering_it_lights_the_curve():
    app, w, s, ln = _window_with_projected_line()
    _draw(w)
    fixes = [c["id"] for c in s.sk.constraints if c["type"] == "fix"]
    badges = [cid for _r, cid in s._glyph_rects if cid in fixes]
    assert len(fixes) == 2 and len(badges) == 1                    # one badge, not one per end
    s.hover = badges[0]
    assert s._color(ln) == theme.HOVER                             # the whole projected line lights up
    w.cancel_sketch()


def test_deleting_a_projected_badge_takes_the_whole_link():
    app, w, s, ln = _window_with_projected_line()
    _draw(w)
    badge = next(cid for _r, cid in s._glyph_rects if any(c["id"] == cid and c["type"] == "fix" for c in s.sk.constraints))
    s.selection = [badge]
    s.delete_selection()
    assert not [c for c in s.sk.constraints if c["type"] == "fix"]
    w.cancel_sketch()


def test_hovering_a_badge_lights_up_what_it_applies_to():
    from test_drag_point_snap_117 import _sketcher
    sk = Sketch()
    a, b = sk.add_point(0, 0), sk.add_point(10, 0)
    ln = sk.add_line(a, b)
    other = sk.add_line(sk.add_point(0, 5), sk.add_point(10, 8))
    h = sk.add_constraint("horizontal", ln)
    s = _sketcher(sk)
    s.hover = h["id"]
    assert s._color(ln) == theme.HOVER and s._color(other) != theme.HOVER


def test_your_own_icon_is_the_badge(tmp_path, monkeypatch):
    from PySide6.QtGui import QColor, QPixmap
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from freeshape.ui import icons
    pm = QPixmap(32, 32)
    pm.fill(QColor("#00ff00"))
    pm.save(str(tmp_path / "horizontal.png"))
    monkeypatch.setenv("FREESHAPE_ICONS", str(tmp_path))
    icons.icon.cache_clear()
    try:
        badge = icons.constraint_badge("horizontal", 14)
        assert badge.toImage().pixelColor(7, 7).name() == "#00ff00"
    finally:
        monkeypatch.delenv("FREESHAPE_ICONS")
        icons.icon.cache_clear()
    built_in = icons.constraint_badge("horizontal", 14)              # (without: the drawing its tool has)
    assert built_in.toImage().pixelColor(7, 7).name() != "#00ff00"


def test_projected_and_intersected_badges_are_the_use_tools_icons(tmp_path, monkeypatch):
    """#160: one icon for each — the badge of projected / intersected geometry is the Use / Intersect tool's icon
    (yours too), and Save the built-in icons no longer writes separate projected.png / intersected.png."""
    from PySide6.QtGui import QColor, QPixmap
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from freeshape.ui import icons
    for name, colour in (("use", "#ff0000"), ("use_intersect", "#0000ff")):
        pm = QPixmap(32, 32)
        pm.fill(QColor(colour))
        pm.save(str(tmp_path / f"{name}.png"))
    monkeypatch.setenv("FREESHAPE_ICONS", str(tmp_path))
    icons.icon.cache_clear()
    try:
        assert icons.constraint_badge("projected", 14).toImage().pixelColor(7, 7).name() == "#ff0000"
        assert icons.constraint_badge("intersected", 14).toImage().pixelColor(7, 7).name() == "#0000ff"
    finally:
        monkeypatch.delenv("FREESHAPE_ICONS")
        icons.icon.cache_clear()
    names = icons.builtin_names()
    assert {"use", "use_intersect"} <= names and not {"projected", "intersected"} & names
