"""The view bar's "Look" and "Overlay" sit over the model: bare gray text vanished against a light part (2026-12-04)."""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from app2.qt.view_modes import ViewModes


def test_labels_carry_the_dark_pill():
    app = QApplication.instance() or QApplication([])
    lab = ViewModes._label(None, "Look"); lab.resize(lab.sizeHint()); img = lab.grab().toImage()
    c = img.pixelColor(2, img.height() // 2)                     # left of the text, inside the padding
    assert c.alpha() > 200 and max(c.red(), c.green(), c.blue()) < 40
    assert lab.sizeHint().width() >= lab.fontMetrics().horizontalAdvance("Look") + 8
