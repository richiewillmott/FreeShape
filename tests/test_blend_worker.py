"""Fillets and chamfers that could get stuck are done in a helper process, which is stopped after a time limit."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from freeshape import api as fs, blend_worker as W, kernel as K  # noqa: E402


@pytest.fixture(autouse=True)
def _fresh(monkeypatch):
    monkeypatch.setattr(W, "_unavailable", False)
    K._stuck.clear()
    yield
    K._stuck.clear()
    W.stop()


def _curve(e):
    return K.BRepAdaptor_Curve(e).GetType()


def _crossed():
    """Two cylinders of different sizes that cross: their junctions are curves in space, not circles."""
    s = fs.union(fs.cylinder(20, 80, at=(0, 0, -40)), fs.cylinder(10, 50, axis=(1, 0, 0)))
    es = [e for e in K.edges(s) if _curve(e) not in (K.GeomAbs_Line, K.GeomAbs_Circle)]
    assert es
    return s, es


def _no_worker(monkeypatch):
    monkeypatch.setattr(W, "ask", lambda *a, **k: pytest.fail("the helper was used"))


def test_the_helper_gives_the_same_result_as_doing_it_here(monkeypatch):
    s, es = _crossed()
    out = K.fillet(s, es, 2.0)
    assert W._proc is not None and W._proc.poll() is None        # (done by the helper)
    pid = W._proc.pid
    monkeypatch.setattr(W, "in_worker", True)
    here = K.fillet(s, es, 2.0)
    monkeypatch.setattr(W, "in_worker", False)
    assert K.is_valid(out) and K.volume(out) == pytest.approx(K.volume(here), rel=1e-9)
    assert K.volume(out) > K.volume(s)
    assert len(K.faces(out)) == len(K.faces(here))
    assert K.volume(K.fillet(s, es, 1.0)) < K.volume(out) and W._proc.pid == pid       # kept for the next one


def test_chamfers_and_variable_fillets_by_the_helper(monkeypatch):
    s, es = _crossed()
    got = [K.chamfer(s, es, 1.0), K.chamfer(s, es, 1.0, mode="two", dist2=2.0),
           K.chamfer(s, es, 1.0, mode="two", dist2=2.0, flip=True), K.fillet(s, es, 1.0, 2.0)]
    monkeypatch.setattr(W, "in_worker", True)
    here = [K.chamfer(s, es, 1.0), K.chamfer(s, es, 1.0, mode="two", dist2=2.0),
            K.chamfer(s, es, 1.0, mode="two", dist2=2.0, flip=True), K.fillet(s, es, 1.0, 2.0)]
    assert [K.volume(a) for a in got] == pytest.approx([K.volume(a) for a in here], rel=1e-9)


def test_simple_edges_are_done_here(monkeypatch):
    _no_worker(monkeypatch)
    box = fs.box(40, 30, 20)
    f = K.fillet(box, K.edges(box)[:1], 3.0)
    assert K.volume(f) < K.volume(box)
    cyl = fs.cylinder(10, 20)
    assert K.volume(K.chamfer(cyl, [e for e in K.edges(cyl) if _curve(e) == K.GeomAbs_Circle], 1.0)) < K.volume(cyl)


def test_a_stuck_blend_is_stopped_remembered_and_the_next_one_works(monkeypatch):
    s, es = _crossed()
    real, asked = W.ask, []

    def stuck(*a, **k):
        asked.append(1)
        return real(*a[:3], limit=0.0)                  # (no time at all)
    monkeypatch.setattr(W, "ask", stuck)
    for mk in (lambda: K.fillet(s, es, 2.0), lambda: K.chamfer(s, es, 1.0)):
        with pytest.raises(K.BlendStuck, match="got stuck"):
            mk()
        assert W._proc is None                          # stopped
    assert len(asked) == 2
    with pytest.raises(K.BlendStuck):
        K.fillet(s, es, 2.0)
    assert len(asked) == 2                              # the same one isn't tried again
    monkeypatch.setattr(W, "ask", real)
    assert K.volume(K.fillet(s, es, 1.5)) > K.volume(s)


def test_the_search_for_a_size_that_works_is_limited_too(monkeypatch):
    s, es = _crossed()
    limits = []

    def ask(kind, brep, calls, limit=None):
        limits.append(limit)
        if limit is None:
            return None                                 # too large
        raise W.Stuck()
    monkeypatch.setattr(W, "ask", ask)
    with pytest.raises(K.KernelError, match="took too long"):
        K.fillet(s, es, 500.0)
    assert len(limits) == 2 and 0 < limits[1] <= W.LIMIT and not K._stuck


def test_a_crash_in_the_helper_is_just_a_fillet_that_failed():
    s, es = _crossed()
    K.fillet(s, es, 1.0)
    W._proc.kill()
    W._proc.wait(5)
    assert K._try_blend(K.BRepFilletAPI_MakeFillet, s, es, 2.0) is None
    assert K._try_blend(K.BRepFilletAPI_MakeFillet, s, es, 2.0) is not None            # started again


def test_without_a_helper_it_is_done_here(monkeypatch):
    s, es = _crossed()
    W.stop()
    monkeypatch.setattr(W.sys, "executable", os.path.join(os.path.dirname(__file__), "no-such-program"))
    assert K.volume(K.fillet(s, es, 2.0)) > K.volume(s)
    assert W._unavailable


def test_the_feature_says_so_and_does_not_try_again_another_way(monkeypatch):
    from freeshape import features as F
    s, es = _crossed()
    state = type("S", (), {})()
    state.parts = {"p": F.Part("p", "Part 1", s, (0.5, 0.5, 0.5))}
    state.blends = {}
    monkeypatch.setattr(F, "_group_by_part", lambda *a: {"p": es})
    monkeypatch.setattr(F, "_fillet_into_corner", lambda *a: pytest.fail("tried again"))
    monkeypatch.setattr(W, "ask", lambda *a, **k: (_ for _ in ()).throw(W.Stuck()))
    with pytest.raises(K.KernelError, match="got stuck"):
        F.run_fillet(state, {"id": "f", "params": {"edges": [1], "radius": 2.0}})
    assert state.parts["p"].shape.IsSame(s)
