# SPDX-License-Identifier: AGPL-3.0-or-later
"""Notice that depth pictures keep arriving with no depth in them.

This says what is seen, not why: a scanner whose projector is off sends empty depth, and so does a part far out of
range or a covered lens. The stream watchdog cannot see it, because the frames themselves arrive on time.

Fed once a frame with the frame's arrival time and its count of depth pixels (the session has that count already), so
it costs a few comparisons. A stream that stops delivering is not this notice's business: after a gap the count of
empty seconds starts over, and the watchdog speaks instead."""

AFTER_S = 3.0           # empty for this long, frame after frame, before anything is said
MIN_FRAMES = 6          # ...and over at least this many frames
EMPTY_BELOW = 100       # depth pixels: fewer than this in a whole picture is no depth (a few stray pixels are not a surface)
GAP_S = 2.0             # two frames further apart than this are not one unbroken run
RESEND_EVERY_S = 5.0    # how long a re-sent start is given to bring depth back before the next one

WAIT = "restarting"; STAYS = "stays"

HINT_WAIT = "No depth from the scanner. Starting it again: wait a few seconds."
HINT_STAYS = "No depth from the scanner. If the part is in range, unplug the scanner and plug it back in."
SHORT = "No depth from the scanner"


def hint(state):
    """The hint line for a state ('' when there is nothing to say)."""
    return HINT_WAIT if state == WAIT else HINT_STAYS if state == STAYS else ""


class NoDepth:
    """state: '' (depth arrives, or not known yet), WAIT (no depth, and the scanner's start is being sent again) or
    STAYS (no depth, and nothing more is tried). restarts: how many times the start may be sent again on one
    connection; 0 for a scanner that has no start to send again. The notice clears and comes back with the frames, but
    resent, the count of starts sent again, only starts over at connected(): flickering depth or a stuttering stream
    never earns a connection more than `restarts` of them, and they are never closer than RESEND_EVERY_S."""
    def __init__(self, restarts=0):
        self.restarts = int(restarts); self.connected()

    def connected(self):
        """The scanner was connected anew: its starts may be sent again from the first."""
        self.resent = 0; self.next = None; self.reset()

    def reset(self):
        """The run of empty frames ended. What this connection was sent stays counted."""
        self.state = ""; self.since = None; self.last = None; self.frames = 0

    def add(self, t, valid):
        """One frame: its arrival time and how many of its pixels hold depth. True when the start is to be sent again now."""
        if valid >= EMPTY_BELOW:
            if self.since is not None: self.reset()
            return False
        if self.since is None or t - self.last > GAP_S: self.reset(); self.since = t
        self.last = t; self.frames += 1
        if not self.state:
            if t - self.since < AFTER_S or self.frames < MIN_FRAMES: return False
            self.state = WAIT if self.resent < self.restarts else STAYS
        if self.state != WAIT or (self.next is not None and t < self.next): return False
        if self.resent >= self.restarts: self.state = STAYS; return False
        self.resent += 1; self.next = t + RESEND_EVERY_S; return True

    def give_up(self):
        """The start could not be sent: nothing more is tried on this connection."""
        self.resent = self.restarts
        if self.state == WAIT: self.state = STAYS
