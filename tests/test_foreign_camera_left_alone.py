"""A camera that is not one of our scanners is never streamed from or sent commands (2026-12-10: a 3DMakerPro Seal at
/dev/video0 was taken for the MIRACO and its lights strobed as the app kept reconnecting)."""
import os

import pytest

os.environ.setdefault("POINTYOINK_NO_DEVICE", "1")


def fake_camera(tmp_path, vendor, product, node="video0"):
    usb = tmp_path / "usb" / "3-2.4.1"; intf = usb / "3-2.4.1:1.0"; intf.mkdir(parents=True)
    (usb / "idVendor").write_text(vendor + "\n"); (usb / "idProduct").write_text(product + "\n")
    root = tmp_path / "v4l" / node; root.mkdir(parents=True); os.symlink(intf, root / "device")
    return str(tmp_path / "v4l")


def test_usb_ids_tell_a_foreign_camera_from_ours(tmp_path, monkeypatch):
    from app2.scan import usb_mode
    monkeypatch.delenv("POINTYOINK_NO_DEVICE", raising=False)           # only the made-up sysfs folder is read
    assert usb_mode.foreign_camera("/dev/video0", fake_camera(tmp_path / "seal", "bcdc", "000a")) is True
    assert usb_mode.foreign_camera("/dev/video0", fake_camera(tmp_path / "webcam", "046d", "0825")) is True
    assert usb_mode.foreign_camera("/dev/video0", fake_camera(tmp_path / "miraco", "2207", "0005")) is False
    assert usb_mode.foreign_camera("/dev/video0", fake_camera(tmp_path / "range", "2207", "110c")) is False
    assert usb_mode.foreign_camera("/dev/video9", fake_camera(tmp_path / "none", "bcdc", "000a")) is False     # no such camera
    monkeypatch.setenv("POINTYOINK_NO_DEVICE", "1")
    assert usb_mode.foreign_camera("/dev/video0", fake_camera(tmp_path / "off", "bcdc", "000a")) is False


def test_a_foreign_camera_is_not_present_not_streamed_and_gets_no_commands(tmp_path, monkeypatch):
    from app2.scan import sources, usb_mode
    node = tmp_path / "video0"; node.write_text("")
    monkeypatch.setattr(usb_mode, "foreign_camera", lambda dev, root=None: True)
    ran = []; monkeypatch.setattr(sources.subprocess, "Popen", lambda *a, **k: ran.append(a))
    src = sources.LiveSource(depth_dev=str(node))
    assert src.present() is False
    assert "left alone" in src.gone_text() and "PC mode" in src.gone_text()
    with pytest.raises(RuntimeError, match="not a MIRACO"): src._find_cameras()
    with pytest.raises(RuntimeError): sources.set_ir_gain(3)
    with pytest.raises(RuntimeError): sources.fill_led(True)
    assert ran == []


def test_our_own_scanner_is_still_present(tmp_path, monkeypatch):
    from app2.scan import sources, usb_mode
    node = tmp_path / "video0"; node.write_text("")
    monkeypatch.setattr(usb_mode, "foreign_camera", lambda dev, root=None: False)
    monkeypatch.setattr(sources, "other_scanner", lambda dev=None: False)
    assert sources.LiveSource(depth_dev=str(node)).present() is True


def test_a_seal_is_named_in_the_banner(tmp_path, monkeypatch):
    from app2.scan import sources, usb_mode
    monkeypatch.delenv("POINTYOINK_NO_DEVICE", raising=False)
    root = fake_camera(tmp_path / "seal", "bcdc", "000a")
    assert usb_mode.foreign_name("/dev/video0", root) == "3DMakerPro Seal"
    assert usb_mode.foreign_name("/dev/video0", fake_camera(tmp_path / "webcam", "046d", "0825")) == ""
    monkeypatch.setattr(usb_mode, "foreign_name", lambda node, root=None: "3DMakerPro Seal")
    text = sources.foreign_text("/dev/video0")
    assert text.startswith("A 3DMakerPro Seal is plugged in.") and "can't scan with it yet" in text and "PC mode" in text
    monkeypatch.setattr(usb_mode, "foreign_name", lambda node, root=None: "")
    assert sources.foreign_text("/dev/video0") == sources.FOREIGN_TEXT
