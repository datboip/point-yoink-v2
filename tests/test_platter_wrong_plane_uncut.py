"""A base plane that runs through the part is not applied: the side goes on uncut with a warning (a cut that removes most of a side is a loss
for good; a plate left in is removed later)."""
import json, types
from scanner.stages.methods.side import PlatterAuto


def test_a_plane_through_the_part_leaves_the_side_uncut(tmp_path):
    calls = []
    class Ctx:
        step = types.SimpleNamespace(side="s1", n=11); params = {"margin": 1.0, "max_tilt": 8.0}; out_dir = str(tmp_path); fuse_cap = 4
        inputs = {"raw": types.SimpleNamespace(files={"mesh": "/x/raw.ply"})}; project = types.SimpleNamespace(folder=lambda sid: "/x/side")
        warns = []
        def call(self, args, **k):
            calls.append(args)
            return ("STAGE wrong_plane " + json.dumps({"removed_share": 0.639}) + "\n"
                    "platter: 120 support points, 0.2 deg off the spin axis; kept 689758 triangles in 3 pieces, part height 53.7 mm\n")
        def legacy(self, *a, **k): pass
        def warn(self, t): self.warns.append(t)
    ctx = Ctx(); r = PlatterAuto().execute(ctx)
    assert r.get("alias_of") == "raw" and not r.get("outputs")
    assert ctx.warns and "64%" in ctx.warns[0] and "left uncut" in ctx.warns[0] and ctx.warns[0].startswith("Side 11")


def test_a_sane_cut_goes_through(tmp_path):
    class Ctx:
        step = types.SimpleNamespace(side="s1", n=3); params = {"margin": 1.0, "max_tilt": 8.0}; out_dir = str(tmp_path); fuse_cap = 4
        inputs = {"raw": types.SimpleNamespace(files={"mesh": "/x/raw.ply"})}; project = types.SimpleNamespace(folder=lambda sid: "/x/side")
        warns = []
        def call(self, args, **k): return "platter: 120 support points, 0.2 deg off the spin axis; kept 900000 triangles in 2 pieces, part height 80.0 mm\n"
        def legacy(self, *a, **k): pass
        def warn(self, t): self.warns.append(t)
    r = PlatterAuto().execute(Ctx())
    assert r["outputs"]["mesh"] == "cut.ply" and r["stats"]["faces_kept"] == 900000


def test_a_plane_from_the_table_dots_is_cut_whatever_lies_under_it(tmp_path):
    # a RANGE sees the desk under the turntable: broader than the turntable's top, and the cut was refused (2026-11-23)
    side = tmp_path / "side"; side.mkdir(); out = tmp_path / "out"; out.mkdir()
    def run(dots):
        (side / "table_plane.json").write_text(json.dumps(dict(n=[0, 0, 1], d=0.0, source="bed", dots=dots)))
        class Ctx:
            step = types.SimpleNamespace(side="s1", n=7); params = {"margin": 1.0, "max_tilt": 8.0}; out_dir = str(out); fuse_cap = 4
            inputs = {"raw": types.SimpleNamespace(files={"mesh": "/x/raw.ply"})}; project = types.SimpleNamespace(folder=lambda sid: str(side))
            warns = []
            def call(self, args, **k):
                return ("STAGE wrong_plane " + json.dumps({"removed_share": 0.62}) + "\n"
                        "platter: 17 support points, 0.2 deg off the spin axis; kept 100000 triangles in 2 pieces, part height 60.0 mm\n")
            def legacy(self, *a, **k): pass
            def warn(self, t): self.warns.append(t)
        ctx = Ctx(); m = PlatterAuto(); m.board_plane = lambda c: None; return m.execute(ctx), ctx
    r, ctx = run(17)
    assert r["outputs"] == {"mesh": "cut.ply", "plane": "plane.json"} and r["stats"]["source"] == "live plane" and not ctx.warns
    r, ctx = run(4)                                                    # a few dots only: the guard still holds
    assert r.get("alias_of") == "raw" and ctx.warns


def test_a_bed_plane_from_as_few_dots_as_the_finder_takes_is_trusted(tmp_path):
    from scanner.stages.methods.side_platter import _Platter
    from scanner import bed
    p = tmp_path / "p.json"
    for dots, ok in ((bed.HIT_MIN, True), (bed.HIT_MIN - 1, False)):
        p.write_text(json.dumps(dict(n=[0, 0, 1], d=0, source="bed", dots=dots))); assert _Platter.dot_plane(str(p)) is ok
