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


def _by_skfem(nodes, tets, tris_by_face, fixed, loaded, force, pressure, mat):
    """The same problem by a general finite element library: vertex displacements."""
    from skfem import Basis, ElementTetP2, ElementVector, FacetBasis, LinearForm, MeshTet, asm, condense, solve
    from skfem.helpers import dot
    from skfem.models.elasticity import lame_parameters, linear_elasticity
    mesh, elem = MeshTet(nodes.T.copy(), tets.T.copy()), ElementVector(ElementTetP2())
    basis = Basis(mesh, elem, intorder=2)
    area = sum(np.linalg.norm(np.cross(nodes[t[:, 1]] - nodes[t[:, 0]], nodes[t[:, 2]] - nodes[t[:, 0]]), axis=1).sum() / 2
               for t in (tris_by_face[i] for i in loaded))

    @LinearForm
    def push(v, w):
        return sum(force[k] / area * v[k] for k in range(3)) - pressure * dot(w.n, v)
    b = asm(push, FacetBasis(mesh, elem, facets=sim._facet_ids(mesh, np.vstack([tris_by_face[i] for i in loaded])),
                             intorder=3))
    D = basis.get_dofs(facets=sim._facet_ids(mesh, np.vstack([tris_by_face[i] for i in fixed]))).all()
    u = solve(*condense(asm(linear_elasticity(*lame_parameters(mat.E, mat.nu)), basis), b, D=D))
    return u[basis.nodal_dofs].T


@pytest.mark.parametrize("rounds", [600, 1])           # 1: conjugate gradients give up, and it's solved directly
def test_matches_a_general_library(monkeypatch, rounds):
    from freeshape import elasticity
    old = elasticity._solve
    monkeypatch.setattr(elasticity, "_solve", lambda *a: old(*a, rounds=rounds))
    rod = fs.cylinder(6.0, 20.0)
    mesh = sim._mesh(rod, 3.0)
    monkeypatch.setattr(sim, "_mesh", lambda *_: mesh)
    side = [i for i in range(3) if i not in _faces_at(rod, 2, 0.0) + _faces_at(rod, 2, 20.0)]
    fixed, loaded = _faces_at(rod, 2, 0.0), side + _faces_at(rod, 2, 20.0)
    res = sim.run(rod, sim.Setup(material="Nylon PA12", supports=fixed,
                                 loads=[sim.Load(faces=loaded, force=(30, -20, 10), pressure=0.7)]))
    ref = _by_skfem(*mesh, fixed, loaded, (30, -20, 10), 0.7, sim.MATERIALS["Nylon PA12"])
    assert np.abs(res.displacement - ref).max() < 1e-5 * np.abs(ref).max()


def test_separate_pieces():
    from OCP.BRep import BRep_Builder
    from OCP.TopoDS import TopoDS_Compound
    both, build = TopoDS_Compound(), BRep_Builder()
    build.MakeCompound(both)
    build.Add(both, fs.box(10, 10, 20))
    build.Add(both, fs.box(10, 10, 20, at=(30, 0, 0)))
    bottoms, tops = _faces_at(both, 2, 0.0), _faces_at(both, 2, 20.0)
    assert len(bottoms) == len(tops) == 2
    near = [i for i in tops if sim._face_props(K.faces(both)[i])[1][0] < 15]
    held = [i for i in bottoms if sim._face_props(K.faces(both)[i])[1][0] < 15]

    def run(supports, loaded):
        return sim.run(both, sim.Setup(supports=supports, loads=[sim.Load(faces=loaded, force=(100, 0, 0))], mesh_size=5))
    res = run(held, near)                                                         # the other piece just stands there
    far = res.nodes[:, 0] > 15
    assert far.any() and not res.displacement[far].any() and not res.von_mises[far].any()
    assert res.max_displacement > 0
    with pytest.raises(sim.SimulationError, match="pushed but not held"):
        run(held, tops)
    assert run(bottoms, tops).displacement[far].any()
