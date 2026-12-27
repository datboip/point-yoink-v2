# SPDX-License-Identifier: AGPL-3.0-or-later
"""Pictures that keep arriving with no depth in them are noticed and said, and an INSPIRE 2 gets its own start lines
again, a bounded number of times. Depth coming back clears it. A scanner that sends depth never sees it, and neither
does a stream that stopped, was paused or has not started. Start is not held back.

A made-up source hands the session frames one at a time with made-up arrival times, so nothing here waits on the clock.
No scanner, no GPU: PlaybackTracker stands in for the CUDA tracker."""
import os, sys, tempfile, threading, time
from pathlib import Path
os.environ['POINTYOINK_CONFIG'] = str(Path(tempfile.mkdtemp(prefix='pointyoink-no-depth-')) / 'config.json')
os.environ['POINTYOINK_NO_DEVICE'] = '1'
os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
os.environ.setdefault('XMODIFIERS', '@im=none')
import numpy as np
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import test_replay_frame_size as made
from app2.scan import inspire_device, no_depth, profiles, sources, ui_model
from app2.scan.no_depth import AFTER_S, EMPTY_BELOW, GAP_S, MIN_FRAMES, RESEND_EVERY_S, STAYS, WAIT, NoDepth
from app2.scan.tracking import PlaybackTracker

STEP = 0.25                                            # made-up seconds between frames (4 fps)
BOUND = sources.InspireSource.start_resends


@pytest.fixture(autouse=True)
def guides_back_on_the_default_scanner():
    """A session names its scanner to the distance guides for the whole program: put it back for the tests after these."""
    yield
    from app2.scan import range_guide; range_guide.use(profiles.DEFAULT.id)


# ---------------------------------------------------------------------------------------------------- the notice itself
def run(watch, frames, t=0.0, step=STEP):
    """Feed (count, depth pixels) runs; returns the time after the last frame and the times a re-send was asked for."""
    asked = []
    for n, valid in frames:
        for _ in range(n):
            if watch.add(t, valid): asked.append(t)
            t += step
    return t, asked


def test_the_bound_is_small():
    assert 1 <= BOUND <= 5 and AFTER_S >= 2.0 and MIN_FRAMES >= 2


def test_empty_frames_for_long_enough_raise_it_and_not_before():
    watch = NoDepth(); t, asked = run(watch, [(int(AFTER_S / STEP), 0)])      # the last of these arrived just under AFTER_S in
    assert watch.state == '' and not asked
    run(watch, [(1, 0)], t); assert watch.state == STAYS                        # no start to send again: it stays, at once


def test_a_scanner_with_a_start_gets_it_again_a_bounded_number_of_times():
    watch = NoDepth(BOUND); t, asked = run(watch, [(int(AFTER_S / STEP) + 1, 0)])
    assert watch.state == WAIT and len(asked) == 1                              # said, and the first one goes out with it
    t, more = run(watch, [(int(120 / STEP), 0)], t)                             # two minutes of nothing
    assert len(asked + more) == BOUND and watch.state == STAYS and watch.resent == BOUND
    assert all(b - a >= RESEND_EVERY_S for a, b in zip((asked + more), (asked + more)[1:]))     # each is given time to work
    assert watch.state == STAYS


def test_depth_coming_back_clears_it_and_a_new_run_is_timed_from_its_first_frame():
    watch = NoDepth(BOUND); t, asked = run(watch, [(40, 0)]); assert watch.state == WAIT
    t, _ = run(watch, [(1, 250_000)], t); assert watch.state == '' and watch.resent == 2    # the notice clears; what the connection was sent stays counted
    t, asked = run(watch, [(int(AFTER_S / STEP), 0)], t); assert watch.state == '' and not asked    # counted from the new run's first frame
    t, asked = run(watch, [(1, 0)], t); assert watch.state == WAIT and len(asked) == 1


def test_a_scanner_with_depth_never_triggers_it():
    watch = NoDepth(BOUND); t, asked = run(watch, [(2000, 250_000)])
    assert watch.state == '' and not asked
    # depth that comes and goes (a part passing by, a dropout now and then) is not a run of empty frames
    t, asked = run(watch, [(8, 0), (1, 250_000)] * 50, t); assert watch.state == '' and not asked
    # a handful of stray pixels is no depth; a small patch of surface is
    t, _ = run(watch, [(40, EMPTY_BELOW - 1)], t); assert watch.state == WAIT
    t, _ = run(watch, [(1, EMPTY_BELOW)], t); assert watch.state == ''


def test_a_stream_that_stops_or_is_paused_does_not_count_as_empty_seconds():
    watch = NoDepth(BOUND)
    t, asked = run(watch, [(200, 0)], step=GAP_S + .5)       # an empty frame now and then: never one unbroken run
    assert watch.state == '' and not asked
    watch = NoDepth(BOUND); t, _ = run(watch, [(4, 0)])      # one second of empty frames, then the stream pauses for a minute
    t, asked = run(watch, [(MIN_FRAMES, 0)], t + 60); assert watch.state == '' and not asked    # the pause is not counted
    t, asked = run(watch, [(40, 0)], t); assert watch.state == WAIT and len(asked) >= 1          # but going on empty is
    t, asked = run(watch, [(1, 0)], t + 60); assert watch.state == '' and not asked              # a pause ends a raised one too
    # two frames far apart in a burst never raise it, however long the clock says it has been
    watch = NoDepth(BOUND); watch.add(0.0, 0); watch.add(GAP_S, 0); watch.add(2 * GAP_S, 0); assert watch.state == ''


def test_the_words_say_what_is_seen_and_what_to_do():
    assert no_depth.hint('') == '' and no_depth.hint(WAIT) == no_depth.HINT_WAIT and no_depth.hint(STAYS) == no_depth.HINT_STAYS
    for text in (no_depth.HINT_WAIT, no_depth.HINT_STAYS): assert text.startswith('No depth from the scanner.')
    assert 'wait' in no_depth.HINT_WAIT and 'unplug the scanner and plug it back in' in no_depth.HINT_STAYS
    for text in (no_depth.HINT_WAIT, no_depth.HINT_STAYS, no_depth.SHORT):
        assert not any(word in text.lower() for word in ('projector', 'broken', 'fault', 'laser'))     # seen, not diagnosed


# ------------------------------------------------------------------------------------------------- what a source sends
def test_only_an_inspire_has_a_start_to_send_again():
    assert sources.FrameSource.start_resends == sources.LiveSource.start_resends == sources.RangeSource.start_resends == 0
    assert sources.ReplaySource.start_resends == 0 and sources.InspireSource.start_resends == BOUND
    stand_in = [sys.executable, '-c', 'pass']; sent = []
    for cls in (sources.LiveSource, sources.RangeSource):
        s = cls(depth_argv=stand_in, colour_argv=stand_in)
        try: assert s.resend_start() is False
        finally: s.device.close()
    s = sources.RangeSource(depth_argv=stand_in, colour_argv=stand_in, send_fn=lambda lines, node: sent.append(lines))
    try: assert s.resend_start() is False and not sent           # a RANGE's settings are not a start to repeat
    finally: s.device.close()


def test_an_inspire_gets_exactly_its_own_start_lines_again(tmp_path, monkeypatch):
    from test_inspire_device import frame
    from test_range_device import STREAM
    monkeypatch.setattr(sources.subprocess, 'run', lambda *a, **k: pytest.fail('a MIRACO command was run'))
    buf = frame()[0]; (tmp_path / 'f.raw').write_bytes(buf); sent = []; got = []
    start = [inspire_device.setting(*x) for x in inspire_device.START]
    s = sources.InspireSource(depth_argv=[sys.executable, '-c', STREAM, str(tmp_path / 'f.raw')], colour_argv=[sys.executable, '-c', 'pass'],
                              send_fn=lambda lines, node: sent.append(list(lines)))
    s.depth_dev = '/dev/fake'
    assert s.resend_start() is False and not sent                   # not streaming yet: nothing goes out
    try:
        s.start(got.append); end = time.monotonic() + 10
        while (len(got) < 4 or not sent) and time.monotonic() < end: time.sleep(.02)
        assert sent == [start]
        assert s.resend_start() is True and s.device.flush(5)
        assert sent == [start, start] and s.starts_resent == 1     # the same lines, nothing new
        s.device.gain(7); assert s.device.flush(5)
        assert s.resend_start() is True and s.device.flush(5)
        assert sent[-1] == start + inspire_device.brightness(7)     # with the gain in use, as at a connect
        assert all(inspire_device.allowed(line) for group in sent for line in group)
        n = len(sent)
    finally: s.stop(); s.join()
    assert s.resend_start() is False and len(sent) == n + 1 and sent[-1] == [inspire_device.setting('projector', 0)]   # closing: only the projector off


# --------------------------------------------------------------------------------------------------- a whole session
class MadeUp(sources.FrameSource):
    """A live scanner that sends what the test tells it to: feed(n, depth) hands the session n frames, each when the
    session has finished the one before, STEP made-up seconds apart. resend_start() is recorded; with `heals` the frames
    after it carry depth again, as a scanner does whose start brought its depth back."""
    live = True; kind = 'live'; label = 'Made-up scanner'

    def __init__(self, size, resends=0, heals=False):
        super().__init__(gain_fn=lambda g: None, led_fn=False)
        self.size = size; self.start_resends = resends; self.heals = heals; self.healed = False; self.resent = 0
        self.credit = threading.Semaphore(0); self.sink = None; self.seq = 0; self.t = time.monotonic()

    def start(self, sink): self.sink = sink
    def ack(self): self.credit.release()
    def stop(self): self.device.close()

    def resend_start(self):
        if not self.start_resends: return False
        self.resent += 1; self.healed = self.heals; return True

    def feed(self, n, depth, step=STEP):
        w, h = self.size; ir = np.full((h, w), 60, np.uint8)
        for _ in range(n):
            self.seq += 1; self.t += step; self.last_t = time.monotonic()        # the watchdog's clock is the real one
            self.sink(sources.Frame(self.t, with_depth(w, h) if self.healed else depth, ir, ir, self.seq))
            assert self.credit.acquire(timeout=30), 'the session did not finish frame %d' % self.seq


def with_depth(w, h):
    d = np.zeros((h, w), np.uint16); d[h // 4: h * 3 // 4, w // 4: w * 3 // 4] = 2600; return d


def empty(w, h): return np.zeros((h, w), np.uint16)


class Scan:
    """A session on a made-up live scanner of `model`."""
    def __init__(self, root, model, resends=None, heals=False):
        from app2.scan.session import ScanSession, ScanConfig
        root = str(root); self.w, self.h = w, h = profiles.get(model).size
        default = {'inspire2': sources.InspireSource, 'range': sources.RangeSource, 'miraco': sources.LiveSource}[model].start_resends
        self.src = MadeUp((w, h), default if resends is None else resends, heals); self.logs = []
        cfg = ScanConfig(os.path.join(root, 'projects'), made.param_dir(root, w, h), near=150, far=600, gain=4, auto_range=False,
                         auto_gain=False, below_bed=False, w=w, h=h, model=model,
                         tracker_factory=lambda cal, w, h: PlaybackTracker([None] * 10000, cal, w, h),
                         release=lambda: None, view_launcher=lambda argv: None)
        cfg.far_param = cfg.param_dir
        self.s = ScanSession(cfg, self.src, lambda kind, payload: self.logs.append(payload) if kind == 'log' else None)
        self.s._warmed = True                              # no GPU warm-up on the first frame: nothing here uses the GPU
        self.s.start()
        end = time.monotonic() + 30
        while self.src.sink is None and time.monotonic() < end: time.sleep(.01)
        assert self.src.sink is not None

    def now(self):
        """(state, the status line as the window gets it), read on the session's own thread."""
        out = []; ran = threading.Event()
        def read():
            s = self.s; st = s._state()
            out.append((st, ui_model.status_view(st, s.last, None, 4.0, '', '', 0.0, '')))
            ran.set()
        self.s._post(read); assert ran.wait(30); return out[0]

    def said(self, text): return [line for line in self.logs if text in line]

    def close(self): self.s.close(); assert self.s.closed.wait(60)


@pytest.fixture
def scan(tmp_path):
    made_scans = []
    def make(model, **kw): made_scans.append(Scan(tmp_path, model, **kw)); return made_scans[-1]
    yield make
    for x in made_scans: x.close()


def test_an_inspire_is_told_and_restarted_at_most_the_bounded_times_and_start_still_works(scan):
    x = scan('inspire2'); w, h = x.w, x.h; before = int(AFTER_S / STEP)
    x.src.feed(8, with_depth(w, h)); st, view = x.now(); assert st.no_depth == '' and 'No depth' not in view.hint
    x.src.feed(before, empty(w, h)); st, view = x.now()
    assert st.no_depth == '' and x.src.resent == 0 and not x.said('no depth')          # not yet long enough
    x.src.feed(2, empty(w, h)); st, view = x.now()
    assert st.no_depth == WAIT and x.src.resent == 1 and view.hint == no_depth.HINT_WAIT
    assert st.framing['hint'] == no_depth.SHORT                                         # not "Finding the bed"
    assert len(x.said('there has been no depth in them')) == 1 and x.said('start settings again (1 of %d)' % BOUND)
    x.src.feed(int(60 / STEP), empty(w, h)); st, view = x.now()                         # a minute more of nothing
    assert x.src.resent == BOUND and st.no_depth == STAYS and view.hint == no_depth.HINT_STAYS
    assert len(x.said('start settings again (')) == BOUND and len(x.said('Still no depth')) == 1
    assert len(x.said('there has been no depth in them')) == 1                          # said once, not every frame
    # Start is not held back, and while the side records the note says no depth instead of "turn back"
    x.s.toggle_scan(); x.src.feed(6, empty(w, h)); st, view = x.now()
    assert st.recording and view.kind == 'lost' and view.note == no_depth.SHORT and view.hint == no_depth.HINT_STAYS
    assert x.src.resent == BOUND
    x.s.toggle_scan(); x.src.feed(2, empty(w, h)); st, view = x.now(); assert not st.recording
    # depth comes back: all of it goes away
    x.src.feed(3, with_depth(w, h)); st, view = x.now()
    assert st.no_depth == '' and 'No depth' not in view.hint and st.framing['hint'] != no_depth.SHORT and x.said('Depth is arriving again')


def test_an_inspire_whose_depth_comes_back_after_the_start_is_left_alone(scan):
    x = scan('inspire2', heals=True); w, h = x.w, x.h
    x.src.feed(int(AFTER_S / STEP) + 2, empty(w, h)); assert x.src.resent == 1
    x.src.feed(int(60 / STEP), empty(w, h)); st, view = x.now()                          # the made-up scanner sends depth from here on
    assert x.src.resent == 1 and st.no_depth == '' and 'No depth' not in view.hint and x.said('Depth is arriving again')


@pytest.mark.parametrize('model', ['miraco', 'range'])
def test_other_scanners_are_told_but_nothing_is_sent_to_them(scan, model):
    x = scan(model); w, h = x.w, x.h
    assert x.s.no_depth.restarts == 0
    sent = []; x.src.resend_start = lambda: sent.append(1) or True                       # would be recorded if it were asked for
    x.src.feed(int(AFTER_S / STEP) + 2, empty(w, h)); st, view = x.now()
    assert st.no_depth == STAYS and view.hint == no_depth.HINT_STAYS and st.framing['hint'] == no_depth.SHORT
    x.src.feed(int(60 / STEP), empty(w, h)); st, view = x.now()
    assert st.no_depth == STAYS and not sent and not x.said('start settings again')
    x.src.feed(2, with_depth(w, h)); assert x.now()[0].no_depth == ''


@pytest.mark.parametrize('model', sorted(profiles.PROFILES))
def test_a_scanner_that_sends_depth_never_sees_it(scan, model):
    x = scan(model); w, h = x.w, x.h
    x.src.feed(int(30 / STEP), with_depth(w, h)); st, view = x.now()
    assert st.no_depth == '' and x.src.resent == 0 and 'No depth' not in view.hint and not x.said('no depth')


def test_a_stream_that_has_not_started_or_stands_still_is_not_this_notice(scan):
    x = scan('inspire2'); w, h = x.w, x.h
    st, view = x.now(); assert st.no_depth == '' and x.src.resent == 0                   # no frame yet
    x.src.feed(4, empty(w, h)); x.src.feed(MIN_FRAMES, empty(w, h), step=30.0)            # a stream that hands out a frame every half minute
    st, view = x.now(); assert st.no_depth == '' and x.src.resent == 0 and not x.said('no depth')
    # raised, then the stream stops: the watchdog's "no frames" takes over and this notice is dropped
    x.src.feed(int(AFTER_S / STEP) + 2, empty(w, h)); assert x.now()[0].no_depth == WAIT
    x.src.last_t = time.monotonic() - 60; end = time.monotonic() + 10
    while x.now()[0].cam != 'noframes' and time.monotonic() < end: time.sleep(.05)
    st, view = x.now(); assert st.cam == 'noframes' and st.no_depth == '' and view.kind == 'noframes' and 'No depth' not in view.hint


def test_a_replay_is_not_watched(tmp_path):
    from app2.scan.session import ScanSession, ScanConfig
    proj = made.project(tmp_path, 640, 512); src = sources.ReplaySource(proj, lockstep=True)
    cfg = ScanConfig(os.path.join(str(tmp_path), 'projects'), os.path.join(src.folders[0], 'param'), w=640, h=512, model='inspire2',
                     tracker_factory=lambda cal, w, h: PlaybackTracker([], cal, w, h), release=lambda: None, view_launcher=lambda argv: None)
    assert ScanSession(cfg, src, lambda kind, payload: None).no_depth is None
