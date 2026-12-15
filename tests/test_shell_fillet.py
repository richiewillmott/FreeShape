"""An inward shell must open the tray even where its rim meets a fillet (#142)."""
import math

import numpy as np
import pytest

from freeshape import api as fs, kernel as K


@pytest.mark.parametrize("z", [0, 10])
@pytest.mark.parametrize("r, wall", [(1, 1.5), (1.5, 1.5), (3, 1.5), (3, 6)])
def test_shell_beside_fillet(z, r, wall):
    block = fs.box(40, 30, 10)
    edge = next(e for e in K.edges(block) if np.allclose(K.edge_info(e)["c"], [20, 0, z]))
    rounded = K.fillet(block, [edge], r)
    opening = min(K.faces(rounded), key=lambda f: abs(K.face_info(f)["c"][2] - z))
    tray = K.shell(rounded, [opening], wall)

    # The cavity keeps a smaller round, then runs straight out to the opening.
    inner = max(0, r - wall)
    cross_section = (30 - 2*wall) * (10 - wall) - (1 - math.pi / 4) * inner**2 - wall * inner
    cavity = (40 - 2*wall) * cross_section
    assert K.is_valid(tray) and len(K.solids(tray)) == 1
    assert K.volume(tray) == pytest.approx(K.volume(rounded) - cavity, abs=1e-5)
    assert K.material_at(tray, [20, 15, 9.5 if z == 0 else 0.5])
    assert not K.material_at(tray, [20, 15, 0.5 if z == 0 else 9.5])
    mid = (10 + wall) / 2 if z else (10 - wall) / 2
    assert K.material_at(tray, [20, wall - 0.01, mid])
    assert not K.material_at(tray, [20, wall + 0.01, mid])
