# SPDX-License-Identifier: AGPL-3.0-or-later
"""A color stream that stays open but stops sending pictures while depth goes on is restarted by itself, a bounded
number of times, and the Log says so; pictures coming back are said once. Depth is never interrupted. A scanner with no
color camera, and a color stream that ended on its own, are left as they were.

Stand-in stream processes and made-up times: nothing here waits on the clock or opens a camera."""
import os, queue, subprocess, sys, threading, time
os.environ.setdefault('POINTYOINK_NO_DEVICE', '1')
import pytest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from app2.scan import sources
from app2.scan.stream_health import ColorWatch

JPEG = b'\xff\xd8' + b'x' * 10 + b'\xff\xd9'
STEP = 0.1                                             # made-up seconds between depth frames


# ------------------------------------------------------------------------------------------------------ the watch itself
def feed(watch, t, seconds, step=STEP):
    """Depth frames for `seconds` from t on; returns the time after the last one and what the watch asked for."""
    asked = []
    for _ in range(int(round(seconds / step))):
        t += step; a = watch.depth(t)
        if a:
            asked.append((a, t))
            if a == 'restart': watch.restarted()
    return t, asked


def test_the_bounds_are_small():
    w = ColorWatch(); assert 2.0 <= w.stall <= 5.0 and w.first >= w.stall and 1 <= w.tries <= 5


def test_pictures_that_keep_coming_ask_for_nothing():
    w = ColorWatch(); t = 50.0
    for _ in range(600):
        t += STEP; w.color(t); assert w.depth(t + .01) is None


def test_silence_asks_for_a_restart_after_the_stall_time_and_not_before():
    w = ColorWatch(); w.depth(10.0); w.color(10.0)
    t, asked = feed(w, 10.0, w.stall - .5); assert not asked
    t, asked = feed(w, t, 1.0); assert [a for a, _ in asked] == ['restart']


def test_a_stream_that_never_sent_a_picture_gets_longer():
    w = ColorWatch(); t, asked = feed(w, 10.0, w.first - .5); assert not asked
    t, asked = feed(w, t, 1.0); assert [a for a, _ in asked] == ['restart']


def test_a_camera_that_stays_silent_is_restarted_a_bounded_number_of_times_with_longer_waits():
    w = ColorWatch(); w.depth(10.0); w.color(10.0)
    t, asked = feed(w, 10.0, 600)
    assert [a for a, _ in asked] == ['restart'] * w.tries + ['stuck']
    times = [x for _, x in asked]; waits = [b - a for a, b in zip(times, times[1:])]
    assert all(b > a for a, b in zip(waits, waits[1:])) and waits[0] > w.stall
    assert w.color(t + .05) is True and w.color(t + .1) is False            # a picture after all: said once


def test_pictures_coming_back_are_said_once_and_a_steady_minute_earns_the_tries_back():
    w = ColorWatch(); w.depth(10.0); w.color(10.0)
    t, asked = feed(w, 10.0, w.stall + .5); assert len(asked) == 1
    assert w.color(t) is True and w.color(t + .05) is False
    for _ in range(int((w.steady + 5) / STEP)):
        t += STEP; assert w.color(t) is False and w.depth(t + .01) is None
    assert w.tried == 0


def test_a_camera_that_stalls_again_and_again_is_not_restarted_forever():
    w = ColorWatch(); w.depth(10.0); w.color(10.0); t = 10.0; restarts = 0
    for _ in range(20):                                # silent for 15 s, then pictures for 5 s, over and over
        t, asked = feed(w, t, 15); restarts += sum(a == 'restart' for a, _ in asked)
        for _ in range(50): t += STEP; w.color(t); w.depth(t + .01)
    assert restarts == w.tries


def test_a_gap_in_depth_is_not_counted_as_color_silence():
    w = ColorWatch(); w.depth(10.0); w.color(10.0)
    t, asked = feed(w, 10.0, 1.0); assert not asked
    t, asked = feed(w, t + 20.0, w.stall - .5); assert not asked            # both streams stood still: not this one's stall
    t, asked = feed(w, t, 1.0); assert len(asked) == 1


def test_pictures_after_each_restart_do_not_buy_restarts_forever():
    w = ColorWatch(); w.depth(10.0); w.color(10.0); t = 10.0; asked = []
    for _ in range(40):                                # pictures for a good minute, then silence until the watch asks
        for _ in range(int((w.steady + 3) / STEP)): t += STEP; w.color(t); assert w.depth(t + .01) is None
        for _ in range(int(60 / STEP)):
            t += STEP; a = w.depth(t)
            if a:
                asked.append(a)
                if a == 'restart': w.restarted()
                break
        else: raise AssertionError('the silence was not noticed')
    assert 4 <= w.total <= 10 and asked[:w.total + 1] == ['restart'] * w.total + ['stuck']
    assert set(asked[w.total:]) == {'stuck'}           # every later stall: no restart, the words say to unplug
    w.start(); w.depth(t + 1); w.color(t + 1); t, again = feed(w, t + 1, w.stall + .5)
    assert [a for a, _ in again] == ['restart']        # a new connection starts the count again


def test_the_watch_says_whether_a_picture_ever_came_and_whether_the_stall_was_already_said():
    w = ColorWatch(); t, asked = feed(w, 10.0, w.first + .5)
    assert [a for a, _ in asked] == ['restart'] and w.never and not w.again
    t, asked = feed(w, t, 600); assert asked and w.never and w.again and asked[-1][0] == 'stuck'
    w = ColorWatch(); w.depth(10.0); w.color(10.0); t, asked = feed(w, 10.0, w.stall + .5)
    assert [a for a, _ in asked] == ['restart'] and not w.never and not w.again


def test_a_late_picture_of_the_stream_being_replaced_is_not_the_camera_coming_back():
    w = ColorWatch(); old = w.gen; w.depth(10.0); assert w.color(10.0, old) is False
    t = 10.0
    while w.depth(t) != 'restart': t += STEP
    assert w.gen != old
    assert w.color(t + .01, old) is None               # the restart is decided, the old stream not yet closed
    w.restarted(); assert w.color(t + .02, old) is None and w.down
    assert feed(w, t, w.stall)[1] == []                # and it did not count as a picture: the wait goes on from the restart
    assert w.color(t + w.stall + .1, w.gen) is True and w.color(t + w.stall + .2, w.gen) is False


def test_a_new_connection_makes_the_pictures_of_the_old_one_stale():
    w = ColorWatch(); old = w.gen; w.start(); assert w.gen != old and w.color(10.0, old) is None and not w.seen


def test_three_threads_on_one_watch_never_trip_over_each_other():
    w = ColorWatch(stall=.02, first=.02, tries=10 ** 9, total=10 ** 9); errors = []; go = threading.Event(); N = 20000
    def run(fn):
        go.wait()
        try:
            for i in range(N): fn(i * 1e-3)
        except Exception as e: errors.append(repr(e))
    jobs = [threading.Thread(target=run, args=(fn,)) for fn in (w.depth, w.color, lambda t: w.restarted(), lambda t: w.color(t, w.gen))]
    old = sys.getswitchinterval(); sys.setswitchinterval(1e-6)
    try:
        for j in jobs: j.start()
        go.set()
        for j in jobs: j.join(60)
    finally: sys.setswitchinterval(old)
    assert not errors and not any(j.is_alive() for j in jobs)


def test_no_call_into_the_watch_runs_while_another_one_is_inside():
    w = ColorWatch(); w.depth(10.0)
    for call in (lambda: w.depth(10.1), lambda: w.color(10.1), w.restarted, w.start):
        done = threading.Event(); job = threading.Thread(target=lambda: (call(), done.set()), daemon=True)
        with w.lock:
            job.start(); assert not done.wait(.05)
        assert done.wait(10)


# ------------------------------------------------------------------------------------------------------- the live source
class Proc:
    """A stand-in stream process: stays open and sends what send() gives it. deaf: it ignores terminate."""
    def __init__(self, deaf=False):
        self.q = queue.Queue(); self.code = None; self.calls = []; self.stdout = self; self.stderr = None; self.deaf = deaf; self.pid = 0
    def send(self, data): self.q.put(data)
    def read1(self, n): return self.q.get()
    read = read1
    def poll(self): return self.code
    def _end(self, code): self.code = code; self.q.put(b'')
    def terminate(self):
        self.calls.append('terminate')
        if not self.deaf: self._end(-15)
    def kill(self): self.calls.append('kill'); self._end(-9)
    def wait(self, timeout=None):
        if self.code is None: raise subprocess.TimeoutExpired('stand-in', timeout)
        return self.code


class Live:
    """A LiveSource on stand-in processes and a made-up clock; depth() hands it depth frame arrivals."""
    def __init__(self, monkeypatch, cls=sources.LiveSource, color=True, deaf=False):
        self.opened = []; self.now = 100.0; self.procs = []; self.hold = False
        real = sources.subprocess.Popen
        def popen(argv, **kw):                         # the stand-in streams only: any other program a thread starts meanwhile is not counted
            if not str(argv[0]).startswith('stand-in'): return real(argv, **kw)
            self.opened.append(list(argv)); p = Proc(); self.procs.append(p); return p
        monkeypatch.setattr(sources.subprocess, 'Popen', popen)
        kw = {} if cls is sources.RangeSource else dict(gain_fn=lambda g: None, led_fn=False)
        self.src = s = cls(depth_argv=['stand-in-depth'], colour_argv=['stand-in-color'] if color else None, **kw)
        s.clock = lambda: self.now; s.running = True; s.gen = 1; s.sink = lambda fr: None
        self.real_restart = s._restart_color; self.held = []           # hold=True: a decided restart waits for release()
        s._restart_color = lambda old, gen: self.held.append((old, gen)) if self.hold else self.real_restart(old, gen)
        self.depth_proc = s.proc = Proc()
        s.rgb = Proc(deaf) if color else None; self.first = s.rgb
        if color: self.pump(s.rgb)

    def pump(self, p):
        t = threading.Thread(target=self.src._pump_rgb, args=(p, 1, self.src.color_watch.gen), daemon=True); t.start(); self.src.pumps.append(t)

    def picture(self, p=None):
        """One color picture through the stream's own reader."""
        seq = self.src._color_seq; (p or self.src.rgb).send(JPEG); end = time.monotonic() + 10
        while self.src._color_seq == seq and time.monotonic() < end: time.sleep(.002)
        assert self.src._color_seq == seq + 1

    def depth(self, seconds):
        for _ in range(int(round(seconds / STEP))):
            self.now += STEP; self.src._check_color(self.now, 1)
            t = getattr(self.src, '_color_thread', None)
            if t is not None: t.join(20); assert not t.is_alive()

    def release(self):
        self.hold = False
        while self.held: self.real_restart(*self.held.pop(0))

    def close(self):
        self.src.running = False
        for p in [self.first] + self.procs:
            if p is not None and p.code is None: p.kill()
        for t in self.src.pumps: t.join(10)
        self.src.device.close()


@pytest.fixture
def live(monkeypatch):
    made = []
    def make(**kw): made.append(Live(monkeypatch, **kw)); return made[-1]
    yield make
    for x in made: x.close()


@pytest.mark.parametrize('cls', [sources.LiveSource, sources.RangeSource])
def test_a_silent_color_stream_is_restarted_alone_and_pictures_coming_back_are_said_once(live, cls):
    x = live(cls=cls); s = x.src; watch = s.color_watch
    x.depth(1.0); x.picture(); x.depth(watch.stall - .5)
    assert x.opened == [] and s.color_problem == '' and not s.notes
    x.depth(1.0)                                                    # silent for longer than the stall time, depth still arriving
    assert x.opened == [['stand-in-color']] and s.rgb is x.procs[0] and x.first.calls == ['terminate']
    assert s.proc is x.depth_proc and x.depth_proc.calls == [] and s.gen == 1 and not s.dead      # depth was not touched
    assert s.color_problem == sources.COLOR_RESTARTING and list(s.notes) == [sources.COLOR_RESTARTING]
    x.depth(1.0); x.picture(); x.depth(1.0); x.picture()
    assert s.color_problem == '' and list(s.notes) == [sources.COLOR_RESTARTING, sources.COLOR_BACK] and len(x.opened) == 1
    assert s.latest_color()['t'] == pytest.approx(x.now)            # pictures are stamped by the source's clock


def test_a_camera_that_stays_silent_is_given_up_on_and_the_words_say_what_to_do(live):
    x = live(); s = x.src
    x.depth(1.0); x.picture(); x.depth(600)
    assert len(x.opened) == s.color_watch.tries and s.color_problem == sources.COLOR_STUCK
    assert 'Unplug the scanner and plug it in again' in sources.COLOR_STUCK
    assert all(p.calls == ['terminate'] for p in [x.first] + x.procs[:-1]) and x.procs[-1].calls == []
    assert x.depth_proc.calls == [] and list(s.notes) == [sources.COLOR_RESTARTING, sources.COLOR_STUCK]      # one line per stall, not per restart
    x.picture(); assert s.color_problem == '' and list(s.notes)[2:] == [sources.COLOR_BACK]


def test_a_stalled_stream_that_ignores_terminate_is_killed_before_the_new_one_opens(live):
    x = live(deaf=True); x.depth(1.0); x.picture(); x.depth(x.src.color_watch.stall + .5)
    assert x.first.calls == ['terminate', 'kill'] and x.first.code == -9 and len(x.opened) == 1


def test_a_source_with_no_color_camera_never_restarts_anything(live):
    x = live(color=False); x.depth(600)
    assert x.opened == [] and x.src.color_problem == '' and not x.src.notes and x.src.rgb is None


def test_a_color_stream_that_ended_on_its_own_is_left_as_before(live):
    x = live(); s = x.src; x.depth(1.0); x.picture()
    x.first._end(1); end = time.monotonic() + 10
    while not s.color_problem and time.monotonic() < end: time.sleep(.002)
    assert s.color_problem == sources.COLOR_STOPPED
    x.depth(600); assert x.opened == [] and s.color_problem == sources.COLOR_STOPPED and not s.notes


def test_a_restart_that_loses_to_a_stop_or_a_reconnect_opens_nothing(live):
    x = live(); s = x.src; x.depth(1.0); x.picture()
    s.running = False; s._restart_color(x.first, 1); assert x.opened == []
    s.running = True; s.gen = 2; s._restart_color(x.first, 1); assert x.opened == [] and s.rgb is x.first


def test_a_reconnect_starts_the_count_again(live, monkeypatch):
    x = live(); s = x.src; x.depth(1.0); x.picture(); x.depth(600)
    assert s.color_problem == sources.COLOR_STUCK
    monkeypatch.setattr(sources.shutil, 'which', lambda name: '/usr/bin/' + name)
    s.restart()
    assert s.color_problem == '' and s.color_watch.tried == 0 and not s.color_watch.stuck and s.gen == 2


def test_a_color_stream_that_cannot_be_opened_again_says_the_camera_stopped(live, monkeypatch):
    x = live(); s = x.src; x.depth(1.0); x.picture()
    def refuse(argv, **kw): raise OSError('no such program')
    monkeypatch.setattr(sources.subprocess, 'Popen', refuse)
    x.depth(600); assert s.color_problem == sources.COLOR_STOPPED and s.rgb is x.first and x.first.calls == ['terminate']


def test_a_color_stream_that_never_sent_a_picture_is_not_said_to_have_stopped(live):
    x = live(); s = x.src; x.depth(s.color_watch.first + .5)
    assert len(x.opened) == 1 and s.color_problem == sources.COLOR_SILENT and list(s.notes) == [sources.COLOR_SILENT]
    x.depth(600)
    assert s.color_problem == sources.COLOR_SILENT_STUCK and list(s.notes) == [sources.COLOR_SILENT, sources.COLOR_SILENT_STUCK]
    for text in (sources.COLOR_SILENT, sources.COLOR_SILENT_STUCK):
        assert text.startswith('The color camera') and 'stopped' not in text
    assert 'Unplug the scanner and plug it in again' in sources.COLOR_SILENT_STUCK
    x.picture(); assert s.color_problem == '' and list(s.notes)[2:] == [sources.COLOR_BACK]


def test_every_color_line_is_one_the_banner_knows_and_one_the_session_leaves_to_the_notes():
    texts = (sources.COLOR_RESTARTING, sources.COLOR_STUCK, sources.COLOR_SILENT, sources.COLOR_SILENT_STUCK)
    assert set(texts) == set(sources.LiveSource.noted) and len(set(texts)) == 4
    assert all(t.startswith('The color camera') for t in texts + (sources.COLOR_BACK, sources.COLOR_STOPPED, sources.COLOR_NO_ROOM))


def test_a_camera_that_stalls_about_once_a_minute_is_not_restarted_forever(live):
    x = live(); s = x.src; w = s.color_watch; x.depth(1.0); x.picture()
    for _ in range(w.total + 4):
        for _ in range(int(w.steady + 3)): x.depth(1.0); x.picture()
        x.depth(w.stall * 2)
        if s.color_problem == sources.COLOR_RESTARTING: x.depth(.5); x.picture()
    assert len(x.opened) == w.total and s.color_problem == sources.COLOR_STUCK
    said = list(s.notes); assert said.count(sources.COLOR_RESTARTING) == w.total and said.count(sources.COLOR_STUCK) == 4
    assert said[-1] == sources.COLOR_STUCK and said.count(sources.COLOR_BACK) == w.total + 3


def test_a_late_picture_from_the_stream_being_closed_does_not_say_the_camera_is_back(live):
    x = live(); s = x.src; x.depth(1.0); x.picture(); x.hold = True
    x.depth(s.color_watch.stall + .5)                               # the restart is decided; the old stream is still open
    assert len(x.held) == 1 and x.opened == [] and s.color_problem == sources.COLOR_RESTARTING
    x.picture(x.first)                                              # one more picture out of the old stream
    assert s.color_problem == sources.COLOR_RESTARTING and list(s.notes) == [sources.COLOR_RESTARTING]
    x.release(); assert len(x.opened) == 1 and s.rgb is x.procs[0]
    x.depth(s.color_watch.stall - .5); assert len(x.opened) == 1    # and it did not start the new stream's wait late or early
    x.picture(); assert s.color_problem == '' and list(s.notes) == [sources.COLOR_RESTARTING, sources.COLOR_BACK]


# ----------------------------------------------------------------------------------------------------------- the session
def test_the_log_says_the_restart_and_the_return_once_each_and_in_that_order(tmp_path):
    import collections
    import test_no_depth_notice as nd
    from app2.scan import profiles, range_guide
    scan = nd.Scan(tmp_path, 'range'); src = scan.src; src.notes = collections.deque(); src.color_problem = ''
    src.noted = sources.LiveSource.noted
    try:
        d = nd.with_depth(scan.w, scan.h); src.feed(4, d)
        assert not scan.said('color camera')
        src.color_problem = sources.COLOR_RESTARTING; src.notes.append(sources.COLOR_RESTARTING); src.feed(4, d)
        assert len(scan.said(sources.COLOR_RESTARTING)) == 1 and scan.now()[0].stream_warning == sources.COLOR_RESTARTING
        src.color_problem = ''; src.notes.append(sources.COLOR_BACK); src.feed(4, d)
        assert len(scan.said(sources.COLOR_BACK)) == 1 and not scan.now()[0].stream_warning and not src.notes
        # a stall and a return that the status line never showed (both between two depth frames): the Log still has the pair
        src.notes.extend([sources.COLOR_SILENT, sources.COLOR_BACK]); src.feed(1, d)
        said = scan.said('The color camera')
        assert said[-2].endswith(sources.COLOR_SILENT) and said[-1].endswith(sources.COLOR_BACK) and len(said) == 4
        src.color_problem = sources.COLOR_STOPPED; src.feed(4, d)                 # a line that is no note is still said, once
        assert len(scan.said(sources.COLOR_STOPPED)) == 1
    finally:
        scan.close(); range_guide.use(profiles.DEFAULT.id)
