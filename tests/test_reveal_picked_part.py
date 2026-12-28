"""Picking a part, or a face, edge or vertex of one, in the view scrolls the parts list to that part, as the feature
list scrolls to the feature that made it. A part under a closed heading stays folded: the list shows the heading."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from freeshape import kernel as K  # noqa: E402
from freeshape.ui.panels import ROLE_ID, ROLE_KIND  # noqa: E402
from freeshape.ui.viewport import Pick  # noqa: E402


def _many_parts():
    """The test box plus 60 more boxes along x, so the parts list is longer than the panel; the first box, the one
    picked, starts out of sight once the list is scrolled to the bottom."""
    from test_select_other_keys import _win
    app, w, vp = _win()
    doc = w.doc
    first = next(iter(doc.state.parts.values()))
    ex = next(f for f in doc.features if f["type"] == "extrude")
    for k in range(60):                     # copies of the box's extrude as new parts, each started higher up
        e = doc.make_feature("extrude")
        e["params"].update(dict(ex["params"]), op="new", start_offset=True, start_dist=30.0 * (k + 1))
        doc.features.append(e)
    doc.rebuild()
    doc.notify()
    app.processEvents()
    assert len(doc.state.parts) > 40, (len(doc.state.parts), doc.errors)
    return app, w, vp, first


def _row(lst, pid):
    return next(lst.item(i) for i in range(lst.count())
                if lst.item(i).data(ROLE_KIND) == "part" and lst.item(i).data(ROLE_ID) == pid)


def _in_view(lst, it):
    return not it.isHidden() and lst.viewport().rect().intersects(lst.visualItemRect(it))


def _top_face(part):
    return next(i for i, f in enumerate(K.faces(part.shape)) if (n := K.face_info(f).get("n")) is not None
                and n[2] > 0.9)


def test_picking_a_face_scrolls_the_parts_list_to_its_part():
    app, w, vp, part = _many_parts()
    lst = w.left.parts
    lst.scrollToBottom()
    app.processEvents()
    row = _row(lst, part.id)
    assert not _in_view(lst, row)
    vp.set_selection([Pick("face", (part.id, _top_face(part)))])
    app.processEvents()
    assert _in_view(lst, row)


def test_picking_a_part_scrolls_the_parts_list_to_it():
    app, w, vp, part = _many_parts()
    lst = w.left.parts
    lst.scrollToBottom()
    app.processEvents()
    vp.set_selection([Pick("part", (part.id,))])
    app.processEvents()
    row = _row(lst, part.id)
    assert _in_view(lst, row) and row.isSelected()
