"""Organize sides across projects: copy or move side folders into a new or existing project, never half a side."""
import json, os, tempfile
from pathlib import Path
os.environ.setdefault("POINTYOINK_CONFIG", str(Path(tempfile.mkdtemp(prefix="pointyoink-sides-")) / "config.json"))
os.environ.setdefault("POINTYOINK_NO_DEVICE", "1")
import pytest
from app2 import side_moves as S
from app2.project_preview import project_name
from app2.scan import fmt


def side(project, name, frames=3, tracked=True):
    d = project / "data" / name; (d / "cache").mkdir(parents=True); (d / "param").mkdir()
    (d / "param" / "Pl.bin").write_bytes(b"cal")
    for k in range(frames): (d / "cache" / ("frame_000_%04d.dph" % k)).write_bytes(b"d" * 100)
    if tracked: (d / "cache" / fmt.TRACK_JSON).write_text(json.dumps({"frames": frames, "tracked": frames}))
    (d / "thumb_model.png").write_bytes(b"png")
    return d


def test_rows_say_which_sides_can_move(tmp_path):
    p = tmp_path / "ProjectLive01012026000000"
    side(p, "01012026000001"); side(p, "01012026000002", tracked=False)
    rows = S.side_rows(p)
    assert [r["usable"] for r in rows] == [True, False] and rows[0]["no"] == 1 and rows[0]["frames"] == 3
    assert rows[1]["why"] == "Prepare this project first" and rows[0]["picture"].endswith("thumb_model.png")


def test_new_project_from_sides_of_two_projects(tmp_path):
    a = tmp_path / "ProjectLive01012026000000"; b = tmp_path / "ProjectLive02012026000000"
    s1 = side(a, "01012026000001"); s2 = side(b, "02012026000001"); (a / "bed.json").write_text("{}")
    dest = S.copy_sides([str(s1), str(s2)], library=tmp_path, name="Bracket redo")
    assert [Path(x).name for x in fmt.saved_sides(str(dest))] == ["01012026000001", "02012026000001"]
    assert project_name(dest) == "Bracket redo" and (dest / "bed.json").is_file()
    assert s1.is_dir() and s2.is_dir()                                       # copy keeps the originals


def test_move_into_existing_project_renames_a_clash_and_removes_originals(tmp_path):
    a = tmp_path / "ProjectLive01012026000000"; b = tmp_path / "ProjectLive02012026000000"
    s1 = side(a, "01012026000001"); side(b, "01012026000001")
    S.copy_sides([str(s1)], target=b, move=True)
    assert not s1.exists()
    assert sorted(x.name for x in (b / "data").iterdir()) == ["01012026000001", "01012026000002"]
    assert not list((b / "data").glob(".copying-*"))


def test_open_project_and_frameless_sides_are_refused(tmp_path):
    a = tmp_path / "ProjectLive01012026000000"; b = tmp_path / "ProjectLive02012026000000"
    s1 = side(a, "01012026000001"); raw = side(a, "01012026000002", tracked=False); side(b, "02012026000001")
    assert S.plan([str(s1)], b, busy=[str(a)])["errors"] == ["Close the open project before moving its sides."]
    assert S.plan([str(s1)], b, busy=[str(b)])["errors"] == ["Close the open project before adding sides to it."]
    assert "no scan frames" in S.plan([str(raw)], b)["errors"][0]
    with pytest.raises(ValueError): S.copy_sides([str(s1)], target=a)        # already there


def test_a_failed_copy_leaves_nothing_behind(tmp_path, monkeypatch):
    a = tmp_path / "ProjectLive01012026000000"; s1 = side(a, "01012026000001"); s2 = side(a, "01012026000002")
    before = set(p.name for p in tmp_path.iterdir())
    real = os.replace; calls = []
    def boom(x, y):
        calls.append(y)
        if len(calls) == 2: raise OSError("disk gone")
        return real(x, y)
    monkeypatch.setattr(S.os, "replace", boom)
    with pytest.raises(OSError): S.copy_sides([str(s1), str(s2)], library=tmp_path, move=True)
    monkeypatch.setattr(S.os, "replace", real)
    assert set(p.name for p in tmp_path.iterdir()) == before and s1.is_dir() and s2.is_dir()


def test_both_projects_keep_a_history_of_the_change(tmp_path):
    a = tmp_path / "ProjectLive01012026000000"; b = tmp_path / "ProjectLive02012026000000"
    s1 = side(a, "01012026000001"); side(b, "02012026000001")
    S.copy_sides([str(s1)], target=b, move=True)
    out = S.read_history(a); into = S.read_history(b)
    assert out[-1]["action"] == "moved out" and out[-1]["sides"] == ["01012026000001"] and out[-1]["target"] == b.name
    assert into[-1]["action"] == "moved in" and into[-1]["source"] == a.name
    assert str(tmp_path) not in (a / S.HISTORY).read_text() + (b / S.HISTORY).read_text()   # no paths from this PC
    from app2.qt.organize_sides import OrganizeSides
    assert OrganizeSides.history_text(into[-1]).startswith("Last change: moved 1 side from ProjectLive01012026000000")
    assert not list((b / "data").glob(".pointyoink-history*"))          # the history is the project's, not a side's
