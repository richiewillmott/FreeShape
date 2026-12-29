"""Interactive sketch editing: drawing tools, snapping, inference, dimensions, constraints, dragging."""
from __future__ import annotations

import math

import numpy as np
from OpenGL import GL
from PySide6.QtCore import Qt, QPointF, QRectF, QLineF
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPainterPath, QPolygonF, QFontMetricsF
from PySide6.QtWidgets import QLineEdit, QWidget

from .. import kernel as K
from .. import units as U
from ..expr import with_unit
from ..sketch import Sketch, ORIGIN, DIMENSIONS, CONSTRAINT_LABELS
from . import theme
from . import boxsel
from . import smart_snap as SS
from .icons import CONSTRAINT_GLYPHS, constraint_badge
from .numparse import parse_number, fmt, has_vars
from .. import sketch_ops as OPS
from .. import sketch_links as LINKS
from ..i18n import tr

JOIN = "join:"          # a badge id for where curves meet at one point (deleting it pulls them apart, #168)

DRAW_TOOLS = {"line", "line_mid", "rect", "center_rect", "rect3", "hexagon", "polygon", "polygon_out", "circle", "arc3", "arc_center", "arc_tan", "conic", "point", "spline", "spline_cp", "ellipse", "ellipse_arc", "text"}

NORMAL_CURVES = ("circle", "arc", "ellipse", "ellipse_arc")    # what Normal (or Perpendicular) takes with a line

# constraint tool -> (description, list of acceptable selection signatures)
CONSTRAINT_TOOLS = {
    "coincident": "Select two points, or a point and a curve",
    "horizontal": "Select a line or two points",
    "vertical": "Select a line or two points",
    "parallel": "Select two lines",
    "perpendicular": "Select two lines (or a line and a curve: at right angles to it)",
    "normal": "Select a line and a circle, arc or ellipse: the line meets it at right angles",
    "tangent": "Select a line and an arc/circle, or two arcs/circles",
    "equal": "Select two lines or two arcs/circles",
    "midpoint": "Select a point and a line",
    "concentric": "Select two arcs/circles",
    "symmetric": "Select two points (or two circles/lines) and the line they're symmetric about",
    "fix": "Select points or curves to fix in place",
}

TOOL_HINTS = {
    "select": "Click to select; drag points or curves to move them. Double-click a dimension to edit it.",
    "line": "Click to start a line, click again to finish it. Lines chain — press Esc to stop.",
    "line_mid": "Click the line's midpoint, then one end; the other end mirrors it.",
    "rect": "Click two opposite corners.",
    "center_rect": "Click the centre, then a corner.",
    "rect3": "Click two corners for the first side (at any angle), then click to set the width.",
    "hexagon": "Click the centre, then a corner. It snaps level near flat-top or point-top; type the size "
               "across flats.",
    "polygon": "Click the centre, then a corner; type the number of sides. Corners sit on a construction circle.",
    "polygon_out": "Click the centre, then the middle of a side; type the number of sides. The sides touch a "
                   "construction circle (its diameter is the size across flats).",
    "circle": "Click the centre, then click to set the radius.",
    "arc3": "Click the start point, the end point, then a point on the arc.",
    "arc_center": "Click the centre, the start point, then sweep to the end point.",
    "point": "Click to place a point (used by Hole).",
    "spline": "Click points for the curve to pass through. Double-click or press Enter to finish; click the first "
              "point again to close it into a loop.",
    "ellipse": "Click the centre, then the end of the long axis, then click to set the width.",
    "ellipse_arc": "Click the centre, the end of the long axis and the width, then where the arc starts and ends "
                   "(it runs anticlockwise).",
    "arc_tan": "Click the end of a line or arc, then where the arc should finish; it carries on smoothly.",
    "conic": "Click the start, the end, then the shoulder point the curve heads towards; type its rho (0–1).",
    "spline_cp": "Click control points: the curve starts and ends on the first and last and is pulled towards the "
                 "others. Double-click or press Enter to finish; click the first point again to close it.",
    "text": "Click where the text should start (its bottom-left), then type the text.",
    "dimension": "Click a line, circle or two items, then click to place the dimension.",
    "use": "Click part edges to project them into the sketch.",
    "trim": "Click a piece of a line, circle or arc to remove it up to the nearest intersections.",
    "sk_fillet": "Click a corner where two lines meet, then type the radius.",
    "sk_chamfer": "Click a corner where two lines meet, then type the distance back along each line.",
    "sk_split": "Click a line or arc where it should be cut in two.",
    "sk_extend": "Click near the end of a line or arc to lengthen it to the next curve.",
    "sk_transform": "Select geometry, then click the point to turn it about; type the move along X and Y, then "
                    "the angle.",
    "sk_copy": "Select geometry, then click the point to turn the copy about; type the move along X and Y, then "
               "the angle.",
    "sk_scale": "Select geometry, then click the point to scale about; type the factor (2 makes it twice as big).",
    "sk_erase": "Click geometry to erase it.",
    "use_intersect": "Click part faces that cut through the sketch plane: where they cross it comes into the "
                     "sketch as fixed construction geometry.",
    "offset": "Click a line, arc or circle to offset its whole chain; type the distance (negative = other side).",
    "slot": "Click the two end centres of the slot, then type its width.",
    "sk_mirror": "Select geometry, then click the line to mirror it about.",
    "sk_lpattern": "Click or box-select what to repeat, then click empty space (or press Enter).",
    "sk_cpattern": "Click or box-select what to repeat, then click empty space (or press Enter).",
}
PATTERN_TOOLS = ("sk_lpattern", "sk_cpattern")
PATTERN_HINTS = {              # (tool, step) -> hint, once what to repeat is picked
    ("sk_lpattern", "place"): "Click a line for the direction, or click the point to start from.",
    ("sk_lpattern", "end"): "Click where the next copy goes (the direction and spacing).",
    ("sk_lpattern", "second"): "Second direction: click a line, or the point to start from. Enter or Esc: none.",
    ("sk_lpattern", "second_end"): "Second direction: click where the next row goes. Esc: back a step.",
    ("sk_cpattern", "place"): "Click the centre to turn about.",
}
PATTERN_TAGS = {               # the same, in a few words beside the mouse
    ("sk_lpattern", "select"): "Click empty space when done",
    ("sk_cpattern", "select"): "Click empty space when done",
    ("sk_lpattern", "place"): "Start point, or a line",
    ("sk_lpattern", "end"): "Where the next copy goes",
    ("sk_lpattern", "second"): "2nd direction: start point, or a line (Enter: none)",
    ("sk_lpattern", "second_end"): "2nd direction: where the next row goes",
    ("sk_cpattern", "place"): "Centre of the pattern",
}
PICK_FIRST_TOOLS = {"sk_mirror", "sk_lpattern", "sk_cpattern", "sk_transform", "sk_copy", "sk_scale"}   # keep the selection when chosen
BOX_TOOLS = {"select"} | PICK_FIRST_TOOLS         # dragging a box on empty space selects


LAYER_STIPPLE = {"Dashed": (2, 0x3333), "Center": (3, 0xFF24)}   # GL stipple per layer linetype (Continuous: none)


def _rgb01(hex_color):
    """'#rrggbb' (or '#rgb') -> (r, g, b) floats 0..1, or None for anything else."""
    s = str(hex_color or "").strip().lstrip("#")
    try:
        if len(s) == 3:
            s = "".join(c * 2 for c in s)
        if len(s) != 6:
            return None
        return tuple(int(s[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    except ValueError:
        return None


def _hexagon_angle(d, snap_deg=4.0):
    """Angle of a hexagon's first corner from the centre-to-mouse vector d, and whether it snapped level:
    'flat_top' (a corner at 0°, so top and bottom sides are level), 'point_top' (a corner at 90°), or None."""
    ang = math.atan2(d[1], d[0])
    k = math.degrees(ang) % 60.0
    if min(k, 60.0 - k) < snap_deg:
        return round(math.degrees(ang) / 60.0) * math.pi / 3, "flat_top"
    if abs(k - 30.0) < snap_deg:
        return (math.floor(math.degrees(ang) / 60.0) * 60.0 + 30.0) * math.pi / 180, "point_top"
    return ang, None


def _gl_draw(mode, world_pts):
    """Draw a run of 3D points in one call (a vertex array) rather than one glVertex call per point."""
    pts = np.ascontiguousarray(world_pts, np.float32)
    if not len(pts):
        return
    GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
    try:
        GL.glVertexPointer(3, GL.GL_FLOAT, 0, pts)
        GL.glDrawArrays(mode, 0, len(pts))
    finally:
        GL.glDisableClientState(GL.GL_VERTEX_ARRAY)


def _gl_draw_strips(world_pts, counts):
    """Draw several runs of joined 3D points, one after another in world_pts and all looking the same, in one call."""
    count = np.array(counts, np.int32)
    first = np.concatenate([[0], np.cumsum(count)[:-1]]).astype(np.int32)
    pts = np.ascontiguousarray(world_pts, np.float32)
    GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
    try:
        GL.glVertexPointer(3, GL.GL_FLOAT, 0, pts)
        GL.glMultiDrawArrays(GL.GL_LINE_STRIP, first, count, len(count))
    finally:
        GL.glDisableClientState(GL.GL_VERTEX_ARRAY)


_DIM_CURSOR = []


def dimension_cursor():
    """The dimension tool's pointer (#106): a cross, with a small dimension (a line with arrows at both ends and
    witness lines) below right of it, like Onshape's."""
    if _DIM_CURSOR:
        return _DIM_CURSOR[0]
    from PySide6.QtGui import QPixmap, QPainter, QCursor
    pm = QPixmap(64, 64)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(2, 2)                                        # (drawn at twice the size: sharp on high-dpi screens)
    for col, w in ((QColor(255, 255, 255), 3.0), (QColor(20, 20, 20), 1.2)):      # a white halo, then black
        p.setPen(QPen(col, w))
        p.drawLine(QPointF(8, 0), QPointF(8, 16))           # the cross, centred on (8, 8)
        p.drawLine(QPointF(0, 8), QPointF(16, 8))
        p.drawLine(QPointF(14, 19), QPointF(14, 27))        # the dimension: witness lines …
        p.drawLine(QPointF(29, 19), QPointF(29, 27))
        p.drawLine(QPointF(15, 23), QPointF(28, 23))        # … and the dimension line
        for tip, d in ((QPointF(15, 23), 1), (QPointF(28, 23), -1)):
            p.drawLine(tip, QPointF(tip.x() + 3 * d, 21))
            p.drawLine(tip, QPointF(tip.x() + 3 * d, 25))
    p.end()
    pm.setDevicePixelRatio(2)
    _DIM_CURSOR.append(QCursor(pm, 8, 8))
    return _DIM_CURSOR[0]

class _ValueBox(QLineEdit):
    """A value box over the view. The Enter that accepts it stops here: a QLineEdit passes Enter on to its parent,
    the view, where it would be taken as the Enter of whatever the sketch tool asks for next. A box for a count
    (wheel_step set) also goes up and down with the mouse wheel (#99)."""
    wheel_step = None
    wheel_min = None

    def keyPressEvent(self, e):
        super().keyPressEvent(e)
        if e.key() in (Qt.Key_Return, Qt.Key_Enter):
            e.accept()

    def wheelEvent(self, e):
        if not self.wheel_step:
            return super().wheelEvent(e)
        step_wheel(self, e.angleDelta().y())
        e.accept()


def step_wheel(ed, delta):
    """A wheel turn on a count box (delta: the wheel's angle, + away from you): one more or one fewer, never below
    its minimum; the box then acts as if that number had been typed."""
    if not delta:
        return
    try:
        v = int(round(float(ed.text().strip())))
    except ValueError:
        return
    v += ed.wheel_step if delta > 0 else -ed.wheel_step
    if ed.wheel_min is not None:
        v = max(v, int(ed.wheel_min))
    ed.setText(str(v))
    ed.textEdited.emit(str(v))


class Sketcher:
    def __init__(self, plane: K.Plane, sketch: Sketch, fid: str, on_change, on_tool_changed=None):
        self.plane = plane
        self.sk = sketch
        self.fid = fid
        self.on_change = on_change
        self.on_tool_changed = on_tool_changed
        self.tool = "select"
        self.snap_enabled = True
        self.snap_points = True
        self.snap_guides = True
        self.snap_relations = True
        self.snap_radius = SS.CAPTURE_PX
        self.construction = False
        self.selection: list = []          # ids of points / entities / constraints
        self.hover = None
        self.show_regions = True
        self.show_constraints = True
        self.layers = None         # callable -> the document's layer table (None on a drawing sheet: no layers there)
        self.current_layer = "0"   # the layer new geometry is created on (synced into the sketch as its default)
        self.variables = {}          # #name -> value, from the features before this sketch
        self.variable_kinds = {}     # #name -> length / angle / number …
        # callable(name, kind, value) -> the variables after making #name before this sketch (or None): typing an
        # unknown #name in a dimension box offers to create it (set by the main window)
        self.on_new_variable = None
        self.undo_stack: list = []
        self.redo_stack: list = []
        self.poly_sides = 6         # the polygon tools' number of sides (the last one typed)
        self._reset_tool_state()
        self._dim_rects = {}
        self._glyph_rects = []
        self._editor: QLineEdit | None = None
        self._drag = None
        self._box_start = None      # rubber-band selection: press point (screen) while dragging on empty space
        self._box = None
        self.area_picks = []        # the sketch's areas picked with Select: a point (uv) inside each (#121)
        self._press_target = None   # an area or part's edge / face pressed on, picked on let-go if it's a click
        self._paste = None          # #145: {"ids", "at"} — a copy just pasted, following the mouse until a click
        self._swallow_release = False
        self._last_vp = None
        self.cursor_uv = None
        self.snap_info = None
        self.model_hover = None
        self.infer = None
        self.infer_tan = None
        self.sk.solve()
        self._sync_default_layer()

    # ------------------------------------------------------------------ layers (Part Studio sketches only)
    def _sync_default_layer(self):
        """New entities take the current layer: keep the sketch's creation default in step (it is lost whenever
        the sketch object is replaced by a copy, e.g. on undo or while a value box previews)."""
        if getattr(self, "current_layer", None):
            self.sk.default_layer = self.current_layer

    def _layers_now(self):
        lays = self.layers() if callable(getattr(self, "layers", None)) else getattr(self, "layers", None)
        return list(lays) if lays else []

    def _layer_entry(self, name):
        if not name:
            return None
        return next((l for l in self._layers_now() if l.get("name") == name), None)

    def entity_layer_name(self, eid):
        """The validated layer name of an entity ("0" when it has none or names a missing layer)."""
        e = self.sk.entities.get(eid) if isinstance(eid, str) else eid
        name = e.get("layer") if isinstance(e, dict) else None
        return name if name and self._layer_entry(name) is not None else "0"

    def _entity_layer_entry(self, eid):
        return self._layer_entry(self.entity_layer_name(eid))

    def set_entity_layers(self, ids, name):
        """Put entities on a layer (one undo step)."""
        targets = [i for i in ids if i in self.sk.entities]
        if not targets:
            return
        self.push_undo()
        for i in targets:
            self.sk.entities[i]["layer"] = name
        self.changed(True)

    def _layer_hidden(self, eid):
        lay = self._entity_layer_entry(eid)
        return lay is not None and not lay.get("visible", True)

    def _layer_locked(self, eid):
        lay = self._entity_layer_entry(eid)
        return lay is not None and bool(lay.get("locked"))

    def _point_users(self, pid):
        return [k for k, e in self.sk.entities.items() if pid in self.sk.entity_points(k)]

    def _point_hidden(self, pid):
        if pid == ORIGIN:
            return False
        users = self._point_users(pid)
        return bool(users) and all(self._layer_hidden(k) for k in users)

    def _point_locked(self, pid):
        if pid == ORIGIN:
            return False
        users = self._point_users(pid)
        return bool(users) and all(self._layer_locked(k) for k in users)

    def _locked_id(self, i):
        """Is this selection id (entity / point / join badge) on a locked layer?"""
        if isinstance(i, str) and i.startswith(JOIN):
            return self._point_locked(i[len(JOIN):])
        if i in self.sk.entities:
            return self._layer_locked(i)
        if i in self.sk.points:
            return self._point_locked(i)
        return False

    def _hidden_exclude(self):
        """(hidden entity ids, points only they use) — not drawn, not picked, not snapped to."""
        ents = {k for k in self.sk.entities if self._layer_hidden(k)}
        if not ents:
            return set(), set()
        pts = {p for k in ents for p in self.sk.entity_points(k)}
        return ents, {p for p in pts if self._point_hidden(p)}

    # ================================================================== state
    def _reset_tool_state(self):
        self.temp = []          # clicked positions / ids for the active tool
        self.chain_anchor = None
        self.arc_sweep = 0.0
        self._last_ang = None
        self.cons_picks = []
        self.dim_first = None
        self.dim_second = None
        self._infer_src = []    # points / line midpoints hovered recently (alignment sources)
        self.infer_hits = []
        self._infer_cons = []
        self._snap_disabled = False
        self._rectangle_snap_cache = None
        # sketch patterns: "select" what to repeat, "place" the direction / centre, "second" direction
        self._pat = {"step": "select", "start": None}
        # the Line tool's first click, until a segment is drawn from it: (its undo step, did it make the start point)
        self._line_start = None

    def drop_unused_line_start(self):
        """A line begun (its first click) with no segment drawn from it: take that click back, so that cancelling a
        line leaves nothing behind (#116): not the start point, nor what held it where it snapped (its constraints,
        the copy of a part's edge it was put on)."""
        if self._line_start is None:
            return                              # (no line begun, or a segment has been drawn from its start)
        pid = self.chain_anchor
        step, made = self._line_start
        self._reset_tool_state()
        if self.undo_stack and self.undo_stack[-1] is step:
            self.undo_stack.pop()               # nothing else has changed since the click: undo it (with no redo)
            if not made:
                return                          # (it began on a point that was there: the click changed nothing)
            self.sk = Sketch.from_dict(step)
            self._sync_default_layer()
        elif made and pid in self.sk.points and not any(pid in self.sk.entity_points(e) for e in self.sk.entities):
            self.sk.delete([pid])               # (something else has changed since: just the point and what's on it)
        else:
            return
        alive = set(self.sk.points) | set(self.sk.entities) | {c["id"] for c in self.sk.constraints}
        self.selection = [i for i in self.selection if i in alive]
        self.changed(True)

    # ---- #145: Ctrl+C / Ctrl+V of sketch geometry, as Onshape: the copy follows the mouse until a click puts it down
    CLIP = None                     # what was copied (sketch_ops.copy_for_clipboard), kept for any sketch
    LAST_SIZES: dict = {}           # #164: the last sketch fillet radius / chamfer distance typed, for the next one

    def copy_selection(self) -> int:
        """Ctrl+C: the selected curves and points go on the sketch clipboard. Returns how many."""
        clip = OPS.copy_for_clipboard(self.sk, self.selection)
        if clip is None:
            return 0
        Sketcher.CLIP = clip
        return len(clip["ents"])

    def paste(self, vp=None) -> int:
        """Ctrl+V: a copy of what was copied, its middle under the mouse (or where it was, with the mouse
        elsewhere), following the mouse until a click puts it down; Esc takes it away. Returns how many pieces."""
        clip = Sketcher.CLIP
        if not clip:
            return 0
        self._finish_paste()
        if self.tool != "select":
            self.set_tool("select")
        at = self.cursor_uv if self.cursor_uv is not None else clip["anchor"]
        self.push_undo()
        ids = OPS.paste(self.sk, clip, at)
        if not ids:
            self.undo_stack.pop()
            return 0
        self.selection = list(ids)
        self._paste = {"ids": ids, "at": np.asarray(at, float)}
        self.changed(False)
        return len(ids)

    def _move_paste(self, uv):
        pz = self._paste
        if pz is None or uv is None:
            return
        d = np.asarray(uv, float) - pz["at"]
        if not np.any(d):
            return
        pts = {q for i in pz["ids"] if i in self.sk.entities for q in self.sk.entity_points(i)}
        for q in pts:
            self.sk.points[q] = [float(v) for v in self.sk.P(q) + d]
        pz["at"] = np.asarray(uv, float)

    def _finish_paste(self):
        if self._paste is not None:
            self._paste = None
            self.changed(True)

    def set_tool(self, tool):
        self._end_editor()
        self._finish_paste()
        self.drop_unused_line_start()
        if tool == "use" and self.tool == "select" and self.use_picked():
            return                       # parts' edges / faces picked first: Use (U) projects them, as in Onshape (#121)
        if tool != "select":
            self.clear_other_picks()
        if tool in CONSTRAINT_TOOLS and self.selection and self._apply_constraint(tool, self.selection):
            # selection already satisfied the constraint: apply it and stay in select mode
            tool = "select"
            keep = []
        else:
            keep = list(self.selection) if (tool in CONSTRAINT_TOOLS or tool in PICK_FIRST_TOOLS) else []
        self.tool = tool
        self._reset_tool_state()
        self.snap_info = None
        self.cursor_uv = None
        self.cons_picks = keep if tool in CONSTRAINT_TOOLS else []
        self.selection = keep
        if tool in PATTERN_TOOLS and any(i in self.sk.entities for i in keep):
            self._pat["step"] = "place"                # picked beforehand
        if self.on_tool_changed:
            self.on_tool_changed(self.tool)

    def hint(self):
        if getattr(self, "_prompt_label", None):
            return self._prompt_label
        if self.tool in CONSTRAINT_TOOLS:
            return CONSTRAINT_TOOLS[self.tool]
        if self.tool == "dimension" and getattr(self, "dim_first", None) is not None:
            if self.dim_second is not None:
                return "Click where the dimension should go."
            return "Click a second item (or a part edge) to measure to — or click empty space to place the dimension."
        if self._placing():
            return PATTERN_HINTS.get((self.tool, self._pat_step())) or PATTERN_HINTS[(self.tool, "place")]
        return TOOL_HINTS.get(self.tool, "")

    def _pat_step(self):
        """Which click a sketch pattern is waiting for (a key of PATTERN_HINTS / PATTERN_TAGS)."""
        if not self._placing():
            return "select"
        step = self._pat["step"]
        if self._pat["start"] is None:
            return step
        return "second_end" if step == "second" else "end"

    def cursor(self):
        """The mouse pointer over the view, as Onshape's: a cross while drawing or while a sketch pattern waits for a
        point, and a cross with a dimension mark in the dimension tool (#106) — an arrow while typing a value."""
        if self._editor is not None and not self._editor.property("offer"):
            return Qt.ArrowCursor                    # (a value to type in: a dimension offered after drawing isn't)
        if self.tool == "dimension":
            return dimension_cursor()
        if self._placing() or self.tool in DRAW_TOOLS or self.tool == "slot":
            return Qt.CrossCursor
        return Qt.ArrowCursor

    def _placing(self):
        """Is a sketch pattern past selecting, waiting for its direction or centre?"""
        return self.tool in PATTERN_TOOLS and self._pat["step"] != "select" and \
            any(i in self.sk.entities for i in self.selection)

    def push_undo(self):
        self.undo_stack.append(self.sk.to_dict())
        self.redo_stack.clear()
        if len(self.undo_stack) > 300:
            self.undo_stack.pop(0)

    def undo(self):
        if self.undo_stack:
            self.redo_stack.append(self.sk.to_dict())
            self._replace(Sketch.from_dict(self.undo_stack.pop()))

    def redo(self):
        if self.redo_stack:
            self.undo_stack.append(self.sk.to_dict())
            self._replace(Sketch.from_dict(self.redo_stack.pop()))

    def _replace(self, sk):
        self._paste = None
        self.sk = sk
        self._sync_default_layer()
        self.selection = []
        self._reset_tool_state()
        self.sk.solve()
        self._notify_change(True)

    def _notify_change(self, final):
        # Dragging and dimension edits already solve the sketch before notifying.
        # Invalidate here as well as for normal edits and undo/redo.
        self._rectangle_snap_cache = None
        self.on_change(final)

    def changed(self, final=True):
        self.sk.solve()
        self._notify_change(final)

    # ================================================================== coordinates & hits
    def uv(self, vp, x, y):
        w = vp.ray_plane(x, y, self.plane)
        if w is None:
            return None
        return np.array(self.plane.to_local(w))

    def scr(self, vp, uv):
        s = vp.cam.to_screen(self.plane.to_world(float(uv[0]), float(uv[1])))
        return np.array([s[0], s[1]])

    def scr_many(self, vp, uvs):
        """Screen positions of many sketch points at once ((n,2) -> (n,2)): one numpy call, not one per point."""
        uvs = np.asarray(uvs, float).reshape(-1, 2)
        pl = self.plane
        world = pl.origin + uvs[:, :1] * pl.xdir + uvs[:, 1:2] * pl.ydir
        try:
            s = np.asarray(vp.cam.to_screen(world), float)
            if s.shape == (len(uvs), 3) or (s.ndim == 2 and s.shape[0] == len(uvs) and s.shape[1] >= 2):
                return s[:, :2]
        except Exception:
            pass
        # a camera that only takes one point at a time
        return np.array([self.scr(vp, p) for p in uvs]).reshape(-1, 2)

    def world_many(self, uvs):
        uvs = np.asarray(uvs, float).reshape(-1, 2)
        pl = self.plane
        return pl.origin + uvs[:, :1] * pl.xdir + uvs[:, 1:2] * pl.ydir

    def hit(self, vp, x, y, kinds=("point", "entity", "constraint"), exclude=()):
        if "constraint" in kinds:
            for cid, r in self._dim_rects.items():
                if r.contains(QPointF(x, y)) and cid not in exclude:
                    return ("constraint", cid)
            for r, cid in self._glyph_rects:
                if r.contains(QPointF(x, y)) and cid not in exclude:
                    return ("constraint", cid)
        if "point" in kinds:
            pids = [pid for pid in self.sk.points if pid not in exclude and not self._point_hidden(pid)]
            if pids:
                S = self.scr_many(vp, [self.sk.points[pid] for pid in pids])
                d = np.hypot(S[:, 0] - x, S[:, 1] - y)
                i = int(np.argmin(d))
                if d[i] < 8.0:
                    return ("point", pids[i])
        if "entity" in kinds:
            best = (7.0, None)
            near, runs, owners = [], [], []          # near: (distance, curve), or its place among the runs
            for eid, ent in self.sk.entities.items():
                if eid in exclude or self._layer_hidden(eid):
                    continue
                if ent["type"] == "text":            # text: anywhere inside its box
                    box = self.scr_many(vp, self.sk.text_box(eid))
                    if _inside_poly(box[:-1], (x, y)):
                        near.append((2.0, eid))
                        continue
                for pts in self.sk.polylines(eid, 64):
                    if len(pts) >= 2:
                        near.append((len(runs), None))
                        runs.append(pts)
                        owners.append(eid)
            if runs:                                 # every curve's distance at once, not one by one
                S = self.scr_many(vp, np.concatenate(runs))
                size = np.array([len(r) for r in runs])
                start = np.concatenate([[0], np.cumsum(size)[:-1]])
                A = S
                ab = np.concatenate([S[1:], S[-1:]]) - A
                ab[start + size - 1] = 0.0           # a run's last point: nothing joins it to the next run
                L2 = np.maximum((ab ** 2).sum(1), 1e-12)
                t = np.clip(((x - A[:, 0]) * ab[:, 0] + (y - A[:, 1]) * ab[:, 1]) / L2, 0, 1)
                d = np.minimum.reduceat(np.hypot(A[:, 0] + t * ab[:, 0] - x, A[:, 1] + t * ab[:, 1] - y), start)
            for dist, eid in near:
                if eid is None:
                    dist, eid = float(d[dist]), owners[dist]
                if dist < best[0]:
                    best = (dist, eid)
            if best[1]:
                return ("entity", best[1])
        return None

    def _id_of(self, h):
        return h[1] if h else None

    def snap(self, vp, x, y, anchor_uv=None, exclude=()):
        """Returns (uv, snap) where snap is ('point', pid) / ('on', eid) / None.
        Also sets self.infer to 'H'/'V' when the rubber band is near horizontal/vertical."""
        uv = self.uv(vp, x, y)
        self.infer = None
        self.infer_hits = []        # [(source uv, "H"/"V")] drawn as yellow dotted guides
        self._infer_cons = []       # [("horizontal"/"vertical", source ref)] applied to the new point on click
        self.infer_tan = None       # circle / arc the line being drawn is tangent to
        self.model_hover = None     # (part id, edge index) of the part edge being snapped to
        self._snap_vp = vp
        if getattr(self, "_snap_disabled", False) or not self.snap_enabled:
            return uv, None
        if uv is None:
            return None, None
        h_ents, h_pts = self._hidden_exclude()    # a hidden layer's curves are not snap targets either
        if h_ents:
            exclude = tuple(exclude) + tuple(h_ents) + tuple(h_pts)
        h = self.hit(vp, x, y, kinds=("point",), exclude=exclude)
        if h:
            self._acquire_source(h[1], anchor_uv)
            return np.array(self.sk.points[h[1]]), h
        screen = lambda q: self.scr(vp, q)
        xy = np.array([x, y], float)
        if self.snap_points and self._rectangle_snap_cache is None:
            self._rectangle_snap_cache = list(SS.rectangle_centres(self.sk))
        rects = self._rectangle_snap_cache
        if h_ents and rects:
            rects = [r for r in rects if not (set(r[2]) & h_ents)]
        target = SS.direct_targets(self.sk, screen, xy, exclude, self.snap_radius,
                                   rects,
                                   affine=not getattr(vp.cam, "perspective", False)) if self.snap_points else None
        if target and self.snap_relations and self.tool == "line" and anchor_uv is not None and target[1][0] == "quadrant":
            tangent = self._tangent_infer(vp, x, y, uv, np.asarray(anchor_uv, float), exclude)
            if tangent and np.linalg.norm(screen(tangent[0])-xy) < np.linalg.norm(screen(target[0])-xy):
                target = None
        if target:
            q, ref = target
            self._acquire_source(ref, anchor_uv)
            return q, ref
        mp = self._model_point_hit(vp, x, y)
        if mp:
            m_uv, key = mp
            self.model_hover = key
            return m_uv, ("mpt", tuple(m_uv), key)
        if self.snap_relations and self.tool == "line" and anchor_uv is not None:
            tan = self._tangent_infer(vp, x, y, uv, np.asarray(anchor_uv, float), exclude)
            if tan:
                t_uv, eid, kind = tan
                self.infer_tan = eid
                self.infer_hits.append((np.asarray(anchor_uv, float), "T"))
                return t_uv, (("tan", eid) if kind == "on" else None)
        curve_hit = self.hit(vp, x, y, kinds=("entity",), exclude=exclude)
        # candidate alignment sources: the line's start point first, then points/midpoints hovered earlier
        cands = []
        if anchor_uv is not None:
            cands.append((None, np.asarray(anchor_uv, float)))
        for ref in self._infer_src:
            if SS.ref_uses(ref, exclude):
                continue                    # (a dragged point isn't lined up with itself, or what moves with it)
            s_uv = self._src_uv(ref)
            if s_uv is not None:
                cands.append((ref, s_uv))
        pick = {}
        for ref, s_uv in cands if self.snap_guides else ():
            axis = self._axis_hit(vp, s_uv, x, y)
            if axis:
                distance = SS.axis_distance(screen, s_uv, xy, axis)
                if axis not in pick or distance < SS.axis_distance(screen, pick[axis][1], xy, axis):
                    pick[axis] = (ref, s_uv)
        if pick:
            u, v = uv
            if "H" in pick:
                v = pick["H"][1][1]
            if "V" in pick:
                u = pick["V"][1][0]
            uv = np.array([u, v])
            for axis, (ref, s_uv) in pick.items():
                self.infer_hits.append((s_uv, axis))
                if ref is None:
                    self.infer = axis       # the line being drawn gets its own horizontal/vertical constraint
                else:
                    self._infer_cons.append(("horizontal" if axis == "H" else "vertical", ref))
        h = curve_hit
        if pick and len(pick) == 1 and h:
            axis = next(iter(pick))
            qs = SS.guide_crossings(self.sk, h[1], uv, axis)
            if qs:
                q = min(qs, key=lambda q: np.linalg.norm(screen(q) - xy))
                if np.linalg.norm(screen(q) - xy) <= 12:
                    return q, ("on", h[1])
        if h and self.sk.entities[h[1]]["type"] in ("line", "circle", "arc") and not pick:
            uv = self._project_on(h[1], uv)
            if SS.contains(self.sk, h[1], uv):
                return uv, ("on", h[1])
        me = self._model_edge_hit(vp, x, y) if not pick else (
            self._model_edge_on_guide(vp, x, y, uv, pick) if len(pick) == 1 else None)
        if me:
            m_uv, key = me
            self.model_hover = key
            return m_uv, ("medge", key)
        return uv, None

    # ------------------------------------------------------------------ part edges in the sketch plane
    def _model_geo(self, vp):
        """Edges of the parts that lie in the sketch plane (the outline of the face being sketched on), as
        [(part id, edge index, uv polyline, [(uv, "corner"/"mid"/"centre")])]. Cached per part shape."""
        shapes = getattr(vp, "part_shapes", None) or {}
        key = tuple((pid, id(sh)) for pid, sh in shapes.items())
        if getattr(self, "_mgeo_key", None) == key:
            return self._mgeo
        out = []
        pl = self.plane
        n, o = np.asarray(pl.normal, float), np.asarray(pl.origin, float)
        for pid, shape in shapes.items():
            if shape is None:
                continue
            try:
                lo, hi = K.bbox(shape)
                tol = 1e-6 * max(1.0, float(np.linalg.norm(np.asarray(hi) - np.asarray(lo))))
                edges = K.edges(shape)
            except Exception:
                continue
            for ei, edge in enumerate(edges):
                try:
                    poly = np.asarray(K.discretize_edge(edge), float)
                except Exception:
                    continue
                if len(poly) < 2 or np.abs((poly - o) @ n).max() > tol:
                    continue
                uvs = np.array([pl.to_local(q) for q in poly])
                info = K.edge_info(edge)
                closed = np.linalg.norm(poly[0] - poly[-1]) < 1e-7
                pts = [] if closed else [(uvs[0], "corner"), (uvs[-1], "corner")]
                if "r" in info and "center" in info:
                    pts.append((np.array(pl.to_local(info["center"])), "centre"))
                elif not closed and len(uvs) >= 2:
                    d = uvs[-1] - uvs[0]
                    off = np.abs((uvs - uvs[0]) @ np.array([-d[1], d[0]])) / (np.linalg.norm(d) + 1e-12)
                    if off.max() < 1e-6 * max(1.0, float(np.linalg.norm(d))):
                        pts.append(((uvs[0] + uvs[-1]) / 2, "mid"))
                out.append((pid, ei, uvs, pts))
        self._mgeo_key, self._mgeo = key, out
        return out

    def _scr_many(self, vp, uvs):
        pl = self.plane
        W = pl.origin + np.outer(uvs[:, 0], pl.xdir) + np.outer(uvs[:, 1], pl.ydir)
        return np.asarray(vp.cam.to_screen(W), float)[:, :2]

    def _model_point_hit(self, vp, x, y, tol=10.0):
        """The corner, edge midpoint or circle centre of the face being sketched on nearest the cursor."""
        best = (tol, None)
        for pid, ei, _uvs, pts in self._model_geo(vp):
            if not pts:
                continue
            S = self._scr_many(vp, np.array([q for q, _w in pts]))
            d = np.hypot(S[:, 0] - x, S[:, 1] - y)
            i = int(np.argmin(d))
            # corners win over midpoints and centres at the same spot
            if d[i] < best[0] - (0.5 if pts[i][1] == "corner" else 0):
                best = (float(d[i]), (np.array(pts[i][0], float), (pid, ei, pts[i][1])))
        return best[1]

    def _model_edge_hit(self, vp, x, y, tol=7.0):
        """The nearest point on an edge of the face being sketched on, within a few pixels of the cursor."""
        best = (tol, None)
        P = np.array([x, y], float)
        for pid, ei, uvs, _pts in self._model_geo(vp):
            S = self._scr_many(vp, uvs)
            A, B = S[:-1], S[1:]
            AB = B - A
            t = np.clip(((P - A) * AB).sum(1) / np.maximum((AB * AB).sum(1), 1e-12), 0, 1)
            Q = A + AB * t[:, None]
            d = np.hypot(*(Q - P).T)
            i = int(np.argmin(d))
            if d[i] < best[0]:
                m_uv = uvs[i] + (uvs[i + 1] - uvs[i]) * t[i]
                best = (float(d[i]), (m_uv, (pid, ei, "on")))
        return best[1]

    def _model_edge_on_guide(self, vp, x, y, uv, pick, tol=12.0):
        """With a horizontal / vertical guide on, where the guide crosses an edge of the face near the cursor."""
        axis = next(iter(pick))
        k = 1 if axis == "H" else 0           # H: v is fixed; V: u is fixed
        c = float(uv[k])
        best = (tol, None)
        for pid, ei, uvs, _pts in self._model_geo(vp):
            a, b = uvs[:-1], uvs[1:]
            da, db = a[:, k] - c, b[:, k] - c
            for i in np.nonzero((da * db <= 0) & (np.abs(db - da) > 1e-12))[0]:
                q = a[i] + (b[i] - a[i]) * (da[i] / (da[i] - db[i]))
                q[k] = c
                sq = self.scr(vp, q)
                d = float(np.hypot(sq[0] - x, sq[1] - y))
                if d < best[0]:
                    best = (d, (q, (pid, ei, "on")))
        return best[1]

    def _model_point(self, uv, snap, pid=None):
        """A sketch point for a click snapped to the face being sketched on: a fixed point on a corner, edge
        midpoint or centre (so you can dimension from it), or a point held on the projected edge. pid: an existing
        point to hold there instead (one dragged onto the face's edges, #117)."""
        sk = self.sk
        if snap[0] == "mpt":
            if pid is None:
                pid = sk.add_point(*uv)
            sk.add_constraint("fix", pid, value=[float(uv[0]), float(uv[1])])
            return pid
        part, ei, _w = snap[1]
        vp = getattr(self, "_snap_vp", None)
        eid = None
        if vp is not None:
            class _Pk:
                kind, key = "edge", (part, ei)
            eid = self._use_edge(vp, _Pk(), construction=True, undo=False)
            if eid in sk.entities:
                sk.entities[eid]["helper"] = True
        if pid is None:
            pid = sk.add_point(*uv)
        if eid in sk.entities and sk.entities[eid]["type"] in ("line", "circle", "arc"):
            sk.add_constraint("point_on", pid, eid)
        else:
            sk.add_constraint("fix", pid, value=[float(uv[0]), float(uv[1])])
        return pid

    def _tangent_infer(self, vp, x, y, uv, A, exclude=()):
        """Tangent inference for the line being drawn from A: (uv, circle/arc id, "dir"|"on") or None.
        - starting at an arc's end, moving along the arc's tangent there snaps onto that tangent;
        - hovering near the point of a circle / arc where a line from A would touch it snaps to that point."""
        sk = self.sk
        sa = self.scr(vp, A)
        m = np.array([x - sa[0], y - sa[1]])
        nm = np.linalg.norm(m)
        start = self.chain_anchor if isinstance(self.chain_anchor, str) else None
        if start in sk.points and nm > 12:
            for eid, e in sk.entities.items():
                if e["type"] != "arc" or eid in exclude or start not in (e["p1"], e["p2"]):
                    continue
                rv = A - sk.P(e["c"])
                n = np.linalg.norm(rv)
                if n < 1e-9:
                    continue
                t = np.array([-rv[1], rv[0]]) / n
                st = self.scr(vp, A + t) - sa
                if np.linalg.norm(st) > 1e-9 and abs(_cross2(st / np.linalg.norm(st), m / nm)) < 0.05:
                    return A + t * float((uv - A) @ t), eid, "dir"
        best = (18.0, None)
        for eid, e in sk.entities.items():
            if e["type"] not in ("circle", "arc") or eid in exclude:
                continue
            c = sk.P(e["c"])
            r = sk.radius(eid)
            d = np.linalg.norm(A - c)
            if d <= r * 1.001 or r < 1e-9:
                continue
            base = math.atan2(A[1] - c[1], A[0] - c[0])
            ang = math.acos(r / d)
            for sgn in (1, -1):
                T = c + r * np.array([math.cos(base + sgn * ang), math.sin(base + sgn * ang)])
                sT = self.scr(vp, T)
                dist = math.hypot(sT[0] - x, sT[1] - y)
                if dist < best[0]:
                    best = (dist, (T, eid))
        if best[1]:
            return best[1][0], best[1][1], "on"
        return None

    # ---- inference sources: points / line midpoints the cursor has recently hovered over
    def _acquire_source(self, ref, anchor_uv=None):
        if anchor_uv is not None and not isinstance(ref, tuple) \
                and np.linalg.norm(self.sk.P(ref) - np.asarray(anchor_uv, float)) < 1e-9:
            return          # the line's own start point is already an inference source
        if ref in self._infer_src:
            self._infer_src.remove(ref)
        self._infer_src.append(ref)
        del self._infer_src[:-8]

    def _src_uv(self, ref):
        return SS.ref_position(self.sk, ref)

    def _axis_hit(self, vp, src_uv, x, y):
        """Fixed-pixel alignment tolerance, independent of guide length and zoom."""
        screen = lambda q: self.scr(vp, q)
        xy = np.array([x, y])
        if np.linalg.norm(screen(src_uv) - xy) <= 12:
            return None
        d, axis = min((SS.axis_distance(screen, src_uv, xy, a), a) for a in ("H", "V"))
        return axis if d <= self.snap_radius * SS.GUIDE_PX / SS.CAPTURE_PX else None

    def _source_point(self, ref):
        """Materialize an awakened virtual point only on commit."""
        if isinstance(ref, str):
            return ref if ref in self.sk.points else None
        q = self._src_uv(ref)
        if q is None:
            return None
        if ref[0] == "mid":
            for c in self.sk.constraints:
                if c["type"] == self._midpoint_type(ref[1]) and c["refs"][1] == ref[1]:
                    return c["refs"][0]
        pid = self._point_at(q, ref)
        self.sk.add_point_entity(pid)
        return pid

    def _project_on(self, eid, uv):
        e = self.sk.entities[eid]
        if e["type"] == "line":
            a, b = self.sk.P(e["p1"]), self.sk.P(e["p2"])
            d = b - a
            t = np.clip(((uv - a) @ d) / max(d @ d, 1e-12), 0, 1)
            return a + t * d
        if e["type"] in ("circle", "arc"):
            c = self.sk.P(e["c"])
            r = self.sk.radius(eid)
            v = uv - c
            n = np.linalg.norm(v)
            return c + (v / n * r if n > 1e-12 else np.array([r, 0]))
        return uv

    def _midpoint_type(self, eid):
        return "arc_midpoint" if self.sk.entities[eid]["type"] == "arc" else "midpoint"

    def _point_at(self, uv, snap, cons=()):
        """Create (or reuse) a point for a click; returns pid. `cons` are the horizontal/vertical
        inferences (from snap) to apply to a newly created point."""
        if snap and snap[0] == "point":
            return snap[1]
        if snap and snap[0] in ("mpt", "medge"):
            pid = self._model_point(uv, snap)
            for ctype, ref in (cons or []):
                src = self._source_point(ref)
                if src and src != pid and snap[0] == "medge":
                    self.sk.add_constraint(ctype, src, pid)
            return pid
        pid = self.sk.add_point(*uv)
        self._hold_to_snap(pid, snap)
        for ctype, ref in (cons or []):
            src = self._source_point(ref)
            if src and src != pid:
                self.sk.add_constraint(ctype, src, pid)
        return pid

    def _hold_to_snap(self, pid, snap):
        """Constrain point pid to what it was snapped to: on a curve, a midpoint, an intersection, a circle's
        quadrant or a rectangle's centre (a snap to another point is left to the caller)."""
        if snap and snap[0] in ("on", "tan"):
            self.sk.add_constraint("point_on", pid, snap[1])
        elif snap and snap[0] == "mid":
            self.sk.add_constraint(self._midpoint_type(snap[1]), pid, snap[1])
        elif snap and snap[0] == "intersection":
            for eid in snap[1]:
                self.sk.add_constraint("point_on", pid, eid)
        elif snap and snap[0] == "quadrant":
            eid, axis = snap[1:3]
            self.sk.add_constraint("point_on", pid, eid)
            self.sk.add_constraint(axis, self.sk.entities[eid]["c"], pid)
        elif snap and snap[0] == "rect_center":
            a, b = snap[1]
            diag = next((eid for eid, e in self.sk.entities.items()
                         if e["type"] == "line" and e.get("helper")
                         and {e["p1"], e["p2"]} == {a, b}), None)
            if diag is None:
                diag = self.sk.add_line(a, b, True)
                self.sk.entities[diag]["helper"] = True
            self.sk.add_constraint("midpoint", pid, diag)

    # ---- a point dragged with Select snaps as a point being drawn does, and is held there on release (#117)
    def _dragging_point(self) -> bool:
        """Is a point being dragged with Select (so its snap marker and guides are drawn)?"""
        d = self._drag
        return bool(d and d.get("pushed") and d.get("kind") == "point" and self.tool == "select")

    def _drag_exclude(self, pid) -> set:
        """What a dragged point mustn't snap to: itself, the curves it belongs to (and their other points), and
        the points already coincident with it — they all move with it."""
        sk = self.sk
        own = {eid for eid in sk.entities if pid in sk.entity_points(eid)}
        out = {pid} | own
        for eid in own:
            out.update(sk.entity_points(eid))
        for c in sk.constraints:
            if c["type"] == "coincident" and pid in c["refs"]:
                out.update(c["refs"])
        return out

    def _drag_point_snap(self, vp, x, y, pid):
        """(uv, snap) for point pid dragged to screen (x, y): snapped to a point, curve, midpoint … if one is near,
        else (the mouse position, on any horizontal / vertical guide it is near, None)."""
        uv, snap = self.snap(vp, x, y, exclude=self._drag_exclude(pid))
        if snap is not None and snap[0] == "tan":
            snap = ("on", snap[1])
        return uv, snap

    def _hold_dragged(self, vp, pid, snap, bad0=()):
        """A dragged point let go on what it snapped to: coincident with a point, or held on the curve, midpoint
        … as a click there would be. Nothing is added if the sketch's other constraints won't allow it."""
        sk = self.sk
        saved = sk.to_dict()
        before = {c["id"] for c in sk.constraints}
        if snap[0] == "point":
            other = snap[1]
            if other == pid or any(c["type"] == "coincident" and set(c["refs"]) == {pid, other}
                                   for c in sk.constraints):
                return
            sk.add_constraint("coincident", pid, other)
        elif snap[0] in ("mpt", "medge"):
            self._model_point(np.array(sk.points[pid], float), snap, pid=pid)
        elif snap[0] in ("on", "mid") and any(c["type"] in ("point_on", "midpoint", "arc_midpoint") and
                                              c["refs"] == [pid, snap[1]] for c in sk.constraints):
            return                                       # (held there already)
        else:
            self._hold_to_snap(pid, snap)
        new = [c["id"] for c in sk.constraints if c["id"] not in before]
        if new and not self._solve_without_new_failures(bad0, keep=new):
            sk.__dict__.update(Sketch.from_dict(saved).__dict__)
            sk.solve(ignore=bad0)
            self._flash(vp, "Not joined there: the sketch's other constraints don't allow it")

    def _keep_true_guides(self, vp, pid):
        """After a drag's solve: the marker sits on the point where it really is (its constraints may keep it from
        the mouse), and only the guides it is really level with or above / below stay (#151)."""
        q = np.array(self.sk.points[pid], float)
        self.cursor_uv = q
        P = np.array(self.scr(vp, q), float)
        off = lambda ref_uv, axis: SS.axis_distance(lambda a: self.scr(vp, a), ref_uv, P, axis)
        self.infer_hits = [(s, a) for s, a in self.infer_hits if a not in ("H", "V") or off(s, a) <= 1.0]
        kept = {a for _s, a in self.infer_hits}
        self._infer_cons = [(t, ref) for t, ref in self._infer_cons if ("H" if t == "horizontal" else "V") in kept]

    def _hold_to_guides(self, pid, cons, bad0=()):
        """A dragged point let go on a horizontal / vertical guide: constrained to the point the guide comes from, as
        a point drawn there would be (#151). A guide the sketch's other constraints already keep it on, or won't
        allow, adds nothing."""
        for ctype, ref in cons:
            sk = self.sk
            saved = sk.to_dict()
            src = self._source_point(ref)
            if src is None or src == pid:
                continue
            sk.solve(ignore=bad0)
            free = sk.status.get("dof", 0)
            c = sk.add_constraint(ctype, src, pid)
            if not self._solve_without_new_failures(bad0, keep=[c["id"]]) or sk.status.get("dof", 0) >= free:
                sk.__dict__.update(Sketch.from_dict(saved).__dict__)
                sk.solve(ignore=bad0)

    # ---- picked with Select besides the sketch's own points and curves (#121): its areas (the blue regions), for
    # Extrude / Revolve / Sweep from the sketch to use, and parts' edges, corners and faces, for Use (U) to project.
    # An area is kept as a point inside it, so the pick lasts while the areas are worked out again after an edit;
    # the part picks are the view's own selection (drawn as picks there; set aside when the sketch closes).
    MODEL_KINDS = ("edge", "vertex", "face")

    def _area_meshes(self, vp):
        return next((ms for fid, _sr, ms in getattr(vp, "sketches", ()) if fid == self.fid), [])

    def _area_index(self, vp, uv):
        """Which of this sketch's areas (as the view draws them) point uv is in, or None."""
        if uv is None:
            return None
        pl = self.plane
        o, xd, yd = (np.asarray(a, float) for a in (pl.origin, pl.xdir, pl.ydir))
        q = np.asarray(uv, float)
        for ri, m in enumerate(self._area_meshes(vp)):
            if not len(m.tris):
                continue
            V = np.asarray(m.verts, float) - o
            P = np.column_stack((V @ xd, V @ yd))[np.asarray(m.tris)]          # (n, 3, 2) triangles in the plane
            a, b, c = P[:, 0], P[:, 1], P[:, 2]
            cross = lambda s, t, p: (t[:, 0] - s[:, 0]) * (p[1] - s[:, 1]) - (t[:, 1] - s[:, 1]) * (p[0] - s[:, 0])
            d1, d2, d3 = cross(a, b, q), cross(b, c, q), cross(c, a, q)
            eps = 1e-12
            inside = ((d1 >= -eps) & (d2 >= -eps) & (d3 >= -eps)) | ((d1 <= eps) & (d2 <= eps) & (d3 <= eps))
            if inside.any():
                return ri
        return None

    def area_indices(self, vp) -> set:
        """The areas picked, by their index among the sketch's areas as now drawn."""
        out = set()
        for uv in getattr(self, "area_picks", ()):
            ri = self._area_index(vp, uv)
            if ri is not None:
                out.add(ri)
        return out

    def area_points(self) -> list:
        """The areas picked, as a point (world) inside each."""
        return [np.asarray(self.plane.to_world(float(u), float(v)), float) for u, v in getattr(self, "area_picks", ())]

    def model_picks(self, vp) -> list:
        return [pk for pk in getattr(vp, "selection", ()) if pk.kind in self.MODEL_KINDS]

    def _other_pick(self, vp, x, y):
        """Under the mouse, if not one of the sketch's own points or curves: a part's corner or edge (they're thin,
        so they come first), else one of the sketch's areas, else a part's face. ("model", Pick) / ("area", uv)."""
        try:
            pk = vp.pick(x, y, kinds={"vertex", "edge"})
        except Exception:
            pk = None
        if pk is not None:
            return ("model", pk)
        uv = self.uv(vp, x, y)
        if self._area_index(vp, uv) is not None:
            return ("area", uv)
        try:
            pk = vp.pick(x, y, kinds={"face"})
        except Exception:
            pk = None
        return ("model", pk) if pk is not None else None

    def _other_hover(self, vp, x, y):
        """With Select, what a click on something other than the sketch's own points and curves would pick (one of
        its areas, a part's corner, edge or face), as the view's hover: it lights up yellow first, as the curves do
        (#121)."""
        target = self._other_pick(vp, x, y)
        if target is None:
            return None
        kind, val = target
        if kind == "area":
            from .viewport import Pick
            ri = self._area_index(vp, val)
            return Pick("region", (self.fid, ri)) if ri is not None else None
        return val

    def _toggle_other_pick(self, vp, target):
        kind, val = target
        if kind == "area":
            picks = getattr(self, "area_picks", [])
            ri = self._area_index(vp, val)
            same = [uv for uv in picks if self._area_index(vp, uv) == ri]
            self.area_picks = [uv for uv in picks if not any(uv is s for s in same)] if same else \
                picks + [np.asarray(val, float)]
        elif hasattr(vp, "toggle"):
            vp.toggle(val)
        vp.update()

    def clear_other_picks(self, vp=None):
        self.area_picks = []
        vp = vp or getattr(self, "_last_vp", None)
        if vp is not None and self.model_picks(vp):
            vp.selection = [pk for pk in vp.selection if pk.kind not in self.MODEL_KINDS]
            vp.selectionChanged.emit()
            vp.update()

    def use_picked(self, vp=None) -> int:
        """Use (U) on the parts' edges, corners and faces picked: project them all into the sketch, as fixed
        geometry (a face: its edges). The number of curves and points made."""
        vp = vp or getattr(self, "_last_vp", None)
        picks = self.model_picks(vp) if vp is not None else []
        if not picks:
            return 0
        import types
        sk = self.sk
        self.push_undo()
        made, edges = 0, []
        for pk in picks:
            pid = pk.key[0]
            shape = vp.part_shapes.get(pid)
            if shape is None:
                continue
            if pk.kind == "vertex":
                try:
                    q = K.vertex_points(shape)[pk.key[1]]
                except Exception:
                    continue
                uv = np.asarray(self.plane.to_local(q), float)
                p = sk.add_point(*uv)
                sk.add_constraint("fix", p, value=uv.tolist())
                made += 1
            elif pk.kind == "edge":
                edges.append((pid, pk.key[1], False))
            else:
                seams = K.seam_edge_indices(shape)            # (not real edges: where a round face closes)
                edges += [(pid, ei, True) for ei in sorted(K.face_edge_indices(shape, [pk.key[1]])) if ei not in seams]
        seen = set()
        for pid, ei, of_face in edges:
            if (pid, ei) in seen:
                continue                                       # (an edge two picked faces share: once)
            seen.add((pid, ei))
            if of_face:
                poly = np.asarray(K.discretize_edge(K.edges(vp.part_shapes[pid])[ei]), float)
                uvs = np.array([self.plane.to_local(q) for q in poly]) if len(poly) else np.zeros((0, 2))
                if len(uvs) and float(np.ptp(uvs, axis=0).max()) < 1e-7:
                    continue                                   # an edge of the face seen end-on: not a point
            if self._use_edge(vp, types.SimpleNamespace(kind="edge", key=(pid, ei)), undo=False) is not None:
                made += 1
        if not made:
            self.undo_stack.pop()
            self._flash(vp, "Nothing there could be projected into the sketch")
            return 0
        self.clear_other_picks(vp)
        self.changed(True)
        return made

    # ================================================================== mouse
    def mouse_press(self, vp, x, y, e) -> bool:
        self._sync_default_layer()
        self._end_editor()
        if self._paste is not None:                # the pasted copy goes down here
            self._move_paste(self.uv(vp, x, y))
            self._finish_paste()
            self._swallow_release = True
            return True
        if self._pat.pop("swallow", False):        # this click only closed the first direction's box
            return True
        if getattr(self, "_flashing", False):
            self._flashing = False                 # a warning stays up until the next click
            self._prompt_label = None
        t = self.tool
        mods = e.modifiers()
        self._snap_disabled = bool(mods & Qt.ShiftModifier) and (t in DRAW_TOOLS | {"slot"} or self._placing())
        self._last_vp = vp
        if t == "select":
            h = self.hit(vp, x, y)
            if h is None:
                # not on the sketch's own points or curves: on one of its areas, or a part's edge, corner or face?
                # (picked on let-go, if it's a click rather than a box: #121)
                self._press_target = self._other_pick(vp, x, y)
                if self._press_target is None and not (mods & (Qt.ShiftModifier | Qt.ControlModifier)):
                    self.selection = []
                    self.clear_other_picks(vp)
                self._drag = None
                self._box_start = (x, y)
                self._box = None
                return True
            hid = h[1]
            if str(hid).startswith("pat:"):         # a pattern's "×N": change the count
                self._drag = None
                self.edit_pattern_count(vp, hid)
                return True
            if self._locked_id(hid):                  # a locked layer's curve: visible and snappable, not selectable
                self._drag = None
                return True
            if hid not in self.selection:
                self.selection.append(hid)
                self._drag = {"id": hid, "kind": h[0], "start": self.uv(vp, x, y), "pushed": False, "toggle": False}
            else:
                self._drag = {"id": hid, "kind": h[0], "start": self.uv(vp, x, y), "pushed": False, "toggle": True}
            return True
        if t in CONSTRAINT_TOOLS:
            h = self.hit(vp, x, y, kinds=("point", "entity"))
            if h:
                if h[1] in self.cons_picks:
                    self.cons_picks.remove(h[1])
                else:
                    self.cons_picks.append(h[1])
                self.selection = list(self.cons_picks)
                if self._apply_constraint(t, self.cons_picks):
                    self.cons_picks = []
                    self.selection = []
            return True
        if t == "dimension":
            return self._dimension_click(vp, x, y)
        if t == "use":
            pk = vp.pick(x, y, kinds={"edge"})
            if pk:
                self._use_edge(vp, pk)
            return True
        if t == "trim":
            h = self.hit(vp, x, y, kinds=("entity",))
            if h:
                if self._layer_locked(h[1]):
                    self._flash(vp, tr("That curve is on a locked layer"))
                    return True
                lay = self.sk.entities[h[1]].get("layer")
                before = set(self.sk.entities)
                self._trim(h[1], self.uv(vp, x, y))
                if lay:
                    for nid in set(self.sk.entities) - before:
                        self.sk.entities[nid]["layer"] = lay
            return True
        if t == "use_intersect":
            pk = vp.pick(x, y, kinds={"face"})
            if pk:
                self._intersect_face(vp, pk)
            return True
        if t == "sk_extend":
            h = self.hit(vp, x, y, kinds=("entity",))
            if h and self._layer_locked(h[1]):
                self._flash(vp, tr("That curve is on a locked layer"))
                return True
            if h:
                self.push_undo()
                try:
                    OPS.extend(self.sk, h[1], self.uv(vp, x, y))
                except ValueError as err:
                    self.undo_stack.pop()
                    self._flash(vp, str(err))
                    return True
                self.changed(True)
            return True
        if t == "sk_split":
            h = self.hit(vp, x, y, kinds=("entity",))
            if h and self._layer_locked(h[1]):
                self._flash(vp, tr("That curve is on a locked layer"))
                return True
            if h:
                self.push_undo()
                try:
                    OPS.split(self.sk, h[1], self.uv(vp, x, y))
                except ValueError as err:
                    self.undo_stack.pop()
                    self._flash(vp, str(err))
                    return True
                self.changed(True)
            return True
        if t == "sk_erase":
            h = self.hit(vp, x, y, kinds=("point", "entity"))
            if h:
                if self._locked_id(h[1]):
                    self._flash(vp, tr("That curve is on a locked layer"))
                    return True
                self.selection = [h[1]]
                self.delete_selection()
            return True
        if t in DRAW_TOOLS:
            return self._draw_click(vp, x, y)
        if t in PICK_FIRST_TOOLS and not self._placing() and self.hit(vp, x, y, kinds=("point", "entity")) is None:
            self._box_start, self._box = (x, y), None   # a box, or (let go without dragging) a click: mouse_release
            return True
        if t in ("sk_fillet", "sk_chamfer", "offset", "slot", "sk_mirror", "sk_lpattern", "sk_cpattern",
                 "sk_transform", "sk_copy", "sk_scale"):
            return self._ops_click(vp, x, y, e)
        return False

    # ------------------------------------------------------------------ edits next to constraints that already fail
    # A sketch can hold a constraint that can't be met (two lengths on one line, say). That mustn't freeze the rest
    # of the sketch: a drag or a dimension edit is judged only on whether it makes something fail that didn't
    # before, and the constraints already failing sit out its solve (so they don't pull the geometry about).
    def _failing_now(self, data=None) -> set:
        """Ids of the constraints that can't be met in the sketch as it is (or as `data`, a saved sketch, is)."""
        probe = Sketch.from_dict(data if data is not None else self.sk.to_dict())
        probe.solve()
        return set(probe.status.get("bad", ()))

    def _solve_without_new_failures(self, before, weights=None, keep=()) -> bool:
        """Solve with the constraints in `before` (already failing) left out, except those in `keep` (the one being
        added or edited). True when nothing fails that didn't before and none of `keep` fails."""
        before, keep = set(before), set(keep)
        self.sk.solve(weights=weights, ignore=before - keep)
        bad = set(self.sk.status.get("bad", ()))
        return not (bad - before) and not (bad & keep)

    def mouse_drag(self, vp, x, y, e):
        if self.tool in DRAW_TOOLS:
            self.mouse_move(vp, x, y, e)
            return
        if self._box_start is not None and self.tool in BOX_TOOLS:
            if self._box is not None or abs(x - self._box_start[0]) + abs(y - self._box_start[1]) > 3:
                self._box = (self._box_start[0], self._box_start[1], x, y)
            return
        d = self._drag
        if not d or self.tool != "select":
            return
        if d.get("kind") in ("point", "entity") and self._locked_id(d.get("id")):
            self._drag = None          # (the layer was locked after the drag began)
            return
        uv = self.uv(vp, x, y)
        if uv is None:
            return
        if not d["pushed"]:
            self.push_undo()
            d["pushed"] = True
            d["orig"] = self.sk.to_dict()
            d["bad0"] = self._failing_now(d["orig"])
            self._rectangle_snap_cache = None
        sk = self.sk
        kind, i = d["kind"], d["id"]
        delta = uv - d["start"]
        if kind == "constraint":
            for c in sk.constraints:
                if c["id"] == i:
                    c["pos"] = uv.tolist()
                    if c["type"] == "angle" and not c.get("expr"):
                        # dragged into another corner: it measures that corner's angle now, as Onshape (#138)
                        corner = sk.angle_corner(c["refs"][0], c["refs"][1], uv)
                        if corner is not None:
                            c["sides"], c["value"] = list(corner[0]), float(corner[1])
            self._notify_change(False)
            return
        # restore original then apply the drag delta (avoids drift)
        base = Sketch.from_dict(d["orig"])
        sk.points = base.points
        for eid, ent in base.entities.items():
            if eid in sk.entities and "r" in ent:
                sk.entities[eid]["r"] = ent["r"]
        weights = {}
        if kind == "point":
            if i == ORIGIN:
                return
            # snapped (with the sketch as it was before the drag, so what it snaps to stays put): onto that point,
            # curve, midpoint …; held there when let go. Shift: no snapping, as when drawing (#117)
            self._snap_disabled = bool(e is not None and e.modifiers() & Qt.ShiftModifier)
            s_uv, snap = self._drag_point_snap(vp, x, y, i)
            d["snap"], d["cons"] = snap, ()
            target = np.asarray(s_uv, float) if s_uv is not None and (snap is not None or self.infer_hits) else \
                np.array(base.points[i]) + delta
            self.cursor_uv, self.snap_info = target, snap
            sk.points[i] = target.tolist()
            weights = {(i, 0): 1e3, (i, 1): 1e3}
        elif kind == "entity":
            ent = sk.entities[i]
            if ent["type"] == "circle":
                c = np.array(base.points[ent["c"]])
                ent["r"] = float(max(np.linalg.norm(uv - c), 1e-3))
                weights = {(i, "r"): 1e3}
            else:
                for pid in sk.entity_points(i):
                    if pid == ORIGIN:
                        continue
                    sk.points[pid] = (np.array(base.points[pid]) + delta).tolist()
                    weights[(pid, 0)] = 1e3
                    weights[(pid, 1)] = 1e3
        if not self._solve_without_new_failures(d.get("bad0", ()), weights):
            # couldn't satisfy constraints with the dragged geometry there: fall back to the original
            base = Sketch.from_dict(d["orig"])
            sk.points = base.points
            for eid, ent in base.entities.items():
                if eid in sk.entities and "r" in ent:
                    sk.entities[eid]["r"] = ent["r"]
            sk.solve(ignore=d.get("bad0", ()))
        if kind == "point":
            self._keep_true_guides(vp, i)
            d["cons"] = tuple(self._infer_cons)
        self._notify_change(False)

    def _box_pick(self, vp, box, additive):
        """Select the curves and loose points inside a dragged box: left-to-right takes what is fully enclosed,
        right-to-left also what the box touches."""
        rect = boxsel.norm_rect(*box)
        crossing = boxsel.is_crossing(*box)
        sk = self.sk
        ids, used = [], set()
        for eid, ent in sk.entities.items():
            if ent["type"] == "point":
                continue
            used.update(sk.entity_points(eid))          # (even unpickable ones hold their points out of the loose-points pass)
            if self._layer_hidden(eid) or self._layer_locked(eid):
                continue
            pts = sk.polyline(eid, 64)
            if len(pts) < 2:
                continue
            S = np.array([self.scr(vp, q) for q in pts])
            if boxsel.polyline_selected(S, rect, crossing):
                ids.append(eid)
        for pid, q in sk.points.items():
            if pid in used or self._point_hidden(pid) or self._point_locked(pid):
                continue
            sx, sy = self.scr(vp, q)
            if rect[0] <= sx <= rect[2] and rect[1] <= sy <= rect[3]:
                ids.append(pid)
        if not additive:
            self.selection = []
        for i in ids:
            if i not in self.selection:
                self.selection.append(i)

    def mouse_release(self, vp, x, y, e, moved):
        if self._swallow_release:                  # (the click that put a paste down)
            self._swallow_release = False
            return
        if self._box_start is not None:
            box, self._box, self._box_start = self._box, None, None
            target, self._press_target = getattr(self, "_press_target", None), None
            if box is not None and self.tool == "select":
                self._box_pick(vp, box, bool(e.modifiers() & (Qt.ShiftModifier | Qt.ControlModifier)))
            elif box is None and self.tool == "select" and target is not None:
                self._toggle_other_pick(vp, target)         # a click on an area, or a part's edge / face (#121)
            elif box is not None and self.tool in PICK_FIRST_TOOLS:
                self._pat.update(step="select", start=None)
                self._box_pick(vp, box, True)              # (adds, as clicks do with these tools)
                self.selection = [i for i in self.selection if i in self.sk.entities]
            elif self.tool in PICK_FIRST_TOOLS:
                self._ops_click(vp, x, y, e)
            return
        d = self._drag
        self._drag = None
        if self.tool == "select" and d:
            if d.get("pushed"):
                if d["kind"] == "point" and d.get("snap") is not None:
                    self._hold_dragged(vp, d["id"], d["snap"], d.get("bad0", ()))     # (#117)
                if d["kind"] == "point" and d.get("cons"):
                    self._hold_to_guides(d["id"], d["cons"], d.get("bad0", ()))       # (#151)
                self.snap_info, self.infer_hits, self.model_hover = None, [], None
                self.changed(True)
            elif d.get("toggle") and not moved:
                if d["id"] in self.selection:
                    self.selection.remove(d["id"])
        if self.tool in DRAW_TOOLS and moved and self.temp and self.tool in ("circle", "rect", "center_rect", "hexagon", "line"):
            # click-drag-release drawing
            self._snap_disabled = bool(e is not None and e.modifiers() & Qt.ShiftModifier)
            self._draw_click(vp, x, y)

    PASSIVE_TOOLS = ("select", "sk_fillet", "sk_chamfer", "offset", "sk_split", "sk_extend", "sk_mirror",
                     "sk_lpattern", "sk_cpattern", "sk_transform", "sk_copy", "sk_scale", "sk_erase")

    def mouse_move(self, vp, x, y, e):
        """Track the mouse. Returns False when nothing on screen changed (just moving over empty space or
        the same item with the select tool), so the view needn't be redrawn for every mouse move."""
        before = (self.hover, getattr(vp, "hover", None), getattr(self, "_dim_over_item", None))
        self._pat.pop("swallow", None)
        if self._paste is not None:
            uv = self.uv(vp, x, y)
            self.cursor_uv = uv
            self._move_paste(uv)
            return True
        self._mouse_move(vp, x, y, e)
        self._show_source(vp)
        if self.tool in PATTERN_TOOLS and self.selection:
            return True                                      # (what to do next follows the mouse)
        if (self.tool in self.PASSIVE_TOOLS and not self._placing()) or self.tool in CONSTRAINT_TOOLS:
            return before != (self.hover, getattr(vp, "hover", None), getattr(self, "_dim_over_item", None))
        return True

    def _mouse_move(self, vp, x, y, e):
        self._mouse_xy = (x, y)
        self._snap_disabled = bool(e is not None and e.modifiers() & Qt.ShiftModifier) and (
            self.tool in DRAW_TOOLS | {"slot"} or self._placing())
        anchor = None
        if self.tool == "line" and self.chain_anchor is not None:
            anchor = self.sk.P(self.chain_anchor) if isinstance(self.chain_anchor, str) else self.chain_anchor
        if self.tool == "slot" and self.temp:
            anchor = self.temp[0][0]
        if self._placing():
            anchor = self._pat["start"]
        anchor = self._draw_anchor(anchor)
        uv, snap = (self.snap(vp, x, y, anchor)
                    if self.tool in DRAW_TOOLS or self.tool in ("dimension", "slot") or self._placing()
                    else (self.uv(vp, x, y), None))
        self.cursor_uv = uv
        self.snap_info = snap
        if self.tool == "arc_center" and len(self.temp) == 2 and uv is not None:
            c = self.temp[0][0]
            ang = math.atan2(uv[1] - c[1], uv[0] - c[0])
            if self._last_ang is not None:
                da = (ang - self._last_ang + math.pi) % (2 * math.pi) - math.pi
                self.arc_sweep += da
            self._last_ang = ang
        if self.tool == "select" or self.tool in CONSTRAINT_TOOLS or self.tool in (
                "sk_fillet", "sk_chamfer", "offset", "sk_split", "sk_extend", "sk_mirror", "sk_lpattern",
                "sk_cpattern", "sk_transform", "sk_copy", "sk_scale", "sk_erase"):
            kinds = ("point", "entity", "constraint") if self.tool == "select" else (
                ("point",) if self.tool in ("sk_fillet", "sk_chamfer") else
                ("entity",) if self.tool in ("offset", "sk_split", "sk_extend") else ("point", "entity"))
            self.hover = self._id_of(self.hit(vp, x, y, kinds))
            if self.tool == "select" and self.hover in self.sk.entities and self._in_badge_zone():
                self.hover = None                 # on the way to a point's badge, not to its curve (#168)
        else:
            self.hover = None
        if self.tool == "select":
            vp.hover = self._other_hover(vp, x, y) if self.hover is None else None
        elif self.tool not in ("use_intersect", "dimension", "use"):
            vp.hover = None                     # (left from Select)
        if self.tool == "use_intersect":
            vp.hover = vp.pick(x, y, kinds={"face"})
        if self.tool in ("dimension", "use"):
            # show which part edge a click would pick up
            pk = None
            sh = self.hit(vp, x, y, kinds=("point", "entity")) if self.tool == "dimension" else None
            if self.tool == "dimension" and self.dim_second is None:
                self.hover = self._id_of(sh)            # (#106) what a click would dimension lights up
            if self.tool == "use" or (sh is None and (self.tool != "dimension" or self.dim_second is None)):
                pk = vp.pick(x, y, kinds={"edge"})
            vp.hover = pk
            # the dimension follows the mouse once its items are picked, so the next click clearly places it
            self._dim_over_item = sh is not None or pk is not None

    def double_click(self, vp, x, y, e):
        if self.tool in ("spline", "spline_cp") and self.temp:
            self._finish_spline(vp)
            return
        h = self.hit(vp, x, y, kinds=("entity",)) if self.tool == "select" else None
        if h and self.sk.entities.get(h[1], {}).get("type") == "text":
            self.edit_text(vp, h[1])
            return
        if h and "rho" in self.sk.entities.get(h[1], {}):
            eid = h[1]

            def set_rho(rho, eid=eid):
                w = OPS.conic_weight(rho)
                self.sk.entities[eid]["weights"] = [1.0, w, 1.0]
                self.sk.entities[eid]["rho"] = float(rho)
            self._prompt(vp, self.uv(vp, x, y), "Conic rho (a number from 0 to 1)", self.sk.entities[eid]["rho"],
                         set_rho, minimum=1e-6)
            return
        h = self.hit(vp, x, y, kinds=("constraint",))
        if h and str(h[1]).startswith("pat:"):
            self.edit_pattern_count(vp, h[1])
            return
        if h:
            c = self._constraint(h[1])
            if c and c["type"] in DIMENSIONS:
                self.edit_dimension(vp, c)
                return
        if self.tool == "line":
            self.drop_unused_line_start()
            self.chain_anchor = None
            self.temp = []

    def escape(self):
        had_editor = self._editor is not None
        self._end_editor()
        if self._paste is not None:                # Esc: the copy just pasted goes again
            self._paste = None
            self.undo()
            if self.redo_stack:
                self.redo_stack.pop()              # (nothing to redo: it was never put down)
            self._notify_change(True)
            return
        if self.tool in ("spline", "spline_cp") and len(self.temp) >= 2:
            self._finish_spline()             # Esc keeps the curve drawn so far, like the line chain
            return
        if not had_editor and self._placing():          # one step back; a finished first direction is kept
            if self._pat["start"] is not None:
                self._pat["start"] = None
            elif self._pat["step"] == "second":
                self._finish_pick_tool()
            else:
                self._pat["step"] = "select"
            return
        if self.temp or self.chain_anchor is not None or self.dim_first or self.cons_picks:
            self.drop_unused_line_start()
            self._reset_tool_state()
            self.selection = []
        elif had_editor:
            pass                      # first Esc just dismisses the dimension box
        elif self.tool != "select":
            self.set_tool("select")
        else:
            self.selection = []
            self.clear_other_picks()

    def key_press(self, vp, e) -> bool:
        k = e.key()
        if k == Qt.Key_Escape:
            self.escape()
            if self.tool in PATTERN_TOOLS:
                vp.status_text = self.hint()
            return True
        if k in (Qt.Key_Return, Qt.Key_Enter) and self.tool in PATTERN_TOOLS:
            if self._placing() and self._pat["step"] == "second":
                self._finish_pick_tool()
            elif any(i in self.sk.entities for i in self.selection):
                self._pat["step"] = "place"
            vp.status_text = self.hint()
            return True
        if k in (Qt.Key_Return, Qt.Key_Enter) and self.tool in ("spline", "spline_cp") and self.temp:
            self._finish_spline(vp)
            return True
        if k in (Qt.Key_Delete, Qt.Key_Backspace):
            self.delete_selection()
            return True
        if k == Qt.Key_Space and not e.modifiers():
            self.selection = []                  # Space deselects everything: the areas and part picks too (#121)
            self.cons_picks = []
            self.clear_other_picks(vp)
            return True
        if e.modifiers() & Qt.ControlModifier:
            if k == Qt.Key_Z:
                self.undo()
                return True
            if k == Qt.Key_Y:
                self.redo()
                return True
            if k == Qt.Key_A:
                self.selection = list(self.sk.entities)
                return True
            return False
        tool = self.key_tool(k, e.modifiers())
        if k == Qt.Key_Q and not e.modifiers():
            self.toggle_construction()
            return True
        if tool:
            self.set_tool(tool)
            return True
        return False

    # Onshape's sketch keys (as far as FreeShape has the tool); R stays the corner rectangle, X is Extend as in
    # Onshape (Shift+X is the polygon — a hexagon to start)
    KEYS = {"L": "line", "R": "rect", "C": "circle", "A": "arc3", "D": "dimension", "I": "coincident",
            "H": "horizontal", "V": "vertical", "E": "equal", "T": "tangent", "P": "point", "U": "use",
            "O": "offset", "B": "parallel", "M": "trim", "X": "sk_extend"}
    SHIFT_KEYS = {"L": "perpendicular", "O": "concentric", "J": "fix", "M": "midpoint", "Q": "symmetric",
                  "A": "arc_tan", "F": "sk_fillet", "S": "point", "X": "polygon"}

    @classmethod
    def key_tool(cls, key, mods) -> str | None:
        """The sketch tool a key (with Shift or nothing) starts, or None."""
        try:
            ch = chr(int(key))
        except (ValueError, TypeError, OverflowError):
            return None
        m = mods & (Qt.ShiftModifier | Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier)
        if m == Qt.ShiftModifier:
            return cls.SHIFT_KEYS.get(ch)
        if not m:
            return cls.KEYS.get(ch)
        return None

    # ================================================================== editing commands
    def delete_selection(self):
        self.selection = [i for i in self.selection if not self._locked_id(i)]   # locked curves can't be deleted
        if not self.selection:
            return
        sk = self.sk
        # as Onshape (#168, #170): a curve's end or centre point isn't deleted (nor the curve with it) — its
        # constraints go one by one, by their badges (hover the point to see them); a join's badge pulls apart the
        # curves that meet there. Points of their own (the Point tool) are deleted as before.
        joins = [i[len(JOIN):] for i in self.selection if isinstance(i, str) and i.startswith(JOIN)]
        ends = [i for i in self.selection if i in sk.points and i != ORIGIN and sk.curves_at(i)]
        rest = [i for i in self.selection if i not in ends and not (isinstance(i, str) and i.startswith(JOIN))]
        self.push_undo()
        changed = False
        for pid in joins:
            changed |= sk.split_join(pid)
        if rest:
            sk.delete(self._with_whole_links(rest))
            changed = True
        if not changed:
            self.undo_stack.pop()
            vp = getattr(self, "_last_vp", None)
            if vp is not None:
                self._flash(vp, tr("A curve's end can't be deleted on its own — to remove a constraint, select its "
                                   "badge (hover the point to see them); to delete the curve, select the curve"))
            return
        self.selection = []
        self.changed(True)

    def _link_key(self, c):
        """A projected / intersected curve's fixes share one badge (#161): what they have in common."""
        import json
        src = c.get("src") if isinstance(c, dict) else None
        if c.get("type") != "fix":
            return None
        if not isinstance(src, dict):
            # a curve fixed with the Fix tool (a fix on each of its points): one badge too, on the curve (#161)
            ent = self._link_entity(c)
            e = self.sk.entities.get(ent)
            if e is None or e["type"] == "point":
                return None
            fixed = {k["refs"][0] for k in self.sk.constraints
                     if k.get("type") == "fix" and k.get("refs") and not isinstance(k.get("src"), dict)}
            pts = [q for q in self.sk.entity_points(ent) if q != ORIGIN]
            return ("fix", ent) if pts and all(q in fixed for q in pts) else None
        return (src.get("of", "use"), json.dumps(src.get("ref"), sort_keys=True), src.get("piece"),
                self._link_entity(c))

    def _link_entity(self, c):
        """The curve a projected / intersected fix's point belongs to (or the point entity itself)."""
        pid = (c.get("refs") or [None])[0]
        if pid in self.sk.entities:
            return pid
        best = None
        for k, e in self.sk.entities.items():
            if pid in self.sk.entity_points(k):
                if e["type"] != "point":
                    return k
                best = best or k
        return best

    # set by the main window when the sketch opens (#123): a part's name ("Part 1 (Extrude 1)"), and the model
    # edge / face a reference names, in the model as it is before the sketch — None when they can't be found
    source_name = None
    source_shape = None

    def _link_text(self, c) -> str:
        """What a projected / intersected badge says under the mouse: where it comes from, and that it follows it."""
        src = c.get("src") or {}
        ref = src.get("ref") or {}
        name = None
        if callable(self.source_name) and ref.get("part"):
            try:
                name = self.source_name(ref["part"])
            except Exception:
                name = None
        part = name or tr("a part")
        if src.get("of") == "intersect":
            if ref.get("whole"):
                return tr("Where {part} crosses the sketch — it moves with it").format(part=part)
            return tr("Where a face of {part} crosses the sketch — it moves with that face").format(part=part)
        return tr("Projected from an edge of {part} — it moves with that edge").format(part=part)

    def _show_source(self, vp):
        """With the mouse on a projected / intersected badge, its edge (or face) lights up in the model (#123)."""
        c = next((k for k in self.sk.constraints if k.get("id") == self.hover), None) \
            if isinstance(self.hover, str) else None
        src = c.get("src") if c is not None and c.get("type") == "fix" else None
        want = None
        if isinstance(src, dict) and callable(self.source_shape):
            import json
            want = json.dumps([src.get("of"), src.get("ref")], sort_keys=True)
            if want != getattr(self, "_src_key", None):
                geo = []
                try:
                    ref = src.get("ref") or {}
                    kind = "part" if ref.get("whole") else ("face" if src.get("of") == "intersect" else "edge")
                    shp = self.source_shape(ref, kind)
                    if shp is not None:
                        if kind == "edge":
                            geo = [("poly", np.asarray(K.discretize_edge(shp), float))]
                        else:
                            geo = [("mesh", K.tessellate(shp))]
                except Exception:
                    geo = []
                vp.overlay_focus = geo
                self._src_key = want
                vp.update()
        elif getattr(self, "_src_key", None) is not None:
            vp.overlay_focus = []
            self._src_key = None
            vp.update()

    def _with_whole_links(self, ids):
        """A projected / intersected curve's badge picked: all its fixes go, not just one end's (#161)."""
        keys = {self._link_key(c) for c in self.sk.constraints if c["id"] in ids} - {None}
        if not keys:
            return list(ids)
        return list(ids) + [c["id"] for c in self.sk.constraints
                            if c["id"] not in ids and self._link_key(c) in keys]

    def toggle_construction(self):
        ents = [i for i in self.selection if i in self.sk.entities]
        if ents:
            self.push_undo()
            val = not all(self.sk.entities[i].get("construction") for i in ents)
            for i in ents:
                self.sk.entities[i]["construction"] = val
            self.changed(True)
        else:
            self.construction = not self.construction
        if self.on_tool_changed:
            self.on_tool_changed(self.tool)

    def _constraint(self, cid):
        return next((c for c in self.sk.constraints if c["id"] == cid), None)

    def _etype(self, i):
        if i in self.sk.points:
            return "point"
        if i in self.sk.entities:
            t = self.sk.entities[i]["type"]
            return "point" if t == "point" else t
        return None

    def _as_point(self, i):
        if i in self.sk.entities and self.sk.entities[i]["type"] == "point":
            return self.sk.entities[i]["p"]
        return i

    def _apply_constraint(self, tool, picks) -> bool:
        picks = [p for p in picks if p in self.sk.points or p in self.sk.entities]
        types = [self._etype(p) for p in picks]
        sk = self.sk
        curves = ("circle", "arc")
        made = []
        if tool == "fix" and picks:
            for p in picks:
                pts = [self._as_point(p)] if types[picks.index(p)] == "point" else sk.entity_points(p)
                for pid in pts:
                    if pid != ORIGIN:
                        made.append(("fix", [pid], list(sk.points[pid])))
                if p in sk.entities and sk.entities[p]["type"] == "circle":
                    made.append(("radius", [p], sk.entities[p]["r"]))
        elif tool in ("horizontal", "vertical") and picks and all(t == "line" for t in types):
            for p in picks:                        # one or several lines: each one made horizontal / vertical
                made.append((tool, [p], None))
        elif len(picks) == 2:
            a, b = picks
            ta, tb = types
            if tool == "coincident":
                if ta == "point" and tb == "point":
                    made.append(("coincident", [self._as_point(a), self._as_point(b)], None))
                elif ta == "point" and tb in ("line",) + curves:
                    made.append(("point_on", [self._as_point(a), b], None))
                elif tb == "point" and ta in ("line",) + curves:
                    made.append(("point_on", [self._as_point(b), a], None))
                elif ta in curves and tb in curves:
                    made.append(("concentric", [a, b], None))
            elif tool in ("horizontal", "vertical") and ta == "point" and tb == "point":
                made.append((tool, [self._as_point(a), self._as_point(b)], None))
            elif tool in ("parallel", "perpendicular") and ta == "line" and tb == "line":
                made.append((tool, [a, b], None))
            elif tool in ("perpendicular", "normal") and "line" in (ta, tb) \
                    and (ta in NORMAL_CURVES or tb in NORMAL_CURVES):
                line, curve = (a, b) if ta == "line" else (b, a)
                refs = [line, curve]
                if sk.entities[curve]["type"] in ("ellipse", "ellipse_arc"):
                    ln = sk.entities[line]                        # the line's end that meets the ellipse
                    poly = sk.polyline(curve, 96)
                    near = lambda pid: float(np.min(np.linalg.norm(poly - sk.P(pid), axis=1)))
                    refs.append(min((ln["p1"], ln["p2"]), key=near))
                made.append(("normal", refs, None))
            elif tool == "equal" and ((ta == tb == "line") or (ta in curves and tb in curves)):
                made.append(("equal", [a, b], None))
            elif tool == "concentric" and ta in curves + ("point",) and tb in curves + ("point",):
                made.append(("concentric", [a if ta in curves else self._as_point(a),
                                            b if tb in curves else self._as_point(b)], None))
            elif tool == "midpoint":
                if ta == "point" and tb == "line":
                    made.append(("midpoint", [self._as_point(a), b], None))
                elif tb == "point" and ta == "line":
                    made.append(("midpoint", [self._as_point(b), a], None))
            elif tool == "tangent":
                if (ta == "line" and tb in curves) or (tb == "line" and ta in curves) or (ta in curves and tb in curves):
                    val = None
                    if ta in curves and tb in curves:
                        d = np.linalg.norm(sk.P(sk.entities[a]["c"]) - sk.P(sk.entities[b]["c"]))
                        internal = d < max(sk.radius(a), sk.radius(b))
                        val = -1.0 if internal else 1.0
                    made.append(("tangent", [a, b], val))
        if tool == "symmetric" and len(picks) == 3:
            lines_ = [p for p, t in zip(picks, types) if t == "line"]
            axis = picks[2] if types[2] == "line" else (lines_[-1] if lines_ else None)
            others = [(p, t) for p, t in zip(picks, types) if p != axis]
            if axis and len(others) == 2:
                (a, ta), (b, tb) = others
                if ta == "point" and tb == "point":
                    made.append(("symmetric", [self._as_point(a), self._as_point(b), axis], None))
                elif ta in curves and tb in curves:
                    made.append(("symmetric", [sk.entities[a]["c"], sk.entities[b]["c"], axis], None))
                    made.append(("equal", [a, b], None))
                elif ta == "line" and tb == "line":
                    ea, eb = sk.entities[a], sk.entities[b]
                    A0, A1 = sk.P(ax0 := sk.entities[axis]["p1"]), sk.P(sk.entities[axis]["p2"])
                    d = (A1 - A0) / max(np.linalg.norm(A1 - A0), 1e-12)
                    refl = lambda q: A0 + 2 * ((q - A0) @ d) * d - (q - A0)
                    straight = np.linalg.norm(refl(sk.P(ea["p1"])) - sk.P(eb["p1"]))
                    crossed = np.linalg.norm(refl(sk.P(ea["p1"])) - sk.P(eb["p2"]))
                    q1, q2 = (eb["p1"], eb["p2"]) if straight <= crossed else (eb["p2"], eb["p1"])
                    made.append(("symmetric", [ea["p1"], q1, axis], None))
                    made.append(("symmetric", [ea["p2"], q2, axis], None))
        if not made:
            return False
        if tool == "fix":
            return self._apply_fix(made)
        self.push_undo()
        for t, refs, val in made:
            if t in ("horizontal", "vertical"):
                # a line can't be both: horizontal replaces vertical and the other way round (otherwise the line
                # shrinks to a dot), and asking again for what it already is changes nothing
                pair = self._hv_pair(refs)
                other = "vertical" if t == "horizontal" else "horizontal"
                if any(c["type"] == t and self._hv_pair(c["refs"]) == pair for c in sk.constraints):
                    continue
                sk.constraints = [c for c in sk.constraints
                                  if not (c["type"] == other and self._hv_pair(c["refs"]) == pair)]
                self._swing_to(pair, t)
            sk.add_constraint(t, *refs, value=val)
        hold = self._first_pick_hold(made, picks)
        if hold:
            sk.solve(weights=hold)               # the first pick stays where it is (#141): the second comes to it
        self.changed(True)
        return True

    def _apply_fix(self, made) -> bool:
        """Fix (#175): each fix, and a circle's radius, goes in only if it holds something the sketch doesn't already
        hold — a circle with a diameter isn't given a radius too, and a sketch that's fully defined gets nothing (with
        a word why). True either way: the picks have been dealt with."""
        sk = self.sk
        bad0 = self._failing_now()
        sk.solve(ignore=bad0)
        saved = sk.to_dict()
        self.push_undo()
        added = 0
        for t, refs, val in made:
            free = sk.status.get("dof", 0)
            c = sk.add_constraint(t, *refs, value=val)
            if self._solve_without_new_failures(bad0, keep={c["id"]}) and sk.status.get("dof", 0) < free:
                added += 1
                continue
            sk.constraints.remove(c)               # (it would only repeat what's there)
            sk.solve(ignore=bad0)
        if not added:
            self.undo_stack.pop()
            self._restore_geometry(saved)
            sk.solve(ignore=bad0)
            vp = getattr(self, "_last_vp", None)
            if vp is not None:
                self._flash(vp, tr("Already held in place: the sketch's constraints and dimensions fix it, so Fix "
                                   "adds nothing"))
                vp.update()                        # (the picks are let go: drawn so at once, not at the next move)
            return True
        self.changed(True)
        return True

    HOLD_FIRST = ("equal", "parallel", "perpendicular", "concentric", "tangent")

    def _first_pick_hold(self, made, picks) -> dict:
        """As Onshape (#141): between two picked curves, Equal / Parallel / Perpendicular / Concentric / Tangent
        change the second to suit the first — the first stays put (its points and size held hard while solving),
        rather than both meeting half way (two circles of R5 and R10 made equal became R7.83)."""
        if len(picks) != 2 or not any(t in self.HOLD_FIRST for t, _r, _v in made):
            return {}
        first = picks[0]
        sk = self.sk
        if first not in sk.entities:
            return {}
        keys = {}
        for q in sk.entity_points(first):
            if q != ORIGIN:
                keys[(q, 0)] = keys[(q, 1)] = 1e4
        if sk.entities[first]["type"] in ("circle", "ellipse", "ellipse_arc"):
            keys[(first, "r")] = 1e4
        return keys

    def _swing_to(self, pair, t):
        """Turn two points about their midpoint so they line up horizontally / vertically, keeping their distance.
        Without this a vertical line made horizontal is squashed to a dot (the smallest move that satisfies the
        solver), instead of being turned."""
        sk = self.sk
        a, b = sorted(pair)
        if ORIGIN in (a, b) or a not in sk.points or b not in sk.points:
            return
        A, B = sk.P(a), sk.P(b)
        d = B - A
        L = float(np.linalg.norm(d))
        along = abs(d[0]) if t == "horizontal" else abs(d[1])
        across = abs(d[1]) if t == "horizontal" else abs(d[0])
        if L < 1e-9 or along >= across:
            return                              # already more that way than the other: the solver just nudges it
        m = (A + B) / 2
        sgn = 1.0 if (d[1] if t == "horizontal" else d[0]) >= 0 else -1.0
        half = np.array([sgn * L / 2, 0.0]) if t == "horizontal" else np.array([0.0, sgn * L / 2])
        sk.points[a] = (m - half).tolist()
        sk.points[b] = (m + half).tolist()

    def _hv_pair(self, refs):
        """The two points a horizontal / vertical constraint lines up (from a line, or two points), unordered."""
        sk = self.sk
        if len(refs) == 1 and refs[0] in sk.entities and sk.entities[refs[0]].get("type") == "line":
            e = sk.entities[refs[0]]
            return frozenset((e["p1"], e["p2"]))
        return frozenset(refs[:2])

    # ------------------------------------------------------------------ drawing tools
    def _draw_anchor(self, anchor):
        """The point a straight edge is being drawn from, for horizontal / vertical inference: the midpoint of
        a midpoint line, the first corner of a 3-point rectangle."""
        if self.tool == "line_mid" and len(self.temp) == 1:
            return self.temp[0][0]
        if self.tool == "rect3" and len(self.temp) == 1:
            return self.temp[0][0]
        return anchor

    def _draw_click(self, vp, x, y):
        t = self.tool
        anchor = None
        if t == "line" and self.chain_anchor is not None:
            anchor = self.sk.P(self.chain_anchor)
        anchor = self._draw_anchor(anchor)
        uv, snap = self.snap(vp, x, y, anchor)
        if uv is None:
            return True
        icons = list(self._infer_cons)      # alignment inferences for the point placed by this click
        self._infer_src = []
        sk = self.sk
        cons = self.construction
        if t == "point":
            self.push_undo()
            pid = self._point_at(uv, snap, icons)
            sk.add_point_entity(pid)
            self.changed(True)
            return True
        if t == "line":
            if self.chain_anchor is None:
                self.push_undo()
                step = self.undo_stack[-1]
                self.chain_anchor = self._point_at(uv, snap, icons)
                self._line_start = (step, self.chain_anchor not in step["points"])   # (a new point, or one snapped to)
                self._pending_line_start_new = snap is None
                self.temp = ["started"]
                return True
            a = self.chain_anchor
            if np.linalg.norm(uv - sk.P(a)) < 1e-9:
                return True
            if not self.temp:
                self.push_undo()
            b = self._point_at(uv, snap, icons)
            if a == b:
                return True
            lid = sk.add_line(a, b, cons)
            self._line_start = None             # (a segment drawn from it: the start is there to stay)
            if self.infer_tan and self.infer_tan in sk.entities:
                sk.add_constraint("tangent", lid, self.infer_tan)
            if self.infer == "H":
                sk.add_constraint("horizontal", lid)
            elif self.infer == "V":
                sk.add_constraint("vertical", lid)
            self.changed(True)
            pa, pb = sk.P(a), sk.P(b)
            d = pb - pa
            n = np.array([-d[1], d[0]]) / max(np.linalg.norm(d), 1e-12)
            self._offer_dims(vp, [("distance", [lid], float(np.linalg.norm(d)),
                                   (pa + pb) / 2 + n * 14 * vp.cam.scale)])
            if snap and snap[0] == "point":
                self.chain_anchor = None    # closed onto existing geometry: end chain
                self.temp = []
            else:
                self.chain_anchor = b
                self.temp = []
            return True
        if t in ("rect", "center_rect"):
            if not self.temp:
                self.temp = [(uv, snap, tuple(icons))]
                return True
            (u0, s0, first_cons) = self.temp[0]
            if np.linalg.norm(uv - u0) < 1e-9:
                return True
            self.push_undo()
            if t == "rect":
                a = self._point_at(u0, s0, first_cons)
                c = self._point_at(uv, snap, icons)
                b = sk.add_point(uv[0], u0[1])
                d = sk.add_point(u0[0], uv[1])
            else:
                ctr = self._point_at(u0, s0, first_cons)
                half = uv - u0
                a = sk.add_point(*(u0 - half))
                c = self._point_at(uv, snap, icons)
                b = sk.add_point(u0[0] + half[0], u0[1] - half[1])
                d = sk.add_point(u0[0] - half[0], u0[1] + half[1])
            l1 = sk.add_line(a, b, cons)
            l2 = sk.add_line(b, c, cons)
            l3 = sk.add_line(c, d, cons)
            l4 = sk.add_line(d, a, cons)
            sk.add_constraint("horizontal", l1)
            sk.add_constraint("horizontal", l3)
            sk.add_constraint("vertical", l2)
            sk.add_constraint("vertical", l4)
            if t == "center_rect":
                diag = sk.add_line(a, c, True)
                sk.entities[diag]["helper"] = True
                sk.add_constraint("midpoint", ctr, diag)
            self.temp = []
            self.changed(True)
            pa, pc = sk.P(a), sk.P(c)
            lo, hi = np.minimum(pa, pc), np.maximum(pa, pc)
            gap = 14 * vp.cam.scale
            self._offer_dims(vp, [
                ("distance", [l1], float(hi[0] - lo[0]), np.array([(lo[0] + hi[0]) / 2, hi[1] + gap])),
                ("distance", [l2], float(hi[1] - lo[1]), np.array([hi[0] + gap * 2, (lo[1] + hi[1]) / 2])),
            ])
            return True
        if t == "hexagon":
            if not self.temp:
                self.temp = [(uv, snap, tuple(icons))]
                return True
            c_uv, cs, first_cons = self.temp[0]
            r = float(np.linalg.norm(uv - c_uv))
            if r < 1e-6:
                return True
            ang, level = _hexagon_angle(uv - c_uv)
            self.push_undo()
            ctr = self._point_at(c_uv, cs, first_cons)
            corner_uv = np.asarray(c_uv, float) + r * np.array([math.cos(ang), math.sin(ang)])
            pts = [self._point_at(corner_uv, snap, icons) if level is None else sk.add_point(*corner_uv)]
            for k in range(1, 6):
                a = ang + k * math.pi / 3
                pts.append(sk.add_point(c_uv[0] + r * math.cos(a), c_uv[1] + r * math.sin(a)))
            sides = [sk.add_line(pts[k], pts[(k + 1) % 6], cons) for k in range(6)]
            # a regular hexagon: corners on a construction circle, all sides the same length
            circ = sk.add_circle(ctr, r, True)
            for pid in pts:
                sk.add_constraint("point_on", pid, circ)
            for k in range(1, 6):
                sk.add_constraint("equal", sides[0], sides[k])
            if level == "point_top":       # corners at 30°, 90° …: the sides from 330° to 30° are vertical
                sk.add_constraint("vertical", sides[5])
            elif level == "flat_top":      # corners at 0°, 60° …: the side from 60° to 120° is level
                sk.add_constraint("horizontal", sides[1])
            self.temp = []
            self.changed(True)
            flats = r * math.sqrt(3)
            out = np.array([math.cos(ang + math.pi / 6), math.sin(ang + math.pi / 6)])
            self._offer_dims(vp, [("distance", [pts[0], sides[3]], flats,
                                   np.asarray(c_uv, float) + out * (r + 14 * vp.cam.scale))])
            return True
        if t == "line_mid":
            if not self.temp:
                self.temp = [(uv, snap, tuple(icons))]
                return True
            m_uv, ms, first_cons = self.temp[0]
            if np.linalg.norm(uv - m_uv) < 1e-9:
                return True
            self.temp = []
            self.push_undo()
            mid = self._point_at(m_uv, ms, first_cons)
            b = self._point_at(uv, snap, icons)
            a = sk.add_point(*(2 * np.asarray(m_uv, float) - uv))
            lid = sk.add_line(a, b, cons)
            sk.add_constraint("midpoint", mid, lid)
            if self.infer == "H":
                sk.add_constraint("horizontal", lid)
            elif self.infer == "V":
                sk.add_constraint("vertical", lid)
            self.changed(True)
            pa, pb = sk.P(a), sk.P(b)
            d = pb - pa
            n = np.array([-d[1], d[0]]) / max(np.linalg.norm(d), 1e-12)
            self._offer_dims(vp, [("distance", [lid], float(np.linalg.norm(d)), (pa + pb) / 2 + n * 14 * vp.cam.scale)])
            return True
        if t == "rect3":
            if len(self.temp) < 2:
                if self.temp and np.linalg.norm(uv - self.temp[0][0]) < 1e-9:
                    return True
                if self.temp:
                    self._rect3_level = self.infer       # the first side snapped horizontal / vertical
                self.temp.append((uv, snap, tuple(icons)))
                return True
            (u0, s0, first_cons), (u1, s1, second_cons) = self.temp
            side = u1 - u0
            L = float(np.linalg.norm(side))
            nrm = np.array([-side[1], side[0]]) / L
            w = float((uv - u1) @ nrm)
            if abs(w) < 1e-9:
                return True
            self.temp = []
            self.push_undo()
            a = self._point_at(u0, s0, first_cons)
            b = self._point_at(u1, s1, second_cons)
            c = sk.add_point(*(u1 + nrm * w))
            d = sk.add_point(*(u0 + nrm * w))
            l1, l2, l3, l4 = (sk.add_line(a, b, cons), sk.add_line(b, c, cons), sk.add_line(c, d, cons),
                              sk.add_line(d, a, cons))
            for p_, q_ in ((l1, l2), (l2, l3), (l3, l4)):     # three right angles make the fourth
                sk.add_constraint("perpendicular", p_, q_)
            level = getattr(self, "_rect3_level", None)
            if level == "H":
                sk.add_constraint("horizontal", l1)
            elif level == "V":
                sk.add_constraint("vertical", l1)
            self.changed(True)
            gap = 14 * vp.cam.scale
            out = -nrm if w > 0 else nrm
            self._offer_dims(vp, [
                ("distance", [l1], L, (u0 + u1) / 2 + out * gap),
                ("distance", [l2], abs(w), u1 + nrm * w / 2 + side / L * gap * 2),
            ])
            return True
        if t == "arc_tan":
            if not self.temp:
                if not (snap and snap[0] == "point" and OPS.end_direction(sk, snap[1])):
                    self._flash(vp, "Click the end of a line or arc to carry on from")
                    return True
                self.temp = [(uv, snap, tuple(icons))]
                return True
            start = self.temp[0][1][1]
            if np.linalg.norm(uv - sk.P(start)) < 1e-9:
                return True
            self.temp = []
            self.push_undo()
            end_pid = self._point_at(uv, snap, icons)
            try:
                aid = OPS.tangent_arc(sk, start, uv, end_pid, cons)
            except ValueError as err:
                self._rollback(vp, str(err))
                return True
            self.changed(True)
            self._offer_arc(vp, aid)
            return True
        if t == "conic":
            self.temp.append((uv, snap, tuple(icons)))
            if len(self.temp) < 3:
                return True
            (au, as_, first_cons), (bu, bs, second_cons), (su, _ss, _) = self.temp
            self.temp = []
            if np.linalg.norm(bu - au) < 1e-9:
                return True
            made = {}

            def make(rho, au=au, as_=as_, bu=bu, bs=bs, su=su):
                pa = self._point_at(au, as_, first_cons)
                pb = self._point_at(bu, bs, second_cons)
                made["id"] = OPS.conic(self.sk, au, bu, su, rho, cons, pa, pb)
            self._prompt(vp, su, "Conic rho (a number from 0 to 1)", 0.5, make, minimum=1e-6)
            return True
        if t == "ellipse_arc":
            if len(self.temp) == 1 and np.linalg.norm(uv - self.temp[0][0]) < 1e-9:
                return True
            self.temp.append((uv, snap, tuple(icons)))
            if len(self.temp) < 5:
                return True
            (cu, cs, first_cons), (au, as_, second_cons), (wu, _ws, _), (s1u, s1, c1), (s2u, s2, c2) = self.temp
            self.temp = []
            ax = au - cu
            A = float(np.linalg.norm(ax))
            nrm = np.array([-ax[1], ax[0]]) / max(A, 1e-12)
            r = abs(float((wu - cu) @ nrm))
            if A < 1e-9 or r < 1e-9:
                return True
            self.push_undo()

            def on_ellipse(q):
                tq = Sketch.ellipse_param(cu, ax, r, q)
                return cu + math.cos(tq) * ax + math.sin(tq) * r * nrm
            q1, q2 = on_ellipse(s1u), on_ellipse(s2u)
            if np.linalg.norm(q1 - q2) < 1e-9:
                self.undo_stack.pop()
                return True
            c = self._point_at(cu, cs, first_cons)
            a = self._point_at(au, as_, second_cons)
            p1 = self._point_at(q1, s1 if s1 and s1[0] == "point" else None, c1 if np.linalg.norm(q1 - s1u) < 1e-7 else ())
            p2 = self._point_at(q2, s2 if s2 and s2[0] == "point" else None, c2 if np.linalg.norm(q2 - s2u) < 1e-7 else ())
            eid = sk.add_ellipse_arc(c, a, r, p1, p2, cons)
            sk.add_line(c, a, True)                 # the long axis, as construction (as the Ellipse tool)
            self.changed(True)
            self._offer_dims(vp, [("radius", [eid], r, sk.P(c) + nrm * r * 1.15)])
            return True
        if t in ("polygon", "polygon_out"):
            if not self.temp:
                self.temp = [(uv, snap, tuple(icons))]
                return True
            c_uv, cs, first_cons = self.temp[0]
            c_uv = np.asarray(c_uv, float)
            size = float(np.linalg.norm(uv - c_uv))
            if size < 1e-6:
                return True
            self.temp = []
            inscribed = t == "polygon"
            made = {}

            def make(n, c_uv=c_uv, cs=cs, d=uv - c_uv):
                if n > 64:
                    raise ValueError("At most 64 sides")
                self.poly_sides = int(n)
                ang, level = OPS.polygon_angle(d, n, inscribed)
                ctr = self._point_at(c_uv, cs, first_cons)
                made.update(OPS.polygon(self.sk, c_uv, ang, size, n, inscribed, cons, ctr, level))

            def offer():
                circ = made.get("circle")
                if circ in self.sk.entities:
                    r = self.sk.radius(circ)
                    self._offer_dims(vp, [("diameter", [circ], 2 * r, c_uv + np.array([r, r]) * 0.9)])
            self._prompt(vp, uv, "Number of sides", self.poly_sides, make, minimum=3, integer=True, done=offer)
            return True
        if t == "circle":
            if not self.temp:
                self.temp = [(uv, snap, tuple(icons))]
                return True
            c_uv, cs, first_cons = self.temp[0]
            r = float(np.linalg.norm(uv - c_uv))
            if r < 1e-6:
                return True
            self.push_undo()
            c = self._point_at(c_uv, cs, first_cons)
            cid = sk.add_circle(c, r, cons)
            if snap and snap[0] in ("point", "mid", "intersection", "quadrant", "rect_center", "on"):
                rim = self._point_at(uv, snap, icons)
                if rim != c:
                    sk.add_constraint("point_on", rim, cid)
                    if not any(rim in sk.entity_points(eid) for eid in sk.entities):
                        sk.add_point_entity(rim)
            self.temp = []
            self.changed(True)
            ctr = sk.P(c)
            self._offer_dims(vp, [("diameter", [cid], 2 * sk.radius(cid), ctr + np.array([r, r]) * 0.9)])
            return True
        if t == "arc3":
            self.temp.append((uv, snap, tuple(icons)))
            if len(self.temp) < 3:
                return True
            (p1, s1, c1), (p2, s2, c2), (p3, s3, c3) = self.temp
            ctr = _circumcenter(p1, p2, p3)
            self.temp = []
            if ctr is None:
                return True
            self.push_undo()
            if not _ccw_contains(ctr, p1, p2, p3):
                p1, s1, c1, p2, s2, c2 = p2, s2, c2, p1, s1, c1
            c = sk.add_point(*ctr)
            a = self._point_at(p1, s1, c1)
            b = self._point_at(p2, s2, c2)
            aid = sk.add_arc(c, a, b, cons)
            # keep the third point: a real point on the arc, so it can be dragged, attached to other geometry
            # or dimensioned, and the arc follows (the arc is defined by its three points, not just two + radius)
            if not (s3 and s3[0] == "point" and s3[1] in (a, b)):
                m = self._point_at(p3, s3, c3)
                if m not in (a, b, c):
                    sk.add_constraint("point_on", m, aid)
                    if m not in sk.points or not any(m in sk.entity_points(e) for e in sk.entities):
                        sk.add_point_entity(m)
            self.changed(True)           # no radius prompt: the arc stays defined by its three points
            return True
        if t in ("spline", "spline_cp"):
            if self.temp:
                first = self.scr(vp, self.temp[0][0])
                if len(self.temp) >= 3 and math.hypot(first[0] - x, first[1] - y) < 9:
                    self._finish_spline(vp, closed=True)          # back on the first point: a loop
                    return True
                last = self.scr(vp, self.temp[-1][0])
                if math.hypot(last[0] - x, last[1] - y) < 4:
                    self._finish_spline(vp)                       # the last point clicked again: done
                    return True
            self.temp.append((uv, snap, tuple(icons)))
            return True
        if t == "ellipse":
            self.temp.append((uv, snap, tuple(icons)))
            if len(self.temp) < 3:
                return True
            (cu, cs, first_cons), (au, as_, second_cons), _ = self.temp
            self.temp = []
            ax = au - cu
            A = float(np.linalg.norm(ax))
            if A < 1e-9:
                return True
            nrm = np.array([-ax[1], ax[0]]) / A
            r = abs(float((uv - cu) @ nrm))
            if r < 1e-9:
                return True
            self.push_undo()
            c = self._point_at(cu, cs, first_cons)
            a = self._point_at(au, as_, second_cons)
            eid = sk.add_ellipse(c, a, r, cons)
            sk.add_line(c, a, True)                 # the long axis, as construction: dimension or align it
            self.changed(True)
            self._offer_dims(vp, [("radius", [eid], r, sk.P(c) + nrm * r * 1.15)])
            return True
        if t == "text":
            vals = self._text_dialog(vp)
            if vals:
                self.push_undo()
                pid = self._point_at(uv, snap, icons)
                sk.add_text(pid, **vals)
                self.changed(True)
            return True
        if t == "arc_center":
            self.temp.append((uv, snap, tuple(icons)))
            if len(self.temp) == 2:
                c = self.temp[0][0]
                self._last_ang = math.atan2(uv[1] - c[1], uv[0] - c[0])
                self.arc_sweep = 0.0
            if len(self.temp) < 3:
                return True
            (cu, cs, first_cons), (p1, s1, c1), (p2, s2, c2) = self.temp
            r = np.linalg.norm(p1 - cu)
            v = p2 - cu
            if np.linalg.norm(v) > 1e-9:
                p2 = cu + v / np.linalg.norm(v) * r
            self.temp = []
            if r < 1e-9:
                return True
            self.push_undo()
            c = self._point_at(cu, cs, first_cons)
            a = self._point_at(p1, s1, c1)
            # Only retain an external endpoint if the radius-projected point still matches it.
            q2 = self._src_uv(s2[1]) if s2 and s2[0] == "point" else None
            if q2 is not None and np.linalg.norm(q2 - p2) <= 1e-7 * max(1., r):
                b = s2[1]
            else:
                b = sk.add_point(*p2)
            if self.arc_sweep < 0:
                a, b = b, a
            aid = sk.add_arc(c, a, b, cons)
            self.changed(True)
            self._offer_arc(vp, aid)
            return True
        return True

    def _rollback(self, vp, msg):
        """Undo a change that turned out not to work, and say why."""
        if self.undo_stack:
            self._replace(Sketch.from_dict(self.undo_stack.pop()))
        self._flash(vp, msg)

    def _tangent_preview(self, cur):
        """Points along the tangent arc from the clicked start to `cur`, or None."""
        start = self.temp[0][1][1] if self.temp and self.temp[0][1] else None
        if start not in self.sk.points:
            return None
        found = OPS.end_direction(self.sk, start)
        if found is None:
            return None
        T = found[1]
        P = self.sk.P(start)
        v = np.asarray(cur, float) - P
        nrm = np.array([-T[1], T[0]])
        k = float(v @ nrm)
        if abs(k) < 1e-9:
            return None
        r = float(v @ v) / (2 * abs(k))
        C = P + (1 if k > 0 else -1) * nrm * r
        return _arc_pts(C, P, cur) if k > 0 else _arc_pts(C, cur, P)[::-1]

    def _finish_spline(self, vp=None, closed=False):
        """Make the spline from the points clicked so far (at least two; three for a loop)."""
        pts = self.temp
        self.temp = []
        if len(pts) < (3 if closed else 2):
            return False
        self.push_undo()
        ids = []
        for uv, snap, inferences in pts:
            pid = self._point_at(uv, snap, inferences)
            if not ids or ids[-1] != pid:
                ids.append(pid)
        if len(ids) < (3 if closed else 2):
            self.undo()
            return False
        eid = self.sk.add_spline(ids, closed, self.construction)
        if self.tool == "spline_cp":
            self.sk.entities[eid]["poles"] = True
        self.changed(True)
        return True

    def _text_dialog(self, vp, e=None):
        """Ask for the text and its look. e: an existing text entity to edit. Returns the values, or None."""
        from PySide6.QtWidgets import (QDialog, QFormLayout, QLineEdit, QFontComboBox, QDoubleSpinBox,
                                       QCheckBox, QDialogButtonBox, QHBoxLayout)
        from PySide6.QtGui import QFont as _QF
        e = e or {}
        dlg = QDialog(vp.window() if hasattr(vp, "window") else None)
        dlg.setWindowTitle("Edit text" if e else "Text")
        form = QFormLayout(dlg)
        txt = QLineEdit(e.get("expr") or e.get("text", ""))
        txt.setPlaceholderText("Type the text")
        form.addRow("Text:", txt)
        from PySide6.QtWidgets import QLabel
        use_expr = QCheckBox('From variables — e.g. #rev, or "PN-" + #part (text in quotes)')
        use_expr.setChecked(bool(e.get("expr")))
        form.addRow("", use_expr)
        shows = QLabel("")
        shows.setStyleSheet("color:#5f6b7a;")
        form.addRow("", shows)

        def check():
            from ..expr import eval_text
            if not use_expr.isChecked():
                shows.setText("")
                return True
            try:
                out = eval_text(txt.text(), self.variables)
            except ValueError as err:
                shows.setText(f"⚠ {err}")
                shows.setStyleSheet("color:#d93025;")
                return False
            shows.setText(f"Shows: {out}")
            shows.setStyleSheet("color:#5f6b7a;")
            return bool(out.strip())
        txt.textChanged.connect(lambda _t: check())
        use_expr.toggled.connect(lambda _c: check())
        check()
        font = QFontComboBox()
        font.setCurrentFont(_QF(e.get("font", "Arial")))
        form.addRow("Font:", font)
        from .valuebox import select_on_click
        size = select_on_click(QDoubleSpinBox())
        size.setRange(0.1, 10000)
        size.setDecimals(2)
        size.setSuffix(" mm")                       # (text size: always mm, like a font size)
        size.setValue(float(e.get("size", getattr(self, "_last_text_size", 10.0))))
        form.addRow("Size:", size)
        style = QHBoxLayout()
        bold, italic = QCheckBox("Bold"), QCheckBox("Italic")
        bold.setChecked(bool(e.get("bold")))
        italic.setChecked(bool(e.get("italic")))
        style.addWidget(bold)
        style.addWidget(italic)
        style.addStretch(1)
        form.addRow("Style:", style)
        ang = select_on_click(QDoubleSpinBox())
        ang.setRange(-360, 360)
        ang.setSuffix("°")
        ang.setValue(float(e.get("angle", 0.0)))
        form.addRow("Angle:", ang)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        form.addRow(bb)
        txt.setFocus()
        while True:
            if dlg.exec() != QDialog.Accepted or not txt.text().strip():
                return None
            if check():
                break
        self._last_text_size = size.value()
        vals = {"text": txt.text(), "font": font.currentFont().family(), "size": size.value(),
                "bold": bold.isChecked(), "italic": italic.isChecked(), "angle": ang.value(), "expr": None}
        if use_expr.isChecked():
            from ..expr import eval_text
            vals["expr"] = txt.text()
            vals["text"] = eval_text(txt.text(), self.variables)
        return vals

    def edit_text(self, vp, eid):
        e = self.sk.entities.get(eid)
        if e is None or e["type"] != "text":
            return
        vals = self._text_dialog(vp, e)
        if vals:
            self.push_undo()
            e.update(vals)
            self.changed(True)

    # ------------------------------------------------------------------ dimensions
    def _dimension_click(self, vp, x, y):
        h = self.hit(vp, x, y, kinds=("point", "entity"))
        uv = self.uv(vp, x, y)
        if h is None and self.dim_second is None:
            # like Onshape: a part's edge (or corner) can be dimensioned to as well — it is brought into the
            # sketch as fixed construction geometry first
            mp = self._model_point_hit(vp, x, y)
            if mp is not None:
                # a corner / edge midpoint / centre of the face being sketched on: a fixed point there
                self.push_undo()
                pid = self._model_point(mp[0], ("mpt", tuple(mp[0]), mp[1]))
                self.changed(True)
                h = ("point", pid)
            pk = vp.pick(x, y, kinds={"edge"}) if h is None else None
            if pk is not None:
                eid = self._use_edge(vp, pk, construction=True, click=(x, y))
                if eid is not None:
                    h = ("point" if eid in self.sk.points else "entity", eid)
        if self.dim_first is None:
            if h:
                self.dim_first = h[1]
                self.selection = [h[1]]
            vp.status_text = self.hint()
            return True
        if h and h[1] != self.dim_first and self.dim_second is None:
            self.dim_second = h[1]
            self.selection = [self.dim_first, h[1]]
            vp.status_text = self.hint()
            return True
        # placement click
        c = self._create_dimension(self.dim_first, self.dim_second, uv, vp)
        self.dim_first = self.dim_second = None
        self.selection = []
        if not getattr(self, "_flashing", False):
            vp.status_text = self.hint()
        if c and not c.get("driven"):
            self.edit_dimension(vp, c)
        return True

    def _create_dimension(self, a, b, pos, vp=None):
        spec = self._dim_spec(a, b, pos)
        if spec is None:
            return None
        ctype, refs, val = spec
        sk = self.sk
        bad0 = self._failing_now()
        sk.solve(ignore=bad0)
        dof_before = sk.status.get("dof", 0)
        saved = sk.to_dict()
        self.push_undo()
        c = sk.add_constraint(ctype, *refs, value=float(val))
        if pos is not None:
            c["pos"] = [float(pos[0]), float(pos[1])]
            if ctype == "angle":
                corner = sk.angle_corner(refs[0], refs[1], pos)
                if corner is not None:
                    c["sides"] = list(corner[0])
        if not self._solve_without_new_failures(bad0, keep={c["id"]}) or sk.status.get("dof", 0) >= dof_before:
            # the sketch already sets this (it would only repeat or fight what's there): as Onshape, it goes in as a
            # driven (reference) dimension — it shows the size and follows it, but holds nothing (#139)
            self._restore_geometry(saved)
            c["driven"] = True
            c.pop("expr", None)
            sk.solve(ignore=bad0)
            if vp is not None:
                self._flash(vp, tr("Added as a driven (reference) dimension: the sketch already sets this size. "
                                   "Right-click it to make it driving"))
            self._notify_change(True)
            return c
        self._notify_change(True)
        return c

    def set_driven(self, cid, on, vp=None) -> bool:
        """Right-click on a dimension (#131): make it driven (reference: shows the size, holds nothing) or driving
        again. Making it driving is refused, with a message, when the sketch already sets that size. True if it
        changed."""
        sk = self.sk
        c = next((k for k in sk.constraints if k.get("id") == cid), None)
        if c is None or c.get("type") not in DIMENSIONS or bool(c.get("driven")) == bool(on):
            return False
        bad0 = self._failing_now()
        sk.solve(ignore=bad0)
        dof_before = sk.status.get("dof", 0)
        self.push_undo()
        if on:
            c["driven"] = True
            c.pop("expr", None)
            sk.solve(ignore=bad0)
            self._notify_change(True)
            return True
        saved = sk.to_dict()
        c.pop("driven", None)
        v = sk.measure(c)
        if v is not None:
            c["value"] = float(v)
        if not self._solve_without_new_failures(bad0, keep={c["id"]}) or sk.status.get("dof", 0) >= dof_before:
            self._restore_geometry(saved)
            c["driven"] = True
            sk.solve(ignore=bad0)
            self.undo_stack.pop()
            if vp is not None:
                self._flash(vp, tr("Can't make it driving: the sketch already sets this size. Make another "
                                   "dimension driven first"))
            self._notify_change(True)
            return False
        self._notify_change(True)
        return True

    def _restore_geometry(self, saved):
        base = Sketch.from_dict(saved)
        self.sk.points = base.points
        for eid, ent in base.entities.items():
            if eid in self.sk.entities and "r" in ent:
                self.sk.entities[eid]["r"] = ent["r"]

    def _dim_spec(self, a, b, pos):
        """(type, refs, current value) of the dimension between picks a and b, or None."""
        sk = self.sk
        ta = self._etype(a)
        tb = self._etype(b) if b else None
        ctype, refs, val = None, None, None
        if b is None:
            if ta == "line":
                ctype, refs = "distance", [a]
                e = sk.entities[a]
                val = float(np.linalg.norm(sk.P(e["p2"]) - sk.P(e["p1"])))
            elif ta == "circle":
                ctype, refs, val = "diameter", [a], 2 * sk.radius(a)
            elif ta == "arc":
                ctype, refs, val = "radius", [a], sk.radius(a)
            elif ta in ("ellipse", "ellipse_arc"):           # half its width; the length is set with its dashed axis line
                ctype, refs, val = "radius", [a], sk.radius(a)
            else:
                return None
        else:
            def ptof(i, t):
                if t == "point":
                    return self._as_point(i)
                if t in ("circle", "arc", "ellipse", "ellipse_arc"):
                    return sk.entities[i]["c"]
                if t == "text":
                    return sk.entities[i]["p"]          # where the text starts
                return None
            if ta == "line" and tb == "line":
                e1, e2 = sk.entities[a], sk.entities[b]
                d1 = sk.P(e1["p2"]) - sk.P(e1["p1"])
                d2 = sk.P(e2["p2"]) - sk.P(e2["p1"])
                cr = abs(_cross2(d1 / np.linalg.norm(d1), d2 / np.linalg.norm(d2)))
                if cr < 1e-3:
                    ctype, refs = "distance", [e2["p1"], a]
                    val = _pt_line_dist(sk.P(e2["p1"]), sk.P(e1["p1"]), sk.P(e1["p2"]))
                else:
                    ctype, refs = "angle", [a, b]
                    dt = (d1 @ d2) / (np.linalg.norm(d1) * np.linalg.norm(d2))
                    val = math.degrees(math.atan2(cr, dt))
                    corner = sk.angle_corner(a, b, pos) if pos is not None else None
                    if corner is not None:
                        val = corner[1]                 # the angle of the corner it's placed in (#138)
            elif "line" in (ta, tb):
                line, other, to = (a, b, tb) if ta == "line" else (b, a, ta)
                p = ptof(other, to)
                if p is None:
                    return None
                e = sk.entities[line]
                ctype, refs = "distance", [p, line]
                val = _pt_line_dist(sk.P(p), sk.P(e["p1"]), sk.P(e["p2"]))
            else:
                pa, pb = ptof(a, ta), ptof(b, tb)
                if pa is None or pb is None:
                    return None
                A, B = sk.P(pa), sk.P(pb)
                lo, hi = np.minimum(A, B), np.maximum(A, B)
                ctype = "distance"
                if pos is not None and abs(A[0] - B[0]) > 1e-6 and abs(A[1] - B[1]) > 1e-6:
                    if lo[0] <= pos[0] <= hi[0] and not (lo[1] <= pos[1] <= hi[1]):
                        ctype = "hdistance"
                    elif lo[1] <= pos[1] <= hi[1] and not (lo[0] <= pos[0] <= hi[0]):
                        ctype = "vdistance"
                refs = [pa, pb]
                val = {"distance": np.linalg.norm(A - B), "hdistance": abs(A[0] - B[0]),
                       "vdistance": abs(A[1] - B[1])}[ctype]
        if ctype is None:
            return None
        return ctype, refs, val

    # ------------------------------------------------------------------ fillet / offset / slot / mirror / patterns
    def _nice(self, vp, px=40):
        raw = vp.cam.scale * px
        mag = 10 ** math.floor(math.log10(max(raw, 1e-9)))
        for m in (1, 2, 5, 10):
            if m * mag >= raw:
                return float(m * mag)
        return float(10 * mag)

    def _ops_click(self, vp, x, y, e):
        t = self.tool
        sk = self.sk
        uv = self.uv(vp, x, y)
        if uv is None:
            return True
        if t == "sk_fillet":
            h = self.hit(vp, x, y, kinds=("point",))
            if not h:
                return True
            pid = h[1]
            lines = [k for k in OPS._users(sk, pid) if sk.entities[k]["type"] == "line"]
            if any(self._layer_locked(k) for k in lines):
                self._flash(vp, tr("That curve is on a locked layer"))
                return True
            short = min((np.linalg.norm(sk.P(sk.entities[k]["p1"]) - sk.P(sk.entities[k]["p2"])) for k in lines),
                        default=10.0)
            r0 = Sketcher.LAST_SIZES.get("sk_fillet") or min(self._nice(vp, 30), short * 0.3)

            def fillet(r):
                Sketcher.LAST_SIZES["sk_fillet"] = float(r)       # the next one starts with it (#164)
                return OPS.fillet_corner(self.sk, pid, r)
            self._prompt(vp, sk.P(pid), "Fillet radius", r0, fillet,
                         expr_target=lambda: self._last_radius_constraint())
            return True
        if t == "sk_chamfer":
            h = self.hit(vp, x, y, kinds=("point",))
            if not h:
                return True
            pid = h[1]
            lines = [k for k in OPS._users(sk, pid) if sk.entities[k]["type"] == "line"]
            if any(self._layer_locked(k) for k in lines):
                self._flash(vp, tr("That curve is on a locked layer"))
                return True
            short = min((np.linalg.norm(sk.P(sk.entities[k]["p1"]) - sk.P(sk.entities[k]["p2"])) for k in lines),
                        default=10.0)
            d0 = Sketcher.LAST_SIZES.get("sk_chamfer") or min(self._nice(vp, 30), short * 0.3)

            def chamfer(d):
                Sketcher.LAST_SIZES["sk_chamfer"] = float(d)      # (#164)
                return OPS.chamfer_corner(self.sk, pid, d)

            def last_distance():
                ds = [c for c in self.sk.constraints if c["type"] == "distance"]
                return ds[-1] if ds else None
            self._prompt(vp, sk.P(pid), "Chamfer distance", d0, chamfer, expr_target=last_distance)
            return True
        if t == "offset":
            h = self.hit(vp, x, y, kinds=("entity",))
            if not h or sk.entities[h[1]]["type"] == "point":
                return True
            eid = h[1]
            if self._layer_locked(eid):
                self._flash(vp, tr("That curve is on a locked layer"))
                return True
            self._prompt(vp, uv, "Offset distance (negative = other side)", self._nice(vp, 30),
                         lambda d: OPS.offset(self.sk, eid, d), allow_negative=True)
            return True
        if t == "slot":
            _uv, snap = self.snap(vp, x, y, self.temp[0][0] if self.temp else None)
            if not self.temp:
                self.temp = [(_uv, snap, tuple(self._infer_cons))]
                return True
            second_cons = list(self._infer_cons)
            (a, sa, first_cons), b = self.temp[0], _uv
            self.temp = []
            if np.linalg.norm(b - a) < 1e-9:
                return True
            cons = self.construction

            def make(width, a=a, b=b, sa=sa, sb=snap):
                pa = self._point_at(a, sa, first_cons) if sa or first_cons else None
                pb = self._point_at(b, sb, second_cons) if sb or second_cons else None
                OPS.slot(self.sk, a, b, width, cons, pa, pb)
            self._prompt(vp, (a + b) / 2, "Slot width", round(max(np.linalg.norm(b - a) / 3, 1e-3), 3), make,
                         expr_target=lambda: self._last_radius_constraint(), expr_scale=0.5)
            return True
        # mirror / patterns: click geometry to (de)select it, then the line / centre
        sel = [i for i in self.selection if i in sk.entities and not self._layer_locked(i)]
        h = self.hit(vp, x, y, kinds=("point", "entity"))
        if t in PATTERN_TOOLS:
            return self._pattern_click(vp, x, y, uv, h, sel)
        if t == "sk_mirror":
            if h and h[0] == "entity" and sk.entities[h[1]]["type"] == "line" and sel and h[1] not in sel:
                self.push_undo()
                try:
                    OPS.mirror(self.sk, sel, h[1])
                except ValueError as err:
                    self.undo_stack.pop()
                    self._flash(vp, str(err))
                    return True
                self.selection = []
                self.changed(True)
                self.set_tool("select")
                return True
        if t == "sk_scale" and sel and (h is None or h[0] == "point"):
            centre = sk.P(h[1]) if h else uv
            self._prompt(vp, centre, "Scale factor", 1.0,
                         lambda f: OPS.transform(self.sk, sel, 0.0, 0.0, 0.0, centre, scale=float(f)),
                         unitless=True, done=self._finish_pick_tool)
            return True
        if t in ("sk_transform", "sk_copy") and sel and (h is None or h[0] == "point"):
            centre = sk.P(h[1]) if h else uv
            vals = {"dx": 0.0, "dy": 0.0, "ang": 0.0}
            copy_ = t == "sk_copy"

            def run():
                OPS.transform(self.sk, sel, vals["dx"], vals["dy"], vals["ang"], centre, copy=copy_)
            self._prompt(vp, centre, "Move along X", 0.0, lambda v: (vals.update(dx=v), run()), allow_negative=True,
                         then=lambda base: self._prompt(
                             vp, centre, "Move along Y", 0.0, lambda v: (vals.update(dy=v), run()), base=base,
                             allow_negative=True,
                             then=lambda base2: self._prompt(
                                 vp, centre, "Turn angle (degrees)", 0.0, lambda v: (vals.update(ang=v), run()),
                                 base=base2, allow_negative=True, done=lambda: self._finish_pick_tool()),
                             done=lambda: self._finish_pick_tool()),
                         done=lambda: self._finish_pick_tool())
            return True
        if h and h[0] == "entity":
            if h[1] in self.selection:
                self.selection.remove(h[1])
            else:
                self.selection.append(h[1])
        return True

    # ---- sketch patterns: select (click, box), then place — a ghost of the copies follows the mouse — then numbers
    def _pattern_click(self, vp, x, y, uv, h, sel):
        pat = self._pat
        if not self._placing():
            pat.update(step="select", start=None)
            if h and h[0] == "entity":
                if h[1] in self.selection:
                    self.selection.remove(h[1])
                else:
                    self.selection.append(h[1])
            elif sel and h and self.tool == "sk_cpattern":       # a point: straight to it as the centre
                self._circular_prompt(vp, sel, self.sk.P(h[1]), h[1] if h[0] == "point" else None)
            elif sel and h is None:
                pat["step"] = "place"
                vp.status_text = self.hint()
            return True
        if pat["step"] == "second" and self.sk.to_dict() != pat["after"]:
            self._finish_pick_tool()                             # the sketch was changed meanwhile: leave it be
            return True
        at, _snap = self.snap(vp, x, y, pat["start"])
        at = uv if at is None else np.asarray(at, float)
        if self.tool == "sk_cpattern":
            on_point = _snap[1] if isinstance(_snap, tuple) and len(_snap) > 1 and _snap[0] == "point" else None
            self._circular_prompt(vp, sel, at, on_point)
        elif pat["start"] is not None:
            d = at - pat["start"]
            n = float(np.linalg.norm(d))
            if n > 1e-6:
                self._linear_prompt(vp, sel, d / n, n, at)
        else:
            line = self._line_direction(h[1], uv, sel) if h and h[0] == "entity" else None
            if line is not None:
                d, anchor = line
                self._linear_prompt(vp, sel, d, self._pattern_spacing(vp, sel, d), anchor, along=h[1])
            else:
                pat["start"] = at
                vp.status_text = self.hint()
        return True

    def _line_direction(self, eid, uv, sel):
        """(unit direction, the line's end) of a line clicked for a pattern, or None if it isn't one. Copies go
        towards the side clicked on (away from the selection), not the way the line happened to be drawn."""
        e = self.sk.entities.get(eid)
        if e is None or e["type"] != "line" or eid in sel:
            return None                                # (one of the lines being patterned: a click on it is a point)
        d = self.sk.P(e["p2"]) - self.sk.P(e["p1"])
        n = float(np.linalg.norm(d))
        if n < 1e-9:
            return None
        d = d / n
        pts = np.vstack([self.sk.polyline(i, 16) for i in sel])
        if d @ (uv - pts.mean(axis=0)) < 0:
            d = -d
        return d, self.sk.P(e["p2"])

    def _pattern_spacing(self, vp, sel, d):
        return round(max(OPS.extent_along(self.sk, sel, d) * 1.25, self._nice(vp, 40)), 3)

    def _circular_prompt(self, vp, sel, centre, centre_point=None):
        """Count, then total angle, for a circular pattern about `centre` (centre_point: the sketch point there,
        which the pattern then follows)."""
        centre = np.array(centre, float)
        vals = {"count": 6, "angle": 360.0}
        self._pat.update(step="select", start=None)
        run = lambda: OPS.circular_pattern(self.sk, sel, centre, vals["count"], vals["angle"],
                                           centre_point=centre_point)
        done = self._finish_pick_tool
        self._prompt(vp, centre, "Number of instances", 6, lambda v: (vals.update(count=int(round(v))), run()),
                     minimum=2, integer=True, done=done,
                     then=lambda base: self._prompt(vp, centre, "Total angle (degrees)", 360,
                                                    lambda v: (vals.update(angle=v), run()), base=base,
                                                    allow_negative=True, done=done))

    def _linear_prompt(self, vp, sel, d, spacing, anchor, along=None):
        """Ask for the count and spacing along d, then offer a second direction (or finish, if this was it).
        along: the sketch line d was taken from, if it was clicked (the pattern stays parallel to it)."""
        pat, second = self._pat, self._pat["step"] == "second"
        first = pat.get("first")
        vals = {"count": 2 if second else 3, "spacing": spacing}
        pat.update(step="select", start=None)
        done = self._finish_pick_tool
        before, n0 = self.sk.to_dict(), len(self.sk.entities)

        def run():
            if second:
                OPS.linear_pattern(self.sk, sel, first["d"], first["count"], first["spacing"],
                                   d, vals["count"], vals["spacing"], along=first.get("along"), along2=along)
            else:
                OPS.linear_pattern(self.sk, sel, d, vals["count"], vals["spacing"], along=along)

        def then_second(base):
            self._pat.update(step="second", start=None, base=base, after=self.sk.to_dict(),
                             first={"d": d, "along": along, **vals})
            vp.status_text = self.hint()

        def clicked_away():                  # keeps what the box showed, and still offers the second direction
            if second or len(self.sk.entities) <= n0:
                done()
                return
            then_second(before)
            self._pat["swallow"] = True
        self._prompt(vp, anchor, "Number of instances" + (" in the second direction" if second else ""),
                     vals["count"], lambda v: (vals.update(count=int(round(v))), run()),
                     base=pat["base"] if second else None, minimum=2, integer=True, done=clicked_away,
                     then=lambda base: self._prompt(vp, anchor, "Second spacing" if second else "Spacing",
                                                    vals["spacing"], lambda v: (vals.update(spacing=v), run()),
                                                    base=base, allow_negative=True, done=clicked_away,
                                                    then=None if second else then_second))

    def _pattern_ghost(self):
        """What a click now would make, as polylines: the copies that follow the mouse while a pattern is placed."""
        cur = self.cursor_uv
        if cur is None or self._editor is not None or not self._placing():
            return []
        sk, pat = self.sk, self._pat
        sel = [i for i in self.selection if i in sk.entities]
        if len(sel) > 300:                               # (too much to redraw at every mouse move)
            return []
        cur = np.asarray(cur, float)
        polys = [np.asarray(q, float) for i in sel for q in sk.polylines(i, 32) if len(q) >= 2]
        if self.tool == "sk_cpattern":
            out = []
            for k in range(1, 6):
                a = math.pi / 3 * k
                R = np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])
                out += [cur + (q - cur) @ R.T for q in polys]
            return out
        if pat["start"] is not None:
            step = cur - pat["start"]
        else:
            line = self._line_direction(self.hover, cur, sel) if self.hover in sk.entities else None
            if line is None or getattr(self, "_snap_vp", None) is None:
                return []
            step = line[0] * self._pattern_spacing(self._snap_vp, sel, line[0])
        if pat["step"] == "second":
            f = pat["first"]
            return [q + f["d"] * f["spacing"] * k + step for k in range(f["count"]) for q in polys]
        return [q + step * k for k in (1, 2) for q in polys]

    def _draw_pattern_tag(self, vp, p):
        """A label beside the mouse saying what the next click of a sketch pattern does."""
        if self.tool not in PATTERN_TOOLS or self._editor is not None or self.cursor_uv is None:
            return
        n = sum(1 for i in self.selection if i in self.sk.entities)
        text = PATTERN_TAGS.get((self.tool, self._pat_step()))
        if not n or not text:
            return
        if not self._placing():
            text = f"{n} selected · {text}"
        f = QFont()
        f.setPixelSize(12)
        p.setFont(f)
        fm = QFontMetricsF(f)
        x, y = (float(a) for a in self.scr(vp, self.cursor_uv))
        w, h = fm.horizontalAdvance(text) + 14, fm.height() + 6
        x, y = x + 16, y + 18
        if x + w > vp.width():                               # kept inside the view
            x -= w + 32
        if y + h > vp.height():
            y -= h + 36
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.ACCENT))
        p.drawRoundedRect(QRectF(x, y, w, h), 4, 4)
        p.setPen(QColor("white"))
        p.drawText(QRectF(x, y, w, h), Qt.AlignCenter, text)
        p.setBrush(Qt.NoBrush)

    def _draw_pattern_ghost(self, vp, p):
        if not self._placing() or self._editor is not None or self.cursor_uv is None:
            return
        col = QColor.fromRgbF(*theme.SKETCH_FREE)
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(col, 1.4, Qt.DashLine))
        for q in self._pattern_ghost():
            p.drawPolyline([QPointF(float(a), float(b)) for a, b in self.scr_many(vp, q)])
        c = self.scr(vp, self.cursor_uv)
        if self._pat["start"] is not None:
            a = self.scr(vp, self._pat["start"])
            p.setPen(QPen(col, 1.0))
            p.drawLine(QPointF(*map(float, a)), QPointF(*map(float, c)))
            p.drawEllipse(QPointF(*map(float, a)), 4.0, 4.0)
        # where the click would land (bolder when snapped to something)
        p.setPen(QPen(QColor.fromRgbF(*theme.HOVER) if self.snap_info else col, 2.0))
        x, y = map(float, c)
        p.drawEllipse(QPointF(x, y), 4.5, 4.5)
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):    # a target, not just another sketch point
            p.drawLine(QPointF(x + 4.5 * dx, y + 4.5 * dy), QPointF(x + 11 * dx, y + 11 * dy))

    def _finish_pick_tool(self):
        self.selection = []
        self.set_tool("select")

    def _last_radius_constraint(self):
        rs = [c for c in self.sk.constraints if c["type"] == "radius"]
        return rs[-1] if rs else None

    def _flash(self, vp, msg):
        self._flashing = True
        self._prompt_label = "⚠ " + msg
        vp.status_text = self._prompt_label
        vp.update()

    def _prompt(self, vp, uv_pos, label, initial, apply, base=None, then=None, done=None,
                allow_negative=False, minimum=None, integer=False, expr_target=None, expr_scale=1.0,
                unitless=False):
        """Run `apply(value)` on a fresh copy of the sketch while the user types the value — the
        geometry updates live. Enter keeps it (then runs `then(base)` for a follow-up value)."""
        push = base is None
        if base is None:
            base = self.sk.to_dict()
            self.push_undo()
        self._prompt_label = label + " — type a value and press Enter"
        state = {"ok": False}

        def run(v):
            self.sk = Sketch.from_dict(base)
            self._sync_default_layer()
            try:
                apply(v)
                state["ok"] = True
                self._prompt_label = label + " — type a value and press Enter"
            except ValueError as err:
                self.sk = Sketch.from_dict(base)
                self._sync_default_layer()
                self.sk.solve()
                state["ok"] = False
                self._prompt_label = f"⚠ {err}"
            vp.status_text = self._prompt_label
            self._notify_change(False)
            vp.update()

        def valid(v):
            if v is None:
                return False
            if minimum is not None and v < minimum:
                return False
            if not allow_negative and v <= 0:
                return False
            return True

        run(initial)
        s = self.scr(vp, uv_pos)
        is_len = not integer and not unitless and "angle" not in label.lower() and "number" not in label.lower()
        ed = self._make_editor(vp, s[0] + 70, s[1] - 26, U.num(initial) if is_len else fmt(initial))
        if integer:                                    # a count: the mouse wheel steps it (#99)
            ed.wheel_step, ed.wheel_min = 1, (minimum if minimum is not None else 1)
        ed.setToolTip(label + (f" ({U.unit()})" if is_len else ""))
        ed.setPlaceholderText(label)

        def read(txt):
            return parse_number(with_unit(txt, U.unit()) if is_len else txt, variables=self.variables)

        def edited(_t):
            v = read(ed.text())
            if valid(v):
                run(int(round(v)) if integer else v)

        def finish(accept_next=True):
            if self._editor is not ed:
                return
            txt = ed.text().strip()
            self._close_editor()
            if not state["ok"]:
                self.sk = Sketch.from_dict(base)
                self._sync_default_layer()
                if push and self.undo_stack:
                    self.undo_stack.pop()
            elif has_vars(txt) and expr_target:
                c = expr_target()
                if c is not None:
                    t2 = with_unit(txt, U.unit()) if is_len else txt
                    c["expr"] = t2 if expr_scale == 1.0 else f"({t2})*{expr_scale}"
            self._prompt_label = None
            self.changed(True)
            vp.status_text = self.hint()
            vp.update()
            vp.setFocus()
            if accept_next and state["ok"] and then:
                then(base)
            elif done:
                done()

        ed.textEdited.connect(edited)
        ed.returnPressed.connect(lambda: finish(True))
        ed.editingFinished.connect(lambda: finish(False))
        self._editor = ed
        self._editor_finish = lambda: finish(False)
        ed.show()
        ed.setFocus()
        ed.selectAll()

    def _offer_arc(self, vp, aid):
        sk = self.sk
        a1, a2 = sk.arc_angles(aid)
        am = (a1 + a2) / 2
        r = sk.radius(aid)
        pos = sk.P(sk.entities[aid]["c"]) + np.array([math.cos(am), math.sin(am)]) * r * 1.3
        self._offer_dims(vp, [("radius", [aid], r, pos)])

    def _offer_dims(self, vp, offers):
        """Like Onshape: right after drawing, pop up a dimension box. Typing a value and pressing
        Enter adds that dimension and the geometry snaps to it; carrying on drawing (or Esc) just
        dismisses it. Several offers (e.g. rectangle width then height) are shown one after another."""
        if not offers:
            return
        ctype, refs, value, pos = offers[0]
        rest = offers[1:]
        s = self.scr(vp, pos)
        ed = self._make_editor(vp, s[0], s[1], U.num(value))
        ed.setToolTip("Type a value and press Enter to dimension it — or just keep drawing")

        def commit():
            if self._editor is not ed:
                return
            txt = with_unit(ed.text().strip(), U.unit())
            v = parse_number(txt, variables=self.variables)
            self._close_editor()
            if v is None and self._new_variable(vp, txt, "angle" if ctype == "angle" else "length", value):
                v = parse_number(txt, variables=self.variables)
            # (refs can be curves or points: e.g. a hexagon's across-flats runs from a corner to a side)
            if v is not None and v > 0 and all(r in self.sk.entities or r in self.sk.points for r in refs):
                bad0 = self._failing_now()
                self.push_undo()
                c = self.sk.add_constraint(ctype, *refs, value=float(v))
                c["pos"] = [float(pos[0]), float(pos[1])]
                if has_vars(txt):
                    c["expr"] = txt
                if not self._solve_without_new_failures(bad0, keep={c["id"]}):
                    self.sk.constraints.remove(c)      # would over-constrain: drop it quietly
                    self.sk.solve(ignore=bad0)
                    self.undo_stack.pop()
                self._notify_change(True)
            vp.update()
            vp.setFocus()
            if rest:
                self._offer_dims(vp, rest)

        def dismiss():
            if self._editor is ed:        # focus left the box without Enter: no dimension
                self._close_editor()
                vp.update()

        ed.returnPressed.connect(commit)
        ed.editingFinished.connect(dismiss)
        ed.setProperty("offer", True)               # (drawing carries on past it: the pointer stays a cross)
        self._editor = ed
        ed.show()
        ed.setFocus()
        ed.selectAll()

    def _new_variable(self, vp, txt, kind, value):
        """`txt` uses a #name that doesn't exist: offer to make it (just before this sketch, set to `value`).
        True if it was made — self.variables then has it."""
        from .varcomplete import missing_variable
        name = missing_variable(txt, self.variables)
        if not name or self.on_new_variable is None:
            return False
        from PySide6.QtWidgets import QMessageBox
        shown = f"{fmt(value)}°" if kind == "angle" else U.length(float(value))
        ok = QMessageBox.question(vp.window() if hasattr(vp, "window") else None, "New variable",
                                  f"#{name} doesn't exist yet. Create #{name} = {shown} just before this sketch "
                                  "(and use it here)?", QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
        if ok != QMessageBox.Yes:
            return False
        new = self.on_new_variable(name, kind, value)
        if new is None:
            return False
        self.variables = dict(new)
        return True

    @staticmethod
    def _vp_widget(vp):
        """The widget a value box is parented to: the 3D view itself, or (on a drawing sheet) the sheet canvas
        behind the adapter."""
        return vp if isinstance(vp, QWidget) else vp.widget

    def _make_editor(self, vp, cx, cy, text):
        ed = _ValueBox(self._vp_widget(vp))
        ed.setFixedWidth(110)
        ed.setText(text)
        ed.move(int(cx - 55), int(cy - 12))
        ed.setStyleSheet("QLineEdit { border: 2px solid %s; border-radius: 4px; padding: 2px 4px; font-weight: 600; }"
                         % theme.ACCENT)
        from .varcomplete import attach
        attach(ed, lambda: self.variables, lambda: self.variable_kinds)
        return ed

    def edit_pattern_count(self, vp, label_id):
        """Change a live sketch pattern's count (in one direction: its "×N" label, label_id "pat:<line>:<1|2>")."""
        _, lid, which = label_id.split(":")
        pat = OPS.pattern_lines(self.sk).get(lid)
        if pat is None:
            return
        circular = pat.get("kind") == "circular"
        line = pat.get("line2") if which == "2" or circular else lid
        if line not in self.sk.entities:
            return
        key = "count" if which == "1" else "count2"
        at = self.sk.P(self.sk.entities[line]["p2"])

        def apply(v):
            OPS.set_pattern_counts(self.sk, lid, **{key: int(v)})
        self._prompt(vp, at, "Number of instances" + (" in the second direction" if which == "2" else ""),
                     int(pat.get(key, 1)), apply, minimum=2 if circular else 1, integer=True)

    def _draw_pattern_counts(self, vp, p, fm):
        """Each live sketch pattern's count, "×N", just past the end of its direction line(s) — a circular one's past
        its second line. Click one to change it (1 drops that direction's copies)."""
        sk = self.sk
        for lid, pat in OPS.pattern_lines(sk).items():
            if pat.get("kind") == "circular":
                labels = (("1", pat.get("line2"), pat.get("count", 2)),)
            else:
                labels = (("1", lid, pat.get("count", 1)), ("2", pat.get("line2"), pat.get("count2", 1)))
            for which, line, n in labels:
                e = sk.entities.get(line)
                if e is None:
                    continue
                a = np.asarray(self.scr(vp, sk.P(e["p1"])), float)
                b = np.asarray(self.scr(vp, sk.P(e["p2"])), float)
                d = b - a
                L = float(np.linalg.norm(d))
                u = d / L if L > 1e-6 else np.array([1.0, 0.0])
                text = f"×{int(n)}"
                w = fm.horizontalAdvance(text) + 12
                c = b + u * (w / 2 + 8)
                r = QRectF(c[0] - w / 2, c[1] - 9, w, 18)
                rid = f"pat:{lid}:{which}"
                lit = rid == self.hover or rid in self.selection
                p.setPen(QPen(QColor(theme.ACCENT), 1))
                p.setBrush(QColor("#fff4dc" if lit else "white"))
                p.drawRoundedRect(r, 4, 4)
                p.setPen(QColor(theme.ACCENT))
                p.drawText(r, Qt.AlignCenter, text)
                p.setBrush(Qt.NoBrush)
                self._dim_rects[rid] = r

    def edit_dimension(self, vp, c):
        if c.get("driven"):
            self._flash(vp, tr("A driven (reference) dimension only shows the size. Right-click it to make it "
                               "driving"))
            return
        self._close_editor()
        ed = _ValueBox(self._vp_widget(vp))
        ed.setFixedWidth(110)
        unit = "deg" if c["type"] == "angle" else "mm"
        ed.setText(c.get("expr") or (fmt(c["value"]) if unit == "deg" else U.num(c["value"])))
        ed.selectAll()
        r = self._dim_rects.get(c["id"])
        if r is None:
            pos = c.get("pos")
            s = self.scr(vp, pos) if pos else np.array([vp.width() / 2, vp.height() / 2])
            r = QRectF(s[0] - 40, s[1] - 10, 80, 20)
        ed.move(int(r.center().x() - 55), int(r.center().y() - 12))
        ed.setStyleSheet("QLineEdit { border: 2px solid %s; border-radius: 4px; padding: 2px 4px; font-weight: 600; }"
                         % theme.ACCENT)
        from .varcomplete import attach
        attach(ed, lambda: self.variables, lambda: self.variable_kinds)
        cid = c["id"]

        def commit():
            if self._editor is not ed:
                return
            txt = ed.text().strip()
            if unit != "deg":
                txt = with_unit(txt, U.unit())         # a bare number is in the document's unit
            v = parse_number(txt, angle=(unit == "deg"), variables=self.variables)
            self._close_editor()
            if v is None and self._new_variable(vp, txt, "angle" if unit == "deg" else "length", c["value"]):
                v = parse_number(txt, angle=(unit == "deg"), variables=self.variables)
            if v is None or (c["type"] != "angle" and v <= 0):
                return
            cc = self._constraint(cid)
            if cc is None:
                return
            self.push_undo()
            old = cc["value"]
            saved = self.sk.to_dict()
            bad0 = self._failing_now(saved)
            cc["value"] = float(v)
            if has_vars(txt):
                cc["expr"] = txt
            else:
                cc.pop("expr", None)
            if not self._solve_without_new_failures(bad0, keep={cid}):
                # can't be done with the other dimensions: put everything back exactly and say why
                cc["value"] = old
                self._restore_geometry(saved)
                self.sk.solve(ignore=bad0 - {cid})
                self.undo_stack.pop()
                self._flash(vp, f"Can't make that {fmt(v)} — it doesn't fit with the other dimensions and "
                                "constraints")
            self._notify_change(True)
            vp.update()

        ed.returnPressed.connect(commit)
        ed.editingFinished.connect(commit)
        self._editor = ed
        ed.show()
        ed.setFocus()

    def _end_editor(self):
        """Close any value box; a live prompt keeps the value it's showing."""
        fin = getattr(self, "_editor_finish", None)
        self._editor_finish = None
        if fin is not None and self._editor is not None:
            fin()
        else:
            self._close_editor()

    def _close_editor(self):
        ed = self._editor
        if ed is not None:
            self._editor = None
            had_focus = ed.hasFocus()
            ed.hide()
            ed.deleteLater()
            vp = ed.parentWidget()
            if had_focus and vp is not None:
                # hiding the box would hand the keyboard to the next widget in the window (the feature list …),
                # and the sketch keys (D, L, R …) would stop working until the view was clicked
                vp.setFocus()

    # ------------------------------------------------------------------ use / trim
    def _use_edge(self, vp, pk, construction=None, click=None, undo=True):
        """Project a part edge into the sketch as fixed geometry. Returns the new entity (or point) id to use, or
        None. Straight edges become lines, circles facing the sketch become circles / arcs, and any edge that is
        seen edge-on (like the rim of a cylinder from the side) becomes the straight line it looks like.
        With `click` (screen x, y) a click near either end of the result gives that end point instead."""
        pid, ei = pk.key
        shape = vp.part_shapes.get(pid)
        if shape is None:
            return None
        edge = K.edges(shape)[ei]
        geo = LINKS.project_edge(edge, self.plane)
        if geo is None:
            self._flash(vp, "Only straight or circular edges can be used here")
            return None
        try:                       # which edge it came from, so it follows the part when that changes (#123)
            from ..features import make_ref
            ref = make_ref(pid, edge, "edge", shape)
        except Exception:
            ref = None
        sk = self.sk
        cons = self.construction if construction is None else construction
        if undo:
            self.push_undo()

        def fixed(at, role):
            q = sk.add_point(*geo[at])
            c = sk.add_constraint("fix", q, value=[float(x) for x in geo[at]])
            if ref is not None:
                c["src"] = {"ref": ref, "kind": geo["kind"], "role": role}
            return q
        kind = geo["kind"]
        if kind == "circle":
            out = sk.add_circle(fixed("c", "c"), geo["r"], cons)
            rc = sk.add_constraint("radius", out, value=geo["r"])
            if ref is not None:
                rc["src"] = {"ref": ref, "kind": kind, "role": "r"}
        elif kind == "arc":
            out = sk.add_arc(fixed("c", "c"), fixed("p1", "p1"), fixed("p2", "p2"), cons)
        elif kind == "point":
            out = fixed("p", "p")                          # the edge points straight at you: a point
        else:
            pa, pb = fixed("a", "a"), fixed("b", "b")
            out = sk.add_line(pa, pb, cons)
            if click is not None:
                for pp in (pa, pb):
                    sp = self.scr(vp, sk.P(pp))
                    if np.hypot(sp[0] - click[0], sp[1] - click[1]) < 10:
                        out = pp                           # clicked at the end: dimension to the corner
        if undo:
            self.changed(True)
        return out

    def _intersect_face(self, vp, pk):
        """Intersect: bring in where a part face (or a whole part) crosses the sketch plane, as fixed construction
        geometry: lines, circles / arcs, and splines for anything else."""
        pid = pk.key[0]
        shape = vp.part_shapes.get(pid)
        if shape is None:
            return 0
        target = K.faces(shape)[pk.key[1]] if pk.kind == "face" else shape
        found = K.plane_section(target, self.plane)
        if not found:
            self._flash(vp, "That face doesn't cross the sketch plane")
            return 0
        # what it came from, so it follows when the part changes (#123)
        try:
            if pk.kind == "face":
                from ..features import make_ref
                ref = make_ref(pid, target, "face", shape)
            else:
                ref = {"part": pid, "whole": True}
        except Exception:
            ref = None
        self.push_undo()
        n = 0
        for i, edge in enumerate(found):
            link = {"of": "intersect", "ref": ref, "piece": i} if ref is not None else None
            if self._add_fixed_curve(edge, True, link) is not None:
                n += 1
        if not n:
            self.undo_stack.pop()
            self._flash(vp, "Nothing usable where that face crosses the sketch plane")
            return 0
        self.changed(True)
        return n

    def _add_fixed_curve(self, edge, construction, link=None):
        """A part edge lying in the sketch plane, as fixed sketch geometry. Returns the entity id or None. With
        `link` ({"of", "ref", "piece"}), each fix remembers it, so the curve follows its face (#123)."""
        sk = self.sk
        geo = LINKS.section_geo(edge, self.plane)
        if geo is None:
            return None

        def tag(c, role):
            if link is not None:
                c["src"] = dict(link, kind=geo["kind"], role=role)
            return c

        def fixed(q, role):
            p_ = sk.add_point(*q)
            tag(sk.add_constraint("fix", p_, value=[float(q[0]), float(q[1])]), role)
            return p_
        kind = geo["kind"]
        if kind == "circle":
            out = sk.add_circle(fixed(geo["c"], "c"), geo["r"], construction)
            tag(sk.add_constraint("radius", out, value=geo["r"]), "r")
            return out
        if kind == "arc":
            return sk.add_arc(fixed(geo["c"], "c"), fixed(geo["p1"], "p1"), fixed(geo["p2"], "p2"), construction)
        if kind == "line":
            return sk.add_line(fixed(geo["a"], "a"), fixed(geo["b"], "b"), construction)
        return sk.add_spline([fixed(q, f"s{i}") for i, q in enumerate(geo["pts"])], geo["closed"], construction)

    # ------------------------------------------------------------------ insert DXF / image
    def insert_dxf(self, path, scale=None):
        """Bring a DXF's geometry into the sketch. Returns the importer's report."""
        from ..dxf_import import import_dxf
        self.push_undo()
        try:
            rep = import_dxf(self.sk, path, scale, self.construction)
        except Exception:
            self.undo_stack.pop()
            raise
        if not rep["added"]:
            self.undo_stack.pop()
        self.changed(True)
        return rep

    def insert_image(self, path, width=None):
        """Put a picture in the sketch to trace over, its bottom-left corner on the origin. Its corners are sketch
        points, so dimension between the bottom two to set its size. Returns the entity id."""
        import base64
        from PySide6.QtCore import QBuffer, QByteArray, QIODevice
        img = QImage(path)
        if img.isNull():
            raise ValueError("That file isn't a picture FreeShape can read")
        if max(img.width(), img.height()) > 1600:              # kept in the file: no bigger than it needs to be
            img = img.scaled(1600, 1600, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        buf = QByteArray()
        dev = QBuffer(buf)
        dev.open(QIODevice.WriteOnly)
        img.save(dev, "PNG")
        data = base64.b64encode(bytes(buf.data())).decode("ascii")
        w = float(width or 100.0)
        self.push_undo()
        a = self.sk.add_point(0.0, 0.0)
        b = self.sk.add_point(w, 0.0)
        eid = self.sk.add_image(a, b, data, img.height() / max(img.width(), 1))
        self.changed(True)
        return eid

    def _image_texture(self, eid, e):
        """An OpenGL texture for a sketch picture (made once per picture)."""
        cache = self.__dict__.setdefault("_textures", {})
        key = (eid, hash(e["data"]))
        if key in cache:
            return cache[key]
        import base64
        from PySide6.QtGui import QImage
        img = QImage.fromData(base64.b64decode(e["data"]), "PNG")
        if img.isNull():
            cache[key] = None
            return None
        img = img.convertToFormat(QImage.Format_RGBA8888).mirrored(False, True)
        tex = GL.glGenTextures(1)
        GL.glBindTexture(GL.GL_TEXTURE_2D, tex)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MIN_FILTER, GL.GL_LINEAR)
        GL.glTexParameteri(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_MAG_FILTER, GL.GL_LINEAR)
        GL.glPixelStorei(GL.GL_UNPACK_ALIGNMENT, 1)
        GL.glTexImage2D(GL.GL_TEXTURE_2D, 0, GL.GL_RGBA, img.width(), img.height(), 0, GL.GL_RGBA,
                        GL.GL_UNSIGNED_BYTE, bytes(img.constBits()))
        GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
        cache[key] = tex
        return tex

    def _draw_images_gl(self):
        sk = self.sk
        for eid, e in sk.entities.items():
            if e["type"] != "image":
                continue
            try:
                tex = self._image_texture(eid, e)
            except Exception:
                tex = None
            if not tex:
                continue
            box = sk.image_box(eid)
            GL.glEnable(GL.GL_TEXTURE_2D)
            GL.glEnable(GL.GL_BLEND)
            GL.glBlendFunc(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA)
            GL.glBindTexture(GL.GL_TEXTURE_2D, tex)
            GL.glColor4f(1, 1, 1, float(e.get("opacity", 0.6)))
            GL.glBegin(GL.GL_QUADS)
            for (u, v), (s_, t_) in zip(box[:4], ((0, 0), (1, 0), (1, 1), (0, 1))):
                GL.glTexCoord2f(s_, t_)
                GL.glVertex3f(*self.plane.to_world(float(u), float(v)))
            GL.glEnd()
            GL.glBindTexture(GL.GL_TEXTURE_2D, 0)
            GL.glDisable(GL.GL_TEXTURE_2D)

    def _trim(self, eid, uv):
        """Trim a line, circle or arc back to its neighbouring intersections with other curves."""
        sk = self.sk
        e = sk.entities[eid]
        if e["type"] in ("circle", "arc") and self._trim_round(eid, uv):
            return
        if e["type"] != "line":
            # nothing crosses it (or another kind of curve): delete it whole
            self.push_undo()
            sk.delete([eid])
            self.changed(True)
            return
        a, b = sk.P(e["p1"]), sk.P(e["p2"])
        d = b - a
        ts = []
        for oid, o in sk.entities.items():
            if oid == eid or o["type"] == "point":
                continue
            for t in _intersections_with_line(sk, oid, a, b):
                if 1e-6 < t < 1 - 1e-6:
                    ts.append(t)
        t_click = float(np.clip(((uv - a) @ d) / max(d @ d, 1e-12), 0, 1))
        lo = max([t for t in ts if t < t_click], default=0.0)
        hi = min([t for t in ts if t > t_click], default=1.0)
        self.push_undo()
        p1, p2 = e["p1"], e["p2"]
        cons = e.get("construction", False)
        sk.delete([eid])
        if lo > 1e-6:
            q = sk.add_point(*(a + lo * d))
            if p1 not in sk.points:
                p1 = sk.add_point(*a)
            sk.add_line(p1, q, cons)
        if hi < 1 - 1e-6:
            q = sk.add_point(*(a + hi * d))
            if p2 not in sk.points:
                p2 = sk.add_point(*b)
            sk.add_line(q, p2, cons)
        self.changed(True)

    def _trim_round(self, eid, uv):
        """Trim a circle or arc back to where other curves cross it: the piece under
        the click goes; a circle leaves one arc, an arc one or two. What's left keeps the centre, an arc's pieces
        keep its own end points (so they stay joined to the lines they met), and its radius / diameter dimensions,
        equal and concentric constraints and points held on it carry over. False when nothing crosses it (Trim then
        deletes it whole)."""
        sk = self.sk
        e = sk.entities[eid]
        C = sk.P(e["c"])
        r = sk.radius(eid)
        cuts = _round_cuts(sk, eid, C, r)
        ac = math.atan2(uv[1] - C[1], uv[0] - C[0])
        pieces = []                                     # (from angle, to angle, from point, to point) going CCW
        if e["type"] == "circle":
            if len(cuts) < 2:
                return False
            ac %= _TAU
            lo = max([a for a in cuts if a < ac], default=max(cuts) - _TAU)
            hi = min([a for a in cuts if a > ac], default=min(cuts) + _TAU)
            pieces.append((hi, lo + _TAU, None, None))
        else:
            a1, a2 = sk.arc_angles(eid)
            inner = sorted(a for a in (a1 + (c - a1) % _TAU for c in cuts) if a1 + 1e-7 < a < a2 - 1e-7)
            if not inner:
                return False
            ac = a1 + (ac - a1) % _TAU
            if ac > a2:                                 # (just off an end: the end it's nearer)
                ac = a2 if ac - a2 < a1 + _TAU - ac else a1
            bounds = [a1] + inner + [a2]
            lo, hi = next((x, y) for x, y in zip(bounds, bounds[1:]) if ac <= y + 1e-9)
            if lo > a1 + 1e-7:
                pieces.append((a1, lo, e["p1"], None))
            if hi < a2 - 1e-7:
                pieces.append((hi, a2, None, e["p2"]))
        moved = [dict(k) for k in sk.constraints if eid in k["refs"]
                 and k["type"] in ("radius", "diameter", "equal", "concentric", "point_on")]
        self.push_undo()
        cons = e.get("construction", False)
        new = []
        for a, b, pa, pb in pieces:
            pa = pa or sk.add_point(C[0] + r * math.cos(a), C[1] + r * math.sin(a))
            pb = pb or sk.add_point(C[0] + r * math.cos(b), C[1] + r * math.sin(b))
            new.append((sk.add_arc(e["c"], pa, pb, cons), a, b))
        sk.delete([eid])                                # (its centre and end points stay: the pieces use them)
        for k in moved:
            to = new[0][0]
            if k["type"] == "point_on":                 # a point held on it: on the piece it lies on, if any
                q = next((x for x in k["refs"] if x != eid), None)
                if q not in sk.points:
                    continue
                aq = math.atan2(*(sk.P(q) - C)[::-1])
                to = next((n for n, a, b in new if a - 1e-7 <= a + (aq - a) % _TAU <= b + 1e-7), None)
                if to is None:
                    continue
            nk = sk.add_constraint(k["type"], *[to if x == eid else x for x in k["refs"]], value=k.get("value"))
            nk.update({x: v for x, v in k.items() if x not in ("id", "type", "refs", "value")})
        if len(new) == 2:
            sk.add_constraint("equal", new[0][0], new[1][0])     # still one radius, as before the trim
        self.changed(True)
        return True

    # ================================================================== drawing
    def _hover_refs(self) -> set:
        """What the constraint under the mouse (its badge) applies to, lit up as it is in Onshape (#162): its curves
        and points — for a projected / intersected badge, the whole curve."""
        h = self.hover
        if isinstance(h, str) and h.startswith(JOIN):
            pid = h[len(JOIN):]
            return {pid, *self.sk.curves_at(pid)} if pid in self.sk.points else set()
        if not isinstance(h, str) or h in self.sk.entities or h in self.sk.points:
            return set()
        c = next((k for k in self.sk.constraints if k.get("id") == h), None)
        if c is None or c.get("type") in DIMENSIONS:
            return set()
        refs = set(c.get("refs", []))
        if self._link_key(c) is not None:
            ent = self._link_entity(c)
            if ent is not None:
                refs.add(ent)
        return refs

    def _badge_point(self):
        """The point whose Coincident / Point-on badges (and its join's) are shown: the one under the mouse, kept
        while the mouse moves onto one of its badges or one of them is picked (#168)."""
        sk = self.sk
        h = self.hover
        if isinstance(h, str) and h in sk.points and h != ORIGIN:
            self._badge_pt = h
        elif not (isinstance(h, str) and h in getattr(self, "_shown_badges", ())) and \
                not any(i in getattr(self, "_shown_badges", ()) for i in self.selection) and \
                not self._in_badge_zone():
            self._badge_pt = None
        pt = getattr(self, "_badge_pt", None)
        return pt if pt in sk.points else None

    def _in_badge_zone(self):
        """Is the mouse between the point whose badges show and those badges? On its way from the point to a badge
        it crosses the point's curves: the badges stay rather than go as it does (#168: they vanished, and the
        curve lit up instead)."""
        z, m = getattr(self, "_badge_zone", None), getattr(self, "_mouse_xy", None)
        return self.show_constraints and z is not None and m is not None and z.contains(QPointF(*m))

    def _bad_refs(self) -> set:
        """What the constraints that can't be met apply to."""
        bad = self.sk.status.get("bad", ())
        return {ref for c in self.sk.constraints if c["id"] in bad for ref in c["refs"]} if bad else set()

    def _color(self, i, lit=None, bad_refs=None):
        """lit, bad_refs: _hover_refs() and _bad_refs(), when many colours are asked for at once."""
        st = self.sk.status
        if i in self.selection:
            return theme.SELECT
        if i == self.hover or i in (self._hover_refs() if lit is None else lit):
            return theme.HOVER
        if i in (self._bad_refs() if bad_refs is None else bad_refs):
            return theme.SKETCH_BAD
        if i in self.sk.entities:
            e = self.sk.entities[i]
            if e.get("construction") and e["type"] != "point":
                return theme.SKETCH_CONSTRUCTION
            lay = self._entity_layer_entry(i)          # layer colour (selection/hover/error above already won)
            if lay is not None and lay["name"] != "0":
                rgb = _rgb01(lay.get("color"))
                if rgb is not None:
                    return rgb
            return theme.SKETCH_FREE if self.sk.is_entity_free(i) else theme.SKETCH_DEFINED
        if i in self.sk.points:
            return theme.SKETCH_FREE if i in st.get("free", set()) else theme.SKETCH_DEFINED
        return theme.SKETCH_FREE

    GRID_MAX_LINES = 600

    def grid_lines(self, vp):
        """The sketch grid's lines, as (n, 2, 2) sketch-plane end points, covering every part of the sketch plane the
        view shows — however it's turned, not just a square around the middle of the screen (#108). Lines a grid
        step apart (a power of 10 about 60 pixels at the middle); where the plane is seen so slantwise that would
        take too many lines, the step goes up ten times. None if there's nothing to draw."""
        pl = self.plane
        cam = vp.cam
        s = cam.scale
        step = 10 ** math.floor(math.log10(max(s * 60, 1e-6)))
        cu, cv = pl.to_local(cam.target)
        cap = 60 * s * 20 * 20                          # at most this far out (a plane seen edge-on goes on forever)
        w, h = float(getattr(cam, "w", 0) or vp.width()), float(getattr(cam, "h", 0) or vp.height())
        n = np.asarray(pl.normal, float)
        us, vs, missed = [cu], [cv], False
        for fx in (0.0, 0.25, 0.5, 0.75, 1.0):
            for fy in (0.0, 0.25, 0.5, 0.75, 1.0):
                o, d = cam.ray(fx * w, fy * h)
                den = float(d @ n)
                t = float((np.asarray(pl.origin, float) - o) @ n) / den if abs(den) > 1e-9 else None
                if t is None or (getattr(cam, "perspective", False) and t <= 0):
                    missed = True                       # above the horizon: the plane runs on out of sight
                    continue
                u, v = pl.to_local(o + t * d)
                us.append(u)
                vs.append(v)
        if missed:
            us += [cu - cap, cu + cap]
            vs += [cv - cap, cv + cap]
        u0, u1 = max(min(us), cu - cap), min(max(us), cu + cap)
        v0, v1 = max(min(vs), cv - cap), min(max(vs), cv + cap)
        while (u1 - u0) / step + (v1 - v0) / step > self.GRID_MAX_LINES:
            step *= 10
        u0, v0 = math.floor(u0 / step) * step, math.floor(v0 / step) * step
        u1, v1 = math.ceil(u1 / step) * step, math.ceil(v1 / step) * step
        uu = np.arange(u0, u1 + step * 0.5, step)
        vv = np.arange(v0, v1 + step * 0.5, step)
        if not len(uu) or not len(vv):
            return None
        a = np.stack([np.stack([uu, np.full_like(uu, v0)], 1), np.stack([uu, np.full_like(uu, v1)], 1)], 1)
        b = np.stack([np.stack([np.full_like(vv, u0), vv], 1), np.stack([np.full_like(vv, u1), vv], 1)], 1)
        return np.concatenate([a, b])

    # What's drawn for a sketch is worked out when something about it changes, then kept: turning, moving and zooming
    # the view only place it anew. The key is everything it's worked out from, so nothing has to say it changed.
    def _state(self):
        sk = self.sk
        lays = self._layers_now()
        lays_key = tuple((l.get("name"), l.get("color"), l.get("linetype"), l.get("width"),
                          l.get("visible"), l.get("locked")) for l in lays) if lays else None
        return repr((sk.points, sk.entities, sk.constraints, sk.status, self.selection, self.hover, U.CURRENT,
                     theme.ERROR, lays_key))

    def _kept(self, name, state, make, *extra):
        key = (state, extra)
        kept = self.__dict__.setdefault("_kept_shapes", {})
        if name not in kept or kept[name][0] != key:
            kept[name] = (key, make(*extra))
        return kept[name][1]

    def _uv_shapes(self):
        """The sketch's curves [((stipple, width, colour), [uv polylines])], its virtual sharps [(u, v)] and its
        points [((size, colour), [uv, ...])], in sketch coordinates; those in a row that look the same are grouped
        together. The GL drawer maps them to the plane; the drawing sheet draws them as they are (plus its offset)."""
        sk = self.sk
        lit, bad = self._hover_refs(), self._bad_refs()  # (lit: a hovered badge's curves and points)
        curves, points = [], []

        def add(look, polys):
            polys = [q for q in polys if len(q)]
            if polys and curves and curves[-1][0] == look:
                curves[-1][1].extend(polys)
            elif polys:
                curves.append((look, polys))
        for eid, e in sk.entities.items():
            if self._layer_hidden(eid):
                continue
            if e["type"] == "spline" and e.get("poles"):      # a control-point curve: show its control polygon
                add(((2, 0x3333), 1.0, tuple(theme.SKETCH_CONSTRUCTION)),
                    [np.array([sk.P(q) for q in e["pts"]] + ([sk.P(e["pts"][0])] if e.get("closed") else []))])
        for eid, e in sk.entities.items():
            if e["type"] == "point" or self._layer_hidden(eid):
                continue
            col = self._color(eid, lit, bad)
            lay = self._entity_layer_entry(eid)
            stipple = (3, 0x0F0F) if e.get("construction") else (LAYER_STIPPLE.get(lay["linetype"]) if lay else None)
            width = 3.0 if col in (theme.SELECT, theme.HOVER) else 2.0
            if lay is not None and col not in (theme.SELECT, theme.HOVER) and float(lay.get("width") or 0) > 0:
                width = -float(lay["width"])           # (mm, resolved to px in draw_gl; construction keeps its dash)
                if e.get("construction"):
                    stipple = (3, 0x0F0F)
            add((stipple, width, tuple(col)), sk.polylines(eid, 96))
            if e["type"] == "text" and (eid == self.hover or eid in self.selection):
                # the text's box, while hovered or selected
                add(((3, 0x0F0F) if e.get("construction") else None, 1.0, tuple(col)), [np.array(sk.text_box(eid))])
        # points (endpoints, centres, sketch points); a hovered badge's show as big as a hovered point (#169)
        virtual = {e["p"] for e in sk.entities.values() if e["type"] == "point" and e.get("virtual")}
        ent_pts = {e["p"] for e in sk.entities.values() if e["type"] == "point"}
        for pid, uv in sk.points.items():
            if pid in virtual or self._point_hidden(pid):
                continue
            look = (9 if pid == self.hover or pid in self.selection or pid in lit else (7 if pid in ent_pts else 5),
                    tuple(self._color(pid, lit, bad)))
            if points and points[-1][0] == look:
                points[-1][1].append(uv)
            else:
                points.append((look, [uv]))
        return curves, [tuple(sk.points[q]) for q in virtual], points

    def _gl_shapes(self):
        """_uv_shapes mapped onto the sketch plane for GL: curves [((stipple, width, colour), world points,
        lengths of the runs)], virtual sharps [(u, v)] and points [((size, colour), world points)]."""
        curves, virtual, points = self._uv_shapes()
        curves = [(look, self.world_many(np.concatenate(q)).astype(np.float32), [len(x) for x in q])
                  for look, q in curves]
        return (curves, virtual,
                [(look, self.world_many(q).astype(np.float32)) for look, q in points])

    def draw_gl(self, vp):
        pl = self.plane
        GL.glDisable(GL.GL_DEPTH_TEST)
        GL.glDisable(GL.GL_LIGHTING)
        # faint sketch plane grid, over all of the plane that's on screen (#108)
        GL.glLineWidth(1)
        GL.glColor4f(0.3, 0.45, 0.7, 0.10)
        grid = self.grid_lines(vp)
        if grid is not None:
            _gl_draw(GL.GL_LINES, self.world_many(grid.reshape(-1, 2)))
        self._draw_images_gl()
        curves, virtual, points = self._kept("gl", self._state(), self._gl_shapes)
        for (stipple, width, colour), pts, counts in curves:
            if stipple:
                GL.glEnable(GL.GL_LINE_STIPPLE)
                GL.glLineStipple(*stipple)
            GL.glLineWidth(width if width >= 0 else max(1.0, -width / max(vp.cam.scale, 1e-12)))   # (a layer's width, mm)
            GL.glColor3f(*colour)
            _gl_draw_strips(pts, counts)
            GL.glDisable(GL.GL_LINE_STIPPLE)
        if virtual:
            GL.glLineWidth(1.2)
            GL.glColor3f(*theme.SKETCH_CONSTRUCTION)
            k = vp.cam.scale * 4
            GL.glBegin(GL.GL_LINES)
            for u, v in virtual:
                for du, dv in ((k, k), (k, -k)):
                    GL.glVertex3f(*pl.to_world(u - du, v - dv))
                    GL.glVertex3f(*pl.to_world(u + du, v + dv))
            GL.glEnd()
        for (size, colour), pts in points:
            GL.glPointSize(size)
            GL.glColor3f(*colour)
            _gl_draw(GL.GL_POINTS, pts)
        self._draw_preview_gl(vp)
        GL.glEnable(GL.GL_DEPTH_TEST)

    def _preview_strips(self):
        """The rubber-band preview of the tool in progress, as uv polylines [(points, closed, dashed)] — drawn by
        the GL view in 3D and by the sheet painter for a sketch on a drawing."""
        cur = self.cursor_uv
        if cur is None:
            return []
        out = []

        def strip(pts, closed=False, dashed=False):
            out.append((np.asarray(pts, float).reshape(-1, 2), closed, dashed))
        t = self.tool
        if t == "line" and self.chain_anchor is not None:
            strip([self.sk.P(self.chain_anchor), cur])
        elif t == "rect" and self.temp:
            a = self.temp[0][0]
            strip([a, (cur[0], a[1]), cur, (a[0], cur[1])], True)
        elif t == "center_rect" and self.temp:
            c = self.temp[0][0]
            h = cur - c
            strip([c - h, (c[0] + h[0], c[1] - h[1]), c + h, (c[0] - h[0], c[1] + h[1])], True)
        elif t == "hexagon" and self.temp:
            c = np.asarray(self.temp[0][0], float)
            r = np.linalg.norm(cur - c)
            ang, _level = _hexagon_angle(cur - c)
            a = ang + np.arange(6) * math.pi / 3
            strip(c + r * np.c_[np.cos(a), np.sin(a)], True)
        elif t in ("polygon", "polygon_out") and self.temp:
            c = np.asarray(self.temp[0][0], float)
            n = self.poly_sides
            size = np.linalg.norm(cur - c)
            inscribed = t == "polygon"
            ang, _level = OPS.polygon_angle(cur - c, n, inscribed)
            R = size if inscribed else size / math.cos(math.pi / n)
            a = ang + np.arange(n) * 2 * math.pi / n
            strip(c + R * np.c_[np.cos(a), np.sin(a)], True)
        elif t == "line_mid" and self.temp:
            m = np.asarray(self.temp[0][0], float)
            strip([2 * m - cur, cur])
        elif t == "rect3" and self.temp:
            p0 = np.asarray(self.temp[0][0], float)
            if len(self.temp) == 1:
                strip([p0, cur])
            else:
                p1 = np.asarray(self.temp[1][0], float)
                side = p1 - p0
                L = max(np.linalg.norm(side), 1e-12)
                nrm = np.array([-side[1], side[0]]) / L
                off = nrm * float((cur - p1) @ nrm)
                strip([p0, p1, p1 + off, p0 + off], True)
        elif t == "circle" and self.temp:
            c = self.temp[0][0]
            r = np.linalg.norm(cur - c)
            a = np.linspace(0, 2 * math.pi, 97)
            strip(c + r * np.c_[np.cos(a), np.sin(a)])
        elif t == "slot" and self.temp:
            a = self.temp[0][0]
            strip([a, cur])
        elif t in ("spline", "spline_cp") and self.temp:
            pts = [q for q, _s, _c in self.temp] + [cur]
            strip(K.spline_sample(pts, False, 48, poles=t == "spline_cp") if len(pts) >= 2 else pts)
            if t == "spline_cp":
                strip(pts, dashed=True)
        elif t == "arc_tan" and self.temp:
            arc = self._tangent_preview(cur)
            strip(arc if arc is not None else [self.temp[0][0], cur])
        elif t == "conic" and self.temp:
            pts = [np.asarray(q, float) for q, _s, _c in self.temp] + [cur]
            if len(pts) == 2:
                strip(pts)
            else:
                a, b, sh = pts
                w = OPS.conic_weight(0.5)
                strip(K.spline_sample([a, sh, b], False, 48, True, [1.0, w, 1.0]))
                strip([a, sh, b], dashed=True)
        elif t == "ellipse_arc" and self.temp:
            c = np.asarray(self.temp[0][0], float)
            if len(self.temp) == 1:
                strip([c, cur])
            else:
                ax = np.asarray(self.temp[1][0], float) - c
                A = max(np.linalg.norm(ax), 1e-12)
                nrm = np.array([-ax[1], ax[0]]) / A
                r = abs(float(((self.temp[2][0] if len(self.temp) > 2 else cur) - c) @ nrm))
                if len(self.temp) < 4:
                    a = np.linspace(0, 2 * math.pi, 97)
                    strip(c + np.outer(np.cos(a), ax) + np.outer(np.sin(a), nrm * r),
                          dashed=len(self.temp) == 3)
                else:
                    t1 = Sketch.ellipse_param(c, ax, r, self.temp[3][0])
                    t2 = Sketch.ellipse_param(c, ax, r, cur)
                    while t2 <= t1 + 1e-9:
                        t2 += 2 * math.pi
                    a = np.linspace(t1, t2, 97)
                    strip(c + np.outer(np.cos(a), ax) + np.outer(np.sin(a), nrm * r))
        elif t == "ellipse" and self.temp:
            c = self.temp[0][0]
            if len(self.temp) == 1:
                strip([c, cur])
            else:
                ax = self.temp[1][0] - c
                A = max(np.linalg.norm(ax), 1e-12)
                nrm = np.array([-ax[1], ax[0]]) / A
                r = abs(float((cur - c) @ nrm))
                a = np.linspace(0, 2 * math.pi, 97)
                strip(c + np.outer(np.cos(a), ax) + np.outer(np.sin(a), nrm * r))
        elif t == "arc3" and self.temp:
            if len(self.temp) == 1:
                strip([self.temp[0][0], cur])
            else:
                p1, p2 = self.temp[0][0], self.temp[1][0]
                ctr = _circumcenter(p1, p2, cur)
                if ctr is not None:
                    if not _ccw_contains(ctr, p1, p2, cur):
                        p1, p2 = p2, p1
                    strip(_arc_pts(ctr, p1, p2))
                else:
                    strip([p1, p2])
        elif t == "arc_center" and self.temp:
            c = self.temp[0][0]
            if len(self.temp) == 1:
                strip([c, cur])
            else:
                p1 = self.temp[1][0]
                r = np.linalg.norm(p1 - c)
                v = cur - c
                p2 = c + v / max(np.linalg.norm(v), 1e-12) * r
                a, b = (p1, p2) if self.arc_sweep >= 0 else (p2, p1)
                strip(_arc_pts(c, a, b))
        return out

    def _draw_preview_gl(self, vp):
        pl = self.plane
        cur = self.cursor_uv
        if cur is None:
            return
        GL.glColor3f(*theme.SKETCH_FREE)
        GL.glLineWidth(1.6)
        for pts, closed, dashed in self._preview_strips():
            stipple = dashed or self.construction
            if stipple:
                GL.glEnable(GL.GL_LINE_STIPPLE)
                GL.glLineStipple(3, 0x0F0F) if self.construction else GL.glLineStipple(2, 0x3333)
            GL.glBegin(GL.GL_LINE_LOOP if closed else GL.GL_LINE_STRIP)
            for u, v in pts:
                GL.glVertex3f(*pl.to_world(u, v))
            GL.glEnd()
            if stipple:
                GL.glDisable(GL.GL_LINE_STIPPLE)
        # yellow dotted alignment guides (horizontal / vertical inference from a hovered point or midpoint)
        if self.infer_hits and (self.tool in DRAW_TOOLS or self.tool == "slot" or self._dragging_point()):
            GL.glColor3f(0.96, 0.78, 0.08)
            GL.glLineWidth(1.4)
            GL.glEnable(GL.GL_LINE_STIPPLE)
            GL.glLineStipple(2, 0x3333)
            for s_uv, _axis in self.infer_hits:
                GL.glBegin(GL.GL_LINES)
                GL.glVertex3f(*pl.to_world(float(s_uv[0]), float(s_uv[1])))
                GL.glVertex3f(*pl.to_world(float(cur[0]), float(cur[1])))
                GL.glEnd()
            GL.glDisable(GL.GL_LINE_STIPPLE)
        # the part edge being snapped to
        mh = getattr(self, "model_hover", None)
        if mh and (self.tool in DRAW_TOOLS or self.tool in ("dimension", "slot") or self._dragging_point()):
            for pid_, ei_, uvs_, _p in getattr(self, "_mgeo", []):
                if (pid_, ei_) == mh[:2]:
                    GL.glLineWidth(3)
                    GL.glColor3f(*theme.HOVER)
                    GL.glBegin(GL.GL_LINE_STRIP)
                    for q in uvs_:
                        GL.glVertex3f(*pl.to_world(float(q[0]), float(q[1])))
                    GL.glEnd()
                    GL.glLineWidth(1)
        # snap marker
        if self.tool in DRAW_TOOLS or self.tool in ("dimension", "slot") or self._dragging_point():
            GL.glPointSize(8)
            GL.glColor3f(*(theme.HOVER if self.snap_info else theme.SKETCH_FREE))
            GL.glBegin(GL.GL_POINTS)
            GL.glVertex3f(*pl.to_world(*cur))
            GL.glEnd()

    def draw_overlay(self, vp, p):
        self._dim_rects = {}
        self._glyph_rects = []
        sk = self.sk
        if self._box is not None:
            boxsel.draw_box(p, self._box)
        self._draw_pattern_ghost(vp, p)
        self._draw_pattern_tag(vp, p)
        f = QFont()
        f.setPixelSize(12)
        f.setBold(True)
        p.setFont(f)
        fm = self.__dict__.setdefault("_dim_fm", QFontMetricsF(f))     # (one: label widths are kept with it)
        # ---- dimensions
        state = self._state()
        shapes = self._kept("dimensions", state, self._all_dimension_shapes)
        if any("type" in d for d in shapes):         # (not placed yet: where it goes depends on the zoom)
            shapes = self._kept("unplaced", state, lambda scale: [
                q for d in shapes for q in (self._dimension_shapes_of(d, scale) if "type" in d else [d])], vp.cam.scale)
        self._paint_dimensions(vp, p, shapes, fm)
        try:
            self._draw_pattern_counts(vp, p, fm)
        except (KeyError, IndexError, ValueError):
            pass
        # ---- the dimension being placed, following the mouse
        if self.tool == "dimension" and self.dim_first is not None and self.cursor_uv is not None \
                and self._editor is None and (self.dim_second is not None or not getattr(self, "_dim_over_item", False)):
            try:
                spec = self._dim_spec(self.dim_first, self.dim_second, self.cursor_uv)
                if spec is not None:
                    pc = {"id": "__preview", "type": spec[0], "refs": spec[1], "value": spec[2],
                          "pos": [float(self.cursor_uv[0]), float(self.cursor_uv[1])]}
                    self._draw_dimension(vp, p, pc, fm)
                    self._dim_rects.pop("__preview", None)
            except (KeyError, IndexError, ValueError, TypeError):
                pass
        # ---- constraint glyphs
        if self.show_constraints:
            f2 = QFont()
            f2.setPixelSize(11)
            f2.setBold(True)
            p.setFont(f2)
            shown = self._badge_point()                  # the point whose own badges show (#168)
            badges, self._shown_badges = self._kept("badges", state, self._badges, shown)
            screen = self.scr_many(vp, [b[0] for b in badges]).tolist() if badges else []
            for (_uv, k, cid, look, sel, bad, tip), (x, y) in zip(badges, screen):
                r = QRectF(x + 8 + 17 * k, y + 6, 16, 16)
                self._draw_small(p, r, ("badge", look, sel, bad), self._paint_badge, look, sel, bad)
                self._glyph_rects.append((r, cid))
                if tip:
                    f_tip = QFont(f2)
                    f_tip.setBold(False)
                    p.setFont(f_tip)
                    tw = QFontMetricsF(f_tip).horizontalAdvance(tip) + 10
                    tr_ = QRectF(r.right() + 4, r.top(), tw, 16)
                    p.setPen(QPen(QColor("#9aa4b1"), 1))
                    p.setBrush(QColor(255, 255, 255, 235))
                    p.drawRoundedRect(tr_, 3, 3)
                    p.setPen(QColor("#374151"))
                    p.drawText(tr_, Qt.AlignCenter, tip)
                    p.setFont(f2)
            # the point with its own badges, and those badges: the mouse can cross from one to the other (#168)
            # (worked out after they're drawn: drawing them asks the last one)
            self._badge_zone = None
            pt_scr = self._anchor_screen(vp, shown) if shown is not None else None
            rs = [r for r, cid in self._glyph_rects if cid in self._shown_badges]
            if pt_scr is not None and rs:
                zone = QRectF(pt_scr[0] - 8, pt_scr[1] - 8, 16, 16)
                for r in rs:
                    zone = zone.united(r)
                self._badge_zone = zone.adjusted(-4, -4, 4, 4)
        # ---- live length readout while drawing
        if self.cursor_uv is not None:
            txt = None
            if self.tool == "line" and self.chain_anchor is not None:
                txt = U.num(np.linalg.norm(self.cursor_uv - self.sk.P(self.chain_anchor)))
            elif self.tool in ("circle",) and self.temp:
                txt = "Ø" + U.num(2 * np.linalg.norm(self.cursor_uv - self.temp[0][0]))
            elif self.tool == "hexagon" and self.temp:
                txt = U.num(math.sqrt(3) * np.linalg.norm(self.cursor_uv - self.temp[0][0])) + " A/F"
            elif self.tool in ("polygon", "polygon_out") and self.temp:
                size = 2 * np.linalg.norm(self.cursor_uv - self.temp[0][0])
                txt = f"{self.poly_sides} sides · " + (("Ø" + U.num(size)) if self.tool == "polygon"
                                                         else U.num(size) + " A/F")
            elif self.tool == "line_mid" and self.temp:
                txt = U.num(2 * np.linalg.norm(self.cursor_uv - self.temp[0][0]))
            elif self.tool == "rect3" and len(self.temp) == 1:
                txt = U.num(np.linalg.norm(self.cursor_uv - self.temp[0][0]))
            elif self.tool in ("rect", "center_rect") and self.temp:
                d = np.abs(self.cursor_uv - self.temp[0][0]) * (2 if self.tool == "center_rect" else 1)
                txt = f"{U.num(d[0])} × {U.num(d[1])}"
            if txt:
                s = self.scr(vp, self.cursor_uv)
                f3 = QFont()
                f3.setPixelSize(11)
                p.setFont(f3)
                p.setPen(QColor(theme.TEXT_MUTED))
                p.drawText(QPointF(s[0] + 14, s[1] - 10), txt)

    def _anchor_uv(self, ref):
        """Where a curve's or point's badges go, on the sketch plane (None: neither)."""
        sk = self.sk
        if ref in sk.entities:
            e = sk.entities[ref]
            if e["type"] == "line":
                return (sk.P(e["p1"]) + sk.P(e["p2"])) / 2
            if e["type"] == "circle":
                return sk.P(e["c"]) + np.array([e["r"] * 0.707, e["r"] * 0.707])
            if e["type"] == "arc":
                a1, a2 = sk.arc_angles(ref)
                am = (a1 + a2) / 2
                return sk.P(e["c"]) + sk.radius(ref) * np.array([math.cos(am), math.sin(am)])
            return sk.P(e["p"])
        return sk.P(ref) if ref in sk.points else None

    def _anchor_screen(self, vp, ref):
        uv = self._anchor_uv(ref)
        return None if uv is None else self.scr(vp, uv)

    def _badges(self, shown):
        """The constraint badges to show: [(anchor uv, place in the row there, constraint id, look, lit, failing,
        text beside it)], and which of them are there because of the point `shown`."""
        sk = self.sk
        out, slots, linked, own, extra = [], {}, set(), set(), []
        if shown is not None and len(sk.curves_at(shown)) >= 2:
            extra.append({"id": JOIN + shown, "type": "coincident", "refs": [shown]})   # the join itself
            own.add(JOIN + shown)
        failing = sk.status.get("bad", ())
        for c in list(sk.constraints) + extra:
            t = c["type"]
            if t in ("coincident", "point_on"):
                # hidden as a rule (there'd be one at every corner): shown for the point under the mouse, or
                # while picked, so one can be taken away on its own
                if not (shown in c["refs"] or c["id"] in self.selection or c["id"] == self.hover):
                    continue
                own.add(c["id"])
                if shown is not None and c["id"] != JOIN + shown:
                    c = dict(c, refs=[shown])          # (its badge at that point)
            elif t in DIMENSIONS or t in ("normal_at", "pattern", "cpattern"):
                continue
            at = c["refs"][:2]
            key = self._link_key(c)
            if key is not None:                      # #161: one badge per projected / intersected curve
                if key in linked:
                    continue
                linked.add(key)
                ent = self._link_entity(c)
                at = [ent] if ent is not None else at
            look = LINKS.glyph_kind(c)               # #123: projected / intersected, not fixed
            for ref in at:
                uv = self._anchor_uv(ref)
                if uv is None:
                    continue
                k = slots.get(ref, 0)
                slots[ref] = k + 1
                out.append((uv, k, c["id"], look, c["id"] in self.selection or c["id"] == self.hover,
                            c["id"] in failing, self._link_text(c) if c["id"] == self.hover and look != t else ""))
        return out, own

    def _paint_badge(self, p, r, look, sel, bad):
        p.setPen(QPen(QColor(theme.ERROR if bad else ("#d98a1e" if sel else "#9aa4b1")), 1))
        p.setBrush(QColor("#fff4dc" if sel else "white"))
        p.drawRoundedRect(r, 3, 3)
        # the constraint's icon (#160: yours from the icons folder, else the same drawing as its tool)
        pm = constraint_badge(look, 14)
        if pm is not None and not bad:
            p.drawPixmap(QRectF(r.x() + 1, r.y() + 1, 14, 14).toRect(), pm)
        else:
            p.setPen(QColor(theme.ERROR if bad else "#374151"))
            p.drawText(r, Qt.AlignCenter, CONSTRAINT_GLYPHS.get(look, "?"))

    _small = {}                # little pictures of the labels and badges, by what's in them

    def _draw_small(self, p, r, key, paint, *args):
        """Draw paint(painter, box, *args) in the box r by way of a kept picture, placed on whole pixels: a sketch has dozens
        of these, and copying one is much quicker than drawing its frame and text again."""
        dev = p.device() if isinstance(p, QPainter) else None
        if not isinstance(dev, QImage):                    # (printing, a stand-in: as it is)
            paint(p, r, *args)
            return
        dpr = dev.devicePixelRatio()
        w = math.ceil(r.width())
        key = (key, w, dpr)
        im = self._small.get(key)
        if im is None:
            if len(self._small) > 2000:
                self._small.clear()
            im = QImage(math.ceil((w + 3) * dpr), math.ceil((r.height() + 3) * dpr), QImage.Format_ARGB32_Premultiplied)
            im.setDevicePixelRatio(dpr)
            im.fill(Qt.transparent)
            q = QPainter(im)
            q.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
            q.setFont(p.font())
            paint(q, QRectF(1.5, 1.5, w, r.height()), *args)
            q.end()
            self._small[key] = im
        x, y = r.center().x() - w / 2 - 1.5, r.y() - 1.5
        p.drawImage(QPointF(round(x * dpr) / dpr, round(y * dpr) / dpr), im)

    @staticmethod
    def _dim_label_at(A, B, pos):
        """Where a distance's number goes: the middle of its dimension line (like Onshape), unless it was
        placed off past one end — then out there, in line with the dimension."""
        (ax, ay), (bx, by) = A, B
        mid = ((ax + bx) / 2, (ay + by) / 2)
        L = math.hypot(bx - ax, by - ay)
        if pos is None or L < 1e-12:
            return mid
        ux, uy = (bx - ax) / L, (by - ay) / L
        t = (pos[0] - ax) * ux + (pos[1] - ay) * uy
        return mid if 0 <= t <= L else (ax + ux * t, ay + uy * t)

    def _draw_dimension(self, vp, p, c, fm):
        self._paint_dimensions(vp, p, [self._dimension_shapes(c, vp.cam.scale)], fm)

    def _all_dimension_shapes(self):
        """_dimension_shapes of every dimension that can be drawn; for one that needs the zoom, its constraint."""
        out = []
        for c in self.sk.constraints:
            if c["type"] in DIMENSIONS:
                if not c.get("pos") and c["type"] not in ("radius", "diameter"):
                    out.append(c)
                else:
                    out.extend(self._dimension_shapes_of(c, None))
        return out

    def _dimension_shapes_of(self, c, scale):
        try:
            return [self._dimension_shapes(c, scale)]
        except (KeyError, IndexError, ValueError):
            return []

    def _paint_dimensions(self, vp, p, shapes, fm):
        """Draw what _dimension_shapes gave, for the view as it is now."""
        uvs = [uv for d in shapes for uv in d["uv"]]
        if not uvs:
            return
        screen = self.scr_many(vp, uvs).tolist()
        first = 0
        for d in shapes:
            at = screen[first:first + len(d["uv"])]
            first += len(d["uv"])
            col = d["col"]
            lines, arrows = {}, []
            for kind, style, ends in d["draw"]:
                if kind == "arrow":
                    (x, y), (fx, fy) = at[ends[0]], at[ends[1]]
                    dx, dy = x - fx, y - fy
                    n = math.hypot(dx, dy)
                    if n >= 1e-6:
                        dx, dy = dx / n, dy / n
                        bx, by = x - dx * 8, y - dy * 8
                        arrows.append((style, QPolygonF([QPointF(x, y), QPointF(bx - dy * 3, by + dx * 3),
                                                         QPointF(bx + dy * 3, by - dx * 3)])))
                elif kind == "line":
                    lines.setdefault(id(style), (style, []))[1].append(QLineF(*at[ends[0]], *at[ends[1]]))
                else:
                    p.setPen(style)
                    p.drawPolyline(QPolygonF([QPointF(*at[i]) for i in ends]))
            for style, ls in lines.values():
                p.setPen(style)
                p.drawLines(ls)
            if arrows:
                p.setPen(arrows[0][0])
                p.setBrush(col)
                for _pen, shape in arrows:
                    p.drawPolygon(shape)
                p.setBrush(Qt.NoBrush)
            if d["label"] is None:
                continue
            x, y = at[d["label"]]
            text = d["text"]
            if d.get("fm") is not fm:
                d["fm"], d["width"] = fm, fm.horizontalAdvance(text) + 10
            w = d["width"]
            r = QRectF(x - w / 2, y - 10, w, 20)
            self._draw_small(p, r, ("label", text, col.rgba()), self._paint_label, col, text)
            self._dim_rects[d["id"]] = r

    @staticmethod
    def _paint_label(p, r, col, text):
        p.setPen(QPen(col, 1))
        p.setBrush(QColor(255, 255, 255, 235))
        p.drawRoundedRect(r, 3, 3)
        p.setPen(col)
        p.drawText(r, Qt.AlignCenter, text)
        p.setBrush(Qt.NoBrush)

    def _dimension_shapes(self, c, scale):
        """What a dimension is drawn with, in the sketch plane, so that it can be kept while the view moves: "uv" its
        points, "draw" the lines, arrows and arcs between them (by their numbers), "label" where its text goes.
        scale: mm to a pixel, for one that hasn't been placed (its distance from what it measures)."""
        sk = self.sk
        t = c["type"]
        R = c["refs"]
        sel = c["id"] in self.selection or c["id"] == self.hover
        bad = c["id"] in sk.status.get("bad", ())
        col = QColor(theme.ERROR if bad else ("#d98a1e" if sel else ("#8a94a3" if c.get("driven") else "#1f2937")))
        pen = QPen(col, 1)                       # (a driven dimension in grey: it only shows the size, #131)
        faint = QPen(QColor(col.red(), col.green(), col.blue(), 150), 1)
        dashed = QPen(col, 1, Qt.DashLine)
        uv, draw = [], []

        def at(q):
            uv.append((float(q[0]), float(q[1])))
            return len(uv) - 1

        def line(style, a, b):
            draw.append(("line", style, (at(a), at(b))))

        def arrow(tip, frm):
            draw.append(("arrow", pen, (at(tip), at(frm))))
        val = c["value"]
        if t == "angle":
            text = fmt(val) + "°"
        elif t == "diameter":
            text = "Ø" + U.num(val)
        elif t == "radius":
            text = "R" + U.num(val)
        else:
            text = U.num(val)
        if c.get("expr"):
            text = f"{c['expr']} ({text})"
        pos = np.array(c["pos"]) if c.get("pos") else None
        label = None
        if t in ("distance", "hdistance", "vdistance"):
            refs = list(R)
            if len(refs) == 1:
                e = sk.entities[refs[0]]
                refs = [e["p1"], e["p2"]]
            a_id, b_id = refs
            if b_id in sk.entities and sk.entities[b_id]["type"] == "line":
                # point to line
                P = sk.P(self._as_point(a_id))
                e = sk.entities[b_id]
                A, B = sk.P(e["p1"]), sk.P(e["p2"])
                d = B - A
                F = A + ((P - A) @ d) / max(d @ d, 1e-12) * d
                # the dimension line runs from the point square to the line, slid sideways to where it was placed
                du = d / max(np.linalg.norm(d), 1e-12)
                off = float((pos - P) @ du) if pos is not None else 0.0
                P2, F2 = P + du * off, F + du * off
                # extension of the reference line out to the dimension, and from the point if it was slid
                near = min([A, B], key=lambda q: np.linalg.norm(q - F2))
                if not (min(A @ du, B @ du) - 1e-9 <= F2 @ du <= max(A @ du, B @ du) + 1e-9):
                    line(dashed, near, F2)
                if abs(off) > 1e-9:
                    line(faint, P, P2)
                line(pen, P2, F2)
                arrow(P2, F2)
                arrow(F2, P2)
                label = self._dim_label_at(P2, F2, pos)
            else:
                def ptof(i):
                    if i in sk.entities:
                        e = sk.entities[i]
                        return sk.P(e.get("c", e.get("p")))
                    return sk.P(i)
                A, B = ptof(a_id), ptof(b_id)
                d = B - A
                nrm = np.array([-d[1], d[0]]) / max(np.linalg.norm(d), 1e-12)
                if pos is None:
                    pos = (A + B) / 2 + nrm * max(np.linalg.norm(d) * 0.15, scale * 20)
                if t == "hdistance":
                    A2, B2 = np.array([A[0], pos[1]]), np.array([B[0], pos[1]])
                elif t == "vdistance":
                    A2, B2 = np.array([pos[0], A[1]]), np.array([pos[0], B[1]])
                else:
                    off = (pos - A) @ nrm
                    A2, B2 = A + nrm * off, B + nrm * off
                line(faint, A, A2)
                line(faint, B, B2)
                line(pen, A2, B2)
                arrow(A2, B2)
                arrow(B2, A2)
                label = self._dim_label_at(A2, B2, pos)
        elif t in ("radius", "diameter"):
            e = sk.entities[R[0]]
            C = sk.P(e["c"])
            r = sk.radius(R[0])
            if pos is None:
                pos = C + np.array([r * 0.9, r * 0.9])
            v = pos - C
            n = np.linalg.norm(v)
            u = v / n if n > 1e-12 else np.array([1.0, 0])
            edge = C + u * r
            start = C - u * r if t == "diameter" else C
            line(pen, start, edge)
            if n > r:
                line(pen, edge, pos)
            arrow(edge, C)
            if t == "diameter":
                arrow(start, C)
            label = pos
        elif t == "angle":
            l1, l2 = sk.entities[R[0]], sk.entities[R[1]]
            m1 = (sk.P(l1["p1"]) + sk.P(l1["p2"])) / 2
            m2 = (sk.P(l2["p1"]) + sk.P(l2["p2"])) / 2
            X = sk.angle_vertex(R[0], R[1])
            if X is None:                                # (parallel now: no corner to draw an arc in)
                if pos is None:
                    pos = (m1 + m2) / 2
                line(dashed, m1, pos)
                line(dashed, m2, pos)
                label = pos
            else:
                # #138: an arc across the corner it measures, from one line to the other, as Onshape
                s1, s2 = (c.get("sides") or [1, 1])[:2]
                u1 = s1 * (sk.P(l1["p2"]) - sk.P(l1["p1"]))
                u2 = s2 * (sk.P(l2["p2"]) - sk.P(l2["p1"]))
                u1, u2 = u1 / max(np.linalg.norm(u1), 1e-12), u2 / max(np.linalg.norm(u2), 1e-12)
                if pos is None:
                    mid = u1 + u2
                    mid = mid / np.linalg.norm(mid) if np.linalg.norm(mid) > 1e-9 else np.array([-u1[1], u1[0]])
                    pos = X + mid * max(scale * 40, 1e-6)
                rad = max(float(np.linalg.norm(np.asarray(pos, float) - X)), 1e-9)
                a1, a2 = math.atan2(u1[1], u1[0]), math.atan2(u2[1], u2[0])
                sweep = (a2 - a1 + math.pi) % (2 * math.pi) - math.pi
                arc = [X + rad * np.array([math.cos(a1 + sweep * k / 40), math.sin(a1 + sweep * k / 40)])
                       for k in range(41)]
                for ln, u in ((l1, u1), (l2, u2)):     # out from the line to the arc, if it ends short of it
                    A, B = sk.P(ln["p1"]), sk.P(ln["p2"])
                    ta, tb = float((A - X) @ u), float((B - X) @ u)
                    if not (min(ta, tb) - 1e-9 <= rad <= max(ta, tb) + 1e-9):
                        line(faint, A if abs(ta - rad) < abs(tb - rad) else B, X + u * rad)
                draw.append(("arc", pen, [at(q) for q in arc]))
                arrow(arc[0], arc[2])
                arrow(arc[-1], arc[-3])
                label = pos
        return {"id": c["id"], "col": col, "uv": uv, "draw": draw, "text": text,
                "label": None if label is None else at(label)}


# ---------------------------------------------------------------------- geometry helpers

def _inside_poly(poly, pt):
    """Is the 2D point inside the polygon (screen or sketch coordinates)?"""
    x, y = pt
    inside = False
    n = len(poly)
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def _cross2(a, b):
    return float(a[0] * b[1] - a[1] * b[0])


def _pt_line_dist(p, a, b):
    d = b - a
    n = np.linalg.norm(d)
    if n < 1e-12:
        return float(np.linalg.norm(p - a))
    return float(abs(d[0] * (p - a)[1] - d[1] * (p - a)[0]) / n)


def _circumcenter(a, b, c):
    a, b, c = map(np.asarray, (a, b, c))
    d = 2 * (a[0] * (b[1] - c[1]) + b[0] * (c[1] - a[1]) + c[0] * (a[1] - b[1]))
    if abs(d) < 1e-12:
        return None
    ux = ((a @ a) * (b[1] - c[1]) + (b @ b) * (c[1] - a[1]) + (c @ c) * (a[1] - b[1])) / d
    uy = ((a @ a) * (c[0] - b[0]) + (b @ b) * (a[0] - c[0]) + (c @ c) * (b[0] - a[0])) / d
    return np.array([ux, uy])


def _ang(c, p):
    return math.atan2(p[1] - c[1], p[0] - c[0])


_TAU = 2 * math.pi


def _seg_circle(a, b, C, r):
    """Where segment a -> b crosses the circle (C, r)."""
    d = b - a
    if d @ d < 1e-24:
        return []
    return [p for p in OPS._intersections(("line", a, d), ("circle", C, r))
            if -1e-9 <= ((p - a) @ d) / (d @ d) <= 1 + 1e-9]


def _round_cuts(sk, eid, C, r):
    """Angles in [0, 2pi), sorted, where other curves cross the full circle (C, r) of circle / arc eid."""
    angs = []
    for oid, o in sk.entities.items():
        if oid == eid or o["type"] in ("point", "image", "text"):
            continue
        t = o["type"]
        if t == "line":
            pts = _seg_circle(sk.P(o["p1"]), sk.P(o["p2"]), C, r)
        elif t in ("circle", "arc"):
            c2 = sk.P(o["c"])
            pts = OPS._intersections(("circle", C, r), ("circle", c2, sk.radius(oid)))
            if t == "arc":
                pts = [p for p in pts if _ccw_contains(c2, sk.P(o["p1"]), sk.P(o["p2"]), p)
                       or np.linalg.norm(p - sk.P(o["p1"])) < 1e-9 or np.linalg.norm(p - sk.P(o["p2"])) < 1e-9]
        else:                                           # splines, ellipses …: their drawn polyline
            poly = sk.polyline(oid, 96)
            pts = [p for i in range(len(poly) - 1) for p in _seg_circle(poly[i], poly[i + 1], C, r)]
        for p in pts:
            if abs(float(np.linalg.norm(p - C)) - r) < 1e-6:
                angs.append(math.atan2(p[1] - C[1], p[0] - C[0]) % _TAU)
    angs.sort()
    out = []
    for a in angs:
        if not out or a - out[-1] > 1e-7:
            out.append(a)
    if len(out) > 1 and out[0] + _TAU - out[-1] < 1e-7:     # the same angle as 0 and as 2pi
        out.pop()
    return out


def _ccw_contains(c, p1, p2, p3):
    """Does the CCW arc from p1 to p2 around c pass through p3?"""
    a1 = _ang(c, p1)
    a2 = (_ang(c, p2) - a1) % (2 * math.pi)
    a3 = (_ang(c, p3) - a1) % (2 * math.pi)
    return a3 < a2


def _arc_pts(c, p1, p2, n=64):
    r = np.linalg.norm(np.asarray(p1) - c)
    a1 = _ang(c, p1)
    a2 = _ang(c, p2)
    while a2 <= a1:
        a2 += 2 * math.pi
    a = np.linspace(a1, a2, n)
    return c + r * np.c_[np.cos(a), np.sin(a)]


def _intersections_with_line(sk, oid, a, b):
    """Parameters t in [0,1] along segment a->b where entity oid crosses it."""
    o = sk.entities[oid]
    d = b - a
    out = []
    if o["type"] == "line":
        c, e = sk.P(o["p1"]), sk.P(o["p2"])
        f = e - c
        den = d[0] * f[1] - d[1] * f[0]
        if abs(den) < 1e-12:
            return out
        w = c - a
        t = (w[0] * f[1] - w[1] * f[0]) / den
        s = (w[0] * d[1] - w[1] * d[0]) / den
        if -1e-9 <= s <= 1 + 1e-9:
            out.append(t)
    elif o["type"] in ("circle", "arc"):
        c = sk.P(o["c"])
        r = sk.radius(oid)
        f = a - c
        A = d @ d
        B = 2 * f @ d
        C = f @ f - r * r
        disc = B * B - 4 * A * C
        if disc < 0 or A < 1e-12:
            return out
        for sgn in (-1, 1):
            t = (-B + sgn * math.sqrt(disc)) / (2 * A)
            pt = a + t * d
            if o["type"] == "arc":
                a1, a2 = sk.arc_angles(oid)
                ang = math.atan2(pt[1] - c[1], pt[0] - c[0])
                while ang < a1:
                    ang += 2 * math.pi
                if ang > a2:
                    continue
            out.append(t)
    return out
