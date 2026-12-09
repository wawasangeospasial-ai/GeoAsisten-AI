# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Konteks bersama untuk seluruh tool agent (artifact, log, penghentian, konfirmasi)."""

import threading
from typing import Any, Callable, Dict, List, Optional

from qgis.core import (
    QgsProject,
)
from dataclasses import dataclass
from qgis.utils import iface

from ..core.confirmation import ConfirmationBridge, require_user_confirmation
from ..core.project_context import _resolve_layer_obj
from ..core.state import UserCancelledError
from ..core.safe_utils import swallow


@dataclass
class ToolContext:
    """Keadaan dan fungsi bersama yang dipakai seluruh builder tool."""

    artifacts: Dict[str, Any]
    step_log: List[str]
    stop_event: Optional[threading.Event]
    confirm_bridge: Optional[ConfirmationBridge]
    check_stop: Callable[[], None]
    log_step: Callable[[str], None]
    set_artifact: Callable[..., Any]
    get_artifact: Callable[..., Any]
    resolve_target_layer: Callable[..., Any]
    confirm_action: Callable[[str], bool]


def create_tool_context(
    confirm_bridge: Optional[ConfirmationBridge] = None,
    stop_event: Optional[threading.Event] = None,
    artifacts: Optional[Dict[str, Any]] = None,
    step_log: Optional[List[str]] = None,
) -> ToolContext:
    """Membuat konteks bersama (artifact, log langkah, penghentian, konfirmasi) untuk semua tool."""
    if artifacts is None:
        artifacts = {}
    if step_log is None:
        step_log = []

    def _check_stop() -> None:
        if stop_event is not None and stop_event.is_set():
            raise UserCancelledError("Eksekusi dihentikan oleh pengguna.")

    def _log_step(msg: str) -> None:
        entry = f"[Step {len(step_log) + 1}] {msg}"
        step_log.append(entry)

    def set_artifact(name: str, value: Any) -> Any:
        _check_stop()
        artifacts[str(name)] = value
        desc = value.name() if hasattr(value, "name") and callable(value.name) else str(type(value).__name__)
        _log_step(f"Artifact '{name}' disimpan ({desc}).")
        return value

    def get_artifact(name: str, default: Any = None) -> Any:
        _check_stop()
        return artifacts.get(str(name), default)

    def resolve_target_layer(explicit_ref: Any = None) -> Any:
        """Menyelesaikan layer target dengan prioritas: eksplisit -> artifact terbaru -> layer aktif -> layer pertama."""
        _check_stop()
        if explicit_ref is not None:
            # Rujukan eksplisit harus cocok persis; jangan diam-diam memakai layer aktif/layer lain.
            return _resolve_layer_obj(explicit_ref, artifacts, exact_name=True)

        for key in reversed(list(artifacts.keys())):
            val = artifacts[key]
            if hasattr(val, "isValid") and callable(val.isValid) and val.isValid():
                return val

        try:
            if iface is not None and iface.activeLayer() is not None:
                act = iface.activeLayer()
                if act.isValid():
                    return act
        except Exception as _exc:
            swallow(_exc, 'context')

        for lyr in QgsProject.instance().mapLayers().values():
            if lyr.isValid():
                return lyr
        return None

    def confirm_action(message: str) -> bool:
        _check_stop()
        return require_user_confirmation(confirm_bridge, message)

    return ToolContext(
        artifacts=artifacts,
        step_log=step_log,
        stop_event=stop_event,
        confirm_bridge=confirm_bridge,
        check_stop=_check_stop,
        log_step=_log_step,
        set_artifact=set_artifact,
        get_artifact=get_artifact,
        resolve_target_layer=resolve_target_layer,
        confirm_action=confirm_action,
    )
