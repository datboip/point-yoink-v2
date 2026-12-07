# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Export window shows the model as the file is written, and the timelapse window a sketch of a frame (user,
2026-12-03: "still need to improve this ui with like a preview")."""
import io, os, tempfile
from pathlib import Path
os.environ["POINTYOINK_CONFIG"] = str(Path(tempfile.mkdtemp(prefix="pointyoink-prev-")) / "config.json")
os.environ["POINTYOINK_NO_DEVICE"] = "1"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import numpy as np
from PIL import Image
from app2.builder import export_model as X


def box_ply(tmp, size=(10.0, 20.0, 30.0)):
    """A closed box, w x d x h mm, as a mesh PLY."""
    from stages import plyio
    w, d, h = size
    V = np.array([[x, y, z] for x in (0, w) for y in (0, d) for z in (0, h)], np.float32)
    F = np.array([[0, 1, 3], [0, 3, 2], [4, 6, 7], [4, 7, 5], [0, 4, 5], [0, 5, 1], [2, 3, 7], [2, 7, 6], [0, 2, 6], [0, 6, 4], [1, 5, 7], [1, 7, 3]], np.int64)
    p = str(Path(tmp) / "model.ply"); plyio.write_mesh(p, V, F, None); return p


def test_size_and_picture_are_of_the_turned_model(tmp_path):
    ply = box_ply(tmp_path)
    flat = X.as_written(ply); assert flat["text"] == "10.0 x 20.0 x 30.0 mm"
    R = np.array([[1, 0, 0], [0, 0, -1], [0, 1, 0]], float)                # laid on its side: the 30 mm edge is depth now
    turned = X.as_written(ply, R); assert turned["text"] == "10.0 x 30.0 x 20.0 mm"
    # the same numbers as the file Export writes with that orientation
    tmp = X.orient_ply(ply, R)
    try: assert X.model_dims(tmp)["text"] == turned["text"]
    finally: os.remove(tmp)
    a, b = (np.asarray(Image.open(io.BytesIO(r["png"])).convert("L"), int) for r in (flat, turned))
    assert a.shape == (320, 320) and (a > 60).sum() > 500                  # the model is drawn
    assert np.abs(a - b).sum() > 10000                                      # and drawn differently when turned


def test_a_model_without_faces_is_measured_not_drawn(tmp_path):
    from stages import plyio
    p = str(tmp_path / "points.ply"); plyio.write_mesh(p, np.array([[0, 0, 0], [5, 6, 7]], np.float32), np.zeros((0, 3), np.int64), None)
    r = X.as_written(p); assert r["png"] is None and r["text"] == "5.0 x 6.0 x 7.0 mm"


def test_the_export_window_shows_the_picture_when_there_is_room():
    from PySide6.QtWidgets import QApplication, QWidget
    from app2.qt import theme, export_sheet as ES, build_words as W
    app = QApplication.instance() or QApplication([]); theme.install(app)
    host = QWidget(); host.resize(1400, 900); host.show()
    d = ES.ExportDialog(host); d.present(["stl"], "stl"); app.processEvents()
    assert d.side.isVisible() and d.width() == ES.WIDE and d.picture.text() == W.EXPORT_SHEET["picture_wait"]
    buf = io.BytesIO(); Image.new("RGB", (320, 320), (200, 10, 10)).save(buf, format="PNG")
    d.set_picture(buf.getvalue()); assert not d.picture.pixmap().isNull() and d.picture.pixmap().width() == ES.PICTURE
    d.set_picture(b"", W.EXPORT_SHEET["picture_big"]); assert d.picture.text() == W.EXPORT_SHEET["picture_big"]
    from PySide6.QtCore import QPoint
    y = lambda w: w.mapTo(d, QPoint(0, 0)).y()
    assert y(d.picture) + d.picture.height() <= y(d.picture_note) and y(d.picture_note) + d.picture_note.height() <= y(d.ok_b)   # the note is under the picture, not over it
    host.resize(700, 900); app.processEvents(); d._place()
    assert not d.side.isVisible() and d.width() <= ES.WIDTH              # a narrow window keeps the choices, without the picture
    host.close()


def test_the_timelapse_sketch_follows_the_choices(tmp_path):
    from app2.scan import timelapse as TL
    pic = tmp_path / "p.png"; im = Image.new("RGB", (560, 320), (13, 15, 20)); im.paste((180, 180, 190), (200, 100, 360, 220)); im.save(pic)
    plain = np.asarray(TL.frame_sketch(str(pic), "model", False), int); marked = np.asarray(TL.frame_sketch(str(pic), "model", True), int)
    assert plain.shape == (360, 640, 3)
    diff = np.argwhere(np.abs(plain - marked).sum(2) > 0)
    assert len(diff) and diff[:, 0].min() > 360 * .8 and diff[:, 1].max() < 640 * .4          # the mark: bottom left only
    both = np.asarray(TL.frame_sketch(str(pic), "camera+model", False), int)
    assert (both[180, 480] > 150).all() and not (both[180, 160] > 150).any()                 # the model is in the right half
    assert TL.frame_sketch(None, "model", True).size == (640, 360)                         # no picture yet: still a sketch


def test_the_timelapse_window_shows_the_sketch_and_the_clip_size(tmp_path):
    from PySide6.QtWidgets import QApplication, QWidget
    from app2.qt import theme, timelapse_sheet as TS
    app = QApplication.instance() or QApplication([]); theme.install(app)
    host = QWidget(); host.resize(1400, 900); host.show()
    d = TS.TimelapseSheet(host); d.present(str(tmp_path), 2, formats=("mp4", "gif")); app.processEvents()
    assert d.side.isVisible() and d.width() == TS.WIDE and not d.sketch.pixmap().isNull()
    assert d.facts.text() == "1280 x 720, 8 s, MP4"
    d.pick("format", "gif"); d.pick("length", 15); assert d.facts.text() == "852 x 480, 15 s, GIF"       # the size the clip is really made at (even sides)
    before = d.sketch.pixmap().toImage(); d.mark.setChecked(not d.mark.isChecked()); assert d.sketch.pixmap().toImage() != before
    for b in d.seg["layout"].values():                                    # the picked one is bold: nothing cut off
        b.setChecked(True); f = b.font(); f.setBold(True)
        from PySide6.QtGui import QFontMetrics
        assert QFontMetrics(f).horizontalAdvance(b.text()) + 16 <= b.width(), b.text()
    host.resize(700, 900); app.processEvents(); d._place(); assert not d.side.isVisible() and d.width() <= TS.WIDTH
    host.close()


def test_model_file_and_scan_timelapse_are_one_switch_under_the_title(tmp_path):
    """2026-12-03: "scan timelapse is just an afterthought button need a better place for it": it was a small link in the
    Export window's corner. Both windows carry the same two-way switch now."""
    from PySide6.QtWidgets import QApplication, QWidget
    from app2.qt import theme, export_sheet as ES, timelapse_sheet as TS
    app = QApplication.instance() or QApplication([]); theme.install(app)
    host = QWidget(); host.resize(1400, 900); host.show()
    e = ES.ExportDialog(host); e.present(["stl"], "stl"); went = []; e.timelapse.connect(lambda: went.append("timelapse"))
    assert [b.text() for b in e.kind_b.values()] == ["Model file", "Scan timelapse"] and e.kind_b["model"].isChecked()
    assert e.kind_b["timelapse"].mapTo(e, e.kind_b["timelapse"].rect().topLeft()).y() < e.fmt_b["stl"].mapTo(e, e.fmt_b["stl"].rect().topLeft()).y()   # above the choices
    e.kind_b["timelapse"].click(); assert went == ["timelapse"] and e.kind_b["model"].isChecked()      # this window stays the model one
    e.close_sheet()
    t = TS.TimelapseSheet(host); export_size = (e.width(), e.height()); t.present(str(tmp_path), 1, formats=("mp4", "gif")); t.model.connect(lambda: went.append("model"))
    app.processEvents(); assert (t.width(), t.height()) == export_size == (ES.WIDE, ES.HEIGHT) and t.pos() == e.pos()      # one size and place: no jump on the switch
    assert t.layout().sizeHint().height() <= ES.HEIGHT and e.layout().sizeHint().height() <= ES.HEIGHT                 # and both fit in it
    assert [b.text() for b in t.kind_b.values()] == ["Model file", "Scan timelapse"] and t.kind_b["timelapse"].isChecked()
    t._running(True); assert not t.kind_b["model"].isEnabled(); t._running(False)      # not while a clip is being made
    t.kind_b["model"].click(); assert went == ["timelapse", "model"] and not t.isVisible()
    host.close()
