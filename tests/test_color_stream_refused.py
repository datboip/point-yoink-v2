"""A color stream that ends on its own (the USB port has no room for it) says why and what to do, instead of leaving the
big view empty; a working one says nothing."""
import os, sys, time
os.environ.setdefault('POINTYOINK_NO_DEVICE', '1')
from app2.scan import sources


def run(colour_cmd, wait=3.0):
    depth = [sys.executable, "-c", "import time; time.sleep(5)"]
    src = sources.LiveSource(depth_argv=depth, colour_argv=[sys.executable, "-c", colour_cmd])
    src.sink = lambda fr: None; src.running = True; src.restart()
    t = time.monotonic() + wait
    while time.monotonic() < t and not src.color_problem: time.sleep(0.05)
    src.running = False; src._stop_streams(wait=True)
    return src.color_problem


def test_no_room_on_the_usb_port_says_so():
    text = run("import sys; sys.stderr.write('VIDIOC_STREAMON returned -1 (No space left on device)\\n')")
    assert text == sources.COLOR_NO_ROOM and "another USB port" in text


def test_a_color_stream_that_stops_for_another_reason():
    assert run("import sys; sys.stderr.write('<<<<'); sys.exit(1)") == sources.COLOR_STOPPED


def test_a_working_color_stream_says_nothing():
    jpeg = "b'\\xff\\xd8' + b'x' * 10 + b'\\xff\\xd9'"
    assert run("import sys, time; sys.stdout.buffer.write(%s); sys.stdout.flush(); time.sleep(5)" % jpeg, wait=1.0) == ""

