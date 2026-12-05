"""Heat simulation: steady conduction with convection and radiation, checked against textbook answers."""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np  # noqa: E402
import pytest  # noqa: E402

pytest.importorskip("gmsh")
pytest.importorskip("skfem")

from freeshape import api as fs, kernel as K, simulation as sim  # noqa: E402


def _at(shape, axis, value):
    return [i for i, f in enumerate(K.faces(shape)) if abs(K.face_info(f)["c"][axis] - value) < 1e-6]


def test_conduction_along_a_bar():
    """10 W through 100 mm of 10 × 10 aluminium: ΔT = PL / kA = 59.9 K (and lengths in mm are scaled right)."""
    bar = fs.box(100, 10, 10)
    hot, cold = _at(bar, 0, 100), _at(bar, 0, 0)
    sides = [i for i in range(6) if i not in hot + cold]
    r = sim.run_heat(bar, sim.HeatSetup(heat_faces=hot, power=10, fixed_faces=cold, fixed_temp=20, insulated=sides,
                                        mesh_size=4))
    assert r.max_temperature == pytest.approx(20 + 10 * 0.1 / (167 * 1e-4), abs=0.05)
    mid = np.abs(r.nodes[:, 0] - 50) < 1e-6
    assert r.temperature[mid].mean() == pytest.approx(20 + 10 * 0.05 / (167 * 1e-4), abs=0.05)
    assert r.thermal_resistance == pytest.approx((r.heat_face_temp - 25) / 10)


def test_convection_cools_a_small_copper_cube():
    """Copper this small is all one temperature: ambient + P / hA."""
    c = fs.box(10, 10, 10)
    r = sim.run_heat(c, sim.HeatSetup(material="Copper C110", heat_faces=_at(c, 2, 0), power=0.1, h=100,
                                      emissivity=0, ambient=25, mesh_size=3))
    assert r.temperature.mean() == pytest.approx(25 + 0.1 / (100 * 5e-4), abs=0.01)
    assert r.cooled == pytest.approx(0.1, rel=1e-3)                  # what goes in comes out


def test_pin_fin_matches_the_fin_formula():
    fin = fs.box(4, 4, 60)
    r = sim.run_heat(fin, sim.HeatSetup(fixed_faces=_at(fin, 2, 0), fixed_temp=80, h=50, emissivity=0, ambient=20,
                                        mesh_size=2))
    P, A = 0.016, 16e-6
    m = math.sqrt(50 * P / (167 * A))
    Lc = 0.060 + A / P                                               # tip convection: the corrected length
    tip = r.temperature[np.abs(r.nodes[:, 2] - 60) < 1e-6].mean()
    assert tip == pytest.approx(20 + 60 / math.cosh(m * Lc), abs=0.1)
    assert r.cooled == pytest.approx(math.sqrt(50 * P * 167 * A) * 60 * math.tanh(m * Lc), rel=0.01)


def test_radiation_alone():
    """1 W radiated from five 20 mm faces: P = εσA(T⁴ − Ta⁴)."""
    c = fs.box(20, 20, 20)
    r = sim.run_heat(c, sim.HeatSetup(material="Copper C110", heat_faces=_at(c, 2, 0), power=1.0, h=0,
                                      emissivity=1.0, ambient=25, mesh_size=5))
    t = (298.15 ** 4 + 1.0 / (sim.SIGMA * 5 * 4e-4)) ** 0.25 - 273.15
    assert r.temperature.mean() == pytest.approx(t, abs=0.1)
    assert r.cooled == pytest.approx(1.0, rel=1e-3)


def test_radiation_and_convection_together_run_cooler():
    c = fs.box(20, 20, 20)
    kw = dict(material="Copper C110", heat_faces=_at(c, 2, 0), power=1.0, h=8, ambient=25, mesh_size=5)
    shiny = sim.run_heat(c, sim.HeatSetup(emissivity=0.05, **kw))
    black = sim.run_heat(c, sim.HeatSetup(emissivity=0.85, **kw))
    assert black.max_temperature < shiny.max_temperature - 10       # an anodised finish matters in still air


def test_heat_results_survive_the_worker_file(tmp_path):
    c = fs.box(10, 10, 10)
    r = sim.run_heat(c, sim.HeatSetup(heat_faces=_at(c, 2, 0), power=1, h=20, mesh_size=4))
    sim.save_heat_result(r, tmp_path / "r.npz")
    back = sim.load_any_result(tmp_path / "r.npz")
    assert isinstance(back, sim.HeatResult) and back.max_temperature == pytest.approx(r.max_temperature)
    assert back.thermal_resistance == pytest.approx(r.thermal_resistance)
    setup = sim.HeatSetup(heat_faces=[1], power=3, insulated=[2], h=12, emissivity=0.1)
    assert sim.heat_setup_from_dict(sim.heat_setup_to_dict(setup)) == setup


def test_heat_mistakes_are_explained():
    c = fs.box(10, 10, 10)
    with pytest.raises(sim.SimulationError, match="watts"):
        sim.run_heat(c, sim.HeatSetup())
    with pytest.raises(sim.SimulationError, match="nowhere to go"):
        sim.run_heat(c, sim.HeatSetup(heat_faces=[0], power=1, insulated=[1, 2, 3, 4, 5]))
    with pytest.raises(sim.SimulationError, match="nowhere to go"):
        sim.run_heat(c, sim.HeatSetup(heat_faces=[0], power=1, h=0, emissivity=0))
