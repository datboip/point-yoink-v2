# SPDX-License-Identifier: AGPL-3.0-or-later
"""A rebuild of the step being looked at leaves the camera where it was (2026-12-08: after Apply the view went back to the
whole model, so two builds could not be compared at the same spot)."""
import types
from app2.qt.build_step import BuildStepPage


def _page(**kw): return types.SimpleNamespace(**kw)


def test_the_same_step_rebuilt_keeps_the_camera_even_after_the_view_was_emptied():
    page = _page(shown={}, host_root="/p", _cam_stage=("/p", "fused"))    # a build ran: the view was emptied, the camera was set for Fused
    assert BuildStepPage._should_frame(page, {"stage": "fused"}) is False


def test_another_step_or_a_fresh_page_frames_the_model():
    assert BuildStepPage._should_frame(_page(shown={}, host_root="/p", _cam_stage=("/p", "fused")), {"stage": "meshed"}) is True
    assert BuildStepPage._should_frame(_page(shown={}, host_root="/p"), {"stage": "fused"}) is True
    assert BuildStepPage._should_frame(_page(shown={}, host_root="/q", _cam_stage=("/p", "fused")), {"stage": "fused"}) is True      # another project
    assert BuildStepPage._should_frame(_page(shown={}, host_root="/p", _cam_stage=None), {"stage": "fused"}) is True                # opened again


def test_the_end_of_a_run_does_not_forget_the_camera():
    """A finished run drops and reconnects the project. That reset is what sent the view home after every build."""
    import inspect
    assert "_cam_stage" not in inspect.getsource(BuildStepPage._drop_host)
