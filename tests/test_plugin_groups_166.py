"""#166: a plugin feature with many settings can put them in groups (api.group) whose headings fold them away and
back, so a long dialog stays short. A group can start folded; the dialog remembers how each was left."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import pytest  # noqa: E402

from freeshape import plugins as P  # noqa: E402

STAIRS = '''
def register(api):
    def build(ctx):
        return api.geom.box(ctx["w"], ctx["d"], ctx["t"])
    api.add_feature("plate", "Plate", build, fields=[
        api.number("w", "Width", 40),
        api.group("Size", [api.number("d", "Depth", 20), api.number("t", "Thickness", 2)]),
        api.group("Pins", [api.check("pins", "Add pins"), api.select("faces", "Faces for pins", "face"),
                           api.number("pin", "Pin size", 3)], collapsed=True),
        api.select("base", "Base faces", "face"),
    ])
'''


@pytest.fixture()
def plugdir(tmp_path):
    (tmp_path / "plate.py").write_text(STAIRS)
    P.load_all([str(tmp_path)])
    yield tmp_path
    P._unload()


def test_a_group_is_its_heading_then_its_fields(plugdir):
    spec = P.FEATURES["plugin:plate"]
    kinds = [(f["t"], f.get("key"), f.get("group")) for f in spec.fields]
    assert kinds == [("num", "w", None), ("group", "_group_0", None), ("num", "d", "_group_0"),
                     ("num", "t", "_group_0"), ("group", "_group_1", None), ("check", "pins", "_group_1"),
                     ("sel", "faces", "_group_1"), ("num", "pin", "_group_1"), ("sel", "base", None)]
    d = spec.defaults()
    assert d["d"] == 20 and d["t"] == 2 and d["faces"] == [] and "_group_0" not in d
    with pytest.raises(ValueError):
        P.Api.group("Outer", [P.Api.group("Inner", [])])


def _dialog(plugdir):
    from test_nav import _window
    app, w, vp = _window()
    P.load_all([str(plugdir)])
    w.start_feature("plugin:plate")
    app.processEvents()
    return app, w, w.dialog


def test_headings_fold_their_settings_and_are_remembered(plugdir):
    app, w, d = _dialog(plugdir)
    size, pins = d.widgets["_group_0"], d.widgets["_group_1"]
    assert size.isVisibleTo(d) and pins.isVisibleTo(d)
    assert d.widgets["d"].isVisibleTo(d)                         # Size starts open …
    assert not d.widgets["pins"].isVisibleTo(d)                  # … Pins starts folded, as the plugin asked
    assert not d.fields["faces"].isVisibleTo(d)
    assert d.active_field is not d.fields["faces"]               # (a folded box doesn't take clicks)
    h = d.height()
    pins.click()
    assert d.widgets["pins"].isVisibleTo(d) and d.fields["faces"].isVisibleTo(d)
    assert d.height() > h                                        # the dialog grows to show them
    size.click()
    assert not d.widgets["d"].isVisibleTo(d) and not d.widgets["t"].isVisibleTo(d)
    assert d.widgets["w"].isVisibleTo(d)                         # outside any group: always shown
    w.cancel_dialog()
    app, w, d = _dialog(plugdir)                                 # opened again: as they were left
    assert not d.widgets["d"].isVisibleTo(d) and d.widgets["pins"].isVisibleTo(d)
    w.cancel_dialog()


def test_folding_the_box_being_picked_for_moves_on(plugdir):
    app, w, d = _dialog(plugdir)
    if "_group_1" in d._folded:
        d.widgets["_group_1"].click()                            # open Pins (as it was last left, or as written)
    d.activate(d.fields["faces"])
    d.widgets["_group_1"].click()                                # and fold it again
    assert d.active_field is d.fields["base"]                    # the box still shown takes the clicks
    w.cancel_dialog()


def test_a_folded_groups_values_still_build(plugdir):
    app, w, d = _dialog(plugdir)
    assert "_group_0" in d._folded or d.widgets["d"].isVisibleTo(d)
    d.feature["params"]["op"] = "new"
    d.feature["params"]["t"] = 5
    w.commit_dialog()
    f = next(f for f in w.doc.features if f["type"] == "plugin:plate")
    assert f["params"]["t"] == 5 and not w.doc.errors
