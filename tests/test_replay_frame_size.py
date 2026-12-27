"""A replayed side comes back at the size it was recorded at: the MIRACO's 800x600, a RANGE's 640x400 or any other size
the side names. Made-up projects only (no scanner, no session): a counting sink stands in for the session."""
import json, os, struct
os.environ['POINTYOINK_NO_DEVICE'] = '1'
import numpy as np
import pytest
from app2.scan import fmt, profiles
from app2.scan.sources import ReplaySource

N = 5
MIRACO_SIZE = profiles.MIRACO.size
SIZES = [(640, 400), (640, 512), MIRACO_SIZE]


def param_dir(root, w, h):
    """A made-up calibration folder for a w x h depth picture."""
    d = os.path.join(root, 'param_%dx%d' % (w, h)); os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, 'Pl.bin'), 'wb') as f: f.write(struct.pack('<HH9f', w, h, 500, 0, w / 2, 0, 500, h / 2, 0, 0, 1))
    return d


def add_side(proj, root, w, h, no=0, n=N, right=True):
    """One saved side of n frames at w x h. Frame k holds k in its depth and k + 1 in its IR pictures, so a frame handed
    out can be told from every other."""
    os.makedirs(os.path.join(proj, 'data'), exist_ok=True)
    made = fmt.new_side_folder(proj, param_dir(root, w, h), w, h)
    folder = os.path.join(proj, 'data', '0101202600%04d' % no); os.rename(made, folder)   # a fixed name: the side order
    cache = os.path.join(folder, 'cache'); stamps, entries = [], []
    for k in range(n):
        name = fmt.frame_name(0, k)
        fmt.write_frame(cache, name, np.full((h, w), 3000 + k, np.uint16), np.full((h, w), k + 1, np.uint8), np.eye(4),
                        irr=np.full((h, w), k + 101, np.uint8) if right else None)
        stamps.append(dict(frame=name, t=float(k), ok=True, fit=.9, rmse=.5, reloc=False, near=100, far=450, led=False, gain=4, hinted=False))
        entries.append((0, k, np.eye(4)))
    fmt.write_side_report(cache, entries, stamps)
    return folder


def project(root, w, h, **kw):
    proj = os.path.join(str(root), 'ProjectLive01012026000000'); add_side(proj, str(root), w, h, **kw); return proj


def play(proj, lockstep=True, **kw):
    """Every frame the source hands out, played to the end."""
    src = ReplaySource(proj, lockstep=lockstep, fps=0, **kw); got = []
    def sink(fr): got.append(fr); src.ack()
    try:
        src.start(sink)
        assert src.done.wait(10), 'the replay did not finish: %d of %d frames came out' % (len(got), len(src.plan))
    finally: src.stop(); src.join()
    return got


@pytest.mark.parametrize('lockstep', [True, False])
@pytest.mark.parametrize('w,h', SIZES)
def test_every_frame_comes_out_at_the_recorded_size(tmp_path, w, h, lockstep):
    got = play(project(tmp_path, w, h), lockstep=lockstep)
    assert len(got) == N
    for k, fr in enumerate(got):
        assert fr.depth.shape == fr.irl.shape == fr.irr.shape == (h, w)
        assert fr.depth.dtype == np.uint16 and fr.irl.dtype == fr.irr.dtype == np.uint8
        assert np.all(fr.depth == 3000 + k) and np.all(fr.irl == k + 1) and np.all(fr.irr == k + 101)
        assert fr.seq == k + 1 and fr.meta['frame'] == fmt.frame_name(0, k)


@pytest.mark.parametrize('w,h', SIZES)
def test_a_side_without_right_ir_plays_at_its_size(tmp_path, w, h):
    got = play(project(tmp_path, w, h, right=False))
    assert [fr.depth.shape for fr in got] == [(h, w)] * N and all(fr.irr is None for fr in got)


def test_sides_of_different_sizes_each_keep_their_own(tmp_path):
    proj = os.path.join(str(tmp_path), 'ProjectLive01012026000000')
    for no, (w, h) in enumerate(SIZES): add_side(proj, str(tmp_path), w, h, no=no, n=3)
    got = play(proj)
    assert [fr.depth.shape for fr in got] == [(h, w) for w, h in SIZES for _ in range(3)]
    assert [fr.irl.shape for fr in got] == [fr.depth.shape for fr in got]
    assert [fr.meta['side'] for fr in got] == [0] * 3 + [1] * 3 + [2] * 3


def test_looping_keeps_the_size(tmp_path):
    proj = project(tmp_path, 640, 400, n=2); got = []
    src = ReplaySource(proj, fps=0, loop=True)
    def sink(fr):
        got.append(fr.depth.shape)
        if len(got) == 6: src.running = False
    try: src.start(sink); assert src.done.wait(10)
    finally: src.stop(); src.join()
    assert got == [(400, 640)] * 6


@pytest.mark.parametrize('w,h', [(640, 400), MIRACO_SIZE])
def test_the_file_size_tells_when_the_side_names_none(tmp_path, w, h):
    """An older side whose property.rvproj holds no frame size: the size of its depth files says which known size it is."""
    proj = project(tmp_path, w, h)
    for folder in fmt.saved_sides(proj):
        with open(os.path.join(folder, 'property.rvproj'), 'w') as f: json.dump({'scan_param': {}}, f)
    assert [fr.depth.shape for fr in play(proj)] == [(h, w)] * N
    for folder in fmt.saved_sides(proj): os.remove(os.path.join(folder, 'property.rvproj'))
    assert [fr.depth.shape for fr in play(proj)] == [(h, w)] * N


@pytest.mark.parametrize('lockstep', [True, False])
def test_a_frame_of_another_size_is_left_out(tmp_path, lockstep):
    """A damaged frame (cut short on disk) is skipped, the rest of the side still plays. In lockstep too: nobody
    finishes a frame that never went out, so the next one does not wait for it."""
    proj = project(tmp_path, 640, 400); cache = os.path.join(fmt.saved_sides(proj)[0], 'cache')
    bad = os.path.join(cache, fmt.frame_name(0, 2) + '.dph')
    with open(bad, 'r+b') as f: f.truncate(640 * 400)
    got = play(proj, lockstep=lockstep)
    assert [fr.meta['frame'] for fr in got] == [fmt.frame_name(0, k) for k in (0, 1, 3, 4)]
    assert all(fr.depth.shape == (400, 640) for fr in got)


def test_ir_of_another_size_than_the_depth_is_left_out(tmp_path):
    """Depth saved smaller than its IR pictures (a scanner's own lower-accuracy save) was never played, and still is not."""
    proj = project(tmp_path, 400, 300, n=2); cache = os.path.join(fmt.saved_sides(proj)[0], 'cache')
    for k in range(2): np.zeros((600, 800), np.uint8).tofile(os.path.join(cache, fmt.frame_name(0, k) + '.irl'))
    assert play(proj, lockstep=False) == []
