"""The RANGE on USB: found by its USB identity, its frames split, only its own tested settings sent, and nothing made
for the MIRACO ever sent to it. No scanner needed: sysfs is a folder made by the test and the stream is a stand-in."""
import os, struct, sys, time
import numpy as np
import pytest
from app2.scan import range_device as rd, sources, usb_mode


def camera(tmp_path, n, product, name, index=0, usb="3-3"):
    """A camera node in a made-up sysfs: v4l/videoN -> usb/<usb>/<usb>:1.<n>, the USB device holding the ids."""
    dev = tmp_path / "usb" / usb; part = dev / ("%s:1.%d" % (usb, n)); part.mkdir(parents=True, exist_ok=True)
    (dev / "idVendor").write_text("2207\n"); (dev / "idProduct").write_text(product + "\n")
    node = tmp_path / "v4l" / ("video%d" % n); node.mkdir(parents=True)
    (node / "index").write_text("%d\n" % index); (node / "name").write_text(name + "\n"); os.symlink(part, node / "device")
    return str(tmp_path / "v4l")


def test_a_range_is_told_from_a_miraco_by_its_usb_identity(tmp_path, monkeypatch):
    monkeypatch.delenv("POINTYOINK_NO_DEVICE", raising=False)
    root = camera(tmp_path, 0, "110c", "Depth Camera"); camera(tmp_path, 1, "110c", "Depth Camera", index=1)
    camera(tmp_path, 2, "110c", "RGB Camera"); camera(tmp_path, 4, "0005", "MIRACO", usb="5-1")
    assert usb_mode.camera_model("/dev/video0", root) == "range" and usb_mode.camera_model("/dev/video4", root) == "miraco"
    assert usb_mode.camera_model("/dev/video9", root) is None
    assert rd.nodes(root) == {"depth": "/dev/video0", "color": "/dev/video2"}
    usb = str(tmp_path / "usb")
    assert usb_mode.scanner_model(usb) == "miraco"                       # both plugged in: the MIRACO first
    (tmp_path / "usb" / "5-1" / "idProduct").write_text("ffff\n"); assert usb_mode.scanner_model(usb) == "range"
    monkeypatch.setenv("POINTYOINK_NO_DEVICE", "1")
    assert rd.nodes(root) == {} and usb_mode.scanner_model(usb) is None


def frame():
    """A Y16 640x800 frame as the scanner sends it: depth on top, the two infrared pictures woven below."""
    d = np.full((400, 640), 6000, np.uint16); d[0, :12] = 65535; d[200, 300] = 1234
    ir = np.arange(400, dtype=np.uint8)[:, None].repeat(640, 1); other = 255 - ir
    tiles = np.empty((400, 1280), np.uint8)
    tiles[:200, :640], tiles[:200, 640:] = ir[0::2], ir[1::2]; tiles[200:, :640], tiles[200:, 640:] = other[0::2], other[1::2]
    return d.tobytes() + tiles.tobytes(), ir, other


def test_one_frame_splits_into_depth_and_two_infrared_pictures():
    buf, ir, other = frame(); assert len(buf) == rd.FRAME_BYTES
    d, a, b = rd.split(buf)
    assert d.shape == (400, 640) and d[200, 300] == 1234 and not d[0, :40].any() and d[0, 40] == 6000     # counters cleared
    assert np.array_equal(a, ir) and np.array_equal(b, other)
    f = sources.split_range(buf, 1.5, 7)
    assert f.t == 1.5 and f.seq == 7 and np.array_equal(f.irl, ir) and np.array_equal(f.irr, other)


def test_only_known_settings_inside_their_limits_are_made_and_sent(monkeypatch):
    assert rd.setting("gain", 56) == "echo s 0x903 56 >/dev/rk_preisp"
    assert rd.setting("gain", 9999) == "echo s 0x903 200 >/dev/rk_preisp"                      # held inside the limits
    assert rd.setting("depth_range", 300, 1500) == "echo s 0x707 300 1500 >/dev/rk_preisp"
    with pytest.raises(Exception): rd.setting("laser", 1)
    monkeypatch.setattr(rd, "_open", lambda node: pytest.fail("the scanner was opened"))
    for bad in ("echo s 0xb02 1 >/dev/rk_preisp", "i2cset -y 1 0x10 0", rd.setting("gain", 56) + "; reboot"):
        with pytest.raises(rd.RangeError): rd.send([rd.setting("gain", 56), bad], "/dev/video0")
    monkeypatch.undo(); monkeypatch.setenv("POINTYOINK_NO_DEVICE", "1")                      # the real open again
    with pytest.raises(rd.RangeError): rd.send([rd.setting("gain", 56)], "/dev/video0")


def test_a_calibration_is_checked_before_it_is_kept():
    k = (500.0, 0, 320, 0, 500.0, 200, 0, 0, 1)
    good = {"Pl.bin": struct.pack("<HH9f", 640, 400, *k), "Prgb.bin": struct.pack("<HH9f", 1280, 800, *k),
            "LC_RT.bin": struct.pack("<12f", *range(12)), "Distort.bin": bytes(20)}
    rd.check_calibration(good)
    for name, data in (("Pl.bin", struct.pack("<HH9f", 800, 600, *k)), ("Prgb.bin", good["Prgb.bin"][:30]),
                       ("LC_RT.bin", struct.pack("<12f", *([float("nan")] * 12)))):
        with pytest.raises(rd.RangeError): rd.check_calibration(dict(good, **{name: data}))


def test_miraco_settings_never_go_to_a_range(monkeypatch):
    monkeypatch.delenv("POINTYOINK_NO_DEVICE", raising=False)
    sent = []
    monkeypatch.setattr(sources.subprocess, "run", lambda *a, **k: sent.append(a))
    monkeypatch.setattr(sources, "set_fill_led", lambda on, node=None: sent.append(on))
    monkeypatch.setattr(sources, "miraco_depth", lambda: "/dev/video0")         # whatever is really plugged in stays out of it
    monkeypatch.setattr(usb_mode, "camera_model", lambda node, root=None: "range")
    with pytest.raises(RuntimeError): sources.set_ir_gain(8)
    with pytest.raises(RuntimeError): sources.fill_led(True)
    s = sources.LiveSource()
    try:
        assert not s.present() or not os.path.exists(s.depth_dev)
        with pytest.raises(RuntimeError): s.restart()
        assert s.proc is None and sent == []
    finally: s.device.close()
    monkeypatch.setattr(usb_mode, "camera_model", lambda node, root=None: "miraco")
    monkeypatch.setattr(sources, "foreign_camera", lambda dev=None: False)
    sources.set_ir_gain(8); sources.fill_led(True); assert len(sent) == 2


STREAM = "import sys,time\nb=open(sys.argv[1],'rb').read()\nfor i in range(4): sys.stdout.buffer.write(b); sys.stdout.flush(); time.sleep(.05)\ntime.sleep(5)"


def test_range_source_streams_frames_sends_its_settings_once_and_then_the_ir_gain(tmp_path, monkeypatch):
    monkeypatch.setattr(sources.subprocess, "run", lambda *a, **k: pytest.fail("a MIRACO command was run"))
    buf, ir, other = frame(); (tmp_path / "f.raw").write_bytes(buf)
    sent = []; got = []
    s = sources.RangeSource(depth_argv=[sys.executable, "-c", STREAM, str(tmp_path / "f.raw")], colour_argv=[sys.executable, "-c", "pass"],
                            send_fn=lambda lines, node: sent.append(list(lines)))
    assert s.model == "range" and s.size == (640, 400) and not s.device.has_led
    try:
        s.start(got.append); end = time.monotonic() + 10
        while (len(got) < 4 or not sent) and time.monotonic() < end: time.sleep(.02)
        s.device.gain(9); s.device.led(True); assert s.device.flush(2)
        assert len(got) == 4 and got[0].depth.shape == (400, 640) and np.array_equal(got[0].irl, ir)
        start = [rd.setting("exposure", 8000), rd.setting("exposure2", 8000), rd.setting("gain", 56), rd.setting("depth_range", 300, 1500)]
        assert sent == [start, rd.brightness(9)]
        s.device.gain(9); s.device.gain(1); assert s.device.flush(2)                 # the same step again sends nothing
        assert sent[2:] == [[rd.setting("exposure", 4000), rd.setting("exposure2", 4000), rd.setting("gain", 16)]]
    finally: s.stop(); s.join()
    assert s.proc.poll() is not None and len(sent) == 3


def test_an_ir_gain_set_before_the_first_frame_goes_out_after_the_start_settings(tmp_path):
    buf, ir, other = frame(); (tmp_path / "f.raw").write_bytes(buf)
    sent = []; got = []
    s = sources.RangeSource(depth_argv=[sys.executable, "-c", "import time; time.sleep(.6)\n" + STREAM, str(tmp_path / "f.raw")],
                            colour_argv=[sys.executable, "-c", "pass"], send_fn=lambda lines, node: sent.append(list(lines)))
    try:
        s.start(got.append); s.device.gain(3); time.sleep(.2); assert not sent        # no frame yet: nothing is sent
        end = time.monotonic() + 10
        while not sent and time.monotonic() < end: time.sleep(.02)
        assert s.device.flush(2); lines = [l for group in sent for l in group]       # START's own gain first, the user's last
        assert lines[-3:] == rd.brightness(3) and lines.index(rd.setting("gain", 56)) < len(lines) - 3 and len(lines) == 7
    finally: s.stop(); s.join()


def test_the_ir_gain_steps_rise_evenly_and_stay_inside_the_tested_numbers():
    assert len(rd.BRIGHTNESS) == 15 and rd.BRIGHTNESS[rd.START_STEP - 1] == (8000, 56) and rd.BRIGHTNESS[0] == (4000, 16)
    light = [e * g for e, g in rd.BRIGHTNESS]
    assert all(1.0 < b / a < 1.35 for a, b in zip(light, light[1:]))
    for step in range(1, 16): assert all(rd._allowed(line) for line in rd.brightness(step))
    assert rd.brightness(0) == rd.brightness(1) and rd.brightness(99) == rd.brightness(15)
