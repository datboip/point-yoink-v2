# SPDX-License-Identifier: AGPL-3.0-or-later
"""A project card says which scanner the project was made with (2026-12-07: "do we have a thing to show where projects say
which scanner recorded it?"). It is read from the newest side's calibration; a project without one says nothing."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from app2.qt import workspace_home as WH


def test_scanner_from_the_calibration_size(tmp_path, monkeypatch):
    import app2.__main__ as M
    monkeypatch.setattr(M, "side_params", lambda p: [str(tmp_path / "param")])
    monkeypatch.setattr(M, "depth_size", lambda param: (640, 400)); assert WH.project_scanner(str(tmp_path)) == "RANGE"
    monkeypatch.setattr(M, "depth_size", lambda param: (800, 600)); assert WH.project_scanner(str(tmp_path)) == "MIRACO"


def test_no_calibration_says_nothing(tmp_path):
    assert WH.project_scanner(str(tmp_path)) == "" and WH.project_scanner(None) == ""
