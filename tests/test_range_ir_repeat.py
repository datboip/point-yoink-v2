# SPDX-License-Identifier: AGPL-3.0-or-later
"""A RANGE sends new IR only every other frame. A frame whose IR repeats the last one is told apart, so the table dots
are not read from an old picture next to new depth (the turn lagged and caught up every other frame, 2026-11-27)."""
import types
import numpy as np
from app2.scan.session import ScanSession


def _session(model):
    s = ScanSession.__new__(ScanSession); s.cfg = types.SimpleNamespace(model=model); return s


def _frame(ir): return types.SimpleNamespace(irl=ir)


def test_range_repeated_ir_is_stale_and_new_ir_is_not():
    s = _session("range"); a = np.full((400, 640), 7, np.uint8); b = a.copy(); b[5, 5] = 8
    assert [s._ir_repeat(_frame(x)) for x in (a, a.copy(), b, b.copy(), a)] == [False, True, False, True, False]


def test_reused_buffer_is_compared_by_content_not_identity():
    s = _session("range"); buf = np.zeros((400, 640), np.uint8)
    assert s._ir_repeat(_frame(buf)) is False
    buf[0, 0] = 1                                                     # the same array, new content
    assert s._ir_repeat(_frame(buf)) is False


def test_miraco_frames_are_never_stale():
    s = _session("miraco"); a = np.zeros((600, 800), np.uint8)
    assert not s._ir_repeat(_frame(a)) and not s._ir_repeat(_frame(a))


def test_range_dots_only_place_lost_frames_not_every_few_frames():
    from app2.scan.bed_adapter import ScannerBed as BedAdapter
    calls = []
    sb = types.SimpleNamespace(hint_pose=lambda *a: calls.append("look") or np.eye(4), last_hint_quality=None)
    st = types.SimpleNamespace(off_pass=None, hint_t=-99.0, sb=sb, pose_guide=None)
    side = types.SimpleNamespace(bed=st, ps=0, idx=40, scan_profile=dict(mode="far"))
    tracker = types.SimpleNamespace(hint=lambda T, **k: calls.append("hint"))
    a = BedAdapter.__new__(BedAdapter); a.cal = None
    a.before_step(side, None, None, tracker, dict(ok=True), t=10.0)          # the MIRACO pacing: a look every 0.3 s
    assert calls == ["look", "hint"]
    calls.clear(); a.hint_rest_s = None                                    # a RANGE
    for t in (20.0, 21.0, 22.0): a.before_step(side, None, None, tracker, dict(ok=True), t=t)
    assert calls == []
    a.before_step(side, None, None, tracker, dict(ok=False), t=23.0)       # a lost frame still gets the dots
    assert calls == ["look", "hint"]
