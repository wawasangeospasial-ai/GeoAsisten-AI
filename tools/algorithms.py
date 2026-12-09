# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Tool algoritma Processing: inspeksi, pencarian, eksekusi, dan verifikasi layer hasil."""

import difflib
import os
import re
import time
from typing import Any, Dict, List, Tuple

from qgis.core import (
    QgsApplication,
    QgsProcessingParameterFeatureSource,
    QgsProject,
    QgsVectorLayer,
    QgsWkbTypes,
)

from ..core.actions import build_algorithm_confirmation_message, classify_algorithm_risk, classify_parameter_risk, default_safe_roots
from ..core.compat import _DIST_METERS, _GEOM_LINE, _GEOM_POINT, _GEOM_POLYGON, _LAYER_RASTER, _LAYER_VECTOR, processing
from ..core.processing_utils import _get_param_type_name, _is_param_optional, _is_param_output_dest, inspect_processing_algorithm, validate_output_target_path, validate_processing_algorithm
from ..core.project_context import _get_raster_metadata, _resolve_layer_obj
from ..core.state import AgentWorkspaceState
from .context import ToolContext
from ..core.safe_utils import swallow


def build_algorithm_tools(ctx: ToolContext, shared: Dict[str, Any]) -> Dict[str, Any]:
    """Tool algoritma Processing: inspeksi, pencarian, eksekusi, dan verifikasi layer hasil."""
    _check_stop = ctx.check_stop
    _log_step = ctx.log_step
    artifacts = ctx.artifacts
    confirm_bridge = ctx.confirm_bridge
    confirm_action = ctx.confirm_action

    def tool_inspect_algorithm(alg_id: str) -> Dict[str, Any]:
        """Membaca definisi seluruh parameter (termasuk tipe, default, wajib/opsional, dan enum) algoritma QGIS."""
        _check_stop()
        info = inspect_processing_algorithm(alg_id)
        _log_step(f"Parameter algoritma '{alg_id}' diperiksa ({info.get('parameter_count', 0)} parameter).")
        return info

    def tool_list_processing_providers(include_disabled: bool = False) -> List[Dict[str, Any]]:
        """Daftar provider Processing QGIS beserta status dan jumlah algoritmanya."""
        _check_stop()
        registry = QgsApplication.processingRegistry()
        result = []
        for provider in registry.providers():
            try:
                enabled = bool(provider.isActive())
            except Exception:
                enabled = True
            if not include_disabled and not enabled:
                continue
            try:
                algorithms = provider.algorithms()
            except Exception:
                algorithms = []
            result.append({
                "id": str(provider.id()),
                "name": str(provider.name()),
                "active": enabled,
                "algorithm_count": len(algorithms),
            })
        result.sort(key=lambda item: item["id"].lower())
        _log_step(f"Inventaris provider Processing: {len(result)} provider.")
        return result

    def tool_discover_algorithms(
        query: str = "",
        provider_id: str = "",
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        """Menemukan algoritma Processing; pencarian interpolasi memakai filter relevansi khusus."""
        _check_stop()
        registry = QgsApplication.processingRegistry()
        raw_query = (query or "").strip().lower()
        # Normalisasi istilah Indonesia yang lazim dipakai untuk metadata Processing berbahasa Inggris.
        q = raw_query.replace("interpolasi", "interpolation")
        pid = (provider_id or "").strip().lower()
        interpolation_intent = "interpolat" in q
        raster_intent = any(t in q.split() for t in ("raster", "dem", "permukaan"))
        # Pencarian umum: tiap kata harus ada (urutan bebas), bukan seluruh query sebagai satu potongan teks.
        q_tokens = [t for t in re.split(r"[\s,;/]+", q) if t]
        rows = []
        unmatched: List[Tuple[Any, Dict[str, Any], str]] = []
        for alg in registry.algorithms():
            _check_stop()
            try:
                aid = str(alg.id())
                provider_obj = alg.provider()
                pname = str(provider_obj.id()) if provider_obj else ""
                name = str(alg.displayName())
                group = str(alg.group()) if hasattr(alg, "group") else ""
                provider_name = str(provider_obj.name()) if provider_obj else pname
                # Pertahankan pencocokan lama untuk semua pencarian non-interpolasi.
                haystack = " ".join((aid, name, group, provider_name)).lower()
                if pid and pname.lower() != pid:
                    continue
                if interpolation_intent:
                    try:
                        help_text = str(alg.shortHelpString() or "")
                    except Exception:
                        help_text = ""
                    try:
                        tags_text = " ".join(str(x) for x in (alg.tags() or []))
                    except Exception:
                        tags_text = ""
                    interpolation_haystack = " ".join((haystack, help_text, tags_text)).lower()
                    if "interpolat" not in interpolation_haystack:
                        continue
                    if any(term in interpolation_haystack for term in
                           ("heatmap", "kernel density", "line density", "point density")):
                        continue
                    if raster_intent:
                        # Pencarian khusus interpolasi raster dibatasi pada algoritma
                        # interpolasi raster QGIS yang telah diverifikasi.
                        # Algoritma lain seperti PDAL TIN export dan interpolate point
                        # on line tidak boleh masuk ke hasil kategori ini.
                        allowed_raster_interpolation_ids = {
                            "qgis:idwinterpolation",
                            "qgis:tininterpolation",
                        }
                        if aid.lower() not in allowed_raster_interpolation_ids:
                            continue
                elif q_tokens:
                    try:
                        tags_text_g = " ".join(str(x) for x in (alg.tags() or []))
                    except Exception:
                        tags_text_g = ""
                    hay_tags = (haystack + " " + tags_text_g.lower())
                    if not all(tok in hay_tags for tok in q_tokens):
                        unmatched.append((alg, {
                            "id": aid, "name": name, "provider_id": pname,
                            "provider": provider_name, "group": group,
                        }, hay_tags))
                        continue
                rows.append({
                    "id": aid,
                    "name": name,
                    "provider_id": pname,
                    "provider": provider_name,
                    "group": group,
                })
            except Exception as _exc:
                swallow(_exc, 'algorithms')
                continue
            # Perilaku batas hasil lama tetap berlaku untuk pencarian selain interpolasi.
            if not interpolation_intent and len(rows) >= max(1, min(int(limit), 500)):
                break

        if interpolation_intent:
            rows.sort(key=lambda r: (
                0 if "interpolation" in (r["id"] + " " + r["name"]).lower() else 1,
                r["name"].lower(),
            ))
            rows = rows[:max(1, min(int(limit), 500))]
        elif q_tokens and not rows:
            # Cadangan: bila nama/grup/tag tidak cocok, cari juga di teks bantuan algoritma.
            for alg_u, info_u, hay_u in unmatched:
                _check_stop()
                try:
                    help_u = str(alg_u.shortHelpString() or "").lower()
                except Exception:
                    help_u = ""
                if all(tok in (hay_u + " " + help_u) for tok in q_tokens):
                    rows.append(info_u)
                    if len(rows) >= max(1, min(int(limit), 500)):
                        break
        _log_step(f"Penemuan algoritma Processing: {len(rows)} hasil (query='{query or '*'}').")
        if not rows and (q_tokens or pid):
            return [_build_no_match_hint(registry, q_tokens, pid, query)]
        return rows

    def _build_no_match_hint(registry: Any, q_tokens: List[str], pid: str, query: str) -> Dict[str, Any]:
        """Saat pencarian kosong: kembalikan petunjuk (kata mirip, algoritma mirip, grup) agar model tidak menebak."""
        words_by_alg: List[Tuple[str, str, str, set]] = []
        vocab: set = set()
        groups: set = set()
        for alg_h in registry.algorithms():
            try:
                prov_h = alg_h.provider()
                pname_h = str(prov_h.id()) if prov_h else ""
                if pid and pname_h.lower() != pid:
                    continue
                aid_h = str(alg_h.id())
                name_h = str(alg_h.displayName())
                group_h = str(alg_h.group()) if hasattr(alg_h, "group") else ""
                try:
                    tags_h = " ".join(str(x) for x in (alg_h.tags() or []))
                except Exception:
                    tags_h = ""
                ws = set(re.findall(r"[a-z0-9]{3,}", " ".join((aid_h, name_h, group_h, tags_h)).lower()))
                words_by_alg.append((aid_h, name_h, group_h, ws))
                vocab |= ws
                if group_h:
                    groups.add(group_h)
            except Exception as _exc:
                swallow(_exc, 'algorithms')
                continue
        # Koreksi salah ketik per kata (mis. 'bufer' -> 'buffer', 'reprojet' -> 'reproject').
        corrections: Dict[str, List[str]] = {}
        vocab_list = sorted(vocab)
        for tok in q_tokens:
            if tok in vocab:
                continue
            close = difflib.get_close_matches(tok, vocab_list, n=3, cutoff=0.75)
            if close:
                corrections[tok] = close
        wanted = set(q_tokens) | {c for lst in corrections.values() for c in lst}
        scored = []
        for aid_h, name_h, group_h, ws in words_by_alg:
            score = sum(1 for w in wanted if w in ws)
            if score:
                scored.append((-score, name_h.lower(), aid_h, name_h))
        scored.sort()
        similar = [{"id": aid_h, "name": name_h} for _, _, aid_h, name_h in scored[:8]]
        hint = {
            "no_match": True,
            "query": str(query or ""),
            "saran": (
                "Tidak ada algoritma yang cocok. Nama dan tag algoritma QGIS berbahasa Inggris: coba 1-2 kata kunci "
                "Inggris yang lebih pendek (mis. clip, buffer, reproject, dissolve, merge, centroid), atau cari dengan "
                "nama salah satu grup di 'grup_tersedia'. Jangan mengarang ID algoritma."
            ),
        }
        if corrections:
            hint["kata_mirip"] = corrections
        if similar:
            hint["algoritma_mirip"] = similar
        hint["grup_tersedia"] = sorted(groups)[:25]
        return hint

    def tool_search_algorithms(query: str, limit: int = 50) -> List[Dict[str, Any]]:
        """Alias pencarian algoritma Processing berdasarkan kata kunci."""
        return tool_discover_algorithms(query=query, limit=limit)

    def tool_get_algorithm_history(limit: int = 30) -> List[Dict[str, Any]]:
        """Riwayat pemanggilan algoritma Processing pada sesi agent ini."""
        _check_stop()
        history = artifacts.get("_processing_algorithm_history", [])
        return list(history[-max(1, min(int(limit), 200)):])

    def _preflight_repair_vector_sources(alg: Any, safe_params: Dict[str, Any]) -> None:
        """Periksa parameter feature-source; jika geometri invalid, perbaiki salinan memory tanpa mengubah sumber."""
        if str(alg.id()).lower() == "native:fixgeometries":
            return
        try:
            definitions = list(alg.parameterDefinitions() or [])
        except Exception:
            definitions = []
        for pdef in definitions:
            _check_stop()
            pname = str(pdef.name() or "")
            if pname not in safe_params:
                continue
            value = safe_params.get(pname)
            if value in (None, ""):
                continue
            ptype = _get_param_type_name(pdef).lower()
            is_feature_source = (
                isinstance(pdef, QgsProcessingParameterFeatureSource)
                or "featuresource" in ptype
                or "feature source" in ptype
            )
            if not is_feature_source:
                continue
            layer = _resolve_layer_obj(value, artifacts)
            if layer is None or not hasattr(layer, "type") or layer.type() != _LAYER_VECTOR:
                continue
            if not layer.isValid():
                raise RuntimeError(f"Input vektor '{pname}' tidak valid.")
            invalid_count = 0
            checked = 0
            try:
                total_features = int(layer.featureCount())
            except Exception:
                total_features = -1
            scan_started = time.perf_counter()
            # Iterasi streaming: tidak menampung ID/fitur di memori. Log progres berkala
            # agar layer besar dapat dipantau dan proses tetap bisa dibatalkan.
            for feature in layer.getFeatures():
                _check_stop()
                checked += 1
                if checked == 1 or checked % 5000 == 0:
                    total_label = str(total_features) if total_features >= 0 else "?"
                    _log_step(f"Pemeriksaan geometri '{layer.name()}': {checked:,}/{total_label} fitur diperiksa; invalid={invalid_count}.")
                geom = feature.geometry()
                if geom is None or geom.isNull() or geom.isEmpty():
                    continue
                try:
                    valid = bool(geom.isGeosValid())
                except Exception as primary_exc:
                    try:
                        validation_errors = geom.validateGeometry()
                        valid = len(validation_errors) == 0
                    except Exception as fallback_exc:
                        raise RuntimeError(
                            f"Pemeriksaan geometri layer '{layer.name()}' tidak dapat diselesaikan "
                            f"pada fitur ID {feature.id()}: {primary_exc}; {fallback_exc}"
                        )
                if not valid:
                    invalid_count += 1
            scan_elapsed = time.perf_counter() - scan_started
            _log_step(
                f"Pemeriksaan geometri '{layer.name()}' selesai: {checked:,} fitur, "
                f"{invalid_count} invalid, {scan_elapsed:.1f} detik."
            )
            if invalid_count == 0:
                continue

            _log_step(
                f"Geometri input '{layer.name()}' terdeteksi tidak valid: "
                f"{invalid_count} dari {checked} fitur. Menjalankan perbaikan otomatis."
            )
            _check_stop()
            fix_result = processing.run(
                "native:fixgeometries",
                {"INPUT": layer, "METHOD": 1, "OUTPUT": "memory:"},
            )
            repaired = fix_result.get("OUTPUT") if isinstance(fix_result, dict) else None
            if isinstance(repaired, str):
                repaired = QgsVectorLayer(repaired, f"{layer.name()}_fixed", "memory")
            if repaired is None or not hasattr(repaired, "isValid") or not repaired.isValid():
                raise RuntimeError(
                    f"Perbaikan geometri otomatis untuk layer '{layer.name()}' gagal menghasilkan layer valid."
                )
            repaired_name = f"{layer.name()}_fixed"
            try:
                repaired.setName(repaired_name)
            except Exception as _exc:
                swallow(_exc, 'algorithms')
            # Simpan referensi di artifacts saja; jangan menambahkan layer perantara ke proyek
            # atau mengubah daftar layer yang terlihat oleh pengguna.
            artifacts[f"geometry_fixed:{layer.name()}"] = repaired
            safe_params[pname] = repaired
            _log_step(
                f"Input '{pname}' otomatis dialihkan ke layer hasil perbaikan "
                f"'{repaired.name()}'; layer sumber '{layer.name()}' tetap dipertahankan."
            )

    def verify_output_layer(
        layer_or_name: Any,
        context_label: str = "output",
        require_non_empty: bool = False,
    ) -> Dict[str, Any]:
        """Verifikasi output. Layer vektor valid tanpa fitur dapat diterima secara default."""
        _check_stop()
        if not isinstance(require_non_empty, bool):
            raise TypeError("require_non_empty harus bernilai boolean.")
        lyr = _resolve_layer_obj(layer_or_name, artifacts, exact_name=True)
        if lyr is None or not hasattr(lyr, "isValid") or not lyr.isValid():
            raise RuntimeError(f"Verifikasi '{context_label}' gagal: layer tidak valid atau tidak ditemukan.")

        crs = lyr.crs() if hasattr(lyr, "crs") else None
        crs_valid = bool(crs and crs.isValid())
        ext = lyr.extent() if hasattr(lyr, "extent") else None
        extent_empty = bool(ext is not None and hasattr(ext, "isEmpty") and ext.isEmpty())
        # Untuk vektor, extent tanpa luas (satu titik / titik-titik sejajar) tetap sah.
        # Hanya extent null atau tak hingga yang dianggap kosong.
        extent_null = bool(
            ext is not None and (
                (hasattr(ext, "isNull") and ext.isNull())
                or (hasattr(ext, "isFinite") and not ext.isFinite())
            )
        )
        info: Dict[str, Any] = {
            "success": True,
            "name": lyr.name(),
            "valid": True,
            "layer_type": "unknown",
            "crs": crs.authid() if crs_valid else "INVALID",
            "crs_valid": crs_valid,
            "warnings": [],
        }

        if hasattr(lyr, "type") and lyr.type() == _LAYER_VECTOR:
            info["layer_type"] = "vector"
            info["geometry_type"] = QgsWkbTypes.displayString(lyr.wkbType())
            fc = int(lyr.featureCount())
            info["feature_count"] = fc
            info["has_features"] = fc > 0
            if fc <= 0:
                if require_non_empty:
                    raise RuntimeError(
                        f"Verifikasi '{context_label}' gagal: layer vektor '{lyr.name()}' valid, tetapi tidak memiliki fitur."
                    )
                info["warnings"].append(
                    "Output vektor valid tetapi berisi 0 fitur; periksa apakah memang tidak ada fitur yang memenuhi kondisi/spasial."
                )
            elif extent_null:
                raise RuntimeError(
                    f"Verifikasi '{context_label}' gagal: layer vektor memiliki fitur tetapi extent-nya kosong."
                )
        elif hasattr(lyr, "type") and lyr.type() == _LAYER_RASTER:
            info["layer_type"] = "raster"
            w, h = int(lyr.width()), int(lyr.height())
            bands = int(lyr.bandCount())
            info.update({"width": w, "height": h, "band_count": bands})
            if w <= 0 or h <= 0 or bands <= 0 or extent_empty:
                raise RuntimeError(
                    f"Verifikasi '{context_label}' gagal: dimensi/band/extent raster tidak valid ({w}x{h}, {bands} band)."
                )
        else:
            if extent_empty:
                raise RuntimeError(f"Verifikasi '{context_label}' gagal: extent layer '{lyr.name()}' kosong.")

        _log_step(f"Verifikasi '{context_label}' sukses pada layer '{lyr.name()}'.")
        return info

    def check_layer_ready(
        layer_or_name: Any,
        require_non_empty: bool = True,
        require_projected: bool = False,
        expected_type: str = "any",
        expected_geometry: str = "any",
        require_valid_crs: bool = True,
        require_meter_units: bool = False,
    ) -> Dict[str, Any]:
        """Memeriksa validitas, tipe, geometri, CRS, satuan, dan isi layer tanpa mengubah data."""
        _check_stop()
        if isinstance(require_non_empty, str) or isinstance(require_projected, str):
            raise TypeError(
                "Parameter kedua/ketiga check_layer_ready adalah boolean "
                "require_non_empty dan require_projected. Gunakan keyword expected_type='vector'/'raster'."
            )
        lyr = _resolve_layer_obj(layer_or_name, artifacts, exact_name=True)
        if lyr is None or not hasattr(lyr, "isValid") or not lyr.isValid():
            raise RuntimeError(f"Layer '{layer_or_name}' tidak ditemukan atau tidak valid.")

        actual_type = "vector" if lyr.type() == _LAYER_VECTOR else (
            "raster" if lyr.type() == _LAYER_RASTER else "other"
        )
        expected_type = str(expected_type or "any").strip().lower()
        if expected_type not in ("any", "vector", "raster"):
            raise ValueError("expected_type harus 'any', 'vector', atau 'raster'.")
        if expected_type != "any" and actual_type != expected_type:
            raise RuntimeError(f"Layer '{lyr.name()}' bertipe {actual_type}, padahal diperlukan {expected_type}.")

        crs = lyr.crs() if hasattr(lyr, "crs") else None
        crs_valid = bool(crs and crs.isValid())
        crs_auth = crs.authid() if crs_valid else "INVALID"
        is_geo = bool(crs.isGeographic()) if crs_valid else False
        map_units = str(crs.mapUnits()) if crs_valid else "Unknown"
        if require_valid_crs and not crs_valid:
            raise RuntimeError(f"Layer '{lyr.name()}' memiliki CRS tidak valid/tidak diketahui.")
        if require_projected and (not crs_valid or is_geo):
            raise RuntimeError(f"Layer '{lyr.name()}' memakai CRS '{crs_auth}' yang belum terproyeksi.")
        if require_meter_units and (not crs_valid or is_geo or crs.mapUnits() != _DIST_METERS):
            raise RuntimeError(
                f"Layer '{lyr.name()}' harus memakai CRS terproyeksi dengan satuan meter; "
                f"CRS saat ini {crs_auth}, satuan {map_units}. Reproyeksi ke CRS meter yang sesuai wilayah kerja."
            )

        status: Dict[str, Any] = {
            "success": True, "name": lyr.name(), "valid": True,
            "layer_type": actual_type, "crs": crs_auth,
            "crs_valid": crs_valid, "is_geographic": is_geo,
            "map_units": map_units,
        }
        if actual_type == "vector":
            geom_enum = QgsWkbTypes.geometryType(lyr.wkbType())
            geom_names = {_GEOM_POINT: "point", _GEOM_LINE: "line", _GEOM_POLYGON: "polygon"}
            geom_family = geom_names.get(geom_enum, "unknown")
            geom_detail = QgsWkbTypes.displayString(lyr.wkbType())
            status.update({"geometry_type": geom_detail, "geometry_family": geom_family})
            expected_geometry = str(expected_geometry or "any").strip().lower()
            if expected_geometry not in ("any", "point", "line", "polygon"):
                raise ValueError("expected_geometry harus 'any', 'point', 'line', atau 'polygon'.")
            if expected_geometry != "any" and geom_family != expected_geometry:
                raise RuntimeError(f"Layer '{lyr.name()}' memiliki geometri {geom_detail}, bukan {expected_geometry}.")
            fc = int(lyr.featureCount())
            status["feature_count"] = fc
            if require_non_empty and fc <= 0:
                raise RuntimeError(f"Layer vektor '{lyr.name()}' kosong (0 fitur).")
        elif actual_type == "raster":
            status.update({"width": int(lyr.width()), "height": int(lyr.height()), "band_count": int(lyr.bandCount())})
            if int(lyr.width()) <= 0 or int(lyr.height()) <= 0 or int(lyr.bandCount()) <= 0:
                raise RuntimeError(f"Layer raster '{lyr.name()}' tidak memiliki dimensi/band yang valid.")
        return status

    def tool_run_algorithm(alg_id: str, params: Dict[str, Any]) -> Dict[str, Any]:
        _check_stop()
        safe_params = dict(params or {})

        for key_name in ("INPUT", "OVERLAY", "SOURCE", "MASK", "MASK_LAYER", "INPUT_2", "LAYER"):
            if key_name in safe_params and isinstance(safe_params[key_name], str):
                resolved_in = _resolve_layer_obj(safe_params[key_name], artifacts)
                if resolved_in is not None and hasattr(resolved_in, "isValid"):
                    safe_params[key_name] = resolved_in

        alg = validate_processing_algorithm(alg_id, safe_params, artifacts=artifacts, apply_defaults=True)

        # Konfirmasi pengguna untuk algoritma berisiko (kode, jaringan, basis data, script/model,
        # provider pihak ketiga). Tidak memblokir: pengguna yang memutuskan. Fail-closed bila
        # jalur konfirmasi tidak tersedia.
        _prov_id = ""
        try:
            _prov = alg.provider()
            _prov_id = str(_prov.id()) if _prov is not None else ""
        except Exception:
            _prov_id = ""
        risk_reasons = classify_algorithm_risk(alg_id, _prov_id)
        try:
            _ptypes = {str(d.name()).upper(): str(d.type()).lower() for d in (alg.parameterDefinitions() or [])}
        except Exception:
            _ptypes = {}
        for _r in classify_parameter_risk(dict(params or {}), _ptypes, default_safe_roots()):
            if _r not in risk_reasons:
                risk_reasons.append(_r)
        if risk_reasons:
            if confirm_bridge is None:
                raise RuntimeError(
                    f"Algoritma '{alg_id}' berisiko ({'; '.join(risk_reasons)}) dan konfirmasi pengguna tidak tersedia, "
                    "sehingga tidak dijalankan."
                )
            try:
                _disp = str(alg.displayName() or alg_id)
            except Exception:
                _disp = alg_id
            approved = bool(confirm_action(build_algorithm_confirmation_message(alg_id, _disp, risk_reasons, safe_params)))
            _check_stop()
            if not approved:
                raise RuntimeError(
                    f"Penjalanan algoritma '{alg_id}' tidak disetujui pengguna. "
                    "Hentikan tindakan ini dan jangan mengulanginya atas inisiatif sendiri atau mencari jalan memutar. Bila pengguna memintanya lagi secara eksplisit di pesan berikutnya, jalankan ulang agar dialog muncul kembali."
                )

        # Tolak output file yang sudah ada sebelum Processing dijalankan (fail-safe, tanpa overwrite otomatis).
        input_paths = []
        for in_key in ("INPUT", "OVERLAY", "SOURCE", "MASK", "MASK_LAYER", "INPUT_2", "LAYER"):
            in_obj = safe_params.get(in_key)
            if hasattr(in_obj, "source") and callable(in_obj.source):
                input_paths.append(str(in_obj.source() or "").split("|")[0])
            elif isinstance(in_obj, str):
                in_paths = in_obj.split("|")[0]
                if os.path.exists(in_paths):
                    input_paths.append(in_paths)
        for out_def in (alg.parameterDefinitions() or []):
            out_name = str(out_def.name() or "").strip()
            if out_name and out_name in safe_params and _is_param_output_dest(out_def, _get_param_type_name(out_def)):
                validate_output_target_path(safe_params[out_name], input_paths)

        # Validasi dan perbaikan geometri otomatis hanya untuk parameter feature-source vektor.
        _preflight_repair_vector_sources(alg, safe_params)

        # Pastikan parameter sink/destinasi yang wajib di registry memiliki nilai default aman ('memory:') jika belum diset
        try:
            for pdef in (alg.parameterDefinitions() or []):
                pname = str(pdef.name() or "").strip()
                if not pname or (pname in safe_params and safe_params[pname] not in (None, "")):
                    continue
                ptype = _get_param_type_name(pdef)
                if _is_param_output_dest(pdef, ptype) and not _is_param_optional(pdef):
                    if "raster" in ptype:
                        safe_params[pname] = "TEMPORARY_OUTPUT"
                    else:
                        safe_params[pname] = "memory:"
        except Exception as _exc:
            swallow(_exc, 'algorithms')

        metric_sensitive_algs = {
            "native:buffer",
            "native:variablewidthbuffer",
            "native:singlesidedbuffer",
            "native:taperedbuffer",
            "native:densifygeometriesgivenaninterval",
            "native:simplifygeometries",
            "native:pointsalonglines",
            "native:creategrid",
        }
        if alg_id in metric_sensitive_algs:
            inp = _resolve_layer_obj(safe_params.get("INPUT"), artifacts)
            if inp is not None and hasattr(inp, "crs") and inp.crs() and inp.crs().isValid():
                if inp.crs().isGeographic():
                    raise RuntimeError(
                        f"Algoritma '{alg_id}' menolak layer '{inp.name()}' karena memakai CRS geografis ({inp.crs().authid()}). "
                        "Reproyeksi layer ke CRS proyeksi (meter, mis. EPSG:32748) terlebih dahulu."
                    )
            if inp is not None:
                safe_params["INPUT"] = inp

        if alg_id == "gdal:contour":
            inp = _resolve_layer_obj(safe_params.get("INPUT"), artifacts)
            if inp is not None and hasattr(inp, "type") and inp.type() == _LAYER_RASTER:
                rmeta = _get_raster_metadata(inp)
                elev_range = rmeta.get("elevation_range")
                interval_val = float(safe_params.get("INTERVAL", 0))
                if elev_range is not None and elev_range > 0 and interval_val > 0:
                    est_levels = elev_range / interval_val
                    if est_levels > 2500:
                        raise RuntimeError(
                            f"INTERVAL={interval_val} pada rentang elevasi ~{elev_range} akan menghasilkan ~{int(est_levels)} level kontur. "
                            "Gunakan interval yang lebih besar agar proses tetap ringan dan akurat."
                        )
                safe_params["INPUT"] = inp

        _check_stop()
        started_at = time.time()
        try:
            res = processing.run(alg_id, safe_params)
        except Exception as exc:
            elapsed = round(time.time() - started_at, 3)
            history = artifacts.setdefault("_processing_algorithm_history", [])
            history.append({
                "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
                "alg_id": str(alg_id),
                "algorithm_id": str(alg_id),
                "algorithm_name": str(alg.displayName()),
                "provider_id": str(alg.provider().id()) if alg.provider() else "",
                "duration_seconds": elapsed,
                "outputs": [],
                "output_ids": [],
                "success": False,
                "status": "failed",
                "error": str(exc),
            })
            ws_ref = artifacts.get("_agent_workspace_state")
            if isinstance(ws_ref, AgentWorkspaceState):
                ws_ref.record_processing(alg_id, safe_params, output_ids=[], success=False, error=str(exc), elapsed_ms=int(elapsed * 1000))
            _log_step(f"Algoritma '{alg_id}' GAGAL setelah {elapsed} detik: {exc}")
            raise
        elapsed = round(time.time() - started_at, 3)
        output_items = []
        output_ids: List[str] = []
        output_payload: Dict[str, Any] = {}
        project = QgsProject.instance()
        if isinstance(res, dict):
            for out_key, out_obj in res.items():
                # Processing.run() mengembalikan objek output, tetapi tidak selalu
                # mendaftarkannya ke proyek. Daftarkan layer valid secara eksplisit.
                if hasattr(out_obj, "isValid") and callable(out_obj.isValid):
                    if not out_obj.isValid():
                        raise RuntimeError(
                            f"Algoritma '{alg_id}' selesai, tetapi output '{out_key}' berupa layer tidak valid."
                        )
                    layer_id = str(out_obj.id()) if hasattr(out_obj, "id") else ""
                    registered = project.mapLayer(layer_id) if layer_id else None
                    if registered is None:
                        project.addMapLayer(out_obj)
                        registered = project.mapLayer(layer_id) if layer_id else None
                    if registered is None:
                        raise RuntimeError(
                            f"Output '{out_key}' valid, tetapi gagal didaftarkan ke proyek QGIS."
                        )
                    # Simpan referensi layer di artifacts agar dapat dipakai
                    # sebagai input langkah Processing berikutnya.
                    artifacts[str(out_key)] = registered
                    artifacts[f"last_output_{str(out_key).lower()}"] = registered
                    output_ids.append(str(registered.id()))
                    details = [f"layer={registered.name()}", f"id={registered.id()}", "added_to_project=True"]
                    if hasattr(registered, "featureCount"):
                        details.append(f"fitur={registered.featureCount()}")
                    if hasattr(registered, "crs") and registered.crs() and registered.crs().isValid():
                        details.append(f"CRS={registered.crs().authid()}")
                    output_items.append(f"{out_key}: " + ", ".join(details))
                    output_payload[str(out_key)] = {
                        "layer_name": registered.name(),
                        "layer_id": str(registered.id()),
                        "valid": bool(registered.isValid()),
                        "added_to_project": True,
                        "feature_count": int(registered.featureCount()) if hasattr(registered, "featureCount") else None,
                        "selected_count": int(registered.selectedFeatureCount()) if hasattr(registered, "selectedFeatureCount") else None,
                        "crs": registered.crs().authid() if hasattr(registered, "crs") and registered.crs().isValid() else None,
                    }
                elif out_obj not in (None, ""):
                    output_text = str(out_obj)
                    output_items.append(f"{out_key}: {output_text}")
                    output_payload[str(out_key)] = output_text
        history = artifacts.setdefault("_processing_algorithm_history", [])
        history.append({
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "alg_id": str(alg_id),
            "algorithm_id": str(alg_id),
            "algorithm_name": str(alg.displayName()),
            "provider_id": str(alg.provider().id()) if alg.provider() else "",
            "duration_seconds": elapsed,
            "outputs": output_items,
            "output_ids": output_ids,
            "success": True,
            "status": "success",
        })
        ws_ref = artifacts.get("_agent_workspace_state")
        if isinstance(ws_ref, AgentWorkspaceState):
            ws_ref.record_processing(alg_id, safe_params, output_ids=output_ids or output_items, success=True, elapsed_ms=int(elapsed * 1000))
        _log_step(
            f"Algoritma '{alg_id}' selesai dalam {elapsed} detik"
            + (f" -> {'; '.join(output_items)}" if output_items else "")
            + "."
        )
        # Kembalikan hasil yang aman untuk JSON, bukan objek PyQGIS mentah.
        # Referensi layer aslinya tetap disimpan di artifacts.
        return {
            "success": True,
            "algorithm_id": str(alg_id),
            "algorithm_name": str(alg.displayName()),
            "duration_seconds": elapsed,
            "outputs": output_payload,
            "output_layer_ids": output_ids,
            "layers_added_to_project": len(output_ids),
        }

    return {
        "tool_inspect_algorithm": tool_inspect_algorithm,
        "tool_list_processing_providers": tool_list_processing_providers,
        "tool_discover_algorithms": tool_discover_algorithms,
        "_build_no_match_hint": _build_no_match_hint,
        "tool_search_algorithms": tool_search_algorithms,
        "tool_get_algorithm_history": tool_get_algorithm_history,
        "_preflight_repair_vector_sources": _preflight_repair_vector_sources,
        "verify_output_layer": verify_output_layer,
        "check_layer_ready": check_layer_ready,
        "tool_run_algorithm": tool_run_algorithm,
    }
