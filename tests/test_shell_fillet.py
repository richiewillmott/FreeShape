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


def test_a_shell_that_changes_nothing_is_an_error():
    """Removing two faces next to a round: OpenCascade hands the block back untouched. That must not pass for a
    shell that worked."""
    block = fs.box(40, 30, 10)
    edge = next(e for e in K.edges(block) if np.allclose(K.edge_info(e)["c"], [20, 0, 10]))
    rounded = K.fillet(block, [edge], 3)
    top = min(K.faces(rounded), key=lambda f: abs(K.face_info(f)["c"][2] - 10))
    left = next(f for f in K.faces(rounded) if "n" in K.face_info(f) and np.allclose(K.face_info(f)["n"], [-1, 0, 0]))
    with pytest.raises(K.KernelError, match="unchanged"):
        K.shell(rounded, [top, left], 1.5)


def test_a_shell_too_thick_for_the_part_still_says_so():
    cube = fs.box(10, 10, 10)
    top = max(K.faces(cube), key=lambda f: K.face_info(f)["c"][2])
    with pytest.raises(K.KernelError, match="smaller thickness"):
        K.shell(cube, [top], 6)
