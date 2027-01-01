# SPDX-License-Identifier: AGPL-3.0-or-later
"""With Auto range off, the Range the user set is the Range a side records with, from Start and the first frame on, for
every scanner the app scans with. With Auto range on, the first frame of a Distance scan side still opens the Range to
what it measures, exactly as it did. A frame with no depth never changes the Range, Auto on or off.

Made-up projects replayed in lockstep, no scanner, no GPU: PlaybackTracker stands in for the CUDA tracker (the pattern
of test_replay_session_frame_size)."""
import glob, os, sys, tempfile, threading
from pathlib import Path
os.environ['POINTYOINK_CONFIG'] = str(Path(tempfile.mkdtemp(prefix='pointyoink-range-kept-')) / 'config.json')
os.environ['POINTYOINK_NO_DEVICE'] = '1'
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('XMODIFIERS', '@im=none')
import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_replay_frame_size as made
from app2.scan import fmt, profiles, scan_mode
from app2.scan.assist import AutoRange
from app2.scan.tracking import LIVE_MAX_DEPTH_MM, PlaybackTracker

N = 8
SET = (200, 300)                                         # the Range set by hand
MODELS = sorted(profiles.PROFILES)                       # every scanner profile there is


@pytest.fixture(autouse=True)
def guides_back_on_the_default_scanner():
    """A session names its scanner to the distance guides for the whole program: put it back for the tests after these."""
    yield
    from app2.scan import range_guide; range_guide.use(profiles.DEFAULT.id)


def scene(w, h, empty=False):
    """A depth picture (0.1 mm): a part 250 mm away in the middle, a table and a wall behind it out to 440 mm. Measured
    by Auto range it asks for about 200 to 480 mm, so it would open a 200 to 300 mm Range. empty: no depth at all."""
    d = np.zeros((h, w), np.uint16)
    if empty: return d
    d[:] = 4400; d[h // 4: h * 3 // 4, w // 4: w * 3 // 4] = 3500; d[h * 3 // 8: h * 5 // 8, w * 3 // 8: w * 5 // 8] = 2500
    return d


def far_side(proj, root, w, h, empty=0):
    """One saved Distance scan side of N frames at w x h, the first `empty` of them without depth."""
    os.makedirs(os.path.join(proj, 'data'), exist_ok=True)
    folder = fmt.new_side_folder(proj, made.param_dir(root, w, h), w, h)
    cache = os.path.join(folder, 'cache'); stamps, entries = [], []
    for k in range(N):
        name = fmt.frame_name(0, k)
        fmt.write_frame(cache, name, scene(w, h, k < empty), np.full((h, w), 90, np.uint8), np.eye(4), irr=np.full((h, w), 90, np.uint8))
        stamps.append(dict(frame=name, t=float(k), ok=True, fit=.9, rmse=.5, reloc=False, near=100, far=450, led=False, gain=4, hinted=False))
        entries.append((0, k, np.eye(4)))
    fmt.write_side_report(cache, entries, stamps)
    scan_mode.write(folder, dict(mode='far', near=100, far=450, hardware_switch=False))     # replayed through the Distance scan camera
    return folder


def scanned(root, model, auto, empty=0, lost=False):
    """A made-up side replayed into a session opened for `model` with the Range set to SET and Auto range on or off;
    Start is pressed before the first frame. Returns the Range the session held before each frame and at the end, the
    Range each recorded frame was stamped with, and the Range the new side's own file names. lost: the frames without
    depth are not tracked, as the real tracker does it (track.Tracker.step: nothing to start the model from yet)."""
    from app2.scan.session import ScanSession, ScanConfig
    from app2.scan.sources import ReplaySource
    root = str(root); w, h = profiles.get(model).size
    proj = os.path.join(root, 'src', 'ProjectLive01012026000000'); far_side(proj, root, w, h, empty)
    held = []
    def tracker(cal, w, h):
        t = PlaybackTracker([np.eye(4)] * N, cal, w, h); step = t.step
        def real(raw):
            if not t.fused and not raw.any(): t.poses.insert(t.k, None)
            return step(raw)
        if lost: t.step = real
        return t
    def before(meta):
        if meta['k'] == 0: s.toggle_scan()
        ran = threading.Event(); s._post(ran.set); assert ran.wait(30)       # Start and the frame before this one are done
        held.append((s.near, s.far))
    src = ReplaySource(proj, lockstep=True, on_before=before); param = os.path.join(src.folders[0], 'param')
    cfg = ScanConfig(os.path.join(root, 'projects'), param, near=SET[0], far=SET[1], gain=4, auto_range=auto, auto_gain=False,
                     below_bed=False, w=w, h=h, model=model,
                     tracker_factory=tracker,
                     release=lambda: None, view_launcher=lambda argv: None)
    cfg.far_param = param                                 # a MIRACO's Distance scan camera is set up
    s = ScanSession(cfg, src, lambda kind, payload: None)
    assert s.scan_mode == 'far'
    s.start()
    try:
        assert src.done.wait(60), 'the replay did not finish: %d of %d frames went out' % (src.sent, len(src.plan))
        ran = threading.Event(); s._post(ran.set); assert ran.wait(30)
        held.append((s.near, s.far))
    finally: s.close(); assert s.closed.wait(60)
    sides = glob.glob(os.path.join(root, 'projects', '*', 'data', '*'))
    assert len(sides) == 1
    stamps = fmt.read_side(sides[0])[1]; named = scan_mode.read(sides[0])
    return dict(held=held, stamped=[(int(x['near']), int(x['far'])) for x in stamps], named=(named.get('near'), named.get('far')), profile=named)


def plain_profile_range(depth, near, far):
    """The Range the first frame of a Distance scan side opened to before Auto range off was honored, kept here as it
    was: Auto range's own measure of the frame, never narrower than the Range in use."""
    rng = AutoRange().update(np.asarray(depth))
    if not rng: return int(near), int(far)
    return min(int(near), rng[0]), min(int(LIVE_MAX_DEPTH_MM), max(int(far), rng[1]))


# ------------------------------------------------------------------------------------------- the side's first measure
@pytest.mark.parametrize('model', MODELS)
def test_the_first_measure_keeps_a_range_set_by_hand(model):
    w, h = profiles.get(model).size; cal = (500.0, 500.0, w / 2, h / 2); d = scene(w, h)
    kept = scan_mode.profile('far', cal, d, *SET, widen=False)
    assert (kept['near'], kept['far']) == SET
    opened = scan_mode.profile('far', cal, d, *SET)
    assert (opened['near'], opened['far']) == plain_profile_range(d, *SET)
    if (w, h) == (800, 600): assert opened['far'] > SET[1]     # the made-up scene does ask for more, so the check above means something
    # what is measured for the build is the same either way
    assert {k: v for k, v in kept.items() if k not in ('near', 'far')} == {k: v for k, v in opened.items() if k not in ('near', 'far')}
    assert kept['distance_mm'] > 0 and kept['voxel_mm'] > 0


@pytest.mark.parametrize('widen', (True, False))
@pytest.mark.parametrize('model', MODELS)
def test_a_frame_with_no_depth_never_changes_the_range(model, widen):
    w, h = profiles.get(model).size; cal = (500.0, 500.0, w / 2, h / 2)
    got = scan_mode.profile('far', cal, scene(w, h, empty=True), *SET, widen=widen)
    assert (got['near'], got['far']) == SET and 'distance_mm' not in got and 'voxel_mm' not in got


def test_up_close_is_untouched():
    assert scan_mode.profile('near', (500.0, 500.0, 400, 300), scene(800, 600), *SET, widen=False) == dict(mode='near', near=200, far=300, hardware_switch=False)
    assert scan_mode.profile('near', (500.0, 500.0, 400, 300), scene(800, 600), *SET) == dict(mode='near', near=200, far=300, hardware_switch=False)


# ------------------------------------------------------------------------------------------------- a whole first side
@pytest.mark.parametrize('model', MODELS)
def test_auto_off_keeps_the_set_range_at_start_and_on_every_frame(tmp_path, model):
    r = scanned(tmp_path, model, auto=False)
    assert r['held'] == [SET] * (N + 1), r['held']             # before Start's first frame, after each frame, at the end
    assert r['stamped'] == [SET] * N                           # every frame was recorded with it
    assert r['named'] == SET and r['profile'].get('distance_mm')     # and the side's own file names it, with its measure


@pytest.mark.parametrize('model', MODELS)
def test_auto_on_still_opens_the_range_to_what_the_first_frame_shows(tmp_path, model):
    r = scanned(tmp_path, model, auto=True)
    assert r['held'][0] == SET                                 # nothing moves before a frame is seen
    assert all(far > SET[1] for near, far in r['held'][1:]), r['held']
    assert all(far > SET[1] for near, far in r['stamped'])


@pytest.mark.parametrize('auto', (False, True))
@pytest.mark.parametrize('model', MODELS)
def test_frames_with_no_depth_at_the_start_never_open_the_range(tmp_path, model, auto):
    empty = 3; r = scanned(tmp_path, model, auto=auto, empty=empty)
    assert r['held'][:empty + 1] == [SET] * (empty + 1), r['held']      # through every frame without depth
    assert all(far < LIVE_MAX_DEPTH_MM for near, far in r['held'] + r['stamped'])
    if not auto: assert r['held'] == [SET] * (N + 1) and r['stamped'] == [SET] * N


@pytest.mark.parametrize('auto', (False, True))
@pytest.mark.parametrize('model', MODELS)
def test_a_side_whose_first_recorded_frames_have_no_depth_is_still_measured(tmp_path, model, auto):
    empty = 3; r = scanned(tmp_path, model, auto=auto, empty=empty, lost=True)
    assert len(r['stamped']) == N and r['profile'].get('distance_mm') and r['profile'].get('voxel_mm')
    assert r['held'][:empty + 1] == [SET] * (empty + 1)                       # nothing moves before depth is seen
    if auto: assert all(far > SET[1] for near, far in r['stamped'][empty:])    # then it opens, as on a side that starts with depth
    else: assert r['stamped'] == [SET] * N
