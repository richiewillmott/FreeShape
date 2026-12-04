"""#85: Extrude as a Surface, picking two sides of a U (not joined) one by one makes two flat surfaces — not the
whole U, as when a click took the chain the curve belongs to."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

from freeshape import kernel as K  # noqa: E402
from freeshape.document import Document  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402


def _u_window():
    from PySide6.QtWidgets import QApplication, QMessageBox
    app = QApplication.instance() or QApplication([])
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.No)
    os.environ["FREESHAPE_NO_PLUGINS"] = "1"
    from freeshape.ui.mainwindow import MainWindow
    doc = Document()
    s = Sketch()
    a, b, c, d = s.add_point(0, 30), s.add_point(0, 0), s.add_point(40, 0), s.add_point(40, 30)
    left, bottom, right = s.add_line(a, b), s.add_line(b, c), s.add_line(c, d)
    s.solve()
    f = doc.make_feature("sketch")
    f["params"]["sketch"] = s.to_dict()
    doc.add_feature(f)
    w = MainWindow()
    w.resize(1200, 800)
    w._add_tab(doc)
    app.processEvents()
    return app, w, f["id"], (left, bottom, right)


def test_two_sides_of_a_u_make_two_surfaces():
    from freeshape.ui.viewport import Pick
    app, w, fid, (left, bottom, right) = _u_window()
    w.start_feature("extrude")
    app.processEvents()
    d = w.dialog
    d._set_creation_widget("surface")
    d._set("creation", "surface")
    app.processEvents()
    d.activate(d.fields["curves"])
    d.handle_pick(Pick("sketch_line", (fid, left)))
    d.handle_pick(Pick("sketch_line", (fid, right)))
    items = d.fields["curves"].items
    assert sorted(tuple(r["only"]) for _k, r in items) == sorted([(left,), (right,)])
    d.feature["params"]["depth"] = 10.0
    d.accept()
    app.processEvents()
    assert not w.doc.errors, w.doc.errors
    shapes = [pt.shape for pt in w.doc.state.parts.values()]
    faces = [f for s in shapes for f in K.faces(s)]
    assert len(faces) == 2 and all(abs(K.face_info(f)["area"] - 300.0) < 1e-6 for f in faces)


def test_clicking_a_picked_curve_again_takes_it_out_and_joined_ones_stay_one_surface():
    from freeshape.ui.viewport import Pick
    app, w, fid, (left, bottom, right) = _u_window()
    w.start_feature("extrude")
    app.processEvents()
    d = w.dialog
    d._set("creation", "surface")
    d.activate(d.fields["curves"])
    for e in (left, bottom, right):
        d.handle_pick(Pick("sketch_line", (fid, e)))
    items = d.fields["curves"].items
    assert len(items) == 1 and set(items[0][1]["only"]) == {left, bottom, right}      # one run: the U
    d.handle_pick(Pick("sketch_line", (fid, bottom)))                                  # out again
    assert sorted(tuple(r["only"]) for _k, r in d.fields["curves"].items) == sorted([(left,), (right,)])
    w.cancel_dialog()
