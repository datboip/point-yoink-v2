# SPDX-License-Identifier: AGPL-3.0-or-later
"""Test a scanner: the USB details read from sysfs (extension units, drivers, serial ports, drives, USB 2 speed) and what they mean."""
from app2 import scanner_check as sc

# a camera interface with one extension unit (the RANGE's), and its interrupt endpoint
XU_BLOB = bytes.fromhex("0904000001" "0e0100" "05" "0705810310 0008".replace(" ", "")
                        + "1c2406046d1a21c27e784a3cac067e434b676f9a0e010203ffa20700")


def test_parse_descriptors_finds_interfaces_endpoints_and_xu():
    d = sc.parse_descriptors(XU_BLOB)
    assert d["interfaces"][0]["cls"] == "0e/01/00" and d["interfaces"][0]["endpoints"][0] == dict(address="0x81", type="interrupt", max_packet=16)
    assert d["xu"] == [dict(unit=4, guid="c2211a6d-787e-3c4a-ac06-7e434b676f9a", controls=14, interface=0)]


def _fake(tmp_path, version="3.20", speed="480", tty=False, drive=False, driver=True):
    root = tmp_path / "usb"; dev = root / "1-2"; intf = dev / "1-2:1.0"; intf.mkdir(parents=True)
    (dev / "descriptors").write_bytes(XU_BLOB); (dev / "version").write_text(" %s\n" % version); (dev / "speed").write_text(speed + "\n")
    (intf / "bInterfaceNumber").write_text("00\n")
    if driver: (tmp_path / "uvcvideo").mkdir(); (intf / "driver").symlink_to(tmp_path / "uvcvideo")
    if tty: (intf / "tty" / "ttyACM0").mkdir(parents=True)
    if drive: (intf / "host5" / "target5:0:0" / "5:0:0:0" / "block" / "sdx").mkdir(parents=True)
    mounts = tmp_path / "mounts"; mounts.write_text("/dev/sdx1 /media/me/SCANNER vfat rw 0 0\n")
    return sc.usb_details("1-2", root=str(root), mounts=str(mounts))


def test_usb_details_reads_everything_without_touching_the_device(tmp_path):
    det = _fake(tmp_path, tty=True, drive=True, driver=False)
    assert det["unclaimed"] == [0] and det["serial_ports"] == ["/dev/ttyACM0"] and det["storage"] == ["/dev/sdx"]
    assert det["mounted"] == ["/media/me/SCANNER"] and "USB 2 speed" in det["warnings"][0]
    text = "\n".join(sc.details_text(det))
    assert "driver: NONE" in text and "extension unit 4" in text and "WARNING" in text


def test_usb3_at_usb3_speed_has_no_warning(tmp_path):
    assert _fake(tmp_path, speed="5000")["warnings"] == []


def test_assess_uses_the_details():
    dev = dict(vendor="1234", product="0001", classes=["0e"])
    assert sc.assess(dev, [], [], dict(fourccs=["Z16", "YUYV"]))[0] == "promising"
    assert sc.assess(dev, [], [], dict(storage=["/dev/sdx"]))[0] == "files"
    assert sc.assess(dict(dev, classes=["02"]), [], [], dict(serial_ports=["/dev/ttyACM0"]))[0] == "capture"
    assert "blue (USB 3)" in sc.assess(dev, [], [], dict(warnings=["plug it straight into a blue (USB 3) port"]))[1]
