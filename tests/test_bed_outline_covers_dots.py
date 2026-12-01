# SPDX-License-Identifier: AGPL-3.0-or-later
"""The bed's circle reaches past its farthest dot (big Revopoint turntable, 2026-11-28: reach 217 mm, outer dots 239 mm)."""
import sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scanner"))
import bed as B


def _ring(r, n=12): a = np.linspace(0, 2 * np.pi, n, endpoint=False); return np.c_[r * np.cos(a), r * np.sin(a)]


def test_fit_outline_never_cuts_inside_the_farthest_dot():
    o = B.fit_outline(_ring(239.0), dot_diam=8.0, reach=217.0, shape="circle")
    assert o.radius >= 239.0 + 4.0 + 3.0 - 1e-6


def test_reach_wins_when_it_is_already_wider():
    assert B.fit_outline(_ring(80.0), dot_diam=8.0, reach=99.5, shape="circle").radius == 99.5


def test_a_saved_bed_with_a_short_circle_is_widened_on_load():
    dots = np.c_[_ring(239.0), np.zeros(12), np.full(12, 8.0)]
    b = B.BedModel(dots=dots.tolist(), dot_diam_mm=8.0, outline={"shape": "circle", "centre": [0, 0], "radius": 216.7})
    assert b.radius_mm >= 246.0 - 1e-6
    small = B.BedModel(dots=np.c_[_ring(80.0), np.zeros(12), np.full(12, 8.0)].tolist(), dot_diam_mm=8.0,
                       outline={"shape": "circle", "centre": [0, 0], "radius": 99.5})
    assert small.radius_mm == 99.5                                     # the small mat's nominal radius stays


def test_learning_view_draws_the_dots_found_so_far_inside_the_circle():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QImage, QPainter, QColor
    from app2.scan.bedhook import BedInfo
    from app2.qt.bed_card import draw_bed
    from app2.qt.theme import qc
    dots = tuple((float(x), float(y)) for x, y in _ring(230.0, 10))
    info = BedInfo(None, dots, 200.0, 8.0, "", True, None, None)           # radius shorter than the dots, as on 2026-11-28
    img = QImage(400, 400, QImage.Format.Format_RGB32); img.fill(QColor(0, 0, 0))
    p = QPainter(img); draw_bed(p, QRectF(0, 0, 400, 400), info, deg=120, big=True); p.end()
    want = qc("platter").rgb() & 0xFFFFFF
    hits = [(x, y) for x in range(0, 400, 2) for y in range(0, 400, 2) if img.pixel(x, y) & 0xFFFFFF == want]
    assert hits, "no dots drawn while learning"
    assert all(10 <= x <= 390 and 10 <= y <= 390 for x, y in hits)          # all inside the view, none cut off
