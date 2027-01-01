# SPDX-License-Identifier: AGPL-3.0-or-later
"""The start-up splash: the logo in a turning ring, the wordmark, a progress bar and what is loading, like the Tk app's.
Run as a program (python -m app2.qt.splash <icon> <version>) it is the splash helper: a process of its own that only
shows this window, so the ring turns smoothly while the app does its heavy imports (Open3D, the GPU view, the main
window). The app drives it through app2.qt.splash_link. The same window also works inside the app, for when the helper
cannot run: main() then calls step() between the imports, which also turns the ring."""
import os, signal, sys, time
from PySide6.QtCore import Qt, QRectF, QPointF, QTimer, QSocketNotifier
from PySide6.QtGui import QPainter, QPixmap, QColor, QPen, QRadialGradient, QFont, QGuiApplication, QCursor
from PySide6.QtWidgets import QWidget, QApplication
from app2.qt.theme import T, ui_font
from app2.qt.splash_link import parse_line, trace

SIZE = 480
MIN_SHOW_S = 2.0          # in the app: shortest time on screen
MIN_SPIN_S = 1.2          # in the app: smooth turning after loading
HELPER_MIN_SHOW_S = 0.5   # the helper: shortest time on screen, so a very fast start is not a blink
HELPER_MAX_S = 120.0      # the helper never stays longer than this, whatever the app does
FADE_S = 0.18             # the helper fades out over this
BAR_RATE = 9.0            # how fast the bar closes in on its target, per second
TAGLINE = "Y O I N K .   C L E A N .   K E E P ."


class Splash(QWidget):
    def __init__(self, icon_path, version):
        super().__init__(None, Qt.WindowType.SplashScreen | Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint)
        self.setFixedSize(SIZE, SIZE); self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.logo = QPixmap(icon_path) if os.path.exists(icon_path) else QPixmap()
        self.version, self.status, self.frac, self.t0 = version, "Getting things ready...", 0.0, time.monotonic()
        self.bar = 0.0; self.t_bar = self.t0; self.painted = None            # the bar as drawn; when the first paint was
        scr = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()      # the monitor the pointer is on
        g = scr.availableGeometry(); self.move(g.center().x() - SIZE // 2, g.center().y() - SIZE // 2)

    def step(self, status, frac):
        """Show what is loading now (frac 0..1 of the bar) and let the splash repaint."""
        self.status, self.frac = status, max(self.frac, frac); self.bar = self.frac
        self.update(); QApplication.processEvents()

    def target(self, status, frac):
        """The helper's step: what is loading now; the bar glides there over the next frames."""
        self.status, self.frac = status, max(self.frac, frac)

    def frame(self):
        """One animation frame: move the bar toward its target and repaint."""
        now = time.monotonic(); dt, self.t_bar = now - self.t_bar, now
        self.bar += (self.frac - self.bar) * min(1.0, dt * BAR_RATE)
        self.update()

    def hold(self, min_s=MIN_SHOW_S, spin_s=MIN_SPIN_S):
        """Keep the splash up, the ring turning smoothly, for spin_s after loading and min_s in all (the ring cannot turn
        while the imports hold the thread, so a fast PC would otherwise see a still ring for a blink)."""
        end = max(self.t0 + min_s, time.monotonic() + spin_s)
        while time.monotonic() < end:
            self.update(); QApplication.processEvents(); time.sleep(1 / 60)

    def finish(self, window):
        window.raise_(); window.activateWindow(); self.close()

    def paintEvent(self, e):
        if self.painted is None: self.painted = time.monotonic()
        trace("paint")
        p = QPainter(self); p.setRenderHint(QPainter.RenderHint.Antialiasing); p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        W = H = SIZE; cx, cy = W / 2, H * 0.30
        g = QRadialGradient(QPointF(cx, cy), W * 0.9)                        # soft glow behind the logo
        g.setColorAt(0, QColor(35, 40, 55)); g.setColorAt(1, QColor(T["window"])); p.fillRect(self.rect(), g)
        p.fillRect(QRectF(0, 0, W, 3), QColor(T["accent"]))                  # accent hairline
        R = 98; ring = QRectF(cx - R, cy - R, 2 * R, 2 * R)
        p.setPen(QPen(QColor("#1b2230"), 3)); p.drawEllipse(ring)             # faint full track
        a = (time.monotonic() - self.t0) * 360.0                            # one turn a second, from the clock
        pen = QPen(QColor(T["accent"]), 3); pen.setCapStyle(Qt.PenCapStyle.RoundCap); p.setPen(pen)
        p.drawArc(ring, int(-a * 16), int(95 * 16))
        if not self.logo.isNull(): p.drawPixmap(QRectF(cx - 75, cy - 75, 150, 150), self.logo, QRectF(self.logo.rect()))
        p.setPen(QColor(T["ink"])); f = ui_font(30, QFont.Weight.Bold); p.setFont(f)
        p.drawText(QRectF(0, H * 0.52, W, 44), Qt.AlignmentFlag.AlignCenter, "PointYoink")
        p.setPen(QColor(T["ink2"])); p.setFont(ui_font(10))
        p.drawText(QRectF(0, H * 0.615, W, 20), Qt.AlignmentFlag.AlignCenter, TAGLINE)
        bx, by, bw, bh = W / 2 - 125, H * 0.80, 250, 5
        p.fillRect(QRectF(bx, by, bw, bh), QColor("#0c0f15"))
        p.fillRect(QRectF(bx, by, max(1, bw * self.bar), bh), QColor(T["accent"]))
        p.setPen(QColor(T["ink2"])); p.setFont(ui_font(11))
        p.drawText(QRectF(0, H * 0.845, W, 20), Qt.AlignmentFlag.AlignCenter, self.status)
        p.setPen(QColor("#4a5260")); p.setFont(ui_font(10))
        p.drawText(QRectF(0, H - 30, W - 22, 20), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, "v" + self.version)


def run(argv=None):
    """The splash helper. Shows the splash, follows the lines on stdin (see splash_link), and leaves when told "done"
    (after a short fade), when the pipe closes, when the app that started it is gone, or after HELPER_MAX_S."""
    argv = sys.argv[1:] if argv is None else argv
    icon, version = (list(argv) + ["", ""])[:2]
    signal.signal(signal.SIGINT, signal.SIG_DFL)                           # Ctrl+C in the terminal ends it at once
    trace("helper_start")
    app = QApplication(sys.argv[:1]); app.setApplicationName("PointYoink"); app.setDesktopFileName("point-yoink")
    s = Splash(icon, version); parent = os.getppid(); born = time.monotonic()
    state = dict(buf=b"", fade_at=None, open=True)
    fades = app.platformName() == "xcb"                                    # other platforms have no window opacity

    def read():
        try: data = os.read(0, 4096)
        except BlockingIOError: return
        except OSError: data = b""
        if not data:                                                        # the pipe closed
            note.setEnabled(False); state["open"] = False
            if state["fade_at"] is None: app.quit()                         # with no "done": the app is gone
            return
        *lines, state["buf"] = (state["buf"] + data).split(b"\n")
        for line in lines:
            msg = parse_line(line)
            if msg is None: continue
            if msg[0] == "step": s.target(msg[2], msg[1])
            elif state["fade_at"] is None:
                if not s.painted: app.quit(); return                         # the window is up before the splash was seen: no splash
                state["fade_at"] = max(time.monotonic(), (s.painted or time.monotonic()) + HELPER_MIN_SHOW_S)

    def tick():
        now = time.monotonic()
        if os.getppid() != parent or now - born > HELPER_MAX_S: app.quit(); return
        if state["fade_at"] is not None and now >= state["fade_at"]:
            left = 1.0 - (now - state["fade_at"]) / FADE_S if fades else 0.0
            if left <= 0.0: app.quit(); return
            s.setWindowOpacity(left)
        s.frame()

    os.set_blocking(0, False)
    note = QSocketNotifier(0, QSocketNotifier.Type.Read); note.activated.connect(read)
    timer = QTimer(); timer.setTimerType(Qt.TimerType.PreciseTimer); timer.timeout.connect(tick); timer.start(16)
    s.show()
    try: os.write(1, ("screen %s\n" % (s.screen().name() if s.screen() is not None else "")).encode("utf-8"))
    except OSError: pass
    return app.exec()


if __name__ == "__main__":
    sys.exit(run())
