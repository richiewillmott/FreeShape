"""#111: after an earlier feature changes, a fillet whose picked edges are partly gone (a hole that's no longer
there) still rounds the edges it can find, and says how many it left out, rather than failing as a whole."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np  # noqa: E402
import pytest  # noqa: E402

from freeshape import features as F, kernel as K  # noqa: E402
from freeshape.document import Document  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402


def _rect(x0, y0, x1, y1):
    s = Sketch()
    p = [s.add_point(x0, y0), s.add_point(x1, y0), s.add_point(x1, y1), s.add_point(x0, y1)]
    for a, b in zip(p, p[1:] + p[:1]):
        s.add_line(a, b)
    s.solve()
    return s


def _block_with_hole():
    """A 40 x 30 x 10 block with a 10 x 6 rectangular hole through it, and a fillet (R1) on the hole's four top edges
    and the block's front top edge."""
    doc = Document()
    f1 = doc.make_feature("sketch")
    f1["params"]["sketch"] = _rect(0, 0, 40, 30).to_dict()
    doc.add_feature(f1)
    sr = doc.state.sketches[f1["id"]]
    e1 = doc.make_feature("extrude")
    e1["params"].update(regions=[F.region_ref(sr, f1["id"], sr.regions[0])], depth=10, op="new")
    doc.add_feature(e1)
    f2 = doc.make_feature("sketch")
    f2["params"]["sketch"] = _rect(15, 12, 25, 18).to_dict()
    doc.add_feature(f2)
    sr2 = doc.state.sketches[f2["id"]]
    cut = doc.make_feature("extrude")
    cut["params"].update(regions=[F.region_ref(sr2, f2["id"], sr2.regions[0])], depth=10, op="remove", flip=True,
                         end="through")
    doc.add_feature(cut)
    pid, shape = next(iter((k, p.shape) for k, p in doc.state.parts.items()))
    picked = [e for e in K.edges(shape) if abs(K.edge_info(e)["c"][2] - 10) < 1e-6
              and (15 <= K.edge_info(e)["c"][0] <= 25 and 12 <= K.edge_info(e)["c"][1] <= 18
                   or np.allclose(K.edge_info(e)["c"], [20, 0, 10]))]
    assert len(picked) == 5
    fi = doc.make_feature("fillet")
    fi["params"].update(edges=[F.make_ref(pid, e, "edge", shape) for e in picked], radius=1.0)
    doc.add_feature(fi)
    assert not doc.errors
    return doc, f2, fi


def test_the_hole_gone_the_fillet_still_rounds_what_it_can_and_says_so():
    doc, f2, fi = _block_with_hole()
    moved = dict(f2, params=dict(f2["params"], sketch=_rect(60, 12, 70, 18).to_dict()))   # the hole off the block
    doc.replace_feature(moved)
    assert fi["id"] not in doc.errors                                    # not failed as a whole …
    assert "4" in doc.warnings.get(fi["id"], "")                         # … but four of its edges left out
    part = next(iter(doc.state.parts.values()))
    plain = 40 * 30 * 10
    assert K.volume(part.shape) == pytest.approx(plain - (1 - np.pi / 4) * 40, rel=1e-6)   # the front edge rounded


def test_with_every_edge_gone_it_is_an_error():
    doc, f2, fi = _block_with_hole()
    only_hole = dict(fi, params=dict(fi["params"], edges=fi["params"]["edges"][:0] +
                                     [r for r in fi["params"]["edges"] if not np.allclose(r["c"], [20, 0, 10])]))
    doc.replace_feature(only_hole)
    assert fi["id"] not in doc.errors
    doc.replace_feature(dict(f2, params=dict(f2["params"], sketch=_rect(60, 12, 70, 18).to_dict())))
    assert "found" in doc.errors.get(fi["id"], "")


def test_nothing_lost_no_warning():
    doc, f2, fi = _block_with_hole()
    assert not doc.warnings


def test_the_window_shows_it_orange_and_the_dialog_says_why():
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication.instance() or QApplication([])
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.No)
    os.environ["FREESHAPE_NO_PLUGINS"] = "1"
    from freeshape.ui.mainwindow import MainWindow
    from freeshape.ui.panels import ROLE_ID
    doc, f2, fi = _block_with_hole()
    doc.replace_feature(dict(f2, params=dict(f2["params"], sketch=_rect(60, 12, 70, 18).to_dict())))
    w = MainWindow()
    w.resize(1200, 800)
    w._add_tab(doc)
    app.processEvents()
    lst = w.left.features
    row = next(lst.item(i) for i in range(lst.count()) if lst.item(i).data(ROLE_ID) == fi["id"])
    assert row.foreground().color().name() == "#b45309" and "4 of the 5" in row.toolTip()
    w.edit_feature(fi["id"])
    app.processEvents()
    d = w.dialog
    d._do_preview()
    assert "4 of the 5" in d.err.text() and d.err.isVisibleTo(d)
    box = d.fields["edges"]
    bold = [box.list.item(i).font().bold() for i in range(box.list.count())]
    assert sum(bold) == 4                                                # the lost picks, bold red
    w.cancel_dialog()
