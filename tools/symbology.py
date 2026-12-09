# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Tool simbologi layer."""

from typing import Any, Dict, List, Optional

from qgis.core import (
    QgsCategorizedSymbolRenderer,
    QgsClassificationEqualInterval,
    QgsClassificationJenks,
    QgsClassificationPrettyBreaks,
    QgsClassificationQuantile,
    QgsColorRampShader,
    QgsGraduatedSymbolRenderer,
    QgsRasterShader,
    QgsRendererCategory,
    QgsSingleBandPseudoColorRenderer,
    QgsSingleSymbolRenderer,
    QgsStyle,
    QgsSymbol,
)
from qgis.PyQt.QtGui import QColor

from ..core.compat import _LAYER_RASTER, _LAYER_VECTOR, _RAMP_INTERPOLATED
from ..core.project_context import _get_raster_metadata
from .context import ToolContext
from ..core.safe_utils import swallow


def build_symbology_tools(ctx: ToolContext, shared: Dict[str, Any]) -> Dict[str, Any]:
    """Tool simbologi layer."""
    _check_stop = ctx.check_stop
    _log_step = ctx.log_step
    resolve_target_layer = ctx.resolve_target_layer
    _refresh_layer_symbology_ui = shared["_refresh_layer_symbology_ui"]
    tool_unique_values = shared["tool_unique_values"]

    def _build_default_symbol(geom_type: Any, color_hex: str = "#2563eb", stroke_hex: str = "#1e293b", size_or_width: float = 0.6) -> Any:
        sym = QgsSymbol.defaultSymbol(geom_type)
        if sym is None:
            return None
        col = QColor(color_hex)
        if not col.isValid():
            col = QColor("#2563eb")
        sym.setColor(col)
        try:
            sl = sym.symbolLayer(0)
            if sl is not None:
                scol = QColor(stroke_hex)
                if scol.isValid() and hasattr(sl, "setStrokeColor"):
                    sl.setStrokeColor(scol)
                if hasattr(sl, "setStrokeWidth"):
                    sl.setStrokeWidth(float(size_or_width))
                elif hasattr(sl, "setWidth"):
                    sl.setWidth(float(size_or_width))
                elif hasattr(sl, "setSize"):
                    sl.setSize(max(1.5, float(size_or_width)))
        except Exception as _exc:
            swallow(_exc, 'symbology')
        return sym

    def tool_apply_symbology(
        layer_or_name: Any,
        mode: str = "single",
        field: str = "",
        classes: int = 5,
        method: str = "quantile",
        color_ramp: str = "Spectral",
        color: str = "#2563eb",
        stroke_color: str = "#1e293b",
        width_or_size: float = 0.6,
        opacity: float = 1.0,
        category_colors: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Menerapkan simbologi vektor/raster secara aman dengan validasi tipe field & refresh UI."""
        _check_stop()
        lyr = resolve_target_layer(layer_or_name)
        if lyr is None or not getattr(lyr, "isValid", lambda: False)():
            raise RuntimeError(f"Layer '{layer_or_name}' tidak ditemukan atau tidak valid untuk simbologi.")

        clean_mode = (mode or "single").strip().lower()
        op_val = max(0.0, min(1.0, float(opacity)))

        if lyr.type() == _LAYER_RASTER:
            rmeta = _get_raster_metadata(lyr)
            min_v = rmeta.get("min_band_1")
            max_v = rmeta.get("max_band_1")
            if min_v is None or max_v is None or float(max_v) <= float(min_v):
                min_v, max_v = 0.0, 100.0
            style = QgsStyle.defaultStyle()
            ramp = style.colorRamp(color_ramp) if style is not None else None
            if ramp is None and style is not None:
                ramp = style.colorRamp("Viridis") or style.colorRamp("Spectral")
            shader = QgsRasterShader()
            color_shader = QgsColorRampShader(float(min_v), float(max_v), ramp)
            color_shader.setColorRampType(_RAMP_INTERPOLATED)
            color_shader.classifyColorRamp(max(2, int(classes)))
            shader.setRasterShaderFunction(color_shader)
            renderer = QgsSingleBandPseudoColorRenderer(lyr.dataProvider(), 1, shader)
            renderer.setOpacity(op_val)
            lyr.setRenderer(renderer)
            _refresh_layer_symbology_ui(lyr)
            _log_step(f"Simbologi raster '{clean_mode}' diterapkan pada layer '{lyr.name()}'.")
            return {"layer": lyr.name(), "type": "raster", "mode": "pseudocolor", "min": min_v, "max": max_v}

        if lyr.type() != _LAYER_VECTOR:
            raise RuntimeError(f"Tipe layer '{lyr.name()}' tidak didukung untuk simbologi otomatis.")

        geom_type = lyr.geometryType()
        lyr.setOpacity(op_val)

        if clean_mode == "single":
            sym = _build_default_symbol(geom_type, color_hex=color, stroke_hex=stroke_color, size_or_width=width_or_size)
            if sym is None:
                raise RuntimeError(f"Gagal membuat simbol default untuk layer '{lyr.name()}'.")
            lyr.setRenderer(QgsSingleSymbolRenderer(sym))
            _refresh_layer_symbology_ui(lyr)
            _log_step(f"Simbologi single diterapkan pada layer '{lyr.name()}' ({color}).")
            return {"layer": lyr.name(), "mode": "single", "color": color, "opacity": op_val}

        field_names = [f.name() for f in lyr.fields()]
        if not field or field not in field_names:
            raise RuntimeError(
                f"Field '{field}' tidak ditemukan pada layer '{lyr.name()}'. Field tersedia: {field_names}."
            )

        fld_obj = lyr.fields().field(field)
        is_numeric = bool(fld_obj.isNumeric()) if hasattr(fld_obj, "isNumeric") else False

        if clean_mode == "graduated":
            if not is_numeric:
                raise RuntimeError(
                    f"Field '{field}' pada layer '{lyr.name()}' bukan numerik (tipe={fld_obj.typeName()}). "
                    "Gunakan mode='categorized' untuk atribut teks/kategori atau pilih field numerik."
                )
            num_classes = max(2, min(15, int(classes)))
            style = QgsStyle.defaultStyle()
            ramp = style.colorRamp(color_ramp) if style is not None else None
            if ramp is None and style is not None:
                ramp = style.colorRamp("YlOrRd") or style.colorRamp("Blues")

            base_sym = _build_default_symbol(geom_type, color_hex=color, stroke_hex=stroke_color, size_or_width=width_or_size)
            renderer = QgsGraduatedSymbolRenderer(field)
            renderer.setSourceSymbol(base_sym)
            if ramp is not None:
                renderer.setSourceColorRamp(ramp)

            m_key = (method or "quantile").strip().lower()
            if m_key in ("equal", "equal_interval", "equalinterval"):
                cls_method = QgsClassificationEqualInterval()
            elif m_key in ("jenks", "natural_breaks", "naturalbreaks"):
                cls_method = QgsClassificationJenks()
            elif m_key in ("pretty", "pretty_breaks"):
                cls_method = QgsClassificationPrettyBreaks()
            else:
                cls_method = QgsClassificationQuantile()

            renderer.setClassificationMethod(cls_method)
            renderer.updateClasses(lyr, num_classes)
            lyr.setRenderer(renderer)
            _refresh_layer_symbology_ui(lyr)
            _log_step(f"Simbologi graduated ({num_classes} kelas, {m_key}) diterapkan pada '{lyr.name()}' via field '{field}'.")
            return {
                "layer": lyr.name(),
                "mode": "graduated",
                "field": field,
                "classes": len(renderer.ranges()),
                "method": m_key,
            }

        if clean_mode == "categorized":
            uniq_vals = tool_unique_values(lyr.name(), field, limit=30)
            if not uniq_vals:
                raise RuntimeError(f"Tidak ditemukan nilai atribut pada field '{field}' di layer '{lyr.name()}'.")
            palette = [
                "#2563eb", "#16a34a", "#dc2626", "#d97706", "#7c3aed",
                "#0891b2", "#db2777", "#65a30d", "#ea580c", "#4f46e5",
                "#0d9488", "#e11d48", "#ca8a04", "#9333ea", "#0284c7",
            ]
            custom_map = category_colors or {}
            categories: List[QgsRendererCategory] = []
            for idx_v, val in enumerate(uniq_vals):
                sval = str(val)
                c_hex = custom_map.get(sval) or palette[idx_v % len(palette)]
                sym = _build_default_symbol(geom_type, color_hex=c_hex, stroke_hex=stroke_color, size_or_width=width_or_size)
                categories.append(QgsRendererCategory(val, sym, sval))
            renderer = QgsCategorizedSymbolRenderer(field, categories)
            lyr.setRenderer(renderer)
            _refresh_layer_symbology_ui(lyr)
            _log_step(f"Simbologi categorized ({len(categories)} kategori) diterapkan pada '{lyr.name()}' via field '{field}'.")
            return {
                "layer": lyr.name(),
                "mode": "categorized",
                "field": field,
                "category_count": len(categories),
            }

        raise RuntimeError(f"Mode simbologi '{mode}' tidak dikenal. Gunakan 'single', 'categorized', atau 'graduated'.")

    return {
        "_build_default_symbol": _build_default_symbol,
        "tool_apply_symbology": tool_apply_symbology,
    }
