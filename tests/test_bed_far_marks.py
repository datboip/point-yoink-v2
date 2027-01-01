# SPDX-License-Identifier: AGPL-3.0-or-later
"""A bed seen nearly edge-on: marks behind it (a wall, a label) land far out on its plane. They must not make the one
good placement count as two, the bed must stay placed through one missed look, and the part is what stands on it."""
import os, sys, types
import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scanner"))
import bed as B          # noqa: E402
from app2.scan import framing          # noqa: E402
from app2.scan.bed_observer import BedObserver          # noqa: E402
from app2.scan.session_framing import FramingSession          # noqa: E402


def rot2(a): return np.array([[np.cos(a), -np.sin(a)], [np.sin(a), np.cos(a)]])


def dot_map(rng, n=29, rmin=15, rmax=95, gap=18.0):
    out = []
    while len(out) < n:
        r = np.sqrt(rng.uniform(rmin ** 2, rmax ** 2)); a = rng.uniform(0, 2 * np.pi); p = np.array([r * np.cos(a), r * np.sin(a)])
        if all(np.linalg.norm(p - q) >= gap for q in out): out.append(p)
    return np.array(out)


def edge_on_look(rng, M, seen=8, far=5):
    """Frame dots of a bed seen edge-on: a few of its dots, and marks that lie 250 to 450 mm past it on its plane."""
    a = rng.uniform(-np.pi, np.pi); t = rng.uniform(-40, 40, 2)
    on = M[rng.permutation(len(M))[:seen]] + rng.normal(0, 0.35, (seen, 2))
    out = np.column_stack([rng.uniform(250, 450, far), rng.uniform(-120, 120, far)])
    return (np.vstack([on, out]) - t) @ rot2(a), a, t


def test_marks_far_behind_the_bed_do_not_make_one_placement_count_as_two():
    rng = np.random.default_rng(5)
    for trial in range(40):
        M = dot_map(rng); F, a, t = edge_on_look(rng, M)
        r = B.register_2d(F, M)
        assert B.is_hit(r), "trial %d: %s" % (trial, None if r is None else (r.inliers, r.runner_up, r.rms))
        assert np.degrees(abs((np.arctan2(r.R[1, 0], r.R[0, 0]) - a + np.pi) % (2 * np.pi) - np.pi)) < 1.5
        assert np.linalg.norm(-r.R.T @ r.t - (-rot2(a).T @ t)) < 2.0          # the bed's middle, in frame coordinates


def test_a_pattern_that_matches_two_ways_is_still_not_a_match_with_far_marks():
    rng = np.random.default_rng(6); hits = 0
    grid = np.array([[x, y] for x in range(-80, 81, 20) for y in range(-80, 81, 20)], float)
    ring = np.array([[80 * np.cos(a), 80 * np.sin(a)] for a in np.linspace(0, 2 * np.pi, 13)[:-1]])
    for trial in range(40):
        for M in (grid, ring):
            hits += B.is_hit(B.register_2d(edge_on_look(rng, M)[0], M))
        hits += B.is_hit(B.register_2d(edge_on_look(rng, dot_map(rng))[0], dot_map(rng)))     # another bed's dots
    assert hits == 0


# ---------------------------------------------------------------------------------------------- the part on the bed
CAL = (600.0, 600.0, 320.0, 200.0)
TILT = np.radians(10.0)                                      # the camera looks 10 degrees above the bed's surface
N = np.array([0.0, -np.cos(TILT), -np.sin(TILT)])            # up from the bed
CENTER = np.array([0.0, 60.0, 450.0]); RADIUS = 60.0
GEO = (N, float(-N @ CENTER), CENTER, RADIUS)
WALL_MM = 634.0


def scene(parts=(), wall=WALL_MM):
    """Depth (0.1 mm) of a round bed with a wall behind it. parts: (half width, height above the bed, depth at its
    foot, depth at its top) of an upright face standing on the bed, all mm."""
    v, u = np.mgrid[:400, :640]; x = (u - CAL[2]) / CAL[0]; y = (v - CAL[3]) / CAL[1]
    z = np.full(u.shape, wall if wall else 0.0)
    den = N[0] * x + N[1] * y + N[2]
    with np.errstate(divide="ignore", invalid="ignore"): zb = -GEO[1] / den
    P = np.dstack([x * zb, y * zb, zb]); on = (zb > 0) & (np.linalg.norm(P - CENTER, axis=2) <= RADIUS)
    z[on] = zb[on]
    for half, height, foot, top in parts:
        foot_y = (-GEO[1] - N[2] * foot) / N[1]                # where the face at this depth meets the bed
        rise = np.clip((foot_y - y * foot) / height, 0, 1)     # 0 at the foot, 1 at the top (to first order)
        zp = foot + (top - foot) * rise
        face = (np.abs(x * zp) <= half) & (y * zp <= foot_y) & (y * zp >= foot_y - height)
        z[face] = zp[face]
    return np.round(z * 10).astype(np.uint16)


def part(depth): return framing.analyze(depth, CAL, GEO)


def test_the_part_is_the_can_on_the_bed_and_not_the_wall_behind_it():
    s = part(scene([(30, 100, 440, 440)]))
    assert s["source"] == "part" and abs(s["depth_mm"] - 440) < 2 and s["range_mm"][1] < 470
    u0, v0, u1, v1 = s["rect"]; assert u1 - u0 < 100 and s["points"] < 0.1 * s["valid_pixels"]
    assert not s["mask"][scene([(30, 100, 440, 440)]) > 6000].any()


def test_a_tall_part_is_kept_whole():
    d = scene([(25, 240, 440, 440)]); s = part(d)
    assert s["mask"][d == 4400].mean() > 0.95 and s["range_mm"][1] < 470


def test_a_part_wider_than_the_bed_is_kept_whole():
    d = scene([(110, 80, 440, 440)]); s = part(d)
    assert s["mask"][d == 4400].mean() > 0.95 and s["rect"][2] - s["rect"][0] > 280 and s["range_mm"][1] < 470


def test_a_part_leaning_back_toward_the_wall_is_kept_and_the_wall_is_not():
    d = scene([(30, 150, 440, 600)]); s = part(d)
    assert 570 < s["observed_range_mm"][1] < 605 and s["observed_range_mm"][0] < 445
    assert not s["mask"][d > 6200].any()


def test_an_empty_bed_with_a_wall_behind_it_shows_no_part():
    s = part(scene())
    assert s["source"] == "part" and s["rect"] is None and s["points"] == 0 and s["depth_mm"] is None


# ---------------------------------------------------------------------------------------------- one missed look
def test_the_bed_stays_placed_through_a_missed_look_and_no_longer(monkeypatch):
    import scanner.bed as SB
    model = types.SimpleNamespace(outline=None, radius=RADIUS, rim_markers=None, dot_diam_mm=None)
    hit = types.SimpleNamespace(n=N, off=GEO[1], centre=CENTER, x_axis=np.array([1.0, 0.0, 0.0]))
    looks = iter([hit, None, None, None])
    monkeypatch.setattr(SB, "find_bed", lambda *a, **k: next(looks))
    monkeypatch.setattr("app2.scan.bed_adapter._shape", lambda m, x: RADIUS)
    monkeypatch.setattr("app2.scan.bed_observer.detect_markers", lambda *a, **k: [])
    ob = BedObserver(CAL, model, 3.0); ob.rim = types.SimpleNamespace(update=lambda *a, **k: None)
    d = scene([(30, 100, 440, 440)]); ir = np.zeros(d.shape, np.uint8); session = FramingSession()
    try:
        seen = []
        for now in (0.0, 0.3, 2.9, 3.3):
            session._bed_live = ob.measure(d, ir, now); geo = session._frame_geometry()
            seen.append(None if geo is None else framing.analyze(d, CAL, geo)["depth_mm"])
    finally: ob.close()
    assert [None if m is None else round(m) for m in seen] == [440, 440, 440, None]
    assert session._bed_live["bed_seen"] is False and session._bed_live["angle_deg"] is None     # the needle still waits for dots
