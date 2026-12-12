# SPDX-License-Identifier: AGPL-3.0-or-later
"""Import page, Get camera files: the result is saved for the MIRACO and the line says what to do about a missing camera."""
import os
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen'); os.environ.setdefault('POINTYOINK_NO_DEVICE', '1')
import json
from PySide6.QtWidgets import QApplication
from app2.scan import settings


def test_result_is_saved_and_the_missing_camera_is_named(tmp_path, monkeypatch):
    monkeypatch.setenv('POINTYOINK_CONFIG', str(tmp_path / 'config.json'))
    app = QApplication.instance() or QApplication([])
    from app2.qt.device_projects import DeviceProjects
    w = DeviceProjects(str(tmp_path / 'lib'))
    assert not w.calib_b.isEnabled()                       # nothing to read until the scanner is connected
    monkeypatch.setattr(settings, 'SECTION', 'scan_range')   # a RANGE was used last: the MIRACO's files still go to the MIRACO
    w._camera_files_done({'near': '/x/near/param', 'far': None})
    saved = json.loads((tmp_path / 'config.json').read_text())
    assert saved['scan'] == {'near_param': '/x/near/param'} and 'scan_range' not in saved and settings.SECTION == 'scan_range'
    t = w.status.text(); assert 'Up close' in t and 'None found for Distance scan' in t and 'Far mode' in t
    w._camera_files_done({'near': '/x/near/param', 'far': '/x/far/param'}); assert 'both cameras' in w.status.text()
    w._camera_files_done({'near': None, 'far': None}); assert 'No calibration files found' in w.status.text()
    w._calib_only = 'Project12102026010504'; w._camera_files_done({'near': None, 'far': '/x/far/param'})
    assert w.status.text() == 'Calibration files saved for Distance scan (Far), from Project12102026010504.'
    w._camera_files_done({'near': None, 'far': None}); assert 'No calibration files the app can use in Project12102026010504' in w.status.text()


def test_side_pictures_are_kept_after_the_first_read(tmp_path, monkeypatch):
    """Opening a scanner project again does not read the scanner again (user 2026-12-10: "if seen before y not cache the images")."""
    import time
    monkeypatch.setenv('POINTYOINK_CONFIG', str(tmp_path / 'config.json')); monkeypatch.setenv('XDG_CACHE_HOME', str(tmp_path / 'cache'))
    app = QApplication.instance() or QApplication([])
    from app2.qt import device_projects as D
    dev = tmp_path / 'dev'; side = dev / 'Projects' / 'Project12102026010504' / 'data' / '12102026010504'; side.mkdir(parents=True)
    (side / 'preview.png').write_bytes(b'png'); (side / 'property.rvproj').write_text(json.dumps({'vf_count': 45, 'scan_param': {'accuracy_type': 1}}))
    w = D.DeviceProjects(str(tmp_path / 'lib')); w.root = str(dev); got = []; w._previewed.connect(lambda n, shots: got.append(shots))
    item = D.ProjectItem(['Project12102026010504'] + [''] * 10); item.setData(0, D.Qt.UserRole, 'Project12102026010504'); item.setData(0, D.Qt.UserRole + 1, {}); w.files.addTopLevelItem(item)
    def opened():
        w._preview_for = None; w._load_previews(item); end = time.monotonic() + 3
        while len(got) < want and time.monotonic() < end: app.processEvents(); time.sleep(.01)
    want = 1; opened(); assert got[0][0][1] == b'png' and '45 frames' in got[0][0][2]
    (side / 'preview.png').unlink(); (side / 'property.rvproj').unlink()            # the scanner is not asked the second time
    want = 2; opened(); assert got[1] == got[0]


def test_page_connects_by_itself_when_file_transfer_is_already_on(tmp_path, monkeypatch):
    """It said "Scanner connected in File Transfer mode" and still waited for Connect USB (user 2026-12-10)."""
    monkeypatch.setenv('POINTYOINK_CONFIG', str(tmp_path / 'config.json'))
    app = QApplication.instance() or QApplication([])
    from app2.qt import device_projects as D
    mode = ['other']; monkeypatch.setattr(D, 'usb_mode', lambda: mode[0])
    w = D.DeviceProjects(str(tmp_path / 'lib')); asked = []; w.connect_requested.connect(asked.append); w.show()
    w.refresh_usb_state(); app.processEvents(); assert asked == []            # not in File Transfer: nothing starts
    mode[0] = 'transfer'; w.refresh_usb_state(); app.processEvents(); assert asked == ['usb']
    w.refresh_usb_state(); app.processEvents(); assert asked == ['usb']       # once, not on every check (so Stop reading stays stopped)
    mode[0] = 'other'; w.refresh_usb_state(); mode[0] = 'transfer'; w.refresh_usb_state(); app.processEvents(); assert asked == ['usb', 'usb']
    w.close()


def test_a_remembered_size_of_nothing_is_read_again(tmp_path, monkeypatch):
    """Sizes read while the scanner was not answering came out as 0 files and were remembered: real projects showed "0 B" (user 2026-12-10)."""
    from app2.transfer import projects as P
    project = tmp_path / 'Projects' / 'Project09092026024916'; (project / 'data' / 's1').mkdir(parents=True); (project / 'data' / 's1' / 'a.ply').write_bytes(b'12345')
    saved = {}; monkeypatch.setattr(P, '_load_cache', lambda: {project.name: dict(stamp=P._stamp(project), models=0, full=0, files=0)}); monkeypatch.setattr(P, '_save_cache', saved.update)
    got = []; P.project_sizes(str(tmp_path), notify=lambda kind, **e: got.append(e))
    assert got[-1]['files'] == 1 and got[-1]['full'] == 5 and not got[-1].get('cached') and saved[project.name]['files'] == 1
    assert got[-1]['state'] == 'seen'            # a bad read is not a change on the scanner
