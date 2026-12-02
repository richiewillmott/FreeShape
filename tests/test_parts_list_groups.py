"""The parts list in sections by kind, each with its eye (#56)."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402
from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from freeshape import features as F, kernel as K  # noqa: E402
from freeshape.ui.panels import ROLE_EYE, ROLE_ID, ROLE_KIND, ROLE_OPEN, ROLE_RELATED, eye_rect  # noqa: E402
from freeshape.ui.viewport import Pick  # noqa: E402


def _shapes():
    from OCP.BRep import BRep_Builder
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt
    from OCP.TopoDS import TopoDS_Compound
    box = BRepPrimAPI_MakeBox(10, 10, 10).Shape()
    both, b = TopoDS_Compound(), BRep_Builder()
    b.MakeCompound(both)
    for x in (100, 120):
        b.Add(both, BRepPrimAPI_MakeBox(gp_Pnt(x, 0, 0), 5, 5, 5).Shape())
    edge = BRepBuilderAPI_MakeEdge(gp_Pnt(0, 0, 50), gp_Pnt(9, 0, 50)).Edge()
    return {"solid": box, "compound": both, "surface": K.faces(box)[0], "curve": edge}


def test_part_kinds():
    for kind, shape in _shapes().items():
        assert F.part_kind(F.Part("p", "P", shape)) == kind


@pytest.fixture
def window():
    from PySide6.QtWidgets import QMessageBox
    question = QMessageBox.question
    from test_nav import _window
    app, w, vp = _window()
    w.show()
    sh = _shapes()
    parts = w.doc.state.parts
    for pid, kind in (("c1", "curve"), ("s1", "surface"), ("k1", "compound"), ("s2", "surface")):
        parts[pid] = F.Part(pid, pid.upper(), sh[kind])
    w.left.parts.populate(w.doc)
    app.processEvents()
    yield app, w, vp
    QMessageBox.question = question


def rows(lst):
    return [lst.item(i).text() if lst.item(i).data(ROLE_KIND) == "group" else lst.item(i).data(ROLE_ID)
            for i in range(lst.count())]


def heading(lst, kind):
    return next(it for it in lst._headings() if it.data(ROLE_ID) == kind)


def eye(lst, it):
    return eye_rect(lst.visualItemRect(it), lst.viewport().rect().right()).center()


def test_headings_only_when_there_is_more_than_one_kind(window):
    _app, w, _vp = window
    lst = w.left.parts
    solid = next(iter(w.doc.state.parts))
    assert rows(lst) == ["Solids (1)", solid, "Compounds (1)", "k1", "Surfaces (2)", "s1", "s2", "Curves (1)", "c1"]
    for pid in ("c1", "s1", "k1", "s2"):
        del w.doc.state.parts[pid]
    lst.populate(w.doc)
    assert rows(lst) == [solid]


def test_heading_eye_hides_and_shows_its_kind(window):
    _app, w, _vp = window
    lst = w.left.parts
    QTest.mouseClick(lst.viewport(), Qt.LeftButton, Qt.NoModifier, eye(lst, heading(lst, "surface")))
    assert w.doc.hidden_parts == {"s1", "s2"}
    assert heading(lst, "surface").data(ROLE_EYE) == "hidden" and heading(lst, "solid").data(ROLE_EYE) == "shown"
    w.doc.set_parts_hidden(["s1"], False)                          # one showing: the eye hides the rest again
    assert heading(lst, "surface").data(ROLE_EYE) == "shown"
    for hidden in ({"s1", "s2"}, set()):
        QTest.mouseClick(lst.viewport(), Qt.LeftButton, Qt.NoModifier, eye(lst, heading(lst, "surface")))
        assert w.doc.hidden_parts == hidden
    w.left.parts_eye.click()
    assert w.doc.hidden_parts == set(w.doc.state.parts)
    assert w.left.parts_eye.toolTip() == "Show all parts"
    w.left.parts_eye.click()
    assert not w.doc.hidden_parts


def test_folding_a_heading_keeps_the_selection_and_survives_a_refill(window):
    app, w, vp = window
    lst = w.left.parts
    vp.set_selection([Pick("part", ("s1",))])
    app.processEvents()
    assert lst.selected_part_ids() == ["s1"]
    at = lst.visualItemRect(heading(lst, "surface")).topLeft() + QPoint(40, 6)
    QTest.mouseClick(lst.viewport(), Qt.LeftButton, Qt.NoModifier, at)
    assert heading(lst, "surface").data(ROLE_OPEN) is False and lst.selected_part_ids() == ["s1"]
    assert [pk.key for pk in vp.selection] == [("s1",)]
    lst.populate(w.doc)
    assert all(lst.item(i).isHidden() == (lst.item(i).data(ROLE_ID) in ("s1", "s2")) for i in range(lst.count()))
    vp.set_selection([Pick("face", ("s2", 0))])                    # a face of a folded part: its heading is marked
    app.processEvents()
    assert heading(lst, "surface").data(ROLE_RELATED) and not heading(lst, "solid").data(ROLE_RELATED)
    QTest.mouseClick(lst.viewport(), Qt.LeftButton, Qt.NoModifier, at)
    assert not heading(lst, "surface").data(ROLE_RELATED)


def test_select_all_never_picks_a_heading(window):
    app, w, vp = window
    lst = w.left.parts
    lst.selectAll()
    app.processEvents()
    assert set(lst.selected_part_ids()) == set(w.doc.state.parts)
    assert {pk.key[0] for pk in vp.selection if pk.kind == "part"} == set(w.doc.state.parts)
