# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Preset provider AI, sanitasi URL endpoint, dan deteksi endpoint lokal."""

import re
from typing import Any, Dict
import urllib.parse


PROVIDER_PRESETS: Dict[str, Dict[str, Any]] = {
    "anthropic": {
        "label": "Anthropic",
        "protocol": "anthropic",
        "default_base_url": "https://api.anthropic.com/v1",
        "default_model": "claude-sonnet-4-5",
        "requires_api_key": True,
        "suggested_models": [
            "claude-sonnet-4-5",
            "claude-haiku-4-5",
            "claude-opus-4-5",
        ],
    },
    "openai": {
        "label": "OpenAI",
        "protocol": "openai_compat",
        "default_base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4.1-mini",
        "requires_api_key": True,
        "suggested_models": [
            "gpt-4.1-mini",
            "gpt-4.1",
            "gpt-4o-mini",
        ],
    },
    "groq": {
        "label": "Groq",
        "protocol": "openai_compat",
        "default_base_url": "https://api.groq.com/openai/v1",
        "default_model": "llama-3.3-70b-versatile",
        "requires_api_key": True,
        "suggested_models": [
            "llama-3.3-70b-versatile",
            "llama-3.1-8b-instant",
        ],
    },
    "openrouter": {
        "label": "OpenRouter",
        "protocol": "openai_compat",
        "default_base_url": "https://openrouter.ai/api/v1",
        "default_model": "openai/gpt-4.1-mini",
        "requires_api_key": True,
        "suggested_models": [
            "openai/gpt-4.1-mini",
            "anthropic/claude-sonnet-4-5",
            "google/gemini-2.5-flash",
            "deepseek/deepseek-chat",
        ],
    },
    "gemini": {
        "label": "Google Gemini",
        "protocol": "gemini",
        "default_base_url": "https://generativelanguage.googleapis.com/v1beta",
        "default_model": "gemini-2.5-flash",
        "requires_api_key": True,
        "suggested_models": [
            "gemini-2.5-flash",
            "gemini-2.0-flash",
        ],
    },
    "gemini_openai_compat": {
        "label": "Google Gemini (OpenAI-Compat)",
        "protocol": "openai_compat",
        "default_base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "default_model": "gemini-2.5-flash",
        "requires_api_key": True,
        "suggested_models": [
            "gemini-2.5-flash",
            "gemini-2.0-flash",
        ],
    },
    "deepseek": {
        "label": "DeepSeek",
        "protocol": "openai_compat",
        "default_base_url": "https://api.deepseek.com/v1",
        "default_model": "deepseek-chat",
        "requires_api_key": True,
        "suggested_models": [
            "deepseek-chat",
            "deepseek-reasoner",
        ],
    },
    "mistral": {
        "label": "Mistral",
        "protocol": "openai_compat",
        "default_base_url": "https://api.mistral.ai/v1",
        "default_model": "mistral-small-latest",
        "requires_api_key": True,
        "suggested_models": [
            "mistral-small-latest",
            "mistral-large-latest",
        ],
    },
    "xai": {
        "label": "xAI (Grok)",
        "protocol": "openai_compat",
        "default_base_url": "https://api.x.ai/v1",
        "default_model": "grok-3-mini",
        "requires_api_key": True,
        "suggested_models": [
            "grok-3-mini",
            "grok-3",
        ],
    },
    "ollama": {
        "label": "Ollama (Local)",
        "protocol": "ollama",
        "default_base_url": "http://localhost:11434",
        "default_model": "qwen2.5:7b",
        "requires_api_key": False,
        "suggested_models": [
            "qwen2.5:7b",
            "qwen2.5-coder:7b",
            "llama3.1:8b",
            "gemma3:4b",
        ],
    },
    "lmstudio": {
        "label": "LM Studio",
        "protocol": "openai_compat",
        "default_base_url": "http://localhost:1234/v1",
        "default_model": "local-model",
        "requires_api_key": False,
        "suggested_models": [
            "local-model",
        ],
    },
    "custom": {
        "label": "Custom / OpenAI-Compatible",
        "protocol": "openai_compat",
        "default_base_url": "http://localhost:8000/v1",
        "default_model": "gpt-4.1-mini",
        "requires_api_key": False,
        "suggested_models": [
            "gpt-4.1-mini",
            "local-model",
        ],
    },
}


def get_provider_preset(provider: str) -> Dict[str, Any]:
    key = (provider or "openai").strip().lower()
    if key in PROVIDER_PRESETS:
        return PROVIDER_PRESETS[key]
    for k, v in PROVIDER_PRESETS.items():
        if v["label"].lower() == key:
            return v
    return PROVIDER_PRESETS["custom"]


def sanitize_provider_base_url(raw_url: str, fallback_url: str = "") -> str:
    """Membersihkan kutip, format Markdown [label](url), atau potongan URL agar Base URL valid."""
    txt = str(raw_url or "").strip()
    if not txt:
        return str(fallback_url or "").strip().rstrip("/")

    md_match = re.findall(r"\((https?://[^\s\)\"']+)\)", txt)
    if md_match:
        txt = md_match[-1].strip()
    else:
        proto_match = re.search(r"(https?://[^\s\]\)\"']+)", txt)
        if proto_match:
            txt = proto_match.group(1).strip()

    txt = txt.strip(" \t\r\n\"'`[]()")
    if txt.startswith("//"):
        txt = "https:" + txt
    txt = txt.rstrip("/")
    txt = txt or str(fallback_url or "").strip().rstrip("/")
    if not txt:
        return txt
    parsed = urllib.parse.urlsplit(txt)
    if parsed.scheme not in ("https", "http") or not parsed.hostname:
        raise ValueError("Base URL harus berupa alamat HTTP/HTTPS yang valid.")
    if parsed.username or parsed.password:
        raise ValueError("Base URL tidak boleh menyimpan username/password di dalam URL.")
    host = (parsed.hostname or "").lower()
    local_hosts = {"localhost", "127.0.0.1", "::1"}
    if parsed.scheme != "https" and host not in local_hosts:
        raise ValueError("Koneksi ke server jarak jauh wajib menggunakan HTTPS. HTTP hanya diizinkan untuk localhost/model lokal.")
    return txt


_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}


def endpoint_host(url: str) -> str:
    try:
        return (urllib.parse.urlparse(str(url or "")).hostname or "").lower()
    except Exception:
        return ""


def is_local_endpoint(url: str) -> bool:
    return endpoint_host(url) in _LOCAL_HOSTS
