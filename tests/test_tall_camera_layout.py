# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tall pictures (a RANGE, turned upright): the camera block fills the page height, and a narrow IR header keeps its
picker whole."""
import pathlib, tempfile
import numpy as np
from PySide6.QtWidgets import QApplication
from app2.qt import theme, ui_level
from test_round25_ui import scene_state


def page(monkeypatch, size):
    monkeypatch.setattr(ui_level, "saved", lambda: "Advanced")
    app = QApplication.instance() or QApplication([]); theme.install(app)
    from app2.qt.scan_page import ScanPage
    from app2.qt.bridge import SessionBridge
    from app2.scan.preview import LiveView
    y, x = np.mgrid[0:640, 0:400]; a = np.dstack([x % 256, y % 256, np.full_like(x, 60)]).astype(np.uint8)
    c = np.zeros((800, 450, 3), np.uint8)
    v = LiveView(ir=a, depth=a, colour=c, colour_clean=c, ir_right=a, ir_both=a, colour_guides=None, ir_guides=None, right_guides=None)
    p = ScanPage(SessionBridge(), False); p.resize(*size); p.show(); p.on_state(scene_state(pathlib.Path(tempfile.mkdtemp())))
    for _ in range(3): p.on_live(v); app.processEvents()
    p._size = None; p.relayout(*size)
    for _ in range(5): app.processEvents()
    return p, app


def test_wide_page_stacks_the_tall_tiles_for_a_bigger_main_picture(monkeypatch):
    p, app = page(monkeypatch, (1920, 1080))
    try:
        assert p.tall_pictures and not p.tall_row
        large = p._camera_order()[0]
        assert large.width() > 300 and large.height() > 550          # in a row it was about 250 x 420, with a gap under it
    finally: p.close(); app.processEvents()


def test_narrow_ir_header_keeps_its_picker_whole(monkeypatch):
    p, app = page(monkeypatch, (1366, 768))
    try:
        h = p.ir.header
        assert h.row.sizeHint().width() <= h.width()
        assert h.ir.width() >= h.ir.minimumSizeHint().width()
    finally: p.close(); app.processEvents()
