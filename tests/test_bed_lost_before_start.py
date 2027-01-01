# SPDX-License-Identifier: AGPL-3.0-or-later
"""A learned bed that is not in the picture before Start: everything in view is not the part. The page says it is
finding the bed (no part box, no part distance), Auto range keeps the Range it had with the bed, and both come back
with the bed. A session with no learned bed frames whatever is in view, as before. While a side records, a bed that was
only held from an earlier look is never used.

Made-up frames with made-up times, so nothing here waits on the clock. No scanner, no GPU."""
import os, sys, tempfile, threading, time, types
from pathlib import Path
os.environ.setdefault('POINTYOINK_CONFIG', str(Path(tempfile.mkdtemp(prefix='pointyoink-bed-lost-')) / 'config.json'))
os.environ['POINTYOINK_NO_DEVICE'] = '1'
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('XMODIFIERS', '@im=none')
import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_replay_frame_size as made
from app2.scan import profiles, sources
from app2.scan.preview import Composer
from app2.scan.session_framing import FramingSession
from app2.scan.tracking import PlaybackTracker

W, H = 640, 400
CAL = (500.0, 500.0, W / 2, H / 2)                           # the made-up calibration of test_replay_frame_size
TILT = np.radians(10.0)                                      # the camera looks 10 degrees above the bed's surface
N = np.array([0.0, -np.cos(TILT), -np.sin(TILT)])            # up from the bed
CENTER = np.array([0.0, 60.0, 450.0]); RADIUS = 60.0
GEO = (N, float(-N @ CENTER), CENTER, RADIUS)
WALL_MM = 634.0; PART_MM = 440.0
STEP = 0.25                                                  # made-up seconds between frames
LOST_FRAMES = int(4 * Composer.COVER_S / STEP)               # the bed out of the picture for four hold windows


def scene_depth():
    """Depth (0.1 mm): a round bed, a 60 mm wide and 100 mm tall face standing on it at 440 mm, a wall at 634 mm."""
    v, u = np.mgrid[:H, :W]; x = (u - CAL[2]) / CAL[0]; y = (v - CAL[3]) / CAL[1]
    z = np.full(u.shape, WALL_MM)
    den = N[0] * x + N[1] * y + N[2]
    with np.errstate(divide='ignore', invalid='ignore'): zb = -GEO[1] / den
    P = np.dstack([x * zb, y * zb, zb]); on = (zb > 0) & (np.linalg.norm(P - CENTER, axis=2) <= RADIUS)
    z[on] = zb[on]
    foot_y = (-GEO[1] - N[2] * PART_MM) / N[1]
    face = (np.abs(x * PART_MM) <= 30) & (y * PART_MM <= foot_y) & (y * PART_MM >= foot_y - 100)
    z[face] = PART_MM
    return np.round(z * 10).astype(np.uint16)


DEPTH = scene_depth(); IR = np.full((H, W), 60, np.uint8)
SEEN = dict(bed_seen=True, placed=True, geo=GEO, rim=None)
MODEL = types.SimpleNamespace(name='a learned bed')


@pytest.fixture(autouse=True)
def guides_back_on_the_default_scanner():
    yield
    from app2.scan import range_guide; range_guide.use(profiles.DEFAULT.id)


# ------------------------------------------------------------------------------------------------ the framing alone
class Page(FramingSession):
    """The framing half of a session, fed by hand: look(t, bed) is one frame at made-up time t with or without the bed."""
    def __init__(self, model=MODEL, recording=False):
        self.bed = types.SimpleNamespace(bed=model, learning=False); self.recording = recording
        self.cal = CAL; self.near, self.far = 400, 500; self.scan_mode = 'near'; self.source = types.SimpleNamespace(kind='live')
        self._bed_live = None; self.t = 0.0

    def look(self, live, steps=1):
        for _ in range(steps):
            self.t += STEP; self._bed_live = live
            fr = types.SimpleNamespace(depth=DEPTH, irl=IR, t=self.t)
            scene = self._measure_scene(fr); self._update_scene(fr, scene)
        return self.framing_view, self.range_guide


def whole_view(rect): return rect is not None and rect[2] - rect[0] > W * .8


def test_a_learned_bed_out_of_the_picture_is_being_found_and_the_view_is_not_the_part():
    p = Page(); view, guide = p.look(SEEN, 4)
    assert view['source'] == 'part' and not view['finding_bed'] and view['rect'][2] - view['rect'][0] < 120
    assert abs(guide['center_mm'] - PART_MM) < 3 and not guide.get('finding_bed')
    for k in range(LOST_FRAMES):
        view, guide = p.look(None)
        assert view['finding_bed'] and view['rect'] is None and view['hint'].startswith('Finding the bed'), k
        assert guide['finding_bed'], k
    view, guide = p.look(SEEN)                              # the bed is back: so is the part, on that frame
    assert view['source'] == 'part' and not view['finding_bed'] and view['rect'][2] - view['rect'][0] < 120
    assert view['hint'] != 'Finding the bed' and not guide.get('finding_bed') and abs(guide['center_mm'] - PART_MM) < 3


def test_a_learned_bed_never_found_is_being_found_too():
    p = Page(); view, guide = p.look(None, 4)
    assert view['finding_bed'] and view['rect'] is None and view['hint'] == 'Finding the bed' and guide['finding_bed']


def test_with_no_learned_bed_the_view_is_framed_as_before():
    p = Page(model=None); p._overlay_last = GEO; p.look(None, 4)      # a side's own bed, found while it recorded
    p._overlay_last = None; p._last_framing_geo = None
    for k in range(LOST_FRAMES):
        view, guide = p.look(None)
        assert view['source'] == 'coverage' and not view['finding_bed'] and whole_view(view['rect']), k
        assert view['hint'] != 'Finding the bed' and not guide.get('finding_bed') and guide['center_mm'] is not None, k
    fresh = Page(model=None); view, guide = fresh.look(None, 4)       # and before any bed: as it always was
    assert view['finding_bed'] and view['rect'] is None and not guide.get('finding_bed')


def test_a_freehand_project_is_framed_as_before():
    p = Page(); p.bed.freehand = True; p._overlay_last = GEO; p.look(None, 4)
    p._overlay_last = None; p._last_framing_geo = None
    view, guide = p.look(None, LOST_FRAMES)
    assert not view['finding_bed'] and whole_view(view['rect']) and not guide.get('finding_bed')


def test_while_a_side_records_nothing_changes():
    p = Page(); p.look(SEEN, 4); p.recording = True
    view, guide = p.look(None, LOST_FRAMES)
    assert not view['finding_bed'] and not guide.get('finding_bed')


# ---------------------------------------------------------------------------------------------- the held bed
HELD = dict(bed_seen=False, placed=True, geo=GEO, rim=None)
OWN = (N, GEO[1] + 5.0, CENTER, RADIUS)                      # the recording side's own bed


def test_a_held_bed_is_used_before_start_only():
    p = Page(); p._bed_live = HELD
    assert p._frame_geometry() is GEO
    p.recording = True
    assert p._frame_geometry() is None                      # recording: a bed is one seen in this look, or the side's own
    p._overlay_last = OWN
    assert p._frame_geometry() is OWN
    p._bed_live = SEEN
    assert p._frame_geometry() is GEO
    p.recording = False; p._bed_live = HELD
    assert p._frame_geometry() is GEO


# ------------------------------------------------------------------------------------------------ the distance bar
def test_the_distance_bar_says_finding_the_bed_and_names_no_part():
    from PySide6.QtWidgets import QApplication
    from app2.qt.widgets import DistanceBar
    app = QApplication.instance() or QApplication([])
    bar = DistanceBar(); bar.resize(600, bar.sizeHint().height())
    guide = dict(center_mm=634, zones=[], working_range=[100, 1000], edges=[100, 1000], counts=[1])
    bar.set_guide(guide, (320, 645), (0, 1000))
    assert bar.text_layout()['distance'][0].startswith('Part 634 mm')
    bar.set_guide(dict(guide, finding_bed=True), (320, 645), (0, 1000))
    text = bar.text_layout()['distance'][0]
    assert text == 'Finding the bed' and 'Finding the bed' in bar.toolTip() and 'Part 634' not in bar.toolTip()
    import shiboken6; bar.close(); shiboken6.delete(bar)     # here and now: with its timer running it must not go on another thread


# -------------------------------------------------------------------------------------------------- a whole session
class MadeUp(sources.FrameSource):
    """A live scanner that sends the made-up scene: feed(n) hands the session n frames, each when the session has
    finished the one before, STEP made-up seconds apart."""
    live = True; kind = 'live'; label = 'Made-up scanner'

    def __init__(self):
        super().__init__(gain_fn=lambda g: None, led_fn=False)
        self.credit = threading.Semaphore(0); self.sink = None; self.seq = 0; self.t = time.monotonic()

    def start(self, sink): self.sink = sink
    def ack(self): self.credit.release()
    def stop(self): self.device.close()

    def feed(self, n):
        for _ in range(n):
            self.seq += 1; self.t += STEP; self.last_t = time.monotonic()
            self.sink(sources.Frame(self.t, DEPTH, IR, IR, self.seq))
            assert self.credit.acquire(timeout=30), 'the session did not finish frame %d' % self.seq


class Scan:
    """A session with Auto range on. `live` is what its look for the learned bed answers on the next frames."""
    def __init__(self, root, model=MODEL):
        from app2.scan.session import ScanSession, ScanConfig
        root = str(root); self.src = MadeUp(); self.live = None
        cfg = ScanConfig(os.path.join(root, 'projects'), made.param_dir(root, W, H), near=150, far=900, gain=4, auto_range=True,
                         auto_gain=False, below_bed=False, w=W, h=H, model='range',
                         tracker_factory=lambda cal, w, h: PlaybackTracker([None] * 10000, cal, w, h),
                         release=lambda: None, view_launcher=lambda argv: None)
        cfg.far_param = cfg.param_dir
        self.s = s = ScanSession(cfg, self.src, lambda kind, payload: None)
        s._warmed = True
        s.bed.bed = model                                  # the learned bed in use, and what looking for it finds
        s._update_bed_observation = lambda fr: setattr(s, '_bed_live', self.live)
        s.start()
        end = time.monotonic() + 30
        while self.src.sink is None and time.monotonic() < end: time.sleep(.01)
        assert self.src.sink is not None

    def feed(self, n, live):
        self.live = live; self.src.feed(n)
        out = []; ran = threading.Event()
        def read(): out.append(((self.s.near, self.s.far), self.s._state())); ran.set()
        self.s._post(read); assert ran.wait(30); return out[0]

    def close(self): self.s.close(); assert self.s.closed.wait(60)


@pytest.fixture
def scan(tmp_path):
    made_scans = []
    def make(**kw): made_scans.append(Scan(tmp_path, **kw)); return made_scans[-1]
    yield make
    for x in made_scans: x.close()


def test_auto_range_keeps_the_parts_range_while_the_bed_is_out_of_the_picture(scan):
    x = scan(); with_bed, st = x.feed(8, SEEN)
    assert tuple(x.s.cal) == CAL and st.framing['source'] == 'part'
    assert with_bed[0] < PART_MM < with_bed[1] < WALL_MM - 50                      # round the part, the wall left out
    for k in range(4):                                                             # four hold windows, looked at four times
        held, st = x.feed(LOST_FRAMES // 4, None)
        assert held == with_bed, k
        assert st.framing['finding_bed'] and st.framing['rect'] is None and st.range_guide['finding_bed'], k
    back, st = x.feed(4, SEEN)
    assert back == with_bed and st.framing['source'] == 'part' and not st.framing['finding_bed']
    assert st.framing['rect'] is not None and not st.range_guide.get('finding_bed')


def test_auto_range_with_a_bed_never_found_reads_the_view_as_before(scan):
    x = scan(); never, st = x.feed(LOST_FRAMES, None)
    assert never[1] > WALL_MM                                                      # the whole view, the wall too
    assert st.framing['finding_bed'] and st.range_guide['finding_bed']


def test_auto_range_with_no_learned_bed_reads_the_view_as_before(scan):
    x = scan(model=None); x.s._overlay_last = GEO; first, st = x.feed(1, None)     # a side's own bed, then none
    x.s._last_framing_geo = None
    opened, st = x.feed(LOST_FRAMES, None)
    assert opened[1] > WALL_MM and not st.range_guide.get('finding_bed')
