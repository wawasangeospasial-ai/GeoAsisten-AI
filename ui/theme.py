# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Tema dan stylesheet panel (terang/gelap/otomatis)."""

from typing import Optional

from qgis.PyQt import QtGui
from qgis.PyQt.QtWidgets import QApplication, QWidget

from ..core.settings_store import normalize_font_size, normalize_theme_mode
from ..core.safe_utils import swallow


def detect_effective_theme(theme_mode: str, widget: Optional[QWidget] = None) -> str:
    mode = normalize_theme_mode(theme_mode)
    if mode in ("light", "dark"):
        return mode
    try:
        candidates = []
        if widget is not None:
            candidates.append(widget)
            try:
                win = widget.window()
                if win is not None and win not in candidates:
                    candidates.append(win)
            except Exception as _exc:
                swallow(_exc, 'theme')
        app = QApplication.instance()
        if app is not None and app not in candidates:
            candidates.append(app)

        for target in candidates:
            if target is not None and hasattr(target, "palette"):
                pal = target.palette()
                win_col = pal.color(QtGui.QPalette.ColorRole.Window)
                if win_col.isValid():
                    return "dark" if win_col.lightness() < 128 else "light"
    except Exception as _exc:
        swallow(_exc, 'theme')
    return "light"


def build_dock_stylesheet(theme_mode: str, font_size: int, widget: Optional[QWidget] = None) -> str:
    eff = detect_effective_theme(theme_mode, widget=widget)
    fs = normalize_font_size(font_size)
    if eff == "dark":
        return f"""
        QDockWidget {{
            background-color: #181c23;
            color: #f8fafc;
            font-size: {fs}pt;
        }}
        QDockWidget::title {{
            background-color: #202733;
            color: #f8fafc;
            text-align: left;
            padding: 5px 8px;
            border: 1px solid #333d4f;
            border-radius: 3px;
            font-weight: bold;
        }}
        QWidget {{
            background-color: #181c23;
            color: #e6ecf5;
            font-size: {fs}pt;
        }}
        QPlainTextEdit {{
            background-color: #202630;
            color: #eef3fa;
            border: 1px solid #363f50;
            border-radius: 6px;
            padding: 6px 8px;
            font-size: {fs}pt;
            selection-background-color: #3b6fd8;
            selection-color: #ffffff;
        }}
        QLineEdit, QComboBox, QSpinBox {{
            background-color: #222833;
            color: #eef3fa;
            border: 1px solid #3a4457;
            border-radius: 5px;
            padding: 4px 6px;
            font-size: {fs}pt;
        }}
        QComboBox QAbstractItemView {{
            background-color: #222833;
            color: #eef3fa;
            border: 1px solid #3a4457;
            selection-background-color: #355ea8;
            selection-color: #ffffff;
        }}
        QPlainTextEdit:focus, QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{
            border: 1px solid #6394ff;
        }}
        QPushButton, QToolButton {{
            background-color: #2a313e;
            color: #eef3fa;
            border: 1px solid #434d61;
            border-radius: 5px;
            padding: 5px 10px;
            font-size: {fs}pt;
        }}
        QPushButton:hover, QToolButton:hover {{
            background-color: #353e4f;
            border-color: #56637d;
        }}
        QPushButton:pressed, QToolButton:pressed {{
            background-color: #1e242e;
        }}
        QPushButton:disabled, QToolButton:disabled {{
            background-color: #1e232c;
            color: #778196;
            border-color: #2d3544;
        }}
        QLabel {{
            background-color: transparent;
            color: #cbd5e4;
            font-size: {fs}pt;
        }}
        QScrollBar:vertical {{
            background: #1b2028;
            width: 10px;
            margin: 0px;
            border-radius: 5px;
        }}
        QScrollBar::handle:vertical {{
            background: #3d4759;
            min-height: 24px;
            border-radius: 5px;
        }}
        QScrollBar::handle:vertical:hover {{
            background: #525f78;
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
            height: 0px;
        }}
        """
    return f"""
    QDockWidget, QWidget {{
        background-color: #f7f9fc;
        color: #1b222c;
        font-size: {fs}pt;
    }}
    QDockWidget::title {{
        background-color: #e9eef5;
        color: #111827;
        padding: 5px 8px;
        border-bottom: 1px solid #cbd5e1;
        font-weight: bold;
    }}
    QPlainTextEdit {{
        background-color: #ffffff;
        color: #1b222c;
        border: 1px solid #cbd5e1;
        border-radius: 6px;
        padding: 6px 8px;
        font-size: {fs}pt;
    }}
    QLineEdit, QComboBox, QSpinBox {{
        background-color: #ffffff;
        color: #1b222c;
        border: 1px solid #cbd5e1;
        border-radius: 5px;
        padding: 4px 6px;
        font-size: {fs}pt;
    }}
    QComboBox QAbstractItemView {{
        background-color: #ffffff;
        color: #1b222c;
        border: 1px solid #cbd5e1;
        selection-background-color: #dbeafe;
        selection-color: #1e3a8a;
    }}
    QPlainTextEdit:focus, QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{
        border: 1px solid #2563eb;
    }}
    QPushButton, QToolButton {{
        background-color: #ffffff;
        color: #1b222c;
        border: 1px solid #cbd5e1;
        border-radius: 5px;
        padding: 5px 10px;
        font-size: {fs}pt;
    }}
    QPushButton:hover, QToolButton:hover {{
        background-color: #eef2f7;
    }}
    QPushButton:disabled, QToolButton:disabled {{
        background-color: #f1f5f9;
        color: #94a3b8;
        border-color: #e2e8f0;
    }}
    QLabel {{
        background-color: transparent;
        color: #334155;
        font-size: {fs}pt;
    }}
    """
