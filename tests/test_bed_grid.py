"""Learn bed counts the dots itself: the grid check on made-up beds, what the result says, and that nothing asks."""
import os, sys, tempfile
from pathlib import Path
from types import SimpleNamespace
os.environ["POINTYOINK_CONFIG"] = str(Path(tempfile.mkdtemp(prefix="bed-grid-")) / "config.json")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen"); os.environ.setdefault("POINTYOINK_NO_DEVICE", "1")
import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scanner"), str(ROOT / "tests")]
import bed as B                                                   # noqa: E402
from test_bed import CAL, random_map, rot2, rot3, camera_bed      # noqa: E402
from app2.scan.bed_adapter import ScannerBed, learned_text, map_text      # noqa: E402


def board(rows=7, cols=9, step=(22.0, 22.0)):
    """A rows x cols board about its middle, and which dots sit in rings (every other one)."""
    ij = np.stack(np.meshgrid(np.arange(rows), np.arange(cols), indexing="ij"), -1).reshape(-1, 2)
    return (ij - [(rows - 1) / 2, (cols - 1) / 2]) * step, ij.sum(1) % 2 == 0


def size(g): return None if g is None else (g["rows"], g["cols"], g["empty"])


def learned(M, ringed=None, **quality):
    q = dict(grid=B.find_grid(M), seldom=0, turned_deg=371.0, ringed=0 if ringed is None else int(np.sum(ringed))); q.update(quality)
    return B.BedModel(dots=np.column_stack([M, np.full(len(M), 50), np.full(len(M), 0.3)]), outline=B.fit_outline(M, 6.0), quality=q,
                      ringed=ringed, board=None if ringed is None else "ringed", lift_mm=0.5)


@pytest.mark.parametrize("angle", [0, 13, 45, 88, 200])
@pytest.mark.parametrize("step", [(22.0, 22.0), (20.0, 31.0), (20.0, 23.0)])
def test_a_grid_is_found_at_any_angle_and_with_noise(angle, step):
    M, _ = board(step=step)
    for noise in (0.0, 0.7):
        X = M @ rot2(np.radians(angle)).T + [30, -12] + np.random.default_rng(1).normal(0, noise, M.shape)
        assert size(B.find_grid(X)) == (7, 9, 0)
        g = B.find_grid(np.delete(X, [0, 31], 0)); assert size(g) == (7, 9, 2)


def test_scattered_and_round_layouts_are_no_grid():
    for seed in range(200):
        rng = np.random.default_rng(seed); assert B.find_grid(random_map(rng, n=int(rng.integers(12, 36)))) is None
    rings = np.concatenate([[r * np.array([np.cos(a), np.sin(a)]) for a in np.arange(n) * 2 * np.pi / n] for r, n in ((22, 6), (44, 12), (66, 18), (88, 24))])
    assert B.find_grid(rings) is None
    i, j = np.meshgrid(np.arange(7), np.arange(7)); hexes = np.stack([i * 20 + j * 10, j * 17.32], -1).reshape(-1, 2).astype(float)
    assert B.find_grid(hexes) is None
    assert B.find_grid(np.zeros((0, 2))) is None and B.find_grid(np.zeros((20, 2))) is None
    assert B.find_grid(np.column_stack([np.arange(20) * 20.0, np.zeros(20)])) is None      # one row


def test_a_grid_seen_only_in_part():
    M, fl = board()
    cut = M[:, 0] + M[:, 1] < 95                                      # one corner never seen
    g = B.find_grid(M[cut]); assert size(g) == (7, 9, int((~cut).sum())) and g["empty"] > 2
    assert "%d places at the grid's corners have no dot" % g["empty"] in map_text(learned(M[cut], fl[cut]))
    rows = M[:, 0] < 50                                               # a whole row never seen leaves no trace: no claim
    b = learned(M[rows]); assert size(b.quality["grid"]) == (6, 9, 0)
    assert "54 dots, 6 x 9" in learned_text(b) and "complete" not in map_text(b)
    assert B.find_grid(M[M[:, 0] + M[:, 1] < -10]) is None            # under half of it: not called a grid


def test_what_the_result_says():
    M, fl = board(); b = learned(M, fl)
    assert learned_text(b).startswith("63 dots, 7 x 9, bed ") and map_text(b) == "Every place in the grid has a dot."
    assert map_text(learned(M, turned_deg=101.8)) == map_text(b)                 # finished early on color: the grid is full all the same
    keep = np.ones(63, bool); keep[[20, 40]] = False; b = learned(M[keep], fl[keep])
    assert "61 dots, 7 x 9" in learned_text(b) and map_text(b) == "2 places in the grid have no dot: turn once more, or keep it."
    keep[20] = True; assert map_text(learned(M[keep], fl[keep])).startswith("1 place in the grid has no dot")
    assert "1 dot is off the grid" in map_text(learned(np.vstack([M, [100.0, 7.0]])))
    mat = random_map(np.random.default_rng(3)); again = "If the Bed picture misses dots, learn it again."
    assert " x " not in learned_text(learned(mat)) and map_text(learned(mat)) == again
    assert map_text(learned(mat, seldom=3)) == "3 spots were seen too seldom to keep. " + again
    assert map_text(learned(mat, turned_deg=101.8)) == "Color finished it early, at 101 of 360 deg. " + again
    old = B.BedModel.from_json({k: v for k, v in learned(mat).to_json().items() if k != "quality"})      # saved before this
    assert len(old) == len(mat) and map_text(old) == ""


def test_corners_without_dots_are_not_called_missing():
    G, _ = board(9, 9, (20.0, 20.0)); disc = G[np.linalg.norm(G, axis=1) < 85]
    M, fl = board(); cut = np.delete(M, [0, 8, 54, 62], 0)
    for X, n in ((disc, 81 - len(disc)), (cut, 4)):
        assert map_text(learned(X)) == "%d places at the grid's corners have no dot: fine if the bed has none there." % n
    b = learned(M[fl]); assert b.quality["grid"] is None and "no dot" not in map_text(b)       # every other place: staggered


def test_pieces_of_a_ring_are_no_dots():
    M, fl = board(step=(25.0, 25.0)); at = np.radians(np.arange(0, 360, 40)); far = 8.2 * np.stack([np.cos(at), np.sin(at)], -1)
    X = np.vstack([M, M[fl][:9] + far]); g, arc = B._grid_arcs(X)
    assert size(g) == (7, 9, 0) and g["off"] == 0 and list(np.nonzero(arc)[0]) == list(range(63, 72))
    g, arc = B._grid_arcs(np.vstack([X, [12.5, 12.5]])); assert g["off"] == 1 and arc.sum() == 9      # mid between four dots: a stray


def test_a_stray_in_line_with_the_grid_adds_no_row():
    M, _ = board()
    for stray in ([88.0, 0.0], [110.0, 22.0], [0.0, -110.0], [88.0, 110.0]):
        g = B.find_grid(np.vstack([M, stray])); assert size(g) == (7, 9, 0) and g["off"] == 1, (stray, g)
    for n in (9, 11):                                                 # one dot at each side of a round bed
        G, _ = board(n, n, (20.0, 20.0)); g = B.find_grid(G[np.linalg.norm(G, axis=1) < 10 * n - 9])
        assert (g["rows"], g["cols"], g["off"], g["holes"]) == (n, n, 0, 0)


def test_only_spots_that_could_be_dots_count_as_seen_too_seldom():
    M, _ = board(); lr = B.BedLearner(CAL, t0=0.0)
    spots = [(m, 200) for m in M] + [([120.0, 0.0], 20), ([0.0, 130.0], 5), (M[5] + [9.0, 0.0], 20)]     # near miss, speck, beside a dot
    lr.cs = [np.array(p) * n for p, n in spots]; lr.cn = [n for _, n in spots]; lr.cq = [0.0] * len(spots)
    assert len(lr._kept()[0]) == 63 and lr.seldom == 1


def render_board(Bc, M, ringed, rng, dot_r=3.0):
    """IR and depth of a dark board in the bed frame, the ringed dots inside three arcs that differ from dot to dot."""
    fx, fy, cx, cy = CAL; u, v = np.meshgrid(np.arange(800.0), np.arange(600.0))
    ray = np.stack([(u - cx) / fx, (v - cy) / fy, np.ones_like(u)], -1); n, c = Bc[:3, 2], Bc[:3, 3]
    t = (n @ c) / (ray @ n); q = ray * t[..., None] - c; x, y = q @ Bc[:3, 0], q @ Bc[:3, 1]
    on = (t > 0) & (np.abs(x) < 78) & (np.abs(y) < 100); r = np.full(u.shape, 1e9); k = np.zeros(u.shape, int)
    for i, m in enumerate(M): h = np.hypot(x - m[0], y - m[1]); near = h < r; r[near] = h[near]; k[near] = i
    a = (np.degrees(np.arctan2(y - M[k, 1], x - M[k, 0])) + 67 * k) % 360
    arc = np.asarray(ringed)[k] & (r > 1.7 * dot_r) & (r < 2.3 * dot_r) & ((a < 100) | ((a > 125) & (a < 225)) | ((a > 250) & (a < 340)))
    white = on & ((r < dot_r) | arc); ir = np.where(on, 25.0, 8.0) + rng.normal(0, 2, u.shape); ir[white] = 235
    keep = on & ~white & (rng.random(u.shape) < 0.5); d = np.where(keep, t, 0)
    return np.clip(ir, 0, 255).astype(np.uint8), np.round(d * 10).astype(np.uint16)


@pytest.mark.parametrize("gone", [(), (20, 40)])
def test_learning_a_ringed_board_counts_its_dots_not_the_arcs(gone):
    M, fl = board(); keep = np.setdiff1d(np.arange(63), gone); M, fl = M[keep], fl[keep]
    rng = np.random.default_rng(4); Bc0 = camera_bed(rng, tilt_deg=25.0, dist=390.0); Bc0[:3, 3] = [75, 20, 390]
    lr = B.BedLearner(CAL, t0=0.0); st = None
    for k in range(75):
        Bc = Bc0.copy(); Bc[:3, :3] = rot3(Bc0[:3, 2], np.radians(6.0 * k)) @ Bc0[:3, :3]
        ir, d = render_board(Bc, M, fl, rng); st = lr.add(d, ir, t=k / 3.0)
        if st["state"] in ("done", "failed"): break
    assert st["state"] == "done", st
    a = ScannerBed.__new__(ScannerBed); a.learner = lr; a.closing = False; a.bed = None; a.learn_status = None
    a._install = lambda bed, sides: setattr(a, "bed", bed)
    line, = a._learn_result(dict(learner=lr, res=st, bed=lr.result()), [])
    assert a.bed.board == "ringed" and int(a.bed.ringed.sum()) == int(fl.sum())
    assert line.startswith("Bed learned: %d dots, 7 x 9, bed " % len(M)), line
    assert ("%d places in the grid have no dot" % len(gone) if gone else "Every place in the grid has a dot.") in line


def test_a_new_bed_asks_its_name_and_nothing_else():
    from app2.qt.scan_page import ScanPage
    sent = []; asked = []
    state = SimpleNamespace(bed_available=True, learning=False, recording=False, busy=None, building=False, bed_profiles=("Bed 2",))
    page = SimpleNamespace(state=state, ask_text=lambda *a: asked.append(a) or "Board", confirm=lambda *a: True, _cmd=lambda *a: sent.append(a))
    ScanPage.ask_learn_new(page)
    assert len(asked) == 1 and sent == [("learn_bed", "Board")]
