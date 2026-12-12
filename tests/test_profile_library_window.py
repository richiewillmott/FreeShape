"""The Profile library window (Frame ▾ → Profile library) in a real FreeShape window (headless): looking through the
families, changing size tables, families of your own, Save, and import / export as JSON and CSV."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import pytest  # noqa: E402

from freeshape import kernel as K, profile_library as PL  # noqa: E402

from frame_helpers import add_frame, add_sketch, curve, frame_parts, new_doc, polyline  # noqa: E402


@pytest.fixture()
def lib(tmp_path, monkeypatch):
    """(the Profile library window, the main window, its document): a document with one sketch line 300 long, and
    a library file of your own that isn't there yet."""
    from PySide6.QtWidgets import QApplication, QMessageBox
    monkeypatch.setattr(QMessageBox, "question", staticmethod(lambda *a, **k: QMessageBox.No))
    monkeypatch.setenv("FREESHAPE_PROFILES", str(tmp_path / "own" / "profiles.json"))
    app = QApplication.instance() or QApplication([])
    from freeshape.ui.mainwindow import MainWindow
    doc = new_doc()
    doc.sketch, (doc.lines, _pts) = add_sketch(doc, polyline([(0, 0), (300, 0)]))
    win = MainWindow()
    win.resize(1200, 800)
    win._add_tab(doc)
    app.processEvents()
    w = win.show_profile_library()
    yield w, win, doc
    if win.dialog is not None:
        win.cancel_dialog()
    w = win._profile_library
    w.ask_unsaved = lambda: "discard"
    w.close()
    win.close()


def choose(w, fid):
    w.list.setCurrentRow([f["id"] for f in w.fams].index(fid))


def titles(w):
    return [w.list.item(i).text() for i in range(w.list.count())]


def cell(w, row, col, text):
    w.table.item(row, col).setText(text)


def test_the_window_lists_the_families_and_shows_the_one_chosen(lib):
    w, win, _doc = lib
    assert win.show_profile_library() is w                                         # (the one window)
    assert titles(w)[:3] == ["Square tube (SHS)", "Rectangular tube (RHS)", "Round tube (CHS)"]
    assert len(titles(w)) == len(PL.builtin()) and w.list.currentRow() == 0
    assert w.e_label.text() == "Square tube (SHS)" and w.e_short.text() == "SHS" and w.e_id.text() == "shs"
    assert w.e_standard.text() == "EN 10219" and w.l_shape.text() == "Parametric sketch" and not w.e_id.isEnabled()
    head = [w.table.horizontalHeaderItem(i).text() for i in range(w.table.columnCount())]
    assert head == ["Name", "a", "t", "r"] and w.table.horizontalHeaderItem(2).toolTip() == "wall thickness"
    assert w.table.rows()[0] == ["20x20x2", "20", "2", "4"]
    assert w.table.rowCount() == len(PL.builtin()["shs"]["sizes"])
    assert not hasattr(w, "b_new") and "starts as a copy of this one" in w.b_copy.toolTip()
    assert w.e_limits.toPlainText().splitlines()[0] == \
        "#t > 0 : The wall thickness must be less than half the tube's size" and not w.e_limits.isHidden()
    assert w.c_default.currentText() == "40x40x3" and "a: side · t: wall thickness" in w.legend.text()
    assert len(w.picture.loops) == 2 and w.picture.message == ""                   # (the default size, drawn)
    assert not w.b_save.isEnabled() and not w.b_delete.isEnabled() and w.b_delete.text() == "Restore"
    assert w.note.text() == f"Your library: {PL.user_path()}" and not w.unsaved()
    choose(w, "upn")
    assert w.table.rows()[0] == ["80", "80", "45", "6", "8", "8", "4", "0.08"]
    assert "slope: taper of the flanges' inner faces (UPN: 0.08)" in w.legend.text()
    choose(w, "chs")
    assert w.table.rows()[0] == ["21.3x2.6", "21.3", "2.6"] and len(w.picture.loops) == 2


def test_a_built_in_family_you_change_goes_to_your_library_and_back(lib):
    w, _win, _doc = lib
    choose(w, "rhs")
    cell(w, 0, 3, "2,5")                                                           # 30x20x2: t 2 → 2.5
    assert titles(w)[1] == "Rectangular tube (RHS)  —  changed" and w.b_save.isEnabled() and w.b_delete.isEnabled()
    assert w.note.text() == "Changes not saved yet." and [f["id"] for f in w.own()] == ["rhs"]
    assert w.save() and w.note.text() == "Saved." and not w.b_save.isEnabled()
    assert list(PL.user()) == ["rhs"] and PL.entry("rhs", "30x20x2")["dims"]["t"] == 2.5
    assert PL.entry("rhs", "40x20x2")["dims"] == PL.builtin()["rhs"]["sizes"]["40x20x2"]
    assert titles(w)[1].endswith("changed") and w.list.currentRow() == 1 and w.table.rows()[0][3] == "2.5"
    w.delete()                                                                     # Restore: FreeShape's again
    assert titles(w)[1] == "Rectangular tube (RHS)" and w.table.rows()[0][3] == "2" and w.b_save.isEnabled()
    assert w.save() and PL.user() == {} and not os.path.exists(PL.user_path())     # nothing of yours: no file


def test_a_family_of_your_own(lib):
    w, win, doc = lib
    choose(w, "flat")                                                              # it starts as a copy of one here
    w.duplicate()
    assert titles(w)[-1] == "Flat bar copy  —  yours" and w.e_id.text() == "flat_2" and w.e_id.isEnabled()
    assert w.b_delete.text() == "Delete" and w.table.rowCount() == len(PL.builtin()["flat"]["sizes"])
    w.table.selectAll()
    w.remove_sizes()
    assert w.table.rowCount() == 0 and w.picture.loops == []
    assert "a family needs at least one size" in w.note.text() and not w.b_save.isEnabled()
    w.e_label.setText("Tee bar")
    w.e_short.setText("T")
    w.e_id.setText("tee")
    w.e_label.textEdited.emit("Tee bar")
    w.add_size()
    assert w.note.text() == "Tee bar: A size needs a name"
    w.table.setCurrentCell(0, 0)
    w.table.paste("30x4\t30\t4\r\n40x5\t40\t5\r\n50x6\t50\tsix\r\n")              # as copied from a spreadsheet
    assert w.table.rowCount() == 3 and w.note.text() == "Tee bar: 50x6: h must be a number, not 'six'"
    cell(w, 2, 2, "6")
    assert w.b_save.isEnabled() and [w.c_default.itemText(i) for i in range(3)] == ["30x4", "40x5", "50x6"]
    w.c_default.setCurrentIndex(1)
    w.c_default.activated.emit(1)
    w.table.setCurrentCell(2, 1)                                                   # the picture: the row you are on
    assert len(w.picture.loops) == 1 and w.picture.loops[0][:, 0].max() == pytest.approx(25)
    assert w.save() and titles(w)[-1] == "Tee bar  —  yours"
    assert PL.entry("tee", "50x6") == dict(PL.entry("flat", "50x5"), family="tee", label="Tee bar", name="50x6",
                                           short="T", dims=dict(w=50.0, h=6.0))
    assert PL.families()["tee"]["default"] == "40x5"
    # the Frame dialog offers it straight away
    win.start_feature("frame")
    d = win.dialog
    d.widgets["family"].setCurrentIndex(d.widgets["family"].findData("tee"))
    assert d.feature["params"]["size"] == "40x5"
    win.cancel_dialog()
    # removing rows, then the family
    w.table.setCurrentCell(0, 0)
    w.remove_sizes()
    assert [r[0] for r in w.table.rows()] == ["40x5", "50x6"] and w.b_save.isEnabled()
    w.delete()
    assert "tee" not in [f["id"] for f in w.fams] and w.save() and PL.user() == {}


def test_what_cant_be_saved_is_said_and_isnt_saved(lib):
    w, _win, _doc = lib
    cell(w, 0, 1, "")                                                              # shs 20x20x2 without its side
    assert w.note.text() == "Square tube (SHS): 20x20x2: a is missing" and not w.b_save.isEnabled()
    assert not w.save() and not os.path.exists(PL.user_path())
    assert len(w.picture.loops) == 2                                               # (no row chosen: the default size)
    w.table.setCurrentCell(0, 1)
    assert w.picture.loops == [] and w.picture.message == ""
    cell(w, 0, 1, "20")
    cell(w, 0, 2, "12")                                                            # a wall thicker than the tube
    w.table.setCurrentCell(0, 2)
    assert "wall thickness must be less than half" in w.picture.message
    assert w.note.text() == "shs 20x20x2: The wall thickness must be less than half the tube's size"
    assert not w.b_save.isEnabled()
    cell(w, 0, 2, "2")
    cell(w, 1, 0, "20x20x2")                                                       # a name twice
    assert "the size name '20x20x2' can't be used twice" in w.note.text()
    w.delete()
    assert not w.unsaved() and w.note.text().startswith("Your library: ")
    w.duplicate()
    assert w.e_id.text() == "shs_2" and titles(w)[-1] == "Square tube (SHS) copy  —  yours" and w.b_save.isEnabled()
    w.e_id.setText("ipe")                                                          # an id that is taken
    w.e_id.textEdited.emit("ipe")
    assert w.note.text() == "The family id 'ipe' is used twice" and not w.b_save.isEnabled()
    # every size has a number for every one of the sketch's variables
    choose(w, "shs")
    cell(w, 0, 3, "")
    assert w.note.text() == "Square tube (SHS): 20x20x2: r is missing"


def test_frames_that_look_their_size_up_follow_a_saved_library(lib):
    w, win, doc = lib
    kept = {"family": "flat", "size": "20x3", "entry": PL.entry("flat", "20x3")}
    f1, _ = add_frame(doc, [curve(doc.sketch, doc.lines[0])], **kept)              # (as the dialog makes one)
    f2, _ = add_frame(doc, [curve(doc.sketch, doc.lines[0])], family="flat", size_flat="20x3")   # (as a script does)
    choose(w, "flat")
    assert w.table.rows()[0] == ["20x3", "20", "3"]
    cell(w, 0, 2, "4")
    assert w.save()
    assert K.volume(frame_parts(doc, f1)[0].shape) == pytest.approx(20 * 3 * 300)  # its own copy
    assert K.volume(frame_parts(doc, f2)[0].shape) == pytest.approx(20 * 4 * 300)  # rebuilt with the library's


def test_import_and_export(lib, tmp_path):
    w, _win, _doc = lib
    # a family out as CSV, changed in a spreadsheet, and in again
    choose(w, "flat")
    path = w.export_sizes(str(tmp_path / "flat"))
    assert path.endswith("flat.csv") and w.note.text() == f"Written: {path}"
    text = open(path, encoding="utf-8").read()
    assert text.startswith("name,w,h\n20x3,20,3\n")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("﻿name;h;w\n25x2,5;2,5;25\n30x3;3;30\n")
    assert w.import_sizes(path) and w.table.rows() == [["25x2,5", "25", "2.5"], ["30x3", "30", "3"]]
    assert w.note.text() == "2 sizes from flat.csv. Not saved yet." and w.c_default.currentText() == "25x2,5"
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("name,w\n25,25\n")
    assert not w.import_sizes(path) and "flat.csv: The first row must name the columns: name, w, h" in w.note.text()
    assert w.table.rowCount() == 2                                                 # (left as it was)
    # the family, and your library, as library files
    one = w.export_family(str(tmp_path / "one.json"))
    assert list(PL.load_file(one)) == ["flat"] and list(PL.load_file(one)["flat"]["sizes"]) == ["25x2,5", "30x3"]
    w.duplicate()
    mine = w.export_library(str(tmp_path / "mine.json"))
    assert list(PL.load_file(mine)) == ["flat", "flat_2"] and not os.path.exists(PL.user_path())
    # a library file in: its families take the place of the ones here, the rest are added
    w.reload()
    assert not w.unsaved() and w.export_library(str(tmp_path / "none.json")) is None
    assert w.note.text() == "Your library has no families of its own yet."
    assert w.import_library(mine) and titles(w)[-1] == "Flat bar copy  —  yours"
    flat = list(PL.builtin()).index("flat")
    assert titles(w)[flat] == "Flat bar  —  changed" and w.list.currentRow() == flat
    assert w.note.text() == "2 families from mine.json: 1 new, 1 in place of the ones here. Not saved yet."
    assert w.save() and list(PL.user()) == ["flat", "flat_2"]
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"version": 1, "families": [{"id": "x", "shape": "star"}]}), encoding="utf-8")
    assert not w.import_library(str(bad)) and w.note.text() == "x: unknown shape 'star'"


def test_closing_with_changes_asks(lib):
    w, win, _doc = lib
    asked = []
    w.ask_unsaved = lambda: asked.append(1) or "cancel"
    w.close()
    assert w.isVisible() is False and not asked                                    # nothing changed: just closes
    w = win.show_profile_library()
    cell(w, 0, 2, "2.2")
    w.ask_unsaved = lambda: asked.append(1) or "cancel"
    w.close()
    assert asked == [1] and w.isVisible()
    w.ask_unsaved = lambda: "save"
    w.close()
    assert not w.isVisible() and PL.entry("shs", "20x20x2")["dims"]["t"] == 2.2
    w = win.show_profile_library()                                                 # (a new one: as on disk)
    assert titles(w)[0].endswith("changed") and not w.unsaved()
    cell(w, 0, 2, "9")
    w.ask_unsaved = lambda: "discard"
    w.close()
    assert not w.isVisible() and PL.entry("shs", "20x20x2")["dims"]["t"] == 2.2


def test_a_library_file_that_cant_be_read_is_kept_when_a_new_one_is_saved(lib):
    w, win, _doc = lib
    path = PL.user_path()
    os.makedirs(os.path.dirname(path))
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("{ not json")
    w.reload()
    assert "Your library file can't be used" in w.note.text() and "profiles.json.bak" in w.note.text()
    assert w.b_save.isEnabled() and not w.unsaved()
    choose(w, "round")
    w.duplicate()
    w.add_size()
    w.table.paste("13\t13")
    assert w.save() and list(PL.user()) == ["round_2"] and PL.user_error() == ""
    assert list(PL.user()["round_2"]["sizes"])[-2:] == ["50", "13"]
    assert open(path + ".bak", encoding="utf-8").read() == "{ not json"


PLATE = [[[[0, 0], [30, 0], [30, 10], [0, 10]], [[18, 5], [15, 8, 12, 5], [15, 2, 18, 5]]]]


def test_a_family_of_sketched_sections_is_shown_renamed_and_thinned_out(lib, tmp_path):
    w, _win, _doc = lib
    PL.add_sketched("Rails", "30x10", PLATE)
    PL.add_sketched("Rails", "40x10", [[[[0, 0], [40, 0], [40, 10], [0, 10]]]])
    w.library_changed("rails")
    choose(w, "rails")
    assert titles(w)[-1] == "Rails  —  yours" and w.l_shape.text() == "Sketched outlines" and not w.unsaved()
    assert w.table.isColumnHidden(1) and [r[0] for r in w.table.rows()] == ["30x10", "40x10"]
    assert w.e_limits.isHidden() and w.l_limits.isHidden()
    assert not w.b_add.isEnabled() and "Sections saved from sketches" in w.legend.text()
    assert len(w.picture.loops) == 2 and w.picture.message == ""                   # the plate and its hole
    w.table.setCurrentCell(1, 0)
    assert len(w.picture.loops) == 1
    w.table.paste("40 wide\tnot an outline\nmore\tand more")                      # a paste can only rename
    assert [r[0] for r in w.table.rows()] == ["30x10", "40 wide"] and w.error() == ""
    w.add_size()
    assert w.table.rowCount() == 2
    assert w.export_sizes(str(tmp_path / "rails.csv")) is None and not os.path.exists(tmp_path / "rails.csv")
    assert w.note.text() == "Sketched outlines aren't a table of sizes"
    assert not w.import_sizes(str(tmp_path / "rails.csv")) and "library files" in w.note.text()
    assert w.save() and list(PL.user()["rails"]["sizes"]) == ["30x10", "40 wide"]
    assert PL.entry("rails", "30x10")["dims"]["faces"] == PL.read_contour(PLATE)
    one = w.export_family(str(tmp_path / "rails.json"))                            # out and in as a library file
    w.table.setCurrentCell(0, 0)
    w.remove_sizes()
    assert w.save() and list(PL.user()["rails"]["sizes"]) == ["40 wide"]
    assert w.import_library(one) and w.save() and list(PL.user()["rails"]["sizes"]) == ["30x10", "40 wide"]
    cell(w, 0, 0, "")
    assert w.note.text() == "Rails: A size needs a name" and not w.b_save.isEnabled()


def test_a_section_saved_elsewhere_doesnt_undo_what_is_being_changed_here(lib):
    w, _win, _doc = lib
    cell(w, 0, 2, "2.2")                                                           # shs 20x20x2, not saved yet
    PL.add_sketched("Rails", "30x10", PLATE)
    w.library_changed("rails")
    assert titles(w)[0].endswith("changed") and titles(w)[-1] == "Rails  —  yours" and w.list.currentRow() == 0
    assert w.save() and sorted(PL.user()) == ["rails", "shs"]


def test_a_parametric_family_of_your_own_has_its_sketchs_variables_as_columns(lib, tmp_path):
    w, _win, _doc = lib
    flat = PL.builtin()["flat"]                           # (any sketch will do: this one's variables are w and h)
    PL.add_parametric("Strips", "30x4", flat["sketch"], flat["regions"], dict(w=30, h=4))
    w.library_changed("strips")
    choose(w, "strips")
    assert titles(w)[-1] == "Strips  —  yours" and w.l_shape.text() == "Parametric sketch" and not w.unsaved()
    head = [w.table.horizontalHeaderItem(i).text() for i in range(w.table.columnCount())]
    assert head == ["Name", "w", "h"] and w.table.horizontalHeaderItem(1).toolTip() == "The sketch's variable #w"
    assert w.legend.text() == "The columns are the variables of the family's sketch: #w, #h"
    assert w.table.rows() == [["30x4", "30", "4"]] and w.b_add.isEnabled() and len(w.picture.loops) == 1
    w.add_size()
    w.table.paste("50x6\t50\t6")
    w.table.setCurrentCell(1, 1)
    assert w.picture.loops[0][:, 0].max() == pytest.approx(25) and w.save()
    assert PL.entry("strips", "50x6")["dims"] == dict(w=50.0, h=6.0)
    assert PL.entry("strips", "50x6")["sketch"] == flat["sketch"]                  # (the sketch is left as it is)
    path = w.export_sizes(str(tmp_path / "strips.csv"))
    assert open(path, encoding="utf-8").read() == "name,w,h\n30x4,30,4\n50x6,50,6\n"
    one = w.export_family(str(tmp_path / "strips.json"))                           # sketch and all, as a library
    assert PL.load_file(one)["strips"] == PL.user()["strips"]
    # limits of your own: a size that breaks one isn't saved, and is told what you wrote
    assert w.e_limits.toPlainText() == ""
    w.e_limits.setPlainText("#h < #w / 4 : Too thick for a strip")
    assert w.error() == "" and w.b_save.isEnabled()
    cell(w, 1, 2, "20")                                                            # 50x6: 20 thick
    assert w.note.text() == "strips 50x6: Too thick for a strip" and not w.b_save.isEnabled()
    w.table.setCurrentCell(1, 2)
    assert w.picture.loops == [] and w.picture.message == "Too thick for a strip"
    cell(w, 1, 2, "6")
    w.e_limits.setPlainText("#h < #d")
    assert w.note.text() == "Strips: The limit uses #d, which isn't a variable of the sketch: #h < #d"
    w.e_limits.setPlainText("#h < #w / 4 : Too thick for a strip\n\n#w > 10\n")
    assert w.save() and PL.user()["strips"]["limits"] == [["(#w / 4) - (#h)", "Too thick for a strip"],
                                                          ["(#w) - (10)", "The sizes must keep #w > 10"]]
    assert w.e_limits.toPlainText().splitlines()[1] == "(#w) - (10) > 0 : The sizes must keep #w > 10"
    assert not w.unsaved()                                                         # (as shown, it reads back so)
    # a size the sketch can't be drawn at, though no limit says so, isn't saved either
    cell(w, 0, 2, "0")
    assert w.note.text() == "Strips: 30x4: The profile's sketch doesn't close into its section with these sizes"
    assert not w.b_save.isEnabled() and not w.save()
