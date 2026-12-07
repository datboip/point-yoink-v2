# SPDX-License-Identifier: AGPL-3.0-or-later
"""Test a scanner: the camera firmware is read from the scanner (read-only) and lands in the report."""
import os, tempfile
from pathlib import Path
os.environ.setdefault('POINTYOINK_CONFIG', str(Path(tempfile.mkdtemp()) / 'config.json'))
from app2 import scanner_check as sc


def test_no_camera_and_unknown_makers_give_no_firmware():
    assert sc.firmware('/dev/no-such-camera', '2207') == ''          # nothing to open: empty, never an error
    assert sc.firmware('/dev/no-such-camera', '046d') == ''          # a maker we have no query for is not asked at all
    assert sc.firmware('/dev/null', '2207') == ''                    # not a camera: the query is refused


def test_only_a_version_is_taken_as_firmware(monkeypatch):
    """The control could hold anything on another model: bytes that are not a version are dropped."""
    import fcntl
    answers = {}
    answers['cur'] = b'v2.3.103.20231212|v301.2.15.1204\0\0'
    monkeypatch.setattr(sc.os, 'open', lambda *a, **k: 99); monkeypatch.setattr(sc.os, 'close', lambda fd: None)
    def sized(fd, req, q):                                           # GET_LEN says how long the text is
        data = len(answers['cur']).to_bytes(2, 'little') if q.query == 0x85 else answers['cur']
        for i, b in enumerate(data[:q.size]): q.data[i] = b
    monkeypatch.setattr(fcntl, 'ioctl', sized)
    assert sc.firmware('/dev/video0', '2207') == 'v2.3.103.20231212|v301.2.15.1204'
    answers['cur'] = bytes([1, 0, 255, 7, 0, 0, 0, 0])
    assert sc.firmware('/dev/video0', '2207') == ''


def test_the_report_names_the_firmware():
    lines = sc.details_text(dict(interfaces=[], firmware='v2.9.43.20221214|v7.7.6.1213'))
    assert any('camera firmware, read from the scanner: v2.9.43.20221214|v7.7.6.1213' in l for l in lines)
    assert not any('firmware' in l for l in sc.details_text(dict(interfaces=[])))


def test_the_found_card_shows_the_camera_firmware(monkeypatch):
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from tests.test_scanner_test_window import DEV
    monkeypatch.setattr(sc, 'usb_devices', lambda root='/sys/bus/usb/devices': [DEV])
    monkeypatch.setattr(sc, 'video_nodes', lambda uid, root='': [])
    from app2.qt.scanner_test import ScannerTest
    w = ScannerTest(); g = w.guided
    g._tick(); assert g.found_fw.isHidden()                                  # nothing read: no empty chip
    w.det['firmware'] = 'v2.9.43.20221214|v7.7.6.1213'; g._tick()
    assert not g.found_fw.isHidden() and g.found_fw.text() == 'Camera firmware v2.9.43.20221214'
    w.close()
