# SPDX-License-Identifier: AGPL-3.0-or-later
"""The scanner's white fill light. It is not part of plain v4l2: the scanner takes it through a USB extension control
(UVCIOC_CTRL_QUERY, unit 4, selector 7), found by testing the scanner. Only the fill light register is ever written;
the IR projectors are left alone, and nothing else is sent."""
import os

IOC_XU = 0xC0107521                # UVCIOC_CTRL_QUERY
LED_COMMAND = "echo s 0xb02 %d >/dev/rk_preisp"      # 0xb02 = white fill LED


def led_command(on):
    return LED_COMMAND % (1 if on else 0)


def _send(command, node="/dev/video0"):
    import ctypes, fcntl
    class Query(ctypes.Structure):
        _fields_ = [("unit", ctypes.c_uint8), ("selector", ctypes.c_uint8), ("query", ctypes.c_uint8),
                    ("size", ctypes.c_uint16), ("data", ctypes.POINTER(ctypes.c_uint8))]
    data = (command.encode() + b"\x00" * 60)[:60]; array = (ctypes.c_uint8 * 60)(*data)
    fd = os.open(node, os.O_RDWR)
    try: fcntl.ioctl(fd, IOC_XU, Query(4, 7, 0x01, 60, array))
    finally: os.close(fd)


def set_fill_led(on, node="/dev/video0"):
    _send(led_command(on), node)


# What RevoScan sends when it starts a MIRACO in PC mode (2026-11-25, read off its USB traffic). Without it the depth stream
# runs at 3 fps and drops anything closer than about 30 cm; with it 7 to 11 fps (faster with more of the view lit) and
# depth from 10 cm. The settings last until the scanner restarts, so they go out on every connection. 0x707 is the
# scanner's own depth window in mm (RevoScan's 300 800 cut close parts off): 100 is about as close as it sees, and the
# far end is the app's live depth limit. Small part / Large part then pick their range inside it, in software.
START_SEQUENCE = ("0x903 16", "0x910 7000", "0x911 5000", "0x904 0", "0x702 800 600", "0x481 1", "0x911 5000", "0xa05 3",
                  "0x481 1", "0x707 %d %d", "0x705 10", "0x903 16", "0xa04 0", "0x70a 1 1")
NEAR_MM = 100


def start_commands(far_mm):
    return ["echo s %s >/dev/rk_preisp" % (c % (NEAR_MM, int(far_mm)) if "%" in c else c) for c in START_SEQUENCE]


def send_start(far_mm, node="/dev/video0", pause=0.05):
    """The start sequence, 50 ms apart as RevoScan sends it. RevoScan also resets the scanner first (selector 8); that
    stops depth for about 9 s and made no difference on the PC (7.2 fps without it, 7.3 with), so it is left out."""
    import time
    for c in start_commands(far_mm): _send(c, node); time.sleep(pause)
