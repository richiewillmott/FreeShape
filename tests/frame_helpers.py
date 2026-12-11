"""Small helpers for the Frame tests: sketches, selection items and feature creation."""
import numpy as np

from freeshape import features as F, kernel as K
from freeshape.document import Document
from freeshape.sketch import Sketch

# Sharp-cornered 40x40x4 box: the section area is exactly 40² - 32² = 576 mm²
SHARP_TUBE = dict(family="shs", size_shs="custom", c_w=40.0, c_t=4.0, c_r=0.0)
SHARP_AREA = 576.0


def new_doc():
    return Document()


def add_sketch(doc, build, plane="Top"):
    """Adds a sketch filled in by build(sketch); returns (the sketch feature's id, what build returned)."""
    s = Sketch()
    out = build(s)
    s.solve()
    f = doc.make_feature("sketch")
    f["params"]["plane"] = {"kind": "std", "name": plane}
    f["params"]["sketch"] = s.to_dict()
    doc.add_feature(f)
    assert not doc.errors, doc.errors
    return f["id"], out


def polyline(points, closed=False):
    """A build function that draws lines joining the points in order; (line ids, point ids)."""
    def build(s):
        pts = [s.add_point(*p) for p in points]
        pairs = list(zip(pts, pts[1:])) + ([(pts[-1], pts[0])] if closed else [])
        return [s.add_line(a, b) for a, b in pairs], pts
    return build


def curve(fid, eid):
    """The item the dialog puts in the path box when a sketch curve is selected."""
    return ["edge", {"kind": "sketch_curve", "sketch": fid, "entity": eid, "type": -1}]


def sketch_vertex(doc, fid, point_id):
    return ["vertex", F.sketch_point_ref(doc.state.sketches[fid], fid, point_id)]


def add_frame(doc, path, expect_error=False, **params):
    f = doc.make_feature("frame")
    f["params"].update(path=path, **params)
    doc.add_feature(f)
    if expect_error:
        assert f["id"] in doc.errors
        return f, doc.errors[f["id"]]
    assert not doc.errors, doc.errors
    return f, frame_parts(doc, f)


def frame_parts(doc, f):
    return [p for p in doc.state.parts.values() if p.id.startswith(f["id"] + ":")]


def volumes(parts):
    return [K.volume(p.shape) for p in parts]


def union_volume(parts):
    return K.volume(K.fuse_all([p.shape for p in parts]))


def bbox(shape_or_parts):
    """Tight bounding box (from the surfaces themselves): (low corner, high corner)."""
    from OCP.Bnd import Bnd_Box
    from OCP.BRepBndLib import BRepBndLib
    shapes = shape_or_parts if isinstance(shape_or_parts, (list, tuple)) else [shape_or_parts]
    box = Bnd_Box()
    for s in shapes:
        BRepBndLib.AddOptimal_s(getattr(s, "shape", s), box, False, False)
    lo, hi = box.CornerMin(), box.CornerMax()
    return np.array([lo.X(), lo.Y(), lo.Z()]), np.array([hi.X(), hi.Y(), hi.Z()])


def add_box(doc, x0, y0, x1, y1, depth):
    """A box extruded upwards from the rectangle (x0, y0)-(x1, y1) on the Top plane; returns its part."""
    fid, _ = add_sketch(doc, polyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], closed=True))
    sr = doc.state.sketches[fid]
    e = doc.make_feature("extrude")
    e["params"].update(regions=[F.region_ref(sr, fid, sr.regions[0])], depth=depth, op="new")
    doc.add_feature(e)
    assert not doc.errors, doc.errors
    return next(p for p in doc.state.parts.values() if p.id.startswith(e["id"] + ":"))


def add(doc, ftype, expect_error=False, **params):
    """Adds any feature; returns (feature, error message or None)."""
    f = doc.make_feature(ftype)
    f["params"].update(params)
    doc.add_feature(f)
    if expect_error:
        assert f["id"] in doc.errors, "an error was expected"
        return f, doc.errors[f["id"]]
    assert not doc.errors, doc.errors
    return f, None


def parts_of(doc, f):
    return [p for p in doc.state.parts.values() if p.id.startswith(f["id"] + ":")]


def face_ref(doc, part, pick):
    """The selection item of the part's face that scores highest with the pick(face info) -> score function."""
    part = doc.state.parts[part.id if hasattr(part, "id") else part]
    face = max(K.faces(part.shape), key=pick)
    return ["face", F.make_ref(part.id, face, "face", part.shape)]


def _centre(shape):
    lo, hi = bbox(shape)
    return (lo + hi) / 2


def face_towards(doc, part, direction):
    """The part's flat face that looks in `direction` (the one furthest out that way)."""
    d = np.asarray(direction, float)
    d = d / np.linalg.norm(d)

    def score(face):
        pl = K.planar_face_plane(face)
        if pl is None or abs(float(np.asarray(pl.normal, float) @ d)) < 0.99:
            return -1e18
        return float(_centre(face) @ d)
    return face_ref(doc, part, score)


def edge_ref(doc, part, a, b):
    """The selection item of the part's edge whose ends are at points a and b."""
    part = doc.state.parts[part.id if hasattr(part, "id") else part]
    a, b = np.asarray(a, float), np.asarray(b, float)
    for e in K.edges(part.shape):
        pts = K.vertex_points(e)
        if len(pts) != 2:
            continue
        p, q = (np.asarray(v, float) for v in pts)
        if (np.linalg.norm(p - a) < 1e-4 and np.linalg.norm(q - b) < 1e-4) or \
                (np.linalg.norm(p - b) < 1e-4 and np.linalg.norm(q - a) < 1e-4):
            return ["edge", F.make_ref(part.id, e, "edge", part.shape)]
    raise AssertionError(f"no edge from {a} to {b}")
