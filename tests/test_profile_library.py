"""The profile library: the Frame tool's sections as data (assets/profiles.json) — parametric sketches with a
table of sizes, and outlines saved from sketches."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402

from freeshape import profile_library as PL  # noqa: E402


def like(fid, **over):
    """A family in its file form: the built-in family `fid` (its sketch and all), with what `over` changes."""
    return dict(PL.family_data(PL.builtin()[fid]), **over)


def test_the_built_in_library_lists_the_standard_families_in_order():
    fams = PL.families()
    assert list(fams) == ["shs", "rhs", "chs", "angle", "angle_unequal", "t_section", "upn", "upe", "uap", "ipn",
                          "ipe", "ipea", "ipeo", "heaa", "hea", "heb", "hem", "cold_u", "cold_c", "cold_z",
                          "cold_omega", "flat", "square", "round"]
    shs = fams["shs"]
    assert shs["label"] == "Square tube (SHS)" and shs["short"] == "SHS" and shs["standard"] == "EN 10219"
    assert shs["shape"] == "sketch" and shs["default"] == "40x40x3"
    assert shs["dims"] == ("a", "t", "r") and shs["sizes"]["40x40x3"] == {"a": 40.0, "t": 3.0, "r": 6.0}
    assert shs["sizes"]["100x100x8"]["r"] == 20.0                                    # (EN 10219: 2.5 t over 6)
    for fam in fams.values():
        # every one is a sketch whose dimensions follow the family's variables, with a word for each column
        assert fam["shape"] == "sketch" and fam["default"] in fam["sizes"]
        used = {n for c in fam["sketch"]["constraints"] for n in PL_vars(c.get("expr") or "")}
        assert used == set(fam["dims"]) == set(fam["labels"]) == set(fam["custom"]), fam["id"]
        assert fam["regions"] and fam["limits"] and fam["custom_name"]


def PL_vars(expr):
    from freeshape.expr import var_names
    return var_names(expr)


def test_the_built_in_sketches_are_the_ones_the_script_draws():
    sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
    import make_profile_sketches as M
    for fam in PL.builtin().values():
        got = M.drawn(fam["id"], list(fam["dims"]), fam["sizes"][fam["default"]])
        assert got["regions"] == fam["regions"] and got["limits"] == fam["limits"] and got["custom"] == fam["custom"]
        assert [c.get("expr") for c in got["sketch"]["constraints"]] \
            == [c.get("expr") for c in fam["sketch"]["constraints"]]


def test_an_entry_has_what_it_takes_to_build_and_name_a_size():
    e = PL.entry("ipe", "200")
    fam = PL.builtin()["ipe"]
    assert e == dict(family="ipe", label="I-beam (IPE)", name="200", short="IPE", shape="sketch",
                     standard="EN 10365", dims=dict(h=200.0, b=100.0, tw=5.6, tf=8.5, r=12.0),
                     sketch=fam["sketch"], regions=fam["regions"], limits=fam["limits"])
    assert json.dumps(e)                                        # (a document keeps it)
    e["dims"]["h"] = 1.0                                        # (a copy: the library isn't changed through it)
    assert PL.entry("ipe", "200")["dims"]["h"] == 200.0
    assert PL.entry("ipe", "999") is None and PL.entry("nothing", "200") is None


def test_a_custom_size_takes_its_dimensions_from_the_frame_settings():
    values = dict(c_w=50.0, c_h=30.0, c_t=4.0, c_tf=6.0, c_r=2.0)
    assert PL.custom_keys("shs") == ("c_w", "c_t", "c_r") and PL.custom_keys("round") == ("c_w",)
    e = PL.custom_entry("shs", values)
    assert e["name"] == "50x50x4" and e["dims"] == dict(a=50.0, t=4.0, r=2.0) and e["standard"] == ""
    e = PL.custom_entry("ipe", values)                         # (width is the flange, height the depth)
    assert e["name"] == "30x50x4x6" and e["dims"] == dict(h=30.0, b=50.0, tw=4.0, tf=6.0, r=2.0)
    e = PL.custom_entry("upn", values)                         # (what has no box has a number of its own)
    assert e["dims"] == dict(h=30.0, b=50.0, tw=4.0, tf=6.0, r=2.0, r2=0.0, slope=0.0) and e["sketch"]
    assert PL.custom_keys("upn") == ("c_h", "c_w", "c_t", "c_tf", "c_r")
    e = PL.custom_entry("cold_c", dict(values, c_lip=12.0))    # (a lip has a box of its own; a frame from before
    assert e["name"] == "30x50x12x4" and e["dims"] == dict(h=30.0, b=50.0, c=12.0, t=4.0, r=2.0)   # it has 15 mm)
    assert PL.custom_entry("cold_c", dict(values, c_h=40.0))["dims"]["c"] == 15.0


def _family(**over):
    fam = dict(like("flat"), id="t", label="Tee", short="", standard="", sizes=[["10x2", 10, 2]])
    fam.update(over)
    return {k: v for k, v in fam.items() if v is not None}


def test_a_family_reads_from_its_file_form():
    fam = PL.read_family(_family(default="nope"))
    assert fam["short"] == "t" and fam["standard"] == "" and fam["default"] == "10x2"
    assert fam["dims"] == ("w", "h") and fam["sizes"] == {"10x2": {"w": 10.0, "h": 2.0}}
    assert fam["sketch"] == PL.builtin()["flat"]["sketch"] and fam["custom"] == dict(w="c_w", h="c_h")
    # a sketch and its regions are all a family must have besides its table; without limits, sizes are any numbers
    bare = PL.read_family(_family(limits=None, custom=None, custom_name=None, labels=None,
                                  sizes=[["odd", -3, 0]]))
    assert (bare["limits"], bare["custom"], bare["custom_name"], bare["labels"]) == ([], {}, "", {})
    assert bare["sizes"]["odd"] == {"w": -3.0, "h": 0.0}
    assert PL.read_family(PL.family_data(bare)) == bare


@pytest.mark.parametrize("change, says", [
    (dict(shape="star"), "unknown shape"),
    (dict(shape="flat_bar"), "unknown shape 'flat_bar'"),
    (dict(dims=["w", "w"]), "dims must be the names of the sketch's variables"),
    (dict(dims=["w", "2h"]), "dims must be the names"),
    (dict(sketch=None), "a parametric family needs its sketch"),
    (dict(regions=[]), "regions must say which"),
    (dict(regions=[[1, 2]]), "regions must say which"),
    (dict(limits=[["#w"]]), "a limit is an expression and what to say"),
    (dict(limits=[["#w - #d", "too narrow"]]), "a limit uses #d, which isn't one of the family's variables"),
    (dict(sizes=[["10x2", 10, 0]]), "t 10x2: The profile's sizes must be more than 0"),
    (dict(limits=[["#w - 3*#h", "Too thick for its width"]], sizes=[["a", 10, 2], ["b", 10, 4]]),
     "t b: Too thick for its width"),
    (dict(limits=[["sqrt(0 - #w)", "never"]]), "t 10x2: the limit 'sqrt(0 - #w)' can't be worked out"),
    (dict(custom=dict(w="c_w")), "custom must give every variable"),
    (dict(custom=dict(w="c_w", h="height")),
     "custom must give every variable one of c_w, c_h, c_t, c_tf, c_lip, c_r"),
    (dict(sizes=[["10x2", 10]]), "its name and 2 numbers (w, h)"),
    (dict(sizes=[["10x2", 10, "two"]]), "must be numbers"),
    (dict(sizes=[["10x2", 10, float("inf")]]), "must be numbers"),
    (dict(sizes=[["a", 1, 1], ["a", 2, 2]]), "twice"),
    (dict(sizes=[["custom", 1, 1]]), "can't be used"),
    (dict(sizes=[]), "at least one size"),
    (dict(id=""), "needs an id"),
])
def test_a_family_that_cant_be_used_says_why(change, says):
    with pytest.raises(PL.LibraryError) as e:
        PL.read_family(_family(**change))
    assert says in str(e.value)


def test_a_library_file_that_cant_be_used_says_why(tmp_path):
    with pytest.raises(PL.LibraryError, match="families"):
        PL.read_library({"families": {}})
    with pytest.raises(PL.LibraryError, match="used twice"):
        PL.read_library({"families": [_family(), _family()]})
    path = tmp_path / "profiles.json"
    path.write_text("{ not json", encoding="utf-8")
    with pytest.raises(PL.LibraryError, match="profiles.json can't be read"):
        PL.load_file(str(path))
    path.write_text(json.dumps({"version": 1, "families": [_family()]}), encoding="utf-8")
    assert list(PL.load_file(str(path))) == ["t"]


# ------------------------------------------------------------------------------------------ your own library

@pytest.fixture()
def own(tmp_path, monkeypatch):
    """write(families) puts them in your own library's file (None: takes the file away)."""
    path = tmp_path / "profiles.json"
    monkeypatch.setenv("FREESHAPE_PROFILES", str(path))

    def write(families, raw=None):
        if families is None and raw is None:
            path.unlink()
        else:
            path.write_text(raw if raw is not None else json.dumps({"version": 1, "families": families}),
                            encoding="utf-8")
    return write


TEE = like("flat", id="tee", label="Tee bar", short="T", standard="EN 10055", default="30x4",
           sizes=[["30x4", 30, 4], ["40x5", 40, 5]])
SHS = like("shs", label="Box section", short="BOX", standard="ASTM A500", default="2x2",
           sizes=[["2x2", 50.8, 3.2, 6.4]])


def test_with_no_file_of_your_own_the_library_is_the_built_in_one(own):
    assert PL.user_path().endswith("profiles.json")
    assert PL.user() == {} and PL.user_error() == "" and PL.families() is PL.builtin()


def test_your_families_are_added_after_the_built_in_ones(own):
    own([TEE])
    fams = PL.families()
    assert list(fams)[-2:] == ["round", "tee"] and len(fams) == len(PL.builtin()) + 1
    assert PL.entry("tee", "40x5") == dict(PL.entry("flat", "40x5"), family="tee", label="Tee bar", short="T",
                                           standard="EN 10055")
    assert PL.entry("shs", "40x40x3")["standard"] == "EN 10219"        # the built-in ones are as they were


def test_a_family_of_yours_takes_the_place_of_the_built_in_one_with_its_id(own):
    own([TEE, SHS])
    fams = PL.families()
    assert list(fams)[0] == "shs" and list(fams)[-1] == "tee"          # (it keeps the built-in one's place)
    assert fams["shs"]["label"] == "Box section" and list(fams["shs"]["sizes"]) == ["2x2"]
    assert PL.entry("shs", "40x40x3") is None and PL.entry("shs", "2x2")["dims"]["r"] == 6.4
    assert "40x40x3" in PL.builtin()["shs"]["sizes"]                   # (the built-in library itself is untouched)


def test_the_file_is_read_again_when_it_changes(own):
    own([TEE])
    assert "tee" in PL.families()
    own([dict(TEE, id="tee2", sizes=[["50x6", 50, 6], ["60x8", 60, 8], ["80x10", 80, 10]])])
    assert "tee" not in PL.families() and list(PL.families()["tee2"]["sizes"]) == ["50x6", "60x8", "80x10"]
    own(None)
    assert PL.families() is PL.builtin()


def test_a_file_of_yours_that_cant_be_used_is_left_out_and_says_why(own):
    own(None, raw="{ not json")
    assert PL.families() is PL.builtin() and "profiles.json can't be read" in PL.user_error()
    own([dict(TEE, shape="star")])
    assert PL.families() is PL.builtin() and "tee: unknown shape 'star'" in PL.user_error()
    own([TEE])
    assert "tee" in PL.families() and PL.user_error() == ""


# -------------------------------------------------------------------------------------- writing, and CSV

def test_a_library_is_written_as_it_is_read(tmp_path):
    path = str(tmp_path / "out" / "library.json")
    PL.save_file(path, PL.builtin())
    assert PL.load_file(path) == PL.builtin()
    assert json.load(open(path, encoding="utf-8")) == json.load(open(PL.BUILTIN, encoding="utf-8"))
    text = open(path, encoding="utf-8").read()
    assert open(PL.BUILTIN, encoding="utf-8").read() == text                    # (the file itself is written so)
    assert '\n   ["40x40x3", 40, 3, 6],\n' in text and not os.path.exists(path + ".part")  # a size to a line
    assert '\n  ],\n   "sketch": {"points": ' in text                                  # … and the sketch to one
    PL.save_file(path, [PL.builtin()["ipe"]])                                   # (a list of families will do)
    assert list(PL.load_file(path)) == ["ipe"]


def test_a_library_that_wouldnt_be_read_back_isnt_written(tmp_path):
    path = str(tmp_path / "library.json")
    bad = dict(PL.read_family(TEE), sizes={})
    with pytest.raises(PL.LibraryError, match="tee: a family needs at least one size"):
        PL.save_file(path, [bad])
    assert not os.path.exists(path)
    open(path, "w").close()                                                     # a file where a folder is wanted
    with pytest.raises(PL.LibraryError, match="y.json can't be written"):
        PL.save_file(str(tmp_path / "library.json" / "y.json"), [])


def test_saving_your_library_and_taking_it_away(own):
    PL.save_user([PL.read_family(TEE)])
    assert list(PL.user()) == ["tee"] and PL.entry("tee", "30x4")["dims"] == dict(w=30.0, h=4.0)
    PL.save_user([PL.read_family(dict(TEE, sizes=[["30x4", 30, 5]]))])          # (straight after: still read again)
    assert PL.entry("tee", "30x4")["dims"]["h"] == 5.0
    PL.save_user({})
    assert not os.path.exists(PL.user_path()) and PL.families() is PL.builtin()
    PL.save_user({})                                                            # (nothing to take away: no harm)


def test_a_size_table_goes_to_csv_and_back():
    for fam in PL.builtin().values():
        sizes = PL.read_sizes_csv(PL.sizes_csv(fam), fam["dims"])
        assert PL.read_family(dict(PL.family_data(fam), sizes=sizes)) == fam
    assert PL.sizes_csv(PL.read_family(TEE)) == "name,w,h\n30x4,30,4\n40x5,40,5\n"
    assert PL.sizes_csv(PL.builtin()["chs"]).splitlines()[1] == "21.3x2.6,21.3,2.6"


def test_csv_as_spreadsheets_write_it():
    # semicolons and decimal commas, a byte order mark, columns in another order, an empty line, capitals
    text = "\ufeffName;T;A\r\n50,8x3,2;3,2;50,8\r\n\r\n60x4;4;60\r\n;;\r\n"
    assert PL.read_sizes_csv(text, ("a", "t")) == [["50,8x3,2", 50.8, 3.2], ["60x4", 60, 4]]
    assert PL.read_sizes_csv("size\ta\tt\n40x2\t40\t2,5\n", ("a", "t")) == [["40x2", 40, 2.5]]
    assert PL.read_sizes_csv("name,tW,H\n1,2,-3\n", ("H", "tW")) == [["1", -3, 2]]    # (the variables' own capitals)
    assert PL.read_sizes_csv("name,d\n", ("d",)) == []                              # (no sizes yet)


@pytest.mark.parametrize("text, dims, message", [
    ("", "wh", "The file has no size table"),
    ("name,w\n30x4,30\n", "wh", r"must name the columns: name, w, h \(it has no h\)"),
    ("name,w,h,x\n", "wh", r"\(it has 'x'\)"),
    ("name,w,h,w\n", "wh", r"\(it has 'w'\)"),
    ("name,w,h\n30x4,30,four\n", "wh", "30x4: h must be a number, not 'four'"),
    ("name,w,h\n30x4,30,nan\n", "wh", "30x4: h must be a number, not 'nan'"),
    ("name,w,h\n30x4,30,\n", "wh", "30x4: h is missing$"),
    ("name,w,h\n,30,4\n", "wh", "A size needs a name: ,30,4"),
    ("name,w,h\n30x4,30,4,5\n", "wh", "A row is the size's name and 2 numbers"),
])
def test_csv_that_cant_be_used_says_why(text, dims, message):
    with pytest.raises(PL.LibraryError, match=message):
        PL.read_sizes_csv(text, tuple(dims))


# ---------------------------------------------------------------------------------------- sketched profiles

PLATE = [[[[0, 0], [30, 0], [30, 10], [0, 10]],                       # a 30 x 10 plate …
          [[18, 5], [15, 8, 12, 5], [15, 2, 18, 5]]]]                 # … with a round hole (two arcs)
RAIL = dict(id="rail", label="Rails", short="RAIL", shape="contour", sizes=[["30x10", PLATE]])


def test_a_sketched_family_keeps_outlines_rather_than_dimensions(own, tmp_path):
    fam = PL.read_family(RAIL)
    assert fam["dims"] == ("faces",) and fam["default"] == "30x10"
    assert fam["sizes"]["30x10"]["faces"][0][1][1] == [15.0, 8.0, 12.0, 5.0]
    own([RAIL])
    e = PL.entry("rail", "30x10")
    assert e["shape"] == "contour" and e["dims"] == fam["sizes"]["30x10"] and json.dumps(e)   # (a document keeps it)
    assert PL.custom_keys("rail") == () and PL.custom_entry("rail", {}) is None
    path = str(tmp_path / "out.json")
    PL.save_file(path, PL.user())
    assert PL.load_file(path) == PL.user()
    assert '["30x10", [[[[0, 0], [30, 0], [30, 10], [0, 10]], [[18, 5], [15, 8, 12, 5], ' in open(path).read()
    with pytest.raises(PL.LibraryError, match="Sketched outlines aren't a table of sizes"):
        PL.sizes_csv(fam)


@pytest.mark.parametrize("faces, message", [
    ([], "rail 30x10: an outline is a list of faces"),
    ([[]], "rail 30x10: a face is a list of loops"),
    ([[[[0, 0]]]], "rail 30x10: a loop is its start point and at least one line or arc"),
    ([[[[0, 0, 1, 1], [5, 5]]]], r"rail 30x10: a loop is its start point \[x, y\], then lines"),
    ([[[[0, 0], [5, "five"]]]], "then lines"),
    ([[[[0, 0], [5, 5, 5]]]], "then lines"),
    ([[[[0, 0], [5, float("nan")]]]], "then lines"),
])
def test_an_outline_that_isnt_one_says_why(faces, message):
    with pytest.raises(PL.LibraryError, match=message):
        PL.read_family(dict(RAIL, sizes=[["30x10", faces]]))


def test_adding_a_sketched_section_to_your_library(own):
    assert PL.add_sketched("Rails", "30x10", PLATE, standard="Works standard 7") == ("rails", False)
    fam = PL.user()["rails"]
    assert (fam["label"], fam["short"], fam["standard"], fam["default"]) == ("Rails", "Rails", "Works standard 7",
                                                                             "30x10")
    assert PL.add_sketched(" rails ", "40x10", [[[[0, 0], [40, 0], [40, 10], [0, 10]]]]) == ("rails", False)
    assert PL.add_sketched("Rails", "30x10", [[[[0, 0], [30, 0], [30, 12], [0, 12]]]]) == ("rails", True)
    assert list(PL.user()["rails"]["sizes"]) == ["30x10", "40x10"]
    assert PL.entry("rails", "30x10")["dims"]["faces"][0][0][2] == [30.0, 12.0]
    assert PL.add_sketched("Flat bar", "x", PLATE)[0] == "flat_bar"       # (its own family: not the built-in's id …
    assert PL.add_sketched("SHS", "x", PLATE)[0] == "shs_2" and "shs" not in PL.user()     # … nor in its place)
    assert PL.add_sketched("Çerçeve — özel", "x", PLATE)[0] == "er_eve_zel"
    for label, size, message in (("", "x", "needs a family and a name"), ("Rails", " ", "needs a family and a name"),
                                 ("Rails", "custom", "'custom' can't be used"), ("Rails", "y", "an outline is")):
        with pytest.raises(PL.LibraryError, match=message):
            PL.add_sketched(label, size, PLATE if size != "y" else [])
    own(None, raw="{ not json")
    with pytest.raises(PL.LibraryError, match="Your profile library can't be used"):
        PL.add_sketched("Rails", "30x10", PLATE)


# -------------------------------------------------------------------------------------- parametric sketches

def test_adding_a_parametric_sketch_to_your_library(own):
    flat = PL.builtin()["flat"]
    sketch, regions = flat["sketch"], flat["regions"]
    assert PL.add_parametric("Bars", "30x4", sketch, regions, dict(w=30, h=4), "Works 7") == ("bars", False)
    fam = PL.user()["bars"]
    assert (fam["shape"], fam["dims"], fam["standard"], fam["default"]) == ("sketch", ("w", "h"), "Works 7", "30x4")
    assert fam["sizes"] == {"30x4": dict(w=30.0, h=4.0)} and fam["custom"] == {} and fam["limits"] == []
    assert PL.entry("bars", "30x4")["sketch"] == sketch and PL.custom_entry("bars", {}) is None
    # more sizes for it (as the Profile library window gives it), then the sketch saved again: with a variable more
    # and one fewer. The sizes stay, with what the sketch has now for the variable they hadn't
    PL.save_user({"bars": dict(fam, sizes={**fam["sizes"], "50x6": dict(w=50.0, h=6.0)})})
    assert PL.add_parametric(" bars ", "60x8", sketch, regions, dict(w=60, r=2)) == ("bars", True)
    fam = PL.user()["bars"]
    assert fam["dims"] == ("w", "r") and fam["default"] == "30x4" and fam["standard"] == "Works 7"
    assert fam["sizes"] == {"30x4": dict(w=30.0, r=2.0), "50x6": dict(w=50.0, r=2.0), "60x8": dict(w=60.0, r=2.0)}
    assert PL.add_parametric("Flat bar", "x", sketch, regions, dict(w=1, h=1))[0] == "flat_bar"   # (not the built-in)
    assert PL.add_sketched("Bars", "x", PLATE)[0] == "bars_2"       # (outlines of that name: a family of their own)
    for label, size, message in (("", "x", "needs a family and a name"), ("Bars", "custom", "'custom' can't be")):
        with pytest.raises(PL.LibraryError, match=message):
            PL.add_parametric(label, size, sketch, regions, dict(w=1, h=1))
    # limits given to the family stay when its sketch is saved again, while the sketch has their variables
    fam = PL.user()["bars"]
    PL.save_user({"bars": dict(fam, limits=[["#w - 20", "too narrow"], ["#r", "no radius"]])})
    with pytest.raises(PL.LibraryError, match="bars thin: too narrow"):
        PL.add_parametric("Bars", "thin", sketch, regions, dict(w=10, r=2))
    PL.add_parametric("Bars", "70", sketch, regions, dict(w=70, h=9))
    assert PL.user()["bars"]["limits"] == [["#w - 20", "too narrow"]]
    with pytest.raises(PL.LibraryError, match="regions must say which"):
        PL.add_parametric("Bars", "x", sketch, [], dict(w=1, h=1))


def test_limits_as_they_are_typed():
    dims = ("w", "t")
    assert PL.read_limit("#t < #w/2 : The wall is too thick", dims) == ["(#w/2) - (#t)", "The wall is too thick"]
    assert PL.read_limit(" #w > 2*#t ", dims) == ["(#w) - (2*#t)", "The sizes must keep #w > 2*#t"]
    assert PL.read_limit("#t > 0", dims) == ["#t", "The sizes must keep #t > 0"]
    assert PL.read_limit("0 < #w - abs(#t) : No: wider than that", dims) == ["#w - abs(#t)", "No: wider than that"]
    for fam in PL.builtin().values():                               # what is shown reads back as it was
        assert [PL.read_limit(PL.limit_text(lim), fam["dims"]) for lim in fam["limits"]] == fam["limits"]
    for text, message in (("#t", "two expressions with < or > between them: #t"), ("#t <= #w", "< or > between"),
                          ("1 < #t < #w", "< or > between"), ("#t < #h", "uses #h, which isn't a variable"),
                          ("#t < ", "can't be read: #t <"), ("#t < 2 *", "can't be read")):
        with pytest.raises(PL.LibraryError, match=message):
            PL.read_limit(text, dims)
    assert PL.limit_problem([["#w - 2*#t", "thick"], ["#t", "thin"]], dict(w=10, t=2)) == ""
    assert PL.limit_problem([["#w - 2*#t", "thick"], ["#t", "thin"]], dict(w=10, t=5)) == "thick"
    assert PL.limit_problem([["#w - 2*#t", "thick"], ["#t", "thin"]], dict(w=10, t=0)) == "thin"
