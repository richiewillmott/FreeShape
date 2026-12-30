"""OpenGL 3D viewport: rendering, picking, navigation, view cube."""
from __future__ import annotations

import math
import time
from dataclasses import dataclass
from types import SimpleNamespace

import numpy as np
from OpenGL import GL
from PySide6.QtCore import Qt, Signal, QTimer, QPointF, QRectF, QPoint
from PySide6.QtGui import QImage, QPainter, QColor, QFont, QPen, QPolygonF, QSurfaceFormat, QCursor
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import QLabel

from .. import kernel as K
from . import theme
from . import boxsel
from . import navstyles
from .camera import Camera, STANDARD_VIEWS, basis

PLANE_HALF = 75.0          # the default planes are 150 x 150 mm


def plane_rect(size) -> tuple:
    """(u0, u1, v0, v1) a plane is drawn over: from a half-size (a square about its origin) or a rectangle."""
    if isinstance(size, (tuple, list)) and len(size) == 4:
        return tuple(float(x) for x in size)
    h = float(size)
    return (-h, h, -h, h)


def plane_corners(size):
    """The four corners (u, v) of a plane's rectangle, anticlockwise from (u0, v0)."""
    u0, u1, v0, v1 = plane_rect(size)
    return [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]


@dataclass(frozen=True)
class Pick:
    kind: str           # face | edge | vertex | region | plane | sketch_line | part | sketch_point
    key: tuple          # identifying tuple, e.g. (part_id, face_index)

    def label(self):
        names = {"face": "Face", "edge": "Edge", "vertex": "Vertex", "region": "Sketch region", "plane": "Plane",
                 "axis": "Axis", "sketch_line": "Sketch line", "part": "Part", "sketch_point": "Sketch point"}
        return names.get(self.kind, self.kind)


def _ray_tris(o, d, V, T):
    """Möller–Trumbore for many triangles. Returns (t, tri_index) of the nearest hit or (inf, -1)."""
    if len(T) == 0:
        return np.inf, -1
    v0 = V[T[:, 0]].astype(np.float64)
    e1 = V[T[:, 1]] - v0
    e2 = V[T[:, 2]] - v0
    p = np.cross(d, e2)
    det = np.einsum("ij,ij->i", e1, p)
    ok = np.abs(det) > 1e-12
    inv = np.zeros_like(det)
    inv[ok] = 1.0 / det[ok]
    s = o - v0
    u = np.einsum("ij,ij->i", s, p) * inv
    q = np.cross(s, e1)
    v = (q @ d) * inv
    t = np.einsum("ij,ij->i", e2, q) * inv
    hit = ok & (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (t > 0)
    if not hit.any():
        return np.inf, -1
    idx = np.where(hit)[0]
    k = idx[np.argmin(t[idx])]
    return float(t[k]), int(k)


def _ray_tris_all(o, d, V, T):
    """Every triangle the ray passes through: (t, tri_index) arrays, nearest first."""
    if len(T) == 0:
        return np.zeros(0), np.zeros(0, int)
    v0 = V[T[:, 0]].astype(np.float64)
    e1 = V[T[:, 1]] - v0
    e2 = V[T[:, 2]] - v0
    p = np.cross(d, e2)
    det = np.einsum("ij,ij->i", e1, p)
    ok = np.abs(det) > 1e-12
    inv = np.zeros_like(det)
    inv[ok] = 1.0 / det[ok]
    s = o - v0
    u = np.einsum("ij,ij->i", s, p) * inv
    q = np.cross(s, e1)
    v = (q @ d) * inv
    t = np.einsum("ij,ij->i", e2, q) * inv
    hit = ok & (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (t > 0)
    idx = np.where(hit)[0]
    order = np.argsort(t[idx])
    return t[idx][order], idx[order]


def _ray_tris_kept(o, d, V, T, kept):
    """Nearest ray hit whose point survives the section cut."""
    if len(T) == 0:
        return np.inf, -1
    v0 = V[T[:, 0]].astype(np.float64)
    e1 = V[T[:, 1]] - v0
    e2 = V[T[:, 2]] - v0
    p = np.cross(d, e2)
    det = np.einsum("ij,ij->i", e1, p)
    ok = np.abs(det) > 1e-12
    inv = np.zeros_like(det)
    inv[ok] = 1.0 / det[ok]
    s = o - v0
    u = np.einsum("ij,ij->i", s, p) * inv
    q = np.cross(s, e1)
    v = (q @ d) * inv
    t = np.einsum("ij,ij->i", e2, q) * inv
    hit = ok & (u >= -1e-9) & (v >= -1e-9) & (u + v <= 1 + 1e-9) & (t > 0)
    idx = np.where(hit)[0]
    if not len(idx):
        return np.inf, -1
    pts = o + np.outer(t[idx], d)
    good = idx[kept(pts)]
    if not len(good):
        return np.inf, -1
    k = good[np.argmin(t[good])]
    return float(t[k]), int(k)


def _seg_dist(px, py, A, B):
    """Distance from a screen point to many screen segments (n,2). Returns (dist, param)."""
    ab = B - A
    L2 = np.einsum("ij,ij->i", ab, ab)
    L2[L2 == 0] = 1e-12
    t = np.clip(((px - A[:, 0]) * ab[:, 0] + (py - A[:, 1]) * ab[:, 1]) / L2, 0, 1)
    cx = A[:, 0] + t * ab[:, 0]
    cy = A[:, 1] + t * ab[:, 1]
    return np.hypot(cx - px, cy - py), t


BOUNDARY_COLOR = (0.93, 0.42, 0.08)      # Highlight boundary edges: the open edges of surfaces
HIDDEN_EDGE_COLOR = (0.55, 0.58, 0.63)   # Hidden edges visible: dashed, lighter


def _opaque_image(rgb):
    h, w = rgb.shape[:2]
    buf = np.ascontiguousarray(rgb)
    return QImage(buf.tobytes(), w, h, 3 * w, QImage.Format_RGB888).copy()


def transparent_image(on_black, on_white):
    """The picture with a see-through background, from the same picture drawn on black and on white."""
    h, w = on_black.shape[:2]
    out = np.empty((h, w, 4), np.uint8)
    for y in range(0, h, 256):                           # (a strip at a time: big pictures take a lot of memory)
        b = on_black[y:y + 256].astype(np.float32)
        a = 255.0 - (on_white[y:y + 256].astype(np.float32) - b).mean(axis=2)
        a = np.clip(a, 0.0, 255.0)
        out[y:y + 256, :, :3] = np.clip(b * (255.0 / np.maximum(a, 1.0))[..., None] + 0.5, 0, 255)
        out[y:y + 256, :, 3] = a + 0.5
    out[out[..., 3] == 0] = 0
    return QImage(out.tobytes(), w, h, 4 * w, QImage.Format_RGBA8888).copy()


class Viewport(QOpenGLWidget):
    selectionChanged = Signal()
    hoverChanged = Signal(object)
    contextRequested = Signal(object, QPoint)       # Pick or None, global pos
    doubleClicked = Signal(object)
    pickFilterRejected = Signal(str)

    def __init__(self, parent=None):
        fmt = QSurfaceFormat()
        fmt.setSamples(4)
        fmt.setDepthBufferSize(24)
        super().__init__(parent)
        self.setFormat(fmt)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.cam = Camera()
        self.parts = []          # list of (pid, mesh, color)
        self.part_shapes = {}    # pid -> shape
        self.planes = []         # list of (key_tuple, Plane, label, half size or (u0, u1, v0, v1))
        self.axes = []           # list of (key_tuple, point_a, point_b, label): datum axis segments
        # resizing a selected plane by its corner handles, like Onshape: on_plane_resized(key, rect) is called
        # when a corner is let go; can_resize_planes() says whether that's allowed now
        self.on_plane_resized = None
        self._cycle = None              # Tab cycling: {"xy", "items", "i"}
        self.hover_xray = False         # the hover came from Tab / Select other…: draw it through the model
        self.can_resize_planes = lambda: True
        self._plane_drag = None
        self._plane_handle_hover = None
        self.sketches = []       # list of (fid, SketchResult, region_meshes)
        self.hidden_sketch_regions = False
        self.preview_tool = None  # mesh of a translucent tool body
        self.overlays = []        # [((field_key, index), ("mesh", Mesh) | ("poly", ndarray))] dialog selections
        #                           also ("point", (xyz, pixels, rgb or None)): a dot of a fixed size on screen, as
        #                           a sketch point. A key of None: drawn, but not under the mouse (no hover, no click)
        # the pick whose row in a dialog's selection box is under the mouse: [("mesh", Mesh) | ("poly", ndarray) |
        # ("point", (xyz, pixels, None))], a point being a dot of a fixed size on screen, as a sketch point. Drawn
        # over everything, so it is plain what the row's × would take out
        self.overlay_focus = []
        # lines a dialog draws to show something that isn't (yet) geometry — a fillet too big to make, in purple,
        # its edges in red, as Onshape does: [(polyline, (r, g, b), width)]. Not picked.
        self.outlines = []
        self.face_colors = {}     # part id -> {face index: (r, g, b)}
        # simulation results: {"verts", "normals" (n, 3) float32, "tris" (m, 3) uint32, "colors" (n, 3) float32,
        # "edges" (k, 2, 3) float32 segments} drawn shaded with a colour per vertex
        self.sim_view = None
        # a panel's own colour for the picks in one of its boxes: {box key: (r, g, b)} (else the selection colour)
        self.overlay_colors = {}
        self.overlay_item_colors = {}   # {(field_key, index): rgb} one pick's own colour ("Colour each pick", #112)
        self.section = None       # K.Plane when the section view is on (material on the -normal side is kept)
        self._section_cache_key = None
        self._section_meshes = {}
        self.measure_line = None  # (p1, p2) world points of a measured distance
        # drag arrows: dicts {origin, dir, value, on_drag(value), on_done(), on_click(), drag} — like Onshape's
        # manipulators: drag to stretch (unless drag is False), click to flip
        self.manipulators = []
        self._manip_drag = None
        self._manip_hover = None
        self.selection: list[Pick] = []
        self.hover: Pick | None = None
        self.select_filter: set | None = None     # None = default selectable kinds
        self.user_filter: set | None = None       # kinds the user left switched on in the selection dropdown
        self._box_start = None                    # left-drag rubber-band selection: press point
        self._box = None                          # (x0, y0, x1, y1) while the box is being dragged
        self.sketcher = None                        # active sketch controller
        self.pick_handler = None                    # callable(Pick) while a feature dialog is open
        # how many things are selected, shown beside the mouse pointer like Onshape (a small widget that follows
        # the pointer, so moving the mouse doesn't redraw the 3D view)
        self.count_badge = QLabel(self)
        self.count_badge.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.count_badge.setStyleSheet("background: #e8891c; color: white; font-weight: 700; font-size: 12px; "
                                       "border-radius: 8px; padding: 1px 6px;")
        self.count_badge.hide()
        self._cursor_xy = None
        self.selectionChanged.connect(self._update_count_badge)
        self._mesh_cache = {}
        self._placed_cache = {}
        self.progress_cb = None   # callable(i, n, text) while a long import fills the scene
        self.feature_hl = None    # {"faces": {pid: {i}}, "edges": {pid: {i}}, "polys": [pts]} from the feature list
        # what the features selected in the list made, drawn exactly as selected faces are (as Onshape does):
        # {"faces": {pid: {i}}, "polys": [pts]} or None. (feature_hl is then just the hovered feature.)
        self.feature_sel = None
        self._batch = None
        self._batch_version = 0
        self._gpu_version = -1
        self._vbos = {}
        self._use_vbo = True
        self._prog = None         # shiny shader (False if unavailable)
        self.shiny = True
        self._part_boxes = {}     # pid -> (lo, hi) of its mesh, to skip far-away parts when picking
        self._part_segs = {}      # pid -> (A, B, edge index) segment arrays for edge picking
        self.triads = []          # mate connectors: dicts {o, x, y, z, color, size_px}
        self.ghosts = []          # translucent highlight meshes: [(Mesh, (r, g, b, a))]
        self.drag_handler = None  # assemblies: object with press(x, y, e) -> bool, move(x, y, e), release(x, y, e)
        self._part_drag = False
        self.orbit_mode = "cursor"     # what right-drag rotates about: cursor | centre | origin
        self.turntable = False         # View > Keep Z up: rotate about world Z, no rolling over
        self.nav_style = navstyles.DEFAULT   # mouse style (View > Mouse style)
        self.zoom_speed = 1.0                # View > Zoom speed
        self._nav = None                     # what the current drag does: orbit / pan / zoom / None
        self._thumb = False            # drawing a clean picture for the home page
        self.hide_origin = False       # the origin's eye in the feature list is shut (#92)
        self.xray_sketches = set()     # sketches the open feature uses: seen through the parts in front
        self.xray_pick = set()         # ... and those clicked through them: the active box's (#113)
        self.overlay_box = None        # the open feature's active box (its picks' highlights are keyed (box, i))
        self.see_through = set()       # parts the open feature makes or changes: drawn see-through (#93, #109)
        self.preview = []              # those parts as the feature leaves them: [(pid, Mesh, colour)] (#109)
        self._preview_lines = None     # (their edges, as one array of line segments)
        self.replaced = set()          # parts before the open feature that it changes or removes
        self.preview_mix = self.DEFAULT_PREVIEW_MIX   # the dialogs' Preview slider: 0 before, 1 after (#94)
        self.glass = set()             # parts drawn see-through: those the open Frame tool's path lies on
        self._orbiting = False
        self.last_click = None
        self._press = None
        self._last = None
        self._moved = False
        self._pivot = None
        self._anim = None
        self._anim_timer = QTimer(self)
        self._anim_timer.timeout.connect(self._step_anim)
        self._zoom_left = 0.0
        self._zoom_at = (0.0, 0.0)
        self._zoom_timer = QTimer(self)
        self._zoom_timer.timeout.connect(self._step_zoom)
        self._segs = None
        self._spts = None
        self.show_planes = True
        # display options (the view cube menu, as in Onshape)
        self.render_mode = "shaded_edges"    # shaded_edges | shaded | unshaded | translucent
        self.hidden_edges = "removed"        # removed | visible (dashed, through the model)
        self.tangent_edges = "visible"       # visible | hidden | phantom (dashed)
        self.highlight_boundary = False      # open edges of surfaces in a colour of their own
        self.show_seams = False              # seam edges (where a round face closes on itself) drawn too (#119)
        self.high_quality = False            # finer meshes
        self.translucency = 0.3              # how opaque Translucent parts are
        self.cube_menu_hook = None           # callable(QMenu) that fills the view cube's menu
        self._parts_full = []
        self._view_history = []              # camera states for Previous view
        self._restoring_view = False
        self._last_wheel_push = 0.0
        self.zoom_window_mode = False        # the next left-drag frames the area to zoom to
        from .viewcube import ViewCube
        self.cube = ViewCube()
        self.status_text = ""

    # ================================================================== scene
    def mesh_for(self, shape, kind="part"):
        # The cache keeps a reference to the shape so its memory (and hash) can't be reused by a new shape.
        key = (kind, hash(shape), self.high_quality)
        hit = self._mesh_cache.get(key)
        if hit is not None and hit[0].IsSame(shape) and hit[0].IsEqual(shape):
            return hit[1]
        if self.high_quality:
            m = K.tessellate(shape, K.default_deflection(shape) / 5, 0.08)
        else:
            m = K.tessellate(shape)
        if len(self._mesh_cache) > 600:
            self._mesh_cache.clear()
        self._mesh_cache[key] = (shape, m)
        return m

    def region_mesh(self, face):
        """Mesh of a sketch's area. Kept by its outline: every change to a sketch makes all its areas anew, though most
        are as they were."""
        key = (K.outline_key(face), self.high_quality)
        kept = self.__dict__.setdefault("_region_meshes", {})
        m = kept.pop(key, None) or self.mesh_for(face, "region")
        kept[key] = m                                    # (now the one used last)
        if len(kept) > 1000:
            del kept[next(iter(kept))]
        return m

    def placed_mesh(self, local_shape, M):
        """Mesh of a part placed by a 4x4 transform (assemblies): the part is tessellated once in its own
        coordinates and only the vertices move, so dragging stays fast."""
        m = self.mesh_for(local_shape)
        M = np.asarray(M, float)
        if np.allclose(M, np.eye(4), atol=1e-12):
            return m
        key = (id(m), M.tobytes())
        hit = self._placed_cache.get(key)
        if hit is not None and hit[0] is m:
            return hit[1]
        R, t = M[:3, :3], M[:3, 3]
        out = K.Mesh((m.verts @ R.T + t).astype(np.float32), (m.normals @ R.T).astype(np.float32), m.tris,
                     m.tri_face, m.face_ranges, [(np.asarray(e) @ R.T + t) for e in m.edge_polys],
                     (np.asarray(m.vertices, float) @ R.T + t).astype(np.float32), m.face_edges,
                     {i: (np.asarray(e) @ R.T + t).astype(np.float32) for i, e in m.seam_polys.items()})
        if len(self._placed_cache) > 400:
            self._placed_cache.clear()
        self._placed_cache[key] = (m, out)
        return out

    def set_scene(self, parts, planes, sketches, axes=None):
        """parts: [(pid, shape, color, face_colors, transform, local_shape)] (the last three optional);
        planes: [(key, Plane, label)]; sketches: [(fid, SketchResult)]; axes: [(key, point_a, point_b, label)]."""
        parts = [tuple(x) + (None,) * (6 - len(x)) for x in parts]
        self._parts_full = parts
        self._scene_args = (planes, sketches, axes or [])
        cb = self.progress_cb if len(parts) > 15 else None
        built = []
        for i, (pid, shape, color, _fc, M, local) in enumerate(parts):
            if cb is not None:
                cb(i, len(parts), "Preparing the 3D view")
            built.append((pid, self.mesh_for(shape) if M is None else self.placed_mesh(local, M), color))
        self.parts = built
        self.part_shapes = {pid: shape for pid, shape, *_ in parts}
        self.face_colors = {pid: fc for pid, _s, _c, fc, *_ in parts if fc}
        self._build_batch(parts)
        self._part_boxes = {pid: (m.verts.min(0).astype(np.float64), m.verts.max(0).astype(np.float64))
                            for pid, m, _ in self.parts if len(m.verts)}
        self._part_segs = {}
        self._section_cache_key = None
        self.planes = planes
        self.axes = axes or []
        self.sketches = [(fid, sr, [self.region_mesh(f) for f in sr.regions]) for fid, sr in sketches]
        self._segs = None
        self._spts = None
        valid = []
        for p in self.selection:
            if self._pick_exists(p):
                valid.append(p)
        if len(valid) != len(self.selection):
            self.selection = valid
            self.selectionChanged.emit()
        if self.hover and not self._pick_exists(self.hover):
            self.hover = None
        self.update()

    def set_preview(self, parts):
        """An open feature's result: [(pid, shape, colour)] of the parts it makes or changes, drawn see-through over
        the scene, which then holds the parts as they were before the feature: what clicks land on (#109)."""
        self.preview = [(pid, self.mesh_for(shape), color) for pid, shape, color in parts]
        segs = [np.stack([p[:-1], p[1:]], axis=1).reshape(-1, 3)
                for _pid, m, _c in self.preview for p in (np.asarray(q, np.float32) for q in m.edge_polys)
                if len(p) > 1]
        self._preview_lines = np.ascontiguousarray(np.concatenate(segs), np.float32) if segs else None
        self.update()

    def _pick_exists(self, p: Pick):
        if p.kind in ("face", "edge", "part", "vertex"):
            return any(pid == p.key[0] for pid, _, _ in self.parts)
        if p.kind == "region":
            return any(fid == p.key[0] and p.key[1] < len(sr.regions) for fid, sr, _ in self.sketches)
        if p.kind == "sketch_line":
            return any(fid == p.key[0] and p.key[1] in sr.sketch.entities for fid, sr, _ in self.sketches)
        if p.kind == "sketch_point":
            return any(fid == p.key[0] and p.key[1] in sr.sketch.points for fid, sr, _ in self.sketches)
        if p.kind == "plane":
            return any(k == p.key for k, *_ in self.planes)
        if p.kind == "axis":
            return any(k == p.key for k, *_ in getattr(self, "axes", []))
        return True

    def model_bounds(self):
        lo, hi = np.full(3, np.inf), np.full(3, -np.inf)
        for _, m, _ in list(self.parts) + list(self.preview):        # (an open feature's result too)
            if len(m.verts):
                lo = np.minimum(lo, m.verts.min(0))
                hi = np.maximum(hi, m.verts.max(0))
            elif len(m.edge_polys):           # a curve-only part (a helix)
                pts = np.vstack([np.asarray(e, float) for e in m.edge_polys if len(e)])
                lo, hi = np.minimum(lo, pts.min(0)), np.maximum(hi, pts.max(0))
        for _, sr, meshes in self.sketches:
            for m in meshes:
                if len(m.verts):
                    lo = np.minimum(lo, m.verts.min(0))
                    hi = np.maximum(hi, m.verts.max(0))
            for eid in sr.sketch.entities:
                pts = sr.sketch.polyline(eid)
                for u, v in pts:
                    w = sr.plane.to_world(u, v)
                    lo, hi = np.minimum(lo, w), np.maximum(hi, w)
        if self.sketcher is not None:
            sk = self.sketcher
            # only real geometry counts (the lone origin point has no size)
            pts = [sk.plane.to_world(*c["pos"]) for c in sk.sk.constraints if c.get("pos")]
            for eid in sk.sk.entities:
                pts += [sk.plane.to_world(u, v) for u, v in sk.sk.polyline(eid, 16)]
            for w in pts:
                lo, hi = np.minimum(lo, w), np.maximum(hi, w)
        if not np.all(np.isfinite(lo)):
            # nothing drawn yet: a sensible starting view about 80 mm across
            return np.array([-PLANE_HALF] * 3), np.array([PLANE_HALF] * 3)
        # never zoom in tighter than a few millimetres (e.g. a single point)
        centre, half = (lo + hi) / 2, np.maximum((hi - lo) / 2, 0.0)
        if half.max() < 2.5:
            half = np.full(3, 2.5)
        return centre - half, centre + half

    def plane_half(self):
        """Half-size of the default planes: fixed at 75 mm, so they're 150 x 150 mm whatever the model size."""
        return PLANE_HALF

    # ================================================================== view control
    def remember_view(self):
        """Keep the current view for Previous view (called before the view is changed)."""
        if self._restoring_view:
            return
        st = self.cam.state()
        h = self._view_history
        if h and np.allclose(h[-1][0], st[0]) and np.allclose(h[-1][1], st[1]) and abs(h[-1][2] - st[2]) < 1e-12:
            return
        h.append(st)
        del h[:-30]

    def reset_view_history(self):
        self._view_history = []

    def has_previous_view(self):
        return bool(self._view_history)

    def previous_view(self):
        """Go back to the view before the last change of view (as Onshape's Previous view)."""
        h = self._view_history
        cur = self.cam.state()
        while h:
            st = h.pop()
            if not (np.allclose(st[0], cur[0]) and np.allclose(st[1], cur[1]) and abs(st[2] - cur[2]) < 1e-12):
                self._restoring_view = True
                try:
                    self.animate_to(st)
                finally:
                    self._restoring_view = False
                return True
        return False

    def set_perspective(self, on):
        self.cam.perspective = bool(on)
        self.update()

    def zoom_step(self, factor=1.4):
        """Z: zoom out a step about the middle of the view (a factor below 1 zooms in)."""
        self.remember_view()
        self._anim = None
        self.cam.zoom(factor, self.width() / 2, self.height() / 2)
        self.update()

    def start_zoom_window(self):
        """Zoom to window: the next left-drag draws the area to fill the view with (Esc or right-click cancels)."""
        self.zoom_window_mode = True
        self.setCursor(Qt.CrossCursor)
        self.status_text = "Drag a box around the area to zoom to"
        self.update()

    def _end_zoom_window(self):
        self.zoom_window_mode = False
        self._box = None
        self._box_start = None
        self.setCursor(Qt.ArrowCursor)
        self.status_text = ""
        self.update()

    def zoom_to_rect(self, x0, y0, x1, y1, animate=True):
        """Fill the view with the screen rectangle (x0, y0)–(x1, y1); a click (tiny box) zooms in 2× there."""
        c = self.cam
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        w, h = abs(x1 - x0), abs(y1 - y0)
        f = 0.5 if max(w, h) < 6 else max(w / max(c.w, 1), h / max(c.h, 1))
        target = c.target + c.R[0] * (cx - c.w / 2) * c.scale + c.R[1] * (c.h / 2 - cy) * c.scale
        st = (target, c.R.copy(), max(c.scale * f, 1e-5))
        if animate:
            self.animate_to(st)
        else:
            self.remember_view()
            self._anim = None
            c.set_state(st)
            self.update()

    def animate_to(self, state, duration=0.35, pivot=None):
        """Animate the camera to `state`. With a pivot, that point stays put on screen while the view turns."""
        self.remember_view()
        keep = None
        if pivot is not None:
            pivot = np.asarray(pivot, float)
            v = self.cam.R @ (pivot - self.cam.target)
            keep = (pivot, float(v[0]), float(v[1]))
        self._anim = (self.cam.state(), state, time.time(), duration, keep)
        self._anim_timer.start(15)

    def rotate_view_about(self, back, up, pivot, duration=0.4):
        """Turn the view to (back, up) about a point — the view cube's clicks and arrows use this."""
        R = basis(np.asarray(back, float), np.asarray(up, float))
        pivot = np.asarray(pivot, float)
        v = self.cam.R @ (pivot - self.cam.target)
        target = pivot - (v[0] * R[0] + v[1] * R[1])
        self.animate_to((target, R, self.cam.scale), duration, pivot=pivot)

    def _step_anim(self):
        if not self._anim:
            self._anim_timer.stop()
            return
        s0, s1, t0, dur, keep = self._anim
        t = min(1.0, (time.time() - t0) / dur)
        st = Camera.interpolate(s0, s1, t)
        if keep is not None:
            pv, vx, vy = keep
            Rt = st[1]
            st = (pv - (vx * Rt[0] + vy * Rt[1]), Rt, st[2])
        self.cam.set_state(st)
        if t >= 1:
            self._anim = None
            self._anim_timer.stop()
        self.update()

    def set_standard_view(self, name, fit=True, animate=True):
        back, up = STANDARD_VIEWS[name]
        self.set_view_dir(np.array(back, float), np.array(up, float), fit, animate)

    def set_view_dir(self, back, up, fit=True, animate=True):
        R = basis(back, up)
        if fit:
            lo, hi = self.model_bounds()
            target, scale = self.cam.fit_target(lo, hi, R)
        else:
            target, scale = self.cam.target, self.cam.scale
        st = (target, R, scale)
        if animate:
            self.animate_to(st)
        else:
            self.remember_view()
            self._anim = None                       # a jump replaces any view change still under way
            self.cam.set_state(st)
            self.update()

    def normal_to(self, plane: K.Plane, animate=True):
        R = basis(plane.normal, plane.ydir)
        lo, hi = self.model_bounds()
        target, scale = self.cam.fit_target(lo, hi, R)
        if animate:
            self.animate_to((target, R, scale))
        else:
            self.cam.set_state((target, R, scale))
            self.update()

    def look_along(self, normal=None, anchor=None, animate=True, axes=()):
        """N in the 3D view. With a flat thing's normal: look straight at it from whichever side is nearer, or
        from the other side if the view already is. With None: look from the opposite side (Right -> Left).
        Keeps the zoom; the view is turned so it sits square on screen — 'up' snaps to the nearest direction along
        or across `axes` (the face's longest straight edge, or a plane's X), or the X / Y / Z axes when there are
        none (a round face, or the flip). Centres on `anchor`."""
        R = self.cam.R
        back, up = np.asarray(R[2], float), np.asarray(R[1], float)
        if normal is None:
            nb = -back
        else:
            n = np.asarray(normal, float) / (np.linalg.norm(normal) + 1e-300)
            nb = n if float(n @ back) >= 0 else -n
            if float(nb @ back) > 1 - 1e-6:                  # already square to it: the other side
                nb = -nb
        u = up - (up @ nb) * nb
        if np.linalg.norm(u) < 1e-6:
            u = np.asarray(R[2], float) - (np.asarray(R[2], float) @ nb) * nb
        u = u / (np.linalg.norm(u) + 1e-300)
        best = None
        world = [np.array([1.0, 0, 0]), np.array([0, 1.0, 0]), np.array([0, 0, 1.0])]
        for a in (list(axes) or world):                     # the face's own edges first; else X / Y / Z
            a = np.asarray(a, float)
            a = a - (a @ nb) * nb                           # the axis as it lies across the screen
            L = np.linalg.norm(a)
            if L < 1e-6:
                continue
            a = a / L
            for cand in (a, -a, np.cross(nb, a), -np.cross(nb, a)):   # up, down, and the two square to it
                score = float(cand @ u)
                if best is None or score > best[0] + 1e-9:
                    best = (score, cand)
        if best is not None:
            u = best[1]
        R2 = basis(nb, u)
        target = self.cam.target.copy()
        if anchor is not None:
            a = np.asarray(anchor, float)
            target = a + ((target - a) @ nb) * nb             # bring the anchor to the middle of the view
        state = (target, R2, self.cam.scale)
        if animate:
            self.animate_to(state)
        else:
            self.cam.set_state(state)
            self.update()

    def fit(self, animate=True):
        lo, hi = self.model_bounds()
        target, scale = self.cam.fit_target(lo, hi)
        if animate:
            self.animate_to((target, self.cam.R.copy(), scale))
        else:
            self.remember_view()
            self._anim = None
            self.cam.target, self.cam.scale = target, scale
            self.update()

    # ================================================================== GL
    def initializeGL(self):
        GL.glClearColor(1, 1, 1, 1)

    def resizeGL(self, w, h):
        self.cam.w, self.cam.h = max(w, 1), max(h, 1)

    _overlay_picture = None              # (while sketching: what the overlay is drawn in, kept for the next frame)

    def paintGL(self):
        dpr = self.devicePixelRatioF()
        W, H = int(self.width() * dpr), int(self.height() * dpr)
        self.cam.w, self.cam.h = self.width(), self.height()
        GL.glViewport(0, 0, W, H)
        # Qt's text drawing (the overlay's QPainter) leaves blending on with a constant-colour blend func set to
        # the text colour; on some drivers (Mesa) that tints the next frame's background quad dark grey
        self._reset_gl()
        GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT)
        self._draw_background()
        self._setup_camera()
        self._draw_scene()
        if self._thumb:
            self._reset_gl()
            return
        self._reset_gl()
        hints = QPainter.Antialiasing | QPainter.TextAntialiasing
        im = None
        if self.sketcher is not None:
            # into a picture first, then that on the view: a sketch's dimensions and badges are hundreds of small
            # shapes, and Qt takes several times as long to draw them straight onto an OpenGL view
            im = self._overlay_picture
            if im is None or (im.width(), im.height(), im.devicePixelRatio()) != (max(W, 1), max(H, 1), dpr):
                im = QImage(max(W, 1), max(H, 1), QImage.Format_ARGB32_Premultiplied)
                im.setDevicePixelRatio(dpr)
            im.fill(Qt.transparent)
            q = QPainter(im)
            q.setRenderHints(hints)
            self._draw_overlay(q)
            q.end()
        self._overlay_picture = im
        p = QPainter(self)
        p.setRenderHints(hints)
        if im is not None:
            p.drawImage(QPointF(0, 0), im)
        else:
            self._draw_overlay(p)
        p.end()

    def _reset_gl(self):
        GL.glDisable(GL.GL_CLIP_PLANE0)
        GL.glBlendFunc(GL.GL_ONE, GL.GL_ONE_MINUS_SRC_ALPHA)
        GL.glDisable(GL.GL_LINE_SMOOTH)
        GL.glDisable(GL.GL_LINE_STIPPLE)
        GL.glDisable(GL.GL_COLOR_MATERIAL)
        GL.glDepthMask(GL.GL_TRUE)
        GL.glLineWidth(1.0)
        GL.glDisable(GL.GL_LIGHTING)
        GL.glDisable(GL.GL_DEPTH_TEST)
        GL.glDisable(GL.GL_BLEND)
        GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
        GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
        GL.glDisableClientState(GL.GL_NORMAL_ARRAY)
        GL.glDepthRange(0, 1)
        GL.glMatrixMode(GL.GL_PROJECTION)
        GL.glLoadIdentity()
        GL.glMatrixMode(GL.GL_MODELVIEW)
        GL.glLoadIdentity()

    def _draw_background(self):
        GL.glDisable(GL.GL_DEPTH_TEST)
        GL.glDisable(GL.GL_LIGHTING)
        GL.glMatrixMode(GL.GL_PROJECTION)
        GL.glLoadIdentity()
        GL.glMatrixMode(GL.GL_MODELVIEW)
        GL.glLoadIdentity()
        GL.glBegin(GL.GL_QUADS)
        GL.glColor3f(*theme.BG_BOTTOM)
        GL.glVertex2f(-1, -1)
        GL.glVertex2f(1, -1)
        GL.glColor3f(*theme.BG_TOP)
        GL.glVertex2f(1, 1)
        GL.glVertex2f(-1, 1)
        GL.glEnd()

    def _setup_camera(self):
        c = self.cam
        hw, hh = c.w * c.scale / 2, c.h * c.scale / 2
        GL.glMatrixMode(GL.GL_PROJECTION)
        GL.glLoadIdentity()
        if c.perspective:
            D = c.eye_distance()
            near = D * 0.02
            GL.glFrustum(-hw * near / D, hw * near / D, -hh * near / D, hh * near / D, near, D + c.depth / 2)
            GL.glTranslated(0, 0, -D)          # the eye sits D in front of the target
        else:
            GL.glOrtho(-hw, hw, -hh, hh, -c.depth / 2, c.depth / 2)
        GL.glMatrixMode(GL.GL_MODELVIEW)
        GL.glLoadIdentity()
        # lights in eye space
        GL.glEnable(GL.GL_LIGHT0)
        GL.glEnable(GL.GL_LIGHT1)
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_POSITION, (0.35, 0.6, 1.0, 0.0))
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_DIFFUSE, (0.55, 0.55, 0.55, 1))
        GL.glLightfv(GL.GL_LIGHT0, GL.GL_SPECULAR, (0.25, 0.25, 0.25, 1))
        GL.glLightfv(GL.GL_LIGHT1, GL.GL_POSITION, (-0.7, -0.2, 0.6, 0.0))
        GL.glLightfv(GL.GL_LIGHT1, GL.GL_DIFFUSE, (0.30, 0.30, 0.32, 1))
        GL.glLightfv(GL.GL_LIGHT1, GL.GL_SPECULAR, (0, 0, 0, 1))
        GL.glLightModelfv(GL.GL_LIGHT_MODEL_AMBIENT, (0.45, 0.45, 0.47, 1))
        GL.glLightModeli(GL.GL_LIGHT_MODEL_TWO_SIDE, GL.GL_TRUE)
        GL.glLoadMatrixd(c.modelview().T.flatten())

    # ------------------------------------------------------------------ shiny part shading (per-pixel)
    _VERT = """
    #version 120
    varying vec3 N;
    varying vec4 C;
    void main() {
        vec4 ev = gl_ModelViewMatrix * gl_Vertex;
        N = gl_NormalMatrix * gl_Normal;
        C = gl_Color;
        gl_ClipVertex = ev;
        gl_Position = gl_ProjectionMatrix * ev;
    }
    """
    _FRAG = """
    #version 120
    uniform float shine;
    varying vec3 N;
    varying vec4 C;
    void main() {
        vec3 n = normalize(N);
        vec3 v = vec3(0.0, 0.0, 1.0);
        if (dot(n, v) < 0.0) n = -n;                    // always light the side we're looking at
        vec3 L1 = normalize(vec3(0.55, 0.12, 1.0));     // key light, near the viewer, from the right
        vec3 L2 = normalize(vec3(-0.6, 0.8, 0.3));      // soft top light
        float d1 = max(dot(n, L1), 0.0);
        float d2 = max(dot(n, L2), 0.0);
        vec3 base = C.rgb;
        vec3 col = base * (0.50 + 0.52 * d1 + 0.06 * d2);
        float s1 = pow(max(dot(n, normalize(L1 + v)), 0.0), 18.0);
        float s2 = pow(max(dot(n, normalize(L2 + v)), 0.0), 18.0);
        float rim = pow(1.0 - max(dot(n, v), 0.0), 4.0);
        col += shine * (0.36 * s1 + 0.08 * s2) * vec3(0.90, 0.96, 1.0) + shine * 0.05 * rim;
        gl_FragColor = vec4(min(col, vec3(1.0)), C.a);
    }
    """

    def _shader(self):
        """The per-pixel shiny shader (built once). None if this graphics driver can't do it."""
        if self._prog is False:
            return None
        if self._prog is None:
            try:
                from OpenGL.GL import shaders
                self._prog = shaders.compileProgram(shaders.compileShader(self._VERT, GL.GL_VERTEX_SHADER),
                                                    shaders.compileShader(self._FRAG, GL.GL_FRAGMENT_SHADER),
                                                    validate=False)
                self._u_shine = GL.glGetUniformLocation(self._prog, "shine")
            except Exception:
                self._prog = False
                return None
        return self._prog

    def _use_shiny(self, on):
        prog = self._shader() if on and self.shiny else None
        try:
            if prog:
                GL.glUseProgram(prog)
                GL.glUniform1f(self._u_shine, 1.0)
            else:
                GL.glUseProgram(0)
        except Exception:
            self._prog = False

    # ------------------------------------------------------------------ batched scene geometry
    def _build_batch(self, parts_full):
        """Concatenate every part's mesh into single vertex / normal / colour / index arrays (colours,
        including per-face STEP colours, baked in) plus one array of edge line segments."""
        V, N, C, T = [], [], [], []
        E = {"E": [], "Et": [], "Eb": [], "Es": []}  # sharp, tangent, boundary and seam edge segments
        need_cls = self.tangent_edges != "visible" or self.highlight_boundary
        shapes = {x[0]: (x[5] if x[5] is not None else x[1]) for x in (parts_full or [])}
        ranges = {}
        eranges = {}                                 # pid -> {edge kind: (first vertex, vertices)}
        ne = {"E": 0, "Et": 0, "Eb": 0, "Es": 0}
        nv = nt = 0
        fcols = self.face_colors
        for pid, m, color in self.parts:
            if len(m.verts) == 0 and not len(m.edge_polys):
                continue                      # (a part that is only curves — a helix — still draws its edges)
            col = np.empty((len(m.verts), 3), np.float32)
            col[:] = color[:3]
            fc = fcols.get(pid)
            if fc:
                for fi, c in fc.items():
                    if fi < len(m.face_ranges):
                        a, b = m.face_ranges[fi]
                        if b > a:
                            col[m.tris[a:b].ravel()] = c[:3]
            V.append(m.verts)
            N.append(m.normals)
            C.append(col)
            T.append(m.tris.astype(np.uint32) + nv)
            ranges[pid] = (nt, m, color)
            nv += len(m.verts)
            nt += len(m.tris)
            segs = self._edge_groups(m, shapes.get(pid) if need_cls else None)
            eranges[pid] = {}
            for k, a in segs.items():
                if len(a):
                    E[k].append(a)
                    eranges[pid][k] = (ne[k], len(a))
                    ne[k] += len(a)
        cat = lambda a, shape: np.ascontiguousarray(np.vstack(a), np.float32) if a else np.zeros(shape, np.float32)
        self._batch = {"V": cat(V, (0, 3)), "N": cat(N, (0, 3)), "C": cat(C, (0, 3)),
                       "T": np.ascontiguousarray(np.vstack(T), np.uint32) if T else np.zeros((0, 3), np.uint32),
                       "E": cat(E["E"], (0, 3)), "Et": cat(E["Et"], (0, 3)), "Eb": cat(E["Eb"], (0, 3)),
                       "Es": cat(E["Es"], (0, 3)),
                       "ranges": ranges, "eranges": eranges, "ntri": nt, "nedge": sum(len(e) for e in E["E"]),
                       "nEt": sum(len(e) for e in E["Et"]), "nEb": sum(len(e) for e in E["Eb"]),
                       "nEs": sum(len(e) for e in E["Es"])}
        self._batch_version += 1

    @staticmethod
    def _edge_groups(m, shape=None):
        """A part's edge lines as GL line segments: {"E": sharp, "Et": tangent, "Eb": boundary, "Es": seams}.
        Without the shape everything but the seams is in "E". Built once per mesh (and per grouping)."""
        key = "_edge_groups_cls" if shape is not None else "_edge_groups_all"
        hit = getattr(m, key, None)
        if hit is not None:
            return hit
        cls = None
        if shape is not None:
            try:
                cls = K.edge_classes(shape)
                if len(cls) != len(m.edge_polys):
                    cls = None
            except Exception:
                cls = None
        out = {"E": [], "Et": [], "Eb": [], "Es": []}
        polys = list(enumerate(m.edge_polys)) + [(None, p) for p in getattr(m, "seam_polys", {}).values()]
        for i, poly in polys:
            poly = np.asarray(poly, np.float32)
            if len(poly) < 2:
                continue
            seg = np.empty((2 * (len(poly) - 1), 3), np.float32)
            seg[0::2] = poly[:-1]
            seg[1::2] = poly[1:]
            c = "seam" if i is None else cls[i] if cls else "sharp"
            out["Es" if c == "seam" else "Et" if c == "tangent" else "Eb" if c == "boundary" else "E"].append(seg)
        out = {k: (np.vstack(v) if v else np.zeros((0, 3), np.float32)) for k, v in out.items()}
        try:
            setattr(m, key, out)
        except Exception:
            pass
        return out

    def refresh_display(self, remesh=False):
        """Rebuild what the display options change: the edge groups, or (high quality) the meshes too."""
        if remesh:
            self._mesh_cache.clear()
            self._placed_cache.clear()
            if self._parts_full:
                planes, sketches, *rest = getattr(self, "_scene_args", (self.planes, [], self.axes))
                self.set_scene(self._parts_full, planes, sketches, rest[0] if rest else [])
        elif self._parts_full:
            self._build_batch(self._parts_full)
        self.update()

    def _upload_batch(self):
        """Put the batch in GPU buffers (once per scene change). Falls back to plain arrays if buffers fail."""
        if self._gpu_version == self._batch_version:
            return
        self._gpu_version = self._batch_version
        if self._vbos:
            try:
                GL.glDeleteBuffers(len(self._vbos), list(self._vbos.values()))
            except Exception:
                pass
            self._vbos = {}
        if not self._use_vbo or self._batch is None:
            return
        try:
            b = self._batch
            for key, target in (("V", GL.GL_ARRAY_BUFFER), ("N", GL.GL_ARRAY_BUFFER), ("C", GL.GL_ARRAY_BUFFER),
                                ("E", GL.GL_ARRAY_BUFFER), ("Et", GL.GL_ARRAY_BUFFER), ("Eb", GL.GL_ARRAY_BUFFER),
                                ("Es", GL.GL_ARRAY_BUFFER),
                                ("T", GL.GL_ELEMENT_ARRAY_BUFFER)):
                buf = int(GL.glGenBuffers(1))
                GL.glBindBuffer(target, buf)
                GL.glBufferData(target, b[key].nbytes, b[key] if b[key].size else None, GL.GL_STATIC_DRAW)
                self._vbos[key] = buf
            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
            GL.glBindBuffer(GL.GL_ELEMENT_ARRAY_BUFFER, 0)
        except Exception:
            self._use_vbo = False
            self._vbos = {}

    def _bind_batch(self, colors=True):
        self._upload_batch()
        b = self._batch
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        GL.glEnableClientState(GL.GL_NORMAL_ARRAY)
        if colors:
            GL.glEnableClientState(GL.GL_COLOR_ARRAY)
        if self._vbos:
            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self._vbos["V"])
            GL.glVertexPointer(3, GL.GL_FLOAT, 0, None)
            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self._vbos["N"])
            GL.glNormalPointer(GL.GL_FLOAT, 0, None)
            if colors:
                GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self._vbos["C"])
                GL.glColorPointer(3, GL.GL_FLOAT, 0, None)
            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
            GL.glBindBuffer(GL.GL_ELEMENT_ARRAY_BUFFER, self._vbos["T"])
        else:
            GL.glVertexPointer(3, GL.GL_FLOAT, 0, b["V"])
            GL.glNormalPointer(GL.GL_FLOAT, 0, b["N"])
            if colors:
                GL.glColorPointer(3, GL.GL_FLOAT, 0, b["C"])

    def _idx_ptr(self, tri_start):
        """Index-data pointer for drawing from triangle `tri_start` (an offset into the GPU buffer, or a
        slice of the array when buffers aren't available)."""
        if self._vbos:
            import ctypes
            return ctypes.c_void_p(int(tri_start) * 12)
        return self._batch["T"][tri_start:]

    def _unbind_batch(self):
        if self._vbos:
            GL.glBindBuffer(GL.GL_ELEMENT_ARRAY_BUFFER, 0)
        GL.glDisableClientState(GL.GL_COLOR_ARRAY)
        GL.glDisableClientState(GL.GL_NORMAL_ARRAY)
        GL.glDisableClientState(GL.GL_VERTEX_ARRAY)

    def _runs(self, keep, key=None):
        """(first, count) runs of the batch's triangles (or, given an edge kind, its edge-line vertices of that kind)
        belonging to the parts keep(pid) is true for, joined where they follow on."""
        b = self._batch
        if key is None:
            items = [(st, len(m.tris)) for pid, (st, m, _c) in b["ranges"].items() if keep(pid)]
        else:
            items = [r[key] for pid, r in b.get("eranges", {}).items() if key in r and keep(pid)]
        out = []
        for st, n in sorted(items):
            if n <= 0:
                continue
            if out and out[-1][0] + out[-1][1] == st:
                out[-1] = (out[-1][0], out[-1][1] + n)
            else:
                out.append((st, n))
        return out

    def _draw_tris(self, keep=None):
        """The bound batch's triangles: all of them, or those of the parts keep(pid) is true for."""
        b = self._batch
        if keep is None:
            GL.glDrawElements(GL.GL_TRIANGLES, b["ntri"] * 3, GL.GL_UNSIGNED_INT, self._idx_ptr(0))
            return
        for st, n in self._runs(keep):
            GL.glDrawElements(GL.GL_TRIANGLES, n * 3, GL.GL_UNSIGNED_INT, self._idx_ptr(st))

    def _draw_edge_batch(self, key="E", keep=None):
        self._upload_batch()
        b = self._batch
        n = b["nedge"] if key == "E" else b.get("n" + key, 0)
        if not n:
            return
        runs = [(0, n)] if keep is None else self._runs(keep, key)
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        if self._vbos and key in self._vbos:
            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, self._vbos[key])
            GL.glVertexPointer(3, GL.GL_FLOAT, 0, None)
            for st, k in runs:
                GL.glDrawArrays(GL.GL_LINES, st, k)
            GL.glBindBuffer(GL.GL_ARRAY_BUFFER, 0)
        else:
            GL.glVertexPointer(3, GL.GL_FLOAT, 0, b[key])
            for st, k in runs:
                GL.glDrawArrays(GL.GL_LINES, st, k)
        GL.glDisableClientState(GL.GL_VERTEX_ARRAY)

    def _draw_model_edges(self, keep=None, alpha=1.0, hidden=True):
        """Part edges as the display options say: sharp edges; tangent edges shown, hidden or dashed; open
        (boundary) edges in their own colour; and with Hidden edges visible, the ones behind faces dashed. keep:
        only the parts keep(pid) is true for; alpha: how opaque."""
        mode = self.render_mode
        tangent = self.tangent_edges
        if mode != "shaded":
            GL.glColor4f(*theme.EDGE, alpha)
            self._draw_edge_batch("E", keep)
            if tangent == "visible":
                self._draw_edge_batch("Et", keep)
            elif tangent == "phantom":
                GL.glEnable(GL.GL_LINE_STIPPLE)
                GL.glLineStipple(2, 0x0F0F)
                self._draw_edge_batch("Et", keep)
                GL.glDisable(GL.GL_LINE_STIPPLE)
            if not self.highlight_boundary:
                self._draw_edge_batch("Eb", keep)
            if self.show_seams:
                self._draw_edge_batch("Es", keep)
        if self.highlight_boundary:
            GL.glLineWidth(3.0)
            GL.glColor4f(*BOUNDARY_COLOR, alpha)
            self._draw_edge_batch("Eb", keep)
            GL.glLineWidth(1.4)
        if hidden and self.hidden_edges == "visible" and mode in ("shaded_edges", "unshaded"):
            # the edges behind faces: only where something nearer is already drawn
            GL.glDepthFunc(GL.GL_GREATER)
            GL.glDepthMask(GL.GL_FALSE)
            GL.glEnable(GL.GL_LINE_STIPPLE)
            GL.glLineStipple(2, 0x3333)
            GL.glLineWidth(1.0)
            GL.glColor4f(*HIDDEN_EDGE_COLOR, alpha)
            self._draw_edge_batch("E", keep)
            if tangent != "hidden":
                self._draw_edge_batch("Et", keep)
            self._draw_edge_batch("Eb", keep)
            if self.show_seams:
                self._draw_edge_batch("Es", keep)
            GL.glDisable(GL.GL_LINE_STIPPLE)
            GL.glDepthMask(GL.GL_TRUE)
            GL.glDepthFunc(GL.GL_LEQUAL)
            GL.glLineWidth(1.4)

    PREVIEW_ALPHA = 0.42            # its result over the parts before it, at the Preview slider's default
    DEFAULT_PREVIEW_MIX = 0.5

    def preview_alphas(self, mix=None):
        """How opaque the parts an open feature replaces (as they were before it) and its result are drawn, at a
        Preview slider position (#94), as Onshape's: 0 the model before the feature; up to the middle (the default)
        its result comes in see-through over it; on to 1 the parts it replaces fade out and the result turns solid,
        the model after it. (before, after)"""
        m = min(max(float(self.preview_mix if mix is None else mix), 0.0), 1.0)
        d = self.DEFAULT_PREVIEW_MIX
        if m <= d:
            return 1.0, self.PREVIEW_ALPHA * m / d
        f = (m - d) / (1.0 - d)
        return 1.0 - f, self.PREVIEW_ALPHA + (1.0 - self.PREVIEW_ALPHA) * f

    def pick_fill(self) -> float:
        """How solidly a feature's picked faces are filled in (#166): with a feature open they fade as its Preview
        slider goes towards After — solid at Before, half by default, little more than their outline at After — so
        what the feature makes can be seen through them. (Their edges stay drawn in full.)"""
        if self.pick_handler is None or self.sim_view is not None:
            return 0.85
        m = min(max(float(self.preview_mix), 0.0), 1.0)
        return 0.85 - 0.75 * m

    def set_preview_mix(self, mix):
        self.preview_mix = min(max(float(mix), 0.0), 1.0)
        self.update()

    def _fading(self):
        """The parts before the open feature that are drawn fading out (the Preview slider past the middle)."""
        if not self.replaced or self.render_mode == "translucent" or self._batch is None:
            return set()
        return set(self.replaced) if self.preview_alphas()[0] < 1.0 else set()

    def _glass(self):
        """The parts drawn see-through: those the open Frame tool's path lies on (in Translucent every part is)."""
        if not self.glass or self.render_mode == "translucent" or self._batch is None:
            return set()
        return {pid for pid in self.glass if pid in self._batch["ranges"]}

    def _draw_preview(self):
        """The open feature's result over the parts as they were before it, as Onshape blends the model before and
        after a feature. At the Preview slider's default: its nearest surfaces tinted see-through, then its edges.
        The result is drawn over the parts it replaces (it is hidden only by the parts it leaves alone), so what it
        removes shows too (a hole, a fillet's round inside the corner). Slid towards After, the parts it replaces
        fade out (they aren't in the scene's own pass then) and the result turns solid; towards Before, the result
        fades away. Then the parts before it hide what's behind them again, so their edges, highlights and the
        dialog's selections are drawn on them as usual."""
        mode = self.render_mode
        before_a, after_a = self.preview_alphas()
        fade = self._fading()
        b = self._batch
        tris = b is not None and b["ntri"] > 0
        GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
        GL.glPolygonOffset(1.0, 1.0)
        if fade and before_a > 0:
            # the parts it replaces, as they were before it, fading out: their nearest surfaces only (their depth
            # first), so neither their own back faces nor their back edges show through them
            if tris:
                GL.glColorMask(GL.GL_FALSE, GL.GL_FALSE, GL.GL_FALSE, GL.GL_FALSE)
                self._bind_batch(colors=False)
                self._draw_tris(lambda pid: pid in fade)
                self._unbind_batch()
                GL.glColorMask(GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE)
            GL.glDepthMask(GL.GL_FALSE)
            if mode != "unshaded" and tris:
                GL.glEnable(GL.GL_LIGHTING)
                self._bind_batch(colors=True)
                GL.glBlendColor(0, 0, 0, float(before_a))
                GL.glBlendFuncSeparate(GL.GL_CONSTANT_ALPHA, GL.GL_ONE_MINUS_CONSTANT_ALPHA, GL.GL_ONE,
                                       GL.GL_ONE_MINUS_SRC_ALPHA)
                self._draw_tris(lambda pid: pid in fade)
                GL.glBlendFuncSeparate(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA, GL.GL_ONE,
                                       GL.GL_ONE_MINUS_SRC_ALPHA)
                self._unbind_batch()
            GL.glDisable(GL.GL_LIGHTING)
            GL.glLineWidth(1.4)
            self._draw_model_edges(lambda pid: pid in fade, before_a, hidden=False)
            GL.glDepthMask(GL.GL_TRUE)
        GL.glClear(GL.GL_DEPTH_BUFFER_BIT)
        if after_a > 0:
            GL.glColorMask(GL.GL_FALSE, GL.GL_FALSE, GL.GL_FALSE, GL.GL_FALSE)
            skip = self.replaced | self._glass()
            if tris and mode != "translucent" and len(skip) < len(b["ranges"]):
                # the parts it leaves alone still hide what's behind them (not the see-through ones: a Frame's
                # members inside the part its path lies on show)
                self._bind_batch(colors=False)
                self._draw_tris(lambda pid: pid not in skip)
                self._unbind_batch()
            for _pid, m, _c in self.preview:
                self._draw_mesh(m)
            GL.glColorMask(GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE)
            if mode != "unshaded":
                GL.glEnable(GL.GL_LIGHTING)
                GL.glDepthMask(GL.GL_FALSE)
                for _pid, m, c in self.preview:
                    GL.glColor4f(*[float(x) for x in c[:3]], after_a)
                    self._draw_mesh(m)
                GL.glDepthMask(GL.GL_TRUE)
            lines = self._preview_lines
            if mode != "shaded" and lines is not None:
                GL.glDisable(GL.GL_LIGHTING)
                GL.glLineWidth(1.4)
                GL.glColor4f(*theme.EDGE, min(1.0, after_a / self.PREVIEW_ALPHA))
                GL.glEnableClientState(GL.GL_VERTEX_ARRAY)      # (all its edges in one go: big parts stay quick)
                GL.glVertexPointer(3, GL.GL_FLOAT, 0, lines)
                GL.glDrawArrays(GL.GL_LINES, 0, len(lines))
                GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
                GL.glEnable(GL.GL_LIGHTING)
            GL.glClear(GL.GL_DEPTH_BUFFER_BIT)
        if mode != "translucent":
            # what's drawn next is hidden as the view shows things: by the parts before it, or where they are
            # fading out, by its result
            GL.glColorMask(GL.GL_FALSE, GL.GL_FALSE, GL.GL_FALSE, GL.GL_FALSE)
            if tris:
                self._bind_batch(colors=False)
                self._draw_tris((lambda pid: pid not in fade) if fade else None)
                self._unbind_batch()
            if fade and after_a > 0:
                for _pid, m, _c in self.preview:
                    self._draw_mesh(m)
            GL.glColorMask(GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE)

    def _joined(self, meshes):
        """Several meshes as one to draw (kept, as they rarely change from one frame to the next)."""
        if len(meshes) == 1:
            return meshes[0]
        kept = self.__dict__.setdefault("_joined_meshes", {})
        key = tuple(map(id, meshes))
        hit = kept.get(key)
        if hit is None:
            if len(kept) > 32:
                kept.clear()
            starts = np.cumsum([0] + [len(m.verts) for m in meshes[:-1]])
            tris = [np.asarray(m.tris, np.uint32).reshape(-1, 3) + np.uint32(k) for m, k in zip(meshes, starts)]
            hit = (SimpleNamespace(verts=np.concatenate([m.verts for m in meshes]).astype(np.float32),
                                   normals=np.concatenate([m.normals for m in meshes]).astype(np.float32),
                                   tris=np.concatenate(tris)), list(meshes))   # (and them, so no id is used again)
            kept[key] = hit
        return hit[0]

    def _draw_mesh(self, m, tris=None):
        if len(m.verts) == 0:
            return
        T = m.tris if tris is None else tris
        if len(T) == 0:
            return
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        GL.glEnableClientState(GL.GL_NORMAL_ARRAY)
        GL.glVertexPointer(3, GL.GL_FLOAT, 0, m.verts)
        GL.glNormalPointer(GL.GL_FLOAT, 0, m.normals)
        GL.glDrawElements(GL.GL_TRIANGLES, T.size, GL.GL_UNSIGNED_INT, np.ascontiguousarray(T))
        GL.glDisableClientState(GL.GL_NORMAL_ARRAY)
        GL.glDisableClientState(GL.GL_VERTEX_ARRAY)

    def _draw_sim_view(self):
        """Simulation results: the (deformed) part coloured by stress or deflection, with its face edges."""
        v = self.sim_view
        if not len(v["tris"]):
            return
        GL.glEnable(GL.GL_LIGHTING)
        GL.glEnable(GL.GL_COLOR_MATERIAL)
        GL.glColorMaterial(GL.GL_FRONT_AND_BACK, GL.GL_AMBIENT_AND_DIFFUSE)
        GL.glMaterialfv(GL.GL_FRONT_AND_BACK, GL.GL_SPECULAR, (0.15, 0.15, 0.15, 1))
        self._use_shiny(False)
        GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
        GL.glPolygonOffset(1.0, 1.0)
        GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
        GL.glEnableClientState(GL.GL_NORMAL_ARRAY)
        GL.glEnableClientState(GL.GL_COLOR_ARRAY)
        GL.glVertexPointer(3, GL.GL_FLOAT, 0, v["verts"])
        GL.glNormalPointer(GL.GL_FLOAT, 0, v["normals"])
        GL.glColorPointer(3, GL.GL_FLOAT, 0, v["colors"])
        GL.glDrawElements(GL.GL_TRIANGLES, v["tris"].size, GL.GL_UNSIGNED_INT, v["tris"])
        GL.glDisableClientState(GL.GL_COLOR_ARRAY)
        GL.glDisableClientState(GL.GL_NORMAL_ARRAY)
        GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
        GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
        GL.glDisable(GL.GL_LIGHTING)
        e = v.get("edges")
        if e is not None and len(e):
            GL.glLineWidth(1.2)
            GL.glColor3f(0.12, 0.13, 0.15)
            GL.glEnableClientState(GL.GL_VERTEX_ARRAY)
            GL.glVertexPointer(3, GL.GL_FLOAT, 0, e)
            GL.glDrawArrays(GL.GL_LINES, 0, len(e) * 2)
            GL.glDisableClientState(GL.GL_VERTEX_ARRAY)
            GL.glLineWidth(1.4)

    def _draw_polyline(self, pts, closed=False):
        if len(pts) < 2:
            return
        GL.glBegin(GL.GL_LINE_LOOP if closed else GL.GL_LINE_STRIP)
        for p in pts:
            GL.glVertex3f(*map(float, p))
        GL.glEnd()

    def _hover_outline(self):
        """Polylines outlining the hovered face or part, or None if it has no drawable edges (a sphere, say),
        in which case it is filled as before."""
        pk = self.hover
        if pk is None or pk.kind not in ("face", "part"):
            return None
        m = next((m for pid, m, _ in self.parts if pid == pk.key[0]), None)
        if m is None:
            return None
        if pk.kind == "face":
            fe = getattr(m, "face_edges", None) or []
            if pk.key[1] >= len(fe):
                return None
            idx = fe[pk.key[1]]
        else:
            idx = range(len(m.edge_polys))
        polys = [m.edge_polys[i] for i in idx if i < len(m.edge_polys) and len(m.edge_polys[i]) >= 2]
        return polys or None

    def _sel_color(self, pick):
        if pick in self.selection:
            return theme.SELECT
        if pick == self.hover:
            return theme.HOVER
        return None

    def _xray(self, key):
        """Is this pick's sketch one the active box picks in, so picked through the parts in front of it?"""
        return bool(self.xray_pick) and isinstance(key, tuple) and bool(key) and key[0] in self.xray_pick

    def _xray_shown(self):
        return [(fid, sr, meshes) for fid, sr, meshes in self.sketches
                if fid in self.xray_sketches and not (self.sketcher and self.sketcher.fid == fid)]

    def _draw_xray_sketches(self):
        """The sketches the open feature uses, where parts in front hide them: their regions and curves drawn faintly
        through the parts. A cut's circle on a plane inside the block it cuts can then be seen, and clicked, while
        the cut is open (the block before the cut is what the view shows solid). Drawn before anything but the
        parts and sketches has gone into the depth buffer, so "hidden" means hidden by a part."""
        shown = self._xray_shown()
        if not shown:
            return
        GL.glDisable(GL.GL_LIGHTING)
        GL.glDepthFunc(GL.GL_GREATER)             # only where something in front hides them
        GL.glDepthMask(GL.GL_FALSE)
        GL.glDepthRange(0, 0.9993)                # (as the regions are drawn where nothing hides them)
        for fid, sr, meshes in shown:
            for ri, m in enumerate(meshes):
                col = self._sel_color(Pick("region", (fid, ri)))
                GL.glColor4f(*(col or theme.REGION), 0.5 if col else 0.22)
                self._draw_mesh(m)
        GL.glDepthRange(0, 0.9995)                # (and their curves)
        for fid, sr, _meshes in shown:
            sk = sr.sketch
            helpers = sk.helper_ids()
            for eid, e in sk.entities.items():
                if eid in helpers or e["type"] == "point":
                    continue
                col = self._sel_color(Pick("sketch_line", (fid, eid))) or \
                    (theme.SKETCH_CONSTRUCTION if e.get("construction") else theme.SKETCH_REMOTE)
                if e.get("construction"):
                    GL.glEnable(GL.GL_LINE_STIPPLE)
                    GL.glLineStipple(2, 0x0F0F)
                GL.glLineWidth(1.4)
                GL.glColor4f(*col, 0.55)
                for pts in sk.polylines(eid):
                    self._draw_polyline([sr.plane.to_world(u, v) for u, v in pts])
                GL.glDisable(GL.GL_LINE_STIPPLE)
        GL.glDepthRange(0, 1)
        GL.glDepthMask(GL.GL_TRUE)
        GL.glDepthFunc(GL.GL_LEQUAL)

    def _draw_xray_picks(self):
        """The dialog's picks in those sketches, where parts hide them: drawn through them, fainter. (Right after
        the picks themselves, drawn the same way, so where nothing hides one it isn't drawn twice.)"""
        picked = [g for _key, (kind, g) in self.overlays
                  if kind == "mesh" and getattr(g, "sketch", None) in self.xray_sketches]
        if not picked:
            return
        GL.glDepthFunc(GL.GL_GREATER)
        GL.glDepthMask(GL.GL_FALSE)
        GL.glDepthRange(0, 0.998)
        GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
        GL.glPolygonOffset(-1.0, -1.0)
        for g in picked:
            GL.glColor4f(*theme.SELECT, 0.5)
            self._draw_mesh(g)
            GL.glLineWidth(2.0)
            for poly in g.edge_polys:
                self._draw_polyline(poly)
        GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
        GL.glDepthRange(0, 1)
        GL.glDepthMask(GL.GL_TRUE)
        GL.glDepthFunc(GL.GL_LEQUAL)

    def _draw_scene(self):
        GL.glEnable(GL.GL_DEPTH_TEST)
        GL.glDepthFunc(GL.GL_LEQUAL)
        GL.glEnable(GL.GL_MULTISAMPLE)
        GL.glEnable(GL.GL_LINE_SMOOTH)
        GL.glHint(GL.GL_LINE_SMOOTH_HINT, GL.GL_NICEST)
        GL.glEnable(GL.GL_BLEND)
        # keep destination alpha at 1 so the widget compositor doesn't see a translucent framebuffer
        GL.glBlendFuncSeparate(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA, GL.GL_ONE, GL.GL_ONE_MINUS_SRC_ALPHA)

        # ---- section view: clip away the material in front of the plane
        if self.section is not None:
            n = np.asarray(self.section.normal, float)
            o = np.asarray(self.section.origin, float)
            GL.glClipPlane(GL.GL_CLIP_PLANE0, (-n[0], -n[1], -n[2], float(n @ o)))
            GL.glEnable(GL.GL_CLIP_PLANE0)

        # ---- solid parts: the whole scene is one batch on the graphics card (fast even with hundreds of parts)
        GL.glEnable(GL.GL_LIGHTING)
        GL.glEnable(GL.GL_COLOR_MATERIAL)
        GL.glColorMaterial(GL.GL_FRONT_AND_BACK, GL.GL_AMBIENT_AND_DIFFUSE)
        GL.glMaterialfv(GL.GL_FRONT_AND_BACK, GL.GL_SPECULAR, (0.35, 0.35, 0.35, 1))
        GL.glMaterialf(GL.GL_FRONT_AND_BACK, GL.GL_SHININESS, 40)
        GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
        GL.glPolygonOffset(1.0, 1.0)
        b = self._batch
        if b is not None and b["ntri"]:
            mode = self.render_mode
            self._use_shiny(mode != "unshaded")
            self._bind_batch(colors=True)
            fade = self._fading()                    # (the parts an open feature replaces, fading: drawn with it)
            # see-through parts (the open Frame tool's path lies on them: its members may sit inside) are left out
            # of the solid pass too, and blended over it; in Translucent everything already is
            glass = self._glass() - fade
            out = fade | glass
            keep = (lambda pid: pid not in out) if out else None
            if mode == "unshaded":
                # no shading: the faces only hide the edges behind them (they fill the depth buffer)
                GL.glColorMask(GL.GL_FALSE, GL.GL_FALSE, GL.GL_FALSE, GL.GL_FALSE)
                self._draw_tris(keep)
                GL.glColorMask(GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE, GL.GL_TRUE)
            elif mode == "translucent":
                # see-through: no depth written, so every edge shows; one constant opacity for all parts
                GL.glDepthMask(GL.GL_FALSE)
                GL.glBlendColor(0, 0, 0, float(self.translucency))
                GL.glBlendFuncSeparate(GL.GL_CONSTANT_ALPHA, GL.GL_ONE_MINUS_CONSTANT_ALPHA, GL.GL_ONE,
                                       GL.GL_ONE_MINUS_SRC_ALPHA)
                GL.glDrawElements(GL.GL_TRIANGLES, b["ntri"] * 3, GL.GL_UNSIGNED_INT, self._idx_ptr(0))
                GL.glBlendFuncSeparate(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA, GL.GL_ONE,
                                       GL.GL_ONE_MINUS_SRC_ALPHA)
                GL.glDepthMask(GL.GL_TRUE)
            else:
                self._draw_tris(keep)
                if glass:
                    GL.glDepthMask(GL.GL_FALSE)
                    GL.glBlendColor(0, 0, 0, float(self.translucency))
                    GL.glBlendFuncSeparate(GL.GL_CONSTANT_ALPHA, GL.GL_ONE_MINUS_CONSTANT_ALPHA, GL.GL_ONE,
                                           GL.GL_ONE_MINUS_SRC_ALPHA)
                    self._draw_tris(lambda pid: pid in glass)
                    GL.glBlendFuncSeparate(GL.GL_SRC_ALPHA, GL.GL_ONE_MINUS_SRC_ALPHA, GL.GL_ONE,
                                           GL.GL_ONE_MINUS_SRC_ALPHA)
                    GL.glDepthMask(GL.GL_TRUE)
            GL.glDisableClientState(GL.GL_COLOR_ARRAY)
            if self.preview or self.replaced:
                self._unbind_batch()
                self._draw_preview()
                self._bind_batch(colors=False)
                GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
            # selected / hovered parts and faces drawn again on top in their highlight colour
            GL.glPolygonOffset(0.5, 0.5)
            picks = list(self.selection) + ([self.hover] if self.hover is not None else [])
            outline = self._hover_outline()
            for pk in picks:
                if pk.kind not in ("part", "face"):
                    continue
                if outline is not None and pk == self.hover and pk not in self.selection:
                    continue            # hovered (not selected): drawn as an outline below, not filled
                rng = b["ranges"].get(pk.key[0])
                if rng is None:
                    continue
                base, m, color = rng
                if pk.kind == "part":
                    a_, b_ = 0, len(m.tris)
                    col = theme.SELECT if pk in self.selection else \
                        tuple(0.6 * x + 0.4 * y for x, y in zip(color, theme.HOVER))
                else:
                    if pk.key[1] >= len(m.face_ranges):
                        continue
                    a_, b_ = m.face_ranges[pk.key[1]]
                    col = self._sel_color(pk)
                if b_ > a_ and col:
                    GL.glColor4f(*col, 1.0)
                    GL.glDrawElements(GL.GL_TRIANGLES, (b_ - a_) * 3, GL.GL_UNSIGNED_INT, self._idx_ptr(base + a_))
            # faces of the features selected in the feature list: the same as selected faces
            for pid, fis in ((self.feature_sel or {}).get("faces") or {}).items():
                rng = b["ranges"].get(pid)
                if rng is None:
                    continue
                base, m, _color = rng
                GL.glColor4f(*theme.SELECT, 1.0)
                for fi in fis:
                    if fi < len(m.face_ranges):
                        a_, b_ = m.face_ranges[fi]
                        if b_ > a_:
                            GL.glDrawElements(GL.GL_TRIANGLES, (b_ - a_) * 3, GL.GL_UNSIGNED_INT,
                                              self._idx_ptr(base + a_))
            self._unbind_batch()
            self._use_shiny(False)
        elif self.preview:
            self._draw_preview()                         # (a feature making the first part)
        GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
        GL.glDisable(GL.GL_LIGHTING)

        # ---- edges (one draw call), then highlighted ones
        GL.glLineWidth(1.4)
        GL.glColor3f(*theme.EDGE)
        if b is not None:
            fade = self._fading()
            self._draw_model_edges((lambda pid: pid not in fade) if fade else None)
        hl = [pk for pk in list(self.selection) + ([self.hover] if self.hover is not None else []) if pk.kind == "edge"]
        if hl:
            meshes = {pid: m for pid, m, _ in self.parts}
            for pk in hl:
                m = meshes.get(pk.key[0])
                col = self._sel_color(pk)
                if m is None or not col or pk.key[1] >= len(m.edge_polys):
                    continue
                GL.glLineWidth(4.0)
                GL.glColor3f(*col)
                GL.glDepthRange(0, 0.99999)
                self._draw_polyline(m.edge_polys[pk.key[1]])
                GL.glDepthRange(0, 1)
        GL.glLineWidth(1.4)

        # ---- the face or part under the mouse: an outline of its edges (Onshape-style), so it can't be mistaken
        # for a selected face, which is filled
        outline = self._hover_outline()
        if outline:
            GL.glLineWidth(4.0)
            GL.glColor3f(*theme.HOVER)
            GL.glDepthRange(0, 0.99998)
            for poly in outline:
                self._draw_polyline(poly)
            GL.glDepthRange(0, 1)
            GL.glLineWidth(1.4)
        # Tab / Select other… may point at something hidden behind a face: show it through the model, dashed
        if self.hover_xray and self.hover is not None and self.hover.kind in ("face", "part", "edge"):
            polys = outline
            if self.hover.kind == "edge":
                m = next((m for pid, m, _ in self.parts if pid == self.hover.key[0]), None)
                ei = self.hover.key[1]
                polys = [m.edge_polys[ei]] if m is not None and ei < len(m.edge_polys) else None
            if polys:
                GL.glDisable(GL.GL_DEPTH_TEST)
                GL.glEnable(GL.GL_LINE_STIPPLE)
                GL.glLineStipple(2, 0x0F0F)
                GL.glLineWidth(3.0)
                GL.glColor3f(*theme.HOVER)
                for poly in polys:
                    self._draw_polyline(poly)
                GL.glDisable(GL.GL_LINE_STIPPLE)
                GL.glEnable(GL.GL_DEPTH_TEST)
                GL.glLineWidth(1.4)

        # ---- hovered / selected vertices as dots
        hv = [pk for pk in list(self.selection) + ([self.hover] if self.hover is not None else [])
              if pk.kind == "vertex"]
        if hv:
            meshes = {pid: m for pid, m, _ in self.parts}
            GL.glPointSize(9.0)
            GL.glDepthRange(0, 0.99999)
            GL.glBegin(GL.GL_POINTS)
            for pk in hv:
                m = meshes.get(pk.key[0])
                col = self._sel_color(pk)
                if m is None or not col or pk.key[1] >= len(m.vertices):
                    continue
                GL.glColor3f(*col)
                GL.glVertex3f(*[float(c) for c in m.vertices[pk.key[1]]])
            GL.glEnd()
            GL.glDepthRange(0, 1)

        hs = [pk for pk in list(self.selection) + ([self.hover] if self.hover is not None else [])
              if pk.kind == "sketch_point"]
        if hs:
            pos = dict(zip(self._sketch_points()[1], self._sketch_points()[0]))
            GL.glPointSize(9.0)
            GL.glDepthRange(0, 0.99999)
            GL.glBegin(GL.GL_POINTS)
            for pk in hs:
                col = self._sel_color(pk)
                if col and pk.key in pos:
                    GL.glColor3f(*col)
                    GL.glVertex3f(*[float(c) for c in pos[pk.key]])
            GL.glEnd()
            GL.glDepthRange(0, 1)

        # ---- the feature picked in the feature list: its faces tinted, their edges and sketch curves outlined
        fh = self.feature_hl
        if fh:
            col = theme.HOVER
            b = self._batch
            if fh.get("faces") and b is not None and b["ntri"]:
                GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
                GL.glPolygonOffset(0.3, 0.3)
                GL.glDepthMask(GL.GL_FALSE)
                self._bind_batch(colors=False)
                GL.glDisableClientState(GL.GL_NORMAL_ARRAY)
                GL.glColor4f(*col, 0.35)
                for pid, fis in fh["faces"].items():
                    rng = b["ranges"].get(pid)
                    if rng is None:
                        continue
                    base, m, _c = rng
                    for fi in fis:
                        if fi < len(m.face_ranges):
                            a_, b_ = m.face_ranges[fi]
                            if b_ > a_:
                                GL.glDrawElements(GL.GL_TRIANGLES, (b_ - a_) * 3, GL.GL_UNSIGNED_INT,
                                                  self._idx_ptr(base + a_))
                self._unbind_batch()
                GL.glDepthMask(GL.GL_TRUE)
                GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
            meshes = {pid: m for pid, m, _ in self.parts}
            GL.glLineWidth(3.0)
            GL.glColor3f(*col)
            GL.glDepthRange(0, 0.99999)
            for pid, eis in (fh.get("edges") or {}).items():
                m = meshes.get(pid)
                if m is None:
                    continue
                for ei in eis:
                    if ei < len(m.edge_polys):
                        self._draw_polyline(m.edge_polys[ei])
            GL.glDepthRange(0, 1)
            if fh.get("polys"):
                GL.glDisable(GL.GL_DEPTH_TEST)
                GL.glLineWidth(2.6)
                for poly in fh["polys"]:
                    self._draw_polyline(poly)
                GL.glEnable(GL.GL_DEPTH_TEST)
            GL.glLineWidth(1.4)
        if self.feature_sel and self.feature_sel.get("polys"):
            # a selected sketch's curves (or plane outline) in the selection colour
            GL.glDisable(GL.GL_DEPTH_TEST)
            GL.glLineWidth(3.0)
            GL.glColor3f(*theme.SELECT)
            for poly in self.feature_sel["polys"]:
                self._draw_polyline(poly)
            GL.glEnable(GL.GL_DEPTH_TEST)
            GL.glLineWidth(1.4)

        # ---- section caps (solid faces where the plane cuts)
        if self.section is not None:
            GL.glDisable(GL.GL_CLIP_PLANE0)
            caps = self._section_cap_meshes()
            GL.glEnable(GL.GL_LIGHTING)
            GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
            GL.glPolygonOffset(-1.0, -1.0)
            for pid, meshes in caps.items():
                base = next((c for p_, _m, c in self.parts if p_ == pid), (0.7, 0.7, 0.7))
                col = tuple(0.55 * x + 0.45 * y for x, y in zip(base, (0.95, 0.55, 0.20)))
                GL.glColor4f(*col, 1.0)
                for m in meshes:
                    self._draw_mesh(m)
            GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
            GL.glDisable(GL.GL_LIGHTING)
            GL.glLineWidth(1.6)
            GL.glColor3f(*theme.EDGE)
            for meshes in caps.values():
                for m in meshes:
                    for poly in m.edge_polys:
                        self._draw_polyline(poly)
            GL.glLineWidth(1.4)

        # ---- sketches (not being edited)
        GL.glDepthRange(0, 0.9995)
        for fid, sr, meshes in self.sketches:
            if self.sketcher and self.sketcher.fid == fid:
                continue
            sk = sr.sketch
            helpers = sk.helper_ids()
            for eid, e in sk.entities.items():
                if eid in helpers:
                    continue
                pk = Pick("sketch_line", (fid, eid))
                col = self._sel_color(pk) or (theme.SKETCH_CONSTRUCTION if e.get("construction") else theme.SKETCH_REMOTE)
                if e.get("construction"):
                    GL.glEnable(GL.GL_LINE_STIPPLE)
                    GL.glLineStipple(2, 0x0F0F)
                GL.glLineWidth(3.5 if col in (theme.SELECT, theme.HOVER) else 1.6)
                GL.glColor3f(*col)
                if e["type"] == "point":
                    pts = sk.polyline(eid)
                    GL.glPointSize(6)
                    GL.glBegin(GL.GL_POINTS)
                    GL.glVertex3f(*sr.plane.to_world(*pts[0]))
                    GL.glEnd()
                else:
                    for pts in sk.polylines(eid):
                        self._draw_polyline([sr.plane.to_world(u, v) for u, v in pts])
                GL.glDisable(GL.GL_LINE_STIPPLE)
        GL.glDepthRange(0, 1)

        if self.xray_sketches:
            self._draw_xray_sketches()

        if self.sim_view is not None:
            self._draw_sim_view()

        # ---- dialog selections (drawn on top of the preview)
        if self.overlays:
            GL.glDepthRange(0, 0.998)
            dots = []
            for key, (kind, g) in self.overlays:
                hov = key is not None and self.hover is not None and self.hover.kind == "overlay" \
                    and self.hover.key == key
                own = (self.overlay_item_colors.get(key) or self.overlay_colors.get(key[0])) \
                    if isinstance(key, tuple) and (self.overlay_colors or self.overlay_item_colors) else None
                col = theme.HOVER if hov else own or theme.SELECT
                if kind == "point":
                    dots.append((g[0], float(g[1]) + (2.0 if hov else 0.0), col if hov or g[2] is None else g[2]))
                elif kind == "mesh":
                    GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
                    GL.glPolygonOffset(-1.0, -1.0)
                    GL.glColor4f(*col, 0.85 if hov else self.pick_fill())
                    self._draw_mesh(g)
                    GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
                    GL.glLineWidth(2.0)
                    GL.glColor3f(*col)
                    for poly in g.edge_polys:
                        self._draw_polyline(poly)
                else:
                    GL.glLineWidth(4.0)
                    GL.glColor3f(*col)
                    self._draw_polyline(g)
            if dots:
                # dots last and over everything, each with a dark rim so it shows on a highlighted curve too
                GL.glDisable(GL.GL_DEPTH_TEST)
                for at, size, rgb in dots:
                    for px, c in ((size + 3.0, theme.EDGE), (size, rgb)):
                        GL.glPointSize(px)
                        GL.glColor3f(*c)
                        GL.glBegin(GL.GL_POINTS)
                        GL.glVertex3f(*[float(v) for v in at])
                        GL.glEnd()
                GL.glEnable(GL.GL_DEPTH_TEST)
            GL.glDepthRange(0, 1)
            if self.xray_sketches:
                self._draw_xray_picks()
            GL.glLineWidth(1.4)

        # ---- the pick whose row in a selection box is under the mouse: over the model and the other picks
        if self.overlay_focus:
            col = theme.HOVER                            # (one hover colour, in the view and from a box's row: #112)
            for kind, g in self.overlay_focus:
                if kind != "mesh" or not len(g.tris):
                    continue
                GL.glDepthRange(0, 0.997)                # (its face is also drawn as a pick: this one wins)
                GL.glEnable(GL.GL_POLYGON_OFFSET_FILL)
                GL.glPolygonOffset(-2.0, -2.0)
                GL.glColor4f(*col, 0.85)
                self._draw_mesh(g)
                GL.glDisable(GL.GL_POLYGON_OFFSET_FILL)
                GL.glDepthRange(0, 1)
            GL.glDisable(GL.GL_DEPTH_TEST)
            GL.glColor3f(*col)
            for kind, g in self.overlay_focus:
                if kind == "mesh":
                    GL.glLineWidth(3.0)
                    for poly in g.edge_polys:
                        self._draw_polyline(poly)
                elif kind == "poly":
                    GL.glLineWidth(5.0)
                    self._draw_polyline(g)
            for kind, g in self.overlay_focus:
                if kind != "point":
                    continue
                for px, c in ((float(g[1]) + 3.0, theme.EDGE), (float(g[1]), col)):
                    GL.glPointSize(px)
                    GL.glColor3f(*c)
                    GL.glBegin(GL.GL_POINTS)
                    GL.glVertex3f(*[float(v) for v in g[0]])
                    GL.glEnd()
            GL.glEnable(GL.GL_DEPTH_TEST)
            GL.glLineWidth(1.4)

        # ---- a dialog's outlines (a fillet too big to make), over everything so they can be seen
        if self.outlines:
            GL.glDisable(GL.GL_DEPTH_TEST)
            for poly, rgb, width in self.outlines:
                GL.glLineWidth(float(width))
                GL.glColor3f(*rgb)
                self._draw_polyline(poly)
            GL.glEnable(GL.GL_DEPTH_TEST)
            GL.glLineWidth(1.4)

        # ---- translucent things last
        GL.glDepthMask(GL.GL_FALSE)
        for fid, sr, meshes in self.sketches:
            if self.sketcher and self.sketcher.fid == fid and not self.sketcher.show_regions:
                continue
            # the areas picked inside the sketch being edited (for Extrude / Revolve / Sweep from it, #121)
            picked = self.sketcher.area_indices(self) if self.sketcher and self.sketcher.fid == fid and \
                getattr(self.sketcher, "area_picks", None) else ()
            looks = {}                       # areas that look the same are drawn together
            for ri, m in enumerate(meshes):
                col = theme.SELECT if ri in picked else self._sel_color(Pick("region", (fid, ri)))
                look = (*col, 0.75) if col else \
                    (*theme.REGION, 0.42 if (self.sketcher and self.sketcher.fid == fid) else 0.32)
                looks.setdefault(look, []).append(m)
            GL.glDepthRange(0, 0.9993)
            for look, ms in looks.items():
                GL.glColor4f(*look)
                self._draw_mesh(self._joined(ms))
            GL.glDepthRange(0, 1)
        if self.preview_tool is not None:
            GL.glColor4f(0.9, 0.25, 0.2, 0.25)
            self._draw_mesh(self.preview_tool)
        if self.show_planes and self.sketcher is None:
            for key, pl, label, half in self.planes:
                pk = Pick("plane", key)
                col = self._sel_color(pk)
                corners = [pl.to_world(u, v) for u, v in plane_corners(half)]
                GL.glColor4f(*(col or theme.PLANE), 0.45 if col else 0.14)
                GL.glBegin(GL.GL_QUADS)
                for c in corners:
                    GL.glVertex3f(*c)
                GL.glEnd()
                GL.glColor4f(*(col or (0.35, 0.55, 0.85)), 0.9)
                GL.glLineWidth(2.5 if col else 1.0)
                self._draw_polyline(corners, closed=True)
            for key, A, B, _label in getattr(self, "axes", []):       # datum axes: centre lines
                pk = Pick("axis", key)
                col = self._sel_color(pk)
                GL.glEnable(GL.GL_LINE_STIPPLE)
                GL.glLineStipple(3, 0x1C47)                            # dash-dot
                GL.glLineWidth(2.2 if col else 1.4)
                GL.glColor4f(*(col or theme.PLANE), 0.95)
                GL.glBegin(GL.GL_LINES)
                GL.glVertex3f(*A)
                GL.glVertex3f(*B)
                GL.glEnd()
                GL.glDisable(GL.GL_LINE_STIPPLE)
        GL.glDepthMask(GL.GL_TRUE)

        # ---- measured distance
        if self.measure_line is not None and self.sketcher is None:
            a, b = (np.asarray(x, float) for x in self.measure_line)
            GL.glDisable(GL.GL_DEPTH_TEST)
            GL.glEnable(GL.GL_LINE_STIPPLE)
            GL.glLineStipple(2, 0x00FF)
            GL.glLineWidth(2.2)
            GL.glColor3f(0.93, 0.45, 0.10)
            GL.glBegin(GL.GL_LINES)
            GL.glVertex3f(*a)
            GL.glVertex3f(*b)
            GL.glEnd()
            GL.glDisable(GL.GL_LINE_STIPPLE)
            GL.glPointSize(8)
            GL.glBegin(GL.GL_POINTS)
            GL.glVertex3f(*a)
            GL.glVertex3f(*b)
            GL.glEnd()
            GL.glEnable(GL.GL_DEPTH_TEST)

        # ---- highlight meshes (e.g. interference) and mate connectors, on top
        if self.ghosts:
            GL.glDisable(GL.GL_DEPTH_TEST)
            GL.glDepthMask(GL.GL_FALSE)
            for m, rgba in self.ghosts:
                GL.glColor4f(*rgba)
                self._draw_mesh(m)
                GL.glLineWidth(2.0)
                GL.glColor4f(rgba[0] * 0.7, rgba[1] * 0.7, rgba[2] * 0.7, 1.0)
                for poly in m.edge_polys:
                    self._draw_polyline(poly)
            GL.glDepthMask(GL.GL_TRUE)
            GL.glEnable(GL.GL_DEPTH_TEST)
        if self.triads:
            GL.glDisable(GL.GL_DEPTH_TEST)
            for tr in self.triads:
                L_ = self.cam.scale * tr.get("size_px", 34)
                o = np.asarray(tr["o"], float)
                GL.glLineWidth(tr.get("width", 2.6))
                for key, col in (("x", (0.85, 0.2, 0.2)), ("y", (0.2, 0.65, 0.25)), ("z", (0.2, 0.4, 0.95))):
                    if tr.get("color"):
                        col = tuple(0.5 * a + 0.5 * b for a, b in zip(col, tr["color"]))
                    GL.glColor3f(*col)
                    GL.glBegin(GL.GL_LINES)
                    GL.glVertex3f(*o)
                    GL.glVertex3f(*(o + np.asarray(tr[key], float) * L_ * (1.25 if key == "z" else 0.8)))
                    GL.glEnd()
                GL.glPointSize(9)
                GL.glColor3f(*(tr.get("color") or (0.98, 0.62, 0.15)))
                GL.glBegin(GL.GL_POINTS)
                GL.glVertex3f(*o)
                GL.glEnd()
            GL.glEnable(GL.GL_DEPTH_TEST)

        # ---- origin triad (unless hidden with its eye in the feature list, #92)
        if self._thumb:
            return
        GL.glDisable(GL.GL_DEPTH_TEST)
        if not self.hide_origin:
            L = self.cam.scale * 28
            GL.glLineWidth(2)
            for d, col in (((1, 0, 0), (0.85, 0.2, 0.2)), ((0, 1, 0), (0.2, 0.65, 0.25)),
                           ((0, 0, 1), (0.2, 0.4, 0.9))):
                GL.glColor3f(*col)
                GL.glBegin(GL.GL_LINES)
                GL.glVertex3f(0, 0, 0)
                GL.glVertex3f(*(np.array(d) * L))
                GL.glEnd()
            GL.glPointSize(5)
            GL.glColor3f(0.25, 0.27, 0.3)
            GL.glBegin(GL.GL_POINTS)
            GL.glVertex3f(0, 0, 0)
            GL.glEnd()

        # ---- active sketch
        if self.sketcher:
            self.sketcher.draw_gl(self)
        GL.glLineWidth(1)

    # ------------------------------------------------------------------ view cube (see viewcube.py)
    def _cube_pick(self, x, y):
        return self.cube.pick(self.cam, self.width(), x, y)

    def _cube_click(self, key):
        if not key:
            return
        if key == "menu":
            from PySide6.QtWidgets import QMenu
            m = QMenu(self)
            if self.cube_menu_hook is not None:
                self.cube_menu_hook(m)
            else:
                for name in ("Isometric", "Front", "Back", "Left", "Right", "Top", "Bottom"):
                    m.addAction(name, lambda _=False, n=name: self.set_standard_view(n))
                m.addSeparator()
                m.addAction("Zoom to fit", lambda: self.fit())
            r = self.cube.menu_rect(self.width())
            m.exec(self.mapToGlobal(QPoint(int(r.left()), int(r.bottom()) + 2)))
            return
        tv = self.cube.target_view(self.cam, key)
        if tv is not None:
            # turn about the origin / model centre (per the Rotate-around setting), not the middle of the screen
            pivot = np.zeros(3) if self.orbit_mode == "origin" else self.orbit_pivot(-1e6, -1e6)
            self.rotate_view_about(tv[0], tv[1], pivot)

    # ================================================================== overlay
    def _draw_overlay(self, p: QPainter):
        f = QFont()
        f.setPixelSize(11)
        p.setFont(f)
        # rotation centre while orbiting
        if self._orbiting and self._pivot is not None:
            sp = self.cam.to_screen(np.asarray(self._pivot, float))
            c = QPointF(float(sp[0]), float(sp[1]))
            p.setPen(QPen(QColor(255, 255, 255, 220), 4))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(c, 7, 7)
            p.setPen(QPen(QColor(31, 111, 209), 2))
            p.drawEllipse(c, 7, 7)
            p.setBrush(QColor(31, 111, 209))
            p.drawEllipse(c, 2.2, 2.2)
        # plane labels
        if self.show_planes and self.sketcher is None:
            for key, pl, label, half in self.planes:
                if not label:
                    continue
                u0, _u1, _v0, v1 = plane_rect(half)
                corner = pl.to_world(u0, v1)
                s = self.cam.to_screen(corner)
                col = QColor(theme.PLANE_LABEL)
                hidden_cache = self.__dict__.setdefault("_label_hidden", {})
                moving = self._orbiting or self._anim is not None
                if moving and label in hidden_cache:
                    behind = hidden_cache[label]             # the view is moving: skip the ray test this frame
                else:
                    hit = self.surface_point(s[0] + 4, s[1] + 10) if self.parts else None
                    behind = hit is not None and self.cam.to_view(hit)[2] > self.cam.to_view(corner)[2] + 1e-6
                    hidden_cache[label] = behind
                if behind:
                    col.setAlpha(55)            # the label is behind a part: just a hint of it
                p.setPen(col)
                p.drawText(QPointF(s[0] + 4, s[1] + 14), label)
        # corner handles of the one selected plane: drag one to resize it
        for i, c, sx, sy in self._plane_handles():
            dr = self._plane_drag
            big = self._plane_handle_hover == (i, c) or (dr is not None and (dr["i"], dr["corner"]) == (i, c))
            p.setPen(QPen(QColor(theme.ACCENT), 1.5))
            p.setBrush(QColor(theme.ACCENT) if big else QColor("white"))
            r = 6.0 if big else 4.5
            p.drawEllipse(QPointF(sx, sy), r, r)
            p.setBrush(Qt.NoBrush)
        # view cube
        self.cube.hover = getattr(self, "_cube_hover", None)
        self.cube.draw(p, self.cam, self.width())
        f.setBold(False)
        p.setFont(f)
        if self.sketcher:
            self.sketcher.draw_overlay(self, p)
        if self._box is not None:
            boxsel.draw_box(p, self._box)
        self._draw_manipulators(p)
        if self.drag_handler is not None and hasattr(self.drag_handler, "draw_overlay") and not self._thumb_on():
            self.drag_handler.draw_overlay(p)
        self._draw_scale_bar(p)
        if self.status_text:
            f.setPixelSize(12)
            p.setFont(f)
            warn = self.status_text.startswith("⚠")
            if warn:
                f.setBold(True)
                p.setFont(f)
            p.setPen(QColor(theme.ERROR) if warn else QColor(theme.TEXT_MUTED))
            p.drawText(QRectF(12, self.height() - 26, self.width() - 24, 18), Qt.AlignLeft | Qt.AlignVCenter, self.status_text)

    # ------------------------------------------------------------------ section view
    def set_section(self, plane):
        self.section = plane
        self._section_cache_key = None
        self._segs = None
        self._spts = None
        self.update()

    def _section_cap_meshes(self):
        pl = self.section
        key = (tuple(np.round(pl.origin, 9)), tuple(np.round(pl.normal, 9)),
               tuple((pid, id(self.part_shapes.get(pid))) for pid, _m, _c in self.parts))
        if key != self._section_cache_key:
            out = {}
            for pid, _m, _c in self.parts:
                shape = self.part_shapes.get(pid)
                if shape is None:
                    continue
                fs = K.section_caps(shape, pl)
                if fs:
                    out[pid] = [K.tessellate(f) for f in fs]
            self._section_meshes = out
            self._section_cache_key = key
        return self._section_meshes

    def _kept(self, pts):
        """Boolean mask: which world points survive the section cut."""
        if self.section is None:
            return np.ones(len(pts), bool)
        return (np.asarray(pts) - self.section.origin) @ self.section.normal <= 1e-9

    # ------------------------------------------------------------------ drag arrows
    def _manip_screen(self, m):
        o = np.asarray(m["origin"], float)
        d = np.asarray(m["dir"], float)
        base = self.cam.to_screen(o)[:2]
        tip = self.cam.to_screen(o + d * m["value"])[:2]
        sd = self.cam.to_screen(o + d)[:2] - base
        n = np.linalg.norm(sd)
        sd = sd / n if n > 1e-9 else np.array([0.0, -1.0])
        if m["value"] < 0:
            sd = -sd
        return base, tip, sd

    def _draw_manipulators(self, p: QPainter):
        for i, m in enumerate(self.manipulators):
            base, tip, sd = self._manip_screen(m)
            active = self._manip_hover == i or (self._manip_drag and self._manip_drag["i"] == i)
            col = QColor(theme.HOVER[0] * 255, theme.HOVER[1] * 255, theme.HOVER[2] * 255) if active \
                else QColor(theme.ACCENT)
            p.setPen(QPen(col, 2.5, Qt.DashLine))
            p.drawLine(QPointF(*base), QPointF(*tip))
            # arrow head pointing along the drag direction
            q = np.array([-sd[1], sd[0]])
            head = [tip + sd * 22, tip + q * 9, tip - q * 9]
            p.setPen(QPen(col.darker(130), 1))
            p.setBrush(col)
            p.drawPolygon(QPolygonF([QPointF(*h) for h in head]))
            p.setBrush(Qt.NoBrush)
            if m.get("label"):
                f = QFont()
                f.setPixelSize(12)
                f.setBold(True)
                p.setFont(f)
                txt = m["label"]
                r = QRectF(tip[0] + sd[0] * 30 - 34, tip[1] + sd[1] * 30 - 10, 68, 20)
                p.setPen(QPen(col, 1))
                p.setBrush(QColor(255, 255, 255, 235))
                p.drawRoundedRect(r, 3, 3)
                p.setPen(QColor(theme.TEXT))
                p.drawText(r, Qt.AlignCenter, txt)
                p.setBrush(Qt.NoBrush)

    def _manip_hit(self, x, y):
        for i, m in enumerate(self.manipulators):
            base, tip, sd = self._manip_screen(m)
            centre = tip + sd * 10
            if np.hypot(centre[0] - x, centre[1] - y) < 16:
                return i
        return None

    def _manip_param(self, m, x, y):
        """Distance along the arrow's line closest to the mouse ray."""
        o, d = self.cam.ray(x, y)
        P = np.asarray(m["origin"], float)
        D = np.asarray(m["dir"], float)
        w0 = P - o
        a, b, c = D @ D, D @ d, d @ d
        den = a * c - b * b
        if abs(den) < 1e-9:
            return None
        return (b * (d @ w0) - c * (D @ w0)) / den

    def _draw_scale_bar(self, p: QPainter):
        """A map-style scale bar so sizes on screen are easy to judge."""
        from .. import units as U
        target_px = 120
        f = U.factor()                                  # a round length in the document's unit
        raw = target_px * self.cam.scale / f
        mag = 10 ** np.floor(np.log10(raw))
        length = mag
        for m in (1, 2, 5, 10):
            if m * mag <= raw:
                length = m * mag
        px = length * f / self.cam.scale
        x0 = 16
        y0 = self.height() - (46 if self.status_text else 22)
        dark = QColor(theme.OVERLAY_TEXT)
        p.setPen(QPen(dark, 2))
        p.drawLine(QPointF(x0, y0), QPointF(x0 + px, y0))
        p.drawLine(QPointF(x0, y0 - 5), QPointF(x0, y0 + 1))
        p.drawLine(QPointF(x0 + px, y0 - 5), QPointF(x0 + px, y0 + 1))
        p.drawLine(QPointF(x0 + px / 2, y0 - 3), QPointF(x0 + px / 2, y0))
        f = QFont()
        f.setPixelSize(11)
        f.setBold(True)
        p.setFont(f)
        if U.unit() == "mm":
            label = (f"{length / 1000:g} m" if length >= 1000 else
                     f"{length:g} mm" if length >= 1 else f"{length * 1000:g} µm")
        else:
            label = f"{length:g} {U.unit()}"
        p.drawText(QPointF(x0 + px + 8, y0 + 4), label)

    # ================================================================== picking
    DEFAULT_KINDS = ("vertex", "sketch_point", "face", "edge", "region", "plane", "axis", "sketch_line")

    def _allowed(self, kind):
        if self.select_filter is not None:          # a feature dialog asked for specific kinds
            return kind in self.select_filter
        if self.user_filter is not None:            # the selection-type dropdown
            return kind in self.user_filter
        return kind in self.DEFAULT_KINDS

    def _ray_parts(self, o, d, margin=0.0):
        """Parts whose bounding box the pick ray passes through (or within `margin` of) — so picking only
        tests the triangles of parts actually under the cursor."""
        # all parts' boxes as two arrays (rebuilt when the scene changes): one vectorised slab test
        key = (id(self.parts), len(self.parts), id(self._part_boxes))
        bx = getattr(self, "_box_arrays", None)
        if bx is None or bx[0] != key:
            items = [(pid, m) for pid, m, _ in self.parts if pid in self._part_boxes]
            LO = np.array([self._part_boxes[pid][0] for pid, _m in items], float).reshape(-1, 3)
            HI = np.array([self._part_boxes[pid][1] for pid, _m in items], float).reshape(-1, 3)
            bx = self._box_arrays = (key, items, LO, HI)
        _k, items, LO, HI = bx
        if not items:
            return []
        with np.errstate(divide="ignore", invalid="ignore"):
            inv = 1.0 / d
            t1, t2 = (LO - margin - o) * inv, (HI + margin - o) * inv
            t1 = np.where(np.isnan(t1), -np.inf, t1)
            t2 = np.where(np.isnan(t2), np.inf, t2)
            tmin = np.max(np.minimum(t1, t2), axis=1)
            tmax = np.min(np.maximum(t1, t2), axis=1)
        hit = tmax >= np.maximum(tmin, 0.0)
        return [items[i] for i in np.nonzero(hit)[0]]

    def _segments_near(self, o, d):
        """Edge segments of the parts near the pick ray, plus all sketch segments."""
        A, B, owner = [], [], []
        margin = self.cam.scale * 10
        for pid, m in self._ray_parts(o, d, margin):
            segs = self._part_segs.get(pid)
            if segs is None:
                a_, b_, ow = [], [], []
                for ei, poly in enumerate(m.edge_polys):
                    if len(poly) >= 2:
                        a_.append(poly[:-1])
                        b_.append(poly[1:])
                        ow += [("edge", (pid, ei))] * (len(poly) - 1)
                segs = (np.vstack(a_).astype(np.float64), np.vstack(b_).astype(np.float64), ow) if a_ else None
                self._part_segs[pid] = segs
            if segs is not None:
                A.append(segs[0])
                B.append(segs[1])
                owner += segs[2]
        sA, sB, sO = self._segments()
        if len(sO):
            A.append(sA)
            B.append(sB)
            owner += sO
        if not A:
            return np.zeros((0, 3)), np.zeros((0, 3)), []
        return np.vstack(A), np.vstack(B), owner

    def _segments(self):
        """Sketch-curve segments (part edges are handled per part, see _segments_near)."""
        if self._segs is None:
            A, B, owner = [], [], []
            for fid, sr, _ in self.sketches:
                if self.sketcher and self.sketcher.fid == fid:
                    continue
                helpers = sr.sketch.helper_ids()
                for eid, e in sr.sketch.entities.items():
                    if e["type"] == "point" or eid in helpers:
                        continue
                    for poly in sr.sketch.polylines(eid, 32):
                        if len(poly) < 2:
                            continue
                        pts = np.array([sr.plane.to_world(u, v) for u, v in poly], np.float32)
                        A.append(pts[:-1])
                        B.append(pts[1:])
                        owner += [("sketch_line", (fid, eid))] * (len(pts) - 1)
            if A:
                self._segs = (np.vstack(A).astype(np.float64), np.vstack(B).astype(np.float64), owner)
            else:
                self._segs = (np.zeros((0, 3)), np.zeros((0, 3)), [])
        return self._segs

    def _sketch_points(self):
        """World positions of the points of the shown sketches (line ends, centres, sketch points):
        (ndarray N×3, [(fid, point id)])."""
        if getattr(self, "_spts", None) is None:
            P, owner = [], []
            for fid, sr, _ in self.sketches:
                if self.sketcher and self.sketcher.fid == fid:
                    continue
                sk = sr.sketch
                helpers = sk.helper_ids()
                ids = []
                for eid, e in sk.entities.items():
                    if eid in helpers or e["type"] == "text":
                        continue
                    ids += [e[k] for k in ("p1", "p2", "c", "p") if k in e]
                for ptid in dict.fromkeys(ids):
                    if ptid in sk.points:
                        P.append(sr.plane.to_world(*sk.points[ptid]))
                        owner.append((fid, ptid))
            self._spts = (np.array(P, float).reshape(-1, 3), owner)
        return self._spts

    # ------------------------------------------------------------------ plane corner handles
    def _handle_planes(self):
        """Indices (in self.planes) of the planes whose corner handles show: every selected plane, as in Onshape,
        whatever else is selected with them."""
        if self.sketcher is not None or not self.show_planes or self.on_plane_resized is None:
            return []
        keys = {pk.key for pk in self.selection if pk.kind == "plane"}
        if self._plane_drag is not None:
            keys.add(self._plane_drag["key"])
        if not keys or not self.can_resize_planes():
            return []
        return [i for i, (k, *_r) in enumerate(self.planes) if k in keys]

    def _plane_handles(self):
        """[(plane index, corner 0-3, screen x, screen y)] for the corners of the selected planes."""
        out = []
        for i in self._handle_planes():
            _key, pl, _label, size = self.planes[i]
            for c, (u, v) in enumerate(plane_corners(size)):
                sx, sy = self.cam.to_screen(pl.to_world(u, v))[:2]
                out.append((i, c, float(sx), float(sy)))
        return out

    def _plane_handle_hit(self, x, y):
        """(plane index, corner) of the handle under the mouse — the nearest, when several overlap — or None."""
        best = None
        for i, c, sx, sy in self._plane_handles():
            d = math.hypot(sx - x, sy - y)
            if d < 9 and (best is None or d < best[0]):
                best = (d, (i, c))
        return best[1] if best else None

    def _start_plane_drag(self, x, y):
        hit = self._plane_handle_hit(x, y)
        if hit is None:
            return False
        i, c = hit
        key, pl, label, size = self.planes[i]
        self._plane_drag = {"i": i, "key": key, "corner": c, "rect": list(plane_rect(size)), "moved": False}
        return True

    def _drag_plane(self, x, y, fine=False):
        dr = self._plane_drag
        key, pl, label, _size = self.planes[dr["i"]]
        w = self.ray_plane(x, y, pl)
        if w is None:
            return
        u, v = pl.to_local(w)
        step = 0.0 if fine else self._nice_step()
        if step:
            u, v = round(u / step) * step, round(v / step) * step
        u0, u1, v0, v1 = dr["rect"]
        least = max(self.cam.scale * 12, 1e-3)               # never smaller than a few pixels across
        c = dr["corner"]                                     # 0 (u0,v0) 1 (u1,v0) 2 (u1,v1) 3 (u0,v1)
        if c in (0, 3):
            u0 = min(u, u1 - least)
        else:
            u1 = max(u, u0 + least)
        if c in (0, 1):
            v0 = min(v, v1 - least)
        else:
            v1 = max(v, v0 + least)
        dr["rect"] = [u0, u1, v0, v1]
        dr["moved"] = True
        self.planes[dr["i"]] = (key, pl, label, tuple(dr["rect"]))
        self.update()

    def _end_plane_drag(self):
        dr, self._plane_drag = self._plane_drag, None
        if dr and dr["moved"] and self.on_plane_resized is not None:
            self.on_plane_resized(dr["key"], tuple(dr["rect"]))
        self.update()

    def _nice_step(self):
        raw = self.cam.scale * 6                              # about 6 px a step
        mag = 10 ** math.floor(math.log10(max(raw, 1e-9)))
        for m in (1, 2, 5, 10):
            if m * mag >= raw:
                return float(m * mag)
        return float(10 * mag)

    def pick(self, x, y, kinds=None, skip=None) -> Pick | None:
        """What is under (x, y). `skip(pick)`: True for picks to pass over, to what's next under the mouse (a
        locked selection box's own picks, #112)."""
        allowed = (lambda k: k in kinds) if kinds is not None else self._allowed
        skip = skip or (lambda _pk: False)
        o, d = self.cam.ray(x, y)
        if self.overlays and kinds is None:
            hit = self._pick_overlay(x, y, o, d)
            if hit is not None:
                return hit
        best_face = (np.inf, None)
        hiding_t = np.inf             # the nearest face that hides what's behind it (edges, sketch lines, points)
        part_ok = allowed("part")
        if allowed("face") or part_ok or allowed("edge") or allowed("vertex"):
            for pid, m in self._ray_parts(o, d):
                t, ti = _ray_tris(o, d, m.verts, m.tris) if self.section is None else \
                    _ray_tris_kept(o, d, m.verts, m.tris, self._kept)
                cand = Pick("part", (pid,)) if part_ok and not allowed("face") else \
                    Pick("face", (pid, int(m.tri_face[ti]))) if np.isfinite(t) else None
                if t < best_face[0] and not skip(cand):
                    best_face = (t, cand)
                if t < hiding_t:
                    # (while a feature is open these are the parts before it: what it makes doesn't hide a sketch
                    # line inside it, which you can see through it, #93)
                    hiding_t = t
        face_z = self.cam.view_z_of_t(hiding_t, d) if np.isfinite(hiding_t) else -np.inf
        tol_z = self.cam.scale * 3 + 1e-6

        # vertices: the nearest corner (or sketch point) within a few pixels of the cursor, on the visible side
        best_v = (9.0, None)
        if allowed("vertex"):
            for pid, m in self._ray_parts(o, d, self.cam.scale * 10):
                V = getattr(m, "vertices", None)
                if V is None or len(V) == 0:
                    continue
                S = self.cam.to_screen(np.asarray(V, float))
                dv = np.hypot(S[:, 0] - x, S[:, 1] - y)
                for i in np.argsort(dv)[:3]:
                    if dv[i] >= best_v[0]:
                        break
                    if S[i, 2] >= face_z - tol_z * 4 and not skip(Pick("vertex", (pid, int(i)))):
                        best_v = (float(dv[i]), Pick("vertex", (pid, int(i))))
                        break
        if allowed("sketch_point"):
            P, owner = self._sketch_points()
            if len(P):
                S = self.cam.to_screen(P)
                dv = np.hypot(S[:, 0] - x, S[:, 1] - y)
                hid = S[:, 2] < face_z - tol_z * 4                 # hidden behind a face: not this one,
                if self.xray_pick:                                 # unless the active box picks in its sketch
                    hid &= ~np.array([o_[0] in self.xray_pick for o_ in owner], bool)
                dv[hid] = np.inf
                i = int(np.argmin(dv))
                if dv[i] < best_v[0]:
                    best_v = (float(dv[i]), Pick("sketch_point", owner[i]))
        if best_v[1] is not None:
            return best_v[1]

        # edges & sketch lines (screen-space proximity)
        want_edge = allowed("edge")
        want_sl = allowed("sketch_line")
        if want_edge or want_sl:
            A, B, owner = self._segments_near(o, d)
            if len(owner):
                sa = self.cam.to_screen(A)
                sb = self.cam.to_screen(B)
                dist, t = _seg_dist(x, y, sa[:, :2], sb[:, :2])
                z = sa[:, 2] + t * (sb[:, 2] - sa[:, 2])
                order = np.argsort(dist)
                kept_a = self._kept(A) if self.section is not None else None
                for i in order[:40]:
                    if dist[i] > 7:
                        break
                    kind, key = owner[i]
                    if kept_a is not None and kind == "edge" and not kept_a[i]:
                        continue
                    if kind == "edge" and not want_edge:
                        continue
                    if kind == "sketch_line" and not want_sl:
                        continue
                    if z[i] < face_z - tol_z * 4 and not (kind == "sketch_line" and self._xray(key)):
                        continue      # an edge or sketch line hidden behind a face
                    if skip(Pick(kind, key)):
                        continue
                    return Pick(kind, key)

        # sketch regions (they lie on top of faces when sketching on a face)
        if allowed("region"):
            best = (np.inf, None)
            for fid, sr, meshes in self.sketches:
                if self.sketcher and self.sketcher.fid == fid:
                    continue
                for ri, m in enumerate(meshes):
                    tt, _ = _ray_tris(o, d, m.verts, m.tris)
                    # (one the active box picks in counts even behind a face: it is drawn through it)
                    if tt < best[0] and (fid in self.xray_pick or np.isfinite(tt) and
                                         self.cam.view_z_of_t(tt, d) >= face_z - tol_z * 4):
                        best = (tt, Pick("region", (fid, ri)))
            if best[1] is not None:
                return best[1]

        # planes win when they're in front of, or level with, the nearest face
        plane_hit = (np.inf, None)
        if allowed("plane") and self.show_planes and self.sketcher is None:
            for key, pl, label, half in self.planes:
                denom = d @ pl.normal
                if abs(denom) < 1e-9:
                    continue
                tt = ((pl.origin - o) @ pl.normal) / denom
                if tt <= 0:
                    continue
                u, v = pl.to_local(o + tt * d)
                u0, u1, v0, v1 = plane_rect(half)
                if u0 <= u <= u1 and v0 <= v <= v1 and tt < plane_hit[0]:
                    plane_hit = (tt, Pick("plane", key))
        # like Onshape, a plane is what you get only where there's nothing else: a face under the mouse wins even
        # when a plane runs through (or in front of) it — so a part on the origin doesn't give you Front or Right
        if best_face[1] is not None and (allowed("face") or part_ok):
            return best_face[1]
        axis_hit = self._axis_hit(x, y, o, d) if allowed("axis") and self.show_planes and self.sketcher is None \
            else (np.inf, None)
        if plane_hit[1] is not None and plane_hit[0] <= axis_hit[0]:
            return plane_hit[1]
        return axis_hit[1]

    def _axis_hit(self, x, y, o, d):
        """(ray distance, Pick) of the datum axis segment nearest the mouse (within a few px on screen), or
        (inf, None)."""
        best = (np.inf, None)
        for key, A, B, _label in getattr(self, "axes", []):
            A, B = np.asarray(A, float), np.asarray(B, float)
            sa = np.asarray(self.cam.to_screen(A), float)[:2]
            sb = np.asarray(self.cam.to_screen(B), float)[:2]
            ab = sb - sa
            L2 = float(ab @ ab)
            tseg = 0.0 if L2 < 1e-12 else float(np.clip(((np.array([x, y]) - sa) @ ab) / L2, 0, 1))
            if float(np.linalg.norm(sa + ab * tseg - np.array([x, y]))) > 6.0:
                continue
            w0 = o - A
            e = B - A
            a_, b_, c_ = float(d @ d), float(d @ e), float(e @ e)
            dd, ee = float(d @ w0), float(e @ w0)
            den = a_ * c_ - b_ * b_
            tt = max(0.0, -dd / a_) if den < 1e-12 else (b_ * ee - c_ * dd) / den
            if tt > 0 and tt < best[0]:
                best = (float(tt), Pick("axis", key))
        return best

    def pick_all(self, x, y, kinds=None) -> list:
        """Everything selectable under the mouse, for Select other… and Tab: what a click would pick first, then
        points, edges and sketch lines near it, the faces the ray passes through (front to back, hidden ones
        too), sketch regions, and planes."""
        allowed = (lambda k: k in kinds) if kinds is not None else self._allowed
        o, d = self.cam.ray(x, y)
        out = []

        def add(pk):
            if pk is not None and pk not in out:
                out.append(pk)
        add(self.pick(x, y, kinds))
        near = []                                         # (screen distance, pick) of points
        if allowed("vertex"):
            for pid, m in self._ray_parts(o, d, self.cam.scale * 10):
                V = getattr(m, "vertices", None)
                if V is None or len(V) == 0:
                    continue
                S = self.cam.to_screen(np.asarray(V, float))
                dv = np.hypot(S[:, 0] - x, S[:, 1] - y)
                near += [(float(dv[i]), Pick("vertex", (pid, int(i)))) for i in np.nonzero(dv < 9)[0]]
        if allowed("sketch_point"):
            P, owner = self._sketch_points()
            if len(P):
                S = self.cam.to_screen(P)
                dv = np.hypot(S[:, 0] - x, S[:, 1] - y)
                near += [(float(dv[i]), Pick("sketch_point", owner[i])) for i in np.nonzero(dv < 9)[0]]
        for _dist, pk in sorted(near, key=lambda q: q[0]):
            add(pk)
        if allowed("edge") or allowed("sketch_line"):
            A, B, owner = self._segments_near(o, d)
            if len(owner):
                sa, sb = self.cam.to_screen(A), self.cam.to_screen(B)
                dist, _t = _seg_dist(x, y, sa[:, :2], sb[:, :2])
                for i in np.argsort(dist):
                    if dist[i] > 7:
                        break
                    kind, key = owner[i]
                    if allowed(kind):
                        add(Pick(kind, key))
        hits = []                                         # (t, pick) of faces along the ray
        if allowed("face") or allowed("part"):
            for pid, m in self._ray_parts(o, d):
                ts, tris = _ray_tris_all(o, d, m.verts, m.tris)
                seen = set()
                for t, ti in zip(ts, tris):
                    fi = int(m.tri_face[ti])
                    if fi in seen:
                        continue
                    seen.add(fi)
                    hits.append((float(t), Pick("face", (pid, fi)) if allowed("face") else Pick("part", (pid,))))
        if allowed("region"):
            for fid, sr, meshes in self.sketches:
                if self.sketcher and self.sketcher.fid == fid:
                    continue
                for ri, m in enumerate(meshes):
                    tt, _ = _ray_tris(o, d, m.verts, m.tris)
                    if np.isfinite(tt):
                        hits.append((float(tt), Pick("region", (fid, ri))))
        for _t, pk in sorted(hits, key=lambda q: q[0]):
            add(pk)
        if allowed("part"):
            for _t, pk in sorted(hits, key=lambda q: q[0]):
                if pk.kind == "face":
                    add(Pick("part", (pk.key[0],)))
        if allowed("plane") and self.show_planes and self.sketcher is None:
            ph = []
            for key, pl, _label, half in self.planes:
                den = d @ pl.normal
                if abs(den) < 1e-9:
                    continue
                tt = ((pl.origin - o) @ pl.normal) / den
                if tt <= 0:
                    continue
                u, v = pl.to_local(o + tt * d)
                u0, u1, v0, v1 = plane_rect(half)
                if u0 <= u <= u1 and v0 <= v <= v1:
                    ph.append((float(tt), Pick("plane", key)))
            for _t, pk in sorted(ph, key=lambda q: q[0]):
                add(pk)
        if allowed("axis") and self.show_planes and self.sketcher is None:
            ah = []
            for key, A, B, _label in getattr(self, "axes", []):
                _t, pk = (np.inf, None)
                # reuse the screen-distance test from _axis_hit, keeping its ray distance for ordering
                t, pk = self._axis_hit(x, y, o, d) if pk is None else (t, pk)
                if pk is not None and pk.key == key:
                    ah.append((float(t), pk))
            for _t, pk in sorted(ah, key=lambda q: q[0]):
                add(pk)
        return out

    # ------------------------------------------------------------------ Tab: cycle what's under the mouse
    def cycle_at_cursor(self, step=1):
        """Tab (Shift+Tab back): step through everything under the mouse, highlighting each; a click then selects
        the one shown, like Select other… without the list."""
        xy = getattr(self, "_cursor_xy", None)
        if xy is None or self.sketcher is not None:
            return None
        cyc = self._cycle
        if cyc is None or math.hypot(cyc["xy"][0] - xy[0], cyc["xy"][1] - xy[1]) > 3:
            items = self.pick_all(*xy)
            if not items:
                return None
            # the first Tab goes to the second thing: the first is what a click picks anyway
            cyc = self._cycle = {"xy": xy, "items": items, "i": 0}
        cyc["i"] = (cyc["i"] + step) % len(cyc["items"])
        pk = cyc["items"][cyc["i"]]
        self.hover = pk
        self.hover_xray = True
        self.hoverChanged.emit(pk)
        self.status_text = (f"Tab {cyc['i'] + 1} of {len(cyc['items'])}: click to select it "
                            "(Tab / Shift+Tab for the next / previous, move the mouse to stop)")
        self.update()
        return pk

    def _cycle_pick(self, x, y):
        """The item Tab has chosen, if the mouse is still where Tab was pressed."""
        cyc = self._cycle
        if cyc and math.hypot(cyc["xy"][0] - x, cyc["xy"][1] - y) <= 3:
            return cyc["items"][cyc["i"]]
        return None

    def _pick_overlay(self, x, y, o, d):
        best_poly = (6.0, None)
        best_mesh = (np.inf, None)
        best_dot = (9.0, None)                       # (as a sketch point: within a few pixels)
        see = None
        for key, (kind, g) in self.overlays:
            if key is None:
                continue                             # shown only
            if kind == "point":
                sx, sy = self.cam.to_screen(np.asarray([g[0]], float))[0][:2]
                dist = math.hypot(float(sx) - x, float(sy) - y)
                if dist < best_dot[0]:
                    best_dot = (dist, key)
            elif kind == "poly":
                if len(g) < 2:
                    continue
                S = self.cam.to_screen(np.asarray(g, float))
                dist, _ = _seg_dist(x, y, S[:-1, :2], S[1:, :2])
                if dist.min() < best_poly[0]:
                    best_poly = (float(dist.min()), key)
            else:
                t, _ = _ray_tris(o, d, g.verts, g.tris)
                if t < best_mesh[0]:
                    best_mesh = (t, key)
                # (a pick in a sketch seen through the parts, held by the active box: clicked through them too)
                xray = getattr(g, "sketch", None) in self.xray_pick and key[0] == self.overlay_box
                if xray and np.isfinite(t) and (see is None or t < see[0]):
                    see = (t, key)
        if best_dot[1] is not None:
            return Pick("overlay", best_dot[1])
        if best_poly[1] is not None:
            return Pick("overlay", best_poly[1])
        if best_mesh[1] is not None:
            # only if nothing solid is clearly in front of it
            front = np.inf
            for _, m in self._ray_parts(o, d):
                t, _ = _ray_tris(o, d, m.verts, m.tris)
                front = min(front, t)
            if best_mesh[0] <= front + self.cam.scale * 4:
                return Pick("overlay", best_mesh[1])
        if see is not None:
            return Pick("overlay", see[1])     # a pick in a sketch the open feature uses: drawn through the parts
        return None

    def surface_point(self, x, y):
        o, d = self.cam.ray(x, y)
        best = np.inf
        for _, m in self._ray_parts(o, d):
            t, _ = _ray_tris(o, d, m.verts, m.tris)
            best = min(best, t)
        return o + best * d if np.isfinite(best) else None

    def ray_plane(self, x, y, plane: K.Plane):
        o, d = self.cam.ray(x, y)
        denom = d @ plane.normal
        if abs(denom) < 1e-12:
            return None
        t = ((plane.origin - o) @ plane.normal) / denom
        return o + t * d

    # ================================================================== box selection
    def _items_in_rect(self, rect, crossing):
        """Everything selectable (by the current filters) inside a screen rectangle: fully enclosed, or when
        `crossing` also anything partly inside."""
        want = self._allowed
        out = []
        for pid, m, _c in self.parts:
            do_edge, do_face, do_part = want("edge"), want("face"), want("part") and not want("face")
            if want("vertex") and len(m.vertices):
                S = self.cam.to_screen(np.asarray(m.vertices, float))[:, :2]
                for vi in np.nonzero(boxsel.points_in_rect(S, rect))[0]:
                    out.append(Pick("vertex", (pid, int(vi))))
            if not (do_edge or do_face or do_part):
                continue
            if do_edge:
                for ei, poly in enumerate(m.edge_polys):
                    if len(poly) >= 2:
                        S = self.cam.to_screen(np.asarray(poly, float))[:, :2]
                        if boxsel.polyline_selected(S, rect, crossing):
                            out.append(Pick("edge", (pid, ei)))
            if do_face or do_part:
                S = self.cam.to_screen(np.asarray(m.verts, float))[:, :2]
                inside_v = boxsel.points_in_rect(S, rect)
                if do_face:
                    for fi, (a, b) in enumerate(m.face_ranges):
                        if boxsel.mesh_part_selected(S, m.tris[a:b], rect, crossing, inside_v):
                            out.append(Pick("face", (pid, fi)))
                elif boxsel.mesh_part_selected(S, m.tris, rect, crossing, inside_v):
                    out.append(Pick("part", (pid,)))
        if want("sketch_point"):
            P, owner = self._sketch_points()
            if len(P):
                for i in np.nonzero(boxsel.points_in_rect(self.cam.to_screen(P)[:, :2], rect))[0]:
                    out.append(Pick("sketch_point", owner[int(i)]))
        want_sl, want_reg = want("sketch_line"), want("region") and not self.hidden_sketch_regions
        for fid, sr, meshes in self.sketches:
            if want_sl:
                helpers = sr.sketch.helper_ids()
                for eid, e in sr.sketch.entities.items():
                    if e["type"] == "point" or eid in helpers:
                        continue
                    pts = np.array([sr.plane.to_world(u, v) for u, v in sr.sketch.polyline(eid, 32)], float)
                    if len(pts) >= 2 and boxsel.polyline_selected(self.cam.to_screen(pts)[:, :2], rect, crossing):
                        out.append(Pick("sketch_line", (fid, eid)))
            if want_reg:
                for ri, m in enumerate(meshes):
                    S = self.cam.to_screen(np.asarray(m.verts, float))[:, :2]
                    if boxsel.mesh_part_selected(S, m.tris, rect, crossing):
                        out.append(Pick("region", (fid, ri)))
        return out

    def _box_select(self, x0, y0, x1, y1, additive):
        found = self._items_in_rect(boxsel.norm_rect(x0, y0, x1, y1), boxsel.is_crossing(x0, y0, x1, y1))
        keep = list(self.selection) if (additive or self.select_filter is not None) else []
        for pk in found:
            if pk not in keep:
                keep.append(pk)
        self.set_selection(keep)

    # ================================================================== selection api
    def set_selection(self, picks):
        self.selection = list(picks)
        self.selectionChanged.emit()
        self.update()

    def clear_selection(self):
        """Deselect everything — and say so even when nothing was picked here: a feature may be selected in the
        feature list, and a click on empty space (or Esc) clears that too, as in Onshape."""
        self.selection = []
        self.selectionChanged.emit()
        self.update()

    def toggle(self, pick: Pick):
        if pick in self.selection:
            self.selection.remove(pick)
        else:
            self.selection.append(pick)
        self.selectionChanged.emit()
        self.update()

    def _roll_angle(self, x0, y0, x1, y1):
        """How far a drag from (x0, y0) to (x1, y1) went round the screen's centre (radians, anticlockwise), so the
        model follows the mouse round. Close to the centre, where that angle jumps about, sideways movement rolls
        it instead."""
        cx, cy = self.cam.w / 2, self.cam.h / 2
        if math.hypot(x0 - cx, y0 - cy) < 24 or math.hypot(x1 - cx, y1 - cy) < 24:
            return -(x1 - x0) * 0.008
        a = math.atan2(cy - y1, x1 - cx) - math.atan2(cy - y0, x0 - cx)
        return (a + math.pi) % (2 * math.pi) - math.pi

    # ================================================================== events
    def mousePressEvent(self, e):
        self._anim = None
        pos = e.position()
        if self.zoom_window_mode:
            if e.button() == Qt.LeftButton:
                self._press = (pos.x(), pos.y(), e.button())
                self._last = (pos.x(), pos.y())
                self._moved = False
                self._nav = None
                self._box_start, self._box = (pos.x(), pos.y()), None
            else:
                self._end_zoom_window()
            return
        action = navstyles.drag_action(self.nav_style, e.buttons(), e.modifiers())
        if self.sketcher and e.buttons() == Qt.LeftButton:
            action = None                                  # in a sketch the left button draws and selects
        if self._press is not None and e.buttons() != e.button():
            # a second button joins a drag (a chord such as left + middle): switch to what the chord does
            if action is not None:
                self._nav = action
                self._box_start, self._box, self._part_drag = None, None, False
                if action == "orbit" and self._pivot is None:
                    self._pivot = self.orbit_pivot(pos.x(), pos.y())
                elif action == "roll":
                    self._pivot = self.cam.target.copy()
            return
        self._press = (pos.x(), pos.y(), e.button())
        self._last = (pos.x(), pos.y())
        self._moved = False
        self._pivot = None
        self._nav = action
        if action is not None:
            self.remember_view()
        if action == "orbit":
            self._pivot = self.orbit_pivot(pos.x(), pos.y())
        elif action == "roll":
            self._pivot = self.cam.target.copy()           # it turns about the screen's centre: marked there
        if e.button() == Qt.LeftButton and action is not None:
            # this style turns or moves the view with the left button: the cube and drag arrows still work,
            # a click without moving still selects, but a drag doesn't draw a box
            cube = self._cube_pick(pos.x(), pos.y())
            if cube is not None:
                self._press = None
                self._nav = None
                self._cube_click(cube)
                return
            if self._start_plane_drag(pos.x(), pos.y()):
                self._nav = None
                return
            mi = self._manip_hit(pos.x(), pos.y()) if self.manipulators else None
            if mi is not None:
                m = self.manipulators[mi]
                t = self._manip_param(m, pos.x(), pos.y())
                self._manip_drag = {"i": mi, "offset": (t - m["value"]) if t is not None else 0.0}
                self._nav = None
                return
            self._part_drag = False
            self._box_start, self._box = None, None
            return
        if e.button() == Qt.LeftButton:
            cube = self._cube_pick(pos.x(), pos.y())
            if cube is not None:
                self._press = None
                self._cube_click(cube)
                return
            if self._start_plane_drag(pos.x(), pos.y()):
                return
            mi = self._manip_hit(pos.x(), pos.y()) if self.manipulators else None
            if mi is not None:
                m = self.manipulators[mi]
                t = self._manip_param(m, pos.x(), pos.y())
                self._manip_drag = {"i": mi, "offset": (t - m["value"]) if t is not None else 0.0}
                return
            if self.sketcher and self.sketcher.mouse_press(self, pos.x(), pos.y(), e):
                self.update()
                return
            self._part_drag = False
            if self.drag_handler is not None and self.pick_handler is None and \
                    not (e.modifiers() & (Qt.ShiftModifier | Qt.ControlModifier)):
                self._part_drag = bool(self.drag_handler.press(pos.x(), pos.y(), e))
            self._box = None
            self._box_start = (pos.x(), pos.y()) if (not self._part_drag and self.pick_handler is None) else None

    def _update_count_badge(self):
        n = len(self.selection)
        xy = self._cursor_xy
        if n == 0 or xy is None or self.sketcher is not None:
            self.count_badge.hide()
            return
        self.count_badge.setText(str(n))
        self.count_badge.setToolTip("")
        self.count_badge.adjustSize()
        self.count_badge.setMinimumWidth(self.count_badge.height())
        self.count_badge.move(int(xy[0]) + 14, int(xy[1]) + 12)
        self.count_badge.show()
        self.count_badge.raise_()

    def mouseMoveEvent(self, e):
        pos = e.position()
        x, y = pos.x(), pos.y()
        self._cursor_xy = (x, y)
        if self.selection or self.count_badge.isVisible():
            self._update_count_badge()
        if self._last is not None and self._press is not None:
            dx, dy = x - self._last[0], y - self._last[1]
            if abs(x - self._press[0]) + abs(y - self._press[1]) > 3:
                self._moved = True
            btn = self._press[2]
            if btn == Qt.LeftButton and self._plane_drag is not None:
                if self._moved:
                    self._drag_plane(x, y, fine=bool(e.modifiers() & Qt.ShiftModifier))
                self._last = (x, y)
                return
            if btn == Qt.LeftButton and self._manip_drag is not None:
                md = self._manip_drag
                m = self.manipulators[md["i"]]
                # only once it's really dragged (a click flips it instead), and not an arrow that can't stretch
                t = self._manip_param(m, x, y) if self._moved and m.get("drag", True) else None
                if t is not None:
                    v = t - md["offset"]
                    step = m.get("snap", 0.0)
                    if step and not (e.modifiers() & Qt.ShiftModifier):
                        v = round(v / step) * step
                    if m.get("min") is not None:
                        v = max(v, m["min"])
                    if abs(v) < 1e-6:
                        v = 1e-3 if m["value"] >= 0 else -1e-3
                    if v != m["value"]:
                        m["value"] = v
                        m["on_drag"](v)
                self._last = (x, y)
                self.update()
                return
            if self.zoom_window_mode and self._box_start is not None:
                if self._moved:
                    self._box = (self._box_start[0], self._box_start[1], x, y)
                self._last = (x, y)
                self.update()
                return
            if self._nav is not None:
                if self._nav == "orbit":
                    if self._moved:
                        if self.turntable:
                            self.cam.orbit_turntable(dx, dy, self._pivot)
                        else:
                            self.cam.orbit(dx, dy, self._pivot)
                        self._orbiting = True
                elif self._nav == "roll":                    # the model turns with the mouse round the centre
                    if self._moved:
                        self.cam.roll(self._roll_angle(x - dx, y - dy, x, y))
                        self._orbiting = True
                elif self._nav == "pan":
                    self.cam.pan(dx, dy)
                elif self._nav == "zoom":                    # drag up to zoom in, about where the drag began
                    self.cam.zoom(math.exp(dy * 0.01), self._press[0], self._press[1])
                self.update()
            elif btn == Qt.LeftButton and self.sketcher:
                self.sketcher.mouse_drag(self, x, y, e)
                self.update()
            elif btn == Qt.LeftButton and self._box_start is not None and self._moved:
                self._box = (self._box_start[0], self._box_start[1], x, y)
                self.update()
            elif btn == Qt.LeftButton and self._part_drag and self._moved:
                self.setCursor(Qt.ClosedHandCursor)
                self.drag_handler.move(x, y, e)
                self.update()
            self._last = (x, y)
            return
        # hover
        cube = self._cube_pick(x, y)
        if cube != getattr(self, "_cube_hover", None):
            self._cube_hover = cube
            self.update()
        if cube is not None:
            self.setCursor(Qt.PointingHandCursor)
            return
        ph = self._plane_handle_hit(x, y)
        if ph != self._plane_handle_hover:
            self._plane_handle_hover = ph
            self.update()
        if ph is not None:
            self.setCursor(Qt.SizeFDiagCursor if ph[1] in (0, 2) else Qt.SizeBDiagCursor)
            return
        mh = self._manip_hit(x, y) if self.manipulators else None
        if mh != self._manip_hover:
            self._manip_hover = mh
            self.update()
        if mh is not None:
            self.setCursor(Qt.OpenHandCursor)
            return
        if self.drag_handler is not None and hasattr(self.drag_handler, "hover") and not self.sketcher \
                and self.drag_handler.hover(x, y):
            self.setCursor(Qt.OpenHandCursor)
            if self.hover is not None:
                self.hover = None
                self.hoverChanged.emit(None)
                self.update()
            return
        self.setCursor(self.sketcher.cursor() if self.sketcher else Qt.ArrowCursor)
        if self.sketcher:
            if self.sketcher.mouse_move(self, x, y, e) is not False:
                self.update()
            return
        # picking under the mouse can take a few ms on big models: do it once per event-loop turn with the latest
        # position, rather than for every mouse-move event in a burst
        self._hover_xy = (x, y)
        if not getattr(self, "_hover_pending", False):
            self._hover_pending = True
            QTimer.singleShot(0, self._do_hover)

    def _do_hover(self):
        self._hover_pending = False
        xy = getattr(self, "_hover_xy", None)
        if xy is None or self._press is not None or self.sketcher:
            return
        if self._cycle is not None:
            if self._cycle_pick(*xy) is not None:
                return                                   # Tab chose what to highlight: keep it
            self._cycle = None
            self.status_text = ""
        self.hover_xray = False
        h = self.pick(*xy)
        if h != self.hover:
            self.hover = h
            self.hoverChanged.emit(h)
            self.update()

    def _thumb_on(self):
        return bool(getattr(self, "_thumb", False))

    def render_thumbnail(self, w=480, h=300):
        """A clean isometric picture of the model (no planes, cube, highlights or labels) for the home page.
        Returns a QImage, or None when there's nothing to show."""
        if not self.parts and not self.sketches:
            return None
        saved = (self.cam.state(), self.show_planes, self.selection, self.hover, self.feature_hl,
                 self.measure_line, self.triads, self.ghosts, self.overlays, self.manipulators, self.sketches,
                 self.feature_sel)
        try:
            self._thumb = True
            self.show_planes = False
            self.selection, self.hover, self.feature_hl, self.measure_line = [], None, None, None
            self.feature_sel = None
            self.triads, self.ghosts, self.overlays, self.manipulators = [], [], [], []
            saved_outlines, self.outlines = self.outlines, []
            if self.parts:
                self.sketches = []          # just the parts, like Onshape's thumbnails
            back, up = STANDARD_VIEWS["Isometric"]
            R = basis(np.array(back, float), np.array(up, float))
            lo, hi = self.model_bounds()
            # fit into the middle part of the view with the thumbnail's shape, leaving a little margin
            vw, vh = max(self.width(), 1), max(self.height(), 1)
            aspect = w / h
            cw, ch = (vh * aspect, vh) if vw / vh > aspect else (vw, vw / aspect)
            target, _ = self.cam.fit_target(lo, hi, R)
            corners = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
            v = corners @ R.T
            scale = max(np.ptp(v[:, 0]) / (cw * 0.86), np.ptp(v[:, 1]) / (ch * 0.86), 1e-6)
            self.cam.set_state((target, R, scale))
            img = self.grabFramebuffer()
        finally:
            self._thumb = False
            (st, self.show_planes, self.selection, self.hover, self.feature_hl, self.measure_line, self.triads,
             self.ghosts, self.overlays, self.manipulators, self.sketches, self.feature_sel) = saved
            self.outlines = saved_outlines
            self.cam.set_state(st)
            self.update()
        dpr = img.devicePixelRatio() or 1.0
        iw, ih = img.width(), img.height()
        cw_px, ch_px = (int(ih * aspect), ih) if iw / ih > aspect else (iw, int(iw / aspect))
        img = img.copy((iw - cw_px) // 2, (ih - ch_px) // 2, cw_px, ch_px)
        return img.scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)

    # ------------------------------------------------------------------ saving a picture
    def image_size(self, k=1):
        """Pixels (w, h) of a picture k times as sharp as the screen."""
        dpr = self.devicePixelRatioF()
        return max(int(self.width() * dpr), 1) * int(k), max(int(self.height() * dpr), 1) * int(k)

    def render_image(self, k=1, transparent=False, clean=True):
        """The view as a QImage, framed as on screen but k times as sharp, without highlights, labels or the cube.
        `clean`: just the parts. Raises RuntimeError if the graphics driver can't."""
        saved = (self.show_planes, self.selection, self.hover, self.feature_hl, self.measure_line, self.triads,
                 self.ghosts, self.overlays, self.manipulators, self.sketches, self.feature_sel, self.outlines)
        self.makeCurrent()
        try:
            self._thumb = bool(clean)                    # (leaves out the origin's axes)
            self.selection, self.hover, self.feature_hl, self.measure_line = [], None, None, None
            self.feature_sel = None
            self.ghosts, self.overlays, self.manipulators, self.outlines = [], [], [], []
            if clean:
                self.show_planes, self.triads = False, []
                if self.parts:
                    self.sketches = []
            if not transparent:
                return _opaque_image(self._render_rgb(k))
            # drawn on black and on white: how much the two differ is how much the background shows through, so
            # translucent parts and soft edges come out right
            return transparent_image(self._render_rgb(k, (0, 0, 0)), self._render_rgb(k, (1, 1, 1)))
        finally:
            self._thumb = False
            (self.show_planes, self.selection, self.hover, self.feature_hl, self.measure_line, self.triads,
             self.ghosts, self.overlays, self.manipulators, self.sketches, self.feature_sel, self.outlines) = saved
            self.doneCurrent()
            self.update()

    def _render_rgb(self, k, background=None):
        """Draw the scene off-screen: an (h, w, 3) array, top row first. background None: the view's own."""
        from PySide6.QtCore import QRect
        from PySide6.QtOpenGL import QOpenGLFramebufferObject as FBO, QOpenGLFramebufferObjectFormat as Format
        W, H = self.image_size(k)
        most = int(GL.glGetIntegerv(GL.GL_MAX_RENDERBUFFER_SIZE))
        if max(W, H) > most:
            raise RuntimeError(f"This graphics card's largest picture is {most} pixels: choose a smaller size.")
        fbo = None
        for samples in (4, 2, 0):
            fmt = Format()
            fmt.setAttachment(FBO.CombinedDepthStencil)
            fmt.setSamples(samples)
            fbo = FBO(W, H, fmt)
            if fbo.isValid():
                break
        flat = FBO(W, H)
        if not fbo.isValid() or not flat.isValid():
            raise RuntimeError("The graphics card couldn't make a picture this big: choose a smaller size.")
        # lines and points as thick in the picture as they look on screen
        line, point = GL.glLineWidth, GL.glPointSize
        try:
            GL.glLineWidth, GL.glPointSize = (lambda v: line(v * k)), (lambda v: point(v * k))
            fbo.bind()
            GL.glViewport(0, 0, W, H)
            self._reset_gl()
            GL.glClearColor(*(background or (1, 1, 1)), 1)
            GL.glClear(GL.GL_COLOR_BUFFER_BIT | GL.GL_DEPTH_BUFFER_BIT)
            if background is None:
                self._draw_background()
            self._setup_camera()
            self._draw_scene()
            self._reset_gl()
        finally:
            GL.glLineWidth, GL.glPointSize = line, point
            GL.glLineWidth(1.0)
            GL.glClearColor(1, 1, 1, 1)
            fbo.release()
        rect = QRect(0, 0, W, H)
        FBO.blitFramebuffer(flat, rect, fbo, rect, GL.GL_COLOR_BUFFER_BIT, GL.GL_NEAREST)
        flat.bind()
        GL.glPixelStorei(GL.GL_PACK_ALIGNMENT, 1)
        data = GL.glReadPixels(0, 0, W, H, GL.GL_RGB, GL.GL_UNSIGNED_BYTE)
        GL.glPixelStorei(GL.GL_PACK_ALIGNMENT, 4)
        flat.release()
        return np.frombuffer(data, np.uint8).reshape(H, W, 3)[::-1]

    def orbit_pivot(self, x, y):
        """The point the view rotates about, by the 'Rotate around' setting:
        cursor = the model point under the mouse (Onshape-style), or the model's centre over empty space;
        centre = always the centre of the model; origin = always the origin."""
        if self.orbit_mode == "origin":
            return np.zeros(3)
        if self.orbit_mode == "cursor":
            p = self.surface_point(x, y)
            if p is not None:
                return p
        if self._part_boxes:
            lo = np.min([b[0] for b in self._part_boxes.values()], axis=0)
            hi = np.max([b[1] for b in self._part_boxes.values()], axis=0)
            return (lo + hi) / 2
        lo, hi = self.model_bounds()
        return (lo + hi) / 2 if (self.parts or self.sketches) else np.zeros(3)

    def mouseReleaseEvent(self, e):
        pos = e.position()
        if self.zoom_window_mode and self._box_start is not None and e.button() == Qt.LeftButton:
            x0, y0 = self._box_start
            self._press = self._last = None
            self._end_zoom_window()
            self.zoom_to_rect(x0, y0, pos.x(), pos.y())
            return
        press = self._press
        self._press = None
        self._last = None
        if self._orbiting:
            self._orbiting = False
            self.update()
        if press is None:
            return
        if self._plane_drag is not None:
            self._end_plane_drag()
            return
        if self._manip_drag is not None:
            m = self.manipulators[self._manip_drag["i"]] if self._manip_drag["i"] < len(self.manipulators) else None
            self._manip_drag = None
            if m and not self._moved and m.get("on_click"):
                m["on_click"]()                          # clicked, not dragged: flip it, like Onshape
            elif m and m.get("on_done"):
                m["on_done"]()
            self.update()
            return
        nav, self._nav = self._nav, None
        if nav is not None and self._moved:
            return                                       # the drag turned / moved / zoomed the view: not a click
        if press[2] == Qt.RightButton and not self._moved:
            pk = self.pick(pos.x(), pos.y(), kinds={"face", "edge", "region", "plane", "sketch_line"}) \
                if not self.sketcher else None
            self.contextRequested.emit(pk, e.globalPosition().toPoint())
            return
        if press[2] != Qt.LeftButton:
            return
        if self.sketcher:
            self.sketcher.mouse_release(self, pos.x(), pos.y(), e, self._moved)
            self.update()
            return
        if self._part_drag:
            self._part_drag = False
            self.drag_handler.release(pos.x(), pos.y(), e, self._moved)
            self.setCursor(Qt.ArrowCursor)
            if self._moved:
                self.update()
                return
        if self._box is not None:
            x0, y0, x1, y1 = self._box
            self._box = None
            self._box_start = None
            self._box_select(x0, y0, x1, y1, bool(e.modifiers() & (Qt.ShiftModifier | Qt.ControlModifier)))
            return
        if self._moved:
            return
        self.last_click = (pos.x(), pos.y())
        pk = self._cycle_pick(pos.x(), pos.y()) or self.pick(pos.x(), pos.y())
        if self._cycle is not None:
            self._cycle = None
            self.status_text = ""
        if self.pick_handler is not None:
            if pk is not None:
                self.pick_handler(pk)
            self.update()
            return
        if pk is None:
            if not (e.modifiers() & (Qt.ShiftModifier | Qt.ControlModifier)) and self.select_filter is None:
                self.clear_selection()
            return
        self.toggle(pk)

    def mouseDoubleClickEvent(self, e):
        pos = e.position()
        if e.button() == Qt.MiddleButton:              # double-click the wheel: zoom to fit, as in most CAD
            self.fit()
            return
        if self.sketcher:
            self.sketcher.double_click(self, pos.x(), pos.y(), e)
            self.update()
            return
        pk = self.pick(pos.x(), pos.y())
        self.doubleClicked.emit(pk)

    def wheelEvent(self, e):
        """Zoom at the cursor — glides over a few frames rather than jumping, like Onshape."""
        self._anim = None
        act = navstyles.wheel_action(self.nav_style, e.modifiers())
        if act == "pan":                                 # touchpad style: two-finger scroll moves the view
            px = e.pixelDelta()
            dx, dy = (px.x(), px.y()) if not px.isNull() else (e.angleDelta().x() / 4, e.angleDelta().y() / 4)
            self.cam.pan(dx, dy)
            self.update()
            return
        delta = e.angleDelta().y()
        if delta == 0:
            return
        if time.time() - self._last_wheel_push > 0.8:          # one Previous-view step per burst of scrolling
            self.remember_view()
        self._last_wheel_push = time.time()
        pos = e.position()
        # one wheel notch is 120; high-resolution wheels and touchpads send many small steps, so the zoom
        # follows the amount scrolled, never more than one notch per event, times the zoom speed setting
        steps = max(-1.0, min(1.0, delta / 120.0)) * self.zoom_speed
        if act == "zoom_reverse":
            steps = -steps
        self._zoom_left += steps * math.log(0.85)
        self._zoom_at = (pos.x(), pos.y())
        if not self._zoom_timer.isActive():
            self._zoom_timer.start(12)

    def _step_zoom(self):
        left = self._zoom_left
        if abs(left) < 1e-4:
            self._zoom_left = 0.0
            self._zoom_timer.stop()
            return
        step = left if abs(left) < 0.004 else left * 0.32
        self._zoom_left -= step
        self.cam.zoom(math.exp(step), *self._zoom_at)
        self.update()

    ARROW_STEP_DEG = 15.0
    ARROW_KEYS = {Qt.Key_Right: (-1, 0), Qt.Key_Left: (1, 0), Qt.Key_Up: (0, 1), Qt.Key_Down: (0, -1)}

    def rotate_step(self, sign_h, sign_v, deg=None):
        """Turn the view one step (15 degrees) with the arrow keys. Like turning the model: the right arrow brings
        the model's right side towards you, so from the Right view six taps reach the Front view. Repeated taps add
        up from where the turn is heading, not from the half-turned view."""
        from .camera import rot_axis
        deg = self.ARROW_STEP_DEG if deg is None else deg
        R = self._anim[1][1] if self._anim else self.cam.R
        Rr, Ru, Rb = R[0], R[1], R[2]
        pivot = np.zeros(3) if self.orbit_mode == "origin" else self.orbit_pivot(-1e6, -1e6)
        if self.turntable:              # View > Keep Z up: turn about Z, level the view, stop at straight down/up
            from .camera import turntable_frame
            Rn = turntable_frame(R, math.radians(deg) * sign_h, -math.radians(deg) * sign_v)
            self.rotate_view_about(Rn[2], Rn[1], pivot, duration=0.15)
            return
        if sign_h:
            M = rot_axis(Ru, math.radians(deg) * sign_h)
        else:
            M = rot_axis(Rr, math.radians(deg) * sign_v)
        self.rotate_view_about(M @ Rb, M @ Ru, pivot, duration=0.15)

    def keyPressEvent(self, e):
        if self.zoom_window_mode and e.key() == Qt.Key_Escape:
            self._end_zoom_window()
            return
        if self.sketcher and self.sketcher.key_press(self, e):
            self.update()
            return
        k = e.key()
        plain = not (e.modifiers() & (Qt.ControlModifier | Qt.AltModifier | Qt.MetaModifier))
        if k in (Qt.Key_Return, Qt.Key_Enter) and plain:
            # Enter accepts the open feature, Shift+Enter accepts it and starts another (#140, #163): the dialog
            # does that when it has the keyboard, but after a click in the view the view has it
            owner = getattr(self.pick_handler, "__self__", None)
            if owner is not None and hasattr(owner, "accept") and hasattr(owner, "ftype"):
                owner.keyPressEvent(e)
                return
        if k == Qt.Key_Space and plain and not e.isAutoRepeat():
            self.clear_selection()                       # Space: deselect all, even what is off-screen
            self.set_hover_none()
            owner = getattr(self.pick_handler, "__self__", None)
            if hasattr(owner, "clear_active"):
                owner.clear_active()                     # … and in a feature dialog, empty the box being picked for
            return
        if k in self.ARROW_KEYS and plain and not self.sketcher:
            self.rotate_step(*self.ARROW_KEYS[k])
            return
        mods = e.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier | Qt.AltModifier | Qt.MetaModifier)
        if k in self.ARROW_KEYS and not self.sketcher and mods in (Qt.ShiftModifier, Qt.ControlModifier):
            # as Onshape: Shift+arrow turns the view 90°, Ctrl+arrow 5°
            self.rotate_step(*self.ARROW_KEYS[k], deg=90 if mods == Qt.ShiftModifier else 5)
            return
        if k in self.ARROW_KEYS and mods == (Qt.ControlModifier | Qt.ShiftModifier):
            # Ctrl+Shift+arrow pans, as in Onshape: the model moves the way the arrow points, a tenth of the view
            sx, sy = {Qt.Key_Right: (1, 0), Qt.Key_Left: (-1, 0), Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1)}[k]
            step = 0.1 * min(self.width(), self.height())
            self.cam.pan(sx * step, sy * step)
            self.update()
            return
        super().keyPressEvent(e)

    def event(self, e):
        # touchpad pinch zooms at the fingers
        from PySide6.QtCore import QEvent
        if e.type() == QEvent.KeyPress and e.key() in (Qt.Key_Tab, Qt.Key_Backtab) and self.sketcher is None \
                and not (e.modifiers() & (Qt.ControlModifier | Qt.AltModifier)):
            # Tab steps through what's under the mouse (instead of moving keyboard focus off the view)
            self.cycle_at_cursor(-1 if e.key() == Qt.Key_Backtab or e.modifiers() & Qt.ShiftModifier else 1)
            return True
        if e.type() == QEvent.NativeGesture:
            try:
                if e.gestureType() == Qt.ZoomNativeGesture:
                    p = e.position()
                    self.cam.zoom(math.exp(-float(e.value())), p.x(), p.y())
                    self.update()
                    return True
            except Exception:
                pass
        return super().event(e)

    def set_hover_none(self):
        self.hover_xray = False
        if self.hover is not None:
            self.hover = None
            self.hoverChanged.emit(None)
            self.update()

    def leaveEvent(self, e):
        self._cursor_xy = None
        self.count_badge.hide()
        if self.hover:
            self.hover = None
            self.hoverChanged.emit(None)
            self.update()
