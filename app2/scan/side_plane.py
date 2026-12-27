# SPDX-License-Identifier: AGPL-3.0-or-later
"""A scanning side's SidePlane (Auto remove base, the turn dial), with a spin axis that costs the same on a long side.

table_plane.SidePlane.spin_axis joins every tracked frame's sampled points on each call, only to see which way the axis
points: from the points to the camera. The turn dial and Auto gain ask for it several times a second while a side
records, and a long side holds more than a million points. Here the points' sum is carried from call to call and the
unchanged maths get all the points as one: their mean. The sum is added up in the order and number type
np.concatenate(pts).mean(0) uses, so it is the same number and the same axis."""
import numpy as np
import table_plane


class SidePlane(table_plane.SidePlane):
    def __init__(self): super().__init__(); self._summed = None    # (blocks summed, the last of them, their sum, points)

    def _point_mean(self):
        """np.concatenate(self.pts).mean(0) as a 1 x 3 block, empty when there are no points. Frames are only added at
        the end of pts and taken off its end (Back), so the kept sum still stands when the blocks it covers are the
        list's first ones: the last block it summed is still in its place. Else it starts over."""
        n = len(self.pts); k, last, total, points = self._summed or (0, None, None, 0)
        if k > n or (k and self.pts[k - 1] is not last): k, total, points = 0, None, 0
        for block in self.pts[k:]:
            if len(block): total = np.concatenate([block] if total is None else [total[None], block]).sum(0); points += len(block)
        self._summed = (n, self.pts[n - 1], total, points) if n else None
        return (total / np.intp(points)).astype(total.dtype)[None] if points else np.zeros((0, 3), np.float32)

    def spin_axis(self, min_arc_mm=15.0): return _Summed(self).spin_axis(min_arc_mm)


class _Summed(table_plane.SidePlane):
    """A scanning side's camera centers, with its points standing as one (their mean), worked out only when the axis
    maths get as far as asking for the points."""
    def __init__(self, plane): self.centres = plane.centres; self._plane = plane
    pts = property(lambda self: [self._plane._point_mean()])
