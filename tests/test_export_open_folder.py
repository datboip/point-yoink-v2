# SPDX-License-Identifier: AGPL-3.0-or-later
"""2.0.8: an export's "Saved ..." notice has an Open folder button."""


def test_open_folder_opens_the_files_folder(monkeypatch, tmp_path):
    from PySide6.QtGui import QDesktopServices
    from app2.qt.build_step import BuildStepPage
    opened = []
    monkeypatch.setattr(QDesktopServices, "openUrl", staticmethod(lambda url: opened.append(url.toLocalFile())))
    BuildStepPage.open_folder_of(str(tmp_path / "part_print.stl"))
    assert opened == [str(tmp_path)]


def test_export_results_carry_the_button():
    import inspect
    from app2.qt import build_step
    src = inspect.getsource(build_step)
    assert src.count('button_text="Open folder"') == 2          # STL and the export sheet (STL/OBJ/PLY/3MF/ZIP)
