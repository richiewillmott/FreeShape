"""The profile library: the sections the Frame tool offers, as data rather than code.

A library is a list of families. A family is one drawing with a table of sizes, and is of one of two kinds
(its "shape"):

"sketch": a parametric sketch — a sketch as a document keeps one, whose dimensions are expressions of the family's
variables (#a, #t, …). `dims` names the variables and each row of `sizes` gives a size its name and their values:

    {"id": "shs", "label": "Square tube (SHS)", "short": "SHS", "shape": "sketch", "standard": "EN 10219",
     "default": "40x40x3", "dims": ["a", "t", "r"], "sizes": [["40x40x3", 40, 3, 6], ...],
     "sketch": {...}, "regions": [[curve ids], ...]}

`regions` says which of the sketch's regions are the section: each by the curves its outside runs along. A sketch
family may also have `limits` (pairs of an expression that must come out more than 0 and what to say if it
doesn't: every size is checked against them when the library is read, and so is a custom size), `custom` (variable
→ the Frame dialog's custom box that gives it, "c_w" …, or the number it has in a custom size) with `custom_name`
(how a custom size is written: "{a}x{a}x{t}"), and `labels` (variable → what it is). Every built-in family is a
sketch family (tools/make_profile_sketches.py draws them); one saved from a sketch that uses variables is another.

"contour": sections that were drawn without variables, kept as outlines. Each size is its name and its outline,
[name, faces]: a face is its loops, the outer one first and then the holes; a loop is its start point [x, y]
followed by lines [x, y] and arcs [x on the arc, y on the arc, x, y], each from where the last one ended, closing
back on the start.

Lengths are in mm. The built-in library is assets/profiles.json. Your own library is a file of the same form,
profiles.json in FreeShape's data folder (user_path()): a family in it with the id of a built-in one takes its
place, sizes and all; any other is added after the built-in ones. The file is read again whenever it has changed.

save_user() writes your library, save_file() any library file; a sketch family's size table also goes to and from
CSV (sizes_csv(), read_sizes_csv()): a row of headings — name, then the variables — and a row for each size."""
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


SKETCH = "sketch"
CONTOUR = "contour"
SHAPE_LABELS = {SKETCH: "Parametric sketch", CONTOUR: "Sketched outlines"}
BOXES = ("c_w", "c_h", "c_t", "c_tf", "c_lip", "c_r")    # the Frame dialog's custom boxes
NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*$")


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
                        and all(_is_number(v) for v in item)):
                    raise LibraryError("a loop is its start point [x, y], then lines [x, y] and arcs "
                                       "[x on the arc, y on the arc, x, y]")
            loops.append([[float(v) for v in item] for item in loop])
        out.append(loops)
    return out


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def limit_problem(limits, values) -> str:
    """What the values of a size ({variable: number}) break of a family's limits: the limit's message; "" if they
    keep them all."""
    from .expr import parse_number
    for expr, message in limits:
        got = parse_number(expr, variables=values)
        if got is None:
            return f"the limit '{expr}' can't be worked out"
        if not got > 0:
            return message
    return ""


def limit_text(limit) -> str:
    """A limit as it is typed: "#t < #w/2 : what to say" (an expression alone must be more than 0)."""
    return f"{limit[0]} > 0 : {limit[1]}"


def read_limit(text, dims):
    """A limit ([expression that must be more than 0, message]) from its typed form: two expressions of the
    variables `dims` with < or > between them, then, if wanted, a colon and what to say when it doesn't hold."""
    from .expr import parse_number, var_names
    rule, _colon, message = (part.strip() for part in text.partition(":"))
    marks = [c for c in rule if c in "<>"]
    if len(marks) != 1 or "=" in rule:
        raise LibraryError(f"A limit is two expressions with < or > between them: {rule}")
    left, right = (side.strip() for side in rule.split(marks[0]))
    small, big = (left, right) if marks[0] == "<" else (right, left)
    expr = big if small == "0" else f"({big}) - ({small})"
    unknown = [n for n in var_names(expr) if n not in dims]
    if unknown or not left or not right or parse_number(expr, variables={d: 1.0 for d in dims}) is None:
        raise LibraryError(f"The limit uses #{unknown[0]}, which isn't a variable of the sketch: {rule}" if unknown
                           else f"The limit can't be read: {rule}")
    return [expr, message or f"The sizes must keep {rule}"]


def _read_sketch(fid, raw):
    """What a sketch family has besides its table, checked: {sketch, regions, limits, custom, custom_name, labels}."""
    dims = raw.get("dims") or []
    sketch, regions = raw.get("sketch"), raw.get("regions")
    if not isinstance(sketch, dict) or not isinstance(sketch.get("entities"), dict):
        raise LibraryError(f"{fid}: a parametric family needs its sketch")
    if not isinstance(regions, list) or not regions or not all(
            isinstance(r, list) and r and all(isinstance(c, str) for c in r) for r in regions):
        raise LibraryError(f"{fid}: regions must say which of the sketch's regions are the section")
    limits = raw.get("limits") or []
    if not isinstance(limits, list) or not all(isinstance(x, list) and len(x) == 2
                                                and all(isinstance(t, str) for t in x) for x in limits):
        raise LibraryError(f"{fid}: a limit is an expression and what to say when it isn't more than 0")
    from .expr import var_names
    stray = [n for expr, _message in limits for n in var_names(expr) if n not in dims]
    if stray:
        raise LibraryError(f"{fid}: a limit uses #{stray[0]}, which isn't one of the family's variables")
    custom = raw.get("custom") or {}
    if not isinstance(custom, dict) or (custom and set(custom) != set(dims)) \
            or not all(v in BOXES or _is_number(v) for v in custom.values()):
        raise LibraryError(f"{fid}: custom must give every variable one of {', '.join(BOXES)}, or a number")
    labels = raw.get("labels") or {}
    if not isinstance(labels, dict):
        raise LibraryError(f"{fid}: labels must be an object")
    return dict(sketch=sketch, regions=regions, limits=[list(x) for x in limits], custom=dict(custom),
                custom_name=str(raw.get("custom_name") or ""),
                labels={k: str(v) for k, v in labels.items() if k in dims})


def read_family(raw):
    """A family as the rest of FreeShape uses it, from its form in a library file:
    {id, label, short, shape, standard, default, dims: (names), sizes: {name: {name: value}}}, and for a sketch
    family {sketch, regions, limits, custom, custom_name, labels} too."""
    if not isinstance(raw, dict):
        raise LibraryError("A family must be an object")
    fid = raw.get("id")
    if not isinstance(fid, str) or not fid:
        raise LibraryError("A family needs an id")
    shape = raw.get("shape")
    if shape not in SHAPE_LABELS:
        raise LibraryError(f"{fid}: unknown shape {shape!r}")
    dims = ["faces"] if shape == CONTOUR else raw.get("dims") or []
    if not isinstance(dims, list) or len(set(dims)) != len(dims) \
            or not all(isinstance(d, str) and NAME_RE.match(d) for d in dims):
        raise LibraryError(f"{fid}: dims must be the names of the sketch's variables")
    extra = _read_sketch(fid, raw) if shape == SKETCH else {}
    sizes = {}
    for row in raw.get("sizes") or []:
        if not isinstance(row, list) or len(row) != len(dims) + 1 or not isinstance(row[0], str) or not row[0]:
            raise LibraryError(f"{fid}: a size is its name and {len(dims)} numbers ({', '.join(dims)}): {row!r}"
                               if shape == SKETCH else f"{fid}: a size is its name and its outline")
        try:
            if shape == CONTOUR:
                values = {"faces": read_contour(row[1])}
            else:
                values = {k: float(v) for k, v in zip(dims, row[1:])}
                if not all(_is_number(v) for v in row[1:]):
                    raise ValueError
        except LibraryError as e:
            raise LibraryError(f"{fid} {row[0]}: {e}") from None
        except (TypeError, ValueError):
            raise LibraryError(f"{fid} {row[0]}: its sizes must be numbers") from None
        if row[0] in sizes or row[0] == "custom":
            raise LibraryError(f"{fid}: the size name {row[0]!r} can't be used"
                               + (" twice" if row[0] in sizes else ""))
        broken = limit_problem(extra["limits"], values) if shape == SKETCH else ""
        if broken:
            raise LibraryError(f"{fid} {row[0]}: {broken}")
        sizes[row[0]] = values
    if not sizes:
        raise LibraryError(f"{fid}: a family needs at least one size")
    default = raw.get("default")
    return dict(id=fid, label=str(raw.get("label") or fid), short=str(raw.get("short") or fid),
                shape=shape, standard=str(raw.get("standard") or ""),
                default=default if default in sizes else next(iter(sizes)), dims=tuple(dims), sizes=sizes, **extra)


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


EXTRAS = ("sketch", "regions", "limits", "custom", "custom_name", "labels")      # what a sketch family has besides


def family_data(fam):
    """A family in its form in a library file (what read_family() reads)."""
    out = dict(id=fam["id"], label=fam["label"], short=fam["short"], shape=fam["shape"], standard=fam["standard"],
               default=fam["default"])
    if fam["shape"] == SKETCH:
        out["dims"] = list(fam["dims"])
    out["sizes"] = [[name] + [_number(values[k]) for k in fam["dims"]] for name, values in fam["sizes"].items()]
    for key in EXTRAS if fam["shape"] == SKETCH else ():
        if fam.get(key):
            out[key] = fam[key]
    return out


def library_data(fams):
    """A library file's content for the families `fams` ({id: family}, or a list of them)."""
    fams = list(fams.values()) if isinstance(fams, dict) else list(fams)
    return {"version": 1, "families": [family_data(f) for f in fams]}


def library_text(data):
    """A library file's content as it is written: a size to a line and a family's sketch on one of its own, so
    the tables read and compare well."""
    out = ["{", f' "version": {json.dumps(data["version"])},', ' "families": [']
    for i, fam in enumerate(data["families"]):
        head = {k: v for k, v in fam.items() if k not in ("sizes",) + EXTRAS}
        out.append("  " + json.dumps(head, ensure_ascii=False)[:-1] + ', "sizes": [')
        out += ["   " + json.dumps(row, ensure_ascii=False) + ("," if j < len(fam["sizes"]) - 1 else "")
                for j, row in enumerate(fam["sizes"])]
        tail = ["   " + json.dumps(k) + ": " + json.dumps(fam[k], ensure_ascii=False) for k in EXTRAS if k in fam]
        out.append("  ]" + (",\n" + ",\n".join(tail) + "\n  }" if tail else "}")
                   + ("," if i < len(data["families"]) - 1 else ""))
    return "\n".join(out + [" ]", "}"]) + "\n"


def save_file(path, fams):
    """Write the families `fams` as a library file. They are checked first: LibraryError if they wouldn't be read
    back."""
    data = library_data(fams)
    read_library(data)
    folder = os.path.dirname(os.path.abspath(path))
    try:
        os.makedirs(folder, exist_ok=True)
        tmp = path + ".part"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(library_text(data))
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


NO_TABLE = "Sketched outlines aren't a table of sizes"


def sizes_csv(fam) -> str:
    """A sketch family's size table as CSV: the headings (name and the variables), then a row for each size."""
    if fam["shape"] == CONTOUR:
        raise LibraryError(NO_TABLE)
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(["name"] + list(fam["dims"]))
    for name, values in fam["sizes"].items():
        w.writerow([name] + ["%g" % values[k] for k in fam["dims"]])
    return out.getvalue()


def read_sizes_csv(text, dims):
    """The sizes of a sketch family whose variables are `dims`, as a library file has them ([name, value, …] in the
    order of `dims`), from a size table in CSV. The first row names the columns: the size's name first, then the
    variables in any order. Columns may be separated by commas, semicolons or tabs; with semicolons or tabs a
    decimal comma is read too (as spreadsheets write it in many languages)."""
    lines = [ln for ln in text.lstrip("\ufeff").splitlines() if ln.strip(" ;,\t")]
    if not lines:
        raise LibraryError("The file has no size table")
    sep = max(";\t,", key=lines[0].count)
    table = [[c.strip() for c in row] for row in csv.reader(lines, delimiter=sep)]
    cols = table[0][1:]
    while cols and not cols[-1]:
        cols.pop()
    lower = {d.lower(): d for d in dims}
    cols = [lower.get(c.lower(), c) for c in cols]          # (a spreadsheet may have changed the capitals)
    wrong = [c for c in cols if c not in dims] or [c for c in cols if cols.count(c) > 1]
    missing = [d for d in dims if d not in cols]
    if wrong or missing:
        raise LibraryError(f"The first row must name the columns: {', '.join(['name'] + list(dims))}"
                           + (f" (it has {wrong[0]!r})" if wrong else f" (it has no {missing[0]})"))
    sizes = read_size_table(cols, table[1:], comma=sep != ",", join=sep)
    return [[s[0]] + [s[1 + cols.index(d)] for d in dims] for s in sizes]


def read_size_table(cols, rows, comma=False, join=", "):
    """Sizes as a library file has them ([name, value, …]) from a size table as text: `cols` names the variable in
    each column after the name's, `rows` are [name, cell, …]. comma: a decimal comma is read too."""
    cols, sizes = list(cols), []
    for row in rows:
        row = [str(c).strip() for c in row] + [""] * (len(cols) + 1 - len(row))
        if not row[0]:
            raise LibraryError(f"A size needs a name: {join.join(row)}" if any(row) else "A size needs a name")
        if any(row[len(cols) + 1:]):
            raise LibraryError(f"A row is the size's name and {len(cols)} numbers: {join.join(row)}")
        values = []
        for c, cell in zip(cols, row[1:]):
            if not cell:
                raise LibraryError(f"{row[0]}: {c} is missing")
            try:
                value = float(cell.replace(",", ".") if comma else cell)
                if not math.isfinite(value):
                    raise ValueError
            except ValueError:
                raise LibraryError(f"{row[0]}: {c} must be a number, not {cell!r}") from None
            values.append(_number(value))
        sizes.append([row[0]] + values)
    return sizes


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
    """One size of a family, with all that is needed to build and name it: {family, label, name, short, shape,
    standard, dims: {name: value}} and, for a sketch family, {sketch, regions, limits}; None if the library hasn't
    got it. (A Frame keeps a copy of its entry, so a document doesn't change when the library does.)"""
    fam = families().get(family)
    if fam is None or size not in fam["sizes"]:
        return None
    return family_entry(fam, size)


def family_entry(fam, size):
    """The entry of one size of the family `fam` (as entry() gives the library's)."""
    return _entry(fam, size, fam["sizes"][size], fam["standard"])


def _entry(fam, name, dims, standard):
    out = dict(family=fam["id"], label=fam["label"], name=name, short=fam["short"], shape=fam["shape"],
               standard=standard, dims=dict(dims))
    if fam["shape"] == SKETCH:
        out.update(sketch=fam["sketch"], regions=fam["regions"], limits=fam["limits"])
    return out


FALLBACK = {"c_lip": 15.0}                                # (boxes a frame made before they were there hasn't got)


def custom_keys(family):
    """The Frame settings ("c_w", …) that give a family's custom size its values; none if it hasn't one."""
    fam = families().get(family)
    return tuple(v for v in (fam.get("custom") or {}).values() if isinstance(v, str)) if fam else ()


def custom_entry(family, values):
    """An entry for a family's "Custom…" size, from the Frame settings in `values` ({"c_w": mm, …}); None if the
    family has no custom size."""
    fam = families().get(family)
    if fam is None or not fam.get("custom"):
        return None
    dims = {d: float(values.get(v, FALLBACK.get(v, 0.0)) if isinstance(v, str) else v)
            for d, v in fam["custom"].items()}
    try:
        name = fam["custom_name"].format(**{d: _g(v) for d, v in dims.items()}) or "custom"
    except (KeyError, IndexError, ValueError):
        name = "custom"
    return _entry(fam, name, dims, "")


def _own_family(shape, label, name):
    """(your library's families, the one of this kind called `label` or None, the id for a new one), checked for
    saving the size `name` to it."""
    if user_error():
        raise LibraryError(f"Your profile library can't be used: {user_error()}")
    if not label or not name or name == "custom":
        raise LibraryError("The profile needs a family and a name" if not (label and name) else
                           "The size name 'custom' can't be used")
    own = dict(user())
    fam = next((f for f in own.values() if f["shape"] == shape and f["label"].lower() == label.lower()), None)
    base = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_") or "sketched"
    fid = next(c for c in [base] + [f"{base}_{i}" for i in range(2, 1000)] if c not in families())
    return own, fam, fid


def add_sketched(label, name, faces, standard=""):
    """Put a drawn section in your library, as the size `name` of the family of outlines called `label` (made if
    you haven't one of that name; a size of that name there is replaced). Returns (family id, whether a size was
    replaced)."""
    label, name = str(label).strip(), str(name).strip()
    own, fam, fid = _own_family(CONTOUR, label, name)
    if fam is None:
        fam = dict(id=fid, label=label, short=label, shape=CONTOUR, standard=str(standard or ""), default=name,
                   dims=("faces",), sizes={})
    replaced = name in fam["sizes"]
    own[fam["id"]] = dict(fam, sizes={**fam["sizes"], name: {"faces": read_contour(faces)}})
    save_user(own)
    return fam["id"], replaced


def add_parametric(label, name, sketch, regions, values, standard=""):
    """Put a parametric sketch in your library as the family called `label`, with the size `name`: `values` are the
    sketch's variables as they are now ({name: value}) — the family's columns. If you have a parametric family of
    that name its sketch is replaced by this one and its sizes are kept: each keeps its values for the variables
    the new sketch still has and takes these values for the rest; so are its limits, those the new sketch's
    variables still serve. Returns (family id, whether there was one)."""
    from .expr import var_names
    label, name = str(label).strip(), str(name).strip()
    own, fam, fid = _own_family(SKETCH, label, name)
    dims = tuple(values)
    sizes = {n: {d: old.get(d, values[d]) for d in dims} for n, old in (fam["sizes"] if fam else {}).items()}
    sizes[name] = {d: float(values[d]) for d in dims}
    new = dict(id=fam["id"] if fam else fid, label=fam["label"] if fam else label,
               short=fam["short"] if fam else label, shape=SKETCH,
               standard=fam["standard"] if fam else str(standard or ""), default=fam["default"] if fam else name,
               dims=dims, sizes=sizes, sketch=sketch, regions=regions, custom={}, custom_name="", labels={},
               limits=[lim for lim in (fam["limits"] if fam else []) if set(var_names(lim[0])) <= set(dims)])
    own[new["id"]] = read_family(family_data(new))
    save_user(own)
    return new["id"], fam is not None
