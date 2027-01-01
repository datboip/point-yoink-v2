"""A MetroX answers with the RANGE's USB id (2207:110c). It is told apart by the picture sizes it lists,
so a RANGE's settings never go to them and the app names what is plugged in."""
import os
import struct

import pytest

METROX = bytes.fromhex(
    "12012003ef02010907220c111005010203010902d102050104803e080b00020e03000509040000010e0100050d240100015000006cdc020101122402"
    "0101020000000000000000030a00000c240502010040025f1f00000924030301010002001c2406046d1a21c27e784a3cac067e434b676f9a0e010203"
    "ffa2870007058103100008063000001000052503100009040100000e0200060f2401023b018200030000000100001b24040102595559320000100080"
    "0000aa00389b711001000000001e240501004006b00400c0270900804f1200983a002a2c0a000180841e001e240502002003580200f0490200e09304"
    "00a60e002a2c0a000180841e001b240402065931362000001000800000aa00389b711001000000001e240501002003580200f0490200e0930400a60e"
    "002a2c0a000180841e001e240502002003b00400e0930400c02709004c1d002a2c0a000180841e001e240503002003080700d0dd0600a0bb0d00f22b"
    "002a2c0a000180841e001e240504004006b00400c0270900804f1200983a002a2c0a000180841e001e240505004006600900804f1200009f24003075"
    "002a2c0a000180841e001e240506004006100e0040771b0080ee3600c8af002a2c0a000180841e0006240d01010409040101010e0200060705820500"
    "0401063009020078080b02020e03000809040200010e0100080d240100015000006cdc0201031224020101020000000000000000030a00000c240502"
    "010040025f1f00000924030301010002001c2406046d1a21c27e784a3cac067e434b676f9a0e010203ffa28700070583031000080630000010000525"
    "03100009040300000e0200090e2401013d0084000300000001000b240601010001000000001e240701004006b00400c0270900804f1200983a001516"
    "05000140420f0006240d01010409040301010e0200090705840500040106300300001009040400020300000b09210101000122210007058503000401"
    "06300000000407050103000401063000000004")          # what a MetroX describes itself as over USB (a tester's report)


def described(*sizes):
    """A camera's descriptors with one video streaming interface offering Y16 in these sizes."""
    out = bytes([9, 4, 0, 0, 1, 14, 1, 0, 0]) + bytes([9, 0x24, 5, 1, 0, 128, 2, 32, 3])      # video control: a processing unit is no picture size
    out += bytes([9, 4, 1, 0, 0, 14, 2, 0, 0]) + bytes([27, 0x24, 4, 1, len(sizes)]) + b"Y16 " + bytes(18)
    for i, (w, h) in enumerate(sizes): out += bytes([30, 0x24, 5, i + 1, 0]) + struct.pack("<HH", w, h) + bytes(21)
    return out


RANGE = described((640, 400), (1280, 800), (640, 800)); INSPIRE = described((640, 512), (640, 1024), (1920, 512))


def plug(tmp_path, monkeypatch, blob, product="110c", node="video0"):
    monkeypatch.delenv("POINTYOINK_NO_DEVICE", raising=False)            # only made-up sysfs folders are read
    usb = tmp_path / "usb" / "2-2"; part = usb / "2-2:1.0"; part.mkdir(parents=True)
    (usb / "idVendor").write_text("2207\n"); (usb / "idProduct").write_text(product + "\n")
    if blob is not None: (usb / "descriptors").write_bytes(blob)
    cam = tmp_path / "v4l" / node; cam.mkdir(parents=True); os.symlink(part, cam / "device")
    (cam / "index").write_text("0\n"); (cam / "name").write_text("REVO_PRODUCT: DepthCam\n")
    return str(tmp_path / "usb"), str(tmp_path / "v4l")


@pytest.mark.parametrize("blob, name", [(METROX, "Revopoint MetroX"), (described((320, 200)), "Revopoint scanner")])
def test_another_model_on_the_same_id_is_left_alone(tmp_path, monkeypatch, blob, name):
    from app2.scan import range_device, usb_mode
    usb, v4l = plug(tmp_path, monkeypatch, blob)
    assert usb_mode.scanner_model(usb) is None and usb_mode.usb_mode(usb) == "other" and usb_mode.unsupported_name(usb) == name
    assert usb_mode.camera_model("/dev/video0", v4l) is None and usb_mode.foreign_camera("/dev/video0", v4l) is True
    assert usb_mode.foreign_name("/dev/video0", v4l) == name and range_device.nodes(v4l) == {}
    monkeypatch.setenv("POINTYOINK_NO_DEVICE", "1")
    assert usb_mode.unsupported_name(usb) == ""


@pytest.mark.parametrize("blob", [RANGE, INSPIRE, None, b"", RANGE[:20]])
def test_a_scanner_we_scan_with_is_kept_also_when_it_cannot_be_read(tmp_path, monkeypatch, blob):
    from app2.scan import range_device, usb_mode
    usb, v4l = plug(tmp_path, monkeypatch, blob)
    assert usb_mode.scanner_model(usb) == "range" and usb_mode.usb_mode(usb) == "pc" and usb_mode.unsupported_name(usb) == ""
    assert usb_mode.foreign_camera("/dev/video0", v4l) is False and range_device.nodes(v4l) == {"depth": "/dev/video0"}


def test_a_supported_scanner_beside_it_is_still_found(tmp_path, monkeypatch):
    from app2.scan import usb_mode
    usb, _ = plug(tmp_path, monkeypatch, METROX)
    other = tmp_path / "usb" / "1-1"; other.mkdir(); (other / "idVendor").write_text("2207\n"); (other / "idProduct").write_text("0005\n")
    assert usb_mode.scanner_model(usb) == "miraco" and usb_mode.usb_mode(usb) == "pc"


def test_the_app_names_it_and_does_not_ask_for_pc_mode(monkeypatch):
    from app2.qt import resource_panel, usage_meter
    from app2.scan import sources, usb_mode
    for m in (usb_mode, usage_meter):
        monkeypatch.setattr(m, "usb_mode", lambda: "other"); monkeypatch.setattr(m, "unsupported_name", lambda: "Revopoint MetroX")
    monkeypatch.setattr(usb_mode, "scanner_model", lambda: None)
    assert usb_mode.pill_text() == "Revopoint MetroX not supported yet" and "can't scan with it yet" in usb_mode.help_text()
    text = resource_panel.plugged_text()
    assert text[0] == "Revopoint MetroX plugged in over USB" and text[-1] is False and "PC mode" not in " ".join(text[:-1])
    monkeypatch.setattr(usb_mode, "foreign_name", lambda node, root=None: "")               # a webcam sits at the first camera node
    assert sources.foreign_text("/dev/video0").startswith("A Revopoint MetroX is plugged in.")


def test_scanner_check_says_metrox():
    from app2 import scanner_check as sc
    dev = dict(id="2-2", vendor="2207", product="110c", name="REVO_PRODUCT", classes=["03", "0e"])
    sizes = ["800x600", "800x1200", "800x1800", "1600x1200", "1600x2400", "1600x3600"]
    level, text = sc.assess(dev, [], [], dict(sizes=["Y16 " + s for s in sizes]))
    assert level == "capture" and "looks like a MetroX" in text
    node = dict(dev="/dev/video2", card="REVO_PRODUCT: DepthCam", capture=True, formats=[("Y16", s) for s in sizes], raw="")
    assert "looks like a MetroX" in " ".join(sc.verdict([dev], [node]))
