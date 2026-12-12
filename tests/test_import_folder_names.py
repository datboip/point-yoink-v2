"""Imported project folders lose the "project" the MIRACO puts in front of a typed name ("projectjudo trophy" ->
"judo trophy", issue #2); its own Project<date> names stay, and copies imported before the change are still found."""
import os, tempfile
from pathlib import Path
os.environ.setdefault("POINTYOINK_CONFIG", str(Path(tempfile.mkdtemp(prefix="pointyoink-names-")) / "config.json"))
os.environ.setdefault("POINTYOINK_NO_DEVICE", "1")
from app2.transfer.projects import local_name, library_folder, import_projects, list_projects


def test_the_prefix_goes_and_the_scanners_own_names_stay():
    assert local_name("projectjudo trophy") == "judo trophy"
    assert local_name("projectprojector stand") == "projector stand"
    assert local_name("Project12082026023433") == "Project12082026023433"
    assert local_name("project") == "project" and local_name("judo trophy") == "judo trophy"
    for odd in ("project..", "project.", "project.hidden", "project  "):          # never a dot folder or the library's parent
        assert local_name(odd) == odd


def scanner(tmp_path, name):
    side = tmp_path / "scanner" / "Projects" / name / "data" / "11292026204401"; side.mkdir(parents=True)
    (side / "fuse.ply").write_bytes(b"ply")
    return tmp_path / "scanner"


def test_import_writes_the_clean_folder_name_and_knows_it_is_there(tmp_path):
    root = scanner(tmp_path, "projectjudo trophy"); lib = tmp_path / "library"; events = []
    import_projects(root, lib, ["projectjudo trophy"], notify=lambda *a, **k: events.append((a, k)))
    assert (lib / "judo trophy" / "data").is_dir() and not (lib / "projectjudo trophy").exists()
    assert next(list_projects(root, lib))["exists"] is True
    import_projects(root, lib, ["projectjudo trophy"], notify=lambda *a, **k: events.append((a, k)))
    assert [e for e in events if e[0][0] == "exists"]                     # a second import is skipped, not doubled


def test_a_copy_from_before_the_change_is_still_found(tmp_path):
    lib = tmp_path / "library"; (lib / "projectjudo trophy").mkdir(parents=True)
    assert library_folder(lib, "projectjudo trophy") == lib / "projectjudo trophy"
    assert library_folder(tmp_path / "empty", "projectjudo trophy") == tmp_path / "empty" / "judo trophy"
