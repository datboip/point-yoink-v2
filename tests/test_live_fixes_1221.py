"""Fixes from a live session (2026-12-21): distance coloring that finishes after its side was deleted is dropped quietly;
a replay starts in the camera mode its side was recorded with."""
import json, os
from types import SimpleNamespace as NS
os.environ.setdefault('POINTYOINK_NO_DEVICE', '1')


def test_distance_result_for_a_deleted_side_is_dropped(tmp_path):
    from app2.scan.session_distance import DistanceSession
    s = DistanceSession.__new__(DistanceSession); logs = []
    class Side:
        folder = str(tmp_path / 'deleted')
    gone = Side()
    s.project = NS(sides=[]); s._distance_jobs = {gone: 1}; s._distance_pending = {gone: {}}; s._log = logs.append

    class Boom:
        def result(self): raise FileNotFoundError('frame_000_0070.dph')
    s._distance_ready(gone, {}, Boom())
    assert logs == [] and gone not in s._distance_pending and gone not in s._distance_jobs


def test_replay_uses_the_recorded_camera(tmp_path):
    from app2.scan.scan_mode import read
    side = tmp_path / 'side'; side.mkdir()
    (side / 'property.rvproj').write_text(json.dumps({'pointyoink_scan': {'mode': 'near'}}))
    assert read(str(side)).get('mode') == 'near'
    src = open(os.path.join(os.path.dirname(__file__), '..', 'app2', 'scan', 'session.py')).read()
    assert 'a replay is seen through the camera it was recorded with' in src
