"""#86: Split — Face split (divide faces, the part stays one), Trim to face boundaries, Keep tools, and splitting
surfaces; several tools at once already worked."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from freeshape import kernel as K  # noqa: E402
from freeshape import features as F  # noqa: E402
from freeshape.document import Document  # noqa: E402
from freeshape.sketch import Sketch  # noqa: E402


def _rect_extrude(doc, x0, y0, w, h, depth, plane=None):
    s = Sketch()
    p = [s.add_point(x0, y0), s.add_point(x0 + w, y0), s.add_point(x0 + w, y0 + h), s.add_point(x0, y0 + h)]
    for a, b in zip(p, p[1:] + p[:1]):
        s.add_line(a, b)
    s.solve()
    f = doc.make_feature("sketch")
    f["params"].update(sketch=s.to_dict(), plane=plane or {"kind": "std", "name": "Top"})
    doc.add_feature(f)
    sr = doc.state.sketches[f["id"]]
    e = doc.make_feature("extrude")
    e["params"].update(regions=[F.region_ref(sr, f["id"], sr.regions[0])], depth=depth, op="new")
    doc.add_feature(e)
    return [pid for pid in doc.state.parts][-1]


def _face_at(shape, pt):
    return min(K.faces(shape), key=lambda f: K._dist_point_shape(pt, f))


def test_face_split_keeps_one_part_with_more_faces():
    doc = Document()
    pid = _rect_extrude(doc, 0, 0, 40, 20, 10)
    shape = doc.state.parts[pid].shape
    top = _face_at(shape, (20, 10, 10))
    sp = doc.make_feature("split")
    sp["params"].update(type="face", faces=[F.make_ref(pid, top, "face", shape)],
                        tools=[{"kind": "plane", "ref": {"kind": "std", "name": "Right"}, "both": True}])
    # the Right plane (x = 0) misses the box (0..40): move the box over it
    doc2 = Document()
    pid2 = _rect_extrude(doc2, -20, 0, 40, 20, 10)
    shape2 = doc2.state.parts[pid2].shape
    top2 = _face_at(shape2, (0, 10, 10))
    sp["params"]["faces"] = [F.make_ref(pid2, top2, "face", shape2)]
    doc2.add_feature(sp)
    assert not doc2.errors, doc2.errors
    out = doc2.state.parts[pid2].shape
    assert len(doc2.state.parts) == 1 and len(K.solids(out)) == 1
    assert len(K.faces(out)) == 7 and abs(K.volume(out) - 8000) < 1e-6        # the top face is now two


def test_trim_to_face_boundaries_and_keep_tools():
    doc = Document()
    pid = _rect_extrude(doc, 0, 0, 40, 20, 10)
    # a small flat surface standing up through the middle of the box, not reaching its ends
    s = Sketch()
    a, b = s.add_point(20, 5), s.add_point(20, 15)
    s.add_line(a, b)
    s.solve()
    f = doc.make_feature("sketch")
    f["params"].update(sketch=s.to_dict(), plane={"kind": "std", "name": "Top"})
    doc.add_feature(f)
    sr = doc.state.sketches[f["id"]]
    lid = next(iter(sr.sketch.entities))
    srf = doc.make_feature("extrude")
    srf["params"].update(creation="surface", curves=[{"kind": "sketch_chain", "sketch": f["id"], "entity": lid}],
                         depth=20.0, op="new")
    doc.add_feature(srf)
    tool_pid = [p for p in doc.state.parts if p != pid][0]
    tool_face = K.faces(doc.state.parts[tool_pid].shape)[0]
    ref = F.make_ref(tool_pid, tool_face, "face", doc.state.parts[tool_pid].shape)
    sp = doc.make_feature("split")
    sp["params"].update(parts=[pid], tools=[{"kind": "face", "ref": ref, "both": True}], keep_tools=False)
    doc.add_feature(sp)
    assert not doc.errors, doc.errors                    # extended: it cuts right through …
    solids = [p for p, pt in doc.state.parts.items() if K.solids(pt.shape)]
    assert len(solids) == 2                              # (the two halves are two parts)
    assert tool_pid not in doc.state.parts               # … and the surface is used up (Keep tools off)
    sp["params"]["keep_tools"] = True
    doc.rebuild()
    assert tool_pid in doc.state.parts
    sp["params"]["trim"] = True                          # trimmed: it only goes 10 of the 20, so nothing splits
    doc.rebuild()
    assert "don't cut through" in doc.errors.get(sp["id"], "")


def test_split_a_surface():
    doc = Document()
    s = Sketch()
    a, b = s.add_point(-20, 0), s.add_point(20, 0)
    s.add_line(a, b)
    s.solve()
    f = doc.make_feature("sketch")
    f["params"].update(sketch=s.to_dict(), plane={"kind": "std", "name": "Top"})
    doc.add_feature(f)
    sr = doc.state.sketches[f["id"]]
    srf = doc.make_feature("extrude")
    srf["params"].update(creation="surface", depth=10.0, op="new",
                         curves=[{"kind": "sketch_chain", "sketch": f["id"], "entity": next(iter(sr.sketch.entities))}])
    doc.add_feature(srf)
    pid = next(iter(doc.state.parts))
    sp = doc.make_feature("split")
    sp["params"].update(parts=[pid], tools=[{"kind": "plane", "ref": {"kind": "std", "name": "Right"}, "both": True}])
    doc.add_feature(sp)
    assert not doc.errors, doc.errors
    shape = doc.state.parts[pid].shape
    assert len(K.faces(shape)) == 2
    sp["params"]["tools"][0].update(both=False, flip=False)        # keep one side only
    doc.rebuild()
    assert not doc.errors, doc.errors
    assert len(K.faces(doc.state.parts[pid].shape)) == 1
