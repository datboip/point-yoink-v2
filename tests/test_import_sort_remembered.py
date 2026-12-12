"""The Import list sorts by Scanned, newest first, the first time, and keeps the sort last clicked."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen"); os.environ.setdefault("POINTYOINK_NO_DEVICE", "1")
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication


def test_sort_is_remembered(tmp_path, monkeypatch):
    monkeypatch.setenv('POINTYOINK_CONFIG', str(tmp_path / 'config.json')); monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path / 'cache'))
    app = QApplication.instance() or QApplication([])
    from app2.qt import device_projects as D
    w = D.DeviceProjects(str(tmp_path / 'lib')); hd = w.files.header()
    assert hd.sortIndicatorSection() == 9 and hd.sortIndicatorOrder() == Qt.DescendingOrder
    w.files.sortByColumn(2, Qt.AscendingOrder)
    w2 = D.DeviceProjects(str(tmp_path / 'lib')); hd2 = w2.files.header()
    assert hd2.sortIndicatorSection() == 2 and hd2.sortIndicatorOrder() == Qt.AscendingOrder
