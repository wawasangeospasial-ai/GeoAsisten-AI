# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Komponen UI kecil: dialog Rincian Aksi dan input chat yang tinggi otomatis."""

from typing import Any, Dict, List, Optional

from qgis.PyQt.QtCore import QEvent, Qt, pyqtSignal
from qgis.PyQt.QtGui import QFontMetrics
from qgis.PyQt.QtWidgets import QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget

from ..core.actions import format_action_entries


class ActionDetailsDialog(QDialog):
    """Jendela baca-saja berisi semua aksi tool AI pada satu sesi (argumen dan hasil lengkap)."""

    def __init__(self, session_name: str, entries: List[Dict[str, Any]], parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle(f"Rincian Aksi AI — {session_name}")
        self.resize(760, 540)
        layout = QVBoxLayout(self)
        info = QLabel(
            "Semua tool yang dijalankan AI pada sesi ini, lengkap dengan argumen dan hasil. "
            "Hanya-baca. API key disamarkan.",
            self,
        )
        info.setWordWrap(True)
        layout.addWidget(info)
        self.text = QPlainTextEdit(self)
        self.text.setReadOnly(True)
        self.text.setPlainText(format_action_entries(entries))
        layout.addWidget(self.text, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        btn_copy = QPushButton("Salin semua", self)
        btn_copy.clicked.connect(self._copy_all)
        btn_close = QPushButton("Tutup", self)
        btn_close.clicked.connect(self.accept)
        row.addWidget(btn_copy)
        row.addWidget(btn_close)
        layout.addLayout(row)

    def _copy_all(self) -> None:
        self.text.selectAll()
        self.text.copy()


class AutoResizingPromptTextEdit(QPlainTextEdit):
    """Input teks multi-baris yang menyesuaikan tinggi otomatis dan mendukung Enter/Shift+Enter."""

    submitRequested = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None, min_lines: int = 1, max_lines: int = 5):
        super().__init__(parent)
        self._min_lines = max(1, min_lines)
        self._max_lines = max(self._min_lines, max_lines)
        self.setTabChangesFocus(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.textChanged.connect(self._adjust_height)
        self._adjust_height()

    def _line_height(self) -> int:
        fm = QFontMetrics(self.font())
        lh = fm.lineSpacing()
        return lh if lh > 0 else 18

    def _adjust_height(self) -> None:
        doc_lines = max(1, int(self.document().lineCount()))
        clamped = max(self._min_lines, min(self._max_lines, doc_lines))
        margins = self.contentsMargins()
        frame_w = self.frameWidth() * 2
        total_h = clamped * self._line_height() + margins.top() + margins.bottom() + frame_w + 10
        self.setFixedHeight(max(34, total_h))

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._adjust_height()

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                super().keyPressEvent(event)
                return
            event.accept()
            self.submitRequested.emit()
            return
        super().keyPressEvent(event)
