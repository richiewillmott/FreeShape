"""The profile library: the standard sections the Frame tool offers (square, rectangular and round tube, angle,
channel, I and H beams, flat, square and round bar), as data rather than code.

A library is a list of families; a family is one shape with a table of sizes:

    {"id": "shs", "label": "Square tube (SHS)", "short": "SHS", "shape": "square_tube", "standard": "EN 10219",
     "default": "40x40x3", "dims": ["a", "t"], "sizes": [["40x40x3", 40, 3], ...]}

`shape` names one of SHAPES, which says what dimensions the shape has; `dims` gives the order of the numbers in each
row of `sizes`, after the size's name. Dimensions are in mm.

A family of the shape "contour" holds sections that were drawn rather than made from dimensions (a sketch profile
saved to the library). Each of its sizes is its name and its outline, [name, faces]: a face is its loops, the outer
one first and then the holes; a loop is its start point [x, y] followed by lines [x, y] and arcs [x on the arc,
y on the arc, x, y], each from where the last one ended, closing back on the start.

The built-in library is assets/profiles.json. Your own library is a file of the same form, profiles.json in
FreeShape's data folder (user_path()): a family in it with the id of a built-in one takes its place, sizes and all;
any other is added after the built-in ones. The file is read again whenever it has changed.

save_user() writes your library, save_file() any library file; a family's size table also goes to and from CSV
(sizes_csv(), read_sizes_csv()): a row of headings — name, then the dimensions — and a row for each size."""
from __future__ import annotations

import csv
import io
import json
import math
import os
import re

BUILTIN = os.path.join(os.path.dirname(__file__), "assets", "profiles.json")


def _g(x):
    return "%g" % x


CONTOUR = "contour"


def _shape(label, dims, optional=(), custom=None, text=None):
    return dict(label=label, dims=tuple(dims), optional=tuple(optional), custom=dict(custom or {}), text=text)


# Shape → its dimensions (`dims`: every size has them; `optional`: a size may leave them out), the Frame dialog's
# "Custom…" boxes that give them (`custom`: dimension → the feature's setting), and how a custom size is written.
SHAPES = {
    "square_tube": _shape("Square tube", ("a", "t"), ("r",), dict(a="c_w", t="c_t", r="c_r"),
                          lambda d: f"{_g(d['a'])}x{_g(d['a'])}x{_g(d['t'])}"),
    "rect_tube": _shape("Rectangular tube", ("w", "h", "t"), ("r",), dict(w="c_w", h="c_h", t="c_t", r="c_r"),
                        lambda d: f"{_g(d['w'])}x{_g(d['h'])}x{_g(d['t'])}"),
    "round_tube": _shape("Round tube", ("d", "t"), (), dict(d="c_w", t="c_t"),
                         lambda d: f"{_g(d['d'])}x{_g(d['t'])}"),
    "angle": _shape("Angle", ("a", "b", "t"), ("r", "r2"), dict(a="c_w", b="c_h", t="c_t", r="c_r"),
                    lambda d: f"{_g(d['a'])}x{_g(d['b'])}x{_g(d['t'])}"),
    "channel": _shape("Channel", ("h", "b", "tw", "tf"), ("r", "r2", "slope"),
                      dict(h="c_h", b="c_w", tw="c_t", tf="c_tf", r="c_r"),
                      lambda d: f"{_g(d['h'])}x{_g(d['b'])}x{_g(d['tw'])}x{_g(d['tf'])}"),
    "i_beam": _shape("I / H beam", ("h", "b", "tw", "tf"), ("r",),
                     dict(h="c_h", b="c_w", tw="c_t", tf="c_tf", r="c_r"),
                     lambda d: f"{_g(d['h'])}x{_g(d['b'])}x{_g(d['tw'])}x{_g(d['tf'])}"),
    "flat_bar": _shape("Flat bar", ("w", "h"), (), dict(w="c_w", h="c_h"), lambda d: f"{_g(d['w'])}x{_g(d['h'])}"),
    "square_bar": _shape("Square bar", ("a",), (), dict(a="c_w"), lambda d: _g(d["a"])),
    "round_bar": _shape("Round bar", ("d",), (), dict(d="c_w"), lambda d: _g(d["d"])),
    CONTOUR: _shape("Sketched profile", ("faces",)),         # (an outline, not numbers; no custom size)
}


# What each dimension is, for the library window's columns
DIM_LABELS = {
    "square_tube": dict(a="side", t="wall thickness", r="outside corner radius (empty: from the thickness)"),
    "rect_tube": dict(w="width", h="height", t="wall thickness",
                      r="outside corner radius (empty: from the thickness)"),
    "round_tube": dict(d="outside diameter", t="wall thickness"),
    "angle": dict(a="leg along X", b="leg along Y", t="thickness", r="root radius",
                  r2="toe radius (empty: half the root radius)"),
    "channel": dict(h="height", b="flange width", tw="web thickness", tf="flange thickness (at half its width)",
                    r="root radius", r2="toe radius", slope="taper of the flanges' inner faces (UPN: 0.08)"),
    "i_beam": dict(h="height", b="flange width", tw="web thickness", tf="flange thickness", r="root radius"),
    "flat_bar": dict(w="width", h="thickness"),
    "square_bar": dict(a="side"),
    "round_bar": dict(d="diameter"),
    CONTOUR: dict(faces="outline"),
}


class LibraryError(ValueError):
    """A library file that can't be used; the message says what is wrong with it."""


def read_contour(raw):
    """A sketched section's outline as it is kept ([[loop, …], …] with numbers as floats), from its form in a
    library file. LibraryError (what is wrong, without saying where) if it isn't one."""
    if not isinstance(raw, list) or not raw:
        raise LibraryError("an outline is a list of faces")
    out = []
    for face in raw:
        if not isinstance(face, list) or not face:
            raise LibraryError("a face is a list of loops")
        loops = []
        for loop in face:
            if not isinstance(loop, list) or len(loop) < 2:
                raise LibraryError("a loop is its start point and at least one line or arc")
            for i, item in enumerate(loop):
                if not (isinstance(item, list) and len(item) in ((2,) if i == 0 else (2, 4))
                        and all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
                                for v in item)):
                    raise LibraryError("a loop is its start point [x, y], then lines [x, y] and arcs "
                                       "[x on the arc, y on the arc, x, y]")
            loops.append([[float(v) for v in item] for item in loop])
        out.append(loops)
    return out


def read_family(raw):
    """A family as the rest of FreeShape uses it, from its form in a library file:
    {id, label, short, shape, standard, default, dims: (names), sizes: {name: {dimension: mm}}}."""
    if not isinstance(raw, dict):
        raise LibraryError("A family must be an object")
    fid = raw.get("id")
    if not isinstance(fid, str) or not fid:
        raise LibraryError("A family needs an id")
    shape = SHAPES.get(raw.get("shape"))
    if shape is None:
        raise LibraryError(f"{fid}: unknown shape {raw.get('shape')!r}")
    dims = raw.get("dims") or list(shape["dims"])
    known = set(shape["dims"]) | set(shape["optional"])
    if not isinstance(dims, list) or len(set(dims)) != len(dims) or set(dims) - known \
            or set(shape["dims"]) - set(dims):
        raise LibraryError(f"{fid}: dims must name {', '.join(shape['dims'])}"
                           + (f" and may name {', '.join(shape['optional'])}" if shape["optional"] else ""))
    sizes = {}
    for row in raw.get("sizes") or []:
        if not isinstance(row, list) or len(row) != len(dims) + 1 or not isinstance(row[0], str) or not row[0]:
            raise LibraryError(f"{fid}: a size is its name and {len(dims)} numbers ({', '.join(dims)}): {row!r}")
        try:
            if raw["shape"] == CONTOUR:
                values = {"faces": read_contour(row[1])}
            else:
                values = {k: float(v) for k, v in zip(dims, row[1:])}
        except LibraryError as e:
            raise LibraryError(f"{fid} {row[0]}: {e}") from None
        except (TypeError, ValueError):
            raise LibraryError(f"{fid} {row[0]}: its dimensions must be numbers") from None
        low = [k for k, v in values.items() if raw["shape"] != CONTOUR
               and (not (v > 0 if k in shape["dims"] else v >= 0) or v == float("inf"))]
        if low:
            raise LibraryError(f"{fid} {row[0]}: {low[0]} must be "
                               + ("more than 0" if low[0] in shape["dims"] else "0 or more"))
        if row[0] in sizes or row[0] == "custom":
            raise LibraryError(f"{fid}: the size name {row[0]!r} can't be used"
                               + (" twice" if row[0] in sizes else ""))
        sizes[row[0]] = values
    if not sizes:
        raise LibraryError(f"{fid}: a family needs at least one size")
    default = raw.get("default")
    return dict(id=fid, label=str(raw.get("label") or fid), short=str(raw.get("short") or fid),
                shape=raw["shape"], standard=str(raw.get("standard") or ""),
                default=default if default in sizes else next(iter(sizes)), dims=tuple(dims), sizes=sizes)


def read_library(data):
    """{family id: family} from a library file's content, in the file's order."""
    if not isinstance(data, dict) or not isinstance(data.get("families"), list):
        raise LibraryError('A profile library is an object with a "families" list')
    out = {}
    for raw in data["families"]:
        fam = read_family(raw)
        if fam["id"] in out:
            raise LibraryError(f"The family id {fam['id']!r} is used twice")
        out[fam["id"]] = fam
    return out


def load_file(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as e:
        raise LibraryError(f"{os.path.basename(path)} can't be read: {e}") from None
    return read_library(data)


def _number(v):
    if isinstance(v, list):                             # (an outline: its numbers, each the same way)
        return [_number(x) for x in v]
    return int(v) if float(v).is_integer() else float(v)


def family_data(fam):
    """A family in its form in a library file (what read_family() reads)."""
    return dict(id=fam["id"], label=fam["label"], short=fam["short"], shape=fam["shape"], standard=fam["standard"],
                default=fam["default"], dims=list(fam["dims"]),
                sizes=[[name] + [_number(values[k]) for k in fam["dims"]] for name, values in fam["sizes"].items()])


def library_data(fams):
    """A library file's content for the families `fams` ({id: family}, or a list of them)."""
    fams = list(fams.values()) if isinstance(fams, dict) else list(fams)
    return {"version": 1, "families": [family_data(f) for f in fams]}


def _rows(data):
    out = ["{", f' "version": {json.dumps(data["version"])},', ' "families": [']
    for i, fam in enumerate(data["families"]):
        head = {k: v for k, v in fam.items() if k != "sizes"}
        out.append("  " + json.dumps(head, ensure_ascii=False)[:-1] + ', "sizes": [')
        out += ["   " + json.dumps(row, ensure_ascii=False) + ("," if j < len(fam["sizes"]) - 1 else "")
                for j, row in enumerate(fam["sizes"])]
        out.append("  ]}" + ("," if i < len(data["families"]) - 1 else ""))
    return "\n".join(out + [" ]", "}"]) + "\n"


def save_file(path, fams):
    """Write the families `fams` as a library file (a size to a line, so it reads and compares well). They are
    checked first: LibraryError if they wouldn't be read back."""
    data = library_data(fams)
    read_library(data)
    folder = os.path.dirname(os.path.abspath(path))
    try:
        os.makedirs(folder, exist_ok=True)
        tmp = path + ".part"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(_rows(data))
        os.replace(tmp, path)                           # (the file is never left half written)
    except OSError as e:
        raise LibraryError(f"{os.path.basename(path)} can't be written: {e}") from None


def save_user(fams):
    """Make `fams` your own library. With no families the file is taken away: the built-in library alone."""
    global _user
    path = user_path()
    if fams:
        save_file(path, fams)
    else:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
        except OSError as e:
            raise LibraryError(f"{os.path.basename(path)} can't be removed: {e}") from None
    _user = (None, {}, "")                              # (read it again, even if written within the clock's tick)


def sizes_csv(fam) -> str:
    """A family's size table as CSV: the headings (name and the dimensions), then a row for each size."""
    if fam["shape"] == CONTOUR:
        raise LibraryError("Sketched profiles are outlines, not a table of sizes")
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["name"] + list(fam["dims"]))
    for name, values in fam["sizes"].items():
        w.writerow([name] + ["%g" % values[k] for k in fam["dims"]])
    return out.getvalue()


def read_sizes_csv(text, shape):
    """(dims, sizes) as a library file has them, from a size table in CSV for a family of the shape `shape`.
    The first row names the columns: the size's name first, then the shape's dimensions in any order. Columns may
    be separated by commas, semicolons or tabs; with semicolons or tabs a decimal comma is read too (as
    spreadsheets write it in many languages). A dimension that sizes may leave out is left out of the family when
    its column is empty."""
    lines = [ln for ln in text.lstrip("\ufeff").splitlines() if ln.strip(" ;,\t")]
    if not lines:
        raise LibraryError("The file has no size table")
    sep = max(";\t,", key=lines[0].count)
    table = [[c.strip() for c in row] for row in csv.reader(lines, delimiter=sep)]
    cols = [c.lower() for c in table[0][1:]]
    while cols and not cols[-1]:
        cols.pop()
    return read_size_table(shape, cols, table[1:], comma=sep != ",", join=sep)


def read_size_table(shape, cols, rows, comma=False, join=", "):
    """(dims, sizes) as a library file has them, from a size table as text: `cols` names the dimension in each
    column after the name's, `rows` are [name, cell, …]. comma: a decimal comma is read too. A dimension that
    sizes may leave out is left out of the family when its column is empty."""
    if shape == CONTOUR:
        raise LibraryError("Sketched profiles are outlines, not a table of sizes")
    sh = SHAPES[shape]
    cols = list(cols)
    known = sh["dims"] + sh["optional"]
    wrong = [c for c in cols if c not in known] or [c for c in cols if cols.count(c) > 1]
    missing = [d for d in sh["dims"] if d not in cols]
    if wrong or missing:
        raise LibraryError(f"The first row must name the columns: name, {', '.join(sh['dims'])}"
                           + (f" and, if wanted, {', '.join(sh['optional'])}" if sh["optional"] else "")
                           + (f" (it has {wrong[0]!r})" if wrong else f" (it has no {missing[0]})"))
    sizes = []
    for row in rows:
        row = [str(c).strip() for c in row] + [""] * (len(cols) + 1 - len(row))
        if not row[0]:
            raise LibraryError(f"A size needs a name: {join.join(row)}" if any(row) else "A size needs a name")
        if any(row[len(cols) + 1:]):
            raise LibraryError(f"A row is the size's name and {len(cols)} numbers: {join.join(row)}")
        values = []
        for c, cell in zip(cols, row[1:]):
            cell = cell.replace(",", ".") if comma else cell
            try:
                values.append(_number(float(cell)) if cell else None)
            except (ValueError, OverflowError):
                raise LibraryError(f"{row[0]}: {c} must be a number, not {cell!r}") from None
        sizes.append([row[0]] + values)
    keep = [i for i, c in enumerate(cols) if c in sh["dims"] or any(s[i + 1] is not None for s in sizes)]
    for s in sizes:
        gap = [cols[i] for i in keep if s[i + 1] is None]
        if gap:
            raise LibraryError(f"{s[0]}: {gap[0]} is missing" + ("" if gap[0] in sh["dims"] else
                                                                  " (give it for every size, or for none)"))
    return [cols[i] for i in keep], [[s[0]] + [s[i + 1] for i in keep] for s in sizes]


_builtin = None
_user = (None, {}, "")              # (what was read: (path, time changed, size); its families; what is wrong with it)


def builtin():
    """The library FreeShape comes with."""
    global _builtin
    if _builtin is None:
        _builtin = load_file(BUILTIN)
    return _builtin


def user_path() -> str:
    """Where your own library is: $FREESHAPE_PROFILES, or profiles.json in FreeShape's data folder."""
    env = os.environ.get("FREESHAPE_PROFILES")
    if env:
        return env
    base = None
    try:
        from PySide6.QtCore import QStandardPaths
        g = QStandardPaths.writableLocation(QStandardPaths.GenericDataLocation)
        base = os.path.join(g, "FreeShape") if g else None
    except Exception:
        pass
    return os.path.normpath(os.path.join(base or os.path.expanduser("~/.freeshape"), "profiles.json"))


def _read_user():
    """Your own library's families, read again if the file has changed. A file that can't be used gives none, and
    user_error() says why."""
    global _user
    path = user_path()
    try:
        st = os.stat(path)
        stamp = (path, st.st_mtime_ns, st.st_size)
    except OSError:
        stamp = (path, None, None)
    if stamp != _user[0]:
        fams, error = {}, ""
        if stamp[1] is not None:
            try:
                fams = load_file(path)
            except LibraryError as e:
                error = str(e)
        _user = (stamp, fams, error)
    return _user[1]


def user():
    """{family id: family}: the families of your own library."""
    return _read_user()


def user_error() -> str:
    """What is wrong with your own library's file ("" if nothing: it is used, or there isn't one)."""
    _read_user()
    return _user[2]


def families():
    """{family id: family}: every family the Frame tool offers, in the order it lists them. The built-in ones, each
    replaced by yours of the same id if there is one, then the rest of yours."""
    own = _read_user()
    if not own:
        return builtin()
    out = {fid: own.get(fid, fam) for fid, fam in builtin().items()}
    out.update({fid: fam for fid, fam in own.items() if fid not in out})
    return out


def entry(family, size):
    """One size of a family, with all that is needed to build and name it:
    {family, label, name, short, shape, standard, dims: {dimension: mm}}; None if the library hasn't got it.
    (A Frame keeps a copy of its entry, so a document doesn't change when the library does.)"""
    fam = families().get(family)
    if fam is None or size not in fam["sizes"]:
        return None
    return dict(family=fam["id"], label=fam["label"], name=size, short=fam["short"], shape=fam["shape"],
                standard=fam["standard"], dims=dict(fam["sizes"][size]))


def custom_keys(family):
    """The Frame settings ("c_w", …) that give a family's custom size its dimensions."""
    fam = families().get(family)
    return tuple(SHAPES[fam["shape"]]["custom"].values()) if fam else ()


def custom_entry(family, values):
    """An entry for a family's "Custom…" size, from the Frame settings in `values` ({"c_w": mm, …})."""
    fam = families().get(family)
    if fam is None or not SHAPES[fam["shape"]]["custom"]:
        return None
    shape = SHAPES[fam["shape"]]
    dims = {dim: float(values[key]) for dim, key in shape["custom"].items()}
    return dict(family=fam["id"], label=fam["label"], name=shape["text"](dims), short=fam["short"],
                shape=fam["shape"], standard="", dims=dims)


def add_sketched(label, name, faces, standard=""):
    """Put a drawn section in your library, as the size `name` of the sketched family called `label` (made if you
    haven't one of that name; a size of that name there is replaced). Returns (family id, whether a size was
    replaced)."""
    label, name = str(label).strip(), str(name).strip()
    if user_error():
        raise LibraryError(f"Your profile library can't be used: {user_error()}")
    if not label or not name or name == "custom":
        raise LibraryError("The profile needs a family and a name" if not (label and name) else
                           "The size name 'custom' can't be used")
    own = dict(user())
    fam = next((f for f in own.values() if f["shape"] == CONTOUR and f["label"].lower() == label.lower()), None)
    if fam is None:
        base = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_") or "sketched"
        fid = next(c for c in [base] + [f"{base}_{i}" for i in range(2, 1000)] if c not in families())
        fam = dict(id=fid, label=label, short=label, shape=CONTOUR, standard=str(standard or ""), default=name,
                   dims=("faces",), sizes={})
    replaced = name in fam["sizes"]
    own[fam["id"]] = dict(fam, sizes={**fam["sizes"], name: {"faces": read_contour(faces)}})
    save_user(own)
    return fam["id"], replaced
