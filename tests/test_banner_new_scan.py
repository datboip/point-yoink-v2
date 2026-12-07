"""The wrong-scanner banner has a New scan button (user, 2026-12-04: "maybe a click here to start new scan?")."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen"); os.environ.setdefault("POINTYOINK_NO_DEVICE", "1")
from PySide6.QtWidgets import QApplication
from app2.qt.widgets import Banner


def test_wrong_scanner_banner_offers_new_scan():
    app = QApplication.instance() or QApplication([])
    b = Banner(); hits = []; b.new_scan.connect(lambda: hits.append(1))
    b.show_msg(("lost", "A RANGE is plugged in, and this project was made with a MIRACO. Start a new project to scan with the RANGE.", ""))
    assert b.act.isVisibleTo(b) and b.act.text() == "New scan"
    b.act.click(); assert hits == [1]
    b.show_msg(("lost", "Scanner disconnected. Connect the USB cable.", ""))
    assert not b.act.isVisibleTo(b)
    b.close()


def test_range_project_says_when_a_miraco_is_plugged_in(monkeypatch):
    from app2.scan import sources, usb_mode
    src = sources.RangeSource.__new__(sources.RangeSource); src.default_argv = True
    monkeypatch.setattr(usb_mode, "scanner_model", lambda *a: "miraco")
    assert "A MIRACO is plugged in" in src.gone_text() and "Start a new project" in src.gone_text()
    monkeypatch.setattr(usb_mode, "scanner_model", lambda *a: None)
    assert src.gone_text().startswith("Scanner disconnected")
