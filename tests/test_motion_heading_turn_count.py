# SPDX-License-Identifier: AGPL-3.0-or-later
"""Heading is the turn about straight up counted from the gyro (TurnCounter). Read from the quaternion it took a share of
every tip: a real MIRACO standing on its spot and tipped back showed -30, and -115 pointing down (recording of 2026-12-07,
"the heading went away which is not good cause its like the angle u wanna scan at")."""
import math
from app2.scan.telemetry import Sample, TurnCounter, body_angles

UP, FORWARD, RIGHT = (0., 1., 0.), (0., 0., 1.), (-1., 0., 0.)        # as the real scanner's calibration came out
BIAS = (-0.010, 0.005, -0.011)                                         # the standing gyro offset seen in the recording, rad/s


def run(counter, seconds, gyro, accel_at, start=0., hz=20.):
    t = start
    for k in range(int(seconds * hz)):
        t = start + (k + 1) / hz
        counter.add(Sample((0, 0, 0, 1), tuple(gyro[i] + BIAS[i] for i in range(3)), accel_at(t - start), (0, 0, 0), t))
    return t


def test_tipping_does_not_move_heading_and_turning_does():
    c = TurnCounter(); t = run(c, 3., (0, 0, 0), lambda s: UP)                     # standing still: the offset is learned
    assert abs(c.total) < .5
    rate = math.radians(45)                                                        # tip forward 90 degrees in 2 s, about the right axis (-x)
    tip = lambda s: (0., math.cos(rate * s), -math.sin(rate * s))
    t = run(c, 2., (rate, 0, 0), tip, t); assert abs(c.total) < 1., c.total        # was -115 on screen
    t = run(c, 2., (0, 0, 0), lambda s: tip(2.), t); assert abs(c.total) < 1.5     # held pointing down: no creep
    t = run(c, 2., (-rate, 0, 0), lambda s: tip(2. - s), t)                        # stood back up
    before = c.total; t = run(c, 2., (0, math.radians(30), 0), lambda s: UP, t)    # turned 60 degrees about up
    assert abs(c.total - before - 60.) < 1.5, c.total - before


def test_a_hole_in_the_stream_is_not_counted_through():
    c = TurnCounter(); t = run(c, 1., (0, 0, 0), lambda s: UP)
    c.add(Sample((0, 0, 0, 1), (0, 5., 0), UP, (0, 0, 0), t + 10.)); assert abs(c.total) < .5


def test_body_angles_takes_the_count_as_heading():
    axes = dict(up=UP, forward=FORWARD, right=RIGHT)
    h, p, r = body_angles(axes, (0., .5, -.866), (.3, .2, -.6, .7), None, turn=370.)
    assert abs(h - 10.) < 1e-6 and abs(p + 60.) < .1


def test_the_count_is_remembered_per_reading():
    c = TurnCounter(); t = run(c, 1., (0, 0, 0), lambda s: UP); mid = c.total
    run(c, 1., (0, math.radians(40), 0), lambda s: UP, t)
    assert abs(c.at(t) - mid) < 1e-9 and abs(c.at(t + 5.) - c.total) < 1e-9


def test_reading_the_count_while_readings_arrive_does_not_fail():
    # the stream's thread adds while the window reads: a bare deque raised "mutated during iteration"
    import threading
    c = TurnCounter(); stop = threading.Event(); errors = []
    def feed():
        k = 0
        while not stop.is_set(): k += 1; c.add(Sample((0, 0, 0, 1), (0, .1, 0), UP, (0, 0, 0), k * .01))
    th = threading.Thread(target=feed, daemon=True); th.start()
    try:
        for _ in range(3000):
            try: c.at(1e9); c.at(0.)
            except RuntimeError as e: errors.append(e); break
    finally: stop.set(); th.join(2)
    assert not errors
