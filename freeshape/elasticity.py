"""The sums behind simulation.run: linear elasticity on quadratic (10-node) tetrahedra, quickly and in little memory.

Written out for this one kind of element, where a general finite element library spends most of its time and memory. The
stiffness is kept as 3 x 3 blocks, one for each pair of joined nodes that can move, and added up one component at a time
over the whole mesh. It's solved by conjugate gradients, sped up by solving the same part with plain 4-node elements
directly: a far smaller system, and the only one that is factorised."""
from __future__ import annotations

import numpy as np

EDGES = ((0, 1), (0, 2), (0, 3), (1, 2), (1, 3), (2, 3))      # a tetrahedron's edges; node 4 + i is the middle of edge i


class NotHeld(Exception):
    """A piece of the part is pushed but has no fixed face, so nothing stops it moving."""


class NoAnswer(Exception):
    """The solver didn't settle."""


class Quadratic:
    """The 10-node mesh over a 4-node one: numbered with the vertices first, then the middles of the edges."""

    def __init__(self, nodes, tets):
        self.nodes, self.tets, self.nv = nodes, np.asarray(tets, np.int64), len(nodes)
        keys = np.stack([self._key(self.tets[:, i], self.tets[:, j]) for i, j in EDGES], axis=1)
        self.keys, at = np.unique(keys, return_inverse=True)
        self.elements = np.hstack([self.tets, self.nv + at.reshape(-1, 6)]).astype(np.int32)
        self.ends = np.stack([self.keys // self.nv, self.keys % self.nv], axis=1)
        self.n = self.nv + len(self.keys)

    def _key(self, a, b):
        return np.minimum(a, b).astype(np.int64) * self.nv + np.maximum(a, b)

    def triangles(self, tris):
        """The boundary triangles that are on the mesh, and the nodes at the middles of their edges."""
        tris = np.asarray(tris, np.int64).reshape(-1, 3)
        tris = tris[(tris >= 0).all(axis=1)]
        k = np.stack([self._key(tris[:, a], tris[:, b]) for a, b in ((0, 1), (1, 2), (2, 0))], axis=1)
        at = np.minimum(np.searchsorted(self.keys, k), len(self.keys) - 1)
        ok = (self.keys[at] == k).all(axis=1)
        return tris[ok], self.nv + at[ok]


def _slopes(points):
    """At barycentric points (r, 4), c (r, 10, 4): shape function a's gradient is the sum over p of c[a, p] grad L_p."""
    c = np.zeros((len(points), 10, 4))
    for a in range(4):
        c[:, a, a] = 4 * points[:, a] - 1
    for e, (i, j) in enumerate(EDGES):
        c[:, 4 + e, j] = 4 * points[:, i]
        c[:, 4 + e, i] = 4 * points[:, j]
    return c


def _stiffness(elements, number, n, H, C, lam, mu):
    """The stiffness between nodes that can move (number: each node's place among those n, -1 when it's fixed), as
    3 x 3 blocks. H: products of the barycentric gradients, times volume; C: how the shape functions combine them."""
    import scipy.sparse as sp
    t = number[elements]
    key = (t[:, :, None].astype(np.int64) * n + t[:, None, :]).ravel()
    ok = ((t[:, :, None] >= 0) & (t[:, None, :] >= 0)).ravel()
    pairs, at = np.unique(key[ok], return_inverse=True)
    del key
    m = len(pairs)
    where = np.full(t.shape[0] * t.shape[1] ** 2, m, np.int32)             # m: a pair with a fixed node, left out
    where[ok] = at.ravel()
    start = np.searchsorted(pairs, np.arange(n + 1, dtype=np.int64) * n).astype(np.int32)
    column = (pairs % n).astype(np.int32)
    del pairs, at, ok
    data = np.empty((m, 3, 3))
    trace = H[..., 0, 0] + H[..., 1, 1] + H[..., 2, 2]
    for i in range(3):
        for j in range(3):
            w = lam * H[..., i, j] + mu * H[..., j, i]
            if i == j:
                w = w + mu * trace
            data[:, i, j] = np.bincount(where, (w.reshape(len(t), 16) @ C).ravel(), m + 1)[:m]
    return sp.bsr_matrix((data, column, start), shape=(3 * n, 3 * n))


def _solve(A, coarse, P, b, tol=1e-6, rounds=600):
    """Conjugate gradients on A. Each round is smoothed (two Chebyshev steps) before and after a direct solve of
    `coarse`, the 4-node elements' stiffness; P takes values at the vertices to the quadratic nodes. An error of 1e-6
    here is some 1e-7 of the largest movement or stress: far below what the mesh itself leaves."""
    import scipy.sparse.linalg as sla
    d = 1.0 / A.diagonal()
    R = P.T.tocsr()
    try:
        lu = sla.splu(coarse.tocsc(), permc_spec="MMD_AT_PLUS_A", options=dict(SymmetricMode=True))
    except RuntimeError:                                                   # singular
        raise NotHeld from None
    x = np.random.default_rng(1).standard_normal(len(b))
    top = 1.0
    for _ in range(15):                                                    # the largest eigenvalue, nearly
        x = d * (A @ x)
        top = np.linalg.norm(x)
        x /= top
    high, low = 1.15 * top, 1.15 * top / 8
    middle, half = (high + low) / 2, (high - low) / 2
    rho = half / middle

    def smooth(r):
        p = d * r / middle
        new = 1 / (2 / rho - rho)
        return p + new * rho * p + 2 * new / half * (d * (r - A @ p))

    def precondition(r):
        x = smooth(r)
        x += (P @ lu.solve((R @ (r - A @ x).reshape(-1, 3)).ravel()).reshape(-1, 3)).ravel()
        return x + smooth(r - A @ x)

    x, info = sla.cg(A, b, M=sla.LinearOperator(A.shape, precondition, dtype=float), rtol=tol, maxiter=rounds)
    if info == 0 and np.isfinite(x).all():
        return x
    if A.shape[0] > 130_000:                                               # (a direct solve would take many GB)
        raise NoAnswer
    x = sla.splu(A.tocsc(), permc_spec="MMD_AT_PLUS_A", options=dict(SymmetricMode=True)).solve(b)
    if not np.isfinite(x).all():
        raise NoAnswer
    return x


def _hold_loose(mesh, fixed, force):
    """The fixed nodes, with those of any separate piece that nothing holds and nothing pushes: it stays where it is.
    One that is pushed would fly away."""
    import scipy.sparse as sp
    from scipy.sparse.csgraph import connected_components
    a, b = mesh.ends[:, 0], mesh.ends[:, 1]
    count, piece = connected_components(sp.coo_matrix((np.ones(len(a), np.int8), (a, b)), (mesh.nv, mesh.nv)),
                                        directed=False)
    piece = np.concatenate([piece, piece[a]])                              # of the edges' middles too
    loose = np.ones(count, bool)
    loose[piece[fixed]] = False
    if loose[piece[force.any(axis=1)]].any():
        raise NotHeld
    return fixed | loose[piece]


def solve(mesh, fixed, force, E, nu):
    """mesh: a Quadratic; fixed: (n,) bool, the nodes held still; force: (n, 3) N. Returns the displacement of every
    vertex (nv, 3) mm, and its von Mises stress (nv,) MPa: each element's at its corners, averaged at every vertex
    over the elements round it (a projection overshoots beside a rigid support, leaving blue patches in the red
    there)."""
    import scipy.sparse as sp
    X, T, nv = mesh.nodes, mesh.tets, mesh.nv
    fixed = _hold_loose(mesh, fixed, force)
    free = ~fixed
    n, n1 = int(free.sum()), int(free[:nv].sum())
    number = np.where(free, np.cumsum(free) - 1, -1).astype(np.int32)
    lam, mu = E * nu / ((1 + nu) * (1 - 2 * nu)), E / (2 * (1 + nu))

    J = np.stack([X[T[:, k]] - X[T[:, 0]] for k in (1, 2, 3)], axis=1)
    g = np.empty((len(T), 4, 3))                                           # gradients of the barycentric coordinates
    g[:, 1:] = np.linalg.inv(J).transpose(0, 2, 1)
    g[:, 0] = -g[:, 1:].sum(axis=1)
    u = np.zeros((mesh.n, 3))
    if n1:
        H = np.einsum("e,epk,eql->epqkl", np.abs(np.linalg.det(J)) / 6, g, g)
        c = _slopes(np.full((4, 4), (5 - 5 ** 0.5) / 20) + np.eye(4) * 5 ** 0.5 / 5)      # 4-point quadrature: exact
        A = _stiffness(mesh.elements, number, n, H, np.einsum("rap,rbq->pqab", c, c).reshape(16, 100) / 4, lam, mu)
        coarse = _stiffness(T, number[:nv], n1, H, np.eye(16), lam, mu)
        del H
        v, e = np.nonzero(free[:nv])[0], np.nonzero(free[nv:])[0]          # an edge's middle: half of each end
        row = np.concatenate([number[v], number[nv + e], number[nv + e]])
        vertex = np.concatenate([v, mesh.ends[e, 0], mesh.ends[e, 1]])
        weight = np.concatenate([np.ones(len(v)), np.full(2 * len(e), 0.5)])
        k = free[vertex]
        P = sp.csr_matrix((weight[k], (row[k], number[vertex[k]])), (n, n1))
        u[free] = _solve(A, coarse, P, force[free].ravel()).reshape(-1, 3)
        del A, coarse, P

    at_corners = np.einsum("rap,eai->erpi", _slopes(np.eye(4)), u[mesh.elements], optimize=True)
    du = np.einsum("erpi,epk->erik", at_corners, g, optimize=True)
    s = mu * (du + du.swapaxes(2, 3))              # (without the even part, which makes no difference to von Mises)
    vm = np.sqrt(0.5 * ((s[..., 0, 0] - s[..., 1, 1]) ** 2 + (s[..., 1, 1] - s[..., 2, 2]) ** 2
                        + (s[..., 2, 2] - s[..., 0, 0]) ** 2)
                 + 3.0 * (s[..., 0, 1] ** 2 + s[..., 1, 2] ** 2 + s[..., 2, 0] ** 2))
    total = np.bincount(T.ravel(), vm.ravel(), nv)
    return u[:nv], total / np.maximum(np.bincount(T.ravel(), minlength=nv), 1)
