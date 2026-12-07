# SPDX-License-Identifier: AGPL-3.0-or-later
"""The info block's first line names the scanner the project was made with (2026-12-06: "where does it say what scanner
built the model?"). Nothing is said for a project with no sides, and the calibration is read once a project."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from types import SimpleNamespace as NS
from app2.qt import build_step as B


def page(raw, name, calls):
    got = {}
    p = NS(snap=object(), host="h", host_root="/p", _opening=False, stage="raw", isVisible=lambda: False,
           _nodes=lambda kind: raw, _camera_module=lambda: None, _project_size=lambda: "", _file_line=lambda: [""],
           _count_line=lambda: "", info=NS(set_lines=lambda lines: got.update(lines=lines)))
    p._scanner_name = lambda: calls.append(1) or name
    return p, got


def test_first_line_says_the_scanner_and_reads_it_once():
    calls = []; p, got = page([{"stats": {"frames": 1116}}], "RANGE", calls)
    B.BuildStepPage._refresh_info(p); B.BuildStepPage._refresh_info(p)
    assert got["lines"][0] == "RANGE scan · 1 side, 1116 frames" and len(calls) == 1


def test_no_sides_says_no_scanner_and_asks_again_when_one_arrives():
    calls = []; raw = []; p, got = page(raw, "MIRACO", calls)
    B.BuildStepPage._refresh_info(p); assert got["lines"][0] == "0 sides, 0 frames" and not calls
    raw.append({"stats": {"frames": 40}}); B.BuildStepPage._refresh_info(p)
    assert got["lines"][0] == "MIRACO scan · 1 side, 40 frames"


def test_the_first_line_fits_the_left_column(qapp_font=None):
    # "Scanned with RANGE · 1 side, 1116 f..." was cut off (2026-12-07): the line must fit the narrowest info block as drawn
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QFont, QFontMetrics
    from app2.qt.theme import ui_font
    from app2.qt import build_words as W
    app = QApplication.instance() or QApplication([])
    line = W.INFO["scanner"].format(scanner="RANGE", line="1 side, 1116 frames")
    assert QFontMetrics(ui_font(13, QFont.Weight.DemiBold)).horizontalAdvance(line) <= 236, line


def test_a_long_count_drops_a_word_instead_of_being_cut_off():
    calls = []; p, got = page([{"stats": {"frames": 7000}}, {"stats": {"frames": 7000}}] * 6, "MIRACO", calls)
    B.BuildStepPage._refresh_info(p); assert got["lines"][0] == "MIRACO · 12 sides, 84000 frames"
