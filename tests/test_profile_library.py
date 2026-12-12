"""The profile library: the Frame tool's standard sections as data (assets/profiles.json)."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402

from freeshape import profile_library as PL  # noqa: E402


def test_the_built_in_library_lists_the_standard_families_in_order():
    fams = PL.families()
    assert list(fams) == ["shs", "rhs", "chs", "angle", "upn", "ipe", "hea", "heb", "flat", "square", "round"]
    shs = fams["shs"]
    assert shs["label"] == "Square tube (SHS)" and shs["short"] == "SHS" and shs["standard"] == "EN 10219"
    assert shs["shape"] == "square_tube" and shs["default"] == "40x40x3"
    assert shs["sizes"]["40x40x3"] == {"a": 40.0, "t": 3.0}
    for fam in fams.values():
        shape = PL.SHAPES[fam["shape"]]
        assert fam["default"] in fam["sizes"] and set(shape["dims"]) <= set(fam["dims"])


def test_an_entry_has_what_it_takes_to_build_and_name_a_size():
    e = PL.entry("ipe", "200")
    assert e == dict(family="ipe", label="I-beam (IPE)", name="200", short="IPE", shape="i_beam",
                     standard="EN 10365", dims=dict(h=200.0, b=100.0, tw=5.6, tf=8.5, r=12.0))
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


def _family(**over):
    fam = dict(id="t", label="Tee", shape="flat_bar", dims=["w", "h"], sizes=[["10x2", 10, 2]])
    fam.update(over)
    return fam


def test_a_family_reads_from_its_file_form():
    fam = PL.read_family(_family(default="nope"))
    assert fam["short"] == "t" and fam["standard"] == "" and fam["default"] == "10x2"
    assert fam["sizes"] == {"10x2": {"w": 10.0, "h": 2.0}}
    tube = PL.read_family(dict(id="q", shape="square_tube", dims=["a", "t", "r"], sizes=[["20", 20, 2, 0]]))
    assert tube["sizes"]["20"] == {"a": 20.0, "t": 2.0, "r": 0.0}       # an optional dimension, given
    assert PL.read_family(dict(id="q", shape="round_bar", sizes=[["8", 8]]))["dims"] == ("d",)


@pytest.mark.parametrize("bad, says", [
    (_family(shape="star"), "unknown shape"),
    (_family(dims=["w"]), "dims must name w, h"),
    (_family(dims=["w", "h", "x"]), "dims must name"),
    (_family(sizes=[["10x2", 10]]), "its name and 2 numbers"),
    (_family(sizes=[["10x2", 10, "two"]]), "must be numbers"),
    (_family(sizes=[["a", 1, 1], ["a", 2, 2]]), "twice"),
    (_family(sizes=[["custom", 1, 1]]), "can't be used"),
    (_family(sizes=[]), "at least one size"),
    (_family(id=""), "needs an id"),
])
def test_a_family_that_cant_be_used_says_why(bad, says):
    with pytest.raises(PL.LibraryError) as e:
        PL.read_family(bad)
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


TEE = dict(id="tee", label="Tee bar", short="T", shape="flat_bar", standard="EN 10055", dims=["w", "h"],
           sizes=[["30x4", 30, 4], ["40x5", 40, 5]])
SHS = dict(id="shs", label="Box section", short="BOX", shape="square_tube", standard="ASTM A500", default="2x2",
           dims=["a", "t", "r"], sizes=[["2x2", 50.8, 3.2, 6.4]])


def test_with_no_file_of_your_own_the_library_is_the_built_in_one(own):
    assert PL.user_path().endswith("profiles.json")
    assert PL.user() == {} and PL.user_error() == "" and PL.families() is PL.builtin()


def test_your_families_are_added_after_the_built_in_ones(own):
    own([TEE])
    fams = PL.families()
    assert list(fams)[-2:] == ["round", "tee"] and len(fams) == len(PL.builtin()) + 1
    assert PL.entry("tee", "40x5") == dict(family="tee", label="Tee bar", name="40x5", short="T",
                                           shape="flat_bar", standard="EN 10055", dims=dict(w=40.0, h=5.0))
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
    assert '\n   ["40x40x3", 40, 3],\n' in text and not os.path.exists(path + ".part")     # a size to a line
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


def test_sizes_must_be_more_than_nothing():
    with pytest.raises(PL.LibraryError, match="tee 30x4: h must be more than 0"):
        PL.read_family(dict(TEE, sizes=[["30x4", 30, 0]]))
    with pytest.raises(PL.LibraryError, match="shs 2x2: r must be 0 or more"):
        PL.read_family(dict(SHS, sizes=[["2x2", 50.8, 3.2, -1]]))
    assert PL.read_family(dict(SHS, sizes=[["2x2", 50.8, 3.2, 0]]))["sizes"]["2x2"]["r"] == 0.0


def test_a_size_table_goes_to_csv_and_back():
    for fam in PL.builtin().values():
        dims, sizes = PL.read_sizes_csv(PL.sizes_csv(fam), fam["shape"])
        assert PL.read_family(dict(PL.family_data(fam), dims=dims, sizes=sizes)) == fam
    assert PL.sizes_csv(PL.read_family(TEE)) == "name,w,h\n30x4,30,4\n40x5,40,5\n"
    assert PL.sizes_csv(PL.builtin()["chs"]).splitlines()[1] == "21.3x2.6,21.3,2.6"


def test_csv_as_spreadsheets_write_it():
    # semicolons and decimal commas, a byte order mark, columns in another order, an empty line, capitals
    text = "\ufeffName;T;A\r\n50,8x3,2;3,2;50,8\r\n\r\n60x4;4;60\r\n;;\r\n"
    assert PL.read_sizes_csv(text, "square_tube") == (["t", "a"], [["50,8x3,2", 3.2, 50.8], ["60x4", 4, 60]])
    assert PL.read_sizes_csv("size\ta\tt\n40x2\t40\t2,5\n", "square_tube") == (["a", "t"], [["40x2", 40, 2.5]])
    # a dimension sizes may leave out: left out when its column is empty, kept when every size gives it
    assert PL.read_sizes_csv("name,a,t,r\n40x2,40,2,\n", "square_tube") == (["a", "t"], [["40x2", 40, 2]])
    assert PL.read_sizes_csv("name,a,t,r\n40x2,40,2,0\n", "square_tube") == (["a", "t", "r"], [["40x2", 40, 2, 0]])
    assert PL.read_sizes_csv("name,d\n", "round_bar") == (["d"], [])               # (no sizes yet)


@pytest.mark.parametrize("text, shape, message", [
    ("", "flat_bar", "The file has no size table"),
    ("name,w\n30x4,30\n", "flat_bar", r"must name the columns: name, w, h \(it has no h\)"),
    ("name,w,h,x\n", "flat_bar", r"\(it has 'x'\)"),
    ("name,w,h,w\n", "flat_bar", r"\(it has 'w'\)"),
    ("name,a\n", "square_tube", "name, a, t and, if wanted, r"),
    ("name,w,h\n30x4,30,four\n", "flat_bar", "30x4: h must be a number, not 'four'"),
    ("name,w,h\n30x4,30,\n", "flat_bar", "30x4: h is missing$"),
    ("name,w,h\n,30,4\n", "flat_bar", "A size needs a name: ,30,4"),
    ("name,w,h\n30x4,30,4,5\n", "flat_bar", "A row is the size's name and 2 numbers"),
    ("name,a,t,r\n40x2,40,2,3\n50x2,50,2,\n", "square_tube", r"50x2: r is missing \(give it for every size"),
])
def test_csv_that_cant_be_used_says_why(text, shape, message):
    with pytest.raises(PL.LibraryError, match=message):
        PL.read_sizes_csv(text, shape)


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
    for call in (lambda: PL.sizes_csv(fam), lambda: PL.read_sizes_csv("name\n", "contour")):
        with pytest.raises(PL.LibraryError, match="Sketched profiles are outlines, not a table of sizes"):
            call()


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
