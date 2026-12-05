"""The Simulation panel: pick fixed and loaded faces, run, see the stress on the part; the setup stays with the file."""
import json
import os
import sys
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402
import pytest  # noqa: E402

pytest.importorskip("gmsh")
pytest.importorskip("skfem")

from freeshape import kernel as K  # noqa: E402
from freeshape.document import Document  # noqa: E402
from freeshape.ui.viewport import Pick  # noqa: E402


def _end_faces(doc):
    """(part id, index of the face at x = 0, index of the face at x = 40) of the test block."""
    (pid, part), = doc.state.parts.items()
    cs = [K.face_info(f)["c"] for f in K.faces(part.shape)]
    return pid, next(i for i, c in enumerate(cs) if abs(c[0]) < 1e-6), next(i for i, c in enumerate(cs)
                                                                             if abs(c[0] - 40) < 1e-6)


def _set_up(w):
    w.toggle_simulation()
    panel = w.sim_panel
    pid, fixed, loaded = _end_faces(w.doc)
    panel.handle_pick(Pick("face", (pid, fixed)))              # the fixed box is active first
    panel.activate(panel.fields["force"])
    panel.handle_pick(Pick("face", (pid, loaded)))
    panel.force.setText("200")
    panel.force.textEdited.emit("200")
    panel.direction.setCurrentText("Down (−Z)")
    return panel, pid


def test_set_up_run_and_see_the_stress(monkeypatch):
    from test_nav import _window
    monkeypatch.setenv("FREESHAPE_NO_SIM_WORKER", "1")
    app, w, vp = _window()
    panel, pid = _set_up(w)
    assert w.mode == "simulation" and w.btn_sim.isChecked()
    assert len(vp.overlays) == 2                                  # the picked faces are highlighted
    assert {k[0] for k, _g in vp.overlays} == {"fixed", "force"}  # … each box's in its own colour
    assert vp.overlay_colors["fixed"] != vp.overlay_colors["force"]
    assert "•" in w.doc_label.text()                              # the setup is an unsaved change
    assert panel.run_btn.isEnabled()
    vp.hover = Pick("face", (pid, 0))                             # the mouse was over the part before the run
    panel.run()
    assert vp.hover is None                                       # (its outline would float over the results)
    res = panel.result
    assert res is not None, panel.status.text()
    # a 40 mm cantilever, 30 wide and 10 deep, 200 N at its end: σ = 6FL / bh² = 16 MPa at the root
    assert res.max_von_mises == pytest.approx(16.0, rel=0.25)
    assert vp.sim_view is not None and len(vp.sim_view["tris"])
    assert panel.key.unit == "MPa" and panel.key.hi == pytest.approx(res.max_von_mises)   # the key, in the panel
    assert pid not in {p for p, *_ in vp.parts}                   # the results are drawn in the part's place
    assert not vp.overlays
    assert "Safety factor" in panel.res_lines[2].text()
    panel.show_what.setCurrentIndex(1)                            # deflection
    assert vp.sim_view is not None
    w.close_simulation()
    assert w.mode == "idle" and vp.sim_view is None and not vp.overlay_colors
    assert pid in {p for p, *_ in vp.parts}


def test_the_setup_is_kept_with_the_document(monkeypatch, tmp_path):
    from test_nav import _window
    app, w, vp = _window()
    panel, _pid = _set_up(w)
    w.close_simulation()
    s = w.doc.simulation
    assert len(s["fixed"]) == 1 and len(s["force"]["faces"]) == 1 and s["force"]["value"] == "200"
    again = Document.from_dict(json.loads(w.doc.to_json()))
    assert again.simulation == s
    w.toggle_simulation()                                         # opening again shows it as it was
    assert len(w.sim_panel.fields["fixed"].items) == 1 and w.sim_panel.force.text() == "200"
    assert w.sim_panel.run_btn.isEnabled()
    w.close_simulation()


def test_editing_the_model_clears_old_results(monkeypatch):
    from test_nav import _window
    monkeypatch.setenv("FREESHAPE_NO_SIM_WORKER", "1")
    app, w, vp = _window()
    panel, _pid = _set_up(w)
    panel.run()
    assert panel.result is not None
    ext = next(f for f in w.doc.features if f["type"] == "extrude")
    ext = dict(ext, params=dict(ext["params"], depth=14))
    w.doc.replace_feature(ext)                                    # the block gets deeper
    app.processEvents()
    assert panel.result is None and vp.sim_view is None
    assert len(panel.fields["fixed"].items) == 1                  # the picks follow the model
    assert len(vp.overlays) == 2
    w.close_simulation()


def test_what_is_missing_is_said():
    from test_nav import _window
    app, w, vp = _window()
    w.toggle_simulation()
    panel = w.sim_panel
    assert not panel.run_btn.isEnabled() and "fixed" in panel.status.text()
    pid, fixed, _loaded = _end_faces(w.doc)
    panel.handle_pick(Pick("face", (pid, fixed)))
    assert not panel.run_btn.isEnabled() and "force" in panel.status.text()
    panel.handle_pick(Pick("overlay", ("fixed", 0)))              # a click on a highlighted face takes it out
    assert not panel.fields["fixed"].items
    w.close_simulation()


def test_runs_in_the_background_process(monkeypatch):
    from PySide6.QtWidgets import QApplication
    from test_nav import _window
    monkeypatch.delenv("FREESHAPE_NO_SIM_WORKER", raising=False)
    app, w, vp = _window()
    panel, _pid = _set_up(w)
    panel.run()
    assert panel.run_btn.text() == "Cancel"                       # running: the window carries on meanwhile
    t0 = time.time()
    while panel.runner.running and time.time() - t0 < 120:
        QApplication.processEvents()
        time.sleep(0.02)
    assert panel.result is not None, panel.status.text()
    assert panel.run_btn.text() == "Run"
    w.close_simulation()


def test_editing_a_feature_closes_the_panel_and_keeps_the_setup():
    """A double-click on a feature in the list did nothing while the panel was open (found trying it by hand)."""
    from test_nav import _window
    app, w, vp = _window()
    _set_up(w)
    ext = next(f for f in w.doc.features if f["type"] == "extrude")
    w.left.features.editRequested.emit(ext["id"])                 # what a double-click in the list sends
    assert w.mode == "dialog" and w.sim_panel is None and not w.btn_sim.isChecked()
    w.cancel_dialog()
    assert len(w.doc.simulation["fixed"]) == 1                     # kept for the next Run
    sk = next(f for f in w.doc.features if f["type"] == "sketch")
    w.toggle_simulation()
    w.left.features.editRequested.emit(sk["id"])
    assert w.mode == "sketch" and w.sim_panel is None
    w.cancel_sketch()


def test_faces_on_two_parts_are_refused_before_running():
    from freeshape import api as fs
    from test_nav import _window
    app, w, vp = _window()
    f = w.doc.make_feature("import")
    b64, meta = K.pack_import([(fs.box(10, 10, 10, at=(100, 0, 0)), "Cube", None, {})])
    f["params"] = {"brep": b64, "meta": meta, "filename": "cube.brep"}
    w.doc.add_feature(f)
    w.toggle_simulation()
    panel = w.sim_panel
    (block, cube) = sorted(w.doc.state.parts, key=lambda pid: K.bbox(w.doc.state.parts[pid].shape)[0][0])
    panel.handle_pick(Pick("face", (block, 0)))
    panel.activate(panel.fields["force"])
    panel.handle_pick(Pick("face", (cube, 0)))
    panel.force.setText("10")
    panel.force.textEdited.emit("10")
    assert not panel.run_btn.isEnabled() and "one part at a time" in panel.status.text()
    w.close_simulation()


def _heat_set_up(w, watts="5"):
    """Heat mode: 5 W into the block's underside (x0..40, y0..30, z = 0), still air, an anodised finish."""
    w.toggle_simulation()
    panel = w.sim_panel
    panel.set_kind("heat")
    (pid, part), = w.doc.state.parts.items()
    bottom = next(i for i, f in enumerate(K.faces(part.shape)) if abs(K.face_info(f)["c"][2]) < 1e-6)
    assert panel.active_field is panel.fields["heat"]
    panel.handle_pick(Pick("face", (pid, bottom)))
    panel.material.setCurrentText("Aluminium 6061-T6")
    panel.power.setText(watts)
    panel.power.textEdited.emit(watts)
    return panel, pid


def test_heat_run_shows_temperatures(monkeypatch):
    from test_nav import _window
    monkeypatch.setenv("FREESHAPE_NO_SIM_WORKER", "1")
    app, w, vp = _window()
    panel, pid = _heat_set_up(w)
    assert not panel.heat_box.isHidden() and panel.stress_box.isHidden()
    assert {k[0] for k, _g in vp.overlays} == {"heat"}
    assert panel.run_btn.isEnabled(), panel.status.text()
    panel.run()
    res = panel.result
    from freeshape import simulation as sim
    assert isinstance(res, sim.HeatResult), panel.status.text()
    # a 40 × 30 × 10 aluminium block is all one temperature: 5 W off its other faces (0.0044 m²) by still air (8)
    # and radiation (ε 0.85, about 6 W/m²K near 100 °C) — somewhere round 80 °C above the air
    assert 60 < res.max_temperature - 25 < 120
    assert res.cooled == pytest.approx(5.0, rel=0.01)
    assert panel.key.unit == "°C" and "°C/W" in panel.res_lines[2].text()
    assert panel.exaggerate.isHidden() and panel.show_row.isHidden()
    assert pid not in {p for p, *_ in vp.parts} and vp.sim_view is not None
    w.close_simulation()


def test_switching_keeps_both_setups_and_they_are_saved(monkeypatch):
    from test_nav import _window
    app, w, vp = _window()
    panel, _pid = _heat_set_up(w)
    panel.finish.setCurrentText("Bare metal")
    panel.set_kind("stress")
    assert not panel.stress_box.isHidden() and not panel.fields["fixed"].items
    panel.set_kind("heat")
    assert len(panel.fields["heat"].items) == 1 and panel.power.text() == "5"
    w.close_simulation()
    again = Document.from_dict(json.loads(w.doc.to_json()))
    s = again.simulation
    assert s["kind"] == "heat" and s["heat"]["power"] == "5" and s["heat"]["finish"] == "Bare metal"
    w.toggle_simulation()                                         # opens in heat mode, as it was left
    assert w.sim_panel.kind == "heat" and not w.sim_panel.heat_box.isHidden()
    w.close_simulation()


def test_heat_runs_in_the_background_process(monkeypatch):
    from PySide6.QtWidgets import QApplication
    from test_nav import _window
    monkeypatch.delenv("FREESHAPE_NO_SIM_WORKER", raising=False)
    app, w, vp = _window()
    panel, _pid = _heat_set_up(w)
    panel.run()
    t0 = time.time()
    while panel.runner.running and time.time() - t0 < 120:
        QApplication.processEvents()
        time.sleep(0.02)
    from freeshape import simulation as sim
    assert isinstance(panel.result, sim.HeatResult), panel.status.text()
    w.close_simulation()


def test_heat_mistakes_are_said(monkeypatch):
    from test_nav import _window
    monkeypatch.setenv("FREESHAPE_NO_SIM_WORKER", "1")
    app, w, vp = _window()
    w.toggle_simulation()
    panel = w.sim_panel
    panel.set_kind("heat")
    assert not panel.run_btn.isEnabled() and "heat goes into" in panel.status.text()
    w.close_simulation()
    panel, pid = _heat_set_up(w)
    panel.h.setText("lots")
    panel.h.textEdited.emit("lots")
    assert not panel.run_btn.isEnabled() and "cooling coefficient" in panel.status.text()
    panel.h.setText("0")                                          # no cooling at all, and no radiation either:
    panel.h.textEdited.emit("0")
    panel.finish.setCurrentText("No radiation")
    panel.run()                                                   # the solver says why, and it stays said
    assert panel.result is None and "nowhere to go" in panel.status.text()
    w.close_simulation()


def test_one_simulation_button_opens_the_panel_as_it_was_left():
    from test_nav import _window
    app, w, vp = _window()
    w.btn_sim.click()
    assert w.mode == "simulation" and w.btn_sim.isChecked() and w.sim_panel.kind == "stress"
    w.sim_panel.kind_btns["heat"].click()                         # the panel's own switch
    assert w.sim_panel.kind == "heat" and w.sim_panel.kind_btns["heat"].icon().isNull()   # (text only)
    w.btn_sim.click()                                             # closes it
    assert w.mode == "idle" and not w.btn_sim.isChecked()
    w.btn_sim.click()                                             # opens it again in heat, as it was left
    assert w.sim_panel.kind == "heat"
    w.close_simulation()
