# SPDX-License-Identifier: AGPL-3.0-or-later
"""fused.tsdf: one fuse.py TSDF over every active side (--set per side, in line-up order), at most frames_per_side
frames each: build_project.py's final fuse. Default op: isolation 3 % (today's keep_part after the fuse)."""
import os

from .. import params as PR
from . import Method, register, script, legacy_flags
from .stage_events import _stage_json
from .fusion_events import _FusionBackend
from ..keys import jload
from .fuse_plus import set_specs


@register
class FusedTsdf(Method):
    node = "fused"; name = "tsdf"; label = "TSDF"; version = 1; produces = "mesh"; gpu = True; argv_params = True
    argv_schema = "method"
    scripts = ("base_cut.py", "fuse.py", "fusion_memory.py",); modules = ("methods/fuse_tsdf.py", "methods/fuse_plus.py", "methods/side.py", "methods/stage_events.py", "methods/fusion_events.py", "tools/edits.py"); libs = ("open3d",)
    default_ops = [{"tool": "isolation", "params": {"rate": 3.0}},
                   {"tool": "match_cleaned_sides", "params": {"distance_mm": 1.5}, "on": False}]

    def execute(self, ctx):
        p = ctx.params; sj = jload(ctx.inputs["lineup"].files["sides"])
        out = os.path.join(ctx.out_dir, "mesh.ply")
        if p["point_distance"] < 0.25: ctx.warn("tsdf below 0.25 mm needs a lot of RAM")
        args = [script("fuse.py"), "--out", out, "--voxel", str(p["point_distance"]), "--gpu"]
        if p["frames_per_side"]: args += ["--set-max-frames", str(p["frames_per_side"])]
        args += legacy_flags(p, PR.METHOD_PARAMS[("fused", "tsdf")])
        args += ["--color",p.get("color","auto")]+["--white-balance","on" if p.get("white_balance",True) else "off"]
        args += set_specs(ctx)[0]
        ctx.legacy("fuse", msg="fusing all sides into one model")
        done = {}; backend = _FusionBackend(); seen_frames = [False]

        def on_line(ln):
            backend.on_line(ln)
            j = _stage_json(ln, "integrate")
            if j:
                # the frames are the first 90% of the step: what comes after them (the surface) must still move the countdown
                ctx.progress(int(90 * j.get("done", 0) / max(1, j.get("total", 1))), 100, "frame %d of %d" % (j.get("done", 0), j.get("total", 1)))
                ctx.legacy("frames", step="all", **j)
                # the window's text box stayed empty for the whole step (user 2026-12-08: "still wish it would show something
                # in the text like steps"): a line every 100 frames, and the phases before and after the frames below
                if j.get("done", 0) % 100 == 0 or j.get("done") == j.get("total"): ctx.line("Blending frame %d of %d" % (j.get("done", 0), j.get("total", 1)))
            j = _stage_json(ln, "phase")                       # the memory check before the frames (about a minute on 1200 frames) said nothing
            if j and j.get("text"):
                text = j["text"].replace("Checking GPU grid", "Getting ready")       # plain words for the window
                ctx.line(text)
                if not seen_frames[0]: ctx.progress(0, 1, text)
            if _stage_json(ln, "integrate"): seen_frames[0] = True
            if _stage_json(ln, "extract") is not None: ctx.line("Pulling the surface out of the grid"); ctx.progress(95, 100, "Pulling the surface out of the grid")
            j = _stage_json(ln, "done")
            if j: done.update(j)
        ctx.call(args, mem_gb=ctx.fuse_cap, gpu=True, on_line=on_line)
        stats = {"faces": done.get("faces"), "verts": done.get("verts"), "sides": len(sj["sides"])}
        stats.update(backend.stats(ctx, True))
        return {"outputs": {"mesh": "mesh.ply"}, "stats": stats}

    def summary(self, p):
        return "tsdf %s mm, %s frames/side" % (PR.fmt(p["point_distance"]), p["frames_per_side"] or "all")
