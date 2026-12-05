"""Simulation: linear static stress, checked against hand calculations."""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np  # noqa: E402
import pytest  # noqa: E402

pytest.importorskip("gmsh")
pytest.importorskip("skfem")

from freeshape import api as fs, kernel as K, simulation as sim  # noqa: E402


def _faces_at(shape, axis, value):
    """Faces whose centroid lies at `value` along `axis`."""
    return [i for i, f in enumerate(K.faces(shape)) if abs(sim._face_props(f)[1][axis] - value) < 1e-6]


def test_cantilever_matches_beam_theory():
    L, b, h, F = 100.0, 10.0, 10.0, 100.0
    beam = fs.box(L, b, h)
    res = sim.run(beam, sim.Setup(material="Steel S235", supports=_faces_at(beam, 0, 0.0),
                                  loads=[sim.Load(faces=_faces_at(beam, 0, L), force=(0, 0, -F))], mesh_size=2.5))
    I = b * h ** 3 / 12
    E = sim.MATERIALS["Steel S235"].E
    tip = res.displacement[np.abs(res.nodes[:, 0] - L) < 1e-6, 2].mean()
    assert tip == pytest.approx(-F * L ** 3 / (3 * E * I), rel=0.03)          # δ = FL³ / 3EI
    mid_top = (np.abs(res.nodes[:, 0] - 50) < 2.0) & (np.abs(res.nodes[:, 2] - h) < 1e-6)
    assert res.von_mises[mid_top].mean() == pytest.approx(F * 50 * (h / 2) / I, rel=0.05)   # σ = Mc / I
    assert res.max_von_mises == pytest.approx(F * L * (h / 2) / I, rel=0.15)                # at the root
    assert res.safety_factor == pytest.approx(235 / res.max_von_mises)


def test_pressure_on_a_column():
    col = fs.box(10, 10, 40)
    res = sim.run(col, sim.Setup(material="Aluminium 6061-T6", supports=_faces_at(col, 2, 0.0),
                                 loads=[sim.Load(faces=_faces_at(col, 2, 40.0), pressure=10.0)], mesh_size=2.5))
    middle = np.abs(res.nodes[:, 2] - 20) < 3
    assert res.von_mises[middle].mean() == pytest.approx(10.0, rel=0.05)          # σ = p, away from the ends
    top = np.abs(res.nodes[:, 2] - 40) < 1e-6
    assert res.displacement[top, 2].mean() < 0                                    # pressed down, not pulled up


def test_round_faces_are_found():
    """gmsh numbers faces its own way: a cylinder's flat ends must still be matched to the right faces."""
    r, H, F = 5.0, 40.0, 1000.0
    rod = fs.cylinder(r, H)
    res = sim.run(rod, sim.Setup(material="Steel S235", supports=_faces_at(rod, 2, 0.0),
                                 loads=[sim.Load(faces=_faces_at(rod, 2, H), force=(0, 0, -F))], mesh_size=1.5))
    middle = np.abs(res.nodes[:, 2] - H / 2) < 3
    assert res.von_mises[middle].mean() == pytest.approx(F / (math.pi * r * r), rel=0.05)


def test_mistakes_are_explained():
    part = fs.box(10, 10, 10)
    with pytest.raises(sim.SimulationError, match="Fix at least one face"):
        sim.run(part, sim.Setup(loads=[sim.Load(faces=[1], force=(0, 0, -1))]))
    with pytest.raises(sim.SimulationError, match="force or a pressure"):
        sim.run(part, sim.Setup(supports=[0]))
    with pytest.raises(sim.SimulationError, match="Unknown material"):
        sim.run(part, sim.Setup(material="Cheese", supports=[0], loads=[sim.Load(faces=[1], force=(0, 0, -1))]))
    with pytest.raises(sim.SimulationError, match="isn't on this part"):
        sim.run(part, sim.Setup(supports=[0], loads=[sim.Load(faces=[99], force=(0, 0, -1))]))
