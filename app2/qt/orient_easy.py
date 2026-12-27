# SPDX-License-Identifier: AGPL-3.0-or-later
"""The quick way to say which side of the model is its front and which is its top: a small card inside the Build view,
above the corner cube. The view stays free to turn while it is open. The page does the turning (BuildStepPage
_orient_from_view); this is only the card."""
from PySide6.QtCore import QEvent, QPoint, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout

from app2.qt import build_words as W
from app2.qt.theme import T, ui_font
from app2.qt.widgets import button

WIDTH = 318
EDGE = 10                      # px kept between the card and the view's edges
TOP = 44                       # the view's own label sits above this
CLEAR = 24                     # px kept between the card and the middle of the view, where the model is drawn


class OrientEasyPanel(QFrame):
    front_clicked = Signal()
    top_clicked = Signal()
    done_clicked = Signal()

    def __init__(self, parent, view=None):
        super().__init__(parent); self.view = view; self.setObjectName("KeysSheet"); self.setFixedWidth(WIDTH)
        words = W.ORIENT_EASY
        v = QVBoxLayout(self); v.setContentsMargins(14, 12, 14, 12); v.setSpacing(8)
        self.text = QLabel(words["text"]); self.text.setWordWrap(True); self.text.setFont(ui_font(13))
        self.later = QLabel(words["later"]); self.later.setWordWrap(True); self.later.setFont(ui_font(12))
        self.later.setStyleSheet("color: %s;" % T["ink2"])
        self.state = QLabel(""); self.state.setWordWrap(True); self.state.setFont(ui_font(12))
        self.state.setStyleSheet("color: %s;" % T["kept"])
        row = QHBoxLayout(); row.setContentsMargins(0, 0, 0, 0); row.setSpacing(6)
        self.front_b = button(words["front"], "build"); self.top_b = button(words["top"], "build"); self.done_b = button(words["done"], None)
        for b in (self.front_b, self.top_b, self.done_b): b.setFixedHeight(34)
        row.addWidget(self.front_b, 1); row.addWidget(self.top_b, 1); row.addWidget(self.done_b)
        v.addWidget(self.text); v.addLayout(row); v.addWidget(self.state); v.addWidget(self.later)
        self.front_b.clicked.connect(self.front_clicked.emit); self.top_b.clicked.connect(self.top_clicked.emit)
        self.done_b.clicked.connect(self.done_clicked.emit)
        self.was_set = set(); self.hide()
        # The cube moves when its view resizes and when a pane above it moves (Compare on or off): the card goes with it.
        watched = getattr(view, "nav_cube", None)
        while watched is not None and watched is not parent:
            watched.installEventFilter(self); watched = watched.parentWidget()
        parent.installEventFilter(self)

    def open(self):
        self.show(); self.show_set(())

    def show_set(self, names):
        """Say under the buttons which of "front" and "top" this card has set and still holds (none: no line)."""
        self.was_set = set(names); self._say(); self.place()

    def _say(self):
        words = W.ORIENT_EASY
        self.state.setText(words["set_both"] if self.was_set >= {"front", "top"} else words["set_front"] if "front" in self.was_set
                           else words["set_top"] if "top" in self.was_set else "")
        self.state.setVisible(bool(self.was_set))
        self._fit(self.width())

    def _fit(self, width):
        """Take this width and the height its wrapped lines need at it."""
        self.setFixedWidth(width)
        for label in (self.text, self.later, self.state):
            # measured with the last fixed height let go: under the app's style sheet that height came back in the answer,
            # so the card grew a little with every call
            label.ensurePolished(); label.setMinimumHeight(0); label.setMaximumHeight(16777215)
            label.setFixedHeight(label.heightForWidth(width - 28) + 2)
        box = self.layout(); box.invalidate(); self.resize(width, box.totalHeightForWidth(width))      # a line just shown or hidden counts at once

    def place(self):
        """Left edge of the main view, just above its corner cube. When that would cover the middle of the view (a short
        or narrow view), under the view's label instead; when it still would, narrower there so it ends left of the
        middle, or (no room for that) without its last line, so it ends above the middle."""
        parent = self.parentWidget()
        if parent is None or self.isHidden(): return
        cube = getattr(self.view, "nav_cube", None)
        left, above, middle = EDGE, TOP, parent.rect().center()
        self.later.setVisible(True); self._fit(WIDTH)
        if cube is not None:
            at = cube.mapTo(parent, QPoint(0, 0)); left = at.x() + EDGE; above = at.y() - self.height() + 18     # the cube's widget has empty room at its top
            middle = self.view.mapTo(parent, self.view.rect().center())
        x = max(EDGE, min(left, parent.width() - self.width() - EDGE))
        for y in (max(TOP, min(above, parent.height() - self.height() - EDGE)), TOP):
            if not self.rect().translated(x, y).adjusted(-CLEAR, -CLEAR, CLEAR, CLEAR).contains(middle): break
        else:
            room = middle.x() - CLEAR - x; fits = room >= self.layout().minimumSize().width()      # the three buttons side by side
            self.later.setVisible(fits); self._fit(room if fits else WIDTH)
        self.move(x, y); self.raise_()

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Move): self.place()
        return False
