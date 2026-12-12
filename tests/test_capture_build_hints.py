# SPDX-License-Identifier: AGPL-3.0-or-later
"""A scan's own capture profile can ask for build settings (a RANGE scan is coarser than a MIRACO one). They replace
untouched defaults only; the user's own values win; a MIRACO side is built as before."""
import os, tempfile
from pathlib import Path
os.environ.setdefault('POINTYOINK_CONFIG', str(Path(tempfile.mkdtemp()) / 'config.json'))

POINTS = {'fused.method': 'points', 'meshed.method': 'poisson'}


def _project(tmp_path, **profiles):
    from app2.scan.scan_mode import write
    for name, profile in profiles.items():
        folder = tmp_path / 'data' / name; (folder / 'cache').mkdir(parents=True); (folder / 'param').mkdir()
        (folder / 'cache' / 'pointyoink_track.json').write_text('{}')
        if profile: write(folder, profile)
    from stages.project import Project
    from stages.engine import Engine
    return Engine(Project.open(tmp_path))


def _values(eng, **more):
    g = eng.graph(with_params=dict(POINTS, **more))
    return g.by_id['fused'].params['point_distance'], g.by_id['fused'].params['step'], g.by_id['meshed'].params['trim']


def test_range_side_gets_its_build_settings(tmp_path):
    from app2.scan.scan_mode import device_profile
    eng = _project(tmp_path, side=device_profile('range'))
    assert _values(eng) == (0.6, 1, 1.5)
    g = eng.graph(with_params=POINTS)
    assert g.by_id['side.fuse@side'].params['voxel'] == 1.0 and g.by_id['fused'].leaf.get('max_depth') == {'side': 1000}


def test_miraco_sides_are_built_as_before(tmp_path):
    assert _values(_project(tmp_path, near=dict(mode='near'))) == (0.4, 2, 0.5)
    assert _values(_project(tmp_path / 'far', far=dict(mode='far', voxel_mm=.75, far=1000))) == (0.4, 2, 0.5)


def test_the_users_own_value_wins(tmp_path):
    from app2.scan.scan_mode import device_profile
    eng = _project(tmp_path, side=device_profile('range'))
    assert _values(eng, **{'fused.point_distance': 0.6}) == (0.6, 1, 1.5)
    from stages import params as PR
    recipe = {'params': {'meshed': {'poisson': {'trim': 2.0}}}}; p = {'trim': 2.0}
    assert PR.capture_hints(recipe, 'meshed', 'poisson', p, {'meshed.poisson.trim': 1.5}) == [] and p['trim'] == 2.0


def test_mixed_scanners_keep_the_defaults(tmp_path):
    from app2.scan.scan_mode import device_profile
    assert _values(_project(tmp_path, a=device_profile('range'), b=dict(mode='near'))) == (0.4, 2, 0.5)


def test_bad_hints_are_ignored():
    from stages import params as PR
    p = {'point_distance': 0.4}
    assert PR.capture_hints({}, 'fused', 'points', p, {'fused.nothing': 3, 'fused.point_distance': 'wide', 'meshed.poisson.trim': 9}) == []
    assert p == {'point_distance': 0.4}


PLUS = {'fused.method': 'plus'}


def _match(eng, **more):
    g = eng.graph(with_params=dict(PLUS, **more))
    op = next(s for s in g.steps if s.kind == 'op' and s.op['tool'] == 'match_cleaned_sides')
    return op.op.get('on', True), op.params['distance_mm'], op.alias, op.params.get('loose_min_sides')


def test_range_plus_blend_gets_a_band_that_fits_its_spacing(tmp_path):
    """The Plus band was tuned for 0.4 mm; at the RANGE's 1 mm it gave a striped surface (2026-11-23)."""
    from app2.scan.scan_mode import device_profile
    p = _project(tmp_path, side=device_profile('range')).graph(with_params=PLUS).by_id['fused'].params
    assert (p['point_distance'], p['trunc_mm'], p['smooth_mm']) == (0.6, 3.0, 0.8)
    p = _project(tmp_path / 'm', near=dict(mode='near')).graph(with_params=PLUS).by_id['fused'].params
    assert (p['point_distance'], p['trunc_mm'], p['smooth_mm']) == (0.4, 1.2, 0.24)


def test_range_blend_drops_what_the_cleaned_sides_dropped(tmp_path):
    """A RANGE reads the bed as a thick layer: tape cleaned off each side came back in the blend. MIRACO builds stay as they were."""
    from app2.scan.scan_mode import device_profile
    assert _match(_project(tmp_path, side=device_profile('range'))) == (True, 3.0, None, 2)
    assert _match(_project(tmp_path / 'm', near=dict(mode='near'))) == (False, 1.5, 'parent', 1)
    assert _match(_project(tmp_path / 'x', a=device_profile('range'), b=dict(mode='near'))) == (False, 1.5, 'parent', 1)


def test_the_first_tool_edit_keeps_the_scanners_default_tools(tmp_path):
    from app2.scan.scan_mode import device_profile
    eng = _project(tmp_path, side=device_profile('range'))
    r = {'params': {'fused': {'method': 'plus'}}}
    ops = eng._ops(r, 'fused.plus')
    match = next(o for o in ops if o['tool'] == 'match_cleaned_sides')
    assert match['on'] is True and match['params'] == {'distance_mm': 3.0, 'loose_min_sides': 2} and not str(match['id']).startswith('default-')


def test_a_side_scanned_with_an_older_version_gets_todays_settings(tmp_path):
    old = dict(mode='far', near=300, far=1000, voxel_mm=1.0, scanner='range', build={'fused.point_distance': 1.0})
    assert _match(_project(tmp_path, side=old)) == (True, 3.0, None, 2)
    unknown = dict(old, scanner='not-a-scanner')
    assert _match(_project(tmp_path / 'u', side=unknown)) == (False, 1.5, 'parent', 1)


def test_the_points_blend_takes_the_part_of_the_hint_it_knows(tmp_path):
    from app2.scan.scan_mode import device_profile
    g = _project(tmp_path, side=device_profile('range')).graph(with_params={'fused.method': 'points'})
    op = next(s for s in g.steps if s.kind == 'op' and s.op['tool'] == 'match_cleaned_sides')
    assert op.op['on'] is True and op.params == {'distance_mm': 3.0}


def test_a_default_picked_on_purpose_beats_the_scans_own_value(tmp_path):
    """RANGE has its own spacing (1 mm then, 0.6 since 2026-12-09: 1 mm showed steps, finer than 0.6 only added noise); typing 0.40 (the plain default) into the box changed nothing, 2026-12-08."""
    from app2.scan.scan_mode import device_profile
    eng = _project(tmp_path, side=device_profile('range'))
    assert eng.graph().by_id['fused'].params['point_distance'] == 0.6
    eng.set({'fused.point_distance': 0.4})
    assert eng.graph().by_id['fused'].params['point_distance'] == 0.4
    eng.reset(['fused.point_distance'])
    assert eng.graph().by_id['fused'].params['point_distance'] == 0.6


def test_a_miraco_project_still_saves_nothing_for_a_default(tmp_path):
    eng = _project(tmp_path, near=dict(mode='near'))
    eng.set({'fused.point_distance': 0.6}); eng.set({'fused.point_distance': 0.4})
    assert 'point_distance' not in (eng.recipe().get('params', {}).get('fused') or {})


def test_the_box_shows_the_value_the_build_uses():
    from types import SimpleNamespace
    from app2.qt.build_step import BuildStepPage
    node = lambda params, method='tsdf': {'params': params, 'method': method}
    page = SimpleNamespace(snap=SimpleNamespace(recipe={}, node=lambda n: node({'point_distance': 1.0}) if n == 'fused' else None))
    shown = lambda path, v: BuildStepPage._scan_value(page, path, v)
    assert shown('fused.point_distance', 0.4) == 1.0                     # untouched: the scan's own value
    assert shown('fused.point_distance', 0.6) == 0.6                     # the user's value
    assert shown('side.fuse.voxel', 0.4) == 0.4 and shown('fused.method', 'tsdf') == 'tsdf'
    page.snap.node = lambda n: None
    assert shown('fused.point_distance', 0.4) == 0.4
