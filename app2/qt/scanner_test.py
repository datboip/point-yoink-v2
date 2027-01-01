# SPDX-License-Identifier: AGPL-3.0-or-later
"""Help > Test a scanner: plug in any 3D scanner and see what it offers this PC, with a live preview of each camera
stream, its file transfer folders, and a plain verdict ("supported", "could work", "needs a Windows capture").
Two ways through the same check: Guided (one step at a time) and All at once. Both use one question panel per picture,
and fill the same results and report. Read-only: it never sends a command to the scanner.
Run alone with: python -m app2.qt.scanner_test"""
import os, sys, threading, time
import numpy as np, cv2
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (QApplication, QDialog, QWidget, QStackedWidget, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QPushButton,
                               QPlainTextEdit, QVBoxLayout, QComboBox, QFileDialog, QCheckBox, QTreeWidget, QTreeWidgetItem, QGridLayout,
                               QSizePolicy, QLineEdit, QButtonGroup, QScrollArea, QFrame)
from app2 import scanner_check as sc, usb_record
from app2.qt.theme import T

CAPTURE_STEPS = [
    ("On a Windows PC", "Install Wireshark, and tick USBPcap during its setup (it records USB traffic). Install the scanner's own app (for example RevoScan or JMStudio)."),
    ("Start recording first", "Open Wireshark, pick USBPcap1 (if there are more, start one capture on each), start the capture, and only THEN plug the scanner in."),
    ("Use the scanner normally", "Open the scanner's own app, connect, and scan an object (not a face or a room) for about 30 seconds in each mode it has, for example Near and Far, and the Dark setting if there is one."),
    ("Change a few settings", "Change the exposure or brightness once, and turn the light on and off. Write down roughly when you did what."),
    ("Press the scanner's button", "If the scanner has a button, press it a few times during a scan (once while not scanning too), and note the times."),
    ("Stop and save", "Stop the scan, close the scanner's app, stop the capture, and save it (.pcapng). Name it after the scanner, for example range_fw2.9.43.pcapng."),
    ("Send it privately", "The file holds your scanner's serial number and what the cameras saw. Send it with this report as a private share link, never in a public post."),
]
RECORD_TIP = "Does the scanner's own app run on this computer (for example with Wine)? Then record the commands it sends, so we can learn them. No Windows PC needed."
CALIB_INTRO = ("Optional, but a big help. Every scanner is measured in its factory (how its lenses bend the picture and how far apart "
               "its cameras are). PointYoink needs these numbers to turn pictures into 3D. If you made the Windows capture above, the numbers "
               "may already be in it: the scanner's own app usually reads them right after it is plugged in. These steps are a backup. Any of them helps:")
CALIB_STEPS = [
    ("Zip the app's folder", "After the scanner's own app has connected once, look in its folders for small files named like param, calib, "
     "calibration, or ending in .ini, .json, .yaml or .bin. They are often in Documents, in C:\\ProgramData, or in "
     "C:\\Users\\(your name)\\AppData (type %appdata% in the Explorer address bar). Zip only those files and send them with the report."),
    ("Check the scanner itself", "Some scanners show up as a USB drive or a phone (MTP) when plugged in. If yours does, look for the same kind of small files there."),
    ("Keep one saved scan", "Save one small scan project in the scanner's own app and send it too. Some apps write the camera numbers into the project."),
]
HELP = [   # (section, [(question, answer)]): the "?" button, for when something goes wrong
    ("Depth", [
        ("The depth view says \"nothing came out\", or it is empty",
         "Some scanners stop sending depth after a while. On a MIRACO this happens after it scanned on its own screen, or after another camera view "
         "ran. Pick PC mode again on the scanner's screen, then test again. Other scanners: unplug the cable, wait 5 seconds, plug it in again."),
        ("The colors in the depth view look strange",
         "That is normal. Depth views are not photos: colors show distance. Red is near, blue is far, black is \"nothing seen\"."),
    ]),
    ("The picture", [
        ("It looks frozen",
         "Some views send only about 3 frames a second, so they look still. Wave a hand in front of the scanner. The line under the picture "
         "says \"Live\" while frames come in. If it says \"Waiting for the camera\" for more than 10 seconds, click Back and try again."),
        ("It is black", "Some views are empty on their own. That is fine: the test notes it. If every view is black, check the scanner is on and in "
         "the right mode (PC mode or camera mode), and that no other app uses it."),
        ("It has stripes, odd colors, or 2 or 4 copies", "That is normal here. Some views pack several pictures into one. "
         "PointYoink learns how to unpack it from your answers."),
    ]),
    ("The scanner", [
        ("It disappeared, or the PC says it dropped off USB",
         "This is usually power. Plug it straight into a port on the back of the PC, not a hub, a front port or a long extension cable. "
         "A powered USB hub also works. Then unplug it, wait 5 seconds, and plug it in again."),
        ("It stopped working after a while", "Unplug it, wait 5 seconds, plug it in again and pick its mode again. If that does not help, "
         "turn the scanner off and on (or restart it), then plug it in."),
        ("Known fixes for scanners we have tried",
         "MIRACO: after scanning on its own screen, or after this test, pick PC mode again before you scan with PointYoink. "
         "RANGE: use a port on the back of the PC. Its color camera only sends while its infrared camera runs."),
    ]),
    ("This window", [
        ("It closed by itself, or stopped answering",
         "Open it again: Help, then Test a scanner. Your answers so far come back. If it happens again, tell us what you clicked last, "
         "and which scanner it was."),
        ("Do I have to answer everything?", "No. Skip anything you don't know. Even a short report helps."),
    ]),
]
FORM = [   # (key, question, kind, options): what an owner knows from using the scanner with its own app
    ("model", "Scanner model", "text", "for example Revopoint RANGE 2"),
    ("firmware", "Firmware version, and the name and version of the scanner's own app", "text", "shown in its app's About or device page"),
    ("mode", "When you plugged it in for this test, how was it connected?", "choice", []),     # filled from MODES below
    ("controls", "Lights on the scanner itself", "counts", ["Status lights (LEDs)"]),
    ("button_does", "What the button does in its own app (if it has one)", "text", "for example starts and pauses the scan"),
    ("port", "Which port on this PC is it plugged into?", "choice", ["USB 3 (blue inside, or marked SS for SuperSpeed)", "USB 2 (black)", "USB-C on the PC",
                                                                     "Through a hub or dock (a box or cable with more USB ports)", "Not sure"]),
    ("power", "How is it powered?", "choice", ["Only the USB cable", "Its own battery", "A separate power adapter", "A Y-cable or powered USB hub", "Not sure"]),
    ("connect", "How can it connect? (pick all that fit)", "checks", ["USB cable", "Wi-Fi", "Has its own screen (works standalone)"]),
    ("wifi", "Over Wi-Fi: what does its app show to connect?", "choice", ["An IP address", "A pairing or share code",
                                                                                     "A QR code", "It makes its own Wi-Fi network", "Not sure"]),
    ("win_driver", "On Windows, did you have to install a driver for it?", "choice", ["Yes, a separate driver", "It came with the scanner's app",
                                                                                     "No, it just worked", "Never used it on Windows"]),
    ("light_on", "During this test, did the scanner's light or laser turn on?", "choice", ["Yes, during the pictures", "Only when I pressed something",
                                                                                         "No, it stayed off", "Not sure"]),
    ("cameras", "Cameras it has", "counts", ["IR (depth) cameras", "Color cameras"]),
    ("lights", "Lights it has", "counts", ["IR projectors / lasers", "White fill lights (LEDs)"]),
    ("modes", "Modes or settings in its app", "checks", ["Near / small part", "Far / large part", "Standard accuracy", "High accuracy",
                                                        "Dark object", "Feature tracking", "Marker tracking", "Turntable", "Handheld", "Body / face", "Color capture"]),
    ("expect", "What you would want PointYoink to do with it", "checks", ["Live scanning on this PC", "Import scans made on the scanner",
                                                                          "Turntable scans", "Handheld scans", "Color models"]),
    ("other", "Anything else (other modes, problems on Windows, what works best)", "long", ""),
    ("calib", "Calibration files you found (optional: where, and their names)", "text", "for example C:\\ProgramData\\Revopoint\\param.ini"),
]
MODES = [   # (icon, answer, what it means): the ways a scanner meets the PC (Revopoint: POP/INSPIRE/RANGE/MINI by USB; MIRACO has a screen)
    ("usb", "Plugged straight in by USB", "Scanners without a screen (like POP, INSPIRE, RANGE or MINI). Live pictures over the cable."),
    ("screen", "PC mode, picked on its screen", "Scanners with their own screen (like MIRACO): PC mode sends live pictures to the PC."),
    ("folder", "USB file transfer", "A scanner with a screen sharing its saved scans, the way a phone does. No live pictures."),
    ("wifi", "Wi-Fi", "No cable. This test needs USB: if the scanner has a USB port for data, plug it in with a cable."),
    ("help", "Not sure", "That is fine: the test works it out."),
]
ICONS = {   # simple line icons, 24x24
    "timer": '<circle cx="12" cy="13" r="8"/><path d="M12 9v4l3 2M9 2h6"/>',
    "usb": '<path d="M12 3v14M9 6l3-3 3 3M7 10v3l5 3 5-3v-3M6 9h2v2H6zM16 9h2v2h-2z"/><circle cx="12" cy="19" r="2"/>',
    "screen": '<rect x="3" y="4" width="18" height="12" rx="2"/><path d="M8 20h8M12 16v4"/><circle cx="12" cy="10" r="2.5"/>',
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/><path d="M12 10v6M9 13l3 3 3-3"/>',
    "wifi": '<path d="M2 9a15 15 0 0 1 20 0M5 12.5a10 10 0 0 1 14 0M8.5 16a5 5 0 0 1 7 0"/><circle cx="12" cy="19" r="1"/>',
    "grip": '<rect x="9" y="2" width="6" height="5" rx="1"/><rect x="8" y="7" width="8" height="14" rx="2"/><path d="M11 11h2M11 14h2M11 17h2"/>',
    "bolt": '<path d="M13 2 4 14h7l-1 8 9-12h-7z"/>',
    "hand": '<path d="M8 13V5a1.5 1.5 0 0 1 3 0v6M11 10V4a1.5 1.5 0 0 1 3 0v7M14 10V5.5a1.5 1.5 0 0 1 3 0V14a7 7 0 0 1-7 7 6 6 0 0 1-5-3l-2-4a1.5 1.5 0 0 1 2.5-1.5L8 15"/>',
    "help": '<circle cx="12" cy="12" r="9"/><path d="M9.5 9a2.5 2.5 0 0 1 5 0c0 2-2.5 2-2.5 4"/><circle cx="12" cy="17" r="0.6"/>',
    "scanner": '<rect x="2" y="7" width="20" height="9" rx="2.5"/><circle cx="7" cy="11.5" r="2"/><circle cx="17" cy="11.5" r="2"/><circle cx="12" cy="11.5" r="1"/><path d="M10 16v4h4v-4"/>',
    "camera": '<path d="M4 8h3l2-3h6l2 3h3a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V9a1 1 0 0 1 1-1z"/><circle cx="12" cy="13" r="3.5"/>',
    "button": '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3.5"/>',
    "list": '<path d="M9 6h11M9 12h11M9 18h11"/><circle cx="4.5" cy="6" r="1"/><circle cx="4.5" cy="12" r="1"/><circle cx="4.5" cy="18" r="1"/>',
    "doc": '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9 12h6M9 16h6"/>',
    "shield": '<path d="M12 3 5 6v5c0 4.5 3 8 7 10 4-2 7-5.5 7-10V6z"/><path d="m9 12 2 2 4-4"/>',
}


def icon_pix(name, size=28, color="#c8d0da"):
    from PySide6.QtGui import QPixmap, QPainter
    from PySide6.QtSvg import QSvgRenderer
    from PySide6.QtCore import QByteArray
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="%s" stroke-width="1.6" stroke-linecap="round" '
           'stroke-linejoin="round">%s</svg>' % (color, ICONS[name]))
    pix = QPixmap(size, size); pix.fill(Qt.transparent); p = QPainter(pix); QSvgRenderer(QByteArray(svg.encode())).render(p); p.end()
    return pix


def layout_icon(answer, w=44, h=28):
    """A tiny drawing of a copies answer: one box, two side by side, two stacked, a 2x2 grid, combed lines, or a question mark."""
    from PySide6.QtGui import QPixmap, QPainter, QColor, QPen
    from PySide6.QtCore import QRectF
    pix = QPixmap(w, h); pix.fill(Qt.transparent); p = QPainter(pix); p.setRenderHint(QPainter.Antialiasing)
    fill, line = QColor("#5a8fd8"), QColor("#c8d0da"); p.setPen(QPen(line, 1.2))
    c = COPIES.index(answer) if answer in COPIES else -1
    boxes = {1: [(0, 0, 1, 1)], 2: [(0, 0, .5, 1), (.5, 0, .5, 1)], 3: [(0, 0, 1, .5), (0, .5, 1, .5)],
             4: [(0, 0, .5, .5), (.5, 0, .5, .5), (0, .5, .5, .5), (.5, .5, .5, .5)]}.get(c)
    if boxes:
        for x, y, bw, bh in boxes:
            p.setBrush(fill.darker(160)); p.drawRoundedRect(QRectF(1 + x * (w - 2) + 1, 1 + y * (h - 2) + 1, bw * (w - 2) - 2, bh * (h - 2) - 2), 2, 2)
    elif c == 5:
        p.setPen(Qt.NoPen)
        for k in range(0, h - 2, 3): p.setBrush(fill if (k // 3) % 2 else fill.darker(220)); p.drawRect(QRectF(1, 1 + k, w - 2, 3))
        p.setPen(QPen(line, 1.2)); p.setBrush(Qt.NoBrush); p.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), 2, 2)
    elif c == 6:                                                            # small tiles in the top strip, the rest empty
        p.setBrush(Qt.NoBrush); p.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), 2, 2); p.setBrush(fill.darker(160))
        for k in range(4): p.drawRect(QRectF(2 + k * (w - 4) / 4, 2, (w - 4) / 4 - 1, 7))
    else:
        p.setBrush(Qt.NoBrush); p.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), 2, 2); p.drawText(QRectF(0, 0, w, h), Qt.AlignCenter, "?")
    p.end(); return pix


def unpack(img, info):
    """A smaller picture sent inside a bigger frame fills only its top rows. Read those bytes again at the size of the
    camera's other camera view that holds just that much (info: this type's size, the camera's other sizes)."""
    h, w = img.shape[:2]; flat = img.reshape(h, -1); last = flat[-1]
    filled = h
    while filled > 1 and np.array_equal(flat[filled - 1], last): filled -= 1          # the empty rows at the bottom all match
    scale = w / int(info["size"].split("x")[0])                              # shown pixels per real pixel (raw view, 16-bit)
    have = filled * w; best = None
    for sz in info["sizes"]:
        sw, sh = (int(x) for x in sz.split("x")); dw = int(round(sw * scale)); need = dw * sh
        if need <= h * w and abs(need - have) <= 0.03 * need and (best is None or abs(need - have) < best[0]): best = (abs(need - have), dw, sh)
    if not best: return img[:filled]
    _, dw, sh = best; data = img.reshape((h * w,) + img.shape[2:])[: dw * sh]
    return data.reshape((sh, dw) + img.shape[2:])


def fix_icon(answer, w=44, h=28):
    """A tiny drawing of a look answer: an arrow where 'up' is now, a flat or tall box, a mirrored F."""
    from PySide6.QtGui import QPixmap, QPainter, QColor, QPen, QFont, QTransform
    from PySide6.QtCore import QRectF, QPointF
    pix = QPixmap(w, h); pix.fill(Qt.transparent); p = QPainter(pix); p.setRenderHint(QPainter.Antialiasing)
    line, fill = QColor("#c8d0da"), QColor("#5a8fd8"); p.setPen(QPen(line, 1.6))
    turn = {"Upside down": 180}.get(answer)
    if answer in (NR, NL):                                                  # a curved arrow, the way to turn it
        from PySide6.QtGui import QPainterPath
        if answer == NL: p.setTransform(QTransform(-1, 0, 0, 1, w, 0))
        r = QRectF(w / 2 - 10, h / 2 - 10, 20, 20); path = QPainterPath(); path.arcMoveTo(r, 225); path.arcTo(r, 225, -225)
        p.drawPath(path); e = path.currentPosition(); p.drawLine(e, e + QPointF(-5, -5)); p.drawLine(e, e + QPointF(5, -5))
    elif answer.startswith(("Yes, the shape", "No, it looks")):
        p.drawLine(QPointF(w / 2 - 8, h / 2), QPointF(w / 2 - 2, h / 2 + 6)); p.drawLine(QPointF(w / 2 - 2, h / 2 + 6), QPointF(w / 2 + 9, h / 2 - 7))
    elif answer.startswith("Yes") or turn is not None:
        p.translate(w / 2, h / 2); p.rotate(turn or 0)
        p.drawLine(QPointF(0, 10), QPointF(0, -10)); p.drawLine(QPointF(0, -10), QPointF(-6, -4)); p.drawLine(QPointF(0, -10), QPointF(6, -4))
    elif answer == "Make it wider":
        p.setBrush(fill.darker(160)); p.drawRoundedRect(QRectF(4, 10, w - 8, 9), 2, 2)
    elif answer == "Make it taller":
        p.setBrush(fill.darker(160)); p.drawRoundedRect(QRectF(w / 2 - 6, 1, 12, h - 2), 2, 2)
    elif answer == "Flip it":
        f = QFont(); f.setBold(True); f.setPixelSize(20); p.setFont(f)
        p.drawText(QRectF(0, 0, w / 2, h), Qt.AlignCenter, "F"); p.setTransform(QTransform(-1, 0, 0, 1, w * 1.5, 0)); p.drawText(QRectF(w / 2, 0, w / 2, h), Qt.AlignCenter, "F")
    else:
        p.drawRoundedRect(QRectF(1, 1, w - 2, h - 2), 2, 2); p.drawText(QRectF(0, 0, w, h), Qt.AlignCenter, "?")
    p.end(); return pix


def guess_mode(dev, n_pictures, files):
    """How it is connected, from what the PC sees: MIRACO's PC-mode id, live pictures, or shared files. None: can't tell."""
    if (dev.get("vendor"), dev.get("product")) == ("2207", "0005"): return MODES[1][1]       # MIRACO in PC mode
    if n_pictures: return MODES[0][1]
    if files or "06" in (dev.get("classes") or ""): return MODES[2][1]
    return None


NEXT_STEPS = [("camera", "Pictures", "checked by itself, in about 15 s"), ("button", "Button", "press it once"),
              ("list", "A few questions", "skip what you don't know"), ("doc", "Report", "save it and send it to us")]
TIPS = ["Put the scanner on a table, pointing at something with detail, like a shelf or a box. Not at people.",
        "Close other apps that use the scanner first, like RevoScan or a camera app.",
        "Your scanner's own app is not needed. This test does not change anything on the scanner."]


def first_with_cameras(devs, video_nodes=None):
    """Which listed device to start on: the first one with camera views. A board with no cameras (an ESP32 on the same
    PC) was picked as "your scanner" over a Seal with two, and the Camera views step was skipped (2026-12-10). It stays
    in the list to pick by hand."""
    video_nodes = video_nodes or sc.video_nodes
    for row, d in enumerate(devs):
        if any(video_nodes(i) for i in d.get("ids", [d["id"]])): return row
    return 0


def next_steps():
    """What the test does after this page as one slim strip, the tips folded away, and what happens to the report."""
    box = QWidget(); v = QVBoxLayout(box); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(8)
    q = QLabel("What happens next"); q.setStyleSheet("font-size:15px;font-weight:600"); v.addWidget(q)
    strip = QFrame(); strip.setObjectName("strip"); strip.setStyleSheet("QFrame#strip {background:%(raised)s;border:1px solid %(line)s;border-radius:10px;}" % T)
    row = QHBoxLayout(strip); row.setContentsMargins(14, 10, 14, 10); row.setSpacing(10)
    for n, (icon, title, info) in enumerate(NEXT_STEPS):
        if n: a = QLabel("\u2192"); a.setStyleSheet("font-size:16px;color:%s;background:transparent" % T["ink3"]); row.addWidget(a)
        ic = QLabel(); ic.setPixmap(icon_pix(icon, 26, T["accent"])); ic.setStyleSheet("background:transparent"); row.addWidget(ic)
        t = QLabel("<b>%s</b><br><span style='color:%s;font-size:12px'>%s</span>" % (title, T["ink2"], info)); t.setStyleSheet("font-size:14px;background:transparent")
        t.setWordWrap(True)                  # the small line wraps instead of being cut ("checked by itself, abo", 2.0.8)
        row.addWidget(t, 1)
    v.addWidget(strip); v.addSpacing(4); box.strip = (q, strip)
    tips = QWidget(); tv = QVBoxLayout(tips); tv.setContentsMargins(18, 0, 0, 0); tv.setSpacing(4)
    for tip in TIPS:
        l = QLabel("\u2022  " + tip); l.setWordWrap(True); l.setStyleSheet("font-size:13px;color:%s" % T["ink2"]); tv.addWidget(l)
    more = QPushButton("\u25b8  Good to know before you start (%d tips)" % len(TIPS)); more.setFlat(True); more.setCursor(Qt.PointingHandCursor)
    more.setStyleSheet("QPushButton {color:%(ink)s;font-size:14px;font-weight:600;text-align:left;padding:2px 0;border:none;background:transparent;}" % T)
    more.clicked.connect(lambda: (tips.setVisible(tips.isHidden()), more.setText(("\u25be" if not tips.isHidden() else "\u25b8") + more.text()[1:])))
    tips.hide(); v.addWidget(more, 0, Qt.AlignLeft); v.addWidget(tips)
    v.addStretch(1)
    priv = QHBoxLayout(); priv.setSpacing(8); ic = QLabel(); ic.setPixmap(icon_pix("shield", 20, T["kept"])); priv.addWidget(ic)
    pl = QLabel("Nothing is sent. The report stays on this computer until you choose to send it."); pl.setStyleSheet("font-size:13px;color:%s" % T["ink2"])
    priv.addWidget(pl); priv.addStretch(1); v.addLayout(priv)
    return box


def mode_card(icon, title, info):
    """A checkable card: icon, title, and a line on what it means."""
    b = QPushButton(); b.setCheckable(True); b.setMinimumHeight(72); b.setProperty("answer", title)
    h = QHBoxLayout(b); h.setContentsMargins(14, 8, 14, 8); h.setSpacing(12)
    ic = QLabel(); ic.setPixmap(icon_pix(icon)); ic.setFixedWidth(30); ic.setAlignment(Qt.AlignTop)
    tv = QVBoxLayout(); tv.setSpacing(2); t = QLabel(title); t.setStyleSheet("font-size:14px;font-weight:600;background:transparent")
    d = QLabel(info); d.setWordWrap(True); d.setStyleSheet("font-size:12px;color:%s;background:transparent" % T["ink2"])
    tv.addWidget(t); tv.addWidget(d); tv.addStretch(1); h.addWidget(ic); h.addLayout(tv, 1)
    for w in (ic, t, d): w.setAttribute(Qt.WA_TransparentForMouseEvents); w.setStyleSheet(w.styleSheet() + ";background:transparent")
    b.setStyleSheet(("QPushButton {background:%(raised)s;border:1px solid %(line)s;border-radius:10px;}"
                     "QPushButton:hover {background:%(raised_hi)s;} QPushButton:checked {border:2px solid %(accent)s;background:%(raised_hi)s;}") % T)
    return b


FORM[[f[0] for f in FORM].index("mode")] = ("mode", "When you plugged it in for this test, how was it connected?", "choice", [m[1] for m in MODES])
CONSENT = ("This report holds what this check found (scanner model, USB details with the serial number hidden, test results) and your "
           "answers. It is only used to make PointYoink work with this scanner. It is not sold, only shared with the PointYoink developers, "
           "and not used to train AI. You choose whether to send it, and you can ask us to delete it any time.")
GUIDE_INTRO = "This shows how the scanner's own app starts it, so PointYoink can learn to do the same. It takes about 10 minutes."
WHAT = ["Pick one", "Black and white / grayscale (often infrared)", "Normal color", "Rainbow distance colors (depth)", "Strange colors (for example green and pink)",
        "Static or noise", "Black, nothing", "Not sure"]
RAW_WHAT = ["\u2192 With raw data on, wave your hand: can you see it move?", "Yes, clearly", "A little, but it looks broken or striped",
            "No, just a repeating pattern (stripes, checkerboard)", "No, random noise", "Black, nothing"]
COPIES = ["Pick one", "1 (one picture)", "2 side by side", "2 one above the other", "4 (2 × 2 grid)", "2 pictures mixed line by line (looks striped)",
          "Small pictures packed at the top, the rest is empty", "Another number or layout (say in notes)"]
UNPACK = COPIES[6]
LOOKS = ["Looks fine", "Sideways", "Upside down", "Mirrored", "Stretched or squashed", "Tiny, had to zoom in", "Too dark", "Too bright", "Flickers",
         "Other (say in notes)"]
NR, NL = "Turn right", "Turn left"
LOOK_STEPS = {   # picture tools, one kind at a time: click until it looks right, then Next. Shape first, then the way up, then mirroring
    "shape": ["Make it taller", "Make it wider"],
    "turn": [NL, NR],
    "mirror": ["Flip it"]}
FIX_DO = {"Make it taller": ("fix_tall", 1), "Make it wider": ("fix_wide", 1), NR: ("turn", 90), NL: ("turn", 270), "Flip it": ("mirror", 1)}
def fix_summary(lab):
    """What the picture fixes add up to, in words."""
    out = [{90: "turned right", 180: "turned upside down", 270: "turned left"}.get(lab.get("turn", 0) % 360, "")]
    out = ["made taller" if lab.get("fix_tall") else "", "made wider" if lab.get("fix_wide") else ""] + out + ["mirrored back" if lab.get("mirror") else ""]
    return ", ".join(x for x in out if x) or "as it came"


DISTANCES = ("about 30 cm (1 ft)", "about 60 cm (2 ft)", "about 1 m (3 ft)")


def new_label(): return dict(what="", looks="", turn=0)


def shape(img, lab):
    """What the picture tools do to a picture: one copy (from the copies answer), stretched taller, rotated."""
    if lab.get("unpack"): img = unpack(img, lab["unpack"])
    h, w = img.shape[:2]; c = COPIES.index(lab["copies"]) if lab.get("copies") in COPIES else 0
    if lab.get("one_copy") and c > 1:
        if c == 2: img = img[:, : w // 2]                                   # 2 side by side
        elif c == 3: img = img[: h // 2]                                    # 2 one above the other
        elif c == 4: img = img[: h // 2, : w // 2]                          # 2 x 2
    if lab.get("tall"): img = cv2.resize(img, (img.shape[1], img.shape[0] * 2), interpolation=cv2.INTER_NEAREST)
    if lab.get("fix_tall"): img = cv2.resize(img, (img.shape[1], img.shape[0] * 2), interpolation=cv2.INTER_NEAREST)    # the shape turns with the picture
    if lab.get("fix_wide"): img = cv2.resize(img, (img.shape[1] * 2, img.shape[0]), interpolation=cv2.INTER_NEAREST)
    if lab.get("mirror"): img = img[:, ::-1]
    if lab.get("turn"): img = np.rot90(img, -lab["turn"] // 90)
    return np.ascontiguousarray(img)

ASPECTS = (4 / 3, 16 / 10, 16 / 9, 5 / 4, 1.0, 3 / 4, 10 / 16, 9 / 16)       # what camera chips usually are


def _near(a, b, tol=0.08): return abs(a / b - 1) < tol


def judge(img):
    """What one picture looks like: black, noise, strange colors, gray or color, and how much detail it has."""
    small = cv2.resize(img, (160, max(8, int(160 * img.shape[0] / img.shape[1]))), interpolation=cv2.INTER_AREA).astype(np.float32)
    gray = small.mean(axis=2) if small.ndim == 3 else small
    if gray.mean() < 8 and gray.std() < 4: return "black", 0.0
    grain = float(np.abs(np.diff(gray, axis=1)).mean()) / (gray.std() + 1e-3)     # neighbors unrelated: noise
    if grain > 0.9: return "noise", 0.0
    if small.ndim == 3:
        hsv = cv2.cvtColor(small.astype(np.uint8), cv2.COLOR_BGR2HSV); sat = hsv[..., 1].mean() / 255
        spread = float(np.abs(small - small.mean(axis=2, keepdims=True)).mean())
        vivid = float(np.percentile(small.max(axis=2) - small.min(axis=2), 95))   # a gray room still has a few clearly colored spots
        if spread < 6 and vivid < 12: return "gray", gray.std()
        hue = hsv[..., 0][hsv[..., 1] > 80]
        if sat > 0.35 and hue.size and np.mean(((hue > 40) & (hue < 80)) | (hue > 135)) > 0.7: return "strange", gray.std()   # green and pink
        return "color", gray.std()
    return "gray", gray.std()


def _same(a, b):
    """How alike two halves are, allowing a shift: two lenses side by side see the same scene a little moved (more when it is close)."""
    a = cv2.resize(a, (64, 48)).astype(np.float32); b = cv2.resize(b, (64, 48)).astype(np.float32); best = -1.0
    for dy in range(-12, 13, 2):
        for dx in range(-16, 17, 2):
            x = a[max(dy, 0): 48 + min(dy, 0), max(dx, 0): 64 + min(dx, 0)].ravel(); y = b[max(-dy, 0): 48 + min(-dy, 0), max(-dx, 0): 64 + min(-dx, 0)].ravel()
            x = x - x.mean(); y = y - y.mean(); best = max(best, float((x * y).sum() / (np.sqrt((x * x).sum() * (y * y).sum()) + 1e-6)))
    return best


def guess_copies(img, color=False):
    """Side by side, stacked, 2 x 2 or one: halves that look alike are copies."""
    g = img.mean(axis=2) if img.ndim == 3 else img.astype(np.float32); h, w = g.shape
    def seam(x):                                                            # a sharp line right in the middle: two tiles meet there
        d = np.abs(np.diff(x, axis=0)).mean(axis=1); m = len(x) // 2
        return float(d[m - 1] / (np.median(d[max(0, m - 40): m + 40]) + 1e-3))
    lr = _same(g[:, : w // 2], g[:, w // 2:]); tb = _same(g[: h // 2], g[h // 2:])
    loose = 0.2 if not color else 2                                         # a color camera is one lens: only clear copies count, not an edge in the middle
    lr = lr > 0.6 or (lr > loose and seam(g.T) > 3.5); tb = tb > 0.6 or (tb > loose and seam(g) > 3.5)   # close up, two lenses see it quite differently
    if lr and tb: return COPIES[4]
    if lr: return COPIES[2]
    if tb: return COPIES[3]
    return COPIES[1]


def auto_guess(normal, raw, info):
    """Everything about one camera view that can be told from a normal and a raw frame. Returns the answers to fill in
    (the same keys the questions fill), or None when nothing useful comes out."""
    out = dict(seen="Yes, I see something")
    def packed(img): flat = img.reshape(img.shape[0], -1); return np.array_equal(flat[-1], flat[int(img.shape[0] * 0.6)])
    if info and info.get("sizes") and normal is not None and packed(normal): out["unpack"] = dict(info)
    lab = dict(unpack=out.get("unpack"))
    views = [("normal", shape(normal, lab) if normal is not None else None), ("raw", shape(raw, lab) if raw is not None else None)]
    kinds = {k: judge(v) if v is not None else ("black", 0.0) for k, v in views}
    use = "normal"
    if kinds["normal"][0] in ("black", "noise", "strange") and kinds["raw"][0] in ("gray", "color"): use = "raw"
    kind, detail = kinds[use]
    if kind in ("black", "noise"): return None
    img = dict(views)[use]
    out["what"] = {"gray": WHAT[1], "color": WHAT[2], "strange": WHAT[4]}[kind]
    if use == "raw": out.update(raw=True, raw_decided="Yes, show me", what_raw="Yes, clearly", what_now=out["what"])
    out["copies"] = guess_copies(img, kind == "color"); c = COPIES.index(out["copies"]); out["one_copy"] = 2 <= c <= 4
    h, w = img.shape[:2]; cw, ch = (w // 2 if c in (2, 4) else w), (h // 2 if c in (3, 4) else h); a = cw / ch
    if not any(_near(a, x) for x in ASPECTS):
        if any(_near(a / 2, x) for x in ASPECTS): out["fix_tall"] = True
        elif any(_near(a * 2, x) for x in ASPECTS): out["fix_wide"] = True
    return out



class Preview(threading.Thread):
    """Reads one stream (node, fourcc, size) until stopped; keeps the latest picture and notes."""
    def __init__(self, dev, fourcc, size):
        super().__init__(daemon=True); self.dev, self.fourcc, self.size = dev, fourcc, size; self.motion = 0.0; self._small = None
        self.quit = False; self.as_bytes = False; self.sizes = {}; self.img = None; self.notes = {}; self.fps = 0.0; self.error = None; self.frames = 0

    def run(self):
        w, h = (int(x) for x in self.size.split("x"))
        cap = cv2.VideoCapture(self.dev, cv2.CAP_V4L2)
        if not cap.isOpened(): self.error = "could not open %s (in use by another program?)" % self.dev; return
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*self.fourcc.ljust(4)[:4])); cap.set(cv2.CAP_PROP_FRAME_WIDTH, w)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, h); cap.set(cv2.CAP_PROP_CONVERT_RGB, 0)
        t0 = time.time(); n = 0
        while not self.quit:
            ok, f = cap.read()
            if not ok or f is None:
                if time.time() - t0 > 8 and not self.frames: self.error = "no frames came in 8 s"; break
                time.sleep(0.02); continue
            try:
                self.img, self.notes = sc.frame_view(f, self.fourcc, w, h, self.as_bytes)
                if self.img is not None: self.sizes["raw bytes" if self.as_bytes else "normal"] = "%dx%d" % (self.img.shape[1], self.img.shape[0])
                if self.img is not None:                                    # is the picture alive? (a hand waved in front changes it)
                    small = cv2.resize(cv2.cvtColor(self.img, cv2.COLOR_BGR2GRAY), (64, 48)).astype(np.float32)
                    if self._small is not None: self.motion = 0.8 * self.motion + 0.2 * float(np.abs(small - self._small).mean())
                    self._small = small
            except Exception as e: self.notes = dict(kind="could not show it: %s" % e)
            self.frames += 1; n += 1; now = time.time()
            if now - t0 >= 1.0: self.fps = n / (now - t0); n = 0; t0 = now
        cap.release()


class ZoomView(QLabel):
    """Shows a picture fitted to the label; the wheel zooms in around the cursor (pixels stay sharp), double-click shows it whole."""
    opened = None                                                           # double-click on the whole picture: a big window
    zoomed = None                                                           # called with the new zoom
    clicked = None                                                          # a click: pick this picture (All at once)

    def __init__(self, text):
        super().__init__(text); self.zoom = 1.0; self.center = (0.5, 0.5); self.img = None; self.setMouseTracking(True)
        self.setToolTip("Scroll to zoom in. Double-click: back to the whole picture, or a big window")

    def show_img(self, img):
        self.img = img; h, w = img.shape[:2]; z = self.zoom
        if z > 1.0:
            cw, ch = max(8, int(w / z)), max(8, int(h / z)); cx, cy = int(self.center[0] * w), int(self.center[1] * h)
            x0 = min(max(0, cx - cw // 2), w - cw); y0 = min(max(0, cy - ch // 2), h - ch); img = img[y0:y0 + ch, x0:x0 + cw]
        img = np.ascontiguousarray(img[:, :, ::-1]); q = QImage(img.data, img.shape[1], img.shape[0], 3 * img.shape[1], QImage.Format_RGB888).copy()
        mode = Qt.FastTransformation if z > 1.0 or img.shape[1] * 2 < self.width() else Qt.SmoothTransformation     # small or zoomed: sharp pixels
        self.setPixmap(QPixmap.fromImage(q).scaled(self.size(), Qt.KeepAspectRatio, mode))

    def wheelEvent(self, e):
        if self.img is None: return
        pm = self.pixmap()
        if pm is not None and not pm.isNull():                              # zoom toward the point under the cursor
            ox = (self.width() - pm.width()) / 2; oy = (self.height() - pm.height()) / 2
            fx = min(1, max(0, (e.position().x() - ox) / max(1, pm.width()))); fy = min(1, max(0, (e.position().y() - oy) / max(1, pm.height())))
            if self.zoom > 1.0:
                cw = 1 / self.zoom; x0 = min(max(0, self.center[0] - cw / 2), 1 - cw); y0 = min(max(0, self.center[1] - cw / 2), 1 - cw)
                fx, fy = x0 + fx * cw, y0 + fy * cw
            self.center = (fx, fy)
        self.set_zoom(self.zoom * (1.25 if e.angleDelta().y() > 0 else 0.8))

    def set_zoom(self, z):
        self.zoom = min(8.0, max(1.0, z))
        if self.zoom == 1.0: self.center = (0.5, 0.5)
        if self.img is not None: self.show_img(self.img)
        if self.zoomed: self.zoomed(self.zoom)

    def mousePressEvent(self, e):
        if self.clicked: self.clicked()
        super().mousePressEvent(e)

    def mouseDoubleClickEvent(self, e):
        if self.zoom <= 1.0 and self.opened: self.opened(); return
        self.set_zoom(1.0)


def zoom_bar(view, on_zoom=None):
    """− Zoom 1.0x + Fit, under a picture: the zoom is visible, not a hidden mouse trick."""
    bar = QWidget(); h = QHBoxLayout(bar); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(4)
    minus, plus, fit = QPushButton("\u2212"), QPushButton("+"), QPushButton("Fit"); label = QLabel("Zoom 1\u00d7"); label.setMinimumWidth(70); label.setAlignment(Qt.AlignCenter)
    for b in (minus, plus): b.setFixedWidth(34)
    for b in (minus, plus, fit): b.setStyleSheet("padding:3px 8px")
    minus.clicked.connect(lambda: view.set_zoom(view.zoom / 1.5)); plus.clicked.connect(lambda: view.set_zoom(view.zoom * 1.5)); fit.clicked.connect(lambda: view.set_zoom(1.0))
    def changed(z):
        label.setText("Zoom %.1f\u00d7" % z if z > 1.0 else "Zoom 1\u00d7")
        if on_zoom: on_zoom(z)
    view.zoomed = changed
    for w in (minus, label, plus, fit): w.setToolTip("You can also scroll on the picture to zoom"); h.addWidget(w)
    return bar


class Questions(QWidget):
    """The questions about one picture, used by Guided and by All at once. bind(key) shows that picture's answers;
    every change is kept in dlg.labels[key] straight away. on_raw(key, on) is called when the raw bytes view changes."""
    ODD_WHAT = ("Strange colors", "Static or noise")

    def __init__(self, dlg, on_raw=None):
        super().__init__(); self.dlg = dlg; self.on_raw = on_raw; self.key = None; self._loading = False
        head = lambda t: (lambda l: (l.setStyleSheet("font-weight:600"), l)[1])(QLabel(t))
        # raw bytes: always there, lights up when the answers say the picture looks odd
        self.raw = QCheckBox("Show raw camera data"); self.raw_tip = QLabel(); self.raw_tip.setWordWrap(True)
        self.what_raw = QComboBox(); self.what_raw.addItems(RAW_WHAT)
        self.raw_box = QWidget(); self.raw_box.setObjectName("RawBox"); rb = QVBoxLayout(self.raw_box); rb.setContentsMargins(10, 6, 10, 6)
        self.what_raw.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon); self.what_raw.setMinimumContentsLength(12)
        raw_title = QLabel("Raw camera data"); raw_title.setStyleSheet("font-weight:600")
        rb.addWidget(raw_title); rb.addWidget(self.raw_tip); rb.addWidget(self.raw); rb.addWidget(self.what_raw); rb.setSpacing(3)
        self.raw_box.setFixedHeight(128); self.raw_box.setFixedWidth(440)        # same size whatever is shown: nothing moves or widens
        # 1. kind, with rotate
        self.what = QComboBox(); self.what.addItems(WHAT); self.what.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon); self.what.setMinimumContentsLength(12); self.rotate = QPushButton("⟳ Rotate"); self.rotate.setToolTip("Rotate the picture 90 degrees (noted in the report)")
        # 2. copies, with the picture tools that use the answer
        self.copies = QComboBox(); self.copies.addItems(COPIES); self.copies.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon); self.copies.setMinimumContentsLength(12)
        self.one = QPushButton("Show one copy, big"); self.one.setCheckable(True); self.one.setToolTip("After you answer how many copies there are, this shows just one of them, bigger")
        self.tall = QPushButton("Stretch taller ×2"); self.tall.setCheckable(True); self.tall.setToolTip("For squashed pictures (some scanners send every other line)")
        tool_qss = "QPushButton {padding:4px 10px;} QPushButton:checked {background:%(accent)s;color:%(on_color)s;}" % T
        for b in (self.one, self.tall, self.rotate): b.setStyleSheet(tool_qss)
        # 3. anything else off
        self.chips = []; chip_w = QWidget(); cg = QGridLayout(chip_w); cg.setContentsMargins(0, 0, 0, 0); cg.setSpacing(6)
        chip_qss = ("QPushButton {padding:5px 10px;border-radius:14px;background:%(raised)s;border:1px solid %(line)s;}"
                    "QPushButton:checked {background:%(accent)s;color:%(on_color)s;border-color:%(accent)s;}") % T
        for i, o in enumerate(LOOKS):
            b = QPushButton(o); b.setCheckable(True); b.setStyleSheet(chip_qss); cg.addWidget(b, i // 2, i % 2); self.chips.append(b)
        # hand test and notes
        self.hand = QWidget(); self.hand.setObjectName("HandTest")
        self.hand.setStyleSheet("QWidget#HandTest {background:%s;border:1px solid %s;border-radius:10px;}" % (T["raised"], T["line"]))
        hv = QVBoxLayout(self.hand); hv.setContentsMargins(10, 6, 10, 6); hv.setSpacing(4)
        self.hand_q = QLabel(); self.hand_q.setWordWrap(True); self.hand_q.setStyleSheet("font-size:13px")
        hb = QHBoxLayout(); self.hand_bs = []
        for ans in ("Clear", "Faint or blurry", "Not at all"):
            b = QPushButton(ans); b.setFixedHeight(28); b.setStyleSheet("padding:2px 8px"); b.clicked.connect(lambda _=False, a=ans: self._hand(a)); hb.addWidget(b); self.hand_bs.append(b)
        self.hand_redo = QPushButton("Redo"); self.hand_redo.setFixedHeight(28); self.hand_redo.clicked.connect(lambda: self._hand(None)); hb.addWidget(self.hand_redo)
        hv.addWidget(self.hand_q); hv.addLayout(hb)
        self.pattern = QComboBox(); self.pattern.addItems(["Pick one", "Yes, dots", "Yes, lines or stripes", "No pattern", "Not sure"])
        self.cover = QComboBox(); self.cover.addItems(["Pick one", "This picture went dark", "Part of it went dark", "Nothing changed", "Not sure"])
        for c in (self.pattern, self.cover):
            c.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon); c.setMinimumContentsLength(12); c.currentIndexChanged.connect(self._changed)
        self.notes = QPlainTextEdit(); self.notes.setPlaceholderText("Notes: anything else you notice"); self.notes.setFixedHeight(60)
        # layout
        q1 = QHBoxLayout(); q1.addWidget(self.what, 1)
        tools = QHBoxLayout(); tools.setSpacing(6); tools.addWidget(self.one); tools.addWidget(self.tall); tools.addWidget(self.rotate); tools.addStretch(1)
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 8, 0); v.setSpacing(6)
        v.addWidget(head("1. What kind of picture is it?")); v.addLayout(q1)
        self.rest = QWidget(); rv = QVBoxLayout(self.rest); rv.setContentsMargins(0, 0, 0, 0); rv.setSpacing(6)
        rv.addWidget(head("2. How many copies of the picture?")); rv.addWidget(self.copies); rv.addLayout(tools)
        rv.addWidget(head("3. Anything else off? (click all that fit)")); rv.addWidget(chip_w); rv.addWidget(self.hand)
        pat = head("4. Do you see dots or lines on things (the scanner's projected pattern)?"); pat.setWordWrap(True); rv.addWidget(pat); rv.addWidget(self.pattern)
        cov = head("5. Cover ONE lens (glass window) on the front of the scanner with your finger. What happens to this picture?"); cov.setWordWrap(True)
        rv.addWidget(cov); rv.addWidget(self.cover)
        self.blank = QLabel("Nothing to see here, that's fine: some camera views are empty. Try <b>Show raw camera data</b> above, "
                            "or move on to the next camera view."); self.blank.setWordWrap(True)
        self.blank.setStyleSheet("background:%s;border:1px solid %s;border-radius:8px;padding:10px;color:%s" % (T["raised"], T["line"], T["ink2"]))
        v.addWidget(self.rest); v.addWidget(self.blank); v.addWidget(self.notes); v.addStretch(1)
        # every change is kept straight away
        self.what.currentIndexChanged.connect(self._changed); self.copies.currentIndexChanged.connect(self._changed); self.what_raw.currentIndexChanged.connect(self._changed)
        for b in self.chips + [self.one, self.tall]: b.toggled.connect(self._changed)
        self.notes.textChanged.connect(self._changed); self.raw.toggled.connect(self._raw_changed); self.rotate.clicked.connect(self._rotate)
        self.setEnabled(False); self._refresh()

    def lab(self):
        return self.dlg.labels.setdefault(self.key, new_label()) if self.key else new_label()

    fmt = ""

    def bind(self, key, fmt=""):
        """Show the answers of one picture (None: nothing picked, the panel greys out). fmt: its format (MJPG, Y16, ...)."""
        self.key = key; self.fmt = fmt; self.setEnabled(bool(key)); lab = self.lab(); self._loading = True
        self.what.setCurrentText(lab.get("what") or WHAT[0]); self.copies.setCurrentText(lab.get("copies") or COPIES[0])
        self.what_raw.setCurrentText(lab.get("what_raw") or self.what_raw.itemText(0))
        had = (lab.get("looks") or "").split(", ")
        for b in self.chips: b.setChecked(b.text() in had)
        self.raw.setChecked(bool(lab.get("raw"))); self.one.setChecked(bool(lab.get("one_copy"))); self.tall.setChecked(bool(lab.get("tall")))
        self.pattern.setCurrentText(lab.get("pattern") or "Pick one"); self.cover.setCurrentText(lab.get("cover") or "Pick one")
        self.notes.setPlainText(lab.get("notes", "")); self._loading = False; self._refresh()

    def _changed(self, *_):
        if self._loading or not self.key: self._refresh(); return
        self.lab().update(what="" if self.what.currentIndex() == 0 else self.what.currentText(), copies="" if self.copies.currentIndex() == 0 else self.copies.currentText(),
                          what_raw="" if self.what_raw.currentIndex() == 0 else self.what_raw.currentText(),
                          pattern="" if self.pattern.currentIndex() == 0 else self.pattern.currentText(), cover="" if self.cover.currentIndex() == 0 else self.cover.currentText(),
                          looks=", ".join(b.text() for b in self.chips if b.isChecked()), one_copy=self.one.isChecked(), tall=self.tall.isChecked(),
                          notes=self.notes.toPlainText().strip())
        self._refresh()

    def _raw_changed(self, on):
        if not self._loading and self.key:
            self.lab()["raw"] = on
            if self.on_raw: self.on_raw(self.key, on)
        self._refresh()

    def _rotate(self):
        if self.key: lab = self.lab(); lab["turn"] = (lab.get("turn", 0) + 90) % 360

    def _refresh(self):
        odd = self.what.currentText().startswith(self.ODD_WHAT) or self.copies.currentIndex() > 1          # odd colors, noise, or more than one copy
        self.one.setEnabled(2 <= self.copies.currentIndex() <= 4)
        empty = self.what.currentText() == "Black, nothing"                  # nothing to look at: the other questions don't apply
        self.rest.setVisible(not empty); self.blank.setVisible(empty)
        first = self.what.currentIndex() > 0 or self.raw.isChecked()          # question 1 is about the normal picture: answer it before switching
        packed = self.fmt in sc.COMPRESSED; on = self.raw.isChecked()
        self.raw.setEnabled(first); self.what_raw.setVisible(on)
        status = ("Answer question 1 first." if not first else "On." if on else "This camera view is compressed, so raw data usually looks like noise. Try it only if the picture is black." if packed
                  else "Your answers suggest it: try it." if odd else "Try it if the picture looks odd.")
        self.raw_tip.setText(status)
        lit = first and not on and odd and not packed                       # amber only when the answers point at it
        self.raw_box.setStyleSheet("QWidget#RawBox {background:%s;border:1px solid %s;border-radius:8px;} QLabel {color:%s;}" % (
            ("#3a2f17", "#6a5528", "#f2d28a") if lit else (T["raised"], T["accent"], T["ink"]) if on else (T["panel"], T["line"], T["ink2"] if first else T["ink3"])))
        need = on and self.what_raw.currentIndex() == 0                     # the follow-up stands out until it is answered
        self.what_raw.setStyleSheet(("QComboBox {border:2px solid %(accent)s;background:%(raised_hi)s;font-weight:600;}" % T) if need else "")
        self._hand_show()

    def _hand(self, ans):
        """One answer of the hand test (None = start over)."""
        if not self.key: return
        lab = self.lab(); dist = dict(lab.get("dist") or {})
        if ans is None: dist = {}
        else:
            nxt = next((d for d in DISTANCES if d not in dist), None)
            if nxt: dist[nxt] = ans
        lab["dist"] = dist; self._hand_show()

    def _hand_show(self):
        dist = (self.dlg.labels.get(self.key) or {}).get("dist") or {} if self.key else {}
        nxt = next((d for d in DISTANCES if d not in dist), None)
        short = lambda d: d.split(" (")[0].replace("about ", "")
        mark = {"Clear": "✔", "Faint or blurry": "faint", "Not at all": "✗"}
        done = "  ·  ".join("%s %s" % (short(d), mark.get(a, a)) for d, a in dist.items())
        if nxt:
            self.hand_q.setText("<b>Hand test %d of 3:</b> hold your hand <b>%s</b> from the scanner. Can you see it in the picture?%s" % (
                DISTANCES.index(nxt) + 1, nxt, ("<br><span style='color:%s'>%s</span>" % (T["ink2"], done)) if done else ""))
        else: self.hand_q.setText("<b>Hand test done:</b> %s" % done)
        for b in self.hand_bs: b.setVisible(bool(nxt))
        self.hand_redo.setVisible(bool(dist))


def scroll(w, width):
    """A narrow column that scrolls when the window is short."""
    s = QScrollArea(); s.setWidgetResizable(True); s.setWidget(w); s.setFixedWidth(width); s.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    w.setFixedWidth(width - 18)                                             # never wider than the column (room for the scroll bar)
    s.setStyleSheet("QScrollArea {border:0;background:transparent;} QScrollArea > QWidget > QWidget {background:transparent;}")
    return s


def live_text(lab):
    return ("✔ The picture is live: it changed when something moved.", T["kept"]) if lab.get("live") else ("Not moving yet: wave your hand in front of the scanner.", T["warn"])


class Flow(QWidget):
    """Guided picture questions, one at a time: big answers, it moves on by itself, Back goes back. Answers land in
    dlg.labels[key] like the All at once panel. host: the Guided page (its preview, picture tools and next picture)."""
    BTN = ("QPushButton {text-align:left;padding:10px 14px;font-size:14px;background:%(raised)s;border:1px solid %(line)s;border-radius:8px;}"
           "QPushButton:hover {background:%(raised_hi)s;} QPushButton:checked {border:2px solid %(accent)s;background:%(raised_hi)s;}") % T

    def __init__(self, dlg, host):
        super().__init__(); self.dlg = dlg; self.host = host; self.key = None; self.fmt = ""; self.i = 0; self.auto_live = False; self.btns = {}; self.step = ""; self.t_step = 0.0
        self.count = QLabel(); self.count.setProperty("role", "hint")
        self.q = QLabel(); self.q.setWordWrap(True); self.q.setStyleSheet("font-size:18px;font-weight:600")
        self.help = QLabel(); self.help.setWordWrap(True); self.help.setStyleSheet("font-size:13px;color:%s" % T["ink2"])
        self.opts = QWidget(); self.og = QVBoxLayout(self.opts); self.og.setContentsMargins(0, 0, 0, 0); self.og.setSpacing(6)
        self.notes = QPlainTextEdit(); self.notes.setPlaceholderText("Anything you noticed (optional)"); self.notes.setFixedHeight(110)
        self.notes.textChanged.connect(lambda: self.key and self.lab().update(notes=self.notes.toPlainText().strip()))
        self.done_b = QPushButton(); self.done_b.setMinimumHeight(40); self.done_b.clicked.connect(self._done_clicked)
        self.done_b.setStyleSheet("QPushButton {background:%(accent)s;color:%(on_color)s;font-weight:600;border:0;border-radius:8px;}" % T)
        self.back_b = QPushButton("\u2190 Back"); self.back_b.clicked.connect(self.back); self.skip_b = QPushButton("Skip"); self.skip_b.clicked.connect(lambda: self.advance())
        for b in (self.back_b, self.skip_b): b.setStyleSheet("padding:4px 12px")
        nav = QHBoxLayout(); nav.addWidget(self.back_b); nav.addStretch(1); nav.addWidget(self.skip_b)
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(10)
        v.addWidget(self.count); v.addWidget(self.q); v.addWidget(self.help); v.addWidget(self.opts); v.addWidget(self.notes); v.addWidget(self.done_b); v.addStretch(1); v.addLayout(nav)

    def lab(self): return self.dlg.labels.setdefault(self.key, new_label())

    def empty(self):
        """Nothing to see, even as raw data: the remaining questions don't apply."""
        lab = self.lab(); dark = not lab.get("seen", "").startswith("Yes") and bool(lab.get("seen")) or lab.get("what") == "Black, nothing"
        return dark and (not lab.get("raw") or lab.get("what_raw") in ("", "Black, nothing", "No, random noise"))

    def steps(self):
        lab = self.lab(); seen = lab.get("seen", ""); out = ["seen"]
        if seen.startswith("Yes"): out += ["moved", "copies", "what"]          # copies early: then the rest is about one picture
        odd = (seen and not seen.startswith("Yes")) or lab.get("what", "").startswith(("Black, nothing", "Strange colors", "Static"))
        if odd: out.append("raw_offer")
        if lab.get("raw"): out.append("what_raw")
        if lab.get("raw") and lab.get("what_raw", "").startswith(("Yes", "A little")):     # raw can change the layout and the kind
            first = lab.get("copies_first", "")
            if first in COPIES and 2 <= COPIES.index(first) <= 4: out.append("copies_same")    # still cut to one copy: is that still right?
            if not out[-1] == "copies_same" or lab.get("copies_same", "").startswith("No"): out.append("copies_raw")
            out.append("what_now")
        if seen and not self.empty():
            if "copies" not in out and "copies_raw" not in out: out.append("copies")
            out += ["turn", "shape", "mirror"]          # turned upright first: the shape is easier to judge then
            if not self.camera_done():
                out += ["pattern"] + ["hand:%d" % k for k in range(len(DISTANCES))]
        return out + (["notes"] if seen else [])

    def bind(self, key, fmt=""):
        self.key, self.fmt = key, fmt; self.auto_live = False; lab = self.lab(); st = self.steps()
        self.i = next((k for k, s in enumerate(st) if not self._answered(s, lab)), len(st) - 1)     # carry on where it was left
        self.notes.setPlainText(lab.get("notes", "")); self.show_step()

    def camera_done(self):
        """Pattern and hand test are about the camera, not the camera view: asked on its first camera view only."""
        dev = (self.key or "").split(" ")[0]
        return any(k != self.key and k.split(" ")[0] == dev and v.get("pattern") for k, v in self.dlg.labels.items())

    def _answered(self, step, lab):
        if step.startswith("hand:"): return DISTANCES[int(step[5:])] in (lab.get("dist") or {})
        return bool(lab.get({"raw_offer": "raw_decided", "shape": "shape_done", "turn": "turn_done", "mirror": "mirror_done"}.get(step, step)))

    QUESTIONS = {
        "seen": ("Is there a picture in the box on the left?", "Give it a few seconds to start.", ["Yes, I see something", "It's all black", "Just noise or static"]),
        "moved": ("Wave your hand in front of the scanner. Can you see your hand in the picture?", "The line under the picture turns green when something moves.",
                  ["Yes, I see my hand move", "Something moves, but I can't see my hand", "No, nothing changes"]),
        "what": ("What kind of picture is it?", "Use the zoom under the picture if it is small.", WHAT[1:]),
        "raw_offer": ("Try the raw camera data?", "If the picture looks strange, black or noisy, a real picture may be hidden in it. Raw data shows it a different way, often in black and white.",
                      ["Yes, show me", "No, skip it"]),
        "what_raw": ("With raw camera data on, wave your hand in front of the scanner. Can you see your hand move?", "Raw data often looks different: black and white instead of color, squashed, or in copies. That is fine, it gets fixed later.", RAW_WHAT[1:]),
        "copies_same": ("With raw camera data on, is it still one clear picture?", "It still shows one copy, like before.",
                        ["Yes, one clear picture", "No, it looks cut off or mixed up"]),
        "copies_raw": ("With raw camera data on, how many copies of the picture do you see now?", "Raw data often shows more copies than before.", COPIES[1:]),
        "what_now": ("With raw camera data on, what kind of picture is it now?", "It often turns from odd colors into black and white.", WHAT[1:]),
        "copies": ("How many copies of the picture do you see?", "Some scanners put 2 or 4 camera pictures into one picture.", COPIES[1:]),
        "shape": ("Fix the shape", "Look at something round. Click until it looks round, not oval. "
                  "If it already looks right, just click Next.", LOOK_STEPS["shape"]),
        "turn": ("Turn it until the top is at the top", "Click as often as you need. If it is already the right way up, just click Next.", LOOK_STEPS["turn"]),
        "mirror": ("Flip it if it is mirrored", "Text or a logo would read backwards. If it already looks right, just click Next.", LOOK_STEPS["mirror"]),
        "pattern": ("Do you see dots or lines on things?", "Many scanners project a pattern you can see in their infrared pictures.", ["Yes, dots", "Yes, lines or stripes", "No pattern", "Not sure"]),
        "notes": ("Anything else about this picture?", "Optional. Then go on to the next camera view.", []),
    }

    def show_step(self):
        st = self.steps(); self.i = max(0, min(self.i, len(st) - 1)); step = st[self.i]; lab = self.lab()
        while self.og.count():
            w = self.og.takeAt(0).widget()
            if w is not None: w.hide(); w.setParent(None); w.deleteLater()           # gone at once, no ghost buttons
        self.count.setText("Question %d of %d" % (self.i + 1, len(st)) if lab.get("seen") else "Question 1")
        self.back_b.setEnabled(True)   # the total is known after the first answer; self.back_b.setEnabled(self.i > 0)
        tools = step in LOOK_STEPS
        self.notes.setVisible(step == "notes"); self.done_b.setVisible(step == "notes" or tools); self.skip_b.setVisible(step != "notes" and not tools)
        if step.startswith("hand:"):
            k = int(step[5:]); d = DISTANCES[k]
            self.q.setText("Hand test %d of 3: hold your hand %s from the scanner." % (k + 1, d)); self.help.setText("Can you see it in the picture?")
            opts, cur = ["Clear", "Faint or blurry", "Not at all"], (lab.get("dist") or {}).get(d)
        else:
            q, h, opts = self.QUESTIONS[step]; self.q.setText(q); self.help.setText(h); cur = None if step in LOOK_STEPS else lab.get(step)   # fixes stack: nothing stays lit
        if step == "notes" and self.camera_done(): self.help.setText("Optional. (The camera questions were answered on an earlier camera view of this camera.)")
        self.help.setVisible(bool(self.help.text()))
        self.step, self.t_step, self.btns = step, time.time(), {}
        if step == "notes":
            more = self.host.has_next_picture(); self.done_b.setText("Next camera view \u2192" if more else "Finish the pictures \u2192")
        elif tools:                                                          # a row of big tool buttons, then "Looks right: Next"
            from PySide6.QtGui import QIcon
            from PySide6.QtCore import QSize
            row = QWidget(); h = QHBoxLayout(row); h.setContentsMargins(0, 4, 0, 4); h.setSpacing(8)
            for o in opts:
                b = QPushButton(o); b.setIcon(QIcon(fix_icon(o))); b.setIconSize(QSize(44, 28)); b.setMinimumHeight(52)
                b.setStyleSheet(self.BTN.replace("text-align:left;", "")); b.clicked.connect(lambda _c=False, o=o, step=step: self.answer(step, o))
                if FIX_DO[o][0] in ("fix_tall", "fix_wide") and lab.get(FIX_DO[o][0]): b.setEnabled(False)   # already done once
                h.addWidget(b, 1); self.btns[o] = b
            self.og.addWidget(row)
            now = QLabel("So far: %s." % fix_summary(lab) if lab.get("fixes") else ""); now.setStyleSheet("font-size:13px;color:%s" % T["ink2"])
            undo = QPushButton("\u21b6 Undo"); undo.setStyleSheet("padding:4px 12px"); undo.clicked.connect(self.undo_fix); undo.setEnabled(bool(lab.get("fixes")))
            r2 = QWidget(); h2 = QHBoxLayout(r2); h2.setContentsMargins(0, 0, 0, 0); h2.addWidget(now, 1); h2.addWidget(undo); self.og.addWidget(r2)
            self.done_b.setText("Looks right: Next \u2192")
        else:
            for o in opts:
                b = QPushButton(o); b.setCheckable(True); b.setChecked(o == cur); b.setMinimumHeight(40); b.setStyleSheet(self.BTN)
                if step in ("copies", "copies_raw"):
                    from PySide6.QtGui import QIcon
                    from PySide6.QtCore import QSize
                    b.setIcon(QIcon(layout_icon(o))); b.setIconSize(QSize(44, 28)); b.setMinimumHeight(46); b.setMaximumHeight(46)
                b.clicked.connect(lambda _c=False, o=o, step=step: self.answer(step, o)); self.og.addWidget(b); self.btns[o] = b
            if step == "moved" and not cur and not lab.get("live"):          # locked until the picture sees movement (No: after a few seconds)
                for b in self.btns.values(): b.setEnabled(False)
                self.help.setText("Waiting for movement...")

    def answer(self, step, value):
        lab = self.lab()
        if step.startswith("hand:"): d = dict(lab.get("dist") or {}); d[DISTANCES[int(step[5:])]] = value; lab["dist"] = d
        elif step in LOOK_STEPS and value in FIX_DO:                           # fix it, stay, and ask again
            k, v = FIX_DO[value]; lab.setdefault("fixes", []).append({x: lab.get(x) for x in ("turn", "fix_tall", "fix_wide", "mirror")})
            if k == "turn": lab["turn"] = (lab.get("turn", 0) + v) % 360
            elif k == "mirror": lab["mirror"] = not lab.get("mirror")
            else:                                                            # taller and wider cancel out; never both, never twice
                if lab.get("turn", 0) % 180 == 90: k = "fix_wide" if k == "fix_tall" else "fix_tall"     # on its side: taller on screen is wider underneath
                other = "fix_wide" if k == "fix_tall" else "fix_tall"
                if lab.get(other): lab[other] = False
                else: lab[k] = True
            lab["looks"] = fix_summary(lab); self.host.sync_tools(); self.show_step(); return
        elif step in LOOK_STEPS:                                              # this part looks right: on to the next
            lab[step + "_done"] = True; lab["looks_other"] = lab.get("looks_other", "")
            lab["looks"] = ", ".join(x for x in ((fix_summary(lab) if lab.get("fixes") else ""), lab["looks_other"]) if x) or "Looks fine"
        elif step == "raw_offer":
            lab["raw_decided"] = value; on = value.startswith("Yes"); lab["raw"] = on; self.host.set_raw(on)

        else:
            if step == "seen" and not value.startswith("Yes"):               # nothing to see: earlier picture answers no longer apply
                for k in ("moved", "what", "live", "copies", "copies_first", "one_copy", "tall", "turn", "fix_tall", "fix_wide", "mirror", "fixes",
                          "looks", "looks_other", "shape_done", "turn_done", "mirror_done", "dist", "pattern"): lab.pop(k, None)
                self.host.sync_tools()
            lab[step] = value
            if step == "moved" and not value.startswith("No"): lab["live"] = True
            if step == "copies_same" and value.startswith("No"): lab["one_copy"] = False; self.host.sync_tools()   # show it all, count again
            if step == "copies": lab["copies_first"] = value
            if step in ("copies", "copies_raw") and value == UNPACK:         # unpack it, then count again on the real picture
                p = getattr(self.host, "p", None)
                if p is not None:
                    sizes = [d[2] for _, _, d in getattr(self.host, "items", []) if d[0] == p.dev and d[1] == p.fourcc and d[2] != p.size]
                    lab["unpack"] = dict(size=p.size, sizes=sizes)
                lab.pop(step, None); self.host.sync_tools(); self.show_step(); return
            if step in ("copies", "copies_raw"):                             # the picture tools follow the answer
                lab["copies"] = value; c = COPIES.index(value) if value in COPIES else 0
                lab["one_copy"] = 2 <= c <= 4; lab["tall"] = value.startswith("2 pictures mixed")
                for k in ("turn", "fix_tall", "fix_wide", "mirror", "fixes", "looks", "looks_other", "shape_done", "turn_done", "mirror_done"): lab.pop(k, None)     # a new picture: check its look again
                self.host.sync_tools()
        if lab.get("raw") and "raw_offer" not in self.steps():              # a changed answer means raw data is no longer asked for
            for k in ("raw", "raw_decided", "what_raw", "what_now", "copies_raw", "copies_same"): lab.pop(k, None)
            if lab.get("copies_first"): lab["copies"] = lab["copies_first"]
            c = COPIES.index(lab.get("copies")) if lab.get("copies") in COPIES else 0; lab["one_copy"] = 2 <= c <= 4
            self.host.set_raw(False); self.host.sync_tools()
        self.advance()

    def undo_fix(self):
        lab = self.lab()
        if not lab.get("fixes"): return
        for k, v in lab["fixes"].pop().items():
            if v is None: lab.pop(k, None)
            else: lab[k] = v
        lab["looks"] = fix_summary(lab); self.host.sync_tools(); self.show_step()

    def advance(self):
        st = self.steps()
        if self.i + 1 < len(st): self.i += 1; self.show_step()
        else: self.host.next_picture()

    def back(self):
        if self.i > 0: self.i -= 1; self.show_step()
        else: self.host.go(self.host.i - 1)                                  # the first question: the page before

    def _done_clicked(self):
        step = self.steps()[self.i]
        if step == "notes": self.host.next_picture()
        elif step in LOOK_STEPS: self.answer(step, "Looks right")
        else: self.advance()

    def tick(self, p):
        """The hand wave checks itself: the answers unlock once the picture moves. The person still confirms with a click."""
        if not self.key or not self.btns or p is None or p._small is None: return
        step, age = self.step, time.time() - self.t_step
        if step == "moved" and not self.lab().get("moved"):
            moved = self.lab().get("live") or (age > 0.5 and p.motion > 1.5)       # it may have moved before this question
            for o, b in self.btns.items():
                if o.startswith("No"): b.setEnabled(age > 6 or moved)
                elif moved and not b.isEnabled(): b.setEnabled(True); self.help.setText("\u2714 Movement seen. Can you see your hand?")


Q_SHORT = dict(has_button="A button on it?", button_does="What the button does", firmware="Firmware and app version", controls="Status lights",
               port="Port on this PC", power="Power", connect="How it connects", wifi="Wi-Fi", win_driver="Driver on Windows", light_on="Light during this test",
               cameras="Cameras", lights="Lights", modes="Modes in its app", expect="What you want from PointYoink", other="Anything else", calib="Calibration files")
Q_WHY = dict(has_button="Some scanners have a button that starts and stops a scan. We want to know if yours has one.",
             button_does="It tells us what the button should do in PointYoink.",
             firmware="The same scanner can act differently with other firmware. The version tells us which one you have.",
             controls="Status lights can show what the scanner is doing. We want to know if yours has them.",
             port="A slow port gives fewer pictures a second. This tells us if the port is the reason.",
             power="Some scanners need more power than one USB port gives. That can make the pictures stop.",
             connect="It tells us which ways PointYoink could talk to your scanner.", wifi="It tells us how your scanner pairs over Wi-Fi.",
             win_driver="A scanner that needs its own driver on Windows often needs more work on Linux.",
             light_on="It tells us if the scanner turns its light on by itself when a PC asks for pictures.",
             cameras="The number of cameras tells us how your scanner measures distance.", lights="Each kind of light has its own job. This tells us what your scanner can do.",
             modes="It tells us which modes PointYoink should offer for your scanner.", expect="It tells us what to work on first.",
             other="Small details often help a lot.", calib="These files hold the numbers that make a scan the right size.")
BUTTON_QS = [("has_button", "Does your scanner have a button on it?", "choice", ["Yes", "No", "Not sure"]),
             ("button_does", "What does the button do in the scanner's own app?", "text", "for example starts and pauses the scan")]


class StepList(QWidget):
    """A tidy list of things to get through (camera views, questions): a round mark and a name per row, the one in hand lit up."""
    MARK = {"done": ("\u2714", "kept"), "now": ("", "accent"), "off": ("!", "warn"), "none": ("\u2013", "ink3"), "todo": ("", "ink3")}

    def __init__(self, on_pick=None):
        super().__init__(); self.rows = []; self.on_pick = on_pick; self.setMinimumHeight(40)
        if on_pick: self.setCursor(Qt.PointingHandCursor)

    def set_rows(self, rows):
        """rows: [(state, name, note)]; state is done, now, off, none or todo."""
        rows = list(rows)
        if rows != self.rows: self.rows = rows; self.updateGeometry(); self.update()

    def full_h(self): return 44 if any(r[2] for r in self.rows) else 32

    def sizeHint(self):
        from PySide6.QtCore import QSize
        return QSize(200, max(len(self.rows), 1) * self.full_h())

    def row_h(self): return max(20, min(self.full_h(), self.height() // max(len(self.rows), 1)))

    def mousePressEvent(self, e):
        n = int(e.position().y() // self.row_h())
        if self.on_pick and 0 <= n < len(self.rows): self.on_pick(n)

    def paintEvent(self, e):
        from PySide6.QtGui import QPainter, QColor, QPen, QFont, QFontMetrics, QPolygonF
        from PySide6.QtCore import QRectF, QPointF
        q = QPainter(self); q.setRenderHint(QPainter.Antialiasing); h = self.row_h(); w = self.width(); two = h >= 34; pad = (h - 34) / 2
        for n, (state, name, note) in enumerate(self.rows):
            y = n * h; mark, col = self.MARK[state]; now = state == "now"
            if now: q.setPen(Qt.NoPen); q.setBrush(QColor(T["raised_hi"])); q.drawRoundedRect(QRectF(0, y + 1, w, h - 2), 8, 8)
            d = min(22, h - 6); cx = 8; cy = y + (h - d) / 2
            if state == "todo": q.setPen(QPen(QColor(T["ink3"]), 1.5)); q.setBrush(Qt.NoBrush)
            else: q.setPen(Qt.NoPen); q.setBrush(QColor(T[col]))
            q.drawEllipse(QRectF(cx, cy, d, d))
            if now:
                q.setBrush(QColor(T["on_color"])); m = d / 2; q.drawPolygon(QPolygonF([QPointF(cx + m - 3, cy + m - 5), QPointF(cx + m + 5, cy + m), QPointF(cx + m - 3, cy + m + 5)]))
            elif mark:
                f = QFont(self.font()); f.setPixelSize(max(9, int(d * 0.56))); f.setBold(True); q.setFont(f); q.setPen(QColor(T["on_color"])); q.drawText(QRectF(cx, cy, d, d), Qt.AlignCenter, mark)
            x = cx + d + 10; tw = w - x - 6
            f = QFont(self.font()); f.setPixelSize(13); f.setBold(now); q.setFont(f); q.setPen(QColor(T["ink"] if state in ("done", "now", "off") else T["ink2"]))
            show = two and bool(note); name_r = QRectF(x, y + (pad if show else 0), tw, 18 if show else h)
            q.drawText(name_r, Qt.AlignLeft | Qt.AlignVCenter, QFontMetrics(f).elidedText(name, Qt.ElideRight, int(tw)))
            if show:
                f = QFont(self.font()); f.setPixelSize(12); q.setFont(f); q.setPen(QColor(T["warn"] if state == "off" else T["accent_hi"] if now else T["ink3"]))
                q.drawText(QRectF(x, y + pad + 18, tw, 16), Qt.AlignLeft | Qt.AlignVCenter, note)
        q.end()


CARD = "QFrame#%%s {background:%(panel)s;border:1px solid %(line)s;border-radius:10px;} QLabel {background:transparent;}" % T


def tip_rows(*lines):
    """Short tips as a tidy list, each with its own dot."""
    return "<table cellpadding='3' cellspacing='0'>" + "".join("<tr><td style='color:%s'>\u2022</td><td>%s</td></tr>" % (T["accent"], l) for l in lines if l) + "</table>"


class Pager(QWidget):
    """Owner questions one at a time (the same answers as the About form). A choice moves on by itself; the rest have Next."""
    BTN = Flow.BTN

    def __init__(self, dlg, on_out):
        super().__init__(); self.dlg = dlg; self.on_out = on_out; self.qs = []; self.i = 0; self.get = None
        self.count = QLabel(); self.count.setStyleSheet("font-size:12px;font-weight:600;color:%s" % T["accent_hi"])
        self.q = QLabel(); self.q.setWordWrap(True); self.q.setStyleSheet("font-size:19px;font-weight:600")
        self.help = QLabel(); self.help.setWordWrap(True); self.help.setStyleSheet("font-size:13px;color:%s" % T["ink2"])
        self.body = QWidget(); self.bv = QVBoxLayout(self.body); self.bv.setContentsMargins(0, 0, 0, 0); self.bv.setSpacing(6)
        self.back_b = QPushButton("\u2190 Back"); self.back_b.clicked.connect(self.back)
        self.skip_b = QPushButton("Skip"); self.skip_b.clicked.connect(lambda: self.move(1))
        self.next_b = QPushButton("Next \u2192"); self.next_b.clicked.connect(self.keep_and_next)
        self.next_b.setStyleSheet("QPushButton {background:%(accent)s;color:%(on_color)s;font-weight:600;}" % T)
        for b in (self.back_b, self.skip_b, self.next_b): b.setMinimumHeight(38); b.setMinimumWidth(110)
        nav = QHBoxLayout(); nav.addWidget(self.back_b); nav.addStretch(1); nav.addWidget(self.skip_b); nav.addWidget(self.next_b)
        box = QFrame(); box.setObjectName("askCard"); box.setStyleSheet(CARD % "askCard")
        v = QVBoxLayout(box); v.setContentsMargins(20, 16, 20, 16); v.setSpacing(10)
        from PySide6.QtWidgets import QProgressBar
        self.bar = QProgressBar(); self.bar.setTextVisible(False); self.bar.setFixedHeight(6)
        self.bar.setStyleSheet("QProgressBar {background:%(raised)s;border:0;border-radius:3px;} QProgressBar::chunk {background:%(accent)s;border-radius:3px;}" % T)
        top = QHBoxLayout(); top.setSpacing(12); top.addWidget(self.count); top.addWidget(self.bar, 1); v.addLayout(top)
        for w in (self.q, self.help, self.body): v.addWidget(w)
        self.why = QLabel(); self.why.setWordWrap(True); self.why.setTextFormat(Qt.RichText); self.why.setStyleSheet("font-size:13px;color:%s" % T["ink2"])
        self.why_box = QFrame(); self.why_box.setObjectName("whyBox")              # why this question is asked, so it does not feel like a form
        self.why_box.setStyleSheet("QFrame#whyBox {background:%(well)s;border:1px solid %(line)s;border-radius:8px;} QLabel {background:transparent;}" % T)
        wh = QHBoxLayout(self.why_box); wh.setContentsMargins(12, 10, 12, 10); wh.setSpacing(10); wi = QLabel(); wi.setPixmap(icon_pix("help", 18, T["accent"]))
        wh.addWidget(wi, 0, Qt.AlignTop); wh.addWidget(self.why, 1)
        v.addStretch(1); v.addWidget(self.why_box); v.addLayout(nav)
        self.list = StepList(self.jump); self.n_done = QLabel(); self.n_done.setStyleSheet("font-size:12px;color:%s" % T["ink2"])
        side = QFrame(); side.setObjectName("listCard"); side.setStyleSheet(CARD % "listCard"); side.setFixedWidth(330)
        sv = QVBoxLayout(side); sv.setContentsMargins(12, 10, 12, 10); sv.setSpacing(8)
        sh = QHBoxLayout(); st = QLabel("Questions"); st.setStyleSheet("font-size:14px;font-weight:600"); sh.addWidget(st); sh.addStretch(1); sh.addWidget(self.n_done)
        sv.addLayout(sh); sv.addWidget(self.list); self.side = side
        self.tipc = QFrame(); self.tipc.setObjectName("pagerTip"); self.tipc.setStyleSheet(CARD % "pagerTip"); self.tipc.setFixedWidth(330)
        tv = QVBoxLayout(self.tipc); tv.setContentsMargins(12, 10, 12, 10); tv.setSpacing(4)
        th = QHBoxLayout(); th.setSpacing(8); ti = QLabel(); ti.setPixmap(icon_pix("help", 18, T["accent"])); th.addWidget(ti)
        tt = QLabel("Good to know"); tt.setStyleSheet("font-size:14px;font-weight:600"); th.addWidget(tt); th.addStretch(1); tv.addLayout(th)
        tips = QLabel(tip_rows("You can skip any question.", "Click a question in the list to go back to it.", "Your answers only go into the report you save."))
        tips.setTextFormat(Qt.RichText); tips.setWordWrap(True); tips.setStyleSheet("font-size:13px;color:%s" % T["ink2"]); tv.addWidget(tips)
        col = QVBoxLayout(); col.setSpacing(10); col.addWidget(side); col.addWidget(self.tipc); col.addStretch(1)
        h = QHBoxLayout(self); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(16); h.addWidget(box, 1); h.addLayout(col)

    def _fit_side(self):
        """The tips show only when the list of questions leaves room for them."""
        self.tipc.setVisible(self.height() >= self.side.sizeHint().height() + 10 + self.tipc.sizeHint().height())

    def resizeEvent(self, e): super().resizeEvent(e); self._fit_side()

    def start(self, qs, at_end=False):
        self.qs = qs; self.i = len(self.live()) - 1 if at_end else 0; self.show_q()

    def live(self):
        """Questions that apply now (the button's job only when it has one)."""
        a = self.dlg.answers
        return [q for q in self.qs if not (q[0] == "button_does" and a.get("has_button") == "No")
                and not (q[0] == "wifi" and "Wi-Fi" not in (a.get("connect") or []))]          # the Wi-Fi question only when it does Wi-Fi

    def show_q(self):
        from PySide6.QtGui import QIcon
        from PySide6.QtCore import QSize
        qs = self.live(); self.i = max(0, min(self.i, len(qs) - 1)); key, text, kind, opt = qs[self.i]; old = self.dlg.answers.get(key)
        while self.bv.count():
            w = self.bv.takeAt(0).widget()
            if w is not None: w.hide(); w.setParent(None); w.deleteLater()
        self.count.setText("Question %d of %d" % (self.i + 1, len(qs))); self.q.setText(text)
        self.help.setText("Click your answer." if kind == "choice" else "Skip it if you don't know.")
        self.why.setText("<b style='color:%s'>Why we ask</b><br>%s" % (T["ink"], Q_WHY.get(key, ""))); self.why_box.setVisible(key in Q_WHY)
        if key == "port" and self.dlg.pick:
            sp = {"480": "USB 2", "5000": "USB 3", "10000": "USB 3", "12": "USB 1"}.get(self.dlg.pick["speed"], "?")
            self.help.setText("This PC sees it running at %s speed." % sp)
        fw = (getattr(self.dlg, "det", None) or {}).get("firmware")
        if key == "firmware" and fw:                                         # read from the scanner: the owner only adds what the PC cannot see
            self.help.setText("The scanner reports camera firmware %s by itself, and that goes in the report. Add the version its own app or screen shows, if you know it." % fw.split("|")[0])
        self.next_b.setVisible(kind != "choice")
        if kind in ("text", "long"):
            w = QLineEdit(old or "") if kind == "text" else QPlainTextEdit(old or "")
            if kind == "text": w.setPlaceholderText(opt); w.setMinimumHeight(38); w.returnPressed.connect(self.keep_and_next)
            else: w.setFixedHeight(140)
            self.bv.addWidget(w); self.get = lambda w=w, kind=kind: (w.text() if kind == "text" else w.toPlainText()).strip(); w.setFocus()
            w.textChanged.connect(lambda *_a, key=key, g=self.get: self.dlg.answers.update({key: g()}))    # kept as typed: a scanner that drops off loses nothing
        elif kind == "choice":
            for o in opt:
                b = QPushButton("  " + o); b.setCheckable(True); b.setChecked(o == old); b.setMinimumHeight(46); b.setStyleSheet(self.BTN)
                b.setIcon(QIcon(badge_pix("\u2714", 20, fill=T["accent"], ink=T["on_color"]) if o == old else badge_pix("", 20, line=T["ink3"]))); b.setIconSize(QSize(20, 20))
                b.clicked.connect(lambda _c=False, o=o, key=key: (self.dlg.answers.update({key: o}), self.move(1))); self.bv.addWidget(b)
            if key != "has_button":
                other = QLineEdit(old[7:] if isinstance(old, str) and old.startswith("Other: ") else ""); other.setPlaceholderText("Something else? Type it and press Enter")
                other.returnPressed.connect(lambda other=other, key=key: other.text().strip() and (self.dlg.answers.update({key: "Other: " + other.text().strip()}), self.move(1)))
                self.bv.addWidget(other)
            self.get = None
        elif kind == "checks":
            grid = QWidget(); g = QGridLayout(grid); g.setContentsMargins(0, 0, 0, 0); g.setSpacing(6); had = old or []
            for n, o in enumerate(opt):
                b = QPushButton(o); b.setCheckable(True); b.setChecked(o in had); b.setStyleSheet(self.BTN); g.addWidget(b, n // 2, n % 2)
            other = QLineEdit(next((x[7:] for x in had if x.startswith("Other: ")), "")); other.setPlaceholderText("Something else? Type it here")
            self.help.setText("Click all that fit, then Next."); self.bv.addWidget(grid); self.bv.addWidget(other)
            self.get = lambda grid=grid, other=other: [b.text() for b in grid.findChildren(QPushButton) if b.isChecked()] + (["Other: " + other.text().strip()] if other.text().strip() else [])
        elif kind == "counts":
            rows = []
            for o in opt:
                row = QWidget(); h = QHBoxLayout(row); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(6); lab = QLabel(o); lab.setMinimumWidth(200); h.addWidget(lab)
                grp = QButtonGroup(row); grp.setExclusive(True); cur = (old or {}).get(o, -1)
                for n, t in enumerate(("0", "1", "2", "3", "4+", "Don't know")):
                    b = QPushButton(t); b.setCheckable(True); b.setMinimumHeight(34); b.setStyleSheet(self.BTN.replace("text-align:left;", ""))
                    val = -1 if t == "Don't know" else n; b.setProperty("val", val); b.setChecked(val == cur); grp.addButton(b); h.addWidget(b)
                h.addStretch(1); self.bv.addWidget(row); rows.append((o, grp))
            self.help.setText("Pick a number for each, then Next.")
            self.get = lambda rows=rows: {o: g.checkedButton().property("val") for o, g in rows if g.checkedButton() is not None and g.checkedButton().property("val") >= 0}
        self.help.setVisible(bool(self.help.text())); a = self.dlg.answers
        self.list.set_rows([("now" if n == self.i else "done" if a.get(q[0]) else "todo", Q_SHORT.get(q[0], q[1]), "") for n, q in enumerate(qs)])
        self.n_done.setText("%d of %d answered" % (sum(1 for q in qs if a.get(q[0])), len(qs)))
        self.bar.setRange(0, len(qs)); self.bar.setValue(sum(1 for q in qs if a.get(q[0]))); self._fit_side()

    def jump(self, n):
        """A click in the list: keep what was typed here, then show that question."""
        if n == self.i: return
        v = self.get() if self.get is not None else None
        if v: self.dlg.answers[self.live()[self.i][0]] = v
        self.i = n; self.show_q()

    def keep_and_next(self):
        key = self.live()[self.i][0]
        if self.get is not None: self.dlg.answers[key] = self.get()
        self.move(1)

    def move(self, d):
        n = self.i + d
        if n < 0 or n >= len(self.live()): self.on_out(d); return
        self.i = n; self.show_q()

    def back(self):
        self.move(-1)



def auto_summary(lab):
    """One line on what the check found for a camera view."""
    if lab.get("auto") == "failed": return "Could not open it (busy or empty)."
    if lab.get("auto") == "nothing": return "Nothing usable came out (black or noise), even as raw data."
    kind = {WHAT[1]: "Infrared, black and white", WHAT[2]: "Normal color", WHAT[4]: "Strange colors"}.get(lab.get("what"), lab.get("what") or "?")
    parts = [kind]
    if lab.get("unpack"): parts.append("a small picture inside a bigger frame")
    if lab.get("raw"): parts.append("read as raw data")
    c = lab.get("copies") or ""
    if c and not c.startswith("1 "): parts.append("%s copies%s" % (c.split(" ")[0] if c[0].isdigit() else c, ", showing one" if lab.get("one_copy") else ""))
    if lab.get("fix_tall"): parts.append("made taller")
    if lab.get("fix_wide"): parts.append("made wider")
    return " \u00b7 ".join(parts)


def find_node(name, fourcc, size):
    """Where a camera is now: some come back under a new /dev/videoN after they stop. Same kernel name, same camera view."""
    import glob
    for n in sorted(glob.glob("/sys/class/video4linux/video*"), key=lambda p: int("".join(c for c in p if c.isdigit()) or 0)):
        dev = "/dev/" + os.path.basename(n)
        if name and sc.read(os.path.join(n, "name")) == name and (fourcc, size) in [tuple(f) for f in (sc.node_formats(dev) or [])]: return dev
    return None


class AutoCheck(QWidget):
    TIP_KIND = dict(mixed="Parts of it look like stripes. That is normal: check only the clear part.",
                    depth="Colors show distance: red is near, blue is far. It is not a photo.",
                    gray="Black and white is normal: these cameras see infrared.")
    TIP_ASK = ("A thin, wide or blurry picture is fine here. It gets fixed when your scanner is supported.",
               "Point it at something with writing on it. The writing should read normally, not mirrored.")
    TIP_WAIT = ("Each camera view takes a few seconds.", "Keep the scanner pointed at something with detail, not at people.",
                "PointYoink stops at each new kind of view and asks you to check it.")
    TIP_FIN = ("Next: a question about the button on your scanner.", "Then a few questions only you can answer.",
               "At the end you save the report. Nothing is sent by itself.")
    """Goes through the camera views one by one: a normal and a raw frame each, then its best guess at how to show it.
    The first of each kind stops and asks the person, who turns or flips it. Later ones of the same kind on that camera
    take the same answer by themselves, so a scanner with many camera views needs only a few clicks."""
    def __init__(self, dlg, host):
        super().__init__(); self.dlg = dlg; self.host = host; self.queue = []; self.p = None; self.frames = {}; self.ask = None; self.asked = []; self.live = None; self.names = {}
        from PySide6.QtWidgets import QProgressBar
        from PySide6.QtGui import QIcon
        from PySide6.QtCore import QSize
        self.status = QLabel(); self.status.setTextFormat(Qt.RichText); self.status.setWordWrap(True); self.status.setMinimumHeight(46)
        self.pic = QLabel(); self.pic.setAlignment(Qt.AlignCenter); self.pic.setMinimumHeight(300); self.pic.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
        self.pic.setStyleSheet("background:%s;border-radius:8px;color:%s;font-size:16px" % (T["well"], T["ink2"]))
        self.head = QLabel(); self.head.setStyleSheet("font-size:15px"); self.head.setWordWrap(True)
        self.note = QLabel(); self.note.setTextFormat(Qt.RichText); self.note.setWordWrap(True); self.note.setStyleSheet("font-size:13px;color:%s" % T["ink2"])
        row = QHBoxLayout(); row.setSpacing(8); big = Flow.BTN.replace("text-align:left;", ""); self.tools = []
        for text, fix in (("Turn left", NL), ("Turn right", NR), ("Flip it", "Flip it")):
            b = QPushButton(text); b.setIcon(QIcon(fix_icon(fix))); b.setIconSize(QSize(36, 24)); b.setMinimumHeight(48); b.setStyleSheet(big)
            b.clicked.connect(lambda _c=False, f=fix: self._fix(f)); row.addWidget(b, 1); self.tools.append(b)
        self.off = QPushButton("Something's off"); self.off.setMinimumHeight(48); self.off.setStyleSheet(big); self.off.clicked.connect(lambda: self._answer("off")); row.addWidget(self.off, 1)
        self.tools.append(self.off)
        self.ok = QPushButton(); self.ok.setMinimumHeight(48); self.ok.clicked.connect(self._ok); row.addWidget(self.ok, 2)
        self.ports = QPushButton("Test USB ports"); self.ports.setMinimumHeight(48); self.ports.setStyleSheet(big); self.ports.clicked.connect(self.dlg.port_check)
        row.addWidget(self.ports, 1); self.ports.hide()
        self.ok.setStyleSheet("QPushButton {background:%(accent)s;color:%(on_color)s;font-weight:600;font-size:14px;border:0;border-radius:8px;}"
                              "QPushButton:disabled {background:%(raised)s;color:%(ink3)s;}" % T)
        self.bar = QProgressBar(); self.bar.setTextVisible(False); self.bar.setFixedHeight(8)
        self.bar.setStyleSheet("QProgressBar {background:%(raised)s;border:0;border-radius:4px;} QProgressBar::chunk {background:%(accent)s;border-radius:4px;}" % T)
        self.list = StepList(); self.n_done = QLabel(); self.n_done.setStyleSheet("font-size:12px;color:%s" % T["ink2"])
        self.lines = QFrame(); self.lines.setObjectName("viewCard"); self.lines.setStyleSheet(CARD % "viewCard"); self.lines.setFixedWidth(330)     # the list of camera views, in its own box
        lv = QVBoxLayout(self.lines); lv.setContentsMargins(12, 10, 12, 10); lv.setSpacing(8)
        lh = QHBoxLayout(); lt = QLabel("Camera views"); lt.setStyleSheet("font-size:14px;font-weight:600"); lh.addWidget(lt); lh.addStretch(1); lh.addWidget(self.n_done)
        lv.addLayout(lh); lv.addWidget(self.bar); lv.addWidget(self.list)
        self.tip = QFrame(); self.tip.setObjectName("tipCard"); self.tip.setStyleSheet(CARD % "tipCard"); self.tip.setFixedWidth(330)
        tv = QVBoxLayout(self.tip); tv.setContentsMargins(12, 10, 12, 10); tv.setSpacing(4)
        th = QHBoxLayout(); th.setSpacing(8); ti = QLabel(); ti.setPixmap(icon_pix("help", 18, T["accent"])); th.addWidget(ti)
        tt = QLabel("Good to know"); tt.setStyleSheet("font-size:14px;font-weight:600"); th.addWidget(tt); th.addStretch(1); tv.addLayout(th); tv.addWidget(self.note)
        self.note.setAlignment(Qt.AlignTop | Qt.AlignLeft); tall = 0
        for lines in [(k,) + self.TIP_ASK for k in self.TIP_KIND.values()] + [self.TIP_WAIT, self.TIP_FIN]:
            self.note.setText(tip_rows(*lines)); tall = max(tall, self.note.heightForWidth(330 - 26))
        self.note.setFixedHeight(tall + 2)
        self.rate = QLabel(""); self.rate.setTextFormat(Qt.RichText)
        self.rate.setStyleSheet("font-size:12px;color:%(ink)s;background:%(raised)s;border:1px solid %(line)s;border-radius:11px;padding:2px 10px" % T)
        self.info = QFrame(); self.info.setObjectName("infoBar"); self.info.setStyleSheet(CARD % "infoBar")          # what this picture is, and whether it is live
        ih = QHBoxLayout(self.info); ih.setContentsMargins(12, 8, 12, 8); ih.setSpacing(10); ih.addWidget(self.head, 1); ih.addWidget(self.rate, 0, Qt.AlignTop)
        self.lens = LensCheck(self.dlg, on_done=self._lens_done); self.lens.hide()
        left = QVBoxLayout(); left.setSpacing(8); left.addWidget(self.pic, 1); left.addWidget(self.lens); left.addWidget(self.info); left.addLayout(row)
        mid = self.mid = QHBoxLayout(); mid.setSpacing(16); mid.addLayout(left, 1)
        right = QVBoxLayout(); right.setSpacing(10); right.addWidget(self.lines); right.addWidget(self.tip); right.addWidget(self.lens.guide); right.addStretch(1)
        self.lens.guide.setFixedWidth(330); mid.addLayout(right)
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(8); v.addWidget(self.status); v.addLayout(mid, 1)

    def _fit_side(self):
        """In a short window the tips step aside, so the list of camera views always has room for every row."""
        if self.lens.isVisible(): return
        frame = self.lines.sizeHint().height() - self.list.sizeHint().height()
        self.tip.setVisible(self.mid.geometry().height() >= frame + max(len(self.list.rows), 1) * 34 + 10 + self.tip.sizeHint().height())

    def resizeEvent(self, e): super().resizeEvent(e); self._fit_side()

    def key(self, data): return "%s %s %s" % data
    def lab(self, key): return self.dlg.labels.setdefault(key, new_label())
    def keys(self): return [(cam, label.split("  (")[0], self.key(data)) for cam, label, data in self.host.items]

    def kind(self, key):
        """Camera views of one camera that came out the same kind are fixed the same way."""
        cam = next((c for c, _l, k in self.keys() if k == key), ""); lab = self.lab(key)
        return (cam, lab.get("what"), key.split()[1]) if lab.get("auto") == "found" else None     # and the same format: a Y16 holding IR is laid out unlike YUYV IR

    def same(self, key): return [k for _c, _l, k in self.keys() if self.kind(k) is not None and self.kind(k) == self.kind(key)]

    def node_name(self, dev): return sc.read("/sys/class/video4linux/%s/name" % os.path.basename(dev))

    def where(self, data):
        """The node of a camera view now: the one listed, or where that camera came back if it moved."""
        name = self.names.get(self.key(data))
        if not name or self.node_name(data[0]) == name: return data[0]
        return find_node(name, data[1], data[2]) or data[0]

    def start(self):
        self.t_start = time.time(); self.drop = None
        for _c, _l, data in self.host.items: self.names.setdefault(self.key(data), self.node_name(data[0]))
        for n, (cam, label, data) in enumerate(self.host.items):
            key = self.key(data)
            if not self.lab(key).get("auto") and data not in [q[1] for q in self.queue] and not (self.p and self.p.key == key): self.queue.append((n, data))
        self.queue.sort(key=lambda q: q[1][1] not in ("Y16", "Z16"))      # depth first: on the MIRACO, YUYV 1600x1200 stops depth until PC mode is picked again
        self.refresh()

    def stop_live(self):
        for q in (self.live, getattr(self, "helper", None)):
            if q: q.quit = True; q.join(3)
        self.live = self.helper = None; self.reopen_at = 0

    def stop(self):
        self.stop_live()
        if self.p: self.p.quit = True; self.p.join(3); self.queue.insert(0, (self.p.n, self.p.data)); self.p = None

    # kept for the stream pages: {kind: [(cam, label, key)]}
    def groups(self):
        out = {}
        for cam, label, key in self.keys(): out.setdefault(self.kind(key) or ("", "nothing"), []).append((cam, label, key))
        return out

    def tick(self):
        if self.ask and self.lens.isVisible(): self.lens.tick(); self.refresh(); return
        if self.ask:
            l = self.live                                                     # a camera just closed can still be busy: try again
            if l is not None and not getattr(self, "reopen_at", 0) and not l.is_alive() and not l.frames and getattr(l, "tries", 0) < 25 and time.time() - l.t_start > 0.6:
                self.live = Preview(find_node(self.live_name, l.fourcc, l.size) or l.dev, l.fourcc, l.size); self.live.as_bytes = l.as_bytes; self.live.t_start = time.time(); self.live.tries = l.tries + 1 if hasattr(l, "tries") else 1; self.live.start()
            elif l is not None and l.is_alive():
                if l.frames != getattr(l, "seen_n", -1): l.seen_n, l.seen_t = l.frames, time.time()
                elif time.time() - l.seen_t > max(1.5, 3.0 / max((self.dlg.streams.get(self.ask) or {}).get("fps", 1), 0.2)) and not getattr(self, "helper", None):   # slow types get longer     # stuck: some cameras only send while another one runs
                    other = next((d for _c, _l, d in self.host.items if d[0] != l.dev and self.lab(self.key(d)).get("auto") == "found"), None)
                    if other: self.helper = Preview(*other); self.helper.start(); self.lab(self.ask)["needs_other"] = other[0]
                    l.quit = True; l.join(3); self.reopen_at = time.time() + 1.5; self.stuck_img = l.img
            if getattr(self, "reopen_at", 0) and time.time() > self.reopen_at:          # open it again now the other camera runs
                self.reopen_at = 0; old = self.live
                self.live = Preview(find_node(self.live_name, old.fourcc, old.size) or old.dev, old.fourcc, old.size); self.live.as_bytes = old.as_bytes; self.live.t_start = time.time(); self.live.tries = 0; self.live.start()
            self.refresh(); return
        if self.p is None:
            l = getattr(self, "lingering", None)                              # a camera that sent nothing can take ~10 s to let go
            if l is not None and l.is_alive() and self.queue and self.queue[0][1][0] == l.dev and time.time() - getattr(l, "let_go_t", time.time()) < 15:
                self.refresh(); return                                          # never wait more than 15 s (a scanner that dropped off USB never lets go)
            self.lingering = None
            if self.queue:
                n, data = self.queue.pop(0); self.p = Preview(self.where(data), data[1], data[2]); self.p.key = self.key(data); self.p.n, self.p.data = n, data
                self.p.stage, self.p.t0, self.p.normal = "normal", time.time(), None; self.p.t_open = time.time(); self.p.start()
            else:
                left = [k for _c, _l, k in self.keys() if self.lab(k).get("auto") == "found" and not self.lab(k).get("review")]
                if left: self._ask(left[0])
            self.refresh(); return
        p = self.p; age = time.time() - p.t0
        if p.frames != getattr(p, "seen_n", -1): p.seen_n, p.seen_t = p.frames, time.time()
        if p.error and not p.frames or (p.frames < 2 and age > 6): self._finish(None, None, failed=True)
        elif time.time() - p.seen_t > 5 or time.time() - p.t_open > 20:          # it stopped sending, or never settles: move on
            p.error = p.error or ("opened, but sent no pictures" if not p.frames else "stopped sending pictures after %d" % p.frames); self._finish(None, None, failed=True)
        elif p.stage == "normal" and p.frames >= 4 and age > 1.2 and p.img is not None:
            p.normal = p.img.copy(); p.normal_notes = dict(p.notes); p.f0 = p.frames; p.as_bytes = True; p.stage = "raw"; p.t0 = time.time()
        elif p.stage == "raw" and p.frames >= p.f0 + 4 and age > 1.0 and p.img is not None:
            self._finish(p.normal, p.img.copy())
        self.refresh()

    def _finish(self, normal, raw, failed=False):
        p = self.p; self.p = None; key = p.key; lab = self.lab(key)
        self.dlg.sizes.setdefault(key, {}).update(p.sizes); notes = getattr(p, "normal_notes", None) or p.notes                 # the raw stage overwrites p.notes
        self.dlg.mark_seen(key, notes, p.frames)
        self.dlg.streams[key] = dict(notes, fps=round(p.fps, 1), frames=p.frames, **({"error": p.error} if p.error else {})) if p.frames else dict(kind="", error=p.error or "no frames")
        self.frames[key] = (normal, raw)
        if failed:
            p.quit = True; p.join(3); self.lingering = p; p.let_go_t = time.time()
            if p.frames and not self.dlg.streams[key].get("frames"):             # its first picture came only while it was being closed
                self.dlg.streams[key] = dict(p.notes, fps=0.0, frames=p.frames, error="sent only %d picture%s, very late" % (p.frames, "" if p.frames == 1 else "s"))
            lab.update(auto="failed", seen="It's all black", review="none", auto_frames=p.frames if not p.error or "sent" in p.error or "sending" in p.error else None)
            if not p.frames and self.port_short():                            # the port has no room: the rest will fail the same way
                for _n, data in self.queue: self.lab(self.key(data)).update(auto="failed", seen="It's all black", review="none")
                self.queue = []
            return
        else:
            sizes = [d[2] for _, _, d in self.host.items if d[0] == p.data[0] and d[1] == p.fourcc and d[2] != p.size]
            g = auto_guess(normal, raw, dict(size=p.size, sizes=sizes))
            if g is None: lab.update(auto="nothing", seen="It's all black", review="none")
            else:
                lab.update(g); lab["auto"] = "found"
                if "depth" in notes.get("kind", "") and notes.get("filled_pct"): lab["what"] = WHAT[3]     # 16-bit distances, drawn in rainbow colors
            if p.motion > 1.5: lab["live"] = True
        done = next((k for k in self.same(key) if k != key and self.lab(k).get("review")), None) if lab.get("auto") == "found" else None
        if lab.get("auto") != "found" or done: p.quit = True; p.join(3)
        if done:                                                              # same kind as one already checked: same answer
            d = self.lab(done); lab.update(turn=d.get("turn", 0), mirror=d.get("mirror", False), review=d["review"], looks=d.get("looks"), checked_by=d.get("checked_by"))
        elif lab.get("auto") == "found": self._ask(key, keep=p)              # keep it open: some cameras only start next to another one

    def _ask(self, key, keep=None):
        """Stop and ask about this one, with its live picture (the check's own if still open)."""
        self.stop_live(); self.ask = key
        if key not in self.asked: self.asked.append(key)
        self.live_name = self.names.get(key) or sc.read("/sys/class/video4linux/%s/name" % os.path.basename(key.split(" ")[0]))
        if keep is not None: keep.as_bytes = bool(self.lab(key).get("raw")); keep.t_start = time.time(); self.live = keep; return
        data = next((d for _c, _l, d in self.host.items if self.key(d) == key), None)
        if data: self.live = Preview(*data); self.live.as_bytes = bool(self.lab(key).get("raw")); self.live.t_start = time.time(); self.live.start()

    def _fix(self, fix):
        if not self.ask: return
        kk, v = FIX_DO[fix]
        for k in self.same(self.ask):
            lab = self.lab(k)
            if kk == "turn": lab["turn"] = (lab.get("turn", 0) + v) % 360
            else: lab["mirror"] = not lab.get("mirror")
            lab["looks"] = fix_summary(lab)
        self.refresh()

    def _answer(self, how):
        if not self.ask: return
        for k in self.same(self.ask):
            lab = self.lab(k); lab["review"] = how
            if how == "ok": lab["looks"] = fix_summary(lab) if fix_summary(lab) != "as it came" else "Looks fine"; lab["checked_by"] = "the automatic check, confirmed by the owner"
        self.stop_live(); self.ask = None; self.refresh()

    def _ok(self):
        if self.lens.isVisible():                                           # Skip or Next on the lens steps: back to the check
            if self.lens.state == "sweep": self.lens._end("done")              # Done: what was seen so far counts
            elif self.lens.state == "base": self.dlg.lens = dict(order=["skipped"], picture=self.ask)
            self._lens_close(); self._answer("ok"); return
        if self.ask and not getattr(self.dlg, "lens", None) and self.live is not None and self.live.img is not None and LensCheck.fits(self.lab(self.ask)):
            self.lens.attach(self.live, self.ask, LensCheck.fits(self.lab(self.ask))); self.lens.show()       # which window is which, on this live picture
            self.info.hide(); self.tip.hide(); self.lines.hide(); [t.hide() for t in self.tools]      # the steps take the list's place, beside the picture
            self._head("One more step. Follow the 3 steps on the right, or click Skip.", "Which window on the scanner is which camera?"); self.ok.setText("Skip"); return
        if self.ask: self._answer("ok")
        elif self.ready() and self.none_found(): self.retry()
        elif self.ready(): self.host.go(self.host.i + 1)

    def _lens_close(self):
        self.lens.stop(); self.lens.hide(); self.lines.show(); self.info.show(); self.tip.show(); self._fit_side(); [t.show() for t in self.tools]

    def _lens_done(self, final):
        self.ok.setText("Next \u2192" if final else "Done")

    def port_short(self):
        """The kernel said this scanner's port has no room for its pictures (asked once per check)."""
        if getattr(self, "bw", None) is None:
            d = self.dlg.pick or {}; self.bw = any(sc.usb_bandwidth_short(i) for i in d.get("ids", [d.get("id")]) if i)
        return self.bw

    def dropped(self):
        """The scanner fell off USB (disconnect or USB errors) since this check started: usually too little power on the port."""
        if getattr(self, "drop", None) is not None: return self.drop          # asked once per check
        d = self.dlg.pick or {}
        self.drop = any(("dropped off" in x or "error" in x) for i in d.get("ids", [d.get("id")]) if i for x in sc.usb_trouble(i, getattr(self, "t_start", time.time() - 600))); return self.drop

    def none_found(self): return not any(self.lab(k).get("auto") == "found" for _c, _l, k in self.keys())

    def retry(self):
        """Check the ones that gave nothing again (for example after closing another app that had the scanner)."""
        for _c, _l, k in self.keys():
            if self.lab(k).get("auto") in ("failed", "nothing"): self.dlg.labels[k] = new_label()
        self.asked = []; self.bw = None; self.start()

    def busy(self): return self.p is not None or bool(self.queue)
    def ready(self): return not self.busy() and not self.ask and all(self.lab(self.key(d)).get("review") for _c, _l, d in self.host.items)

    def back(self):
        """Back on the check page: ask the last checked kind again (True), or nothing to go back to here (False)."""
        if self.lens.isVisible(): self._lens_close(); self.refresh(); return True      # out of the window steps, back to the same picture
        if self.ask and self.ask in self.asked: self.asked.remove(self.ask)
        if not self.asked: self.stop_live(); self.ask = None; return False
        k = self.asked[-1]
        for s in self.same(k): self.lab(s).pop("review", None)
        self._ask(k); self.refresh(); return True

    def show_img(self, img, fast=False, over=None):
        rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB) if img.ndim == 3 else cv2.cvtColor(img, cv2.COLOR_GRAY2RGB)
        rgb = np.ascontiguousarray(rgb); qi = QImage(rgb.data, rgb.shape[1], rgb.shape[0], rgb.strides[0], QImage.Format_RGB888)
        pm = QPixmap.fromImage(qi).scaled(max(self.pic.width(), 300), max(self.pic.height(), 160), Qt.KeepAspectRatio, Qt.FastTransformation if fast else Qt.SmoothTransformation)
        if over: over(pm)                                                      # marks drawn on top, sharp at screen size
        self.pic.setPixmap(pm)

    def _head(self, step, big, small=""):
        """The line above the picture: where we are (small), what to do now (big), and a short hint."""
        self.status.setText("<span style='font-size:12px;font-weight:600;color:%s'>%s</span><br><span style='font-size:19px;font-weight:600'>%s</span>%s" % (
            T["accent_hi"], step, big, "&nbsp;&nbsp; <span style='font-size:14px;color:%s'>%s</span>" % (T["ink2"], small) if small else ""))

    def _sheet(self, title, sub):
        """The finished picture: a big tick, and a small picture of every camera view that was checked."""
        from PySide6.QtGui import QPainter, QColor, QPen, QFont, QPainterPath
        from PySide6.QtCore import QRectF
        W, H = max(self.pic.width(), 300), max(self.pic.height(), 160); thumbs = list(self.dlg.sample_frames().items())[:8]; sig = (W, H, title, sub, len(thumbs))
        if getattr(self, "sheet", (None, None))[0] != sig:
            pm = QPixmap(W, H); pm.fill(Qt.transparent); q = QPainter(pm); q.setRenderHint(QPainter.Antialiasing); q.setRenderHint(QPainter.SmoothPixmapTransform)
            rows = 0 if not thumbs or H < 300 else 1 if len(thumbs) <= 4 else 2; y = 20 if rows else (H - 130) / 2
            q.setPen(Qt.NoPen); q.setBrush(QColor(T["kept"])); q.drawEllipse(QRectF(W / 2 - 24, y, 48, 48))
            f = QFont(self.font()); f.setPixelSize(26); f.setBold(True); q.setFont(f); q.setPen(QColor(T["on_color"])); q.drawText(QRectF(W / 2 - 24, y, 48, 48), Qt.AlignCenter, "\u2714")
            f.setPixelSize(20); q.setFont(f); q.setPen(QColor(T["ink"])); q.drawText(QRectF(0, y + 56, W, 28), Qt.AlignCenter, title)
            f.setPixelSize(13); f.setBold(False); q.setFont(f); q.setPen(QColor(T["ink2"])); q.drawText(QRectF(0, y + 86, W, 20), Qt.AlignCenter, sub)
            if rows:
                names = {k: "%s %s" % (c, l) for c, l, k in self.keys()}; cols = -(-len(thumbs) // rows); gap = 14; top = y + 124
                cw = min(230.0, (W - 32 - gap * (cols - 1)) / cols); ch = (H - top - 12 - gap * (rows - 1)) / rows - 22; x0 = (W - cols * cw - (cols - 1) * gap) / 2
                for n, (key, img) in enumerate(thumbs):
                    rgb = np.ascontiguousarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB) if img.ndim == 3 else cv2.cvtColor(img, cv2.COLOR_GRAY2RGB))
                    t = QPixmap.fromImage(QImage(rgb.data, rgb.shape[1], rgb.shape[0], rgb.strides[0], QImage.Format_RGB888)).scaled(int(cw), int(max(ch, 20)), Qt.KeepAspectRatio, Qt.SmoothTransformation)
                    cx = x0 + (n % cols) * (cw + gap); cy = top + (n // cols) * (ch + 22 + gap); r = QRectF(cx + (cw - t.width()) / 2, cy + (ch - t.height()) / 2, t.width(), t.height())
                    path = QPainterPath(); path.addRoundedRect(r, 6, 6); q.setClipPath(path); q.drawPixmap(r.topLeft(), t); q.setClipping(False)
                    q.setPen(QPen(QColor(T["line"]), 1)); q.setBrush(Qt.NoBrush); q.drawRoundedRect(r, 6, 6)
                    f.setPixelSize(12); q.setFont(f); q.setPen(QColor(T["ink2"])); q.drawText(QRectF(cx - 6, cy + ch + 3, cw + 12, 18), Qt.AlignCenter, names.get(key, ""))
            q.end(); self.sheet = (sig, pm)
        self.pic.setPixmap(self.sheet[1])

    def refresh(self):
        keys = self.keys(); total = len(keys); done = sum(1 for _c, _l, k in keys if self.lab(k).get("auto"))
        self.bar.setMaximum(max(total * 2, 1)); self.bar.setValue(done * 2 + (1 if self.p is not None and self.p.stage == "raw" else 0))
        rows = []
        for cam, short, k in keys:
            lab = self.lab(k); name = "%s %s" % (cam, short)
            if k == self.ask: rows.append(("now", name, "Is it the right way up?"))
            elif self.p is not None and self.p.key == k: rows.append(("now", name, "Checking..."))
            elif lab.get("auto") in ("failed", "nothing"): rows.append(("none", name, "Nothing came out"))
            elif lab.get("review") == "off": rows.append(("off", name, "Something's off"))
            elif lab.get("review"): rows.append(("done", name, "Checked"))
            else: rows.append(("todo", name, "Waiting"))
        self.list.set_rows(rows); self._fit_side(); self.n_done.setText("%d of %d checked" % (sum(1 for r in rows if r[0] in ("done", "off", "none")), total))
        if self.lens.isVisible():                                           # the lens steps: the whole live picture, every copy, nothing else changes
            live = self.live
            lab = dict(self.lab(self.ask), one_copy=False, tall=False)
            if live is not None and live.img is not None: self.show_img(shape(live.img, lab), fast=True, over=lambda pm: self.lens.paint(pm, lab))
            return
        asking = bool(self.ask); fin = self.ready()
        for b in self.tools: b.setVisible(not fin); b.setEnabled(asking)
        self.ports.setVisible(fin and self.none_found())
        self.ok.setEnabled(asking or fin)
        if fin: self.note.setText(tip_rows(*self.TIP_FIN))
        self.ok.setText("Looks right: Next →" if asking else "All checked: Next →" if fin else "Checking...")
        self.rate.setVisible(asking)
        if asking:
            lab = self.lab(self.ask); cam, short = next((c, s) for c, s, k in keys if k == self.ask)
            n = len(self.same(self.ask)); kind = auto_summary(lab).split(" · ")[0].lower()
            gray = (lab.get("what") or "").startswith("Black and white")
            depth = (lab.get("what") or "").startswith("Rainbow")
            mixed = "holding pictures" in (self.dlg.streams.get(self.ask) or {}).get("kind", "")
            self.note.setText(tip_rows(self.TIP_KIND.get("mixed" if mixed else "depth" if depth else "gray" if gray else ""), *self.TIP_ASK))
            self._head("View %d of %d" % (done, total), "Is this picture the right way up?", "If not, turn or flip it.")
            self.head.setText("<b>%s, %s</b>  <span style='font-size:13px;color:%s'>%s%s</span>" % (cam, kind, T["ink2"], short,
                              ("  (and %d more like it so far)" % (n - 1)) if n > 1 else ""))
            fr = self.frames.get(self.ask); live = self.live
            if live is not None and live.img is not None: self.show_img(shape(live.img, lab), fast=True)
            elif fr and fr[0] is not None: self.show_img(shape(fr[1] if lab.get("raw") else fr[0], lab))
            on = live is not None and live.is_alive() and live.fps > 0
            self.rate.setText("<span style='color:%s'>\u25cf</span>&nbsp; %s" % (T["kept"] if on else T["warn"],
                              ("Live, %.0f frame%s a second" % (live.fps, "" if round(live.fps) == 1 else "s")) if on else "Waiting for the camera..."))
        elif fin:
            n = sum(1 for _c, _l, k in keys if self.lab(k).get("auto") == "found")
            self._head("Camera views", "All %d camera views are checked" % total if n else "No picture came out", "%d gave a picture." % n if n else "")
            if n:
                self.head.setText("<b>All checked.</b> Click Back to change one."); self._sheet("All %d camera views checked" % total, "%d gave a picture" % n)
            elif self.dropped():
                self.head.setText("<b>The scanner dropped off USB when its camera started.</b> (The PC saw USB errors, then lost it.) "
                                  "This is usually power: the port could not give it enough. Plug it straight into a port on the back of the PC, "
                                  "not a hub, a front port or a long extension, or use a powered hub. Then unplug it, plug it back in, and try again.")
                self.pic.setText("No picture yet"); self.ok.setText("\u21bb  Try again")
            elif self.port_short():
                self.head.setText("<b>No picture came out: the USB port has no room for the pictures.</b> (The PC said \u201cnot enough bandwidth\u201d.) "
                                  "Plug the scanner straight into a port on the back of the PC, not into a hub, a front port or an adapter. "
                                  "Unplug other cameras from the same port. Then try again.")
                self.pic.setText("No picture yet"); self.ok.setText("\u21bb  Try again")
            else:
                self.head.setText("<b>No picture came out.</b> Close any other app that uses the scanner (RevoScan, a camera app, a second copy of this test), "
                                  "check it is on and in the right mode, then try again. Or go on: that is useful to know too.")
                self.pic.setText("No picture yet"); self.ok.setText("\u21bb  Try again")
        else:
            self._head("View %d of %d" % (min(done + 1, total), total), "Checking this camera view by itself...", "You do not need to do anything yet.")
            self.note.setText(tip_rows(*self.TIP_WAIT))
            p = self.p; self.head.setText("<b>Looking at %s...</b>" % (p.key.split(" ", 1)[1] if p else "the next one"))
            self.pic.setText("Checking camera view %d of %d..." % (min(done + 1, total), total))
        self.host.next.setVisible(fin and self.none_found())                   # this page moves on from its own buttons (or Next, when nothing came out)


def badge_pix(text, size=26, fill=None, ink=None, line=None):
    """A round step badge: a number or a tick, filled (now or done) or just a ring (still to come)."""
    from PySide6.QtGui import QPainter, QColor, QPen, QFont
    from PySide6.QtCore import QRectF
    pix = QPixmap(size, size); pix.fill(Qt.transparent); q = QPainter(pix); q.setRenderHint(QPainter.Antialiasing)
    q.setPen(QPen(QColor(line), 1.5) if line else Qt.NoPen); q.setBrush(QColor(fill) if fill else Qt.NoBrush); q.drawEllipse(QRectF(1.5, 1.5, size - 3, size - 3))
    f = QFont(q.font()); f.setPixelSize(int(size * 0.54)); f.setBold(True); q.setFont(f); q.setPen(QColor(ink or T["ink"])); q.drawText(QRectF(0, 0, size, size), Qt.AlignCenter, text)
    q.end(); return pix


class LensDemo(QWidget):
    """A small moving drawing of the window steps: a finger covers a lens and that view goes dark and gets its number; on a light, every view dims and no number comes.
    Drawn flat (windows side by side) or tall (one above the other), to match how the owner's scanner is built."""
    KEYS = ((0, 0, 1), (0.7, 0, 0), (2.3, 0, 0), (2.7, 0, 1), (3.1, 1, 1), (3.5, 1, 0), (4.8, 1, 0), (5.2, 1, 1),
            (5.6, 2, 1), (6.0, 2, 0), (7.6, 2, 0), (8.0, 2, 1), (9.5, 2, 1))     # time, the window the finger is at (lens, light, lens), how far it is lifted

    def __init__(self):
        super().__init__(); self.setFixedSize(290, 126); self.tall = False; self.t0 = time.time(); self.t = QTimer(self); self.t.timeout.connect(self.update)

    def showEvent(self, e): self.t0 = time.time(); self.t.start(40)
    def hideEvent(self, e): self.t.stop()

    def paintEvent(self, e):
        from PySide6.QtGui import QPainter, QColor, QPen, QFont
        from PySide6.QtCore import QRectF, QPointF
        tall = self.tall; t = (time.time() - self.t0) % self.KEYS[-1][0]
        a, b = next((a, b) for a, b in zip(self.KEYS, self.KEYS[1:]) if a[0] <= t <= b[0]); u = (t - a[0]) / max(b[0] - a[0], 1e-6); u = u * u * (3 - 2 * u)
        spots = (20, 38, 56, 74, 92) if tall else (72, 111, 150, 189, 228)       # the five windows along the scanner: lens, small light, laser, small light, lens
        at = spots[0] + (spots[4] - spots[0]) / 2 * (a[1] + (b[1] - a[1]) * u); lift = a[2] + (b[2] - a[2]) * u
        on = a[1] if a[2] == 0 and b[2] == 0 else None                         # the window the finger rests on now
        held = t - a[0] if on is not None else 0; one = t >= 1.5; two = t >= 6.8   # the numbers come after a short hold, then stay
        q = QPainter(self); q.setRenderHint(QPainter.Antialiasing); f = QFont(q.font()); f.setPixelSize(11); q.setFont(f); q.setPen(QColor(T["ink3"]))
        if tall: q.drawText(QRectF(45, 108, 60, 16), Qt.AlignCenter, "front"); q.drawText(QRectF(124, 22, 76, 16), Qt.AlignVCenter | Qt.AlignLeft, "views")
        else: q.drawText(QRectF(0, 34, 40, 30), Qt.AlignVCenter | Qt.AlignLeft, "front"); q.drawText(QRectF(0, 76, 40, 46), Qt.AlignVCenter | Qt.AlignLeft, "views")
        q.setPen(QPen(QColor(T["ink3"]), 1.2)); q.setBrush(QColor(T["panel"]))    # the scanner, seen from the front
        q.drawRoundedRect(QRectF(60, 4, 30, 104) if tall else QRectF(40, 34, 220, 30), 12, 12)
        for s, r, glass in zip(spots, (8, 3, 5, 3, 8) if tall else (9, 3, 6, 3, 9), (True, False, False, False, True)):
            c = QPointF(75, s) if tall else QPointF(s, 49)
            q.setPen(QPen(QColor(T["ink2"] if glass else T["ink3"]), 1.2)); q.setBrush(QColor(T["well"])); q.drawEllipse(c, r, r)
            if glass: q.setPen(Qt.NoPen); q.setBrush(QColor(T["ink3"])); q.drawEllipse(c, 3, 3)
        vy = 40 if tall else 76
        for n, vx in enumerate((124, 208) if tall else (62, 162)):             # the two views
            box = QRectF(vx, vy, 76, 46); dark = on == n * 2; dim = on == 1; got = (one, two)[n]
            q.setPen(Qt.NoPen); q.setBrush(QColor(T["well"])); q.drawRoundedRect(box, 5, 5)
            if not dark:
                c = QColor(T["ink2"]); c.setAlpha(60 if dim else 255); q.setBrush(c); q.drawEllipse(QPointF(vx + 48, vy + 26), 12, 12); q.drawRect(QRectF(vx + 16, vy + 12, 12, 26))
            q.setBrush(Qt.NoBrush); q.setPen(QPen(QColor(T["warn"] if dim else T["kept"] if got else T["accent"] if dark else T["ink3"]), 2 if got or dim or dark else 1)); q.drawRoundedRect(box, 5, 5)
            if dark and not got: q.setPen(Qt.NoPen); q.setBrush(QColor(T["accent"])); q.drawRoundedRect(QRectF(vx + 6, vy + 37, 64 * min(held / 0.8, 1), 4), 2, 2)
            if got:
                q.setPen(Qt.NoPen); q.setBrush(QColor(T["kept"])); q.drawEllipse(QPointF(vx + 63, vy + 13), 9, 9); f.setPixelSize(12); f.setBold(True); q.setFont(f)
                q.setPen(QColor(T["window"])); q.drawText(QRectF(vx + 54, vy + 4, 18, 18), Qt.AlignCenter, str(n + 1)); f.setBold(False); f.setPixelSize(11); q.setFont(f)
        if on == 1: q.setPen(QColor(T["warn"])); q.drawText(QRectF(124, 90, 160, 16) if tall else QRectF(244, 76, 46, 46), Qt.AlignVCenter | Qt.AlignLeft, "a light")
        tip = (86 if tall else 60) - lift * 26                                 # the finger, nail side to us: from the left on a tall scanner, from above on a flat one
        q.setPen(QPen(QColor(T["window"]), 1.5)); q.setBrush(QColor(T["ink"])); q.drawRoundedRect(QRectF(tip - 70, at - 11, 70, 22) if tall else QRectF(at - 11, tip - 70, 22, 70), 11, 11)
        q.setPen(QPen(QColor(T["ink3"]), 1.2)); q.setBrush(QColor("#ffffff")); q.drawRoundedRect(QRectF(tip - 19, at - 6.5, 14, 13) if tall else QRectF(at - 6.5, tip - 19, 13, 14), 5, 5)
        q.setBrush(Qt.NoBrush); q.drawLine(*((QPointF(tip - 34, at - 5), QPointF(tip - 34, at + 5)) if tall else (QPointF(at - 5, tip - 34), QPointF(at + 5, tip - 34)))); q.end()


class LensCheck(QWidget):
    """Which window on the scanner is which camera: the owner covers the windows one at a time, along the scanner, and each view
    that loses its picture gets the next number, drawn on the live picture. Runs on a picture that is already live (the check's own): no camera opens.
    This widget is the two lines under the picture; `guide` (the moving drawing and the steps) goes beside it."""
    TILES = {2: ("left copy", "right copy"), 3: ("top copy", "bottom copy"), 4: ("top-left copy", "top-right copy", "bottom-left copy", "bottom-right copy")}
    GRID = {2: [[0, 1]], 3: [[0], [1]], 4: [[0, 1], [2, 3]]}
    STEPS = (("Hold it still", "pointed at something, like when you scan."),
             ("Cover one glass window", "with a fingertip or a coin. Start %(first)s. Keep it there until a number shows on the picture."),
             ("Then the next window", "%(next)s, one at a time. Click Done after the last one."))
    WORDS = {False: dict(first="at the left", next="to the right", order="left to right", turn="Scanner held upright? Turn the drawing."),
             True: dict(first="at the top", next="below it", order="top to bottom", turn="Scanner held flat? Turn the drawing.")}
    HINT = "Nothing happens at a window? Go on to the next one. A wrong number? Click Back and do it again."
    ORD = ("1st", "2nd", "3rd", "4th", "5th", "6th")
    HOLD = 0.8                                                                 # seconds a view must stay covered to count
    GONE, DIM, SEEN = 0.15, 0.3, 0.45                                          # how much of a view is left: lens covered (measured 0 to 0.05), the other views when the light is covered (0.05 to 0.25), clearly not covered
    NOTE = "If every view goes dark, that window is a light. That is normal. Go on to the next one."

    def __init__(self, dlg, on_done=None):
        super().__init__(); self.dlg = dlg; self.p = None; self.key = None; self.state = None; self.on_done = on_done; self.found = []; self.hit = None; self.frac = 0; self.tall = False; self.c = 2
        g = self.guide = QFrame(); g.setObjectName("lensStrip"); g.setStyleSheet("QFrame#lensStrip {background:%(raised)s;border:1px solid %(line)s;border-radius:10px;}" % T)
        col = QVBoxLayout(g); col.setContentsMargins(14, 10, 14, 12); col.setSpacing(8); self.step_w = []
        self.demo = LensDemo(); col.addWidget(self.demo, 0, Qt.AlignHCenter)
        self.turn = QPushButton(); self.turn.setFlat(True); self.turn.setCursor(Qt.PointingHandCursor); self.turn.clicked.connect(lambda: self.set_tall(not self.tall))
        self.turn.setStyleSheet("QPushButton {color:%(accent)s;font-size:13px;text-align:left;padding:0;border:none;background:transparent;} QPushButton:hover {text-decoration:underline;}" % T)
        col.addWidget(self.turn, 0, Qt.AlignLeft)
        for n, (title, info) in enumerate(self.STEPS):
            line = QHBoxLayout(); line.setSpacing(10); ic = QLabel(); ic.setStyleSheet("background:transparent"); line.addWidget(ic, 0, Qt.AlignTop)
            t = QLabel(); t.setWordWrap(True); t.setStyleSheet("font-size:14px;background:transparent"); line.addWidget(t, 1); col.addLayout(line); self.step_w.append((ic, t, title, info))
        line = QHBoxLayout(); line.setSpacing(10); ic = QLabel(); ic.setStyleSheet("background:transparent"); ic.setPixmap(badge_pix("i", ink=T["warn"], line=T["warn"])); line.addWidget(ic, 0, Qt.AlignTop)
        t = QLabel(self.NOTE); t.setWordWrap(True); t.setStyleSheet("font-size:13px;background:transparent;color:%s" % T["ink2"]); line.addWidget(t, 1); col.addSpacing(4); col.addLayout(line)
        self.say = QLabel(""); self.say.setWordWrap(True); self.say.setStyleSheet("font-size:15px;font-weight:600")
        self.res = QLabel(self.HINT); self.res.setWordWrap(True); self.res.setProperty("role", "hint")
        v = QVBoxLayout(self); v.setContentsMargins(0, 0, 0, 0); v.setSpacing(4); v.addWidget(self.say); v.addWidget(self.res)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed); g.hide(); self.set_tall(False)

    def setVisible(self, on): super().setVisible(on); self.guide.setVisible(on)

    def words(self): return self.WORDS[self.tall]

    def set_tall(self, tall):
        """Flat or tall: how the windows sit on this scanner. The drawing turns and the words follow (left to right, or top to bottom)."""
        self.tall = self.demo.tall = bool(tall); self.turn.setText("↻  " + self.words()["turn"]); self.demo.update()
        on, self.lit = getattr(self, "lit", 0) or 0, None; self.light(on)
        if self.state: self._say()

    def light(self, on):
        """Show where the owner is: steps before `on` are ticked, step `on` is lit, the rest wait."""
        if on == getattr(self, "lit", None): return
        self.lit = on
        for n, (ic, t, title, info) in enumerate(self.step_w):
            ic.setPixmap(badge_pix("✓", fill=T["kept"], ink=T["window"]) if n < on else badge_pix(str(n + 1), fill=T["accent"], ink=T["on_color"]) if n == on
                         else badge_pix(str(n + 1), ink=T["ink3"], line=T["ink3"]))
            info = (info % self.words()); info = info[0].upper() + info[1:]
            t.setText("<b style='color:%s'>%s</b><br><span style='color:%s;font-size:13px'>%s</span>" % (T["ink"] if n == on else T["ink3"] if n < on else T["ink2"], title,
                                                                                                      T["ink3"] if n < on else T["ink2"], info))

    @staticmethod
    def fits(lab):
        """A picture this check can use: infrared, 2 or 4 copies (one per lens)."""
        c = COPIES.index(lab["copies"]) if lab.get("copies") in COPIES else 0
        return c if c in (2, 3, 4) and (lab.get("what") or "").startswith("Black and white") else 0

    def attach(self, preview, key, c):
        self.p, self.key, self.c = preview, key, c
        self.state, self.t0, self.base, self.found, self.hold, self.calm, self.hit, self.frac, self.low = "base", time.time(), [], [], None, True, None, 0, [1.0] * len(self.TILES[c])
        self.res.setText(self.HINT); self._say(2)

    def stop(self): self.p = None

    def cameras(self): return [f for f in self.found if f != "every copy"]

    def number(self):
        """The camera number of each copy found so far (a lens can feed more than one copy)."""
        return {name: n + 1 for n, f in enumerate(self.cameras()) for name in f.split(" + ")}

    def tiles(self, img):
        lab = self.dlg.labels.get(self.key, {})
        if lab.get("unpack"): img = unpack(img, lab["unpack"])
        g = img.mean(axis=2) if img.ndim == 3 else img
        g = cv2.resize(g.astype(np.float32), (max(g.shape[1] // 4, 2), max(g.shape[0] // 4, 2)), interpolation=cv2.INTER_AREA); h, w = g.shape
        if self.c == 2: return [g[:, : w // 2], g[:, w // 2: w // 2 * 2]]
        if self.c == 3: return [g[: h // 2], g[h // 2: h // 2 * 2]]
        return [g[: h // 2, : w // 2], g[: h // 2, w // 2: w // 2 * 2], g[h // 2: h // 2 * 2, : w // 2], g[h // 2: h // 2 * 2, w // 2: w // 2 * 2]]

    @staticmethod
    def measure(t):
        """How much shape a copy shows, and how bright it is. A covered lens gives a flat picture: no shape, and most times dark."""
        return float(np.abs(cv2.Laplacian(np.ascontiguousarray(t), cv2.CV_32F)).mean()), float(t.mean())

    def left(self, k, m):
        """How much of copy k's calm picture is left (1 = all of it, 0 = nothing): the lower of its shape and its brightness, each only where the calm picture had some."""
        (d0, b0), (d, b) = self.ref[k], m
        return min(d / d0 if d0 >= 1.5 else 1.0, b / (b0 * 0.75) if b0 >= 12 else 1.0, 1.0)

    def tick(self):
        p = self.p
        if p is None or p.img is None or self.state not in ("base", "sweep"): return
        ms = [self.measure(t) for t in self.tiles(p.img)]; now = time.time()
        if self.state == "base":
            self.base.append(ms); wait = 2 - (now - self.t0)
            if wait > 0 or len(self.base) < 3: self._say(wait); return
            self.ref = [[float(np.median([b[k][j] for b in self.base[-5:]])) for j in (0, 1)] for k in range(len(ms))]
            self.live = [k for k, (d0, b0) in enumerate(self.ref) if d0 >= 1.5 or b0 >= 12]     # a copy that is black from the start can't tell us anything
            if not self.live or max(b for _d, b in ms) < 4: self._end("dark"); return            # nothing to see: don't make them wait
            self.state, self.t0 = "sweep", now; self._say(); return
        left = [self.left(k, m) for k, m in enumerate(ms)]; self.low = [min(a, b) for a, b in zip(self.low, left)]
        gone = [k for k in self.live if left[k] < self.GONE]; rest = [left[k] for k in self.live if k not in gone]
        if min(left[k] for k in self.live) >= self.SEEN:                        # nothing covered: follow the scene as it drifts (a hand is not a tripod)
            self.calm = True; self.ref = [[0.9 * r + 0.1 * v for r, v in zip(rk, mk)] for rk, mk in zip(self.ref, ms)]
        # a covered lens takes its own view (or views) away and leaves the others; a covered light (the laser) takes them all. Anything in between is a finger on its way: wait.
        hit = None if not gone else "every copy" if not rest or max(rest) < self.DIM else " + ".join(self.TILES[self.c][k] for k in gone) if min(rest) >= self.SEEN else None
        grace = bool(not hit and self.hold and now - self.hold[2] <= 0.35 and min(left[k] for k in self.live) < self.SEEN)   # one unsure frame does not start the wait again
        if grace: hit = self.hold[0]
        if hit and self.hold and hit == self.hold[0]:
            if not grace: self.hold[2] = now
            self.frac = min((now - self.hold[1]) / self.HOLD, 1.0)
            if self.frac >= 1 and not grace and hit not in self.cameras() and (self.calm or not self.found or self.found[-1] != hit):
                self.found.append(hit); self.calm = False; self.t0 = now
                if len(self.number()) >= len(self.live): self._end("done"); return   # every view has its window: nothing left to find
                if self.on_done: self.on_done(False)                          # something found: the button says Done
        else: self.hold, self.frac = ([hit, now, now] if hit else None), 0
        self.hit = hit; self._say()
        if now - self.t0 > 60: self._end("done")

    def _say(self, wait=0):
        """The one line that says what to do now, and the step that goes with it."""
        cams = self.cameras(); w = self.words(); done = self.hit and (self.hit in cams or (self.hit in self.found and not self.calm))
        if self.state == "base": text, on = "Step 1: hold the scanner still... %d" % max(int(np.ceil(wait)), 1), 0
        elif self.state == "dark": text, on = "The picture is too dark to see the windows. Click Next to go on.", 0
        elif self.state == "done":
            text = ("✓ All %d cameras found. Thank you. Click Next." % len(cams) if len(self.number()) >= len(getattr(self, "live", [0])) and cams else "Thank you. Click Next." if self.found
                    else "No change was seen. That is fine: click Next."); on = 3
        elif done and self.hit == "every copy": text, on = "\u2713 Light found. Take your finger off, then cover the next window %s." % w["next"], 2
        elif self.hit == "every copy": text, on = "Every view is going dark, so this window is a light. Keep your finger there...", 2 if self.found else 1
        elif done: text, on = "✓ Camera %d found. Take your finger off, then cover the next window %s." % (cams.index(self.hit) + 1, w["next"]), 2
        elif self.hit: text, on = "Seeing it. Keep your finger there...", 2 if self.found else 1
        elif self.found: text, on = "Step 3: cover the next window %s. Click Done after the last one." % w["next"], 2
        else: text, on = "Step 2: cover the first glass window %s with a fingertip, and hold." % w["first"], 1
        self.say.setText(text); self.light(on)

    def paint(self, pm, lab):
        """Draw what the check sees on the live picture: a frame and a filling bar on the view being covered, a number on each one found."""
        from PySide6.QtGui import QPainter, QColor, QPen, QFont
        from PySide6.QtCore import QRectF
        if self.state not in ("sweep", "done"): return
        grid = np.array(self.GRID[self.c])                                     # where each copy is on screen, after the owner's flip and turn
        if lab.get("mirror"): grid = grid[:, ::-1]
        if lab.get("turn"): grid = np.rot90(grid, -lab["turn"] // 90)
        rows, cols = grid.shape; W, H = pm.width() / cols, pm.height() / rows; num = self.number(); hit = (self.hit or "").split(" + ")
        q = QPainter(pm); q.setRenderHint(QPainter.Antialiasing); f = QFont(q.font()); f.setPixelSize(20); f.setBold(True); q.setFont(f)
        for r in range(rows):
            for c in range(cols):
                name = self.TILES[self.c][int(grid[r, c])]; box = QRectF(c * W, r * H, W, H).adjusted(3, 3, -3, -3)
                now = self.state == "sweep" and name in hit and self.frac > 0
                color = QColor(T["kept"] if name in num else T["accent"] if now else "#ffffff")
                if name not in num and not now: color.setAlpha(70)
                q.setPen(QPen(color, 3 if now or name in num else 1)); q.setBrush(Qt.NoBrush); q.drawRoundedRect(box, 6, 6)
                if now and name not in num:                                    # the bar fills while the finger stays
                    q.setPen(Qt.NoPen); q.setBrush(color); q.drawRoundedRect(QRectF(box.left() + 8, box.bottom() - 14, (box.width() - 16) * self.frac, 6), 3, 3)
                if name in num:
                    b = QRectF(box.left() + 10, box.top() + 10, 34, 34); q.setPen(Qt.NoPen); q.setBrush(QColor(T["kept"])); q.drawEllipse(b)
                    q.setPen(QColor(T["window"])); q.drawText(b, Qt.AlignCenter, str(num[name]))
        if self.state == "sweep" and self.hit == "every copy" and self.frac > 0:      # a light: one frame around everything, and its name in the middle
            box = QRectF(0, 0, pm.width(), pm.height()).adjusted(2, 2, -2, -2); q.setPen(QPen(QColor(T["warn"]), 4)); q.setBrush(Qt.NoBrush); q.drawRoundedRect(box, 8, 8)
            text = "\u2713 A light" if self.frac >= 1 else "A light?"; tag = QRectF(0, 0, q.fontMetrics().horizontalAdvance(text) + 36, 44); tag.moveCenter(box.center())
            q.setPen(Qt.NoPen); q.setBrush(QColor(T["warn"])); q.drawRoundedRect(tag, 22, 22)
            if self.frac < 1: q.drawRoundedRect(QRectF(box.left() + 12, box.bottom() - 18, (box.width() - 24) * self.frac, 6), 3, 3)
            q.setPen(QColor(T["window"])); q.drawText(tag, Qt.AlignCenter, text)
        q.end()

    def _end(self, state):
        self.state = state; self.hit = None; self._say(); cams = self.cameras(); order = self.words()["order"]
        if self.found: self.res.setText("On the scanner, %s: " % order + ", ".join("a light" if f == "every copy" else "camera %d" % (cams.index(f) + 1) for f in self.found) + ".")
        self.dlg.lens = dict(order=self.found or (["picture too dark"] if state == "dark" else ["no change seen"]), picture=self.key, along=order,
                             lowest=[round(x, 2) for x in getattr(self, "low", [])])
        if self.on_done: self.on_done(True)

    def report(self):
        l = getattr(self.dlg, "lens", None)
        if not l: return []
        return ["", "Lens check (windows on the front covered one at a time, %s, in %s as the camera sends it; windows where nothing changed are not listed):" % (l.get("along", "left to right"), l["picture"]),
                "  " + ", ".join("%s window: %s" % (self.ORD[i] if i < len(self.ORD) else "%dth" % (i + 1), f) for i, f in enumerate(l.get("order", [])))]


VERDICTS = {   # level: (icon, color, background, heading) for the box on the done page
    "supported": ("shield", "kept", "#1c2e22", "PointYoink supports this scanner"),
    "promising": ("bolt", "accent", "#1b2636", "This looks promising"),
    "capture": ("screen", "warn", "#3a2f17", "It needs one more thing: a Windows capture"),
    "files": ("folder", "accent", "#1b2636", "It can share its files"),
    "nothing": ("help", "ink2", "", "Nothing to test was found"),
}


class Guided(QWidget):
    """The check one step at a time, for people who just want to be told what to do. Fills the same results as All at once."""
    def __init__(self, dlg):
        super().__init__(); self.dlg = dlg; self.items = []; self.i = -1; self.p = None
        self.title = QLabel(); self.title.setStyleSheet("font-size:22px;font-weight:600"); self.text = QLabel(); self.text.setWordWrap(True); self.text.setStyleSheet("font-size:14px;color:%s" % T["ink2"])
        self.view = ZoomView(""); self.view.setAlignment(Qt.AlignCenter); self.view.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored); self.view.setMinimumSize(360, 260); self.view.setToolTip("")   # the zoom row says it; a tip here covered the answers
        self.view.setStyleSheet("background:%s;color:%s;border-radius:8px" % (T["well"], T["ink3"]))
        self.live = QLabel(); self.live.setStyleSheet("font-size:14px")
        self.flow = Flow(dlg, self)
        self.t_rotate = QPushButton("\u27f3 Rotate"); self.t_raw = QPushButton("Raw camera data"); self.t_one = QPushButton("One copy, big"); self.t_tall = QPushButton("Stretch \u00d72")
        tqss = "QPushButton {padding:4px 10px;} QPushButton:checked {background:%(accent)s;color:%(on_color)s;}" % T
        for b in (self.t_raw, self.t_one, self.t_tall): b.setCheckable(True)
        for b in (self.t_rotate, self.t_raw, self.t_one, self.t_tall): b.setStyleSheet(tqss)
        self.t_rotate.clicked.connect(self._rotate); self.t_raw.toggled.connect(lambda on: self.set_raw(on, from_tool=True))
        self.t_one.toggled.connect(lambda on: self.p and self.dlg.labels.setdefault(self.p.key, new_label()).update(one_copy=on))
        self.t_tall.toggled.connect(lambda on: self.p and self.dlg.labels.setdefault(self.p.key, new_label()).update(tall=on))
        # first page: what scanner, which mode
        self.mode_box = QWidget(); mv = QVBoxLayout(self.mode_box); mv.setContentsMargins(0, 8, 0, 0); mv.setSpacing(6); self.mode_grp = QButtonGroup(self)
        self.model = QLineEdit(); self.model.setPlaceholderText("Brand and model, for example Revopoint RANGE 2")
        self.model.setMinimumHeight(38); self.model.textChanged.connect(lambda t: self.dlg.answers.update(model=t.strip()))
        self.mode_change = QPushButton(); self.mode_change.setCursor(Qt.PointingHandCursor)
        self.mode_change.setStyleSheet("QPushButton {color:%(ink)s;background:%(raised)s;border:1px solid %(line)s;border-radius:11px;padding:2px 10px;font-size:12px;}"
                                       "QPushButton:hover {border-color:%(accent)s;}" % T)
        self.mode_change.clicked.connect(self._toggle_modes)
        self.mode_pick = QWidget(); pv = QVBoxLayout(self.mode_pick); pv.setContentsMargins(0, 0, 0, 0); pv.setSpacing(6); mv.addWidget(self.mode_pick)
        mv.addSpacing(6); self.steps_box = next_steps(); mv.addWidget(self.steps_box, 1)
        mq = QLabel("How is it connected right now?"); mq.setStyleSheet("font-size:15px;font-weight:600"); pv.addWidget(mq)
        mg = QGridLayout(); mg.setSpacing(8)
        for n, (icon, title, info) in enumerate(MODES):
            r = mode_card(icon, title, info); self.mode_grp.addButton(r)
            if icon == "help": r.setMinimumHeight(52); mg.addWidget(r, n // 2, 0)
            else: mg.addWidget(r, n // 2, n % 2)
        other = QLineEdit(); other.setPlaceholderText("Something else? Type it here"); other.setMinimumHeight(52); mg.addWidget(other, len(MODES) // 2, 1)
        self.mode_user = False; other.textEdited.connect(lambda t: (setattr(self, "mode_user", True), self.mode_grp.setExclusive(False), [b.setChecked(False) for b in self.mode_grp.buttons()],
                                            self.mode_grp.setExclusive(True), self.dlg.answers.update(mode=("Other: " + t.strip()) if t.strip() else "")))
        mg.setColumnStretch(0, 1); mg.setColumnStretch(1, 1); pv.addLayout(mg)
        self.mode_grp.setExclusive(True); self.mode_grp.buttonClicked.connect(lambda b: (setattr(self, "mode_user", True), self.dlg.answers.update(mode=b.property("answer"))))
        self.extra = QPushButton(); self.extra.clicked.connect(self._extra)
        self.guide2 = QPushButton("Windows capture guide"); self.guide2.clicked.connect(lambda: self.dlg._guide()); self.guide2.hide()
        self.record2 = QPushButton("Record"); self.record2.clicked.connect(self.dlg.record)
        self.back = QPushButton("Back"); self.back.clicked.connect(lambda: (self.pages()[self.i] == "check" and self.auto.back()) or self.go(self.i - 1)); self.next = QPushButton("Next"); self.next.clicked.connect(lambda: self.go(self.i + 1))
        self.next.setStyleSheet("QPushButton {background:%(accent)s;color:%(on_color)s;font-weight:600;} QPushButton:disabled {background:%(raised)s;color:%(ink3)s;}" % T)
        self.count = QLabel(); self.count.setProperty("role", "hint")
        self.found = QFrame(); self.found.setObjectName("found"); self.found.hide()
        self.found.setStyleSheet("QFrame#found {background:#1c2e22;border:1px solid %s;border-radius:12px;} QLabel {background:transparent;}" % T["kept"])
        fh = QHBoxLayout(self.found); fh.setContentsMargins(18, 16, 18, 16); fh.setSpacing(18)
        fic = QLabel(); fic.setPixmap(icon_pix("scanner", 64, T["kept"])); fic.setAlignment(Qt.AlignTop); fh.addWidget(fic)
        fv = QVBoxLayout(); fv.setSpacing(6); fh.addLayout(fv, 1)
        ok = QLabel("\u2714  We found your scanner"); ok.setStyleSheet("font-size:13px;font-weight:600;color:%s" % T["kept"]); fv.addWidget(ok)
        self.found_name = QLabel(); self.found_name.setStyleSheet("font-size:20px;font-weight:700"); fv.addWidget(self.found_name)
        chips = QHBoxLayout(); chips.setSpacing(6); self.found_types = QLabel()
        self.found_types.setStyleSheet("color:%(ink)s;background:%(raised)s;border:1px solid %(line)s;border-radius:11px;padding:2px 10px;font-size:12px" % T)
        self.ports_b = QPushButton("Test USB ports"); self.ports_b.setCursor(Qt.PointingHandCursor); self.ports_b.setStyleSheet(self.mode_change.styleSheet())
        self.ports_b.clicked.connect(self.dlg.port_check)
        self.record_b = QPushButton(); self.record_b.setCursor(Qt.PointingHandCursor); self.record_b.setToolTip(RECORD_TIP); self.record_b.clicked.connect(self.dlg.record); self.record_b.hide()
        self.record_b.setStyleSheet("QPushButton {color:%(on_color)s;background:%(accent)s;border:0;border-radius:11px;padding:3px 12px;font-size:12px;font-weight:600;} QPushButton:hover {background:%(accent_hi)s;}" % T)
        self.found_fw = QLabel(); self.found_fw.setStyleSheet(self.found_types.styleSheet()); self.found_fw.hide()      # the firmware the scanner itself reports (2026-12-03: "i dont see where version is")
        self.found_fw.setToolTip("Read from the scanner's camera. It goes in the report.")
        chips.addWidget(self.found_types); chips.addWidget(self.found_fw); chips.addWidget(self.mode_change); chips.addWidget(self.ports_b); chips.addWidget(self.record_b); chips.addStretch(1); fv.addLayout(chips)
        self.found_warn = QLabel(); self.found_warn.setWordWrap(True); self.found_warn.setStyleSheet("font-size:13px;color:%s" % T["ink2"]); fv.addWidget(self.found_warn)
        fv.addSpacing(6); nq = QLabel("What is the name of this scanner?"); nq.setStyleSheet("font-size:15px;font-weight:600"); fv.addWidget(nq)
        fv.addWidget(self.model)
        hint = QLabel("Look at the label on the bottom of the scanner, or on its box. The name above is only what it tells the PC.")
        hint.setWordWrap(True); hint.setStyleSheet("font-size:12px;color:%s" % T["ink2"]); fv.addWidget(hint)
        self.prog = []; prow = QHBoxLayout(); prow.setSpacing(6); prow.addStretch(1)
        for name in ("Plug in", "Camera views", "Button", "About your scanner", "Done"):
            l = QLabel(name); l.setAlignment(Qt.AlignCenter); l.setMinimumWidth(120); prow.addWidget(l); self.prog.append(l)
        prow.addStretch(1)
        for b in (self.back, self.next, self.extra, self.guide2, self.record2): b.setMinimumHeight(38); b.setMinimumWidth(110)
        self.wait = QLabel("Looking for your scanner..."); self.wait.setProperty("role", "hint"); self.wait.hide()
        nav = QHBoxLayout(); nav.addWidget(self.count); nav.addWidget(self.wait); nav.addStretch(1); nav.addWidget(self.back); nav.addWidget(self.next)
        self.card = QWidget(); self.card.setObjectName("GuideCard")
        self.card.setStyleSheet("QWidget#GuideCard {background:%s;border:1px solid %s;border-radius:12px;}" % (T["window"], T["line"]))
        cv = QVBoxLayout(self.card); cv.setContentsMargins(24, 20, 24, 18); cv.setSpacing(10)
        self.split = QWidget(); sp = QHBoxLayout(self.split); sp.setContentsMargins(0, 0, 0, 0); sp.setSpacing(14)
        self.live.setWordWrap(True)
        tools = QHBoxLayout(); tools.setSpacing(6)
        for b in (self.t_rotate, self.t_raw, self.t_one, self.t_tall): b.setMinimumHeight(34); tools.addWidget(b)
        tools.addStretch(1)
        zrow = QHBoxLayout(); zrow.addWidget(zoom_bar(self.view, lambda z: self.p and self.dlg.labels.setdefault(self.p.key, new_label()).update(zoom=max(z, self.dlg.labels.get(self.p.key, {}).get("zoom", 1.0))))); zrow.addStretch(1)
        lv = QVBoxLayout(); lv.setSpacing(6); lv.addWidget(self.view, 1); lv.addWidget(self.live); lv.addLayout(tools); lv.addLayout(zrow)
        self.flow.setFixedWidth(420); sp.addLayout(lv, 1); sp.addWidget(self.flow)                          # picture left, one question at a time right
        cv.addWidget(self.title); cv.addWidget(self.text); cv.addWidget(self.found); cv.addWidget(self.mode_box); cv.addWidget(self.split, 1)
        self.pager = Pager(dlg, lambda d: self.go(self.i + d)); cv.addWidget(self.pager, 1)
        self.auto = AutoCheck(dlg, self); cv.addWidget(self.auto, 1)
        self.done_box = QWidget(); dh = QHBoxLayout(self.done_box); dh.setContentsMargins(0, 4, 0, 0); dh.setSpacing(16); dl = QVBoxLayout(); dl.setSpacing(8); dh.addLayout(dl, 1)
        self.verdict = QFrame(); self.verdict.setObjectName("verdict"); vh = QHBoxLayout(self.verdict); vh.setContentsMargins(18, 16, 18, 16); vh.setSpacing(16)
        self.v_icon = QLabel(); self.v_icon.setAlignment(Qt.AlignTop); vh.addWidget(self.v_icon); vv = QVBoxLayout(); vv.setSpacing(4); vh.addLayout(vv, 1)
        self.v_kind = QLabel("What we found"); vv.addWidget(self.v_kind)
        self.v_head = QLabel(); self.v_head.setWordWrap(True); self.v_head.setStyleSheet("font-size:20px;font-weight:700"); vv.addWidget(self.v_head)
        self.v_text = QLabel(); self.v_text.setWordWrap(True); self.v_text.setStyleSheet("font-size:14px"); vv.addWidget(self.v_text)
        dl.addWidget(self.verdict); dl.addSpacing(4); nq = QLabel("What to do next"); nq.setStyleSheet("font-size:15px;font-weight:600"); dl.addWidget(nq)
        self.todo = []
        for n, (title, info, btn) in enumerate((("Save the report", "It saves two small files on this computer. Serial numbers are hidden.", self.extra),
                                                ("Send it to us", "Look at the files first, then send both. Nothing is sent by itself.", None),
                                                ("Make a Windows capture", "The guide shows how, and where to look for calibration files (a big help).", self.guide2),
                                                ("Record its app on this computer", "If it runs here, for example with Wine. No Windows PC needed.", self.record2)), 1):
            r = QFrame(); r.setObjectName("todoRow"); r.setStyleSheet(CARD % "todoRow"); rh = QHBoxLayout(r); rh.setContentsMargins(14, 6, 14, 6); rh.setSpacing(12)
            num = QLabel(); num.setPixmap(badge_pix(str(n), 28, fill=T["accent"], ink=T["on_color"])); rh.addWidget(num)
            t = QLabel("<b>%s</b><br><span style='color:%s;font-size:13px'>%s</span>" % (title, T["ink2"], info)); t.setWordWrap(True); t.setStyleSheet("font-size:15px"); rh.addWidget(t, 1)
            if btn: btn.setMinimumWidth(190); rh.addWidget(btn)
            dl.addWidget(r); self.todo.append((r, num, t))
        self.saved_l = QLabel(); self.saved_l.setWordWrap(True); self.saved_l.setStyleSheet("font-size:13px;color:%s" % T["kept"]); self.saved_l.hide(); dl.addWidget(self.saved_l); dl.addStretch(1)
        self.in_report = StepList(lambda n: self.go(self.pages().index(("check", "button", "about")[n]) if ("check", "button", "about")[n] in self.pages() else self.i))
        side = QFrame(); side.setObjectName("repCard"); side.setStyleSheet(CARD % "repCard"); side.setFixedWidth(330)
        sv = QVBoxLayout(side); sv.setContentsMargins(12, 10, 12, 10); sv.setSpacing(8); st = QLabel("In your report"); st.setStyleSheet("font-size:14px;font-weight:600")
        stip = QLabel("Skipped something? Click a row to go back to it."); stip.setWordWrap(True); stip.setStyleSheet("font-size:12px;color:%s" % T["ink3"])
        sv.addWidget(st); sv.addWidget(self.in_report); sv.addWidget(stip); dv = QVBoxLayout(); dv.addWidget(side); dv.addStretch(1); dh.addLayout(dv)
        cv.addWidget(self.done_box, 1)
        self.lens = LensCheck(dlg)                                          # its report; the steps run inside the check
        self.fill = QWidget(); cv.addWidget(self.fill, 1); cv.addLayout(nav)          # pushes the nav to the bottom when there is no picture
        row = QHBoxLayout(); row.setContentsMargins(12, 0, 12, 12); row.addWidget(self.card, 1)
        v = QVBoxLayout(self); v.setContentsMargins(0, 6, 0, 0); v.addLayout(prow); v.addSpacing(8); v.addLayout(row, 1)
        self.t = QTimer(self); self.t.timeout.connect(self._tick); self.t.start(100)

    def pages(self):
        off = [k for k, (_c, _l, d) in enumerate(self.items) if self.dlg.labels.get("%s %s %s" % d, {}).get("review") == "off"]
        return ["plug"] + (["check"] if self.items else []) + ["stream:%d" % k for k in off]  + ["button", "about", "done"]

    def refresh(self):
        self.go(max(0, self.i))

    def _streams(self):
        out = []; tree = self.dlg.tree
        for i in range(tree.topLevelItemCount()):
            top = tree.topLevelItem(i)
            for k in range(top.childCount()):
                it = top.child(k); out.append((top.text(0), it.text(0), it.data(0, Qt.UserRole)))
        return out

    def leave(self):
        self.auto.stop(); self.lens.stop()
        if self.p:
            key = self.p.key; self.p.quit = True; self.p.join(3); self.dlg.sizes.setdefault(key, {}).update(self.p.sizes); self.dlg.mark_seen(key, self.p.notes, self.p.frames)
            if self.p.frames: self.dlg.streams[key] = dict(self.p.notes, fps=round(self.p.fps, 1), frames=self.p.frames)
            elif self.p.error: self.dlg.streams[key] = dict(kind="", error=self.p.error)
        self.p = None

    def go(self, i):
        self.leave(); pages = self.pages(); i = max(0, min(i, len(pages) - 1)); self.i = i; page = pages[i]
        show_mode = show_view = show_auto = False; self.extra.hide(); self.back.setEnabled(i > 0); self.next.setEnabled(True)
        self.count.setText("Picture %d of %d" % (int(page.split(":")[1]) + 1, len(self.items)) if page.startswith("stream:") else "")
        if page == "plug":
            self.title.setText("Plug in your scanner")
            self.text.setText("Connect it with its USB cable and turn it on. If the scanner asks how to connect (PC mode, camera mode, USB mode), pick one on the scanner. "
                              "It shows up here by itself.")
            show_mode = True
            if self.model.text().strip() != self.dlg.answers.get("model", ""): self.model.setText(self.dlg.answers.get("model", ""))
        elif page == "check":
            self.title.setText("Checking every picture"); show_auto = True
            self.text.setText("Point the scanner at something with detail, not at people. PointYoink opens each camera view and asks you to check it.")
            self.items = self._streams() or self.items; self.auto.start()
        elif page.startswith("stream:"):
            cam, label, data = self.items[int(page.split(":")[1])]; key = "%s %s %s" % data
            lab = self.dlg.labels.get(key, {})
            if lab.get("auto") and not lab.get("seen_q"):                     # something was off: start its questions afresh
                self.dlg.labels[key] = dict(new_label(), review="off", auto=lab["auto"], seen_q=True)
            self.title.setText("%s: %s" % (cam, label)); show_view = True
            self.text.setText("Answer the questions on the right: click an answer and the next question comes up.")
            self.view.setText("Opening..."); self.live.setText(""); self.view.set_zoom(1.0)
            self.p = Preview(*data); self.p.key = key; self.p.as_bytes = bool(self.dlg.labels.get(key, {}).get("raw")); self.p.start()
            self.flow.bind(key, data[1]); self.sync_tools()
        elif page == "button":
            self.title.setText("The button on the scanner"); w = getattr(self.dlg, "watch", None)
            self.text.setText("If your scanner has a button, press it now. PointYoink only listens." if w and w.fds else "This PC can't listen for the button (no permission), so just tell us.")
            self.pager.start(BUTTON_QS, at_end=getattr(self, "_from", 0) > i)
        elif page == "about":
            self.title.setText("About your scanner")
            self.text.setText("A few things only you know. Skip what you don't know.")
            self.pager.start([q for q in FORM if q[0] not in ("model", "mode", "button_does")], at_end=getattr(self, "_from", 0) > i)
        else:
            self.title.setText("Done: save the report")
            level, text = self.dlg.assess()
            more = "\n\nNext: save the report and send it to us." + ("\nThis scanner needs a Windows capture. The Windows capture guide button below shows how. It also shows where to look for calibration files (optional, but a big help)." if level == "capture" else "")
            self.guide2.setVisible(level == "capture")
            n_pics = sum(1 for _c, _l, data in self.items if self.dlg.labels.get("%s %s %s" % data, {}).get("review") in ("ok", "off"))
            keys = {q[0] for q in FORM + BUTTON_QS if self.dlg.answers.get(q[0])} - ({"mode"} if not self.mode_user else set())
            more += "\n\nYou checked %d of %d camera views and answered %d question%s about the scanner. Back goes to anything you skipped." % (
                n_pics, len(self.items), len(keys), "" if len(keys) == 1 else "s")
            self.done_text = (text + more).strip(); self.text.setText(self.done_text); self.extra.setText("Save report"); self.extra.show(); self.next.setEnabled(False); self.next.hide()
            icon, col, bg, head = VERDICTS.get(level, VERDICTS["nothing"]); col = T.get(col, col)
            self.verdict.setStyleSheet("QFrame#verdict {background:%s;border:1px solid %s;border-radius:12px;} QLabel {background:transparent;}" % (bg or T["panel"], col))
            self.v_icon.setPixmap(icon_pix(icon, 56, col)); self.v_kind.setStyleSheet("font-size:13px;font-weight:600;color:%s" % col); self.v_head.setText(head); self.v_text.setText(text)
            rec = self.dlg.can_record(); self.todo[2][0].setVisible(level == "capture"); self.todo[3][0].setVisible(rec); self.show_saved("")
            self.record2.setText("Record " + usb_record.app_name(self.dlg.pick)); self.todo[3][1].setPixmap(badge_pix("4" if level == "capture" else "3", 28, fill=T["accent"], ink=T["on_color"]))
            n_about = [q[0] for q in FORM if q[0] not in ("model", "mode", "button_does") and not (q[0] == "wifi" and "Wi-Fi" not in (self.dlg.answers.get("connect") or []))]; got = sum(1 for k in n_about if self.dlg.answers.get(k)); hb = self.dlg.answers.get("has_button")
            self.in_report.set_rows([("done" if self.items and n_pics == len(self.items) else "off" if n_pics else "todo", "Camera views", "%d of %d checked" % (n_pics, len(self.items))),
                                     ("done" if hb else "todo", "Button", ("Has a button: %s" % hb.lower()) if hb else "Not answered"),
                                     ("done" if got else "todo", "About your scanner", "%d of %d questions answered" % (got, len(n_about)))])
            self.extra.setStyleSheet("QPushButton {background:%(accent)s;color:%(on_color)s;font-weight:600;}" % T)
        asks = page in ("button", "about"); self._from = i
        if page != "done": self.extra.setStyleSheet(""); self.guide2.hide()
        if page != "plug": self.wait.hide()
        self.mode_box.setVisible(show_mode); self.split.setVisible(show_view); self.pager.setVisible(asks); self.auto.setVisible(show_auto)
        self.done_box.setVisible(page == "done"); self.text.setVisible(page != "done")
        self.fill.setVisible(not show_view and not asks and not show_auto and page != "done")
        self.back.setVisible(not show_view and not asks); self.next.setVisible(not show_view and not asks and not show_auto and page != "done")                 # picture pages move on from the questions themselves
        self.found.setVisible(page == "plug" and bool(self.dlg.pick))
        sec = 0 if page == "plug" else 1 if page.startswith("stream:") or page == "check" else {"button": 2, "about": 3}.get(page, 4)
        for n, l in enumerate(self.prog):
            on, done = n == sec, n < sec
            l.setText(("✔ " if done else "") + l.text().lstrip("✔ "))
            l.setStyleSheet("padding:6px 12px;border-radius:14px;font-weight:%s;background:%s;color:%s" % (
                "600" if on else "400", T["accent"] if on else (T["raised"] if done else "transparent"), T["on_color"] if on else (T["kept"] if done else T["ink3"])))
        if page == "plug": self.next.setEnabled(self._plug_ok())
        self.next.setText("Start picture test  \u2192" if page == "plug" and self.items else "Next")

    def show_saved(self, msg):
        """The done page after a save: step 1 gets its tick, and the line under the steps says where the files went."""
        ok = bool(msg) and getattr(self.dlg, "saved", False) and msg.startswith("Saved")
        self.todo[0][1].setPixmap(badge_pix("\u2714", 28, fill=T["kept"], ink=T["on_color"]) if ok else badge_pix("1", 28, fill=T["accent"], ink=T["on_color"]))
        self.saved_l.setText(("\u2714  " if ok else "") + msg); self.saved_l.setStyleSheet("font-size:13px;color:%s" % (T["kept"] if ok else T["warn"])); self.saved_l.setVisible(bool(msg))

    def _toggle_modes(self):
        """Open or close the connection cards and the step strip in one go, so the page changes once and does not jump."""
        self.mode_change.setProperty("opened", True); self.setUpdatesEnabled(False)
        opening = self.mode_pick.isHidden()
        for w in self.steps_box.strip: w.setVisible(not opening)
        self.mode_pick.setVisible(opening); self.setUpdatesEnabled(True)

    def _plug_ok(self):
        """Next on the first page: a scanner was found, and the person said how it is connected."""
        return bool(self.dlg.pick) and bool(self.dlg.answers.get("mode"))      # Wi-Fi only: the wait line says it needs USB

    def has_next_picture(self):
        return self.pages()[self.i + 1].startswith("stream:") if self.i + 1 < len(self.pages()) else False

    def next_picture(self):
        self.go(self.i + 1)

    def set_raw(self, on, from_tool=False):
        if not self.p: return
        lab = self.dlg.labels.setdefault(self.p.key, new_label()); lab["raw"] = on; self.p.as_bytes = on
        if from_tool and on and not lab.get("raw_decided"): lab["raw_decided"] = "Yes, show me"
        self.sync_tools()
        if from_tool: self.flow.show_step()                                    # the questions follow (the raw question appears)

    def sync_tools(self):
        lab = self.dlg.labels.get(self.p.key, {}) if self.p else {}
        for b, k in ((self.t_raw, "raw"), (self.t_one, "one_copy"), (self.t_tall, "tall")): b.blockSignals(True); b.setChecked(bool(lab.get(k))); b.blockSignals(False)
        c = COPIES.index(lab["copies"]) if lab.get("copies") in COPIES else 0
        self.t_one.setEnabled(2 <= c <= 4)

    def _rotate(self):
        if self.p: lab = self.dlg.labels.setdefault(self.p.key, new_label()); lab["turn"] = (lab.get("turn", 0) + 90) % 360

    def _extra(self):
        page = self.pages()[self.i]
        if page == "done": self.dlg._save()

    def _tick(self):
        if self.dlg.modes.currentWidget() is not self: return
        page = self.pages()[self.i] if self.i >= 0 else ""
        if page == "check": self.auto.tick(); return
        if page == "lens": self.lens.tick(); return
        if page == "plug":
            found = self.dlg.pick; self.next.setEnabled(self._plug_ok())
            self.next.setToolTip("" if self._plug_ok() or not found else "Pick how it's connected (or type it) first")
            if found:
                items = self._streams()
                if [x[2] for x in items] != [x[2] for x in self.items]: self.items = items
                warn = "".join("<br>\u26a0 " + w for w in getattr(self.dlg, "det", {}).get("warnings", []))
                try: slow = float(found.get("speed") or 480) < 480
                except ValueError: slow = False
                if slow: warn += "<br>\u26a0 This port is slow (%s Mb/s, USB 1). Pictures may not come through: try another port, or click Test USB ports." % found["speed"]
                guess = guess_mode(found, len(self.items), self.dlg.mtp[1])
                if guess and not self.mode_user and self.dlg.answers.get("mode") != guess:      # picked for them; a click changes it
                    for b in self.mode_grp.buttons(): b.setChecked(b.property("answer") == guess)
                    self.dlg.answers["mode"] = guess; self.next.setEnabled(self._plug_ok())
                if guess and not self.mode_user and not self.mode_pick.isHidden() and not self.mode_change.property("opened"): self.mode_pick.hide()
                mode = self.dlg.answers.get("mode") or "Not picked yet"; short = {MODES[0][1]: "USB", MODES[1][1]: "PC mode"}.get(mode, mode[7:] if mode.startswith("Other: ") else mode)
                self.mode_change.setText("%s %s  \u00b7  change" % ("\u2714" if self.dlg.answers.get("mode") else "?", short))
                self.found_name.setText("%s %s" % (found["maker"], found["name"]))
                self.found_types.setText("%d camera view%s to try" % (len(self.items), "" if len(self.items) == 1 else "s"))
                fw = ((getattr(self.dlg, "det", None) or {}).get("firmware") or "").split("|")[0]
                self.found_fw.setText("Camera firmware %s" % fw); self.found_fw.setVisible(bool(fw))
                self.record_b.setText("Record " + usb_record.app_name(found)); self.record_b.setVisible(self.dlg.can_record())
                self.found_warn.setText(warn[4:]); self.found_warn.setVisible(bool(warn)); self.found.show()
                self.next.setText("Start picture test  \u2192" if self.items else "Next")
            else: self.found.hide()
            self.wait.setText("This test needs USB. Plug the scanner in with a USB cable." if "Wi-Fi" in self.dlg.answers.get("mode", "") else "Looking for your scanner...")
            self.wait.setVisible(not found)
            for w in self.steps_box.strip: w.setVisible(self.mode_pick.isHidden() or not found)       # room for the connection cards; the tips stay
            return
        if page == "button":
            w = getattr(self.dlg, "watch", None)
            if w and w.seen: self.text.setText("✔ Button press seen: %s" % "; ".join(w.seen[-3:])); self.dlg.answers.setdefault("has_button", "Yes")
            return
        p = self.p
        if not p: return
        if p.error and not p.frames: self.view.setText("No picture from this one (it may be busy or empty). That is useful to know too. Click Next."); return
        if p.img is not None:
            lab = self.dlg.labels.setdefault(p.key, new_label()); self.view.show_img(shape(p.img, lab))
            if p.motion > 1.5: lab["live"] = True
            t, c = live_text(lab); self.live.setText(t); self.live.setStyleSheet("font-size:14px;color:%s" % c)
            self.flow.tick(p)


class ScannerTest(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent); self.setWindowTitle("Test a scanner"); self.resize(1100, 720); self.t_open = time.time()
        self.devs = None; self.pick = None; self.cam_no = {}; self.labels = {}; self.previews = {}; self.tile_w = {}; self.big = {}; self.raw_try = {}
        self.streams = {}; self.mtp = (None, []); self.answers = {}; self.selected = None; self.sizes = {}
        self.guide_b = QPushButton("Windows capture guide"); self.guide_b.clicked.connect(self._guide)
        self.guide_b.setToolTip("How to record what the scanner's own Windows app sends it (needed when no depth comes out here)")
        self.record_b = QPushButton("Record Revo Scan"); self.record_b.setToolTip(RECORD_TIP); self.record_b.clicked.connect(self.record); self.record_b.hide()
        self.steps = []; steps_row = QHBoxLayout(); steps_row.setSpacing(10)
        for n, (head, sub) in enumerate((("Plug in your scanner", "in its PC, camera or USB mode"), ("Try each camera view", "tick it, wave a hand, answer on the right"),
                                         ("About your scanner", "a few questions only you can answer"), ("Save the report", "then send it to us")), 1):
            lab = QLabel(); lab.setWordWrap(True); lab.setMinimumHeight(58); steps_row.addWidget(lab, 1); self.steps.append((lab, n, head, sub))
        intro = QHBoxLayout(); intro.setSpacing(8); ic = QLabel(); ic.setPixmap(icon_pix("shield", 18, T["kept"])); intro.addWidget(ic)
        il = QLabel("This only looks at the scanner. It changes nothing on it. Nothing is sent unless you send the report yourself."); il.setProperty("role", "hint"); intro.addWidget(il, 1)
        self.setStyleSheet(("QDialog {background:%(panel)s;} QLabel {color:%(ink)s;} QLabel[role='hint'] {color:%(ink2)s;} QLabel[role='head'] {color:%(ink2)s;font-weight:600;}"
                            "QListWidget {background:%(well)s;color:%(ink)s;border:1px solid %(line)s;border-radius:8px;padding:4px;} QListWidget::item {padding:8px;border-radius:6px;}"
                            "QListWidget::item:selected {background:%(raised_hi)s;color:%(ink)s;}"
                            "QPlainTextEdit {background:%(well)s;color:%(ink)s;border:1px solid %(line)s;border-radius:8px;}"
                            "QLineEdit, QSpinBox {background:%(well)s;color:%(ink)s;border:1px solid %(line)s;border-radius:6px;padding:5px 8px;}"
                            "QLineEdit:focus, QSpinBox:focus {border-color:%(accent)s;}"
                            # the app's one scroll bar (theme.SCROLLBAR_QSS): this window had its own, darker and rounder
                            "QScrollBar:vertical {background:transparent;width:14px;margin:2px 4px;border:none;} QScrollBar::handle:vertical {background:#4b5663;border-radius:3px;min-height:30px;}"
                            "QScrollBar::handle:vertical:hover {background:#5b6673;}"
                            "QScrollBar:horizontal {background:transparent;height:14px;margin:4px 2px;border:none;} QScrollBar::handle:horizontal {background:#4b5663;border-radius:3px;min-width:30px;}"
                            "QScrollBar::handle:horizontal:hover {background:#5b6673;}"
                            "QScrollBar::add-line, QScrollBar::sub-line {height:0;width:0;} QScrollBar::add-page, QScrollBar::sub-page {background:transparent;}"
                            "QSpinBox {padding-right:22px;} QSpinBox::up-button, QSpinBox::down-button {subcontrol-origin:border;width:20px;background:%(raised)s;border-left:1px solid %(line)s;}"
                            "QSpinBox::up-button {subcontrol-position:top right;border-top-right-radius:6px;} QSpinBox::down-button {subcontrol-position:bottom right;border-bottom-right-radius:6px;}"
                            "QSpinBox::up-button:hover, QSpinBox::down-button:hover {background:%(raised_hi)s;}"
                            "QSpinBox::up-arrow {image:url(%(assets)s/input-up.svg);width:10px;height:8px;}"
                            "QSpinBox::down-arrow {image:url(%(assets)s/input-down.svg);width:10px;height:8px;}"
                            "QRadioButton {color:%(ink)s;spacing:8px;} QRadioButton::indicator {width:14px;height:14px;border:1px solid %(ink2)s;border-radius:8px;background:%(raised)s;}"
                            "QRadioButton::indicator:checked {background:%(accent)s;border-color:%(accent)s;}"
                            "QComboBox {background:%(raised)s;color:%(ink)s;border:1px solid %(line)s;border-radius:8px;padding:5px 10px;}"
                            "QCheckBox {color:%(ink)s;} QCheckBox::indicator {width:16px;height:16px;border:1px solid %(ink2)s;border-radius:3px;background:%(raised)s;}"
                            "QCheckBox::indicator:checked {background:%(accent)s;border-color:%(accent)s;}"
                            "QPushButton {background:%(raised)s;color:%(ink)s;border:1px solid %(line)s;border-radius:8px;padding:7px 16px;} QPushButton:hover {background:%(raised_hi)s;}"
                            "QPushButton:disabled {color:%(ink3)s;}") % dict(T, assets=os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")))
        self.list = QListWidget(); self.list.currentRowChanged.connect(self._picked)
        self._scr = (parent.screen() if parent is not None else QApplication.primaryScreen()).availableGeometry()
        small = self._scr.width() < 1700; views_w, ask_w = (300, 420) if small else (320, 484)      # a small screen: narrower side columns, so two pictures still fit
        def card(name, w=None, margin=12, spacing=6):
            f = QFrame(); f.setObjectName(name); f.setStyleSheet(CARD % name); v = QVBoxLayout(f); v.setContentsMargins(margin, margin, margin, margin); v.setSpacing(spacing)
            if w: f.setFixedWidth(w)
            return f, v
        def middle(icon, title, sub):
            """An empty space says what goes there: an icon, one clear line, one gray line."""
            w = QWidget(); v = QVBoxLayout(w); v.setSpacing(10); v.addStretch(1)
            ic = QLabel(); ic.setPixmap(icon_pix(icon, 46, T["ink3"])); ic.setAlignment(Qt.AlignCenter); v.addWidget(ic)
            t = QLabel(title); t.setAlignment(Qt.AlignCenter); t.setStyleSheet("font-size:19px;font-weight:600"); v.addWidget(t)
            l = QLabel(sub); l.setAlignment(Qt.AlignCenter); l.setWordWrap(True); l.setStyleSheet("font-size:14px;color:%s" % T["ink2"]); v.addWidget(l)
            return w, v
        def tips(name, *lines):
            f, v = card(name, 460, 14); t = QLabel(tip_rows(*lines)); t.setTextFormat(Qt.RichText); t.setWordWrap(True); t.setStyleSheet("font-size:13px;color:%s" % T["ink2"]); v.addWidget(t)
            return f
        # the scanner that was found, and its button
        self.facts = QLabel("No scanner picked yet."); self.facts.setWordWrap(True); self.facts.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.button = QLabel(""); self.button.setWordWrap(True); self.button.setFixedWidth(440)
        scan = QFrame(); scan.setObjectName("scanCard"); scan.setStyleSheet(CARD % "scanCard"); scan.setFixedHeight(68)
        sh = QHBoxLayout(scan); sh.setContentsMargins(14, 8, 14, 8); sh.setSpacing(12); ic = QLabel(); ic.setPixmap(icon_pix("usb", 30, T["accent"]))
        sh.addWidget(ic); sh.addWidget(self.facts, 1); sh.addWidget(self.button)
        # camera views
        self.tree = QTreeWidget(); self.tree.setHeaderHidden(True); self.tree.itemChanged.connect(self._ticked)
        self.tree.setStyleSheet(("QTreeWidget {background:transparent;color:%(ink)s;border:0;font-size:13px;outline:0;}"
                                 "QTreeWidget::item {padding:5px 4px;}"
                                 "QTreeWidget::indicator {width:16px;height:16px;border:1px solid %(ink2)s;border-radius:3px;background:%(raised)s;}"
                                 "QTreeWidget::indicator:checked {background:%(accent)s;border-color:%(accent)s;}") % T)
        views, sv = card("viewsCard", views_w)
        s_head = QLabel("Camera views"); s_head.setStyleSheet("font-size:15px;font-weight:600"); self.n_tried = QLabel(""); self.n_tried.setStyleSheet("font-size:12px;color:%s" % T["ink2"])
        sr = QHBoxLayout(); sr.addWidget(s_head); sr.addStretch(1); sr.addWidget(self.n_tried)
        s_hint = QLabel("Tick a view to see its picture. Try each one for a few seconds."); s_hint.setWordWrap(True); s_hint.setProperty("role", "hint")
        s_note = QLabel("One camera shows one view at a time."); s_note.setWordWrap(True); s_note.setStyleSheet("font-size:12px;color:%s" % T["ink3"])
        sv.addLayout(sr); sv.addWidget(s_hint); sv.addWidget(self.tree, 1); sv.addWidget(s_note)
        # the pictures
        self.tiles = QGridLayout(); self.tiles.setSpacing(8); self.tiles.setContentsMargins(8, 8, 8, 8)
        tiles_w = self.tiles_w = QFrame(); tiles_w.setObjectName("picCard"); tiles_w.setLayout(self.tiles)
        tiles_w.setStyleSheet("QFrame#picCard {background:%(well)s;border:1px solid %(line)s;border-radius:10px;}" % T)
        self.hint, hv = middle("camera", "Tick a camera view on the left", "Its picture shows here.")
        hv.addSpacing(6); hv.addWidget(tips("hintTips", "Try each view for a few seconds. The check needs that.", "Click a picture to answer the questions about it.",
                                            "Scroll on a picture to zoom. Double-click it for a bigger window."), 0, Qt.AlignHCenter); hv.addStretch(1)
        self.tiles.addWidget(self.hint, 0, 0, 1, 2)
        # the same question panel as Guided, for the picked picture
        self.q = Questions(self, on_raw=lambda key, on: key in self.previews and setattr(self.previews[key], "as_bytes", on))
        self.q_head = QLabel("Questions about a picture"); self.q_head.setStyleSheet("font-size:15px;font-weight:600"); self.q_head.setWordWrap(True)
        ask, q_col = card("askCard2", ask_w, 12, 8); self.q.raw_box.setFixedWidth(ask_w - 44)
        q_on = QWidget(); qo = QVBoxLayout(q_on); qo.setContentsMargins(0, 0, 0, 0); qo.setSpacing(8); qo.addWidget(self.q.raw_box); qo.addWidget(scroll(self.q, ask_w - 26), 1)
        q_off, qf = middle("help", "No picture picked yet", "Tick a camera view on the left.\nThen the questions about its picture show here."); qf.addStretch(1)
        self.q_pages = QStackedWidget(); self.q_pages.addWidget(q_off); self.q_pages.addWidget(q_on)
        q_col.addWidget(self.q_head); q_col.addWidget(self.q_pages, 1)
        # what the test says so far
        self.verdict = QLabel(""); self.verdict.setWordWrap(True); self.verdict.setStyleSheet("font-size:13px")
        self.vb_icon = QLabel(); self.vb_head = QLabel(); self.vb_head.setStyleSheet("font-size:15px;font-weight:700")
        self.verdict_box = QFrame(); self.verdict_box.setObjectName("verdictBar"); vb = QHBoxLayout(self.verdict_box); vb.setContentsMargins(16, 8, 16, 8); vb.setSpacing(14)
        vt = QVBoxLayout(); vt.setSpacing(2); vt.addStretch(1); vt.addWidget(self.vb_head); vt.addWidget(self.verdict); vt.addStretch(1)
        vb.addWidget(self.vb_icon); vb.addLayout(vt, 1); self.verdict_box.setFixedHeight(76)
        self.files = QPlainTextEdit(); self.files.setReadOnly(True); self.files.setMaximumHeight(70)
        self.form_b = QPushButton("About your scanner"); self.form_b.setToolTip("A few questions only you can answer (cameras, lights, modes): they go into the report")
        self.form_b.clicked.connect(self._form)
        save = self.save_b = QPushButton("Save report"); save.clicked.connect(self._save); close = QPushButton("Close"); close.clicked.connect(self.close)
        save.setStyleSheet(("QPushButton {background:%(accent)s;color:%(on_color)s;font-weight:600;border:0;} QPushButton:hover {background:%(accent_hi)s;}"
                            "QPushButton:disabled {background:%(raised)s;color:%(ink3)s;}") % T)
        for b in (self.guide_b, self.record_b, self.form_b, save, close): b.setMinimumHeight(36)
        self.files_head = QLabel("Files on the scanner (read-only, when the desktop opened its file transfer)"); self.files_head.setProperty("role", "head")
        again = lambda: (setattr(self, "devs", None), self._rescan())
        self.empty, ev = middle("usb", "No scanner found yet", "It shows up here by itself when it is plugged in.")
        ev.addSpacing(6); ev.addWidget(tips("emptyTips", "Plug the scanner into this PC with its USB cable.", "If it has a screen, switch it to its PC, camera or USB mode.",
                                            "Wait a few seconds. Some scanners take time to start."), 0, Qt.AlignHCenter)
        look = QPushButton("Look again"); look.setMinimumHeight(36); look.clicked.connect(again); ev.addSpacing(6); ev.addWidget(look, 0, Qt.AlignHCenter); ev.addStretch(1)
        mid = QHBoxLayout(); mid.setSpacing(12); mid.addWidget(views); mid.addWidget(tiles_w, 1); mid.addWidget(ask)
        self.detail = QWidget(); right = QVBoxLayout(self.detail); right.setContentsMargins(0, 0, 0, 0); right.setSpacing(10)
        right.addWidget(scan); right.addLayout(mid, 1); right.addWidget(self.files_head); right.addWidget(self.files); right.addWidget(self.verdict_box)
        self.left_w, left = card("devCard", 284)
        head = QLabel("Your scanners"); head.setStyleSheet("font-size:15px;font-weight:600"); l_hint = QLabel("Click the one to test."); l_hint.setProperty("role", "hint")
        refresh = QPushButton("Look again"); refresh.setToolTip("Look for scanners again now (it also looks every 2 seconds by itself)"); refresh.clicked.connect(again)
        left.addWidget(head); left.addWidget(l_hint); left.addWidget(self.list, 1); left.addWidget(refresh)
        self.pages = QStackedWidget(); self.pages.addWidget(self.empty); self.pages.addWidget(self.detail)      # one space: the window keeps its size
        body = QHBoxLayout(); body.setSpacing(12); body.addWidget(self.left_w); body.addWidget(self.pages, 1)
        self.stat = QLabel(""); self.stat.setProperty("role", "hint")
        bottom = QHBoxLayout(); bottom.setSpacing(8); bottom.addWidget(self.stat, 1); bottom.addWidget(self.guide_b); bottom.addWidget(self.record_b); bottom.addWidget(self.form_b); bottom.addWidget(save); bottom.addWidget(close)
        self.manual = QWidget(); lay = QVBoxLayout(self.manual); lay.setContentsMargins(0, 0, 0, 0); lay.setSpacing(10); lay.addLayout(steps_row); lay.addLayout(intro); lay.addLayout(body, 1); lay.addLayout(bottom)
        self.setMinimumSize(900, 640)
        self.guided = Guided(self); self.modes = QStackedWidget(); self.modes.addWidget(self.guided); self.modes.addWidget(self.manual)
        self.g_b = QPushButton("Guided"); self.m_b = QPushButton("All at once"); top = QHBoxLayout()
        for b, w in ((self.g_b, self.guided), (self.m_b, self.manual)): b.setCheckable(True); b.clicked.connect(lambda _=False, w=w: self.show_mode(w)); top.addWidget(b)
        self.help_b = QPushButton("?  Help"); self.help_b.setToolTip("Tips when something goes wrong: empty depth, frozen pictures, the scanner dropping off")
        self.help_b.clicked.connect(self._help)
        top.addStretch(1); top.addWidget(self.help_b); outer = QVBoxLayout(self); outer.addLayout(top); outer.addWidget(self.modes, 1)
        self.timer = QTimer(self); self.timer.timeout.connect(self._tick); self.timer.start(100); self._last_scan = 0.0
        back = self._load_draft()
        self._rescan(); self.show_mode(self.guided)
        if back: self.stat.setText("Your answers from last time are back. Carry on where you left off.")

    def show_mode(self, w):
        """Guided (one thing at a time) or All at once; the results are shared, so switching loses nothing."""
        if w is self.manual: self.guided.leave()
        else: self._stop_all()
        self.modes.setCurrentWidget(w); self.g_b.setChecked(w is self.guided); self.m_b.setChecked(w is self.manual)
        self.setMinimumSize(*((min(1160, self._scr.width()), min(740, self._scr.height())) if w is self.guided else (min(1220, self._scr.width()), min(700, self._scr.height()))))
        if not (self.isMaximized() or self.isFullScreen()):                 # Guided is a tidy window; All at once needs room for several pictures
            big = (max(1240, int(self._scr.width() * .85)), max(760, int(self._scr.height() * .85)))
            size = (min(1240, self._scr.width()), min(840, self._scr.height())) if w is self.guided else big
            self.resize(*size); self.move(self._scr.center() - self.rect().center())
        self.g_b.setStyleSheet("QPushButton:checked {background:%(accent)s;color:%(on_color)s;font-weight:600;}" % T); self.m_b.setStyleSheet(self.g_b.styleSheet())
        if w is self.guided: self.guided.refresh()
        else: self._select(self.selected if self.selected in self.previews else next(iter(self.previews), None))

    # -- devices
    @staticmethod
    def group(devs):
        """USB devices with the same maker id and the same serial are one scanner split in parts: one entry with all their ids."""
        out = []
        for d in devs:
            same = next((g for g in out if g["vendor"] == d["vendor"] and d["serial"] and g["serial"] == d["serial"]), None)
            if same:
                same["ids"].append(d["id"]); same["name"] = same["name"] + " + " + d["name"]; same["parts"] += 1
                same["classes"] = sorted(set(same["classes"]) | set(d["classes"]))
            else: out.append(dict(d, ids=[d["id"]], parts=1))
        return out

    def _rescan(self):
        devs = self.group(sc.usb_devices()); ids = [d["id"] for d in devs]
        if self.devs is not None and [(d["id"], d["product"]) for d in devs] == [(d["id"], d["product"]) for d in self.devs]: self.gone = 0; return   # a mode switch keeps the port, not the product
        if self.pick and self.pick["id"] not in ids:                        # some scanners drop off USB for half a second and come back: wait a little
            self.gone = getattr(self, "gone", 0) + 1
            if self.gone < 4: return
        self.gone = 0
        self.left_w.setVisible(len(devs) > 1)                                 # one scanner: its column only takes room from the pictures
        keep = self.pick["id"] if self.pick else None; self.devs = devs; self.list.blockSignals(True); self.list.clear()
        for d in devs:
            kinds = ", ".join(sc.CLASS_NAMES.get(c, "class " + c) for c in d["classes"])
            QListWidgetItem("%s %s\n%s:%s  %s%s" % (d["maker"] or "", d["name"] or "USB device", d["vendor"], d["product"], kinds,
                                                   "\n(%d USB parts, one scanner)" % d["parts"] if d["parts"] > 1 else ""), self.list)
        self.list.blockSignals(False)
        self.pages.setCurrentWidget(self.detail if devs else self.empty); self.save_b.setEnabled(bool(devs))
        if not devs: self._stop_all(); self.pick = None; self.facts.setText("No scanner found yet."); self._verdict()
        elif keep in ids: self.list.setCurrentRow(ids.index(keep))
        else: self.list.setCurrentRow(first_with_cameras(devs))

    def _picked(self, row):
        self._stop_all()
        if row < 0 or row >= len(self.devs): return
        last = getattr(self, "last_pick", None)                             # kept while the scanner is gone, so a replug is still the same scanner
        same = last is not None and (last.get("vendor"), last.get("serial"), last["product"]) == (self.devs[row].get("vendor"), self.devs[row].get("serial"), self.devs[row]["product"])
        d = self.pick = self.last_pick = self.devs[row]; self.q.bind(None); old_cams = dict(self.cam_no)
        if not same: self.streams = {}; self.labels = {}; self.report_saved = ("", getattr(self, "report_saved", ("", os.path.expanduser("~")))[1])                    # the same scanner back after a reconnect keeps its answers
        if getattr(self, "watch", None): self.watch.close()
        nodes_in = [n for i in d.get("ids", [d["id"]]) for n in sc.device_inputs(i)]; self.watch = sc.ButtonWatch(nodes_in)
        say = lambda t, tip="": (self.button.setText("<b>Button</b><br><span style='color:%s'>%s</span>" % (T["ink2"], t)), self.button.setToolTip(tip))
        if not nodes_in: say("This scanner does not report a button to the PC. That is fine.")
        elif not self.watch.fds: say("This PC does not let PointYoink listen for it. That is fine, skip it.", "No permission for %s" % ", ".join(self.watch.blocked))
        else: say("If your scanner has a button, press it now. This only listens.")
        nodes = [n for i in d.get("ids", [d["id"]]) for n in sc.video_nodes(i)]; self.tree.blockSignals(True); self.tree.clear(); count = 0; cams = 0; self.cam_no = {}
        for n in nodes:
            fm = sc.node_formats(n["dev"])
            if fm is None: continue                                         # a metadata node: nothing to look at
            cams += 1; self.cam_no[n["dev"]] = cams
            top = QTreeWidgetItem(self.tree, ["Camera %d" % cams]); top.setFlags(Qt.ItemIsEnabled); top.setExpanded(True)
            top.setToolTip(0, "%s  %s" % (n["dev"], sc.hide_ids(n["name"])))
            for fmt, size in sorted((fm or [("", "640x480")])[:16], key=lambda f: f[0] not in ("Y16", "Z16")):     # depth first: on the MIRACO, YUYV 1600x1200 stops depth
                it = QTreeWidgetItem(top, [sc.describe(fmt, size)]); it.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable)
                it.setCheckState(0, Qt.Unchecked); it.setData(0, Qt.UserRole, (n["dev"], fmt or "YUYV", size)); count += 1
        self.tree.blockSignals(False)
        if same and old_cams != self.cam_no: self._move_answers(old_cams)
        self.mtp = sc.desktop_mtp(d["name"]) if "06" in d["classes"] or "ff" in d["classes"] else (None, [])
        self.det = {}
        for i in d.get("ids", [d["id"]]):                                    # every USB part of this scanner
            one = sc.usb_details(i)
            for k, v in one.items():
                if isinstance(v, list): self.det.setdefault(k, []).extend(x for x in v if x not in self.det.get(k, []))
                else: self.det.setdefault(k, v)
        self.files.setPlainText("\n".join(self.mtp[1])); self.files_head.setVisible(bool(self.mtp[1])); self.files.setVisible(bool(self.mtp[1]))
        usb = {"480": "USB 2", "5000": "USB 3", "10000": "USB 3", "12": "USB 1"}.get(d["speed"], "USB")
        self.facts.setText("<span style='font-size:15px'><b>Found: %s %s</b></span><br><span style='color:%s'>Connected by %s. It has %d camera%s with %d camera view%s to try.</span>" % (
            d["maker"], d["name"], T["ink2"], usb, cams, "" if cams == 1 else "s", count, "" if count == 1 else "s"))
        self.facts.setToolTip("USB id %s:%s, %s Mb/s, serial %s, offers: %s" % (d["vendor"], d["product"], d["speed"] or "?", sc.mask(d["serial"], False) or "-",
                              ", ".join(sc.CLASS_NAMES.get(c, "class " + c) for c in d["classes"]) or "-"))
        self._verdict()

    # -- previews: one per ticked stream, one stream per camera node
    def _move_answers(self, old_cams):
        """After a replug the cameras can come back under other /dev/video names: carry each picture's answers over by camera number."""
        new_dev = {n: dev for dev, n in self.cam_no.items()}
        def moved(key):
            dev, _, rest = key.partition(" ")
            n = old_cams.get(dev)
            return ("%s %s" % (new_dev[n], rest)) if n in new_dev else key
        self.labels = {moved(k): v for k, v in self.labels.items()}; self.streams = {moved(k): v for k, v in self.streams.items()}
        self.sizes = {moved(k): v for k, v in self.sizes.items()}

    # -- the answers so far live in a draft file too: a crash, a closed window or a scanner that drops off loses nothing
    @staticmethod
    def draft_path():
        from app2.general_prefs import _path
        return _path().with_name("scanner_test_draft.json")

    def _save_draft(self, force=False):
        import json
        if not (self.answers or self.labels) or getattr(self, "saved", False): return
        try: text = json.dumps(dict(answers=self.answers, labels=self.labels), default=str, sort_keys=True)
        except (TypeError, ValueError): return
        if text == getattr(self, "_draft_text", None) and not force: return
        try:
            path = self.draft_path(); path.parent.mkdir(parents=True, exist_ok=True); tmp = path.with_suffix(".tmp")
            tmp.write_text(json.dumps(dict(json.loads(text), t=time.time()))); os.replace(tmp, path); self._draft_text = text
        except OSError: pass

    def _load_draft(self):
        import json
        try: d = json.loads(self.draft_path().read_text())
        except (OSError, ValueError): return False
        if not isinstance(d, dict) or time.time() - float(d.get("t", 0)) > 14 * 86400: return False
        a, l = d.get("answers"), d.get("labels")
        if not isinstance(a, dict) or not isinstance(l, dict) or not (a or l): return False
        self.answers.update(a); self.labels.update({k: v for k, v in l.items() if isinstance(v, dict)}); return True

    def _drop_draft(self):
        try: self.draft_path().unlink()
        except OSError: pass

    def _key(self, item):
        dev, fmt, size = item.data(0, Qt.UserRole); return "%s %s %s" % (dev, fmt, size)

    def _title(self, key):
        p = self.previews.get(key)
        return "Camera %s  ·  %s %s" % (self.cam_no.get(p.dev, "?"), p.fourcc, p.size) if p else key

    def _ticked(self, item, _col):
        data = item.data(0, Qt.UserRole)
        if not data: return
        key = self._key(item)
        if item.checkState(0) == Qt.Checked:
            self.tree.blockSignals(True)
            for k in range(item.parent().childCount()):                     # a camera streams one format at a time
                other = item.parent().child(k)
                if other is not item and other.checkState(0) == Qt.Checked: other.setCheckState(0, Qt.Unchecked); self._stop(self._key(other))
            self.tree.blockSignals(False)
            p = Preview(*data); p.key = key; p.as_bytes = bool(self.labels.get(key, {}).get("raw")); p.start(); self.previews[key] = p
            self._layout_tiles(); self._select(key)
        else: self._stop(key)

    def mark_seen(self, key, notes, frames):
        """After a camera view was tried, its line in the list says what was detected (a quick auto-label)."""
        kind = (notes or {}).get("kind", "") if frames else "no picture"
        short = ("likely depth" if "depth?" in kind else "likely IR, packed" if "not depth" in kind else "empty" if "empty" in kind or kind == "no picture"
                 else "color" if "color" in kind or "JPEG" in kind else "picture" if kind else "")
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            for k in range(top.childCount()):
                it = top.child(k); data = it.data(0, Qt.UserRole)
                if data and "%s %s %s" % data == key and short:
                    from PySide6.QtGui import QBrush, QColor
                    was = self.tree.blockSignals(True); it.setText(0, "%s %s  \u2192 %s" % (data[1], data[2], short)); it.setToolTip(0, sc.describe(data[1], data[2]))     # the result replaces the guess
                    it.setForeground(0, QBrush(QColor(T["ink3"] if short == "empty" else T["kept"]))); self.tree.blockSignals(was)

    def _select(self, key):
        """The picture the question panel answers about."""
        self.selected = key; self.q.bind(key, self.previews[key].fourcc if key in self.previews else "")
        self.q_head.setText(("Answering about: " + self._title(key)) if key else "Questions about a picture"); self.q_pages.setCurrentIndex(1 if key else 0)
        for k, box in self.tile_w.items():
            box.setStyleSheet("QFrame#Tile {background:%s;border:2px solid %s;border-radius:10px;} QLabel {background:transparent;}" % (T["panel"], T["accent"] if k == key else T["line"]))

    def _layout_tiles(self):
        for w in list(self.tile_w.values()): self.tiles.removeWidget(w); w.hide(); w.deleteLater()
        self.tile_w = {}; keys = list(self.previews)
        self.hint.setVisible(not keys)
        cols = 1 if len(keys) <= 1 else 2
        for c in range(2): self.tiles.setColumnStretch(c, 1 if c < cols else 0)
        for r in range(1, 4): self.tiles.setRowStretch(r, 1 if r <= (len(keys) + cols - 1) // cols else 0)
        for i, key in enumerate(keys):
            box = QFrame(); box.setObjectName("Tile"); v = QVBoxLayout(box); v.setContentsMargins(10, 8, 10, 8); v.setSpacing(4)
            title = QLabel(self._title(key)); title.setStyleSheet("font-size:13px;font-weight:600"); title.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed); title.setFixedHeight(24)
            rate = QLabel(""); rate.setTextFormat(Qt.RichText); rate.hide()
            rate.setStyleSheet("font-size:12px;color:%s;background:%s;border:1px solid %s;border-radius:11px;padding:2px 9px" % (T["ink"], T["raised"], T["line"]))
            tr = QHBoxLayout(); tr.setSpacing(8); tr.addWidget(title, 1); tr.addWidget(rate)
            view = ZoomView("Opening..."); view.setAlignment(Qt.AlignCenter); view.setMinimumSize(150, 120); view.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)
            view.setStyleSheet("background:%s;color:%s;border-radius:8px" % (T["well"], T["ink3"]))
            view.opened = lambda k=key: self._pop_out(k); view.clicked = lambda k=key: self._select(k)
            live = QLabel(""); live.setWordWrap(True); live.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            note = QLabel(""); note.setProperty("role", "hint"); note.setWordWrap(True); note.setFixedHeight(34); note.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            zb = zoom_bar(view, lambda z, k=key: self.labels.setdefault(k, new_label()).update(zoom=max(z, self.labels.get(k, {}).get("zoom", 1.0))))
            v.addLayout(tr); v.addWidget(view, 1); v.addWidget(zb); v.addWidget(live); v.addWidget(note); box.view = view; box.note = note; box.live = live; box.rate = rate
            self.tiles.addWidget(box, 1 + i // cols, i % cols); self.tile_w[key] = box
        self._select(self.selected if self.selected in self.previews else (keys[0] if keys else None)); self._fit_tiles()

    def _fit_tiles(self):
        """Narrow pictures: the frame rate moves down beside the picture kind, and the live line gets two rows."""
        cols = 1 if len(self.tile_w) <= 1 else 2; tw = (self.tiles_w.width() - 16 - 8 * (cols - 1)) / cols; narrow = tw < 340
        two = max(self.fontMetrics().horizontalAdvance(live_text(l)[0]) for l in ({}, {"live": True})) > tw - 30      # the live line needs two rows
        for box in self.tile_w.values():
            box.narrow = narrow; box.live.setFixedHeight(38 if two else 20)
            if narrow: box.rate.hide()

    def resizeEvent(self, e):
        super().resizeEvent(e); QTimer.singleShot(0, self._fit_tiles)          # after the new sizes are in

    def _pop_out(self, key):
        """A big window of one stream (zoom works there too)."""
        if key in self.big: self.big[key].raise_(); return
        d = QDialog(self); d.setWindowTitle(self._title(key)); d.resize(1000, 700); d.setStyleSheet("QDialog {background:%s;}" % T["well"])
        view = ZoomView(""); view.setAlignment(Qt.AlignCenter); lay = QVBoxLayout(d); lay.addWidget(view); d.view = view
        d.finished.connect(lambda *_: self.big.pop(key, None)); self.big[key] = d; d.show()

    def _stop(self, key):
        p = self.previews.pop(key, None)
        if p:
            p.quit = True; p.join(3); self.sizes.setdefault(key, {}).update(p.sizes); self.mark_seen(key, p.notes, p.frames)
            if p.frames: self.streams[key] = dict(p.notes, fps=round(p.fps, 1), frames=p.frames)
            elif p.error: self.streams[key] = dict(kind="", error=p.error)
        if key in self.big: self.big.pop(key).close()
        self._layout_tiles(); self._verdict()

    def _stop_all(self):
        for key in list(self.previews): self._stop(key)

    def _step_state(self):
        """Which steps are done, and which one is next."""
        total = sum(self.tree.topLevelItem(i).childCount() for i in range(self.tree.topLevelItemCount())) if self.pick else 0
        done = [bool(self.pick), bool(self.pick) and total > 0 and len(self.streams) >= min(total, 2), any(v for k, v in self.answers.items() if k not in ("mode", "has_button")), getattr(self, "saved", False)]
        self.n_tried.setText("%d of %d tried" % (min(len(self.streams), total), total) if total else "")
        for lab, n, head, sub in self.steps:
            d = done[n - 1]; nxt = not d and all(done[:n - 1])
            bg, fg, edge = (T["raised"], T["kept"], T["kept"]) if d else ((T["raised_hi"], T["ink"], T["accent"]) if nxt else (T["panel"], T["ink3"], T["line"]))
            lab.setText("<span style='font-size:15px'><b>%s&nbsp;&nbsp;%s</b></span><br><span style='color:%s'>%s</span>" % ("✔" if d else str(n), head, T["ink2"], sub))
            lab.setStyleSheet("QLabel {background:%s;color:%s;border:2px solid %s;border-radius:10px;padding:6px 10px;}" % (bg, fg, edge))

    def _tick(self):
        if time.time() - getattr(self, "_steps_t", 0) > 0.5: self._steps_t = time.time(); self._step_state()
        if time.time() - self._last_scan > 2.0: self._last_scan = time.time(); self._rescan(); self._save_draft()
        w = getattr(self, "watch", None)
        if w and w.poll():
            self.button.setText("<b>Button</b><br><span style='color:%s'>\u2714 Press seen: %s</span>" % (T["kept"], "; ".join(w.seen[-3:])))
        for key, p in list(self.previews.items()):
            box = self.tile_w.get(key)
            if box is None: continue
            if p.error and not p.frames:
                box.view.setWordWrap(True); box.view.setText("No picture: this camera is busy or gives none.\nUntick it and try another."); box.note.setText(p.error); continue
            lab = self.labels.setdefault(key, new_label())
            if p.img is not None:
                img = shape(p.img, lab); box.view.show_img(img)
                if key in self.big: self.big[key].view.show_img(img)
                if p.motion > 1.5: lab["live"] = True
                t, c = live_text(lab); box.live.setText(t); box.live.setStyleSheet("color:%s" % c)
            if p.img is not None and p.frames >= 4 and not lab.get("raw_decided"):     # odd colors (a YUYV holding gray): try the raw view once, as Guided does
                tried = self.raw_try.setdefault(key, [p.frames, None])
                if tried[1] is None and judge(p.img)[0] in ("strange", "noise", "black"):
                    tried[1] = "raw"; tried[0] = p.frames; self._set_raw(key, p, True)
                elif tried[1] == "raw" and p.frames >= tried[0] + 4:
                    tried[1] = "done"
                    if judge(p.img)[0] not in ("gray", "color"): self._set_raw(key, p, False)
            base = p.notes if not p.as_bytes or key not in self.streams else {k: v for k, v in self.streams[key].items() if k not in ("fps", "frames")}
            kind = base.get("kind", "?"); rate = "%.0f frame%s a second" % (p.fps, "" if round(p.fps) == 1 else "s")
            box.note.setText(kind[:1].upper() + kind[1:] + ("  \u00b7  " + rate if box.narrow else ""))
            box.rate.setText("<span style='color:%s'>\u25cf</span>&nbsp; %s" % (T["kept"], rate)); box.rate.setVisible(not box.narrow)
            self.streams[key] = dict(base, fps=round(p.fps, 1), frames=p.frames)
        if self.previews: self._verdict(live=True)

    def _set_raw(self, key, p, on):
        """Switch a tile to the raw camera data view (or back) by itself, and show it in the answers."""
        self.labels.setdefault(key, new_label())["raw"] = on; p.as_bytes = on
        if getattr(self, "selected", None) == key: self.q.bind(key, p.fourcc)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape: e.ignore(); return                       # one key should not throw away a half-done test
        super().keyPressEvent(e)

    def _verdict(self, live=False):
        self.record_b.setVisible(self.can_record()); self.record_b.setText("Record " + usb_record.app_name(self.pick))
        if not self.pick: self.verdict.setText(""); self.verdict_box.hide(); self._vb = None; return
        self.verdict_box.show()
        level, text = self.assess(); icon, col, bg, head = VERDICTS.get(level, VERDICTS["nothing"])
        if not self.streams and not live and level != "files":
            level = "nothing"; icon, col, bg, head, text = "hand", "accent", "", "Next step", "Tick each camera view on the left for a few seconds."
        now = (level, icon, head, text)
        if now == getattr(self, "_vb", None): return                           # this runs many times a second: only a change is drawn
        self._vb = now; col = T.get(col, col)
        self.guide_b.setStyleSheet(("QPushButton {background:%(warn)s;color:%(on_color)s;font-weight:600;border:0;}" % T) if level == "capture" else "")   # lit up when it is needed
        self.verdict_box.setStyleSheet("QFrame#verdictBar {background:%s;border:1px solid %s;border-radius:10px;} QLabel {background:transparent;}" % (bg or T["raised"], col))
        self.vb_icon.setPixmap(icon_pix(icon, 34, col)); self.vb_head.setText(head); self.verdict.setText(text)

    def _guide(self):
        """The Windows capture guide, as numbered steps."""
        d = QDialog(self); d.setWindowTitle("How to make a Windows capture"); d.resize(640, 560); d.setStyleSheet(self.styleSheet())
        outer = QVBoxLayout(d); area = QScrollArea(); area.setWidgetResizable(True); area.setFrameShape(QFrame.NoFrame)
        area.setStyleSheet("QScrollArea {background:transparent;}"); area.viewport().setAutoFillBackground(False)
        inner = QWidget(); inner.setObjectName("guideInner"); inner.setStyleSheet("QWidget#guideInner {background:transparent;}"); v = QVBoxLayout(inner); v.setSpacing(10); area.setWidget(inner); outer.addWidget(area, 1)
        for title, text, steps in (("", GUIDE_INTRO, CAPTURE_STEPS), ("Help us find the calibration (optional)", CALIB_INTRO, CALIB_STEPS)):
            if title: t = QLabel(title); t.setStyleSheet("font-weight:700;font-size:16px;margin-top:14px"); v.addWidget(t)
            intro = QLabel(text); intro.setWordWrap(True); intro.setProperty("role", "hint"); v.addWidget(intro)
            for n, (head, body) in enumerate(steps, 1):
                h = QLabel("%d. %s" % (n, head)); h.setStyleSheet("font-weight:600;font-size:14px"); b = QLabel(body); b.setWordWrap(True)
                b.setTextInteractionFlags(Qt.TextSelectableByMouse); v.addWidget(h); v.addWidget(b)
        v.addStretch(1); ok = QPushButton("Close"); ok.clicked.connect(d.accept); row = QHBoxLayout(); row.addStretch(1); row.addWidget(ok); outer.addLayout(row)
        d.exec()

    def _help(self):
        """Tips for when something goes wrong, as short questions and answers."""
        d = QDialog(self); d.setWindowTitle("Help: when something goes wrong"); d.resize(640, 600); d.setStyleSheet(self.styleSheet())
        outer = QVBoxLayout(d); area = QScrollArea(); area.setWidgetResizable(True); area.setFrameShape(QFrame.NoFrame)
        area.setStyleSheet("QScrollArea {background:transparent;}"); area.viewport().setAutoFillBackground(False)
        inner = QWidget(); inner.setObjectName("helpInner"); inner.setStyleSheet("QWidget#helpInner {background:transparent;}"); v = QVBoxLayout(inner); v.setSpacing(8); area.setWidget(inner); outer.addWidget(area, 1)
        for n, (title, qa) in enumerate(HELP):
            t = QLabel(title); t.setStyleSheet("font-weight:700;font-size:16px;margin-top:%dpx" % (0 if n == 0 else 12)); v.addWidget(t)
            for q, a in qa:
                h = QLabel(q); h.setWordWrap(True); h.setStyleSheet("font-weight:600;font-size:14px;margin-top:4px")
                b = QLabel(a); b.setWordWrap(True); b.setProperty("role", "hint"); b.setTextInteractionFlags(Qt.TextSelectableByMouse); v.addWidget(h); v.addWidget(b)
        v.addStretch(1); ok = QPushButton("Close"); ok.clicked.connect(d.accept); row = QHBoxLayout(); row.addStretch(1); row.addWidget(ok); outer.addLayout(row)
        d.exec()

    def _form(self):
        """The questions only the owner can answer, kept with this report (filled in again next time from what was typed)."""
        from PySide6.QtWidgets import QSpinBox, QRadioButton, QGridLayout as G
        d = QDialog(self); d.setWindowTitle("About your scanner"); d.resize(720, 760); d.setStyleSheet(self.styleSheet())
        outer = QVBoxLayout(d); note = QLabel("Answer what you know; skip the rest. This goes into the report you save."); note.setProperty("role", "hint"); outer.addWidget(note)
        area = QScrollArea(); area.setWidgetResizable(True); area.setFrameShape(QFrame.NoFrame); area.setStyleSheet("QScrollArea {background:transparent;}")
        inner = QWidget(); inner.setObjectName("formInner"); inner.setStyleSheet("QWidget#formInner {background:transparent;}"); v = QVBoxLayout(inner); area.setWidget(inner); outer.addWidget(area, 1)
        fields = {}
        for key, q, kind, opt in FORM:
            h = QLabel(q); h.setStyleSheet("font-weight:600"); v.addWidget(h); old = self.answers.get(key)
            if kind == "text": w = QLineEdit(old or ""); w.setPlaceholderText(opt); v.addWidget(w); fields[key] = w
            elif kind == "long": w = QPlainTextEdit(old or ""); w.setFixedHeight(110); v.addWidget(w); fields[key] = w
            elif kind == "choice":
                if key == "port" and self.pick:
                    sp = {"480": "USB 2", "5000": "USB 3", "10000": "USB 3", "12": "USB 1"}.get(self.pick["speed"], "?")
                    seen = QLabel("This PC sees it running at %s speed (%s Mb/s)." % (sp, self.pick["speed"] or "?")); seen.setProperty("role", "hint"); v.addWidget(seen)
                grp = QButtonGroup(d); boxes = []
                for o in opt:
                    r = QRadioButton(o); r.setChecked(o == old); grp.addButton(r); v.addWidget(r); boxes.append(r)
                other = QLineEdit(old[7:] if isinstance(old, str) and old.startswith("Other: ") else ""); other.setPlaceholderText("Other: type it here")
                v.addWidget(other); fields[key] = (boxes, other)
            elif kind == "checks":
                g = G(); boxes = []
                for i, o in enumerate(opt):
                    c = QCheckBox(o); c.setChecked(o in (old or [])); g.addWidget(c, i // 2, i % 2); boxes.append(c)
                prev = next((x[7:] for x in (old or []) if x.startswith("Other: ")), "")
                other = QLineEdit(prev); other.setPlaceholderText("Other: type it here")
                v.addLayout(g); v.addWidget(other); fields[key] = (boxes, other)
            elif kind == "counts":
                g = G(); boxes = []
                for i, o in enumerate(opt):
                    sp = QSpinBox(); sp.setRange(-1, 9); sp.setSpecialValueText("don't know"); sp.setValue((old or {}).get(o, -1))
                    g.addWidget(QLabel(o), i, 0); g.addWidget(sp, i, 1); boxes.append((o, sp))
                v.addLayout(g); fields[key] = boxes
        v.addStretch(1)
        ok = QPushButton("Keep answers"); ok.clicked.connect(d.accept); cancel = QPushButton("Cancel"); cancel.clicked.connect(d.reject)
        row = QHBoxLayout(); row.addStretch(1); row.addWidget(cancel); row.addWidget(ok); outer.addLayout(row)
        if d.exec() != QDialog.Accepted: return
        for key, q, kind, opt in FORM:
            f = fields[key]
            if kind == "text": self.answers[key] = f.text().strip()
            elif kind == "long": self.answers[key] = f.toPlainText().strip()
            elif kind == "checks":
                self.answers[key] = [c.text() for c in f[0] if c.isChecked()] + (["Other: " + f[1].text().strip()] if f[1].text().strip() else [])
            elif kind == "choice":
                self.answers[key] = ("Other: " + f[1].text().strip()) if f[1].text().strip() else next((r.text() for r in f[0] if r.isChecked()), "")
            else: self.answers[key] = {o: sp.value() for o, sp in f if sp.value() >= 0}
        self.form_b.setText("About your scanner (filled in)")

    def form_text(self):
        out = []
        for key, q, kind, opt in FORM + [x for x in BUTTON_QS if x[0] not in [f[0] for f in FORM]]:
            a = self.answers.get(key)
            if not a: continue
            if kind == "checks": a = ", ".join(a)
            elif kind == "counts": a = ", ".join("%s: %d" % kv for kv in a.items())
            if key == "mode" and not self.guided.mode_user: a += " (guessed by the test)"
            out.append("  %s: %s" % (q, a))
        return out

    # -- report
    def report_text(self):
        for k, p in list(self.previews.items()) + ([(self.guided.p.key, self.guided.p)] if self.guided.p else []):
            self.sizes.setdefault(k, {}).update(p.sizes)                     # pictures still running count too
        out = [sc.report(False, None, False, cli=False, meaning=False).rstrip("\n"), "", "Streams previewed:"]
        for k, v in self.streams.items():
            out.append("  %s: %s" % (k, ", ".join("%s %s" % (a, b) for a, b in v.items())))
            lab = self.labels.get(k) or {}
            sizes = (self.sizes.get(k) or {})
            if lab.get("seen") and not lab["seen"].startswith("Yes"):        # nothing seen: no picture details, whatever was clicked before
                lab = {k: v for k, v in lab.items() if k not in ("moved", "what", "copies", "looks", "one_copy", "tall", "turn", "live", "dist", "pattern")}
            if lab.get("auto") == "failed": lab = dict(lab, review=None)
            if lab.get("auto") in ("failed", "nothing") and lab.get("review") not in ("ok", "off"): lab = {k: v for k, v in lab.items() if k != "seen"}     # set by the check, not said
            said = [x for x in ("picture: " + lab["seen"] if lab.get("seen") else "", "moves: " + lab["moved"] if lab.get("moved") else "",
                                "is: " + lab["what"] if lab.get("what") else "", "with raw bytes: " + lab["what_raw"] if lab.get("what_raw") else "",
                                "with raw bytes it is: " + lab["what_now"] if lab.get("what_now") else "",
                                "picture size " + ", ".join("%s %s" % kv for kv in sizes.items()) if sizes else "",
                                "copies: " + lab["copies"] if lab.get("copies") else "",
                                "looks: " + lab["looks"] if lab.get("looks") else "", "answers given with the raw bytes view on" if lab.get("raw") else "",
                                "looked right as one copy" if lab.get("one_copy") else "", "looked right stretched 2x taller" if lab.get("tall") else "",
                                "rotated %d deg to look upright" % lab["turn"] if lab.get("turn") else "", "zoomed in up to %.1fx" % lab["zoom"] if lab.get("zoom", 1) > 1 else "", "live (changed)" if lab.get("live") else "" if lab.get("auto") == "failed" else "never changed",
                                "seen at: " + ", ".join("%s %s" % kv for kv in lab["dist"].items()) if lab.get("dist") else "",
                                "pattern: " + lab["pattern"] if lab.get("pattern") else "", "covering windows (facing the front): " + lab["cover"] if lab.get("cover") else "",
                                'notes: "%s"' % lab["notes"] if lab.get("notes") else "",
                                {"found": "automatic check found a picture", "nothing": "automatic check: nothing usable", "failed": "automatic check: could not open" if lab.get("auto_frames") is None else "automatic check: opened, but sent no pictures" if not lab["auto_frames"] else "automatic check: stopped sending"}.get(lab.get("auto"), ""),
                                "a small picture packed in a bigger frame" if lab.get("unpack") else "",
                                "only sends pictures while %s runs too" % lab["needs_other"] if lab.get("needs_other") else "",
                                {"ok": "owner said it looks right", "off": "owner said something is off"}.get(lab.get("review"), "")) if x]
            out.append("      %s: %s" % ("owner and check" if lab.get("review") in ("ok", "off") else "check" if lab.get("auto") else "owner", ", ".join(said)))
        if not self.streams: out.append("  (none)")
        out += self.guided.lens.report()
        if self.mtp[0]: out += ["", "File transfer folders: " + ", ".join(self.mtp[1])]
        w = getattr(self, "watch", None)
        out += ["", "Button: " + ("; ".join(w.seen[:12]) if w and w.seen else "no press seen" + (" (not readable: %s)" % ", ".join(w.blocked) if w and w.blocked else ""))]
        d = self.pick or {}
        if any(sc.usb_bandwidth_short(i, 120) for i in d.get("ids", [d.get("id")]) if i):
            out += ["", "USB: the PC said \"Not enough bandwidth\" for this scanner's port (the cameras open but send nothing)."]
        out += ["", "About the scanner (from its owner):"] + (self.form_text() or ["  (not filled in)"])
        out += [""] + sc.details_text(getattr(self, "det", {}) or {})
        trouble = [x for i in d.get("ids", [d.get("id")]) if i for x in sc.usb_trouble(i, getattr(self, "t_open", time.time() - 3600))]
        if trouble: out += ["", "USB events while this window was open (the camera names above can change after a reconnect):"] + ["  " + x for x in trouble]
        if not self.streams and self.pick: out += ["", "Picture check: did not run, or no camera answered. Pictures may still work: this report just has none."]
        out += ["", "Verdict: " + self.assess()[1]]
        return "\n".join(out) + "\n"

    def port_check(self):
        """Test USB ports, with the cameras free: the check stops while it runs and starts again after."""
        from app2.qt.port_check import PortCheck
        self.guided.leave(); self._stop_all()
        d = PortCheck(self, want=self.pick); d.setStyleSheet(self.styleSheet()); d.exec()
        g = self.guided
        if g.i >= 0 and g.pages()[g.i] == "check": g.auto.retry()

    def can_record(self): return usb_record.can_record(self.pick, getattr(self, "det", {}))

    def record(self):
        """Record Revo Scan (or the scanner's own app): this window lets go of the scanner and does not look at it until that is over."""
        from app2.qt.usb_record import RecordDialog
        if not self.pick: return
        self.guided.leave(); self._stop_all(); self.timer.stop(); self.guided.t.stop()
        if getattr(self, "watch", None): self.watch.close()
        nodes = [n["dev"] for i in self.pick.get("ids", [self.pick["id"]]) for n in sc.video_nodes(i) + sc.device_inputs(i)]
        report, folder = getattr(self, "report_saved", ("", os.path.expanduser("~")))
        try: d = RecordDialog(self, self.pick, folder, report, nodes); d.setStyleSheet(self.styleSheet()); d.exec()
        finally:
            self.devs = None; self._rescan(); self.timer.start(100); self.guided.t.start(100)      # look at it afresh: it may have been replugged
            g = self.guided
            if g.i >= 0 and g.pages()[g.i] == "check" and self.modes.currentWidget() is g: g.auto.retry()

    def _consent(self):
        """The plain promise, and a tick that the person is sharing this by choice, before anything is saved."""
        d = QDialog(self); d.setWindowTitle("Before you save"); d.setStyleSheet(self.styleSheet()); d.resize(560, 260)
        v = QVBoxLayout(d); t = QLabel(CONSENT); t.setWordWrap(True); t.setStyleSheet("font-size:14px"); v.addWidget(t)
        pics = QCheckBox("Also save one small picture of each camera view (it helps us a lot)"); pics.setChecked(False)
        pn = QLabel("They show only what the scanner was pointed at. Look at them before you send them."); pn.setWordWrap(True)
        pn.setStyleSheet("font-size:12px;color:%s;margin-left:24px" % T["ink2"]); pics.setEnabled(bool(self.sample_frames()))
        if not pics.isEnabled():                          # a tester could not tick it and was not told why (2026-12-18)
            pn.setText("No pictures to add: they are taken while the camera check runs in this window. Run the check again to include them.")
        tick = QCheckBox("I'm sharing this by choice"); v.addWidget(pics); v.addWidget(pn); v.addSpacing(6); v.addWidget(tick); v.addStretch(1)
        d.finished.connect(lambda _r: setattr(self, "add_pics", pics.isChecked()))
        ok = QPushButton("Save report"); ok.setEnabled(False); tick.toggled.connect(ok.setEnabled); ok.clicked.connect(d.accept)
        no = QPushButton("Cancel"); no.clicked.connect(d.reject); row = QHBoxLayout(); row.addStretch(1); row.addWidget(no); row.addWidget(ok); v.addLayout(row)
        return d.exec() == QDialog.Accepted

    def assess(self):
        """(level, text) for the scanner picked now."""
        if not self.pick: return "nothing", "No scanner was found."
        return sc.assess(self.pick, [dict(v, fourcc=k.split()[1]) for k, v in self.streams.items()], self.mtp[1], getattr(self, "det", {}))

    def say(self, msg):
        """Save results: the status row in All at once, the done page text in Guided."""
        self.stat.setText(msg)
        g = self.guided
        if self.modes.currentWidget() is g and g.i >= 0 and g.pages()[g.i] == "done": g.text.setText(g.done_text + "\n\n" + msg); g.show_saved(msg)

    def _save(self):
        if not getattr(self, "agreed", False):
            if not self._consent(): return
            self.agreed = True                                                # asked once per window
        path, _ = QFileDialog.getSaveFileName(self, "Save the scanner report", os.path.expanduser("~/scanner-test-report.txt"), "Text (*.txt)")
        if not path: return
        try: self._write(path)
        except OSError as e: self.say("Could not save there: %s. Pick another folder." % (e.strerror or e))

    def _write(self, path):
        text = sc.hide_ids(self.report_text()); self.report_saved = (text, os.path.dirname(os.path.abspath(path)))
        with open(path, "w") as f: f.write(text)
        import json
        data = dict(device={k: v for k, v in (self.pick or {}).items() if k != "serial"}, serial=sc.mask((self.pick or {}).get("serial", ""), False),
                    streams=self.streams, answers_per_picture=self.labels, sizes=self.sizes, owner=self.answers,
                    button=getattr(self.watch, "seen", []) if getattr(self, "watch", None) else [], usb=getattr(self, "det", {}), verdict=dict(zip(("level", "text"), self.assess())), lens=getattr(self, "lens", None))
        with open(os.path.splitext(path)[0] + ".json", "w") as f: f.write(sc.hide_ids(json.dumps(data, indent=1, default=str)))      # the same, for our tools
        self.saved = True; extra = ""; self._drop_draft()
        if getattr(self, "add_pics", False):
            folder = os.path.splitext(path)[0] + "-pictures"; os.makedirs(folder, exist_ok=True); n = 0
            for key, img in self.sample_frames().items():
                h, w = img.shape[:2]; k = 480.0 / max(h, w)
                if k < 1: img = cv2.resize(img, (int(w * k), int(h * k)), interpolation=cv2.INTER_AREA)
                cv2.imwrite(os.path.join(folder, key.replace("/dev/", "").replace(" ", "_") + ".png"), img); n += 1
            extra = " and %d picture%s in %s" % (n, "" if n == 1 else "s", folder)
        self.say("Saved %s, a .json copy beside it%s (serial numbers are hidden). Check them before you send them." % (path, extra))

    def sample_frames(self):
        """One picture per camera view, shown the way its owner said looks right: {key: image}."""
        out = {}
        for key, (normal, raw) in getattr(self.guided.auto, "frames", {}).items():
            lab = self.labels.get(key) or {}; img = raw if lab.get("raw") else normal
            if img is not None and lab.get("auto") == "found":
                try: out[key] = shape(img, lab)
                except Exception: pass
        return out

    def closeEvent(self, e):
        self.guided.leave(); self._save_draft(force=True)
        if getattr(self, "watch", None): self.watch.close()
        self._stop_all(); self.timer.stop(); super().closeEvent(e)


def main():
    app = QApplication.instance() or QApplication(sys.argv)
    w = ScannerTest(); w.show(); return app.exec()


if __name__ == "__main__":
    sys.exit(main())
