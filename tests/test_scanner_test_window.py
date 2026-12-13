# SPDX-License-Identifier: AGPL-3.0-or-later
"""Help > Test a scanner: frame views, verdicts and the window, without a scanner."""
import os, tempfile
from pathlib import Path
os.environ.setdefault('POINTYOINK_CONFIG', str(Path(tempfile.mkdtemp()) / 'config.json'))
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
import numpy as np, cv2
from app2 import scanner_check as sc

import pytest


@pytest.fixture(autouse=True)
def no_real_devices(monkeypatch, tmp_path):
    """Never find or open the scanners plugged into this PC: tests that need one fake it."""
    real_usb, real_nodes, real_report = sc.usb_devices, sc.video_nodes, sc.report
    monkeypatch.setattr(sc, 'usb_devices', lambda root='/sys/bus/usb/devices': [] if root == '/sys/bus/usb/devices' else real_usb(root))
    monkeypatch.setattr(sc, 'video_nodes', lambda uid, root='/sys/class/video4linux': [] if root == '/sys/class/video4linux' else real_nodes(uid, root))
    monkeypatch.setattr(sc, 'device_inputs', lambda *a, **k: [])
    monkeypatch.setenv('POINTYOINK_CONFIG', str(tmp_path / 'cfg' / 'config.json'))   # each test its own draft of answers
    monkeypatch.setattr(sc, 'report', lambda grab_on=False, save=None, show_serials=False, usb_root=None, video_glob=None, cli=True, meaning=True:
                        real_report(False, None, show_serials, str(tmp_path), str(tmp_path / 'video*'), cli, meaning))


DEV = dict(id='3-2', vendor='2207', product='9999',      # a scanner PointYoink does not know (110c is the RANGE, now supported)
           name='REVO_PRODUCT', maker='Rockchip', serial='X' * 17, classes=['0e', '03'], speed='480')


def test_unknown_scanner_with_empty_depth_asks_for_a_windows_capture():
    f = np.zeros((800, 640), np.uint16); f[400:] = np.random.default_rng(0).integers(0, 65535, (400, 640))   # top half empty, IR bytes below
    img, notes = sc.frame_view(f, 'Y16', 640, 800)
    assert img is not None and 'first plane empty' in notes['kind'] and notes['filled_pct'] == 0
    level, text = sc.assess(DEV, [notes], [])
    assert level == 'capture' and 'Windows' in text and len(text) < 220


def test_depth_that_fills_on_its_own_is_promising_and_a_miraco_is_supported():
    f = np.zeros((1200, 800), np.uint16); f[:600, 100:700] = 4000
    img, notes = sc.frame_view(f, 'Y16', 800, 1200)
    assert notes['filled_pct'] > 50 and notes['low'] == 4000
    assert sc.assess(DEV, [notes], [])[0] == 'promising'
    assert sc.assess(dict(DEV, product='0005'), [notes], [])[0] == 'supported'


def test_jpeg_and_yuyv_streams_show_pictures():
    ok, jpg = cv2.imencode('.jpg', np.full((48, 64, 3), 120, np.uint8))
    img, notes = sc.frame_view(jpg.reshape(1, -1), 'MJPG', 64, 48); assert img.shape == (48, 64, 3) and 'color' in notes['kind']
    img, notes = sc.frame_view(np.full((48, 64 * 2), 128, np.uint8), 'YUYV', 64, 48); assert img.shape == (48, 64, 3)
    assert sc.assess(DEV, [notes], [])[0] == 'capture'                 # pictures but no depth


def test_file_transfer_only_and_nothing():
    assert sc.assess(DEV, [], ['Projects', 'DCIM'])[0] == 'files'
    assert sc.assess(DEV, [], [])[0] == 'nothing'


def test_video_nodes_belong_to_their_usb_device(tmp_path):
    for n, dev in (('video0', '3-2/3-2:1.0'), ('video2', '3-2/3-2:1.2'), ('video4', '1-1/1-1:1.0')):
        d = tmp_path / 'devices' / dev / 'video4linux' / n; d.mkdir(parents=True); (d / 'name').write_text('cam ' + n)
        (tmp_path / 'class').mkdir(exist_ok=True); os.symlink(d, tmp_path / 'class' / n)
        (d / 'device').symlink_to(d.parent.parent)
    assert [x['dev'] for x in sc.video_nodes('3-2', str(tmp_path / 'class'))] == ['/dev/video0', '/dev/video2']


def test_window_opens_without_a_scanner(monkeypatch):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(sc, 'usb_devices', lambda root='/sys/bus/usb/devices': [])
    from app2.qt.scanner_test import ScannerTest
    w = ScannerTest(); assert w.list.count() == 0 and w.pages.currentWidget() is w.empty
    monkeypatch.setattr(sc, 'usb_devices', lambda root='/sys/bus/usb/devices': [DEV])
    monkeypatch.setattr(sc, 'video_nodes', lambda uid, root='': [])
    w._last_scan = 0; w._rescan(); assert w.list.count() == 1 and 'XXXXXXXXXXXXXXXXX' not in w.facts.text()
    assert 'Verdict' in w.report_text(); w.close()


def test_camera_names_hide_the_serial_and_raw_bytes_view():
    assert sc.hide_ids('REVO_PRODUCT: DepthCamA22B10702') == 'REVO_PRODUCT: DepthCam*****0702'
    img, notes = sc.frame_view(np.zeros((400, 1280), np.uint8), 'YUYV', 640, 400, as_bytes=True)
    assert img.shape == (400, 1280, 3) and notes['kind'].startswith('raw bytes')


def test_owner_answers_go_into_the_report(monkeypatch):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(sc, 'usb_devices', lambda root='/sys/bus/usb/devices': [])
    from app2.qt.scanner_test import ScannerTest
    w = ScannerTest()
    w.answers = dict(model='RANGE 2', cameras={'IR (depth) cameras': 2, 'Color cameras': 1}, modes=['Near / small part', 'Dark object'])
    text = w.report_text()
    assert 'Scanner model: RANGE 2' in text and 'IR (depth) cameras: 2' in text and 'Dark object' in text
    w.close()


def test_pictures_packed_into_16_bit_are_not_called_depth():
    rng = np.random.default_rng(1)
    f = rng.integers(0, 256, (800, 1280), dtype=np.uint8).view('<u2')          # two 8-bit IR pictures read as 16-bit values
    img, notes = sc.frame_view(f, 'Y16', 640, 800)
    assert 'not depth' in notes['kind']
    assert sc.assess(DEV, [notes], [])[0] == 'capture'


def test_button_watch_reads_input_and_hid_messages(tmp_path):
    import struct
    a = tmp_path / 'event'; h = tmp_path / 'hid'
    os.mkfifo(a); os.mkfifo(h)
    ra = os.open(a, os.O_RDONLY | os.O_NONBLOCK); wa = os.open(a, os.O_WRONLY); rh = os.open(h, os.O_RDONLY | os.O_NONBLOCK); wh = os.open(h, os.O_WRONLY)
    os.close(ra); os.close(rh)
    w = sc.ButtonWatch([dict(dev=str(a), kind='input'), dict(dev=str(h), kind='hid'), dict(dev=str(tmp_path / 'gone'), kind='hid')])
    os.write(wa, struct.pack('<qqHHi', 0, 0, 1, 212, 1)); os.write(wh, bytes([1, 2, 3]))
    got = w.poll(); assert 'key 212 pressed' in got and any(g.startswith('HID message 01 02 03') for g in got)
    assert w.blocked and 'gone' in w.blocked[0]
    w.close(); os.close(wa); os.close(wh)


def test_guided_walks_the_pages_and_keeps_answers(monkeypatch):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(sc, 'usb_devices', lambda root='/sys/bus/usb/devices': [DEV])
    monkeypatch.setattr(sc, 'video_nodes', lambda uid, root='': [])
    from app2.qt.scanner_test import ScannerTest
    w = ScannerTest(); g = w.guided
    assert w.modes.currentWidget() is g and g.pages()[0] == 'plug'
    g._tick(); assert not g.next.isEnabled()                                # found, but how it is connected not said yet
    g.mode_grp.buttons()[0].click(); g._tick(); assert g.next.isEnabled()
    g.go(1); assert g.pages()[g.i] == 'button'                              # no picture types: straight to the button page
    g.go(g.pages().index('done')); assert 'save the report' in g.text.text().lower()
    w.show_mode(w.manual); assert w.modes.currentWidget() is w.manual
    w.close()


def test_hand_test_steps_through_three_distances():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from app2.qt.scanner_test import ScannerTest, DISTANCES
    w = ScannerTest(); q = w.q; q.bind('cam1')
    q._hand(None); assert 'Hand test 1 of 3' in q.hand_q.text()
    q._hand('Clear'); q._hand('Faint or blurry'); assert 'Hand test 3 of 3' in q.hand_q.text()
    q._hand('Not at all'); assert 'done' in q.hand_q.text() and list(w.labels['cam1']['dist']) == list(DISTANCES)
    q._hand(None); assert w.labels['cam1']['dist'] == {}
    w.close()


def test_one_question_panel_keeps_answers_per_picture():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from app2.qt.scanner_test import ScannerTest, shape
    w = ScannerTest(); q = w.q
    q.bind('a'); q.what.setCurrentIndex(4); q.copies.setCurrentIndex(4); q.one.setChecked(True); q.tall.setChecked(True)
    q.bind('b'); assert q.what.currentIndex() == 0                       # another picture starts empty
    q.bind('a'); assert q.copies.currentIndex() == 4 and q.one.isChecked()
    img = shape(np.zeros((400, 1280, 3), np.uint8), w.labels['a'])        # one copy of a 2x2 grid, 2x taller
    assert img.shape[:2] == (400, 640)
    w.close()


def test_usb_parts_of_one_scanner_are_grouped():
    from app2.qt.scanner_test import ScannerTest
    a = dict(DEV, id='1-1', vendor='bcdc', product='000a', name='ICT CameraA', serial='200901010001')
    b = dict(DEV, id='1-2', vendor='bcdc', product='000b', name='ICT CameraB', serial='200901010001')
    c = dict(DEV, id='2-1', vendor='046d', product='0825', name='Webcam', serial='')
    g = ScannerTest.group([a, b, c])
    assert len(g) == 2 and g[0]['ids'] == ['1-1', '1-2'] and g[0]['parts'] == 2 and 'ICT CameraB' in g[0]['name']


def test_vendor_specific_scanners_are_listed_but_not_lights_or_hubs(tmp_path):
    for name, vendor, cls, product in (("1-1", "aaaa", "ff", "Scan3D"), ("1-2", "0b05", "ff", "AURA LED Controller"), ("1-3", "1d6b", "09", "Hub"),
                                       ("1-4", "8087", "e0", "Bluetooth")):
        d = tmp_path / name; d.mkdir(); (d / "idVendor").write_text(vendor); (d / "idProduct").write_text("0001"); (d / "product").write_text(product)
        i = d / (name + ":1.0"); i.mkdir(); (i / "bInterfaceClass").write_text(cls)
    devs = sc.usb_devices(str(tmp_path))
    assert [d["id"] for d in devs] == ["1-1"]
    level, text = sc.assess(dict(devs[0], serial=""), [], [])
    assert level == "capture" and "own USB language" in text


def test_report_is_saved_with_a_json_copy(tmp_path, monkeypatch):
    import json
    from PySide6.QtWidgets import QApplication, QFileDialog
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(sc, 'usb_devices', lambda root='/sys/bus/usb/devices': [DEV])
    monkeypatch.setattr(sc, 'video_nodes', lambda uid, root='': [])
    from app2.qt.scanner_test import ScannerTest
    w = ScannerTest(); w.labels['k'] = dict(what='Normal color', pattern='Yes, dots'); w.agreed = True
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *a, **k: (str(tmp_path / 'r.txt'), ''))
    w._save()
    data = json.loads((tmp_path / 'r.json').read_text())
    assert data['answers_per_picture']['k']['pattern'] == 'Yes, dots' and 'XXXXXXXX' not in json.dumps(data)
    w.close()


def test_saving_asks_for_consent_first(monkeypatch):
    from PySide6.QtWidgets import QApplication, QFileDialog
    app = QApplication.instance() or QApplication([])
    from app2.qt.scanner_test import ScannerTest
    w = ScannerTest(); asked = []
    monkeypatch.setattr(w, '_consent', lambda: asked.append(1) or False)
    monkeypatch.setattr(QFileDialog, 'getSaveFileName', lambda *a, **k: (_ for _ in ()).throw(AssertionError('no save without consent')))
    w._save(); assert asked == [1] and not getattr(w, 'saved', False)
    w.close()


def test_guided_flow_asks_one_question_at_a_time_and_branches():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from app2.qt.scanner_test import ScannerTest, NR
    w = ScannerTest(); g = w.guided; f = g.flow
    moved = []; g.next_picture = lambda: moved.append(1)
    f.bind('cam'); assert f.steps()[f.i] == 'seen' and f.count.text() == 'Question 1'
    f.answer('seen', "It's all black"); assert f.steps()[f.i] == 'raw_offer'
    f.answer('raw_offer', 'No, skip it'); assert f.steps()[f.i] == 'notes' and 'copies' not in f.steps()     # nothing to see: straight to notes
    f.back(); f.back(); f.answer('seen', 'Yes, I see something'); assert f.steps()[f.i] == 'moved'
    f.answer('moved', 'Yes, I see my hand move'); assert f.step == 'copies'                # copies first: the rest is about one picture
    f.answer('copies', '2 side by side'); assert w.labels['cam']['one_copy'] is True and f.step == 'what'
    f.answer('what', 'Strange colors (for example green and pink)'); f.answer('raw_offer', 'Yes, show me')
    assert w.labels['cam']['one_copy'] is True                          # raw keeps the one copy
    f.answer('what_raw', 'Yes, clearly'); assert f.step == 'copies_same'
    f.answer('copies_same', 'No, it looks cut off or mixed up'); assert w.labels['cam']['one_copy'] is False and f.step == 'copies_raw'
    f.answer('copies_raw', '4 (2 × 2 grid)'); assert w.labels['cam']['one_copy'] is True and w.labels['cam']['copies'] == '4 (2 × 2 grid)'
    f.answer('what_now', 'Black and white / grayscale (often infrared)'); assert f.step == 'turn'
    f.bind('cam'); assert f.steps()[f.i] == 'turn'                       # carries on where it was left
    f.answer('turn', NR); f.answer('turn', NR); f._done_clicked(); assert f.step == 'shape'
    f.answer('shape', 'Make it taller'); assert w.labels['cam']['fix_tall'] and f.step == 'shape'
    f.undo_fix(); assert not w.labels['cam'].get('fix_tall')
    f._done_clicked(); f._done_clicked()
    assert w.labels['cam']['turn'] == 180 and f.step == 'pattern' and w.labels['cam']['looks'] == 'turned upside down'
    f.i = len(f.steps()) - 1; f.show_step(); f._done_clicked(); assert moved == [1]
    w.close()


def test_guided_button_and_about_pages_ask_one_at_a_time():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from app2.qt.scanner_test import ScannerTest
    w = ScannerTest(); g = w.guided; pg = g.pager
    pages = g.pages(); g.go(pages.index('button'))
    assert pg.isVisibleTo(g) and not g.next.isVisibleTo(g) and 'button' in pg.q.text()
    pg.dlg.answers.update(has_button='No'); pg.move(1)                      # no button: its job is skipped
    assert g.pages()[g.i] == 'about' and pg.live()[pg.i][0] == 'firmware'
    pg.back(); assert g.pages()[g.i] == 'button' and pg.live()[pg.i][0] == 'has_button'   # back lands on the last question
    g.go(g.pages().index('about')); pg.i = [q[0] for q in pg.live()].index('port'); pg.show_q()
    pg.dlg.answers['port'] = 'USB 2 (black)'; pg.move(1); assert pg.live()[pg.i][0] == 'power'
    pg.i = [q[0] for q in pg.live()].index('cameras'); pg.show_q()
    from PySide6.QtWidgets import QPushButton
    [b for b in pg.body.findChildren(QPushButton) if b.text() == '2'][0].click(); pg.keep_and_next()
    assert w.answers['cameras'] == {'IR (depth) cameras': 2}
    w.close()


def test_guided_physical_tests_check_themselves():
    from types import SimpleNamespace
    import numpy as np
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from app2.qt.scanner_test import ScannerTest
    w = ScannerTest(); f = w.guided.flow
    f.bind("cam"); w.labels["cam"]["live"] = False; f.answer("seen", "Yes, I see something"); assert f.step == "moved"
    assert not any(b.isEnabled() for b in f.btns.values())                   # locked until something moves
    p = SimpleNamespace(_small=np.full((48, 64), 120, np.float32), motion=3.0)
    f.t_step -= 1; f.tick(p); assert all(b.isEnabled() for b in f.btns.values()) and 'Movement seen' in f.help.text()
    f.answer('moved', 'Yes, I see my hand move'); f.answer('copies', '1 (one picture)'); f.answer('what', 'Normal color')
    f._done_clicked(); f._done_clicked(); f._done_clicked(); f.answer('pattern', 'No pattern'); assert f.step == 'hand:0'                  # no cover-a-window test any more


def test_connection_is_worked_out_from_usb():
    from app2.qt.scanner_test import guess_mode, MODES
    assert guess_mode(dict(vendor="2207", product="0005", classes="0e"), 4, []) == MODES[1][1]     # MIRACO PC mode
    assert guess_mode(dict(vendor="2207", product="110c", classes="0e"), 6, []) == MODES[0][1]     # RANGE
    assert guess_mode(dict(vendor="2207", product="0006", classes="06"), 0, []) == MODES[2][1]     # file transfer
    assert guess_mode(dict(vendor="1234", product="0001", classes="ff"), 0, []) is None


def test_hand_question_unlocked_when_it_already_moved():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from app2.qt.scanner_test import ScannerTest
    w = ScannerTest(); f = w.guided.flow
    f.bind('cam2'); w.labels['cam2']['live'] = True; f.answer('seen', 'Yes, I see something')
    assert f.step == 'moved' and all(b.isEnabled() for b in f.btns.values())


def test_picture_fixes_do_not_pile_up():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from app2.qt.scanner_test import ScannerTest, NR
    w = ScannerTest(); f = w.guided.flow; f.bind('cam3'); lab = w.labels['cam3']; lab['live'] = True
    f.answer('seen', 'Yes, I see something'); f.answer('moved', 'Yes, I see my hand move'); f.answer('copies', '1 (one picture)'); f.answer('what', 'Normal color'); f._done_clicked(); assert f.step == 'shape'
    for _ in range(3): f.answer('shape', 'Make it taller')
    assert lab['fix_tall'] and not lab.get('fix_wide') and not f.btns['Make it taller'].isEnabled()
    f.answer('shape', 'Make it wider'); assert not lab['fix_tall'] and not lab.get('fix_wide')      # they cancel
    back_to = lambda s: [f.back() for _ in range(9) if f.step != s]
    back_to('turn'); assert f.step == 'turn'
    for _ in range(5): f.answer('turn', NR)
    assert lab['turn'] == 90 and 'turned right' in f.og.itemAt(1).widget().findChildren(type(f.q))[0].text()
    f.undo_fix(); assert lab['turn'] == 0


def test_changed_answers_clear_what_no_longer_fits():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from app2.qt.scanner_test import ScannerTest, NR
    w = ScannerTest(); f = w.guided.flow; raw = []; f.host.set_raw = raw.append
    def back_to(s):
        while f.step != s: f.back()
    f.bind('a'); w.labels['a']['live'] = True
    for s, v in [('seen', 'Yes, I see something'), ('moved', 'Yes, I see my hand move'), ('copies', '2 side by side'), ('what', 'Normal color')]: f.answer(s, v)
    f.answer('turn', NR); back_to('copies'); f.answer('copies', '4 (2 × 2 grid)'); f.answer('what', 'Normal color')
    assert not w.labels['a'].get('turn') and f.step == 'turn'                # a new copy: its look is checked again
    f.bind('b'); w.labels['b']['live'] = True; f.answer('seen', "It's all black"); f.answer('raw_offer', 'Yes, show me')
    back_to('seen'); f.answer('seen', 'Yes, I see something'); f.answer('moved', 'Yes, I see my hand move'); f.answer('copies', '1 (one picture)'); f.answer('what', 'Normal color')
    assert not w.labels['b'].get('raw') and raw[-1] is False                  # raw view is switched back off


def test_raw_keeps_the_one_copy_when_it_still_fits():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from app2.qt.scanner_test import ScannerTest
    w = ScannerTest(); f = w.guided.flow; f.bind('r'); lab = w.labels['r']; lab['live'] = True
    for s, v in [('seen', 'Yes, I see something'), ('moved', 'Yes, I see my hand move'), ('copies', '4 (2 × 2 grid)'),
                 ('what', 'Strange colors (for example green and pink)'), ('raw_offer', 'Yes, show me'), ('what_raw', 'Yes, clearly')]: f.answer(s, v)
    assert lab['one_copy'] and f.step == 'copies_same'
    f.answer('copies_same', 'Yes, one clear picture'); assert f.step == 'what_now' and 'copies_raw' not in f.steps() and lab['one_copy']


def test_small_picture_in_a_big_frame_is_unpacked():
    import numpy as np
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from app2.qt.scanner_test import ScannerTest, UNPACK, shape
    real = np.random.randint(0, 255, (400, 640, 3), np.uint8)
    frame = np.zeros((800, 1280, 3), np.uint8); frame.reshape(-1)[: real.size] = real.reshape(-1)      # what the 1280x800 mode sends
    from types import SimpleNamespace
    w = ScannerTest(); f = w.guided.flow; f.bind('u'); lab = w.labels['u']; lab['live'] = True
    w.guided.p = SimpleNamespace(dev='/dev/video0', fourcc='YUYV', size='1280x800', key='u', img=None, as_bytes=False)                # its other picture type is 640x400
    w.guided.items = [('Camera 1', 'a', ('/dev/video0', 'YUYV', '640x400')), ('Camera 1', 'b', ('/dev/video0', 'YUYV', '1280x800'))]
    f.answer('seen', 'Yes, I see something'); f.answer('moved', 'Yes, I see my hand move'); f.answer('copies', UNPACK)
    assert lab['unpack'] and f.step == 'copies' and not lab.get('copies')          # count again on the real picture
    assert np.array_equal(shape(frame, lab), real)


def test_lens_check_finds_the_copy_that_changes(monkeypatch):
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from app2.qt import scanner_test as st
    key = '/dev/video9 YUYV 800x600'
    dlg = type('D', (), {})(); dlg.labels = {key: dict(st.new_label(), auto='found', copies=st.COPIES[2], what=st.WHAT[1])}
    assert st.LensCheck.fits(dlg.labels[key]) == 2
    done = []; lc = st.LensCheck(dlg, on_done=done.append)
    rng = np.random.default_rng(1); calm = rng.integers(60, 200, (600, 800)).astype(np.uint8)
    clock = [100.0]; monkeypatch.setattr(st.time, 'time', lambda: clock[0])
    lc.attach(type('P', (), {'img': None})(), key, 2)
    def feed(img, n, dt=0.3):
        for _ in range(n): lc.p.img = img; clock[0] += dt; lc.tick()
    feed(calm, 9)
    assert lc.state == 'sweep'
    left_dark = calm.copy(); left_dark[:, :400] = 5; right_dark = calm.copy(); right_dark[:, 400:] = 5
    half = calm.copy(); half[:, :400] = half[:, :400] * 0.5                         # a lens half covered: not sure yet, nothing counts
    shade = calm.copy(); shade[:, :400] = shade[:, :400] * 0.3; shade[:, 400:] = shade[:, 400:] * 0.3     # a finger near the light: both views dim, nothing counts
    laser = calm.copy(); laser[:, :400] = laser[:, :400] * 0.04; laser[:, 400:] = laser[:, 400:] * 0.2    # the light covered: every view goes dark, one more than the other (as on the MIRACO)
    feed(left_dark, 5); feed(calm, 3); feed(half, 5); feed(calm, 3); feed(shade, 5); feed(calm, 3); feed(laser, 5); feed(calm, 3); feed(right_dark, 5)
    assert lc.found == ['left copy', 'every copy', 'right copy'] and done == [False, False, True] and lc.state == 'done'      # both found: it ends by itself
    assert dlg.lens['order'] == lc.found and 'right copy' in lc.report()[2] and max(dlg.lens['lowest']) < 0.45
    # the MIRACO's 800x600 view: 4 copies, but each lens feeds a whole row. One lens covered = two copies gone = one camera
    dlg.labels[key]['copies'] = st.COPIES[4]; del dlg.lens; done.clear(); lc.attach(type('P', (), {'img': None})(), key, 4); lc.set_tall(True)
    top = calm.copy(); top[:300] = 3; bottom = calm.copy(); bottom[300:] = 3
    feed(calm, 9); feed(top, 5); feed(calm, 3); feed(bottom, 5)
    assert lc.found == ['top-left copy + top-right copy', 'bottom-left copy + bottom-right copy'] and lc.state == 'done' and lc.number()['bottom-right copy'] == 2
    assert dlg.lens['along'] == 'top to bottom' and 'top to bottom' in lc.report()[1]


def test_all_at_once_list_still_answers_after_an_untick(monkeypatch):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from app2.qt import scanner_test as st
    class P:                                                                 # a camera stream that needs no camera
        def __init__(s, dev, fourcc, size):
            s.dev, s.fourcc, s.size = dev, fourcc, size; s.img = None; s.fps = 9.0; s.frames = 30; s.error = None; s.quit = False; s.as_bytes = False
            s.notes = dict(kind='gray picture'); s.sizes = {}; s.motion = 0.0
        def start(s): pass
        def join(s, t=None): pass
    monkeypatch.setattr(st, 'Preview', P)
    monkeypatch.setattr(sc, 'usb_devices', lambda root='/sys/bus/usb/devices': [DEV])
    monkeypatch.setattr(sc, 'video_nodes', lambda uid, root='': [dict(dev='/dev/videoX', name='cam')])
    monkeypatch.setattr(sc, 'node_formats', lambda dev: [('Y16', '800x600'), ('YUYV', '800x600')])
    w = st.ScannerTest(); w.show_mode(w.manual); top = w.tree.topLevelItem(0); a, b = top.child(0), top.child(1)
    assert w.q_pages.currentIndex() == 0 and w.vb_head.text() == 'Next step'
    a.setCheckState(0, Qt.Checked); assert len(w.previews) == 1 and w.q_pages.currentIndex() == 1 and 'Camera 1' in w.q_head.text()
    w._tick(); a.setCheckState(0, Qt.Unchecked); assert not w.previews and '→' in a.text(0) and w.q_pages.currentIndex() == 0
    b.setCheckState(0, Qt.Checked); assert len(w.previews) == 1               # the list was left deaf after an untick
    a.setCheckState(0, Qt.Checked); assert list(w.previews) == [w._key(a)] and b.checkState(0) == Qt.Unchecked     # one view per camera
    w._tick(); w._step_state(); assert w.n_tried.text() == '2 of 2 tried' and w.vb_head.text() != 'Next step'
    w.close()


def test_answers_survive_the_scanner_dropping_off_a_replug_and_a_closed_window(monkeypatch, tmp_path):
    """A scanner that drops off USB mid-test (forum report, Dec 2026) lost everything typed. Now nothing is lost."""
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from app2.qt.scanner_test import ScannerTest
    node = {'dev': '/dev/video0'}
    monkeypatch.setattr(sc, 'usb_devices', lambda root='/sys/bus/usb/devices': [DEV])
    monkeypatch.setattr(sc, 'video_nodes', lambda uid, root='': [dict(dev=node['dev'], name='cam')])
    monkeypatch.setattr(sc, 'node_formats', lambda dev: [('Y16', '640x400')])
    w = ScannerTest(); key = '/dev/video0 Y16 640x400'
    w.labels.setdefault(key, {})['notes'] = 'stripes on the left'
    g = w.guided; g.go(g.pages().index('about')); app.processEvents()
    box = g.pager.bv.itemAt(0).widget(); box.setText('Revo 9000') if hasattr(box, 'setText') else box.setPlainText('Revo 9000')
    assert 'Revo 9000' in w.answers.values()                                       # kept while typing, before Next
    monkeypatch.setattr(sc, 'usb_devices', lambda root='/sys/bus/usb/devices': [])
    for _ in range(5): w._rescan()
    assert w.pick is None
    node['dev'] = '/dev/video2'; monkeypatch.setattr(sc, 'usb_devices', lambda root='/sys/bus/usb/devices': [dict(DEV, id='1-4')])   # another port
    w._rescan()
    assert w.labels.get('/dev/video2 Y16 640x400', {}).get('notes') == 'stripes on the left' and 'Revo 9000' in w.answers.values()
    w.close()
    w2 = ScannerTest()                                                             # the window closed: its answers come back
    assert 'Revo 9000' in w2.answers.values() and 'answers from last time' in w2.stat.text()
    w2._write(str(tmp_path / 'report.txt')); assert not w2.draft_path().exists()   # saved: the draft is gone
    w2.close()
