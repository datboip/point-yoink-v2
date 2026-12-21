"""Line-up refine: when adjusting all sides together leaves them further apart than before, the earlier fit is kept
and the step says so; a refine that helps (or changes nothing worth noting) is used as before."""
import json, os, types
import numpy as np
from scanner.stages.methods import lineup as L


def test_worse_only_past_the_noise():
    assert not L.refine_worse(None) and not L.refine_worse({"before": 0.40, "after": 0.30})
    assert not L.refine_worse({"before": 0.40, "after": 0.415})          # within 5% / 0.02 mm: noise
    assert L.refine_worse({"before": 0.40, "after": 0.50}) and L.refine_worse({"before": 0.40, "after": float("nan")})
    assert not L.refine_worse({"before": float("nan"), "after": 0.5})


def _run(tmp_path, monkeypatch, before, after):
    order = ["a", "b"]; T0 = {"a": np.eye(4).tolist(), "b": np.eye(4).tolist()}
    pl = tmp_path / "placement.json"; pl.write_text(json.dumps({"order": order, "base": "a", "T": T0}))
    out = tmp_path / "out"; out.mkdir(); moved = np.eye(4); moved[0, 3] = 5.0
    def call(args, mem_gb=0):
        for k in (1, 2): (out / ("T_%d.json" % k)).write_text(json.dumps({"matrix": moved.tolist()}))
        return "median of pair medians %.3f -> %.3f mm, 3 s\nside 2 moved 5.00 mm / 0.00 deg\n" % (before, after)
    lines = []
    ctx = types.SimpleNamespace(inputs={"placement": types.SimpleNamespace(files={"placement": str(pl)}),
                                        **{"mesh@" + s: types.SimpleNamespace(files={"mesh": s + ".ply"}) for s in order}},
                                out_dir=str(out), params={}, legacy=lambda *a, **k: None, call=call, line=lines.append)
    monkeypatch.setattr(L, "legacy_flags", lambda *a: [])
    r = L.RefinePoseGraph().execute(ctx)
    return r, json.loads((out / "transforms.json").read_text())


def test_a_worse_refine_keeps_the_earlier_fit_and_says_so(tmp_path, monkeypatch):
    r, tj = _run(tmp_path, monkeypatch, 0.40, 0.70)
    assert tj["T"]["b"] == np.eye(4).tolist() and r["stats"]["kept_earlier"] and "moved" not in r["stats"]
    assert r["stats"]["agreement"] == {"before": 0.40, "after": 0.40, "tried": 0.70}
    assert r["warn"] and "earlier fit was kept" in r["warn"][0]


def test_a_better_refine_is_used(tmp_path, monkeypatch):
    r, tj = _run(tmp_path, monkeypatch, 0.40, 0.30)
    assert tj["T"]["b"][0][3] == 5.0 and r["warn"] == [] and "kept_earlier" not in r["stats"]
