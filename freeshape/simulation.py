"""Linear static stress analysis of a part: fixed faces, forces and pressures on faces, one material.

    from freeshape import simulation as sim
    res = sim.run(shape, sim.Setup(material="Aluminium 6061-T6",
                                   supports=[3], loads=[sim.Load(faces=[7], force=(0, 0, -200))]))
    res.max_von_mises, res.max_displacement, res.safety_factor

Faces are indices into kernel.faces(shape). Units: millimetres, newtons, megapascals (N/mm²).

How it works: gmsh fills the solid with tetrahedra; scikit-fem solves linear elasticity on them with quadratic
(10-node) elements, which bend correctly where 4-node ones are far too stiff; the stress is projected onto the mesh
nodes for the colour plot. Linear means small deflections and stresses below yield — the safety factor tells you
whether that held. Each material is isotropic: a 3D-printed part is weaker across its layers than this assumes.
"""
from __future__ import annotations

import math
import os
import tempfile
from dataclasses import dataclass, field

import numpy as np


@dataclass(frozen=True)
class Material:
    name: str
    E: float            # Young's modulus, MPa
    nu: float           # Poisson's ratio
    density: float      # g/cm³
    yield_strength: float   # MPa (tensile yield, or tensile strength for plastics that don't yield clearly)
    k: float = 0.0          # thermal conductivity, W/(m·K)


MATERIALS = {m.name: m for m in (
    Material("Steel S235", 210000, 0.30, 7.85, 235, 50.0),
    Material("Steel S355", 210000, 0.30, 7.85, 355, 45.0),
    Material("Stainless steel 304", 193000, 0.29, 8.00, 215, 16.2),
    Material("Aluminium 6061-T6", 68900, 0.33, 2.70, 276, 167.0),
    Material("Aluminium 6082-T6", 70000, 0.33, 2.70, 250, 180.0),
    Material("Copper C110", 117000, 0.33, 8.94, 200, 391.0),
    Material("Brass C360", 97000, 0.31, 8.50, 310, 115.0),
    Material("Titanium Ti-6Al-4V", 113800, 0.342, 4.43, 880, 6.7),
    Material("ABS", 2300, 0.35, 1.05, 40, 0.17),
    Material("PLA", 3500, 0.36, 1.24, 50, 0.13),
    Material("PETG", 2100, 0.38, 1.27, 50, 0.20),
    Material("Nylon PA12", 1700, 0.39, 1.01, 48, 0.25),
    Material("Polycarbonate", 2400, 0.37, 1.20, 62, 0.20),
)}


@dataclass
class Load:
    """On faces: a force (N, total, spread evenly over their area, in a fixed direction), a force pushing square into
    each face (N, total: normal_force), and / or a pressure (MPa, pushing into the faces)."""
    faces: list
    force: tuple = (0.0, 0.0, 0.0)
    pressure: float = 0.0
    normal_force: float = 0.0


@dataclass
class Setup:
    material: str = "Steel S235"
    supports: list = field(default_factory=list)      # faces held fixed
    loads: list = field(default_factory=list)          # Load
    mesh_size: float | None = None                     # longest element edge, mm (None: from the part's size)


@dataclass
class Result:
    nodes: np.ndarray           # (n, 3) mesh vertices, mm
    tets: np.ndarray            # (m, 4) vertex indices
    surface: np.ndarray         # (k, 3) boundary triangles (vertex indices), for drawing
    surface_face: np.ndarray    # (k,) the part's face (kernel.faces index) each boundary triangle lies on
    displacement: np.ndarray    # (n, 3) mm
    von_mises: np.ndarray       # (n,) MPa, at the vertices
    material: Material

    @property
    def max_von_mises(self) -> float:
        return float(self.von_mises.max())

    @property
    def max_displacement(self) -> float:
        return float(np.linalg.norm(self.displacement, axis=1).max())

    @property
    def safety_factor(self) -> float:
        m = self.max_von_mises
        return self.material.yield_strength / m if m > 0 else math.inf

    def summary(self) -> str:
        return (f"{self.material.name}: max stress {self.max_von_mises:.3g} MPa, max deflection "
                f"{self.max_displacement:.3g} mm, safety factor {self.safety_factor:.3g} "
                f"({len(self.nodes)} nodes, {len(self.tets)} elements)")


class SimulationError(Exception):
    pass


# ---------------------------------------------------------------------- meshing
def _face_props(face):
    from OCP.BRepGProp import BRepGProp
    from OCP.GProp import GProp_GProps
    g = GProp_GProps()
    BRepGProp.SurfaceProperties_s(face, g)
    c = g.CentreOfMass()
    return g.Mass(), np.array([c.X(), c.Y(), c.Z()])


def _mesh(shape, mesh_size):
    """Tetrahedra for the solid, and for each of its B-rep faces (kernel.faces order) the boundary triangles on it.
    gmsh numbers surfaces its own way, so each is matched to a face by its area and centroid."""
    import gmsh
    from OCP.BRepTools import BRepTools
    from . import kernel as K

    faces = K.faces(shape)
    props = [_face_props(f) for f in faces]
    lo, hi = K.bbox(shape)
    diag = float(np.linalg.norm(np.asarray(hi) - np.asarray(lo)))
    size = mesh_size or diag / 25.0

    fd, path = tempfile.mkstemp(suffix=".brep")
    os.close(fd)
    started = False
    try:
        BRepTools.Write_s(shape, path)
        gmsh.initialize(interruptible=False)
        started = True
        gmsh.option.setNumber("General.Terminal", 0)
        gmsh.option.setNumber("General.Verbosity", 1)
        gmsh.model.add("part")
        gmsh.model.occ.importShapes(path)
        gmsh.model.occ.synchronize()
        if not gmsh.model.getEntities(3):
            raise SimulationError("Simulation needs a solid part (this one has no volume)")
        gmsh.option.setNumber("Mesh.MeshSizeMax", size)
        gmsh.option.setNumber("Mesh.MeshSizeMin", size / 20.0)
        gmsh.option.setNumber("Mesh.MeshSizeFromCurvature", 16)      # elements round a full circle: fillets, holes
        gmsh.option.setNumber("Mesh.Algorithm3D", 1)
        gmsh.option.setNumber("Mesh.Optimize", 1)
        gmsh.model.mesh.generate(3)

        tags, coords, _ = gmsh.model.mesh.getNodes()
        nodes = coords.reshape(-1, 3)
        index = np.full(int(tags.max()) + 1, -1, dtype=np.int64)
        index[tags.astype(np.int64)] = np.arange(len(tags))
        tets = []
        for _, vol in gmsh.model.getEntities(3):
            types, _, conn = gmsh.model.mesh.getElements(3, vol)
            for t, c in zip(types, conn):
                if t == 4:                                         # 4-node tetrahedron
                    tets.append(index[c.astype(np.int64)].reshape(-1, 4))
        if not tets:
            raise SimulationError("The part couldn't be meshed")
        tets = np.vstack(tets)

        tris_by_face = [[] for _ in faces]
        scale = max(diag, 1e-9)
        for _, surf in gmsh.model.getEntities(2):
            area = gmsh.model.occ.getMass(2, surf)
            centre = np.array(gmsh.model.occ.getCenterOfMass(2, surf))
            best, err = None, math.inf
            for i, (a, c) in enumerate(props):
                e = abs(a - area) / max(a, area, 1e-12) + np.linalg.norm(c - centre) / scale
                if e < err:
                    best, err = i, e
            types, _, conn = gmsh.model.mesh.getElements(2, surf)
            for t, c in zip(types, conn):
                if t == 2 and best is not None and err < 1e-3:     # 3-node triangle
                    tris_by_face[best].append(index[c.astype(np.int64)].reshape(-1, 3))
        tris_by_face = [np.vstack(t) if t else np.zeros((0, 3), np.int64) for t in tris_by_face]
    finally:
        if started:
            gmsh.finalize()
        try:
            os.remove(path)
        except OSError:
            pass

    used = np.unique(tets)                                          # drop nodes no tetrahedron uses (on edges only)
    remap = np.full(len(nodes), -1, dtype=np.int64)
    remap[used] = np.arange(len(used))
    nodes = nodes[used]
    tets = remap[tets]
    tris_by_face = [remap[t] for t in tris_by_face]
    a, b, c, d = (nodes[tets[:, k]] for k in range(4))              # every tetrahedron positively oriented
    neg = np.einsum("ij,ij->i", np.cross(b - a, c - a), d - a) < 0
    tets[neg, 2], tets[neg, 3] = tets[neg, 3], tets[neg, 2].copy()
    return nodes, tets, tris_by_face


# ---------------------------------------------------------------------- solving
def _facet_ids(mesh, tris):
    """skfem facet numbers of boundary triangles (given by vertex indices)."""
    if len(tris) == 0:
        return np.zeros(0, dtype=np.int64)
    lookup = {tuple(f): i for i, f in enumerate(np.sort(mesh.facets, axis=0).T)}
    ids = [lookup.get(tuple(t)) for t in np.sort(tris, axis=1)]
    return np.array([i for i in ids if i is not None], dtype=np.int64)


def run(shape, setup: Setup, progress=None) -> Result:
    """Solve; progress(text) is called between the steps."""
    from skfem import Basis, ElementTetP2, ElementVector, FacetBasis, LinearForm, MeshTet, asm, condense, solve
    from skfem.helpers import dot, sym_grad
    from skfem.models.elasticity import lame_parameters, linear_elasticity, linear_stress

    say = progress or (lambda text: None)
    try:
        mat = MATERIALS[setup.material]
    except KeyError:
        raise SimulationError(f"Unknown material {setup.material!r}") from None
    if not setup.supports:
        raise SimulationError("Fix at least one face, or the part would fly away")
    if not setup.loads or not any(any(ld.force) or ld.pressure or ld.normal_force for ld in setup.loads):
        raise SimulationError("Add a force or a pressure")

    say("Meshing")
    nodes, tets, tris_by_face = _mesh(shape, setup.mesh_size)
    nf = len(tris_by_face)
    for i in list(setup.supports) + [f for ld in setup.loads for f in ld.faces]:
        if not 0 <= i < nf:
            raise SimulationError(f"Face {i} isn't on this part")

    say(f"Solving ({len(tets)} elements)")
    mesh = MeshTet(nodes.T.copy(), tets.T.copy())
    elem = ElementVector(ElementTetP2())
    basis = Basis(mesh, elem, intorder=2)
    lam, mu = lame_parameters(mat.E, mat.nu)
    K = asm(linear_elasticity(lam, mu), basis)

    f = np.zeros(K.shape[0])
    for ld in setup.loads:
        tris = np.vstack([tris_by_face[i] for i in ld.faces])
        facets = _facet_ids(mesh, tris)
        if len(facets) == 0:
            raise SimulationError("A loaded face has no mesh on it")
        fb = FacetBasis(mesh, elem, facets=facets, intorder=3)
        a, b, c = (nodes[tris[:, k]] for k in range(3))
        area = 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1).sum()
        p = float(ld.pressure or 0.0) + float(ld.normal_force or 0.0) / area
        if p:

            @LinearForm
            def push(v, w):
                return -p * dot(w.n, v)                    # w.n points out of the part: pressure pushes in
            f += asm(push, fb)
        if any(ld.force):
            t = np.asarray(ld.force, float) / area        # traction, MPa

            @LinearForm
            def pull(v, w, t=t):
                return t[0] * v[0] + t[1] * v[1] + t[2] * v[2]
            f += asm(pull, fb)

    fixed = _facet_ids(mesh, np.vstack([tris_by_face[i] for i in setup.supports]))
    if len(fixed) == 0:
        raise SimulationError("A fixed face has no mesh on it")
    D = basis.get_dofs(facets=fixed).all()
    u = solve(*condense(K, f, D=D), solver=_spd_solver)

    say("Working out the stress")
    # the stress at each element's corners, averaged at every mesh vertex over the elements round it (a projection
    # overshoots beside a rigid support, leaving blue patches in the red there)
    corners = np.array([[0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0], [0.0, 0.0, 0.0, 1.0]])
    at_corners = Basis(mesh, elem, quadrature=(corners, np.full(4, 1.0 / 24.0)))
    s = linear_stress(lam, mu)(sym_grad(at_corners.interpolate(u)))         # (3, 3, elements, 4 corners)
    vm = np.sqrt(0.5 * ((s[0, 0] - s[1, 1]) ** 2 + (s[1, 1] - s[2, 2]) ** 2 + (s[2, 2] - s[0, 0]) ** 2)
                 + 3.0 * (s[0, 1] ** 2 + s[1, 2] ** 2 + s[2, 0] ** 2))
    vm_nodes = np.zeros(mesh.nvertices)
    count = np.zeros(mesh.nvertices)
    np.add.at(vm_nodes, mesh.t.T, vm)
    np.add.at(count, mesh.t.T, 1.0)
    vm_nodes /= np.maximum(count, 1.0)
    disp = u[basis.nodal_dofs].T                           # vertex displacements

    surface = np.vstack([t for t in tris_by_face if len(t)]) if any(len(t) for t in tris_by_face) \
        else np.zeros((0, 3), np.int64)
    surface_face = np.concatenate([np.full(len(t), i, np.int64) for i, t in enumerate(tris_by_face)]) \
        if len(surface) else np.zeros(0, np.int64)
    surface = _orient_outward(nodes, tets, surface)
    return Result(nodes=nodes, tets=tets, surface=surface, surface_face=surface_face, displacement=disp,
                  von_mises=vm_nodes, material=mat)


DIRECT_LIMIT = 130_000      # unknowns: a direct solve up to this (a Fine bracket, 92 000: 11 s, 1.9 GB), conjugate
                            # gradients above, whose memory stays small (a direct solve of 250 000 took 9 GB, 5 min)


def _spd_solver(A, b, **_):
    """Solve the stiffness system, symmetric positive definite."""
    import scipy.sparse.linalg as sla
    A = A.tocsc()
    if A.shape[0] <= DIRECT_LIMIT:
        return sla.splu(A, permc_spec="MMD_AT_PLUS_A", options=dict(SymmetricMode=True)).solve(b)
    d = A.diagonal()
    x, info = sla.cg(A, b, M=sla.LinearOperator(A.shape, lambda r: r / d, dtype=float), rtol=1e-9,
                     maxiter=50 * A.shape[0])
    if info != 0:
        raise SimulationError("The solver didn't settle on an answer — try a coarser mesh")
    return x


def _orient_outward(nodes, tets, tris):
    """Boundary triangles turned to face out of the part (for shading): each lies on one tetrahedron, whose fourth
    corner is inside."""
    if not len(tris):
        return tris
    n = np.int64(len(nodes))

    def keys(t):
        t = np.sort(t, axis=1).astype(np.int64)
        return (t[:, 0] * n + t[:, 1]) * n + t[:, 2]
    faces = np.concatenate([tets[:, [1, 2, 3]], tets[:, [0, 2, 3]], tets[:, [0, 1, 3]], tets[:, [0, 1, 2]]])
    opp = np.concatenate([tets[:, 0], tets[:, 1], tets[:, 2], tets[:, 3]])
    fk = keys(faces)
    order = np.argsort(fk)
    fk, opp = fk[order], opp[order]
    tk = keys(tris)
    at = np.clip(np.searchsorted(fk, tk), 0, len(fk) - 1)
    found = fk[at] == tk
    a, b, c = (nodes[tris[:, k]] for k in range(3))
    inward = np.einsum("ij,ij->i", np.cross(b - a, c - a), nodes[opp[at]] - a) > 0
    flip = found & inward
    out = tris.copy()
    out[flip, 1], out[flip, 2] = tris[flip, 2], tris[flip, 1]
    return out


def save_result(res: Result, path):
    """Write a result as .npz (the background worker hands it to the window this way)."""
    np.savez_compressed(path, nodes=res.nodes, tets=res.tets, surface=res.surface, surface_face=res.surface_face,
                        displacement=res.displacement, von_mises=res.von_mises, material=np.array(res.material.name))


def load_result(path) -> Result:
    d = np.load(path, allow_pickle=False)
    return Result(nodes=d["nodes"], tets=d["tets"], surface=d["surface"], surface_face=d["surface_face"],
                  displacement=d["displacement"], von_mises=d["von_mises"], material=MATERIALS[str(d["material"])])


def setup_to_dict(setup: Setup) -> dict:
    return {"material": setup.material, "supports": list(setup.supports), "mesh_size": setup.mesh_size,
            "loads": [{"faces": list(ld.faces), "force": list(ld.force), "pressure": ld.pressure,
                       "normal_force": ld.normal_force} for ld in setup.loads]}


def setup_from_dict(d) -> Setup:
    return Setup(material=d["material"], supports=list(d["supports"]), mesh_size=d.get("mesh_size"),
                 loads=[Load(faces=list(ld["faces"]), force=tuple(ld.get("force", (0, 0, 0))),
                             pressure=float(ld.get("pressure", 0.0)), normal_force=float(ld.get("normal_force", 0.0)))
                        for ld in d["loads"]])


# ---------------------------------------------------------------------- heat
SIGMA = 5.670374e-8             # Stefan–Boltzmann, W/(m²·K⁴)


@dataclass
class HeatSetup:
    """Steady heat flow: power into some faces, others held at a temperature or insulated, and every other face
    cooled by convection (h) and radiation (emissivity) to the surroundings at `ambient`."""
    material: str = "Aluminium 6061-T6"
    heat_faces: list = field(default_factory=list)      # where the heat goes in
    power: float = 0.0                                  # W, total, spread over their area
    fixed_faces: list = field(default_factory=list)     # held at fixed_temp (a cold plate, water-cooled block)
    fixed_temp: float = 25.0                            # °C
    insulated: list = field(default_factory=list)       # no heat crosses them (on a circuit board, say)
    h: float = 8.0                                      # convection coefficient, W/(m²·K): about 8 in still air
    emissivity: float = 0.85                            # 0 = no radiation; anodised or painted about 0.85
    ambient: float = 25.0                               # °C, air and surroundings
    mesh_size: float | None = None


@dataclass
class HeatResult:
    nodes: np.ndarray
    tets: np.ndarray
    surface: np.ndarray
    surface_face: np.ndarray
    temperature: np.ndarray     # (n,) °C at the vertices
    material: Material
    power: float                # W in
    ambient: float
    heat_face_temp: float       # °C, average over the heated faces (what a chip sitting there sees)
    cooled: float               # W leaving by convection and radiation

    @property
    def max_temperature(self) -> float:
        return float(self.temperature.max())

    @property
    def min_temperature(self) -> float:
        return float(self.temperature.min())

    @property
    def thermal_resistance(self):
        """°C/W from the heated faces to the air, as heatsink data sheets give it (None without power in)."""
        return (self.heat_face_temp - self.ambient) / self.power if self.power > 0 else None

    def summary(self) -> str:
        r = self.thermal_resistance
        return (f"{self.material.name}: max {self.max_temperature:.4g} °C, min {self.min_temperature:.4g} °C"
                + (f", {r:.3g} °C/W" if r is not None else "") + f" ({len(self.nodes)} nodes, {len(self.tets)} elements)")


def run_heat(shape, setup: HeatSetup, progress=None) -> HeatResult:
    """Solve steady heat conduction (quadratic elements) with convection and radiation from the cooled faces;
    radiation makes it non-linear, so it's solved again with the cooling updated until the temperatures settle.
    Lengths are mm, so conductivities and coefficients are scaled from metres here."""
    from skfem import Basis, BilinearForm, ElementTetP2, FacetBasis, LinearForm, MeshTet, asm, condense, solve
    from skfem.helpers import dot, grad

    say = progress or (lambda text: None)
    try:
        mat = MATERIALS[setup.material]
    except KeyError:
        raise SimulationError(f"Unknown material {setup.material!r}") from None
    if not (setup.heat_faces and setup.power) and not setup.fixed_faces:
        raise SimulationError("Put heat into a face (and say how many watts), or hold a face at a temperature")

    say("Meshing")
    nodes, tets, tris_by_face = _mesh(shape, setup.mesh_size)
    nf = len(tris_by_face)
    for i in list(setup.heat_faces) + list(setup.fixed_faces) + list(setup.insulated):
        if not 0 <= i < nf:
            raise SimulationError(f"Face {i} isn't on this part")
    special = set(setup.heat_faces) | set(setup.fixed_faces) | set(setup.insulated)
    cooled_faces = [i for i in range(nf) if i not in special and len(tris_by_face[i])]
    cooling = setup.h > 0 or setup.emissivity > 0
    if not setup.fixed_faces and not (cooled_faces and cooling):
        raise SimulationError("The heat has nowhere to go: leave some faces cooled by the air (not insulated), or "
                              "hold one at a temperature")

    say(f"Solving ({len(tets)} elements)")
    mesh = MeshTet(nodes.T.copy(), tets.T.copy())
    elem = ElementTetP2()
    basis = Basis(mesh, elem, intorder=2)
    k = mat.k / 1000.0                                  # W/(mm·K)
    K = asm(BilinearForm(lambda u, v, w: k * dot(grad(u), grad(v))), basis)
    rhs = np.zeros(K.shape[0])

    def facets(faces):
        tris = [tris_by_face[i] for i in faces if len(tris_by_face[i])]
        return _facet_ids(mesh, np.vstack(tris)) if tris else np.zeros(0, np.int64)

    def area(faces):
        tot = 0.0
        for i in faces:
            t = tris_by_face[i]
            if len(t):
                a, b, c = (nodes[t[:, j]] for j in range(3))
                tot += 0.5 * np.linalg.norm(np.cross(b - a, c - a), axis=1).sum()
        return tot

    if setup.heat_faces and setup.power:
        q = float(setup.power) / area(setup.heat_faces)          # W/mm²
        rhs += asm(LinearForm(lambda v, w: q * v), FacetBasis(mesh, elem, facets=facets(setup.heat_faces), intorder=3))

    fb = FacetBasis(mesh, elem, facets=facets(cooled_faces), intorder=3) if cooled_faces and cooling else None
    D = basis.get_dofs(facets=facets(setup.fixed_faces)).all() if setup.fixed_faces else np.zeros(0, np.int64)
    x0 = np.zeros(K.shape[0])
    x0[D] = float(setup.fixed_temp)
    ta, tak = float(setup.ambient), float(setup.ambient) + 273.15
    h = float(setup.h) / 1e6                                  # W/(mm²·K)
    eps_sigma = float(setup.emissivity) * SIGMA / 1e6

    def cooling(T):
        """The cooled faces' terms for temperatures near T: convection h·(T − ambient), and radiation
        εσ(T⁴ − ambient⁴) taken as its tangent at T (Newton's method), so a few passes settle it."""
        tk = np.asarray(fb.interpolate(T)) + 273.15
        c = 4.0 * eps_sigma * tk ** 3                                  # d(radiation)/dT
        g = eps_sigma * (3.0 * tk ** 4 + tak ** 4) - c * 273.15        # what's left of it, moved across
        H = asm(BilinearForm(lambda u, v, w: (h + w.c) * u * v), fb, c=c)
        f = asm(LinearForm(lambda v, w: (h * ta + w.g) * v), fb, g=g)
        return H, f

    def h_rad(T):
        if fb is None or eps_sigma == 0:
            return None
        tk = np.asarray(fb.interpolate(T)) + 273.15
        return eps_sigma * (tk * tk + tak * tak) * (tk + tak)

    T = np.full(K.shape[0], ta + 30.0)
    T[D] = float(setup.fixed_temp)
    for it in range(25):
        if fb is not None:
            H, f = cooling(T)
            A, b_ = K + H, rhs + f
        else:
            A, b_ = K, rhs
        new = solve(*condense(A, b_, x=x0, D=D), solver=_spd_solver) if len(D) else _spd_solver(A, b_)
        change = float(np.abs(new - T).max())
        T = new
        if eps_sigma == 0 or fb is None or change < 0.01:
            break
        say(f"Radiation: pass {it + 2}")
    else:
        raise SimulationError("The temperatures didn't settle — check the power and cooling are sensible")

    temps = T[basis.nodal_dofs[0]]
    cooled = 0.0
    if fb is not None:
        hr = h_rad(T)
        Tq = np.asarray(fb.interpolate(T))
        hq = h + (hr if hr is not None else 0.0)
        cooled = float(np.sum(hq * (Tq - ta) * fb.dx))
    heat_t = float(ta)
    if setup.heat_faces:
        hb = FacetBasis(mesh, elem, facets=facets(setup.heat_faces), intorder=3)
        heat_t = float(np.sum(np.asarray(hb.interpolate(T)) * hb.dx) / np.sum(hb.dx))
    surface = np.vstack([t for t in tris_by_face if len(t)]) if any(len(t) for t in tris_by_face) \
        else np.zeros((0, 3), np.int64)
    surface_face = np.concatenate([np.full(len(t), i, np.int64) for i, t in enumerate(tris_by_face)]) \
        if len(surface) else np.zeros(0, np.int64)
    surface = _orient_outward(nodes, tets, surface)
    return HeatResult(nodes=nodes, tets=tets, surface=surface, surface_face=surface_face, temperature=temps,
                      material=mat, power=float(setup.power if setup.heat_faces else 0.0), ambient=ta,
                      heat_face_temp=heat_t, cooled=cooled)


def save_heat_result(res: HeatResult, path):
    np.savez_compressed(path, kind=np.array("heat"), nodes=res.nodes, tets=res.tets, surface=res.surface,
                        surface_face=res.surface_face, temperature=res.temperature,
                        material=np.array(res.material.name),
                        numbers=np.array([res.power, res.ambient, res.heat_face_temp, res.cooled]))


def load_any_result(path):
    """A stress Result or a HeatResult, whichever the file holds."""
    d = np.load(path, allow_pickle=False)
    if "kind" in d.files and str(d["kind"]) == "heat":
        p, a, ht, c = (float(x) for x in d["numbers"])
        return HeatResult(nodes=d["nodes"], tets=d["tets"], surface=d["surface"], surface_face=d["surface_face"],
                          temperature=d["temperature"], material=MATERIALS[str(d["material"])], power=p, ambient=a,
                          heat_face_temp=ht, cooled=c)
    return load_result(path)


def heat_setup_to_dict(s: HeatSetup) -> dict:
    return {"kind": "heat", "material": s.material, "heat_faces": list(s.heat_faces), "power": s.power,
            "fixed_faces": list(s.fixed_faces), "fixed_temp": s.fixed_temp, "insulated": list(s.insulated),
            "h": s.h, "emissivity": s.emissivity, "ambient": s.ambient, "mesh_size": s.mesh_size}


def heat_setup_from_dict(d) -> HeatSetup:
    return HeatSetup(material=d["material"], heat_faces=list(d["heat_faces"]), power=float(d["power"]),
                     fixed_faces=list(d["fixed_faces"]), fixed_temp=float(d["fixed_temp"]),
                     insulated=list(d["insulated"]), h=float(d["h"]), emissivity=float(d["emissivity"]),
                     ambient=float(d["ambient"]), mesh_size=d.get("mesh_size"))
