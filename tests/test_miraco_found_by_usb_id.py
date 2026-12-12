"""The MIRACO is found by its USB ids, not by being /dev/video0 (2026-12-10: a 3DMakerPro Seal plugged in first took
/dev/video0 to /dev/video3, and the MIRACO would have been looked for in the wrong place)."""
import os

os.environ.setdefault("POINTYOINK_NO_DEVICE", "1")


def camera(root, node, vendor, product, index="0", usb="3-1"):
    d = root / "usb" / usb; intf = d / (usb + ":1.0"); intf.mkdir(parents=True, exist_ok=True)
    (d / "idVendor").write_text(vendor + "\n"); (d / "idProduct").write_text(product + "\n")
    v = root / "v4l" / node; v.mkdir(parents=True); (v / "index").write_text(index + "\n"); (v / "name").write_text(node + "\n")
    os.symlink(intf, v / "device")


def test_the_miraco_behind_another_camera_is_still_found(tmp_path, monkeypatch):
    from app2.scan import usb_mode
    monkeypatch.delenv("POINTYOINK_NO_DEVICE", raising=False)
    for i, idx in enumerate("0101"): camera(tmp_path, "video%d" % i, "bcdc", "000a" if i < 2 else "000b", idx, usb="3-2.%d" % (i // 2))
    for i, idx in zip(range(4, 8), "0101"): camera(tmp_path, "video%d" % i, "2207", "0005", idx, usb="1-4")
    assert usb_mode.miraco_nodes(str(tmp_path / "v4l")) == {"depth": "/dev/video4", "color": "/dev/video6"}


def test_the_usual_layout_is_unchanged(tmp_path, monkeypatch):
    from app2.scan import usb_mode
    monkeypatch.delenv("POINTYOINK_NO_DEVICE", raising=False)
    for i, idx in enumerate("0101"): camera(tmp_path, "video%d" % i, "2207", "0005", idx, usb="1-4")
    assert usb_mode.miraco_nodes(str(tmp_path / "v4l")) == {"depth": "/dev/video0", "color": "/dev/video2"}


def test_no_miraco_means_nothing_found(tmp_path, monkeypatch):
    from app2.scan import usb_mode
    monkeypatch.delenv("POINTYOINK_NO_DEVICE", raising=False)
    camera(tmp_path, "video0", "bcdc", "000a")
    assert usb_mode.miraco_nodes(str(tmp_path / "v4l")) == {}
    monkeypatch.setenv("POINTYOINK_NO_DEVICE", "1")
    assert usb_mode.miraco_nodes(str(tmp_path / "v4l")) == {}


def test_the_stream_follows_the_miraco_to_its_new_place(monkeypatch):
    from app2.scan import sources, usb_mode
    monkeypatch.setattr(usb_mode, "miraco_nodes", lambda root=None: {"depth": "/dev/video4", "color": "/dev/video6"})
    monkeypatch.setattr(sources, "other_scanner", lambda dev=None: False)
    monkeypatch.setattr(sources, "foreign_camera", lambda dev=None: False)
    src = sources.LiveSource(); src._find_cameras()
    assert src.depth_dev == "/dev/video4"
    assert "/dev/video4" in src.depth_argv and "/dev/video6" in src.colour_argv
    assert sources.miraco_depth() == "/dev/video4"


def test_streams_given_by_hand_are_left_as_given(monkeypatch):
    from app2.scan import sources, usb_mode
    monkeypatch.setattr(usb_mode, "miraco_nodes", lambda root=None: {"depth": "/dev/video4", "color": "/dev/video6"})
    src = sources.LiveSource(depth_argv=["cat", "a"], colour_argv=["cat", "b"]); src._locate()
    assert src.depth_argv == ["cat", "a"] and src.colour_argv == ["cat", "b"]
