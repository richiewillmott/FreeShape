"""Drawings export as SVG and PNG: the sheet as the PDF has it — views, section, parts list, title block."""
import os
import sys
import xml.etree.ElementTree as ET

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox  # noqa: E402
from PySide6.QtCore import QRectF  # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from freeshape import kernel as K  # noqa: E402
from freeshape.drawing import DIRECTIONS, DrawingDoc  # noqa: E402
from freeshape.ui import drawing_ui as DU  # noqa: E402

DPI = 50        # coarse pictures keep the tests quick


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _sheet(**sheet):
    """A plate with three pegs on an A3 sheet: a top view, a section through the pegs, and the parts list."""
    plate = K.cut(BRepPrimAPI_MakeBox(80, 40, 8).Shape(), K.cylinder((20, 20, -1), (0, 0, 1), 4, 10))
    pegs = [K.cylinder((x, 20, -5), (0, 0, 1), 4, 30) for x in (20, 40, 60)]
    rows = [{"name": "Base plate", "qty": 1, "shapes": [plate]}, {"name": "Peg", "qty": 3, "shapes": pegs}]
    shape = K.compound([plate] + pegs)
    g = DrawingDoc()
    g.source = {"kind": "studio"}
    g.resolver = lambda src: shape
    g.bom_resolver = lambda src: rows
    g.sheet.update(sheet)
    g.title["title"] = "Peg board"
    g.refresh(notify=False)
    W, H = g.sheet_size()
    top = g.add_view(*DIRECTIONS["Top"], (W * 0.3, H * 0.7), checkpoint=False)
    a = g.to_paper(top, g.project(top, [-5, 20, 0]))
    b = g.to_paper(top, g.project(top, [85, 20, 0]))
    g.add_section(top, a, b, (W * 0.3, H * 0.4))
    g.add_bom_table()
    return g


def _ink(img, box, k):
    """How many dark pixels of a picture lie in a box of the paper (mm, y up); k is pixels per mm."""
    x0, y0, x1, y1 = box
    xs = range(max(0, int(x0 * k) - 1), min(img.width(), int(x1 * k) + 2))
    ys = range(max(0, img.height() - int(y1 * k) - 2), min(img.height(), img.height() - int(y0 * k) + 1))
    return sum(1 for x in xs for y in ys if QColor(img.pixel(x, y)).lightness() < 128)


def _drawn_boxes(g):
    """The part of the paper each view, annotation and frame takes up, for the ones that have lines."""
    groups = DU.build_groups(g.items())
    return {owner: gr.box for owner, gr in groups.items() if set(gr.paths) - {"TRIM"} and gr.box is not None}


def test_svg_is_the_sheet_at_its_size(app, tmp_path):
    g = _sheet()
    path = str(tmp_path / "sheet.svg")
    DU.export_svg(g, path)
    root = ET.parse(path).getroot()                                  # well-formed XML
    assert root.tag == "{http://www.w3.org/2000/svg}svg"
    assert (root.get("width"), root.get("height")) == ("420mm", "297mm")
    vb = [float(x) for x in root.get("viewBox").split()]
    assert vb[:2] == [0, 0] and vb[2] / vb[3] == pytest.approx(420 / 297)
    tags = [el.tag.split("}")[1] for el in root.iter()]
    paths = [el.get("d") for el in root.iter() if el.tag.endswith("}path")]
    assert len(paths) >= 8 and sum(d.count("L") for d in paths) > 200   # lines, not one embedded picture
    assert "image" not in tags
    # every piece of text on the sheet is text in the file: titles, the section's name, the parts list
    texts = {"".join(el.itertext()).strip() for el in root.iter() if el.tag.endswith("}text")}
    on_sheet = {it[4] for it in g.items() if it[0] == "text" and it[4].strip()}
    assert {"SECTION A-A", "Base plate", "Peg", "QTY", "Peg board"} <= on_sheet
    assert on_sheet <= texts


def test_svg_draws_what_the_png_draws(app, tmp_path):
    """Drawn again from the file, the SVG has every view, the section's hatching, the parts list and the frame."""
    from PySide6.QtSvg import QSvgRenderer
    g = _sheet()
    path = str(tmp_path / "sheet.svg")
    DU.export_svg(g, path)
    k = DPI / 25.4
    img = QImage(round(420 * k), round(297 * k), QImage.Format_RGB32)
    img.fill(QColor("white"))
    r = QSvgRenderer(path)
    assert r.isValid()
    p = QPainter(img)
    r.render(p, QRectF(0, 0, img.width(), img.height()))
    p.end()
    DU.export_png(g, str(tmp_path / "sheet.png"), dpi=DPI)
    png = QImage(str(tmp_path / "sheet.png"))
    boxes = _drawn_boxes(g)
    assert len(boxes) >= 4                                           # two views, the parts list, border and title
    for owner, box in boxes.items():
        a, b = _ink(img, box, k), _ink(png, box, k)
        assert a > 0 and b > 0, owner
        assert 0.5 < a / b < 2.0, owner
    assert any(it[1] == "HATCH" for it in g.items())


def test_png_size_and_content(app, tmp_path):
    g = _sheet()
    path = str(tmp_path / "sheet.png")
    DU.export_png(g, path, dpi=DPI)
    img = QImage(path)
    k = DPI / 25.4
    assert (img.width(), img.height()) == (round(420 * k), round(297 * k))
    assert img.dotsPerMeterX() == pytest.approx(DPI / 0.0254, abs=1)   # opens at the sheet's size
    assert QColor(img.pixel(1, 1)) == QColor("white")                  # white paper outside the border
    for owner, box in _drawn_boxes(g).items():
        assert _ink(img, box, k) > 0, owner
    dark = _ink(img, (0, 0, 420, 297), k)
    assert 0.002 < dark / (img.width() * img.height()) < 0.3           # a line drawing: neither blank nor filled


def test_png_default_is_200_dpi_and_portrait_sheets_stand_up(app, tmp_path):
    g = _sheet(size="A4", portrait=True)
    assert g.sheet_size() == (210.0, 297.0)
    path = str(tmp_path / "a4.png")
    DU.export_png(g, path)
    img = QImage(path)
    assert (img.width(), img.height()) == (round(210 / 25.4 * 200), round(297 / 25.4 * 200))
    svg = str(tmp_path / "a4.svg")
    DU.export_svg(g, svg)
    root = ET.parse(svg).getroot()
    assert (root.get("width"), root.get("height")) == ("210mm", "297mm")


def test_a_file_that_cannot_be_written_is_an_error(app, tmp_path):
    g = _sheet()
    for write, name in ((DU.export_svg, "x.svg"), (DU.export_png, "x.png")):
        with pytest.raises(OSError):
            write(g, str(tmp_path / "no_such_folder" / name))


def test_export_asks_for_a_file_and_writes_it(app, tmp_path, monkeypatch):
    """The export menu's SVG and PNG entries go through the same file box as PDF, and add the ending."""
    from types import SimpleNamespace
    g = _sheet()
    said = []
    ctl = SimpleNamespace(doc=g, w=SimpleNamespace(status=SimpleNamespace(showMessage=lambda t, ms=0: said.append(t))),
                          canvas=SimpleNamespace(groups=lambda: DU.build_groups(g.items())), wait_exact=lambda: True)
    asked = []

    def save_name(parent, caption, path, filt):
        asked.append((caption, os.path.basename(path), filt))
        return str(tmp_path / "out"), filt                           # typed without an ending

    monkeypatch.setattr(DU.filedlg, "getSaveFileName", save_name)
    for fmt in ("pdf", "svg", "png"):
        DU.DrawingController.export(ctl, fmt)
    assert [c for c, _n, _f in asked] == ["Export PDF", "Export SVG", "Export PNG"]
    assert [n.rsplit(".", 1)[1] for _c, n, _f in asked] == ["pdf", "svg", "png"]
    assert open(tmp_path / "out.pdf", "rb").read(4) == b"%PDF"
    assert open(tmp_path / "out.svg", "rb").read(5) == b"<?xml"
    assert open(tmp_path / "out.png", "rb").read(4) == b"\x89PNG"
    assert len(said) == 3 and all(t.startswith("Exported ") for t in said)
