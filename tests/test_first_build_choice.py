# SPDX-License-Identifier: AGPL-3.0-or-later
"""2.0.8: a scan with several sides that was never built is not built in one click. The user is asked first, with the
time: all the sides, or only the side shown (user, 2026-12-02: a 12-side project went into a 50 minute build)."""
import os
import tempfile
from pathlib import Path
from types import SimpleNamespace as NS

os.environ["POINTYOINK_CONFIG"] = str(Path(tempfile.mkdtemp(prefix="pointyoink-firstbuild-")) / "config.json")
os.environ["POINTYOINK_NO_DEVICE"] = "1"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtWidgets import QApplication

from app2.qt import theme


@pytest.fixture
def app():
    a = QApplication.instance() or QApplication([]); theme.install(a); return a


def page(app, n_sides, never_built=True, shown=3):
    from app2.qt.bridge import SessionBridge
    from app2.qt.build_step import BuildStepPage
    p = BuildStepPage(SessionBridge(), gl=False); p.resize(1400, 860); p.show(); app.processEvents()
    sides = [{"id": "110120260000%02d" % k, "n": k, "active": True} for k in range(1, n_sides + 1)]
    p.snap = NS(sides=sides, est_s=3000)
    p._never_built = lambda: never_built; p._busy = lambda: False; p._side = lambda: sides[min(shown, n_sides) - 1]
    p._with_pending_sides = lambda then: then()
    p.started = []; p.start_run = lambda run: p.started.append(run) or True
    p.calls = []; p.call = lambda name, *a, then=None, fail=None, **kw: p.calls.append((name, a, then))
    return p


def close(app, p):
    p.snap = None; p.shutdown(); p.close(); p.deleteLater(); app.processEvents()


def test_a_never_built_scan_with_several_sides_is_asked_first(app):
    from app2.qt.ui_lint import problems
    p = page(app, 12)
    try:
        p.rebuild_rest(); app.processEvents()                       # the header's Build button, or Ctrl+B
        assert p.started == [] and p.first_build.isVisible()         # nothing starts by itself
        assert p.first_build.all_b.text() == "Build all 12 sides (about 50 min)"
        assert p.first_build.side_b.text() == "Build only side 3"   # its time is being worked out
        name, args, then = p.calls[-1]; assert name == "h_plan" and args == ("side@11012026000003",)
        then({"est_s": 240}); app.processEvents()
        assert p.first_build.side_b.text() == "Build only side 3 (about 4 min)"
        assert p.rect().contains(p.first_build.geometry()) and problems(p.first_build) == []
        p.first_build.side_b.click(); app.processEvents()
        assert not p.first_build.isVisible() and len(p.started) == 1
        run = p.started[0]; assert run.to == "side@11012026000003" and run.publish is False and run.show_side == 3
        p.rebuild_rest(); p.first_build.all_b.click(); app.processEvents()
        assert len(p.started) == 2 and not getattr(p.started[1], "to", None) and p.started[1].land     # the whole build, opening on the model
        p.rebuild_rest(); p.first_build.cancel_b.click(); app.processEvents()
        assert len(p.started) == 2 and not p.first_build.isVisible()
        p.rebuild_rest(); p.page_key("Esc"); assert not p.first_build.isVisible() and len(p.started) == 2
    finally:
        close(app, p)


def test_one_side_or_a_built_scan_is_not_asked(app):
    p = page(app, 1, shown=1)
    try:
        p.rebuild_rest(); assert len(p.started) == 1 and not hasattr(p, "first_build")     # one side: nothing to choose
    finally:
        close(app, p)
    p = page(app, 12, never_built=False)
    try:
        p.rebuild_rest(); assert len(p.started) == 1 and not hasattr(p, "first_build")     # a rebuild of a built scan goes on as before
    finally:
        close(app, p)


def test_building_one_side_shows_that_side_when_it_is_done(app):
    from PySide6.QtCore import QCoreApplication
    from app2.qt import build_step as B
    shown = []
    mine = B.StagesRun(to="side@11012026000003", publish=False); mine.show_side = 3
    mine.done_text = lambda prog: "Side built."
    p = NS(prog=NS(done=True, model=None, failed=None), run_mine=mine, _stopped=False, _queued=None, stopping=False, side_k=1,
           _drop_host=lambda: None, _ensure_host=lambda **kw: None, _refresh_all=lambda: None, show_built=lambda: None,
           notice=lambda *a, **k: None, check=NS(forget_seen=lambda: None), running=lambda: False, show_stage=shown.append)
    B.BuildStepPage._run_ended(p); QCoreApplication.processEvents()
    assert p.side_k == 3 and shown == ["side"]


def test_a_short_build_starts_without_the_question(app):
    p = page(app, 2); p.snap.est_s = 60                                   # sides built already: about a minute left
    try:
        p.rebuild_rest(); app.processEvents()
        assert len(p.started) == 1 and not (hasattr(p, "first_build") and p.first_build.isVisible())
    finally: close(app, p)


def test_the_question_says_what_each_choice_makes(app):
    p = page(app, 12)
    try:
        p.rebuild_rest(); app.processEvents(); words = p.first_build.text.text()
        assert "All 12 sides" in words and "Only side 3" in words and "Nothing is built" not in words
    finally: close(app, p)


def test_yolo_yoink_stays_off_for_the_whole_of_our_own_build(app):
    """Between two steps the session says "not building" for a moment; the button must not light up for it."""
    from app2.qt.build_step import BuildStepPage
    p = page(app, 2)
    try:
        p.snap = NS(sides=p.snap.sides, est_s=60, running=False, recipe={}); p.session = object(); p._nodes = lambda *_a: [1]
        p.state = NS(building=False); p.run_mine = object()                   # our run is on, the session is between steps
        del p._busy                                                           # the real one
        BuildStepPage._refresh_tools(p)
        assert not p.onetap.isEnabled()
        p.run_mine = None; BuildStepPage._refresh_tools(p)
        assert p.onetap.isEnabled()                                           # the run is over: back on
    finally: close(app, p)
