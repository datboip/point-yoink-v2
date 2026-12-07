# SPDX-License-Identifier: AGPL-3.0-or-later
"""2.0.8: opening a project while another is open. One clear loading state from the click to the first picture: the last
model leaves the view at once, a centered card names the project and says what is loading, the controls are off until it
is done, and the project list is not rebuilt behind the Build page (that held the window on every switch)."""
import os
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace as NS

os.environ["POINTYOINK_CONFIG"] = str(Path(tempfile.mkdtemp(prefix="pointyoink-switch-")) / "config.json")
os.environ["POINTYOINK_NO_DEVICE"] = "1"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from app2.qt import theme
from app2.qt import build_words as W


@pytest.fixture
def app():
    a = QApplication.instance() or QApplication([]); theme.install(a); return a


def pump(app, until, seconds=3):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        app.processEvents()
        if until(): return True
        time.sleep(.01)
    return until()


class FakeHost:
    """Stands in for the engine host: it never answers by itself, the test says when the status comes."""
    made = []

    def __init__(self, root, emit, **kw): self.root = root; self.busy = False; self.closed = False; FakeHost.made.append(self)
    def status(self): pass
    def call(self, *a, **k): return 0
    def close(self, timeout=0): self.closed = True


def window(app, tmp_path, monkeypatch):
    from app2.qt import build_step
    from app2.qt.shell import MainWindow
    from app2.scan.ui_model import ScanState
    monkeypatch.setattr(build_step, "StageHost", FakeHost); FakeHost.made = []
    a = tmp_path / "ProjectLive12012026004438"; b = tmp_path / "ProjectLive12022026205100"
    for p in (a, b): (p / "data" / "side1").mkdir(parents=True)
    (b / ".pointyoink-home.json").write_text('{"name": "Wheel dolly"}')
    made = []; built = []

    class Session:
        def __init__(self, bridge, path): self.bridge = bridge; self.path = path; self.closing = None
        def state(self):
            self.bridge("state", ScanState(project=self.path, n_sides=1, any_frames=True, cam="gone", source_kind="live",
                                           source_label="", near=100, far=450, gain=4, auto_range=True, auto_gain=False,
                                           led=False, has_led=False, below_bed=False, remove_base=False, recording=False,
                                           building=False, busy=None, learning=False, capture_mode="continuous"))
        def start(self): self.state()
        def close(self, then=None): self.closing = then          # saving: the test finishes it with closed()
        def closed(self): self.bridge("closed", dict(then=self.closing, project=self.path, lines=[], crashed=False))
        def cancel_build(self): pass
        def build(self, backend=None): built.append(backend)

    def make(bridge, **over):
        s = Session(bridge, over.get("project") or str(a)); made.append(s); return s

    win = MainWindow(make, gl=False, projects_dir=str(tmp_path)); win.resize(1400, 900); win.show()
    assert pump(app, lambda: win.state is not None)
    win.built = built
    return win, made, a, b


def close(app, win):
    win._really = True; win.build.shutdown(); win.close(); win.deleteLater(); pump(app, lambda: False, .1)


def first_status(build, monkeypatch, path=None):
    """The engine's first status, cut down to what the loading state needs: the page takes it and asks for its view."""
    monkeypatch.setattr(build, "_on_status", lambda snap: setattr(build, "snap", snap))
    monkeypatch.setattr(build, "_display_path", lambda: path)
    monkeypatch.setattr(build, "_node_for_view", lambda: {})
    for name in ("_refresh_chips", "_refresh_tools", "_apply_home_view"): monkeypatch.setattr(build, name, lambda: None)
    build.on_status(NS(error=None))


def test_the_old_model_goes_at_the_click_and_one_card_says_what_is_opening(app, tmp_path, monkeypatch):
    win, made, a, b = window(app, tmp_path, monkeypatch); build = win.build
    try:
        win.show_step(1); app.processEvents()
        build._end_opening(); build.shown = {"path": "model.ply"}; build.snap = NS(error=None)      # project A is open, its model on screen
        monkeypatch.setattr(build, "_refresh_all", lambda: None)
        shown = []; monkeypatch.setattr(build.vp.main, "set_image", lambda img: shown.append(img))
        win._workspace_project(str(b)); app.processEvents()
        # at once, while project A is still being saved
        assert made[0].closing == ("open", str(b)) and len(made) == 1
        assert shown and shown[-1] is None and build.shown == {} and build.snap is None       # no old model under the new name
        veil = build.vp.veil
        assert veil.isVisible() and veil.geometry() == build.vp.area.rect()                   # it covers the view: nothing under it takes a click
        assert veil.title.text() == "Opening Wheel dolly" and veil.what.text() == W.VIEW["opening_saving"]
        assert veil.bar.isVisible() and veil.bar.timer.isActive()                             # the moving bar
        card = veil.card.geometry(); assert abs(card.center().x() - veil.rect().center().x()) <= 2 and abs(card.center().y() - veil.rect().center().y()) <= 2
        assert not build.left.isEnabled() and not build.right.isEnabled()                     # controls off until done
        assert win.header.folder.text() == "Wheel dolly"                                      # the header names the project being opened
        assert build.host is None
        made[0].state(); app.processEvents(); app.processEvents()                             # project A's last state while it saves:
        assert build.host is None and build.snap is None                                      # its build is not read again
        assert win.header.folder.text() == "Wheel dolly"                                      # and its old name does not come back
        # saved: the new session starts and its project is read
        made[0].closed(); assert pump(app, lambda: len(made) == 2 and build.host is not None)
        assert build.host.root == str(b) and veil.isVisible() and veil.what.text() == W.VIEW["opening_reading"]
        assert not build.left.isEnabled()
        first_status(build, monkeypatch)                                                      # nothing built: nothing more to wait for
        assert build._opening is None and not veil.isVisible() and build.left.isEnabled() and build.right.isEnabled()
        pump(app, lambda: False, .2); assert win.built == []                                  # opening a project never starts a build
    finally:
        close(app, win)


def test_the_project_list_is_not_rebuilt_behind_the_build_page(app, tmp_path, monkeypatch):
    # measured 2026-12-02 with 28 projects: 90 ms in refresh_projects and a 160 to 190 ms hold of the window on every switch
    win, made, a, b = window(app, tmp_path, monkeypatch)
    try:
        win.show_step(1); app.processEvents()
        calls = []; real = win.workspace.refresh_projects
        monkeypatch.setattr(win.workspace, "refresh_projects", lambda: calls.append(1) or real())
        win._workspace_project(str(b)); made[0].closed()
        assert pump(app, lambda: len(made) == 2 and win.state is not None and win.state.project == str(b))
        assert calls == []                                       # the Projects page is not showing
        win.show_workspace(); app.processEvents()
        assert calls                                             # it is rebuilt when it shows
    finally:
        close(app, win)


def test_the_card_goes_when_the_first_picture_is_in_or_cannot_be_made(app, tmp_path, monkeypatch):
    win, made, a, b = window(app, tmp_path, monkeypatch); build = win.build
    try:
        win.show_step(1); app.processEvents()
        assert pump(app, lambda: build.host is not None)
        assert build._opening is not None and build.vp.veil.isVisible()          # a first open shows the same card
        assert build.vp.veil.title.text() == "Opening ProjectLive12012026004438"
        build._end_opening_drawn()                                              # the picture arrived (no 3D view here: nothing to wait for)
        assert build._opening is None and not build.vp.veil.isVisible()
        build.begin_opening("Wheel dolly"); notes = []; monkeypatch.setattr(build, "notice", lambda t, **k: notes.append(t))
        build._view_failed("the file is gone")
        assert build._opening is None and build.left.isEnabled() and notes and "the file is gone" in notes[0]
        build.begin_opening("Wheel dolly"); build.set_ended()                   # the session ended: no card left over a dead page
        assert build._opening is None and not build.vp.veil.isVisible()
    finally:
        close(app, win)


@pytest.mark.parametrize("size", [(700, 500), (1100, 760)])
def test_the_loading_card_fits_its_words(app, size):
    from app2.qt.build_view import BuildViewPanel
    from app2.qt.ui_lint import problems
    vp = BuildViewPanel(False); vp.resize(*size); vp.show(); app.processEvents()
    try:
        vp.set_empty("Not built yet.")
        vp.set_loading(W.VIEW["opening_title"].format(name="Car dashboard on turntable (Range, dusty) second try"), W.VIEW["opening_model"])
        app.processEvents()
        assert vp.veil.isVisible() and not vp.empty.isVisible()                 # one message, not two
        assert vp.veil.card.geometry().width() <= vp.veil.width() and vp.veil.rect().contains(vp.veil.card.geometry())
        assert problems(vp.veil) == []
        vp.set_loading(None); app.processEvents()
        assert not vp.veil.isVisible() and vp.empty.isVisible()                 # the view's own line is back
    finally:
        vp.close()
