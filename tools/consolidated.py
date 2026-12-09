# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Tool gabungan untuk mengurangi katalog yang dikirim ke LLM."""

from typing import Any, Dict, Optional

from .context import ToolContext


def build_consolidated_tools(ctx: ToolContext, shared: Dict[str, Any]) -> Dict[str, Any]:
    """Tool gabungan untuk mengurangi katalog yang dikirim ke LLM."""
    _check_stop = ctx.check_stop
    tool_add_raster_layer = shared["tool_add_raster_layer"]
    tool_add_vector_layer = shared["tool_add_vector_layer"]
    tool_measure_between_points = shared["tool_measure_between_points"]
    tool_measure_distance = shared["tool_measure_distance"]
    tool_measure_features = shared["tool_measure_features"]
    tool_move_layer = shared["tool_move_layer"]
    tool_new_project = shared["tool_new_project"]
    tool_open_project = shared["tool_open_project"]
    tool_rename_layer = shared["tool_rename_layer"]
    tool_set_layer_opacity = shared["tool_set_layer_opacity"]
    tool_set_layer_visibility = shared["tool_set_layer_visibility"]

    # Tool gabungan untuk mengurangi katalog yang dikirim ke LLM.
    # Fungsi lama tetap dipertahankan dan dipakai sebagai implementasi internal
    # agar validasi, konfirmasi, logging, dan perilaku QGIS tidak berubah.
    def tool_add_layer(layer_type: str, uri: str, name: str, provider: str = "") -> Any:
        """Memuat satu layer ke proyek QGIS; layer_type wajib 'vector' atau 'raster'."""
        _check_stop()
        kind = str(layer_type or "").strip().lower()
        if kind in ("vektor", "vector", "point", "line", "polygon"):
            return tool_add_vector_layer(uri, name, provider or "ogr")
        if kind in ("raster", "grid"):
            return tool_add_raster_layer(uri, name, provider or "gdal")
        raise RuntimeError("layer_type harus 'vector' atau 'raster'.")

    def tool_manage_project(action: str, title: str = "", project_path: str = "") -> Dict[str, Any]:
        """Mengelola proyek QGIS: action 'new' untuk proyek baru atau 'open' untuk membuka .qgz/.qgs."""
        _check_stop()
        act = str(action or "").strip().lower()
        if act in ("new", "baru", "create"):
            return tool_new_project(title=title)
        if act in ("open", "buka"):
            return tool_open_project(project_path=project_path)
        raise RuntimeError("action harus 'new' atau 'open'.")

    def tool_measure(
        action: str,
        layer_name: str = "",
        where: str = "",
        limit: int = 50,
        from_layer: str = "",
        from_where: str = "",
        to_layer: str = "",
        to_where: str = "",
        x1: Optional[float] = None,
        y1: Optional[float] = None,
        x2: Optional[float] = None,
        y2: Optional[float] = None,
        crs: str = "",
    ) -> Dict[str, Any]:
        """Pengukuran GIS: action 'features', 'distance', atau 'between_points' dengan parameter yang sesuai."""
        _check_stop()
        act = str(action or "").strip().lower()
        if act in ("features", "fitur", "layer"):
            if not str(layer_name or "").strip():
                raise RuntimeError("layer_name wajib untuk action 'features'.")
            return tool_measure_features(layer_name=layer_name, where=where, limit=limit)
        if act in ("distance", "jarak_fitur"):
            if not str(from_layer or "").strip() or not str(from_where or "").strip():
                raise RuntimeError("from_layer dan from_where wajib untuk action 'distance'.")
            if str(to_layer or "").strip() and not str(to_where or "").strip():
                raise RuntimeError("to_where wajib diisi jika to_layer ditentukan.")
            return tool_measure_distance(
                from_layer=from_layer, from_where=from_where,
                to_layer=to_layer, to_where=to_where,
            )
        if act in ("between_points", "jarak_titik", "points"):
            coords = (x1, y1, x2, y2)
            if any(v is None for v in coords):
                raise RuntimeError("x1, y1, x2, dan y2 wajib untuk action 'between_points'.")
            return tool_measure_between_points(x1=x1, y1=y1, x2=x2, y2=y2, crs=crs)
        raise RuntimeError("action harus 'features', 'distance', atau 'between_points'.")

    def tool_manage_layer(
        action: str,
        layer_name: str,
        visible: Any = None,
        opacity: Optional[float] = None,
        new_name: str = "",
        position: Any = None,
    ) -> Dict[str, Any]:
        """Mengelola layer: action 'visibility', 'opacity', 'rename', atau 'move'."""
        _check_stop()
        act = str(action or "").strip().lower()
        if act in ("visibility", "visible", "show_hide"):
            if visible is None:
                raise RuntimeError("visible wajib diisi (true/false) untuk action 'visibility'.")
            return tool_set_layer_visibility(layer_name=layer_name, visible=visible)
        if act in ("opacity", "transparency"):
            if opacity is None:
                raise RuntimeError("opacity wajib diisi untuk action 'opacity'.")
            return tool_set_layer_opacity(layer_name=layer_name, opacity=opacity)
        if act in ("rename", "name"):
            if not str(new_name or "").strip():
                raise RuntimeError("new_name wajib diisi untuk action 'rename'.")
            return tool_rename_layer(layer_name=layer_name, new_name=new_name)
        if act in ("move", "order", "position"):
            if position is None:
                raise RuntimeError("position wajib diisi untuk action 'move' (top, bottom, atau nomor urut).")
            return tool_move_layer(layer_name=layer_name, position=position)
        raise RuntimeError("action harus 'visibility', 'opacity', 'rename', atau 'move'.")

    return {
        "tool_add_layer": tool_add_layer,
        "tool_manage_project": tool_manage_project,
        "tool_measure": tool_measure,
        "tool_manage_layer": tool_manage_layer,
    }
