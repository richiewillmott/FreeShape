"""#81: a loft can end at a point (a cone from a circle and a point off to one side), and its first / last profile
can be left square to it (Normal to profile)."""
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from freeshape import kernel as K  # noqa: E402
from freeshape import features as F  # noqa: E402
from freeshape.document import Document  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402


def _doc():
    doc = Document()
    s = Sketch()
    s.add_circle(s.add_point(0, 0), 20.0)
    s.solve()
    f = doc.make_feature("sketch")
    f["params"].update(sketch=s.to_dict(), plane={"kind": "std", "name": "Top"})
    doc.add_feature(f)
    pl = doc.make_feature("plane")
    pl["params"].update(type="offset", refs=[{"k": "plane", "ref": {"kind": "std", "name": "Top"}}], offset=30.0)
    doc.add_feature(pl)
    s2 = Sketch()
    pid = s2.add_point(8, 0)
    s2.add_point_entity(pid)
    s2.add_circle(s2.add_point(8, 0), 8.0)
    s2.solve()
    g = doc.make_feature("sketch")
    g["params"].update(sketch=s2.to_dict(), plane={"kind": "plane", "fid": pl["id"]})
    doc.add_feature(g)
    return doc, f["id"], g["id"], pid


def test_loft_from_a_circle_to_a_point():
    doc, a, b, pid = _doc()
    sa = doc.state.sketches[a]
    lf = doc.make_feature("loft")
    lf["params"].update(profiles=[{"kind": "region", "ref": F.region_ref(sa, a, sa.regions[0])},
                                  {"kind": "vertex", "ref": F.sketch_point_ref(doc.state.sketches[b], b, pid)}])
    doc.add_feature(lf)
    assert not doc.errors, doc.errors
    shape = doc.state.parts[next(iter(doc.state.parts))].shape
    assert abs(K.volume(shape) - math.pi * 400 * 30 / 3) < 1e-2       # an (oblique) cone: base × height / 3
    lo, hi = K.bbox(shape)
    assert abs(hi[2] - 30) < 1e-6


def test_normal_to_profile_at_the_start():
    doc, a, b, _pid = _doc()
    sa, sb = doc.state.sketches[a], doc.state.sketches[b]
    profs = [{"kind": "region", "ref": F.region_ref(sa, a, sa.regions[0])},
             {"kind": "region", "ref": F.region_ref(sb, b, sb.regions[0])}]
    lf = doc.make_feature("loft")
    lf["params"].update(profiles=profs)
    doc.add_feature(lf)
    plain = K.volume(doc.state.parts[next(iter(doc.state.parts))].shape)
    lf["params"].update(start_cond="normal", start_mag=1.0)
    doc.rebuild()
    assert not doc.errors, doc.errors
    shape = doc.state.parts[next(iter(doc.state.parts))].shape
    assert K.is_valid(shape) and K.volume(shape) > plain * 1.05       # it bulges out square from the base first
