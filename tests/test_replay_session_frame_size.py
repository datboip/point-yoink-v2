"""A session takes only frames of the size it was opened for. A replay plays every side at its own size, so a side made
by another scanner than the session's calibration is for (or a project whose sides differ) hands the session frames
that do not fit: they are left out and that is said once, and nothing of them is recorded. Made-up projects, no scanner,
no GPU: PlaybackTracker stands in for the CUDA tracker (the pattern of test_app2_scan_rewind)."""
import glob, json, os, sys, tempfile, threading
from pathlib import Path
os.environ['POINTYOINK_CONFIG'] = str(Path(tempfile.mkdtemp(prefix='pointyoink-replay-size-')) / 'config.json')
os.environ['POINTYOINK_NO_DEVICE'] = '1'
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('XMODIFIERS', '@im=none')
import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_replay_frame_size as made
from app2.scan.tracking import PlaybackTracker

N = 8


def replayed(root, sizes, session_size=None):
    """A made-up project with one side per size, replayed in lockstep into a session with Start pressed at the first
    frame. The session is opened as the app opens a replay: for the calibration of the first replayed side, at the size
    the app takes from it (`session_size` to say another). Returns what happened, read after the session closed."""
    import app2.__main__ as main
    from app2.scan.session import ScanSession, ScanConfig
    from app2.scan.sources import ReplaySource
    root = str(root); proj = os.path.join(root, 'src', 'ProjectLive01012026000000')
    for no, (w, h) in enumerate(sizes): made.add_side(proj, root, w, h, no=no, n=N)
    src = ReplaySource(proj, lockstep=True); param = os.path.join(src.folders[0], 'param')
    w, h = session_size or main.depth_size(param); events = []; shapes = []
    src.on_before = lambda meta: s.toggle_scan() if meta['k'] == 0 else None
    cfg = ScanConfig(os.path.join(root, 'projects'), param, auto_range=False, below_bed=False, w=w, h=h,
                     tracker_factory=lambda cal, w, h: PlaybackTracker([np.eye(4)] * (N * len(sizes)), cal, w, h),
                     release=lambda: None, view_launcher=lambda argv: None)
    s = ScanSession(cfg, src, lambda kind, payload: events.append((kind, payload)))
    taken = s._on_frame
    def on_frame(fr): shapes.append(fr.depth.shape); taken(fr)
    s._on_frame = on_frame                                                              # every frame the source hands the session
    s.start()
    try:
        assert src.done.wait(60), 'the replay did not finish: %d of %d frames went out' % (src.sent, len(src.plan))
        ran = threading.Event(); s._post(ran.set); assert ran.wait(30)                 # every command sent so far has run
    finally: s.close(); assert s.closed.wait(60)
    sides = []
    for dph in sorted(glob.glob(os.path.join(root, 'projects', '*', 'data', '*', 'cache', '*.dph'))):
        side = os.path.dirname(os.path.dirname(dph))
        with open(os.path.join(side, 'property.rvproj')) as f: named = json.load(f)['scan_param']
        sides.append((os.path.basename(side), os.path.getsize(dph) // 2, os.path.getsize(dph[:-4] + '.irl'), named.get('depth_width'), named.get('depth_height')))
    return dict(session=(w, h), sent=src.sent, handed=shapes, files=sides, left_out=[p for kind, p in events if kind == 'log' and 'left out a frame' in p],
                errors=[p for kind, p in events if kind == 'error'], misfits=s._misfits)


def test_a_side_of_another_size_is_not_recorded(tmp_path):
    """A 640x480 side has no scanner profile, so the app opens its replay as an 800x600 session."""
    r = replayed(tmp_path, [(640, 480)])
    assert r['session'] == made.MIRACO_SIZE and r['sent'] == N and r['handed'] == [(480, 640)] * N    # the replay still plays the side at its own size
    assert r['files'] == [] and r['misfits'] == N and not r['errors']                  # none of it reaches a side
    assert len(r['left_out']) == 1 and '640 x 480' in r['left_out'][0] and '800 x 600' in r['left_out'][0]   # said once


def test_of_sides_of_two_sizes_only_the_session_s_own_is_recorded(tmp_path):
    r = replayed(tmp_path, [made.MIRACO_SIZE, (640, 400)])
    assert r['session'] == made.MIRACO_SIZE and r['sent'] == 2 * N and r['handed'] == [(600, 800)] * N + [(400, 640)] * N
    names = {f[0] for f in r['files']}; assert len(names) == 1 and len(r['files']) == N    # one side, the frames that fit
    assert {f[1:] for f in r['files']} == {(800 * 600, 800 * 600, 800, 600)}             # every file the size the side names
    assert r['misfits'] == N and len(r['left_out']) == 1 and '640 x 400' in r['left_out'][0] and not r['errors']


@pytest.mark.parametrize('w,h', [(640, 400), (640, 512), made.MIRACO_SIZE])      # a RANGE, an INSPIRE 2, a MIRACO
def test_a_side_of_the_session_s_size_is_recorded_whole(tmp_path, w, h):
    r = replayed(tmp_path, [(w, h)])
    assert r['session'] == (w, h) and r['sent'] == N and r['misfits'] == 0 and not r['left_out'] and not r['errors']
    assert len(r['files']) == N and {f[1:] for f in r['files']} == {(w * h, w * h, w, h)}


def test_a_session_opened_for_the_side_s_own_size_takes_it(tmp_path):
    """The size is the session's to say: opened for 640x512, the same side is recorded as it is."""
    r = replayed(tmp_path, [(640, 512)], session_size=(640, 512))
    assert r['misfits'] == 0 and not r['left_out'] and len(r['files']) == N and {f[1:] for f in r['files']} == {(640 * 512, 640 * 512, 640, 512)}
