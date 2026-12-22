"""Clicking a face, edge or plane in the view scrolls the feature list to the feature that made it, as Onshape does.
A feature inside a closed folder is shown by opening the folder in the list only: the document's folder stays
closed (nothing to save), and the folder's arrow closes it again."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402

from freeshape import kernel as K  # noqa: E402
from freeshape.ui.panels import ROLE_ID, ROLE_KIND, chevron_rect  # noqa: E402
from freeshape.ui.viewport import Pick  # noqa: E402


def _long_list():
    """The filleted test box, its sketch and extrude in a closed folder "Base", then 80 variables, so the list is
    much longer than the panel and the box's features start out of sight."""
    from test_feature_selection_like_onshape import _filleted
    app, w, vp, fillet = _filleted()
    doc = w.doc
    for k in range(80):
        v = doc.make_feature("variable")
        v["params"].update(name=f"v{k}", expr=str(k))
        doc.features.append(v)
    v = doc.make_feature("variable")
    v["params"].update(name="last", expr="1")
    doc.add_feature(v)                                      # (rebuilds once, for all of them)
    sketch, extrude = (f["id"] for f in doc.features[:2])
    fo = doc.make_folder([sketch, extrude], "Base")
    doc.set_folder_open(fo, False)
    doc.dirty = False
    app.processEvents()
    assert not doc.errors
    return app, w, vp, {"fillet": fillet, "extrude": extrude, "folder": fo}


def _row(lst, kind, ident):
    return next(lst.item(i) for i in range(lst.count())
                if lst.item(i).data(ROLE_KIND) == kind and lst.item(i).data(ROLE_ID) == ident)


def _in_view(lst, it):
    return not it.isHidden() and lst.viewport().rect().intersects(lst.visualItemRect(it))


def _face(w, test):
    part = next(iter(w.doc.state.parts.values()))
    return Pick("face", (part.id, next(i for i, f in enumerate(K.faces(part.shape)) if test(K.face_info(f)))))


def _pick(app, vp, pk):
    vp.set_selection([pk])
    app.processEvents()


def _top(i):
    return i.get("n") is not None and i["n"][2] > 0.9


def test_picking_a_face_scrolls_the_list_to_its_feature():
    app, w, vp, ids = _long_list()
    lst = w.left.features
    lst.scrollToBottom()
    app.processEvents()
    row = _row(lst, "feature", ids["fillet"])
    assert not _in_view(lst, row)
    _pick(app, vp, _face(w, lambda i: "r" in i and abs(i["r"] - 3) < 1e-6))
    assert _in_view(lst, row)


def test_a_feature_in_a_closed_folder_is_shown_without_changing_the_document():
    app, w, vp, ids = _long_list()
    lst, doc, fo = w.left.features, w.doc, ids["folder"]
    lst.scrollToBottom()
    app.processEvents()
    row = _row(lst, "feature", ids["extrude"])
    assert row.isHidden()
    _pick(app, vp, _face(w, _top))                          # the top face is the extrude's
    assert _in_view(lst, row)
    assert doc.folders[fo]["open"] is False and not doc.dirty
    doc.notify()                                            # a rebuild of the list keeps it shown
    app.processEvents()
    row = _row(lst, "feature", ids["extrude"])
    assert not row.isHidden()
    folder = _row(lst, "folder", fo)                        # its arrow closes it again, still only in the list
    QTest.mouseClick(lst.viewport(), Qt.LeftButton, Qt.NoModifier, chevron_rect(lst.visualItemRect(folder)).center())
    app.processEvents()
    assert _row(lst, "feature", ids["extrude"]).isHidden()
    assert doc.folders[fo]["open"] is False and not doc.dirty


def test_the_folder_arrow_still_opens_and_closes_the_folder_in_the_document():
    app, w, vp, ids = _long_list()
    lst, doc, fo = w.left.features, w.doc, ids["folder"]

    def arrow():
        folder = _row(lst, "folder", fo)
        lst.scrollToItem(folder)
        QTest.mouseClick(lst.viewport(), Qt.LeftButton, Qt.NoModifier,
                         chevron_rect(lst.visualItemRect(folder)).center())
        app.processEvents()

    arrow()
    assert doc.folders[fo]["open"] is True and not _row(lst, "feature", ids["extrude"]).isHidden()
    arrow()
    assert doc.folders[fo]["open"] is False and _row(lst, "feature", ids["extrude"]).isHidden()


def test_a_folder_shown_for_a_pick_then_opened_in_the_document_stays_open():
    app, w, vp, ids = _long_list()
    lst, doc, fo = w.left.features, w.doc, ids["folder"]
    _pick(app, vp, _face(w, _top))
    doc.set_folder_open(fo, True)                           # e.g. from the folder's menu
    app.processEvents()
    folder = _row(lst, "folder", fo)
    QTest.mouseClick(lst.viewport(), Qt.LeftButton, Qt.NoModifier, chevron_rect(lst.visualItemRect(folder)).center())
    app.processEvents()
    assert doc.folders[fo]["open"] is False                 # the arrow now closes it in the document
    assert _row(lst, "feature", ids["extrude"]).isHidden()


def test_picking_a_default_plane_shows_it_when_default_geometry_is_folded():
    app, w, vp, ids = _long_list()
    lst = w.left.features
    lst.toggle_default_geometry()
    app.processEvents()
    row = _row(lst, "std_plane", "Top")
    assert row.isHidden()
    _pick(app, vp, Pick("plane", ("std", "Top")))
    assert _in_view(lst, row)
