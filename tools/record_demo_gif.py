"""The README's demo GIF (docs/images/freeshape_demo.gif), recorded from the real app: frames in virtual time (one
tick = one frame, so slow rebuilds don't show), a drawn pointer with click ripples, and a caption bar.

Run from the repository folder (Linux: under X11, e.g. QT_QPA_PLATFORM=xcb PYOPENGL_PLATFORM=glx; the window shows
on screen while it records):
    python tools/record_demo_gif.py FRAMES_DIR
then make the GIF with ffmpeg:
    ffmpeg -framerate 12.5 -i FRAMES_DIR/f%05d.png -vf palettegen=stats_mode=diff pal.png
    ffmpeg -framerate 12.5 -i FRAMES_DIR/f%05d.png -i pal.png \
        -lavfi paletteuse=dither=bayer:bayer_scale=5:diff_mode=rectangle -loop 0 docs/images/freeshape_demo.gif
"""
import math
import os
import sys
import time

sys.path.insert(0, ".")
os.environ["FREESHAPE_NO_SIM_WORKER"] = "1"
os.environ["FREESHAPE_NO_PLUGINS"] = "1"
os.environ["FREESHAPE_NO_RECOVERY"] = "1"

import numpy as np  # noqa: E402
from PySide6.QtCore import Qt, QPoint, QPointF, QRectF, QTimer  # noqa: E402
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPolygonF  # noqa: E402
from PySide6.QtWidgets import QApplication, QPushButton, QToolButton, QWidget  # noqa: E402

app = QApplication.instance() or QApplication([])
from freeshape import api as fs, kernel as K, assembly as A  # noqa: E402
from freeshape.document import Document  # noqa: E402
from freeshape.drawing import DrawingDoc  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402
from freeshape.ui.mainwindow import MainWindow  # noqa: E402
from freeshape.ui.panels import ROLE_ID, ROLE_KIND  # noqa: E402
from freeshape.ui.viewport import Pick  # noqa: E402
from freeshape.plugin_examples.spur_gear import gear_segments  # noqa: E402

OUT = sys.argv[1]
os.makedirs(OUT, exist_ok=True)
EX = os.path.abspath("examples")
W, H = 1280, 800
OW = 960
S = OW / W
OH = int(round(H * S))
BAR = 46
FPS = 12.5

w = MainWindow()
w.resize(W, H)
w.show()
w.raise_()
vp = w.viewport


def settle(n=6):
    for _ in range(n):
        app.processEvents()
        time.sleep(0.02)


# ============================================================================ recorder
class Rec:
    def __init__(self):
        self.n = 0
        self.cur = (W * 0.6, H * 0.6)
        self.ripples = []          # (frame, x, y)
        self.caption = ""
        self.pressed = False

    def frame_image(self):
        img = w.grab().toImage()
        if vp.isVisible():
            p = QPainter(img)
            p.drawImage(vp.mapTo(w, QPoint(0, 0)), vp.grabFramebuffer())
            for ch in vp.findChildren(QWidget):
                if ch.isVisible() and ch.parent() is vp:
                    p.drawPixmap(vp.mapTo(w, ch.pos()), ch.grab())
            p.end()
        return img.convertToFormat(QImage.Format_RGB32)

    def tick(self, base=None):
        app.processEvents()
        base = base or self.frame_image()
        small = base.scaled(OW, OH, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        out = QImage(OW, OH + BAR, QImage.Format_RGB32)
        out.fill(QColor("#1d222b"))
        p = QPainter(out)
        p.setRenderHint(QPainter.Antialiasing)
        p.drawImage(0, 0, small)
        for (f0, x, y) in self.ripples:
            a = (self.n - f0) / FPS
            if 0 <= a < 0.45:
                r = 6 + a * 50
                p.setPen(QPen(QColor(31, 111, 209, int(220 * (1 - a / 0.45))), 2.5))
                p.setBrush(Qt.NoBrush)
                p.drawEllipse(QPointF(x * S, y * S), r, r)
        x, y = self.cur[0] * S, self.cur[1] * S
        k = 1.05
        pts = [(0, 0), (0, 17), (4.2, 13.2), (7, 19.6), (9.6, 18.4), (6.9, 12.2), (12.2, 12.2)]
        p.setPen(QPen(QColor(0, 0, 0), 1.3))
        p.setBrush(QColor(255, 255, 255))
        p.drawPolygon(QPolygonF([QPointF(x + a * k, y + b * k) for a, b in pts]))
        if self.caption:
            f = QFont()
            f.setPixelSize(19)
            f.setWeight(QFont.DemiBold)
            p.setFont(f)
            p.setPen(QColor("#ffffff"))
            p.drawText(QRectF(0, OH, OW, BAR), Qt.AlignCenter, self.caption)
        p.end()
        out.save(os.path.join(OUT, f"f{self.n:05d}.png"))
        self.n += 1
        return base


rec = Rec()


def wait(sec, static=True):
    """Hold for sec seconds of video (the screen is grabbed once if nothing moves)."""
    n = max(1, int(round(sec * FPS)))
    base = None
    for _ in range(n):
        base = rec.tick(base if static else None)


def caption(text):
    rec.caption = text


def win_pos(widget, pt=None):
    if pt is None:
        c = widget.rect().center()
        pt = (c.x(), c.y())
    q = widget.mapTo(w, QPoint(int(pt[0]), int(pt[1])))
    return q.x(), q.y()


def move_to(x, y, sec=0.5):
    x0, y0 = rec.cur
    n = max(1, int(round(sec * FPS)))
    for i in range(1, n + 1):
        f = i / n
        e = f * f * (3 - 2 * f)
        rec.cur = (x0 + (x - x0) * e, y0 + (y - y0) * e)
        rec.tick()


def ripple():
    rec.ripples.append((rec.n, *rec.cur))


def click(widget, sec=0.5, after=0.25):
    move_to(*win_pos(widget), sec)
    ripple()
    widget.click()
    settle()
    wait(after, static=False)


def vp_screen(world):
    s = vp.cam.to_screen(np.asarray(world, float))
    return win_pos(vp, (float(s[0]), float(s[1])))


def tool_button(name):
    for b in w.findChildren(QToolButton):
        if b.property("icon_name") == name and b.isVisible():
            return b
    raise RuntimeError(f"no button {name}")


def list_row_pos(kind, ident):
    lst = w.left.features
    for i in range(lst.count()):
        it = lst.item(i)
        if it.data(ROLE_KIND) == kind and it.data(ROLE_ID) == ident:
            r = lst.visualItemRect(it)
            return win_pos(lst.viewport(), (r.left() + 50, r.center().y()))
    raise RuntimeError(f"no row {kind} {ident}")


def type_into(ed, text, per=0.12):
    move_to(*win_pos(ed), 0.4)
    ripple()
    ed.setFocus()
    ed.selectAll()
    for i in range(1, len(text) + 1):
        ed.setText(text[:i])
        ed.textEdited.emit(text[:i])
        settle()
        wait(per, static=False)


def iso(zoom=1.0, shift=0.0):
    vp.set_standard_view("Isometric", animate=False)
    vp.fit(animate=False)
    vp.cam.scale /= zoom
    vp.cam.target = vp.cam.target - vp.cam.right * shift * vp.cam.scale
    vp.set_hover_none()
    vp.update()
    settle()


def show(doc):
    w.tabs.setCurrentIndex(w._tab_index(doc))
    settle(10)


def named(doc, name):
    doc.name = name
    w._refresh_tab_title(doc)
    if w.doc is doc:
        w.doc_label.setText(name)


def import_doc(name, items):
    doc = Document()
    doc.name = name
    f = doc.make_feature("import")
    b64, meta = K.pack_import(items)
    f["params"] = {"brep": b64, "meta": meta, "filename": name + ".step"}
    f["name"] = name
    doc.add_feature(f)
    doc.hidden_features |= {"Top", "Front", "Right"}
    doc.dirty = False
    return doc


def faces_where(doc, pred):
    out = []
    for pid, part in doc.state.parts.items():
        out += [(pid, i, K.face_info(f)) for i, f in enumerate(K.faces(part.shape)) if pred(K.face_info(f))]
    return out


# ============================================================================ the documents
# the bracket example, its planes hidden
w.open_file(os.path.join(EX, "bracket.fshape"), quiet=True)
settle(20)
bracket = w.doc
bracket.set_features_hidden(["Top", "Front", "Right"], True)
bracket.dirty = False
named(bracket, "Bracket")
for i in range(w.tabs.count() - 1, -1, -1):          # just the bracket's tab to start with
    d = w.docs.get(w.tabs.tabData(i))
    if d is not bracket:
        d.dirty = False
        w.close_tab(i)
settle()

# crossing sketch lines, pushed out as surfaces
grid = Document()
grid.name = "Grid"
s = Sketch()
lines = [s.add_line(s.add_point(-36, y), s.add_point(36, y)) for y in (-12, 12)]
lines += [s.add_line(s.add_point(x, -36), s.add_point(x, 36)) for x in (-12, 12)]
s.solve()
sk = grid.make_feature("sketch")
sk["name"] = "Lines"
sk["params"]["sketch"] = s.to_dict()
grid.add_feature(sk)
ext = grid.make_feature("extrude")
ext["params"].update(creation="surface", depth=30.0, op="new", thickness=2.0,
                     curves=[{"kind": "sketch_chain", "sketch": sk["id"], "entity": e} for e in lines])
grid.add_feature(ext)
grid.hidden_features |= {"Top", "Front", "Right", sk["id"]}
grid.dirty = False

# a gear train: three spur gears (module 2) on a plate
M = 2.0
specs = [("Pinion", 14, (30.0, 52.0), 0.0, (0.18, 0.42, 0.85)),
         ("Wheel", 36, (80.0, 52.0), 5.0, (0.93, 0.55, 0.16)),
         ("Idler", 18, None, 0.0, (0.25, 0.65, 0.3))]
th = math.radians(-40)
specs[2] = (specs[2][0], specs[2][1], (80 + 54 * math.cos(th), 52 + 54 * math.sin(th)), 140.0 + 0.0, specs[2][4])
plate_shape = fs.box(150, 100, 6, at=(-5, -5, -6))
for nm, z, c, rot, col in specs:                       # a hole for each shaft
    plate_shape = fs.subtract(plate_shape, fs.cylinder(4, 10, at=(c[0], c[1], -8)))
items = [(plate_shape, "Plate", (0.55, 0.58, 0.62), None),
         (fs.cylinder(4, 26, at=(0, 0, -6)), "Shaft", (0.78, 0.8, 0.83), None)]
for nm, z, c, rot, col in specs:                       # gears bored for the shafts
    g = fs.extrude(fs.outline(gear_segments(M, z)), 8)
    g = fs.subtract(g, fs.cylinder(4, 10, at=(0, 0, -1)))
    g = fs.rotate(g, rot)
    items.append((g, nm, col, None))
gears = import_doc("Gears", items)

heatsink = import_doc("Heatsink", [(fs.union(fs.box(50, 40, 4, at=(0, 0, 1)), fs.box(16, 16, 1, at=(17, 12, 0)),
                                             *[fs.box(2, 40, 26, at=(1.5 + i * 7.5, 0, 5)) for i in range(7)]),
                                    "Heatsink", None, None)])


def T(x, y, z):
    m = np.eye(4)
    m[:3, 3] = (x, y, z)
    return m


# ============================================================================ the film
try:
    show(bracket)
    iso(1.0)
    caption("FreeShape — parametric CAD like Onshape: free, offline, yours")
    wait(1.6)

    # ---- 1. change a number
    caption("Change a number — the part rebuilds")
    ex = next(f for f in bracket.features if f["type"] == "extrude")
    move_to(*list_row_pos("feature", ex["id"]), 0.6)
    ripple()
    w.edit_feature(ex["id"])
    settle(10)
    wait(0.4, static=False)
    type_into(w.dialog.widgets["depth"], "70")
    wait(0.5, static=False)
    click(w.dialog.findChild(QToolButton, "okButton"), 0.5, 0.2)
    iso(1.0)
    wait(1.1)

    # ---- 2. surfaces from sketch lines, then Thin
    w._add_tab(grid)
    settle(10)
    iso(1.05)
    caption("Sketch lines become surfaces — one per arm")
    wait(1.5)
    move_to(*list_row_pos("feature", ext["id"]), 0.5)
    ripple()
    w.edit_feature(ext["id"])
    settle(10)
    wait(0.3, static=False)
    caption("Switch the same feature to Thin — a solid")
    seg = w.dialog.widgets["creation"]
    thin = next(b for b in seg.buttons if b.property("value") == "thin")
    click(thin, 0.5, 0.6)
    click(w.dialog.findChild(QToolButton, "okButton"), 0.5, 0.2)
    wait(1.0)

    # ---- 3. an assembly: turn one gear, the train follows; then explode
    w._add_tab(gears)
    settle(10)
    gp = {p.name: pid for pid, p in gears.state.parts.items()}
    w.new_assembly()
    settle(10)
    w.asm.close_insert()
    settle()
    asm = w.doc
    named(asm, "Gear train")
    src = lambda nm: {"kind": "studio", "uid": gears.uid, "part": gp[nm]}
    plate = asm.insert(src("Plate"), T(0, 0, 0), checkpoint=False)
    asm.set_fixed(plate, True)
    inst, mates, shafts = {}, {}, []
    for nm, z, c, rot, col in specs:
        shafts.append(asm.insert(src("Shaft"), T(c[0], c[1], 0), checkpoint=False))
        asm.set_fixed(shafts[-1], True)
        inst[nm] = asm.insert(src(nm), T(0, 0, 0), checkpoint=False)
        m = asm.make_mate("revolute")
        m["a"] = {"inst": plate, "frame": {"o": [c[0], c[1], 0.0], "z": [0, 0, 1.0], "x": [1.0, 0, 0]}}
        m["b"] = {"inst": inst[nm], "frame": {"o": [0.0, 0.0, 0.0], "z": [0, 0, -1.0], "x": [1.0, 0, 0]}}
        asm.add_mate(m, checkpoint=False)
        mates[nm] = m["id"]
    asm.add_relation("gear", mates["Pinion"], mates["Wheel"], ratio=14 / 36, reverse=True, checkpoint=False)
    asm.add_relation("gear", mates["Wheel"], mates["Idler"], ratio=36 / 18, reverse=True, checkpoint=False)
    asm.dirty = False
    asm.notify()
    settle(10)
    iso(1.1)
    caption("Assemblies — turn one gear and the train follows")
    wait(0.6)
    # grab the pinion's shaft and swing it round
    cx, cy = specs[0][2]
    pts = [vp_screen((cx + 16 * math.cos(math.radians(a)), cy + 16 * math.sin(math.radians(a)), 8))
           for a in range(-90, 271, 10)]
    move_to(*pts[0], 0.5)
    ripple()
    for k, ptk in enumerate(pts[1:]):
        rec.cur = ptk
        asm.turn_mate(mates["Pinion"], degrees=10)
        w.asm.show_scene()
        settle(2)
        rec.tick()
    wait(0.4)
    caption("Exploded views, for pictures and drawings")
    click(tool_button("explode"), 0.6, 0.3)
    panel = w.asm.explode_panel
    add = next(b for b in panel.findChildren(QPushButton) if b.text() == "Add")
    gear_ids = [inst[nm] for nm, *_ in specs]
    # two steps, as you'd add them: the shafts (with their gears) up out of the plate, then the gears off the shafts
    for ids, dist in ((shafts + gear_ids, 20.0), (gear_ids, 32.0)):
        panel.dist.setValue(dist)
        move_to(*win_pos(add), 0.45)
        ripple()
        asm.add_explode_step(ids, (0, 0, 1.0), dist, checkpoint=False)
        asm.explode["amount"] = 0.0
        panel.fill()
        panel.slider.setValue(0)
        w.asm.show_scene()
        settle()
        wait(0.35, static=False)
    # a lower view, so the gaps between the plate, the shafts and the gears show; framed for the exploded parts
    asm.explode["amount"] = 1.0
    w.asm.show_scene()
    settle()
    vp.set_view_dir((0.75, -1.0, 0.42), (0, 0, 1), fit=True, animate=False)
    vp.cam.scale /= 0.78
    vp.cam.target = vp.cam.target - vp.cam.right * 120 * vp.cam.scale
    asm.explode["amount"] = 0.0
    w.asm.show_scene()
    vp.update()
    settle()
    move_to(*win_pos(panel.slider, (6, panel.slider.height() // 2)), 0.4)
    ripple()
    for v in range(0, 101, 6):
        panel.slider.setValue(v)
        rec.cur = win_pos(panel.slider, (6 + (panel.slider.width() - 12) * v / 100, panel.slider.height() // 2))
        settle(2)
        rec.tick()
    panel.slider.setValue(100)
    wait(0.9, static=False)
    w.asm.close_explode()

    # ---- 4. stress
    show(bracket)
    iso(0.95, 110)
    caption("Stress simulation — will it hold?")
    click(w.btn_sim, 0.6, 0.3)
    p = w.sim_panel
    p.material.setCurrentText("Aluminium 6061-T6")
    p.mesh.setCurrentText("Medium")
    (pid, back, bi), = [f for f in faces_where(bracket, lambda d: d["type"] == 0 and abs(d["c"][0]) < 1e-6)]
    top = [f for f in faces_where(bracket, lambda d: d["type"] == 0 and abs(d["c"][2] - 6) < 1e-6 and
                                  d["c"][0] > 10)]
    move_to(*vp_screen((0, bi["c"][1] + 15, 30)), 0.6)
    ripple()
    p.handle_pick(Pick("face", (pid, back)))
    wait(0.3, static=False)
    move_to(*win_pos(p.fields["force"]), 0.5)
    ripple()
    p.activate(p.fields["force"])
    wait(0.2, static=False)
    tid, ti, tinfo = top[0]
    move_to(*vp_screen(tinfo["c"]), 0.6)
    ripple()
    p.handle_pick(Pick("face", (tid, ti)))
    wait(0.3, static=False)
    type_into(p.force, "400", 0.1)
    run = next(b for b in p.findChildren(QPushButton) if b.text() == "Run")
    move_to(*win_pos(run), 0.5)
    ripple()
    run.click()
    for _ in range(600):
        settle(1)
        if p.result is not None:
            break
    settle(10)
    vp.set_hover_none()
    wait(2.2, static=False)
    w.close_simulation()
    settle()

    # ---- 5. heat
    w._add_tab(heatsink)
    settle(10)
    vp.set_view_dir((0.55, -1.0, 0.75), (0, 0, 1), fit=True, animate=False)
    vp.cam.scale /= 1.0
    vp.cam.target = vp.cam.target - vp.cam.right * 105 * vp.cam.scale
    vp.update()
    settle()
    caption("Heat simulation — how hot will it run?")
    click(w.btn_sim, 0.6, 0.2)
    p = w.sim_panel
    click(p.kind_btns["heat"], 0.5, 0.3)
    p.material.setCurrentText("Aluminium 6061-T6")
    (hid, pad, _), = [f for f in faces_where(heatsink, lambda d: d["type"] == 0 and abs(d["c"][2]) < 1e-6 and
                                             16 < d["c"][0] < 34)]
    p.handle_pick(Pick("face", (hid, pad)))
    type_into(p.power, "15", 0.12)
    run = next(b for b in p.findChildren(QPushButton) if b.text() == "Run")
    move_to(*win_pos(run), 0.5)
    ripple()
    run.click()
    for _ in range(600):
        settle(1)
        if p.result is not None:
            break
    settle(10)
    vp.set_hover_none()
    wait(2.4, static=False)
    w.close_simulation()
    settle()

    # ---- 6. drawing
    show(bracket)
    (bpid, bpart), = bracket.state.parts.items()
    g = DrawingDoc()
    g.name = "Bracket drawing"
    g.source = {"kind": "studio", "uid": bracket.uid, "path": bracket.path, "studio_name": bracket.name,
                "part": bpid, "part_name": bpart.name}
    g.sheet.update(size="A3", portrait=False, projection="first")
    g.title.update(title="Bracket", drawn="", company="")
    g.resolver = w._resolve_drawing_source
    g.hlr_async = w.dwg.request_exact
    g.refresh(notify=False)
    g.auto_layout()
    g.dirty = False
    caption("2D drawings straight from the model")
    w._add_tab(g)
    settle(40)
    rec.cur = (W * 0.75, H * 0.85)
    wait(2.6, static=False)
    print("frames", rec.n, "=", rec.n / FPS, "s", flush=True)
except Exception:
    import traceback
    traceback.print_exc()
    print("frames so far", rec.n, flush=True)
os._exit(0)
