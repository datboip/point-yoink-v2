"""A thin wall the combine cancels out: what a side scanned that the model lacks is measured after the build and listed
in To check as "Side N: part missing"; clean builds (a patch under 1.3 cm2 measured on real scans) stay quiet."""
import numpy as np
from scanner.stages.stats import side_missing
from app2.qt.check_list import to_check


def _plate(x0, x1, z, step=1.0):
    xs = np.arange(x0, x1 + 1e-9, step); n = len(xs)
    V = np.array([(x, y, z) for y in xs for x in xs], float); F = []
    for j in range(n - 1):
        for i in range(n - 1):
            a = j * n + i; F += [(a, a + 1, a + n), (a + 1, a + n + 1, a + n)]
    return V, np.array(F)


def test_a_missing_patch_is_measured_and_a_kept_side_is_not():
    V, F = _plate(0, 60, 0)                                   # the side: a 60 x 60 mm plate
    model = V[(V[:, 0] < 20) | (V[:, 1] < 20)]               # the model kept only an L of it: 40 x 40 mm lost in one piece
    m = side_missing(model, [("s1", V, F), ("s2", model + [0, 0, 0.5], np.zeros((0, 3), int))])
    assert len(m) == 1 and m[0]["id"] == "s1"
    assert 13 < m[0]["patch_cm2"] <= 16 and 35 < m[0]["pct"] < 45
    assert side_missing(V, [("s1", V + [0, 0, 1.0], F)])[0]["patch_cm2"] == 0      # 1 mm off: still in the model


def test_to_check_lists_a_big_missing_patch_only():
    sides = [dict(id="a", n=1, active=True), dict(id="b", n=2, active=True), dict(id="c", n=3, active=False)]
    missing = [dict(id="a", pct=11.0, cm2=25.7, patch_cm2=25.4), dict(id="b", pct=0.4, cm2=0.4, patch_cm2=0.3),
               dict(id="c", pct=40.0, cm2=90.0, patch_cm2=80.0)]
    items = to_check([], [], sides, missing=missing)
    assert [(i["kind"], i["n"]) for i in items] == [("missing", 1)]
    assert items[0]["text"] == "Side 1: part missing" and items[0]["sub"].startswith("25 cm2 that side 1 scanned")
    assert items[0]["go"] == ("model", 1)
    assert to_check([], [], sides, missing=[dict(id="a", pct=2.0, cm2=12.0, patch_cm2=11.0)]) == []    # under 3% of the side
