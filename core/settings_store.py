# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Penyimpanan pengaturan: API key terenkripsi (QgsAuthManager), cache daftar model,
dan normalisasi nilai pengaturan tampilan."""

import json
import re
from typing import Any, List, Tuple

from qgis.core import (
    QgsApplication,
    QgsSettings,
)

from .constants import DEFAULT_FONT_SIZE, MAX_FONT_SIZE, MIN_FONT_SIZE, MODEL_CACHE_PREFIX, THEME_OPTIONS


# API key disimpan terenkripsi melalui QgsAuthManager, bukan QgsSettings.
_AUTH_SECRET_PREFIX = "GeoAsistenAI/provider_api_key/"  # nosec B105  # pragma: allowlist secret
_AUTH_REF_PREFIX = "GeoAsistenAI/provider_api_key_ref/"  # pragma: allowlist secret
_LEGACY_API_KEY_SETTING = "GeoAsistenAI/api_key"  # pragma: allowlist secret


def _provider_auth_setting_key(provider_key: str) -> str:
    safe_provider = re.sub(r"[^a-z0-9_.-]", "_", str(provider_key or "default").strip().lower())
    return _AUTH_SECRET_PREFIX + (safe_provider or "default")


def save_provider_api_key(settings: QgsSettings, provider_key: str, api_key: str) -> None:
    """Simpan API key terenkripsi di database Authentication QGIS dan verifikasi hasilnya."""
    secret = str(api_key or "").strip()
    manager = QgsApplication.authManager()
    auth_key = _provider_auth_setting_key(provider_key)
    ref_key = _AUTH_REF_PREFIX + re.sub(r"[^a-z0-9_.-]", "_", str(provider_key or "default").strip().lower())
    if secret:
        if manager is None or (callable(getattr(manager, "isDisabled", None)) and manager.isDisabled()):
            raise RuntimeError("QGIS Authentication Manager tidak tersedia atau dinonaktifkan.")
        try:
            stored = bool(manager.storeAuthSetting(auth_key, secret, True))
            if not stored:
                raise RuntimeError("QGIS Authentication Manager menolak penyimpanan API key terenkripsi.")
            verified = str(manager.authSetting(auth_key, "", True) or "")
            if verified != secret:
                raise RuntimeError("Verifikasi API key dari Authentication Manager tidak cocok.")
            settings.setValue(ref_key, True)
        except Exception as exc:
            raise RuntimeError("Gagal menyimpan API key secara terenkripsi. Pastikan Authentication Manager aktif dan master password QGIS dapat dibuka. Detail: " + str(exc))
    else:
        # Menghapus rahasia provider saat pengguna mengosongkan kolom API key.
        if bool(settings.value(ref_key, False)):
            if manager is None or (callable(getattr(manager, "isDisabled", None)) and manager.isDisabled()):
                raise RuntimeError("Authentication Manager tidak tersedia untuk menghapus API key tersimpan.")
            try:
                if not manager.removeAuthSetting(auth_key):
                    raise RuntimeError("Authentication Manager tidak mengonfirmasi penghapusan API key.")
            except Exception as exc:
                raise RuntimeError("Gagal menghapus API key dari Authentication Manager: " + str(exc))
        settings.remove(ref_key)

    # Hapus key lama hanya setelah penyimpanan aman berhasil diverifikasi.
    legacy_provider = str(settings.value("GeoAsistenAI/provider", "gemini") or "gemini").strip().lower()
    if legacy_provider == str(provider_key or "").strip().lower():
        settings.remove(_LEGACY_API_KEY_SETTING)


def load_provider_api_key(settings: QgsSettings, provider_key: str) -> Tuple[str, str]:
    """Ambil API key dari Authentication Manager; migrasikan key lama secara aman satu kali.

    Mengembalikan (secret, error). Jika migrasi gagal, secret kosong dan key lama
    tidak digunakan sebagai fallback sehingga tidak ada penggunaan diam-diam dari plaintext.
    """
    manager = QgsApplication.authManager()
    auth_key = _provider_auth_setting_key(provider_key)
    ref_key = _AUTH_REF_PREFIX + re.sub(r"[^a-z0-9_.-]", "_", str(provider_key or "default").strip().lower())
    has_secure_ref = bool(settings.value(ref_key, False))
    if has_secure_ref:
        if manager is None or (callable(getattr(manager, "isDisabled", None)) and manager.isDisabled()):
            return "", "QGIS Authentication Manager tidak tersedia atau dinonaktifkan."
        try:
            secret = str(manager.authSetting(auth_key, "", True) or "")
            if secret:
                return secret, ""
            return "", "Referensi API key ditemukan, tetapi kredensial kosong di Authentication Manager."
        except Exception as exc:
            return "", "Tidak dapat membuka kredensial Authentication Manager. Periksa master password QGIS. Detail: " + str(exc)

    legacy_provider = str(settings.value("GeoAsistenAI/provider", "gemini") or "gemini").strip().lower()
    legacy_secret = str(settings.value(_LEGACY_API_KEY_SETTING, "") or "").strip()
    if legacy_secret and legacy_provider == str(provider_key or "").strip().lower():
        if manager is None or (callable(getattr(manager, "isDisabled", None)) and manager.isDisabled()):
            return "", "QGIS Authentication Manager tidak tersedia untuk memigrasikan API key lama."
        try:
            save_provider_api_key(settings, provider_key, legacy_secret)
            return legacy_secret, ""
        except Exception as exc:
            return "", "API key lama belum dapat dimigrasikan ke penyimpanan terenkripsi. Key plaintext dipertahankan agar tidak hilang, tetapi tidak digunakan. " + str(exc)
    return "", ""


def load_cached_provider_models(settings: QgsSettings, provider_key: str) -> List[str]:
    """Memuat daftar model aktif yang pernah tersimpan di cache QgsSettings per provider."""
    key = (provider_key or "openai").strip().lower()
    raw = settings.value(f"{MODEL_CACHE_PREFIX}{key}", [])
    if isinstance(raw, list):
        items = [str(x).strip() for x in raw if str(x).strip()]
    elif isinstance(raw, str) and raw.strip():
        try:
            parsed = json.loads(raw)
            items = [str(x).strip() for x in parsed if str(x).strip()] if isinstance(parsed, list) else []
        except Exception:
            items = [x.strip() for x in raw.split(",") if x.strip()]
    else:
        items = []

    dedup: List[str] = []
    for m in items:
        if m not in dedup:
            dedup.append(m)
    return dedup


def save_cached_provider_models(settings: QgsSettings, provider_key: str, models: List[str]) -> None:
    """Menyimpan daftar model aktif ke cache QgsSettings per provider."""
    key = (provider_key or "openai").strip().lower()
    dedup: List[str] = []
    for m in (models or []):
        name = str(m).strip()
        if name and name not in dedup:
            dedup.append(name)
    if dedup:
        settings.setValue(f"{MODEL_CACHE_PREFIX}{key}", json.dumps(dedup, ensure_ascii=False))


def normalize_font_size(value: Any, default: int = DEFAULT_FONT_SIZE) -> int:
    try:
        num = int(value)
    except Exception:
        num = default
    return max(MIN_FONT_SIZE, min(MAX_FONT_SIZE, num))


def normalize_theme_mode(value: Any) -> str:
    key = str(value or "auto").strip().lower()
    return key if key in THEME_OPTIONS else "auto"
