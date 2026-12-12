"""#116: a line begun (its first click) and then cancelled leaves nothing behind: Esc, another tool, a double-click
or finishing the sketch take the click back: the start point, what held it where it snapped (its constraints, the
copy of a part's edge it was put on) and the click's undo step. A line that was drawn, or a start on an existing
point, stays."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402

from freeshape import features as F  # noqa: E402
from freeshape.ui.viewport import Pick  # noqa: E402
from test_nav import _window  # noqa: E402


class _Ev:
    def modifiers(self):
        return Qt.NoModifier


def _sketch(on_face=False):
    """A new sketch on Top beside the test block (or, on_face, on the block's top face: 40 x 30 at z = 10), seen
    from above, with the Line tool."""
    app, w, vp = _window()
    pick = Pick("plane", ("std", "Top"))
    if on_face:
        pid = next(iter(w.doc.state.parts))
        faces = F.K.faces(w.doc.state.parts[pid].shape)
        pick = Pick("face", (pid, next(i for i, f in enumerate(faces) if abs(F.K.face_info(f)["c"][2] - 10) < 1e-6)))
    vp.set_selection([pick])
    w.start_sketch()
    vp.set_standard_view("Top", animate=False)
    vp.fit(animate=False)
    s = w.sketcher
    s.set_tool("line")
    app.processEvents()
    return app, w, vp, s


def _click(app, vp, s, uv, z=0.0):
    x, y, _z = vp.cam.to_screen(np.array([uv[0], uv[1], z]))
    s.mouse_move(vp, float(x), float(y), _Ev())
    s.mouse_press(vp, float(x), float(y), _Ev())
    s.mouse_release(vp, float(x), float(y), _Ev(), False)
    app.processEvents()


def _counts(s):
    return len(s.sk.points), len(s.sk.entities), len(s.sk.constraints)


def test_esc_after_the_first_click_leaves_no_point():
    app, w, vp, s = _sketch()
    before, undo = _counts(s), len(s.undo_stack)
    _click(app, vp, s, (60, 20))
    assert len(s.sk.points) == before[0] + 1               # (the click made the start point)
    s.escape()
    assert _counts(s) == before and len(s.undo_stack) == undo
    w.cancel_sketch()


def test_another_tool_or_a_double_click_takes_it_away_too():
    app, w, vp, s = _sketch()
    before = _counts(s)
    _click(app, vp, s, (60, 20))
    s.set_tool("rect")
    assert _counts(s) == before
    s.set_tool("line")
    _click(app, vp, s, (60, 20))
    x, y, _z = vp.cam.to_screen(np.array([60.0, 20.0, 0.0]))
    s.double_click(vp, float(x), float(y), _Ev())
    assert _counts(s) == before and s.tool == "line"
    w.cancel_sketch()


def test_a_point_snapped_to_a_line_goes_with_what_held_it_there():
    app, w, vp, s = _sketch()
    _click(app, vp, s, (50, 0))
    _click(app, vp, s, (90, 0))                             # a line along y = 0
    s.escape()
    s.set_tool("line")
    before = _counts(s)
    _click(app, vp, s, (70, 0))                             # starts on that line: held on it by a constraint
    assert len(s.sk.constraints) > before[2]
    s.escape()
    assert _counts(s) == before
    w.cancel_sketch()


def test_a_start_on_a_parts_edge_leaves_no_copy_of_the_edge():
    """Sketching on a face, a click on the face's edge puts the start point on a construction copy of that edge:
    cancelled, the copy goes with the point."""
    app, w, vp, s = _sketch(on_face=True)
    before, undo = _counts(s), len(s.undo_stack)
    _click(app, vp, s, (13, 0), z=10)                       # on the face's front edge
    assert len(s.sk.entities) == before[1] + 1 and len(s.sk.points) > before[0] + 1    # (the copy, and the point)
    s.escape()
    assert _counts(s) == before and len(s.undo_stack) == undo
    w.cancel_sketch()


def test_a_drawn_line_and_a_start_on_an_existing_point_stay():
    app, w, vp, s = _sketch()
    _click(app, vp, s, (50, 10))
    _click(app, vp, s, (80, 10))                            # one segment drawn, the chain goes on from its end
    s.escape()
    drawn, undo = _counts(s), len(s.undo_stack)
    assert drawn[1] == 1
    s.set_tool("line")
    _click(app, vp, s, (80, 10))                            # starts on the segment's end
    s.escape()
    assert _counts(s) == drawn and len(s.undo_stack) == undo        # (nor an undo step that undoes nothing)
    w.cancel_sketch()


def test_with_something_else_changed_meanwhile_just_the_point_goes():
    """(A dimension edited while the line was begun, say: that edit's undo step isn't the click's to take back.)"""
    app, w, vp, s = _sketch()
    before, undo = _counts(s), len(s.undo_stack)
    _click(app, vp, s, (60, 20))
    s.push_undo()                                           # as another edit would
    s.escape()
    assert _counts(s) == before and len(s.undo_stack) == undo + 2
    w.cancel_sketch()


def test_finishing_the_sketch_mid_line_saves_no_lone_point():
    app, w, vp, s = _sketch()
    _click(app, vp, s, (50, 10))
    _click(app, vp, s, (80, 10))
    _click(app, vp, s, (80, 40))                            # two segments; then a third begun ...
    s.escape()
    s.set_tool("line")
    _click(app, vp, s, (120, 60))                           # ... a new line started apart, not drawn
    w.finish_sketch()
    sk = w.doc.features[-1]["params"]["sketch"]
    used = {e[k] for e in sk["entities"].values() for k in ("p1", "p2", "c", "p") if k in e}
    lone = [p for p in sk["points"] if p not in used and p != "origin"]
    assert len(sk["entities"]) == 2
    assert not lone, lone
