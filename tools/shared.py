# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Helper bersama antar-tool (konversi bool, penyelesaian layer, kanvas, pembacaan fitur)."""

from typing import Any, Dict, List

from qgis.core import (
    QgsExpression,
    QgsFeatureRequest,
    QgsProject,
)
from qgis.utils import iface

from ..core.compat import _LAYER_VECTOR
from ..core.project_context import _resolve_layer_obj
from .context import ToolContext
from ..core.safe_utils import swallow


def build_shared_helpers(ctx: ToolContext, shared: Dict[str, Any]) -> Dict[str, Any]:
    """Helper bersama antar-tool (konversi bool, penyelesaian layer, kanvas, pembacaan fitur)."""
    _check_stop = ctx.check_stop
    artifacts = ctx.artifacts

    def _to_bool(value: Any, name: str) -> bool:
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return bool(value)
        if isinstance(value, str):
            low = value.strip().lower()
            if low in ("true", "ya", "1", "yes", "on", "tampil", "tampilkan", "aktif"):
                return True
            if low in ("false", "tidak", "0", "no", "off", "sembunyi", "sembunyikan", "nonaktif"):
                return False
        raise RuntimeError(f"Parameter '{name}' harus bernilai true atau false.")

    def _layer_or_raise(layer_name: Any, purpose: str) -> Any:
        lyr = _resolve_layer_obj(layer_name, artifacts, exact_name=True)
        if lyr is None or not hasattr(lyr, "isValid") or not lyr.isValid():
            raise RuntimeError(f"Layer '{layer_name}' tidak ditemukan atau tidak valid untuk {purpose}.")
        return lyr

    def _vector_layer_or_raise(layer_name: Any, purpose: str) -> Any:
        lyr = _layer_or_raise(layer_name, purpose)
        if not hasattr(lyr, "type") or lyr.type() != _LAYER_VECTOR:
            raise RuntimeError(f"Layer '{lyr.name()}' bukan layer vektor; {purpose} hanya untuk layer vektor.")
        return lyr

    def _layer_tree_node(lyr: Any) -> Any:
        root = QgsProject.instance().layerTreeRoot()
        node = root.findLayer(lyr.id()) if root is not None else None
        if node is None:
            raise RuntimeError(f"Layer '{lyr.name()}' tidak ada di panel layer proyek.")
        return node

    def _same_name_count(lyr: Any) -> int:
        try:
            return len(QgsProject.instance().mapLayersByName(lyr.name()))
        except Exception:
            return 1

    def _refresh_canvas() -> None:
        try:
            if iface is not None and iface.mapCanvas() is not None:
                iface.mapCanvas().refresh()
        except Exception as _exc:
            swallow(_exc, 'shared')

    def _clean_cell(value: Any, limit: int = 200) -> Any:
        if value is None:
            return None
        try:
            if hasattr(value, "isNull") and callable(value.isNull) and value.isNull():
                return None
        except Exception as _exc:
            swallow(_exc, 'shared')
        if isinstance(value, str) and len(value) > limit:
            return value[:limit] + "…"
        return value

    def _features_by_filter(lyr: Any, where: str, limit: int, offset: int = 0):
        """Mengembalikan (daftar fitur, ada_lagi). Ekspresi filter divalidasi lebih dulu."""
        req = QgsFeatureRequest()
        clean_where = str(where or "").strip()
        if clean_where:
            expr = QgsExpression(clean_where)
            if expr.hasParserError():
                raise RuntimeError(f"Ekspresi filter tidak valid: {expr.parserErrorString()}")
            req.setFilterExpression(clean_where)
        req.setLimit(int(offset) + int(limit) + 1)
        feats: List[Any] = []
        more = False
        for i, feat in enumerate(lyr.getFeatures(req)):
            _check_stop()
            if i < offset:
                continue
            if len(feats) >= limit:
                more = True
                break
            feats.append(feat)
        return feats, more

    def _refresh_layer_symbology_ui(lyr: Any) -> None:
        try:
            if hasattr(lyr, "triggerRepaint"):
                lyr.triggerRepaint()
        except Exception as _exc:
            swallow(_exc, 'shared')
        try:
            if iface is not None and iface.layerTreeView() is not None:
                iface.layerTreeView().refreshLayerSymbology(lyr.id())
        except Exception as _exc:
            swallow(_exc, 'shared')
        try:
            if iface is not None and iface.mapCanvas() is not None:
                iface.mapCanvas().refresh()
        except Exception as _exc:
            swallow(_exc, 'shared')

    return {
        "_to_bool": _to_bool,
        "_layer_or_raise": _layer_or_raise,
        "_vector_layer_or_raise": _vector_layer_or_raise,
        "_layer_tree_node": _layer_tree_node,
        "_same_name_count": _same_name_count,
        "_refresh_canvas": _refresh_canvas,
        "_clean_cell": _clean_cell,
        "_features_by_filter": _features_by_filter,
        "_refresh_layer_symbology_ui": _refresh_layer_symbology_ui,
    }
