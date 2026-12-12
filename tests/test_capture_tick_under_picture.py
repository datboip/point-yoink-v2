# SPDX-License-Identifier: AGPL-3.0-or-later
"""Screenshots and recordings: the tick circle sits under the picture, not over it (user 2026-12-10)."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import QRect
from PySide6.QtWidgets import QApplication


def test_the_tick_circle_is_below_the_picture_and_inside_the_tile():
    QApplication.instance() or QApplication([])
    from app2.qt.capture_grid import CapDelegate
    d = CapDelegate(); tile = QRect(0, 0, d.tile_w, d.tile_h()); pic = d._pic(tile.adjusted(4, 4, -4, -4)); c = d.check_rect(tile)
    assert c.top() > pic.bottom() and tile.contains(c) and not c.intersects(pic)


def test_screenshot_pictures_are_kept_and_not_read_from_the_scanner_twice(tmp_path, monkeypatch):
    """user 2026-12-10: "still gotta find a way to cache screen shots"."""
    import time
    from PySide6.QtGui import QImage, QColor
    monkeypatch.setenv('POINTYOINK_CONFIG', str(tmp_path / 'config.json')); monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path / 'cache')); monkeypatch.setenv('POINTYOINK_NO_DEVICE', '1')
    app = QApplication.instance() or QApplication([])
    from app2.qt import device_projects as D
    monkeypatch.setattr(D, 'capture_dir', lambda kind: str(tmp_path / 'shots'))
    dev = tmp_path / 'dev'; (dev / 'Screenshots').mkdir(parents=True); src = dev / 'Screenshots' / '10152026013300.png'
    img = QImage(64, 36, QImage.Format_RGB32); img.fill(QColor('#2a7bd8')); img.save(str(src), 'PNG')
    w = D.DeviceProjects(str(tmp_path / 'lib')); w.root = str(dev); got = []; w._capThumb.connect(lambda rel, data: got.append(rel))
    w._caps_rows = [dict(kind=w.KINDS[1], name=src.name, relpath='Screenshots/' + src.name, size=src.stat().st_size)]
    w.tabs.blockSignals(True); w.tabs.setCurrentIndex(1); w.tabs.blockSignals(False)
    def fill(n):
        w._fill_caps(); end = time.monotonic() + 3
        while len(got) < n and time.monotonic() < end: app.processEvents(); time.sleep(.01)
    fill(1); assert got == ['Screenshots/' + src.name]
    end = time.monotonic() + 2
    while not list((tmp_path / 'cache').rglob('*.jpg')) and time.monotonic() < end: time.sleep(.02)
    assert list((tmp_path / 'cache' / 'pointyoink' / 'import-thumbs').glob(src.name + '.*.jpg'))
    src.unlink(); fill(2); assert len(got) == 2            # shown again with the scanner's file gone: it came from this PC
    w.close()
