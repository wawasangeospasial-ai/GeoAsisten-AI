# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Pembacaan metadata vektor/raster dan konteks proyek QGIS aktif."""

from typing import Any, Dict, List, Optional

from qgis.core import (
    QgsFeatureRequest,
    QgsProject,
    QgsRasterLayer,
    QgsUnitTypes,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.utils import iface

from .compat import _DIST_DEGREES, _DIST_METERS, _LAYER_RASTER, _LAYER_VECTOR, _STAT_MAX, _STAT_MIN
from .safe_utils import swallow


def _get_vector_field_types(layer: QgsVectorLayer, max_fields: int = 24) -> Dict[str, str]:
    """Mengambil pemetaan nama kolom ke tipe data atribut pada layer vektor."""
    field_types: Dict[str, str] = {}
    try:
        for f in list(layer.fields())[:max_fields]:
            fname = str(f.name() or "").strip()
            if not fname:
                continue
            tname = str(f.typeName() or "").strip() or "Unknown"
            if hasattr(f, "isNumeric") and f.isNumeric():
                field_types[fname] = f"{tname} (numeric)"
            else:
                field_types[fname] = tname
    except Exception as _exc:
        swallow(_exc, 'project_context')
    return field_types


def _get_vector_field_samples(layer: QgsVectorLayer, max_fields: int = 8, max_unique: int = 6) -> Dict[str, List[Any]]:
    """Mengambil sampel nilai unik per kolom atribut pada layer vektor secara hemat memori."""
    samples: Dict[str, List[Any]] = {}
    try:
        fields = [f.name() for f in layer.fields()][:max_fields]
        if not fields:
            return samples
        uniques: Dict[str, List[Any]] = {fn: [] for fn in fields}
        seen_by_field: Dict[str, set] = {fn: set() for fn in fields}
        req = QgsFeatureRequest()
        req.setLimit(200)
        for feat in layer.getFeatures(req):
            for fn in fields:
                if len(uniques[fn]) >= max_unique:
                    continue
                try:
                    val = feat[fn]
                except Exception:
                    val = None
                if val is None or isinstance(val, type(None)):
                    continue
                sval = str(val)
                if len(sval) > 80:
                    sval = sval[:77] + "..."
                    val = sval
                if sval not in seen_by_field[fn]:
                    seen_by_field[fn].add(sval)
                    uniques[fn].append(val)
            if all(len(uniques[fn]) >= max_unique for fn in fields):
                break
        for fn in fields:
            samples[fn] = uniques[fn]
    except Exception as _exc:
        swallow(_exc, 'project_context')
    return samples


def _format_crs_map_units(crs: Any) -> str:
    """Mengubah enum satuan CRS menjadi label yang mudah dibaca."""
    if crs is None or not crs.isValid():
        return "Unknown"
    try:
        unit_text = str(QgsUnitTypes.toString(crs.mapUnits()))
        if unit_text.lower() in ("meters", "metres", "meter"):
            return "meter"
        if unit_text.lower() in ("degrees", "degree"):
            return "degree"
        return unit_text
    except Exception:
        # Fallback untuk QGIS yang tidak menyediakan konversi string pada enum.
        try:
            unit = crs.mapUnits()
            if unit == _DIST_METERS:
                return "meter"
            if unit == _DIST_DEGREES:
                return "degree"
        except Exception as _exc:
            swallow(_exc, 'project_context')
        return str(crs.mapUnits())


def _get_raster_metadata(layer: QgsRasterLayer) -> Dict[str, Any]:
    """Mengambil metadata penting raster/DEM termasuk resolusi, NoData, dan rentang nilai band 1."""
    meta: Dict[str, Any] = {
        "width": None,
        "height": None,
        "band_count": None,
        "pixel_size_x": None,
        "pixel_size_y": None,
        "nodata_band_1": None,
        "nodata_by_band": {},
        "data_type_by_band": {},
        "min_band_1": None,
        "max_band_1": None,
        "elevation_range": None,
    }
    try:
        meta["width"] = layer.width()
        meta["height"] = layer.height()
        meta["band_count"] = layer.bandCount()
        meta["pixel_size_x"] = round(float(layer.rasterUnitsPerPixelX()), 8)
        meta["pixel_size_y"] = round(float(layer.rasterUnitsPerPixelY()), 8)
        dp = layer.dataProvider()
        if dp is not None and layer.bandCount() >= 1:
            for band in range(1, int(layer.bandCount()) + 1):
                try:
                    has_nodata = dp.sourceHasNoDataValue(band) if hasattr(dp, "sourceHasNoDataValue") else None
                    nodata = dp.sourceNoDataValue(band)
                    meta["nodata_by_band"][str(band)] = nodata if has_nodata is not False else None
                    if band == 1:
                        meta["nodata_band_1"] = meta["nodata_by_band"][str(band)]
                except Exception:
                    meta["nodata_by_band"][str(band)] = None
                try:
                    data_type_code = int(dp.dataType(band))
                    # Kode QgsRasterDataProvider pada QGIS 3.x.
                    data_type_names = {
                        0: "Unknown",
                        1: "Byte",
                        2: "UInt16",
                        3: "Int16",
                        4: "UInt32",
                        5: "Int32",
                        6: "Float32",
                        7: "Float64",
                        8: "CInt16",
                        9: "CInt32",
                        10: "CFloat32",
                        11: "CFloat64",
                    }
                    meta["data_type_by_band"][str(band)] = data_type_names.get(
                        data_type_code, f"Unknown ({data_type_code})"
                    )
                except Exception:
                    meta["data_type_by_band"][str(band)] = "Unknown"
            try:
                stats = dp.bandStatistics(
                    1,
                    _STAT_MIN | _STAT_MAX,
                    layer.extent(),
                    0,
                )
                min_v = getattr(stats, "minimumValue", None)
                max_v = getattr(stats, "maximumValue", None)
                if min_v is not None and max_v is not None:
                    meta["min_band_1"] = round(float(min_v), 4)
                    meta["max_band_1"] = round(float(max_v), 4)
                    meta["elevation_range"] = round(float(max_v) - float(min_v), 4)
            except Exception as _exc:
                swallow(_exc, 'project_context')
    except Exception as _exc:
        swallow(_exc, 'project_context')
    return meta


def get_qgis_project_context(active_artifacts: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Mengambil ringkasan lengkap dan segar dari proyek QGIS aktif."""
    project = QgsProject.instance()
    layers_info: List[Dict[str, Any]] = []
    active_layer_name = None

    try:
        if iface is not None and iface.activeLayer() is not None:
            active_layer_name = iface.activeLayer().name()
    except Exception:
        active_layer_name = None

    for lyr in project.mapLayers().values():
        crs = lyr.crs()
        crs_auth = crs.authid() if crs and crs.isValid() else "INVALID"
        is_geo = bool(crs.isGeographic()) if crs and crs.isValid() else False
        ext = lyr.extent()
        ext_dict = None
        if ext is not None and not ext.isEmpty():
            ext_dict = {
                "xmin": round(ext.xMinimum(), 6),
                "ymin": round(ext.yMinimum(), 6),
                "xmax": round(ext.xMaximum(), 6),
                "ymax": round(ext.yMaximum(), 6),
            }

        item: Dict[str, Any] = {
            "id": lyr.id(),
            "name": lyr.name(),
            "valid": bool(lyr.isValid()),
            "crs": crs_auth,
            "is_geographic": is_geo,
            "extent": ext_dict,
        }

        if lyr.type() == _LAYER_VECTOR:
            item["type"] = "vector"
            try:
                item["geometry_type"] = QgsWkbTypes.displayString(lyr.wkbType())
            except Exception:
                item["geometry_type"] = "Vector"
            try:
                item["feature_count"] = lyr.featureCount()
                item["selected_count"] = lyr.selectedFeatureCount()
            except Exception:
                item["feature_count"] = None
            try:
                item["fields"] = [f.name() for f in lyr.fields()]
            except Exception:
                item["fields"] = []
            item["field_types"] = _get_vector_field_types(lyr)
            item["field_samples"] = _get_vector_field_samples(lyr)
        elif lyr.type() == _LAYER_RASTER:
            item["type"] = "raster"
            item["raster_info"] = _get_raster_metadata(lyr)
        else:
            item["type"] = str(lyr.type())

        layers_info.append(item)

    artifact_keys = [
        str(k) for k in active_artifacts.keys() if not str(k).startswith("_")
    ] if isinstance(active_artifacts, dict) else []

    proj_crs_auth = "INVALID"
    try:
        pcrs = project.crs()
        if pcrs and pcrs.isValid():
            proj_crs_auth = pcrs.authid()
    except Exception:
        proj_crs_auth = "INVALID"

    proj_title = "Untitled"
    try:
        proj_title = project.title() or "Untitled"
    except Exception:
        proj_title = "Untitled"

    return {
        "qgis_connected": bool(project is not None),
        "project_title": proj_title,
        "project_crs": proj_crs_auth,
        "active_layer": active_layer_name,
        "layer_count": len(layers_info),
        "layers": layers_info,
        "session_artifacts": artifact_keys,
    }


def _resolve_layer_obj(
    layer_or_name: Any,
    artifacts: Optional[Dict[str, Any]] = None,
    exact_name: bool = True,
) -> Any:
    """Menyelesaikan objek/artifact/nama layer; pencarian sebagian hanya untuk referensi non-eksplisit."""
    if layer_or_name is None:
        return None
    if hasattr(layer_or_name, "isValid") and hasattr(layer_or_name, "name"):
        return layer_or_name
    if isinstance(layer_or_name, str):
        key = layer_or_name.strip()
        if not key:
            return None
        if isinstance(artifacts, dict):
            if key in artifacts and hasattr(artifacts[key], "isValid"):
                return artifacts[key]
            low_key = key.casefold()
            for a_key, a_val in reversed(list(artifacts.items())):
                if str(a_key).strip().casefold() == low_key and hasattr(a_val, "isValid"):
                    return a_val
        proj = QgsProject.instance()
        matches = proj.mapLayersByName(key) if hasattr(proj, "mapLayersByName") else []
        if matches:
            return matches[0]
        all_layers = list(proj.mapLayers().values()) if hasattr(proj, "mapLayers") else []
        lower_key = key.casefold()
        for lyr in all_layers:
            if str(lyr.name()).casefold() == lower_key:
                return lyr
        if not exact_name:
            for lyr in all_layers:
                if str(lyr.name()).casefold().startswith(lower_key):
                    return lyr
            for lyr in all_layers:
                if lower_key in str(lyr.name()).casefold():
                    return lyr
        return None
    return layer_or_name
