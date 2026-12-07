# SPDX-License-Identifier: AGPL-3.0-or-later
"""2.0.8: a build that failed says what went wrong in one plain sentence, keeps the engine's own lines behind Details, and
both the failed card and the yellow notice carry Copy details (scrubbed) and Send report. The text can be selected."""
import os
import tempfile
from pathlib import Path

os.environ["POINTYOINK_CONFIG"] = str(Path(tempfile.mkdtemp(prefix="pointyoink-failcard-")) / "config.json")
os.environ["POINTYOINK_NO_DEVICE"] = "1"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from app2.qt import theme
from app2.qt import build_words as W

RAW = 'Build failed: side.fuse@12022026205118: fuse.py failed (exit 1, unknown) | STAGE error {"msg": "unpack requires a buffer of 40 bytes"}'


@pytest.fixture
def app():
    a = QApplication.instance() or QApplication([]); theme.install(a); return a


def test_the_failure_is_said_in_plain_words():
    step = lambda nid: "Side 1: Fusion" if nid.startswith("side.fuse@") else nid
    assert W.failure_parts(RAW) == ("side.fuse@12022026205118", 'fuse.py failed (exit 1, unknown) | STAGE error {"msg": "unpack requires a buffer of 40 bytes"}')
    assert W.failure_words(RAW, step) == "A file in side 1 is cut short or damaged and could not be read. The build stopped at Side 1: Fusion."
    # the real one of 2026-12-02: one cut-off photo failed side.fuse at "STAGE color 20/120" with "Truncated File Read"
    photo = 'Build failed: side.fuse@11272026235444: fuse.py failed (exit 1, unknown) | STAGE color {"done": 20, "total": 120} | OSError: Truncated File Read'
    assert W.failure_words(photo, lambda nid: "Side 3: Fusion") == "A color picture in side 3 is damaged. The build stopped at Side 3: Fusion."
    assert W.failure_words("Build failed: fused: fuse.py failed (exit -9, killed)", lambda nid: "Fused").startswith("The computer ran out of memory")
    assert "disk is full" in W.failure_words("Build failed: meshed: OSError: [Errno 28] No space left on device")
    plain = W.failure_words("Build failed (exit 3)")
    assert "STAGE" not in plain and "{" not in plain and plain.endswith("The build stopped.")
    for text in (W.failure_words(RAW, step), plain): assert "!" not in text and "—" not in text


def test_the_failed_card_shows_plain_words_with_details_copy_and_send(app):
    from app2.qt.build_view import BuildViewPanel
    from app2.qt.ui_lint import problems
    vp = BuildViewPanel(False); vp.resize(1000, 760); vp.show(); app.processEvents()
    try:
        card = vp.card; card.words = lambda nid: "Side 1: Fusion"
        card.show_state("Build", "Side 1: Fusion", "", 0.1, 2.0, 0, overall="Step 1 of 12, about 2 min left"); vp._place(); app.processEvents()
        card.show_failed(RAW, 2.0); app.processEvents()
        assert card.isVisible() and card.title.text() == "Build failed"
        assert card.fail_text.isVisible() and card.fail_text.text() == "A file in side 1 is cut short or damaged and could not be read. The build stopped at Side 1: Fusion."
        assert card.fail_text.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse           # the words can be selected
        assert card.log.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse
        assert not card.log.isVisible() and not card.overall.isVisible() and not card.bar.isVisible()         # raw lines wait behind Details
        assert "STAGE" not in card.fail_text.text()
        assert problems(vp) == []
        card.details_b.click(); app.processEvents()
        assert card.log.isVisible() and "STAGE error" in card.log.toPlainText() and card.details_b.text() == "Hide details"
        assert vp.area.rect().contains(card.geometry()) and problems(vp) == []
        card.details_b.click(); app.processEvents(); assert not card.log.isVisible() and card.details_b.text() == "Details"
        card.copy_b.click(); text = QApplication.clipboard().text()
        from app2.version import VERSION
        assert "What went wrong: A file in side 1" in text and "Stage: side.fuse@" in text and "unpack requires a buffer of 40 bytes" in text
        assert "App version: PointYoink " + VERSION in text and "OS: " in text and "GPU: " in text and "Scanner: " in text
        assert card.copy_b.text() == "Copied"
        opened = []; card.open_url = opened.append; card.send_b.click()
        assert opened == ["https://pointyoink.com/send.html"]
        card.stop_b.click(); app.processEvents()                                  # Close
        assert not card.isVisible() and not card.holding and card.fail_text.isHidden() and card.fail_row.isHidden()
        card.show_state("Build", "Side 1: Fusion", "", 0.1, 2.0, 0); app.processEvents()
        assert card.bar.isVisible() and card.log.isVisible() and not card.fail_row.isVisible()                # the next build has its normal card
    finally:
        vp.close()


def test_copy_details_leaves_out_the_home_folder_project_names_and_serials(app):
    from app2.qt.build_view import failure_details
    home = os.path.expanduser("~")
    raw = 'Build failed: side.fuse@12022026205118: could not read %s/PointYoink/Scans/ProjectLive11272026231246/data/11272026235444/cache/frame_000_0054.img' % home
    log = "serial: MR2A51234567\nreading %s/PointYoink/Scans/ProjectLive11272026231246/model.ply" % home
    text = failure_details("A color picture in side 1 is damaged.", raw, log, scanner="MIRACO",
                           context=dict(roots=[home + "/PointYoink/Scans"], projects=[home + "/PointYoink/Scans/ProjectLive11272026231246"]))
    assert home not in text and os.path.basename(home) not in text.replace("PointYoink", "")
    assert "ProjectLive11272026231246" not in text and "11272026235444" not in text and "MR2A51234567" not in text
    assert "Scanner: MIRACO" in text and "frame_000_0054.img" in text and "What went wrong: A color picture in side 1 is damaged." in text


def test_the_failure_notice_carries_copy_details_and_send_report(app):
    from app2.qt.bridge import SessionBridge
    from app2.qt.build_step import BuildStepPage
    page = BuildStepPage(SessionBridge(), gl=False); page.resize(1400, 860); page.show(); app.processEvents()
    try:
        page._what = lambda nid: ("Side 1: Fusion", "")
        page._show_failure(RAW, 2.0); app.processEvents()
        n = page.vp.notice
        assert n.isVisible() and n.text.text().startswith("A file in side 1 is cut short or damaged")
        assert n.text.textInteractionFlags() & Qt.TextInteractionFlag.TextSelectableByMouse
        assert n.report_row.isVisible() and n.copy_b.isVisible() and n.send_b.isVisible()
        assert page.vp.card.holding and page.vp.card.fail_text.text() == n.text.text()
        n.copy_b.click(); text = QApplication.clipboard().text()
        assert "PointYoink build failure" in text and "What went wrong: A file in side 1" in text and "FAILED" in text    # the card's own lines are in it
        assert n.copy_b.text() == "Copied"
        opened = []; page.vp.card.open_url = opened.append; n.send_b.click(); assert opened == [W.SEND_URL]
        from app2.qt.ui_lint import problems
        assert problems(page.vp) == []
        page.notice("Stopped. Nothing half-built was kept."); app.processEvents()
        assert not n.report_row.isVisible()                                       # an ordinary notice has no report buttons
    finally:
        page.shutdown(); page.close()


def test_an_empty_build_is_said_in_plain_words():
    from app2.qt.build_words import failure_words, plain_warning
    raw = "Build failed: fused: fuse.py failed (exit 1, unknown) | VoxelBlockGridCPU.cpp:186: No block is touched in TSDF volume, abort integration."
    words = failure_words(raw)
    assert words.startswith("Nothing of the part was left to build.") and "cannot explain" not in words
    assert failure_words("fused: fuse.py failed | nothing left to build: every frame was empty after Range and the cuts").startswith("Nothing of the part")
    assert plain_warning("12 of 2430 frames had nothing of the part left and were left out") == "12 of 2430 frames showed nothing of the part and were left out."
