"""#77: Extrude's Direction (along an edge or axis), Starting offset, and Stop short by for Up to part / next."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402

from freeshape import kernel as K  # noqa: E402
from freeshape import features as F  # noqa: E402
from freeshape.document import Document  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402


def _square_doc(x0=0, y0=0, w=20, plane=None):
    doc = Document()
    s = Sketch()
    p = [s.add_point(x0, y0), s.add_point(x0 + w, y0), s.add_point(x0 + w, y0 + w), s.add_point(x0, y0 + w)]
    for a, b in zip(p, p[1:] + p[:1]):
        s.add_line(a, b)
    s.solve()
    f = doc.make_feature("sketch")
    f["params"].update(sketch=s.to_dict(), plane=plane or {"kind": "std", "name": "Top"})
    doc.add_feature(f)
    return doc, f["id"]


def _extrude(doc, sk, **kw):
    e = doc.make_feature("extrude")
    sr = doc.state.sketches[sk]
    e["params"].update(regions=[F.region_ref(sr, sk, sr.regions[0])], op="new", **kw)
    doc.add_feature(e)
    return e


def test_starting_offset_moves_the_start():
    doc, sk = _square_doc()
    _extrude(doc, sk, depth=10.0, start_offset=True, start_dist=5.0)
    assert not doc.errors, doc.errors
    lo, hi = K.bbox(next(iter(doc.state.parts.values())).shape)
    assert abs(lo[2] - 5) < 1e-6 and abs(hi[2] - 15) < 1e-6
    doc, sk = _square_doc()
    _extrude(doc, sk, depth=10.0, start_offset=True, start_dist=5.0, start_flip=True)
    lo, hi = K.bbox(next(iter(doc.state.parts.values())).shape)
    assert abs(lo[2] + 5) < 1e-6 and abs(hi[2] - 5) < 1e-6


def test_direction_along_an_axis():
    doc, sk = _square_doc()
    # a slanted sketch line in another sketch to extrude along: 45° in XZ
    s = Sketch()
    a, b = s.add_point(0, 0), s.add_point(10, 10)
    lid = s.add_line(a, b)
    s.solve()
    f = doc.make_feature("sketch")
    f["params"].update(sketch=s.to_dict(), plane={"kind": "std", "name": "Front"})
    doc.add_feature(f)
    _extrude(doc, sk, depth=10.0, own_direction=True,
             direction={"kind": "sketch_line", "sketch": f["id"], "line": lid})
    assert not doc.errors, doc.errors
    shape = next(iter(doc.state.parts.values())).shape
    assert abs(K.volume(shape) - 20 * 20 * 10 / np.sqrt(2)) < 1e-3 or abs(K.volume(shape) - 4000) < 1e-3
    lo, hi = K.bbox(shape)
    assert hi[0] - lo[0] > 25                           # leant over, not straight up


def test_stop_short_for_up_to_part():
    doc, sk = _square_doc()
    _extrude(doc, sk, depth=5.0)                          # a 5 mm block
    s2 = Document  # noqa: F841
    pl = doc.make_feature("plane")
    pl["params"].update(type="offset", refs=[{"k": "plane", "ref": {"kind": "std", "name": "Top"}}], offset=30.0)
    doc.add_feature(pl)
    s = Sketch()
    p = [s.add_point(5, 5), s.add_point(15, 5), s.add_point(15, 15), s.add_point(5, 15)]
    for a, b in zip(p, p[1:] + p[:1]):
        s.add_line(a, b)
    s.solve()
    f = doc.make_feature("sketch")
    f["params"].update(sketch=s.to_dict(), plane={"kind": "plane", "fid": pl["id"]})
    doc.add_feature(f)
    first = next(iter(doc.state.parts))
    e = _extrude(doc, f["id"], end="up_to_part", up_to={"kind": "part", "id": first}, flip=True, offset=4.0)
    assert not doc.errors, doc.errors
    new = [pt for pid, pt in doc.state.parts.items() if pid != first]
    lo, hi = K.bbox(new[0].shape)
    assert abs(lo[2] - 9.0) < 1e-6 and abs(hi[2] - 30.0) < 1e-6      # up to z = 5, stopping 4 short
    e["params"]["end"] = "up_to_next"
    doc.rebuild()
    assert not doc.errors, doc.errors
