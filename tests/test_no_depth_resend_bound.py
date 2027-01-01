# SPDX-License-Identifier: AGPL-3.0-or-later
"""One scanner connection is sent its start settings again at most the bounded number of times, never closer together
than RESEND_EVERY_S, however the empty frames come: depth that flickers, a stream that stutters. The notice itself may
clear and come back. The count starts over when the scanner is connected anew. The Log says depth is arriving again
only when a frame with depth arrived, and says a start is being sent, not that it was."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pytest
import test_no_depth_notice as T
from test_no_depth_notice import scan, guides_back_on_the_default_scanner      # noqa: F401 (fixtures)
from app2.scan import no_depth
from app2.scan.no_depth import AFTER_S, EMPTY_BELOW, GAP_S, RESEND_EVERY_S, STAYS, WAIT, NoDepth

BOUND = T.BOUND


def minutes(valid_at, gap_at=lambda k: False, fps=10.0, secs=600.0):
    """Ten made-up minutes on one connection: the times a start was asked for, and the states seen."""
    watch = NoDepth(BOUND); t = 0.0; asked = []; states = set()
    for k in range(int(secs * fps)):
        t += 1.0 / fps
        if gap_at(k): t += GAP_S + .5
        if watch.add(t, valid_at(k)): asked.append(t)
        states.add(watch.state)
    return watch, asked, states


@pytest.mark.parametrize('name, valid_at, gap_at', [
    ('every frame empty', lambda k: 0, None),
    ('one frame with a few stray pixels every 3.2 s', lambda k: EMPTY_BELOW + 50 if k % 32 == 0 else 0, None),
    ('one frame with real depth every 4 s', lambda k: 250_000 if k % 40 == 0 else 0, None),
    ('a gap in the stream every 4 s', lambda k: 0, lambda k: k % 40 == 39),
    ('flicker and gaps together', lambda k: 250_000 if k % 70 == 0 else 0, lambda k: k % 45 == 44),
])
def test_one_connection_gets_at_most_the_bound_however_the_empty_frames_come(name, valid_at, gap_at):
    watch, asked, states = minutes(valid_at, gap_at or (lambda k: False))
    assert len(asked) == BOUND and watch.resent == BOUND, name
    assert all(b - a >= RESEND_EVERY_S for a, b in zip(asked, asked[1:])), name
    assert STAYS in states, name                                    # once they are used up it says so


def test_the_notice_clears_and_comes_back_but_the_count_does_not_start_over():
    watch = NoDepth(BOUND); t, asked = T.run(watch, [(40, 0)]); assert watch.state == WAIT and len(asked) == 2
    t, _ = T.run(watch, [(1, 250_000)], t); assert watch.state == '' and watch.resent == 2        # cleared, still counted
    t, more = T.run(watch, [(20, 0)], t); assert watch.state == WAIT and len(more) == 1 and watch.resent == BOUND
    t, _ = T.run(watch, [(1, 250_000)], t); assert watch.state == ''
    t, more = T.run(watch, [(int(AFTER_S / T.STEP), 0)], t); assert watch.state == '' and not more
    t, more = T.run(watch, [(1, 0)], t); assert watch.state == STAYS and not more                 # used up: straight to "stays"
    t, more = T.run(watch, [(400, 0)], t); assert watch.state == STAYS and not more


def test_a_start_is_never_sent_sooner_than_the_wait_after_the_one_before():
    watch = NoDepth(BOUND); step = .1
    t, asked = T.run(watch, [(33, 0)], step=step); assert len(asked) == 1                         # at about 3 s
    t, _ = T.run(watch, [(1, 250_000)], t, step); t, more = T.run(watch, [(33, 0)], t, step)      # up again at about 6.5 s
    assert watch.state == WAIT and not more                                                         # too soon after the first
    t, more = T.run(watch, [(30, 0)], t, step); assert len(more) == 1 and more[0] - asked[0] >= RESEND_EVERY_S


def test_a_new_connection_starts_the_count_over():
    watch = NoDepth(BOUND); t, asked = T.run(watch, [(400, 0)]); assert len(asked) == BOUND and watch.state == STAYS
    watch.reset(); assert watch.resent == BOUND                                                     # a stream that stopped is not a new connection
    watch.connected(); assert watch.resent == 0 and watch.state == ''
    t, asked = T.run(watch, [(400, 0)], t + 10); assert len(asked) == BOUND


def test_a_start_that_cannot_be_sent_is_not_asked_for_again():
    watch = NoDepth(BOUND); t, asked = T.run(watch, [(int(AFTER_S / T.STEP) + 1, 0)]); assert len(asked) == 1
    watch.give_up(); assert watch.state == STAYS
    t, _ = T.run(watch, [(1, 250_000)], t); t, more = T.run(watch, [(400, 0)], t); assert not more and watch.state == STAYS


# --------------------------------------------------------------------------------------------------- a whole session
# Tenths of a second do not add up exactly, and how they round depends on how large the clock already is: 31 frames a
# tenth apart span a hair under or over AFTER_S. So each empty run here is one frame longer than the wait, and the made-up
# clock is started at small and large values as well as at the real one.
@pytest.mark.parametrize('clock', [None, 0.0, 50_000.0, 1_000_000.0, 2_500_000.0])
def test_a_session_sends_the_bound_once_through_flicker_and_the_log_counts_true(scan, clock):
    x = scan('inspire2'); w, h = x.w, x.h; stray = T.empty(w, h); stray[10:20, 10:25] = 2600     # 150 pixels
    if clock is not None: x.src.t = clock
    run = int(AFTER_S / .1) + 2; assert (run - 1) * .1 >= AFTER_S + .05 and run * .1 < RESEND_EVERY_S
    x.s.toggle_scan(); x.src.feed(5, T.with_depth(w, h))
    for _ in range(12): x.src.feed(run, T.empty(w, h), step=.1); x.src.feed(1, stray, step=.1)    # 40 s
    st, view = x.now(); assert st.recording and x.src.resent == BOUND
    lines = x.said('start settings again (')
    assert [line.split('again ')[1] for line in lines] == ['(%d of %d).' % (n, BOUND) for n in range(1, BOUND + 1)]
    x.src.feed(40, T.empty(w, h), step=.1); st, view = x.now()
    assert st.no_depth == STAYS and view.hint == no_depth.HINT_STAYS and x.src.resent == BOUND


def test_a_session_starts_the_count_over_on_a_new_connection(scan):
    x = scan('inspire2'); w, h = x.w, x.h; x.src.gen = 1
    x.src.feed(int(60 / T.STEP), T.empty(w, h)); assert x.src.resent == BOUND and x.now()[0].no_depth == STAYS
    x.src.gen = 2                                                   # the stream was opened anew
    x.src.feed(int(60 / T.STEP), T.empty(w, h)); assert x.src.resent == 2 * BOUND
    assert len(x.said('start settings again (1 of %d)' % BOUND)) == 2 and not x.said('(%d of %d)' % (BOUND + 1, BOUND))


def test_the_log_says_depth_is_arriving_again_only_when_it_is(scan):
    x = scan('inspire2'); w, h = x.w, x.h
    x.src.feed(40, T.empty(w, h), step=.1); assert x.now()[0].no_depth == WAIT
    x.src.feed(1, T.empty(w, h), step=GAP_S + .5)                   # one late frame, still empty: the run starts over
    assert x.now()[0].no_depth == '' and not x.said('Depth is arriving again')
    x.src.feed(40, T.empty(w, h), step=.1); assert x.now()[0].no_depth and not x.said('Depth is arriving again')
    x.src.feed(1, T.with_depth(w, h), step=.1)
    assert x.now()[0].no_depth == '' and len(x.said('Depth is arriving again')) == 1
    x.src.feed(20, T.with_depth(w, h), step=.1); assert len(x.said('Depth is arriving again')) == 1   # not with no notice up


def test_the_log_says_a_start_is_being_sent_not_that_it_was(scan):
    x = scan('inspire2'); w, h = x.w, x.h
    x.src.feed(int(AFTER_S / T.STEP) + 2, T.empty(w, h))
    assert x.said('Sending the scanner its start settings again (1 of %d).' % BOUND) and not x.said('Sent the scanner')
