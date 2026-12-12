# SPDX-License-Identifier: AGPL-3.0-or-later
"""Import page without a scanner: a click on a project row ticks it, a second click clears it; the folder follows Preferences."""
import os, tempfile
from pathlib import Path
os.environ['POINTYOINK_CONFIG'] = str(Path(tempfile.mkdtemp()) / 'config.json')
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication


def _page(lib):
    QApplication.instance() or QApplication([])
    from app2.qt.device_projects import DeviceProjects
    return DeviceProjects(lib)


def test_row_click_ticks_and_clears(tmp_path):
    d = _page(str(tmp_path / 'lib')); d.mode = 'list'
    d.worker_event(dict(event='project', name='ProjectLive11012026101010', sides=2, mesh=True))
    item = d.files.topLevelItem(0)
    d.files.itemClicked.emit(item, 0); assert d.picked(item) == 'models'
    d.files.itemClicked.emit(item, 0); assert d.picked(item) is None
    item.setCheckState(5, Qt.Checked); assert d.picked(item) == 'full'
    d.files.itemClicked.emit(item, 3); assert d.picked(item) == 'full'          # the tick cells keep their own clicks
    was = d.picked(item); d.files.itemClicked.emit(item, 2); assert item.isExpanded() and d.picked(item) == was   # the Sides number opens the sides
    d.files.itemClicked.emit(item, 2); assert not item.isExpanded()


def test_wifi_rows_ignore_clicks(tmp_path):
    d = _page(str(tmp_path / 'lib')); d.mode = 'wifi'
    d.worker_event(dict(event='project', name='ProjectLive11012026101011', sides=1, mesh=False))
    item = d.files.topLevelItem(0); d.files.itemClicked.emit(item, 0)
    assert item.data(3, Qt.CheckStateRole) is None


def test_folder_follows_preferences_only_from_the_default(tmp_path):
    from app2 import library_dir
    library_dir.set_default(str(tmp_path / 'first'))
    d = _page(None); assert d.library.endswith('first')
    library_dir.set_default(str(tmp_path / 'second')); d.show(); assert d.library.endswith('second')
    d.hide(); other = _page(str(tmp_path / 'given'))
    library_dir.set_default(str(tmp_path / 'third')); other.show(); assert other.library.endswith('given')
    d.close(); other.close()


def test_unread_rows_show_moving_dots_and_the_serial_can_be_copied(tmp_path):
    d = _page(str(tmp_path / 'lib')); d.mode = 'list'; d.show()
    d.worker_event(dict(event='project', name='ProjectLive11012026101012', sides=2, mesh=True))
    item = d.files.topLevelItem(0); seen = set()
    for _ in range(3): d._tick_dots(); seen.add(item.text(3))
    assert len(seen) == 3 and all(set(t) <= {'•', ' '} for t in seen) and d.picked(item) is None      # moving, and no tick came of it
    d.worker_event(dict(event='size', name='ProjectLive11012026101012', models=5, full=9, files=2, mfiles=1, done=True))
    was = item.text(3); d._tick_dots(); assert item.text(3) == was and '•' not in was           # a read row keeps its size
    d._serial = 'ABC123'; d._show_serial(); d._copy_serial()
    assert QApplication.clipboard().text() == 'ABC123' and d.copy_serial_b.text() == 'Copied' and '•' in d.dev_serial.text()   # copied without being shown
    d.close()


def test_disconnect_usb_lets_go_and_stays_on_the_page(tmp_path):
    """user 2026-12-10: "a button for usb disconnect so we can switch it to ... wifi ... or pc mode"."""
    d = _page(str(tmp_path / 'lib')); d.show(); asked = []; d.connect_requested.connect(asked.append)
    d._buttons(); assert d.connect_b.text() == 'Connect USB'
    d.root = str(tmp_path); d.receipt = dict(owned=False); d.worker_event(dict(event='project', name='ProjectLive11012026101013', sides=1, mesh=False)); d._buttons()
    assert d.connect_b.text() == 'Disconnect USB' and d.connect_b.isEnabled() and d.refresh_b.isEnabled()
    d.connect_b.click()
    assert d.root is None and d.files.topLevelItemCount() == 0 and d.isVisible() and asked == [] and 'USB released' in d.status.text()
    assert d.connect_b.text() == 'Connect USB' and d._auto_connected            # and it does not connect again by itself
    d.close()


def test_default_is_ticked_and_fixed_on_the_picture_tabs_and_comes_back(tmp_path):
    d = _page(str(tmp_path / 'lib')); d.show(); assert d.default_c.isEnabled() and not d.default_c.isChecked()
    d.tabs.setCurrentIndex(1); assert d.default_c.isChecked() and not d.default_c.isEnabled() and 'screenshots' in d.default_c.toolTip()
    d.tabs.setCurrentIndex(2); assert d.default_c.isChecked() and 'screen recordings' in d.default_c.toolTip()
    d.tabs.setCurrentIndex(0); assert d.default_c.isEnabled() and not d.default_c.isChecked()      # the Projects choice is as it was left
    d.close()


def test_the_list_from_last_time_shows_at_once_and_is_checked_against_the_scanner(tmp_path, monkeypatch):
    """user 2026-12-10: "can we cache this list too with an icon on it ... saying its old"."""
    monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path / 'cache'))
    d = _page(str(tmp_path / 'lib')); d.mode = 'list'; d.show()
    for n in ('ProjectLive11012026101014', 'ProjectLive11012026101015'): d.worker_event(dict(event='project', name=n, sides=2, mesh=True))
    d._settle_list(True); d.files.clear(); d._show_remembered()
    assert d.files.topLevelItemCount() == 2 and all(d.files.topLevelItem(i).text(10) == d.OLD for i in range(2))      # shown at once, marked old
    kept = next(d.files.topLevelItem(i) for i in range(2) if d.files.topLevelItem(i).data(0, Qt.UserRole).endswith('14')); kept.setCheckState(3, Qt.Checked)
    d.worker_event(dict(event='project', name='ProjectLive11012026101014', sides=3, mesh=True))               # the scanner still has this one
    assert d.files.topLevelItemCount() == 2 and kept.text(10) == '' and kept.text(2) == '3' and d.picked(kept) == 'models'   # same row, its tick kept
    d._settle_list(True); assert d.files.topLevelItemCount() == 1                                              # the other is gone from the scanner
    d.files.clear(); d._show_remembered(); assert d.files.topLevelItemCount() == 1
    d.close()
