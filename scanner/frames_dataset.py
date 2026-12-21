#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Unpack a side's cache/frames.dataset (MIRACO Plus, firmware 1.2.9.3, project version 1.3; issue #3) into the frame
files the rest of PointYoink reads: frame_000_NNNN.dph (depth), .inf (pose) and .img (color photo, when the scan has
color). The side can then be prepared and built like any scanner project.

What the file is (worked out 2026-12-12 from four sample scans, checked against the scanner's own raw_preview.ply):
  An SQLite database whose first 16 bytes say "RPAlgo_file_sys\\0" instead of "SQLite format 3\\0". It is read from a
  copy with the usual 16 bytes; the original is never changed.
  FrameRGBD(id, data): data = <I width, <I height, <I n, <I has_color> + a mask of width*height bits (bit order
  little, 1 = the pixel has depth) + n float32 depths in mm, in mask order; a scan with color has a second block of n
  values after them (not depth: it decodes as NaN). Only every second frame is kept (ids 0, 2, 4...).
  FrameColor(id, data): the color photo as JPEG (2000x1500), only on scans with color.
  FrameInfo(id, bin): bin[16:144] = the pose, 4x4 float64 row major, mm, the same convention as the MIRACO Pro's
  .inf files: it works on camera points with y and z turned (world = M @ diag(1,-1,-1,1) @ p), which fuse.py already
  does for .inf poses, so it is written to .inf as it is.
  bin[156] = which camera took the frame: 0 = Near (param/), 1 = Far (param1/).
A scan with Near and Far frames is split into two sides, one per camera, since a side has one calibration.

The newer layout (INSPIRE 2, firmware 5.3.59; FrameVersion 2, worked out 2026-12-16 from a sample scan, checked against
its raw_preview.ply to 0.4 mm) keeps one table per kind of frame data, Frame_Attr_<kind>(id, version, data):
  rgbd: <I width, <I height, <I n, 4 flag bytes, <f scale (0.1 = mm per step) + the same mask + n uint16 depths in
  scale steps (then per-point extras, not needed here).
  pose: 4 bytes + 4x4 float64 row major, mm, mapping camera points straight to the world (no y/z turn), so the .inf
  gets F @ M @ F with F = diag(1,-1,-1,1): the right side for .inf, and the whole world turned over so up is +y, as on
  a MIRACO (this world has y down, so models came out upside down).
  rgb: <I, <I, <I length + the color photo as JPEG (1280x800), red and blue swapped.
  points (laser scans): <I 4, <I n, <I 0, <I n*12+8 (the two words after it), <I, <I + n float32 xyz, mm, in the camera frame (the same frame
  the pose maps), then per-point extras. A laser frame is a few thin lines, which a depth-image build drops, so these are not read yet.
"""
import json
import os
import shutil
import sqlite3
import struct
import sys
import tempfile
import time
from pathlib import Path

import numpy as np

NAME = "frames.dataset"
MAGIC = b"RPAlgo_file_sys\x00"
SQLITE = b"SQLite format 3\x00"
SCALE = 10.0                      # .dph: depth in 0.1 mm steps, as the MIRACO writes it


def has_dataset(side):
    """True when a side keeps its frames in cache/frames.dataset and has no frame files yet."""
    cache = Path(side) / "cache"
    try: return (cache / NAME).is_file() and not any(cache.glob("*.dph"))
    except OSError: return False


def _open(path, workdir):
    """A read-only connection to a copy of the dataset with the usual SQLite header."""
    with open(path, "rb") as f:
        if f.read(16) != MAGIC: raise ValueError("not a scanner frames file")
    copy = Path(workdir) / "frames.sqlite"
    shutil.copyfile(path, copy)
    with open(copy, "r+b") as f: f.write(SQLITE)
    wal = Path(str(path) + "-wal")              # frames the scanner's app had not folded into the file yet
    if wal.is_file() and not wal.is_symlink():
        shutil.copyfile(wal, str(copy) + "-wal")
        return sqlite3.connect(str(copy))       # the copy, writable so SQLite can read its WAL; the original is untouched
    return sqlite3.connect("file:%s?mode=ro" % copy, uri=True)


def depth_image(data):
    """FrameRGBD.data -> (height, width) uint16 depth in 0.1 mm, 0 where there is none."""
    if len(data) < 16: raise ValueError("short depth frame")
    w, h, n, _color = struct.unpack_from("<4I", data)
    mask_len = (w * h + 7) // 8
    if not (16 <= w <= 8192 and 16 <= h <= 8192) or n > w * h: raise ValueError("bad depth frame size")
    body = len(data) - 16 - mask_len
    if n == 0: return np.zeros((h, w), np.uint16)
    if body <= 0 or body % n or body // n not in (4, 8): raise ValueError("depth frame does not match its own size")
    bits = np.unpackbits(np.frombuffer(data, np.uint8, mask_len, 16), bitorder="little")[: w * h].astype(bool)
    if int(bits.sum()) != n: raise ValueError("depth mask does not match its point count")
    z = np.frombuffer(data, "<f4", n, 16 + mask_len)            # the first block; a color scan's second block is not depth
    good = np.isfinite(z) & (z > 0) & (z < 65535 / SCALE)
    z = np.where(good, z, 0.0) * SCALE
    img = np.zeros(w * h, np.uint16); img[bits] = np.clip(np.rint(z), 0, 65535).astype(np.uint16)
    return img.reshape(h, w)


def depth_image_v2(data):
    """Frame_Attr_rgbd.data -> (height, width) uint16 depth in 0.1 mm, 0 where there is none."""
    if len(data) < 20: raise ValueError("short depth frame")
    w, h, n = struct.unpack_from("<3I", data); scale = struct.unpack_from("<f", data, 16)[0]
    mask_len = (w * h + 7) // 8
    if not (16 <= w <= 8192 and 16 <= h <= 8192) or n > w * h: raise ValueError("bad depth frame size")
    if not (0.001 <= scale <= 10) or len(data) < 20 + mask_len + 2 * n: raise ValueError("depth frame does not match its own size")
    bits = np.unpackbits(np.frombuffer(data, np.uint8, mask_len, 20), bitorder="little")[: w * h].astype(bool)
    if int(bits.sum()) != n: raise ValueError("depth mask does not match its point count")
    z = np.frombuffer(data, "<u2", n, 20 + mask_len).astype(np.float64) * scale * SCALE
    img = np.zeros(w * h, np.uint16); img[bits] = np.clip(np.rint(z), 0, 65535).astype(np.uint16)
    return img.reshape(h, w)


def _swap_red_blue(jpg):
    """These photos are stored with red and blue swapped (an orange face comes out blue): swap them back."""
    import cv2
    img = cv2.imdecode(np.frombuffer(jpg, np.uint8), cv2.IMREAD_COLOR)
    if img is None: return None
    ok, out = cv2.imencode(".jpg", img[:, :, ::-1], [cv2.IMWRITE_JPEG_QUALITY, 95])
    return out.tobytes() if ok else None


FLIP = np.diag([1.0, -1.0, -1.0, 1.0])


def _frames_v2(con, have):
    """(id, depth image, .inf pose, jpeg or None) for each frame of the newer layout."""
    color = "Frame_Attr_rgb" in have
    for fid, data, P in con.execute("select r.id, r.data, p.data from Frame_Attr_rgbd r join Frame_Attr_pose p on p.id = r.id order by r.id"):
        if len(P) < 132: raise ValueError("short pose record")
        M = FLIP @ np.frombuffer(P, "<f8", 16, 4).reshape(4, 4) @ FLIP      # the world turned so up is +y, as on a MIRACO
        jpg = None
        if color:
            row = con.execute("select data from Frame_Attr_rgb where id = ?", (fid,)).fetchone()
            if row and row[0] and row[0][12:14] == b"\xff\xd8": jpg = _swap_red_blue(row[0][12:])
        yield fid, depth_image_v2(data), M, jpg


def pose(info):
    """FrameInfo.bin -> (4x4 pose as the MIRACO writes it to .inf, camera index)."""
    if len(info) < 157: raise ValueError("short frame record")
    return np.frombuffer(info, "<f8", 16, 16).reshape(4, 4).astype(np.float64), info[156]


def inf_bytes(M):
    return b"\0" * 16 + struct.pack("<16d", *np.asarray(M, np.float64).reshape(-1)) + struct.pack("<16d", *np.eye(4).reshape(-1))


def _next_side_name(data, name):
    try: t = time.mktime(time.strptime(name[:14], "%m%d%Y%H%M%S"))
    except ValueError: t = None
    for k in range(1, 1000):
        cand = time.strftime("%m%d%Y%H%M%S", time.localtime(t + k)) if t is not None else "%s_far%s" % (name, "" if k == 1 else k)
        if not (data / cand).exists(): return cand
    raise ValueError("no free side name")


def _refuse_links(side):
    """Everything unpack_side reads or copies must be a real file or folder inside the side, never a link (a shared
    scan folder could point one at another place on this computer)."""
    for p in (side / "cache" / NAME, side / "property.rvproj", side / "frameFlag.json"):
        if p.is_symlink(): raise ValueError("%s is a link" % p.name)
    for name in ("param", "param1"):
        top = side / name
        if top.is_symlink(): raise ValueError("%s is a link" % name)
        for root, dirs, files in os.walk(top, followlinks=False):
            for n in dirs + files:
                if os.path.islink(os.path.join(root, n)): raise ValueError("%s contains a link" % name)


def unpack_side(side, log=print):
    """Write the frame files for one side. A Near+Far scan gets a second side for its Far frames. Returns
    {"frames": n, "sides": [side folders written], "color": bool}. Frame files go in through temporary names, so a
    stop halfway leaves no side that looks complete."""
    side = Path(side); cache = side / "cache"
    _refuse_links(side)
    work = Path(tempfile.mkdtemp(prefix=".unpack-", dir=cache))
    try:
        con = _open(cache / NAME, work)
        have = {t for (t,) in con.execute("select name from sqlite_master where type='table'")}
        if {"Frame_Attr_rgbd", "Frame_Attr_pose"} <= have: return _unpack_v2(side, con, have, work, log)
        if "Frame_Attr_points" in have: raise ValueError("laser scans are not supported yet: scan in Full Field (FFHD) mode")
        if not {"FrameRGBD", "FrameInfo"} <= have: raise ValueError("frames file has no depth or pose table")
        colors = "FrameColor" in have
        cams = {}
        for fid, info in con.execute("select id, bin from FrameInfo order by id"):
            cams.setdefault(pose(info)[1], []).append(fid)
        if not cams: raise ValueError("frames file has no frames")
        targets = {}
        for cam in sorted(cams):
            if cam not in (0, 1): raise ValueError("unknown camera %r in frames file" % cam)
            param = side / ("param" if cam == 0 else "param1")
            if not (param / "Pl.bin").is_file(): raise ValueError("calibration for the %s camera is missing" % ("Near", "Far")[cam])
            targets[cam] = param
        out_sides = {}
        first = min(targets)
        for cam in targets:            # the side keeps the first camera's frames; another camera gets a side of its own
            if cam == first and (cam == 0 or not (side / "param").is_dir() or len(targets) == 1):
                dest = side; staging = work / ("frames%d" % cam)
            else:
                dest = side.parent / _next_side_name(side.parent, side.name); staging = work / ("frames%d" % cam)
            staging.mkdir(); out_sides[cam] = (dest, staging)
        n = 0; color = False
        rows = con.execute("select r.id, r.data, i.bin from FrameRGBD r join FrameInfo i on i.id = r.id order by r.id")
        for fid, data, info in rows:
            M, cam = pose(info); dest, staging = out_sides[cam]
            name = "frame_000_%04d" % fid
            (staging / (name + ".dph")).write_bytes(depth_image(data).tobytes())
            (staging / (name + ".inf")).write_bytes(inf_bytes(M))
            if colors:
                row = con.execute("select data from FrameColor where id = ?", (fid,)).fetchone()
                if row and row[0] and row[0][:2] == b"\xff\xd8":
                    (staging / (name + ".img")).write_bytes(row[0]); color = True
            n += 1
        con.close()
        written = []
        for cam, (dest, staging) in out_sides.items():
            if dest != side:                         # a new side: the calibration of its camera and the side's own files
                (dest / "cache").mkdir(parents=True)
                shutil.copytree(targets[cam], dest / "param", symlinks=True)
                for f in ("property.rvproj", "frameFlag.json"):
                    if (side / f).is_file(): shutil.copy2(side / f, dest / f, follow_symlinks=False)
            elif cam != 0:                           # only Far frames: the side builds with the Far calibration
                if (side / "param").exists(): shutil.move(str(side / "param"), str(side / "param.near"))
                shutil.copytree(targets[cam], side / "param", symlinks=True)
            for f in sorted(staging.iterdir()): os.replace(f, dest / "cache" / f.name)
            written.append(str(dest))
        log("unpacked %s: %d frames%s into %d side%s" % (side.name, n, " with color" if color else "", len(written), "" if len(written) == 1 else "s"))
        return dict(frames=n, sides=written, color=color)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _unpack_v2(side, con, have, work, log):
    """The newer layout: one camera, the side's own param/."""
    if not (side / "param" / "Pl.bin").is_file(): raise ValueError("calibration for the camera is missing")
    staging = work / "frames"; staging.mkdir(); n = 0; color = False
    for fid, img, M, jpg in _frames_v2(con, have):
        name = "frame_000_%04d" % fid
        (staging / (name + ".dph")).write_bytes(img.tobytes())
        (staging / (name + ".inf")).write_bytes(inf_bytes(M))
        if jpg: (staging / (name + ".img")).write_bytes(jpg); color = True
        n += 1
    con.close()
    if not n: raise ValueError("frames file has no frames")
    for f in sorted(staging.iterdir()): os.replace(f, side / "cache" / f.name)
    log("unpacked %s: %d frames%s" % (side.name, n, " with color" if color else ""))
    return dict(frames=n, sides=[str(side)], color=color)


def unpack_project(project, log=print):
    """Unpack every side of a project that keeps its frames in frames.dataset. Returns [(side name, result or error)]."""
    data = Path(project) / "data"; out = []
    try: sides = sorted(p for p in data.iterdir() if p.is_dir() and not p.is_symlink())
    except OSError: return out
    for side in sides:
        if not has_dataset(side): continue
        try: out.append((side.name, unpack_side(side, log)))
        except (OSError, ValueError, sqlite3.Error, struct.error) as e: out.append((side.name, "error: %s" % e))
    return out


if __name__ == "__main__":
    for name, r in unpack_project(sys.argv[1]): print(name, json.dumps(r) if isinstance(r, dict) else r)
