# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Uji koneksi provider AI dan pengambilan daftar model."""

import json
from typing import Any, Dict, List, Tuple
import urllib.error
import urllib.parse
import urllib.request

from ..core.providers import get_provider_preset, sanitize_provider_base_url
from ..core.text_utils import _mask_sensitive_text


def _probe_target_model(
    protocol: str,
    prov_key: str,
    clean_url: str,
    clean_key: str,
    clean_model: str,
    timeout_sec: int = 15,
) -> Dict[str, Any]:
    """Mengirim request uji ringan ke model target untuk memastikan model benar-benar merespons."""
    if not clean_model:
        return {"ok": False, "message": "Nama model belum diisi."}

    if protocol == "ollama":
        root = clean_url[:-3] if clean_url.endswith("/v1") else clean_url
        payload = {
            "model": clean_model,
            "messages": [{"role": "user", "content": "ping"}],
            "stream": False,
            "format": "json",
            "options": {"num_predict": 8, "temperature": 0.0},
        }
        req = urllib.request.Request(
            f"{root or 'http://localhost:11434'}/api/chat",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        if isinstance(body, dict) and ("message" in body or "response" in body):
            return {"ok": True, "message": f"Model '{clean_model}' aktif dan merespons di Ollama."}
        return {"ok": False, "message": f"Respons uji model '{clean_model}' di Ollama tidak valid."}

    if protocol == "gemini":
        model_name = clean_model.removeprefix("models/")
        endpoint = f"{clean_url}/models/{urllib.parse.quote(model_name)}:generateContent"
        gem_headers = {"Content-Type": "application/json"}
        if clean_key:
            gem_headers["x-goog-api-key"] = clean_key
        payload_gem: Dict[str, Any] = {
            "contents": [{"role": "user", "parts": [{"text": "ping"}]}],
            "generationConfig": {
                "temperature": 0.0,
                "maxOutputTokens": 8,
                "responseMimeType": "application/json",
            },
        }
        req_gem = urllib.request.Request(
            endpoint,
            data=json.dumps(payload_gem).encode("utf-8"),
            headers=gem_headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req_gem, timeout=timeout_sec) as resp_gem:
                body_gem = json.loads(resp_gem.read().decode("utf-8"))
        except urllib.error.HTTPError as http_err:
            if http_err.code in (400, 422):
                payload_gem["generationConfig"].pop("responseMimeType", None)
                req_gem2 = urllib.request.Request(
                    endpoint,
                    data=json.dumps(payload_gem).encode("utf-8"),
                    headers=gem_headers,
                    method="POST",
                )
                with urllib.request.urlopen(req_gem2, timeout=timeout_sec) as resp_gem2:
                    body_gem = json.loads(resp_gem2.read().decode("utf-8"))
            else:
                raise
        if isinstance(body_gem, dict) and body_gem.get("candidates"):
            return {"ok": True, "message": f"Model '{clean_model}' aktif dan merespons di Google Gemini."}
        return {"ok": False, "message": f"Model '{clean_model}' tidak mengembalikan kandidat respons."}

    if protocol == "anthropic":
        headers_ant: Dict[str, str] = {
            "Content-Type": "application/json",
            "anthropic-version": "2023-06-01",
        }
        if clean_key:
            headers_ant["x-api-key"] = clean_key
        payload_ant = {
            "model": clean_model,
            "max_tokens": 8,
            "temperature": 0.0,
            "messages": [{"role": "user", "content": "ping"}],
        }
        req_ant = urllib.request.Request(
            f"{clean_url}/messages",
            data=json.dumps(payload_ant).encode("utf-8"),
            headers=headers_ant,
            method="POST",
        )
        with urllib.request.urlopen(req_ant, timeout=timeout_sec) as resp_ant:
            body_ant = json.loads(resp_ant.read().decode("utf-8"))
        if isinstance(body_ant, dict) and body_ant.get("content") is not None:
            return {"ok": True, "message": f"Model '{clean_model}' aktif dan merespons di Anthropic."}
        return {"ok": False, "message": f"Model '{clean_model}' tidak mengembalikan respons."}

    endpoint_base = clean_url
    if not endpoint_base.endswith("/v1") and "api.openai.com" in endpoint_base:
        endpoint_base = endpoint_base + "/v1"
    headers_oa: Dict[str, str] = {"Content-Type": "application/json"}
    if clean_key:
        headers_oa["Authorization"] = f"Bearer {clean_key}"
    if "openrouter.ai" in endpoint_base:
        headers_oa["HTTP-Referer"] = "https://qgis.org"
        headers_oa["X-Title"] = "GeoAsisten AI by Wasgeo"

    payload_oa = {
        "model": clean_model,
        "messages": [{"role": "user", "content": "ping"}],
        "max_tokens": 8,
        "temperature": 0.0,
    }
    req_oa = urllib.request.Request(
        f"{endpoint_base}/chat/completions",
        data=json.dumps(payload_oa).encode("utf-8"),
        headers=headers_oa,
        method="POST",
    )
    with urllib.request.urlopen(req_oa, timeout=timeout_sec) as resp_oa:
        body_oa = json.loads(resp_oa.read().decode("utf-8"))
    if isinstance(body_oa, dict) and body_oa.get("choices"):
        return {"ok": True, "message": f"Model '{clean_model}' aktif dan merespons."}
    return {"ok": False, "message": f"Model '{clean_model}' tidak mengembalikan choices."}


def _fetch_provider_models(
    protocol: str,
    prov_key: str,
    clean_url: str,
    clean_key: str,
    timeout_sec: int = 12,
) -> Tuple[List[str], str]:
    """Mengambil daftar model aktif langsung dari endpoint provider."""
    preset = get_provider_preset(prov_key)
    models: List[str] = []
    base_msg = ""

    if protocol == "ollama":
        root = clean_url[:-3] if clean_url.endswith("/v1") else clean_url
        req = urllib.request.Request(f"{root}/api/tags", method="GET")
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        models = [
            str(m.get("name") or m.get("model") or "").strip()
            for m in (body.get("models") or [])
            if isinstance(m, dict)
        ]
        models = [m for m in models if m]
        base_msg = f"Terhubung ke Ollama ({len(models)} model terdeteksi)"

    elif protocol == "gemini":
        page_token = ""
        raw_models: List[Dict[str, Any]] = []
        for _page in range(20):
            params = {}
            if page_token:
                params["pageToken"] = page_token
            endpoint = f"{clean_url}/models"
            if params:
                endpoint = f"{endpoint}?{urllib.parse.urlencode(params)}"
            gem_list_headers = {"x-goog-api-key": clean_key} if clean_key else {}
            req = urllib.request.Request(endpoint, headers=gem_list_headers, method="GET")
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            raw_models.extend(m for m in (body.get("models") or []) if isinstance(m, dict))
            page_token = str(body.get("nextPageToken") or "").strip()
            if not page_token:
                break
        gen_models: List[str] = []
        for m in raw_models:
            methods = m.get("supportedGenerationMethods") or []
            m_name = str(m.get("name") or "").removeprefix("models/").strip()
            if m_name and (not methods or "generateContent" in methods):
                gen_models.append(m_name)
        models = gen_models or [
            str(m.get("name") or "").removeprefix("models/").strip()
            for m in raw_models
            if str(m.get("name") or "").strip()
        ]
        base_msg = f"Terhubung ke Google Gemini ({len(models)} model aktif)"

    elif protocol == "anthropic":
        headers: Dict[str, str] = {
            "Content-Type": "application/json",
            "anthropic-version": "2023-06-01",
        }
        if clean_key:
            headers["x-api-key"] = clean_key
        after_id = ""
        try:
            for _page in range(20):
                query = urllib.parse.urlencode({"limit": 1000, **({"after_id": after_id} if after_id else {})})
                req_models = urllib.request.Request(f"{clean_url}/models?{query}", headers=headers, method="GET")
                with urllib.request.urlopen(req_models, timeout=timeout_sec) as resp:
                    body = json.loads(resp.read().decode("utf-8"))
                page_models = [str(m.get("id") or "").strip() for m in (body.get("data") or []) if isinstance(m, dict)]
                models.extend(m for m in page_models if m)
                if not body.get("has_more"):
                    break
                next_id = str(body.get("last_id") or "").strip()
                if not next_id or next_id == after_id:
                    break
                after_id = next_id
            base_msg = f"Terhubung ke Anthropic ({len(models)} model terdeteksi)"
        except urllib.error.HTTPError as http_err:
            if http_err.code not in (400, 404, 405):
                raise
            base_msg = "Terhubung ke Anthropic API (endpoint daftar model tidak tersedia)"

    else:
        endpoint_base = clean_url
        if not endpoint_base.endswith("/v1") and "api.openai.com" in endpoint_base:
            endpoint_base = endpoint_base + "/v1"

        headers_oa: Dict[str, str] = {"Content-Type": "application/json"}
        if clean_key:
            headers_oa["Authorization"] = f"Bearer {clean_key}"
        if "openrouter.ai" in endpoint_base:
            headers_oa["HTTP-Referer"] = "https://qgis.org"
            headers_oa["X-Title"] = "GeoAsisten AI by Wasgeo"

        req_oa = urllib.request.Request(f"{endpoint_base}/models", headers=headers_oa, method="GET")
        with urllib.request.urlopen(req_oa, timeout=timeout_sec) as resp_oa:
            body_oa = json.loads(resp_oa.read().decode("utf-8"))
        models = [
            str(m.get("id") or "").strip()
            for m in (body_oa.get("data") or [])
            if isinstance(m, dict)
        ]
        models = [m for m in models if m]
        base_msg = f"Terhubung ke {preset.get('label', prov_key)} ({len(models)} model aktif)"

    dedup: List[str] = []
    for m in models:
        if m and m not in dedup:
            dedup.append(m)
    return dedup, base_msg


def probe_provider_connection(
    provider: str,
    base_url: str,
    api_key: str,
    model: str = "",
    timeout_sec: int = 12,
    verify_model: bool = True,
) -> Dict[str, Any]:
    """Mengambil semua model aktif provider lalu menguji koneksi model target."""
    prov_key = (provider or "openai").strip().lower()
    preset = get_provider_preset(prov_key)
    protocol = preset.get("protocol", "openai_compat")
    clean_url = sanitize_provider_base_url(base_url, str(preset.get("default_base_url") or ""))
    clean_key = (api_key or "").strip()
    requested_model = (model or "").strip()

    if not clean_url:
        return {"ok": False, "message": "Base URL belum diisi.", "models": []}

    try:
        models, base_msg = _fetch_provider_models(
            protocol=protocol,
            prov_key=prov_key,
            clean_url=clean_url,
            clean_key=clean_key,
            timeout_sec=timeout_sec,
        )

        clean_model = requested_model
        if models:
            if not clean_model or clean_model not in models:
                fallback_default = str(preset.get("default_model") or "").strip()
                clean_model = fallback_default if fallback_default in models else models[0]
        else:
            clean_model = clean_model or str(preset.get("default_model") or "").strip()

        if verify_model and clean_model:
            model_res = _probe_target_model(
                protocol=protocol,
                prov_key=prov_key,
                clean_url=clean_url,
                clean_key=clean_key,
                clean_model=clean_model,
                timeout_sec=max(timeout_sec, 15),
            )
            if not model_res.get("ok"):
                return {
                    "ok": False,
                    "message": f"{base_msg}, namun uji model '{clean_model}' gagal: {model_res.get('message', '')}",
                    "models": models,
                    "selected_model": clean_model,
                }
            return {
                "ok": True,
                "message": f"{base_msg} — {model_res.get('message', f'Model {clean_model} aktif')}",
                "models": models,
                "selected_model": clean_model,
            }

        return {
            "ok": True,
            "message": f"{base_msg}.",
            "models": models,
            "selected_model": clean_model,
        }

    except urllib.error.HTTPError as http_err:
        detail = ""
        try:
            detail = _mask_sensitive_text(
                http_err.read().decode("utf-8", errors="ignore").strip()[:160],
                clean_key,
            )
        except Exception:
            detail = ""
        hint = ""
        if http_err.code in (401, 403):
            hint = " Periksa API Key atau izin proyek."
        elif http_err.code == 404:
            hint = " Endpoint atau nama model tidak ditemukan."
        elif http_err.code == 429:
            hint = " Kuota/rate limit tercapai."
        suffix = f" — {detail}" if detail else ""
        return {
            "ok": False,
            "message": f"Gagal terhubung (HTTP {http_err.code}).{hint}{suffix}",
            "models": [],
        }
    except urllib.error.URLError as url_err:
        reason = _mask_sensitive_text(str(getattr(url_err, "reason", url_err)), clean_key)
        return {
            "ok": False,
            "message": f"Gagal terhubung ke endpoint: {reason}",
            "models": [],
        }
    except Exception as exc:
        safe_exc = _mask_sensitive_text(str(exc), clean_key)
        return {
            "ok": False,
            "message": f"Gagal tes koneksi: {safe_exc}",
            "models": [],
        }
