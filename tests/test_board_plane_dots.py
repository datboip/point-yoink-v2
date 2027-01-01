"""A turntable with plain dots (no rings): the board top comes from the depth on the dots. Found on a RANGE scan
(2026-11-23): Auto had taken the desk under the turntable for the base, and the 800x600 fixed in bed.read_frame kept
every RANGE side from the dot finders."""
import json
import sys
import numpy as np
import pytest
from scanner import board_plane, bed, table_plane

DOTS = np.array([[60 * np.cos(a), 60 * np.sin(a), 110.] for a in np.arange(12) * np.pi / 6])


def side(tmp_path, monkeypatch, centres, seen, saved=None):
    """A saved side whose frame k shows the scan-frame points seen(k) as dots with depth; no ringed marks anywhere."""
    monkeypatch.setitem(sys.modules, 'bed', bed); monkeypatch.setitem(sys.modules, 'table_plane', table_plane)
    (tmp_path / 'cache').mkdir(); (tmp_path / 'param').mkdir()
    (tmp_path / 'cache/pointyoink_register_pose.pose').touch(); (tmp_path / 'param/Pl.bin').touch()
    if saved: (tmp_path / 'table_plane.json').write_text(json.dumps(saved))
    poses = {}
    for k, c in enumerate(centres): poses[(0, k)] = np.eye(4); poses[(0, k)][:3, 3] = c
    monkeypatch.setattr(table_plane, 'F', np.eye(4))
    monkeypatch.setattr(bed, '_side_io', lambda _: (None, poses))
    monkeypatch.setattr(bed, 'read_frame', lambda _side, key: (key[1], np.zeros((2, 2))))
    monkeypatch.setattr(bed, 'detect_marks', lambda *a, **kw: (np.zeros((0, 6)), np.zeros(0, bool)))
    monkeypatch.setattr(bed, 'detect_dots', lambda *a, **kw: None)
    monkeypatch.setattr(bed, 'dot_depth_points', lambda k, cal, dots: seen(k) - centres[k])
    return tmp_path


def circle(n=120, radius=300., height=400.):
    a = np.linspace(0, 2 * np.pi, n, endpoint=False)
    return np.column_stack((radius * np.cos(a), radius * np.sin(a), np.full(n, height)))


def test_plain_dots_give_the_turntable_top_not_the_desk_under_it(tmp_path, monkeypatch):
    rng = np.random.default_rng(1)
    glints = lambda k: np.column_stack((rng.uniform(-30, 30, (3, 2)), rng.uniform(130, 160, 3)))       # on the part, never twice at one place
    folder = side(tmp_path, monkeypatch, circle(), lambda k: np.vstack((DOTS + rng.normal(0, .2, DOTS.shape), glints(k))),
                  saved=dict(n=[0, 0, 1], d=0., tilt_deg=0., points=5000))                             # Auto: the desk, 110 mm low
    plane, audit = board_plane.recover(folder)
    assert plane is not None and plane['source'] == board_plane.DOT_SOURCE and board_plane.supported(plane)
    assert abs(plane['d'] - 110) < .3 and np.degrees(np.arccos(plane['n'][2])) < .3
    assert audit['fit']['places'] == 12 and audit['heldout']['supported_frame_share'] == 1


def test_dots_without_one_level_are_refused(tmp_path, monkeypatch):
    rng = np.random.default_rng(2)
    folder = side(tmp_path, monkeypatch, circle(), lambda k: DOTS + rng.normal(0, [0, 0, 4.], DOTS.shape))
    plane, audit = board_plane.recover(folder)
    assert plane is None and audit['dots']['reliable'] is False


def test_a_part_scanned_by_hand_gets_no_dot_plane(tmp_path, monkeypatch):
    folder = side(tmp_path, monkeypatch, np.tile([300., 0, 400.], (120, 1)), lambda k: DOTS)
    plane, audit = board_plane.recover(folder)
    assert plane is None and audit['dots']['reason'] == 'the camera did not circle the part'


def test_a_ringed_plane_must_still_pass_its_own_rule():
    plane = dict(n=[0, 0, 1.], d=1., source=board_plane.SOURCE, provenance=dict(version=1, fit=dict(frames_with_three_dots=40, places=12,
                 span_mm=120, rms_mm=.2, tilt_deg=.1), heldout=dict(marker_frames=40, supported_frame_share=1.)))
    assert not board_plane.supported(plane)
    assert board_plane.supported(dict(plane, source=board_plane.DOT_SOURCE))


@pytest.mark.parametrize('width,height', [(800, 600), (640, 400)])
def test_saved_frames_are_read_in_their_own_size(tmp_path, width, height):
    (tmp_path / 'cache').mkdir()
    (tmp_path / 'cache/frame_000_0003.dph').write_bytes(np.arange(width * height, dtype=np.uint16).tobytes())
    (tmp_path / 'cache/frame_000_0003.irl').write_bytes(np.full(width * height, 7, np.uint8).tobytes())
    d, ir = bed.read_frame(str(tmp_path), (0, 3))
    assert d.shape == ir.shape == (height, width) and d[1, 0] == width % 65536 and ir[-1, -1] == 7


def test_saved_frames_of_640_by_512_are_read_at_their_size(tmp_path):
    from scanner import bed
    (tmp_path / "cache").mkdir(); f = tmp_path / "cache/frame_000_0001"
    f.with_suffix(".dph").write_bytes(np.zeros(640 * 512, np.uint16).tobytes()); f.with_suffix(".irl").write_bytes(bytes(640 * 512))
    d, ir = bed.read_frame(str(tmp_path), (0, 1)); assert d.shape == ir.shape == (512, 640)
