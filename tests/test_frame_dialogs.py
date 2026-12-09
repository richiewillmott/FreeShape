"""Frame araçlarının diyalogları gerçek FreeShape penceresinde (ekransız): satırlar ve koşullu görünürlük,
ekrandan seçim, köşe işaretleri, + Add / − Remove düğmeleri, önizleme, onaylama, yeniden düzenleme ve Cut list
tablosu."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import numpy as np  # noqa: E402
import pytest  # noqa: E402

from freeshape import features as F, frames as FR, kernel as K, units as U  # noqa: E402

from frame_helpers import (SHARP_TUBE, add, add_box, add_frame, add_sketch, bbox, curve, edge_ref,  # noqa: E402
                           face_towards, frame_parts, new_doc, parts_of, polyline, sketch_vertex)

RECT = [(0, 0), (400, 0), (400, 300), (0, 300)]


def name(label, length):
    return f"{label} - {U.length(length, 1)}"


def open_window(doc):
    from PySide6.QtWidgets import QApplication, QMessageBox
    from freeshape.ui.viewport import Pick  # noqa: F401
    app = QApplication.instance() or QApplication([])
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.No)
    from freeshape.ui.mainwindow import MainWindow
    win = MainWindow()
    win.resize(1200, 800)
    win._add_tab(doc)
    app.processEvents()
    return app, win


@pytest.fixture()
def windows():
    """open(doc) → (app, pencere); test bitince açık diyaloglar ve pencereler kapanır."""
    made = []

    def make(doc):
        app, win = open_window(doc)
        made.append(win)
        return app, win
    yield make
    for win in made:
        if win.dialog is not None:
            win.cancel_dialog()
        table = getattr(win, "_cut_list_table", None)
        if table is not None:
            table.close()
        win.close()


@pytest.fixture()
def window(windows):
    """Bir kutu ve dikdörtgen bir çizim içeren belgeyle açılmış ana pencere."""
    doc = new_doc()
    box = add_box(doc, 500, 0, 600, 100, 50)
    fid, (lines, pts) = add_sketch(doc, polyline(RECT, closed=True))
    app, win = windows(doc)
    return app, win, doc, dict(sketch=fid, lines=lines, points=pts, box=box)


def pick(kind, *key):
    from freeshape.ui.viewport import Pick
    return Pick(kind, tuple(key))


def spec_of(dialog, key):
    return next(sp for sp, _w in dialog.rows + dialog._inline if sp.get("key") == key)


def shown(dialog, key):
    spec = spec_of(dialog, key)
    return spec.get("visible") is None or bool(spec["visible"](dialog.feature["params"]))


def row(dialog, key):
    return next(w for sp, w in dialog.rows + dialog._inline if sp.get("key") == key)


def choose(dialog, key, value):
    """Bir açılır listeden ya da düğme sırasından seçim."""
    w = dialog.widgets[key]
    if hasattr(w, "buttons"):
        next(b for b in w.buttons if b.property("value") == value).click()
    else:
        w.setCurrentIndex(w.findData(value))
    assert dialog.feature["params"][key] == value


def type_in(dialog, key, text):
    ed = dialog.widgets[key]
    ed.setText(text)
    ed.textEdited.emit(text)


def sub_index(doc, item, kind):
    """Bir seçim öğesinin (yüz / kenar) parçasındaki sıra numarası: ekrandaki tıklamanın anahtarı."""
    pid, sub = F.resolve(doc.state, item[1], kind)
    every = K.faces(doc.state.parts[pid].shape) if kind == "face" else K.edges(doc.state.parts[pid].shape)
    return pid, next(i for i, s in enumerate(every) if s.IsSame(sub))


def vertex_index(doc, part, point):
    pts = K.vertex_points(doc.state.parts[part.id].shape)
    return int(np.argmin([np.linalg.norm(np.asarray(q, float) - np.asarray(point, float)) for q in pts]))


def kinds(field):
    return [k for k, _r in field.items]


# ------------------------------------------------------------------------------------------- Frame
def test_frame_dialog_shows_the_rows_for_the_current_choices(window):
    _app, win, _doc, _ids = window
    win.start_feature("frame")
    d = win.dialog
    assert d is not None and d.ftype == "frame" and d.feature["name"] == "Frame 1"
    assert {"path", "profile", "lock_faces", "ref", "ov_miter", "ov_flip", "limit_start", "limit_end"} <= set(d.fields)
    # kütüphane: yalnızca seçili ailenin boyut listesi; özel ölçüler ve çizim bölgesi gizli
    assert shown(d, "family") and shown(d, "size_shs") and not shown(d, "size_rhs")
    assert not shown(d, "c_w") and not shown(d, "profile") and not shown(d, "flip")
    assert not shown(d, "lock_faces") and not shown(d, "ov_butt") and not shown(d, "limit_start")
    choose(d, "family", "ipe")
    assert shown(d, "size_ipe") and not shown(d, "size_shs")
    choose(d, "size_ipe", "custom")
    assert all(shown(d, k) for k in ("c_w", "c_h", "c_t", "c_tf", "c_r"))
    choose(d, "family", "round")
    choose(d, "size_round", "custom")
    assert shown(d, "c_w") and not any(shown(d, k) for k in ("c_h", "c_t", "c_tf", "c_r"))
    choose(d, "source", "sketch")
    assert shown(d, "profile") and not shown(d, "family") and not shown(d, "size_round") and not shown(d, "c_w")
    choose(d, "corner", "butt")
    assert shown(d, "flip")
    for key, fields in (("lock", ["lock_faces"]), ("overrides", ["ov_miter", "ov_butt", "ov_coped", "ov_none"]),
                        ("limit", ["limit_start", "limit_end"])):
        d.widgets[key].setChecked(True)
        assert d.feature["params"][key] is True and all(shown(d, f) for f in fields)
    # diyalog satırları gerçekten gizlenip gösteriliyor; köşe çevirme FreeShape'in ok düğmesidir
    d._sync_visibility()
    assert not row(d, "family").isVisibleTo(d) and row(d, "profile").isVisibleTo(d)
    flip = d.widgets["flip"]
    assert flip.isVisibleTo(d) and flip.objectName() == "flipButton"
    flip.click()
    assert d.feature["params"]["flip"] is True
    assert d.widgets["_corners"].text().startswith("Click one of the corner boxes")


def test_frame_path_is_picked_from_sketch_curves_edges_faces_and_vertices(window):
    app, win, doc, ids = window
    win.start_feature("frame")
    d, vp = win.dialog, win.viewport
    path = d.fields["path"]
    assert d.active_field is path                                                  # ilk tıklama yola gider
    assert {"sketch_line", "edge", "face", "vertex", "sketch_point"} <= set(vp.select_filter)
    for line in ids["lines"]:
        d.handle_pick(pick("sketch_line", ids["sketch"], line))
    assert kinds(path) == ["edge"] * 4
    assert all(r["kind"] == "sketch_curve" and r["sketch"] == ids["sketch"] for _k, r in path.items)
    d.handle_pick(pick("sketch_line", ids["sketch"], ids["lines"][0]))             # yeniden tıklamak çıkarır
    assert len(path.items) == 3
    d.handle_pick(pick("sketch_line", ids["sketch"], ids["lines"][0]))
    box = ids["box"]
    d.handle_pick(pick("face", box.id, 0))                                         # bir yüz: dört kenarı
    assert kinds(path)[4:] == ["edge"] * 4
    assert all(r.get("kind") != "sketch_curve" for _k, r in path.items[4:])
    d.handle_pick(pick("face", box.id, 0))
    assert len(path.items) == 4
    d.handle_pick(pick("edge", box.id, 0))
    d.handle_pick(pick("vertex", box.id, 0))
    d.handle_pick(pick("sketch_point", ids["sketch"], ids["points"][0]))
    assert kinds(path)[4:] == ["edge", "vertex", "vertex"]
    assert path.items[-1][1]["kind"] == "sketch_point"
    app.processEvents()


def test_frame_is_previewed_committed_and_edited_in_the_window(window):
    app, win, doc, ids = window
    win.start_feature("frame")
    d = win.dialog
    for line in ids["lines"]:
        d.handle_pick(pick("sketch_line", ids["sketch"], line))
    choose(d, "family", "rhs")
    d._do_preview()
    assert not d.err.isVisibleTo(d) or not d.err.text()
    assert len(win.viewport.see_through) == 4                                      # önizlemede dört parça
    win.commit_dialog()
    f = next(f for f in doc.features if f["type"] == "frame")
    assert not doc.errors, doc.errors
    parts = frame_parts(doc, f)
    assert [p.name for p in parts] == [name("RHS 60x40x3", 460), name("RHS 60x40x3", 360)] * 2
    assert all(K.is_valid(p.shape) for p in parts)
    assert ids["sketch"] not in doc.hidden_features                                # yol çizimi görünür kalır
    # düzenleme: diyalog kayıtlı değerlerle açılır, köşe tipi değişince parçalar yeniden kurulur
    win.start_feature("frame", edit_fid=f["id"])
    d = win.dialog
    assert d is not None and not d.is_new and len(d.fields["path"].items) == 4
    assert d.widgets["family"].currentData() == "rhs"
    choose(d, "corner", "butt")
    win.commit_dialog()
    assert not doc.errors, doc.errors
    names = [p.name for p in frame_parts(doc, doc.feature(f["id"]))]
    assert names == [name("RHS 60x40x3", n) for n in (460, 300, 400, 240)]
    doc.undo()
    assert [p.name for p in frame_parts(doc, f)] == [name("RHS 60x40x3", 460), name("RHS 60x40x3", 360)] * 2


def test_frame_number_boxes_take_the_document_unit_and_expressions(window):
    _app, win, doc, ids = window
    win.start_feature("frame")
    d = win.dialog
    for line in ids["lines"][:1]:
        d.handle_pick(pick("sketch_line", ids["sketch"], line))
    choose(d, "size_shs", "custom")
    type_in(d, "c_w", "25*2")
    type_in(d, "c_t", "5 mm")
    type_in(d, "angle", "45")
    assert d.feature["params"]["c_w"] == pytest.approx(50) and d.feature["params"]["c_t"] == pytest.approx(5)
    assert d.feature["params"]["angle"] == pytest.approx(45)
    type_in(d, "c_t", "0")                                                         # en az 0.01: kabul edilmez
    assert "c_t" in d._field_errors
    type_in(d, "c_t", "5")
    win.commit_dialog()
    assert not doc.errors, doc.errors
    f = next(f for f in doc.features if f["type"] == "frame")
    assert frame_parts(doc, f)[0].name == name("SHS 50x50x5", 400)


def test_frame_sizes_follow_variables():
    from freeshape import variables as V
    doc = new_doc()
    V.add(doc, "w", expr="60")
    fid, (lines, _) = add_sketch(doc, polyline([(0, 0), (300, 0)]))
    _f, parts = add_frame(doc, [curve(fid, lines[0])], family="shs", size_shs="custom", c_w="#w", c_t="#w / 20",
                          c_r=0.0)
    assert parts[0].name == name("SHS 60x60x3", 300)
    g, _ = add(doc, "gusset", expect_error=True, length="#w", thickness="#w / 10")
    assert "straight edge" in _                                                    # sayılar çözüldü: eksik olan seçim


def test_frame_region_and_limit_boxes_take_their_picks(window):
    app, win, doc, ids = window
    win.start_feature("frame")
    d = win.dialog
    choose(d, "source", "sketch")
    d.activate(d.fields["profile"])
    d.handle_pick(pick("region", ids["sketch"], 0))
    assert kinds(d.fields["profile"]) == ["region"]
    d.widgets["limit"].setChecked(True)
    d.activate(d.fields["limit_start"])
    d.handle_pick(pick("plane", "std", "Right"))
    assert d.fields["limit_start"].items == [("plane", {"kind": "std", "name": "Right"})]
    d.activate(d.fields["limit_end"])
    d.handle_pick(pick("face", ids["box"].id, 0))
    assert kinds(d.fields["limit_end"]) == ["face"]
    d.activate(d.fields["ref"])
    d.handle_pick(pick("sketch_line", ids["sketch"], ids["lines"][0]))
    assert kinds(d.fields["ref"]) == ["axis"]
    d.handle_pick(pick("plane", "std", "Front"))                                   # tekli kutu: yenisi eskinin yerine
    assert kinds(d.fields["ref"]) == ["plane"]
    p = d.feature["params"]                                                        # kutular [tür, öğe] olarak saklanır
    assert p["limit_start"] == [["plane", {"kind": "std", "name": "Right"}]] and p["profile"][0][0] == "region"


def click(win, point):
    """Ekranda bir model noktasına tıklamak: FreeShape'in kendi seçim yolu (viewport.pick → diyalog)."""
    vp = win.viewport
    sx, sy = (float(v) for v in vp.cam.to_screen(np.array([point], float))[0][:2])
    vp.last_click = (sx, sy)
    got = vp.pick(sx, sy)
    assert got is not None, f"nothing under the click at {point}"
    vp.pick_handler(got)
    return got


def hover(win, point):
    """Fareyi bir model noktasının üzerine getirmek; FreeShape'in vurgulayacağı şeyi döndürür."""
    vp = win.viewport
    vp._hover_xy = tuple(float(v) for v in vp.cam.to_screen(np.array([point], float))[0][:2])
    vp._do_hover()
    return vp.hover


def frame_dialog(win, ids, overrides=True):
    win.viewport.set_standard_view("Isometric", animate=False)
    win.viewport.fit(animate=False)
    win.start_feature("frame")
    d = win.dialog
    d.activate(d.fields["path"])
    for line in ids["lines"]:
        d.handle_pick(pick("sketch_line", ids["sketch"], line))
    d.widgets["overrides"].setChecked(overrides)
    d._show_overlays()
    return d


def marks(win):
    return [key for key, _g in win.viewport.overlays if key[0] == "_frame_corner"]


def test_frame_corners_are_marked_and_highlight_under_the_mouse(window):
    """"Corner overrides" açıkken yolun her köşesinde, fare üzerine gelince vurgulanan bir işaret vardır."""
    app, win, doc, ids = window
    d = frame_dialog(win, ids, overrides=False)
    assert marks(win) == [] and hover(win, (400, 300, 0)).key[0] == "path"
    d.widgets["overrides"].setChecked(True)
    d._show_overlays()
    assert len(marks(win)) == 4                                         # dikdörtgenin dört köşesi
    for corner in RECT:
        h = hover(win, (*corner, 0))
        assert h.kind == "overlay" and h.key[0] == "_frame_corner"      # FreeShape bunu fare-üstü rengiyle çizer
    assert len({hover(win, (*c, 0)).key for c in RECT}) == 4
    assert hover(win, (200, 0, 0)).key[0] == "path"                     # eğrinin ortası: yolun kendisi
    d.activate(d.fields["path"])
    click(win, (200, 0, 0))                                             # bir kenar çıkınca iki köşe kalır
    d._show_overlays()
    assert len(d.fields["path"].items) == 3 and len(marks(win)) == 2
    d.widgets["overrides"].setChecked(False)
    d._show_overlays()
    assert marks(win) == []


def test_frame_corner_overrides_are_picked_by_clicking_the_corners(window):
    """Köşeler seçili yol eğrilerinin üzerindedir. Köşe kutusu etkinken köşeye tıklamak köşeyi seçmeli, yol
    eğrisini seçimden çıkarmamalıdır."""
    app, win, doc, ids = window
    d = frame_dialog(win, ids)
    click(win, (400, 300, 0))                                           # yol kutusu etkin: köşe işareti bir şey yapmaz
    assert len(d.fields["path"].items) == 4 and not any(d.fields[k].items for k in d.fields if k.startswith("ov_"))
    assert "corner boxes first" in win.status.currentMessage()
    d.activate(d.fields["ov_butt"])
    assert click(win, (400, 300, 0)).key[0] == "_frame_corner"
    assert len(d.fields["path"].items) == 4                             # yol olduğu gibi duruyor
    assert [(k, r["kind"]) for k, r in d.fields["ov_butt"].items] == [("vertex", "sketch_point")]
    d.activate(d.fields["ov_none"])
    d._show_overlays()
    click(win, (0, 0, 0))
    assert len(d.fields["ov_none"].items) == 1 and len(d.fields["path"].items) == 4
    d._show_overlays()
    size = {tuple(int(round(v)) for v in ((g.min(0) + g.max(0)) / 2)[:2]): len(g)
            for key, (_k, g) in win.viewport.overlays if key[0] == "_frame_corner"}
    assert size[(400, 300)] == size[(0, 0)] > size[(400, 0)] == size[(0, 300)]     # seçili köşeler belirgin
    win.commit_dialog()
    assert not doc.errors, doc.errors
    f = next(f for f in doc.features if f["type"] == "frame")
    # (0,0) köşesi "None": iki uç da düğümde biter; (400,300) köşesi alın; diğer ikisi gönye
    assert [p.name for p in frame_parts(doc, f)] == [name("SHS 40x40x3", n) for n in (420, 340, 400, 320)]
    # düzenlemede de köşeler seçilir. Aynı köşeye yeniden tıklamak onu kutudan çıkarır
    doc.hidden_features.add(ids["sketch"])                              # çizim gizliyken de
    win.start_feature("frame", edit_fid=f["id"])
    d = win.dialog
    d._show_overlays()
    assert len(marks(win)) == 4
    d.activate(d.fields["ov_butt"])
    click(win, (400, 300, 0))
    assert d.fields["ov_butt"].items == [] and len(d.fields["path"].items) == 4
    click(win, (400, 150, 0))                                           # eğrinin ortası köşe değil: yok sayılır
    assert d.fields["ov_butt"].items == [] and len(d.fields["path"].items) == 4
    click(win, (400, 0, 0))
    assert [r["c"] for _k, r in d.fields["ov_butt"].items] == [[400.0, 0.0, 0.0]]
    # bir köşenin tek tipi olur: başka bir tip kutusunda tıklanınca oraya taşınır; "Flip corner at" ayrı tutulur
    d.activate(d.fields["ov_coped"])
    d._show_overlays()
    click(win, (400, 0, 0))
    assert d.fields["ov_butt"].items == [] and len(d.fields["ov_coped"].items) == 1
    d.activate(d.fields["ov_flip"])
    d._show_overlays()
    click(win, (400, 0, 0))
    assert len(d.fields["ov_coped"].items) == 1 and len(d.fields["ov_flip"].items) == 1
    d.activate(d.fields["path"])
    click(win, (200, 0, 0))                                             # yol kutusunda FreeShape'in kendi davranışı
    assert len(d.fields["path"].items) == 3


def test_a_corner_with_two_override_types_is_reported():
    doc = new_doc()
    fid, (lines, pts) = add_sketch(doc, polyline(RECT, closed=True))
    corner = sketch_vertex(doc, fid, pts[1])
    _f, error = add_frame(doc, [curve(fid, l) for l in lines], expect_error=True, overrides=True,
                          ov_butt=[corner], ov_none=[corner], family="shs", size_shs="40x40x3")
    assert "two override types" in error


def test_other_dialogs_keep_their_own_picking(window):
    """Köşe seçimi yalnızca Frame diyaloğundadır: başka bir özellikte vurguya tıklamak yine seçimi kaldırır."""
    _app, win, doc, ids = window
    win.start_feature("delete_part")
    d = win.dialog
    d.handle_pick(pick("part", ids["box"].id))
    assert len(d.fields["parts"].items) == 1
    d.handle_pick(pick("overlay", "parts", 0))
    assert d.fields["parts"].items == [] and [k for k, _g in d.overlays() if k[0] == "_frame_corner"] == []


# ------------------------------------------------------------------------------------------- Tag profile + Alignment
def profile_doc():
    doc = new_doc()
    prof, (_l, pts) = add_sketch(doc, polyline([(0, 0), (30, 0), (30, 20), (0, 20)], closed=True), plane="Front")
    path, (lines, _p) = add_sketch(doc, polyline([(100, 100), (200, 100)]))
    return doc, dict(profile=prof, points=pts, path=path, lines=lines)


def test_tag_profile_dialog(windows):
    doc, ids = profile_doc()
    app, win = windows(doc)
    win.start_feature("tag_profile")
    d, vp = win.dialog, win.viewport
    assert d.active_field is d.fields["profile"] and {"region", "sketch_line"} <= set(vp.select_filter)
    d.handle_pick(pick("region", ids["profile"], 0))
    assert kinds(d.fields["profile"]) == ["region"]
    d.activate(d.fields["points"])
    assert set(vp.select_filter) == {"sketch_point"}                               # yalnızca çizim noktaları
    d.handle_pick(pick("sketch_point", ids["profile"], ids["points"][2]))
    assert [r["kind"] for _k, r in d.fields["points"].items] == ["sketch_point"]
    type_in(d, "standard", "ACME 30x20")
    type_in(d, "description", "Solid bar 30x20")
    # sütunlar: + Add column satır açar, − Remove last column sonuncuyu boşaltıp kapatır
    assert not shown(d, "col_1_header") and not shown(d, "_del_column") and shown(d, "_add_column")
    d.widgets["_add_column"].click()
    d.widgets["_add_column"].click()
    assert d.feature["params"]["n_columns"] == 2 and shown(d, "col_2_value") and not shown(d, "col_3_header")
    type_in(d, "col_1_header", "Material")
    type_in(d, "col_1_value", "S235")
    type_in(d, "col_2_header", "Finish")
    type_in(d, "col_2_value", "Painted")
    d.widgets["_del_column"].click()
    assert d.feature["params"]["n_columns"] == 1 and d.feature["params"]["col_2_header"] == ""
    assert d.widgets["col_2_header"].text() == "" and not shown(d, "col_2_header")
    for _ in range(FR.MAX_COLUMNS + 2):                                            # en çok 6 sütun
        d.widgets["_add_column"].click()
    assert d.feature["params"]["n_columns"] == FR.MAX_COLUMNS and not shown(d, "_add_column")
    for _ in range(FR.MAX_COLUMNS - 1):
        d.widgets["_del_column"].click()
    assert d.widgets["default_points"].isChecked()
    win.commit_dialog()
    assert not doc.errors, doc.errors
    tag = doc.state.profile_tags[ids["profile"]]
    assert tag["standard"] == "ACME 30x20" and tag["description"] == "Solid bar 30x20"
    assert tag["columns"] == [["Material", "S235"]] and len(tag["points"]) == 1 and tag["default_points"] is True
    # yeniden düzenleme: değerler geri gelir
    f = next(f for f in doc.features if f["type"] == "tag_profile")
    win.start_feature("tag_profile", edit_fid=f["id"])
    d = win.dialog
    assert d.widgets["standard"].text() == "ACME 30x20" and d.widgets["col_1_header"].text() == "Material"
    assert shown(d, "col_1_header") and len(d.fields["points"].items) == 1
    d.widgets["default_points"].setChecked(False)
    win.commit_dialog()
    assert doc.state.profile_tags[ids["profile"]]["default_points"] is False


def options(dialog, key):
    cb = dialog.widgets[key]
    return [cb.itemData(i) for i in range(cb.count())]


def test_frame_alignment_lists_the_points_of_a_tagged_profile(windows):
    doc, ids = profile_doc()
    sr = doc.state.sketches[ids["profile"]]
    region = ["region", F.region_ref(sr, ids["profile"], sr.regions[0])]
    add(doc, "tag_profile", profile=[region], points=[sketch_vertex(doc, ids["profile"], ids["points"][2])],
        description="Bar 30x20")
    app, win = windows(doc)
    win.start_feature("frame")
    d = win.dialog
    assert options(d, "align") == [v for v, _l in FR.ALIGNMENTS]
    d.handle_pick(pick("sketch_line", ids["path"], ids["lines"][0]))
    choose(d, "source", "sketch")
    d.activate(d.fields["profile"])
    d.handle_pick(pick("region", ids["profile"], 0))
    assert options(d, "align")[-1] == "tag:0" and d.widgets["align"].itemText(len(FR.ALIGNMENTS)) == "Profile point 1"
    choose(d, "align", "tag:0")
    d.handle_pick(pick("region", ids["profile"], 0))                               # profil çıkınca nokta da gider
    assert options(d, "align") == [v for v, _l in FR.ALIGNMENTS]
    assert d.feature["params"]["align"] == "origin" and d.widgets["align"].currentData() == "origin"
    d.handle_pick(pick("region", ids["profile"], 0))
    choose(d, "align", "tag:0")
    win.commit_dialog()
    assert not doc.errors, doc.errors
    f = next(f for f in doc.features if f["type"] == "frame")
    (part,) = frame_parts(doc, f)
    assert part.name == name("Bar 30x20", 100)
    lo, hi = bbox(part.shape)
    assert (float(hi[1]), float(hi[2])) == pytest.approx((100, 0))                 # (30, 20) köşesi yolun üzerinde
    win.start_feature("frame", edit_fid=f["id"])                                   # düzenlemede seçenek yerinde
    assert win.dialog.widgets["align"].currentData() == "tag:0"


# ------------------------------------------------------------------------------------------- Frame trim
def cross_doc():
    doc = new_doc()
    out = []
    for a, b in (((0, 0), (400, 0)), ((200, -150), (200, 150)), ((100, -100), (100, 100))):
        fid, (lines, _) = add_sketch(doc, polyline([a, b]))
        _f, parts = add_frame(doc, [curve(fid, lines[0])], **SHARP_TUBE)
        out.append(parts[0])
    wall = add_box(doc, 300, -50, 350, 50, 60)
    return doc, out, wall


def test_frame_trim_dialog_groups(windows):
    doc, (h, v, w), _wall = cross_doc()
    app, win = windows(doc)
    win.start_feature("frame_trim")
    d, vp = win.dialog, win.viewport
    assert d.active_field is d.fields["group_1"] and set(vp.select_filter) == {"part"}
    assert shown(d, "group_1") and shown(d, "group_2") and not shown(d, "group_3")
    assert not shown(d, "parts") and not shown(d, "face") and not shown(d, "flip") and not shown(d, "bounded")
    assert shown(d, "_add_group") and not shown(d, "_del_group") and d.widgets["keep_all"].isChecked()
    d.handle_pick(pick("part", h.id))
    d.activate(d.fields["group_2"])
    d.handle_pick(pick("part", v.id))
    # + Add group: yeni kutu açılır ve sıradaki tıklamayı alır
    d.widgets["_add_group"].click()
    assert d.feature["params"]["n_groups"] == 3 and shown(d, "group_3") and shown(d, "_del_group")
    assert d.active_field is d.fields["group_3"] and row(d, "group_3").isVisibleTo(d)
    d.handle_pick(pick("part", w.id))
    assert d.feature["params"]["group_3"] == [["part", w.id]]
    d._do_preview()
    assert not d.err.text()
    # − Remove last group: kutu boşalır ve kapanır; etkin kutu görünen bir kutuya geçer
    d.widgets["_del_group"].click()
    assert d.feature["params"]["n_groups"] == 2 and d.feature["params"]["group_3"] == []
    assert not shown(d, "group_3") and not shown(d, "_del_group") and d.active_field is not d.fields["group_3"]
    for _ in range(FR.MAX_GROUPS + 2):
        d.widgets["_add_group"].click()
    assert d.feature["params"]["n_groups"] == FR.MAX_GROUPS and not shown(d, "_add_group")
    for _ in range(FR.MAX_GROUPS - 2):
        d.widgets["_del_group"].click()
    win.commit_dialog()
    assert not doc.errors, doc.errors
    f = next(f for f in doc.features if f["type"] == "frame_trim")
    assert f["name"] == "Frame trim 1"
    pieces = [doc.state.parts[v.id]] + parts_of(doc, f)
    assert [p.name for p in pieces] == [name("SHS 40x40x4", 130)] * 2
    # düzenleme: yalnızca en büyük parça kalsın
    win.start_feature("frame_trim", edit_fid=f["id"])
    d = win.dialog
    assert kinds(d.fields["group_1"]) == ["part"] and kinds(d.fields["group_2"]) == ["part"]
    d.widgets["keep_all"].setChecked(False)
    win.commit_dialog()
    assert not doc.errors and parts_of(doc, doc.feature(f["id"])) == []


def test_frame_trim_dialog_face(windows):
    doc, (h, _v, _w), wall = cross_doc()
    app, win = windows(doc)
    win.start_feature("frame_trim")
    d, vp = win.dialog, win.viewport
    choose(d, "mode", "face")
    assert shown(d, "parts") and shown(d, "face") and shown(d, "flip") and shown(d, "bounded")
    assert not shown(d, "group_1") and not shown(d, "_add_group") and d.widgets["bounded"].isChecked()
    d.handle_pick(pick("part", h.id))                                              # etkin kutu gizlendi: ilk görünen alır
    assert d.active_field is d.fields["parts"] and kinds(d.fields["parts"]) == ["part"]
    d.activate(d.fields["face"])
    assert {"face", "plane"} <= set(vp.select_filter)
    d.handle_pick(pick("plane", "std", "Right"))
    assert kinds(d.fields["face"]) == ["plane"]
    d.handle_pick(pick("face", *sub_index(doc, face_towards(doc, wall, (-1, 0, 0)), "face")))
    assert kinds(d.fields["face"]) == ["face"]                                     # tekli kutu
    d.widgets["bounded"].setChecked(False)
    win.commit_dialog()
    assert not doc.errors, doc.errors
    assert doc.state.frames[h.id]["length"] == pytest.approx(300)
    f = next(f for f in doc.features if f["type"] == "frame_trim")
    win.start_feature("frame_trim", edit_fid=f["id"])
    d = win.dialog
    assert d.widgets["flip"].objectName() == "flipButton" and not d.widgets["flip"].isChecked()
    d.widgets["flip"].click()                                                      # öteki taraf kalsın
    win.commit_dialog()
    assert not doc.errors and doc.state.frames[h.id]["length"] == pytest.approx(100)


# ------------------------------------------------------------------------------------------- Gusset
def corner_doc(**params):
    doc = new_doc()
    fid, (lines, _) = add_sketch(doc, polyline([(0, 0), (300, 0), (300, 200)]))
    _f, parts = add_frame(doc, [curve(fid, l) for l in lines], corner="butt", **{**SHARP_TUBE, **params})
    return doc, parts


def test_gusset_dialog(windows):
    doc, parts = corner_doc()
    app, win = windows(doc)
    win.start_feature("gusset")
    d, vp = win.dialog, win.viewport
    edges = d.fields["edges"]
    assert d.active_field is edges and set(vp.select_filter) == {"edge"}           # yüz seçilmez: yalnızca kenar
    pid, face = sub_index(doc, face_towards(doc, parts[1], (-1, 0, 0)), "face")
    d.handle_pick(pick("face", pid, face))
    assert edges.items == []
    d.handle_pick(pick("edge", *sub_index(doc, edge_ref(doc, parts[1], (280, 20, -20), (280, 20, 20)), "edge")))
    assert kinds(edges) == ["edge"]
    assert not shown(d, "align_to") and not shown(d, "flip")
    type_in(d, "length", "30")
    type_in(d, "thickness", "4")
    d._do_preview()
    assert not d.err.text() and len(win.viewport.see_through) == 1
    win.commit_dialog()
    assert not doc.errors, doc.errors
    f = next(f for f in doc.features if f["type"] == "gusset")
    (g,) = parts_of(doc, f)
    assert g.name == "Triangle gusset 30x30x4" and f["name"] == "Gusset 1"
    # düzenleme: dikdörtgen, bir köşeye hizalı, kaydırılmış
    win.start_feature("gusset", edit_fid=f["id"])
    d = win.dialog
    choose(d, "type", "rectangle")
    choose(d, "position", "aligned")
    assert shown(d, "align_to") and shown(d, "flip") and row(d, "align_to").isVisibleTo(d)
    d.activate(d.fields["align_to"])
    assert {"vertex", "edge", "face"} <= set(vp.select_filter)
    d.handle_pick(pick("vertex", parts[1].id, vertex_index(doc, parts[1], (280, 20, 20))))
    assert kinds(d.fields["align_to"]) == ["vertex"]
    type_in(d, "offset", "2")
    win.commit_dialog()
    assert not doc.errors, doc.errors
    (g,) = parts_of(doc, doc.feature(f["id"]))
    lo, hi = bbox(g.shape)
    assert g.name == "Rectangle gusset 30x30x4" and (float(lo[2]), float(hi[2])) == pytest.approx((14, 18))
    # hizalama kutusu yüz de alır; ok düğmesi öteki yana çevirir (burada kenarın dışına düşer: hata gösterilir)
    win.start_feature("gusset", edit_fid=f["id"])
    d = win.dialog
    d.activate(d.fields["align_to"])
    d.handle_pick(pick("face", *sub_index(doc, face_towards(doc, parts[1], (0, 0, -1)), "face")))
    assert kinds(d.fields["align_to"]) == ["face"]
    d.widgets["flip"].click()
    d._do_preview()
    assert "off the end" in d.err.text()
    win.cancel_dialog()


# ------------------------------------------------------------------------------------------- End cap
def test_end_cap_dialog(windows):
    doc = new_doc()
    fid, (lines, _) = add_sketch(doc, polyline([(0, 0), (300, 0)]))
    _f, (bar,) = add_frame(doc, [curve(fid, lines[0])], **SHARP_TUBE)
    app, win = windows(doc)
    win.start_feature("end_cap")
    d, vp = win.dialog, win.viewport
    assert d.active_field is d.fields["faces"] and "face" in vp.select_filter
    d.handle_pick(pick("face", *sub_index(doc, face_towards(doc, bar, (1, 0, 0)), "face")))
    assert kinds(d.fields["faces"]) == ["face"]
    # tipe göre satırlar
    assert shown(d, "flip") and shown(d, "offset_flip") and not shown(d, "corner") and not shown(d, "inset")
    choose(d, "type", "rectangle")
    assert shown(d, "corner") and not shown(d, "corner_size")
    choose(d, "corner", "fillet")
    assert shown(d, "corner_size") and row(d, "corner_size").isVisibleTo(d)
    choose(d, "type", "circle")
    assert not shown(d, "corner") and not shown(d, "corner_size")
    choose(d, "type", "internal")
    assert shown(d, "inset") and not shown(d, "flip") and not shown(d, "offset_flip")
    assert not d.widgets["flip"].isVisibleTo(d) and d.widgets["_cap"].text().startswith("Internal")
    choose(d, "type", "match")
    assert d.widgets["_cap"].text() == "" and d.widgets["flip"].isVisibleTo(d)
    type_in(d, "thickness", "4")
    d.widgets["flip"].click()                                                      # kapak elemanın içine
    d._do_preview()
    assert not d.err.text()
    win.commit_dialog()
    assert not doc.errors, doc.errors
    f = next(f for f in doc.features if f["type"] == "end_cap")
    (cap,) = parts_of(doc, f)
    assert cap.name == "End cap 40x40x4" and doc.state.parts[bar.id].name == name("SHS 40x40x4", 296)
    win.start_feature("end_cap", edit_fid=f["id"])
    d = win.dialog
    assert d.widgets["flip"].isChecked() and d.widgets["type"].currentData() == "match"
    choose(d, "type", "internal")
    type_in(d, "offset", "0.5")
    type_in(d, "inset", "2")
    win.commit_dialog()
    assert not doc.errors, doc.errors
    (cap,) = parts_of(doc, doc.feature(f["id"]))
    assert cap.name == "Internal end cap 31x31x4" and doc.state.parts[bar.id].name == name("SHS 40x40x4", 300)


# ------------------------------------------------------------------------------------------- Cut list
def rect_doc():
    doc = new_doc()
    fid, (lines, _pts) = add_sketch(doc, polyline(RECT, closed=True))
    _f, parts = add_frame(doc, [curve(fid, l) for l in lines], family="shs", size_shs="40x40x3")
    return doc, parts


def header(table):
    return [table.table.horizontalHeaderItem(c).text() for c in range(table.table.columnCount())]


def cells(table, r):
    return [table.table.item(r, c).text() for c in range(table.table.columnCount())]


def test_cut_list_dialog_and_table(windows, tmp_path, monkeypatch):
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtWidgets import QMessageBox
    doc, parts = rect_doc()
    app, win = windows(doc)
    win.start_feature("cut_list")
    d = win.dialog
    assert d.widgets["all"].isChecked() and not shown(d, "frames") and not shown(d, "ov_1_column")
    assert d.widgets["_table"].text().startswith("2 rows, 4 parts")
    # + Add column override
    d.widgets["_add_override"].click()
    assert shown(d, "ov_1_column") and shown(d, "ov_1_value") and shown(d, "ov_1_all") and not shown(d, "ov_1_frames")
    type_in(d, "ov_1_column", "Material")
    type_in(d, "ov_1_value", "S355")
    d.widgets["ov_1_all"].setChecked(False)                                        # yalnızca seçilen elemanlar
    assert shown(d, "ov_1_frames") and row(d, "ov_1_frames").isVisibleTo(d)
    d.activate(d.fields["ov_1_frames"])
    d.handle_pick(pick("part", parts[0].id))
    d._sync_visibility()
    assert d.widgets["_table"].text().startswith("3 rows, 4 parts")
    d.widgets["ov_1_all"].setChecked(True)
    d.widgets["_add_override"].click()
    d.widgets["_del_override"].click()
    assert d.feature["params"]["n_overrides"] == 1 and shown(d, "_del_override")
    win.commit_dialog()
    assert not doc.errors, doc.errors
    f = next(f for f in doc.features if f["type"] == "cut_list")
    # yeni Cut list kabul edilince tablosu açılır
    t = win._cut_list_table
    assert t.isVisible() and t.fid == f["id"] and not t.which.isVisibleTo(t)
    assert header(t) == ["Item", "Qty", "Length (mm)", "Angle 1", "Angle 2", "Description", "Standard", "Material"]
    assert cells(t, 0) == ["1", "2", "440", "45°", "45°", "SHS 40x40x3", "EN 10219", "S355"]
    assert cells(t, 1)[:3] == ["2", "2", "340"] and t.summary.text() == "2 row(s), 4 part(s)"
    # sütunu taşı / gizle / göster: özellikte saklanır, geri alınabilir
    assert t.move_column("Material", -1) and header(t)[-2:] == ["Material", "Standard"]
    assert doc.feature(f["id"])["params"]["order"][-2:] == ["Material", "Standard"]
    assert not t.move_column("Item", -1) and t.move_column("Item", 1) and header(t)[:2] == ["Qty", "Item"]
    assert t.hide_column("Angle 2") and "Angle 2" not in header(t) and t.b_show.isVisibleTo(t)
    assert doc.feature(f["id"])["params"]["hidden"] == ["Angle 2"] and "hidden: Angle 2" in t.summary.text()
    assert t.text(",").splitlines()[0] == "Qty,Item,Length (mm),Angle 1,Description,Material,Standard"
    assert t.show_column("Angle 2") and "Angle 2" in header(t) and not t.b_show.isVisibleTo(t)
    doc.undo()
    assert "Angle 2" not in header(t)                                              # tablo belgeyi izler
    doc.redo()
    # kopyala ve CSV
    t.copy_table()
    assert QGuiApplication.clipboard().text() == FR.table_text(doc.state.cut_lists[f["id"]])
    path = t.export_csv(str(tmp_path / "list"))
    with open(path, encoding="utf-8") as fh:
        lines = fh.read().splitlines()
    assert path.endswith("list.csv") and lines[0].startswith("Qty,Item,Length (mm)") and len(lines) == 3
    assert lines[1] == "2,1,440,45°,45°,SHS 40x40x3,S355,EN 10219"
    # bir satıra tıklamak o satırın parçalarını seçer
    t.table.selectRow(1)
    assert sorted(pk.key[0] for pk in win.viewport.selection) == sorted([parts[1].id, parts[3].id])
    # model değişince tablo da değişir (liste, geçmişte kendinden önceki özellikleri görür)
    import copy
    frame = copy.deepcopy(next(g for g in doc.features if g["type"] == "frame"))
    frame["params"].update(size_shs="50x50x4", corner="butt")
    doc.replace_feature(frame)
    assert t.table.rowCount() == 4 and cells(t, 0) == ["1", "1", "450", "0°", "0°", "SHS 50x50x4", "S355", "EN 10219"]
    doc.undo()
    assert t.table.rowCount() == 2 and "SHS 40x40x3" in cells(t, 0)
    # Edit…: özelliğin diyaloğu açılır; seçili elemanlarla sınırlanınca tablo küçülür
    t.edit_feature()
    d = win.dialog
    assert d is not None and d.ftype == "cut_list" and not d.is_new and d.widgets["ov_1_column"].text() == "Material"
    d.widgets["all"].setChecked(False)
    assert shown(d, "frames")
    d.activate(d.fields["frames"])
    d.handle_pick(pick("part", parts[0].id))
    told = []
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: told.append(a[2])))
    assert t.hide_column("Qty") is False and "Qty" in header(t)                    # diyalog açıkken tablo değiştirmez
    assert told and "Finish or cancel" in told[0]
    win.commit_dialog()
    assert not doc.errors and t.table.rowCount() == 1 and cells(t, 0)[header(t).index("Qty")] == "1"


def test_cut_list_table_with_several_lists_and_none(windows):
    doc, parts = rect_doc()
    app, win = windows(doc)
    t = win.show_cut_list()
    assert t.table.rowCount() == 0 and "No cut list yet" in t.summary.text() and not t.b_copy.isEnabled()
    a, _ = add(doc, "cut_list")
    assert t.table.rowCount() == 2 and t.fid == a["id"] and t.b_copy.isEnabled()   # ilk liste kendiliğinden görünür
    b, _ = add(doc, "cut_list", all=False, frames=[["part", parts[0].id]])
    assert t.which.isVisibleTo(t) and t.which.count() == 2 and t.fid == a["id"]
    assert win.show_cut_list(b["id"]) is t and t.fid == b["id"] and t.table.rowCount() == 1
    t.which.setCurrentIndex(0)
    t.which.activated.emit(0)
    assert t.fid == a["id"] and t.table.rowCount() == 2
    doc.delete_features([a["id"]])
    assert t.fid == b["id"] and t.table.rowCount() == 1
    # hatalı liste: neden boş olduğu yazılır
    doc.delete_features([b["id"]])
    add(doc, "cut_list", expect_error=True, all=False)
    assert t.table.rowCount() == 0 and "Select the frames" in t.summary.text()
    t.close()
    assert win.show_cut_list() is not t                                            # kapatılınca yenisi açılır


def test_length_column_follows_the_document_unit(windows):
    doc, _parts = rect_doc()
    add(doc, "cut_list")
    app, win = windows(doc)
    t = win.show_cut_list()
    old = U.unit()
    try:
        U.set_unit("in")
        t.refresh()
        assert header(t)[2] == "Length (in)" and cells(t, 0)[2] == U.num(440.0, 2)
        assert t.text(",").splitlines()[0].split(",")[2] == "Length (in)"
    finally:
        U.set_unit(old)


# ------------------------------------------------------------------------------------------- araç çubuğu, arama, ikonlar
TOOLS = ["frame", "frame_trim", "gusset", "end_cap", "tag_profile", "cut_list", "cut_list_table"]


def test_frame_tools_are_on_the_toolbar_and_in_the_search(window):
    from PySide6.QtWidgets import QToolButton
    _app, win, _doc, _ids = window
    groups = [b.property("group") for b in win.findChildren(QToolButton) if b.property("group")]
    assert TOOLS in groups
    button = next(b for b in win.findChildren(QToolButton) if b.property("group") == TOOLS)
    assert button.property("icon_name") == "frame" and button.toolTip().startswith("Frame — ")
    assert [a.text() for a in button.menu().actions()] == ["Frame", "Frame trim", "Gusset", "End cap", "Tag profile",
                                                           "Cut list", "Cut list table"]
    button.click()                                                                 # düğme: Frame
    assert win.dialog is not None and win.dialog.ftype == "frame"
    win.cancel_dialog()
    button.menu().actions()[2].trigger()                                           # ▾ menüsünden Gusset
    assert win.dialog.ftype == "gusset" and button.property("icon_name") == "gusset"
    win.cancel_dialog()
    from freeshape.ui.palette import search_commands
    commands = win._palette_commands()
    assert set(TOOLS) <= {c.key for c in commands}
    for text, key in (("weldment", "frame"), ("frame trim", "frame_trim"), ("gusset", "gusset"),
                      ("end cap", "end_cap"), ("tag profile", "tag_profile"), ("cut list", "cut_list")):
        assert key in [c.key for c in search_commands(commands, text)][:7], text
    next(c for c in commands if c.key == "end_cap").action()
    assert win.dialog.ftype == "end_cap"


def test_frame_tools_have_their_own_icons():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from freeshape.ui import icons as I

    def image(icon_name):
        img = I.builtin_icon(icon_name, 32).pixmap(32, 32).toImage()
        return bytes(img.constBits())
    drawn = {n: image(n) for n in TOOLS}
    assert len(set(drawn.values())) == len(TOOLS)                                  # yedisi de farklı
    for n in TOOLS:
        assert n in I.BUILTIN_NAMES and drawn[n] != image("no_such_icon_" + n)     # iki harfli yedek çizim değil


def test_feature_list_offers_the_cut_list_table(windows):
    doc, _parts = rect_doc()
    f, _ = add(doc, "cut_list")
    app, win = windows(doc)
    assert win.show_cut_list(f["id"]).fid == f["id"]
    assert doc.feature(f["id"])["name"] == "Cut list 1" and doc.state.cut_lists[f["id"]]["name"] == "Cut list 1"
    doc.rename_feature(f["id"], "Saw list")
    assert win._cut_list_table.which.itemText(0) == "Saw list"
