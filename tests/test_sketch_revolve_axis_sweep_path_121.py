"""#121 (last part): select first, then press the tool, for Revolve and Sweep started from inside a sketch (its
toolbar, Shift+W), as in Onshape:
- Revolve with one straight sketch line picked: that line is the axis. The areas still go in as the profile — even
  the one the line is a side of. Two lines, or a curve that isn't straight: no axis (the dialog asks, as before).
- Sweep with sketch curves picked that join end to end into one path: they are the path. Curves that don't join (or
  have a gap between them): no path (the dialog asks, as before).
- Nothing picked: as before."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from freeshape.ui.viewport import Pick  # noqa: E402
from test_nav import _window  # noqa: E402
from test_sketch_select_areas_and_use_121 import _click  # noqa: E402


def _sketch():
    """The block (test_nav) and a new sketch on Top, seen from above, with: a 10 mm square at x 50..60, y 0..10; a
    line at x = 45 (y 0..20); a run of three lines (70,0)-(70,20)-(90,20)-(90,40); a line on its own at x = 100; a
    circle at (120, 10)."""
    app, w, vp = _window()
    vp.set_selection([Pick("plane", ("std", "Top"))])
    w.start_sketch()
    s = w.sketcher
    sk = s.sk
    p = [sk.add_point(x, y) for x, y in [(50, 0), (60, 0), (60, 10), (50, 10)]]
    ids = {"side": None}
    for a, b in zip(p, p[1:] + p[:1]):
        eid = sk.add_line(a, b)
        if sk.P(a)[0] == 50 and sk.P(b)[0] == 50:
            ids["side"] = eid                                       # the square's left side, x = 50
    ids["axis"] = sk.add_line(sk.add_point(45, 0), sk.add_point(45, 20))
    q = [sk.add_point(x, y) for x, y in [(70, 0), (70, 20), (90, 20), (90, 40)]]
    ids["run"] = [sk.add_line(a, b) for a, b in zip(q, q[1:])]
    ids["lone"] = sk.add_line(sk.add_point(100, 0), sk.add_point(100, 20))
    ids["circle"] = sk.add_circle(sk.add_point(120, 10), 5)
    s.changed(True)
    app.processEvents()
    vp.set_standard_view("Top", animate=False)
    vp.fit(animate=False)
    s.set_tool("select")                                            # (a new sketch starts with Line)
    app.processEvents()
    return app, w, vp, s, ids


def _pick(app, vp, s, *points):
    for p in points:
        _click(app, vp, s, p)


def _profile_xs(w):
    return sorted(round(it[1]["c"][0]) for it in w.dialog.fields["profiles"].items if it[0] == "region")


def _start(app, w, ftype):
    w._feature_from_sketch(ftype)
    app.processEvents()
    assert w.mode == "dialog" and w.dialog.ftype == ftype


# ---- Revolve: the axis

def test_one_line_picked_is_the_revolve_axis():
    app, w, vp, s, ids = _sketch()
    _pick(app, vp, s, (45, 10, 0))
    assert s.selection == [ids["axis"]]
    _start(app, w, "revolve")
    fid = w.dialog.fields["profiles"].items[0][1]["sketch"]
    axis = {"kind": "sketch_line", "sketch": fid, "line": ids["axis"]}
    assert w.dialog.fields["axis_sel"].items == [("axis", axis)]
    assert w.dialog.feature["params"].get("axis") == axis
    assert _profile_xs(w) == [55, 120]                              # all the areas, as before
    w.cancel_dialog()


def test_a_side_of_the_area_as_the_axis_leaves_the_area_in_the_profile():
    app, w, vp, s, ids = _sketch()
    _pick(app, vp, s, (50, 5, 0))
    assert s.selection == [ids["side"]]
    _start(app, w, "revolve")
    assert [it[1]["line"] for it in w.dialog.fields["axis_sel"].items] == [ids["side"]]
    assert _profile_xs(w) == [55, 120]
    w.cancel_dialog()


def test_with_an_area_picked_too_that_area_and_the_axis():
    app, w, vp, s, ids = _sketch()
    _pick(app, vp, s, (55, 5, 0), (45, 10, 0))
    _start(app, w, "revolve")
    assert _profile_xs(w) == [55]
    assert [it[1]["line"] for it in w.dialog.fields["axis_sel"].items] == [ids["axis"]]
    w.cancel_dialog()


def test_two_lines_picked_no_axis():
    app, w, vp, s, ids = _sketch()
    _pick(app, vp, s, (45, 10, 0), (100, 10, 0))
    assert len(s.selection) == 2
    _start(app, w, "revolve")
    assert w.dialog.fields["axis_sel"].items == []
    assert _profile_xs(w) == [55, 120]
    w.cancel_dialog()


def test_a_circle_picked_is_no_axis():
    app, w, vp, s, ids = _sketch()
    _pick(app, vp, s, (125, 10, 0))
    assert s.selection == [ids["circle"]]
    _start(app, w, "revolve")
    assert w.dialog.fields["axis_sel"].items == []
    w.cancel_dialog()


def test_nothing_picked_revolve_as_before():
    app, w, vp, s, ids = _sketch()
    _start(app, w, "revolve")
    assert w.dialog.fields["axis_sel"].items == []
    assert _profile_xs(w) == [55, 120]
    w.cancel_dialog()


# ---- Sweep: the path

def _path(w):
    return w.dialog.fields["path"].items


def test_curves_joined_end_to_end_are_the_sweep_path():
    app, w, vp, s, ids = _sketch()
    _pick(app, vp, s, (70, 10, 0), (80, 20, 0), (90, 30, 0))
    assert sorted(s.selection) == sorted(ids["run"])
    _start(app, w, "sweep")
    (item,) = _path(w)
    assert item[0] == "path" and item[1]["kind"] == "sketch_chain" and sorted(item[1]["only"]) == sorted(ids["run"])
    assert w.dialog.feature["params"].get("path") == [item[1]]
    assert _profile_xs(w) == [55, 120]
    # the path is the three lines: 20 + 20 + 20 long
    from freeshape import features as F
    from freeshape import kernel as K
    wire = F._path_wire(w.dialog.base_state, [item[1]])
    assert abs(sum(K.edge_info(e)["len"] for e in K.edges(wire)) - 60) < 1e-6
    w.cancel_dialog()


def test_part_of_a_run_is_a_path_of_just_those_curves():
    app, w, vp, s, ids = _sketch()
    _pick(app, vp, s, (70, 10, 0), (80, 20, 0))
    _start(app, w, "sweep")
    (item,) = _path(w)
    assert sorted(item[1]["only"]) == sorted(ids["run"][:2])
    w.cancel_dialog()


def test_one_line_is_a_path_too():
    app, w, vp, s, ids = _sketch()
    _pick(app, vp, s, (100, 10, 0))
    _start(app, w, "sweep")
    assert [it[1]["only"] for it in _path(w)] == [[ids["lone"]]]
    w.cancel_dialog()


def test_curves_that_dont_join_are_no_path():
    app, w, vp, s, ids = _sketch()
    _pick(app, vp, s, (70, 10, 0), (100, 10, 0))
    _start(app, w, "sweep")
    assert _path(w) == []
    assert _profile_xs(w) == [55, 120]
    w.cancel_dialog()


def test_a_gap_in_the_run_is_no_path():
    app, w, vp, s, ids = _sketch()
    _pick(app, vp, s, (70, 10, 0), (90, 30, 0))                    # first and last of the run, not the middle one
    _start(app, w, "sweep")
    assert _path(w) == []
    w.cancel_dialog()


def test_nothing_picked_sweep_as_before():
    app, w, vp, s, ids = _sketch()
    _start(app, w, "sweep")
    assert _path(w) == []
    assert _profile_xs(w) == [55, 120]
    w.cancel_dialog()


def test_curves_picked_dont_go_to_extrude():
    app, w, vp, s, ids = _sketch()
    _pick(app, vp, s, (45, 10, 0))
    _start(app, w, "extrude")
    assert _profile_xs(w) == [55, 120]
    w.cancel_dialog()
