"""Test a scanner starts on a device that has camera views, not the first USB device it lists (2026-12-10: an ESP32 test
board was shown as "your scanner" while a 3DMakerPro Seal with two cameras was plugged in)."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from app2.qt.scanner_test import first_with_cameras


def test_the_device_with_cameras_is_picked_first():
    devs = [dict(id="1-4", ids=["1-4"]), dict(id="3-2.3.1", ids=["3-2.3.1", "3-2.3.2"])]
    nodes = {"3-2.3.1": [dict(dev="/dev/video0")], "3-2.3.2": [dict(dev="/dev/video2")]}
    assert first_with_cameras(devs, lambda i: nodes.get(i, [])) == 1


def test_no_cameras_anywhere_starts_at_the_top():
    assert first_with_cameras([dict(id="1-4"), dict(id="1-5")], lambda i: []) == 0
    assert first_with_cameras([], lambda i: []) == 0
