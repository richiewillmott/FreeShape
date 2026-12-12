"""The sketches of the built-in profile library (freeshape/assets/profiles.json).

Every built-in family is a parametric sketch: its dimensions are expressions of the family's variables (#a, #t, …)
and each size is a row of values for them. This script draws those sketches and writes them into the library file,
with what else belongs to the shape: which region is the section, the limits its sizes must keep, the Frame
dialog's custom boxes and the names of the columns. The size tables in the file are left as they are.

    python tools/make_profile_sketches.py            (from the repository folder)

The sketches are drawn so that they solve at once for any size: every point is put where it belongs by two
dimensions from a fixed point far off to the lower left (so a coordinate never changes sign on the way), and
rounded corners are arcs between such points, which come down to nothing when the radius is 0.
"""
import json
import math
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from freeshape import profile_library as PL          # noqa: E402
from freeshape.expr import parse_number              # noqa: E402
from freeshape.sketch import Sketch                  # noqa: E402

FAR = 10000                                          # mm: the fixed point is at (-FAR, -FAR)


def mx(a, b):
    """max(a, b) and min(a, b) as expressions (a comma in an expression is a decimal comma)."""
    return f"(({a})+({b})+abs(({a})-({b})))/2"


def mn(a, b):
    return f"(({a})+({b})-abs(({a})-({b})))/2"


class Drawing:
    """A sketch being drawn at the sizes `at` ({variable: value})."""

    def __init__(self, at):
        self.s, self.at, self.points, self.curves = Sketch(), at, {}, []
        self.far = self.s.add_point(-FAR, -FAR)
        self.s.add_constraint("fix", self.far, value=[-FAR, -FAR])

    def value(self, expr):
        v = parse_number(expr, variables=self.at)
        assert v is not None, expr
        return v

    def point(self, ex, ey):
        """The point at (ex, ey), two expressions."""
        if (ex, ey) not in self.points:
            p = self.s.add_point(self.value(ex), self.value(ey))
            for kind, expr in (("hdistance", ex), ("vdistance", ey)):
                c = self.s.add_constraint(kind, self.far, p, value=FAR + self.value(expr))
                c["expr"] = f"{FAR} + ({expr})"
            self.points[(ex, ey)] = p
        return self.points[(ex, ey)]

    def xy(self, key):
        return self.value(key[0]), self.value(key[1])

    def line(self, a, b):
        if a != b:
            self.curves.append(self.s.add_line(self.point(*a), self.point(*b)))

    def arc(self, centre, a, b):
        """The arc about `centre` between a and b, the short way round."""
        (cx, cy), (ax, ay), (bx, by) = self.xy(centre), self.xy(a), self.xy(b)
        if (ax - cx) * (by - cy) - (ay - cy) * (bx - cx) < 0:
            a, b = b, a                                  # (a sketch arc runs anticlockwise from its first point)
        self.curves.append(self.s.add_arc(self.point(*centre), self.point(*a), self.point(*b)))

    def outline(self, corners, radii=None):
        """A closed outline of horizontal and vertical lines through `corners` ((ex, ey) pairs), each corner
        rounded with its radius in `radii` (an expression, or None). Returns the ids of its curves."""
        first, n = len(self.curves), len(corners)
        radii = radii or [None] * n
        ends = []                                        # per corner: (where its line in arrives, … leaves)
        for i, (ex, ey) in enumerate(corners):
            r = radii[i]
            if r is None:
                ends.append(((ex, ey), (ex, ey)))
                continue
            x, y = self.xy((ex, ey))
            cuts = []
            for j in (i - 1, (i + 1) % n):               # towards the corner before, and the one after
                qx, qy = self.xy(corners[j])
                if abs(qx - x) > abs(qy - y):
                    cuts.append((f"({ex}) {'+' if qx > x else '-'} ({r})", ey))
                else:
                    cuts.append((ex, f"({ey}) {'+' if qy > y else '-'} ({r})"))
            (a, b) = cuts
            centre = (a[0] if a[0] != ex else b[0], a[1] if a[1] != ey else b[1])
            self.arc(centre, a, b)
            ends.append((a, b))
        for i in range(n):
            self.line(ends[i][1], ends[(i + 1) % n][0])
        return self.curves[first:]

    def circle(self, radius):
        """A circle about the origin, as two half circles between points (so its size is just where they are)."""
        first = len(self.curves)
        right, left = (radius, "0"), (f"0 - ({radius})", "0")
        for a, b in ((right, left), (left, right)):
            self.curves.append(self.s.add_arc("origin", self.point(*a), self.point(*b)))
        return self.curves[first:]


def rect(w, h):
    return [(f"0 - ({w})/2", f"0 - ({h})/2"), (f"({w})/2", f"0 - ({h})/2"), (f"({w})/2", f"({h})/2"),
            (f"0 - ({w})/2", f"({h})/2")]


def shifted(points, dx, dy):
    return [(f"({x}) - ({dx})", f"({y}) - ({dy})") for x, y in points]


POSITIVE = "The profile's sizes must be more than 0"


def tube(d, w, h):
    # the outside radius is no more than (just under) half the tube; the inside one follows the wall
    ro = mn(mx("0", "#r"), f"0.499*{mn(w, h)}")
    ri = mx("0", f"({ro}) - #t")
    outer = d.outline(rect(w, h), [ro] * 4)
    d.outline(rect(f"({w}) - 2*#t", f"({h}) - 2*#t"), [ri] * 4)
    thin = "The wall thickness must be less than half the tube's size"
    return outer, [("#t", thin), (f"{mn(w, h)} - 2*#t", thin)]


def square_tube(d):
    return tube(d, "#a", "#a")


def rect_tube(d):
    return tube(d, "#w", "#h")


def round_tube(d):
    outer = d.circle("#d/2")
    d.circle("#d/2 - #t")
    thin = "The wall thickness must be less than half the diameter"
    return outer, [("#t", thin), ("#d - 2*#t", thin)]


def angle(d):
    # legs along +X (a) and +Y (b), root radius r, toe radius half of it; the middle of its box at the origin
    pts = [("0", "0"), ("#a", "0"), ("#a", "#t"), ("#t", "#t"), ("#t", "#b"), ("0", "#b")]
    r = mx("0", "#r")
    toe = mn(f"({r})/2", "0.499*#t")                      # (a toe's rounding stays on the leg's end)
    outer = d.outline(shifted(pts, "#a/2", "#b/2"), [None, None, toe, r, toe, None])
    thick = "The angle's thickness must be less than its legs"
    return outer, [("#t", thick), (f"{mn('#a', '#b')} - #t", thick)]


def i_beam(d):
    x, y, w = "#b/2", "#h/2", "#tw/2"
    pts = [(f"0 - {x}", f"0 - {y}"), (x, f"0 - {y}"), (x, f"#tf - {y}"), (w, f"#tf - {y}"), (w, f"{y} - #tf"),
           (x, f"{y} - #tf"), (x, y), (f"0 - {x}", y), (f"0 - {x}", f"{y} - #tf"), (f"0 - {w}", f"{y} - #tf"),
           (f"0 - {w}", f"#tf - {y}"), (f"0 - {x}", f"#tf - {y}")]
    r = mx("0", "#r")
    outer = d.outline(pts, [None, None, None, r, r, None, None, None, None, r, r, None])
    fit = "The beam's thicknesses don't fit its size"
    return outer, [("#tw", fit), ("#tf", fit), ("#b - #tw", fit), ("#h - 2*#tf", fit)]


def channel(d):
    """U profile, opening towards +X. With slope > 0 the inner faces of the flanges are tapered (UPN: 8 %) and tf is
    the thickness at b / 2. r: root radius, r2: toe radius."""
    k = "sqrt(1 + #slope*#slope)"
    c, s = f"1/{k}", f"#slope/{k}"                        # the taper's direction: its cosine and sine
    toe, root = "#tf - #slope*#b/2", "#tf + #slope*(#b/2 - #tw)"
    # how far each rounding reaches along its two faces (the toe's stays on the flange's end), and the toe's
    # radius as that leaves it
    d1 = f"{mx('0', '#r')}*({c})/(1 + {s})"
    d2 = mn(f"{mx('0', '#r2')}*({c})/(1 + {s})", f"0.499*({toe})")
    r2 = f"({d2})*(1 + {s})/({c})"

    def at(x, y, top=False):                              # (the middle of its box at the origin; top: mirrored)
        return f"({x}) - #b/2", (f"#h/2 - ({y})" if top else f"({y}) - #h/2")

    first = len(d.curves)
    ends = {}
    for top in (False, True):
        a2, b2 = at("#b", f"({toe}) - ({d2})", top), at(f"#b - ({c})*({d2})", f"({toe}) + ({s})*({d2})", top)
        a3, b3 = at(f"#tw + ({c})*({d1})", f"({root}) - ({s})*({d1})", top), at("#tw", f"({root}) + ({d1})", top)
        d.arc(at(f"#b - {r2}", f"({toe}) - ({d2})", top), a2, b2)
        d.arc(at(f"#tw + {mx('0', '#r')}", f"({root}) + ({d1})", top), a3, b3)
        d.line(at("0", "0", top), at("#b", "0", top))
        d.line(at("#b", "0", top), a2)
        d.line(b2, a3)
        ends[top] = b3
    d.line(ends[False], ends[True])
    d.line(at("0", "0"), at("0", "0", True))
    fit = "The channel's thicknesses don't fit its size"
    return d.curves[first:], [("#tw", fit), (toe, fit), ("#b - #tw", fit), (f"#h - 2*({root})", fit)]


def taper_beam(d):
    """I profile whose flanges' inner faces are tapered (IPN: 14 %); tf is the thickness a quarter of the width in
    from the flange's edge. r: root radius, r2: toe radius."""
    k = "sqrt(1 + #slope*#slope)"
    c, s = f"1/{k}", f"#slope/{k}"                        # the taper's direction: its cosine and sine
    toe, root = "#tf - #slope*#b/4", "#tf + #slope*(#b/4 - #tw/2)"
    d1 = f"{mx('0', '#r')}*({c})/(1 + {s})"               # (as in the channel: how far each rounding reaches)
    d2 = mn(f"{mx('0', '#r2')}*({c})/(1 + {s})", f"0.499*({toe})")
    r2 = f"({d2})*(1 + {s})/({c})"

    def at(x, y, left, top):                              # (x from the web's middle, y from the flange's outer face)
        return (f"0 - ({x})" if left else x), (f"#h/2 - ({y})" if top else f"({y}) - #h/2")

    first = len(d.curves)
    for left in (False, True):
        ends = {}
        for top in (False, True):
            a2 = at("#b/2", f"({toe}) - ({d2})", left, top)
            b2 = at(f"#b/2 - ({c})*({d2})", f"({toe}) + ({s})*({d2})", left, top)
            a3 = at(f"#tw/2 + ({c})*({d1})", f"({root}) - ({s})*({d1})", left, top)
            b3 = at("#tw/2", f"({root}) + ({d1})", left, top)
            d.arc(at(f"#b/2 - {r2}", f"({toe}) - ({d2})", left, top), a2, b2)
            d.arc(at(f"#tw/2 + {mx('0', '#r')}", f"({root}) + ({d1})", left, top), a3, b3)
            d.line(at("#b/2", "0", left, top), a2)
            d.line(b2, a3)
            ends[top] = b3
        d.line(ends[False], ends[True])
    for top in (False, True):
        d.line(at("#b/2", "0", True, top), at("#b/2", "0", False, top))
    fit = "The beam's thicknesses don't fit its size"
    return d.curves[first:], [("#tw", fit), (toe, fit), ("#b - #tw", fit), (f"#h - 2*({root})", fit)]


TEE_TAPER = 0.02                                          # (EN 10055: flange and web both taper 2 %)


def num(v):
    """A number as the expressions take it (no exponent, a negative one in brackets)."""
    text = f"{abs(v):.12f}".rstrip("0").rstrip(".") or "0"
    return f"(0 - {text})" if v < 0 else text


def tee(d):
    """T profile, the flange on top. Flange and web taper 2 % a face: tf is the flange's thickness a quarter of the
    width in from its edge, tw the web's at half the height. r: root radius, r2: the flange's toes, r3: the web's."""
    k = TEE_TAPER
    n = math.hypot(1, k)
    # where the flange's inner face and the web's face would meet (x from the web's middle, y from the flange's
    # outer face), the flange's edge and the web's end
    px = f"(#tw/2 + {num(k / 2)}*#h - {num(k)}*#tf - {num(k * k / 4)}*#b)/{num(1 - k * k)}"
    py = f"#tf + {num(k / 4)}*#b - {num(k)}*({px})"
    edge, end = f"#tf - {num(k / 4)}*#b", f"#tw/2 - {num(k / 2)}*#h"

    def rounding(corner, u, v, radius, room=None):
        """The rounding of `corner` between the unit directions u and v leaving it: centre, and where it ends."""
        half = math.acos(u[0] * v[0] + u[1] * v[1]) / 2
        reach = f"{mx('0', radius)}*{num(1 / math.tan(half))}"              # along each face
        if room:
            reach = mn(reach, f"0.499*({room})")                           # (a toe's rounding stays on its end)
        b = math.hypot(u[0] + v[0], u[1] + v[1])
        mid = ((u[0] + v[0]) / b / math.cos(half), (u[1] + v[1]) / b / math.cos(half))
        to = lambda w: (f"({corner[0]}) + {num(w[0])}*({reach})", f"({corner[1]}) + {num(w[1])}*({reach})")
        return to(mid), to(u), to(v)

    first = len(d.curves)
    ends = []
    for left in (False, True):
        at = lambda q: ((f"0 - ({q[0]})" if left else q[0]), f"#h/2 - ({q[1]})")
        toe = rounding(("#b/2", edge), (0, -1), (-1 / n, k / n), "#r2", edge)
        root = rounding((px, py), (1 / n, -k / n), (-k / n, 1 / n), "#r")
        foot = rounding((end, "#h"), (k / n, -1 / n), (-1, 0), "#r3", end)
        for c, a, b in (toe, root, foot):
            d.arc(at(c), at(a), at(b))
        d.line(at(("#b/2", "0")), at(toe[1]))
        d.line(at(toe[2]), at(root[1]))
        d.line(at(root[2]), at(foot[1]))
        ends.append(at(foot[2]))
    d.line(ends[0], ends[1])
    d.line(("0 - #b/2", "#h/2"), ("#b/2", "#h/2"))
    fit = "The profile's thicknesses don't fit its size"
    return d.curves[first:], [(end, fit), (edge, fit), (f"#b/2 - ({px})", fit), (f"#h - ({py})", fit)]


def bent(d, corners, turns, dx, dy, limits):
    """A cold-formed section: an outline of one thickness, bent with the inside radius r. `turns`: per corner "in"
    (the inside of a bend), "out" (its outside) or None (an edge of the strip)."""
    r = mx("0", "#r")
    radii = [{"in": r, "out": f"({r}) + #t", None: None}[t] for t in turns]
    fit = "The section's bends and thickness don't fit its size"
    return d.outline(shifted(corners, dx, dy), radii), [("#t", fit)] + [(e, fit) for e in limits(r)]


def cold_channel(d):
    """U, opening towards +X."""
    pts = [("0", "0"), ("#b", "0"), ("#b", "#t"), ("#t", "#t"), ("#t", "#h - #t"), ("#b", "#h - #t"), ("#b", "#h"),
           ("0", "#h")]
    turns = ["out", None, None, "in", "in", None, None, "out"]
    return bent(d, pts, turns, "#b/2", "#h/2", lambda r: [f"#b - #t - ({r})", f"#h - 2*#t - 2*({r})"])


def lipped_channel(d):
    """C, opening towards +X: a U whose flanges end in lips (c, measured over the outside) turned in."""
    pts = [("0", "0"), ("#b", "0"), ("#b", "#c"), ("#b - #t", "#c"), ("#b - #t", "#t"), ("#t", "#t"),
           ("#t", "#h - #t"), ("#b - #t", "#h - #t"), ("#b - #t", "#h - #c"), ("#b", "#h - #c"), ("#b", "#h"),
           ("0", "#h")]
    turns = ["out", "out", None, None, "in", "in", "in", "in", None, None, "out", "out"]
    return bent(d, pts, turns, "#b/2", "#h/2",
                lambda r: [f"#b - 2*#t - 2*({r})", f"#h - 2*#t - 2*({r})", f"#c - #t - ({r})", "#h - 2*#c"])


def lipped_zed(d):
    """Z: the bottom flange towards +X, the top one towards -X, both ending in lips (c) turned in."""
    pts = [("0", "0"), ("#b", "0"), ("#b", "#c"), ("#b - #t", "#c"), ("#b - #t", "#t"), ("#t", "#t"), ("#t", "#h"),
           ("#t - #b", "#h"), ("#t - #b", "#h - #c"), ("2*#t - #b", "#h - #c"), ("2*#t - #b", "#h - #t"),
           ("0", "#h - #t")]
    turns = ["out", "out", None, None, "in", "in", "out", "out", None, None, "in", "in"]
    return bent(d, pts, turns, "#t/2", "#h/2",
                lambda r: [f"#b - 2*#t - 2*({r})", f"#h - 2*#t - 2*({r})", f"#c - #t - ({r})"])


def omega(d):
    """Hat section, open at the bottom: a crown (b over the outside), two webs and a brim (f) out from each."""
    x, y = "#b/2", "#b/2 + #f"
    pts = [(f"0 - ({y})", "0"), (f"#t - {x}", "0"), (f"#t - {x}", "#h - #t"), (f"{x} - #t", "#h - #t"),
           (f"{x} - #t", "0"), (y, "0"), (y, "#t"), (x, "#t"), (x, "#h"), (f"0 - {x}", "#h"), (f"0 - {x}", "#t"),
           (f"0 - ({y})", "#t")]
    turns = [None, "out", "in", "in", "out", None, None, "in", "out", "out", "in", None]
    return bent(d, pts, turns, "0", "#h/2",
                lambda r: [f"#b - 2*#t - 2*({r})", f"#h - 2*#t - 2*({r})", f"#f - ({r})"])


def flat_bar(d):
    return d.outline(rect("#w", "#h")), [("#w", POSITIVE), ("#h", POSITIVE)]


def square_bar(d):
    return d.outline(rect("#a", "#a")), [("#a", POSITIVE)]


def round_bar(d):
    return d.circle("#d/2"), [("#d", POSITIVE)]


# family id → (what draws it, the Frame dialog's custom boxes (or the value a custom size has), how a custom size is
# written, what each column is)
SHAPES = {
    "shs": (square_tube, dict(a="c_w", t="c_t", r="c_r"), "{a}x{a}x{t}",
            dict(a="side", t="wall thickness", r="outside corner radius")),
    "rhs": (rect_tube, dict(w="c_w", h="c_h", t="c_t", r="c_r"), "{w}x{h}x{t}",
            dict(w="width", h="height", t="wall thickness", r="outside corner radius")),
    "chs": (round_tube, dict(d="c_w", t="c_t"), "{d}x{t}", dict(d="outside diameter", t="wall thickness")),
    "angle": (angle, dict(a="c_w", b="c_h", t="c_t", r="c_r"), "{a}x{b}x{t}",
              dict(a="leg along X", b="leg along Y", t="thickness", r="root radius (the toes: half of it)")),
    "upn": (channel, dict(h="c_h", b="c_w", tw="c_t", tf="c_tf", r="c_r", r2=0, slope=0), "{h}x{b}x{tw}x{tf}",
            dict(h="height", b="flange width", tw="web thickness", tf="flange thickness (at half its width)",
                 r="root radius", r2="toe radius", slope="taper of the flanges' inner faces (UPN: 0.08)")),
    "flat": (flat_bar, dict(w="c_w", h="c_h"), "{w}x{h}", dict(w="width", h="thickness")),
    "square": (square_bar, dict(a="c_w"), "{a}", dict(a="side")),
    "round": (round_bar, dict(d="c_w"), "{d}", dict(d="diameter")),
}
COLD = dict(h="height", b="width (over the outside)", t="thickness", r="inside bend radius")
SHAPES.update(
    cold_u=(cold_channel, dict(h="c_h", b="c_w", t="c_t", r="c_r"), "{h}x{b}x{t}", COLD),
    cold_c=(lipped_channel, dict(h="c_h", b="c_w", c="c_lip", t="c_t", r="c_r"), "{h}x{b}x{c}x{t}",
            dict(COLD, c="lip length (over the outside)")),
    cold_z=(lipped_zed, dict(h="c_h", b="c_w", c="c_lip", t="c_t", r="c_r"), "{h}x{b}x{c}x{t}",
            dict(COLD, b="flange width (over the outside)", c="lip length (over the outside)")),
    cold_omega=(omega, dict(h="c_h", b="c_w", f="c_lip", t="c_t", r="c_r"), "{b}x{h}x{f}x{t}",
                dict(COLD, b="crown width (over the outside)", f="brim width (from the web's outside)")),
)
SHAPES["angle_unequal"] = SHAPES["angle"]
SHAPES["ipn"] = (taper_beam, dict(h="c_h", b="c_w", tw="c_t", tf="c_tf", r="c_r", r2=0, slope=0), "{h}x{b}x{tw}x{tf}",
                 dict(h="height", b="flange width", tw="web thickness",
                      tf="flange thickness (a quarter of its width from the edge)", r="root radius",
                      r2="toe radius", slope="taper of the flanges' inner faces (IPN: 0.14)"))
SHAPES["t_section"] = (tee, dict(h="c_h", b="c_w", tw="c_t", tf="c_tf", r="c_r", r2=0, r3=0),
                       "{h}x{b}x{tw}x{tf}",
                       dict(h="height", b="flange width", tw="web thickness (at half the height)",
                            tf="flange thickness (a quarter of its width from the edge)", r="root radius",
                            r2="toe radius of the flange", r3="toe radius of the web"))
SHAPES["upe"] = SHAPES["upn"]
SHAPES["uap"] = SHAPES["upn"]
for _fid in ("ipe", "hea", "heb", "hem", "ipea", "ipeo", "heaa"):
    SHAPES[_fid] = (i_beam, dict(h="c_h", b="c_w", tw="c_t", tf="c_tf", r="c_r"), "{h}x{b}x{tw}x{tf}",
                    dict(h="height", b="flange width", tw="web thickness", tf="flange thickness", r="root radius"))


def drawn(fid, dims, at):
    """What the family `fid` gets from here, drawn at the sizes `at`: sketch, regions, limits, custom, labels."""
    draw, custom, name, labels = SHAPES[fid]
    assert set(custom) == set(dims) == set(labels), (fid, dims)
    d = Drawing(at)
    outer, limits = draw(d)
    assert d.s.solve(), fid
    return dict(sketch=d.s.to_dict(), regions=[sorted(outer)], limits=[list(pair) for pair in limits],
                custom=custom, custom_name=name, labels=labels)


def tube_radius(t):
    """Outer corner radius of EN 10219 cold-formed hollow sections (nominal value)."""
    return 2.0 * t if t <= 6 else (2.5 * t if t <= 10 else 3.0 * t)


def main(path=PL.BUILTIN):
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    for fam in data["families"]:
        if fam["id"] in ("shs", "rhs") and "r" not in fam["dims"]:       # (the radius was worked out in code once)
            t = fam["dims"].index("t") + 1
            fam["dims"].append("r")
            for row in fam["sizes"]:
                row.append(PL._number(tube_radius(row[t])))
        fam["sizes"] = [[r[0]] + [PL._number(v) for v in r[1:]] for r in fam["sizes"]]
        row = next(r for r in fam["sizes"] if r[0] == fam.get("default", fam["sizes"][0][0]))
        fam.update(shape=PL.SKETCH, **drawn(fam["id"], fam["dims"], dict(zip(fam["dims"], row[1:]))))
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(PL.library_text(data))
    print(f"{path}: {len(data['families'])} families, {sum(len(f['sizes']) for f in data['families'])} sizes")


if __name__ == "__main__":
    main(*sys.argv[1:])
