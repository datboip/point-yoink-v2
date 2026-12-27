# SPDX-License-Identifier: AGPL-3.0-or-later
"""Auto range measures in the middle of the depth picture, whatever its size. For an 800x600 picture the answers are the
ones it always gave, value for value; for a smaller picture (640x512, 640x400) the window is centered instead of sitting
toward the bottom right. Made-up pictures only."""
import numpy as np
import pytest
from app2.scan import profiles
from app2.scan.assist import RANGE_STEP_MM, AutoRange


class PlainAutoRange(AutoRange):
    """Auto range as it was: the window of an 800x600 picture, used for every picture."""
    def update(self, d):
        W, H = 800, 600
        c = d[H // 5: H * 4 // 5, W // 5: W * 4 // 5]
        z = c[c > 0].astype(np.float32) * 0.1
        if z.size < 2000: return None
        hist, edges = np.histogram(z, bins=np.arange(50, 1000, 10))
        big = np.nonzero(hist > 0.05 * hist.max())[0]
        if not len(big): return None
        z_front = edges[big[0]]
        body = z[(z >= z_front) & (z <= z_front + 250)]
        lo = max(50.0, float(np.percentile(body, 1)) - 40); hi = float(np.percentile(body, 99)) + 40
        cur = self.rng
        if cur is None: self.rng = (lo, hi); self.wide = self.tight = 0
        else:
            wide = lo < cur[0] - 10 or hi > cur[1] + 10; tight = not wide and (lo > cur[0] + 30 or hi < cur[1] - 30)
            self.wide = self.wide + 1 if wide else 0
            self.tight = self.tight + 1 if tight else 0
            if self.wide >= 3: self.rng = (min(lo, cur[0]), max(hi, cur[1])); self.wide = 0
            elif self.tight >= 30: self.rng = (lo, hi); self.tight = 0
            else: return None
        return int(round(self.rng[0] / RANGE_STEP_MM) * RANGE_STEP_MM), int(round(self.rng[1] / RANGE_STEP_MM) * RANGE_STEP_MM)


def pictures(w, h, n=140, seed=3):
    """A run of depth pictures: a part that comes nearer, leaves the window, comes back, with holes, noise and a wall
    off to one side; some of them empty, some with too little depth to measure."""
    rng = np.random.default_rng(seed); out = []
    for k in range(n):
        d = np.zeros((h, w), np.uint16)
        if k % 17 == 5: out.append(d); continue                              # an empty picture
        near = 2200 + 900 * np.sin(k / 9.0) + (1500 if 60 <= k < 75 else 0)
        y0, x0 = int(h * (.25 + .2 * np.sin(k / 5.0))), int(w * (.25 + .2 * np.cos(k / 7.0)))
        d[y0: y0 + h // 3, x0: x0 + w // 3] = np.clip(near + rng.normal(0, 30, (h // 3, w // 3)), 1, 65535).astype(np.uint16)
        d[:, : w // 6] = 5200 + (k % 5) * 40                                   # a wall at the left edge
        d[rng.random((h, w)) < .15] = 0                                        # holes
        if k % 23 == 11: d[:] = 0; d[h // 2: h // 2 + 20, w // 2: w // 2 + 50] = 3000     # too little to measure
        out.append(d)
    return out


def test_an_800x600_picture_gives_exactly_what_it_gave():
    assert profiles.MIRACO.size == (800, 600)
    new, plain = AutoRange(), PlainAutoRange(); answers = []
    for d in pictures(800, 600):
        a, b = new.update(d), plain.update(d); answers.append(a)
        assert a == b and type(a) is type(b) and new.rng == plain.rng and (new.wide, new.tight) == (plain.wide, plain.tight)
    assert sum(a is not None for a in answers) >= 5 and len({a for a in answers if a}) >= 3      # it did move, several times


BAND = 16


def seen_bands(w, h, rows):
    """Where in a w x h picture Auto range sees a 16 pixel band of depth lying across it (rows) or down it (columns):
    the band's first pixel, for every band it could measure. Found from outside, by whether it answers."""
    out = []
    for at in range(0, (h if rows else w) - BAND + 1, 4):
        d = np.zeros((h, w), np.uint16)
        if rows: d[at: at + BAND] = 3000
        else: d[:, at: at + BAND] = 3000
        if AutoRange().update(d) is not None: out.append(at)
    return out


@pytest.mark.parametrize('model', sorted(profiles.PROFILES))
def test_the_window_is_the_middle_of_the_scanners_own_picture(model):
    w, h = profiles.get(model).size
    for size, rows in ((h, True), (w, False)):
        seen = seen_bands(w, h, rows); assert seen
        first, last = seen[0], size - (seen[-1] + BAND)                    # untouched pixels before and after
        assert abs(first - last) <= 4, (model, rows, first, last)          # the same room on both sides, to the probe's step
        assert abs(first + BAND / 2 - size / 5) <= BAND                    # and it starts a fifth of the way in


@pytest.mark.parametrize('model', sorted(profiles.PROFILES))
def test_something_at_the_right_or_bottom_edge_is_left_out_like_the_same_thing_at_the_left_or_top(model):
    w, h = profiles.get(model).size
    table = np.full((h, w), 4200, np.uint16)                               # a flat scene 420 mm away
    alone = AutoRange().update(table); assert alone is not None
    for name, cut in (('right', (slice(None), slice(w - w // 8, w))), ('bottom', (slice(h - h // 8, h), slice(None))),
                      ('left', (slice(None), slice(0, w // 8))), ('top', (slice(0, h // 8), slice(None)))):
        d = table.copy(); d[cut] = 1500                                    # a hand 150 mm away, in the outer eighth of the picture
        assert AutoRange().update(d) == alone, (model, name)
