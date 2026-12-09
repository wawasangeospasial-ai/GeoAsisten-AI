# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Kompatibilitas Qt5/Qt6 dan QGIS 3/4.

Kode memakai nama enum bertingkat (mis. ``Qt.AlignmentFlag.AlignHCenter``) yang
valid di PyQt5 (QGIS 3.34) maupun PyQt6 (QGIS 4). Enum QGIS yang namanya
berbeda antar versi dirujuk lewat ``_enum_first()`` agar tidak bergantung pada
alias lama yang dihapus di QGIS 4."""

from typing import Any

from qgis.core import (
    Qgis,
    QgsUnitTypes,
)
from qgis import core as _qgis_core
from qgis.PyQt.QtGui import QFont
from .safe_utils import swallow


class _LazyProcessing:
    """Impor modul `processing` saat pertama dipakai, bukan saat plugin dimuat.

    Plugin Processing bisa belum siap ketika QGIS mengimpor plugin ini
    (urutan pemuatan plugin tidak dijamin). Impor di level modul membuat
    plugin gagal dimuat dengan ``ModuleNotFoundError: processing``.
    """

    _module = None

    def _load(self):
        if self._module is None:
            try:
                from qgis import processing as _proc  # QGIS >= 3.x (shim resmi)
            except Exception:
                import processing as _proc  # fallback lama
            self._module = _proc
        return self._module

    def __getattr__(self, name):
        return getattr(self._load(), name)


processing = _LazyProcessing()


def _enum_first(*paths: str, default: Any = None) -> Any:
    """Ambil anggota enum pertama yang tersedia dari beberapa jalur bertitik.

    Contoh: _enum_first("Qgis.VectorExportResult.Success", "QgsVectorFileWriter.NoError")
    """
    scope = vars(_qgis_core)
    for path in paths:
        try:
            parts = path.split(".")
            obj = scope[parts[0]]
            for part in parts[1:]:
                obj = getattr(obj, part)
            return obj
        except Exception as _exc:
            swallow(_exc, 'compat')
            continue
    return default


def _make_font(family: str, size: Any, bold: bool = False) -> QFont:
    """QFont lintas Qt5/Qt6 (konstruktor QFont dengan bobot enum ditolak PyQt6)."""
    font = QFont(family, int(size))
    if bold:
        font.setBold(True)
    return font


_LAYER_VECTOR = Qgis.LayerType.Vector
_LAYER_RASTER = Qgis.LayerType.Raster
_GEOM_POINT = Qgis.GeometryType.Point
_GEOM_LINE = Qgis.GeometryType.Line
_GEOM_POLYGON = Qgis.GeometryType.Polygon
_GEOM_NULL = Qgis.GeometryType.Null
_STAT_MIN = _enum_first("Qgis.RasterBandStatistic.Min", "QgsRasterBandStats.Stats.Min", "QgsRasterBandStats.Min")
_STAT_MAX = _enum_first("Qgis.RasterBandStatistic.Max", "QgsRasterBandStats.Stats.Max", "QgsRasterBandStats.Max")
_RAMP_INTERPOLATED = _enum_first(
    "Qgis.ShaderInterpolationMethod.Linear", "QgsColorRampShader.Type.Interpolated", "QgsColorRampShader.Interpolated"
)
_WRITER_OK = _enum_first(
    "Qgis.VectorExportResult.Success", "QgsVectorFileWriter.WriterError.NoError", "QgsVectorFileWriter.NoError"
)
_WRITER_OVERWRITE_FILE = _enum_first(
    "QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteFile", "QgsVectorFileWriter.CreateOrOverwriteFile"
)
_EXPORT_OK = _enum_first("QgsLayoutExporter.ExportResult.Success", "QgsLayoutExporter.Success")
_PARAM_FLAG_OPTIONAL = _enum_first(
    "Qgis.ProcessingParameterFlag.Optional",
    "QgsProcessingParameterDefinition.Flag.FlagOptional",
    "QgsProcessingParameterDefinition.FlagOptional",
)


def _resolve_qgis_enum(new_path, old_owner, old_name):
    """Ambil enum QGIS gaya baru (Qgis.X.Y, QGIS >= 3.30) atau gaya lama (QgsUnitTypes.Z)."""
    try:
        obj = Qgis
        for part in new_path.split("."):
            obj = getattr(obj, part)
        return obj
    except Exception:
        return getattr(old_owner, old_name, None)


_DIST_METERS = _resolve_qgis_enum("DistanceUnit.Meters", QgsUnitTypes, "DistanceMeters")
_DIST_DEGREES = _resolve_qgis_enum("DistanceUnit.Degrees", QgsUnitTypes, "DistanceDegrees")
_LAYOUT_MM = _resolve_qgis_enum("LayoutUnit.Millimeters", QgsUnitTypes, "LayoutMillimeters")
