# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Konfirmasi pengguna untuk aksi berisiko (jembatan lintas thread UI <-> worker)."""

import threading
from typing import Any, Dict, Optional

from qgis.PyQt.QtCore import QObject, QThread, Qt, pyqtSignal
from qgis.PyQt.QtWidgets import QApplication, QMessageBox, QWidget
from qgis.utils import iface

from .state import UserCancelledError
from .safe_utils import swallow


def require_user_confirmation(confirm_bridge: Any, message: str) -> bool:
    """Fail-closed: tindakan destruktif tidak boleh lolos tanpa jembatan konfirmasi."""
    if confirm_bridge is None or not callable(getattr(confirm_bridge, "ask", None)):
        return False
    try:
        return bool(confirm_bridge.ask(str(message)))
    except Exception:
        return False


class ConfirmationBridge(QObject):
    """Menjembatani permintaan konfirmasi aksi destruktif dari thread worker ke main thread UI."""

    confirm_requested = pyqtSignal(str, object)

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._lock = threading.Lock()
        self._event = threading.Event()
        self._answer = False
        self._cancelled = False
        self._stop_event: Optional[threading.Event] = None
        self.confirm_requested.connect(self._on_confirm_requested, Qt.ConnectionType.QueuedConnection)

    def set_stop_event(self, stop_event: Optional[threading.Event]) -> None:
        with self._lock:
            self._stop_event = stop_event

    def _is_stopped_safe(self) -> bool:
        with self._lock:
            ev = self._stop_event
        return bool(ev is not None and ev.is_set())

    def _safe_parent_window(self) -> Optional[QWidget]:
        try:
            if iface is not None:
                return iface.mainWindow()
        except Exception as _exc:
            swallow(_exc, 'confirmation')
        return None

    def _on_confirm_requested(self, message: str, holder: object) -> None:
        try:
            parent_win = self._safe_parent_window()
            reply = QMessageBox.question(
                parent_win,
                "Konfirmasi Aksi GeoAsisten AI by Wasgeo",
                message,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            allowed = reply == QMessageBox.StandardButton.Yes
        except Exception:
            allowed = False

        if isinstance(holder, dict):
            holder["allowed"] = allowed
            holder["done"] = True
        with self._lock:
            self._answer = allowed
            self._event.set()

    def ask(self, message: str) -> bool:
        if self._is_stopped_safe():
            raise UserCancelledError("Proses dihentikan oleh pengguna.")

        app = QApplication.instance()
        if app is not None and QThread.currentThread() == app.thread():
            parent_win = self._safe_parent_window()
            reply = QMessageBox.question(
                parent_win,
                "Konfirmasi Aksi GeoAsisten AI by Wasgeo",
                message,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                raise UserCancelledError("Aksi dibatalkan oleh pengguna.")
            return True

        holder: Dict[str, Any] = {"allowed": False, "done": False}
        with self._lock:
            self._event.clear()
            self._answer = False
            self._cancelled = False

        self.confirm_requested.emit(message, holder)

        while not holder["done"]:
            if self._is_stopped_safe():
                with self._lock:
                    self._cancelled = True
                raise UserCancelledError("Proses dihentikan oleh pengguna.")
            if self._event.wait(timeout=0.1):
                break

        if self._cancelled or self._is_stopped_safe():
            raise UserCancelledError("Proses dibatalkan oleh pengguna.")

        with self._lock:
            if not self._answer:
                raise UserCancelledError("Aksi dibatalkan oleh pengguna.")
            return True
