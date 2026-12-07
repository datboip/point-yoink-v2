# SPDX-License-Identifier: AGPL-3.0-or-later
"""Fusion backend and memory event reporting."""
import re
from .stage_events import _stage_json

class _FusionBackend:
    """Track the last reported fusion device, including an in-process CPU retry."""
    def __init__(self):
        self.device=None;self.memory={};self.color_damaged=0

    def on_line(self,line):
        memory=_stage_json(line,"fusion_memory")
        if memory:self.memory.update(memory)
        plan=_stage_json(line,"fusion_memory_plan")
        if plan:self.memory.update(plan)
        color=_stage_json(line,"color_done")
        if isinstance(color,dict):self.color_damaged=max(self.color_damaged,int(color.get("damaged") or 0))
        if not line.startswith("STAGE device "):
            return
        self.device = None
        event = _stage_json(line, "device")
        value = event.get("device") if isinstance(event, dict) else None
        if isinstance(value, str) and re.fullmatch(r"(?:CPU|CUDA):[0-9]+", value.strip()):
            self.device = value.strip()

    def stats(self, ctx, gpu_requested):
        if gpu_requested and self.device and self.device.startswith("CPU:"):
            ctx.warn("GPU was requested, but fusion ran on the CPU. Surface coverage can differ. Review the result.")
        if self.color_damaged:
            # said in the build log and the report: the frames went without color, the build went on (2026-12-02)
            from scanner.color_frames import damaged_words
            n=self.color_damaged;ctx.warn(damaged_words(n))
            self.memory=dict(self.memory,color_damaged=n)
        return dict(self.memory,backend=self.device or "unknown",device=self.device or "unknown",gpu_requested=bool(gpu_requested))


