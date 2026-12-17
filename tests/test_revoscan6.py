"""RevoScan 6 scans (INSPIRE 2) come in as a new project, one side per scan, and Prepare unpacks them. No hardware."""
import json
from pathlib import Path

from app2.revoscan6 import find_scans, import_scans, property_for
from scanner.adopt_device_scan import adopt_project, needs_preparation
from tests.test_frames_dataset import make_side_v2


def revoscan_scan(root, name, created):
    side = make_side_v2(root / "tmp" / name, name="s")
    scan = root / "revoscan" / name; scan.parent.mkdir(parents=True, exist_ok=True); side.rename(scan)
    (scan / "1.revox").write_text(json.dumps({"version": "6.1", "create_time": str(created), "thumbnail": "C:\\\\users\\\\someone\\\\x.png",
                                             "scan": {"depth_width": 640, "depth_height": 512, "depth_scale": 0.1, "vf_count": 2,
                                                      "guid": "611faf62-da6b-41d8-9db7-6591c951aa9b", "scan_mode": 0}}))
    return scan


def test_scans_become_sides_of_a_new_project_and_prepare_unpacks_them(tmp_path):
    a = revoscan_scan(tmp_path, "b-scan", 1797377999); b = revoscan_scan(tmp_path, "a-scan", 1797377830)
    before = sorted(p.relative_to(tmp_path) for p in (tmp_path / "revoscan").rglob("*"))
    assert find_scans(tmp_path / "revoscan") == [b, a] and find_scans(a) == [a] and find_scans(tmp_path) == []
    project = import_scans(find_scans(tmp_path / "revoscan"), tmp_path / "lib", name="Inspire test")
    sides = sorted(p.name for p in (project / "data").iterdir())
    assert len(sides) == 2 and not any(n.startswith(".") for n in sides)
    prop = json.loads((project / "data" / sides[0] / "property.rvproj").read_text())
    assert prop["scan_param"]["depth_width"] == 640 and prop["vf_count"] == 2 and prop["guid"] == sides[0]
    text = json.dumps(prop); assert "611faf62" not in text and "someone" not in text      # no ids or user paths carried over
    assert needs_preparation(project)
    r = adopt_project(project)
    assert r["status"] == "prepared" and r["frames"] == 4 and not needs_preparation(project)
    assert sorted(p.relative_to(tmp_path) for p in (tmp_path / "revoscan").rglob("*")) == before   # the scans are untouched


def test_a_folder_with_a_link_is_refused_and_leaves_no_project(tmp_path):
    scan = revoscan_scan(tmp_path, "x", 1797377830)
    (scan / "param" / "Pl.bin").rename(scan / "param" / "real.bin"); (scan / "param" / "Pl.bin").symlink_to(scan / "param" / "real.bin")
    try: import_scans([scan], tmp_path / "lib"); assert False
    except ValueError as e: assert "link" in str(e)
    assert not any((tmp_path / "lib").glob("*/data/*"))


def test_property_keeps_settings_only():
    p = property_for({"version": "6.1", "scan": {"depth_width": 640, "depth_height": 512, "guid": "x", "scanner_sn": "y"}})
    assert p["scan_param"] == {"depth_width": 640, "depth_height": 512, "depth_scale": 0.1}
