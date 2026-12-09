# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Inspeksi dan validasi algoritma Processing (parameter, tipe, enum, jalur keluaran)."""

import os
from typing import Any, Dict, List, Optional

from qgis.core import (
    QgsApplication,
    QgsCoordinateReferenceSystem,
    QgsExpression,
)

from .compat import _PARAM_FLAG_OPTIONAL
from .project_context import _resolve_layer_obj
from .text_utils import _sanitize_for_json
from .safe_utils import swallow


def _get_param_type_name(param_def: Any) -> str:
    """Mengambil nama tipe parameter Processing secara aman lintas versi PyQGIS."""
    try:
        if hasattr(param_def, "type") and callable(param_def.type):
            return str(param_def.type() or "").lower()
    except Exception as _exc:
        swallow(_exc, 'processing_utils')
    try:
        if hasattr(param_def, "typeName") and callable(param_def.typeName):
            return str(param_def.typeName() or "").lower()
    except Exception as _exc:
        swallow(_exc, 'processing_utils')
    return str(type(param_def).__name__).lower()


def _is_param_optional(param_def: Any) -> bool:
    """Memeriksa apakah parameter Processing bersifat opsional seperti pada form QGIS manual."""
    try:
        if _PARAM_FLAG_OPTIONAL is None:
            return True
        return bool(param_def.flags() & _PARAM_FLAG_OPTIONAL)
    except Exception:
        return True


def _is_param_output_dest(param_def: Any, ptype: str) -> bool:
    """Mendeteksi parameter keluaran (sink / rasterDestination / fileDestination / folderDestination)."""
    if hasattr(param_def, "isDestination") and callable(param_def.isDestination):
        try:
            if bool(param_def.isDestination()):
                return True
        except Exception as _exc:
            swallow(_exc, 'processing_utils')
    return any(tok in ptype for tok in ("sink", "destination", "output"))


def _resolve_field_names_from_params(param_def: Any, params: Dict[str, Any], artifacts: Optional[Dict[str, Any]] = None) -> List[str]:
    """Mengambil daftar nama field dari layer sumber parameter (parentLayerParameterName atau INPUT)."""
    parent_key = ""
    try:
        if hasattr(param_def, "parentLayerParameterName") and callable(param_def.parentLayerParameterName):
            parent_key = str(param_def.parentLayerParameterName() or "").strip()
    except Exception:
        parent_key = ""

    candidate_keys = [parent_key, "INPUT", "SOURCE", "LAYER"] if parent_key else ["INPUT", "SOURCE", "LAYER"]
    for ck in candidate_keys:
        if not ck or ck not in params:
            continue
        lyr = _resolve_layer_obj(params.get(ck), artifacts)
        if lyr is not None and hasattr(lyr, "fields") and callable(lyr.fields):
            try:
                return [f.name() for f in lyr.fields()]
            except Exception as _exc:
                swallow(_exc, 'processing_utils')
    return []


def inspect_processing_algorithm(alg_id: str) -> Dict[str, Any]:
    """Membaca definisi seluruh parameter algoritma Processing dari registry QGIS seperti dialog manual."""
    if not alg_id or not isinstance(alg_id, str) or ":" not in alg_id:
        raise RuntimeError(
            f"ID algoritma Processing tidak valid: '{alg_id}'. Gunakan format provider:algoritma (mis. 'native:buffer', 'gdal:contour')."
        )

    reg = QgsApplication.processingRegistry()
    alg = reg.algorithmById(alg_id) if reg is not None else None
    if alg is None:
        suggestions: List[str] = []
        if reg is not None:
            keyword = alg_id.split(":", 1)[-1].lower()
            try:
                for a in reg.algorithms():
                    aid = a.id()
                    if keyword and keyword in aid.lower():
                        suggestions.append(aid)
                    if len(suggestions) >= 5:
                        break
            except Exception as _exc:
                swallow(_exc, 'processing_utils')
        hint = f" Saran algoritma serupa: {', '.join(suggestions)}." if suggestions else ""
        raise RuntimeError(
            f"Algoritma Processing '{alg_id}' tidak ditemukan di QGIS Processing Registry.{hint}"
        )

    param_entries: List[Dict[str, Any]] = []
    try:
        pdefs = alg.parameterDefinitions() or []
    except Exception:
        pdefs = []

    for pdef in pdefs:
        pname = str(pdef.name() or "")
        if not pname:
            continue
        pdesc = ""
        try:
            pdesc = str(pdef.description() or "")
        except Exception:
            pdesc = pname
        ptype = _get_param_type_name(pdef)
        is_opt = _is_param_optional(pdef)
        is_out = _is_param_output_dest(pdef, ptype)

        default_val: Any = None
        try:
            dv = pdef.defaultValue()
            if dv is not None:
                default_val = _sanitize_for_json(dv)
        except Exception:
            default_val = None

        options: Optional[List[str]] = None
        if hasattr(pdef, "options") and callable(pdef.options):
            try:
                opts = pdef.options()
                if opts:
                    options = [str(o) for o in opts]
            except Exception:
                options = None

        parent_param = ""
        if hasattr(pdef, "parentLayerParameterName") and callable(pdef.parentLayerParameterName):
            try:
                parent_param = str(pdef.parentLayerParameterName() or "")
            except Exception:
                parent_param = ""

        entry: Dict[str, Any] = {
            "name": pname,
            "description": pdesc,
            "type": ptype,
            "required": (not is_opt) and (not is_out),
            "is_output": is_out,
            "default": default_val,
        }
        if options is not None:
            entry["enum_options"] = {str(i): opt for i, opt in enumerate(options)}
        if parent_param:
            entry["parent_layer_param"] = parent_param
        param_entries.append(entry)

    display_name = alg_id
    try:
        display_name = str(alg.displayName() or alg_id)
    except Exception as _exc:
        swallow(_exc, 'processing_utils')

    return {
        "id": alg_id,
        "display_name": display_name,
        "parameter_count": len(param_entries),
        "parameters": param_entries,
    }


def validate_output_target_path(path_value: Any, input_paths: Optional[List[str]] = None) -> None:
    """Menolak target file yang sudah ada dan target yang sama dengan sumber input."""
    raw = str(path_value or "").strip()
    if not raw or raw.upper() == "TEMPORARY_OUTPUT" or raw.lower().startswith("memory:"):
        return
    # Abaikan URI provider non-file dan output yang dikelola provider.
    if raw.lower().startswith(("postgres:", "postgis:", "wms:", "wfs:", "http://", "https://")):
        return
    clean = os.path.abspath(os.path.expanduser(raw.replace("\\", os.sep)))
    norm = os.path.normcase(os.path.realpath(clean))
    for src in (input_paths or []):
        src_raw = str(src or "").split("|")[0].strip()
        if not src_raw:
            continue
        src_norm = os.path.normcase(os.path.realpath(os.path.abspath(os.path.expanduser(src_raw))))
        if norm == src_norm:
            raise RuntimeError(f"Output '{raw}' sama dengan file sumber. Gunakan nama file output yang berbeda.")
    if os.path.exists(clean):
        raise RuntimeError(f"File output '{raw}' sudah ada. Untuk keamanan, GeoAsisten tidak menimpanya. Gunakan nama file baru.")


def validate_processing_algorithm(
    alg_id: str,
    params: Optional[Dict[str, Any]] = None,
    artifacts: Optional[Dict[str, Any]] = None,
    apply_defaults: bool = True,
) -> Any:
    """Memvalidasi algoritma QGIS/GDAL dan seluruh parameternya secara dinamis berdasarkan parameterDefinitions()."""
    if not alg_id or not isinstance(alg_id, str) or ":" not in alg_id:
        raise RuntimeError(
            f"ID algoritma Processing tidak valid: '{alg_id}'. Gunakan format provider:algoritma (mis. 'native:buffer', 'gdal:contour')."
        )

    reg = QgsApplication.processingRegistry()
    alg = reg.algorithmById(alg_id) if reg is not None else None
    if alg is None:
        suggestions: List[str] = []
        if reg is not None:
            keyword = alg_id.split(":", 1)[-1].lower()
            try:
                for a in reg.algorithms():
                    aid = a.id()
                    if keyword and keyword in aid.lower():
                        suggestions.append(aid)
                    if len(suggestions) >= 5:
                        break
            except Exception as _exc:
                swallow(_exc, 'processing_utils')
        hint = f" Saran algoritma serupa: {', '.join(suggestions)}." if suggestions else ""
        raise RuntimeError(
            f"Algoritma Processing '{alg_id}' tidak ditemukan di QGIS Processing Registry.{hint}"
        )

    if not isinstance(params, dict):
        raise RuntimeError(
            f"Parameter untuk algoritma '{alg_id}' harus dikirim sebagai objek/dictionary; "
            f"diterima: {type(params).__name__}."
        )

    try:
        pdefs = alg.parameterDefinitions() or []
    except Exception as exc:
        raise RuntimeError(
            f"Metadata definisi parameter algoritma '{alg_id}' tidak dapat dibaca; "
            f"validasi dihentikan demi keamanan: {exc}"
        )

    pdef_by_name: Dict[str, Any] = {}
    for pdef in pdefs:
        pname = str(pdef.name() or "").strip()
        if pname:
            pdef_by_name[pname] = pdef

    unknown_params = sorted(str(k) for k in params.keys() if str(k) not in pdef_by_name)
    if unknown_params:
        raise RuntimeError(
            f"Parameter tidak dikenal untuk algoritma '{alg_id}': {', '.join(unknown_params)}. "
            f"Parameter yang tersedia: {', '.join(sorted(pdef_by_name.keys()))}."
        )

    for pname, pdef in pdef_by_name.items():
        ptype = _get_param_type_name(pdef)
        is_opt = _is_param_optional(pdef)
        is_out = _is_param_output_dest(pdef, ptype)

        if pname not in params or params[pname] is None:
            if apply_defaults and not is_out:
                try:
                    dv = pdef.defaultValue()
                    if dv is not None and dv != "":
                        params[pname] = dv
                except Exception as _exc:
                    swallow(_exc, 'processing_utils')

        if (pname not in params or params[pname] is None or params[pname] == "") and (not is_opt) and (not is_out):
            pdesc = pname
            try:
                pdesc = str(pdef.description() or pname)
            except Exception:
                pdesc = pname
            raise RuntimeError(
                f"Parameter wajib '{pname}' ({pdesc}, tipe={ptype}) pada algoritma '{alg_id}' belum diisi."
            )

    for pname, pval in list(params.items()):
        if pval is None:
            continue
        pdef = pdef_by_name.get(pname)
        if pdef is None:
            continue

        ptype = _get_param_type_name(pdef)
        is_out = _is_param_output_dest(pdef, ptype)

        if is_out and isinstance(pval, str) and pval.strip():
            clean_p = pval.strip().replace("\\", "/")
            if clean_p.lower() not in ("memory:", "TEMPORARY_OUTPUT".lower()) and not clean_p.lower().startswith("memory:"):
                if os.path.isdir(clean_p):
                    raise RuntimeError(
                        f"Parameter keluaran '{pname}' pada '{alg_id}' mengarah ke folder '{pval}', bukan path file atau 'memory:'."
                    )
                parent_dir = os.path.dirname(clean_p)
                if parent_dir and not os.path.isdir(parent_dir):
                    try:
                        os.makedirs(parent_dir, exist_ok=True)
                    except Exception as mk_err:
                        raise RuntimeError(
                            f"Direktori tujuan untuk parameter '{pname}' ('{parent_dir}') tidak dapat dibuat: {mk_err}"
                        )
            continue

        if hasattr(pdef, "options") and callable(pdef.options):
            try:
                opts = pdef.options()
            except Exception:
                opts = None
            if opts:
                opt_strs = [str(o) for o in opts]
                if isinstance(pval, str) and not pval.isdigit():
                    low_val = pval.strip().lower()
                    matched_idx = None
                    for idx_o, o_txt in enumerate(opt_strs):
                        if o_txt.strip().lower() == low_val or low_val in o_txt.strip().lower():
                            matched_idx = idx_o
                            break
                    if matched_idx is not None:
                        params[pname] = matched_idx
                        pval = matched_idx
                    else:
                        raise RuntimeError(
                            f"Nilai '{pval}' pada parameter enum '{pname}' ('{alg_id}') tidak cocok. "
                            f"Pilihan valid: { {i: t for i, t in enumerate(opt_strs)} }."
                        )
                elif isinstance(pval, int) and not isinstance(pval, bool):
                    if pval < 0 or pval >= len(opt_strs):
                        raise RuntimeError(
                            f"Indeks enum {pval} pada parameter '{pname}' ('{alg_id}') di luar rentang 0..{len(opt_strs) - 1}. "
                            f"Pilihan valid: { {i: t for i, t in enumerate(opt_strs)} }."
                        )

        if "boolean" in ptype or "bool" in ptype:
            if isinstance(pval, str):
                low_b = pval.strip().lower()
                if low_b in ("true", "1", "yes", "ya"):
                    params[pname] = True
                elif low_b in ("false", "0", "no", "tidak"):
                    params[pname] = False
                else:
                    raise RuntimeError(
                        f"Parameter boolean '{pname}' pada '{alg_id}' harus bernilai True/False, diterima: {pval!r}."
                    )
            elif not isinstance(pval, bool):
                raise RuntimeError(
                    f"Parameter boolean '{pname}' pada '{alg_id}' harus bernilai True/False, diterima: {pval!r}."
                )

        elif ptype in ("number", "double", "integer", "int"):
            if isinstance(pval, bool) or not isinstance(pval, (int, float)):
                raise RuntimeError(
                    f"Parameter numerik '{pname}' pada '{alg_id}' harus berupa angka, diterima: {pval!r}."
                )
            if "int" in ptype and "double" not in ptype and isinstance(pval, float) and not pval.is_integer():
                raise RuntimeError(
                    f"Parameter integer '{pname}' pada '{alg_id}' harus berupa bilangan bulat, diterima: {pval!r}."
                )
            if pname in ("INTERVAL", "SEGMENTS") and float(pval) <= 0:
                raise RuntimeError(
                    f"Parameter '{pname}' pada '{alg_id}' harus lebih besar dari 0, diterima: {pval!r}."
                )

        elif "expression" in ptype:
            if isinstance(pval, str) and pval.strip():
                test_expr = QgsExpression(pval)
                if test_expr.hasParserError():
                    raise RuntimeError(
                        f"Ekspresi QGIS pada parameter '{pname}' ('{alg_id}') memiliki kesalahan sintaks: "
                        f"{test_expr.parserErrorString()} (ekspresi: {pval!r})."
                    )

        elif "field" in ptype:
            available_fields = _resolve_field_names_from_params(pdef, params, artifacts)
            if available_fields:
                if isinstance(pval, str) and pval.strip():
                    if pval not in available_fields:
                        raise RuntimeError(
                            f"Kolom '{pval}' pada parameter '{pname}' ('{alg_id}') tidak ditemukan pada layer. "
                            f"Kolom tersedia: {available_fields}."
                        )
                elif isinstance(pval, list):
                    missing = [fn for fn in pval if fn not in available_fields]
                    if missing:
                        raise RuntimeError(
                            f"Kolom {missing} pada parameter '{pname}' ('{alg_id}') tidak ditemukan pada layer. "
                            f"Kolom tersedia: {available_fields}."
                        )

        elif "crs" in ptype or pname in ("TARGET_CRS", "CRS"):
            if isinstance(pval, str) and pval.strip():
                test_crs = QgsCoordinateReferenceSystem(pval.strip())
                if not test_crs.isValid():
                    raise RuntimeError(
                        f"Parameter CRS '{pname}'='{pval}' pada '{alg_id}' bukan CRS yang valid."
                    )

    if alg_id == "native:buffer" and "DISTANCE" in params:
        dist = params["DISTANCE"]
        if isinstance(dist, bool) or not isinstance(dist, (int, float)):
            raise RuntimeError(
                f"Parameter DISTANCE pada 'native:buffer' harus berupa angka, diterima: {dist!r}."
            )

    if alg_id == "gdal:contour" and "INTERVAL" in params:
        interval = params["INTERVAL"]
        if isinstance(interval, bool) or not isinstance(interval, (int, float)) or float(interval) <= 0:
            raise RuntimeError(
                f"Parameter INTERVAL pada 'gdal:contour' harus berupa angka positif (> 0), diterima: {interval!r}."
            )

    if alg_id in ("native:extractbylocation", "native:joinattributesbylocation") and "PREDICATE" in params:
        pred = params["PREDICATE"]
        if not isinstance(pred, list) or not pred or not all(isinstance(x, int) and not isinstance(x, bool) for x in pred):
            raise RuntimeError(
                f"Parameter PREDICATE pada '{alg_id}' harus berupa list kode integer (mis. [0] untuk intersects), diterima: {pred!r}."
            )

    if alg_id == "native:fieldcalculator" and "FIELD_TYPE" in params:
        ftype = params["FIELD_TYPE"]
        if isinstance(ftype, bool) or not isinstance(ftype, int) or ftype not in (0, 1, 2, 3):
            raise RuntimeError(
                f"Parameter FIELD_TYPE pada 'native:fieldcalculator' harus berupa integer 0..3 (0=Float, 1=Integer, 2=String, 3=Date), diterima: {ftype!r}."
            )

    for crs_key in ("TARGET_CRS", "CRS"):
        if crs_key in params and params[crs_key] is not None:
            val = params[crs_key]
            if isinstance(val, str):
                test_crs = QgsCoordinateReferenceSystem(val)
                if not test_crs.isValid():
                    raise RuntimeError(
                        f"Parameter {crs_key}='{val}' bukan CRS yang valid."
                    )

    return alg
