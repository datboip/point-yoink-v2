"""Learn bed shows its progress big over the model panel: the dots placed so far and an arc (2026-10-25)."""
import sys
from pathlib import Path
from types import SimpleNamespace as NS
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scanner'))


def adapter(live):
    from app2.scan.bed_adapter import ScannerBed
    a = ScannerBed.__new__(ScannerBed); a.bed = NS(radius_mm=300.0); a.pending = None; a.plane = None
    a.learner = None if live is None else NS(live=live); return a


def test_learning_map_puts_the_dots_in_the_middle():
    assert adapter(None).learning_map() is None
    m = adapter((np.zeros((0, 2)), None)).learning_map(); assert m.dots == () and m.provisional
    # far from where the counting started, and with a bigger bed learned before: neither shows in the picture
    m = adapter((np.array([[210., 80.], [250., 80.], [210., 110.], [250., 110.]]), 5.0)).learning_map()
    assert m.dots == ((-20.0, -15.0), (20.0, -15.0), (-20.0, 15.0), (20.0, 15.0)) and m.dot_mm == 5.0
    assert abs(m.radius - (25.0 + 7.5)) < 0.1


def test_no_size_is_said_while_learning(monkeypatch):
    from PySide6.QtWidgets import QApplication
    from app2.qt import bed_card
    from app2.scan.bedhook import BedInfo
    QApplication.instance() or QApplication([])
    said = []; chip = bed_card.chip
    monkeypatch.setattr(bed_card, "chip", lambda p, x, y, parts, size: said.append(parts[0][0]) or chip(p, x, y, parts, size))
    v = bed_card.BedView(); v.resize(400, 300); info = BedInfo(None, ((10.0, 0.0),), 40.0, None, '', True, None)
    v.set_bed(info, 'x', 120); v.grab(); assert said == ["Learning bed"]
    said.clear(); v.set_bed(info, 'x'); v.grab(); assert said == ["Bed map", "Bed 80 mm across"]


def test_bed_view_shows_the_map_while_learning(tmp_path):
    from PySide6.QtWidgets import QApplication
    from app2.qt.bed_card import BedView
    from app2.scan.bedhook import BedInfo
    QApplication.instance() or QApplication([])
    v = BedView(); info = BedInfo(None, ((10.0, 0.0),), 40.0, None, '', True, None, None, 'dots', None)
    v.set_bed(info, 'Learning: 120 of 360°, 1 dots', 120); v.resize(400, 300); v.show(); v.repaint()
    assert v.deg == 120 and v.info is info
    v.set_bed(info, 'x'); assert v.deg is None
