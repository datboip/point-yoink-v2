"""A board with every other dot in a broken ring, drawn at a slant: its dots are counted and not the ring pieces, a raised
bed is not refused for what stands under its front edge, and a board that repeats does not hold the finder up."""
import os, sys, tempfile
from pathlib import Path
os.environ.setdefault("POINTYOINK_CONFIG", str(Path(tempfile.mkdtemp(prefix="bed-rings-")) / "config.json"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen"); os.environ.setdefault("POINTYOINK_NO_DEVICE", "1")
import cv2
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scanner"), str(ROOT / "tests")]
import bed as B                                                   # noqa: E402
from test_bed import CAL, random_map, render, rot3, camera_bed    # noqa: E402
from test_bed_grid import board, render_board                     # noqa: E402


def view(tilt, dist, spin=0.0):
    Bc = camera_bed(np.random.default_rng(4), tilt_deg=tilt, dist=dist); Bc[:3, 3] = [0.19 * dist, -0.03 * dist, dist]
    Bc[:3, :3] = rot3(Bc[:3, 2], np.radians(spin)) @ Bc[:3, :3]; return Bc


def drawn(Bc, M, fl, rng):
    ir, d = render_board(Bc, M, fl, rng); return cv2.GaussianBlur(ir, (0, 0), 0.8), d


def pixels(Bc, M):
    P = np.column_stack([M, np.zeros(len(M))]) @ Bc[:3, :3].T + Bc[:3, 3]
    return np.stack([CAL[0] * P[:, 0] / P[:, 2] + CAL[2], CAL[1] * P[:, 1] / P[:, 2] + CAL[3]], 1)


@pytest.mark.parametrize("tilt,dist", [(5.0, 490.0), (30.0, 460.0), (45.0, 480.0), (55.0, 480.0), (45.0, 700.0)])
def test_every_dot_and_no_piece_of_a_ring(tilt, dist):
    M, fl = board(); rng = np.random.default_rng(2)
    for spin in (0, 50, 100, 170, 260):
        Bc = view(tilt, dist, spin); ir, _ = drawn(Bc, M, fl, rng); at = pixels(Bc, M)
        assert (at > 8).all() and (at < [792, 592]).all()                    # the whole board is in the picture
        dl, inring = B.detect_marks(ir, True); D = np.linalg.norm(at[:, None] - dl[None, :, :2], axis=2); k = D.argmin(1)
        assert len(dl) == 63 and len(set(k)) == 63, (spin, len(dl))
        assert D.min(1).max() < 0.6 and (inring[k] == fl).all(), (spin, D.min(1).max(), int((inring[k] != fl).sum()))


def test_a_part_on_the_board_does_not_cost_the_dots_beside_it():
    """A coarse board (4 x 6 dots, 44 mm apart) with a bright strip along its edge and a part over one corner of it."""
    M, fl = board(4, 6, (44.0, 44.0)); rng = np.random.default_rng(2); seen = lost = extra = 0
    u, v = np.meshgrid(np.arange(800.0), np.arange(600.0)); ray = np.stack([(u - CAL[2]) / CAL[0], (v - CAL[3]) / CAL[1], np.ones_like(u)], -1)
    for tilt, dist, spin in [(t, z, s) for t in (35.0, 50.0, 60.0) for z in (420.0, 480.0) for s in range(0, 360, 30)]:
        Bc = camera_bed(np.random.default_rng(4), tilt_deg=tilt, dist=dist); c = Bc[:3, 3] = [0.19 * dist, -0.03 * dist, dist]
        Bc[:3, :3] = rot3(Bc[:3, 2], np.radians(spin)) @ Bc[:3, :3]; n = Bc[:3, 2]; q = ray * ((n @ c) / (ray @ n))[..., None] - c
        x, y = q @ Bc[:3, 0], q @ Bc[:3, 1]; ir = np.full(u.shape, 22.0)
        for k, m in enumerate(M):
            r = np.hypot(x - m[0], y - m[1]); arc = np.sin(3 * np.arctan2(y - m[1], x - m[0]) + k) > -0.6
            ir[(r < 5.5) | (fl[k] & arc & (r > 9.9) & (r < 14.3))] = 235
        ir[(x < -86) & (x > -92) & (np.abs(y) < 130)] = 230; ir[(x > -103) & (x < 17) & (y > -156) & (y < 58)] = 60
        at = pixels(Bc, M); inside = ((at > 20) & (at < [780, 580])).all(1); clear = inside & ((M[:, 0] > 17 + 6) | (M[:, 1] > 58 + 6))
        dl, _ = B.detect_marks(np.clip(cv2.GaussianBlur(ir, (0, 0), 0.8) + rng.normal(0, 2, u.shape), 0, 255).astype(np.uint8), True)
        D = np.linalg.norm(at[:, None] - dl[None, :, :2], axis=2)
        seen += int(clear.sum()); lost += int((D[clear].min(1) > 1.5).sum()); extra += int((D.min(0) > 4).sum())
    assert seen > 600 and lost <= 0.015 * seen and extra <= 0.03 * seen, (seen, lost, extra)


def test_a_mat_without_rings_is_read_as_before():
    rng = np.random.default_rng(6)
    for tilt in (20.0, 45.0, 60.0):
        M = random_map(rng); ir, _ = render(camera_bed(rng, tilt_deg=tilt, dist=300.0), M, rng)
        plain = B.detect_dots(ir); marks, inring = B.detect_marks(ir, True)
        assert len(plain) >= B.HIT_MIN and np.array_equal(plain, marks) and not inring.any()


def test_ringed_dots_are_learned_as_steadily_as_plain_ones():
    M, fl = board(); rng = np.random.default_rng(5); lr = B.BedLearner(CAL, t0=0.0); n = []
    for k in range(70):
        ir, d = drawn(view(40.0, 470.0, 6.0 * k), M, fl, rng); st = lr.add(d, ir, t=k / 3.0); n.append(st["dots"])
        if st["state"] in ("done", "failed"): break
    assert st["state"] == "done" and set(n[8:]) == {63}                     # the count on the way is the final one
    b = lr.result(); D = np.linalg.norm(b.map2d[:, None] - b.map2d[None], axis=2)
    assert len(b) == 63 and int(b.ringed.sum()) == 32
    assert np.median(b.dots[b.ringed, 3]) < 1.5 * np.median(b.dots[~b.ringed, 3]) + 0.05 and b.dots[:, 3].max() < 1.0
    np.fill_diagonal(D, 1e9); assert np.abs(D.min(1) - 22.0).max() < 0.5


def scene(Bc, half, low, z=0.0):
    """Depth of a rectangle (half sizes, bed frame) z mm over the bed's plane, over a wide level `low` mm under that plane."""
    u, v = np.meshgrid(np.arange(800.0), np.arange(600.0)); ray = np.stack([(u - CAL[2]) / CAL[0], (v - CAL[3]) / CAL[1], np.ones_like(u)], -1)
    n, c = Bc[:3, 2], Bc[:3, 3]; t = (n @ (c + z * n)) / (ray @ n); q = ray * t[..., None] - c
    on = (np.abs(q @ Bc[:3, 0]) < half[0]) & (np.abs(q @ Bc[:3, 1]) < half[1])
    return on, np.where(on, t, (n @ (c - low * n)) / (ray @ n))


def test_what_stands_under_a_raised_bed_is_not_seen_through_it():
    Bc = view(45.0, 480.0); n, c = Bc[:3, 2], Bc[:3, 3]; o = B.Outline("rect", (0, 0), width=150.0, depth=194.0)
    hit = B.Hit(n=n, off=float(-n @ c), centre=c, x_axis=Bc[:3, 0], B_cam=Bc)
    for low in (15.0, 60.0, 120.0):
        on, z = scene(Bc, (75.0, 97.0), low)
        for share in (0.0, 0.05, 1.0):                                        # a black bed gives little depth of its own, or none
            d = np.round(np.where(on & (np.random.default_rng(1).random(on.shape) >= share), 0, z) * 10).astype(np.uint16)
            assert B.v1_nothing_beneath(d, CAL, hit, o) < B.V1_MAX, (low, share)
    # a flat face on top of a part, taken for the bed: the table is seen through the rest of its outline
    for low in (15.0, 60.0):
        _, z = scene(Bc, (40.0, 40.0), low); d = np.round(z * 10).astype(np.uint16)
        assert B.v1_nothing_beneath(d, CAL, hit, o) > 0.3


@pytest.mark.parametrize("off", [0.0, 1.1])
def test_a_board_that_repeats_is_given_up_after_one_look(monkeypatch, off):
    """off: mm (per axis) by which the learned dots are misplaced, as on a map that was learned with pieces of the rings in it."""
    M, fl = board(); rng = np.random.default_rng(3); ir, d = drawn(view(40.0, 470.0, 20.0), M, fl, rng); calls = []
    at = M + np.random.default_rng(8).normal(0, off, M.shape)
    b = B.BedModel(dots=np.column_stack([at, np.full(63, 50), np.full(63, 0.3)]), outline=B.fit_outline(M, 6.0), ringed=fl, board="ringed")
    match = B.register_2d; monkeypatch.setattr(B, "register_2d", lambda *a, **k: calls.append(1) or match(*a, **k))
    assert B.find_bed(d, ir, CAL, b) is None and len(calls) == 1
