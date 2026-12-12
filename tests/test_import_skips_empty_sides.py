"""Scanner projects keep empty scan starts (no frames, no preview, no model). They are left out of the import, and a
project made only of them is not imported at all."""
import json, os, tempfile
from pathlib import Path
os.environ.setdefault("POINTYOINK_CONFIG", str(Path(tempfile.mkdtemp(prefix="pointyoink-empty-")) / "config.json"))
os.environ.setdefault("POINTYOINK_NO_DEVICE", "1")
from app2.transfer.projects import import_projects, side_is_empty, side_frames


def side(project, name, frames=0, preview=False, model=False, dph=0):
    d = project / "data" / name; (d / "cache").mkdir(parents=True)
    (d / "property.rvproj").write_text(json.dumps({"vf_count": frames}))
    if preview: (d / "preview.png").write_bytes(b"png")
    if model: (d / "fuse.ply").write_bytes(b"ply")
    for i in range(dph): (d / "cache" / ("frame_000_%04d.dph" % i)).write_bytes(b"d")
    return d


def test_what_counts_as_empty(tmp_path):
    p = tmp_path / "P"
    assert side_is_empty(side(p, "a"))
    assert not side_is_empty(side(p, "b", frames=12))
    assert not side_is_empty(side(p, "c", preview=True))
    assert not side_is_empty(side(p, "d", model=True))
    e = side(p, "e"); (e / "property.rvproj").unlink(); assert side_is_empty(e)
    f = side(p, "f", dph=3); (f / "property.rvproj").unlink(); assert side_frames(f) == 3 and not side_is_empty(f)


def test_import_leaves_empty_sides_out(tmp_path):
    root = tmp_path / "scanner"; proj = root / "Projects" / "Project12202023025621"
    side(proj, "s1", frames=5, preview=True, dph=5); side(proj, "s2"); side(proj, "s3")
    lib = tmp_path / "library"; events = []
    import_projects(root, lib, [proj.name], notify=lambda k, **kw: events.append((k, kw)))
    got = sorted(p.name for p in (lib / proj.name / "data").iterdir())
    assert got == ["s1"]
    assert ("empty", {"name": proj.name, "count": 2}) in events


def test_a_project_of_only_empty_sides_is_not_imported(tmp_path):
    root = tmp_path / "scanner"; proj = root / "Projects" / "Nothing"
    side(proj, "s1"); side(proj, "s2")
    lib = tmp_path / "library"; events = []
    import_projects(root, lib, ["Nothing"], notify=lambda k, **kw: events.append((k, kw)))
    assert not (lib / "Nothing").exists() and ("allempty", {"name": "Nothing"}) in events


def test_only_picked_sides_are_imported_and_later_ones_join_the_same_project(tmp_path):
    root = tmp_path / "scanner"; proj = root / "Projects" / "Project12202023025621"
    for n in ("s1", "s2", "s3"): side(proj, n, frames=4, preview=True)
    lib = tmp_path / "library"; events = []
    note = lambda k, **kw: events.append((k, kw))
    import_projects(root, lib, [proj.name], notify=note, sides={proj.name: ["s2"]})
    assert sorted(p.name for p in (lib / proj.name / "data").iterdir()) == ["s2"]
    import_projects(root, lib, [proj.name], notify=note, sides={proj.name: ["s1", "s2"]})
    assert sorted(p.name for p in (lib / proj.name / "data").iterdir()) == ["s1", "s2"]
    assert not [p for p in lib.iterdir() if p.name.startswith(".pointyoink-import")]
    import_projects(root, lib, [proj.name], notify=note, sides={proj.name: ["s1"]})
    assert events[-1][0] == "exists"                                   # nothing new to add
