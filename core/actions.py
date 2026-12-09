# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Rincian aksi AI dan klasifikasi risiko algoritma/parameter Processing.

Klasifikasi bersifat informatif: algoritma berisiko meminta konfirmasi pengguna,
tidak diblokir."""

import os
import re
import tempfile
from typing import Any, Dict, List, Optional

from qgis.core import (
    QgsProject,
)

from .text_utils import _mask_sensitive_text
from .safe_utils import swallow


# Rincian aksi AI (dibuka lewat tombol "Rincian Aksi", tidak ditulis ke chat)
# >>> RINCIAN_AKSI_BEGIN
MAX_ACTION_ENTRIES_PER_SESSION = 200


# Penanda informasi (bukan penilaian aman/tidak aman) untuk aksi yang perlu diperhatikan.
_ALG_RISK_EXACT = {
    "qgis:advancedpythonfieldcalculator": "menerima dan menjalankan kode Python",
    "native:filedownloader": "mengunduh file dari internet",
    "native:downloadvectortiles": "mengunduh data dari internet",
    "native:downloadgpsdata": "mengakses perangkat GPS",
    "native:uploadgpsdata": "mengakses perangkat GPS",
}
_ALG_RISK_KEYWORDS = (
    ("executesql", "menjalankan perintah SQL"),
    ("postgis", "mengakses basis data PostGIS"),
    ("spatialite", "mengakses basis data SpatiaLite"),
    ("download", "mengunduh data"),
    ("upload", "mengirim data"),
)


# Provider Processing bawaan QGIS yang dianggap dikenal. Provider lain (plugin pihak
# ketiga) dan script/model/proyek buatan pengguna memerlukan konfirmasi per eksekusi.
_KNOWN_PROVIDER_IDS = {"native", "qgis", "gdal", "grass", "grass7", "pdal", "3d"}
_USER_CODE_PROVIDER_IDS = {"script", "model", "project"}
_ALG_RISK_EXTRA_KEYWORDS = (
    ("python", "menerima dan menjalankan kode Python"),
    ("sql", "menjalankan perintah SQL"),
    ("fetch", "mengunduh data dari internet"),
)


def classify_algorithm_risk(alg_id: str, provider_id: str = "") -> List[str]:
    """Daftar alasan mengapa algoritma Processing perlu konfirmasi pengguna (kosong = tidak berisiko).

    Tidak memblokir apa pun: hasilnya dipakai untuk meminta persetujuan sebelum eksekusi
    dan untuk catatan di Rincian Aksi.
    """
    low = str(alg_id or "").strip().lower()
    prov = str(provider_id or "").strip().lower() or low.split(":", 1)[0]
    reasons: List[str] = []

    def _add(text: str) -> None:
        if text and text not in reasons:
            reasons.append(text)

    if low in _ALG_RISK_EXACT:
        _add(_ALG_RISK_EXACT[low])
    if prov in _USER_CODE_PROVIDER_IDS:
        _add("menjalankan script/model/proyek buatan pengguna")
    elif prov and prov not in _KNOWN_PROVIDER_IDS:
        _add(f"algoritma dari provider pihak ketiga '{prov}' (dapat melakukan tindakan apa pun)")
    for key, text in _ALG_RISK_KEYWORDS + _ALG_RISK_EXTRA_KEYWORDS:
        if key in low:
            _add(text)
    return reasons


# Nama parameter teks bebas yang diteruskan ke perintah/kode/kueri (mis. GDAL 'EXTRA', pipeline PDAL).
# Hanya dianggap berisiko bila AI mengisinya dengan nilai tidak kosong.
_PARAM_FREE_TEXT_NAMES = {
    "EXTRA", "CODE", "PYTHON_CODE", "FORMULA", "SQL", "PIPELINE", "COMMAND", "CMD",
    "SCRIPT", "ARGS", "ARGUMENTS",
}
_URL_PREFIXES = ("http://", "https://", "ftp://", "ftps://", "s3://", "gs://")


def _path_within(path: str, roots: List[str]) -> bool:
    """True bila path berada di dalam salah satu root (perbandingan setelah realpath/normcase)."""
    try:
        target = os.path.normcase(os.path.realpath(path))
    except Exception:
        return False
    for root in roots:
        if not root:
            continue
        try:
            base = os.path.normcase(os.path.realpath(root))
            if os.path.commonpath([target, base]) == base:
                return True
        except Exception as _exc:
            swallow(_exc, 'actions')
            continue
    return False


def classify_parameter_risk(
    params: Dict[str, Any],
    param_types: Optional[Dict[str, str]] = None,
    safe_roots: Optional[List[str]] = None,
) -> List[str]:
    """Alasan konfirmasi berdasarkan ISI parameter yang diisi AI (bukan hanya nama algoritma).

    - teks bebas bernama EXTRA/CODE/FORMULA/SQL/PIPELINE/dst. yang tidak kosong;
    - nilai berupa URL jaringan;
    - jalur file masukan (parameter bertipe file) di luar folder proyek/home/temp;
    - jalur file keluaran di luar folder proyek/home/temp.
    param_types: {NAMA_PARAMETER: tipe} dari definisi algoritma (huruf kecil); boleh kosong.
    Tidak memblokir apa pun; hasilnya hanya memicu dialog konfirmasi.
    """
    types = {str(k).upper(): str(v).lower() for k, v in (param_types or {}).items()}
    roots = [r for r in (safe_roots or []) if r]
    reasons: List[str] = []

    def _add(text: str) -> None:
        if text not in reasons:
            reasons.append(text)

    for key, value in (params or {}).items():
        if not isinstance(value, str):
            continue
        text = value.strip()
        if not text:
            continue
        name = str(key).upper()
        ptype = types.get(name, "")
        low = text.lower()
        if name in _PARAM_FREE_TEXT_NAMES and ptype in ("", "string"):
            _add(f"parameter teks bebas '{key}' diisi AI (diteruskan sebagai kode, perintah, atau kueri)")
        if low.startswith(_URL_PREFIXES):
            _add("mengakses alamat jaringan (URL)")
            continue
        is_dest = ptype.endswith("destination") or ptype == "sink"
        if low in ("temporary_output", "skip_output") or low.startswith(("memory:", "ogr:", "postgres:", "postgis:")):
            continue
        looks_like_path = os.path.isabs(text) and ("/" in text or "\\" in text)
        if (ptype == "file" or is_dest) and looks_like_path and roots and not _path_within(text, roots):
            if is_dest:
                _add("menulis file di luar folder proyek, home, atau temp")
            else:
                _add("membaca file di luar folder proyek, home, atau temp")
    return reasons


def default_safe_roots() -> List[str]:
    """Folder yang dianggap aman untuk baca/tulis: folder proyek aktif, home pengguna, dan temp."""
    roots: List[str] = []
    try:
        roots.append(str(QgsProject.instance().homePath() or ""))
    except Exception as _exc:
        swallow(_exc, 'actions')
    try:
        roots.append(os.path.expanduser("~"))
    except Exception as _exc:
        swallow(_exc, 'actions')
    try:
        roots.append(tempfile.gettempdir())
    except Exception as _exc:
        swallow(_exc, 'actions')
    return [r for r in roots if r]


def build_algorithm_confirmation_message(alg_id: str, display_name: str, reasons: List[str], params: Dict[str, Any]) -> str:
    """Teks dialog konfirmasi: algoritma, alasan, dan parameter (kode ditampilkan agar bisa diperiksa)."""
    lines: List[str] = []
    budget = 2200
    for key, value in (params or {}).items():
        if hasattr(value, "name") and callable(getattr(value, "name", None)):
            try:
                text = f"layer '{value.name()}'"
            except Exception:
                text = "(objek layer)"
        else:
            text = str(value).replace("\r", " ").strip()
        text = text if len(text) <= 700 else text[:699] + "…"
        entry = f"  {key} = {text}"
        if budget - len(entry) < 0:
            lines.append("  … (parameter lain tidak ditampilkan)")
            break
        budget -= len(entry)
        lines.append(entry)
    title = f"{alg_id} — {display_name}" if display_name and display_name != alg_id else str(alg_id)
    return (
        "AI meminta menjalankan algoritma yang berisiko:\n\n"
        f"{title}\n"
        "Alasan: " + "; ".join(reasons) + "\n\n"
        "Parameter:\n" + ("\n".join(lines) if lines else "  (tidak ada)") + "\n\n"
        "Algoritma ini berjalan dengan hak akses akun Anda dan hasilnya tidak selalu dapat dibatalkan. Jalankan?"
    )


_TOOL_RISK = {
    "tool_export_layout": "menulis file ke disk",
    "tool_save_vector_layer": "menulis file ke disk",
    "tool_save_project": "menulis file ke disk",
    "tool_remove_layer": "menghapus layer dari proyek",
    "tool_new_project": "menutup proyek aktif",
    "tool_open_project": "menutup proyek aktif dan membuka berkas proyek",
}


def action_risk_note(name: str, arguments: Any) -> str:
    """Catatan singkat bila aksi menyentuh kode, jaringan, basis data, atau file. Kosong bila tidak ada."""
    args = arguments if isinstance(arguments, dict) else {}
    if name == "tool_run_algorithm":
        _p = args.get("params")
        reasons = classify_algorithm_risk(str(args.get("alg_id") or ""))
        for _r in classify_parameter_risk(_p if isinstance(_p, dict) else {}, None, default_safe_roots()):
            if _r not in reasons:
                reasons.append(_r)
        return "; ".join(reasons)
    if name == "tool_manage_project":
        act = str(args.get("action") or "").strip().lower()
        if act in ("new", "baru", "create"):
            return "menutup proyek aktif"
        if act in ("open", "buka"):
            return "menutup proyek aktif dan membuka berkas proyek"
        return ""
    if name == "tool_edit_mode":
        act = str(args.get("action") or "").strip().lower()
        if act == "save":
            return "menyimpan perubahan edit ke sumber data layer"
        if act == "rollback":
            return "membuang perubahan edit yang belum disimpan"
        return ""
    return _TOOL_RISK.get(str(name), "")


def _short_text(value: Any, limit: int = 60) -> str:
    text = str(value).replace("\n", " ").strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def summarize_tool_action(name: str, arguments: Any) -> str:
    """Satu baris ringkas: nama tool dan argumen paling penting."""
    args = arguments if isinstance(arguments, dict) else {}
    detail = ""
    if name == "tool_run_algorithm":
        detail = str(args.get("alg_id") or "")
    elif name in ("tool_export_layout", "tool_save_vector_layer", "tool_save_project"):
        detail = str(args.get("output_path") or args.get("layout_name") or "")
    elif name == "tool_remove_layer":
        detail = str(args.get("layer_name") or "")
    else:
        parts = []
        for key, value in args.items():
            if isinstance(value, (str, int, float, bool)) and not isinstance(value, dict):
                parts.append(f"{key}={_short_text(value, 30)}")
            if len(parts) >= 2:
                break
        detail = ", ".join(parts)
    label = str(name or "?")
    return f"{label} · {_short_text(detail)}" if detail else label


def action_notes(observations: List[Dict[str, Any]]) -> List[str]:
    notes: List[str] = []
    for obs in observations:
        note = action_risk_note(str(obs.get("name") or ""), obs.get("arguments"))
        if note:
            notes.append(f"⚠ {obs.get('index')}: {note}")
    return notes


def build_action_summary(
    step: int, observations: List[Dict[str, Any]], visible_log: List[str],
    secret: Any = "",  # nosec B107
) -> str:
    """Ringkasan untuk panel chat, dibangun dari data eksekusi nyata (bukan teks tulisan AI)."""
    lines = [f"Langkah {step}"]
    for obs, log in zip(observations, visible_log):
        match = re.search(r"Status:\s*([A-Z]+)", str(log))
        status = match.group(1) if match else ("BERHASIL" if obs.get("success") else "GAGAL")
        label = summarize_tool_action(str(obs.get("name") or "?"), obs.get("arguments"))
        lines.append(f"{obs.get('index')}. {label} — {status}")
    lines.extend(action_notes(observations))
    return _mask_sensitive_text("\n".join(lines), secret)


def format_action_entries(entries: List[Dict[str, Any]]) -> str:
    if not entries:
        return "Belum ada aksi tool yang dijalankan AI pada sesi ini."
    blocks = []
    for entry in entries:
        overview = "\n".join(str(entry.get("summary", "")).split("\n")[1:])
        blocks.append(
            f"=== Langkah {entry.get('step')} · {entry.get('time')} ===\n"
            f"{overview}\n\n--- Argumen dan hasil ---\n{entry.get('detail', '')}"
        )
    return "\n\n".join(blocks)
# <<< RINCIAN_AKSI_END
