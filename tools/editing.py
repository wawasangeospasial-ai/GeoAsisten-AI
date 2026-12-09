# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Tool sesi edit layer (start, save, rollback, undo, redo, status)."""

from typing import Any, Dict

from .context import ToolContext
from ..core.safe_utils import swallow


def build_editing_tools(ctx: ToolContext, shared: Dict[str, Any]) -> Dict[str, Any]:
    """Tool sesi edit layer (start, save, rollback, undo, redo, status)."""
    _check_stop = ctx.check_stop
    _log_step = ctx.log_step
    confirm_bridge = ctx.confirm_bridge
    confirm_action = ctx.confirm_action
    _to_bool = shared["_to_bool"]
    _vector_layer_or_raise = shared["_vector_layer_or_raise"]

    def _pending_edit_counts(lyr: Any) -> Dict[str, int]:
        try:
            buf = lyr.editBuffer()
            if buf is None:
                return {}
            return {
                "fitur_ditambah": len(buf.addedFeatures()),
                "fitur_dihapus": len(buf.deletedFeatureIds()),
                "nilai_atribut_diubah": len(buf.changedAttributeValues()),
                "geometri_diubah": len(buf.changedGeometries()),
            }
        except Exception:
            return {}

    def tool_edit_mode(layer_name: str, action: str = "status", keep_editing: Any = False) -> Dict[str, Any]:
        """Mode edit layer vektor: action = start | save | rollback | undo | redo | status. 'save' dan 'rollback' meminta konfirmasi pengguna."""
        _check_stop()
        lyr = _vector_layer_or_raise(layer_name, "mode edit")
        act = str(action or "status").strip().lower()
        if act not in ("start", "save", "rollback", "undo", "redo", "status"):
            raise RuntimeError("action harus salah satu dari: start, save, rollback, undo, redo, status.")

        def _status() -> Dict[str, Any]:
            stack = lyr.undoStack() if hasattr(lyr, "undoStack") else None
            return {
                "layer": lyr.name(),
                "dalam_mode_edit": bool(lyr.isEditable()),
                "ada_perubahan_belum_disimpan": bool(lyr.isModified()),
                "bisa_undo": bool(stack is not None and stack.canUndo()),
                "bisa_redo": bool(stack is not None and stack.canRedo()),
                "perubahan_tertunda": _pending_edit_counts(lyr),
            }

        if act == "status":
            return _status()
        if act == "start":
            if lyr.isEditable():
                return {**_status(), "pesan": "Layer sudah dalam mode edit."}
            if not lyr.startEditing():
                raise RuntimeError(f"Layer '{lyr.name()}' tidak dapat diedit (sumber data hanya baca atau tidak mendukung edit).")
            _log_step(f"Mode edit layer '{lyr.name()}' dimulai.")
            return _status()
        if not lyr.isEditable():
            raise RuntimeError(f"Layer '{lyr.name()}' tidak dalam mode edit. Mulai dulu dengan action 'start'.")
        if act in ("undo", "redo"):
            stack = lyr.undoStack()
            if act == "undo":
                if stack is None or not stack.canUndo():
                    raise RuntimeError("Tidak ada langkah yang bisa di-undo.")
                stack.undo()
            else:
                if stack is None or not stack.canRedo():
                    raise RuntimeError("Tidak ada langkah yang bisa di-redo.")
                stack.redo()
            _log_step(f"{act} pada layer '{lyr.name()}'.")
            return _status()
        pending = _pending_edit_counts(lyr)
        pending_text = ", ".join(f"{k}={v}" for k, v in pending.items() if v) or "tidak terdeteksi"
        if act == "rollback":
            if lyr.isModified():
                if confirm_bridge is None:
                    raise RuntimeError("Membuang perubahan edit memerlukan konfirmasi pengguna, yang tidak tersedia; tidak dijalankan.")
                approved = bool(confirm_action(
                    f"Buang SEMUA perubahan edit yang belum disimpan pada layer '{lyr.name()}'?\nPerubahan tertunda: {pending_text}."
                ))
                _check_stop()
                if not approved:
                    raise RuntimeError(
                        f"Pembuangan perubahan layer '{lyr.name()}' tidak disetujui pengguna; perubahan tetap ada. "
                        "Jangan mengulanginya atas inisiatif sendiri."
                    )
            if not lyr.rollBack():
                raise RuntimeError(f"Gagal membatalkan edit pada layer '{lyr.name()}'.")
            _log_step(f"Edit layer '{lyr.name()}' dibatalkan (rollback).")
            return _status()
        # act == "save"
        if confirm_bridge is None:
            raise RuntimeError("Menyimpan edit ke sumber data memerlukan konfirmasi pengguna, yang tidak tersedia; tidak dijalankan.")
        src = str(lyr.source() or "").split("|")[0]
        approved = bool(confirm_action(
            f"Simpan perubahan edit ke sumber data layer '{lyr.name()}'?\nSumber: {src}\nPerubahan tertunda: {pending_text}."
        ))
        _check_stop()
        if not approved:
            raise RuntimeError(
                f"Penyimpanan edit layer '{lyr.name()}' tidak disetujui pengguna; perubahan belum disimpan. "
                "Jangan mengulanginya atas inisiatif sendiri."
            )
        keep = _to_bool(keep_editing, "keep_editing")
        try:
            committed = bool(lyr.commitChanges(not keep))
        except TypeError:
            committed = bool(lyr.commitChanges())
        if not committed:
            errors = []
            try:
                errors = list(lyr.commitErrors())
            except Exception as _exc:
                swallow(_exc, 'editing')
            raise RuntimeError(f"Gagal menyimpan edit layer '{lyr.name()}': " + "; ".join(str(e) for e in errors[:5]))
        _log_step(f"Edit layer '{lyr.name()}' disimpan ke sumber data.")
        return {**_status(), "pesan": "Perubahan disimpan ke sumber data."}

    return {
        "_pending_edit_counts": _pending_edit_counts,
        "tool_edit_mode": tool_edit_mode,
    }
