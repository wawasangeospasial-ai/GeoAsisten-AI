# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Penguraian respons model: pembuangan blok reasoning, ekstraksi dan normalisasi objek JSON."""

import json
import re
from typing import Any, Dict, List, Optional
from .safe_utils import swallow


_THINK_BLOCK_RE = re.compile(
    r"<(think|thinking|thought|reasoning|reflection)\b[^>]*>.*?</\1\s*>",
    re.IGNORECASE | re.DOTALL,
)

_THINK_UNCLOSED_RE = re.compile(
    r"<(think|thinking|thought|reasoning|reflection)\b[^>]*>.*\Z",
    re.IGNORECASE | re.DOTALL,
)


# Nama kunci kanonik -> sinonim yang kadang dipakai model lain.
_RESPONSE_KEY_ALIASES = {
    "penjelasan": ("penjelasan", "explanation", "message", "pesan", "jawaban", "answer", "reply", "text"),
    "lanjutkan_langkah": ("lanjutkan_langkah", "lanjutkan", "continue", "continue_steps", "lanjut", "next"),
}
_RESPONSE_WRAPPER_KEYS = ("response", "result", "output", "data", "json", "answer")


def _has_canonical_key(obj: Dict[str, Any]) -> bool:
    lowered = {str(k).strip().lower() for k in obj.keys()}
    return any(a in lowered for a in ("penjelasan", "lanjutkan_langkah", "tool_calls"))


def _has_known_key(obj: Dict[str, Any]) -> bool:
    lowered = {str(k).strip().lower() for k in obj.keys()}
    return any(a in lowered for aliases in _RESPONSE_KEY_ALIASES.values() for a in aliases)


def _unwrap_response(obj: Dict[str, Any]) -> Dict[str, Any]:
    """Membuka pembungkus seperti {"response": {"penjelasan": ..., "tool_calls": [...]}}."""
    if not _has_canonical_key(obj):
        for key in _RESPONSE_WRAPPER_KEYS:
            inner = obj.get(key)
            if isinstance(inner, dict) and _has_canonical_key(inner):
                return inner
    return obj


def _normalize_response_dict(obj: Dict[str, Any]) -> Dict[str, Any]:
    """Menyeragamkan kunci dan tipe: sinonim nama kunci dan 'true'/'false' berupa string."""
    obj = _unwrap_response(obj)
    lowered = {str(k).strip().lower(): v for k, v in obj.items()}
    picked: Dict[str, Any] = {}
    for canon, aliases in _RESPONSE_KEY_ALIASES.items():
        for alias in aliases:
            if alias in lowered and lowered[alias] is not None:
                picked[canon] = lowered[alias]
                break

    penjelasan = picked.get("penjelasan", "")
    if isinstance(penjelasan, (list, tuple)):
        penjelasan = "\n".join(str(x) for x in penjelasan)
    elif isinstance(penjelasan, dict):
        penjelasan = json.dumps(penjelasan, ensure_ascii=False)

    lanjut = picked.get("lanjutkan_langkah", False)
    if isinstance(lanjut, str):
        lanjut = lanjut.strip().lower() in ("true", "ya", "yes", "1")

    # Protokol Tool-Only tahap 1A: pertahankan pemanggilan tool terstruktur.
    # Validasi ketat nama tool dan argumen dilakukan dispatcher saat eksekusi,
    # bukan saat parsing respons model.
    raw_tool_calls = lowered.get("tool_calls", [])
    if raw_tool_calls is None:
        raw_tool_calls = []
    if isinstance(raw_tool_calls, dict):
        raw_tool_calls = [raw_tool_calls]
    if not isinstance(raw_tool_calls, list):
        raise ValueError("Field 'tool_calls' harus berupa daftar objek.")

    tool_calls: List[Dict[str, Any]] = []
    for index, call in enumerate(raw_tool_calls):
        if not isinstance(call, dict):
            raise ValueError(f"tool_calls[{index}] harus berupa objek.")
        name = str(call.get("name") or call.get("tool") or "").strip()
        arguments = call.get("arguments", call.get("args", {}))
        if not name:
            raise ValueError(f"tool_calls[{index}] tidak memiliki nama tool.")
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, dict):
            raise ValueError(f"Argumen tool '{name}' harus berupa objek/dictionary.")
        tool_calls.append({"name": name, "arguments": arguments})

    return {
        "penjelasan": str(penjelasan or "").strip(),
        "lanjutkan_langkah": bool(lanjut),
        "tool_calls": tool_calls,
    }


def _strip_reasoning_text(raw_text: str) -> str:
    """Membuang blok proses berpikir (<think>...</think> dll.) milik model penalaran."""
    txt = _THINK_BLOCK_RE.sub("", str(raw_text or ""))
    txt = _THINK_UNCLOSED_RE.sub("", txt)
    return txt.strip()


def _strip_outer_fence(text: str) -> str:
    cleaned = str(text or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE).strip()
    cleaned = re.sub(r"\s*```$", "", cleaned).strip()
    return cleaned


def extract_json_object(raw_text: str) -> Dict[str, Any]:
    """Mengekstrak objek JSON secara tangguh dari respons teks LLM.

    Tahan terhadap: blok markdown, teks pembuka/penutup, tag proses berpikir (<think>),
    karakter baris-baru literal di dalam string JSON, sinonim nama kunci,
    boolean berupa string, serta pembungkus {"response": {...}}.
    """
    if not raw_text or not str(raw_text).strip():
        raise ValueError("Respons dari AI kosong.")

    original = str(raw_text)
    stripped = _strip_reasoning_text(original)
    if not stripped:
        raise ValueError(
            "Respons AI hanya berisi proses berpikir tanpa jawaban (kemungkinan terpotong karena batas token)."
        )

    cleaned = _strip_outer_fence(stripped)
    decoder = json.JSONDecoder(strict=False)

    try:
        parsed = decoder.decode(cleaned)
        if isinstance(parsed, dict) and (
            _has_known_key(parsed) or _has_canonical_key(parsed) or any(isinstance(parsed.get(k), dict) for k in _RESPONSE_WRAPPER_KEYS)
        ):
            return _normalize_response_dict(parsed)
    except Exception as _exc:
        swallow(_exc, 'response_parser')

    # Telusuri semua kandidat objek JSON; utamakan yang memuat kunci respons yang dikenal.
    first_dict: Optional[Dict[str, Any]] = None
    pos = cleaned.find("{")
    tries = 0
    while pos != -1 and tries < 40:
        tries += 1
        try:
            obj, end = decoder.raw_decode(cleaned[pos:])
        except Exception:
            pos = cleaned.find("{", pos + 1)
            continue
        if isinstance(obj, dict):
            if _has_known_key(obj) or _has_canonical_key(obj) or any(isinstance(obj.get(k), dict) for k in _RESPONSE_WRAPPER_KEYS):
                normalized = _normalize_response_dict(obj)
                if normalized["penjelasan"] or normalized.get("tool_calls") or _has_canonical_key(_unwrap_response(obj)):
                    return normalized
            if first_dict is None:
                first_dict = obj
            pos = cleaned.find("{", pos + max(end, 1))
        else:
            pos = cleaned.find("{", pos + 1)

    penjelasan = ""
    lanjutkan = False

    m_penj = re.search(
        r'"penjelasan"\s*:\s*"((?:\\.|[^"\\])*)"', cleaned, flags=re.DOTALL
    )
    if m_penj:
        try:
            penjelasan = json.loads(f'"{m_penj.group(1)}"', strict=False)
        except Exception:
            penjelasan = m_penj.group(1)

    m_lanjut = re.search(
        r'"lanjutkan_langkah"\s*:\s*"?(true|false)"?', cleaned, flags=re.IGNORECASE
    )
    if m_lanjut:
        lanjutkan = m_lanjut.group(1).lower() == "true"

    if not penjelasan:
        if first_dict is not None and _has_known_key(first_dict):
            return _normalize_response_dict(first_dict)
        return {
            "penjelasan": stripped.strip(),
            "lanjutkan_langkah": False,
            "tool_calls": [],
        }

    return {
        "penjelasan": penjelasan or "Menjalankan langkah pemrosesan di QGIS.",
        "lanjutkan_langkah": lanjutkan,
        "tool_calls": [],
    }


def response_json_is_complete(raw_text: str) -> bool:
    """True bila respons memuat setidaknya satu objek JSON yang lengkap (tidak terpotong)."""
    stripped = _strip_reasoning_text(raw_text)
    if not stripped:
        return False
    cleaned = _strip_outer_fence(stripped)
    decoder = json.JSONDecoder(strict=False)
    try:
        if isinstance(decoder.decode(cleaned), dict):
            return True
    except Exception as _exc:
        swallow(_exc, 'response_parser')
    pos = cleaned.find("{")
    tries = 0
    while pos != -1 and tries < 40:
        tries += 1
        try:
            obj, _ = decoder.raw_decode(cleaned[pos:])
            if isinstance(obj, dict):
                return True
        except Exception as _exc:
            swallow(_exc, 'response_parser')
        pos = cleaned.find("{", pos + 1)
    return False
