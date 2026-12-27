# SPDX-License-Identifier: AGPL-3.0-or-later
"""2.0.8 Projects list: the open project says "Open now" and why it cannot be deleted, with Close project; folders the
list cannot open show under "Other folders here"; every card picture is the plain gray model, old ones are redone once."""
import io, os, tempfile, time
from pathlib import Path

os.environ.setdefault("POINTYOINK_CONFIG", str(Path(tempfile.mkdtemp(prefix="pointyoink-projects-208-")) / "config.json"))
os.environ["POINTYOINK_NO_DEVICE"] = "1"
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
from PIL import Image
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QAbstractButton, QApplication, QFrame, QLabel, QPushButton

from app2.qt import theme
from app2.project_preview import PREVIEW_NAME, RENDERED, CHOSEN, VIEW, preview_bytes, preview_tag, project_rows


def _home(tmp_path, names):
    from app2.qt.workspace_home import WorkspaceHome
    app = QApplication.instance() or QApplication([]); theme.install(app)
    for n in names: (tmp_path / n / 'data' / 'side1').mkdir(parents=True); (tmp_path / n / 'data' / 'side1' / 'x.bin').write_bytes(b'0' * 10)
    home = WorkspaceHome(str(tmp_path)); home.resize(1280, 800); home.show(); app.processEvents()
    return app, home


def _open_list(app, home):
    home.refresh_projects(); home.projects_dropdown.click(); app.processEvents(); assert home.projects_popover.isVisible()


def _frames(home, name): return [c for c in home.projects_popover.findChildren(QFrame, name) if not c.isHidden()]
def _named(card, name): return [b for b in card.findChildren(QAbstractButton) if b.objectName() == name]
def _texts(w): return [l.text() for l in w.findChildren(QLabel) if l.isVisible()]


def test_open_project_says_open_now_and_why_and_offers_close(tmp_path):
    app, home = _home(tmp_path, ['ProjectLive111', 'ProjectLive222'])
    asked = []; home.close_requested.connect(lambda: asked.append(1))
    try:
        home.set_active_project(str(tmp_path / 'ProjectLive111')); _open_list(app, home)
        cards = {os.path.basename(c.path): c for c in _frames(home, 'WorkspaceProjectCard')}
        mine, other = cards['ProjectLive111'], cards['ProjectLive222']
        assert 'Open now' in _texts(mine) and 'Open now' not in _texts(other)
        assert _named(mine, 'WorkspaceProjectClose') and not _named(other, 'WorkspaceProjectClose')
        assert _named(mine, 'WorkspaceProjectOpen')[0].text() == 'Go to' and _named(other, 'WorkspaceProjectOpen')[0].text() == 'Open'   # not two "opens" on one card
        ask = _named(mine, 'WorkspaceProjectTrash')[0]
        assert ask.isEnabled() and ask.property('dimmed')                       # dimmed, but a click answers
        ask.click(); app.processEvents()
        assert 'This project is open. Open another one first.' in _texts(mine)
        assert not _named(mine, 'WorkspaceProjectDeleteYes')[0].isVisible()       # no Delete for the open one
        close = _named(mine, 'WorkspaceProjectCloseAsk')[0]; assert close.isVisible() and close.text() == 'Close project'
        close.click(); app.processEvents(); assert asked == [1]
        assert (tmp_path / 'ProjectLive111').is_dir()
        home.set_active_project(None); home.refresh_projects(); app.processEvents()   # the shell closed it: now it deletes like any other
        mine = next(c for c in _frames(home, 'WorkspaceProjectCard') if c.path.endswith('ProjectLive111'))
        assert 'Open now' not in _texts(mine)
        _named(mine, 'WorkspaceProjectTrash')[0].click(); app.processEvents()
        assert _named(mine, 'WorkspaceProjectDeleteYes')[0].isVisible()
    finally: home.close()


def test_folders_with_no_sides_show_as_other_folders_with_size_delete_and_open_folder(tmp_path):
    app, home = _home(tmp_path, ['ProjectLive111'])
    old = tmp_path / 'Project09102026101010'; old.mkdir(); (old / 'model.ply').write_bytes(b'x' * 5000); (old / 'shot.png').write_bytes(b'y' * 9000); (old / 'notes.txt').write_text('hi')
    bare = tmp_path / 'ProjectLive333'; (bare / 'data').mkdir(parents=True)                  # a project with a data folder and no sides
    blank = tmp_path / 'ProjectLive444'; (blank / 'data').mkdir(parents=True)                 # the empty project a plain launch has open
    for own in ('exports', 'captures', '.wifi-incoming'): (tmp_path / own).mkdir()            # the app's own folders are not "other folders"
    opened = []; home.open_folder = opened.append
    gone = []; home.project_deleted.connect(gone.append)
    try:
        home.set_active_project(str(blank)); _open_list(app, home)
        assert home.projects_dropdown.text() == 'Your projects (1)  ▾'
        rows = _frames(home, 'WorkspaceOtherFolder'); assert len(rows) == 2
        assert 'Other folders here (2)' in _texts(home.projects_popover)
        by = {os.path.basename(r.path): r for r in rows}; assert set(by) == {'Project09102026101010', 'ProjectLive333'}
        assert by['Project09102026101010'].inside.text() == 'Not a PointYoink 2 project · 1 model, 1 picture, 1 other file'
        assert by['ProjectLive333'].inside.text() == 'A project with no scan sides · empty'
        for _ in range(200):
            app.processEvents(); time.sleep(.01)
            if 'so far' not in home.space_note.text().replace('\u00a0', ' ') and 'KB' in ' '.join(_texts(by['Project09102026101010'])): break
        assert any('KB' in t for t in _texts(by['Project09102026101010']))             # its size is on the row
        note = home.space_note.text()
        note = note.replace('\u00a0', ' '); assert note.startswith('1 project, ') and ' 2 other folders, ' in note and note.endswith('.')
        [b for b in by['Project09102026101010'].findChildren(QPushButton) if b.text() == 'Open folder'][0].click()
        assert opened == [str(old)]
        row = by['Project09102026101010']; row.delete_box.ask.click(); app.processEvents()
        yes = _named(row, 'WorkspaceProjectDeleteYes')[0]; assert yes.isVisible() and 'Not undoable' in row.delete_box.question.text()
        yes.click()
        for _ in range(200):
            app.processEvents(); time.sleep(.01)
            if gone: break
        assert gone == [str(old)] and not old.exists() and blank.is_dir()
        app.processEvents(); assert len(_frames(home, 'WorkspaceOtherFolder')) == 1
    finally: home.close()


def test_no_other_folders_no_group_and_one_plain_total(tmp_path):
    app, home = _home(tmp_path, ['ProjectLive111'])
    try:
        _open_list(app, home)
        assert not _frames(home, 'WorkspaceOtherFolder') and not any(t.startswith('Other folders') for t in _texts(home.projects_popover))
        for _ in range(100):
            app.processEvents(); time.sleep(.01)
            if 'so far' not in home.space_note.text(): break
        assert home.space_note.text().replace('\u00a0', ' ').startswith('1 project, ') and 'other' not in home.space_note.text()
    finally: home.close()


def _mesh_project(tmp_path, name='ProjectLive555'):
    from stages import plyio
    p = tmp_path / name; (p / 'data' / 'side1').mkdir(parents=True)
    plyio.write_mesh(str(p / 'model.ply'), np.array([[0., 0, 0], [1, 0, 0], [0, 1, 0], [0, 0, 1]]), np.array([[0, 1, 2], [0, 1, 3], [0, 2, 3], [1, 2, 3]]))
    return p


def _saturation(raw):
    a = np.asarray(Image.open(io.BytesIO(raw)).convert('RGB')).astype(int)
    return int((a.max(2) - a.min(2)).max())


def test_an_old_green_preview_is_redone_once_as_the_plain_gray_model(tmp_path):
    p = _mesh_project(tmp_path); cache = p / PREVIEW_NAME
    Image.new('RGB', (560, 320), (40, 200, 60)).save(cache)                # saved before 2.0.8 from the Build view in a coverage look: newer than the model, no tag
    assert preview_tag(cache) == ''
    raw = preview_bytes(project_rows(tmp_path)[0])
    assert preview_tag(cache) == RENDERED and cache.read_bytes() == raw
    assert _saturation(raw) < 40                                           # gray: no channel far from the others anywhere
    stamp = cache.stat().st_mtime_ns
    assert preview_bytes(project_rows(tmp_path)[0]) and cache.stat().st_mtime_ns == stamp     # once: the tagged one is kept


def test_the_view_grab_is_only_for_the_users_pick_or_a_model_too_big_to_draw(tmp_path, monkeypatch):
    app = QApplication.instance() or QApplication([])
    from app2.qt import project_picker
    from app2.qt.project_picker import save_scene_preview
    p = _mesh_project(tmp_path); cache = p / PREVIEW_NAME

    class View:
        def isVisible(self): return True
        def grabFramebuffer(self):
            image = QImage(900, 600, QImage.Format.Format_RGB32); image.fill(0xff28c83c); return image

    assert not save_scene_preview(p, View()) and not cache.exists()        # Build's own save: the card draws this model itself
    assert save_scene_preview(p, View(), chosen=True) and preview_tag(cache) == CHOSEN
    os.utime(cache, ns=(time.time_ns() + 10**9,) * 2)
    picked = cache.read_bytes()
    assert not save_scene_preview(p, View()) and cache.read_bytes() == picked          # never over the user's pick
    assert _saturation(preview_bytes(project_rows(tmp_path)[0])) > 100 and cache.read_bytes() == picked   # and the card shows the pick
    cache.unlink()
    monkeypatch.setattr(project_picker, 'RENDER_LIMIT', 0)                 # as if the model were too big to draw on the card
    import app2.project_preview as pp; monkeypatch.setattr(pp, 'RENDER_LIMIT', 0)
    assert save_scene_preview(p, View()) and preview_tag(cache) == VIEW
    os.utime(cache, ns=(time.time_ns() + 10**9,) * 2)
    assert preview_bytes(project_rows(tmp_path)[0])                        # its only picture
    Image.new('RGB', (560, 320), (40, 200, 60)).save(cache); os.utime(cache, ns=(time.time_ns() + 10**9,) * 2)
    raw = preview_bytes(project_rows(tmp_path)[0])                       # an untagged old grab is not shown, even then:
    assert raw and _saturation(raw) < 40                                   # the card draws the model from a thinned read


def test_close_project_in_the_shell_leaves_nothing_open_so_it_can_be_deleted(tmp_path):
    from app2.qt.shell import MainWindow
    from app2.scan.ui_model import ScanState
    app = QApplication.instance() or QApplication([]); theme.install(app)
    project = tmp_path / 'ProjectLive12022026205100'; (project / 'data' / 'side1').mkdir(parents=True)
    made = []

    class Session:
        def __init__(self, bridge, path): self.bridge = bridge; self.path = path; self.closes = []
        def start(self):
            self.bridge("state", ScanState(project=self.path, n_sides=1, any_frames=True, cam="gone", source_kind="live",
                                           source_label="", near=100, far=450, gain=4, auto_range=True, auto_gain=False,
                                           led=False, has_led=False, below_bed=False, remove_base=False, recording=False,
                                           building=False, busy=None, learning=False, capture_mode="continuous"))
        def close(self, then=None):
            self.closes.append(then); self.bridge("closed", dict(then=then, project=self.path, lines=[], crashed=False))
        def cancel_build(self): pass

    def make(bridge, **over):
        session = Session(bridge, over.get("project") or str(project)); made.append(session); return session

    def pump(until, seconds=3):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            app.processEvents()
            if until(): return True
            time.sleep(.01)
        return until()

    win = MainWindow(make, gl=False, projects_dir=str(tmp_path)); win.show()
    try:
        assert pump(lambda: win.state is not None)
        win.show_workspace(); home = win.workspace; app.processEvents()
        if not home.projects_popover.isVisible(): home.projects_dropdown.click(); app.processEvents()   # it opens by itself at start now
        card = _frames(home, 'WorkspaceProjectCard')[0]
        assert 'Open now' in _texts(card)
        _named(card, 'WorkspaceProjectClose')[0].click()
        assert pump(lambda: win.session is None)
        assert made[0].closes == ['closed'] and win.isVisible() and win.stack.currentWidget() is home     # closed, the window stays, on Projects
        assert project.is_dir() and not win._is_open(str(project))
        app.processEvents(); card = _frames(home, 'WorkspaceProjectCard')[0]
        assert 'Open now' not in _texts(card) and not _named(card, 'WorkspaceProjectClose')
        assert not home.ribbon_tools['Build'].isEnabled()                    # nothing open
        _named(card, 'WorkspaceProjectTrash')[0].click(); app.processEvents(); _named(card, 'WorkspaceProjectDeleteYes')[0].click()
        assert pump(lambda: not project.exists())
        win._workspace_project(str(tmp_path / 'missing'))                   # and the app still opens things after
        win._menu_action("new"); assert pump(lambda: win.session is not None and len(made) == 2)
    finally:
        win._really = True; win.build.shutdown(); win.close(); win.deleteLater(); pump(lambda: False, .1)


def test_a_colored_scan_gets_the_same_plain_gray_picture(tmp_path):
    """A black part drawn in its own color was a dark smudge on the dark card."""
    import trimesh
    p = tmp_path / 'ProjectLive556'; (p / 'data' / 'side1').mkdir(parents=True)
    m = trimesh.creation.box(); m.visual.vertex_colors = np.tile([12, 12, 14, 255], (len(m.vertices), 1))     # black plastic
    m.export(str(p / 'model.ply'))
    from app2.builder.view_data import load_file
    assert load_file(str(p / 'model.ply')).get('vrgb') is not None          # the model does carry color
    raw = preview_bytes(project_rows(tmp_path)[0])
    a = np.asarray(Image.open(io.BytesIO(raw)).convert('RGB')).astype(int)
    assert _saturation(raw) < 40 and a.max() > 120                         # gray, and bright enough to see
