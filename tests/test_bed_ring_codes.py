# SPDX-License-Identifier: AGPL-3.0-or-later
"""A ringed board whose dots repeat (they fit it again after half a turn, and nearly so a few places along) is placed by
the pattern of gaps in its rings: learned with the bed, and a place is taken only when the rings make it clear. A bed
learned without them loads and is refused as before, and the words then say to learn it once more. Drawn pictures only."""
import json, os, sys, tempfile
from pathlib import Path
os.environ.setdefault("POINTYOINK_CONFIG", str(Path(tempfile.mkdtemp(prefix="bed-codes-")) / "config.json"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen"); os.environ.setdefault("POINTYOINK_NO_DEVICE", "1")
import cv2, numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "scanner"), str(ROOT / "tests")]
import bed as B                                                   # noqa: E402
from test_bed import CAL, rot3, camera_bed                        # noqa: E402
from test_bed_grid import board                                   # noqa: E402
from app2.scan import bed_adapter                                 # noqa: E402

M, RINGED = board()
GAPS = np.random.default_rng(11).random((63, 12)) < 0.55           # each ring in 12 pieces: which of them are bright
GAPS[:, 0] = True


def view(spin=0.0, tilt=35.0, dist=470.0):
    Bc = camera_bed(np.random.default_rng(4), tilt_deg=tilt, dist=dist); Bc[:3, 3] = [0.19 * dist, -0.03 * dist, dist]
    Bc[:3, :3] = rot3(Bc[:3, 2], np.radians(spin)) @ Bc[:3, :3]; return Bc


def drawn(Bc, gaps=GAPS, cover=None, rng=np.random.default_rng(3)):
    """IR and depth of the board. cover: (x0, x1, y0, y1) mm of it under a dark part 30 mm tall."""
    u, v = np.meshgrid(np.arange(800.0), np.arange(600.0)); ray = np.stack([(u - CAL[2]) / CAL[0], (v - CAL[3]) / CAL[1], np.ones_like(u)], -1)
    n, c = Bc[:3, 2], Bc[:3, 3]; t = (n @ c) / (ray @ n); q = ray * t[..., None] - c; x, y = q @ Bc[:3, 0], q @ Bc[:3, 1]
    r = np.full(u.shape, 1e9); k = np.zeros(u.shape, int)
    for i, m in enumerate(M): h = np.hypot(x - m[0], y - m[1]); near = h < r; r[near] = h[near]; k[near] = i
    piece = (np.degrees(np.arctan2(y - M[k, 1], x - M[k, 0])) % 360 // 30).astype(int)
    white = (r < 3.0) | (RINGED[k] & (r > 5.2) & (r < 7.0) & gaps[k, piece]); on = (np.abs(x) < 78) & (np.abs(y) < 100)
    ir = np.where(on, 25.0, 8.0) + rng.normal(0, 2, u.shape); ir[on & white] = 235; d = np.where(on & ~white & (rng.random(u.shape) < 0.5), t, 0)
    if cover is not None:
        tp = (n @ (c + 30 * n)) / (ray @ n); q = ray * tp[..., None] - c; x, y = q @ Bc[:3, 0], q @ Bc[:3, 1]
        part = (x > cover[0]) & (x < cover[1]) & (y > cover[2]) & (y < cover[3]); ir[part] = 60; d[part] = tp[part]
    return np.clip(ir, 0, 255).astype(np.uint8), np.round(d * 10).astype(np.uint16)


def learn(gaps=GAPS):
    lr = B.BedLearner(CAL, t0=0.0)
    for k in range(60):
        ir, d = drawn(view(8.0 * k), gaps); st = lr.add(d, ir, t=k / 3.0)
        if st["state"] in ("done", "failed"): break
    assert st["state"] == "done", st
    return lr.result()


@pytest.fixture(scope="module")
def bed(): return learn()


def off(bed, hit, Bc):
    """How far a hit is from the truth: (mm at the board's middle, deg). The learned map has its own zero direction."""
    D = np.linalg.norm((bed.map2d - bed.map2d.mean(0)), axis=1); mid = bed.map2d.mean(0); assert D.min() < 1
    c = hit.B_cam[:3, 3] + hit.B_cam[:3, :2] @ mid; corner = [i for i in np.argsort(-D)[:4]]
    seen = hit.B_cam[:3, 3] + bed.map2d[corner] @ hit.B_cam[:3, :2].T; true = M[[0, 8, 54, 62]] @ Bc[:3, :2].T + Bc[:3, 3]
    return np.linalg.norm(c - Bc[:3, 3]), np.linalg.norm(seen[:, None] - true[None], axis=2).min(1).max(), seen


def x_angle(bed, hit, Bc):
    """The hit's turn against the drawn board's (deg): the same number for every right placement."""
    a = hit.B_cam[:3, 0]; return float(np.degrees(np.arctan2(a @ Bc[:3, 1], a @ Bc[:3, 0]))) % 360


def test_the_codes_are_learned_and_saved_with_the_bed(bed, tmp_path):
    assert len(bed) == 63 and int(bed.coded.sum()) == 32 and bed.quality["rings"] == 32 and bed.self_ambiguity > 0.9 and bed.repeats
    assert 5.0 < bed.rings["radius_mm"] < 7.2 and (bed.coded == bed.ringed).all()
    p = str(tmp_path / "bed.json"); bed.save(p); again = B.BedModel.load(p)
    assert np.array_equal(again.codes, bed.codes) and np.array_equal(again.coded, bed.coded) and not B.needs_codes(again)


def test_every_turn_of_a_repeating_board_is_told_apart(bed):
    turns = []
    for spin in range(0, 360, 30):
        Bc = view(spin); ir, d = drawn(Bc); hit = B.find_bed(d, ir, CAL, bed, budget_s=9)
        assert hit is not None and hit.inliers >= 60 and hit.runner_up == 0, spin
        assert off(bed, hit, Bc)[0] < 1.0; turns.append(x_angle(bed, hit, Bc))
    turns = np.radians(turns); assert np.degrees(np.abs(np.angle(np.exp(1j * (turns - turns[0])))).max()) < 1.0        # never half a turn off


def test_a_part_on_the_board_leaves_the_right_place_or_none(bed):
    ref = None; found = 0
    for k, cover in enumerate([(-60, 40, -90, 60), (-40, 78, -100, 70), (-78, 50, -60, 100), (-78, 45, -100, 100), (-50, 50, -75, 75), (-78, 78, -100, 55)]):
        for spin in (20, 130, 250):
            Bc = view(spin); full = B.find_bed(*drawn(Bc)[::-1], CAL, bed, budget_s=9); ref = x_angle(bed, full, Bc) if ref is None else ref
            ir, d = drawn(Bc, cover=cover); hit = B.find_bed(d, ir, CAL, bed, budget_s=9)
            if hit is None: continue
            found += 1; assert off(bed, hit, Bc)[0] < 4.0 and abs((x_angle(bed, hit, Bc) - ref + 180) % 360 - 180) < 2.0, (cover, spin)
    assert found >= 9


def test_a_few_rings_never_decide(bed):
    """Five rings in view (and the dots between them) fit the board in many places: no placement, however well they match."""
    Bc = view(40); ir, d = drawn(Bc); near = np.linalg.norm(M - M[31], axis=1) < 33; P = M @ Bc[:3, :2].T + Bc[:3, 3]
    uv = np.stack([CAL[0] * P[:, 0] / P[:, 2] + CAL[2], CAL[1] * P[:, 1] / P[:, 2] + CAL[3]], 1); v, u = np.mgrid[:600, :800]
    mask = np.zeros(ir.shape, bool)
    for p in uv[near]: mask |= np.hypot(u - p[0], v - p[1]) < 24
    few = np.where(mask, ir, 10).astype(np.uint8); dl, rings = B.detect_marks(few, True)
    assert len(dl) >= B.HIT_MIN and 1 <= rings.sum() < B.CODE_MIN
    assert B.find_bed(np.where(mask, d, 0).astype(np.uint16), few, CAL, bed, budget_s=9) is None


def test_another_boards_rings_are_refused(bed):
    other = np.random.default_rng(77).random((63, 12)) < 0.55
    for spin in (0, 90, 200):
        ir, d = drawn(view(spin), other); assert B.find_bed(d, ir, CAL, bed, budget_s=9) is None


def test_a_bed_without_codes_is_as_before_and_asks_to_be_learned_again(bed, tmp_path):
    j = json.loads(json.dumps(bed.to_json())); del j["rings"]; del j["quality"]["rings"]; old = B.BedModel(**j)
    assert old.codes is None and "rings" not in old.to_json() and B.needs_codes(old)
    ir, d = drawn(view(20)); assert B.find_bed(d, ir, CAL, old, budget_s=9) is None
    for broken in ({"codes": ["zz"]}, {"radius_mm": 6}, [], dict(bed.rings, codes=bed.rings["codes"][:-1])):
        assert B.BedModel(**dict(j, rings=broken)).codes is None              # a damaged file is a bed without them


def test_rings_all_alike_are_not_taken_for_codes():
    """The same ring around every dot, unbroken: nothing tells the places apart, and learning again would not help."""
    b = learn(np.ones_like(GAPS)); assert b.codes is None and b.quality["rings"] == 0 and b.repeats and not B.needs_codes(b)


# ------------------------------------------------------------------------------------------------ the words
def adapter(bed):
    from types import SimpleNamespace as NS
    a = bed_adapter.ScannerBed.__new__(bed_adapter.ScannerBed); a.profile = "Board"
    st = bed_adapter.SideState(B.SideBed(bed)); return a, st, NS(bed=st, ps=0, idx=0)


def test_the_words_ask_for_learn_bed_not_for_another_bed(bed):
    j = json.loads(json.dumps(bed.to_json())); del j["rings"]; del j["quality"]["rings"]; old = B.BedModel(**j)
    a, st, side = adapter(old); text, more = a.waits(side); assert "repeat" in text and "Learn bed once more" in more
    said = [a._mismatch(st, st.sb, 40, None, 0, 1) for _ in range(3)][-1]; assert "Learn bed once more" in said and "none match" not in said
    a, st, side = adapter(bed); text, more = a.waits(side); assert "Waiting for the bed" in text and "Learn bed" not in more and "Freehand" in more
    said = [a._mismatch(st, st.sb, 9, None, 0, 1) for _ in range(3)][-1]; assert "none match" not in said and "rings" in said


def test_a_slipped_turn_hands_the_lead_to_the_dots(bed):
    """Tracking that stays put while the board turns agrees with its plane and its middle, never with its turn."""
    sb = B.SideBed(bed); at = lambda spin: B.find_bed(*drawn(view(spin))[::-1], CAL, bed, budget_s=9)
    lines = [ln for k in range(3) for ln in sb.add_hit(0, k, at(0), np.eye(4))]; assert sb.found and sb.slipped is None and "table found" in lines[0]
    before = sb.fixed["x_axis"].copy(); lines = sb.add_hit(0, 13, at(10), np.eye(4))
    assert sb.slipped == 0 and "went off the bed dots" in lines[0] and np.array_equal(sb.fixed["x_axis"], before) and sb.found


def test_tracking_that_drifts_off_does_not_throw_the_dots_away(bed):
    """The bed stands where it was in the picture, tracking has moved 8 mm: the dots stay in charge. When the scanner
    itself was moved the bed is somewhere else in the picture, and the old rule holds."""
    sb = B.SideBed(bed); at = lambda spin: B.find_bed(*drawn(view(spin))[::-1], CAL, bed, budget_s=9); far = np.eye(4); far[0, 3] = 8.0
    for k in range(3): sb.add_hit(0, k, at(0), np.eye(4))
    for k in range(5): sb.add_hit(0, 13 + 10 * k, at(0), far)
    assert sb.found and sb.slipped == 0 and sb.camera_bed(0) is not None and not sb.vetoes


def test_an_overexposed_board_is_placed_by_its_brightest_levels(bed):
    ir, d = drawn(view(20)); glow = np.maximum(ir, (cv2.dilate(ir, np.ones((5, 5), np.uint8)) * 0.78).astype(np.uint8))
    glow[:12] = 255                                                      # something blown out in the picture
    assert B._bright_level(glow) == 255
    want = B.find_bed(d, ir, CAL, bed, budget_s=9); got = B.find_bed(d, glow, CAL, bed, budget_s=9)
    assert got is not None and B.ang_deg(got.x_axis, want.x_axis) < 1.0 and np.linalg.norm(got.centre - want.centre) < 2.0
    keep = B._bright_part; B._bright_part = lambda x: x
    try: assert B.find_bed(d, glow, CAL, bed, budget_s=9) is None        # without that look it is not
    finally: B._bright_part = keep


def test_before_start_the_hint_asks_for_learn_bed_once_more(bed):
    from test_bed_lost_before_start import Page
    j = json.loads(json.dumps(bed.to_json())); del j["rings"]; del j["quality"]["rings"]
    assert "Learn bed once more" in Page(model=B.BedModel(**j)).look(None, 4)[0]["hint"]
    assert Page(model=bed).look(None, 4)[0]["hint"] == "Finding the bed"
