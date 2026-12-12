"""Calibrating motion: after step 1 the view reads 0 standing, and a refused capture's words go away (user, 2026-12-04)."""
import os, time, math
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen"); os.environ.setdefault("POINTYOINK_NO_DEVICE", "1")
from PySide6.QtWidgets import QApplication
from app2.qt import telemetry_panel as TP
from app2.scan.telemetry import Sample


class Fake:
    def __init__(self): self.q = (0., math.sin(.4), 0., math.cos(.4)); self.jitter = 0.
    def s(self, k=0):
        a = .4 + self.jitter * k
        return Sample((0., math.sin(a), 0., math.cos(a)), (0., 0., 0.), (0., 9.8, 0.), (0., 0., 0.), time.monotonic())
    def snapshot(self, now=None): return ('Receiving', self.s(), 10, 0.)
    def recent(self, seconds=1.): return [self.s(k) for k in range(5)]
    def close(self): pass
    def disconnect(self): pass


def test_standing_reads_zero_after_step_one_and_errors_fade(monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(TP, 'configured_zero', lambda: None); monkeypatch.setattr(TP, 'configured_axes', lambda: None)
    p = TP.TelemetryPanel(client=Fake()); p.timer.stop(); p.refresh()
    assert p.view.angles is None and p.view.empty_text == 'not calibrated'     # nothing captured: no made-up tilt
    p.capture_flat_pose(); assert p.step == 2
    assert max(abs(v) for v in p.view.angles) < 1               # standing is level right after step 1
    p.forget_level(); p.client.jitter = .05; p.capture_flat_pose()      # it is moving: not refused, the capture waits
    assert p.step == 0 and p.set_level.text() == 'Hold still...' and 'captures by itself' in p.zero_note.text()
    p.client.jitter = 0.; p.refresh()                                   # steady now: it takes itself, no second click
    assert p.step == 2 and p.set_level.text() == 'Capture standing'
    p.client.jitter = .05; p.capture_down_pose(); assert p._pending[0] == 'down'
    p._pending = ('down', time.monotonic() - 1); p.refresh()            # never steady: gives up and says so in amber
    assert 'kept moving' in p.zero_note.text() and 'f2b43a' in p.zero_note.styleSheet() and p._pending is None
    p._error_at -= TP.ERROR_S + 1; p.refresh()
    assert 'kept moving' not in p.zero_note.text() and p.zero_note.styleSheet() == ''
    p.forget_level(); assert p.view.angles is None and p.view.empty_text == 'not calibrated'     # Clear calibration
    p.shutdown()


def test_start_calibration_walks_both_poses_without_more_clicks(monkeypatch):
    # "the calibration needs better ui and steps" (user, 2026-12-04): one Start, then each pose is taken by itself
    app = QApplication.instance() or QApplication([])
    saved = {}
    monkeypatch.setattr(TP, 'configured_zero', lambda: None); monkeypatch.setattr(TP, 'configured_axes', lambda: None)
    monkeypatch.setattr(TP, 'save_zero', lambda z: saved.__setitem__('zero', z)); monkeypatch.setattr(TP, 'save_axes', lambda a: saved.__setitem__('axes', a))
    c = Fake(); accel = [(0., 9.8, 0.)]
    c.s = lambda k=0: Sample((0., math.sin(.4), 0., math.cos(.4)), (0., 0., 0.), accel[0], (0., 0., 0.), time.monotonic())
    p = TP.TelemetryPanel(client=c); p.timer.stop(); p.refresh()
    assert p.guide_button.text() == 'Start calibration' and not p.set_level.isVisibleTo(p)
    p.guide_button.click(); assert p.auto and p.guide_button.text() == 'Cancel' and 'Step 1 of 2' in p.zero_note.text()
    assert p.badges[0].waiting and not p.badges[1].waiting and p.row_hints[0][0].text().startswith('Waiting for the scanner to be still')
    p.refresh(); assert p.step == 0                               # the first moment after the click is not captured
    p._auto_from -= 2; p.refresh(); assert p.step == 2 and 'Step 2 of 2' in p.zero_note.text()
    p.refresh(); assert p.auto and p.axes is None and not p._error      # still standing: it waits, no complaint
    accel[0] = (0., 0., 9.8); p.refresh()                         # laid on its front face
    assert not p.auto and p.axes is not None and saved.get('axes') is not None and p.guide_button.text() == 'Calibrate again'
    assert not any(b.waiting for b in p.badges) and p.row_hints[0][0].text() == p.row_hints[0][1]
    p.guide_button.click(); p.guide_button.click(); assert not p.auto and p.axes is not None      # Cancel keeps the old calibration
    p.shutdown()


def test_clear_calibration_moves_nothing(monkeypatch):
    # "when you press clear calibration the window shrinks and things move" (user, 2026-12-04)
    app = QApplication.instance() or QApplication([])
    axes = dict(up=(0., 1., 0.), forward=(0., 0., 1.), right=(1., 0., 0.))
    monkeypatch.setattr(TP, 'configured_zero', lambda: (0., 0., 0., 1.)); monkeypatch.setattr(TP, 'configured_axes', lambda: axes)
    monkeypatch.setattr(TP, 'save_zero', lambda z: None); monkeypatch.setattr(TP, 'save_axes', lambda a: None)
    p = TP.TelemetryPanel(client=Fake()); p.timer.stop(); p.resize(752, 900); p.show(); p.refresh(); app.processEvents()
    before = (p.calib_box.geometry(), p.clear_level.mapTo(p, p.clear_level.rect().topLeft()), p.sizeHint())
    p.forget_level(); app.processEvents()
    assert (p.calib_box.geometry(), p.clear_level.mapTo(p, p.clear_level.rect().topLeft()), p.sizeHint()) == before
    p.shutdown()


def test_roll_is_steady_when_the_scanner_lies_on_its_face():
    from app2.scan.telemetry import body_angles
    axes = dict(up=(0., 1., 0.), forward=(0., 0., 1.), right=(1., 0., 0.)); q = (0., 0., 0., 1.)
    rolls = [body_angles(axes, (n, -n * .7, -9.8), q, None)[2] for n in (.05, -.05, .02, -.08)]      # face down, with sensor noise
    assert rolls == [0., 0., 0., 0.]
    assert abs(body_angles(axes, (-1.7, 9.6, 0.), q, None)[2] - 10) < 1                             # standing, leaned 10 degrees: still read


def test_between_the_poses_tilt_comes_from_gravity_not_the_drifting_turn(monkeypatch):
    # standing still after step 1, the view showed 6 degrees of roll: the sensor's turn count had drifted (user, 2026-12-04)
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(TP, 'configured_zero', lambda: None); monkeypatch.setattr(TP, 'configured_axes', lambda: None)
    c = Fake(); turn = [.4]
    c.s = lambda k=0: Sample((math.sin(turn[0]) * .2, math.sin(turn[0]), 0., math.cos(turn[0])), (0., 0., 0.), (0., 1., 0.), (0., 0., 0.), time.monotonic())
    p = TP.TelemetryPanel(client=c); p.timer.stop(); p.capture_flat_pose(); assert p.step == 2
    turn[0] = .46; p.refresh()                       # the turn count wanders by several degrees, gravity has not changed
    assert abs(p.view.angles[1]) < .5 and abs(p.view.angles[2]) < .5
    p.shutdown()


def test_heading_holds_when_the_camera_points_straight_down(monkeypatch):
    app = QApplication.instance() or QApplication([])
    axes = dict(up=(0., 1., 0.), forward=(0., 0., 1.), right=(1., 0., 0.))
    monkeypatch.setattr(TP, 'configured_zero', lambda: (0., 0., 0., 1.)); monkeypatch.setattr(TP, 'configured_axes', lambda: axes)
    c = Fake(); pose = [((0., 0., 0., 1.), (0., 1., 0.))]
    c.s = lambda k=0: Sample(pose[0][0], (0., 0., 0.), pose[0][1], (0., 0., 0.), time.monotonic())
    p = TP.TelemetryPanel(client=c); p.timer.stop(); p.refresh(); level = p.view.angles[0]
    pose[0] = ((math.sin(math.pi / 4), 0., 0., math.cos(math.pi / 4)), (0., -.1, -.99)); p.refresh()      # laid on its front face
    assert p.view.angles[1] < -75 and p.view.angles[0] == level and p.view.angles[2] == 0.
    p.view.resize(600, 150); p.view.grab(); p.shutdown()


def test_heading_does_not_move_when_only_the_camera_tilts():
    from app2.scan.telemetry import body_angles, quaternion_multiply
    axes = dict(up=(0., 1., 0.), forward=(0., 0., 1.), right=(-1., 0., 0.))      # right = forward x up, as axes_from makes it
    def about(axis, deg): h = math.radians(deg) / 2; return tuple(a * math.sin(h) for a in axis) + (math.cos(h),)
    turn = about(axes['up'], 30)
    assert abs(body_angles(axes, (0., 1., 0.), turn, None)[0] - 30) < .01                  # a plain turn reads as before
    for tilt in (20, 60, 88):                                                              # then tilt the camera down: same heading
        q = quaternion_multiply(turn, about(axes['right'], tilt))
        assert abs(body_angles(axes, (0., 1., 0.), q, None)[0] - 30) < .01


def test_record_motion_saves_a_file_to_send(monkeypatch, tmp_path):
    # "a record log thing so somebody can record their motion ... so it can be submitted too" (user, 2026-12-04)
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(TP, 'configured_zero', lambda: None); monkeypatch.setattr(TP, 'configured_axes', lambda: None)
    p = TP.TelemetryPanel(client=Fake()); p.timer.stop(); p.record_dir = str(tmp_path)
    p.record_button.click(); assert p.record_button.text() == 'Stop recording' and 'Recording' in p.record_note.text()
    time.sleep(.02); p.refresh(); p.record_button.click()
    assert p.record_path and p.record_path.startswith(str(tmp_path)) and 'Saved' in p.record_note.text() and not p.show_record.isHidden()
    lines = open(p.record_path).read().splitlines()
    assert lines[3].startswith('seconds,qx') and len(lines) > 4 and len(lines[4].split(',')) == 17
    assert '192.168' not in open(p.record_path).read()
    p.save_record_as(str(tmp_path / 'copy.csv')); assert (tmp_path / 'copy.csv').read_text() == open(p.record_path).read()
    monkeypatch.setenv('POINTYOINK_NO_DEVICE', '1'); assert 'PointYoink' + os.sep + 'Motion recordings' not in TP.record_folder()      # tests stay out of the user's folders
    p.shutdown()


def test_heading_and_roll_are_faint_while_the_camera_points_down_or_up():
    app = QApplication.instance() or QApplication([])
    # real MIRACO, 2026-12-07: pointing down, heading swung to -130 and roll flipped between 0 and 180 across the graph
    from PySide6.QtGui import QImage
    from app2.qt import telemetry_panel as TP
    v = TP.MotionView(); v.resize(500, 160)
    v.set_angles((10., 0., 5.), now=1.); v.set_angles((-130., -85., 180.), now=2.); v.set_angles((12., 0., 4.), now=3.)
    rows = list(v.trace)       # kept, and marked: that stretch is drawn faint ("ghost them ... but still show it")
    assert rows[0][1:] == (10., 0., 5., False) and rows[1][1:] == (-130., -85., 180., True) and rows[2][1:] == (12., 0., 4., False)
    img = QImage(500, 160, QImage.Format.Format_ARGB32); v.render(img)          # draws with the gaps, and the steep ball, without an error
    v.set_angles((-130., -85., 180.), now=4.); v.render(img)


def test_raw_numbers_are_rounded_and_the_recording_line_keeps_its_place():
    # a scanner lying still showed its noise as racing digits; the recording line appeared and pushed the page (2026-12-07)
    from app2.qt import telemetry_panel as TP
    app = QApplication.instance() or QApplication([])
    assert TP.RAW_PLACES == (1, 0, 2, 2)
    assert ['%+.*f' % (p, round(v, p) + 0.) for p, v in zip(TP.RAW_PLACES, (-0.0468, -353.4, -0.0101, 0.998))] == ['+0.0', '-353', '-0.01', '+1.00']
    panel = TP.TelemetryPanel(); panel.show(); app.processEvents(); tall = panel.sizeHint().height(); line = panel.record_note.height()
    assert panel.record_note.isVisible() and not panel.record_note.wordWrap()
    panel.record_note.setText('Recording, 118 s left: 65 readings. Show the problem, then press Stop recording.'); app.processEvents()
    assert panel.sizeHint().height() == tall and panel.record_note.height() == line
    panel.close()


def test_full_digits_shows_the_numbers_as_sent_without_changing_the_page_size():
    from app2.qt import telemetry_panel as TP
    from app2.scan.telemetry import Sample
    import time
    app = QApplication.instance() or QApplication([])
    class Client:
        turn = None
        def snapshot(self, now=None): return ('Receiving', Sample((0., 0., 0., 1.), (-0.010123, 0.004777, -0.010456), (0.00134, 0.99812, 0.0208), (-353.21, -550.4, -228.9), time.monotonic()), 5, 0.)
        def recent(self, seconds=1.): return []
        def close(self): pass
        disconnect = close
    panel = TP.TelemetryPanel(client=Client()); panel.show(); panel.refresh(); app.processEvents(); tall = panel.sizeHint().height()
    gyro = list(panel.fields.values())[2]; assert gyro[0].text() == '-0.01'
    panel.full_digits.setChecked(True); panel.refresh(); app.processEvents()
    assert gyro[0].text() == '-0.010123' and panel.sizeHint().height() == tall
    panel.close()
