"""3MF and OBJ export: triangle meshes for 3D printing and for other programs.

An item is (name, colour, vertices, triangles, 4x4 transform): vertices (n,3), triangles (m,3) indexing into them,
wound anticlockwise seen from outside; the transform is a column-vector 4x4 (translation in the last column), as an
assembly keeps it. Items that share the same vertices array and colour are written as one 3MF object placed several
times, so an assembly with ten copies of a screw holds its mesh once. OBJ has no placing: every item is written
where it stands."""
from __future__ import annotations

import math
import zipfile
from xml.sax.saxutils import escape, quoteattr

import numpy as np

CORE_NS = "http://schemas.microsoft.com/3dmanufacturing/core/2015/02"
_CONTENT_TYPES = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
    '<Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>'
    '</Types>')
_RELS = (
    '<?xml version="1.0" encoding="UTF-8"?>\n'
    '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
    '<Relationship Target="/3D/3dmodel.model" Id="rel0" '
    'Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>'
    '</Relationships>')
DEFAULT_COLOUR = (0.7, 0.7, 0.7)


def _hex(colour) -> str:
    r, g, b = (max(0, min(255, int(round(float(c) * 255)))) for c in tuple(colour or DEFAULT_COLOUR)[:3])
    return f"#{r:02X}{g:02X}{b:02X}"


def matrix_3mf(T) -> str:
    """The 12 numbers of a 3MF transform: m00 m01 m02 m10 m11 m12 m20 m21 m22 m30 m31 m32. 3MF multiplies row
    vectors (v' = v M), so M is the transpose of a column-vector 4x4 and the translation is its last row."""
    M = np.asarray(T, float).T
    return " ".join(f"{v:.9g}" for v in M[:4, :3].reshape(-1))


def write_3mf(items, path, title="FreeShape export") -> None:
    colours: list = []              # distinct colours, one base material each
    objects: list = []              # (name, vertices, triangles, colour index)
    obj_of: dict = {}
    builds: list = []               # (object index, transform, item name)
    for name, colour, verts, tris, T in items:
        c = _hex(colour)
        if c not in colours:
            colours.append(c)
        key = (id(verts), c)
        if key not in obj_of:
            obj_of[key] = len(objects)
            objects.append((name, verts, tris, colours.index(c)))
        builds.append((obj_of[key], T, name))
    out = ['<?xml version="1.0" encoding="UTF-8"?>\n',
           f'<model unit="millimeter" xml:lang="en-US" xmlns="{CORE_NS}">',
           f'<metadata name="Title">{escape(str(title))}</metadata>',
           '<metadata name="Application">FreeShape</metadata>',
           '<resources>', '<basematerials id="1">']
    for i, c in enumerate(colours):
        out.append(f'<base name="Colour {i + 1}" displaycolor="{c}"/>')
    out.append('</basematerials>')
    for oi, (name, verts, tris, ci) in enumerate(objects):
        out.append(f'<object id="{oi + 2}" type="model" name={quoteattr(str(name))} pid="1" pindex="{ci}">')
        out.append('<mesh><vertices>')
        out.extend(f'<vertex x="{x:.7g}" y="{y:.7g}" z="{z:.7g}"/>' for x, y, z in np.asarray(verts, float))
        out.append('</vertices><triangles>')
        out.extend(f'<triangle v1="{a}" v2="{b}" v3="{c}"/>' for a, b, c in np.asarray(tris, np.int64))
        out.append('</triangles></mesh></object>')
    out.append('</resources><build>')
    for oi, T, name in builds:
        out.append(f'<item objectid="{oi + 2}" transform="{matrix_3mf(T)}" partnumber={quoteattr(str(name))}/>')
    out.append('</build></model>')
    with zipfile.ZipFile(str(path), "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", _CONTENT_TYPES)
        z.writestr("_rels/.rels", _RELS)
        z.writestr("3D/3dmodel.model", "".join(out))


def write_obj(items, path) -> None:
    lines = ["# FreeShape export (units: millimetres)"]
    base = 1                        # OBJ counts vertices from 1, through the whole file
    for name, _colour, verts, tris, T in items:
        T = np.asarray(T, float)
        v = np.asarray(verts, float)
        lines.append("o " + ("_".join(str(name).split()) or "part"))
        lines.extend(f"v {x:.7g} {y:.7g} {z:.7g}" for x, y, z in v @ T[:3, :3].T + T[:3, 3])
        lines.extend(f"f {a + base} {b + base} {c + base}" for a, b, c in np.asarray(tris, np.int64))
        base += len(v)
    with open(str(path), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")


def triangles(shape, defl=0.05, angle=17.0):
    """(vertices, triangles) of a shape, as STL export meshes it: defl in mm, angle in degrees, on a fresh copy so
    the mesh on screen is left alone. Corners that faces share are joined, so a solid comes out as a closed mesh."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_Copy
    from . import kernel as K
    if defl <= 0 or angle <= 0:
        raise K.KernelError("The mesh deviation and angle must be more than 0")
    m = K.tessellate(BRepBuilderAPI_Copy(shape, True, False).Shape(), float(defl), math.radians(float(angle)))
    v, t = np.asarray(m.verts, float), np.asarray(m.tris, np.int64)
    if not len(t):
        raise K.KernelError("Mesh export failed: the shape has no triangles")
    _u, first, inverse = np.unique(np.round(v, 5), axis=0, return_index=True, return_inverse=True)
    t = inverse.reshape(-1)[t]
    t = t[(t[:, 0] != t[:, 1]) & (t[:, 1] != t[:, 2]) & (t[:, 0] != t[:, 2])]      # slivers that joined to a line
    return v[first], t


def export_instances(entries, path, defl=0.05, angle=17.0, title="FreeShape export") -> None:
    """entries: (shape, 4x4 transform, name, colour or None). 3MF for a .3mf path, else OBJ. A shape that comes
    several times is meshed once."""
    cache: dict = {}
    items = []
    for shape, T, name, colour in entries:
        if id(shape) not in cache:
            cache[id(shape)] = triangles(shape, defl, angle)
        v, t = cache[id(shape)]
        items.append((name, colour, v, t, T))
    if str(path).lower().endswith(".3mf"):
        write_3mf(items, path, title)
    else:
        write_obj(items, path)


def export_parts(entries, path, defl=0.05, angle=17.0) -> None:
    """entries: (shape, name, colour or None), each shape where it stands."""
    export_instances([(s, np.eye(4), n, c) for s, n, c in entries], path, defl, angle)
