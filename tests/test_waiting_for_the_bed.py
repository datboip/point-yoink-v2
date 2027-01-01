# SPDX-License-Identifier: AGPL-3.0-or-later
"""A side scanned on a learned bed builds nothing until that bed is found, saves every frame meanwhile and says so; and
once it is found, what stands still under or beside the bed neither steers the tracker nor gets into the model.
Made-up depth, no scanner, no GPU."""
import glob, os, sys, tempfile, threading, time, types
from pathlib import Path
os.environ.setdefault('POINTYOINK_CONFIG', str(Path(tempfile.mkdtemp(prefix='pointyoink-wait-bed-')) / 'config.json'))
os.environ['POINTYOINK_NO_DEVICE'] = '1'
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('XMODIFIERS', '@im=none')
import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_replay_frame_size as made
from test_bed import random_map, rot3
import bed as B
from app2.scan import sources, ui_model
from app2.scan.still import StillThings, TURN_DEG
from app2.scan.tracking import PlaybackTracker

W, H = 640, 400
CAL = (500.0, 500.0, W / 2, H / 2)                           # the made-up calibration of test_replay_frame_size
TILT = np.radians(50.0)
N = np.array([0.0, -np.sin(TILT), -np.cos(TILT)]); C = np.array([0.0, 20.0, 460.0]); X0 = np.array([1.0, 0.0, 0.0])
U, V = np.meshgrid(np.arange(float(W)), np.arange(float(H)))
RAY = np.stack([(U - CAL[2]) / CAL[0], (V - CAL[3]) / CAL[1], np.ones_like(U)], -1)
DOTS = random_map(np.random.default_rng(5), n=30, rmax=88); RADIUS = 97.0


def at(height):
    """Every pixel's point on the plane this high over the bed: (mm along the ray, x, y, distance from the middle)."""
    t = (N @ (C + height * N)) / (RAY @ N); q = RAY * t[..., None] - C; y = np.cross(N, X0); return t, q @ X0, q @ y, np.hypot(q @ X0, q @ y)


def picture(turn=0.0, dots=True, lid=True, box=False, arm=False, drop=False, shift=0):
    """(depth, IR, {name: mask}): a round bed turned by `turn` deg with a block standing on it off its middle. lid: a wide still
    thing 40 mm under the bed. box: a still thing beside it, 15 mm over its plane. arm: the block reaches out past the
    bed's edge. drop: and hangs down there, 20 mm under the bed's plane. shift: everything this many pixels to the right."""
    a = np.radians(turn); at_ = {}; z = np.zeros((H, W)); ir = np.full((H, W), 12.0)
    def put(name, t, m): m = m & ((z == 0) | (t < z)); z[m] = t[m]; at_[name] = m; [np.logical_and(at_[k], ~m, out=at_[k]) for k in at_ if k != name]
    def turned(x, y): return np.cos(a) * x + np.sin(a) * y, np.cos(a) * y - np.sin(a) * x
    if lid: t, x, y, r = at(-40.0); put('lid', t, (np.abs(x) < 190) & (np.abs(y) < 150))
    if box: t, x, y, r = at(15.0); put('box', t, (x > 118) & (x < 175) & (np.abs(y) < 60))
    t, x, y, r = at(0.0); put('bed', t, r < RADIUS); bx, by = turned(x, y); ir[at_['bed']] = 25
    if dots:
        for m in DOTS: ir[at_['bed'] & (np.hypot(bx - m[0], by - m[1]) < 3.75)] = 235
    t, x, y, r = at(35.0); bx, by = turned(x, y); block = (np.abs(bx - 10) < 30) & (np.abs(by) < 18)
    if arm: block |= (bx > 10) & (bx < 150) & (np.abs(by) < 12)
    put('part', t, block); ir[at_['part']] = 70
    if drop:                                                # the arm slopes down past the edge, in one piece with it
        for h in np.arange(35.0, -20.5, -0.5): t, x, y, r = at(h); bx, by = turned(x, y); put('drop%g' % h, t, (np.abs(bx - (150 + (35 - h) * 1.6)) < 1.2) & (np.abs(by) < 12))
        at_['drop'] = np.logical_or.reduce([at_.pop(k) for k in list(at_) if k.startswith('drop')])
    if shift: z, ir = np.roll(z, shift, 1), np.roll(ir, shift, 1)      # the scanner has moved sideways
    return np.round(z * 10).astype(np.uint16), np.clip(ir + np.random.default_rng(int(turn * 10)).normal(0, 2, ir.shape), 0, 255).astype(np.uint8), at_


GEO = (N, float(-N @ C), C, RADIUS)


# ------------------------------------------------------------------------------------------------ still things alone
def seen(idx, mask): return np.isin(np.flatnonzero(mask), idx).mean()


def test_what_is_under_the_bed_goes_at_once_and_the_part_and_the_bed_stay():
    s = StillThings(CAL, W, H); d, _, at_ = picture(arm=True); gone, wait = s.look(d, GEO, 0.0)
    assert at_['lid'].sum() > 5000 and seen(gone, at_['lid']) == 1.0
    assert seen(gone, at_['part']) == 0 and seen(gone, at_['bed']) == 0 and len(wait) < 5      # the arm past the edge too


def test_a_part_hanging_down_past_the_edge_is_kept():
    """Where the scanner sees it joined to the part (its outline pixels under the bed's plane go, as they do in the tracker)."""
    for turn in (200.0, 220.0, 340.0):
        s = StillThings(CAL, W, H); d, _, at_ = picture(turn, arm=True, drop=True); gone, _ = s.look(d, GEO, turn)
        under = at_['drop'] & ((RAY * (d * 0.1)[..., None]) @ N + GEO[1] < -5)
        assert under.sum() > 500 and seen(gone, under) < 0.2 and seen(gone, at_['lid']) > 0.97, turn


def test_a_still_thing_beside_the_bed_goes_once_the_bed_has_turned():
    s = StillThings(CAL, W, H)
    for turn in np.arange(0, 41, 4.0):
        d, _, at_ = picture(turn, box=True); gone, wait = s.look(d, GEO, turn); assert at_['box'].sum() > 1000
        if turn < TURN_DEG: assert seen(gone, at_['box']) == 0 and seen(wait, at_['box']) > 0.9          # saved, but it may not steer
        else: assert seen(gone, at_['box']) > 0.99
        assert seen(np.concatenate([gone, wait]), at_['part']) == 0
    s = StillThings(CAL, W, H)                                      # a bed that does not turn: nothing says the box stands still
    for _ in range(8): gone, wait = s.look(d, GEO, 0.0)
    assert seen(gone, at_['box']) == 0
    gone, wait = s.look(d, GEO, None); assert seen(gone, at_['box']) == 0 and not len(wait)              # nor does a moved scanner


def test_the_bed_is_where_it_was_while_the_still_things_are():
    s = StillThings(CAL, W, H); d, _, _ = picture(0.0); assert s.same_place(d) is None
    s.look(d, GEO, 0.0); assert s.same_place(picture(60.0)[0]) is GEO
    assert s.same_place(np.roll(d, 25, 0)) is None and s.same_place(np.zeros_like(d)) is None


# -------------------------------------------------------------------------------------------------- a whole session
class Feed(sources.FrameSource):
    """A live scanner sending made-up pictures, each once the session has finished the one before."""
    live = True; kind = 'live'; label = 'Made-up scanner'
    def __init__(self): super().__init__(gain_fn=lambda g: None, led_fn=False); self.credit = threading.Semaphore(0); self.sink = None; self.seq = 0; self.t = time.monotonic()
    def start(self, sink): self.sink = sink
    def ack(self): self.credit.release()
    def stop(self): self.device.close()


class Keeps(PlaybackTracker):
    """The stand-in tracker, keeping every frame it was given."""
    def __init__(self, *a): super().__init__(*a); self.given = []
    def step(self, raw): self.given.append(raw.copy()); return super().step(raw)


class Scan:
    def __init__(self, root, bed):
        from app2.scan.session import ScanSession, ScanConfig
        from app2.scan.bed_adapter import ScannerBed
        root = str(root); proj = os.path.join(root, 'projects', 'ProjectLive01012026000000'); os.makedirs(os.path.join(proj, 'data')); self.proj = proj
        if bed is not None: bed.save(os.path.join(proj, 'bed.json')); B.write_project_profile(proj, bed)
        self.src = Feed(); self.trackers = []; self.status = []
        def make(cal, w, h): self.trackers.append(Keeps([np.eye(4)] * 1000, cal, w, h)); return self.trackers[-1]
        cfg = ScanConfig(os.path.dirname(proj), made.param_dir(root, W, H), project=proj, near=150, far=900, gain=4, auto_range=False, auto_gain=False,
                         below_bed=True, w=W, h=H, model='range', tracker_factory=make, release=lambda: None, view_launcher=lambda argv: None, save_color=False)
        cfg.far_param = cfg.param_dir
        self.s = ScanSession(cfg, self.src, self.emit, bed=ScannerBed()); self.s._warmed = True; self.s.start()
        end = time.monotonic() + 30
        while self.src.sink is None and time.monotonic() < end: time.sleep(.01)

    def emit(self, kind, p):
        if kind == 'status': self.status.append(p)

    def feed(self, turn, **kw):
        d, ir, at_ = picture(turn, **kw); self.src.seq += 1; self.src.t += .25; self.src.last_t = time.monotonic()
        self.src.sink(sources.Frame(self.src.t, d, ir, ir, self.src.seq)); assert self.src.credit.acquire(timeout=30)
        end = time.monotonic() + 10
        while self.s.bed._pending and time.monotonic() < end: time.sleep(.005)
        return at_

    def do(self, fn):
        ran = threading.Event(); out = []
        def run(): out.append(fn()); ran.set()
        self.s._post(run); assert ran.wait(30); return out[0]

    @property
    def given(self): return [g for t in self.trackers for g in t.given]
    def files(self): return len(glob.glob(os.path.join(self.proj, 'data', '*', 'cache', '*.dph')))
    def close(self): self.s.close(); assert self.s.closed.wait(60)


def learned(**kw):
    dots = np.column_stack([DOTS, np.full(len(DOTS), 50), np.full(len(DOTS), .3)])
    return B.BedModel(dots=dots, radius_mm=RADIUS, dot_diam_mm=7.5, self_ambiguity=.2, name='Mat', **kw)


@pytest.fixture
def scan(tmp_path):
    all_ = []
    def make(bed): all_.append(Scan(tmp_path, bed)); return all_[-1]
    yield make
    for x in all_: x.s.closed.is_set() or x.close()


def test_nothing_is_built_before_the_bed_is_found_and_then_only_what_stands_on_it(scan):
    x = scan(learned()); x.feed(0, dots=False); x.s.toggle_scan()
    for k in range(12): x.feed(2.0 * k, dots=False)
    side, st = x.do(lambda: (x.s.picked, x.s._state()))
    assert not x.given and side.frames == 12 and not side.entries and side.lost == 0 and x.files() == 12     # saved, not built, not "lost"
    assert not st.any_frames                                                       # nothing to build yet
    v = x.status[-1]; assert v.note == 'Waiting for the bed' and v.banner[0] == 'warn' and 'Waiting for the bed' in v.banner[1] and 'Freehand' in v.banner[2]
    for k in range(12, 24): at_ = x.feed(2.0 * k)
    assert len(x.given) >= 7 and x.files() == 24 and x.do(lambda: x.s.bed.found(side))
    for g in x.given: h = (RAY * (g * 0.1)[..., None]) @ N + GEO[1]; assert (h[g > 0] > -4).all() and (g > 0).sum() > 3000      # no lid, but the bed and the part
    assert not (x.status[-1].banner or ()) and x.status[-1].note != 'Waiting for the bed'
    assert [s['ok'] for s in side.stamps][:12] == [False] * 12 and all(s['waiting'] for s in side.stamps[:12]) and side.stamps[-1]['ok'] and 'waiting' not in side.stamps[-1]


def test_a_pause_while_waiting_keeps_the_side_and_its_frames(scan):
    x = scan(learned()); x.feed(0, dots=False); x.s.toggle_scan(); [x.feed(k, dots=False) for k in range(5)]; x.s.toggle_scan()
    side = x.do(lambda: x.s.picked); assert side is not None and side.frames == 5 and x.files() == 5
    from app2.scan.bedhook import FREEHAND
    x.do(lambda: x.s._pick_bed(FREEHAND)); x.s.toggle_scan(); x.feed(6, dots=False); x.feed(7, dots=False)
    assert x.do(lambda: x.s.picked) is side and len(side.entries) == 2 and len(x.given) == 2                 # Freehand: whatever is in view, as before


def test_a_side_left_without_its_bed_leaves_its_frames_on_the_disk(scan):
    x = scan(learned()); x.feed(0, dots=False); x.s.toggle_scan(); [x.feed(k, dots=False) for k in range(4)]; x.close()
    assert x.files() == 4 and not x.s.project.sides


@pytest.mark.parametrize('kind', ['none', 'provisional'])
def test_with_no_bed_picked_it_scans_as_before(scan, kind):
    x = scan(None if kind == 'none' else learned(provisional=True)); x.feed(0, dots=False); x.s.toggle_scan(); [x.feed(k, dots=False) for k in range(4)]
    assert len(x.given) == 4 and (x.given[0] == picture(0, dots=False)[0]).all()


def test_a_bed_lost_midway_goes_on_as_before(scan):
    x = scan(learned()); x.feed(0); x.s.toggle_scan(); [x.feed(2.0 * k) for k in range(10)]; n = len(x.given); assert n >= 5
    for k in range(10, 16): x.feed(2.0 * k, dots=False)
    assert len(x.given) == n + 6 and 'Waiting' not in (x.status[-1].note or '')




def test_a_moving_scanner_is_asked_to_hold_still_and_then_the_side_starts(scan):
    """All dots are in view, but each frame shows the bed somewhere else: more dots would not help, standing still does."""
    x = scan(learned()); x.feed(0); x.s.toggle_scan()
    for k in range(12): x.feed(2.0 * k, shift=9 * (k - 6))                                  # about 8 mm a frame
    v = x.status[-1]; assert not x.given and 'moving' in v.banner[1] and 'Hold the scanner still' in v.banner[2] and 'Freehand' in v.banner[2]
    for k in range(12, 18): x.feed(2.0 * k, shift=45)
    assert x.given and not (x.status[-1].banner or ())


def test_the_wrong_bed_picked_is_said_on_the_page_while_its_dots_are_in_view(scan):
    other = random_map(np.random.default_rng(77), n=30, rmax=88)
    x = scan(B.BedModel(dots=np.column_stack([other, np.full(30, 50), np.full(30, .3)]), radius_mm=RADIUS, dot_diam_mm=7.5, self_ambiguity=.2, name='Mat'))
    x.feed(0); x.s.toggle_scan(); [x.feed(2.0 * k) for k in range(12)]
    v = x.status[-1]; assert not x.given and 'do not match the bed Mat' in v.banner[1] and 'pick the bed that is on the table' in v.banner[2] and 'Freehand' in v.banner[2]
    for k in range(12, 16): x.feed(2.0 * k, dots=False)                                      # no dots any more: that comes first
    assert 'Keep some bed dots in view' in x.status[-1].banner[2]
