"""Without v4l2-ctl (the v4l-utils package) the live view can't read the cameras: the source says so, the banner tells
how to install it, and no stream process is started."""
import types
from app2.scan import sources, ui_model


def test_restart_without_v4l2_ctl_says_so(monkeypatch):
    monkeypatch.setattr(sources.shutil, "which", lambda name: None)
    started = []
    monkeypatch.setattr(sources.subprocess, "Popen", lambda *a, **k: started.append(a))
    src = sources.LiveSource.__new__(sources.LiveSource)
    src.proc = src.rgb = None; src.gen = 0; src.default_argv = None
    src.depth_argv = ["v4l2-ctl", "-d", "/dev/video0"]; src.colour_argv = None
    src.device = types.SimpleNamespace(stream_lost=lambda: None)
    src.restart()
    assert src.dead and src.missing == sources.MISSING_V4L2 and started == []


def _view(monkeypatch, **kw):
    base = dict(picked=None, cam="noframes", slow=False, building=False, recording=False, picked_touch=False, lost_display=False,
                stream_warning=None, source_label="INSPIRE 2 on USB")
    base.update(kw); monkeypatch.setattr(ui_model, "buttons", lambda s: {"hint": ""})
    return ui_model.status_view(types.SimpleNamespace(**base), None, None, 0.0, "", "", quiet=12)


def test_banner_names_the_package_and_pc_mode_only_for_a_miraco(monkeypatch):
    missing = _view(monkeypatch, stream_warning=sources.MISSING_V4L2).banner
    assert "can't be read" in missing[1] and "sudo apt install v4l-utils" in missing[2]
    assert _view(monkeypatch).banner[2] == "Check the USB cable."                        # an INSPIRE has no PC mode
    assert "PC mode" in _view(monkeypatch, source_label="Scanner in PC mode").banner[2]
