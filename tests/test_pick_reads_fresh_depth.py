# SPDX-License-Identifier: AGPL-3.0-or-later
"""A click on the model draws the scene again before it reads the depth under the cursor (2026-12-06, "any click is wrong":
on the NVIDIA card the shown frame's depth was gone, so Cut shape landed on the surface nearest the eye). The scene here has
only what EditScene has (draw, read_depth_image): the first version called read_depth, which EditScene lacks, and crashed."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from types import SimpleNamespace as NS
import numpy as np
from PySide6.QtCore import QPointF
from app2 import edit_gl
from app2.qt import edit_view


class Scene:
    def __init__(self): self.calls = []; self.fresh = False
    def draw(self, view, proj, w, h): self.calls.append("draw"); self.fresh = True
    def read_depth_image(self, w, h):
        self.calls.append("read"); return np.full((h, w), .5 if self.fresh else 0., np.float32)       # stale depth reads 0: the eye


def view_class(): return next(c for c in vars(edit_view).values() if isinstance(c, type) and "world_at" in vars(c))


def test_edit_scene_has_what_the_pick_calls():
    assert hasattr(edit_gl.EditScene, "draw") and hasattr(edit_gl.EditScene, "read_depth_image")


def test_click_draws_before_reading_and_uses_the_fresh_depth():
    scene = Scene(); got = {}
    cam = NS(view=np.eye(4), projection=lambda a: np.eye(4), unproject=lambda x, y, d, w, h: got.update(d=float(d)) or np.zeros(3))
    v = NS(scene=scene, cam=cam, devicePixelRatioF=lambda: 1.0, _px=lambda: (8, 6), makeCurrent=lambda: None, doneCurrent=lambda: None)
    assert view_class().world_at(v, QPointF(3, 2), reach=4) is not None
    assert scene.calls[-2:] == ["draw", "read"] and got["d"] == .5
