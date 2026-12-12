# SPDX-License-Identifier: AGPL-3.0-or-later
"""2.0.8 Models page ("this from the scanner? ... this weird"): a project with a finished model and no frames says what is
known (model only; the scanner only when the import recorded it), with no numbered steps, no bare number as the side name
and one line on why Edit and rebuild are off."""
import os, tempfile, time
from pathlib import Path

os.environ.setdefault("POINTYOINK_CONFIG", str(Path(tempfile.mkdtemp(prefix="pointyoink-models-208-")) / "config.json"))
os.environ["POINTYOINK_NO_DEVICE"] = "1"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import json
from PIL import Image
from PySide6.QtWidgets import QApplication, QLabel

from app2.imported_projects import imported_project
from app2.qt import theme

MESH = (b"ply\nformat ascii 1.0\nelement vertex 3\nproperty float x\nproperty float y\nproperty float z\n"
        b"element face 1\nproperty list uchar int vertex_indices\nend_header\n"
        b"0 0 0\n120 0 0\n0 45 0\n3 0 1 2\n")


def _project(root, name="Project11142026060737", sides=("11142026060737",), marker=False, raw=False, title=None):
    p = root / name
    for s in sides:
        d = p / "data" / s; d.mkdir(parents=True); (d / "fuse_mesh.ply").write_bytes(MESH)
        Image.new("RGB", (64, 48), "white").save(d / "preview.png")                 # the scanner's white sheet
        if raw: (d / "cache").mkdir(); (d / "cache" / "frame_000_0001.dph").write_bytes(b"raw")
    if marker: (p / ".pointyoink-models-only").touch()
    if title: (p / ".pointyoink-home.json").write_text(json.dumps({"name": title}))
    return p


def _page(project):
    from app2.qt.imported_models import ImportedModelsPage
    app = QApplication.instance() or QApplication([]); theme.install(app)
    page = ImportedModelsPage(gl=False); page.resize(1400, 800); page.show()
    kind, sides = imported_project(project); assert kind == "models"
    page.open_project(str(project), sides); app.processEvents()
    return app, page


def _all_text(page): return "\n".join(l.text() for l in page.findChildren(QLabel) if l.isVisible())


def test_a_model_only_project_does_not_claim_the_scanner(tmp_path):
    app, page = _page(_project(tmp_path, title="Car dashboard on turntable (Range, dusty)"))
    try:
        text = _all_text(page)
        assert "Model only: this project has a finished model and no scan frames, so it cannot be rebuilt." in text
        assert "scanner" not in text.lower() and page.source_label() == "Model only"
        assert page.title.text() == "Car dashboard on turntable (Range, dusty)"
        assert page.why.text() == "Edit and rebuild are off because there are no scan frames to work from."
        assert not any(l.text()[:2] in ("1 ", "2 ", "3 ") for l in page.findChildren(QLabel))   # no numbered steps
        assert not page.sides_scroll.isVisible() and not page.sides_head.isVisible()             # one side: nothing to choose
        assert "11142026060737" not in text                                                       # no bare number as a name
        assert page.vp.main.tile.parts == [("Model only", None), ("Read only", None)]
        assert not any(l.pixmap() is not None and not l.pixmap().isNull() for l in page.left.findChildren(QLabel))   # no white sheet on the dark panel
        end = time.monotonic() + 5
        assert page.facts.text().startswith("Size: ")                                    # its line is there from the start: the panel does not jump
        while time.monotonic() < end and "measuring" in page.facts.text(): app.processEvents(); time.sleep(.01)
        lines = page.facts.text().splitlines()
        assert lines[:2] == ["Size: 120 x 45 x 0.0 mm", "Mesh: 1 face"] and lines[2].startswith("File: ")
        assert lines[3:] == ["Color: None, shown in grey"]                              # a grey test mesh says it has no color
        saved = []; page.ask_save = lambda default, *_a: saved.append(default) or ""
        page.export_stl(); assert os.path.basename(saved[0]) == "Car dashboard on turntable Range dusty_model.stl"
    finally: page.shutdown(); page.close()


def test_the_scanner_is_named_only_when_the_import_recorded_it(tmp_path):
    app, page = _page(_project(tmp_path, marker=True))
    try:
        assert "It was imported from the scanner without its frames." in page.note.text()
        assert page.source_label() == "Model only, from the scanner"
    finally: page.shutdown(); page.close()


def test_several_sides_get_a_list_with_side_names_and_unprepared_frames_say_prepare(tmp_path):
    app, page = _page(_project(tmp_path, sides=("11142026060737", "11142026061500", "top"), raw=True))
    try:
        assert page.sides_scroll.isVisible() and page.sides_head.text() == "Sides (3)"
        assert [b.text() for b in page.buttons] == ["Side 1", "Side 2", "top"] and page.buttons[0].toolTip() == "Folder 11142026060737"
        assert "not prepared yet" in page.note.text() and "choose Prepare on its project card" in page.why.text()
        page.buttons[1].click(); app.processEvents()
        assert page.current_side()["name"] == "11142026061500" and page.vp.main.tile.parts[0] == ("Model only · Side 2", None)
        assert page.detail.text().startswith("Side 2: ")
    finally: page.shutdown(); page.close()
