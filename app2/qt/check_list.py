# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Build step's "To check" card (left column, under the stage list): what the last build could not settle on its
own, as a checklist. Each row says what happened and why (with the number behind it), shows the side's picture, and
offers the answers that fit; an answered row stays, ticked, until the next build, and the list moves on to the next one
(user, 2026-11-28: "needs more info, like a better checklist"). Before 2026-11-23 the same facts were spread over the
build log, a row's tooltip and a notice that went away after some seconds."""
import os
from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont, QPixmap
from PySide6.QtWidgets import QFrame, QLabel, QHBoxLayout, QVBoxLayout, QScrollArea
from app2.qt.theme import T, ui_font

WORDS = dict(
    title="To check",
    progress="{done} of {n} done",
    all_done="all done",
    more="{n} more: scroll",
    built_one="Built. 1 thing to check.",
    built="Built. {n} things to check.",
    show="Show me",
    # kind: (title, why, what the opened row asks)
    uncut=("Side {n}: bed still on", "Auto was not sure where the bed is{reason}.",
           "Is the turntable still under the part? Mark the bed by hand, or say it looks fine."),
    failed=("Side {n}: bed cut failed", "The bed cut stopped with an error.", "Mark the bed by hand, or build the side again."),
    nobase=("Side {n}: no bed found", "Auto found no flat bed on this side.",
            "Does this side show the turntable or a flat bed? Then mark it by hand."),
    loose=("Model: {pct}% loose bits", "Only {main}% of the model is one piece. The rest is likely bed, stand or noise.",
           "Deep Clean removes more loose pieces. Or delete the bits yourself in Edit."),
    delete_off=("Delete {num}: {pct}% off", "The model changed after you made this delete. It took {removed} faces this time.",
                "Look at the model. Keep it if it looks right, or turn it off and delete again in Edit."),
    missing=("Side {n}: part missing", "{cm2} cm2 that side {n} scanned is not in the model. Thin walls can cancel out when sides are combined.",
             "Look at the model there. If a wall is open, lower Blend width in Combine or pick Points, and build again."),
    left_out=("Side {n}: left out", "Only {agree}% of it matched the other sides. It may be placed wrong, or have extra bits left on it.",
              "This is side {n} with its bed cut. Try it in the model again, fix its bed, or keep it out."),
    # the answers: (action, words, look); "mark" and "fixbase" go to Cut base, the others tick the row
    actions=dict(uncut=[("mark", "Mark the bed", "go"), ("fine", "Looks fine", "fine")],
                 failed=[("mark", "Mark the bed", "go"), ("fine", "Looks fine", "fine")],
                 nobase=[("mark", "Mark the bed", "go"), ("fine", "No bed here", "fine")],
                 loose=[("deepclean", "Use Deep Clean", "go"), ("editmodel", "Delete in Edit", "go"), ("fine", "Looks fine", "fine")],
                 delete_off=[("showdel", "Show me", "go"), ("deloff", "Turn it off", "go"), ("fine", "Looks fine", "fine")],
                 missing=[("model", "Show me", "go"), ("fine", "Looks fine", "fine")],
                 left_out=[("use", "Use it again", "go"), ("fixbase", "Fix its bed", "go"), ("fine", "Keep it out", "fine")]),
    done=dict(deloff="Turned off", fine="Looks fine", kept="Kept out", deepclean="Rebuilding with Deep Clean", use="Back in", fixbase="Back in: mark its bed"),
    # the same thing back after an answer that should have fixed it: the hands-on tools (user, 2026-11-28)
    again=dict(use="Still left out after Use it again.", fixbase="Still left out after fixing its bed.",
               mark="The bed is still on after marking it.", manual="Still here after removing the bed by hand.",
               edit="Still here after deleting the extra bits.", deepclean="Still loose after Deep Clean.",
               editmodel="Still loose after deleting in Edit."),
    again_ask_model="Select the loose bits in Edit and delete them.",
    again_ask="Auto could not fix it. Do it by hand: click the bed spots, or delete the extra bits.",
    again_actions=[("manual", "Remove bed by hand", "go"), ("edit", "Delete extra bits", "go")],
    not_yet="Not yet",
)
WHY_REASON = {"plane crossed the part": ": the flat it found ran through the part"}


LOOSE_MAIN = 0.95                                          # under this share in the biggest piece the model has loose bits worth a look
MISSING_CM2, MISSING_PCT = 10.0, 3.0                       # a side's surface the combine lost: clean builds stay under 1.3 cm2


def to_check(side_nodes, lineup_nodes, sides, auto_out=None, model_stats=None, deletes=None, missing=None):
    """[{key, kind, text, sub, ask, go, n, sid}] in side order. go: ("base", n) = Cut base on side n, ("raw", n) = Raw
    frames on side n (a left-out side is not built, so there is no cut to show). side_nodes / lineup_nodes: the
    snapshot's nodes of those groups; sides: [{id, n, active}]; auto_out: {side id: {n, agree}} of sides the one-press
    build left out; missing: [{id, pct, cm2, patch_cm2}] of the combine (stats.side_missing)."""
    active = {s["n"] for s in sides or [] if s.get("active", True)}
    sid_of = {s["n"]: s.get("id") for s in sides or []}
    items = []
    def add(kind, n, go, **facts):
        text, why, ask = WORDS[kind]
        items.append(dict(key="%s:%s" % (kind, n), kind=kind, text=text.format(n=n), sub=why.format(n=n, **facts),
                          ask=ask.format(n=n), go=(go, n), n=n, sid=sid_of.get(n)))
    pl = [x for x in side_nodes or [] if str(x.get("id", "")).startswith("side.platter@") and x.get("n") in active]
    facts = [(x, x.get("stats") or x.get("last_stats") or {}) for x in pl]
    cuts = [(x, st) for x, st in facts if x.get("method") not in ("none", "manual")]
    skipped = [x for x, st in cuts if st.get("base_cut_skipped")]
    for x, st in facts:
        src = str(st.get("source") or "")
        if x.get("method") == "none": continue                              # Keep the base: the user's own choice
        if src == "failed" or x.get("status") in ("failed", "error"): add("failed", x["n"], "base")
        elif src.startswith("uncut"):
            inner = src[src.find("(") + 1:src.rfind(")")] if "(" in src else ""
            add("uncut", x["n"], "base", reason=WHY_REASON.get(inner, (": " + inner) if inner else ""))
        # a side with no bed is only worth asking about when most sides had one; most sides without one is a scan made
        # without a bed (in the hand, user 2026-12-15), and a stray flat spot on one side must not flag all the others
        elif x in skipped and 2 * len(skipped) < len(cuts): add("nobase", x["n"], "base")
    # The line-up ignoring a side's base plane is not listed: on a side scanned lying on another face that plane is the
    # turntable under that face, so ignoring it is right and there is nothing to fix (user, 2026-11-28). The build log
    # still says it. Sides scanned hours apart are not listed either: the same part later is fine (Raw frames marks them).
    for v in (auto_out or {}).values():
        if v.get("n"): add("left_out", v["n"], "base", agree=int(round(float(v.get("agree") or 0))))
    n_of = {s.get("id"): s["n"] for s in sides or [] if s.get("active", True)}
    for m in missing or []:
        n = n_of.get(m.get("id"))
        if n is not None and float(m.get("patch_cm2") or 0) >= MISSING_CM2 and float(m.get("pct") or 0) >= MISSING_PCT:
            add("missing", n, "model", cm2=int(round(float(m["patch_cm2"]))))
    items.sort(key=lambda i: i["n"])
    share = (model_stats or {}).get("biggest_share")
    if share is not None and float(share) < LOOSE_MAIN:          # the whole model, not a side: first in the list
        main = int(round(float(share) * 100)); text, why, ask = WORDS["loose"]
        items.insert(0, dict(key="loose:model", kind="loose", text=text.format(pct=100 - main), sub=why.format(main=main), ask=ask,
                             go=("model", 0), n=0, sid=None))
    for d in deletes or []:                                       # deletes that took a different amount after the model changed
        text, why, ask = WORDS["delete_off"]; pct = int(round(100 * float(d["drift"]))) if d.get("drift") is not None else 0
        items.append(dict(key="delete:%s" % d["oid"], kind="delete_off", text=text.format(num=d["num"], pct=pct),
                          sub=why.format(removed=format(d["removed"], ",")), ask=ask, go=(d.get("stage", "meshed"), 0), n=0, sid=None,
                          tok=d["tok"], oid=d["oid"], num=d["num"], removed=d["removed"]))
    return items


def _button(text, look, tip=None):
    from app2.qt.widgets import button
    b = button(text, None, tip); b.setObjectName({"go": "CheckGo", "fine": "CheckFine"}.get(look, "CheckQuiet")); return b


class CheckRow(QFrame):
    """One thing to check. Closed: picture, title, why. Opened (clicked): also the question and its answers. Done: a
    tick, the title and the answer given, in gray."""
    clicked = Signal(object)
    acted = Signal(object, str)                           # (item, action)

    def __init__(self, item, done=None, thumb=None, parent=None):
        super().__init__(parent); self.item = item; self.done = done; self.setObjectName("CheckRow")
        self.setCursor(Qt.CursorShape.PointingHandCursor); self.setProperty("open", False)
        # closed: a small picture beside the title; opened: the picture large under the title, everything full width
        outer = QVBoxLayout(self); outer.setContentsMargins(8, 6, 8, 6); outer.setSpacing(4)
        h = QHBoxLayout(); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(8); outer.addLayout(h)
        self.pic = QLabel(); self.pic.setFixedSize(40, 40); self.pic.setStyleSheet("background: #12161b; border-radius: 6px; color: %s;" % T["ink3"])
        self.big = QLabel(); self.big.setAlignment(Qt.AlignmentFlag.AlignCenter); self.big.setFixedHeight(120)
        self.big.setStyleSheet("background: #12161b; border-radius: 6px;"); self.big.hide(); self.has_big = False
        pm = QPixmap(thumb) if thumb and os.path.exists(thumb) else None
        if pm is not None and not pm.isNull():
            self.pic.setPixmap(pm.scaled(40, 40, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation))
            self.big.setPixmap(pm.scaled(220, 112, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)); self.has_big = True
        else:
            self.pic.setText(str(item["n"]) if item["n"] else "◆"); self.pic.setAlignment(Qt.AlignmentFlag.AlignCenter); self.pic.setFont(ui_font(14, QFont.Weight.Bold))
        h.addWidget(self.pic, 0, Qt.AlignmentFlag.AlignTop)
        v = QVBoxLayout(); v.setSpacing(3); v.setContentsMargins(0, 0, 0, 0); h.addLayout(v, 1)
        self.text = QLabel(("✓ " if done else "") + item["text"]); self.text.setFont(ui_font(13, QFont.Weight.DemiBold)); self.text.setWordWrap(True)
        self.sub = QLabel(WORDS["done"].get(done, "") if done else item["sub"]); self.sub.setFont(ui_font(12)); self.sub.setWordWrap(True)
        self.ask = QLabel(item.get("ask", "")); self.ask.setFont(ui_font(12, QFont.Weight.DemiBold)); self.ask.setWordWrap(True)
        self.ask.setStyleSheet("color: %s; background: transparent;" % T["ink"])
        v.addWidget(self.text); v.addWidget(self.sub)
        outer.addWidget(self.big); outer.addWidget(self.ask)
        self.buttons = {}
        box = QVBoxLayout(); box.setContentsMargins(0, 2, 0, 0); box.setSpacing(4)
        for act, words, look in ([] if done else item.get("actions") or WORDS["actions"].get(item["kind"], [])):
            b = _button(words, look); b.clicked.connect(lambda _=False, a=act: self.acted.emit(self.item, a)); box.addWidget(b); self.buttons[act] = b
        self.later = _button(WORDS["not_yet"], "quiet", "Keep it on the list for now"); self.later.clicked.connect(lambda: self.set_open(False))
        if not done: box.addWidget(self.later)
        outer.addLayout(box)
        if done == "fine" and item["kind"] == "left_out": self.sub.setText(WORDS["done"]["kept"])
        self.setToolTip(item["text"] + ". " + item["sub"]); self.set_seen(False); self.set_open(False)

    def set_open(self, on):
        on = bool(on) and not self.done
        self.setProperty("open", on); self.style().unpolish(self); self.style().polish(self)
        self.ask.setVisible(on); self.later.setVisible(on)
        self.pic.setVisible(not on); self.big.setVisible(on and self.has_big)
        for b in self.buttons.values(): b.setVisible(on)

    def set_seen(self, seen):
        self.seen = seen
        if self.done: tc, sc = T["kept"], T["ink3"]
        else: tc, sc = (T["ink2"], T["ink3"]) if seen else (T["warn"], T["ink2"])
        self.text.setStyleSheet("color: %s; background: transparent;" % tc)
        self.sub.setStyleSheet("color: %s; background: transparent;" % sc)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton and self.rect().contains(e.position().toPoint()): self.clicked.emit(self.item)
        super().mouseReleaseEvent(e)


class CheckList(QFrame):
    """Hidden when there is nothing to check. Rows stay, ticked, once answered; more rows than fit scroll in a box like
    the stage list's, with the scroll bar in the same gutter."""
    go = Signal(object)                                   # the item's go: ("base", 6)
    act = Signal(object, str)                             # (item, action) for the page: "use", "fixbase", "mark", "fine"

    def __init__(self, parent=None):
        super().__init__(parent); self.items = []; self.rows = []; self.seen = set(); self.max_rows = 3
        self.done = {}                                    # key: the answer given; kept while the thing is still there
        self.done_gone = {}                               # key: (item, answer) of answered rows whose thing went away, until the next build
        self.all_items = []; self.open_key = None; self.thumb_for = None; self._sig = None
        self.tried = {}                                   # key: the last answer meant to fix it (use, fixbase, mark, manual, edit)
        self.setStyleSheet("QFrame#CheckRow { border: none; border-radius: 6px; background: transparent; }"
                           "QFrame#CheckRow:hover { background: %(raised)s; }"
                           "QFrame#CheckRow[open=\"true\"] { background: %(raised)s; border-left: 3px solid %(accent)s; }"
                           "QPushButton#CheckFine { background: transparent; color: %(kept)s; border: 1px solid %(kept)s; border-radius: 6px;"
                           " padding: 3px 10px; font-weight: 600; }"
                           "QPushButton#CheckFine:hover { background: %(kept)s; color: %(on_color)s; }"
                           "QPushButton#CheckGo { background: transparent; color: %(accent_hi)s; border: 1px solid %(accent)s; border-radius: 6px;"
                           " padding: 3px 10px; font-weight: 600; }"
                           "QPushButton#CheckGo:hover { background: %(accent)s; color: %(on_color)s; }"
                           "QPushButton#CheckQuiet { background: transparent; color: %(ink2)s; border: none; padding: 3px 10px; }"
                           "QPushButton#CheckQuiet:hover { color: %(ink)s; }"
                           "QFrame#CheckBody { background: transparent; border: none; }"
                           "QScrollArea { background: transparent; border: none; } QScrollArea > QWidget > QWidget { background: transparent; }"
                           "QScrollBar:vertical { background: transparent; width: 12px; margin: 2px; border: none; }"
                           "QScrollBar::handle:vertical { background: #4b5663; border-radius: 3px; min-height: 24px; }"
                           "QScrollBar::handle:vertical:hover { background: #5b6673; }"
                           "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }"
                           "QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }"
                           # the header is the divider between the stage list and this list (user, 2026-11-28)
                           "QPushButton#CheckHead { background: transparent; border: none; border-radius: 0; border-top: 1px solid %(line)s; text-align: left;"
                           " padding: 8px 0 4px 10px; color: %(ink)s; }"
                           "QPushButton#CheckHead:hover { color: %(accent_hi)s; }" % T)
        self.collapsed = False; self.max_px = None; self.keep_folded = False          # the column's cap on the rows' height (set by the page)
        self.v = QVBoxLayout(self); self.v.setContentsMargins(0, 8, 0, 0); self.v.setSpacing(4)   # room under the stage box
        from app2.qt.widgets import button
        self.head = button(WORDS["title"], None, "Fold or open the list"); self.head.setObjectName("CheckHead")
        self.head.setFont(ui_font(13, QFont.Weight.DemiBold)); self.head.clicked.connect(lambda: self.set_collapsed(not self.collapsed))
        hrow = QHBoxLayout(); hrow.setContentsMargins(0, 0, 10, 0); hrow.addWidget(self.head)   # the divider ends where the boxes do, not in the scroll bar's gutter
        self.v.addLayout(hrow)
        # the rows sit in a box like the stage list's, and the scroll bar in the same gutter right of it, never over the rows
        self.body = QFrame(); self.body.setObjectName("CheckBody"); self.rv = QVBoxLayout(self.body)
        self.rv.setContentsMargins(6, 6, 6, 6); self.rv.setSpacing(4); self.rv.addStretch(1)
        self.scroll = QScrollArea(); self.scroll.setWidgetResizable(True); self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff); self.scroll.setWidget(self.body)
        from app2.qt.widgets import boxed_scroll                   # the box stays put and the bar sits outside it, as on the stage list
        self.scroll_row = boxed_scroll(self.scroll); self._gutter = self.scroll_row.gutter
        self.v.addWidget(self.scroll_row)
        self.more = QLabel(""); self.more.setProperty("role", "hint"); self.more.setContentsMargins(10, 2, 0, 0); self.v.addWidget(self.more)
        self.hide()

    # ---- what is shown
    def _shown(self):
        """(item, answer or None) in side order: the open things, the answered ones, and answered ones gone since."""
        keys = {i["key"] for i in self.all_items}
        rows = [(i, self.done.get(i["key"])) for i in self.all_items] + [v for k, v in self.done_gone.items() if k not in keys]
        return sorted(rows, key=lambda r: (r[0]["n"], r[0]["key"]))

    def set_items(self, items):
        items = [self._escalate(i) for i in (items or [])]; keys = {i["key"] for i in items}
        for k in [k for k in self.done if k not in keys]:                 # answered and now gone (Use it again worked): keep it ticked
            old = next((i for i in self.all_items if i["key"] == k), None)
            if old is not None: self.done_gone[k] = (old, self.done[k])
            del self.done[k]
        self.all_items = items
        shown = self._shown(); sig = [(i["key"], a) for i, a in shown]
        if sig == self._sig: return
        self._sig = sig; self.items = [i for i, a in shown if a is None]; self.seen &= keys
        if self.open_key not in {i["key"] for i in self.items}: self.open_key = None
        for r in self.rows: self.rv.removeWidget(r); r.hide(); r.deleteLater()      # hidden now: a pending delete still painted under the new rows
        self.rows = []
        for i, a in shown:
            thumb = self.thumb_for(i.get("sid")) if self.thumb_for and i.get("sid") else None
            r = CheckRow(i, a, thumb); r.set_seen(i["key"] in self.seen); r.set_open(i["key"] == self.open_key)
            r.clicked.connect(self._pick); r.acted.connect(self._acted)
            self.rv.insertWidget(self.rv.count() - 1, r); self.rows.append(r)
        left = len(self.rows) - min(len(self.rows), self.max_rows)
        self.more.setText(WORDS["more"].format(n=left) if left > 0 else ""); self.more.setVisible(left > 0 and not self.collapsed)
        self.setVisible(bool(self.rows)); self._head(); self._fit()

    def _head(self):
        n = len(self.rows); done = n - len(self.items)
        count = WORDS["all_done"] if n and not self.items else WORDS["progress"].format(done=done, n=n) if done else str(n)
        self.head.setText("%s %s · %s" % ("▸" if self.collapsed else "▾", WORDS["title"], count))

    def _fit(self):
        """The card shows max_rows rows; more scroll."""
        w = max(120, (self.scroll.viewport().width() or self.width() - self._gutter) - 12)
        hs = [r.heightForWidth(w) if r.hasHeightForWidth() else r.sizeHint().height() for r in self.rows]
        shown = hs[:self.max_rows]
        want = sum(shown) + 4 * max(0, len(shown) - 1) + 14 if shown else 0
        full = sum(hs) + 4 * max(0, len(hs) - 1) + 14 if hs else 0
        if shown: want = min(max(want, getattr(self, "_tall", 0)), full)    # answering rows does not shrink the card while more are below
        self._tall = want
        if self.max_px: want = min(want, max(60, self.max_px))      # never more than its share of the column (2026-11-28)
        import itertools
        ends = list(itertools.accumulate(h + 4 for h in hs)); left = sum(1 for e in ends if e - 4 + 14 > want + 2)   # rows not (fully) in view
        self.more.setText(WORDS["more"].format(n=left) if left > 0 else ""); self.more.setVisible(left > 0 and not self.collapsed)
        self.scroll.setFixedHeight(want)          # the gutter bar beside the box scrolls it: the area's own bar stays off (two bars, 2026-11-29)

    def set_max_px(self, px):
        if px != self.max_px: self.max_px = px; self._fit()

    def resizeEvent(self, e):
        super().resizeEvent(e); self._fit()

    def set_max_rows(self, n):
        if n != self.max_rows: self.max_rows = n; self._sig = None; self.set_items(self.all_items)

    def set_collapsed(self, on):
        self.collapsed = bool(on); self.scroll_row.setVisible(not on)
        self.more.setVisible(not on and bool(self.more.text())); self._head()

    def forget_seen(self):
        """A new build ended: every open row counts as new again, answered rows whose thing went away drop off, and the
        card opens (not on Edit: the tools come first there)."""
        self.seen = set(); self.done_gone = {}; self._sig = None; self._tall = 0; self.set_items(self.all_items)
        if not self.keep_folded: self.set_collapsed(False)

    # ---- answers
    def _acted(self, item, action):
        """Ticks the row (Mark the base leaves it open: it is done once the base is marked and built), tells the page,
        then opens the next open row."""
        if action in ("use", "fixbase", "mark", "manual", "edit", "deepclean", "editmodel"): self.tried[item["key"]] = action
        if action not in ("mark", "manual", "edit", "editmodel", "showdel", "model"):
            self.done[item["key"]] = action; self._sig = None; self.set_items(self.all_items)
        self.act.emit(item, action)
        if action in ("fine", "use"):
            nxt = self.first(unseen_only=True)
            if nxt is not None: self._pick(nxt)

    def _escalate(self, item):
        """A thing back after an answer meant to fix it (and not answered since): says what was tried and offers the
        hands-on tools, keeping the row's own "it is fine" answer."""
        tried = self.tried.get(item["key"])
        if tried is None or item["key"] in self.done or item["key"] in self.done_gone: return item
        fine = [a for a in WORDS["actions"].get(item["kind"], []) if a[0] == "fine"]
        if item["kind"] == "loose":                            # the whole model: Edit is the hands-on tool, there is no side base
            return dict(item, again=tried, sub=WORDS["again"][tried] + " " + item["sub"], ask=WORDS["again_ask_model"],
                        actions=[("editmodel", "Delete in Edit", "go")] + fine)
        return dict(item, again=tried, sub=WORDS["again"][tried] + " " + item["sub"], ask=WORDS["again_ask"],
                    actions=WORDS["again_actions"] + fine)

    def _pick(self, item):
        """Opens this row and goes to its place; an answered row only goes there."""
        if item["key"] not in self.done and item["key"] not in self.done_gone:
            self.seen.add(item["key"]); self.open_key = item["key"]
        for r in self.rows:
            if r.item["key"] == item["key"]: r.set_seen(True)
            r.set_open(r.item["key"] == self.open_key)
        self._fit(); self.go.emit(item["go"])

    def first(self, unseen_only=False):
        """The first open row not looked at yet (else the first open one), for the notice's Show me button."""
        nxt = next((i for i in self.items if i["key"] not in self.seen), None)
        return nxt if (nxt is not None or unseen_only) else (self.items[0] if self.items else None)
