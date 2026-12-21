"""Before a side: bed dots in view that never fit the picked bed are said on the hint line (pick another bed or Learn bed),
not 'no bed dots seen'; a later match takes the warning back."""
from types import SimpleNamespace as NS
from test_round25_camera import session, frame


def _bed(name='Round dot mat', n=40): return NS(learning=False, bed=[0] * n, freehand=False, profile_name=name)


def _rows(dots, k=4): return [dict(near=dict(dots=dots), far=dict(dots=dots)) for _ in range(k)]


def test_dots_that_do_not_match_warn_on_the_hint_line(monkeypatch):
    s, sig = session(monkeypatch); s.bed = _bed(); s.build_msg = None
    s.mode_detector.result = dict(mode=None, state='uncertain', votes=dict(near=0, far=0), frames=_rows(18))
    s._check_camera_mode(frame(1))
    assert s.mode_notice.startswith('18 bed dots in view, but none match the bed Round dot mat')
    assert 'Learn bed' in s.build_msg and s.build_msg == s.mode_notice


def test_few_dots_keep_the_old_notice_and_hint(monkeypatch):
    s, sig = session(monkeypatch); s.bed = _bed(); s.build_msg = None
    s.mode_detector.result = dict(mode=None, state='uncertain', votes=dict(near=0, far=0), frames=_rows(2))
    s._check_camera_mode(frame(1))
    assert 'no bed dots seen' in s.mode_notice and s.build_msg is None


def test_no_learned_bed_or_a_build_message_is_left_alone(monkeypatch):
    s, sig = session(monkeypatch); s.bed = _bed(n=0); s.build_msg = None
    s.mode_detector.result = dict(mode=None, state='uncertain', votes=dict(near=0, far=0), frames=_rows(18))
    s._check_camera_mode(frame(1)); assert s.build_msg is None
    s, sig = session(monkeypatch); s.bed = _bed(); s.build_msg = 'Model built in 12 s.'
    s.mode_detector.result = dict(mode=None, state='uncertain', votes=dict(near=0, far=0), frames=_rows(18))
    s._check_camera_mode(frame(1)); assert s.build_msg == 'Model built in 12 s.'


def test_a_match_takes_the_warning_back(monkeypatch):
    s, sig = session(monkeypatch); s.bed = _bed(); s.build_msg = None; s.picked = None
    s.mode_detector.result = dict(mode=None, state='uncertain', votes=dict(near=0, far=0), frames=_rows(18))
    s._check_camera_mode(frame(1)); assert s.build_msg
    s._refine_overlay = lambda *a: None
    s.mode_detector.result = dict(mode='near', state='matched', votes=dict(near=3, far=0),
                                  frames=[{'_signature': dict(sig), 'near': dict(inliers=12, rms_mm=.2, dots=18)}])
    s._check_camera_mode(frame(2)); assert s.build_msg is None
