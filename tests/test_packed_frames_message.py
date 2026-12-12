"""A side whose frames sit in one cache/frames.dataset (MIRACO Plus, issue #3) says so instead of opening an empty Build."""
import os
import tempfile
from pathlib import Path

os.environ["POINTYOINK_CONFIG"] = str(Path(tempfile.mkdtemp(prefix="pointyoink-packed-")) / "config.json")
os.environ["POINTYOINK_NO_DEVICE"] = "1"
os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["XMODIFIERS"] = "@im=none"

from PySide6.QtWidgets import QApplication

from app2.imported_projects import PACKED_MESSAGE, imported_project
from app2.qt import theme
from app2.qt.shell import MainWindow
from tests.test_app2_imported_project_open import pump


def packed_project(root, name="Packed"):
    cache = root / name / "data" / "side01" / "cache"; cache.mkdir(parents=True)
    (cache / "frames.dataset").write_bytes(b"RPAlgo_file_sys\0")
    return root / name


def test_packed_frames_are_classified(tmp_path):
    project = packed_project(tmp_path)
    assert imported_project(project) == ("packed", [])
    (project / "data" / "side01" / "fuse_mesh_rgb.ply").write_bytes(b"ply\n")
    assert imported_project(project)[0] == "models"          # a scanner-made model still opens


def test_packed_project_stays_on_projects_with_its_message(tmp_path):
    app = QApplication.instance() or QApplication([]); theme.install(app)
    project = packed_project(tmp_path)
    win = MainWindow(lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("offline")), gl=False, projects_dir=str(tmp_path))
    win.show(); win.startup.ready(); pump(seconds=.1)
    try:
        win._workspace_project(str(project))
        assert win.stack.currentWidget() is win.workspace and win.toast.text.text() == PACKED_MESSAGE
        win.pick_folder = lambda: str(project)
        win._workspace_open()
        assert win.stack.currentWidget() is win.workspace and win.toast.text.text() == PACKED_MESSAGE
    finally:
        win._really = True; win.build.shutdown(); win.close(); win.deleteLater(); pump(seconds=.1)
