"""MIRACO Plus scans keep a side's frames in cache/frames.dataset (issue #3): Prepare writes them out as the frame files
Build reads (.dph depth, .inf pose, .img photo), a Near+Far scan becomes two sides, and the original file is left as is."""
import json
import os
import sqlite3
import struct
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scanner import frames_dataset as FD
from scanner.adopt_device_scan import adopt_project, needs_preparation

W, H = 800, 600
JPEG = b"\xff\xd8\xff\xe0" + b"\0" * 60 + b"\xff\xd9"


def depth_blob(z_mm, color):
    """The FrameRGBD layout: header, little-endian bit mask, the depths, and on color scans a second block of the same size."""
    flat = z_mm.reshape(-1); mask = flat > 0
    head = struct.pack("<4I", W, H, int(mask.sum()), 1 if color else 0)
    bits = np.packbits(mask, bitorder="little").tobytes()
    vals = flat[mask].astype("<f4")
    recs = vals.tobytes() + (np.full(len(vals), np.nan, "<f4").tobytes() if color else b"")   # color: a second block
    return head + bits + recs


def info_blob(M, cam):
    b = bytearray(16) + struct.pack("<16d", *np.asarray(M, float).reshape(-1)) + bytearray(40)
    b[156] = cam
    return bytes(b)


def make_side(root, name="20261212_090546", frames=((0, 0), (2, 0)), color=True, far=False):
    side = root / "data" / name; cache = side / "cache"; cache.mkdir(parents=True)
    for p in ("param",) + (("param1",) if far else ()):
        (side / p).mkdir(); (side / p / "Pl.bin").write_bytes(struct.pack("<10f", 0, 2281.6, 0, 384.2, 0, 2281.6, 660.0, 0, 0, 1))
    (side / "property.rvproj").write_text(json.dumps({"version": "1.3", "vf_count": 2 * len(frames)}))
    db = cache / "frames.dataset"
    con = sqlite3.connect(db)
    con.execute("CREATE TABLE FrameVersion (version INTEGER PRIMARY KEY)"); con.execute("INSERT INTO FrameVersion VALUES (1)")
    con.execute("CREATE TABLE FrameRGBD (id INTEGER PRIMARY KEY,version INT,type INT,width INT,height INT,data BLOB,weights BLOB)")
    con.execute("CREATE TABLE FrameColor (id INTEGER PRIMARY KEY,version INT,type INT,width INT,height INT,channel INT,data BLOB)")
    con.execute("CREATE TABLE FrameInfo (id INTEGER PRIMARY KEY,version INT,seqId INT,droped INT,gapRGB INT,pose BLOB,optimized INT,markerCount INT,markerData BLOB,bin BLOB )")
    for fid, cam in frames:
        z = np.zeros((H, W), np.float32); z[100:200, 300:500] = 200.0 + fid + np.arange(200) / 10.0; z[150, 400] = np.nan
        M = np.eye(4); M[0, 3] = 5.0 * fid
        con.execute("INSERT INTO FrameRGBD (id,version,type,width,height,data) VALUES (?,0,1,?,?,?)", (fid, W, H, depth_blob(z, color)))
        con.execute("INSERT INTO FrameInfo (id,version,bin) VALUES (?,0,?)", (fid, info_blob(M, cam)))
        if color: con.execute("INSERT INTO FrameColor (id,version,type,width,height,channel,data) VALUES (?,0,1,2000,1500,4,?)", (fid, JPEG))
    con.commit(); con.close()
    with open(db, "r+b") as f: f.write(FD.MAGIC)                    # as the scanner writes it
    return side


def test_frames_come_out_as_the_files_build_reads(tmp_path):
    side = make_side(tmp_path)
    before = (side / "cache" / "frames.dataset").read_bytes()
    assert FD.has_dataset(side) and needs_preparation(tmp_path)
    r = FD.unpack_side(side, log=lambda *a: None)
    assert r["frames"] == 2 and r["color"] and r["sides"] == [str(side)]
    d = np.frombuffer((side / "cache" / "frame_000_0002.dph").read_bytes(), np.uint16).reshape(H, W)
    assert d[120, 350] == 2070 and d[199, 499] == 2219 and d[0, 0] == 0 and d[150, 400] == 0   # mm in 0.1 mm steps, each pixel its own
    inf = (side / "cache" / "frame_000_0002.inf").read_bytes()
    assert len(inf) == 272 and struct.unpack_from("<16d", inf, 16)[3] == 10.0  # the pose as stored, translation in mm
    assert (side / "cache" / "frame_000_0000.img").read_bytes() == JPEG
    assert (side / "cache" / "frames.dataset").read_bytes() == before        # the original is never changed
    assert not FD.has_dataset(side) and not [p for p in (side / "cache").iterdir() if p.name.startswith(".unpack")]


def test_prepare_unpacks_and_a_near_far_scan_becomes_two_sides(tmp_path):
    make_side(tmp_path, frames=((0, 0), (2, 0), (4, 1), (6, 1)), color=False, far=True)
    r = adopt_project(tmp_path)
    assert r["status"] == "prepared" and [s["frames"] for s in r["sides"]] == [2, 2]
    near, far = sorted((tmp_path / "data").iterdir())
    assert (far / "param" / "Pl.bin").read_bytes() == (near / "param1" / "Pl.bin").read_bytes()   # Far frames use Far calibration
    assert sorted(p.name for p in (far / "cache").glob("*.dph")) == ["frame_000_0004.dph", "frame_000_0006.dph"]
    assert (near / "cache" / "pointyoink_track.json").is_file() and (far / "cache" / "pointyoink_track.json").is_file()


def test_the_project_goes_through_prepare(tmp_path):
    from app2.imported_projects import imported_project
    make_side(tmp_path)
    assert imported_project(tmp_path) == ("raw_only", [])


def test_a_damaged_file_is_said_plainly_and_nothing_is_written(tmp_path):
    side = make_side(tmp_path)
    (side / "cache" / "frames.dataset").write_bytes(b"not a frames file at all, just junk" * 10)
    with pytest.raises(ValueError, match="could not read the scan frames"): adopt_project(tmp_path)
    assert not list((side / "cache").glob("*.dph"))


def test_a_side_with_a_linked_calibration_or_file_is_refused(tmp_path):
    outside = tmp_path / "outside"; outside.mkdir(); (outside / "secret.txt").write_text("private")
    side = make_side(tmp_path / "a", far=True)
    (side / "param1" / "extra.bin").symlink_to(outside / "secret.txt")             # a link inside the Far calibration
    with pytest.raises(ValueError, match="could not read the scan frames"): adopt_project(tmp_path / "a")
    assert not list((side / "cache").glob("*.dph")) and not (side.parent / (side.name + "_far")).exists()
    side = make_side(tmp_path / "b")
    (side / "frameFlag.json").symlink_to(outside / "secret.txt")
    with pytest.raises(ValueError, match="frameFlag.json is a link"): FD.unpack_side(side, log=lambda *a: None)


def make_side_v2(root, name="20261215233636", n=2, laser=False):
    """The newer layout (INSPIRE 2): Frame_Attr_<kind> tables, uint16 depth with a scale, a pose with no y/z turn."""
    import cv2
    side = root / "data" / name; cache = side / "cache"; cache.mkdir(parents=True); (side / "param").mkdir()
    (side / "param" / "Pl.bin").write_bytes(struct.pack("<HH9f", 1280, 1024, 1624.5, 0, 351.9, 0, 1624.5, 497.3, 0, 0, 1))
    db = cache / "frames.dataset"; con = sqlite3.connect(db)
    con.execute("CREATE TABLE FrameVersion (version INTEGER PRIMARY KEY)"); con.execute("INSERT INTO FrameVersion VALUES (2)")
    kinds = ("info", "pose", "points") if laser else ("info", "pose", "rgb", "rgbd")
    for k in kinds: con.execute("CREATE TABLE Frame_Attr_%s (id INTEGER PRIMARY KEY,version INT,data BLOB)" % k)
    img = np.zeros((8, 8, 3), np.uint8); img[..., 2] = 255                 # stored: pure "red" in cv2's BGR = blue in the scene
    jpg = cv2.imencode(".jpg", img)[1].tobytes()
    for fid in range(n):
        z = np.zeros((512, 640), np.uint16); z[100:110, 200:220] = 2500 + fid; mask = z.reshape(-1) > 0
        vals = z.reshape(-1)[mask]
        blob = struct.pack("<3I", 640, 512, int(mask.sum())) + b"\x01\x00\x04\x00" + struct.pack("<f", 0.1)
        blob += np.packbits(mask, bitorder="little").tobytes() + vals.astype("<u2").tobytes() + bytes(3 * len(vals))
        M = np.eye(4); M[0, 3] = 7.0
        con.execute("INSERT INTO Frame_Attr_pose VALUES (?,1,?)", (fid, b"\x01\0\0\0" + struct.pack("<16d", *M.reshape(-1))))
        if not laser:
            con.execute("INSERT INTO Frame_Attr_rgbd VALUES (?,1,?)", (fid, blob))
            con.execute("INSERT INTO Frame_Attr_rgb VALUES (?,1,?)", (fid, struct.pack("<3I", 1, 0, len(jpg)) + jpg))
    con.commit(); con.close()
    with open(db, "r+b") as f: f.write(FD.MAGIC)
    return side


def test_the_newer_layout_unpacks_with_its_depth_scale_pose_and_colors(tmp_path):
    import cv2
    side = make_side_v2(tmp_path)
    r = FD.unpack_side(side, log=lambda *a: None)
    assert r["frames"] == 2 and r["color"]
    d = np.frombuffer((side / "cache" / "frame_000_0001.dph").read_bytes(), np.uint16).reshape(512, 640)
    assert d[105, 210] == 2501 and d[0, 0] == 0                         # 0.1 mm steps, as stored with scale 0.1
    M = np.array(struct.unpack_from("<16d", (side / "cache" / "frame_000_0000.inf").read_bytes(), 16)).reshape(4, 4)
    assert np.allclose(M, np.eye(4) + np.array([[0, 0, 0, 7]] + [[0] * 4] * 3))   # F @ M @ F: .inf convention, world turned up
    px = cv2.imdecode(np.frombuffer((side / "cache" / "frame_000_0000.img").read_bytes(), np.uint8), cv2.IMREAD_COLOR)
    assert px[4, 4, 0] > 200 and px[4, 4, 2] < 50                        # red and blue swapped back


def test_a_laser_scan_in_the_newer_layout_is_refused_plainly(tmp_path):
    side = make_side_v2(tmp_path, laser=True)
    with pytest.raises(ValueError, match="laser"): FD.unpack_side(side, log=lambda *a: None)
    assert not list((side / "cache").glob("frame_*"))
