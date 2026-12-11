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
    assert e == dict(family="ipe", name="200", short="IPE", shape="i_beam", standard="EN 10365",
                     dims=dict(h=200.0, b=100.0, tw=5.6, tf=8.5, r=12.0))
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
