# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Tool pengukuran (luas, keliling, panjang, jarak) dengan ellipsoid proyek."""

from typing import Any, Dict

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsProject,
)

from ..core.compat import _enum_first
from .context import ToolContext
from ..core.safe_utils import swallow


def build_measurement_tools(ctx: ToolContext, shared: Dict[str, Any]) -> Dict[str, Any]:
    """Tool pengukuran (luas, keliling, panjang, jarak) dengan ellipsoid proyek."""
    _check_stop = ctx.check_stop
    _log_step = ctx.log_step
    _features_by_filter = shared["_features_by_filter"]
    _vector_layer_or_raise = shared["_vector_layer_or_raise"]

    def _make_distance_area(crs: Any) -> Any:
        from qgis.core import QgsDistanceArea
        da = QgsDistanceArea()
        da.setSourceCrs(crs, QgsProject.instance().transformContext())
        ell = str(QgsProject.instance().ellipsoid() or "")
        if not ell or ell.upper() == "NONE":
            ell = "EPSG:7030"
        da.setEllipsoid(ell)
        return da

    _metric_enum = _enum_first("Qgis.DistanceUnit.Meters", "QgsUnitTypes.DistanceMeters")
    _sqm_enum = _enum_first("Qgis.AreaUnit.SquareMeters", "QgsUnitTypes.AreaSquareMeters")

    def _to_meters(da: Any, value: float) -> float:
        if _metric_enum is None:
            return float(value)
        try:
            return float(da.convertLengthMeasurement(value, _metric_enum))
        except Exception:
            return float(value)

    def _to_sqm(da: Any, value: float) -> float:
        if _sqm_enum is None:
            return float(value)
        try:
            return float(da.convertAreaMeasurement(value, _sqm_enum))
        except Exception:
            return float(value)

    def _label_of(lyr: Any, feat: Any) -> str:
        for fld in lyr.fields():
            try:
                val = feat[fld.name()]
            except Exception as _exc:
                swallow(_exc, 'measurement')
                continue
            if isinstance(val, str) and val.strip():
                return val.strip()[:60]
        return ""

    def tool_measure_features(layer_name: str, where: str = "", limit: int = 50) -> Dict[str, Any]:
        """Mengukur luas dan keliling (poligon) atau panjang (garis) per fitur secara ellipsoidal; filter ekspresi QGIS opsional."""
        _check_stop()
        lyr = _vector_layer_or_raise(layer_name, "mengukur fitur")
        try:
            lim = max(1, min(int(limit), 200))
        except Exception:
            raise RuntimeError("Parameter limit harus berupa bilangan bulat.")
        feats, more = _features_by_filter(lyr, where, lim)
        if not feats:
            raise RuntimeError("Tidak ada fitur yang cocok untuk diukur.")
        poly_type = _enum_first("Qgis.GeometryType.Polygon", "QgsWkbTypes.PolygonGeometry")
        line_type = _enum_first("Qgis.GeometryType.Line", "QgsWkbTypes.LineGeometry")
        da = _make_distance_area(lyr.crs())
        rows = []
        total_area = 0.0
        total_len = 0.0
        for feat in feats:
            _check_stop()
            geom = feat.geometry()
            if geom is None or geom.isNull() or geom.isEmpty():
                rows.append({"fid": int(feat.id()), "label": _label_of(lyr, feat), "catatan": "geometri kosong"})
                continue
            row: Dict[str, Any] = {"fid": int(feat.id()), "label": _label_of(lyr, feat)}
            gtype = geom.type()
            if gtype == poly_type:
                area = _to_sqm(da, da.measureArea(geom))
                perim = _to_meters(da, da.measurePerimeter(geom))
                row["luas_m2"] = round(area, 3)
                row["luas_ha"] = round(area / 10000.0, 4)
                row["keliling_m"] = round(perim, 3)
                total_area += area
            elif gtype == line_type:
                length = _to_meters(da, da.measureLength(geom))
                row["panjang_m"] = round(length, 3)
                total_len += length
            else:
                row["catatan"] = "titik tidak punya luas atau panjang"
            rows.append(row)
        result: Dict[str, Any] = {
            "layer": lyr.name(),
            "metode": "ellipsoidal (ellipsoid proyek; WGS 84 bila proyek tanpa ellipsoid)",
            "jumlah_fitur_diukur": len(rows),
            "ada_fitur_lagi": bool(more),
            "hasil": rows,
            "catatan": "Nilai ellipsoidal bisa sedikit berbeda dari ukuran bidang datar pada CRS proyeksi.",
        }
        if total_area:
            result["total_luas_m2"] = round(total_area, 3)
            result["total_luas_ha"] = round(total_area / 10000.0, 4)
        if total_len:
            result["total_panjang_m"] = round(total_len, 3)
        _log_step(f"Mengukur {len(rows)} fitur layer '{lyr.name()}'.")
        return result

    def _single_feature(lyr: Any, where: str, which: str) -> Any:
        feats, more = _features_by_filter(lyr, where, 5)
        if not feats:
            raise RuntimeError(f"Tidak ada fitur yang cocok untuk {which} (layer '{lyr.name()}'). Periksa ekspresi filter.")
        if len(feats) > 1:
            labels = ", ".join(f"{_label_of(lyr, f) or f.id()}" for f in feats[:5])
            raise RuntimeError(
                f"Filter untuk {which} cocok dengan lebih dari satu fitur ({labels}{' ...' if more or len(feats) > 4 else ''}). "
                "Persempit ekspresi filter agar hanya satu fitur."
            )
        return feats[0]

    def tool_measure_distance(
        from_layer: str,
        from_where: str,
        to_layer: str = "",
        to_where: str = "",
    ) -> Dict[str, Any]:
        """Mengukur jarak antara dua fitur (masing-masing dipilih dengan ekspresi filter QGIS yang cocok tepat satu fitur): pusat ke pusat dan terdekat."""
        _check_stop()
        la = _vector_layer_or_raise(from_layer, "mengukur jarak")
        lb = _vector_layer_or_raise(to_layer, "mengukur jarak") if str(to_layer or "").strip() else la
        fa = _single_feature(la, from_where, "fitur pertama")
        fb = _single_feature(lb, to_where, "fitur kedua")
        ga = fa.geometry()
        gb = fb.geometry()
        if ga is None or gb is None or ga.isNull() or gb.isNull() or ga.isEmpty() or gb.isEmpty():
            raise RuntimeError("Salah satu fitur tidak punya geometri.")
        if la.crs() != lb.crs():
            ct = QgsCoordinateTransform(lb.crs(), la.crs(), QgsProject.instance().transformContext())
            gb = type(gb)(gb)
            gb.transform(ct)
        da = _make_distance_area(la.crs())
        ca = ga.centroid().asPoint()
        cb = gb.centroid().asPoint()
        center_m = _to_meters(da, da.measureLine(ca, cb))
        nearest_m = None
        try:
            pa = ga.nearestPoint(gb)
            pb = gb.nearestPoint(ga)
            if pa is not None and pb is not None and not pa.isNull() and not pb.isNull():
                nearest_m = _to_meters(da, da.measureLine(pa.asPoint(), pb.asPoint()))
        except Exception:
            nearest_m = None
        result: Dict[str, Any] = {
            "fitur_pertama": f"{la.name()}: {_label_of(la, fa) or fa.id()}",
            "fitur_kedua": f"{lb.name()}: {_label_of(lb, fb) or fb.id()}",
            "jarak_pusat_ke_pusat_m": round(center_m, 3),
            "metode": "ellipsoidal (ellipsoid proyek; WGS 84 bila proyek tanpa ellipsoid)",
        }
        if nearest_m is not None:
            result["jarak_terdekat_m"] = round(nearest_m, 3)
        _log_step("Mengukur jarak antara dua fitur.")
        return result

    def tool_measure_between_points(x1: float, y1: float, x2: float, y2: float, crs: str = "") -> Dict[str, Any]:
        """Mengukur jarak ellipsoidal antara dua titik berkoordinat; crs opsional (mis. EPSG:4326), bawaan CRS proyek."""
        _check_stop()
        try:
            pts = [float(x1), float(y1), float(x2), float(y2)]
        except Exception:
            raise RuntimeError("Koordinat x1, y1, x2, y2 harus berupa angka.")
        from qgis.core import QgsPointXY
        clean_crs = str(crs or "").strip()
        crs_obj = QgsCoordinateReferenceSystem(clean_crs) if clean_crs else QgsProject.instance().crs()
        if crs_obj is None or not crs_obj.isValid():
            raise RuntimeError(f"CRS '{clean_crs}' tidak valid.")
        da = _make_distance_area(crs_obj)
        dist = _to_meters(da, da.measureLine(QgsPointXY(pts[0], pts[1]), QgsPointXY(pts[2], pts[3])))
        _log_step("Mengukur jarak antara dua titik.")
        return {
            "jarak_m": round(dist, 3),
            "jarak_km": round(dist / 1000.0, 4),
            "crs": crs_obj.authid(),
            "metode": "ellipsoidal (ellipsoid proyek; WGS 84 bila proyek tanpa ellipsoid)",
        }

    return {
        "_make_distance_area": _make_distance_area,
        "_metric_enum": _metric_enum,
        "_sqm_enum": _sqm_enum,
        "_to_meters": _to_meters,
        "_to_sqm": _to_sqm,
        "_label_of": _label_of,
        "tool_measure_features": tool_measure_features,
        "_single_feature": _single_feature,
        "tool_measure_distance": tool_measure_distance,
        "tool_measure_between_points": tool_measure_between_points,
    }
