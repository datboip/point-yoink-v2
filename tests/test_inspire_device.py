"""The INSPIRE 2 on USB: told from a RANGE (same USB id) by its cameras, its 640x1024 frames split, only the lines
RevoScan sends it go out, and its 1280x1024 calibration is kept at 640x512. No scanner: made-up sysfs, stand-in stream."""
import struct, sys, time
import numpy as np
import pytest
from app2.scan import inspire_device as ide, profiles, range_device as rd, sources, usb_mode
from tests.test_range_device import camera, STREAM

INSPIRE_FORMATS = {("Y16", "640x512"), ("Y16", "640x1024"), ("Y16", "1920x512"), ("MJPG", "1280x1024"), ("YUYV", "1280x1024")}


def fake_formats(monkeypatch, table):
    monkeypatch.setattr(ide, "_formats", lambda node: table.get(node.rsplit("/", 1)[-1], set()))


def test_an_inspire_is_told_from_a_range_by_its_cameras(tmp_path, monkeypatch):
    monkeypatch.delenv("POINTYOINK_NO_DEVICE", raising=False)
    root = camera(tmp_path, 0, "110c", "Camera 1"); camera(tmp_path, 2, "110c", "Camera 2")
    fake_formats(monkeypatch, {"video0": INSPIRE_FORMATS, "video2": {("MJPG", "1280x800")}})
    assert ide.is_inspire(root) and ide.nodes(root) == {"depth": "/dev/video0", "color": "/dev/video2"}
    fake_formats(monkeypatch, {"video0": {("Y16", "640x800"), ("Y16", "640x400")}, "video2": {("MJPG", "1280x800")}})
    assert not ide.is_inspire(root) and "depth" not in ide.nodes(root)


def test_scanner_model_says_inspire2_for_the_shared_id(monkeypatch):
    monkeypatch.delenv("POINTYOINK_NO_DEVICE", raising=False)
    monkeypatch.setattr(usb_mode, "MODELS", {"110c": "range"})
    monkeypatch.setattr(ide, "is_inspire", lambda root=None: True)
    import os
    monkeypatch.setattr(os, "listdir", lambda root: ["3-3"])
    import builtins
    real = builtins.open
    def fake_open(path, *a, **k):
        if str(path).endswith("idVendor"): from io import StringIO; return StringIO("2207\n")
        if str(path).endswith("idProduct"): from io import StringIO; return StringIO("110c\n")
        return real(path, *a, **k)
    monkeypatch.setattr(builtins, "open", fake_open)
    assert usb_mode.scanner_model("/fake") == "inspire2"
    monkeypatch.setattr(ide, "is_inspire", lambda root=None: False)
    assert usb_mode.scanner_model("/fake") == "range"


def frame():
    d = np.arange(512 * 640, dtype=np.uint16).reshape(512, 640) % 4000
    ir = np.random.default_rng(1).integers(0, 255, (512, 640), np.uint8); other = 255 - ir
    def tiles(p): t = np.empty((256, 1280), np.uint8); t[:, :640] = p[0::2]; t[:, 640:] = p[1::2]; return t
    return d.tobytes() + np.vstack([tiles(ir), tiles(other)]).tobytes(), d, ir, other


def test_a_frame_splits_into_depth_and_both_infrared_pictures():
    buf, d, ir, other = frame(); assert len(buf) == ide.FRAME_BYTES == 640 * 1024 * 2
    depth, a, b = ide.split(buf)
    assert depth.shape == (512, 640) and (depth[0, :40] == 0).all() and np.array_equal(depth[1:], d[1:])
    assert np.array_equal(a, ir) and np.array_equal(b, other)


def test_only_revoscans_own_lines_go_out():
    for name, *v in ide.START + ide.STOP: assert ide.allowed(ide.setting(name, *v))
    assert ide.setting("depth_range", 250, 400) == "echo s 0x707 250 400 >/dev/rk_preisp"     # as RevoScan sends it
    assert ide.setting("projector", 1) == "echo s 0xb04 1 >/dev/rk_preisp"
    for step in range(1, 16): assert all(ide.allowed(l) for l in ide.brightness(step))
    for bad in ("echo s 0xb04 2 >/dev/rk_preisp", "echo s 0x702 1280 1024 >/dev/rk_preisp", "echo s 0x483 >/dev/rk_preisp",
                "echo s 0xb04 1 >/dev/rk_preisp; reboot", "reboot"):
        assert not ide.allowed(bad)
    with pytest.raises(rd.RangeError): ide.send(["echo s 0x48b 10 >/dev/rk_preisp"], node="/dev/null")
    assert not rd._allowed(ide.setting("projector", 1))                     # a RANGE never gets the INSPIRE's lines


def test_the_calibration_is_kept_at_the_depth_size():
    raw = struct.pack("<HH9f", 1280, 1024, 1624.5, 0, 351.9, 0, 1624.5, 497.3, 0, 0, 1)
    out = ide.scale_pl(raw); v = struct.unpack_from("<HH9f", out)
    assert v[:2] == (640, 512) and np.allclose([v[2], v[4], v[6], v[7]], [812.25, 175.95, 812.25, 248.65], atol=.01)
    assert profiles.for_calibration_size((640, 512)) is profiles.INSPIRE2
    assert profiles.for_calibration_size((640, 400)) is profiles.RANGE


def test_inspire_source_streams_and_sends_its_start_then_the_projector_off(tmp_path, monkeypatch):
    monkeypatch.setattr(sources.subprocess, "run", lambda *a, **k: pytest.fail("a MIRACO command was run"))
    buf, d, ir, other = frame(); (tmp_path / "f.raw").write_bytes(buf)
    sent = []; got = []
    s = sources.InspireSource(depth_argv=[sys.executable, "-c", STREAM, str(tmp_path / "f.raw")], colour_argv=[sys.executable, "-c", "pass"],
                              send_fn=lambda lines, node: sent.append(list(lines)))
    s.depth_dev = "/dev/fake"
    assert s.model == "inspire2" and s.size == (640, 512)
    try:
        s.start(got.append); end = time.monotonic() + 10
        while (len(got) < 4 or not sent) and time.monotonic() < end: time.sleep(.02)
        assert len(got) == 4 and got[0].depth.shape == (512, 640) and np.array_equal(got[0].irl, ir)
        assert sent[0] == [ide.setting(*x) for x in ide.START]
        assert all(ide.allowed(l) for group in sent for l in group)
    finally: s.stop(); s.join()
    assert sent[-1] == [ide.setting("projector", 0)]
