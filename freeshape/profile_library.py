"""The profile library: the standard sections the Frame tool offers (square, rectangular and round tube, angle,
channel, I and H beams, flat, square and round bar), as data rather than code.

A library is a list of families; a family is one shape with a table of sizes:

    {"id": "shs", "label": "Square tube (SHS)", "short": "SHS", "shape": "square_tube", "standard": "EN 10219",
     "default": "40x40x3", "dims": ["a", "t"], "sizes": [["40x40x3", 40, 3], ...]}

`shape` names one of SHAPES, which says what dimensions the shape has; `dims` gives the order of the numbers in each
row of `sizes`, after the size's name. Dimensions are in mm.

The built-in library is assets/profiles.json. Your own library is a file of the same form, profiles.json in
FreeShape's data folder (user_path()): a family in it with the id of a built-in one takes its place, sizes and all;
any other is added after the built-in ones. The file is read again whenever it has changed."""
from __future__ import annotations

import json
import os

BUILTIN = os.path.join(os.path.dirname(__file__), "assets", "profiles.json")


def _g(x):
    return "%g" % x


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
}


class LibraryError(ValueError):
    """A library file that can't be used; the message says what is wrong with it."""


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
            values = {k: float(v) for k, v in zip(dims, row[1:])}
        except (TypeError, ValueError):
            raise LibraryError(f"{fid} {row[0]}: its dimensions must be numbers") from None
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
    if fam is None:
        return None
    shape = SHAPES[fam["shape"]]
    dims = {dim: float(values[key]) for dim, key in shape["custom"].items()}
    return dict(family=fam["id"], label=fam["label"], name=shape["text"](dims), short=fam["short"],
                shape=fam["shape"], standard="", dims=dims)
