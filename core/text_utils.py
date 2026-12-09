# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Utilitas teks: format durasi, penyamaran rahasia, diagnosis galat, dan serialisasi JSON."""

import re
from typing import Any

from qgis.PyQt.QtCore import Qt
from .safe_utils import swallow


def _format_duration(seconds: float) -> str:
    sec = max(0.0, float(seconds or 0.0))
    if sec < 60.0:
        return f"{sec:.1f} dtk"
    mins = int(sec // 60)
    rem = sec - (mins * 60)
    return f"{mins} mnt {rem:.1f} dtk"


def _mask_sensitive_text(text: str, secret: str = "") -> str:  # nosec B107
    if not text:
        return text
    masked = str(text)
    if secret and len(secret.strip()) >= 6:
        masked = masked.replace(secret.strip(), "***")
    masked = re.sub(r"([?&](?:key|api_key|token|access_token)=)[^&\s\x22\x27]+", r"\1***", masked, flags=re.IGNORECASE)
    masked = re.sub(r"(Bearer\s+)[A-Za-z0-9._\-]{8,}", r"\1***", masked, flags=re.IGNORECASE)
    masked = re.sub(r"\b(AIza[0-9A-Za-z_\-]{16,}|sk-[0-9A-Za-z_\-]{16,}|AQ\.[0-9A-Za-z_\-]{16,})\b", "***", masked)
    return masked


def format_error_with_diagnosis(err_text: str, context_hint: str = "") -> str:
    """Menyusun penjelasan penyebab error ('Kenapa') dan langkah perbaikan ('Solusi') secara jelas."""
    raw = (err_text or "").strip()
    low = raw.lower()
    ctx_prefix = f"[{context_hint}] " if context_hint else ""

    if not raw:
        return (
            f"{ctx_prefix}Terjadi error yang tidak merinci pesan.\n"
            "• Kenapa: Respons atau proses berhenti tanpa keterangan detail.\n"
            "• Solusi: Coba kirim ulang perintah, periksa status koneksi di Pengaturan, atau lihat Log Pesan QGIS."
        )

    if "http 401" in low or "http 403" in low or "unauthorized" in low or "forbidden" in low or "api key" in low or "invalid api key" in low:
        return (
            f"{ctx_prefix}{raw}\n"
            "• Kenapa: API Key kosong, salah, kedaluwarsa, atau tidak memiliki izin akses untuk provider/model yang dipilih.\n"
            "• Solusi: Buka Pengaturan → periksa kembali API Key dan provider aktif → klik 'Tes Koneksi' lalu 'Simpan'."
        )

    if "http 404" in low or ("not found" in low and ("model" in low or "endpoint" in low or "url" in low)):
        return (
            f"{ctx_prefix}{raw}\n"
            "• Kenapa: Nama model tidak tersedia/salah ketik atau Base URL endpoint tidak sesuai.\n"
            "• Solusi: Buka Pengaturan → klik 'Tes Koneksi' untuk memuat daftar model aktif, pilih model yang tersedia, dan pastikan Base URL sudah benar."
        )

    if "http 429" in low or "quota" in low or "rate limit" in low or "resource_exhausted" in low:
        return (
            f"{ctx_prefix}{raw}\n"
            "• Kenapa: Kuota token/permintaan API habis atau terlalu banyak permintaan dalam waktu singkat (rate limit).\n"
            "• Solusi: Tunggu beberapa saat sebelum mencoba lagi, ganti ke model/provider lain di Pengaturan, atau periksa batas kuota akun API Anda."
        )

    if "http 500" in low or "http 502" in low or "http 503" in low or "http 504" in low or "overloaded" in low:
        return (
            f"{ctx_prefix}{raw}\n"
            "• Kenapa: Server provider AI sedang mengalami gangguan sementara, kelebihan beban, atau timeout gateway.\n"
            "• Solusi: Tunggu 10–30 detik lalu kirim ulang pesan, atau beralih sementara ke model/provider cadangan di Pengaturan."
        )

    if "timed out" in low or "timeout" in low or "connection refused" in low or "name or service not known" in low or "failed to resolve" in low or "urlopen error" in low or "winerror 10061" in low:
        return (
            f"{ctx_prefix}{raw}\n"
            "• Kenapa: Jaringan terputus, koneksi diblokir firewall/proxy, atau server lokal (seperti Ollama/LM Studio) belum menyala.\n"
            "• Solusi: Pastikan koneksi internet aktif (atau jalankan server Ollama/LM Studio terlebih dahulu), cek Base URL di Pengaturan, lalu uji dengan 'Tes Koneksi'."
        )

    if "json" in low and ("decode" in low or "parse" in low or "tidak dapat dibaca" in low):
        return (
            f"{ctx_prefix}{raw}\n"
            "• Kenapa: Model AI mengembalikan format teks yang tidak mengikuti struktur JSON yang diharapkan.\n"
            "• Solusi: Kirim ulang permintaan agar model merespons ulang, atau gunakan model yang lebih stabil mengikuti instruksi format JSON."
        )

    if "crs geografis" in low or "isgeographic" in low or "epsg:4326" in low:
        return (
            f"{ctx_prefix}{raw}\n"
            "• Kenapa: Operasi berbasis jarak/satuan meter (seperti buffer) dijalankan pada layer yang masih memakai CRS derajat/geografis.\n"
            "• Solusi: Reproyeksi layer terlebih dahulu ke CRS proyeksi satuan meter (misalnya EPSG:32748 / UTM sesuai zona lokasi), lalu ulangi proses."
        )

    if "field" in low and ("tidak ditemukan" in low or "bukan numerik" in low):
        return (
            f"{ctx_prefix}{raw}\n"
            "• Kenapa: Nama kolom atribut tidak ada pada layer atau tipe datanya tidak cocok dengan metode klasifikasi (misalnya teks dipakai untuk graduated).\n"
            "• Solusi: Periksa nama kolom atribut pada layer dan gunakan field numerik untuk klasifikasi graduasi atau mode 'categorized' untuk nilai teks."
        )

    if any(token in low for token in ("geometry", "geometri", "geos", "topology", "topological", "self-intersection")):
        return (
            f"{ctx_prefix}{raw}\n"
            "• Kenapa: Algoritma menemukan geometri yang tidak valid atau konflik topologi pada data masukan.\n"
            "• Solusi: Periksa layer sumber, jalankan Perbaiki Geometri (native:fixgeometries) pada salinan data, verifikasi hasilnya, lalu ulangi proses. Layer sumber asli sebaiknya tetap dipertahankan."
        )

    if "tidak ditemukan" in low or "direktori tidak ditemukan" in low or "tidak valid" in low:
        return (
            f"{ctx_prefix}{raw}\n"
            "• Kenapa: Nama layer, path file/folder, atau parameter input tidak ditemukan atau tidak valid di proyek QGIS saat ini.\n"
            "• Solusi: Pastikan nama layer/path file benar, layer sudah dimuat ke proyek QGIS, dan direktori tujuan memang ada."
        )

    if isinstance(err_text, str) and ("syntaxerror" in low or "indentationerror" in low or "nameerror" in low or "typeerror" in low or "attributeerror" in low or "keyerror" in low):
        return (
            f"{ctx_prefix}{raw}\n"
            "• Kenapa: Terjadi kesalahan sintaks, tipe data, atau pemanggilan atribut/fungsi pada kode Python PyQGIS yang dijalankan.\n"
            "• Solusi: Coba kirim ulang perintah dengan detail yang lebih spesifik atau periksa tipe objek/layer yang digunakan pada langkah tersebut."
        )

    return (
        f"{ctx_prefix}{raw}\n"
        "• Kenapa: Permintaan atau langkah eksekusi mengalami kendala teknis saat diproses.\n"
        "• Solusi: Periksa pengaturan koneksi/model bila terkait AI, atau pastikan data/layer dan parameter input valid bila terkait proses QGIS."
    )


def _sanitize_for_json(value: Any) -> Any:
    """Mengonversi objek PyQt/PyQGIS (seperti QVariant, QDate, QDateTime, QTime, QUrl) agar aman untuk json.dumps."""
    if value is None or isinstance(value, (str, int, float, bool)):
        try:
            try:
                from qgis.core import NULL  # type: ignore
            except ImportError:
                from qgis.PyQt.QtCore import NULL  # type: ignore
            if value == NULL:
                return None
        except Exception as _exc:
            swallow(_exc, 'text_utils')
        return value
    try:
        from qgis.PyQt.QtCore import QVariant  # type: ignore
        if isinstance(value, QVariant):
            if hasattr(value, "isNull") and value.isNull():
                return None
            return _sanitize_for_json(value.value())
    except Exception as _exc:
        swallow(_exc, 'text_utils')
    try:
        from qgis.PyQt.QtCore import QDate, QDateTime, QTime, QUrl  # type: ignore
        if isinstance(value, (QDate, QDateTime, QTime)):
            if hasattr(value, "isValid") and not value.isValid():
                return None
            if hasattr(value, "toString"):
                try:
                    return value.toString(Qt.DateFormat.ISODate)
                except Exception:
                    return value.toString()
            return str(value)
        if isinstance(value, QUrl):
            return value.toString()
    except Exception as _exc:
        swallow(_exc, 'text_utils')
    if isinstance(value, dict):
        return {str(_sanitize_for_json(k)): _sanitize_for_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_sanitize_for_json(item) for item in value]
    return str(value)
