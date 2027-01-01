# SPDX-License-Identifier: AGPL-3.0-or-later
"""The app's side of the start-up splash. The splash window lives in a helper process (python -m app2.qt.splash), so
its ring keeps turning while this process is busy importing and building the main window. The app writes one line per
change to the helper's stdin:
    step <fraction 0..1> <status text>
    done
and the helper answers once on its stdout, "screen <name>", with the monitor it opened on. The helper leaves by itself
when the pipe closes, so it can never outlive the app. This module imports no Qt until a window is involved, so the
helper can be started before the app loads Qt."""
import os, select, subprocess, sys, threading, time

HELPER = "app2.qt.splash"
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))      # the folder app2 sits in
SCREEN_WAIT_S = 1.0       # longest wait for the helper to say which monitor it is on
PAINT_WAIT_MS = 3000      # the splash goes after the main window's first paint, or after this at the latest


def step_line(status, frac):
    """The line for "show this status, fill the bar this far"."""
    return ("step %.3f %s\n" % (min(1.0, max(0.0, float(frac))), " ".join(str(status).split()))).encode("utf-8")


DONE_LINE = b"done\n"


def parse_line(line):
    """One line from the app -> ("step", frac, status), ("done",) or None for anything else."""
    if isinstance(line, bytes): line = line.decode("utf-8", "replace")
    word, _, rest = line.strip().partition(" ")
    if word == "done" and not rest: return ("done",)
    if word != "step": return None
    num, _, status = rest.partition(" ")
    try: frac = float(num)
    except ValueError: return None
    if frac != frac: return None
    return ("step", min(1.0, max(0.0, frac)), status.strip())


def trace(kind):
    """Developer timing: with POINTYOINK_SPLASH_TRACE=<file>, append "<kind> <unix time>" to it."""
    path = os.environ.get("POINTYOINK_SPLASH_TRACE")
    if not path: return
    try:
        with open(path, "a") as f: f.write("%s %.4f\n" % (kind, time.time()))
    except OSError: pass


class SplashLink:
    """What main() holds: step / hold / finish / screen, as the in-process Splash has them. The calls go to the helper;
    if it could not start, or has died, the next step() opens the in-process Splash instead and the calls go there."""

    def __init__(self, proc, icon, version):
        self.proc, self.icon, self.version = proc, icon, version
        self.local = None; self.sent_done = False; self.screen_name = None; self.watch = None

    def alive(self): return self.proc is not None and self.proc.poll() is None

    def send(self, data):
        try: os.write(self.proc.stdin.fileno(), data); return True
        except (OSError, ValueError, AttributeError): return False

    def step(self, status, frac):
        if self.local is None and not self.sent_done and not (self.alive() and self.send(step_line(status, frac))):
            from app2.qt.splash import Splash
            self.local = Splash(self.icon, self.version); self.local.show()
        if self.local is not None: self.local.step(status, frac)

    def hold(self):
        """The helper's ring never stood still, so there is nothing to wait for; the in-process splash keeps its hold."""
        if self.local is not None: self.local.hold()

    def screen(self):
        """The monitor the splash is on, for the main window to open on."""
        from PySide6.QtGui import QGuiApplication, QCursor
        if self.local is not None: return self.local.screen()
        if self.screen_name is None: self.screen_name = self.read_screen_name()
        for s in QGuiApplication.screens():
            if s.name() == self.screen_name: return s
        return QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()

    def read_screen_name(self):
        buf = b""; end = time.monotonic() + SCREEN_WAIT_S
        try:
            fd = self.proc.stdout.fileno()
            while b"\n" not in buf:
                ready, _, _ = select.select([fd], [], [], max(0.0, end - time.monotonic()))
                if not ready: return ""
                data = os.read(fd, 4096)
                if not data: return ""
                buf += data
        except (OSError, ValueError, AttributeError): return ""
        word, _, name = buf.split(b"\n", 1)[0].decode("utf-8", "replace").partition(" ")
        return name.strip() if word == "screen" else ""

    def finish(self, window):
        """The main window is shown: the splash goes once the window has painted, so the screen is never empty."""
        trace("shown")
        if self.local is not None: self.local.finish(window); return
        from PySide6.QtCore import QObject, QEvent, QTimer
        window.raise_(); window.activateWindow()
        link = self

        class FirstPaint(QObject):
            def eventFilter(self, obj, ev):
                if ev.type() == QEvent.Type.Paint: obj.removeEventFilter(self); QTimer.singleShot(0, link.done)
                return False
        self.watch = FirstPaint(window); window.installEventFilter(self.watch)
        QTimer.singleShot(PAINT_WAIT_MS, self.done)

    def done(self):
        """Tell the helper to go, and close the pipe."""
        if self.sent_done: return
        self.sent_done = True; trace("done")
        if self.proc is None: return
        self.send(DONE_LINE)
        for pipe in (self.proc.stdin, self.proc.stdout):
            try: pipe.close()
            except (OSError, AttributeError): pass
        threading.Thread(target=self._reap, daemon=True).start()             # collect the helper's exit

    def _reap(self, wait_s=3.0):
        """Wait for the helper to leave; one that does not is ended, so no splash can stay behind."""
        try: self.proc.wait(wait_s)
        except subprocess.TimeoutExpired:
            self.proc.terminate()
            try: self.proc.wait(2.0)
            except subprocess.TimeoutExpired: self.proc.kill(); self.proc.wait()


def start(icon, version, platform):
    """Start the splash helper. None on the offscreen platform (no splash there); otherwise a SplashLink, which shows
    the in-process splash by itself when the helper could not be started."""
    if platform == "offscreen": return None
    try:
        proc = subprocess.Popen([sys.executable, "-m", HELPER, icon, version], cwd=ROOT, bufsize=0,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    except Exception: proc = None
    if proc is not None:
        import atexit
        atexit.register(lambda: proc.poll() is None and proc.terminate())  # the app leaving takes a helper that is still there with it
    trace("spawn")
    return SplashLink(proc, icon, version)
