"""The start-up splash runs in a helper process: the lines the app sends it, the helper leaving when its pipe closes or
the app dies, the in-process splash when the helper cannot run, and no splash at all on the offscreen platform."""
import os, signal, subprocess, sys, time
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import pytest
from PySide6.QtWidgets import QApplication, QWidget
from app2.qt import splash_link
from app2.qt.splash_link import step_line, parse_line, DONE_LINE, SplashLink

ICON = os.path.join(splash_link.ROOT, "icon.png")


def helper(**kw):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    return subprocess.Popen([sys.executable, "-m", splash_link.HELPER, ICON, "9.9.9"], cwd=splash_link.ROOT, env=env, bufsize=0,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, **kw)


def gone(pid, within):
    end = time.monotonic() + within
    while time.monotonic() < end:
        try: os.kill(pid, 0)
        except ProcessLookupError: return True
        try:
            with open("/proc/%d/stat" % pid) as f:
                if f.read().rsplit(")", 1)[1].split()[0] == "Z": return True      # ended, not collected yet
        except OSError: return True
        time.sleep(0.05)
    return False


def test_step_and_done_lines_round_trip():
    assert parse_line(step_line("Loading the 3D tools...", 0.2)) == ("step", 0.2, "Loading the 3D tools...")
    assert parse_line(step_line("Ready", 1)) == ("step", 1.0, "Ready")
    assert parse_line(DONE_LINE) == ("done",)
    assert step_line("two\nlines\there", 0.5) == b"step 0.500 two lines here\n"          # a status never breaks the line protocol
    assert parse_line(step_line("Öffnen", 0.4)) == ("step", 0.4, "Öffnen")


def test_fractions_are_clamped_and_bad_lines_ignored():
    assert parse_line(step_line("x", 7))[1] == 1.0 and parse_line(step_line("x", -3))[1] == 0.0
    assert parse_line(b"step 4 far") == ("step", 1.0, "far") and parse_line("step -1 low") == ("step", 0.0, "low")
    assert parse_line("step 0.5") == ("step", 0.5, "")
    for bad in (b"", b"\n", b"step", b"step abc text", b"step nan text", b"done now", b"quit", b"\xff\xfe"):
        assert parse_line(bad) is None


def test_helper_says_its_screen_and_exits_when_the_pipe_closes():
    p = helper()
    try:
        assert p.stdout.readline().startswith(b"screen")                  # the window is up
        os.write(p.stdin.fileno(), step_line("Loading the 3D tools...", 0.2) + b"not a command\n")
        time.sleep(0.3); assert p.poll() is None                          # still there while the app loads
        p.stdin.close()                                                   # the app is gone without saying "done"
        assert p.wait(timeout=10) == 0
    finally:
        if p.poll() is None: p.kill()
        p.stdout.close()


def test_helper_exits_soon_after_done():
    p = helper()
    try:
        assert p.stdout.readline().startswith(b"screen")
        t = time.monotonic(); os.write(p.stdin.fileno(), step_line("Ready", 1.0) + DONE_LINE)
        assert p.wait(timeout=10) == 0 and time.monotonic() - t < 3.0
    finally:
        if p.poll() is None: p.kill()
        p.stdin.close(); p.stdout.close()


def test_helper_exits_when_the_app_is_killed(tmp_path):
    """kill -9 of the app: nothing is sent, the pipe just closes, and the splash must not stay."""
    code = ("import sys, time\n"
            "sys.path.insert(0, %r)\n"
            "from app2.qt import splash_link\n"
            "link = splash_link.start(%r, '9.9.9', 'xcb')\n"
            "link.step('Loading the 3D tools...', 0.2)\n"
            "print(link.proc.pid, flush=True)\n"
            "time.sleep(60)\n") % (splash_link.ROOT, ICON)
    app = subprocess.Popen([sys.executable, "-c", code], env=dict(os.environ, QT_QPA_PLATFORM="offscreen"), stdout=subprocess.PIPE)
    try:
        pid = int(app.stdout.readline())
        time.sleep(0.8); assert not gone(pid, 0.1)                         # the helper is running
        app.send_signal(signal.SIGKILL); app.wait(timeout=5)
        assert gone(pid, 10)
    finally:
        if app.poll() is None: app.kill()
        app.stdout.close()


def test_link_sends_steps_and_done_once_the_window_painted():
    app = QApplication.instance() or QApplication([])
    link = splash_link.start(ICON, "9.9.9", "xcb")                         # the helper itself runs offscreen here (the environment says so)
    try:
        assert link.alive()
        link.step("Opening your workspace...", 0.8); link.hold()
        assert link.local is None and link.screen() is not None           # no in-process splash; a screen to open on
        w = QWidget(); w.show(); link.finish(w)
        end = time.monotonic() + 5
        while not link.sent_done and time.monotonic() < end: app.processEvents(); time.sleep(0.01)
        assert link.sent_done
        assert link.proc.wait(timeout=10) == 0
        link.step("late", 0.9); assert link.local is None                 # a step after the end does not bring a splash back
        w.close()
    finally:
        if link.proc.poll() is None: link.proc.kill()


def test_no_helper_falls_back_to_the_in_process_splash(monkeypatch):
    app = QApplication.instance() or QApplication([])
    from app2.qt.splash import Splash
    def refuse(*a, **k): raise OSError("cannot start")
    monkeypatch.setattr(splash_link.subprocess, "Popen", refuse)
    link = splash_link.start(ICON, "9.9.9", "xcb")
    assert link is not None and link.proc is None and not link.alive()
    link.step("Loading the 3D tools...", 0.2)
    assert isinstance(link.local, Splash) and link.local.isVisible() and link.local.status == "Loading the 3D tools..."
    assert link.screen() is link.local.screen()
    link.local.hold = lambda *a, **k: None                                 # the in-process hold spins for real time
    link.hold(); w = QWidget(); w.show(); link.finish(w); app.processEvents()
    from shiboken6 import isValid
    assert not isValid(link.local) or not link.local.isVisible()          # closed with the window up
    w.close()


def test_a_helper_that_died_falls_back_too():
    app = QApplication.instance() or QApplication([])
    from app2.qt.splash import Splash
    proc = subprocess.Popen([sys.executable, "-c", "pass"], stdin=subprocess.PIPE, stdout=subprocess.PIPE, bufsize=0)
    proc.wait(timeout=10)
    link = SplashLink(proc, ICON, "9.9.9")
    link.step("Checking the graphics card...", 0.6)
    assert isinstance(link.local, Splash) and link.local.frac == pytest.approx(0.6)
    link.local.close(); proc.stdin.close(); proc.stdout.close()


def test_offscreen_has_no_splash(monkeypatch):
    def refuse(*a, **k): raise AssertionError("no helper may be started offscreen")
    monkeypatch.setattr(splash_link.subprocess, "Popen", refuse)
    assert splash_link.start(ICON, "9.9.9", "offscreen") is None


def test_link_module_loads_without_qt():
    code = "import sys; import app2.qt.splash_link; sys.exit(1 if any(m.startswith('PySide6') for m in sys.modules) else 0)"
    assert subprocess.run([sys.executable, "-c", code], cwd=splash_link.ROOT).returncode == 0


def test_bar_glides_to_its_target():
    app = QApplication.instance() or QApplication([])
    from app2.qt import splash
    s = splash.Splash(ICON, "9.9.9"); s.target("Loading the 3D tools...", 0.6)
    assert s.bar == 0.0 and s.status == "Loading the 3D tools..."
    s.t_bar -= 0.016; s.frame(); first = s.bar
    assert 0.0 < first < 0.6                                               # part of the way after one frame
    for _ in range(200): s.t_bar -= 0.016; s.frame()
    assert s.bar == pytest.approx(0.6, abs=1e-3)
    s.target("back", 0.1); assert s.frac == pytest.approx(0.6)            # the bar never goes backward
    s.close()


def test_a_helper_that_does_not_leave_is_ended():
    import subprocess, sys, time
    from app2.qt import splash_link as L
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    link = L.SplashLink.__new__(L.SplashLink); link.proc = proc
    t = time.monotonic(); link._reap(wait_s=0.3)
    assert proc.poll() is not None and time.monotonic() - t < 3
