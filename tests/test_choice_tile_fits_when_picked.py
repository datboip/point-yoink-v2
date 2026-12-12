"""A picked tile shows its words in bold with a thicker border. "Smart frames" lost its first and last letters that way
(user, 2026-12-07). The picked tile gives up side padding so the bold words fit wherever the plain ones did."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtGui import QFont, QFontMetrics
from PySide6.QtWidgets import QApplication, QStyle, QStyleOptionButton
from app2.qt import theme
from app2.qt.choice_group import ChoiceGroup


def room(b):
    o = QStyleOptionButton(); b.initStyleOption(o)
    return b.style().subElementRect(QStyle.SubElement.SE_PushButtonContents, o, b).width()


def test_bold_words_fit_in_a_picked_tile():
    app = QApplication.instance() or QApplication([]); theme.install(app)
    g = ChoiceGroup(3)
    for t in ("Continuous", "Single shot", "Burst", "Smart frames", "Live build"): g.addItem(t)
    g.resize(g.minimumSizeHint().width(), g.sizeHint().height()); g.show(); app.processEvents()   # as narrow as the panel can make it
    try:
        for i, b in enumerate(g._buttons):
            g.setCurrentIndex(i); b.ensurePolished(); app.processEvents()
            f = QFont(b.font()); f.setPixelSize(15); f.setWeight(QFont.Weight.DemiBold); need = QFontMetrics(f).horizontalAdvance(b.text())
            assert room(b) >= need, (b.text(), room(b), need, b.width())
    finally: g.close()
