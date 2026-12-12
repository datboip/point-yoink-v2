# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Motion tab of the scanner panel: the optional WiFi motion stream, and the address it connects to."""
import math
import os
import time
import webbrowser
from collections import deque
from PySide6.QtCore import QPointF, QRectF, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import QColor, QDesktopServices, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QFrame, QWidget, QLabel, QLineEdit, QPushButton, QVBoxLayout, QHBoxLayout, QGridLayout
from app2.scan.telemetry import (TelemetryClient, axes_from, body_angles, standing_axes, configured_axes, configured_ip, configured_zero, mean_pose,
                                 save_axes, save_zero)

ACTIVE = ('Connecting', 'Waiting for data', 'Receiving', 'Stale')
STILL_DEG = 2.5          # how far the pose may wander in the second a capture reads (1.5 refused a scanner held by hand, 2026-12-04)
AUTO_S = 90              # Start calibration waits this long for each pose before it stops by itself
WAIT_S = 10              # a capture waits this long for the scanner to hold still before it gives up
RECORD_S = 120           # Record motion stops by itself after this long
ERROR_S = 8.             # a refused capture's words go away by themselves: they stayed up after the scanner was put down again


TRACE_SECONDS = 10.
RAW_PLACES = (1, 0, 2, 2)    # decimals for the raw rows: angles in degrees, compass, gyro in rad/s, accel in g
STEEP_DEG = 60.          # past this the camera points at the floor or the ceiling: roll has no meaning there (real MIRACO,
                         # 2026-12-07: pointing down, roll flipped between 0 and 180 all over the graph). It is drawn faint
                         # for that stretch, not left out: with a gap the graph was "just a pitch that dont show much".
                         # Heading stays solid: it is counted from the gyro (TurnCounter) and holds at any tilt.
GHOST_ALPHA = 70         # of 255
TRACE_COLORS = (('Heading', '#f2b43a'), ('Pitch', '#4a9dff'), ('Roll', '#3fd16f'))


class PoseDrawing(QWidget):
    """A small side-on picture of one calibration pose: the scanner, its camera face, the floor and an arrow for where the camera looks."""
    def __init__(self, down, parent=None):
        super().__init__(parent); self.down = down; self.setFixedSize(74, 62)      # drawn at 0.8: two 78 px pictures made the Motion tab too tall for a 1080 screen once the raw numbers showed

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); p.scale(.8, .8)
        w, h = 92, 78; floor = h - 8
        p.setPen(QPen(QColor('#5a636e'), 2)); p.drawLine(6, floor, w - 6, floor)
        p.save()
        if self.down: p.translate(w / 2 - 8, floor - 13); p.rotate(90)                       # camera face turned to the floor
        else: p.translate(w / 2 - 8, floor - 28)
        body = QRectF(-11, -28, 22, 56)
        p.setPen(QPen(QColor('#9aa5b1'), 2)); p.setBrush(QColor('#2a3038')); p.drawRoundedRect(body, 5, 5)
        p.setPen(Qt.PenStyle.NoPen); p.setBrush(QColor('#f2b43a')); p.drawRoundedRect(QRectF(7, -22, 6, 26), 2, 2)   # the camera face
        p.restore()
        p.setPen(QPen(QColor('#4a9dff'), 2)); p.setBrush(QColor('#4a9dff'))
        if self.down: x, y0, y1 = w - 16, 18, floor - 6; p.drawLine(QPointF(x, y0), QPointF(x, y1)); tip = [QPointF(x, y1 + 2), QPointF(x - 4, y1 - 5), QPointF(x + 4, y1 - 5)]
        else: y, x0, x1 = floor - 44, w / 2 + 6, w - 8; p.drawLine(QPointF(x0, y), QPointF(x1, y)); tip = [QPointF(x1 + 2, y), QPointF(x1 - 5, y - 4), QPointF(x1 - 5, y + 4)]
        p.drawPolygon(tip); p.end()


def record_folder():
    """Where Record motion saves: a folder the user can find, beside their scans (it was the hidden cache folder: "we need
    a good way to save it", 2026-12-04). Test and no-device runs never write into the user's own folders."""
    if os.environ.get('POINTYOINK_NO_DEVICE') == '1':
        from app2.diagnostics.log import log_dir
        return os.path.join(log_dir(), 'motion')
    return os.path.join(os.path.expanduser('~'), 'PointYoink', 'Motion recordings')


class StepBadge(QLabel):
    """The round number beside a calibration step. While that step waits for a steady scanner, an arc runs around it,
    so it is plain the app is waiting and not stuck (user, 2026-12-04: "we need more like, animation saying its waiting")."""
    def __init__(self, text, parent=None):
        super().__init__(text, parent); self.setFixedSize(28, 28); self.setAlignment(Qt.AlignmentFlag.AlignCenter); self.waiting = False
        self.spin = QTimer(self); self.spin.setInterval(40); self.spin.timeout.connect(self.update)

    def set_waiting(self, on):
        if on == self.waiting: return
        self.waiting = on; self.spin.start() if on else self.spin.stop(); self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        if not self.waiting: return
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pen = QPen(QColor('#f2b43a'), 3); pen.setCapStyle(Qt.PenCapStyle.RoundCap); p.setPen(pen)
        p.drawArc(QRectF(1.5, 1.5, self.width() - 3, self.height() - 3), int(-(time.monotonic() * 300) % 360 * 16), 100 * 16); p.end()


class MotionView(QWidget):
    """How the scanner is turned: an artificial horizon (pitch and roll, with the heading as a notch on its rim) and
    the last few seconds of the three angles beside it. Relative angles only, like the numbers under it."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(128); self.setAccessibleName('Scanner motion view')
        self.angles = None; self.trace = deque(); self.empty_text = 'no data'

    def set_angles(self, angles, now=None):
        now = time.monotonic() if now is None else now
        self.angles = None if angles is None else tuple(angles)
        if angles is not None:
            heading, pitch, roll = angles
            self.trace.append((now, heading, pitch, roll, abs(pitch) > STEEP_DEG))
        while self.trace and self.trace[0][0] < now - TRACE_SECONDS: self.trace.popleft()
        self.update()

    def paintEvent(self, event):
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); p.fillRect(self.rect(), QColor('#161a1f'))
        side = min(self.height() - 16, 140); ball = QRectF(10, (self.height() - side) / 2, side, side)
        self._horizon(p, ball)
        self._trace(p, QRectF(ball.right() + 14, ball.top(), max(10, self.width() - ball.right() - 24), side))

    def _horizon(self, p, box):
        c = box.center(); r = box.width() / 2
        clip = QPainterPath(); clip.addEllipse(box)
        if self.angles is None:
            p.setPen(QPen(QColor('#3b424b'), 2)); p.drawEllipse(box); p.setPen(QColor('#6b7480')); p.drawText(box, Qt.AlignmentFlag.AlignCenter, self.empty_text); return
        heading, pitch, roll = self.angles; steep = abs(pitch) > STEEP_DEG
        if steep: roll = 0.
        p.save(); p.setClipPath(clip); p.translate(c); p.rotate(-roll)
        shift = max(-r, min(r, pitch / 45. * r))             # 45 degrees of pitch moves the horizon to the rim
        p.fillRect(QRectF(-2 * r, -2 * r + shift, 4 * r, 2 * r), QColor('#2c5d8f'))        # sky
        p.fillRect(QRectF(-2 * r, shift, 4 * r, 2 * r), QColor('#6b4a2b'))                 # ground
        p.setPen(QPen(QColor('#e6edf6'), 2)); p.drawLine(QPointF(-2 * r, shift), QPointF(2 * r, shift))
        p.restore()
        p.setPen(QPen(QColor('#e6edf6'), 2)); p.drawLine(QPointF(c.x() - r * .45, c.y()), QPointF(c.x() - r * .15, c.y()))   # the scanner, fixed in the middle
        p.drawLine(QPointF(c.x() + r * .15, c.y()), QPointF(c.x() + r * .45, c.y())); p.drawEllipse(c, 3, 3)
        p.setPen(QPen(QColor('#3b424b'), 2)); p.drawEllipse(box)
        p.save(); p.translate(c); p.rotate(heading); p.setPen(QPen(QColor('#f2b43a'), 3))     # heading: a notch that turns around the rim
        p.drawLine(QPointF(0, -r), QPointF(0, -r + 10)); p.restore()
        if abs(pitch) > 60:      # all ground or all sky says nothing by itself (user, 2026-12-04: laid flat, the ball was one brown disc)
            p.setPen(QColor('#e6edf6')); p.drawText(QRectF(box.left(), c.y() + 8, box.width(), 34), Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, 'camera points\n' + ('down' if pitch < 0 else 'up'))

    def _trace(self, p, box):
        p.setPen(QPen(QColor('#2a3038'), 1)); p.drawRect(box); p.drawLine(QPointF(box.left(), box.center().y()), QPointF(box.right(), box.center().y()))
        p.setPen(QColor('#6b7480')); p.drawText(QPointF(box.left() + 4, box.top() + 12), '+180'); p.drawText(QPointF(box.left() + 4, box.bottom() - 4), '-180')
        if len(self.trace) < 2: return
        now = self.trace[-1][0]
        half = box.height() / 2 - 3                             # 3 px of air: a line at +180 or -180 was cut in half by the frame ("the peaks were being cut off")
        for k, (name, color) in enumerate(TRACE_COLORS):
            paths = {False: QPainterPath(), True: QPainterPath()}; last = None; was = None      # True: the faint stretch (heading and roll while steep)
            for row in self.trace:
                faint = bool(row[4]) and k == 2
                x = box.right() - (now - row[0]) / TRACE_SECONDS * box.width(); y = box.center().y() - row[1 + k] / 180. * half
                if last is None or abs(row[1 + k] - last[2]) > 180: paths[faint].moveTo(x, y)         # a turn through 180 is not a line across the graph
                else:
                    if faint != was: paths[faint].moveTo(last[0], last[1])                # the faint stretch starts where the solid one ends
                    paths[faint].lineTo(x, y)
                last = (x, y, row[1 + k]); was = faint
            solid = QColor(color); ghost = QColor(color); ghost.setAlpha(GHOST_ALPHA)
            p.setPen(QPen(ghost, 2)); p.drawPath(paths[True]); p.setPen(QPen(solid, 2)); p.drawPath(paths[False])


class TelemetryPanel(QWidget):
    dismissed = Signal()

    def __init__(self, parent=None, client=None):
        super().__init__(parent)
        self.client = client or TelemetryClient()
        self.manual_off = False              # the user pressed Disconnect: the app stops connecting by itself
        self.searching = False               # the app is looking for the scanner on the network
        self.zero = configured_zero()        # the pose that counts as level (heading, pitch and roll are 0 there)
        self._turn_zero = None; self._flat_turn = None      # the turn count (TurnCounter) that reads as heading 0, and the count when the standing pose was captured
        self.axes = configured_axes()        # the scanner's own up, forward and right in the sensor's axes, from Calibrate
        self.step = 0; self._flat = None; self._error = ''; self._error_seen = ''; self._error_at = 0.; self._heading = None; self.auto = False; self._auto_from = 0.; self._busy = False; self._pending = None     # a capture waiting for a steady reading: (which, give up at)     # Calibrate: 0 idle, 1 waiting for the flat pose, 2 waiting for the pointed-down pose
        self.setObjectName('TelemetryPanel')
        layout = QVBoxLayout(self); layout.setContentsMargins(14,14,14,14); layout.setSpacing(8)
        title = QLabel('<b>Scanner motion over Wi-Fi</b> (optional)'); title.setTextFormat(Qt.TextFormat.RichText); layout.addWidget(title)
        # Compact since 2026-12-09 ("redo this ui so it dont have scroll ... an ip address wont be longer than
        # xxx.xxx.xxx.xxx so it dont need entire screen"): one line of intro, Step 1 in one row, the two poses side by
        # side, tighter rows. The how-to for Step 1 is the tooltip; the notice below says it when it matters.
        intro = QLabel('Shows how the MIRACO is tilted while you scan. Scanning and building work without it.'); intro.setWordWrap(True); intro.setStyleSheet('color:#9aa5b1;'); layout.addWidget(intro)
        how = 'It connects by itself when the scanner is on the same Wi-Fi as this PC. If it cannot find the scanner, type the address shown in the scanner\'s Wi-Fi settings.'
        row = QHBoxLayout(); row.setSpacing(8)
        step1 = QLabel('<b>Step 1: Connect</b>'); step1.setTextFormat(Qt.TextFormat.RichText); step1.setToolTip(how); row.addWidget(step1)
        self.address = QLineEdit(configured_ip()); self.address.setPlaceholderText('IP address'); self.address.setAccessibleName('Scanner IP address'); self.address.setToolTip(how)
        self.address.setFixedWidth(self.address.fontMetrics().horizontalAdvance('255.255.255.255') + 28)
        self.connect_button = QPushButton('Connect'); self.connect_button.setFixedWidth(110)
        row.addWidget(self.address); row.addWidget(self.connect_button); row.addStretch(1)
        self.age = QLabel('No readings yet'); self.age.setStyleSheet('color:#9aa5b1;'); row.addWidget(self.age, 0, Qt.AlignmentFlag.AlignRight); layout.addLayout(row)
        self.status = QLabel('Disconnected'); layout.addWidget(self.status)      # its own line: some states are a full sentence, and in the row above they pushed the window wider
        self.notice = QLabel(''); self.notice.setWordWrap(True); self.notice.setStyleSheet('color:#f2b43a;')
        self.notice.setMinimumHeight(2 * self.notice.fontMetrics().lineSpacing()); self.notice.hide(); layout.addWidget(self.notice)
        self.view = MotionView(); layout.addWidget(self.view)      # the full width: the long trace is the point (the numbers sat beside it for a day and squeezed it, user 2026-12-09)
        legend = QLabel('  '.join('<span style="color:%s">&#9632;</span> %s' % (color, name) for name, color in TRACE_COLORS) + '  (last 10 s)')
        legend.setTextFormat(Qt.TextFormat.RichText); layout.addWidget(legend)
        # Calibration: two steps, each with its own words and button
        box = QFrame(); box.setObjectName('CalibrationBox'); box.setStyleSheet('#CalibrationBox {border:1px solid #3b424b;border-radius:8px;}')
        bv = QVBoxLayout(box); bv.setContentsMargins(14,10,14,10); bv.setSpacing(8)
        self.calib_box = box
        heading = QLabel('<b>Step 2: Calibrate the angles</b><br>Press Start, then do the two poses. Each one is captured by itself as soon as the scanner is still.')
        heading.setTextFormat(Qt.TextFormat.RichText); heading.setWordWrap(True); bv.addWidget(heading)
        self.badges = []; self.step_buttons = []; self.row_hints = []; poses = QHBoxLayout(); poses.setSpacing(18)
        for number, title, hint, caption in ((1, 'Stand it up on its base', 'Like it sits on a desk, camera facing forward. Let go of it.', 'Capture standing'),
                                             (2, 'Lay it on its front face', 'Camera side down on the table, or held pointing at the floor.', 'Capture face down')):
            row = QHBoxLayout(); row.setSpacing(10)
            drawing = PoseDrawing(number == 2)
            badge = StepBadge(str(number)); row.addWidget(badge, 0, Qt.AlignmentFlag.AlignTop)
            words = QVBoxLayout(); words.setSpacing(2)
            words.addWidget(QLabel('<b>%s</b>' % title)); small = QLabel(hint); small.setWordWrap(True); small.setStyleSheet('color:#9aa5b1;'); small.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft); small.setFixedHeight(2 * small.fontMetrics().lineSpacing() + 2); words.addWidget(small); self.row_hints.append((small, hint))
            row.addLayout(words, 1); row.addWidget(drawing, 0, Qt.AlignmentFlag.AlignVCenter)
            button = QPushButton(caption); button.setMinimumWidth(170); row.addWidget(button, 0, Qt.AlignmentFlag.AlignVCenter)
            button.hide()            # one Start button walks through both poses now; these stay for the keyboard-free tests and as the capture actions (user, 2026-12-04: "needs better ui and steps")
            poses.addLayout(row, 1); self.badges.append(badge); self.step_buttons.append(button)
        bv.addLayout(poses)
        self.set_level, self.capture_down = self.step_buttons
        self.zero_note = QLabel(''); self.zero_note.setWordWrap(True); self.zero_note.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
        self.zero_note.setFixedHeight(2 * self.zero_note.fontMetrics().lineSpacing() + 2); bv.addWidget(self.zero_note)      # always two lines tall: a one-line note made the box shrink and everything under it jump (user, 2026-12-04)
        from app2.qt.widgets import button as app_button
        foot = QHBoxLayout(); self.guide_button = app_button('Start calibration', kind='primary'); self.guide_button.setMinimumWidth(170); self.guide_button.clicked.connect(self.start_guided); foot.addWidget(self.guide_button)
        self.clear_level = QPushButton('Clear calibration'); foot.addWidget(self.clear_level); self.zero_heading = QPushButton('Reset heading to 0'); self.zero_heading.setToolTip('Call the way the scanner points right now "0". Heading is counted from there, not from north. Pitch and roll are not changed.'); foot.addWidget(self.zero_heading); foot.addStretch(1); bv.addLayout(foot)
        for b in (self.guide_button, self.clear_level, self.zero_heading): b.setMinimumHeight(34)
        layout.addWidget(box)
        grid = QGridLayout(); grid.setHorizontalSpacing(10); grid.setVerticalSpacing(6); self.fields = {}
        for r, label in enumerate(('Heading / Pitch / Roll', 'Compass X / Y / Z', 'Gyro X / Y / Z', 'Accel X / Y / Z')):
            caption = QLabel(label); grid.addWidget(caption,r,0)
            cells = []
            for c in range(3):
                field = QLabel('--'); field.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
                field.setFixedWidth(field.fontMetrics().horizontalAdvance('+0.00159794') + 14); grid.addWidget(field,r,c+1); cells.append(field)      # as wide as Full digits gets: nothing moves when the digits change
            self.fields[label] = cells
        grid.setColumnStretch(0, 1)
        tools = QHBoxLayout(); tools.setSpacing(8)
        self.raw_toggle = QPushButton('Show the raw numbers'); self.raw_toggle.setCheckable(True); tools.addWidget(self.raw_toggle)
        # Record motion: a file of every reading, to look at later or send in when the angles look wrong (user, 2026-12-04)
        self.record_button = QPushButton('Record motion'); self.record_button.setCheckable(True); self.record_button.setToolTip('Saves every motion reading to a file until you press Stop (2 minutes at most). Nothing is sent.'); tools.addWidget(self.record_button)
        self.show_record = QPushButton('Show the file'); self.show_record.hide(); tools.addWidget(self.show_record)
        self.copy_record = QPushButton('Save a copy as...'); self.copy_record.hide(); tools.addWidget(self.copy_record)
        self.send_record = QPushButton('Open the upload page'); self.send_record.setToolTip('Opens pointyoink.com/send.html in your browser. Nothing is sent from here: choose the saved file there.'); self.send_record.hide(); tools.addWidget(self.send_record)
        tools.addStretch(1)
        # at the right end, out of the way: the numbers as the scanner sends them, every reading (user, 2026-12-07: "a button
        # that shows raw still ... what the device says vs our rounded ... just in case")
        self.full_digits = QPushButton('Full digits'); self.full_digits.setCheckable(True); tools.addWidget(self.full_digits)
        self.full_digits.setToolTip('Shows the numbers below as the scanner sends them, at every reading. They flicker: that is the sensor\'s own noise.')
        layout.addLayout(tools)
        # One line that is always there, empty until a recording: it used to appear, wrap onto a second line and push the
        # numbers down, so the window grew again ("it grows again and breaks everything ... account for it all", 2026-12-07).
        self.record_note = QLabel(''); self.record_note.setStyleSheet('color:#9aa5b1;'); self.record_note.setWordWrap(False)
        self.record_note.setFixedHeight(self.record_note.fontMetrics().lineSpacing() + 4); self.record_note.setMinimumWidth(0)
        self.record_note.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed); layout.addWidget(self.record_note)
        self._rec = None; self._rec_from = 0.; self._rec_last = 0.; self.record_dir = None; self.record_path = None
        self.record_button.toggled.connect(self.record); self.copy_record.clicked.connect(self.save_record_as)
        self.show_record.clicked.connect(lambda: self.record_path and QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.dirname(self.record_path))))
        self.send_record.clicked.connect(lambda: webbrowser.open('https://pointyoink.com/send.html'))
        # The raw numbers are always shown: opening and closing them made the window grow, jump and once hang, and left a
        # blank band when closed (user, 2026-12-07: "just show the raw numbers no reason to hide it"). The button stays as an
        # unseen object so nothing that names it breaks.
        self.raw = QWidget(); self.raw.setLayout(grid); grid.setContentsMargins(0,0,0,0); grid.setVerticalSpacing(3); layout.addWidget(self.raw)
        self.raw_toggle.setChecked(True); self.raw_toggle.hide()
        self.raw_toggle.toggled.connect(lambda on: (self.raw.setVisible(on), self.raw_toggle.setText('Hide the raw numbers' if on else 'Show the raw numbers')))
        layout.addStretch(1)
        self.set_level.clicked.connect(self.capture_flat_pose); self.capture_down.clicked.connect(self.capture_down_pose); self.clear_level.clicked.connect(self.forget_level); self.zero_heading.clicked.connect(self.set_heading_here)
        self.connect_button.clicked.connect(self.toggle_connection)
        self.address.returnPressed.connect(self.toggle_connection)
        self.timer = QTimer(self); self.timer.setInterval(100); self.timer.timeout.connect(self.refresh); self.timer.start()

    def _read_still(self, wait=None):
        """The average pose and acceleration over the last second, or None when it is not usable. A scanner that is
        still moving is not refused any more: the capture named by `wait` waits and takes itself as soon as the
        reading is steady (user, 2026-12-04: "i had to click it a bunch")."""
        self._error = ''
        state = self.client.snapshot()[0]; samples = self.client.recent(1.) if state == 'Receiving' else []
        if len(samples) < 3: self._pending = None; self._error = 'No motion data yet. Connect first, then hold the scanner as the step says.'; self.refresh(); return None
        pose, acceleration, spread = mean_pose(samples)
        if spread > STILL_DEG:
            if wait and self._pending is None: self._pending = (wait, time.monotonic() + WAIT_S)
            elif not wait: self._error = 'It moved while I was reading it. Hold the scanner still and press the button again.'
            self.refresh(); return None
        self._pending = None
        return pose, acceleration

    def record(self, on):
        """Start or stop Record motion. Stopping writes the file and says where it is."""
        if on:
            self._rec = []; self._rec_from = time.monotonic(); self._rec_last = 0.; self.record_path = None
            self.record_button.setText('Stop recording'); self.show_record.hide(); self.copy_record.hide(); self.send_record.hide(); self.refresh(); return
        rows, self._rec = self._rec or [], None; self.record_button.setText('Record motion')
        if not rows: self.record_note.setText('Nothing was recorded: no motion readings came in. Connect first.'); return
        try: self.record_path = self._write_record(rows)
        except OSError as error: self.record_note.setText('The recording was not saved: %s' % error); return
        self.record_note.setText('Saved %.0f seconds, %s readings, in %s' % (rows[-1][0], format(len(rows), ','), self.record_path.replace(os.path.expanduser('~'), '~', 1)))
        self.show_record.show(); self.copy_record.show(); self.send_record.show()

    def save_record_as(self, target=None):
        """A copy of the last recording wherever the user wants it (a USB stick, the desktop)."""
        if not self.record_path: return
        if not target:
            from PySide6.QtWidgets import QFileDialog
            target = QFileDialog.getSaveFileName(self, 'Save a copy of the motion recording', os.path.join(os.path.expanduser('~'), os.path.basename(self.record_path)), 'CSV files (*.csv)')[0]
        if not target: return
        import shutil
        try: shutil.copyfile(self.record_path, target); self.record_note.setText('Copy saved: %s' % target.replace(os.path.expanduser('~'), '~', 1))
        except OSError as error: self.record_note.setText('The copy was not saved: %s' % error)

    def _record_tick(self):
        new = [s for s in self.client.recent(1.5) if s.received > self._rec_last]
        for s in new:
            angles = (body_angles(self.axes, s.acceleration, s.quaternion, self.zero, self._turn(s)) if self.axes is not None else None) or ('', '', '')
            self._rec.append((s.received - self._rec_from, *s.quaternion, *s.gyro, *s.acceleration, *s.position, *angles))
        if new: self._rec_last = new[-1].received
        left = RECORD_S - (time.monotonic() - self._rec_from)
        if left <= 0: self.record_button.setChecked(False); return
        self.record_note.setText('Recording, %d s left: %s readings. Show the problem, then press Stop recording.' % (left, format(len(self._rec), ',')))

    def _write_record(self, rows):
        """A plain CSV: what the scanner sent and the angles shown for it. No address, name or path goes in."""
        from app2.version import APP_TITLE
        folder = self.record_dir or record_folder(); os.makedirs(folder, exist_ok=True)
        path = os.path.join(folder, time.strftime('motion-%Y%m%d-%H%M%S.csv'))
        with open(path, 'w') as f:
            f.write('# %s motion recording\n# calibration axes: %r\n# level pose: %r\n' % (APP_TITLE, self.axes, self.zero))
            f.write('seconds,qx,qy,qz,qw,gyro_x,gyro_y,gyro_z,accel_x,accel_y,accel_z,compass_x,compass_y,compass_z,heading,pitch,roll\n')
            for row in rows: f.write(','.join('' if v == '' else '%.6g' % v for v in row) + '\n')
        return path

    def start_guided(self):
        """Start (or cancel) the walk through both poses: stand it up, then lay it face down. Each is captured by itself
        when the reading is steady, so there is nothing to press with the scanner in your hands."""
        self._error = ''
        if self.auto: self.auto = False; self._pending = None; self._flat = None; self.step = 0; self.refresh(); return
        if self.client.snapshot()[0] != 'Receiving': self._error = 'No motion data yet. Connect first.'; self.refresh(); return
        self.auto = True; self._flat = None; self.step = 0; self._auto_from = time.monotonic(); self._pending = ('flat', self._auto_from + AUTO_S); self.refresh()

    def _waiting(self):
        """Called from refresh while a capture waits for a steady reading: take it, or give up after WAIT_S."""
        kind, until = self._pending
        if time.monotonic() > until:
            self._pending = None; self._error = ('Calibration stopped: no steady pose in %d seconds. Press Start calibration to try again.' % AUTO_S) if self.auto else 'It kept moving for %d seconds. Rest the scanner on the table and press the button again.' % WAIT_S
            if self.auto: self.auto = False; self._flat = None; self.step = 0
            return
        if self.auto and kind == 'flat' and time.monotonic() - self._auto_from < 1.5: return      # the hand is still on the mouse
        {'flat': self.capture_flat_pose, 'down': self.capture_down_pose, 'heading': self.set_heading_here}[kind]()

    def capture_flat_pose(self):
        """Step 1: flat on its base. This is level, and which way is up."""
        got = self._read_still('flat')
        if got is None: return
        self._flat = got; self.step = 2
        counter = getattr(self.client, 'turn', None); self._flat_turn = getattr(counter, 'total', None); self._turn_zero = self._flat_turn if self._flat_turn is not None else self._turn_zero
        if self.auto: self._pending = ('down', time.monotonic() + AUTO_S)
        self.refresh()

    def capture_down_pose(self):
        """Step 2: pointed straight down. This is which way is forward."""
        if self._flat is None: return
        until = self._pending[1] if self._pending else 0.
        got = self._read_still('down')
        if got is None: return
        axes = axes_from(self._flat[1], got[1])
        if axes is None and self.auto: self._pending = ('down', until); return      # still standing, or on its way down: keep waiting
        if axes is None:
            self._error = 'That does not look like pointing straight down from flat. Point the camera at the floor, hold still, and press the button again.'; self.refresh(); return
        self.zero = self._flat[0]; self.axes = axes; save_zero(self.zero); save_axes(axes); self.step = 0; self._flat = None; self.auto = False
        if self._flat_turn is not None: self._turn_zero = self._flat_turn          # heading 0 is the way it stood in step 1
        self.view.trace.clear(); self.refresh()

    def calibrate(self):
        """The next step in order (flat first, then pointed down)."""
        self.capture_down_pose() if self.step == 2 else self.capture_flat_pose()

    def set_heading_here(self):
        """Heading 0 is the way the scanner points right now. Pitch and roll come from gravity, so they stay as they are."""
        got = self._read_still('heading')
        if got is None: return
        self.zero = got[0]; save_zero(self.zero); self._turn_zero = None; self.view.trace.clear(); self.refresh()      # the next reading's count is the new 0

    def forget_level(self):
        self._turn_zero = None; self._flat_turn = None
        self._error = ''; self._pending = None; self.auto = False; self.zero = None; self.axes = None; self.step = 0; self._flat = None; save_zero(None); save_axes(None); self.view.trace.clear(); self.refresh()

    def set_notice(self, text):
        self.notice.setText(text); self.notice.setVisible(bool(text))

    def connect_to(self, address):
        """Connect to this address (found or typed). Raises ValueError for a bad one."""
        self.client.connect(address); self.address.setText(address.strip()); self.manual_off = False
        self.refresh()

    def toggle_connection(self):
        state = self.client.snapshot()[0]
        if state in ACTIVE:
            self.manual_off = True
            self.client.disconnect()
        else:
            try:
                self.connect_to(self.address.text())
            except ValueError:
                self.status.setText('Enter a valid IP address')
                return
            from app2.scan.scanner_ip import remember
            remember(self.address.text()); self.set_notice('')
        self.refresh()

    def _turn(self, sample):
        """Degrees turned about straight up since heading was last 0, from the client's turn count; None when the client has none."""
        counter = getattr(self.client, 'turn', None)
        if counter is None or sample is None or not hasattr(counter, 'at'): return None
        total = counter.at(sample.received)
        if self._turn_zero is None: self._turn_zero = total
        return total - self._turn_zero

    def refresh(self):
        state, sample, count, age = self.client.snapshot()
        if self._rec is not None: self._record_tick()
        if self._pending and not self._busy:
            self._busy = True
            try: self._waiting()
            finally: self._busy = False
        if self._error and self._error != self._error_seen: self._error_seen = self._error; self._error_at = time.monotonic()
        if self._error and time.monotonic() - self._error_at > ERROR_S: self._error = ''
        if not self._error: self._error_seen = ''
        active = state in ACTIVE
        from app2.scan import usb_mode; usb_mode.wifi_alive = state == 'Receiving'
        self.connect_button.setText('Disconnect' if active else 'Connect')
        self.address.setEnabled(not active)
        words = {'Receiving': '\u2713 Connected. Now do step 2.' if self.axes is None else '\u2713 Connected and calibrated.',
                 'Connecting': 'Connecting...', 'Waiting for data': 'Connected, waiting for the scanner to send...',
                 'Stale': 'Connected, but nothing new from the scanner for a while.'}
        self.status.setText('Looking for the scanner on Wi-Fi...' if self.searching and not active else words.get(state, 'Not connected.'))
        if state == 'Receiving' and self.notice.isVisible(): self.set_notice('')
        self.calib_box.setEnabled(state == 'Receiving' or self.step != 0)          # nothing to calibrate until it sends angles
        angles = (body_angles(self.axes, sample.acceleration, sample.quaternion, self.zero, self._turn(sample)) if self.axes is not None and sample else
                  sample.angles_from(self._flat[0] if self.step == 2 and self._flat else self.zero) if sample else None)   # after step 1, standing reads 0 right away (it showed the raw angles until step 2: "it says it's off", 2026-12-04)
        if self.axes is None and self.step == 2 and self._flat and sample:      # between the poses: tilt from gravity, not from the drifting turn count
            between = standing_axes(self._flat[1]); angles = body_angles(between, sample.acceleration, sample.quaternion, self._flat[0], self._turn(sample)) if between else angles
        if self.axes is None and self.zero is None and not (self.step == 2 and self._flat): angles = None      # cleared: nothing to measure from, so no angles (it showed the raw sensor turn, which looked like a tilt: "clear isn't resetting roll and pitch", 2026-12-04)
        self.view.empty_text = 'not calibrated' if state == 'Receiving' and angles is None else 'no data'
        if angles is None: self.view.trace.clear()
        self.view.set_angles(angles if state == 'Receiving' else None)
        self.clear_level.setEnabled(self.zero is not None or self.step != 0 or self._pending is not None)
        self.guide_button.setText('Cancel' if self.auto else 'Calibrate again' if self.axes is not None else 'Start calibration'); self.guide_button.setEnabled(state == 'Receiving' or self.auto)
        self.zero_heading.setEnabled(self.axes is not None and self.step == 0 and state == 'Receiving')
        done = self.axes is not None and self.step == 0 and not self.auto
        waiting = self._pending[0] if self._pending else None
        self.set_level.setText('Hold still...' if waiting == 'flat' else 'Capture standing again' if done else 'Capture standing')
        self.capture_down.setText('Hold still...' if waiting == 'down' else 'Capture face down')
        self.zero_heading.setText('Hold still...' if waiting == 'heading' else 'Reset heading to 0')
        self.set_level.setEnabled(waiting in (None, 'flat'))
        self.capture_down.setEnabled(self.step == 2 and waiting in (None, 'down'))
        for k, badge in enumerate(self.badges):
            finished = done or (k == 0 and self.step == 2); current = (k == 0 and self.step == 0 and not done) or (k == 1 and self.step == 2)
            waits = self.auto and current and not self._error
            badge.set_waiting(waits); small, words = self.row_hints[k]
            small.setText('Waiting for the scanner to be still' + '.' * (1 + int(time.monotonic() * 2) % 3) if waits else words)
            small.setStyleSheet('color:#f2b43a;' if waits else 'color:#9aa5b1;')
            badge.setText('\u2713' if finished else str(k + 1))
            badge.setStyleSheet('background:%s;color:%s;border-radius:14px;font-weight:bold;' % (('#3fd16f', '#10151a') if finished else ('#4a9dff', '#10151a') if current else ('#2a3038', '#9aa5b1')))
        if self.step == 2: note = 'Step 1 done. Now step 2: lay the scanner on its front face, camera side down, then press Capture face down.'
        elif done: note = 'Calibrated. Standing on its base reads 0. Pitch is tilting up or down, roll is tilting sideways, heading is turning left or right.'
        elif self.zero is not None: note = 'Calibrated the old way. Do both steps again for correct pitch and roll.'
        elif state != 'Receiving': note = 'Connect first (step 1). Then Start calibration turns on.'
        else: note = 'Not calibrated yet. Press Start calibration and follow the two steps.'
        if self.auto and not self._error:
            note = ('Step 1 of 2: stand the scanner on its base and let go. It is captured by itself when it is still.' if self.step != 2 else
                    'Step 1 done. Step 2 of 2: now lay it on its front face, camera side down. It is captured by itself.')
        elif waiting and not self._error: note = 'Hold it still. It captures by itself as soon as the reading is steady (%d s left).' % max(0, math.ceil(self._pending[1] - time.monotonic()))
        self.zero_note.setText(self._error or note); self.zero_note.setStyleSheet('color:#f2b43a;' if self._error else '')
        rows = (angles, sample.position, sample.gyro, sample.acceleration) if sample else (None,)*4
        # Rounded to what the sensor can tell, and written a few times a second: with three figures at every reading a
        # scanner lying still showed its own noise as racing digits (user, 2026-12-07: "sitting still on the desk but going
        # a bit crazy"; measured wobble 0.2 degrees, 0.004 rad/s, 0.004 g, 0.6 on the compass).
        full = self.full_digits.isChecked(); tick = int(time.monotonic() * 4)
        if tick == getattr(self, '_raw_tick', None) and sample and not full: rows = ()
        else: self._raw_tick = tick
        for (cells, values), places in zip(zip(self.fields.values(), rows), RAW_PLACES):
            for i, field in enumerate(cells):
                value = None if values is None else values[i]
                field.setText('--' if value is None else '%+.6g' % value if full else '%+.*f' % (places, round(value, places) + 0.))
                field.setEnabled(state == 'Receiving')
        self.age.setText('No readings yet' if age is None else f'Last reading {min(age,9999):.1f} s ago · {int(count):,} received')

    def dismiss(self):
        self.client.disconnect(); self.hide(); self.dismissed.emit()

    def shutdown(self):
        self.timer.stop(); self.client.close()
