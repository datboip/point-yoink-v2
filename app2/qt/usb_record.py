# SPDX-License-Identifier: AGPL-3.0-or-later
"""Test a scanner > Record Revo Scan: the steps on screen, one at a time. The recording itself is app2/usb_record.py."""
import os, time
from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import QDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QStackedWidget, QVBoxLayout, QWidget

from app2 import usb_record as ur
from app2.qt.theme import T

SCAN = 10       # seconds of pictures that tick off "Scan for about 10 seconds"
PRIMARY = "QPushButton {background:%(accent)s;color:%(on_color)s;font-weight:600;border:0;} QPushButton:hover {background:%(accent_hi)s;} QPushButton:disabled {background:%(raised)s;color:%(ink3)s;}" % T
BOX = "QFrame#%%s {background:%(window)s;border:1px solid %(line)s;border-radius:10px;} QLabel {background:transparent;}" % T


def line(text="", size=14, color="ink", bold=False):
    l = QLabel(text); l.setWordWrap(True); l.setStyleSheet("font-size:%dpx;color:%s;%s" % (size, T[color], "font-weight:600" if bold else "")); return l


def size_text(n): return "%.1f MB" % (n / 1e6) if n >= 1e6 else "%d KB" % max(1, round(n / 1e3))


def verdict(t, app):
    """What the finished recording is worth, in a sentence or two."""
    on, all_ = t.cameras(); again = " If you can, record again and scan for about 10 seconds."
    if not t.commands: return "The scanner got no commands while this ran. Check that %s runs on this computer and that the scanner is connected in it over USB, then record again." % app
    if not on: return "A scan start was probably not in it: no pictures followed the commands." + again
    if on < all_: return "Only %d of the scanner's %d cameras sent pictures, so the scan start may be missing.%s" % (on, all_, again)
    if not t.own: return "Pictures came in, but only ordinary camera commands were seen, so the scan start may be missing. If you can, record again and open %s after the recording has started." % app
    if t.dropped: return "It has a scan start in it, but the computer was too busy and missed %d USB event%s. If you can, close other programs and record again." % (t.dropped, "" if t.dropped == 1 else "s")
    return "It looks complete: the scanner got its commands and then every camera sent pictures." if all_ > 1 else "It looks complete: the scanner got its commands and then sent pictures."


class RecordDialog(QDialog):
    """Explain, record, show the result. `nodes`: the scanner's device files, checked to be closed before it starts."""
    def __init__(self, parent, dev, folder, report="", nodes=(), make=ur.Recorder):
        super().__init__(parent); self.dev = dev; self.folder = folder; self.report = report; self.nodes = nodes; self.make = make
        self.app = ur.app_name(dev); self.rec = None; self.wait_until = 0; self.terminal = False
        self.setWindowTitle("Record " + self.app); self.setMinimumSize(720, 480); self.resize(780, 500)
        self.head = QLabel(); self.head.setWordWrap(True); self.head.setStyleSheet("font-size:22px;font-weight:600")
        self.pages = QStackedWidget(); v = QVBoxLayout(self); v.setContentsMargins(24, 20, 24, 18); v.setSpacing(12); v.addWidget(self.head); v.addWidget(self.pages, 1)
        self.b_close = QPushButton("Close"); self.b_close.clicked.connect(self.reject)
        self.b_other = QPushButton(); self.b_go = QPushButton(); self.b_go.setStyleSheet(PRIMARY); self.b_go.setDefault(True)
        self.b_other.clicked.connect(lambda: self.on_other()); self.b_go.clicked.connect(lambda: self.on_go())
        row = QHBoxLayout(); row.setSpacing(8); row.addWidget(self.b_close); row.addStretch(1); row.addWidget(self.b_other); row.addWidget(self.b_go); v.addLayout(row)
        for b in (self.b_close, self.b_other, self.b_go): b.setMinimumHeight(38); b.setMinimumWidth(120)
        self._intro(); self._waiting(); self._running(); self._result(); self._problem()
        self.t = QTimer(self); self.t.timeout.connect(self.tick); self.t.start(150); self.show_intro()

    def _page(self):
        w = QWidget(); v = QVBoxLayout(w); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(12); self.pages.addWidget(w); return w, v

    def _box(self, v, name, spacing=6):
        f = QFrame(); f.setObjectName(name); f.setStyleSheet(BOX % name); b = QVBoxLayout(f); b.setContentsMargins(16, 12, 16, 12); b.setSpacing(spacing); v.addWidget(f); return b

    def _show(self, page, head, go="", on_go=None, other="", on_other=None, close="Close"):
        self.pages.setCurrentWidget(page); self.head.setText(head); self.b_close.setText(close); self.b_close.setVisible(bool(close))
        for b, text in ((self.b_go, go), (self.b_other, other)): b.setText(text); b.setVisible(bool(text)); b.setEnabled(True)
        self.on_go = on_go or (lambda: None); self.on_other = on_other or (lambda: None)

    # -- 1: what it does
    def _intro(self):
        self.p_intro, v = self._page(); app = self.app
        v.addWidget(line("%s knows the commands that start this scanner. PointYoink can listen while %s runs on this computer (for example with Wine), "
                         "so we can learn them. PointYoink sends nothing to the scanner." % (app[0].upper() + app[1:], app)))
        b = self._box(v, "recWhat", 8)
        for head, text in (("What it records", "The commands and answers between %s and this scanner. No other USB device." % app),
                           ("What it leaves out", "The pictures: only how many and how big. The scanner's serial number is replaced with X where it is found."),
                           ("Why it asks for your password", "Linux only lets an administrator watch USB. The password goes to Linux, not to PointYoink.")):
            b.addWidget(line(head, 14, bold=True)); b.addWidget(line(text, 13, "ink2")); b.addSpacing(2)
        v.addWidget(line("Close %s first. Leave the scanner plugged in." % app, 15, bold=True)); v.addStretch(1)

    def show_intro(self): self.rec = None; self._show(self.p_intro, "Record " + self.app, "Start recording", self.start)

    # -- 2: the password window, or the terminal
    def _waiting(self):
        self.p_wait, v = self._page(); self.w_text = line(); v.addWidget(self.w_text)
        self.w_box = QWidget(); b = QVBoxLayout(self.w_box); b.setContentsMargins(0, 0, 0, 0); b.setSpacing(8)
        self.w_cmd = QLineEdit(); self.w_cmd.setReadOnly(True); self.w_cmd.setStyleSheet("font-family:monospace;font-size:13px"); self.w_cmd.setMinimumHeight(38); b.addWidget(self.w_cmd)
        copy = self.w_copy = QPushButton("Copy the command"); copy.setMinimumHeight(36); copy.clicked.connect(self._copy); r = QHBoxLayout(); r.addWidget(copy); r.addStretch(1); b.addLayout(r)
        b.addWidget(line("It asks for your password in the terminal and then waits there. This window goes on by itself.", 13, "ink2")); v.addWidget(self.w_box); v.addStretch(1)

    def _copy(self): QGuiApplication.clipboard().setText(self.w_cmd.text()); self.w_copy.setText("Copied")

    def start(self, terminal=False):
        self.terminal = terminal; self.rec = None; self.wait_until = time.monotonic() + 12
        self._show(self.p_wait, "Letting go of the scanner...", close="Cancel"); self.w_text.setText("This takes a few seconds."); self.w_box.hide(); self.tick()

    def _go(self):
        self.wait_until = 0; self.rec = self.make(self.dev, self.folder, report=self.report, terminal=self.terminal)
        if self.terminal and not self.rec.command: self.show_problem("gone"); return
        if self.terminal:
            self.head.setText("Start it from a terminal"); self.w_text.setText("Open a terminal, paste this command and press Enter:")
            self.w_cmd.setText(self.rec.command); self.w_cmd.setCursorPosition(0); self.w_copy.setText("Copy the command"); self.w_box.show()
        else: self.head.setText("Enter your password"); self.w_text.setText("Your computer is asking for an administrator password in a window of its own. The recording starts right after.")
        self.rec.start()

    # -- 3: recording
    def _running(self):
        self.p_run, v = self._page(); app = self.app; self.steps = []
        for n, (head, text) in enumerate((("Open %s and connect the scanner" % app, "Wait until it says the scanner is connected."),
                                          ("Scan for about 10 seconds", "Use full-field mode if it has one. Point it at an object, not at people."),
                                          ("Stop the scan, then click Stop recording here", "Stop it in %s first." % app)), 1):
            f = QFrame(); f.setObjectName("recStep%d" % n); r = QHBoxLayout(f); r.setContentsMargins(14, 8, 14, 8); r.setSpacing(14)
            num = line(str(n), 20, bold=True); num.setFixedWidth(26); num.setAlignment(Qt.AlignCenter); t = QVBoxLayout(); t.setSpacing(2)
            t.addWidget(line(head, 15, bold=True)); t.addWidget(line(text, 13, "ink2")); r.addWidget(num); r.addLayout(t, 1); v.addWidget(f); self.steps.append((f, num))
        b = self._box(v, "recLive"); self.l_cmd = line("", 15, bold=True); self.l_more = line("", 13, "ink2"); b.addWidget(self.l_cmd); b.addWidget(self.l_more); v.addStretch(1)

    def show_running(self): self._show(self.p_run, "Recording", "Stop recording", self.stop, close="")

    def _live(self):
        r = self.rec; t = r.traffic; secs = int(time.monotonic() - r.t0); self.head.setText("Recording  %d:%02d" % divmod(secs, 60))
        if t.gone: cmd, col, more = "The scanner is not on USB right now", "warn", "Plug it in again. The recording goes on when it is back."
        elif not t.commands:
            cmd, col = "No commands to the scanner seen yet", "warn"
            more = "Open %s and connect the scanner." % self.app if secs < 25 else "Is the scanner connected in %s, over USB and not Wi-Fi? It must run on this computer." % self.app
        else:
            cmd, col = "%d command%s to the scanner seen" % (t.commands, "" if t.commands == 1 else "s"), "kept"
            on, all_ = t.cameras(); most = max([p["secs"] for p in list(t.sent.values())], default=0)
            more = ("No pictures from the scanner yet." if not on else
                    "Pictures from the scanner are coming in too: %d seconds so far." % t.seconds() if on == all_ else
                    "Pictures from %d of the scanner's %d cameras so far.%s" % (on, all_, " If the scan has run for 10 seconds, you can stop." if most >= SCAN else ""))
        self.l_cmd.setText(cmd); self.l_cmd.setStyleSheet("font-size:15px;font-weight:600;color:%s" % T[col]); self.l_more.setText(more)
        now = 0 if not t.own and not t.picture_bytes else 1 if t.seconds() < SCAN else 2
        for n, (f, num) in enumerate(self.steps):
            f.setStyleSheet("QFrame#%s {background:%s;border:1px solid %s;border-radius:10px;} QLabel {background:transparent;}" % (f.objectName(), T["raised_hi"] if n == now else T["window"], T["accent"] if n == now else T["line"]))
            num.setText("✔" if n < now else str(n + 1)); num.setStyleSheet("font-size:20px;font-weight:600;color:%s" % T["kept" if n < now else "accent" if n == now else "ink3"])

    def stop(self): self.rec.stop(); self.b_go.setEnabled(False); self.b_go.setText("Saving...")

    # -- 4: the result
    def _result(self):
        self.p_done, v = self._page(); self.d_text = line("", 14); v.addWidget(self.d_text); b = self._box(v, "recDone")
        self.d_file = line("", 14, bold=True); self.d_file.setTextInteractionFlags(Qt.TextSelectableByMouse); self.d_facts = line("", 13, "ink2"); b.addWidget(self.d_file); b.addWidget(self.d_facts)
        r = QHBoxLayout(); f = QPushButton("Show in folder"); f.setMinimumHeight(36); f.clicked.connect(lambda: self.open_folder(os.path.dirname(os.path.abspath(self.rec.path)))); r.addWidget(f); r.addStretch(1); b.addLayout(r)
        self.d_send = QWidget(); s = QVBoxLayout(self.d_send); s.setContentsMargins(0, 0, 0, 0); s.setSpacing(6)
        s.addWidget(line("Send it to us", 15, bold=True)); s.addWidget(line(ur.PRIVATE + " Nothing is sent by itself.", 13, "ink2")); v.addWidget(self.d_send); v.addStretch(1)

    def open_folder(self, path): QDesktopServices.openUrl(QUrl.fromLocalFile(path))

    def show_result(self):
        r = self.rec; t = r.traffic; none = not t.commands
        self._show(self.p_done, "Nothing from %s was seen" % self.app if none else "The recording is saved", "Done", self.accept, "Record again", self.show_intro, close="")
        said = [ur.ENDED.get("write" if r.full else t.why, ""), ur.UNMASKED if r.unmasked else verdict(t, self.app)]
        self.d_text.setText(" ".join(x for x in said if x))
        home = os.path.expanduser("~"); self.d_file.setText(r.path.replace(home, "~", 1) if r.path.startswith(home + os.sep) else r.path)
        self.d_facts.setText("%s, %d s long\nCommands to the scanner: %d\nCameras that sent pictures: %d of %d\nScan start: %s%s" % (
            size_text(r.size), r.seconds, t.commands, *t.cameras(), "likely seen" if t.scan_started() else "not seen", "\nYour scanner test report is in the same file." if r.report and r.path.endswith(".zip") else ""))
        self.d_send.setVisible(not none and not r.unmasked)

    # -- it did not start
    def _problem(self): self.p_bad, v = self._page(); self.x_text = line(); v.addWidget(self.x_text); v.addStretch(1)

    def show_problem(self, why):
        head, text = ur.PROBLEMS.get(why, ur.PROBLEMS["failed"]); term = why in ur.TERMINAL
        self._show(self.p_bad, head, "Try again", self.start, "Use a terminal" if term else "", lambda: self.start(terminal=True)); self.x_text.setText(text)

    def tick(self):
        if self.wait_until:
            if not ur.still_open(self.nodes): self._go()
            elif time.monotonic() > self.wait_until: self.wait_until = 0; self.show_problem("busy")
            return
        r = self.rec
        if r is None: return
        if r.state == "recording":
            if self.pages.currentWidget() is not self.p_run: self.show_running()
            self._live()
        elif r.state == "saving": self.b_go.setEnabled(False); self.b_go.setText("Saving...")
        elif r.state == "done" and self.pages.currentWidget() is not self.p_done and not r.is_alive(): self.show_result()
        elif r.state == "problem" and self.pages.currentWidget() is not self.p_bad and not r.is_alive(): self.show_problem(r.problem)

    def reject(self):
        """Close or Esc: while it records this stops and saves, so nothing is thrown away."""
        r = self.rec
        if r and r.is_alive() and r.state in ("recording", "saving"):
            if self.pages.currentWidget() is self.p_run: self.stop()
            return
        super().reject()

    def closeEvent(self, e):
        if self.rec and self.rec.is_alive() and self.rec.state in ("recording", "saving"): self.reject(); e.ignore(); return
        super().closeEvent(e)

    def done(self, code):
        self.t.stop()
        if self.rec and self.rec.is_alive(): self.rec.cancel(); self.rec.join(6)
        super().done(code)
