# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Tool masukan/keluaran layer: tambah, hapus, simpan, duplikat, dan cari berkas spasial."""

import os
from typing import Any, Dict, List

from qgis.core import (
    QgsProject,
    QgsRasterLayer,
    QgsVectorFileWriter,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.utils import iface

from ..core.compat import _GEOM_NULL, _LAYER_VECTOR, _WRITER_OK, _WRITER_OVERWRITE_FILE
from .context import ToolContext
from ..core.safe_utils import swallow


def build_layer_io_tools(ctx: ToolContext, shared: Dict[str, Any]) -> Dict[str, Any]:
    """Tool masukan/keluaran layer: tambah, hapus, simpan, duplikat, dan cari berkas spasial."""
    _check_stop = ctx.check_stop
    _log_step = ctx.log_step
    confirm_bridge = ctx.confirm_bridge
    confirm_action = ctx.confirm_action
    resolve_target_layer = ctx.resolve_target_layer
    set_artifact = ctx.set_artifact
    _to_bool = shared["_to_bool"]
    _vector_layer_or_raise = shared["_vector_layer_or_raise"]

    def tool_save_vector_layer(
        layer_or_name: Any,
        output_path: str,
        driver_name: str = "",
        load_into_project: bool = False,
        layer_name: str = "",
    ) -> Dict[str, Any]:
        """Menyimpan layer vektor ke file (.gpkg/.shp/.geojson) lewat QgsVectorFileWriter.writeAsVectorFormatV3.

        - File yang sudah ada TIDAK ditimpa tanpa persetujuan pengguna (dialog konfirmasi).
        - CreateOrOverwriteFile hanya diset eksplisit setelah izin menimpa diperoleh.
        - Hasil ekspor diverifikasi: kode error writer, keberadaan file, ukuran file,
          lalu file dibuka ulang sebagai layer dan jumlah fitur/tipe geometrinya dibandingkan.
        """
        _check_stop()
        lyr = resolve_target_layer(layer_or_name)
        if lyr is None or not getattr(lyr, "isValid", lambda: False)() or lyr.type() != _LAYER_VECTOR:
            raise RuntimeError(f"Layer vektor '{layer_or_name}' tidak ditemukan atau tidak valid untuk disimpan.")

        clean_out = (output_path or "").strip().replace("\\", "/")
        if not clean_out:
            raise RuntimeError("Path file tujuan penyimpanan layer belum diisi.")

        if not os.path.isabs(clean_out):
            raise RuntimeError(
                "Path penyimpanan harus berupa path lengkap/absolut."
            )

        # Tentukan driver dan path final SEBELUM memeriksa keberadaan file, supaya
        # pemeriksaan os.path.exists() dilakukan pada path yang benar-benar akan ditulis.
        ext = os.path.splitext(clean_out)[1].lower()
        drv = (driver_name or "").strip()
        if not drv:
            if ext == ".shp":
                drv = "ESRI Shapefile"
            elif ext in (".geojson", ".json"):
                drv = "GeoJSON"
            else:
                drv = "GPKG"
        if not ext:
            default_ext = {"ESRI Shapefile": ".shp", "GeoJSON": ".geojson"}.get(drv, ".gpkg")
            clean_out = clean_out + default_ext
            ext = default_ext

        if os.path.isdir(clean_out):
            raise RuntimeError(f"Path tujuan '{clean_out}' adalah folder, bukan file.")

        out_dir = os.path.dirname(clean_out)
        if not out_dir or not os.path.isdir(out_dir):
            raise RuntimeError(
                f"Folder tujuan '{out_dir}' tidak ditemukan. "
                "Pilih folder yang sudah tersedia."
            )

        if not os.access(out_dir, os.W_OK):
            raise RuntimeError(
                f"Folder tujuan '{out_dir}' tidak memiliki izin tulis."
            )

        def _norm_source_path(src: Any) -> str:
            raw = str(src or "").split("|")[0].strip()
            return os.path.normcase(os.path.realpath(os.path.expanduser(raw)))

        # Simpan jumlah fitur & famili geometri sumber untuk pembanding saat verifikasi.
        src_count = int(lyr.featureCount())
        src_geom_family = QgsWkbTypes.geometryType(lyr.wkbType())

        # ---- Izin menimpa -------------------------------------------------------------
        overwrite_granted = False
        if os.path.exists(clean_out):
            if _norm_source_path(lyr.source()) == _norm_source_path(clean_out):
                raise RuntimeError(
                    f"File tujuan '{clean_out}' adalah sumber data layer '{lyr.name()}' itu sendiri. "
                    "Menimpanya akan merusak data. Gunakan nama file lain."
                )

            if confirm_bridge is None:
                # Tanpa jalur konfirmasi, izin menimpa tidak bisa diperoleh.
                # (confirm_action() mengembalikan True bila bridge None, jadi tidak dipakai di sini.)
                raise RuntimeError(
                    f"File tujuan '{clean_out}' sudah ada dan konfirmasi pengguna tidak tersedia. "
                    "Gunakan nama file lain agar tidak menimpa file lama."
                )

            in_use_by = []
            target_norm = _norm_source_path(clean_out)
            for other in QgsProject.instance().mapLayers().values():
                try:
                    if _norm_source_path(other.source()) == target_norm:
                        in_use_by.append(other.name())
                except Exception as _exc:
                    swallow(_exc, 'layer_io')
                    continue

            warn_lines = [f"File '{clean_out}' sudah ada. Timpa file ini dengan layer '{lyr.name()}'?"]
            if drv == "GPKG":
                warn_lines.append("Seluruh isi GeoPackage (semua layer di dalamnya) akan diganti.")
            if in_use_by:
                warn_lines.append("File ini sedang dipakai layer proyek: " + ", ".join(in_use_by) + ".")
            warn_lines.append("Isi file lama tidak dapat dikembalikan.")

            overwrite_granted = bool(confirm_action("\n".join(warn_lines)))
            _check_stop()
            if not overwrite_granted:
                raise RuntimeError(
                    f"Penimpaan file '{clean_out}' tidak disetujui pengguna, layer tidak disimpan. "
                    "Gunakan nama file lain; jangan ulangi permintaan yang sama."
                )

        # Cek ulang tepat sebelum menulis: bila file muncul setelah pemeriksaan awal
        # dan izin belum ada, hentikan agar tidak tertimpa tanpa persetujuan.
        if not overwrite_granted and os.path.exists(clean_out):
            raise RuntimeError(
                f"File tujuan '{clean_out}' ternyata sudah ada. "
                "Gunakan nama file lain agar tidak menimpa file lama."
            )

        proj = QgsProject.instance()
        options = QgsVectorFileWriter.SaveVectorOptions()
        options.driverName = drv
        options.fileEncoding = "UTF-8"
        if layer_name:
            options.layerName = layer_name.strip()
        if overwrite_granted:
            # Hanya diset eksplisit setelah pengguna menyetujui penimpaan.
            options.actionOnExistingFile = _WRITER_OVERWRITE_FILE

        err_code, err_msg, new_file, new_layer = QgsVectorFileWriter.writeAsVectorFormatV3(
            lyr,
            clean_out,
            proj.transformContext(),
            options,
        )
        saved_path = (new_file or clean_out).replace("\\", "/")
        partial_note = (
            " File lama sudah terlanjur diganti, sehingga isi file mungkin tidak lengkap."
            if overwrite_granted else ""
        )

        # ---- Verifikasi hasil ekspor --------------------------------------------------
        if err_code != _WRITER_OK:
            raise RuntimeError(
                f"Gagal menyimpan layer '{lyr.name()}' ke '{clean_out}': {err_msg or err_code}.{partial_note}"
            )

        if not os.path.exists(saved_path) or not os.path.isfile(saved_path):
            raise RuntimeError(
                f"Writer melaporkan sukses, tetapi file '{saved_path}' tidak ditemukan di disk."
            )
        if os.path.getsize(saved_path) <= 0:
            raise RuntimeError(f"File hasil '{saved_path}' kosong (0 byte).{partial_note}")

        if drv == "ESRI Shapefile":
            base_no_ext = os.path.splitext(saved_path)[0]
            missing = [s for s in (".shp", ".shx", ".dbf") if not os.path.exists(base_no_ext + s)]
            if missing:
                raise RuntimeError(
                    f"Shapefile hasil tidak lengkap, komponen hilang: {', '.join(missing)}.{partial_note}"
                )

        reopen_uri = f"{saved_path}|layername={new_layer}" if new_layer else saved_path
        check_layer = QgsVectorLayer(reopen_uri, "_verifikasi_simpan", "ogr")
        try:
            if not check_layer.isValid():
                raise RuntimeError(
                    f"File '{saved_path}' tersimpan tetapi tidak dapat dibuka kembali sebagai layer vektor.{partial_note}"
                )
            out_count = int(check_layer.featureCount())
            if src_count >= 0 and out_count >= 0 and out_count != src_count:
                raise RuntimeError(
                    f"Jumlah fitur hasil ({out_count}) berbeda dengan layer sumber ({src_count}).{partial_note}"
                )
            out_geom_family = QgsWkbTypes.geometryType(check_layer.wkbType())
            if src_geom_family != _GEOM_NULL and out_geom_family != src_geom_family:
                raise RuntimeError(
                    f"Tipe geometri hasil tidak sama dengan layer sumber.{partial_note}"
                )
        finally:
            # Lepaskan handle file agar tidak terkunci (penting di Windows/GeoPackage).
            check_layer = None

        size_kb = round(os.path.getsize(saved_path) / 1024.0, 1)
        _log_step(
            f"Layer '{lyr.name()}' berhasil disimpan ke '{saved_path}' "
            f"({size_kb} KB, {out_count} fitur, terverifikasi dibuka ulang"
            f"{', menimpa file lama' if overwrite_granted else ''})."
        )

        loaded_name = ""
        if load_into_project:
            disp_name = layer_name.strip() or os.path.splitext(os.path.basename(saved_path))[0]
            loaded = tool_add_vector_layer(reopen_uri, disp_name)
            if overwrite_granted and hasattr(loaded, "reload"):
                try:
                    loaded.reload()  # segarkan cache bila layer lama dengan sumber sama sudah ada di proyek
                except Exception as _exc:
                    swallow(_exc, 'layer_io')
            loaded_name = disp_name

        return {
            "source_layer": lyr.name(),
            "output_path": saved_path,
            "driver": drv,
            "size_kb": size_kb,
            "feature_count": out_count,
            "overwritten": overwrite_granted,
            "verified_reopen": True,
            "loaded_as": loaded_name,
        }

    def tool_find_spatial_files(folder_path: str, keyword: str = "") -> List[str]:
        """Mencari file spasial (.shp, .gpkg, .geojson, .json, .kml, .tif, .tiff) di folder lokal secara aman."""
        _check_stop()
        clean_dir = os.path.normpath((folder_path or "").strip())
        if not clean_dir or not os.path.isdir(clean_dir):
            raise RuntimeError(f"Direktori tidak ditemukan: '{folder_path}'.")
        allowed_exts = {".shp", ".gpkg", ".geojson", ".json", ".kml", ".gml", ".tab", ".tif", ".tiff"}
        kw = (keyword or "").strip().lower()
        found: List[str] = []
        for root_dir, _, files in os.walk(clean_dir):
            _check_stop()
            for fname in files:
                ext = os.path.splitext(fname)[1].lower()
                if ext in allowed_exts:
                    full_p = os.path.join(root_dir, fname).replace("\\", "/")
                    if not kw or kw in fname.lower():
                        found.append(full_p)
            if len(found) >= 100:
                break
        _log_step(f"Ditemukan {len(found)} file spasial di '{clean_dir}'.")
        return found

    def tool_add_vector_layer(uri: str, name: str, provider: str = "ogr") -> Any:
        _check_stop()
        clean_uri = (uri or "").strip().replace("\\", "/")
        if os.path.isdir(clean_uri):
            candidates = tool_find_spatial_files(clean_uri, keyword=name)
            if not candidates:
                candidates = tool_find_spatial_files(clean_uri, keyword="")
            vec_exts = (".gpkg", ".shp", ".geojson", ".json", ".kml", ".gml", ".tab")
            vec_candidates = [p for p in candidates if p.lower().endswith(vec_exts)]
            if len(vec_candidates) == 1:
                clean_uri = vec_candidates[0]
            elif len(vec_candidates) > 1:
                raise RuntimeError(
                    f"Path '{uri}' adalah folder berisi beberapa file vektor: {vec_candidates}. "
                    "Pilih file spesifik sebelum memanggil tool_add_vector_layer."
                )
            else:
                raise RuntimeError(f"Tidak ditemukan file vektor di dalam folder '{uri}'.")

        def _normalized_vector_source(source_uri: str) -> str:
            source_text = str(source_uri or "").strip().replace("\\", "/")
            source_path, separator, source_options = source_text.partition("|")
            normalized_path = os.path.normcase(os.path.realpath(os.path.expanduser(source_path)))
            normalized_path = os.path.normpath(normalized_path)
            return normalized_path + (separator + source_options if separator else "")

        target_source = _normalized_vector_source(clean_uri)
        project = QgsProject.instance()
        for existing_layer in project.mapLayers().values():
            try:
                if (existing_layer.isValid()
                        and existing_layer.type() == _LAYER_VECTOR
                        and _normalized_vector_source(existing_layer.source()) == target_source):
                    if iface is not None:
                        try:
                            iface.setActiveLayer(existing_layer)
                        except Exception as _exc:
                            swallow(_exc, 'layer_io')
                    set_artifact(name, existing_layer)
                    _log_step(
                        f"Layer '{existing_layer.name()}' tidak ditambahkan ulang karena "
                        "sumber data yang sama sudah ada di proyek."
                    )
                    return existing_layer
            except Exception as _exc:
                swallow(_exc, 'layer_io')
                continue

        lyr = QgsVectorLayer(clean_uri, name, provider)
        if not lyr.isValid():
            raise RuntimeError(f"Gagal memuat layer vektor '{name}' dari URI: {clean_uri}")
        project.addMapLayer(lyr)
        if iface is not None:
            try:
                iface.setActiveLayer(lyr)
            except Exception as _exc:
                swallow(_exc, 'layer_io')
        set_artifact(name, lyr)
        return lyr

    def tool_add_raster_layer(uri: str, name: str, provider: str = "gdal") -> Any:
        _check_stop()
        clean_uri = (uri or "").strip().replace("\\", "/")
        lyr = QgsRasterLayer(clean_uri, name, provider)
        if not lyr.isValid():
            raise RuntimeError(f"Gagal memuat layer raster '{name}' dari URI: {clean_uri}")
        QgsProject.instance().addMapLayer(lyr)
        if iface is not None:
            try:
                iface.setActiveLayer(lyr)
            except Exception as _exc:
                swallow(_exc, 'layer_io')
        set_artifact(name, lyr)
        return lyr

    def tool_remove_layer(layer_name: str) -> bool:
        _check_stop()
        matches = QgsProject.instance().mapLayersByName(layer_name)
        if not matches:
            return False
        if not confirm_action(f"Hapus layer '{layer_name}' dari proyek QGIS?"):
            raise RuntimeError(
                f"Penghapusan layer '{layer_name}' tidak disetujui pengguna; layer tidak dihapus. "
                "Jangan mengulanginya atas inisiatif sendiri; bila pengguna memintanya lagi secara eksplisit, ajukan ulang agar dialog muncul kembali."
            )
        _check_stop()
        for lyr in matches:
            QgsProject.instance().removeMapLayer(lyr.id())
        _log_step(f"Layer '{layer_name}' dihapus dari proyek.")
        return True

    def tool_duplicate_layer(layer_name: str, new_name: str = "", selected_only: Any = False) -> Dict[str, Any]:
        """Menyalin layer vektor ke layer sementara (memory) baru; data asli tidak berubah. selected_only=true hanya menyalin fitur terpilih."""
        _check_stop()
        from qgis.core import QgsFeature
        lyr = _vector_layer_or_raise(layer_name, "menduplikat layer")
        only_sel = _to_bool(selected_only, "selected_only")
        max_features = 200000
        count_src = int(lyr.selectedFeatureCount()) if only_sel else int(lyr.featureCount())
        if count_src > max_features:
            raise RuntimeError(f"Layer terlalu besar untuk disalin ke memori ({count_src} fitur; batas {max_features}). Gunakan algoritma ekspor.")
        geom_str = QgsWkbTypes.displayString(lyr.wkbType())
        uri = "None" if str(geom_str).lower() in ("nogeometry", "unknown") else str(geom_str)
        clean_name = str(new_name or "").strip() or f"{lyr.name()}_salinan"
        mem = QgsVectorLayer(uri, clean_name, "memory")
        if not mem.isValid():
            raise RuntimeError("Gagal membuat layer sementara untuk salinan.")
        mem.setCrs(lyr.crs())
        dp = mem.dataProvider()
        dp.addAttributes(lyr.fields().toList())
        mem.updateFields()
        source_iter = lyr.getSelectedFeatures() if only_sel else lyr.getFeatures()
        new_feats = []
        for feat in source_iter:
            _check_stop()
            nf = QgsFeature(mem.fields())
            nf.setGeometry(feat.geometry())
            nf.setAttributes(feat.attributes())
            new_feats.append(nf)
        if new_feats:
            ok, _added = dp.addFeatures(new_feats)
            if not ok:
                raise RuntimeError("Gagal menyalin fitur ke layer sementara.")
        mem.updateExtents()
        try:
            renderer = lyr.renderer()
            if renderer is not None:
                mem.setRenderer(renderer.clone())
        except Exception as _exc:
            swallow(_exc, 'layer_io')
        QgsProject.instance().addMapLayer(mem)
        _log_step(f"Layer '{lyr.name()}' disalin menjadi '{clean_name}' ({len(new_feats)} fitur).")
        return {
            "layer_asli": lyr.name(),
            "layer_salinan": mem.name(),
            "layer_id": mem.id(),
            "feature_count": int(mem.featureCount()),
            "crs": mem.crs().authid() if mem.crs().isValid() else None,
            "peringatan": "Layer salinan bersifat sementara (memory); simpan ke berkas bila ingin permanen.",
        }

    return {
        "tool_save_vector_layer": tool_save_vector_layer,
        "tool_find_spatial_files": tool_find_spatial_files,
        "tool_add_vector_layer": tool_add_vector_layer,
        "tool_add_raster_layer": tool_add_raster_layer,
        "tool_remove_layer": tool_remove_layer,
        "tool_duplicate_layer": tool_duplicate_layer,
    }
