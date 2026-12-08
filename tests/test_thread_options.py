"""Thread feature options: flank angle, multi-start, print-fit presets and the lead-in chamfer."""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import numpy as np

from freeshape import kernel as K
from freeshape import features as F
from freeshape.document import Document
from freeshape.sketch import Sketch


def rod_volume(rmin, rmaj, P, L):
    """Exact volume of a threaded rod with crest flat P/8 and base width 3P/4 (any flank angle; any
    number of starts — each extra start's teeth are spread over a longer lead, so the total is the same)."""
    h = rmaj - rmin
    A = (0.75 + 0.125) / 2 * P * h
    rc = rmin + h * (0.75 + 2 * 0.125) / (3 * (0.75 + 0.125))
    return math.pi * rmin ** 2 * L + A * 2 * math.pi * rc * (L / P)


def _close(got, exp, rel=1e-4):
    assert abs(got / exp - 1) < rel, (got, exp)


def test_thread_depth_for_each_angle():
    assert K.thread_depth(1.0, 60) == K.THREAD_H
    assert abs(K.thread_depth(2.0, 90) - 0.625) < 1e-12          # 90°: each flank at 45°
    assert K.thread_depth(1.0, 90) < K.thread_depth(1.0, 60) < K.thread_depth(1.0, 55)
    for bad in (10, 150):
        try:
            K.thread_depth(1.0, bad)
        except K.KernelError:
            continue
        raise AssertionError(f"angle {bad} accepted")


def test_angle_and_starts_give_the_exact_volume():
    for angle, starts in ((90, 1), (55, 1), (60, 2)):
        rmaj = 3.0
        rmin = rmaj - K.thread_depth(1.0, angle)
        rod = K._build_threaded_rod(rmin, rmaj, 1.0, 0.0, 6.0, False, angle, starts)
        assert K.is_valid(rod) and len(K.solids(rod)) == 1
        _close(K.volume(rod), rod_volume(rmin, rmaj, 1.0, 6.0))


def test_two_starts_repeat_every_half_turn():
    """A two-start thread looks the same turned 180° about its axis; a single-start one doesn't."""
    rmin = 3.0 - K.THREAD_H
    for starts, same in ((2, True), (1, False)):
        rod = K._build_threaded_rod(rmin, 3.0, 1.0, 0.0, 6.0, False, 60, starts)
        turned = K.rotate(rod, (0, 0, 0), (0, 0, 1), 180)
        overlap = K.volume(K.common(rod, turned)) / K.volume(rod)
        assert (overlap > 0.9999) == same, (starts, overlap)


def _sketch(doc, build):
    s = Sketch(); build(s); s.solve()
    f = doc.make_feature("sketch"); f["params"].update(plane={"kind": "std", "name": "Top"}, sketch=s.to_dict())
    doc.add_feature(f)
    return f["id"]


def _block_with_hole(doc):
    def rect(s):
        p = [s.add_point(0, 0), s.add_point(20, 0), s.add_point(20, 20), s.add_point(0, 20)]
        for a, b in zip(p, p[1:] + p[:1]):
            s.add_line(a, b)
    sk = _sketch(doc, rect)
    ex = doc.make_feature("extrude")
    ex["params"].update(regions=[F.region_ref(doc.state, sk, doc.state.sketches[sk].regions[0])], depth=8.0, op="new")
    doc.add_feature(ex)
    hs = _sketch(doc, lambda s: s.add_point_entity(s.add_point(10, 10)))
    h = doc.make_feature("hole")
    h["params"].update(sketch=hs, standard="custom", diameter=5.0, end="through")
    doc.add_feature(h)
    assert not doc.errors, doc.errors
    return next(iter(doc.state.parts))


def _hole_face(doc, pid):
    shape = doc.state.parts[pid].shape
    face = next(f for f in K.faces(shape) if abs(K.face_info(f).get("r", 0) - 2.5) < 1e-6)
    return F.make_ref(pid, face, "face", shape)


def _thread(doc, pid, **params):
    th = doc.make_feature("thread")
    th["params"]["faces"] = [_hole_face(doc, pid)]
    th["params"].update(params)
    doc.add_feature(th)
    assert not doc.errors, doc.errors
    return K.volume(doc.state.parts[pid].shape)


def test_old_threads_keep_their_shape():
    """A Thread saved before these options (no profile, fit, starts or lead_in) builds exactly as before:
    ISO 60°, one start, its own clearance number, no chamfer."""
    old = {"size": "auto", "major": 6.0, "pitch": 1.0, "length_mode": "full", "length": 10.0,
           "left_hand": False, "clearance": 0.1}
    doc = Document()
    pid = _block_with_hole(doc)
    th = doc.make_feature("thread")
    th["params"] = dict(old, faces=[_hole_face(doc, pid)])
    doc.add_feature(th)
    assert not doc.errors, doc.errors
    v_old = K.volume(doc.state.parts[pid].shape)
    v_new = _fresh_thread_volume(profile="iso", starts=1, fit="custom", clearance=0.1, lead_in=False)
    assert abs(v_old - v_new) < 1e-6


def test_new_thread_defaults():
    defaults = Document().make_feature("thread")["params"]
    assert defaults["lead_in"] is True and defaults["fit"] == "none" and defaults["starts"] == 1
    assert defaults["profile"] == "iso"


def _fresh_thread_volume(**params):
    doc = Document()
    pid = _block_with_hole(doc)
    v = _thread(doc, pid, **params)
    shape = doc.state.parts[pid].shape
    assert K.is_valid(shape) and len(K.solids(shape)) == 1
    return v


def test_lead_in_fit_angle_and_starts_change_the_hole():
    plain = _fresh_thread_volume(lead_in=False)
    chamfered = _fresh_thread_volume(lead_in=True)
    assert chamfered < plain - 0.5          # both ends of the through hole are countersunk
    loose = _fresh_thread_volume(lead_in=False, fit="loose")
    assert loose < plain
    shallow = _fresh_thread_volume(lead_in=False, profile="custom", angle=90.0)
    # wider flanks make a shallower thread: its minor diameter (6 - 2 × 0.3125 = Ø5.375) is now bigger
    # than the Ø5 hole, so the hole is opened up to it and more material goes
    assert shallow < plain - 1.0
    two = _fresh_thread_volume(lead_in=False, starts=2)
    assert abs(two - plain) < 1e-3 * plain  # same material, just two helices


def test_lead_in_on_a_shaft_starts_at_the_minor_diameter():
    doc = Document()
    sk = _sketch(doc, lambda s: s.add_circle(s.add_point(0, 0), 3.0))
    ex = doc.make_feature("extrude")
    ex["params"].update(regions=[F.region_ref(doc.state, sk, doc.state.sketches[sk].regions[0])], depth=12.0, op="new")
    doc.add_feature(ex)
    pid = next(iter(doc.state.parts))
    shape = doc.state.parts[pid].shape
    side = next(f for f in K.faces(shape) if abs(K.face_info(f).get("r", 0) - 3.0) < 1e-6)
    th = doc.make_feature("thread")
    th["params"].update(faces=[F.make_ref(pid, side, "face", shape)], lead_in=True)
    doc.add_feature(th)
    assert not doc.errors, doc.errors
    out = doc.state.parts[pid].shape
    assert K.is_valid(out)
    # a thin slice at the very top: nothing reaches beyond the minor diameter (plus a hair)
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCP.gp import gp_Ax2, gp_Pnt, gp_Dir
    slab = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0, 0, 11.98), gp_Dir(0, 0, 1)), 10, 0.02).Shape()
    pts = [q for e in K.edges(K.common(out, slab)) for q in K.discretize_edge(e, 0.01)]
    reach = max(math.hypot(q[0], q[1]) for q in pts)
    rmin = 3.0 - K.THREAD_H * 1.0
    assert rmin - 0.05 < reach < rmin + 0.05, reach


def test_thread_dialog_fields_and_note():
    from freeshape.ui import dialogs as D
    keys = [s.get("key") for s in D.SCHEMAS["thread"]]
    for k in ("profile", "angle", "starts", "fit", "clearance", "lead_in"):
        assert k in keys, k
    angle = next(s for s in D.SCHEMAS["thread"] if s.get("key") == "angle")
    assert not angle["visible"]({"profile": "iso"}) and angle["visible"]({"profile": "custom"})
    clr = next(s for s in D.SCHEMAS["thread"] if s.get("key") == "clearance")
    assert not clr["visible"]({"fit": "normal"}) and clr["visible"]({"fit": "custom"})
    assert clr["visible"]({})                     # an old thread (no fit) shows its own clearance
    note = D._thread_info({"size": "M6", "starts": 2})
    assert "2 mm per turn" in note and "0.17 mm" in note
    assert "per turn" not in D._thread_info({"size": "auto"})
    assert D._thread_info({"size": "custom", "pitch": "#p"})       # an expression: no crash, no hint
    assert F.thread_angle({}) == 60 and F.thread_angle({"profile": "custom", "angle": 50}) == 50
    assert F.thread_clearance({"clearance": 0.3}) == 0.3 and F.thread_clearance({"fit": "close"}) == 0.1
