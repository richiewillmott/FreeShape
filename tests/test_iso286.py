"""ISO 286 fit classes (ported tables) and drawing dimension tolerances: dialog values, stacked
deviations on the sheet, and the same content in DXF."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402

from freeshape import drawing as DW  # noqa: E402
from freeshape.drawing import DrawingDoc  # noqa: E402
from freeshape.iso286 import limits, standard_tolerance  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402


@pytest.mark.parametrize("size,cls,expected", [
    (25, "H7", (0.021, 0.0)),
    (25, "g6", (-0.007, -0.020)),
    (25, "k6", (0.015, 0.002)),
    (25, "p6", (0.035, 0.022)),
    (25, "JS7", (0.0105, -0.0105)),
    (100, "H7", (0.035, 0.0)),
])
def test_required_values(size, cls, expected):
    got = limits(size, cls)
    assert got is not None and abs(got[0] - expected[0]) < 1e-9 and abs(got[1] - expected[1]) < 1e-9


def test_uppercase_js_and_unsupported_classes():
    assert limits(25, "JS7") == limits(25, "Js7") == limits(25, "js7") == (0.0105, -0.0105)
    assert limits(25, "ZZ9") is None
    assert limits(25, "") is None
    assert limits(25, "H") is None
    assert limits(0, "H7") is None
    assert limits(-5, "H7") is None
    assert limits(99999, "H7") is None


def test_standard_tolerance():
    assert abs(standard_tolerance(25, "IT7") - 0.021) < 1e-12
    assert abs(standard_tolerance(25, "IT6") - 0.013) < 1e-12
    with pytest.raises(ValueError):
        standard_tolerance(25, "IT99")
    with pytest.raises(ValueError):
        standard_tolerance(1, "IT7")                       # size must be > 1 (first table row is 1..3)
    with pytest.raises(ValueError):
        standard_tolerance(4000, "IT7")


def _text(a, value):
    return DrawingDoc().dim_text(a, value)


def test_dim_text_tolerance_formats():
    assert _text({"type": "lin", "tol_mode": "iso", "tol_class": "H7", "tol_show": "both"}, 25) == "25 H7 +0.021 / 0"
    assert _text({"type": "lin", "tol_mode": "iso", "tol_class": "H7", "tol_show": "class"}, 25) == "25 H7"
    assert _text({"type": "lin", "tol_mode": "iso", "tol_class": "H7", "tol_show": "dev"}, 25) == "25 +0.021 / 0"
    assert _text({"type": "lin", "tol_mode": "dev", "tol_up": 0.021, "tol_lo": 0.0}, 25) == "25 +0.021 / 0"
    assert _text({"type": "lin", "tol_mode": "dev", "tol_up": -0.007, "tol_lo": -0.020}, 25) == "25 -0.007 / -0.02"
    assert _text({"type": "lin", "tol_mode": "sym", "tol_sym": 0.5}, 25) == "25 ±0.5"
    assert _text({"type": "dia", "tol_mode": "iso", "tol_class": "H7", "tol_show": "both"}, 25) == "Ø25 H7 +0.021 / 0"
    assert _text({"type": "rad", "tol_mode": "sym", "tol_sym": 0.1}, 12) == "R12 ±0.1"
    assert _text({"type": "ang", "tol_mode": "dev", "tol_up": 1.0, "tol_lo": -1.0}, 30) == "30° +1 / -1"
    assert _text({"type": "lin"}, 25) == "25"                       # no tolerance: as before
    assert _text({"type": "lin", "tol_mode": "iso", "tol_class": "ZZ9"}, 25) == "25"   # unsupported: plain value


def test_dim_text_custom_text_still_gets_the_tolerance():
    a = {"type": "lin", "text": "4× THRU", "tol_mode": "sym", "tol_sym": 0.1}
    assert _text(a, 25) == "4× THRU ±0.1"
    a = {"type": "lin", "text": "THRU", "tol_mode": "iso", "tol_class": "H7", "tol_show": "both"}
    assert _text(a, 25) == "THRU H7 +0.021 / 0"                     # ISO still uses the measured size


def _doc_with_skdim():
    g = DrawingDoc()
    sk = Sketch()
    p1 = sk.add_point(0, 0)
    p2 = sk.add_point(50, 0)
    e = sk.add_line(p1, p2)
    g.sketches.append({"id": "sk1", "pos": [10.0, 10.0], "sketch": sk.to_dict()})
    a = {"id": "D1", "type": "skdim", "kind": "lin", "sketch": "sk1",
         "a": {"pid": p1, "snap": [0.0, 0.0]}, "b": {"pid": p2, "snap": [50.0, 0.0]},
         "pos": [35.0, 25.0], "tol_mode": "iso", "tol_class": "H7", "tol_show": "both"}
    g.annots.append(a)
    return g, a


def test_stacked_deviations_on_the_sheet():
    g, a = _doc_with_skdim()
    out = []
    g._dim_items(out, a)
    texts = [(it[4], it[5]) for it in out if it[0] == "text"]
    vals = [t for t, _h in texts]
    assert "50" in vals and "H7" in vals
    assert "+0.025" in vals and "0" in vals                  # upper above lower, zero written as 0
    small = [h for t, h in texts if t in ("+0.025", "0", "H7")]
    assert small and all(h < DW.TEXT_H for h in small)       # the tolerance text is smaller


def test_dim_dialog_tolerance_fields():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from freeshape.ui.drawing_ui import DimDialog
    g, a = _doc_with_skdim()
    a["tol_mode"] = "iso"
    a["tol_class"] = "H7"
    dlg = DimDialog(None, g, a)
    assert dlg.tol_mode.currentData() == "iso" and dlg.tol_class.currentText() == "H7"
    classes = [dlg.tol_class.itemText(i) for i in range(dlg.tol_class.count())]
    assert len(classes) > 900 and {"H7", "g6", "JS7", "zc18", "A1", "k18"} <= set(classes)
    assert "+0.025" in dlg.tol_preview.text()               # preview at the measured 50 mm
    dlg.tol_mode.setCurrentIndex(dlg.tol_mode.findData("sym"))
    dlg.tol_sym.setValue(0.25)
    fake = dict(a)
    dlg.apply_to(fake)
    assert fake["tol_mode"] == "sym" and fake["tol_sym"] == 0.25 and "tol_class" not in fake
    rad = {"id": "D9", "type": "rad", "view": None, "a": {"kind": "centre", "p": [0, 0, 0], "r": 5}, "pos": [0, 0]}
    dlg2 = DimDialog(None, g, rad)
    assert dlg2.tol_mode.findData("iso") == -1              # radius: only Symmetric and Deviations


def test_tolerance_reaches_dxf(tmp_path):
    g, _a = _doc_with_skdim()
    p12 = str(tmp_path / "tol12.dxf")
    DW._export_dxf_r12(g, p12)
    txt12 = open(p12, encoding="ascii").read()
    assert "+0.025" in txt12 and "H7" in txt12
    path = str(tmp_path / "tol.dxf")
    DW.export_dxf(g, path)                                   # ezdxf (or R12 fallback): same content
    txt = open(path, encoding="ascii", errors="ignore").read()
    assert "+0.025" in txt and "H7" in txt
