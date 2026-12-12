"""Import page: tick single sides on the opened row; only those are imported (with frames). Empty scan starts are hidden."""
import json, os, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen"); os.environ.setdefault("POINTYOINK_NO_DEVICE", "1")
from PySide6.QtWidgets import QApplication, QCheckBox


def test_tick_sides_then_import_only_those(tmp_path, monkeypatch):
    monkeypatch.setenv('POINTYOINK_CONFIG', str(tmp_path / 'config.json')); monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path / 'cache'))
    app = QApplication.instance() or QApplication([])
    from app2.qt import device_projects as D
    dev = tmp_path / 'dev'; proj = dev / 'Projects' / 'Project12102026010504'
    for n, frames in (('12102026010504', 45), ('12102026010600', 30), ('12102026010700', 0)):
        side = proj / 'data' / n; side.mkdir(parents=True)
        (side / 'property.rvproj').write_text(json.dumps({'vf_count': frames}))
        if frames: (side / 'preview.png').write_bytes(b'png')
    w = D.DeviceProjects(str(tmp_path / 'lib')); w.root = str(dev); w.show(); got = []; w._previewed.connect(lambda n, shots: got.append(shots))
    item = D.ProjectItem(['Project12102026010504'] + [''] * 10); item.setData(0, D.Qt.UserRole, 'Project12102026010504'); item.setData(0, D.Qt.UserRole + 1, {}); w.files.addTopLevelItem(item)
    w._preview_for = None; w._load_previews(item); end = time.monotonic() + 3
    while not got and time.monotonic() < end: app.processEvents(); time.sleep(.01)
    app.processEvents()
    boxes = [b for b in w.files.findChildren(QCheckBox) if b.text() == 'Import this side']
    assert len(boxes) == 2                                              # the empty scan start has no card
    assert any('1 empty side' in l.text() for l in w.files.findChildren(D.QLabel))
    boxes[1].setChecked(True); app.processEvents()
    assert w._side_picks == {'Project12102026010504': {'12102026010600'}} and w.copy_b.text() == 'Import 1 side'
    ran = []; monkeypatch.setattr(w, 'run', lambda mode, args: ran.append((mode, args)))
    w.copy()
    args = ran[0][1]
    assert json.loads(args[args.index('--sides-json') + 1]) == {'Project12102026010504': ['12102026010600']}
    assert json.loads(args[args.index('--what-json') + 1]) == {'Project12102026010504': 'full'}
    w.select_all(False); assert w._side_picks == {}
