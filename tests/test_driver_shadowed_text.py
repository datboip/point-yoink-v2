# SPDX-License-Identifier: AGPL-3.0-or-later
"""The developer driver lists and clicks widgets that keep a label in an attribute named text (it crashed with
"QLabel object is not callable" on the YOLO cards and To check rows, 2026-12-01)."""
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QWidget, QVBoxLayout


class Card(QPushButton):
    def __init__(self, title):
        super().__init__(title); self.text = QLabel(title)          # shadows QPushButton.text()


def test_controls_and_texts_survive_a_shadowed_text():
    app = QApplication.instance() or QApplication([])
    from app2.diagnostics.driver import Driver
    win = QWidget(); v = QVBoxLayout(win); v.addWidget(Card("Deep Clean")); v.addWidget(QLabel("Smoothest")); win.show(); app.processEvents()
    d = Driver.__new__(Driver)
    rows = d._controls()
    assert any(r[2] == "Deep Clean" for r in rows)
    texts = d.cmd_texts({})["texts"]
    assert "Smoothest" in texts
    win.close()
