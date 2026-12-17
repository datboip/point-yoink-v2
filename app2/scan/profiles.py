# SPDX-License-Identifier: AGPL-3.0-or-later
"""One profile per scanner PointYoink can scan with: the facts that used to be spread over the code (USB identity,
camera nodes, stream format and size, how a frame is split, which way up its pictures are, where its calibration and
its saved controls live). The rest of the app reads them from here, so a new scanner starts as a new profile plus the
little code only it needs (user 2026-11-27). Plain data: this module imports nothing of the app and never looks at a
device.

What is NOT here, on purpose: the commands themselves. `commands` only names the module that holds a scanner's own
(scanner_led: the MIRACO's fill light and start sequence; range_device: the RANGE's settings and their allow-list).
A command meant for one scanner must never reach another (one line RevoScan sends restarts the RANGE), and the guards
for that live with the commands."""
from dataclasses import dataclass, field


def stream_argv(node, pixelformat, width, height):
    """The v4l2-ctl command that streams one camera to its standard output (the Tk scanner's, verbatim)."""
    return ["v4l2-ctl", "-d", node, "--set-fmt-video", "width=%d,height=%d,pixelformat=%s" % (width, height, pixelformat), "--stream-mmap", "--stream-to=-"]


@dataclass(frozen=True)
class Profile:
    id: str                         # the model name used all over the app and saved in the config: "miraco", "range"
    name: str                       # as said to the user
    vendor: str                     # USB vendor id
    usb_modes: dict                 # USB product id -> "transfer" (File Transfer, no cameras) or "pc" (cameras on)
    pc_product: str                 # the product id it scans under
    node_rule: str                  # "fixed": the nodes below. "sysfs": looked up by USB id and camera name at every connect
    depth_node: str = None
    color_node: str = None
    node_names: dict = field(default_factory=dict)      # sysfs rule: {"depth": a word in that camera's name, "color": ...}
    depth_format: tuple = None      # (v4l2 pixelformat as given to v4l2-ctl, width, height) of the depth stream
    color_format: tuple = None
    depth_fourcc: str = "Y16"       # as v4l2-ctl lists it
    size: tuple = None              # (w, h) of the depth picture inside a frame
    frame_bytes: int = 0            # one depth-stream frame
    color_size: tuple = None
    header_pixels: int = 0          # depth pixels at the start of a frame that hold counters, not depth
    split: str = ""                 # the function in app2.scan.sources that splits one frame
    source: str = ""                # the class in app2.scan.sources that streams it
    turn: int = 0                   # quarter turns clockwise that show its pictures upright
    commands: str = ""              # the module in app2.scan holding the commands it takes (see the note at the top)
    calibration: str = "param"      # "param": imported with a project from the scanner. "scanner": read from the scanner over USB
    calibration_size: tuple = None  # the frame size its Pl.bin names: how the scanner of an old project is told
    section: str = "scan"           # the config section its controls are saved under
    auto_gain: bool = False         # may Auto gain run (tried on a RANGE 2026-11-23: the tracker drifted)
    near: int = None                # where the controls start when nothing is saved; None: camera_profiles.json has them
    far: int = None
    gain: int = None
    firmware_xu: tuple = None       # (extension unit, selector) its version text is read from

    def depth_argv(self, node=None): return stream_argv(node or self.depth_node, *self.depth_format)
    def color_argv(self, node=None): return stream_argv(node or self.color_node, *self.color_format)

    @property
    def usb_id(self): return (self.vendor, self.pc_product)

    @property
    def depth_mode(self): return (self.depth_fourcc, "%dx%d" % self.depth_format[1:])     # as scanner_check lists a camera's formats


MIRACO = Profile(
    id="miraco", name="MIRACO", vendor="2207",                  # Rockchip, the MIRACO's board
    usb_modes={"0017": "transfer", "0005": "pc"}, pc_product="0005",
    node_rule="fixed", depth_node="/dev/video0", color_node="/dev/video2",
    depth_format=("Y16 ", 800, 1200), color_format=("MJPG", 2000, 1500),      # "Y16 " with its space: the four characters v4l2-ctl takes
    size=(800, 600), frame_bytes=800 * 600 * 4, color_size=(2000, 1500),       # depth u16 | IR left u8 | IR right u8
    split="split_y16", source="LiveSource", turn=0, commands="scanner_led",
    calibration="param", calibration_size=(800, 600), section="scan", auto_gain=True,
    near=100, far=450, gain=1, firmware_xu=(4, 6))

RANGE = Profile(
    id="range", name="RANGE", vendor="2207",
    usb_modes={"110c": "pc"}, pc_product="110c",                # one identity: it has no File Transfer mode
    node_rule="sysfs", node_names={"depth": "Depth", "color": "RGB"},      # its camera numbers change whenever it restarts
    depth_format=("Y16 ", 640, 800), color_format=("MJPG", 1280, 800),
    size=(640, 400), frame_bytes=640 * 400 * 4, color_size=(1280, 800), header_pixels=40,      # depth u16 on top, the infrared bytes below
    split="split_range", source="RangeSource", turn=1,          # its cameras sit sideways in its bar
    commands="range_device",
    calibration="scanner", calibration_size=(640, 400), section="scan_range", auto_gain=False,
    firmware_xu=(4, 6))

# The INSPIRE 2 answers on USB with the RANGE's own id (2207:110c), so it lists no USB modes of its own: it is told
# from a RANGE by its cameras (inspire_device.is_inspire: it offers Y16 640x1024, not the RANGE's 640x800). Its depth
# camera sends the RANGE's layout at 640x512: depth u16 on top, the two infrared pictures below. It takes the RANGE's
# setting lines over the same USB control; RevoScan sends it the same lines over Wi-Fi (a tester's captures, 2026-12-16).
# Its calibration on the scanner is for 1280x1024 and is kept scaled to 640x512, the size its depth comes in.
INSPIRE2 = Profile(
    id="inspire2", name="INSPIRE 2", vendor="2207",
    usb_modes={}, pc_product="110c",
    node_rule="sysfs", node_names={"depth": "Depth", "color": "RGB"},
    depth_format=("Y16 ", 640, 1024), color_format=("MJPG", 1280, 800),
    size=(640, 512), frame_bytes=640 * 512 * 4, color_size=(1280, 800), header_pixels=40,
    split="split_inspire", source="InspireSource", turn=0,
    commands="inspire_device",
    calibration="scanner", calibration_size=(640, 512), section="scan_inspire2", auto_gain=False,
    firmware_xu=(4, 6))

PROFILES = {p.id: p for p in (MIRACO, RANGE, INSPIRE2)}       # in this order: a MIRACO first where both could answer
DEFAULT = MIRACO                                    # what the app assumes when nothing says otherwise (an old project, no scanner)


def get(model):
    """The profile of a model name, or None for one we do not know."""
    return PROFILES.get(model)


def usb_modes():
    """USB product id -> mode, over every profile (all share one vendor id today)."""
    return {product: mode for p in PROFILES.values() for product, mode in p.usb_modes.items()}


def usb_models():
    """USB product id -> model name."""
    return {product: p.id for p in PROFILES.values() for product in p.usb_modes}


def for_calibration_size(size):
    """The profile whose calibration names this frame size, or None. Only scanners other than the default are told
    this way: any other size (a MIRACO's 800x600, a half-size import, a damaged file) stays with the default."""
    for p in PROFILES.values():
        if p is not DEFAULT and p.calibration_size == tuple(size or ()): return p
    return None


def section(model):
    """The config section a model's controls are saved under. A model without a profile gets "scan_<model>", as before
    there were profiles."""
    if model is None: return DEFAULT.section
    p = PROFILES.get(model)
    return p.section if p else "scan_" + str(model)


def turns():
    """Model name -> quarter turns, for the models whose pictures need turning."""
    return {p.id: p.turn for p in PROFILES.values() if p.turn}


def auto_gain(model):
    """May Auto gain run on this model. Only where it was tried and found right: unknown models, no."""
    p = PROFILES.get(model)
    return bool(p and p.auto_gain)
