# SPDX-License-Identifier: AGPL-3.0-or-later
"""Bed dots in a dim IR picture (a low IR gain for a shiny part, a bright wall behind the bed): each dot has too few
pixels over the fixed brightness floor to count as one. The bed is still found, a picture with no dots gives no bed, a
bright picture is read exactly as before, and a bed is never learned from the dim look."""
import os, sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scanner"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bed as B          # noqa: E402
from test_bed import CAL, random_map, camera_bed          # noqa: E402


def picture(Bcam, M2, rng, dot=95, blobs=4, radius=97.0, dot_r=3.75, lift=0.8):
    """IR and depth, 800 x 600: a dark platter (28) with dots of brightness dot in front of a gray gradient (70 at the
    left to 250 at the right, a lit wall), and a few bright blobs on the platter that are not dots."""
    fx, fy, cx, cy = CAL
    u, v = np.meshgrid(np.arange(800, dtype=float), np.arange(600, dtype=float))
    ray = np.stack([(u - cx) / fx, (v - cy) / fy, np.ones_like(u)], -1)
    n = Bcam[:3, 2]; c = Bcam[:3, 3]; off = -n @ c
    t = -off / (ray @ n); q = ray * t[..., None] - c; bx, by = q @ Bcam[:3, 0], q @ Bcam[:3, 1]
    disc = (t > 0) & (np.hypot(bx, by) < radius)
    dmin = np.full(u.shape, 1e9)
    for m in M2: dmin = np.minimum(dmin, np.hypot(bx - m[0], by - m[1]))
    on_dot = disc & (dmin < dot_r)
    ir = np.where(disc, 28.0, 70 + 180 * u / 799) + rng.normal(0, 2, u.shape)
    ir[on_dot] = dot
    d = np.zeros(u.shape)
    keep = disc & ~on_dot & (rng.random(u.shape) < 0.5); d[keep] = t[keep]
    high = on_dot & (rng.random(u.shape) < 0.4); d[high] = (-(off - lift) / (ray @ n))[high]
    vs, us = np.nonzero(disc & (dmin > 12) & (np.hypot(bx, by) < radius - 15))
    for k in rng.choice(len(vs), blobs, replace=False): ir[vs[k] - 3:vs[k] + 4, us[k] - 3:us[k] + 4] = 240
    return np.clip(ir, 0, 255).astype(np.uint8), np.round(d * 10).astype(np.uint16)


def a_bed(rng):
    M = random_map(rng)
    return M, B.BedModel(dots=np.column_stack([M, np.full(len(M), 10), np.full(len(M), 0.5)]), radius_mm=97.0, lift_mm=0.8)


def first_look(ir):
    """The dots at the fixed floor, as detect_marks has always read a bright picture."""
    p99 = int(np.searchsorted(np.cumsum(np.bincount(ir.ravel(), minlength=256)), 0.99 * ir.size))
    return np.array(B._dots_at(ir, max(B.DOT_THR_FLOOR, p99 // 2)), np.float64).reshape(-1, 7)[:, :6]


def test_dim_dots_under_the_floor_still_place_the_bed():
    rng = np.random.default_rng(11)
    for trial in range(3):
        M, bed = a_bed(rng); Bc = camera_bed(rng); ir, d = picture(Bc, M, rng)
        assert len(B.detect_marks(ir)[0]) < B.HIT_MIN          # the floor sees only the blobs that are not dots
        h = B.find_bed(d, ir, CAL, bed)
        assert h is not None, "trial %d" % trial
        assert h.inliers >= 12 and h.inliers >= B.HIT_RATIO * h.runner_up and h.rms <= B.HIT_RMS
        assert B.ang_deg(h.n, Bc[:3, 2]) < 0.6 and B.ang_deg(h.x_axis, Bc[:3, 0]) < 1.0
        assert np.linalg.norm(h.centre - Bc[:3, 3]) < 2.0


def test_dim_dots_are_found_when_the_scan_hands_in_its_own_dots():
    rng = np.random.default_rng(12); M, bed = a_bed(rng); Bc = camera_bed(rng); ir, d = picture(Bc, M, rng)
    h = B.find_bed(d, ir, CAL, bed, dots=B.detect_dots(ir))
    assert h is not None and h.n_dots >= 15 and np.linalg.norm(h.centre - Bc[:3, 3]) < 2.0


def test_a_picture_with_no_dots_gives_no_bed():
    rng = np.random.default_rng(13)
    for blobs in (4, 12, 25):
        M, bed = a_bed(rng); ir, d = picture(camera_bed(rng), np.zeros((0, 2)), rng, blobs=blobs)
        assert B.find_bed(d, ir, CAL, bed) is None, "%d blobs" % blobs


def test_dim_dots_of_another_bed_give_no_bed():
    rng = np.random.default_rng(14)
    for trial in range(3):
        M, bed = a_bed(rng); other = random_map(rng); ir, d = picture(camera_bed(rng), other, rng)
        assert B.find_bed(d, ir, CAL, bed) is None, "trial %d" % trial


def test_a_bright_picture_is_read_as_before(monkeypatch):
    rng = np.random.default_rng(15); M, bed = a_bed(rng); Bc = camera_bed(rng); ir, d = picture(Bc, M, rng, dot=235)
    dots = B.detect_marks(ir)[0]
    assert len(dots) >= 15 and np.array_equal(dots, first_look(ir))
    looks = []; real = B.detect_marks
    monkeypatch.setattr(B, "detect_marks", lambda *a, **k: looks.append(k.get("dim", False)) or real(*a, **k))
    h = B.find_bed(d, ir, CAL, bed)
    assert h is not None and looks == [False]          # the first look hit: the dim look is never taken
    assert np.array_equal(h.dots_px, dots[:, :3])


def test_a_bed_is_never_learned_from_the_dim_look(monkeypatch):
    rng = np.random.default_rng(16); M, bed = a_bed(rng); ir, d = picture(camera_bed(rng), M, rng)
    looks = []; real = B.detect_marks
    monkeypatch.setattr(B, "detect_marks", lambda *a, **k: looks.append(k.get("dim", False)) or real(*a, **k))
    learner = B.BedLearner(CAL)
    for k in range(3): learner.add(d, ir, t=float(k))
    B.pool_features(d, ir, CAL)
    assert looks and not any(looks)
    assert len(learner.last[0]) < B.HIT_MIN          # the learner saw the blobs only, as it did before


def test_the_dim_look_reads_the_platter_only_where_it_is_darker_than_its_dots():
    ir = np.full((80, 80), 28, np.uint8); d = np.full((80, 80), 3000, np.uint16)
    ir[:, 44:] = 70; d[:, 44:] = 2800          # a dim part beside the dot: darker than DARK_IR, brighter than the dim level
    ir[36:45, 36:45] = 110
    dots = np.array([[40.0, 40.0, 4.5, 81.0, 9.0, 9.0]])
    both = B.ring_depth_points(d, ir, CAL, dots); platter = B.ring_depth_points(d, ir, CAL, dots, dark=60)
    assert both[:, 2].min() < 290 and len(platter) > 20 and platter[:, 2].min() > 290
    assert B.dim_level(np.full((40, 40), 255, np.uint8)) == 63 and B.dim_level(np.full((40, 40), 60, np.uint8)) == 25


def test_the_scan_counts_the_dots_of_the_look_that_found_the_bed():
    """A bed found on the dim look is not reported as out of view: the finder job hands back that look's dot count."""
    import types
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    from app2.scan import bed_adapter as A
    rng = np.random.default_rng(12); M, bed = a_bed(rng); Bc = camera_bed(rng); ir, d = picture(Bc, M, rng)
    assert len(B.detect_marks(ir)[0]) < B.HIT_MIN
    me = types.SimpleNamespace(cal=CAL, ran={})
    out = A.ScannerBed._run_job(me, dict(kind="find", d=d, ir=ir, bed=bed, prior=None))
    assert out.get("error") is None and out["res"] is not None
    assert out["n_dots"] == out["res"].n_dots >= B.HIT_MIN
