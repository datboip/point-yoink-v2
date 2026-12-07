# SPDX-License-Identifier: AGPL-3.0-or-later
"""A color photo that was cut off while saving must not fail a build: that frame goes without color."""
import sys
from pathlib import Path
import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scanner"))
import color_frames


def test_cut_off_photo_reads_as_no_photo(tmp_path):
    good = tmp_path / "frame_000_0001.img"; Image.fromarray(np.full((60, 80, 3), 120, np.uint8)).save(good, "JPEG")
    whole = good.read_bytes()
    cut = tmp_path / "frame_000_0002.img"; cut.write_bytes(whole[:212])          # the size the real damaged one had
    junk = tmp_path / "frame_000_0003.img"; junk.write_bytes(b"not a picture")
    assert color_frames.read_rgb(str(good.with_suffix(".dph")), half=False).shape == (60, 80, 3)
    assert color_frames.read_rgb(str(cut.with_suffix(".dph"))) is None
    assert color_frames.read_rgb(str(junk.with_suffix(".dph"))) is None
    assert color_frames.read_rgb(str(tmp_path / "frame_000_0004.dph")) is None    # no photo at all


def test_damaged_photos_are_counted_and_said_in_plain_words(tmp_path):
    # still open on 2026-12-02: the build skipped the photo but never said so
    good = tmp_path / "frame_000_0001.img"; Image.fromarray(np.full((60, 80, 3), 120, np.uint8)).save(good, "JPEG")
    whole = good.read_bytes()
    (tmp_path / "frame_000_0002.img").write_bytes(whole[:212])
    (tmp_path / "frame_000_0003.img").write_bytes(whole[:-2])                    # only the end is missing
    assert not color_frames.photo_cut_off(str(good))
    assert color_frames.photo_cut_off(str(tmp_path / "frame_000_0002.img")) and color_frames.photo_cut_off(str(tmp_path / "frame_000_0003.img"))
    assert not color_frames.photo_cut_off(str(tmp_path / "frame_000_0009.img"))  # no photo is not a damaged photo
    assert color_frames.damaged_words(0) == ""
    assert color_frames.damaged_words(1) == "1 color picture was damaged and left out"
    assert color_frames.damaged_words(3) == "3 color pictures were damaged and left out"


def test_paint_reports_how_many_photos_were_damaged(tmp_path, monkeypatch):
    import open3d as o3d
    cache = tmp_path / "side" / "cache"; cache.mkdir(parents=True)
    picture = Image.fromarray(np.full((32, 32, 3), 150, np.uint8))
    jobs = []
    for k in range(6):
        dph = cache / ("frame_000_%04d.dph" % k); np.full(32 * 32, 2000, np.uint16).tofile(dph)
        img = dph.with_suffix(".img"); picture.save(img, "JPEG")
        if k in (1, 4): img.write_bytes(img.read_bytes()[:150])                  # two cut off while saving
        if k == 5: img.unlink()                                                  # one frame has no photo: not counted as damaged
        jobs.append((str(dph), {}, None, (30.0, 30.0, 16.0, 16.0), None, (32, 32), False, None))
    monkeypatch.setattr(color_frames, "calibration", lambda _dph: (np.array([[30.0, 0, 16], [0, 30.0, 16], [0, 0, 1]]), np.eye(3), np.zeros(3)))
    import fuse
    monkeypatch.setattr(fuse, "read_pose", lambda _inf: np.eye(4)); [Path(j[0]).with_suffix(".inf").write_text("") for j in jobs]
    mesh = o3d.geometry.TriangleMesh(); mesh.vertices = o3d.utility.Vector3dVector(np.array([[0, 0, 200.0], [5, 0, 200.0], [0, 5, 200.0]]))
    mesh.triangles = o3d.utility.Vector3iVector(np.array([[0, 1, 2]])); mesh.compute_vertex_normals()
    stats = color_frames.paint(mesh, jobs)
    assert stats["damaged"] == 2                                                 # and the build went on


def test_the_fusion_step_warns_about_damaged_photos():
    from scanner.stages.methods.fusion_events import _FusionBackend
    warns = []; ctx = type("Ctx", (), {"warn": lambda self, text: warns.append(text)})()
    b = _FusionBackend(); b.on_line('STAGE device {"device": "CUDA:0"}'); b.on_line('STAGE color_done {"damaged": 3, "frames": 117}')
    stats = b.stats(ctx, True)
    assert warns == ["3 color pictures were damaged and left out"] and stats["color_damaged"] == 3
    warns.clear(); b = _FusionBackend(); b.on_line('STAGE device {"device": "CUDA:0"}'); b.on_line('STAGE color_done {"damaged": 0, "frames": 120}')
    assert "color_damaged" not in b.stats(ctx, True) and warns == []


def test_the_done_notice_says_photos_were_left_out():
    import os
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from types import SimpleNamespace as NS
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from app2.qt import build_step as B
    notes = []
    nodes = {"side.fuse@1": {"state": "warn", "warn": ["3 color pictures were damaged and left out"]}, "side.keep@1": {"state": "done"}}
    p = NS(prog=NS(done=True, model=None, failed=None, nodes=nodes), run_mine=NS(publish=False, done_text=lambda prog: "Side built in 0:34"),
           _stopped=False, _queued=None, stopping=False, _drop_host=lambda: None, _ensure_host=lambda **kw: None, _refresh_all=lambda: None,
           show_built=lambda: None, notice=lambda t, **k: notes.append(t), check=NS(forget_seen=lambda: None), running=lambda: False)
    B.BuildStepPage._run_ended(p)
    assert notes == ["Side built in 0:34\n3 color pictures were damaged and left out."]
