"""Calibration files say which frame size they are for (MIRACO 800x600, RANGE 640x400); every reader scales from that."""
import os, struct, sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import fuse

K = (1140.0, 0.0, 395.0, 0.0, 1141.0, 301.0, 0.0, 0.0, 1.0)


def write(path, size, k=K):
    open(path, "wb").write(struct.pack("<HH", *size) + struct.pack("<9f", *k)); return str(path)


def test_miraco_file_reads_as_before(tmp_path):
    p = write(tmp_path / "Pl.bin", (800, 600))
    assert fuse.read_calib(p) == (1140.0, 1141.0, 395.0, 301.0)
    assert fuse.read_calib(p, (800, 600)) == (1140.0, 1141.0, 395.0, 301.0)
    assert fuse.read_calib(p, (400, 300)) == (570.0, 570.5, 197.5, 150.5)        # Standard accuracy frames: half size


def test_range_file_needs_no_scaling_for_its_own_frames(tmp_path):
    true = write(tmp_path / "true.bin", (640, 400), (620.0, 0, 318.0, 0, 620.0, 205.0, 0, 0, 1))
    assert fuse.read_calib(true, (640, 400)) == (620.0, 620.0, 318.0, 205.0)
    # the lab's converted sides store the same camera as an 800-wide file: both read the same
    wide = write(tmp_path / "wide.bin", (800, 500), (775.0, 0, 397.5, 0, 775.0, 256.25, 0, 0, 1))
    assert np.allclose(fuse.read_calib(wide, (640, 400)), (620.0, 620.0, 318.0, 205.0))


def test_file_without_a_size_counts_as_800x600(tmp_path):
    p = tmp_path / "Pl.bin"; p.write_bytes(struct.pack("<10f", 0.0, *K))
    assert fuse.read_calib(str(p), (400, 300)) == (570.0, 570.5, 197.5, 150.5)
    assert fuse.calib_size(b"") == (800, 600)


def test_color_camera_is_given_for_an_800x600_picture(tmp_path):
    rt = struct.pack("<12f", 1, 0, 0, 0, 1, 0, 0, 0, 1, 10, 0, 0)
    (tmp_path / "LC_RT.bin").write_bytes(rt)
    write(tmp_path / "Prgb.bin", (800, 600), (620.0, 0, 400.0, 0, 621.0, 300.0, 0, 0, 1))
    assert np.allclose(fuse.read_rgb_calib(str(tmp_path))[0], np.array((620.0, 0, 400.0, 0, 621.0, 300.0, 0, 0, 1)).reshape(3, 3))
    write(tmp_path / "Prgb.bin", (640, 400), (640.0, 0, 310.0, 0, 640.0, 210.0, 0, 0, 1))
    Kc = fuse.read_rgb_calib(str(tmp_path))[0]
    assert np.allclose(Kc, np.array((800.0, 0, 387.5, 0, 960.0, 315.0, 0, 0, 1)).reshape(3, 3))
    from scanner.color_frames import project
    uv, z = project(np.array([[0.0, 0.0, 500.0]]), (Kc, np.eye(3), np.zeros(3)), (640, 400))     # the RANGE's own picture size
    assert np.allclose(uv, [[310.0, 210.0]])                                                     # lands on its own centre


def test_size_guess_knows_the_range_frame(tmp_path):
    from register import frame_size
    cache = tmp_path / "cache"; cache.mkdir(); d = cache / "frame_000_0000.dph"; d.write_bytes(bytes(640 * 400 * 2))
    assert frame_size(str(cache), [str(d)]) == (640, 400)
