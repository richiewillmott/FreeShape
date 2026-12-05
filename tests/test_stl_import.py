"""STL import: a mesh comes in as solid parts you can model on (flat areas merged back into faces)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402

from freeshape import api as fs, kernel as K  # noqa: E402

CUBE = [  # 12 triangles of a 10 mm cube, wound outwards
    ((0, 0, 0), (0, 10, 0), (10, 10, 0)), ((0, 0, 0), (10, 10, 0), (10, 0, 0)),
    ((0, 0, 10), (10, 0, 10), (10, 10, 10)), ((0, 0, 10), (10, 10, 10), (0, 10, 10)),
    ((0, 0, 0), (10, 0, 0), (10, 0, 10)), ((0, 0, 0), (10, 0, 10), (0, 0, 10)),
    ((0, 10, 0), (0, 10, 10), (10, 10, 10)), ((0, 10, 0), (10, 10, 10), (10, 10, 0)),
    ((0, 0, 0), (0, 0, 10), (0, 10, 10)), ((0, 0, 0), (0, 10, 10), (0, 10, 0)),
    ((10, 0, 0), (10, 10, 0), (10, 10, 10)), ((10, 0, 0), (10, 10, 10), (10, 0, 10)),
]


def _write_ascii(path, tris):
    with open(path, "w") as fh:
        fh.write("solid t\n")
        for a, b, c in tris:
            fh.write("facet normal 0 0 0\nouter loop\n")
            for p in (a, b, c):
                fh.write(f"vertex {p[0]} {p[1]} {p[2]}\n")
            fh.write("endloop\nendfacet\n")
        fh.write("endsolid t\n")
    return str(path)


def _moved(tris, dx):
    return [tuple((p[0] + dx, p[1], p[2]) for p in t) for t in tris]


def test_a_cube_mesh_becomes_a_six_faced_solid(tmp_path):
    (shape, name, colour, _), = K.import_stl(_write_ascii(tmp_path / "cube.stl", CUBE))
    assert shape.ShapeType().name == "TopAbs_SOLID" and K.is_valid(shape)
    assert len(K.faces(shape)) == 6                    # the triangle pairs merged back into flat faces
    assert K.volume(shape) == pytest.approx(1000.0)
    assert name == "cube" and colour is None


def test_triangles_wound_inwards_still_give_a_solid(tmp_path):
    inward = [(a, c, b) for a, b, c in CUBE]
    (shape, *_), = K.import_stl(_write_ascii(tmp_path / "inside_out.stl", inward))
    assert K.volume(shape) == pytest.approx(1000.0)


def test_separate_bodies_become_separate_parts(tmp_path):
    items = K.import_stl(_write_ascii(tmp_path / "plate.stl", CUBE + _moved(CUBE, 30)))
    assert [nm for _s, nm, *_ in items] == ["plate 1", "plate 2"]
    assert all(K.volume(s) == pytest.approx(1000.0) for s, *_ in items)


def test_an_open_mesh_comes_in_as_a_surface(tmp_path):
    (shape, *_), = K.import_stl(_write_ascii(tmp_path / "open.stl", CUBE[2:]))   # bottom missing
    assert shape.ShapeType().name == "TopAbs_SHELL"
    assert len(K.faces(shape)) == 5


def test_a_round_trip_keeps_the_part_and_can_be_modelled_on(tmp_path):
    part = fs.subtract(fs.box(60, 20, 8), fs.cylinder(4, 8, at=(45, 10, 0)))
    path = str(tmp_path / "bracket.stl")
    fs.save_stl([part], path, "fine")                  # binary STL
    (shape, *_), = K.import_stl(path)
    assert K.volume(shape) == pytest.approx(K.volume(part), rel=2e-3)   # the hole is faceted, a little smaller
    cut = K.cut(shape, fs.box(10, 30, 30, at=(-1, -5, -5)))
    assert K.volume(cut) == pytest.approx(K.volume(shape) - 9 * 20 * 8, rel=1e-3)


def test_bad_files_are_explained(tmp_path, monkeypatch):
    junk = tmp_path / "junk.stl"
    junk.write_text("this is not a mesh")
    with pytest.raises(K.KernelError, match="STL"):
        K.import_stl(str(junk))
    monkeypatch.setattr(K, "STL_MAX_TRIANGLES", 10)
    with pytest.raises(K.KernelError, match="Simplify it first"):
        K.import_stl(_write_ascii(tmp_path / "cube.stl", CUBE))


def test_import_from_the_window_makes_a_part(tmp_path):
    from test_nav import _window
    app, w, vp = _window()
    path = _write_ascii(tmp_path / "block.stl", CUBE + _moved(CUBE, 30))
    w.import_step_file(path)
    doc = w.doc
    assert doc.name == "block"
    assert len(doc.state.parts) == 2
    f = doc.features[-1]
    assert f["type"] == "import" and f["params"]["brep"]          # kept as exact geometry, not the mesh
    assert not doc.errors.get(f["id"])
