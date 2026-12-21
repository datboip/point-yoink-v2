"""Import page: naming a project that was already received renames its library copy too, not only the next import."""
import json, os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen"); os.environ.setdefault("POINTYOINK_NO_DEVICE", "1")
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QTreeWidgetItem


def test_rename_after_receive_renames_library_copy(tmp_path, monkeypatch):
    monkeypatch.setenv('POINTYOINK_CONFIG', str(tmp_path / 'config.json')); monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path / 'cache'))
    app = QApplication.instance() or QApplication([])
    from app2.qt import device_projects as D
    from app2.transfer.projects import library_folder
    from app2.project_preview import META_NAME
    lib = tmp_path / 'lib'; name = 'Project12102026010504'
    copy = library_folder(str(lib), name); (copy / 'data').mkdir(parents=True)
    w = D.DeviceProjects(str(lib)); refreshed = []; w.imported.connect(refreshed.append)
    item = QTreeWidgetItem(); item.setData(0, Qt.UserRole, name)
    monkeypatch.setattr(D.QInputDialog, 'getText', lambda *a, **k: ('RSX A bracket', True))
    monkeypatch.setattr(w, '_relabel', lambda item: None)
    w._rename(item, 0)
    assert json.loads((copy / META_NAME).read_text())['name'] == 'RSX A bracket'
    assert refreshed == [str(copy)]
    # clearing the name leaves the library copy's name alone
    monkeypatch.setattr(D.QInputDialog, 'getText', lambda *a, **k: ('', True))
    w._rename(item, 0)
    assert json.loads((copy / META_NAME).read_text())['name'] == 'RSX A bracket'
    w.close()


def test_rename_before_receive_touches_nothing(tmp_path, monkeypatch):
    monkeypatch.setenv('POINTYOINK_CONFIG', str(tmp_path / 'config.json')); monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path / 'cache'))
    app = QApplication.instance() or QApplication([])
    from app2.qt import device_projects as D
    lib = tmp_path / 'lib'; lib.mkdir()
    w = D.DeviceProjects(str(lib)); refreshed = []; w.imported.connect(refreshed.append)
    item = QTreeWidgetItem(); item.setData(0, Qt.UserRole, 'Project12102026010504')
    monkeypatch.setattr(D.QInputDialog, 'getText', lambda *a, **k: ('Later name', True))
    monkeypatch.setattr(w, '_relabel', lambda item: None)
    w._rename(item, 0)
    assert refreshed == [] and list(lib.iterdir()) == []
    w.close()
