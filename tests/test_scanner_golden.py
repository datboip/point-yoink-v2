# SPDX-License-Identifier: AGPL-3.0-or-later
"""What PointYoink does for each scanner it supports, written out as plain numbers and bytes (recorded 2026-12-02 from
2.0.7, before the scanner profiles): USB identity, camera nodes and stream commands, frame size and split, the commands
sent and their order, the start values, and the scanner a saved calibration belongs to. Nothing here reads the
profiles: moving a value into a profile must leave every line of this file passing unchanged. No scanner is touched:
sysfs is a folder made by the test, and the USB control call is a recorder on a camera node that does not exist."""
import ctypes, fcntl, hashlib, os, struct
import numpy as np
import pytest

FAKE_NODE = "/dev/video-golden-not-a-camera"       # never a real node: were the recorder missing, opening it would just fail
FAKE_FD = 987654


# ---- USB identity ----------------------------------------------------------------------------------------------------

def test_usb_identity_tables():
    from app2.scan import usb_mode, range_device
    from app2 import scanner_check as sc
    assert usb_mode.VENDOR == "2207"
    assert usb_mode.MODES == {"0017": "transfer", "0005": "pc", "110c": "pc"}
    assert usb_mode.MODELS == {"0017": "miraco", "0005": "miraco", "110c": "range"}
    assert (range_device.VENDOR, range_device.PRODUCT) == ("2207", "110c")
    assert sc.MIRACO == dict(vendor="2207", product_ids=("0005", "110c"), depth_bytes=3840000, depth_size="800x1200", depth_format="Y16")
    assert sc.KNOWN_DEPTH == {("2207", "0005"): ("Y16", "800x1200"), ("2207", "110c"): ("Y16", "640x800")}
    assert sc.FIRMWARE_XU == {"2207": (4, 6)}


def usb(tmp_path, name, vendor, product):
    d = tmp_path / "usb" / name; d.mkdir(parents=True, exist_ok=True)
    (d / "idVendor").write_text(vendor + "\n"); (d / "idProduct").write_text(product + "\n")
    return str(tmp_path / "usb")


@pytest.mark.parametrize("vendor, product, mode, model", [
    ("2207", "0017", "transfer", "miraco"), ("2207", "0005", "pc", "miraco"), ("2207", "110c", "pc", "range"),
    ("2207", "ffff", "other", None), ("046d", "0005", None, None), ("046d", "110c", None, None)])
def test_what_each_usb_id_is_taken_for(tmp_path, monkeypatch, vendor, product, mode, model):
    from app2.scan import usb_mode
    monkeypatch.delenv("POINTYOINK_NO_DEVICE", raising=False)
    root = usb(tmp_path, "1-1", vendor, product)
    assert usb_mode.usb_mode(root) == mode and usb_mode.scanner_model(root) == model
    v4l = tmp_path / "v4l" / "video7"; v4l.mkdir(parents=True); part = tmp_path / "usb" / "1-1" / "1-1:1.0"; part.mkdir()
    os.symlink(part, v4l / "device")
    assert usb_mode.camera_model("/dev/video7", str(tmp_path / "v4l")) == model
    monkeypatch.setenv("POINTYOINK_NO_DEVICE", "1")
    assert usb_mode.usb_mode(root) is None and usb_mode.scanner_model(root) is None and usb_mode.camera_model("/dev/video7", str(tmp_path / "v4l")) is None


def test_a_miraco_comes_first_when_both_are_plugged_in(tmp_path, monkeypatch):
    from app2.scan import usb_mode
    monkeypatch.delenv("POINTYOINK_NO_DEVICE", raising=False)
    usb(tmp_path, "1-1", "2207", "110c"); root = usb(tmp_path, "2-1", "2207", "0005")
    assert usb_mode.scanner_model(root) == "miraco" and usb_mode.usb_mode(root) == "pc"
    (tmp_path / "usb" / "2-1" / "idProduct").write_text("0017\n")
    assert usb_mode.scanner_model(root) == "miraco"


def test_scanner_check_names_both_scanners():
    from app2 import scanner_check as sc
    miraco = dict(id="1-1", vendor="2207", product="0005", classes=["0e"]); rng = dict(id="1-2", vendor="2207", product="110c", classes=["0e"]); other = dict(id="1-3", vendor="2207", product="0017", classes=["06"])
    y16 = [dict(formats=[("Y16", "800x1200")])]
    assert sc.verdict([miraco], y16) == ["This looks like the MIRACO in PC mode (2207:0005, Y16 800x1200 depth). PointYoink supports it."]
    assert sc.verdict([miraco], []) == ["The USB id matches the MIRACO, but it does not offer Y16 800x1200 depth. Is it in PC mode?"]
    assert sc.verdict([rng], []) == ["This looks like a Revopoint RANGE (2207:110c). PointYoink supports it: it streams its Y16 640x800 depth."]
    both = sc.verdict([miraco, rng], y16); assert len(both) == 2 and "MIRACO" in both[0] and "RANGE" in both[1]
    lines = sc.verdict([other], [])
    assert lines[0] == "A scanner from the same chip maker (2207:0017) is present, but it is not one PointYoink knows." and len(lines) == 2
    assert sc._assess(miraco, [], [], {})[0] == "supported" and "MIRACO" in sc._assess(miraco, [], [], {})[1]
    assert sc._assess(rng, [], [], {}) == ("supported", "This is a Revopoint RANGE, which PointYoink supports. Its depth comes in the Y16 640x800 view; the other Y16 sizes carry none.")
    assert sc._assess(other, [], [], {})[0] != "supported"
    assert sc._assess(dict(id="9", vendor="046d", product="110c", classes=["0e"]), [], [], {})[0] != "supported"


# ---- camera nodes and stream commands --------------------------------------------------------------------------------

MIRACO_DEPTH = ["v4l2-ctl", "-d", "/dev/video0", "--set-fmt-video", "width=800,height=1200,pixelformat=Y16 ", "--stream-mmap", "--stream-to=-"]
MIRACO_COLOR = ["v4l2-ctl", "-d", "/dev/video2", "--set-fmt-video", "width=2000,height=1500,pixelformat=MJPG", "--stream-mmap", "--stream-to=-"]


def test_miraco_nodes_and_stream_commands():
    from app2.scan import sources
    assert (sources.DEPTH_DEV, sources.COLOUR_DEV) == ("/dev/video0", "/dev/video2")
    assert sources.DEPTH_ARGV == MIRACO_DEPTH and sources.COLOUR_ARGV == MIRACO_COLOR
    s = sources.LiveSource()
    try:
        assert s.depth_argv == MIRACO_DEPTH and s.colour_argv == MIRACO_COLOR and s.depth_dev == "/dev/video0" and s.default_argv
        assert (s.model, s.kind, s.label, s.live) == ("miraco", "live", "Scanner in PC mode", True)
        assert s.size == (800, 600) and s.frame_bytes == 1920000 and s.start_fn is not None
        assert s.device.led_fn is sources.fill_led and s.device.gain_fn is sources.set_ir_gain
        with pytest.raises(RuntimeError): s.restart()                       # POINTYOINK_NO_DEVICE=1: refused before anything runs
    finally: s.device.close()


def test_range_nodes_and_stream_commands(tmp_path, monkeypatch):
    from app2.scan import sources, range_device as rd
    s = sources.RangeSource()
    try:
        assert (s.model, s.kind, s.label, s.live) == ("range", "live", "RANGE on USB", True)
        assert s.size == (640, 400) and s.frame_bytes == 1024000 and s.start_fn is None and s.depth_dev is None
        assert s.depth_argv is None and s.colour_argv is None and s.default_argv and s.send_fn is rd.send
        assert s.device.led_fn is None and not s.has_led and s.device.gain_fn == s._send_gain and s.RESTART_S == 3.5
        monkeypatch.setattr(rd, "nodes", lambda root=None: {"depth": "/dev/video6", "color": "/dev/video8"})
        s._find_cameras()
        assert s.depth_dev == "/dev/video6"
        assert s.depth_argv == ["v4l2-ctl", "-d", "/dev/video6", "--set-fmt-video", "width=640,height=800,pixelformat=Y16 ", "--stream-mmap", "--stream-to=-"]
        assert s.colour_argv == ["v4l2-ctl", "-d", "/dev/video8", "--set-fmt-video", "width=1280,height=800,pixelformat=MJPG", "--stream-mmap", "--stream-to=-"]
        monkeypatch.setattr(rd, "nodes", lambda root=None: {"depth": "/dev/video3"})
        s._find_cameras(); assert s.depth_argv[2] == "/dev/video3" and s.colour_argv is None
        monkeypatch.setattr(rd, "nodes", lambda root=None: {"color": "/dev/video8"})
        with pytest.raises(RuntimeError): s._find_cameras()
    finally: s.device.close()


def camera(tmp_path, n, product, name, index=0, usb="3-3"):
    dev = tmp_path / "usb" / usb; part = dev / ("%s:1.%d" % (usb, n)); part.mkdir(parents=True, exist_ok=True)
    (dev / "idVendor").write_text("2207\n"); (dev / "idProduct").write_text(product + "\n")
    node = tmp_path / "v4l" / ("video%d" % n); node.mkdir(parents=True)
    (node / "index").write_text("%d\n" % index); (node / "name").write_text(name + "\n"); os.symlink(part, node / "device")
    return str(tmp_path / "v4l")


def test_range_cameras_are_found_by_usb_id_and_name(tmp_path, monkeypatch):
    from app2.scan import range_device as rd
    monkeypatch.delenv("POINTYOINK_NO_DEVICE", raising=False)
    camera(tmp_path, 0, "0005", "Depth Camera", usb="5-1"); camera(tmp_path, 2, "0005", "RGB Camera", usb="5-1")      # a MIRACO's: never taken
    camera(tmp_path, 4, "110c", "Depth Camera"); camera(tmp_path, 5, "110c", "Depth Camera", index=1)
    camera(tmp_path, 10, "110c", "RGB Camera"); camera(tmp_path, 11, "110c", "RGB Camera", index=1); root = camera(tmp_path, 12, "110c", "Something else")
    assert rd.nodes(root) == {"depth": "/dev/video4", "color": "/dev/video10"}


# ---- frame size and split --------------------------------------------------------------------------------------------

def digest(a): return hashlib.sha256(np.ascontiguousarray(a).tobytes()).hexdigest()[:16]


def test_sizes():
    from app2.scan import fmt, sources, range_device as rd, preview
    assert (fmt.W, fmt.H) == (800, 600) and (sources.W, sources.H, sources.FS) == (800, 600, 1920000)
    assert (rd.W, rd.H, rd.FRAME_BYTES, rd.COLOR_W, rd.COLOR_H, rd.HEADER_PIXELS) == (640, 400, 1024000, 1280, 800, 40)
    assert sources.LiveSource.size == (800, 600) and sources.LiveSource.frame_bytes == 1920000
    assert sources.RangeSource.size == (640, 400) and sources.RangeSource.frame_bytes == 1024000
    assert preview.TURNS == {"range": 1} and preview.TURNS.get("miraco", 0) == 0


def test_miraco_frame_split():
    from app2.scan import sources
    assert sources.LiveSource.split is sources.split_y16
    buf = (np.arange(1920000, dtype=np.uint32) * 2654435761 >> 13).astype(np.uint8).tobytes()
    f = sources.split_y16(buf, 2.5, 9)
    assert (f.t, f.seq, f.meta) == (2.5, 9, None)
    assert f.depth.shape == (600, 800) and f.depth.dtype == np.uint16 and f.irl.shape == f.irr.shape == (600, 800) and f.irl.dtype == f.irr.dtype == np.uint8
    assert f.depth.tobytes() == buf[:960000] and f.irl.tobytes() == buf[960000:1440000] and f.irr.tobytes() == buf[1440000:]
    assert (digest(f.depth), digest(f.irl), digest(f.irr)) == ("03b9091e9ef582f4", "d15d1a9074be8ef9", "b7d1a583eabcd60f")


def test_range_frame_split():
    from app2.scan import sources, range_device as rd
    assert sources.RangeSource.split is sources.split_range
    buf = (np.arange(1024000, dtype=np.uint32) * 2654435761 >> 13).astype(np.uint8).tobytes()
    f = sources.split_range(buf, 2.5, 9)
    assert (f.t, f.seq) == (2.5, 9) and f.depth.shape == f.irl.shape == f.irr.shape == (400, 640) and f.depth.dtype == np.uint16
    d = np.frombuffer(buf, np.uint16, 256000).reshape(400, 640)
    assert not f.depth[0, :40].any() and np.array_equal(f.depth[0, 40:], d[0, 40:]) and np.array_equal(f.depth[1:], d[1:])
    low = np.frombuffer(buf, np.uint8, 512000, 512000).reshape(400, 1280)
    assert np.array_equal(f.irl[0::2], low[:200, :640]) and np.array_equal(f.irl[1::2], low[:200, 640:])        # the camera the depth is drawn from
    assert np.array_equal(f.irr[0::2], low[200:, :640]) and np.array_equal(f.irr[1::2], low[200:, 640:])
    assert (digest(f.depth), digest(f.irl), digest(f.irr)) == ("a45e6b3c665a6846", "2f5fa26ee3d916d7", "374f7827f591e5be")
    a, b, c = rd.split(buf); assert np.array_equal(a, f.depth) and np.array_equal(b, f.irl) and np.array_equal(c, f.irr)


# ---- commands: every byte, in order ----------------------------------------------------------------------------------

@pytest.fixture
def usb_control(monkeypatch):
    """Records each USB control call made on FAKE_NODE as (unit, selector, query, size, the bytes): nothing real is opened."""
    calls = []; real_open, real_close = os.open, os.close

    def fake_open(path, flags, *a, **k):
        if path == FAKE_NODE: calls.append(("open", flags)); return FAKE_FD
        if str(path).startswith("/dev/video"): pytest.fail("a real camera node was opened: %s" % path)
        return real_open(path, flags, *a, **k)

    def fake_close(fd):
        if fd == FAKE_FD: calls.append(("close",)); return None
        return real_close(fd)

    def fake_ioctl(fd, request, q=0, *a):
        assert fd == FAKE_FD and request == 0xC0107521
        calls.append((q.unit, q.selector, q.query, q.size, ctypes.string_at(q.data, q.size)))
    monkeypatch.setattr(os, "open", fake_open); monkeypatch.setattr(os, "close", fake_close); monkeypatch.setattr(fcntl, "ioctl", fake_ioctl)
    return calls


def line60(text): return text.encode() + bytes(60 - len(text))


MIRACO_START_1500 = ["echo s 0x903 16 >/dev/rk_preisp", "echo s 0x910 7000 >/dev/rk_preisp", "echo s 0x911 5000 >/dev/rk_preisp",
                     "echo s 0x904 0 >/dev/rk_preisp", "echo s 0x702 800 600 >/dev/rk_preisp", "echo s 0x481 1 >/dev/rk_preisp",
                     "echo s 0x911 5000 >/dev/rk_preisp", "echo s 0xa05 3 >/dev/rk_preisp", "echo s 0x481 1 >/dev/rk_preisp",
                     "echo s 0x707 100 1500 >/dev/rk_preisp", "echo s 0x705 10 >/dev/rk_preisp", "echo s 0x903 16 >/dev/rk_preisp",
                     "echo s 0xa04 0 >/dev/rk_preisp", "echo s 0x70a 1 1 >/dev/rk_preisp"]


def test_miraco_start_sequence_bytes_and_order(usb_control, monkeypatch):
    from app2.scan import scanner_led
    assert scanner_led.start_commands(1500) == MIRACO_START_1500 and scanner_led.NEAR_MM == 100
    assert scanner_led.start_commands(1000.9)[9] == "echo s 0x707 100 1000 >/dev/rk_preisp"
    scanner_led.send_start(1500, FAKE_NODE, pause=0)
    want = []
    for c in MIRACO_START_1500: want += [("open", os.O_RDWR), (4, 7, 0x01, 60, line60(c)), ("close",)]        # one SET_CUR each, nothing read first
    assert usb_control == want


def test_the_live_limit_the_start_sequence_is_sent_with():
    from app2.scan.tracking import LIVE_MAX_DEPTH_MM
    from app2.scan import scanner_led
    assert scanner_led.start_commands(LIVE_MAX_DEPTH_MM)[9] == "echo s 0x707 100 %d >/dev/rk_preisp" % int(LIVE_MAX_DEPTH_MM)


def test_miraco_light_and_gain_commands(usb_control, monkeypatch):
    from app2.scan import scanner_led, sources
    assert scanner_led.led_command(True) == "echo s 0xb02 1 >/dev/rk_preisp" and scanner_led.led_command(False) == "echo s 0xb02 0 >/dev/rk_preisp"
    scanner_led._send(scanner_led.led_command(True), FAKE_NODE)
    assert usb_control == [("open", os.O_RDWR), (4, 7, 0x01, 60, line60("echo s 0xb02 1 >/dev/rk_preisp")), ("close",)]
    sent = []
    monkeypatch.setattr(scanner_led, "_send", lambda command, node="/dev/video0": sent.append((command, node)))
    scanner_led.set_fill_led(True); scanner_led.set_fill_led(False)
    assert sent == [("echo s 0xb02 1 >/dev/rk_preisp", "/dev/video0"), ("echo s 0xb02 0 >/dev/rk_preisp", "/dev/video0")]
    with pytest.raises(RuntimeError): sources.set_ir_gain(4)                 # POINTYOINK_NO_DEVICE=1
    with pytest.raises(RuntimeError): sources.fill_led(True)
    monkeypatch.delenv("POINTYOINK_NO_DEVICE", raising=False)
    ran = []; monkeypatch.setattr(sources.subprocess, "run", lambda *a, **k: ran.append((a, k)))
    monkeypatch.setattr(sources, "other_scanner", lambda dev=None: False)
    monkeypatch.setattr(sources, "foreign_camera", lambda dev=None: False)    # whatever is really plugged in stays out of it
    monkeypatch.setattr(sources, "miraco_depth", lambda: "/dev/video0")
    sources.set_ir_gain(4); sources.set_ir_gain(15.7)
    assert ran == [((["v4l2-ctl", "-d", "/dev/video0", "--set-ctrl=gain=4"],), dict(capture_output=True, timeout=5)),
                   ((["v4l2-ctl", "-d", "/dev/video0", "--set-ctrl=gain=15"],), dict(capture_output=True, timeout=5))]
    monkeypatch.setattr(sources, "other_scanner", lambda dev=None: True)     # the camera at video0 is a RANGE's: nothing goes out
    with pytest.raises(RuntimeError): sources.set_ir_gain(4)
    with pytest.raises(RuntimeError): sources.fill_led(True)
    assert len(ran) == 2 and len(sent) == 2


def test_a_camera_of_another_scanner_is_known_by_its_usb_id(monkeypatch):
    from app2.scan import sources, usb_mode
    for model, other in (("miraco", False), (None, False), ("range", True), ("something", True)):
        monkeypatch.setattr(usb_mode, "camera_model", lambda node, root=None, m=model: m)
        assert sources.other_scanner() is other and sources.other_scanner("/dev/video5") is other


RANGE_START = ["echo s 0x911 8000 >/dev/rk_preisp", "echo s 0x910 8000 >/dev/rk_preisp", "echo s 0x903 56 >/dev/rk_preisp", "echo s 0x707 300 1500 >/dev/rk_preisp"]
RANGE_STEPS = ((4000, 16), (4000, 20), (4000, 26), (4000, 33), (4000, 42), (4000, 54), (8000, 34), (8000, 44), (8000, 56),
               (8000, 71), (8000, 91), (8000, 116), (8000, 148), (8000, 189), (8000, 200))


def test_range_settings_tables():
    from app2.scan import sources, range_device as rd
    assert sources.RangeSource.START == (("exposure", 8000), ("exposure2", 8000), ("gain", 56), ("depth_range", 300, 1500))
    assert rd.SETTINGS == {"exposure": ("0x911", ((4000, 60000),)), "exposure2": ("0x910", ((4000, 60000),)), "gain": ("0x903", ((16, 200),)),
                           "depth_range": ("0x707", ((100, 3000), (100, 3000)))}
    assert rd.BRIGHTNESS == RANGE_STEPS and rd.START_STEP == 9
    assert (rd.IOC_XU, rd.SET_CUR, rd.GET_CUR, rd.GET_LEN, rd.UNIT, rd.SEL_FILE, rd.SEL_DATA, rd.SEL_COMMAND) == (0xC0107521, 1, 0x81, 0x85, 4, 1, 2, 7)
    assert rd.CALIBRATION == {"Pl.bin": 40, "Prgb.bin": 40, "LC_RT.bin": 48, "Distort.bin": 20} and rd.CALIBRATION_DIR == "/data/camparam/"
    s = sources.RangeSource(depth_argv=["true"], colour_argv=[])
    try: assert s.settings == RANGE_START and s.send_fn is None
    finally: s.device.close()
    for step, (e, g) in enumerate(RANGE_STEPS, 1):
        assert rd.brightness(step) == ["echo s 0x911 %d >/dev/rk_preisp" % e, "echo s 0x910 %d >/dev/rk_preisp" % e, "echo s 0x903 %d >/dev/rk_preisp" % g]


def test_range_send_bytes_and_order(usb_control, monkeypatch):
    from app2.scan import range_device as rd
    with pytest.raises(rd.RangeError): rd.send(RANGE_START, FAKE_NODE)       # POINTYOINK_NO_DEVICE=1: not even opened
    assert usb_control == []
    monkeypatch.delenv("POINTYOINK_NO_DEVICE", raising=False)
    rd.send(RANGE_START + rd.brightness(9), FAKE_NODE, pause=0)
    want = [("open", os.O_RDWR)]
    for line in RANGE_START + ["echo s 0x911 8000 >/dev/rk_preisp", "echo s 0x910 8000 >/dev/rk_preisp", "echo s 0x903 56 >/dev/rk_preisp"]:
        want += [(4, 7, 0x85, 2, b"\0\0"), (4, 7, 0x01, 60, line60(line))]                                  # the length is asked for, then the line is set
    assert usb_control == want + [("close",)]


def test_range_allow_list(usb_control, monkeypatch):
    """Only exposure, gain and depth range lines inside the tested numbers pass; one refused line stops the whole send
    before the scanner is opened (one line RevoScan sends restarts the RANGE)."""
    from app2.scan import range_device as rd
    monkeypatch.delenv("POINTYOINK_NO_DEVICE", raising=False)
    good = ["echo s 0x911 4000 >/dev/rk_preisp", "echo s 0x911 60000 >/dev/rk_preisp", "echo s 0x910 4000 >/dev/rk_preisp", "echo s 0x903 16 >/dev/rk_preisp",
            "echo s 0x903 200 >/dev/rk_preisp", "echo s 0x707 100 3000 >/dev/rk_preisp", "echo s 0x707 300 1500 >/dev/rk_preisp"]
    bad = ["echo s 0x911 3999 >/dev/rk_preisp", "echo s 0x911 60001 >/dev/rk_preisp", "echo s 0x903 15 >/dev/rk_preisp", "echo s 0x903 201 >/dev/rk_preisp",
           "echo s 0x707 99 3000 >/dev/rk_preisp", "echo s 0x707 300 >/dev/rk_preisp", "echo s 0x707 300 1500 9 >/dev/rk_preisp", "echo s 0x903 16 16 >/dev/rk_preisp",
           "echo s 0xb02 1 >/dev/rk_preisp", "echo s 0x904 0 >/dev/rk_preisp", "echo s 0x702 800 600 >/dev/rk_preisp", "echo s 0x481 1 >/dev/rk_preisp",
           "echo s 0xa05 3 >/dev/rk_preisp", "echo s 0x705 10 >/dev/rk_preisp", "echo s 0xa04 0 >/dev/rk_preisp", "echo s 0x70a 1 1 >/dev/rk_preisp",
           "echo s 0x903 0x10 >/dev/rk_preisp", "echo s 0x903 -16 >/dev/rk_preisp", "echo w 0x903 16 >/dev/rk_preisp", "echo s 0x903 16 >/dev/null",
           "echo s 0x903 16 >/dev/rk_preisp; reboot", "reboot", "", "echo s 0X903 16 >/dev/rk_preisp"]
    assert [l for l in good + bad if rd._allowed(l)] == good
    from app2.scan import scanner_led
    passing = [c for c in scanner_led.start_commands(1500) if rd._allowed(c)]          # six of the MIRACO's 14 start lines are in-limit RANGE settings:
    assert passing == ["echo s 0x903 16 >/dev/rk_preisp", "echo s 0x910 7000 >/dev/rk_preisp", "echo s 0x911 5000 >/dev/rk_preisp",     # the allow-list alone does not
                       "echo s 0x911 5000 >/dev/rk_preisp", "echo s 0x707 100 1500 >/dev/rk_preisp", "echo s 0x903 16 >/dev/rk_preisp"]   # keep them apart, start_fn = None does
    for line in bad:
        with pytest.raises(rd.RangeError): rd.send([good[0], line], FAKE_NODE, pause=0)
    assert usb_control == []
    assert rd.setting("exposure", 1) == "echo s 0x911 4000 >/dev/rk_preisp" and rd.setting("gain", 9999) == "echo s 0x903 200 >/dev/rk_preisp"
    assert rd.setting("depth_range", 5, 99999) == "echo s 0x707 100 3000 >/dev/rk_preisp"
    for name, values in (("laser", (1,)), ("gain", (1, 2)), ("depth_range", (300,))):
        with pytest.raises((KeyError, ValueError)): rd.setting(name, *values)


def test_range_calibration_is_read_and_never_written(usb_control, monkeypatch):
    from app2.scan import range_device as rd
    monkeypatch.delenv("POINTYOINK_NO_DEVICE", raising=False)
    with pytest.raises(rd.RangeError): rd.read_file("passwd", FAKE_NODE)
    assert usb_control == []
    assert rd.read_file("Pl.bin", FAKE_NODE) == b""                         # the recorder answers nothing: one empty block, then done
    assert usb_control == [("open", os.O_RDWR), (4, 1, 0x01, 60, (b"\x01/data/camparam/Pl.bin\0").ljust(60, b"\0")), (4, 2, 0x81, 60, bytes(60)),
                           (4, 1, 0x01, 60, bytes(60)), ("close",)]


# ---- start values, config keys, auto gain ----------------------------------------------------------------------------

def test_start_values_per_scanner(tmp_path):
    from app2.scan.session import ScanConfig
    from app2.scan import settings, scan_mode
    try:
        settings.use("miraco"); m = ScanConfig(str(tmp_path), str(tmp_path))
        assert (m.model, m.near, m.far, m.gain, m.auto_gain, m.initial_auto_gain, m.auto_range, m.scan_mode, m.w, m.h) == ("miraco", 100, 450, 1, True, True, True, "near", 800, 600)
        assert m.near_param == str(tmp_path) and m.far_param is None and m.near_range == (100, 450)
        settings.use("range"); r = ScanConfig(str(tmp_path), str(tmp_path), model="range", w=640, h=400)
        assert (r.model, r.near, r.far, r.gain, r.auto_gain, r.initial_auto_gain, r.auto_range, r.scan_mode, r.w, r.h) == ("range", 300, 1000, 9, False, False, True, "far", 640, 400)
        assert r.near_param == r.far_param == str(tmp_path)
        assert ScanConfig(str(tmp_path), str(tmp_path), model="range", auto_gain=True).auto_gain is False      # never on for a RANGE
        u = ScanConfig(str(tmp_path), str(tmp_path), model="unheard-of")                                       # a model with no entry: the plain start, auto gain off
        assert (u.near, u.far, u.gain, u.auto_gain, u.scan_mode) == (100, 450, 1, False, "near")
    finally: settings.use(None)
    assert scan_mode.device_profile("miraco") == {} and scan_mode.device_controls("miraco") == {}
    assert scan_mode.device_controls("range") == {"gain": 9}
    d = scan_mode.device_profile("range")
    assert (d["mode"], d["near"], d["far"], d["voxel_mm"], d["hardware_switch"]) == ("far", 300, 1000, 1.0, False) and sorted(d) == ["build", "far", "hardware_switch", "mode", "near", "voxel_mm"]


def test_each_scanner_keeps_its_own_saved_controls(tmp_path, monkeypatch):
    import json
    from app2.scan import settings
    from app2.scan.session import ScanConfig
    monkeypatch.setenv("POINTYOINK_CONFIG", str(tmp_path / "config.json"))
    try:
        for model, section in ((None, "scan"), ("miraco", "scan"), ("range", "scan_range"), ("other", "scan_other")):
            settings.use(model); assert settings.SECTION == section
        settings.use("miraco"); settings.save(near=120, far=300, gain=4, near_param="/n", far_param="/f")
        settings.use("range"); settings.save(near=350, far=900, gain=7)
        assert json.loads((tmp_path / "config.json").read_text()) == {"scan": dict(near=120, far=300, gain=4, near_param="/n", far_param="/f"), "scan_range": dict(near=350, far=900, gain=7)}
        r = ScanConfig(str(tmp_path), str(tmp_path), model="range")
        assert (r.near, r.far, r.gain, r.auto_gain) == (350, 900, 7, False)
        settings.use("miraco"); m = ScanConfig(str(tmp_path), str(tmp_path))
        assert (m.near, m.far, m.gain, m.auto_gain, m.initial_auto_gain, m.near_param, m.far_param) == (120, 300, 4, False, False, "/n", "/f")     # a saved gain: auto gain starts off
    finally: settings.use(None)


# ---- the scanner a saved calibration belongs to ----------------------------------------------------------------------

def param(tmp_path, name, head):
    p = tmp_path / name / "data" / "01012026000000" / "param"; p.mkdir(parents=True)
    if head is not None: (p / "Pl.bin").write_bytes(head + bytes(36))
    return str(tmp_path / name), str(p)


def test_the_scanner_is_told_from_the_calibration_size(tmp_path, monkeypatch):
    import app2.__main__ as M
    from app2.scan import usb_mode
    cases = [(struct.pack("<HH", 640, 400), (640, 400), "range"), (struct.pack("<HH", 800, 600), (800, 600), "miraco"),
             (struct.pack("<HH", 400, 300), (800, 600), "miraco"), (struct.pack("<HH", 1280, 800), (800, 600), "miraco"),
             (struct.pack("<HH", 400, 640), (800, 600), "miraco"), (struct.pack("<HH", 0, 0), (800, 600), "miraco"), (b"\x80", (800, 600), "miraco")]
    for i, (head, size, model) in enumerate(cases):
        project, p = param(tmp_path, "p%d" % i, head)
        assert M.depth_size(p) == size and M.scanner_for(project) == model and M.scanner_for(None, p) == model
    assert M.depth_size(str(tmp_path / "nowhere")) == (800, 600)
    empty, p = param(tmp_path, "empty", None)                                 # no calibration yet: the scanner that is plugged in, else a MIRACO
    assert M.side_params(empty) == [] and M.scanner_for(empty) == "miraco" and M.scanner_for(None) == "miraco"
    for plugged in ("range", "miraco", None):
        monkeypatch.setattr(usb_mode, "scanner_model", lambda root=None, m=plugged: m)
        assert M.scanner_for(empty) == (plugged or "miraco") and M.scanner_for(str(tmp_path / "p0")) == "range" and M.scanner_for(str(tmp_path / "p1")) == "miraco"


def test_the_range_calibration_folder(tmp_path, monkeypatch):
    import app2.__main__ as M
    assert M.range_calibration(tmp_path) is None                              # POINTYOINK_NO_DEVICE=1 and no kept copy
    folder = tmp_path / "calibrations" / "range" / "param"; folder.mkdir(parents=True)
    (folder / "Pl.bin").write_bytes(struct.pack("<HH", 800, 600) + bytes(36)); assert M.range_calibration(tmp_path) is None
    (folder / "Pl.bin").write_bytes(struct.pack("<HH", 640, 400) + bytes(36)); assert M.range_calibration(tmp_path) == str(folder)
