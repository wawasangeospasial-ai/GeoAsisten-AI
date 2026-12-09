# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Konstanta konfigurasi (batas agent, ukuran font, opsi tema)."""

from typing import Dict


MAX_AUTO_FIX = 2
MAX_AGENT_STEPS = 8
MAX_HISTORY_MESSAGES = 14
DEFAULT_FONT_SIZE = 10
MIN_FONT_SIZE = 8
MAX_FONT_SIZE = 32
MODEL_CACHE_PREFIX = "GeoAsistenAI/cached_models/"

THEME_OPTIONS: Dict[str, Dict[str, str]] = {
    "auto": {"label": "Ikuti QGIS / Sistem"},
    "light": {"label": "Terang (Light)"},
    "dark": {"label": "Gelap (Dark)"},
}
