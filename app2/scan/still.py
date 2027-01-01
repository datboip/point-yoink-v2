# SPDX-License-Identifier: AGPL-3.0-or-later
"""What stands still beside a turning bed: the box it stands on, a tool next to it, the table. It must not steer the
tracker (which would then follow the still thing while the bed and the part turn) nor get into the model. Two rules, on
a frame the depth under the bed is already cut from (bedcut.py) and with the bed placed by its dots:

  under the bed's plane, beside the bed: gone, unless the depth picture joins it to something standing over the bed
    (a part hanging down past the bed's edge);
  over the plane, past the farthest the bed's corners reach, and not joined to anything over the bed: gone once it was
    seen in the same place while the bed turned TURN_DEG. Until the bed has turned that far it is kept but does not
    steer (steer, in look's answer); after that whatever moved steers again (a piece of a part that hangs over).

Inside the circle the bed's corners sweep nothing can stand still but the bed's own middle, so all of that stays."""
import numpy as np, cv2
from app2.scan.bedcut import BELOW_MM, RIM_MM

TURN_DEG = 20.0         # the bed turned this far while a thing beside it stayed where it was: it stands still
SAME_MM = 3.0           # ... the same place: its depth within this
JUMP_MM = 3.0           # neighboring pixels further apart than this are not one surface (track.clean_frame's own cut)
OVER_MIN = 60           # pixels over the bed that make a surface part of what stands on it
SEEN_AGAIN = 0.7        # this share of what was cut is still there: the scanner has not moved
STILL_SHARE = 0.3       # a surface with this share of its pixels seen standing still stands still


class StillThings:
    def __init__(self, cal, w, h):
        fx, fy, cx, cy = cal; self.shape = (int(h), int(w))
        self.X = ((np.arange(w) - cx) / fx).astype(np.float32)[None]; self.Y = ((np.arange(h) - cy) / fy).astype(np.float32)[:, None]
        self.reset()

        self.last = None                    # what was cut last: (flat indices, their depths, the bed)

    def reset(self): self.geo = None; self.start = None; self.was = None; self.since = None

    def same_place(self, d):
        """The bed as it was last seen, while the still things cut then are still where they were: the scanner has not
        moved. For a Continue whose dots are not found yet. Else None."""
        if self.last is None or d.shape != self.shape: return None
        at, was, geo = self.last; now = d.reshape(-1)[at].astype(np.int32)
        return geo if np.count_nonzero(np.abs(now - was) <= SAME_MM * 10) >= SEEN_AGAIN * len(at) else None

    def _moved(self, n, c):
        """The bed is not where it was in the picture (the scanner moved): what was seen before says nothing now."""
        return self.geo is None or self.geo[0] @ n < np.cos(np.radians(1.5)) or np.linalg.norm(self.geo[1] - c) > 4.0

    def look(self, d, geo, turn=None):
        """(flat indices to cut, flat indices that may not steer the tracker yet) of a depth frame (uint16, 0.1 mm).
        geo: the bed (n, off, centre, size) in the camera frame. turn: how far the bed has turned (deg, any start), or None
        when it is not known or the scanner is not standing still: then only the first rule holds."""
        no = np.zeros(0, np.intp); n, off, c, size = geo
        if c is None or size is None or d.shape != self.shape: return no, no
        n = np.asarray(n, np.float64); c = np.asarray(c, np.float64); z = d * np.float32(0.1); has = d > 0
        X, Y = z * self.X, z * self.Y
        high = X * np.float32(n[0]) + Y * np.float32(n[1]) + z * np.float32(n[2]) + np.float32(off)
        far = np.sqrt(np.maximum((X - np.float32(c[0])) ** 2 + (Y - np.float32(c[1])) ** 2 + (z - np.float32(c[2])) ** 2 - high * high, 0)) > float(size) + RIM_MM
        under = has & (high < -BELOW_MM); beside = has & far & ~under
        if not (under.any() or beside.any()): return no, no
        one = has.copy(); dx = np.abs(np.diff(z, axis=1)) > JUMP_MM; dy = np.abs(np.diff(z, axis=0)) > JUMP_MM
        one[:, 1:] &= ~dx; one[:, :-1] &= ~dx; one[1:] &= ~dy; one[:-1] &= ~dy
        count, lab = cv2.connectedComponents(one.astype(np.uint8), connectivity=4)
        joined = np.bincount(lab[has & ~far & (high > BELOW_MM)], minlength=count) >= OVER_MIN; joined[0] = False
        part = joined[lab]; gone = under & ~part
        beside &= cv2.dilate(part.astype(np.uint8), np.ones((3, 3), np.uint8)) == 0       # the part's own outline pixels are the part
        wait = np.zeros_like(gone)
        if turn is not None:
            if self._moved(n, c): self.geo = (n, c); self.start = turn; self.was = np.zeros(self.shape, np.uint16); self.since = np.zeros(self.shape, np.float32)
            same = beside & (self.was > 0) & (np.abs(d.astype(np.int32) - self.was) <= SAME_MM * 10); new = beside & ~same
            self.was[new] = d[new]; self.since[new] = turn
            still = same & (np.abs(turn - self.since) >= TURN_DEG)
            share = np.bincount(lab[still], minlength=count) >= STILL_SHARE * np.maximum(np.bincount(lab[beside], minlength=count), 1); share[0] = False
            stands = beside & (still | share[lab]); gone |= stands
            if abs(turn - self.start) < TURN_DEG: wait = beside & ~stands
        else: self.reset()
        gone = np.flatnonzero(gone)
        if len(gone) >= 10 * OVER_MIN: self.last = (gone, d.reshape(-1)[gone].astype(np.int32), geo)
        return gone, np.flatnonzero(wait)
