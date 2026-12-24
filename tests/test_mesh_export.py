"""3MF and OBJ export, and STL as text (ASCII): closed meshes the right way out, with names, colours and places."""
import os
import struct
import sys
import xml.etree.ElementTree as ET
import zipfile

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from freeshape import kernel as K  # noqa: E402
from freeshape import meshexport as ME  # noqa: E402

NS = {"m": ME.CORE_NS}


def _rounded_cylinder():
    cyl = K.cylinder((0, 0, 0), (0, 0, 1), 10, 20)
    return K.fillet(cyl, K.edges(cyl), 2)


def _model(path):
    with zipfile.ZipFile(path) as z:
        return z.namelist(), ET.fromstring(z.read("3D/3dmodel.model"))


def _mesh(obj):
    v = np.array([[float(q.get(a)) for a in "xyz"] for q in obj.findall(".//m:vertex", NS)])
    t = np.array([[int(q.get(a)) for a in ("v1", "v2", "v3")] for q in obj.findall(".//m:triangle", NS)])
    return v, t


def _volume(v, t):
    a, b, c = v[t[:, 0]], v[t[:, 1]], v[t[:, 2]]
    return float(np.einsum("ij,ij->i", a, np.cross(b, c)).sum() / 6)


def _is_closed(t):
    """Every edge is used once in each direction: no holes, and every triangle faces the same way out."""
    e = np.concatenate([t[:, [0, 1]], t[:, [1, 2]], t[:, [2, 0]]])
    return sorted(map(tuple, e)) == sorted(map(tuple, e[:, ::-1])) and len(set(map(tuple, e))) == len(e)


def _obj(path):
    lines = open(path, encoding="utf-8").read().splitlines()
    v = np.array([[float(x) for x in ln.split()[1:]] for ln in lines if ln.startswith("v ")])
    f = np.array([[int(x) for x in ln.split()[1:]] for ln in lines if ln.startswith("f ")])
    return [ln[2:] for ln in lines if ln.startswith("o ")], v, f


def _two_part_studio():
    """The test window's 40 x 30 x 10 block, and a second part beside it."""
    from freeshape import features as F
    from freeshape.document import Document
    from freeshape.sketch import Sketch
    doc = Document()
    for x0 in (0, 100):
        s = Sketch()
        p = [s.add_point(x0, 0), s.add_point(x0 + 40, 0), s.add_point(x0 + 40, 30), s.add_point(x0, 30)]
        for a, b in zip(p, p[1:] + p[:1]):
            s.add_line(a, b)
        s.solve()
        f = doc.make_feature("sketch")
        f["params"]["sketch"] = s.to_dict()
        doc.add_feature(f)
        sr = doc.state.sketches[f["id"]]
        e = doc.make_feature("extrude")
        e["params"].update(regions=[F.region_ref(sr, f["id"], sr.regions[0])], depth=10, op="new")
        doc.add_feature(e)
    assert len(doc.state.parts) == 2
    return doc


def _two_copies():
    """An assembly of one 10 x 20 x 30 block put in twice, the second copy turned and moved."""
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from freeshape import assembly as A
    from freeshape.features import Part
    shape = BRepPrimAPI_MakeBox(10, 20, 30).Shape()
    a = A.AssemblyDoc()
    a.resolver = lambda src: Part("x", "Block", shape, (0.2, 0.4, 0.6), None)
    c, s = np.cos(0.5), np.sin(0.5)
    T2 = np.array([[c, -s, 0, 40], [s, c, 0, 7], [0, 0, 1, 3], [0, 0, 0, 1.0]])
    for T in (np.eye(4), T2):
        a.insert({"kind": "studio", "uid": "u", "part": "block"}, T, checkpoint=False)
    return a, T2


# ------------------------------------------------------------------ 3MF
def test_3mf_holds_each_part_as_a_closed_mesh_with_its_name_and_colour(tmp_path):
    doc = _two_part_studio()
    first = next(iter(doc.state.parts.values()))
    first.color = (1.0, 0.0, 0.0)
    path = str(tmp_path / "two.3mf")
    doc.export(path)
    names, root = _model(path)
    assert {"[Content_Types].xml", "_rels/.rels", "3D/3dmodel.model"} <= set(names)
    assert root.get("unit") == "millimeter"
    objs = root.findall(".//m:object", NS)
    assert sorted(o.get("name") for o in objs) == sorted(p.name for p in doc.state.parts.values())
    for o in objs:
        v, t = _mesh(o)
        assert len(v) == 8 and len(t) == 12 and _is_closed(t)          # a block: corners joined, two triangles a side
        assert _volume(v, t) == pytest.approx(40 * 30 * 10)
    assert len(root.findall(".//m:build/m:item", NS)) == 2
    bases = [b.get("displaycolor") for b in root.findall(".//m:basematerials/m:base", NS)]
    red = next(o for o in objs if o.get("name") == first.name)
    assert bases[int(red.get("pindex"))] == "#FF0000" and len(bases) == 2


def test_3mf_of_a_curved_part_is_closed_and_the_right_way_out(tmp_path):
    path = str(tmp_path / "c.3mf")
    ME.export_parts([(_rounded_cylinder(), "A <part> & \"more\"", None)], path)
    _names, root = _model(path)
    obj = root.find(".//m:object", NS)
    assert obj.get("name") == "A <part> & \"more\""                      # names can't break the file
    v, t = _mesh(obj)
    assert _is_closed(t)
    assert _volume(v, t) == pytest.approx(K.volume(_rounded_cylinder()), rel=0.01)


def test_3mf_of_selected_parts_only(tmp_path):
    doc = _two_part_studio()
    pid = next(iter(doc.state.parts))
    path = str(tmp_path / "one.3mf")
    doc.export(path, [pid])
    assert [o.get("name") for o in _model(path)[1].findall(".//m:object", NS)] == [doc.state.parts[pid].name]


def test_3mf_of_an_assembly_holds_a_repeated_part_once_and_places_it_twice(tmp_path):
    a, T2 = _two_copies()
    path = str(tmp_path / "a.3mf")
    a.export(path)
    _names, root = _model(path)
    objs = root.findall(".//m:object", NS)
    items = root.findall(".//m:build/m:item", NS)
    assert len(objs) == 1 and len(items) == 2
    assert root.find(".//m:basematerials/m:base", NS).get("displaycolor") == "#336699"
    v, _t = _mesh(objs[0])
    for item, T in zip(items, (np.eye(4), T2)):
        m = np.array([float(x) for x in item.get("transform").split()]).reshape(4, 3)
        # 3MF's rule: a row vector times the matrix
        assert np.allclose(np.c_[v, np.ones(len(v))] @ m, v @ T[:3, :3].T + T[:3, 3], atol=1e-6)


# ------------------------------------------------------------------ OBJ
def test_obj_has_an_object_for_each_part_and_counts_vertices_through_the_file(tmp_path):
    doc = _two_part_studio()
    path = str(tmp_path / "two.obj")
    doc.export(path)
    names, v, f = _obj(path)
    assert names == ["_".join(p.name.split()) for p in doc.state.parts.values()]
    assert len(v) == 16 and len(f) == 24
    assert f[:12].min() == 1 and f[:12].max() == 8 and f[12:].min() == 9 and f[12:].max() == 16
    assert _is_closed(f[:12] - 1) and _is_closed(f[12:] - 9)
    assert _volume(v, f - 1) == pytest.approx(2 * 40 * 30 * 10)


def test_obj_of_an_assembly_puts_each_copy_where_it_stands(tmp_path):
    a, T2 = _two_copies()
    path = str(tmp_path / "a.obj")
    a.export(path)
    names, v, f = _obj(path)
    assert len(names) == 2 and len(v) == 16
    assert np.allclose(v[8:], v[:8] @ T2[:3, :3].T + T2[:3, 3], atol=1e-5)
    lo, hi = v[:8].min(axis=0), v[:8].max(axis=0)
    assert np.allclose(lo, 0) and np.allclose(hi, (10, 20, 30))


# ------------------------------------------------------------------ resolution, and the display mesh
def test_resolution_changes_the_triangle_count_and_leaves_the_shape_unmeshed(tmp_path):
    from OCP.BRep import BRep_Tool
    from OCP.TopLoc import TopLoc_Location
    shape = _rounded_cylinder()
    counts = []
    for key in ("coarse", "medium", "fine"):
        path = str(tmp_path / f"{key}.3mf")
        ME.export_parts([(shape, "c", None)], path, *K.STL_RESOLUTIONS[key])
        counts.append(len(_mesh(_model(path)[1].find(".//m:object", NS))[1]))
    assert counts[0] < counts[1] < counts[2]
    assert all(BRep_Tool.Triangulation_s(f, TopLoc_Location()) is None for f in K.faces(shape))   # a copy was meshed
    with pytest.raises(K.KernelError):
        ME.export_parts([(shape, "c", None)], str(tmp_path / "bad.3mf"), 0, 10)


# ------------------------------------------------------------------ STL as text
def test_stl_as_text_has_the_same_facets_as_binary(tmp_path):
    shape = _rounded_cylinder()
    text, binary = str(tmp_path / "t.stl"), str(tmp_path / "b.stl")
    K.export_stl([shape], text, ascii=True)
    K.export_stl([shape], binary)
    raw = open(text, "rb").read()
    assert raw.startswith(b"solid") and raw.rstrip().splitlines()[-1].startswith(b"endsolid")
    with open(binary, "rb") as fh:
        fh.seek(80)
        (n,) = struct.unpack("<I", fh.read(4))
    assert raw.count(b"facet normal") == n > 0
    assert os.path.getsize(binary) == 84 + 50 * n < len(raw)


def test_a_document_and_an_assembly_export_stl_as_text_when_asked(tmp_path):
    doc = _two_part_studio()
    a, _T2 = _two_copies()
    for what in (doc, a):
        text, binary = str(tmp_path / "t.stl"), str(tmp_path / "b.stl")
        what.export(text, stl=(*K.STL_RESOLUTIONS["coarse"], True))
        what.export(binary, stl=K.STL_RESOLUTIONS["coarse"])
        assert open(text, "rb").read().count(b"facet normal") == 24
        assert os.path.getsize(binary) == 84 + 50 * 24


# ------------------------------------------------------------------ plugins
def test_plugins_can_save_3mf_obj_and_text_stl(tmp_path):
    from freeshape import api as fs
    assert {"save_3mf", "save_obj"} <= set(fs.__all__)
    shapes = [fs.box(10, 20, 30), fs.move(fs.cylinder(5, 10), 50, 0, 0)]
    fs.save_3mf(shapes, str(tmp_path / "p.3mf"), "coarse")
    objs = _model(str(tmp_path / "p.3mf"))[1].findall(".//m:object", NS)
    assert [o.get("name") for o in objs] == ["Part 1", "Part 2"]
    assert _volume(*_mesh(objs[0])) == pytest.approx(6000)
    fs.save_obj(shapes[0], str(tmp_path / "p.obj"))
    names, v, f = _obj(str(tmp_path / "p.obj"))
    assert names == ["Part_1"] and len(v) == 8 and len(f) == 12
    fs.save_stl(shapes, str(tmp_path / "p.stl"), ascii=True)
    assert open(str(tmp_path / "p.stl"), "rb").read(5) == b"solid"


# ------------------------------------------------------------------ the window
def test_the_dialog_offers_text_only_for_stl_and_remembers_it(tmp_path):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QCheckBox, QComboBox
    from test_nav import _window
    app, w, vp = _window()
    before = {k: w.settings.value(k) for k in ("stl/resolution", "stl/deviation", "stl/angle", "stl/ascii")}
    seen = []

    def choose(key, text=None):
        def go():
            d = QApplication.activeModalWidget()
            c = d.findChild(QComboBox)
            c.setCurrentIndex(c.findData(key))
            box = d.findChild(QCheckBox)
            seen.append(None if box is None or box.isHidden() else box.isChecked())
            if text is not None:
                box.setChecked(text)
            d.accept()
        QTimer.singleShot(50, go)
    try:
        w.settings.setValue("stl/ascii", "false")
        assert w._stl_options("a.step") is None and w._stl_options("a.brep") is None
        choose("coarse", text=True)
        assert w._stl_options("a.stl") == pytest.approx((*K.STL_RESOLUTIONS["coarse"], True))
        choose("coarse")
        assert w._stl_options("a.STL") == pytest.approx((*K.STL_RESOLUTIONS["coarse"], True))    # remembered
        for name in ("a.3mf", "a.obj"):
            choose("fine")
            assert w._stl_options(name) == pytest.approx(K.STL_RESOLUTIONS["fine"])              # never text
        choose("medium", text=False)
        assert w._stl_options("a.stl") == pytest.approx(K.STL_RESOLUTIONS["medium"])
        assert seen == [False, True, None, None, True]
    finally:
        for k, val in before.items():
            w.settings.setValue(k, val) if val is not None else w.settings.remove(k)


def test_export_from_the_window_writes_3mf_and_obj(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from freeshape.ui import filedlg
    from test_nav import _window
    app, w, vp = _window()
    assert [k for k, _f, _e in w.EXPORT_FORMATS] == ["step", "stl", "3mf", "obj", "brep"]
    monkeypatch.setattr(w, "_stl_options", lambda path: K.STL_RESOLUTIONS["medium"])
    for kind in ("3mf", "obj"):
        asked = {}

        def save_name(parent, title, start, filters, selected, kind=kind, asked=asked):
            asked.update(start=start, selected=selected)
            return str(tmp_path / "out"), selected                    # no extension typed: the format's is added
        monkeypatch.setattr(filedlg, "getSaveFileName", save_name)
        w.export(None, kind)
        assert asked["start"].endswith("." + kind) and f"*.{kind}" in asked["selected"]
        assert os.path.getsize(str(tmp_path / f"out.{kind}")) > 0
    assert len(_mesh(_model(str(tmp_path / "out.3mf"))[1].find(".//m:object", NS))[1]) == 12
