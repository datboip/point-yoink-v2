# SPDX-License-Identifier: AGPL-3.0-or-later
"""Where frames come from: the MIRACO in PC mode (LiveSource: plain v4l2-ctl, exactly what the Tk scanner runs), the
RANGE on USB (RangeSource) or a saved project played back at the scanner's pace (ReplaySource). The session sees the same thing from both: Frame
objects handed to its sink on the source's own thread, the newest colour picture (JPEG bytes) on request, and gain /
fill LED settings that go to the scanner (live) or nowhere (replay). Nothing here runs on the window's thread.

Safety: with POINTYOINK_NO_DEVICE=1 in the environment, anything that would talk to the real scanner (the default
v4l2-ctl commands, the gain control, the fill LED) raises instead of running. Tests set it; the command lines can be
swapped for a stand-in streamer (argv arguments), which is how LiveSource is tested without a scanner.
A MIRACO setting (gain, fill LED) or stream command never goes to a camera that belongs to another scanner: the RANGE
shows up at the same /dev/video0 and takes its settings differently."""
import collections, glob, json, os, queue, shutil, subprocess, sys, threading, time
import numpy as np
from app2 import REPO
from app2.scan import fmt
from app2.scan import profiles
from app2.scan import timing
from app2.scan.stream_health import ColorWatch

# the live view streams through v4l2-ctl (the v4l-utils package); without it no frame can come
MISSING_V4L2 = "The program that reads the scanner's cameras is missing. Install it with: sudo apt install v4l-utils"
COLOR_NO_ROOM = ("The color camera could not start: this USB port has no room left for it. Plug the scanner into another USB "
                 "port, straight into the PC (not a hub), away from other USB devices such as drives. It reconnects by itself.")
COLOR_STOPPED = "The color camera stopped. Unplug the scanner and plug it in again; it reconnects by itself."
COLOR_RESTARTING = "The color camera stopped sending pictures, so the color picture stands still. Restarting it."
COLOR_STUCK = ("The color camera stopped sending pictures, and restarting it did not help. Unplug the scanner and plug it in "
               "again; it reconnects by itself.")
COLOR_SILENT = "The color camera is not sending pictures. Restarting it."
COLOR_SILENT_STUCK = ("The color camera is not sending pictures, and restarting it did not help. Unplug the scanner and plug it "
                      "in again; it reconnects by itself.")
COLOR_BACK = "The color camera is sending pictures again."

MIRACO, RANGE, INSPIRE2 = profiles.MIRACO, profiles.RANGE, profiles.INSPIRE2     # nodes, formats and sizes come from the scanner profiles (profiles.py)
W, H = MIRACO.size                  # 800x600, the MIRACO's depth picture
COLOR_SYNC_S = .1   # nearest color exposure may be at most 100 ms from a depth frame
FS = MIRACO.frame_bytes             # Y16 800x1200: depth u16 | IR left u8 | IR right u8
DEPTH_DEV, COLOUR_DEV = MIRACO.depth_node, MIRACO.color_node        # /dev/video0, /dev/video2
DEPTH_ARGV = MIRACO.depth_argv()    # v4l2-ctl -d /dev/video0 --set-fmt-video width=800,height=1200,pixelformat=Y16  --stream-mmap --stream-to=-
COLOUR_ARGV = MIRACO.color_argv()   # the same on /dev/video2 with width=2000,height=1500,pixelformat=MJPG

try:
    from app2.scan.scanner_led import set_fill_led, send_start
except Exception:
    set_fill_led = send_start = None        # no LED control: the button stays off


def no_device():
    """POINTYOINK_NO_DEVICE=1: never talk to the real scanner (tests)."""
    return os.environ.get("POINTYOINK_NO_DEVICE") == "1"


def _refuse(what):
    raise RuntimeError("POINTYOINK_NO_DEVICE=1: %s refused (nothing is sent to the scanner)" % what)


def other_scanner(dev=None):
    """True when the camera at `dev` is known to belong to a scanner that is not a MIRACO (the RANGE)."""
    from app2.scan.usb_mode import camera_model
    return camera_model(dev or DEPTH_DEV) not in (None, "miraco")


def foreign_camera(dev=None):
    """True when the camera at `dev` is not a scanner of ours at all (a webcam, another maker's scanner): it is left alone."""
    from app2.scan import usb_mode
    return usb_mode.foreign_camera(dev or DEPTH_DEV)


FOREIGN_TEXT = "Another camera is plugged in where the scanner is expected, so it is left alone. Connect the scanner by USB and choose PC mode on it."
KNOWN_TEXT = "A %s is plugged in. PointYoink can't scan with it yet, so it is left alone. To scan, connect the MIRACO by USB and choose PC mode on it."


def foreign_text(dev=None):
    """The banner for a camera that is not ours: names it when it is a scanner we know of."""
    from app2.scan import usb_mode
    name = usb_mode.foreign_name(dev or DEPTH_DEV) or usb_mode.unsupported_name()      # a webcam can sit at the first camera node
    return KNOWN_TEXT % name if name else FOREIGN_TEXT


def miraco_depth():
    """The MIRACO's depth camera node: looked up by USB id, /dev/video0 when it cannot be (tests, no MIRACO)."""
    from app2.scan import usb_mode
    return usb_mode.miraco_nodes().get("depth", DEPTH_DEV)


def _miraco_only(what, dev=None):
    dev = dev or miraco_depth()
    if other_scanner(dev) or foreign_camera(dev): raise RuntimeError("%s is another camera, not a MIRACO: %s not sent" % (dev, what))


def set_ir_gain(g):
    """IR sensor gain (standard UVC control on the depth camera, 1..15). The scanner keeps exposure time on its own auto
    and refuses manual exposure, so gain is the brightness knob. Measured on a dark part: gain 4 gave about 2x the depth
    of the default 1; 15 clips the IR and loses depth again."""
    if no_device(): _refuse("IR gain")
    dev = miraco_depth(); _miraco_only("IR gain", dev)
    # a timeout: a call stuck on a half-gone USB device would hold up every later gain and LED change
    subprocess.run(["v4l2-ctl", "-d", dev, "--set-ctrl=gain=%d" % int(g)], capture_output=True, timeout=5)


def fill_led(on):
    if no_device(): _refuse("fill LED")
    dev = miraco_depth(); _miraco_only("the fill light setting", dev)
    set_fill_led(on, dev)


class Frame:
    """One depth frame as it arrived. t: time.monotonic() at arrival (the stamp's "t"). depth: HxW u16 in 0.1 mm, not cut
    yet. irl / irr: IR left / right, HxW u8 (irr None for older replays). meta: replay only, where the frame came from (side
    folder, frame name, its saved stamp)."""
    __slots__ = ("t", "depth", "irl", "irr", "seq", "meta")

    def __init__(self, t, depth, irl, irr=None, seq=0, meta=None):
        self.t, self.depth, self.irl, self.irr, self.seq, self.meta = t, depth, irl, irr, seq, meta


def split_y16(buf, t, seq):
    """One 1,920,000-byte Y16 800x1200 frame: depth = the first 960,000 bytes, IR left the next 480,000, IR right the last."""
    d = np.frombuffer(buf, np.uint16, W * H).reshape(H, W)
    irl = np.frombuffer(buf, np.uint8, W * H, W * H * 2).reshape(H, W)
    irr = np.frombuffer(buf, np.uint8, W * H, W * H * 3).reshape(H, W)
    return Frame(t, d, irl, irr, seq)


class DeviceControl:
    """Settings for the scanner, one after another on their own thread (a v4l2-ctl call can hang on a vanished device;
    the window and the tracker never wait for one). Gain goes out only when it changed; LED calls go out in order.
    gain_fn / led_fn: what sends them (the real ones by default; a test passes recorders)."""
    def __init__(self, live, gain_fn=None, led_fn=None, present=True):
        self.live = live;self.present=bool(present);self.led_desired=False; self.q = queue.Queue(); self.gain_set = None;self.led_state="unknown";self.led_request=0
        self.gain_fn = gain_fn or set_ir_gain
        # led_fn False: this scanner has no fill light we can switch
        self.led_fn = None if led_fn is False else (led_fn or (fill_led if set_fill_led is not None else None))
        threading.Thread(target=self._run, name="device", daemon=True).start()

    def _run(self):
        while True:
            fn, arg, done = self.q.get()
            if fn is StopIteration: return
            try:
                result=fn(arg) if fn is not None else None
                if callable(done):done(result,None)
            except Exception as e:
                print("device:", e, flush=True)
                if callable(done):done(None,e)
            if done is not None and not callable(done):done.set()

    def close(self):
        """No more settings: the thread ends once the queue is done (after stop's LED off and gain 1)."""
        self.q.put((StopIteration, None, None))

    @property
    def has_led(self): return self.live and self.led_fn is not None

    def gain(self, g):
        g = int(g)
        if g == self.gain_set: return
        self.gain_set = g
        if self.live: self.q.put((self.gain_fn, g, None))

    def forget_gain(self): self.gain_set = None            # after a reconnect: send it again on the next frame

    def led(self, on):
        if self.has_led:
            self.led_desired=bool(on);self.led_request+=1;request=self.led_request;available=self.present;self.led_state='pending' if available else 'unknown'
            def finished(result,error):
                if request!=self.led_request:return
                # A queued call or a no-return setter cannot confirm the physical light.
                confirmed=result.get('on') if isinstance(result,dict) and result.get('readback') is True else None
                self.led_state=('failed' if available and self.present else 'unknown') if error else ('on' if confirmed else 'off') if isinstance(confirmed,bool) else 'unverified'
            self.q.put((self.led_fn,bool(on),finished))

    def stream_lost(self):
        self.present=False;self.led_request+=1;self.led_state='unknown'

    def stream_arrived(self):
        if self.present:return
        self.present=True;self.forget_gain()
        if self.has_led:self.led(self.led_desired)

    def leave(self):
        """Closing: LED off, then the scanner's default gain 1 (always sent, as the Tk scanner does at exit)."""
        self.led(False)
        if self.live: self.q.put((self.gain_fn, 1, None))

    def flush(self, timeout=3.0):
        ev = threading.Event(); self.q.put((None, None, ev)); return ev.wait(timeout)


class FrameSource:
    live = False
    kind = "none"
    label = ""

    def __init__(self, gain_fn=None, led_fn=None):
        self.last_t = time.monotonic(); self.dead = False; self._colour = None
        self._color_lock=threading.Lock();self._color_history=[];self._color_seq=0
        self._color_listeners=set()
        self.device = DeviceControl(self.live, gain_fn, led_fn,present=not self.live)

    @property
    def has_led(self): return self.device.has_led

    def start(self, sink): raise NotImplementedError
    def stop(self): pass
    def restart(self): pass                                # reconnect after the stream died
    def present(self): return True                         # is the device there to reconnect to
    def color_arrived(self,jpeg,t,frame_id=None):
        with self._color_lock:
            self._color_seq+=1;self._colour=jpeg
            self._color_history.append(dict(jpeg=jpeg,t=float(t),seq=self._color_seq,frame_id=frame_id))
            self._color_history=self._color_history[-16:]
            listeners=tuple(self._color_listeners)
        for wake in listeners: wake()

    def subscribe_color(self, wake):
        with self._color_lock: self._color_listeners.add(wake)
        def unsubscribe():
            with self._color_lock: self._color_listeners.discard(wake)
        return unsubscribe

    def color_sample(self,t,max_offset=COLOR_SYNC_S):
        with self._color_lock:
            if not self._color_history:return None
            frame=min(self._color_history,key=lambda x:abs(x['t']-t))
            return dict(frame) if abs(frame['t']-t)<=max_offset else None

    def latest_color(self):
        with self._color_lock:return dict(self._color_history[-1]) if self._color_history else None

    def colour(self): return self._colour                  # newest colour frame, JPEG bytes (or None)
    def ack(self): pass                                    # the session finished a frame (lockstep replay waits for it)
    start_resends = 0                                      # how often resend_start() may be asked for while depth stays empty
    def resend_start(self): return False                   # send this scanner's own start again; False: it has none to send
    def gone_text(self): return ""                         # the banner when present() is False
    def join(self, timeout=2.0): pass                     # after stop(): wait (briefly) for the source's own threads


class LiveSource(FrameSource):
    """The MIRACO in PC mode: /dev/video0 Y16 800x1200 (depth, IR left, IR right, about 3 fps) and /dev/video2 MJPG
    2000x1500 colour, both through v4l2-ctl. The streams can die or stall under us (the scanner dropped off USB mid-side,
    seen live): gen tells a pump whether it still belongs to the current connection.
    depth_argv / colour_argv: the stream commands (default: the Tk scanner's, verbatim); a test passes a streamer."""
    live = True
    kind = "live"
    label = "Scanner in PC mode"
    model = MIRACO.id
    size = MIRACO.size                     # the depth picture
    frame_bytes = MIRACO.frame_bytes
    split = staticmethod(split_y16)
    clock = staticmethod(time.monotonic)   # stamps the arrivals (a test passes its own)
    opening = threading.Lock()             # held while streams are closed and opened: a reconnect, a color restart and stop() take turns
    noted = (COLOR_RESTARTING, COLOR_STUCK, COLOR_SILENT, COLOR_SILENT_STUCK)   # these reach the Log through notes, each when it happens

    def __init__(self, depth_argv=None, colour_argv=None, gain_fn=None, led_fn=None, depth_dev=DEPTH_DEV, start_fn=None):
        super().__init__(gain_fn, led_fn)
        self.color_watch = ColorWatch(); self.notes = collections.deque(); self.color_problem = ""; self._color_closed = None
        self.default_argv = depth_argv is None and colour_argv is None
        # start_fn(far_mm): the start sequence that takes depth from 3 to 7-11 fps (scanner_led.send_start; a test passes a recorder)
        self.start_fn = start_fn or ((lambda far: send_start(far, self.depth_dev)) if self.default_argv and send_start is not None else None)
        self.starts_sent = 0; self.stopping = False
        self.depth_argv = list(depth_argv or DEPTH_ARGV); self.colour_argv = list(colour_argv or COLOUR_ARGV)
        self.depth_dev = depth_dev
        self.proc = self.rgb = None; self.gen = 0; self.running = False; self.sink = None; self.seq = 0; self.pumps = []

    def _locate(self):
        """The MIRACO's cameras by USB id: another camera plugged in first moves it off /dev/video0 and /dev/video2."""
        if not self.default_argv: return
        from app2.scan import usb_mode
        n = usb_mode.miraco_nodes()
        if "depth" in n: self.depth_dev = n["depth"]; self.depth_argv = MIRACO.depth_argv(n["depth"])
        if "color" in n: self.colour_argv = MIRACO.color_argv(n["color"])

    def present(self):
        self._locate()
        return os.path.exists(self.depth_dev) and not (self.default_argv and (other_scanner(self.depth_dev) or foreign_camera(self.depth_dev)))

    def gone_text(self):
        if self.default_argv and os.path.exists(self.depth_dev) and other_scanner(self.depth_dev):
            return "A RANGE is plugged in, and this project was made with a MIRACO. Start a new project to scan with the RANGE."
        if self.default_argv and os.path.exists(self.depth_dev) and foreign_camera(self.depth_dev): return foreign_text(self.depth_dev)
        return "Scanner disconnected. Connect the USB cable and choose PC mode on the scanner. We will reconnect automatically."

    def _pump(self, p, gen):               # never drop a raw frame; the session decides what to keep
        out = p.stdout
        while self.running and self.gen == gen:
            fr = bytearray()
            while len(fr) < self.frame_bytes:
                c = out.read(self.frame_bytes - len(fr))
                if not c:
                    if self.gen == gen: self.dead = True
                    return
                fr += c
            self.last_t = self.clock(); self.seq += 1
            self.device.stream_arrived(); self._check_color(self.last_t, gen)
            self.sink(self.split(bytes(fr), self.last_t, self.seq))

    def _drain_err(self, p, tail):         # v4l2-ctl writes progress to stderr: read it all, keep the end for the reason
        try:
            for line in iter(lambda: p.stderr.read(4096), b""): tail[:] = (bytes(tail) + line)[-2048:]
        except (OSError, ValueError): pass

    def _color_ended(self, p, gen, tail):
        """The color stream ended on its own while depth may go on: say why, so the view is not just left empty."""
        if not self.running or self.gen != gen or p is self._color_closed: return
        try: p.wait(timeout=2)
        except subprocess.TimeoutExpired: return
        text = bytes(tail).decode("utf-8", "replace")
        self.color_problem = COLOR_NO_ROOM if "No space left" in text else COLOR_STOPPED

    def _pump_rgb(self, p, gen, stream=None):      # colour is only for looking at: keep the newest frame, drop the rest
        """stream: this color stream's number in color_watch (None: the current one)."""
        out = p.stdout; buf = b""; tail = bytearray()
        if stream is None: stream = self.color_watch.gen
        if getattr(p, "stderr", None) is not None:
            threading.Thread(target=self._drain_err, args=(p, tail), name="colour-err", daemon=True).start()
        while self.running and self.gen == gen:
            # A pipe read(size) waits for the whole block, even when a complete
            # JPEG is already available. read1 consumes the available packet.
            chunk = getattr(out, 'read1', out.read)(262144)
            if not chunk: self._color_ended(p, gen, tail); return
            buf += chunk
            while True:
                a0 = buf.find(b"\xff\xd8")
                if a0 < 0: buf = b""; break
                b0 = buf.find(b"\xff\xd9", a0 + 2)
                if b0 < 0: buf = buf[a0:]; break
                t_in = self.clock(); jpeg = buf[a0:b0 + 2]
                timing.mark('color_in'); timing.save_color(jpeg, t_in)
                back = self.color_watch.color(t_in, stream); buf = buf[b0 + 2:]
                if back is not None: self.color_problem = ""        # a picture of a stream that is being replaced changes nothing said
                if back: self.notes.append(COLOR_BACK)
                self.color_arrived(jpeg,t_in)

    def _check_color(self, t, gen):
        """A depth frame arrived at t. A color stream that is still open but went silent (color_watch says when) is
        opened again on a thread of its own: depth goes on meanwhile. One that ended by itself is _color_ended's."""
        p = self.rgb
        if p is None or p.poll() is not None: return
        watch = self.color_watch; act = watch.depth(t)
        if not act: return
        if act == "stuck": text = COLOR_SILENT_STUCK if watch.never else COLOR_STUCK
        else: text = COLOR_SILENT if watch.never else COLOR_RESTARTING
        self.color_problem = text
        if act == "stuck" or not watch.again: self.notes.append(text)       # one line per stall, however many restarts it takes
        if act == "restart":
            self._color_thread = threading.Thread(target=self._restart_color, args=(p, gen), name="colour-restart", daemon=True)
            self._color_thread.start()

    def _restart_color(self, old, gen):
        """Close the silent color stream `old` and, once its process is gone, open a new one, unless the connection was
        closed or replaced meanwhile."""
        self._color_closed = old
        if old.poll() is None: old.terminate()
        self._reap(old)
        with self.opening:
            if self.running and self.gen == gen and self.rgb is old:
                try: self.rgb = p = subprocess.Popen(self.colour_argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0)
                except OSError: self.color_problem = COLOR_STOPPED; return
                pump = threading.Thread(target=self._pump_rgb, args=(p, gen, self.color_watch.gen), name="colour-pump", daemon=True)
                self.pumps = [x for x in self.pumps if x.is_alive()] + [pump]; pump.start()
                self.color_watch.restarted()

    @staticmethod
    def _reap(p):                          # a v4l2-ctl stuck on a vanished device may ignore terminate
        try: p.wait(timeout=3)
        except subprocess.TimeoutExpired:
            p.kill()
            try: p.wait(timeout=2)
            except subprocess.TimeoutExpired: print("v4l2-ctl %d did not exit" % p.pid, flush=True)

    def _stop_streams(self, wait=False):
        """End both streams. wait: until both processes are gone (on the worker: closing, and before a reconnect opens
        the device again, so the new stream never finds the old one still holding it)."""
        ps = [p for p in (self.proc, self.rgb) if p is not None and p.poll() is None]
        for p in ps: p.terminate()
        if wait:
            for p in ps: self._reap(p)
        else:
            for p in ps: threading.Thread(target=self._reap, args=(p,), daemon=True).start()

    def start(self, sink):
        self.sink = sink; self.running = True; self.restart()
        self.device.led(False)                         # the scanner can't report the LED state back: start from off

    def restart(self):
        with self.opening: self._open()

    def _open(self):
        if self.default_argv and no_device(): _refuse("streaming from %s" % self.depth_dev)
        if self.default_argv: self._find_cameras()
        self.device.stream_lost()
        self._stop_streams(wait=True); self.gen += 1; gen = self.gen
        if self.depth_argv and self.depth_argv[0] == "v4l2-ctl" and shutil.which("v4l2-ctl") is None:
            self.missing = MISSING_V4L2; self.dead = True; return           # nothing to stream with: say so, not "no frames"
        self.missing = ""; self.color_problem = ""; self.color_watch.start()
        self.proc = subprocess.Popen(self.depth_argv, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
        self.rgb = subprocess.Popen(self.colour_argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=0) if self.colour_argv else None
        self.last_t = time.monotonic(); self.dead = False; self.device.forget_gain()
        self.pumps = [threading.Thread(target=self._pump, args=(self.proc, gen), name="depth-pump", daemon=True)]
        if self.rgb is not None: self.pumps.append(threading.Thread(target=self._pump_rgb, args=(self.rgb, gen, self.color_watch.gen), name="colour-pump", daemon=True))
        for t in self.pumps: t.start()
        self._started(gen)

    def _find_cameras(self):
        """Before the real stream commands run: is the camera there ours to use."""
        self._locate()
        if other_scanner(self.depth_dev): raise RuntimeError("%s is another scanner, not a MIRACO" % self.depth_dev)
        if foreign_camera(self.depth_dev): raise RuntimeError("%s is another camera, not a MIRACO: left alone" % self.depth_dev)

    def _started(self, gen):               # the streams of connection `gen` were just opened
        if self.start_fn is not None: self.device.q.put((self._send_start, gen, None))

    def _send_start(self, gen):
        """On the device thread: once this connection's first depth frame is in, the start sequence (scanner_led.send_start).
        Given up when the connection was replaced or no frame comes."""
        seq = self.seq; end = time.monotonic() + 8.0
        while self.seq == seq:
            if self.gen != gen or not self.running or self.stopping or time.monotonic() > end: return
            time.sleep(.05)
        if self.gen != gen or self.stopping or no_device() or other_scanner(self.depth_dev) or foreign_camera(self.depth_dev): return
        from app2.scan.tracking import LIVE_MAX_DEPTH_MM
        self.start_fn(LIVE_MAX_DEPTH_MM); self.starts_sent += 1

    def stop(self):
        """Leave the scanner as found: LED off, default gain, streams closed and their processes gone. Runs on the
        session's worker (up to 3 s for the settings and 5 s per stream on a hung v4l2-ctl; the window never waits)."""
        self.stopping = True                    # a start sequence still waiting for a first frame gives up, so LED off and gain 1 go out now
        self.device.leave()
        if not self.device.flush(3.0): print("device: LED off / gain 1 not confirmed within 3 s", flush=True)
        self.device.close()
        self.running = False
        with self.opening: self._stop_streams(wait=True)

    def join(self, timeout=2.0):
        for t in self.pumps: t.join(timeout)


def split_range(buf, t, seq):
    """One RANGE frame: its depth, the infrared camera the depth is drawn from (as irl) and the other one."""
    from app2.scan import range_device
    d, ir, other = range_device.split(buf)
    return Frame(t, d, ir, other, seq)


class RangeSource(LiveSource):
    """The Revopoint RANGE on USB: Y16 640x800 (its own depth 640x400 and two infrared pictures, about 10 fps) and MJPG
    1280x800 color, both through v4l2-ctl. Its camera numbers change whenever it restarts, and it restarts by itself
    after a stream is closed, so they are looked up at every (re)connect. Once frames arrive it gets its settings
    (range_device.setting lines: exposure, gain, depth range); the power-on values give under 5 fps. The session's IR
    gain (1 to 15) goes out as one of range_device.BRIGHTNESS's exposure and gain pairs. It has no fill light to switch.
    depth_argv / colour_argv: stand-in stream commands for tests (then no camera is looked up and nothing is sent).
    settings: the lines to send (default START). send_fn(lines, node): what sends them (a test passes a recorder)."""
    label = "RANGE on USB"
    model = RANGE.id
    size = RANGE.size
    frame_bytes = RANGE.frame_bytes
    split = staticmethod(split_range)
    START = (("exposure", 8000), ("exposure2", 8000), ("gain", 56), ("depth_range", 300, 1500))    # about 10 fps, for a part at 0.5 to 1 m

    def __init__(self, depth_argv=None, colour_argv=None, settings=None, send_fn=None):
        super().__init__(depth_argv, colour_argv, gain_fn=self._send_gain, led_fn=False, depth_dev=None)
        self.start_fn = None                     # the MIRACO's start sequence is not for a RANGE (it gets its own settings)
        from app2.scan import range_device
        self.gain_step = None; self.leaving = False
        self.settings = [range_device.setting(*s) for s in (self.START if settings is None else settings)]
        self.send_fn = send_fn or (range_device.send if self.default_argv else None); self.settings_sent = 0
        self.closed_t = float('-inf')
        if self.default_argv: self.depth_argv = self.colour_argv = None

    def present(self):
        if not self.default_argv: return True
        from app2.scan import range_device
        return "depth" in range_device.nodes()

    def gone_text(self):
        from app2.scan.usb_mode import scanner_model
        if self.default_argv and scanner_model() == "miraco":      # the RANGE came out and a MIRACO went in (user, 2026-12-04: it only said "connect the RANGE")
            return "A MIRACO is plugged in, and this project was made with a RANGE. Start a new project to scan with the MIRACO."
        return "Scanner disconnected. Connect the RANGE's USB cable. We will reconnect automatically."

    RESTART_S = 3.5                        # measured 2026-11-22: cameras gone 2.3 s after a close, back at 2.9 s

    def _find_cameras(self):
        from app2.scan import range_device
        if any(p is not None and p.poll() is None for p in (self.proc, self.rgb)):
            self._stop_streams(wait=True); self.closed_t = time.monotonic()      # closing makes the scanner restart
        end = self.closed_t + self.RESTART_S
        while time.monotonic() < end and self.running: time.sleep(.1)             # cameras found before that are about to go
        found = range_device.nodes()
        if "depth" not in found: raise RuntimeError("the RANGE's cameras are not there (it takes about 10 s after plugging in or closing)")
        self.depth_dev = found["depth"]; self.depth_argv = RANGE.depth_argv(found["depth"])        # Y16 640x800
        self.colour_argv = RANGE.color_argv(found["color"]) if "color" in found else None           # MJPG 1280x800

    def stop(self): self.leaving = True; super().stop()

    def _started(self, gen):
        if self.send_fn is not None and self.settings: self.device.q.put((self._send_settings, gen, None))

    def _send_settings(self, gen):
        """On the device thread: wait for this connection's first frame (a setting sent to a camera that is not
        streaming yet can be lost), then send. Given up when the connection was replaced or no frame comes."""
        seq = self.seq; end = time.monotonic() + 8.0
        while self.seq == seq:
            if self.gen != gen or not self.running or time.monotonic() > end: return
            time.sleep(.05)
        if self.gen != gen: return
        from app2.scan import range_device
        step = [] if self.gain_step is None else range_device.brightness(self.gain_step)    # START's gain is not the user's
        self.send_fn(self.settings + step, self.depth_dev); self.settings_sent += 1

    def _send_gain(self, g):
        """On the device thread: the session's IR gain as an exposure and gain pair. Before this connection's first
        settings went out it is only kept: they take it along."""
        from app2.scan import range_device
        if self.leaving: return                 # closing: the RANGE restarts with its own values, nothing to put back
        self.gain_step = int(g)
        if self.send_fn is not None and (self.settings_sent or not self.settings) and self.seq: self.send_fn(range_device.brightness(g), self.depth_dev)


def split_inspire(buf, t, seq):
    """One INSPIRE 2 frame: the RANGE's layout at 640x512."""
    from app2.scan import inspire_device
    d, ir, other = inspire_device.split(buf)
    return Frame(t, d, ir, other, seq)


class InspireSource(RangeSource):
    """The Revopoint INSPIRE 2 on USB: Y16 640x1024 (depth 640x512 and two infrared pictures) and MJPG 1280x800 color.
    It shares the RANGE's USB id and ways (see inspire_device); its start lines are the ones RevoScan sends it, and
    the projector goes off again when the stream closes."""
    label = "INSPIRE 2 on USB"
    model = INSPIRE2.id
    size = INSPIRE2.size
    frame_bytes = INSPIRE2.frame_bytes
    split = staticmethod(split_inspire)

    def __init__(self, depth_argv=None, colour_argv=None, settings=None, send_fn=None):
        from app2.scan import inspire_device
        super().__init__(depth_argv, colour_argv, settings=(), send_fn=send_fn or (inspire_device.send if depth_argv is None else None))
        self.settings = [inspire_device.setting(*s) for s in (inspire_device.START if settings is None else settings)]
        self.starts_resent = 0

    def present(self):
        if not self.default_argv: return True
        from app2.scan import inspire_device
        return "depth" in inspire_device.nodes()

    def gone_text(self):
        return "Scanner disconnected. Connect the INSPIRE 2's USB cable. We will reconnect automatically."

    def _find_cameras(self):
        from app2.scan import inspire_device
        if any(p is not None and p.poll() is None for p in (self.proc, self.rgb)):
            self._stop_streams(wait=True); self.closed_t = time.monotonic()
        end = self.closed_t + self.RESTART_S
        while time.monotonic() < end and self.running: time.sleep(.1)
        found = inspire_device.nodes()
        if "depth" not in found: raise RuntimeError("the INSPIRE 2's cameras are not there (it can take about 10 s after plugging in)")
        self.depth_dev = found["depth"]; self.depth_argv = INSPIRE2.depth_argv(found["depth"])
        self.colour_argv = INSPIRE2.color_argv(found["color"]) if "color" in found else None

    def _send_gain(self, g):
        from app2.scan import inspire_device
        if self.leaving: return
        self.gain_step = int(g)
        if self.send_fn is not None and (self.settings_sent or not self.settings) and self.seq: self.send_fn(inspire_device.brightness(g), self.depth_dev)

    start_resends = 3                      # while frames arrive with no depth in them (the projector may be off)

    def resend_start(self):
        """This connection's start lines again, the same ones sent when it opened (they end with the projector on),
        with the gain in use. Queued for the device thread; False when there is nothing to send them with."""
        if self.send_fn is None or not self.settings or self.leaving or not self.running or not self.seq: return False
        self.device.q.put((self._resend_settings, self.gen, None)); return True

    def _resend_settings(self, gen):
        if self.gen != gen or self.leaving or not self.running: return
        from app2.scan import inspire_device
        step = [] if self.gain_step is None else inspire_device.brightness(self.gain_step)
        self.send_fn(self.settings + step, self.depth_dev); self.settings_sent += 1; self.starts_resent += 1

    def stop(self):
        self.leaving = True
        if self.send_fn is not None and self.depth_dev and self.settings_sent:
            from app2.scan import inspire_device
            try: self.send_fn([inspire_device.setting(*s) for s in inspire_device.STOP], self.depth_dev)
            except Exception: pass
        super().stop()


class ReplaySource(FrameSource):
    """Plays the saved sides of a project as if the scanner sent them: data/<side>/cache/*.dph + *.irl in recorded order
    (pointyoink_track.json's stamps, else by pass and frame number), about 3 fps, colour from the side's thumb_rgb.jpg.
    Every side plays at the size it was recorded at (frame_size), whichever scanner made it; a session takes only the
    frames of the size it was opened for and leaves the others out. Never writes anything.
    sides: which sides, as 1-based numbers or folder names (default: all saved sides).
    lockstep=True: the next frame goes out when the session has finished the last one (tests, as fast as the tracker).
    loop: start over at the end. limit: at most this many frames. stall=(n, secs): stop sending for secs after the n-th
    frame, to try the watchdog and reconnect. on_before(meta): called on the player's thread just before a frame goes
    out (a test presses buttons there). skip: leave out the first frames."""
    kind = "replay"

    def __init__(self, project, sides=None, fps=3.0, lockstep=False, loop=False, limit=None, stall=None, skip=0, on_before=None):
        super().__init__(); self.on_before = on_before
        self.project = project; self.fps = fps; self.lockstep = lockstep; self.loop = loop; self.stall = stall
        self.label = "Replay: %s, %s" % (os.path.basename(os.path.normpath(project)),
                                         "in lockstep" if lockstep else "%g fps" % fps)
        self.folders = self.pick_sides(project, sides); self.skip, self.limit = skip, limit; self._plan = None
        self.credit = threading.Semaphore(1); self.running = False; self.done = threading.Event(); self.sent = 0
        self.reconnects = 0; self._sizes = {}

    @staticmethod
    def pick_sides(project, sides):
        """The side folders to play: sides as 1-based numbers or folder names (None: every saved side)."""
        folders = fmt.saved_sides(project)
        if sides is None: return folders
        out = []
        for i in sides:
            if isinstance(i, int):
                if not 1 <= i <= len(folders): raise ValueError("no side %d in %s (it has %d)" % (i, project, len(folders)))
                out.append(folders[i - 1])
            else:
                f = os.path.join(project, "data", i)
                if f not in folders: raise ValueError("no saved side %s in %s" % (i, project))
                out.append(f)
        return out

    @property
    def plan(self):
        """[(side index, folder, frame name, saved stamp or None)] in playing order. Made on first use: the app first
        uses it on the player thread (reading every side's stamps must not hold up the window); a test can read or trim
        it before start()."""
        if self._plan is None:
            plan = []
            for si, f in enumerate(self.folders):
                cache = os.path.join(f, "cache")
                try:
                    with open(os.path.join(cache, fmt.TRACK_JSON)) as fh: stamps = json.load(fh).get("stamps") or []
                except Exception: stamps = []
                if stamps: items = [(s["frame"], s) for s in stamps]
                else: items = [(os.path.basename(p)[:-4], None) for p in sorted(glob.glob(os.path.join(cache, "frame_*.dph")))]
                plan += [(si, f, n, s) for n, s in items if os.path.exists(os.path.join(cache, n + ".dph"))]
            plan = plan[self.skip:]
            self._plan = plan[:self.limit] if self.limit else plan
        return self._plan

    @plan.setter
    def plan(self, v): self._plan = v

    def frame_size(self, folder, dph):
        """(W, H) of a side's saved frames, read the way the build reads it: its property.rvproj says, else the size of
        the depth file `dph` tells, else it is the MIRACO's 800x600. Looked up once per side."""
        size = self._sizes.get(folder)
        if size is None:
            from register import frame_size
            size = self._sizes[folder] = frame_size(os.path.join(folder, "cache"), [dph])
        return size

    def start(self, sink):
        self.sink = sink; self.running = True
        self.thread = threading.Thread(target=self._run, name="replay", daemon=True); self.thread.start()

    def join(self, timeout=2.0):
        t = getattr(self, "thread", None)
        if t is not None: t.join(timeout)

    def stop(self): self.running = False; self.credit.release(); self.device.close()

    def ack(self):
        self.last_t = time.monotonic()                     # the session is keeping up: not a dead stream
        if self.lockstep: self.credit.release()

    def restart(self): self.reconnects += 1; self.last_t = time.monotonic(); self.dead = False

    def present(self): return not self.done.is_set()      # played to the end: gone, nothing to reconnect to

    def gone_text(self): return "Replay finished: no more frames."

    def _run(self):
        t_next = time.monotonic(); last_side = None
        while self.running:
            for k, (si, folder, name, stamp) in enumerate(self.plan):
                if not self.running: break
                if self.lockstep: self.credit.acquire()
                elif self.fps > 0:
                    t_next += 1.0 / self.fps; time.sleep(max(0.0, t_next - time.monotonic()))
                if not self.running: break
                if self.stall and self.sent == self.stall[0]:
                    time.sleep(self.stall[1]); t_next = time.monotonic()
                if si != last_side:
                    last_side = si; p = os.path.join(folder, "thumb_rgb.jpg")
                    if os.path.exists(p):
                        with open(p, "rb") as fh: self._colour = fh.read()
                    else: self._colour = None
                cache = os.path.join(folder, "cache")
                d = np.fromfile(os.path.join(cache, name + ".dph"), np.uint16)
                irl = np.fromfile(os.path.join(cache, name + ".irl"), np.uint8)
                w, h = self.frame_size(folder, os.path.join(cache, name + ".dph"))
                if d.size != w * h or irl.size != w * h:                # a frame that is not the side's size is left out
                    if self.lockstep: self.credit.release()             # nobody will finish it: the next frame need not wait
                    continue
                nxt = self.plan[k + 1] if k + 1 < len(self.plan) else None
                prv = self.plan[k - 1] if k > 0 else None
                meta = dict(side=si, folder=folder, frame=name, stamp=stamp, k=k,
                            first_of_side=prv is None or prv[0] != si,
                            first_of_pass=prv is None or prv[0] != si or prv[2][:9] != name[:9],
                            last_of_side=nxt is None or nxt[0] != si,
                            last_of_pass=nxt is None or nxt[0] != si or nxt[2][:9] != name[:9])
                if self.on_before is not None: self.on_before(meta)
                self.last_t = time.monotonic(); self.sent += 1
                image_path=os.path.join(cache,name+".img")
                if os.path.isfile(image_path):
                    with open(image_path,"rb") as f:self.color_arrived(f.read(),self.last_t,frame_id=name)
                right_path=os.path.join(cache,name+".irr")
                irr=np.fromfile(right_path,np.uint8) if os.path.isfile(right_path) else None
                irr=irr.reshape(h,w) if irr is not None and irr.size==w*h else None
                self.sink(Frame(self.last_t, d.reshape(h, w), irl.reshape(h, w), irr, self.sent, meta))
            if not self.loop: break
        if self.lockstep and self.running: self.credit.acquire()       # the last frame is handled too
        self.done.set()
