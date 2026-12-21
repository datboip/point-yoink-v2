"""A project first imported as finished models only, that later gets its scan frames (a Full import over USB or the
scanner sending it over Wi-Fi), is a full project: Prepare and Build, not a read-only "Model only" view."""
from app2.imported_projects import imported_project
from app2.project_preview import project_rows
from app2.transfer.projects import MODELS_ONLY_MARK, import_projects, library_folder
from scanner.adopt_device_scan import is_models_only, needs_preparation
from tests.test_app2_project_import import scanner


def models_only_copy(library, name='ProjectLive123'):
    side = library / name / 'data' / 'side1'; side.mkdir(parents=True)
    (side / 'property.rvproj').write_text('{}'); (side / 'fuse_mesh_rgb.ply').write_bytes(b'ply')
    (library / name / MODELS_ONLY_MARK).write_text('Imported without raw frames: finished models only.\n')
    return library / name


def test_frames_arriving_in_a_models_only_copy_make_it_a_full_project(tmp_path):
    project = models_only_copy(tmp_path)
    assert is_models_only(project) and not needs_preparation(project)
    (project / 'data' / 'side1' / 'cache').mkdir()
    (project / 'data' / 'side1' / 'cache' / 'frame_000_0000.dph').write_bytes(b'raw-data')    # what Wi-Fi added
    assert not is_models_only(project) and needs_preparation(project)
    kind, sides = imported_project(project)
    assert kind == 'models' and [s['name'] for s in sides] == ['side1']                    # its models open, with Prepare offered
    row = next(r for r in project_rows(tmp_path) if r['folder'] == project.name)
    assert not row['models_only']


def test_full_import_fills_the_models_only_copy_instead_of_skipping(tmp_path):
    root = scanner(tmp_path); library = tmp_path / 'library'; events = []
    copy = models_only_copy(library); assert copy == library_folder(library, 'ProjectLive123')
    (copy / 'data' / 'side1' / 'fuse_mesh_rgb.ply').write_bytes(b'mine')
    import_projects(root, library, ['ProjectLive123'], lambda kind, **d: events.append((kind, d)), what={'ProjectLive123': 'full'})
    assert [k for k, _ in events if k in ('saved', 'exists')] == ['saved']
    assert (copy / 'data' / 'side1' / 'cache' / 'frame_000_0000.dph').read_bytes() == b'raw-data'
    assert (copy / 'model.ply').read_bytes() == b'ply'                                       # what the copy lacked
    assert (copy / 'data' / 'side1' / 'fuse_mesh_rgb.ply').read_bytes() == b'mine'           # what it had stays
    assert not (copy / MODELS_ONLY_MARK).exists() and not is_models_only(copy)
    assert sorted(p.name for p in library.iterdir() if not p.name.startswith('.')) == ['ProjectLive123']   # no second copy


def test_a_models_import_onto_a_models_only_copy_still_skips(tmp_path):
    root = scanner(tmp_path); library = tmp_path / 'library'; events = []
    copy = models_only_copy(library)
    import_projects(root, library, ['ProjectLive123'], lambda kind, **d: events.append((kind, d)), what={'ProjectLive123': 'models'})
    assert [k for k, _ in events if k in ('saved', 'exists')] == ['exists'] and is_models_only(copy)
