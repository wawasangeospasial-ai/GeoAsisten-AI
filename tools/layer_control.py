# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Tool kontrol layer: zoom, tampil/sembunyi, ganti nama, transparansi, urutan, dan label."""

from typing import Any, Dict, Optional

from qgis.core import (
    QgsExpression,
)
from qgis.PyQt.QtGui import QColor
from qgis.utils import iface

from .context import ToolContext
from ..core.safe_utils import swallow


def build_layer_control_tools(ctx: ToolContext, shared: Dict[str, Any]) -> Dict[str, Any]:
    """Tool kontrol layer: zoom, tampil/sembunyi, ganti nama, transparansi, urutan, dan label."""
    _check_stop = ctx.check_stop
    _log_step = ctx.log_step
    resolve_target_layer = ctx.resolve_target_layer
    _layer_or_raise = shared["_layer_or_raise"]
    _layer_tree_node = shared["_layer_tree_node"]
    _refresh_canvas = shared["_refresh_canvas"]
    _refresh_layer_symbology_ui = shared["_refresh_layer_symbology_ui"]
    _same_name_count = shared["_same_name_count"]
    _to_bool = shared["_to_bool"]
    _vector_layer_or_raise = shared["_vector_layer_or_raise"]

    def tool_zoom_to_layer(layer_name: Optional[str] = None) -> bool:
        _check_stop()
        lyr = resolve_target_layer(layer_name)
        if lyr is None or not getattr(lyr, "isValid", lambda: False)():
            return False
        if iface is not None and iface.mapCanvas() is not None and hasattr(lyr, "extent"):
            ext = lyr.extent()
            if ext and not ext.isEmpty():
                iface.mapCanvas().setExtent(ext)
                iface.mapCanvas().refresh()
                _log_step(f"Zoom ke extent layer '{lyr.name()}'.")
                return True
        return False

    def tool_set_layer_visibility(layer_name: str, visible: Any = True) -> Dict[str, Any]:
        """Menampilkan atau menyembunyikan layer di peta (visible=true atau false)."""
        _check_stop()
        flag = _to_bool(visible, "visible")
        lyr = _layer_or_raise(layer_name, "mengatur tampilan")
        _layer_tree_node(lyr).setItemVisibilityChecked(flag)
        _refresh_canvas()
        _log_step(f"Layer '{lyr.name()}' {'ditampilkan' if flag else 'disembunyikan'}.")
        return {"layer": lyr.name(), "terlihat": flag}

    def tool_rename_layer(layer_name: str, new_name: str) -> Dict[str, Any]:
        """Mengganti nama layer di proyek (tidak mengubah file sumber data)."""
        _check_stop()
        lyr = _layer_or_raise(layer_name, "mengganti nama")
        clean = str(new_name or "").strip()
        if not clean:
            raise RuntimeError("Nama baru layer tidak boleh kosong.")
        if len(clean) > 255:
            raise RuntimeError("Nama baru layer terlalu panjang (maksimal 255 karakter).")
        old = lyr.name()
        lyr.setName(clean)
        result: Dict[str, Any] = {"nama_lama": old, "nama_baru": lyr.name()}
        if _same_name_count(lyr) > 1:
            result["peringatan"] = "Ada layer lain dengan nama yang sama; rujukan berdasarkan nama bisa ambigu."
        _log_step(f"Layer '{old}' diganti namanya menjadi '{clean}'.")
        return result

    def tool_set_layer_opacity(layer_name: str, opacity: float = 1.0) -> Dict[str, Any]:
        """Mengatur transparansi layer: opacity 0 (transparan penuh) sampai 1 (solid); angka 1-100 dibaca sebagai persen."""
        _check_stop()
        lyr = _layer_or_raise(layer_name, "mengatur transparansi")
        try:
            val = float(opacity)
        except Exception:
            raise RuntimeError("Parameter opacity harus berupa angka.")
        if 1.0 < val <= 100.0:
            val = val / 100.0
        if val < 0.0 or val > 1.0:
            raise RuntimeError("Parameter opacity harus antara 0 dan 1 (atau 1 sampai 100 untuk persen).")
        applied = False
        if hasattr(lyr, "setOpacity"):
            lyr.setOpacity(val)
            applied = True
        elif hasattr(lyr, "renderer") and lyr.renderer() is not None and hasattr(lyr.renderer(), "setOpacity"):
            lyr.renderer().setOpacity(val)
            applied = True
        if not applied:
            raise RuntimeError(f"Layer '{lyr.name()}' tidak mendukung pengaturan transparansi.")
        _refresh_layer_symbology_ui(lyr)
        _log_step(f"Opasitas layer '{lyr.name()}' diatur ke {val}.")
        return {"layer": lyr.name(), "opacity": val}

    def tool_move_layer(layer_name: str, position: Any = "top") -> Dict[str, Any]:
        """Mengubah urutan layer di panel: position 'top' (paling atas), 'bottom' (paling bawah), atau nomor urut mulai 1 dari atas."""
        _check_stop()
        lyr = _layer_or_raise(layer_name, "mengubah urutan")
        node = _layer_tree_node(lyr)
        parent = node.parent()
        if parent is None:
            raise RuntimeError("Layer tidak punya induk di pohon layer.")
        siblings = list(parent.children())
        n = len(siblings)
        cur = -1
        for i, child in enumerate(siblings):
            if hasattr(child, "layerId") and child.layerId() == lyr.id():
                cur = i
                break
        if cur < 0:
            raise RuntimeError("Posisi layer saat ini tidak ditemukan.")
        pos = position
        if isinstance(pos, str):
            low = pos.strip().lower()
            if low in ("top", "atas", "paling atas"):
                target = 0
            elif low in ("bottom", "bawah", "paling bawah"):
                target = n - 1
            else:
                try:
                    target = int(low) - 1
                except Exception:
                    raise RuntimeError("position harus 'top', 'bottom', atau nomor urut (mulai 1).")
        else:
            try:
                target = int(pos) - 1
            except Exception:
                raise RuntimeError("position harus 'top', 'bottom', atau nomor urut (mulai 1).")
        target = max(0, min(target, n - 1))
        if target != cur:
            insert_at = target + 1 if target > cur else target
            clone = node.clone()
            parent.insertChildNode(insert_at, clone)
            parent.removeChildNode(node)
        _refresh_canvas()
        names = []
        for child in parent.children():
            try:
                names.append(child.name())
            except Exception as _exc:
                swallow(_exc, 'layer_control')
        _log_step(f"Layer '{lyr.name()}' dipindah ke posisi {target + 1} dari {n}.")
        return {"layer": lyr.name(), "posisi_baru": target + 1, "jumlah_item": n, "urutan_atas_ke_bawah": names[:20]}

    def tool_set_layer_labels(
        layer_name: str,
        field: str = "",
        expression: str = "",
        enabled: Any = True,
        size: float = 10.0,
        color: str = "#000000",
        halo: Any = True,
    ) -> Dict[str, Any]:
        """Mengatur label layer vektor: isi 'field' (nama kolom) atau 'expression' (ekspresi QGIS); enabled=false mematikan label."""
        _check_stop()
        lyr = _vector_layer_or_raise(layer_name, "mengatur label")
        on = _to_bool(enabled, "enabled")
        if not on:
            lyr.setLabelsEnabled(False)
            _refresh_layer_symbology_ui(lyr)
            _log_step(f"Label layer '{lyr.name()}' dimatikan.")
            return {"layer": lyr.name(), "label_aktif": False}
        from qgis.core import QgsPalLayerSettings, QgsTextBufferSettings, QgsTextFormat, QgsVectorLayerSimpleLabeling
        use_halo = _to_bool(halo, "halo")
        try:
            text_size = float(size)
        except Exception:
            raise RuntimeError("Parameter size harus berupa angka.")
        if text_size <= 0 or text_size > 100:
            raise RuntimeError("Ukuran huruf harus lebih dari 0 dan maksimal 100.")
        clean_expr = str(expression or "").strip()
        clean_field = str(field or "").strip()
        settings = QgsPalLayerSettings()
        if clean_expr:
            expr = QgsExpression(clean_expr)
            if expr.hasParserError():
                raise RuntimeError(f"Ekspresi label tidak valid: {expr.parserErrorString()}")
            settings.fieldName = clean_expr
            settings.isExpression = True
            label_source = clean_expr
        elif clean_field:
            names = {f.name().casefold(): f.name() for f in lyr.fields()}
            real = names.get(clean_field.casefold())
            if not real:
                raise RuntimeError(f"Kolom '{clean_field}' tidak ada. Kolom yang ada: {', '.join(names.values())}.")
            settings.fieldName = real
            settings.isExpression = False
            label_source = real
        else:
            raise RuntimeError("Isi 'field' (nama kolom) atau 'expression' untuk label.")
        fmt = QgsTextFormat()
        fmt.setSize(text_size)
        qcol = QColor(str(color or "#000000"))
        fmt.setColor(qcol if qcol.isValid() else QColor("#000000"))
        if use_halo:
            buf = QgsTextBufferSettings()
            buf.setEnabled(True)
            buf.setSize(1.0)
            buf.setColor(QColor("#ffffff"))
            fmt.setBuffer(buf)
        settings.setFormat(fmt)
        lyr.setLabeling(QgsVectorLayerSimpleLabeling(settings))
        lyr.setLabelsEnabled(True)
        _refresh_layer_symbology_ui(lyr)
        _log_step(f"Label layer '{lyr.name()}' diatur dari '{label_source}'.")
        return {"layer": lyr.name(), "label_aktif": True, "sumber_label": label_source, "ukuran": text_size}

    return {
        "tool_zoom_to_layer": tool_zoom_to_layer,
        "tool_set_layer_visibility": tool_set_layer_visibility,
        "tool_rename_layer": tool_rename_layer,
        "tool_set_layer_opacity": tool_set_layer_opacity,
        "tool_move_layer": tool_move_layer,
        "tool_set_layer_labels": tool_set_layer_labels,
    }
