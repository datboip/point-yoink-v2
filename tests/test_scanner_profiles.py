# SPDX-License-Identifier: AGPL-3.0-or-later
"""The scanner profiles (app2/scan/profiles.py): what each one says, and that the code which used to carry these
values itself now says the same thing. tests/test_scanner_golden.py holds the plain numbers and bytes from before the
profiles; this file is about the profiles."""
import json, os
import pytest
from app2.scan import profiles as P


def test_the_two_profiles():
    m, r = P.MIRACO, P.RANGE
    assert list(P.PROFILES) == ["miraco", "range", "inspire2"] and P.DEFAULT is m and P.get("miraco") is m and P.get("range") is r and P.get("pop3") is None and P.get(None) is None
    assert (m.id, m.name, m.vendor, m.usb_modes, m.pc_product, m.usb_id) == ("miraco", "MIRACO", "2207", {"0017": "transfer", "0005": "pc"}, "0005", ("2207", "0005"))
    assert (m.node_rule, m.depth_node, m.color_node, m.node_names) == ("fixed", "/dev/video0", "/dev/video2", {})
    assert (m.depth_format, m.color_format, m.depth_mode) == (("Y16 ", 800, 1200), ("MJPG", 2000, 1500), ("Y16", "800x1200"))
    assert (m.size, m.frame_bytes, m.color_size, m.header_pixels, m.split, m.source, m.turn, m.commands) == ((800, 600), 1920000, (2000, 1500), 0, "split_y16", "LiveSource", 0, "scanner_led")
    assert (m.calibration, m.calibration_size, m.section, m.auto_gain, m.near, m.far, m.gain, m.firmware_xu) == ("param", (800, 600), "scan", True, 100, 450, 1, (4, 6))
    assert (r.id, r.name, r.vendor, r.usb_modes, r.pc_product, r.usb_id) == ("range", "RANGE", "2207", {"110c": "pc"}, "110c", ("2207", "110c"))
    assert (r.node_rule, r.depth_node, r.color_node, r.node_names) == ("sysfs", None, None, {"depth": "Depth", "color": "RGB"})
    assert (r.depth_format, r.color_format, r.depth_mode) == (("Y16 ", 640, 800), ("MJPG", 1280, 800), ("Y16", "640x800"))
    assert (r.size, r.frame_bytes, r.color_size, r.header_pixels, r.split, r.source, r.turn, r.commands) == ((640, 400), 1024000, (1280, 800), 40, "split_range", "RangeSource", 1, "range_device")
    assert (r.calibration, r.calibration_size, r.section, r.auto_gain, r.near, r.far, r.gain, r.firmware_xu) == ("scanner", (640, 400), "scan_range", False, None, None, None, (4, 6))
    i = P.INSPIRE2                                                            # shares the RANGE's USB id, lists no USB modes of its own
    assert (i.id, i.name, i.usb_modes, i.usb_id, i.depth_mode, i.size, i.frame_bytes, i.split, i.source, i.commands, i.calibration_size, i.section) == (
        "inspire2", "INSPIRE 2", {}, ("2207", "110c"), ("Y16", "640x1024"), (640, 512), 1310720, "split_inspire", "InspireSource", "inspire_device", (640, 512), "scan_inspire2")
    with pytest.raises(Exception): m.turn = 1                                 # a profile is not changed while the app runs


def test_stream_commands():
    assert P.MIRACO.depth_argv() == ["v4l2-ctl", "-d", "/dev/video0", "--set-fmt-video", "width=800,height=1200,pixelformat=Y16 ", "--stream-mmap", "--stream-to=-"]
    assert P.MIRACO.color_argv() == ["v4l2-ctl", "-d", "/dev/video2", "--set-fmt-video", "width=2000,height=1500,pixelformat=MJPG", "--stream-mmap", "--stream-to=-"]
    assert P.RANGE.depth_argv("/dev/video6") == ["v4l2-ctl", "-d", "/dev/video6", "--set-fmt-video", "width=640,height=800,pixelformat=Y16 ", "--stream-mmap", "--stream-to=-"]
    assert P.RANGE.color_argv("/dev/video8") == ["v4l2-ctl", "-d", "/dev/video8", "--set-fmt-video", "width=1280,height=800,pixelformat=MJPG", "--stream-mmap", "--stream-to=-"]
    assert P.MIRACO.depth_argv() is not P.MIRACO.depth_argv()                 # a new list each time: a source may change its own


def test_lookups():
    assert P.usb_modes() == {"0017": "transfer", "0005": "pc", "110c": "pc"} and P.usb_models() == {"0017": "miraco", "0005": "miraco", "110c": "range"}
    assert P.turns() == {"range": 1}
    assert [P.section(x) for x in (None, "miraco", "range", "pop3")] == ["scan", "scan", "scan_range", "scan_pop3"]
    assert [P.auto_gain(x) for x in (None, "miraco", "range", "pop3")] == [False, True, False, False]
    assert P.for_calibration_size((640, 400)) is P.RANGE and P.for_calibration_size([640, 400]) is P.RANGE
    for size in ((800, 600), (400, 300), (1280, 800), (400, 640), None, ()): assert P.for_calibration_size(size) is None       # stays with the default


def test_a_profile_agrees_with_itself():
    for p in P.PROFILES.values():
        w, h = p.size; fw, fh = p.depth_format[1:]
        assert p.frame_bytes == fw * fh * 2 == w * h * 4 and p.calibration_size == p.size and p.color_format[1:] == p.color_size
        assert (p.pc_product in p.usb_modes and p.usb_modes[p.pc_product] == "pc" or not p.usb_modes and p.usb_id == P.RANGE.usb_id) and p.section == P.section(p.id)
        assert (p.node_rule == "fixed") == bool(p.depth_node) and (p.node_rule == "sysfs") == bool(p.node_names)
    products = [x for p in P.PROFILES.values() for x in p.usb_modes]; assert len(products) == len(set(products))     # one scanner per USB id
    sizes = [p.calibration_size for p in P.PROFILES.values()]; assert len(sizes) == len(set(sizes))                   # or an old project's scanner could not be told


def test_the_code_reads_the_profiles():
    from app2.scan import usb_mode, range_device as rd, sources, preview, fmt, settings
    assert usb_mode.VENDOR == P.MIRACO.vendor and usb_mode.MODES == P.usb_modes() and usb_mode.MODELS == P.usb_models()
    assert (rd.VENDOR, rd.PRODUCT) == P.RANGE.usb_id and (rd.W, rd.H) == P.RANGE.size and rd.FRAME_BYTES == P.RANGE.frame_bytes
    assert (rd.COLOR_W, rd.COLOR_H) == P.RANGE.color_size and rd.HEADER_PIXELS == P.RANGE.header_pixels
    assert (fmt.W, fmt.H) == P.DEFAULT.size and (sources.W, sources.H) == P.MIRACO.size and sources.FS == P.MIRACO.frame_bytes
    assert (sources.DEPTH_DEV, sources.COLOUR_DEV) == (P.MIRACO.depth_node, P.MIRACO.color_node)
    assert sources.DEPTH_ARGV == P.MIRACO.depth_argv() and sources.COLOUR_ARGV == P.MIRACO.color_argv()
    for p in P.PROFILES.values():
        cls = getattr(sources, p.source)
        assert cls.model == p.id and cls.size == p.size and cls.frame_bytes == p.frame_bytes and cls.split is getattr(sources, p.split)
        __import__("app2.scan." + p.commands)                                  # the module that holds its commands is there
    assert preview.TURNS == P.turns()
    try:
        for model in (None, "miraco", "range", "pop3"): settings.use(model); assert settings.SECTION == P.section(model)
    finally: settings.use(None)


def test_scanner_check_reads_the_profiles():
    from app2 import scanner_check as sc
    assert sc.MIRACO["vendor"] == P.MIRACO.vendor and sc.MIRACO["product_ids"][0] == P.MIRACO.pc_product
    assert (sc.MIRACO["depth_format"], sc.MIRACO["depth_size"]) == P.MIRACO.depth_mode and sc.MIRACO["depth_bytes"] == 2 * P.MIRACO.frame_bytes
    assert sc.KNOWN_DEPTH == {p.usb_id: p.depth_mode for p in P.PROFILES.values() if p.usb_modes}
    assert sc.FIRMWARE_XU == {p.vendor: p.firmware_xu for p in P.PROFILES.values()} and sc.RANGE_ID == P.RANGE.usb_id


def test_camera_profiles_json_names_the_same_frame_size():
    """camera_profiles.json's range.frame_size is read by nothing; it must at least not disagree."""
    from app2.scan import scan_mode
    with open(os.path.join(os.path.dirname(scan_mode.__file__), "camera_profiles.json")) as f: data = json.load(f)
    assert tuple(data["range"]["frame_size"]) == P.RANGE.size and set(data) == set(P.PROFILES)


def test_scanner_check_run_by_itself_says_the_same(monkeypatch):
    """scanner_check.py also runs as a plain script with no app around it: its own copies of the tables must match."""
    import importlib.util, sys
    from app2 import scanner_check as sc
    import app2.scan
    monkeypatch.setitem(sys.modules, "app2.scan.profiles", None); monkeypatch.delattr(app2.scan, "profiles")     # as when the app is not there: the import fails
    spec = importlib.util.spec_from_file_location("scanner_check_alone", sc.__file__); alone = importlib.util.module_from_spec(spec); spec.loader.exec_module(alone)
    assert not hasattr(alone, "_P")
    assert (alone.MIRACO, alone.KNOWN_DEPTH, alone.RANGE_ID, alone.FIRMWARE_XU) == (sc.MIRACO, sc.KNOWN_DEPTH, sc.RANGE_ID, sc.FIRMWARE_XU)


def test_start_values_come_from_the_profile(tmp_path):
    from app2.scan.session import ScanConfig
    from app2.scan import settings
    try:
        settings.use("miraco"); m = ScanConfig(str(tmp_path), str(tmp_path))
        assert (m.near, m.far, m.gain, m.auto_gain) == (P.MIRACO.near, P.MIRACO.far, P.MIRACO.gain, P.MIRACO.auto_gain)
        settings.use("range"); r = ScanConfig(str(tmp_path), str(tmp_path), model="range", auto_gain=True)
        assert r.auto_gain is P.RANGE.auto_gain is False
    finally: settings.use(None)


def test_the_scanner_of_a_saved_calibration_comes_from_the_profile(tmp_path):
    import struct
    import app2.__main__ as M
    for p in P.PROFILES.values():
        folder = tmp_path / p.id; folder.mkdir(); (folder / "Pl.bin").write_bytes(struct.pack("<HH", *p.calibration_size) + bytes(36))
        assert M.depth_size(str(folder)) == p.size and M.scanner_for(None, str(folder)) == p.id
