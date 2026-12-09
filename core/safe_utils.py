# -*- coding: utf-8 -*-
"""Utilitas kecil untuk HTTP aman dan penanganan pengecualian yang tercatat."""
import urllib.parse
import urllib.request

try:
    from qgis.core import Qgis, QgsMessageLog
except Exception:  # pragma: no cover - di luar QGIS
    Qgis = None
    QgsMessageLog = None


def safe_urlopen(req, timeout):
    """urlopen yang hanya mengizinkan skema http/https (menolak file:, ftp:, dll.)."""
    url = req.full_url if hasattr(req, "full_url") else str(req)
    scheme = urllib.parse.urlparse(url).scheme.lower()
    if scheme not in ("http", "https"):
        raise ValueError(f"Skema URL tidak diizinkan: '{scheme}'. Hanya http/https.")
    return urllib.request.urlopen(req, timeout=timeout)  # nosec B310 - skema sudah divalidasi


def swallow(exc, where=""):
    """Catat pengecualian yang sengaja diabaikan (tingkat debug), tanpa mengganggu alur."""
    try:
        if QgsMessageLog is not None and Qgis is not None:
            QgsMessageLog.logMessage(
                f"{where} diabaikan: {type(exc).__name__}: {exc}"[:300],
                "GeoAsisten AI", Qgis.MessageLevel.Info, False,
            )
    except Exception as log_exc:  # noqa: BLE001
        del log_exc
