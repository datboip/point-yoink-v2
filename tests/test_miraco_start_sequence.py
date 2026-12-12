# SPDX-License-Identifier: AGPL-3.0-or-later
"""The MIRACO start sequence (3 -> 7-11 fps): what it sends, and that the live source sends it once per connection,
after the first depth frame, never to a RANGE or with POINTYOINK_NO_DEVICE."""
import sys, time
from app2.scan import scanner_led, sources

FRAME = sources.FS


def test_commands_are_revoscans_with_our_depth_window():
    c = scanner_led.start_commands(1000)
    assert len(c) == 14 and all(x.startswith("echo s 0x") and x.endswith(" >/dev/rk_preisp") for x in c)
    assert "echo s 0x707 100 1000 >/dev/rk_preisp" in c and all(len(x) <= 60 for x in c)


def _source(sent):
    argv = [sys.executable, "-c", "import sys,time\nfor i in range(40): sys.stdout.buffer.write(bytes(%d)); sys.stdout.flush(); time.sleep(.05)" % FRAME]
    return sources.LiveSource(depth_argv=argv, colour_argv=[], start_fn=sent.append)


def _wait(cond, secs=5):
    end = time.monotonic() + secs
    while not cond() and time.monotonic() < end: time.sleep(.02)
    return cond()


def test_sent_once_after_the_first_frame(monkeypatch):
    monkeypatch.setattr(sources, "other_scanner", lambda dev=None: False)
    monkeypatch.setattr(sources, "foreign_camera", lambda dev=None: False)    # whatever is really plugged in stays out of it
    monkeypatch.delenv("POINTYOINK_NO_DEVICE", raising=False)
    sent = []; s = _source(sent); s.colour_argv = None
    s.start(lambda f: None)
    try:
        assert _wait(lambda: sent) and s.seq >= 1
        time.sleep(.3); assert len(sent) == 1
        from app2.scan.tracking import LIVE_MAX_DEPTH_MM
        assert sent == [LIVE_MAX_DEPTH_MM]
    finally:
        s.running = False; s._stop_streams(wait=True)


def test_not_sent_to_a_range_or_with_no_device(monkeypatch):
    monkeypatch.delenv("POINTYOINK_NO_DEVICE", raising=False)
    monkeypatch.setattr(sources, "other_scanner", lambda dev=None: True)
    sent = []; s = _source(sent); s.colour_argv = None
    s.start(lambda f: None)
    try:
        assert _wait(lambda: s.seq >= 3); s.device.flush(2); assert sent == []
    finally:
        s.running = False; s._stop_streams(wait=True)
    assert sources.RangeSource(depth_argv=["true"], colour_argv=[]).start_fn is None
    assert sources.LiveSource(depth_argv=["true"], colour_argv=[]).start_fn is None      # stand-in streams: nothing real to send to
