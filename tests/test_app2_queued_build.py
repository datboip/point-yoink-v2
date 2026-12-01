"""A build asked for while one runs waits and starts when that one ends (2026-11-29: Rebuild clicks during a build did nothing)."""
from types import SimpleNamespace as NS
from app2.qt import build_step as B


def page(busy):
    notes = []
    p = NS(_queued=None, notice=lambda t, **k: notes.append(t), running=lambda: busy[0], run_mine=None)
    p._busy = lambda: B.BuildStepPage._busy(p); p._queue_run = lambda r: B.BuildStepPage._queue_run(p, r)
    return p, notes


def test_rebuild_during_a_build_is_queued_and_a_full_build_wins():
    busy = [True]; p, notes = page(busy)
    p._queue_run(B.StagesRun(to="lineup.adjust", publish=False)); p._queue_run(B.StagesRun())
    assert p._queued is not None and not getattr(p._queued, "to", None) and notes
    p._queue_run(B.StagesRun(to="lineup.adjust", publish=False))
    assert not getattr(p._queued, "to", None)


def test_the_queued_build_starts_when_the_run_ends():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([]); from PySide6.QtCore import QCoreApplication
    started = []
    q = B.StagesRun()
    p = NS(prog=NS(done=True, model=None), run_mine=NS(publish=False, done_text=lambda prog: "Built."), _stopped=False, _queued=q, stopping=False,
           _drop_host=lambda: None, _ensure_host=lambda **kw: None, _refresh_all=lambda: None, show_built=lambda: None,
           notice=lambda *a, **k: None, check=NS(forget_seen=lambda: None), running=lambda: False,
           start_run=lambda r: started.append(r))
    p._busy = lambda: False
    B.BuildStepPage._run_ended(p)
    QCoreApplication.processEvents()
    assert started == [q] and p._queued is None
