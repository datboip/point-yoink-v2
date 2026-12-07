# SPDX-License-Identifier: AGPL-3.0-or-later
"""2.0.8: every YOLO Advanced setting has a "?" with plain help that fits its card."""
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QApplication, QWidget


def test_each_setting_has_help_that_fits():
    app = QApplication.instance() or QApplication([])
    from app2.qt.onetap import OneTapDialog, SETTING_HELP
    from app2.qt.help_text import HelpButton
    parent = QWidget(); parent.resize(1400, 1000); d = OneTapDialog(parent)
    buttons = {b.title: b for b in d.findChildren(HelpButton)}
    for name in ('Build method', 'Detail size', 'Remove loose pieces', 'Smooth passes', 'Frames per side', 'Surface quality', 'Smooth strength'):
        assert name in buttons and SETTING_HELP[name]
        assert '—' not in SETTING_HELP[name]
        buttons[name].open_help(); card = parent._help_card
        bounds = QFontMetrics(card.text.font()).boundingRect(QRect(0, 0, 316, 2000), int(Qt.TextFlag.TextWordWrap), card.text.text())
        assert bounds.height() <= card.text.height(), name
        card.hide()


def test_the_advanced_line_does_not_repeat_the_description():
    app = QApplication.instance() or QApplication([])
    from app2.qt.onetap import OneTapDialog, HINTS
    parent = QWidget(); d = OneTapDialog(parent); d.set_mode(True)
    for key in ('custom', 'today'):
        d.current = key; d._refresh_hint()
        assert HINTS.get(key, '') not in d.hint.text() or not HINTS.get(key)
