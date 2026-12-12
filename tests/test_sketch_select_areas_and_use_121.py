"""#121: inside a sketch, Select picks its areas (the blue regions) and parts' edges, corners and faces, as in Onshape.
- Extrude / Revolve / Sweep from the sketch (its toolbar, Shift+E / Shift+W) then use just the areas picked; with
  none picked, all of them, as before.
- With parts' edges, corners or faces picked, U (or the Use button) projects them all into the sketch at once; the
  Use tool for clicking them one by one is still there with nothing picked.
- A click on empty space or Esc clears them; part picks made inside the sketch don't carry into the next feature."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402

from freeshape.ui.viewport import Pick  # noqa: E402
from test_nav import _window  # noqa: E402


class _Ev:
    def __init__(self, mods=Qt.NoModifier):
        self.mods = mods

    def modifiers(self):
        return self.mods


def _sketch_two_squares():
    """The 40 x 30 x 10 block (test_nav), and a new sketch on Top with two 10 mm squares beside it, seen from
    above: one at x 50..60, one at x 70..80."""
    app, w, vp = _window()
    vp.set_selection([Pick("plane", ("std", "Top"))])
    w.start_sketch()
    s = w.sketcher
    for x0 in (50, 70):
        p = [s.sk.add_point(x, y) for x, y in [(x0, 0), (x0 + 10, 0), (x0 + 10, 10), (x0, 10)]]
        for a, b in zip(p, p[1:] + p[:1]):
            s.sk.add_line(a, b)
    s.changed(True)
    app.processEvents()
    vp.set_standard_view("Top", animate=False)
    vp.fit(animate=False)
    s.set_tool("select")                                       # (a new sketch starts with Line)
    app.processEvents()
    return app, w, vp, s


def _at(vp, p):
    x, y, _z = vp.cam.to_screen(np.asarray(p, float))
    return float(x), float(y)


def _click(app, vp, s, p, mods=Qt.NoModifier):
    x, y = _at(vp, p)
    s.mouse_press(vp, x, y, _Ev(mods))
    s.mouse_release(vp, x, y, _Ev(mods), False)
    app.processEvents()


def _picked_area_xs(vp, s):
    """The middle x of each area picked."""
    meshes = s._area_meshes(vp)
    return sorted(round(float(np.asarray(meshes[i].verts)[:, 0].mean())) for i in s.area_indices(vp))


def test_a_click_picks_an_area_and_another_click_takes_it_out():
    app, w, vp, s = _sketch_two_squares()
    _click(app, vp, s, (55, 5, 0))
    assert _picked_area_xs(vp, s) == [55]
    _click(app, vp, s, (75, 5, 0))
    assert _picked_area_xs(vp, s) == [55, 75]                  # (clicks add, as they do for curves)
    _click(app, vp, s, (55, 5, 0))
    assert _picked_area_xs(vp, s) == [75]
    w.cancel_sketch()


def test_empty_space_and_esc_clear_the_picks():
    app, w, vp, s = _sketch_two_squares()
    _click(app, vp, s, (55, 5, 0))
    _click(app, vp, s, (65, 30, 0))                            # nothing there
    assert s.area_picks == []
    _click(app, vp, s, (55, 5, 0))
    s.escape()
    assert s.area_picks == []
    w.cancel_sketch()


def test_extrude_from_the_sketch_uses_just_the_areas_picked():
    app, w, vp, s = _sketch_two_squares()
    _click(app, vp, s, (75, 5, 0))
    w._feature_from_sketch("extrude")
    app.processEvents()
    assert w.mode == "dialog" and w.dialog.ftype == "extrude"
    items = w.dialog.fields["profiles"].items
    assert len(items) == 1 and items[0][0] == "region" and abs(items[0][1]["c"][0] - 75) < 1e-6
    w.cancel_dialog()


def test_with_none_picked_it_uses_them_all_as_before():
    app, w, vp, s = _sketch_two_squares()
    w._feature_from_sketch("extrude")
    app.processEvents()
    assert len(w.dialog.fields["profiles"].items) == 2
    w.cancel_dialog()


def test_a_picked_area_survives_an_edit_to_the_sketch():
    """(Areas are worked out again after each change; the pick is a point inside, so it still finds its area.)"""
    app, w, vp, s = _sketch_two_squares()
    _click(app, vp, s, (55, 5, 0))
    q = s.sk.add_point(0, 40)
    s.sk.add_line(q, s.sk.add_point(10, 40))
    s.changed(True)
    app.processEvents()
    assert _picked_area_xs(vp, s) == [55]
    w.cancel_sketch()


def test_parts_edges_picked_in_the_sketch_and_u_projects_them():
    app, w, vp, s = _sketch_two_squares()
    _click(app, vp, s, (20, 0, 10))                            # the block's top edge at y = 0
    assert [pk.kind for pk in s.model_picks(vp)] == ["edge"]
    lines = len([e for e in s.sk.entities.values() if e["type"] == "line"])
    s.set_tool("use")                                          # (U, or the Use button)
    assert s.tool == "select" and s.model_picks(vp) == []
    new = [e for e in s.sk.entities.values() if e["type"] == "line"][lines:]
    assert len(new) == 1
    a, b = s.sk.P(new[0]["p1"]), s.sk.P(new[0]["p2"])
    assert {round(a[0]), round(b[0])} == {0, 40} and abs(a[1]) < 1e-6 and abs(b[1]) < 1e-6
    w.cancel_sketch()


def test_a_picked_face_projects_its_edges():
    app, w, vp, s = _sketch_two_squares()
    _click(app, vp, s, (20, 15, 10))                           # the block's top face
    assert [pk.kind for pk in s.model_picks(vp)] == ["face"]
    lines = len([e for e in s.sk.entities.values() if e["type"] == "line"])
    s.set_tool("use")
    assert len([e for e in s.sk.entities.values() if e["type"] == "line"]) == lines + 4
    w.cancel_sketch()


def test_a_picked_corner_projects_a_fixed_point():
    app, w, vp, s = _sketch_two_squares()
    _click(app, vp, s, (40, 30, 10))
    assert [pk.kind for pk in s.model_picks(vp)] == ["vertex"]
    before = set(s.sk.points)
    s.set_tool("use")
    (p,) = set(s.sk.points) - before
    assert np.allclose(s.sk.P(p), [40, 30], atol=1e-6)
    assert any(c["type"] == "fix" and c["refs"] == [p] for c in s.sk.constraints)
    w.cancel_sketch()


def test_with_nothing_picked_u_is_the_use_tool_as_before():
    app, w, vp, s = _sketch_two_squares()
    s.set_tool("use")
    assert s.tool == "use"
    w.cancel_sketch()


def test_one_undo_takes_back_everything_u_projected():
    app, w, vp, s = _sketch_two_squares()
    _click(app, vp, s, (20, 15, 10))
    before = len(s.sk.entities)
    s.set_tool("use")
    assert len(s.sk.entities) > before
    s.undo()
    assert len(s.sk.entities) == before
    w.cancel_sketch()


def test_part_picks_dont_carry_into_the_next_feature():
    app, w, vp, s = _sketch_two_squares()
    _click(app, vp, s, (20, 0, 10))
    assert s.model_picks(vp)
    w._feature_from_sketch("extrude")
    app.processEvents()
    assert not [pk for pk in vp.selection if pk.kind in ("edge", "face", "vertex")]
    assert all(it[0] == "region" for it in w.dialog.fields["profiles"].items)
    w.cancel_dialog()


def test_the_sketchs_own_curves_still_come_first():
    app, w, vp, s = _sketch_two_squares()
    _click(app, vp, s, (55, 0, 0))                             # on the square's bottom line
    assert s.area_picks == [] and len(s.selection) == 1 and s.selection[0] in s.sk.entities
    w.cancel_sketch()
