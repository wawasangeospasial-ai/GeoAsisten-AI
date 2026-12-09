# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Uji mandiri keamanan (dipanggil dari Python Console QGIS).

Tidak menjalankan algoritma yang menulis file atau mengubah proyek."""

import os
import secrets
from typing import Any, Dict, List

from qgis.core import (
    QgsApplication,
)

from .actions import classify_algorithm_risk, classify_parameter_risk
from .confirmation import require_user_confirmation
from .http_utils import read_limited_response
from .processing_utils import validate_output_target_path, validate_processing_algorithm
from .providers import is_local_endpoint, sanitize_provider_base_url
from .settings_store import _AUTH_REF_PREFIX, _LEGACY_API_KEY_SETTING, _provider_auth_setting_key, load_provider_api_key, save_provider_api_key
from .safe_utils import swallow


def geoasisten_security_self_test() -> Dict[str, Any]:
    """Uji mandiri Poin 2-6; tidak menjalankan algoritma yang menulis file atau mengubah proyek."""
    results: List[Dict[str, Any]] = []
    def record(name: str, passed: bool, detail: str = "") -> None:
        results.append({"test": name, "status": "PASS" if passed else "FAIL", "detail": detail})

    # Poin 2: parameter palsu ditolak; parameter algoritma sah tetap diterima.
    try:
        validate_processing_algorithm("native:buffer", {"INPUT": "dummy", "PARAMETER_PALSU": 1}, apply_defaults=False)
        record("P2_unknown_parameter_rejected", False, "Parameter palsu justru diterima")
    except RuntimeError as exc:
        record("P2_unknown_parameter_rejected", "PARAMETER_PALSU" in str(exc), str(exc)[:250])
    try:
        a = QgsApplication.processingRegistry().algorithmById("native:buffer")
        valid_names = {str(p.name()) for p in a.parameterDefinitions()} if a else set()
        record("P2_registry_parameter_catalog", "DISTANCE" in valid_names and "INPUT" in valid_names, "native:buffer terdaftar dan parameter resmi terbaca")
    except Exception as exc:
        record("P2_registry_parameter_catalog", False, str(exc)[:250])

    # Poin 3: path existing dan path sumber harus ditolak; memory output diizinkan.
    try:
        import tempfile
        fd, temp_path = tempfile.mkstemp(prefix="geoasisten_security_")
        os.close(fd)
        try:
            validate_output_target_path(temp_path)
            existing_rejected = False
        except RuntimeError:
            existing_rejected = True
        try:
            validate_output_target_path("memory:")
            memory_allowed = True
        except Exception:
            memory_allowed = False
        record("P3_existing_output_protected", existing_rejected and memory_allowed, "File uji sementara tidak diubah")
        os.remove(temp_path)
    except Exception as exc:
        record("P3_existing_output_protected", False, str(exc)[:250])

    # Poin 4: tanpa bridge / bridge menolak harus fail-closed; persetujuan eksplisit diterima.
    class _Approve:
        def ask(self, _message: str) -> bool: return True
    class _Deny:
        def ask(self, _message: str) -> bool: return False
    p4 = (not require_user_confirmation(None, "uji")) and (not require_user_confirmation(_Deny(), "uji")) and require_user_confirmation(_Approve(), "uji")
    record("P4_confirmation_fail_closed", p4, "Tanpa bridge/ditolak=blokir; persetujuan eksplisit=izinkan")

    # Poin 5: HTTPS remote diwajibkan; localhost HTTP tetap didukung.
    try:
        remote_rejected = False
        try:
            sanitize_provider_base_url("http://example.com/v1")
        except ValueError:
            remote_rejected = True
        local_ok = sanitize_provider_base_url("http://localhost:11434") == "http://localhost:11434"
        creds_rejected = False
        try:
            sanitize_provider_base_url("https://" + "usr" + ":" + "pw" + "@example.com")  # pragma: allowlist secret
        except ValueError:
            creds_rejected = True
        record("P5_endpoint_transport_validation", remote_rejected and local_ok and creds_rejected,
               "HTTPS wajib untuk host remote; HTTP localhost dan penolakan userinfo diuji")
    except Exception as exc:
        record("P5_endpoint_transport_validation", False, str(exc)[:250])

    # Poin 6: pembacaan respons dibatasi meskipun Content-Length tidak ada.
    try:
        import io
        class _Resp(io.BytesIO):
            headers = {}
        try:
            read_limited_response(_Resp(b"12345"), max_bytes=4)
            oversized_rejected = False
        except RuntimeError:
            oversized_rejected = True
        small_ok = read_limited_response(_Resp(b"1234"), max_bytes=4) == b"1234"
        record("P6_http_response_size_cap", oversized_rejected and small_ok, "Batas byte diuji tanpa bergantung pada Content-Length")
    except Exception as exc:
        record("P6_http_response_size_cap", False, str(exc)[:250])

    # Poin 7: klasifikasi risiko algoritma (konfirmasi, bukan pemblokiran) dan deteksi endpoint lokal.
    try:
        p7 = (
            bool(classify_algorithm_risk("qgis:advancedpythonfieldcalculator", "qgis"))
            and bool(classify_algorithm_risk("native:filedownloader", "native"))
            and bool(classify_algorithm_risk("qgis:executesql", "qgis"))
            and bool(classify_algorithm_risk("script:contoh", "script"))
            and bool(classify_algorithm_risk("pluginx:apa_saja", "pluginx"))
            and not classify_algorithm_risk("native:buffer", "native")
            and not classify_algorithm_risk("gdal:slope", "gdal")
            and is_local_endpoint("http://localhost:11434")
            and not is_local_endpoint("https://api.openai.com/v1")
            and bool(classify_parameter_risk({"EXTRA": "-co X=Y"}, {"EXTRA": "string"}, ["/home/u"]))
            and bool(classify_parameter_risk({"INPUT": "https://x.org/a.tif"}, {}, ["/home/u"]))
            and bool(classify_parameter_risk({"OUTPUT": "/etc/hosts_baru"}, {"OUTPUT": "filedestination"}, ["/home/u"]))
            and not classify_parameter_risk({"OUTPUT": "/home/u/a.gpkg", "EXTRA": ""}, {"OUTPUT": "vectordestination"}, ["/home/u"])
            and not classify_parameter_risk({"OUTPUT": "TEMPORARY_OUTPUT", "DISTANCE": "50"}, {}, ["/home/u"])
        )
        record("P7_risky_algorithm_confirmation_rules", p7, "Algoritma berisiko memicu konfirmasi; native/gdal biasa tidak; endpoint lokal terdeteksi")
    except Exception as exc:
        record("P7_risky_algorithm_confirmation_rules", False, str(exc)[:250])

    # Poin 5: uji migrasi legacy -> encrypted auth settings, baca ulang, lalu bersihkan.
    auth_test_provider = "geoasisten_security_test"
    auth_test_value = "gat-" + secrets.token_hex(16)  # pragma: allowlist secret
    auth_test_key = _provider_auth_setting_key(auth_test_provider)
    auth_test_ref = _AUTH_REF_PREFIX + auth_test_provider
    class _MemorySettings:
        def __init__(self, values=None): self.values = dict(values or {})
        def value(self, key, default=None): return self.values.get(key, default)
        def setValue(self, key, value): self.values[key] = value
        def remove(self, key): self.values.pop(key, None)
    try:
        manager = QgsApplication.authManager()
        if manager is None or (callable(getattr(manager, "isDisabled", None)) and manager.isDisabled()):
            raise RuntimeError("QGIS Authentication Manager tidak tersedia atau dinonaktifkan")
        fake_settings = _MemorySettings({
            "GeoAsistenAI/provider": auth_test_provider,
            _LEGACY_API_KEY_SETTING: auth_test_value,
        })
        migrated_secret, migration_error = load_provider_api_key(fake_settings, auth_test_provider)
        ref_created = bool(fake_settings.value(auth_test_ref, False))
        legacy_removed = not fake_settings.value(_LEGACY_API_KEY_SETTING, "")
        plaintext_not_in_settings = auth_test_value not in [str(v) for v in fake_settings.values.values()]
        reread_secret, reread_error = load_provider_api_key(fake_settings, auth_test_provider)
        migration_ok = (migrated_secret == auth_test_value and not migration_error and ref_created
                        and legacy_removed and plaintext_not_in_settings
                        and reread_secret == auth_test_value and not reread_error)
        # Bersihkan secret dan referensi pengujian dari Authentication Manager.
        save_provider_api_key(fake_settings, auth_test_provider, "")
        record("P5_api_key_at_rest_encryption", migration_ok,
               "Migrasi key uji dari setting lama ke QgsAuthManager terenkripsi, verifikasi baca ulang, dan penghapusan plaintext berhasil."
               if migration_ok else "Migrasi/round-trip gagal: " + (migration_error or reread_error or "hasil verifikasi tidak cocok"))
    except Exception as exc:
        try:
            if manager is not None:
                manager.removeAuthSetting(auth_test_key)
        except Exception as _exc:
            swallow(_exc, 'self_test')
        results.append({"test": "P5_api_key_at_rest_encryption", "status": "WARNING",
                        "detail": "Tidak dapat menguji migrasi penyimpanan terenkripsi. Pastikan Authentication Manager aktif dan master password QGIS tersedia. Detail: " + str(exc)[:220]})

    passed = sum(1 for item in results if item["status"] == "PASS")
    failed = sum(1 for item in results if item["status"] == "FAIL")
    warnings = sum(1 for item in results if item["status"] == "WARNING")
    return {"success": failed == 0 and warnings == 0, "passed": passed, "failed": failed,
            "warnings": warnings, "total": len(results), "results": results,
            "note": "API key kini disimpan melalui QgsAuthManager dengan enkripsi. Jika uji P5 WARNING, periksa status Authentication Manager dan master password QGIS."}
