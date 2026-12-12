# SPDX-License-Identifier: AGPL-3.0-or-later
"""Find text the window cuts off or draws on top of other text (2.0.8). Tests open a window offscreen and call
problems(window): help cards that measured their text too short, tags squeezed in a picked card, and words that run
under a button kept coming back, and were found by the user instead of by the tests.

Only what is shown counts: hidden widgets, empty text and labels made to shorten their text (ElidedLabel, or a
label that already ends in "...") are left alone."""
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QAbstractButton, QLabel, QWidget

SLACK = 2                      # px a text may touch the edge (antialiasing, rounding)


def _shown(w):
    return w.isVisible() and w.width() > 0 and w.height() > 0 and not w.visibleRegion().isEmpty()


def _plain(text):
    import re
    return re.sub(r"<[^>]+>", "", text.replace("<br>", "\n").replace("&nbsp;", " ")).strip()


def _elides(w):
    name = type(w).__name__
    return name in ("ElidedLabel", "StableLabel") or getattr(w, "elide", False)


def _label_problem(w):
    text = QLabel.text(w)
    if not text or not text.strip() or _elides(w) or w.pixmap() is not None and not w.pixmap().isNull(): return None
    rich = "<" in text and ">" in text
    plain = _plain(text) if rich else text
    if plain.endswith(("...", "…")): return None
    fm = QFontMetrics(w.font()); m = w.contentsMargins(); inner_w = w.width() - m.left() - m.right(); inner_h = w.height() - m.top() - m.bottom()
    if rich:                                     # mixed sizes and bold: measured as Qt lays the label out
        from PySide6.QtGui import QTextDocument
        doc = QTextDocument(); doc.setDefaultFont(w.font()); doc.setDocumentMargin(0); doc.setHtml(text)
        if w.wordWrap(): doc.setTextWidth(max(1, inner_w))
        size = doc.size()
        if size.height() > inner_h + SLACK: return "cut off at the bottom (needs %d px, has %d)" % (size.height(), inner_h)
        if not w.wordWrap() and doc.idealWidth() > inner_w + SLACK: return "cut off at the side (needs %d px, has %d)" % (doc.idealWidth(), inner_w)
        return None
    if w.wordWrap():
        need = fm.boundingRect(QRect(0, 0, max(1, inner_w), 100000), int(Qt.TextFlag.TextWordWrap), plain).height()
        if need > inner_h + SLACK: return "cut off at the bottom (needs %d px, has %d)" % (need, inner_h)
    else:
        lines = plain.split("\n")
        need_w = max(fm.horizontalAdvance(l) for l in lines); need_h = fm.height() * len(lines)
        if need_w > inner_w + SLACK: return "cut off at the side (needs %d px, has %d)" % (need_w, inner_w)
        if need_h > inner_h + SLACK: return "cut off at the bottom (needs %d px, has %d)" % (need_h, inner_h)
    return None


def _button_problem(w):
    text = QAbstractButton.text(w).replace("&", "")
    if not text.strip() or _elides(w): return None
    need = w.sizeHint().width()                  # the style's own size: font, padding and icon as drawn
    if need > w.width() + SLACK: return "button text cut off (needs %d px, has %d)" % (need, w.width())
    return None


def _name(w):
    t = QLabel.text(w) if isinstance(w, QLabel) else QAbstractButton.text(w)
    t = _plain(t).replace("\n", " ")
    return "%s %r" % (type(w).__name__, t[:50])


def problems(root):
    """[str]: each cut-off or overlapping text shown in root and its children."""
    out = []; texts = []
    for w in [root] + root.findChildren(QWidget):
        if not _shown(w): continue
        if isinstance(w, QLabel):
            p = _label_problem(w)
            if QLabel.text(w).strip(): texts.append(w)
        elif isinstance(w, QAbstractButton) and type(w).__name__ not in ("HelpButton",):
            p = _button_problem(w)
            if QAbstractButton.text(w).strip(): texts.append(w)
        else: continue
        if p: out.append("%s: %s" % (_name(w), p))
    # overlap: two texts drawn on top of each other (not one inside the other's own children)
    rects = []
    for w in texts:
        o = w.mapTo(root, w.rect().topLeft()); r = QRect(o, w.size()).adjusted(1, 1, -1, -1)
        a = w.parentWidget()                   # only the part its parents show: text scrolled out of a list is clipped, not on top
        while a is not None and a is not root:
            r = r.intersected(QRect(a.mapTo(root, a.rect().topLeft()), a.size())); a = a.parentWidget()
        rects.append((w, r))
    for i, (a, ra) in enumerate(rects):
        for b, rb in rects[i + 1:]:
            if a.isAncestorOf(b) or b.isAncestorOf(a): continue
            hit = ra.intersected(rb)
            if hit.width() > 3 and hit.height() > 3:
                out.append("%s and %s overlap" % (_name(a), _name(b)))
    return out
