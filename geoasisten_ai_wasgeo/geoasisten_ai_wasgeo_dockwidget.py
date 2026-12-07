# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.

# ============================================================================
# 1. IMPOR MODUL STANDAR PYTHON & PYQGIS
# ============================================================================
import html
import io
import inspect
import json
import os
import re
import socket
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

from qgis.core import (
    Qgis,
    QgsApplication,
    QgsCategorizedSymbolRenderer,
    QgsClassificationEqualInterval,
    QgsClassificationJenks,
    QgsClassificationPrettyBreaks,
    QgsClassificationQuantile,
    QgsColorRampShader,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsExpression,
    QgsFeatureRequest,
    QgsFillSymbol,
    QgsGraduatedSymbolRenderer,
    QgsLayoutExporter,
    QgsLayoutItemLabel,
    QgsLayoutItemLegend,
    QgsLayoutItemMap,
    QgsLayoutItemScaleBar,
    QgsLayoutPoint,
    QgsLayoutSize,
    QgsMessageLog,
    QgsPrintLayout,
    QgsProject,
    QgsProcessingParameterDefinition,  # dipakai lewat _enum_first() (fallback QGIS 3.34)
    QgsProcessingParameterFeatureSource,
    QgsRasterBandStats,  # dipakai lewat _enum_first() (fallback QGIS 3.34)
    QgsRasterLayer,
    QgsRasterShader,
    QgsRectangle,
    QgsRendererCategory,
    QgsSettings,
    QgsSingleBandPseudoColorRenderer,
    QgsSingleSymbolRenderer,
    QgsStyle,
    QgsSymbol,
    QgsUnitTypes,
    QgsVectorFileWriter,
    QgsVectorLayer,
    QgsWkbTypes,
)
from qgis.PyQt import QtCore, QtGui
from qgis.PyQt.QtCore import QEvent, QObject, Qt, QThread, QTimer, pyqtSignal
from qgis.PyQt.QtGui import QColor, QFont, QFontMetrics
from qgis.PyQt.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDockWidget,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from qgis.utils import iface
import processing


# ============================================================================
# KOMPATIBILITAS QT5/QT6 & QGIS 3/4
# ----------------------------------------------------------------------------
# Kode memakai nama enum bertingkat (mis. Qt.AlignmentFlag.AlignHCenter) yang
# valid di PyQt5 (QGIS 3.34) maupun PyQt6 (QGIS 4). Enum QGIS yang namanya
# berbeda antar versi dirujuk lewat _enum_first() agar tidak bergantung pada
# alias lama yang dihapus di QGIS 4.
# ============================================================================
def _enum_first(*paths: str, default: Any = None) -> Any:
    """Ambil anggota enum pertama yang tersedia dari beberapa jalur bertitik.

    Contoh: _enum_first("Qgis.VectorExportResult.Success", "QgsVectorFileWriter.NoError")
    """
    scope = globals()
    for path in paths:
        try:
            parts = path.split(".")
            obj = scope[parts[0]]
            for part in parts[1:]:
                obj = getattr(obj, part)
            return obj
        except Exception:
            continue
    return default


def _make_font(family: str, size: Any, bold: bool = False) -> QFont:
    """QFont lintas Qt5/Qt6 (konstruktor QFont dengan bobot enum ditolak PyQt6)."""
    font = QFont(family, int(size))
    if bold:
        font.setBold(True)
    return font


_LAYER_VECTOR = Qgis.LayerType.Vector
_LAYER_RASTER = Qgis.LayerType.Raster
_GEOM_POINT = Qgis.GeometryType.Point
_GEOM_LINE = Qgis.GeometryType.Line
_GEOM_POLYGON = Qgis.GeometryType.Polygon
_GEOM_NULL = Qgis.GeometryType.Null
_STAT_MIN = _enum_first("Qgis.RasterBandStatistic.Min", "QgsRasterBandStats.Stats.Min", "QgsRasterBandStats.Min")
_STAT_MAX = _enum_first("Qgis.RasterBandStatistic.Max", "QgsRasterBandStats.Stats.Max", "QgsRasterBandStats.Max")
_RAMP_INTERPOLATED = _enum_first(
    "Qgis.ShaderInterpolationMethod.Linear", "QgsColorRampShader.Type.Interpolated", "QgsColorRampShader.Interpolated"
)
_WRITER_OK = _enum_first(
    "Qgis.VectorExportResult.Success", "QgsVectorFileWriter.WriterError.NoError", "QgsVectorFileWriter.NoError"
)
_WRITER_OVERWRITE_FILE = _enum_first(
    "QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteFile", "QgsVectorFileWriter.CreateOrOverwriteFile"
)
_EXPORT_OK = _enum_first("QgsLayoutExporter.ExportResult.Success", "QgsLayoutExporter.Success")
_PARAM_FLAG_OPTIONAL = _enum_first(
    "Qgis.ProcessingParameterFlag.Optional",
    "QgsProcessingParameterDefinition.Flag.FlagOptional",
    "QgsProcessingParameterDefinition.FlagOptional",
)

try:
    from openai import OpenAI  # type: ignore
except Exception:
    OpenAI = None


# ============================================================================
# 2. KONSTANTA KONFIGURASI, TEMA, DAN PRESET PROVIDER AI
# ============================================================================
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


# ============================================================================
# 3. FUNGSI BANTU TAMPILAN (TEMA & FONT) SERTA PENGECUALIAN KHUSUS
# ============================================================================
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


# API key disimpan terenkripsi melalui QgsAuthManager, bukan QgsSettings.
_AUTH_SECRET_PREFIX = "GeoAsistenAI/provider_api_key/"
_AUTH_REF_PREFIX = "GeoAsistenAI/provider_api_key_ref/"
_LEGACY_API_KEY_SETTING = "GeoAsistenAI/api_key"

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


def detect_effective_theme(theme_mode: str, widget: Optional[QWidget] = None) -> str:
    mode = normalize_theme_mode(theme_mode)
    if mode in ("light", "dark"):
        return mode
    try:
        candidates = []
        if widget is not None:
            candidates.append(widget)
            try:
                win = widget.window()
                if win is not None and win not in candidates:
                    candidates.append(win)
            except Exception:
                pass
        app = QApplication.instance()
        if app is not None and app not in candidates:
            candidates.append(app)

        for target in candidates:
            if target is not None and hasattr(target, "palette"):
                pal = target.palette()
                win_col = pal.color(QtGui.QPalette.ColorRole.Window)
                if win_col.isValid():
                    return "dark" if win_col.lightness() < 128 else "light"
    except Exception:
        pass
    return "light"


def build_dock_stylesheet(theme_mode: str, font_size: int, widget: Optional[QWidget] = None) -> str:
    eff = detect_effective_theme(theme_mode, widget=widget)
    fs = normalize_font_size(font_size)
    if eff == "dark":
        return f"""
        QDockWidget {{
            background-color: #181c23;
            color: #f8fafc;
            font-size: {fs}pt;
        }}
        QDockWidget::title {{
            background-color: #202733;
            color: #f8fafc;
            text-align: left;
            padding: 5px 8px;
            border: 1px solid #333d4f;
            border-radius: 3px;
            font-weight: bold;
        }}
        QWidget {{
            background-color: #181c23;
            color: #e6ecf5;
            font-size: {fs}pt;
        }}
        QPlainTextEdit {{
            background-color: #202630;
            color: #eef3fa;
            border: 1px solid #363f50;
            border-radius: 6px;
            padding: 6px 8px;
            font-size: {fs}pt;
            selection-background-color: #3b6fd8;
            selection-color: #ffffff;
        }}
        QLineEdit, QComboBox, QSpinBox {{
            background-color: #222833;
            color: #eef3fa;
            border: 1px solid #3a4457;
            border-radius: 5px;
            padding: 4px 6px;
            font-size: {fs}pt;
        }}
        QComboBox QAbstractItemView {{
            background-color: #222833;
            color: #eef3fa;
            border: 1px solid #3a4457;
            selection-background-color: #355ea8;
            selection-color: #ffffff;
        }}
        QPlainTextEdit:focus, QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{
            border: 1px solid #6394ff;
        }}
        QPushButton, QToolButton {{
            background-color: #2a313e;
            color: #eef3fa;
            border: 1px solid #434d61;
            border-radius: 5px;
            padding: 5px 10px;
            font-size: {fs}pt;
        }}
        QPushButton:hover, QToolButton:hover {{
            background-color: #353e4f;
            border-color: #56637d;
        }}
        QPushButton:pressed, QToolButton:pressed {{
            background-color: #1e242e;
        }}
        QPushButton:disabled, QToolButton:disabled {{
            background-color: #1e232c;
            color: #778196;
            border-color: #2d3544;
        }}
        QLabel {{
            background-color: transparent;
            color: #cbd5e4;
            font-size: {fs}pt;
        }}
        QScrollBar:vertical {{
            background: #1b2028;
            width: 10px;
            margin: 0px;
            border-radius: 5px;
        }}
        QScrollBar::handle:vertical {{
            background: #3d4759;
            min-height: 24px;
            border-radius: 5px;
        }}
        QScrollBar::handle:vertical:hover {{
            background: #525f78;
        }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
            height: 0px;
        }}
        """
    return f"""
    QDockWidget, QWidget {{
        background-color: #f7f9fc;
        color: #1b222c;
        font-size: {fs}pt;
    }}
    QDockWidget::title {{
        background-color: #e9eef5;
        color: #111827;
        padding: 5px 8px;
        border-bottom: 1px solid #cbd5e1;
        font-weight: bold;
    }}
    QPlainTextEdit {{
        background-color: #ffffff;
        color: #1b222c;
        border: 1px solid #cbd5e1;
        border-radius: 6px;
        padding: 6px 8px;
        font-size: {fs}pt;
    }}
    QLineEdit, QComboBox, QSpinBox {{
        background-color: #ffffff;
        color: #1b222c;
        border: 1px solid #cbd5e1;
        border-radius: 5px;
        padding: 4px 6px;
        font-size: {fs}pt;
    }}
    QComboBox QAbstractItemView {{
        background-color: #ffffff;
        color: #1b222c;
        border: 1px solid #cbd5e1;
        selection-background-color: #dbeafe;
        selection-color: #1e3a8a;
    }}
    QPlainTextEdit:focus, QLineEdit:focus, QComboBox:focus, QSpinBox:focus {{
        border: 1px solid #2563eb;
    }}
    QPushButton, QToolButton {{
        background-color: #ffffff;
        color: #1b222c;
        border: 1px solid #cbd5e1;
        border-radius: 5px;
        padding: 5px 10px;
        font-size: {fs}pt;
    }}
    QPushButton:hover, QToolButton:hover {{
        background-color: #eef2f7;
    }}
    QPushButton:disabled, QToolButton:disabled {{
        background-color: #f1f5f9;
        color: #94a3b8;
        border-color: #e2e8f0;
    }}
    QLabel {{
        background-color: transparent;
        color: #334155;
        font-size: {fs}pt;
    }}
    """


class UserCancelledError(Exception):
    """Dilemparkan ketika pengguna membatalkan operasi atau konfirmasi."""


class AgentWorkspaceState:
    """Ringkasan workspace terstruktur, diadaptasi dari pola AgenticGIS AgentState.

    Registry ini hanya menyimpan metadata ringkas, bukan objek PyQGIS, sehingga
    aman dimasukkan ke konteks AI dan tetap terpisah dari session artifacts.
    """
    def __init__(self):
        self.layers: Dict[str, Dict[str, Any]] = {}
        self.processing_history: List[Dict[str, Any]] = []
        self.analysis_results: Dict[str, Dict[str, Any]] = {}
        self.errors: List[str] = []

    def sync_project(self) -> None:
        current = {}
        for lyr in QgsProject.instance().mapLayers().values():
            try:
                if not lyr or not lyr.isValid():
                    continue
                lid = str(lyr.id())
                item = {
                    "id": lid,
                    "name": str(lyr.name()),
                    "type": "vector" if lyr.type() == _LAYER_VECTOR else ("raster" if lyr.type() == _LAYER_RASTER else "other"),
                    "crs": lyr.crs().authid() if lyr.crs() and lyr.crs().isValid() else "INVALID",
                    "source": str(lyr.source())[:300],
                }
                if lyr.type() == _LAYER_VECTOR:
                    item["feature_count"] = int(lyr.featureCount())
                    item["fields"] = [f.name() for f in list(lyr.fields())[:30]]
                current[lid] = item
            except Exception:
                continue
        removed = set(self.layers) - set(current)
        for lid in removed:
            self.analysis_results.pop(lid, None)
        self.layers = current

    def record_processing(
        self,
        alg_id: str,
        params: Dict[str, Any],
        output_ids=None,
        success=True,
        error=None,
        elapsed_ms=None,
    ) -> None:
        self.processing_history.append({
            "alg_id": str(alg_id),
            "params": {str(k): str(v)[:160] for k, v in (params or {}).items()},
            "output_ids": list(output_ids or []),
            "success": bool(success),
            "error": str(error)[:500] if error else None,
            "elapsed_ms": elapsed_ms,
        })
        self.processing_history = self.processing_history[-20:]
        if error:
            self.errors.append(str(error)[:500])
            self.errors = self.errors[-10:]

    def record_analysis(self, layer_id: str, analysis_type: str, **details) -> None:
        entry = self.analysis_results.setdefault(str(layer_id), {"layer_id": str(layer_id)})
        entry["analysis_type"] = str(analysis_type)
        entry.update(_sanitize_for_json(details))

    def to_prompt_section(self, max_chars: int = 6000) -> str:
        """Bangun konteks ringkas dengan prioritas data terbaru; jangan memotong JSON/baris di tengah."""
        budget = max(1200, int(max_chars))
        header = ["## Workspace State (AgenticGIS-inspired)", f"Jumlah layer proyek: {len(self.layers)}"]
        layer_lines = []
        # Nama/id/tipe/CRS lebih penting daripada daftar atribut yang panjang.
        for item in sorted(self.layers.values(), key=lambda x: (x.get("name", "").lower(), x.get("id", ""))):
            line = f"- {item.get('name')} [id={item.get('id')}, {item.get('type')}, CRS={item.get('crs')}"
            if item.get("feature_count") is not None:
                line += f", fitur={item['feature_count']}"
            line += "]"
            fields = item.get("fields") or []
            if fields:
                line += " fields=" + ", ".join(str(x) for x in fields[:8])
                if len(fields) > 8:
                    line += f" (+{len(fields)-8} atribut)"
            layer_lines.append(line)
        sections = ["\n".join(header + (["Layers:"] + layer_lines if layer_lines else ["Layers: none"]))]
        if self.processing_history:
            recent = []
            for item in self.processing_history[-6:]:
                alg_name = item.get("alg_id") or item.get("algorithm_id") or "unknown"
                ok_flag = item.get("success") if "success" in item else (item.get("status") == "success")
                outs = item.get("output_ids") if "output_ids" in item else item.get("outputs", [])
                recent.append(f"- {alg_name} success={ok_flag} outputs={str(outs)[:180]}")
                if item.get("error"):
                    recent.append(f"  error={str(item['error'])[:160]}")
            sections.append("Recent Processing (maks. 6):\n" + "\n".join(recent))
        if self.errors:
            sections.append("Recent errors:\n" + "\n".join(f"- {e[:180]}" for e in self.errors[-4:]))
        # Sisihkan ruang untuk riwayat/error yang paling baru; layer dipadatkan bila perlu.
        raw = "\n\n".join(sections)
        if len(raw) <= budget:
            return raw
        tail_sections = sections[1:]
        tail = "\n\n".join(tail_sections)
        layer_budget = max(300, budget - len(tail) - 80)
        first = sections[0]
        if len(first) > layer_budget:
            kept = []
            used = len("\n".join(header + ["Layers:"]))
            for line in layer_lines:
                if used + len(line) + 1 > layer_budget:
                    break
                kept.append(line); used += len(line) + 1
            omitted = max(0, len(layer_lines) - len(kept))
            first = "\n".join(header + (["Layers:"] + kept if kept else ["Layers: (metadata diringkas)"]))
            if omitted:
                first += f"\n- ... {omitted} layer lain tidak dimasukkan karena batas konteks"
        result = "\n\n".join([first] + tail_sections)
        if len(result) > budget:
            # Potong hanya bagian tertua dari riwayat, bukan metadata layer inti.
            result = result[:budget-3].rsplit("\n", 1)[0] + "..."
        return result


# ============================================================================
# 4. HELPER ENUM QGIS, SANITASI & VALIDASI ALGORITMA PROCESSING
# ============================================================================
def _resolve_qgis_enum(new_path, old_owner, old_name):
    """Ambil enum QGIS gaya baru (Qgis.X.Y, QGIS >= 3.30) atau gaya lama (QgsUnitTypes.Z)."""
    try:
        obj = Qgis
        for part in new_path.split("."):
            obj = getattr(obj, part)
        return obj
    except Exception:
        return getattr(old_owner, old_name, None)


_DIST_METERS = _resolve_qgis_enum("DistanceUnit.Meters", QgsUnitTypes, "DistanceMeters")
_DIST_DEGREES = _resolve_qgis_enum("DistanceUnit.Degrees", QgsUnitTypes, "DistanceDegrees")
_LAYOUT_MM = _resolve_qgis_enum("LayoutUnit.Millimeters", QgsUnitTypes, "LayoutMillimeters")


def _format_duration(seconds: float) -> str:
    sec = max(0.0, float(seconds or 0.0))
    if sec < 60.0:
        return f"{sec:.1f} dtk"
    mins = int(sec // 60)
    rem = sec - (mins * 60)
    return f"{mins} mnt {rem:.1f} dtk"


def _mask_sensitive_text(text: str, secret: str = "") -> str:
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


_THINK_BLOCK_RE = re.compile(
    r"<(think|thinking|thought|reasoning|reflection)\b[^>]*>.*?</\1\s*>",
    re.IGNORECASE | re.DOTALL,
)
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
    except Exception:
        pass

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
    except Exception:
        pass
    pos = cleaned.find("{")
    tries = 0
    while pos != -1 and tries < 40:
        tries += 1
        try:
            obj, _ = decoder.raw_decode(cleaned[pos:])
            if isinstance(obj, dict):
                return True
        except Exception:
            pass
        pos = cleaned.find("{", pos + 1)
    return False


def _get_param_type_name(param_def: Any) -> str:
    """Mengambil nama tipe parameter Processing secara aman lintas versi PyQGIS."""
    try:
        if hasattr(param_def, "type") and callable(param_def.type):
            return str(param_def.type() or "").lower()
    except Exception:
        pass
    try:
        if hasattr(param_def, "typeName") and callable(param_def.typeName):
            return str(param_def.typeName() or "").lower()
    except Exception:
        pass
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
        except Exception:
            pass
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
            except Exception:
                pass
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
            except Exception:
                pass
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
    except Exception:
        pass

    return {
        "id": alg_id,
        "display_name": display_name,
        "parameter_count": len(param_entries),
        "parameters": param_entries,
    }


def require_user_confirmation(confirm_bridge: Any, message: str) -> bool:
    """Fail-closed: tindakan destruktif tidak boleh lolos tanpa jembatan konfirmasi."""
    if confirm_bridge is None or not callable(getattr(confirm_bridge, "ask", None)):
        return False
    try:
        return bool(confirm_bridge.ask(str(message)))
    except Exception:
        return False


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


def read_limited_response(response: Any, max_bytes: int = 20 * 1024 * 1024) -> bytes:
    """Membaca respons HTTP dengan batas byte, termasuk jika Content-Length tidak tersedia."""
    headers = getattr(response, "headers", {})
    try:
        length = headers.get("Content-Length") if headers is not None else None
        if length is not None and int(length) > max_bytes:
            raise RuntimeError(f"Respons server melebihi batas {max_bytes} byte.")
    except (TypeError, ValueError):
        pass
    data = response.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise RuntimeError(f"Respons server melebihi batas {max_bytes} byte.")
    return data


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
            except Exception:
                pass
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
                except Exception:
                    pass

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


# ============================================================================
# 5. JEMBATAN KONFIRMASI AKSI DESTRUKTIF LINTAS THREAD (UI <-> WORKER)
# ============================================================================
class ConfirmationBridge(QObject):
    """Menjembatani permintaan konfirmasi aksi destruktif dari thread worker ke main thread UI."""

    confirm_requested = pyqtSignal(str, object)

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self._lock = threading.Lock()
        self._event = threading.Event()
        self._answer = False
        self._cancelled = False
        self._stop_event: Optional[threading.Event] = None
        self.confirm_requested.connect(self._on_confirm_requested, Qt.ConnectionType.QueuedConnection)

    def set_stop_event(self, stop_event: Optional[threading.Event]) -> None:
        with self._lock:
            self._stop_event = stop_event

    def _is_stopped_safe(self) -> bool:
        with self._lock:
            ev = self._stop_event
        return bool(ev is not None and ev.is_set())

    def _safe_parent_window(self) -> Optional[QWidget]:
        try:
            if iface is not None:
                return iface.mainWindow()
        except Exception:
            pass
        return None

    def _on_confirm_requested(self, message: str, holder: object) -> None:
        try:
            parent_win = self._safe_parent_window()
            reply = QMessageBox.question(
                parent_win,
                "Konfirmasi Aksi GeoAsisten AI by Wasgeo",
                message,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            allowed = reply == QMessageBox.StandardButton.Yes
        except Exception:
            allowed = False

        if isinstance(holder, dict):
            holder["allowed"] = allowed
            holder["done"] = True
        with self._lock:
            self._answer = allowed
            self._event.set()

    def ask(self, message: str) -> bool:
        if self._is_stopped_safe():
            raise UserCancelledError("Proses dihentikan oleh pengguna.")

        app = QApplication.instance()
        if app is not None and QThread.currentThread() == app.thread():
            parent_win = self._safe_parent_window()
            reply = QMessageBox.question(
                parent_win,
                "Konfirmasi Aksi GeoAsisten AI by Wasgeo",
                message,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                raise UserCancelledError("Aksi dibatalkan oleh pengguna.")
            return True

        holder: Dict[str, Any] = {"allowed": False, "done": False}
        with self._lock:
            self._event.clear()
            self._answer = False
            self._cancelled = False

        self.confirm_requested.emit(message, holder)

        while not holder["done"]:
            if self._is_stopped_safe():
                with self._lock:
                    self._cancelled = True
                raise UserCancelledError("Proses dihentikan oleh pengguna.")
            if self._event.wait(timeout=0.1):
                break

        if self._cancelled or self._is_stopped_safe():
            raise UserCancelledError("Proses dibatalkan oleh pengguna.")

        with self._lock:
            if not self._answer:
                raise UserCancelledError("Aksi dibatalkan oleh pengguna.")
            return True


# ============================================================================
# 6. PEMBACAAN METADATA VEKTOR/RASTER & KONTEKS PROYEK QGIS AKTIF
# ============================================================================
def _get_vector_field_types(layer: QgsVectorLayer, max_fields: int = 24) -> Dict[str, str]:
    """Mengambil pemetaan nama kolom ke tipe data atribut pada layer vektor."""
    field_types: Dict[str, str] = {}
    try:
        for f in list(layer.fields())[:max_fields]:
            fname = str(f.name() or "").strip()
            if not fname:
                continue
            tname = str(f.typeName() or "").strip() or "Unknown"
            if hasattr(f, "isNumeric") and f.isNumeric():
                field_types[fname] = f"{tname} (numeric)"
            else:
                field_types[fname] = tname
    except Exception:
        pass
    return field_types


def _get_vector_field_samples(layer: QgsVectorLayer, max_fields: int = 8, max_unique: int = 6) -> Dict[str, List[Any]]:
    """Mengambil sampel nilai unik per kolom atribut pada layer vektor secara hemat memori."""
    samples: Dict[str, List[Any]] = {}
    try:
        fields = [f.name() for f in layer.fields()][:max_fields]
        if not fields:
            return samples
        uniques: Dict[str, List[Any]] = {fn: [] for fn in fields}
        seen_by_field: Dict[str, set] = {fn: set() for fn in fields}
        req = QgsFeatureRequest()
        req.setLimit(200)
        for feat in layer.getFeatures(req):
            for fn in fields:
                if len(uniques[fn]) >= max_unique:
                    continue
                try:
                    val = feat[fn]
                except Exception:
                    val = None
                if val is None or isinstance(val, type(None)):
                    continue
                sval = str(val)
                if len(sval) > 80:
                    sval = sval[:77] + "..."
                    val = sval
                if sval not in seen_by_field[fn]:
                    seen_by_field[fn].add(sval)
                    uniques[fn].append(val)
            if all(len(uniques[fn]) >= max_unique for fn in fields):
                break
        for fn in fields:
            samples[fn] = uniques[fn]
    except Exception:
        pass
    return samples


def _format_crs_map_units(crs: Any) -> str:
    """Mengubah enum satuan CRS menjadi label yang mudah dibaca."""
    if crs is None or not crs.isValid():
        return "Unknown"
    try:
        unit_text = str(QgsUnitTypes.toString(crs.mapUnits()))
        if unit_text.lower() in ("meters", "metres", "meter"):
            return "meter"
        if unit_text.lower() in ("degrees", "degree"):
            return "degree"
        return unit_text
    except Exception:
        # Fallback untuk QGIS yang tidak menyediakan konversi string pada enum.
        try:
            unit = crs.mapUnits()
            if unit == _DIST_METERS:
                return "meter"
            if unit == _DIST_DEGREES:
                return "degree"
        except Exception:
            pass
        return str(crs.mapUnits())


def _get_raster_metadata(layer: QgsRasterLayer) -> Dict[str, Any]:
    """Mengambil metadata penting raster/DEM termasuk resolusi, NoData, dan rentang nilai band 1."""
    meta: Dict[str, Any] = {
        "width": None,
        "height": None,
        "band_count": None,
        "pixel_size_x": None,
        "pixel_size_y": None,
        "nodata_band_1": None,
        "nodata_by_band": {},
        "data_type_by_band": {},
        "min_band_1": None,
        "max_band_1": None,
        "elevation_range": None,
    }
    try:
        meta["width"] = layer.width()
        meta["height"] = layer.height()
        meta["band_count"] = layer.bandCount()
        meta["pixel_size_x"] = round(float(layer.rasterUnitsPerPixelX()), 8)
        meta["pixel_size_y"] = round(float(layer.rasterUnitsPerPixelY()), 8)
        dp = layer.dataProvider()
        if dp is not None and layer.bandCount() >= 1:
            for band in range(1, int(layer.bandCount()) + 1):
                try:
                    has_nodata = dp.sourceHasNoDataValue(band) if hasattr(dp, "sourceHasNoDataValue") else None
                    nodata = dp.sourceNoDataValue(band)
                    meta["nodata_by_band"][str(band)] = nodata if has_nodata is not False else None
                    if band == 1:
                        meta["nodata_band_1"] = meta["nodata_by_band"][str(band)]
                except Exception:
                    meta["nodata_by_band"][str(band)] = None
                try:
                    data_type_code = int(dp.dataType(band))
                    # Kode QgsRasterDataProvider pada QGIS 3.x.
                    data_type_names = {
                        0: "Unknown",
                        1: "Byte",
                        2: "UInt16",
                        3: "Int16",
                        4: "UInt32",
                        5: "Int32",
                        6: "Float32",
                        7: "Float64",
                        8: "CInt16",
                        9: "CInt32",
                        10: "CFloat32",
                        11: "CFloat64",
                    }
                    meta["data_type_by_band"][str(band)] = data_type_names.get(
                        data_type_code, f"Unknown ({data_type_code})"
                    )
                except Exception:
                    meta["data_type_by_band"][str(band)] = "Unknown"
            try:
                stats = dp.bandStatistics(
                    1,
                    _STAT_MIN | _STAT_MAX,
                    layer.extent(),
                    0,
                )
                min_v = getattr(stats, "minimumValue", None)
                max_v = getattr(stats, "maximumValue", None)
                if min_v is not None and max_v is not None:
                    meta["min_band_1"] = round(float(min_v), 4)
                    meta["max_band_1"] = round(float(max_v), 4)
                    meta["elevation_range"] = round(float(max_v) - float(min_v), 4)
            except Exception:
                pass
    except Exception:
        pass
    return meta


def get_qgis_project_context(active_artifacts: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Mengambil ringkasan lengkap dan segar dari proyek QGIS aktif."""
    project = QgsProject.instance()
    layers_info: List[Dict[str, Any]] = []
    active_layer_name = None

    try:
        if iface is not None and iface.activeLayer() is not None:
            active_layer_name = iface.activeLayer().name()
    except Exception:
        active_layer_name = None

    for lyr in project.mapLayers().values():
        crs = lyr.crs()
        crs_auth = crs.authid() if crs and crs.isValid() else "INVALID"
        is_geo = bool(crs.isGeographic()) if crs and crs.isValid() else False
        ext = lyr.extent()
        ext_dict = None
        if ext is not None and not ext.isEmpty():
            ext_dict = {
                "xmin": round(ext.xMinimum(), 6),
                "ymin": round(ext.yMinimum(), 6),
                "xmax": round(ext.xMaximum(), 6),
                "ymax": round(ext.yMaximum(), 6),
            }

        item: Dict[str, Any] = {
            "id": lyr.id(),
            "name": lyr.name(),
            "valid": bool(lyr.isValid()),
            "crs": crs_auth,
            "is_geographic": is_geo,
            "extent": ext_dict,
        }

        if lyr.type() == _LAYER_VECTOR:
            item["type"] = "vector"
            try:
                item["geometry_type"] = QgsWkbTypes.displayString(lyr.wkbType())
            except Exception:
                item["geometry_type"] = "Vector"
            try:
                item["feature_count"] = lyr.featureCount()
                item["selected_count"] = lyr.selectedFeatureCount()
            except Exception:
                item["feature_count"] = None
            try:
                item["fields"] = [f.name() for f in lyr.fields()]
            except Exception:
                item["fields"] = []
            item["field_types"] = _get_vector_field_types(lyr)
            item["field_samples"] = _get_vector_field_samples(lyr)
        elif lyr.type() == _LAYER_RASTER:
            item["type"] = "raster"
            item["raster_info"] = _get_raster_metadata(lyr)
        else:
            item["type"] = str(lyr.type())

        layers_info.append(item)

    artifact_keys = [
        str(k) for k in active_artifacts.keys() if not str(k).startswith("_")
    ] if isinstance(active_artifacts, dict) else []

    proj_crs_auth = "INVALID"
    try:
        pcrs = project.crs()
        if pcrs and pcrs.isValid():
            proj_crs_auth = pcrs.authid()
    except Exception:
        proj_crs_auth = "INVALID"

    proj_title = "Untitled"
    try:
        proj_title = project.title() or "Untitled"
    except Exception:
        proj_title = "Untitled"

    return {
        "qgis_connected": bool(project is not None),
        "project_title": proj_title,
        "project_crs": proj_crs_auth,
        "active_layer": active_layer_name,
        "layer_count": len(layers_info),
        "layers": layers_info,
        "session_artifacts": artifact_keys,
    }


def _resolve_layer_obj(
    layer_or_name: Any,
    artifacts: Optional[Dict[str, Any]] = None,
    exact_name: bool = True,
) -> Any:
    """Menyelesaikan objek/artifact/nama layer; pencarian sebagian hanya untuk referensi non-eksplisit."""
    if layer_or_name is None:
        return None
    if hasattr(layer_or_name, "isValid") and hasattr(layer_or_name, "name"):
        return layer_or_name
    if isinstance(layer_or_name, str):
        key = layer_or_name.strip()
        if not key:
            return None
        if isinstance(artifacts, dict):
            if key in artifacts and hasattr(artifacts[key], "isValid"):
                return artifacts[key]
            low_key = key.casefold()
            for a_key, a_val in reversed(list(artifacts.items())):
                if str(a_key).strip().casefold() == low_key and hasattr(a_val, "isValid"):
                    return a_val
        proj = QgsProject.instance()
        matches = proj.mapLayersByName(key) if hasattr(proj, "mapLayersByName") else []
        if matches:
            return matches[0]
        all_layers = list(proj.mapLayers().values()) if hasattr(proj, "mapLayers") else []
        lower_key = key.casefold()
        for lyr in all_layers:
            if str(lyr.name()).casefold() == lower_key:
                return lyr
        if not exact_name:
            for lyr in all_layers:
                if str(lyr.name()).casefold().startswith(lower_key):
                    return lyr
            for lyr in all_layers:
                if lower_key in str(lyr.name()).casefold():
                    return lyr
        return None
    return layer_or_name


# ============================================================================
# 7. TOOL REGISTRY & HELPER GEOSPASIAL UNTUK EKSEKUSI AGENT
# ============================================================================
def build_agent_tools(
    confirm_bridge: Optional[ConfirmationBridge] = None,
    stop_event: Optional[threading.Event] = None,
    artifacts: Optional[Dict[str, Any]] = None,
    step_log: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Membangun kamus tool geospasial terstruktur yang boleh dipanggil agent."""
    if artifacts is None:
        artifacts = {}
    if step_log is None:
        step_log = []

    def _check_stop() -> None:
        if stop_event is not None and stop_event.is_set():
            raise UserCancelledError("Eksekusi dihentikan oleh pengguna.")

    def _log_step(msg: str) -> None:
        entry = f"[Step {len(step_log) + 1}] {msg}"
        step_log.append(entry)

    def set_artifact(name: str, value: Any) -> Any:
        _check_stop()
        artifacts[str(name)] = value
        desc = value.name() if hasattr(value, "name") and callable(value.name) else str(type(value).__name__)
        _log_step(f"Artifact '{name}' disimpan ({desc}).")
        return value

    def get_artifact(name: str, default: Any = None) -> Any:
        _check_stop()
        return artifacts.get(str(name), default)

    def resolve_target_layer(explicit_ref: Any = None) -> Any:
        """Menyelesaikan layer target dengan prioritas: eksplisit -> artifact terbaru -> layer aktif -> layer pertama."""
        _check_stop()
        if explicit_ref is not None:
            # Rujukan eksplisit harus cocok persis; jangan diam-diam memakai layer aktif/layer lain.
            return _resolve_layer_obj(explicit_ref, artifacts, exact_name=True)

        for key in reversed(list(artifacts.keys())):
            val = artifacts[key]
            if hasattr(val, "isValid") and callable(val.isValid) and val.isValid():
                return val

        try:
            if iface is not None and iface.activeLayer() is not None:
                act = iface.activeLayer()
                if act.isValid():
                    return act
        except Exception:
            pass

        for lyr in QgsProject.instance().mapLayers().values():
            if lyr.isValid():
                return lyr
        return None

    def format_layer_info(layer_or_name: Any = None) -> str:
        """Mengembalikan ringkasan detail metadata layer vektor/raster secara jelas."""
        _check_stop()
        lyr = resolve_target_layer(layer_or_name) if layer_or_name is not None else resolve_target_layer(None)
        if lyr is None or not getattr(lyr, "isValid", lambda: False)():
            return f"Layer '{layer_or_name or 'target'}' tidak ditemukan atau tidak valid."

        crs = lyr.crs() if hasattr(lyr, "crs") else None
        crs_auth = crs.authid() if crs and crs.isValid() else "INVALID"
        crs_desc = crs.description() if crs and crs.isValid() else "-"
        ext = lyr.extent() if hasattr(lyr, "extent") else None
        ext_str = (
            f"[{round(ext.xMinimum(), 6)}, {round(ext.yMinimum(), 6)}, {round(ext.xMaximum(), 6)}, {round(ext.yMaximum(), 6)}]"
            if ext is not None and hasattr(ext, "isNull") and not ext.isNull()
            else "-"
        )
        src_str = lyr.source() if hasattr(lyr, "source") else "-"

        lines = [
            f"Informasi Layer '{lyr.name()}':",
            f"- Valid: {bool(lyr.isValid())}",
            f"- CRS: {crs_auth} ({crs_desc})",
            f"- Satuan koordinat: {_format_crs_map_units(crs)}",
            f"- Extent: {ext_str}",
        ]

        if hasattr(lyr, "type") and lyr.type() == _LAYER_VECTOR:
            geom_str = QgsWkbTypes.displayString(lyr.wkbType()) if hasattr(lyr, "wkbType") else "Vector"
            fc = lyr.featureCount() if hasattr(lyr, "featureCount") else 0
            sc = lyr.selectedFeatureCount() if hasattr(lyr, "selectedFeatureCount") else 0
            f_list = [f"{f.name()} ({f.typeName()})" for f in lyr.fields()] if hasattr(lyr, "fields") else []
            f_preview = ", ".join(f_list[:12]) + (" ..." if len(f_list) > 12 else "")
            lines.insert(1, f"- Tipe: Vector ({geom_str})")
            lines.append(f"- Jumlah Fitur: {fc} (terpilih: {sc})")
            lines.append(f"- Kolom Atribut ({len(f_list)}): {f_preview or '-'}")
        elif hasattr(lyr, "type") and lyr.type() == _LAYER_RASTER:
            rmeta = _get_raster_metadata(lyr)
            lines.insert(1, "- Tipe: Raster")
            lines.append(
                f"- Dimensi: {rmeta.get('width')} x {rmeta.get('height')} px "
                f"({rmeta.get('band_count')} band), piksel: {rmeta.get('pixel_size_x')} x {rmeta.get('pixel_size_y')}"
            )
            lines.append(f"- Tipe data per band: {rmeta.get('data_type_by_band') or '-'}")
            lines.append(f"- NoData per band: {rmeta.get('nodata_by_band') or '-'}")
            if rmeta.get("min_band_1") is not None and rmeta.get("max_band_1") is not None:
                lines.append(
                    f"- Nilai Band 1: min={rmeta.get('min_band_1')}, max={rmeta.get('max_band_1')}, rentang={rmeta.get('elevation_range')}"
                )
        else:
            lines.insert(1, f"- Tipe: {getattr(lyr, 'type', '-')}")

        lines.append(f"- Sumber: {src_str}")
        return "\n".join(lines)

    def tool_inspect_layer(layer_name: Optional[str] = None) -> Dict[str, Any]:
        """Memeriksa metadata detail layer dan mencetak ringkasannya sekali saja per layer pada giliran ini."""
        _check_stop()
        lyr = resolve_target_layer(layer_name)
        if lyr is None or not getattr(lyr, "isValid", lambda: False)():
            raise RuntimeError(f"Layer '{layer_name or 'target'}' tidak ditemukan atau tidak valid.")
        if lyr.type() == _LAYER_RASTER and not isinstance(lyr, QgsRasterLayer):
            raise RuntimeError(f"Layer '{lyr.name()}' terdeteksi sebagai raster tetapi bukan QgsRasterLayer yang valid.")
        if lyr.type() == _LAYER_VECTOR and not isinstance(lyr, QgsVectorLayer):
            raise RuntimeError(f"Layer '{lyr.name()}' terdeteksi sebagai vektor tetapi bukan QgsVectorLayer yang valid.")
        summary_text = format_layer_info(lyr)
        inspected_key = f"_inspected_summary:{lyr.name()}"
        already_printed = artifacts.get(inspected_key) == summary_text
        if not already_printed:
            artifacts[inspected_key] = summary_text
            QgsMessageLog.logMessage(
                summary_text,
                "GeoAsisten AI",
                Qgis.MessageLevel.Info,
                False,
            )
            _log_step(f"Detail layer '{lyr.name()}' diperiksa dan dicetak.")
        crs_obj = lyr.crs() if hasattr(lyr, "crs") else None
        crs_valid = bool(crs_obj and crs_obj.isValid())
        result: Dict[str, Any] = {
            "name": lyr.name(),
            "valid": bool(lyr.isValid()),
            "layer_type": "raster" if isinstance(lyr, QgsRasterLayer) else (
                "vector" if isinstance(lyr, QgsVectorLayer) else "unknown"
            ),
            "crs": crs_obj.authid() if crs_valid else "INVALID",
            "crs_valid": crs_valid,
            "map_units": _format_crs_map_units(crs_obj),
            "is_geographic": bool(crs_obj.isGeographic()) if crs_valid else None,
            "already_printed": already_printed,
            "summary": summary_text,
        }
        if isinstance(lyr, QgsVectorLayer):
            result.update({
                "geometry_type": QgsWkbTypes.displayString(lyr.wkbType()),
                "feature_count": int(lyr.featureCount()),
            })
        elif isinstance(lyr, QgsRasterLayer):
            result.update(_get_raster_metadata(lyr))
        return result

    def tool_get_active_layer() -> Dict[str, Any]:
        """Membaca layer aktif QGIS secara read-only tanpa mencari, memuat, atau mengubah layer."""
        _check_stop()
        try:
            lyr = iface.activeLayer() if iface is not None else None
        except Exception as exc:
            raise RuntimeError(f"Tidak dapat membaca layer aktif QGIS: {exc}")

        if lyr is None:
            return {"success": False, "active": False, "message": "Tidak ada layer aktif di QGIS."}
        if not lyr.isValid():
            return {
                "success": False,
                "active": True,
                "name": str(lyr.name()),
                "valid": False,
                "message": f"Layer aktif '{lyr.name()}' tidak valid.",
            }

        layer_type = "vektor" if lyr.type() == _LAYER_VECTOR else (
            "raster" if lyr.type() == _LAYER_RASTER else "lainnya"
        )
        result: Dict[str, Any] = {
            "success": True,
            "active": True,
            "name": str(lyr.name()),
            "valid": True,
            "type": layer_type,
            "crs": lyr.crs().authid() if lyr.crs() and lyr.crs().isValid() else "INVALID",
            "source": str(lyr.source()),
        }
        if lyr.type() == _LAYER_VECTOR:
            result["geometry"] = QgsWkbTypes.displayString(lyr.wkbType())
            result["feature_count"] = int(lyr.featureCount())
        _log_step(f"Layer aktif '{lyr.name()}' diperiksa (read-only).")
        return result

    def tool_inspect_algorithm(alg_id: str) -> Dict[str, Any]:
        """Membaca definisi seluruh parameter (termasuk tipe, default, wajib/opsional, dan enum) algoritma QGIS."""
        _check_stop()
        info = inspect_processing_algorithm(alg_id)
        _log_step(f"Parameter algoritma '{alg_id}' diperiksa ({info.get('parameter_count', 0)} parameter).")
        return info

    def tool_list_processing_providers(include_disabled: bool = False) -> List[Dict[str, Any]]:
        """Daftar provider Processing QGIS beserta status dan jumlah algoritmanya."""
        _check_stop()
        registry = QgsApplication.processingRegistry()
        result = []
        for provider in registry.providers():
            try:
                enabled = bool(provider.isActive())
            except Exception:
                enabled = True
            if not include_disabled and not enabled:
                continue
            try:
                algorithms = provider.algorithms()
            except Exception:
                algorithms = []
            result.append({
                "id": str(provider.id()),
                "name": str(provider.name()),
                "active": enabled,
                "algorithm_count": len(algorithms),
            })
        result.sort(key=lambda item: item["id"].lower())
        _log_step(f"Inventaris provider Processing: {len(result)} provider.")
        return result

    def tool_discover_algorithms(
        query: str = "",
        provider_id: str = "",
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        """Menemukan algoritma Processing; pencarian interpolasi memakai filter relevansi khusus."""
        _check_stop()
        registry = QgsApplication.processingRegistry()
        raw_query = (query or "").strip().lower()
        # Normalisasi istilah Indonesia yang lazim dipakai untuk metadata Processing berbahasa Inggris.
        q = raw_query.replace("interpolasi", "interpolation")
        pid = (provider_id or "").strip().lower()
        interpolation_intent = "interpolat" in q
        raster_intent = any(t in q.split() for t in ("raster", "dem", "permukaan"))
        rows = []
        for alg in registry.algorithms():
            _check_stop()
            try:
                aid = str(alg.id())
                provider_obj = alg.provider()
                pname = str(provider_obj.id()) if provider_obj else ""
                name = str(alg.displayName())
                group = str(alg.group()) if hasattr(alg, "group") else ""
                provider_name = str(provider_obj.name()) if provider_obj else pname
                # Pertahankan pencocokan lama untuk semua pencarian non-interpolasi.
                haystack = " ".join((aid, name, group, provider_name)).lower()
                if pid and pname.lower() != pid:
                    continue
                if interpolation_intent:
                    try:
                        help_text = str(alg.shortHelpString() or "")
                    except Exception:
                        help_text = ""
                    try:
                        tags_text = " ".join(str(x) for x in (alg.tags() or []))
                    except Exception:
                        tags_text = ""
                    interpolation_haystack = " ".join((haystack, help_text, tags_text)).lower()
                    if "interpolat" not in interpolation_haystack:
                        continue
                    if any(term in interpolation_haystack for term in
                           ("heatmap", "kernel density", "line density", "point density")):
                        continue
                    if raster_intent:
                        # Pencarian khusus interpolasi raster dibatasi pada algoritma
                        # interpolasi raster QGIS yang telah diverifikasi.
                        # Algoritma lain seperti PDAL TIN export dan interpolate point
                        # on line tidak boleh masuk ke hasil kategori ini.
                        allowed_raster_interpolation_ids = {
                            "qgis:idwinterpolation",
                            "qgis:tininterpolation",
                        }
                        if aid.lower() not in allowed_raster_interpolation_ids:
                            continue
                elif q and q not in haystack:
                    continue
                rows.append({
                    "id": aid,
                    "name": name,
                    "provider_id": pname,
                    "provider": provider_name,
                    "group": group,
                })
            except Exception:
                continue
            # Perilaku batas hasil lama tetap berlaku untuk pencarian selain interpolasi.
            if not interpolation_intent and len(rows) >= max(1, min(int(limit), 500)):
                break

        if interpolation_intent:
            rows.sort(key=lambda r: (
                0 if "interpolation" in (r["id"] + " " + r["name"]).lower() else 1,
                r["name"].lower(),
            ))
            rows = rows[:max(1, min(int(limit), 500))]
        _log_step(f"Penemuan algoritma Processing: {len(rows)} hasil (query='{query or '*'}').")
        return rows

    def tool_search_algorithms(query: str, limit: int = 50) -> List[Dict[str, Any]]:
        """Alias pencarian algoritma Processing berdasarkan kata kunci."""
        return tool_discover_algorithms(query=query, limit=limit)

    def tool_get_algorithm_history(limit: int = 30) -> List[Dict[str, Any]]:
        """Riwayat pemanggilan algoritma Processing pada sesi agent ini."""
        _check_stop()
        history = artifacts.get("_processing_algorithm_history", [])
        return list(history[-max(1, min(int(limit), 200)):])

    def _preflight_repair_vector_sources(alg: Any, safe_params: Dict[str, Any]) -> None:
        """Periksa parameter feature-source; jika geometri invalid, perbaiki salinan memory tanpa mengubah sumber."""
        if str(alg.id()).lower() == "native:fixgeometries":
            return
        try:
            definitions = list(alg.parameterDefinitions() or [])
        except Exception:
            definitions = []
        for pdef in definitions:
            _check_stop()
            pname = str(pdef.name() or "")
            if pname not in safe_params:
                continue
            value = safe_params.get(pname)
            if value in (None, ""):
                continue
            ptype = _get_param_type_name(pdef).lower()
            is_feature_source = (
                isinstance(pdef, QgsProcessingParameterFeatureSource)
                or "featuresource" in ptype
                or "feature source" in ptype
            )
            if not is_feature_source:
                continue
            layer = _resolve_layer_obj(value, artifacts)
            if layer is None or not hasattr(layer, "type") or layer.type() != _LAYER_VECTOR:
                continue
            if not layer.isValid():
                raise RuntimeError(f"Input vektor '{pname}' tidak valid.")
            invalid_count = 0
            checked = 0
            try:
                total_features = int(layer.featureCount())
            except Exception:
                total_features = -1
            scan_started = time.perf_counter()
            # Iterasi streaming: tidak menampung ID/fitur di memori. Log progres berkala
            # agar layer besar dapat dipantau dan proses tetap bisa dibatalkan.
            for feature in layer.getFeatures():
                _check_stop()
                checked += 1
                if checked == 1 or checked % 5000 == 0:
                    total_label = str(total_features) if total_features >= 0 else "?"
                    _log_step(f"Pemeriksaan geometri '{layer.name()}': {checked:,}/{total_label} fitur diperiksa; invalid={invalid_count}.")
                geom = feature.geometry()
                if geom is None or geom.isNull() or geom.isEmpty():
                    continue
                try:
                    valid = bool(geom.isGeosValid())
                except Exception as primary_exc:
                    try:
                        validation_errors = geom.validateGeometry()
                        valid = len(validation_errors) == 0
                    except Exception as fallback_exc:
                        raise RuntimeError(
                            f"Pemeriksaan geometri layer '{layer.name()}' tidak dapat diselesaikan "
                            f"pada fitur ID {feature.id()}: {primary_exc}; {fallback_exc}"
                        )
                if not valid:
                    invalid_count += 1
            scan_elapsed = time.perf_counter() - scan_started
            _log_step(
                f"Pemeriksaan geometri '{layer.name()}' selesai: {checked:,} fitur, "
                f"{invalid_count} invalid, {scan_elapsed:.1f} detik."
            )
            if invalid_count == 0:
                continue

            _log_step(
                f"Geometri input '{layer.name()}' terdeteksi tidak valid: "
                f"{invalid_count} dari {checked} fitur. Menjalankan perbaikan otomatis."
            )
            _check_stop()
            fix_result = processing.run(
                "native:fixgeometries",
                {"INPUT": layer, "METHOD": 1, "OUTPUT": "memory:"},
            )
            repaired = fix_result.get("OUTPUT") if isinstance(fix_result, dict) else None
            if isinstance(repaired, str):
                repaired = QgsVectorLayer(repaired, f"{layer.name()}_fixed", "memory")
            if repaired is None or not hasattr(repaired, "isValid") or not repaired.isValid():
                raise RuntimeError(
                    f"Perbaikan geometri otomatis untuk layer '{layer.name()}' gagal menghasilkan layer valid."
                )
            repaired_name = f"{layer.name()}_fixed"
            try:
                repaired.setName(repaired_name)
            except Exception:
                pass
            # Simpan referensi di artifacts saja; jangan menambahkan layer perantara ke proyek
            # atau mengubah daftar layer yang terlihat oleh pengguna.
            artifacts[f"geometry_fixed:{layer.name()}"] = repaired
            safe_params[pname] = repaired
            _log_step(
                f"Input '{pname}' otomatis dialihkan ke layer hasil perbaikan "
                f"'{repaired.name()}'; layer sumber '{layer.name()}' tetap dipertahankan."
            )

    def verify_output_layer(
        layer_or_name: Any,
        context_label: str = "output",
        require_non_empty: bool = False,
    ) -> Dict[str, Any]:
        """Verifikasi output. Layer vektor valid tanpa fitur dapat diterima secara default."""
        _check_stop()
        if not isinstance(require_non_empty, bool):
            raise TypeError("require_non_empty harus bernilai boolean.")
        lyr = _resolve_layer_obj(layer_or_name, artifacts, exact_name=True)
        if lyr is None or not hasattr(lyr, "isValid") or not lyr.isValid():
            raise RuntimeError(f"Verifikasi '{context_label}' gagal: layer tidak valid atau tidak ditemukan.")

        crs = lyr.crs() if hasattr(lyr, "crs") else None
        crs_valid = bool(crs and crs.isValid())
        ext = lyr.extent() if hasattr(lyr, "extent") else None
        extent_empty = bool(ext is not None and hasattr(ext, "isEmpty") and ext.isEmpty())
        # Untuk vektor, extent tanpa luas (satu titik / titik-titik sejajar) tetap sah.
        # Hanya extent null atau tak hingga yang dianggap kosong.
        extent_null = bool(
            ext is not None and (
                (hasattr(ext, "isNull") and ext.isNull())
                or (hasattr(ext, "isFinite") and not ext.isFinite())
            )
        )
        info: Dict[str, Any] = {
            "success": True,
            "name": lyr.name(),
            "valid": True,
            "layer_type": "unknown",
            "crs": crs.authid() if crs_valid else "INVALID",
            "crs_valid": crs_valid,
            "warnings": [],
        }

        if hasattr(lyr, "type") and lyr.type() == _LAYER_VECTOR:
            info["layer_type"] = "vector"
            info["geometry_type"] = QgsWkbTypes.displayString(lyr.wkbType())
            fc = int(lyr.featureCount())
            info["feature_count"] = fc
            info["has_features"] = fc > 0
            if fc <= 0:
                if require_non_empty:
                    raise RuntimeError(
                        f"Verifikasi '{context_label}' gagal: layer vektor '{lyr.name()}' valid, tetapi tidak memiliki fitur."
                    )
                info["warnings"].append(
                    "Output vektor valid tetapi berisi 0 fitur; periksa apakah memang tidak ada fitur yang memenuhi kondisi/spasial."
                )
            elif extent_null:
                raise RuntimeError(
                    f"Verifikasi '{context_label}' gagal: layer vektor memiliki fitur tetapi extent-nya kosong."
                )
        elif hasattr(lyr, "type") and lyr.type() == _LAYER_RASTER:
            info["layer_type"] = "raster"
            w, h = int(lyr.width()), int(lyr.height())
            bands = int(lyr.bandCount())
            info.update({"width": w, "height": h, "band_count": bands})
            if w <= 0 or h <= 0 or bands <= 0 or extent_empty:
                raise RuntimeError(
                    f"Verifikasi '{context_label}' gagal: dimensi/band/extent raster tidak valid ({w}x{h}, {bands} band)."
                )
        else:
            if extent_empty:
                raise RuntimeError(f"Verifikasi '{context_label}' gagal: extent layer '{lyr.name()}' kosong.")

        _log_step(f"Verifikasi '{context_label}' sukses pada layer '{lyr.name()}'.")
        return info

    def check_layer_ready(
        layer_or_name: Any,
        require_non_empty: bool = True,
        require_projected: bool = False,
        expected_type: str = "any",
        expected_geometry: str = "any",
        require_valid_crs: bool = True,
        require_meter_units: bool = False,
    ) -> Dict[str, Any]:
        """Memeriksa validitas, tipe, geometri, CRS, satuan, dan isi layer tanpa mengubah data."""
        _check_stop()
        if isinstance(require_non_empty, str) or isinstance(require_projected, str):
            raise TypeError(
                "Parameter kedua/ketiga check_layer_ready adalah boolean "
                "require_non_empty dan require_projected. Gunakan keyword expected_type='vector'/'raster'."
            )
        lyr = _resolve_layer_obj(layer_or_name, artifacts, exact_name=True)
        if lyr is None or not hasattr(lyr, "isValid") or not lyr.isValid():
            raise RuntimeError(f"Layer '{layer_or_name}' tidak ditemukan atau tidak valid.")

        actual_type = "vector" if lyr.type() == _LAYER_VECTOR else (
            "raster" if lyr.type() == _LAYER_RASTER else "other"
        )
        expected_type = str(expected_type or "any").strip().lower()
        if expected_type not in ("any", "vector", "raster"):
            raise ValueError("expected_type harus 'any', 'vector', atau 'raster'.")
        if expected_type != "any" and actual_type != expected_type:
            raise RuntimeError(f"Layer '{lyr.name()}' bertipe {actual_type}, padahal diperlukan {expected_type}.")

        crs = lyr.crs() if hasattr(lyr, "crs") else None
        crs_valid = bool(crs and crs.isValid())
        crs_auth = crs.authid() if crs_valid else "INVALID"
        is_geo = bool(crs.isGeographic()) if crs_valid else False
        map_units = str(crs.mapUnits()) if crs_valid else "Unknown"
        if require_valid_crs and not crs_valid:
            raise RuntimeError(f"Layer '{lyr.name()}' memiliki CRS tidak valid/tidak diketahui.")
        if require_projected and (not crs_valid or is_geo):
            raise RuntimeError(f"Layer '{lyr.name()}' memakai CRS '{crs_auth}' yang belum terproyeksi.")
        if require_meter_units and (not crs_valid or is_geo or crs.mapUnits() != _DIST_METERS):
            raise RuntimeError(
                f"Layer '{lyr.name()}' harus memakai CRS terproyeksi dengan satuan meter; "
                f"CRS saat ini {crs_auth}, satuan {map_units}. Reproyeksi ke CRS meter yang sesuai wilayah kerja."
            )

        status: Dict[str, Any] = {
            "success": True, "name": lyr.name(), "valid": True,
            "layer_type": actual_type, "crs": crs_auth,
            "crs_valid": crs_valid, "is_geographic": is_geo,
            "map_units": map_units,
        }
        if actual_type == "vector":
            geom_enum = QgsWkbTypes.geometryType(lyr.wkbType())
            geom_names = {_GEOM_POINT: "point", _GEOM_LINE: "line", _GEOM_POLYGON: "polygon"}
            geom_family = geom_names.get(geom_enum, "unknown")
            geom_detail = QgsWkbTypes.displayString(lyr.wkbType())
            status.update({"geometry_type": geom_detail, "geometry_family": geom_family})
            expected_geometry = str(expected_geometry or "any").strip().lower()
            if expected_geometry not in ("any", "point", "line", "polygon"):
                raise ValueError("expected_geometry harus 'any', 'point', 'line', atau 'polygon'.")
            if expected_geometry != "any" and geom_family != expected_geometry:
                raise RuntimeError(f"Layer '{lyr.name()}' memiliki geometri {geom_detail}, bukan {expected_geometry}.")
            fc = int(lyr.featureCount())
            status["feature_count"] = fc
            if require_non_empty and fc <= 0:
                raise RuntimeError(f"Layer vektor '{lyr.name()}' kosong (0 fitur).")
        elif actual_type == "raster":
            status.update({"width": int(lyr.width()), "height": int(lyr.height()), "band_count": int(lyr.bandCount())})
            if int(lyr.width()) <= 0 or int(lyr.height()) <= 0 or int(lyr.bandCount()) <= 0:
                raise RuntimeError(f"Layer raster '{lyr.name()}' tidak memiliki dimensi/band yang valid.")
        return status

    def confirm_action(message: str) -> bool:
        _check_stop()
        return require_user_confirmation(confirm_bridge, message)

    def tool_list_layers() -> List[Dict[str, Any]]:
        _check_stop()
        return get_qgis_project_context(artifacts)["layers"]

    def tool_find_layer(name_query: str) -> Optional[Dict[str, Any]]:
        _check_stop()
        if not name_query:
            return None
        q = name_query.strip().lower()
        for info in get_qgis_project_context(artifacts)["layers"]:
            if info["name"].lower() == q:
                return info
        for info in get_qgis_project_context(artifacts)["layers"]:
            if q in info["name"].lower():
                return info
        return None

    def tool_unique_values(layer_name: str, field_name: str, limit: int = 25) -> List[Any]:
        _check_stop()
        lyr = _resolve_layer_obj(layer_name, artifacts)
        if lyr is None or not getattr(lyr, "isValid", lambda: False)():
            raise RuntimeError(f"Layer '{layer_name}' tidak ditemukan atau tidak valid.")
        vals: List[Any] = []
        seen = set()
        req = QgsFeatureRequest()
        if hasattr(req, "setLimit"):
            req.setLimit(max(1, int(limit)) * 20)
        for feat in lyr.getFeatures(req):
            try:
                v = feat[field_name]
            except Exception:
                v = None
            if v is None:
                continue
            sv = str(v)
            if sv not in seen:
                seen.add(sv)
                vals.append(v)
                if len(vals) >= limit:
                    break
        return vals

    def tool_save_vector_layer(
        layer_or_name: Any,
        output_path: str,
        driver_name: str = "",
        load_into_project: bool = False,
        layer_name: str = "",
    ) -> Dict[str, Any]:
        """Menyimpan layer vektor ke file (.gpkg/.shp/.geojson) lewat QgsVectorFileWriter.writeAsVectorFormatV3.

        - File yang sudah ada TIDAK ditimpa tanpa persetujuan pengguna (dialog konfirmasi).
        - CreateOrOverwriteFile hanya diset eksplisit setelah izin menimpa diperoleh.
        - Hasil ekspor diverifikasi: kode error writer, keberadaan file, ukuran file,
          lalu file dibuka ulang sebagai layer dan jumlah fitur/tipe geometrinya dibandingkan.
        """
        _check_stop()
        lyr = resolve_target_layer(layer_or_name)
        if lyr is None or not getattr(lyr, "isValid", lambda: False)() or lyr.type() != _LAYER_VECTOR:
            raise RuntimeError(f"Layer vektor '{layer_or_name}' tidak ditemukan atau tidak valid untuk disimpan.")

        clean_out = (output_path or "").strip().replace("\\", "/")
        if not clean_out:
            raise RuntimeError("Path file tujuan penyimpanan layer belum diisi.")

        if not os.path.isabs(clean_out):
            raise RuntimeError(
                "Path penyimpanan harus berupa path lengkap/absolut."
            )

        # Tentukan driver dan path final SEBELUM memeriksa keberadaan file, supaya
        # pemeriksaan os.path.exists() dilakukan pada path yang benar-benar akan ditulis.
        ext = os.path.splitext(clean_out)[1].lower()
        drv = (driver_name or "").strip()
        if not drv:
            if ext == ".shp":
                drv = "ESRI Shapefile"
            elif ext in (".geojson", ".json"):
                drv = "GeoJSON"
            else:
                drv = "GPKG"
        if not ext:
            default_ext = {"ESRI Shapefile": ".shp", "GeoJSON": ".geojson"}.get(drv, ".gpkg")
            clean_out = clean_out + default_ext
            ext = default_ext

        if os.path.isdir(clean_out):
            raise RuntimeError(f"Path tujuan '{clean_out}' adalah folder, bukan file.")

        out_dir = os.path.dirname(clean_out)
        if not out_dir or not os.path.isdir(out_dir):
            raise RuntimeError(
                f"Folder tujuan '{out_dir}' tidak ditemukan. "
                "Pilih folder yang sudah tersedia."
            )

        if not os.access(out_dir, os.W_OK):
            raise RuntimeError(
                f"Folder tujuan '{out_dir}' tidak memiliki izin tulis."
            )

        def _norm_source_path(src: Any) -> str:
            raw = str(src or "").split("|")[0].strip()
            return os.path.normcase(os.path.realpath(os.path.expanduser(raw)))

        # Simpan jumlah fitur & famili geometri sumber untuk pembanding saat verifikasi.
        src_count = int(lyr.featureCount())
        src_geom_family = QgsWkbTypes.geometryType(lyr.wkbType())

        # ---- Izin menimpa -------------------------------------------------------------
        overwrite_granted = False
        if os.path.exists(clean_out):
            if _norm_source_path(lyr.source()) == _norm_source_path(clean_out):
                raise RuntimeError(
                    f"File tujuan '{clean_out}' adalah sumber data layer '{lyr.name()}' itu sendiri. "
                    "Menimpanya akan merusak data. Gunakan nama file lain."
                )

            if confirm_bridge is None:
                # Tanpa jalur konfirmasi, izin menimpa tidak bisa diperoleh.
                # (confirm_action() mengembalikan True bila bridge None, jadi tidak dipakai di sini.)
                raise RuntimeError(
                    f"File tujuan '{clean_out}' sudah ada dan konfirmasi pengguna tidak tersedia. "
                    "Gunakan nama file lain agar tidak menimpa file lama."
                )

            in_use_by = []
            target_norm = _norm_source_path(clean_out)
            for other in QgsProject.instance().mapLayers().values():
                try:
                    if _norm_source_path(other.source()) == target_norm:
                        in_use_by.append(other.name())
                except Exception:
                    continue

            warn_lines = [f"File '{clean_out}' sudah ada. Timpa file ini dengan layer '{lyr.name()}'?"]
            if drv == "GPKG":
                warn_lines.append("Seluruh isi GeoPackage (semua layer di dalamnya) akan diganti.")
            if in_use_by:
                warn_lines.append("File ini sedang dipakai layer proyek: " + ", ".join(in_use_by) + ".")
            warn_lines.append("Isi file lama tidak dapat dikembalikan.")

            overwrite_granted = bool(confirm_action("\n".join(warn_lines)))
            _check_stop()
            if not overwrite_granted:
                raise RuntimeError(
                    f"Penimpaan file '{clean_out}' tidak disetujui pengguna, layer tidak disimpan. "
                    "Gunakan nama file lain; jangan ulangi permintaan yang sama."
                )

        # Cek ulang tepat sebelum menulis: bila file muncul setelah pemeriksaan awal
        # dan izin belum ada, hentikan agar tidak tertimpa tanpa persetujuan.
        if not overwrite_granted and os.path.exists(clean_out):
            raise RuntimeError(
                f"File tujuan '{clean_out}' ternyata sudah ada. "
                "Gunakan nama file lain agar tidak menimpa file lama."
            )

        proj = QgsProject.instance()
        options = QgsVectorFileWriter.SaveVectorOptions()
        options.driverName = drv
        options.fileEncoding = "UTF-8"
        if layer_name:
            options.layerName = layer_name.strip()
        if overwrite_granted:
            # Hanya diset eksplisit setelah pengguna menyetujui penimpaan.
            options.actionOnExistingFile = _WRITER_OVERWRITE_FILE

        err_code, err_msg, new_file, new_layer = QgsVectorFileWriter.writeAsVectorFormatV3(
            lyr,
            clean_out,
            proj.transformContext(),
            options,
        )
        saved_path = (new_file or clean_out).replace("\\", "/")
        partial_note = (
            " File lama sudah terlanjur diganti, sehingga isi file mungkin tidak lengkap."
            if overwrite_granted else ""
        )

        # ---- Verifikasi hasil ekspor --------------------------------------------------
        if err_code != _WRITER_OK:
            raise RuntimeError(
                f"Gagal menyimpan layer '{lyr.name()}' ke '{clean_out}': {err_msg or err_code}.{partial_note}"
            )

        if not os.path.exists(saved_path) or not os.path.isfile(saved_path):
            raise RuntimeError(
                f"Writer melaporkan sukses, tetapi file '{saved_path}' tidak ditemukan di disk."
            )
        if os.path.getsize(saved_path) <= 0:
            raise RuntimeError(f"File hasil '{saved_path}' kosong (0 byte).{partial_note}")

        if drv == "ESRI Shapefile":
            base_no_ext = os.path.splitext(saved_path)[0]
            missing = [s for s in (".shp", ".shx", ".dbf") if not os.path.exists(base_no_ext + s)]
            if missing:
                raise RuntimeError(
                    f"Shapefile hasil tidak lengkap, komponen hilang: {', '.join(missing)}.{partial_note}"
                )

        reopen_uri = f"{saved_path}|layername={new_layer}" if new_layer else saved_path
        check_layer = QgsVectorLayer(reopen_uri, "_verifikasi_simpan", "ogr")
        try:
            if not check_layer.isValid():
                raise RuntimeError(
                    f"File '{saved_path}' tersimpan tetapi tidak dapat dibuka kembali sebagai layer vektor.{partial_note}"
                )
            out_count = int(check_layer.featureCount())
            if src_count >= 0 and out_count >= 0 and out_count != src_count:
                raise RuntimeError(
                    f"Jumlah fitur hasil ({out_count}) berbeda dengan layer sumber ({src_count}).{partial_note}"
                )
            out_geom_family = QgsWkbTypes.geometryType(check_layer.wkbType())
            if src_geom_family != _GEOM_NULL and out_geom_family != src_geom_family:
                raise RuntimeError(
                    f"Tipe geometri hasil tidak sama dengan layer sumber.{partial_note}"
                )
        finally:
            # Lepaskan handle file agar tidak terkunci (penting di Windows/GeoPackage).
            check_layer = None

        size_kb = round(os.path.getsize(saved_path) / 1024.0, 1)
        _log_step(
            f"Layer '{lyr.name()}' berhasil disimpan ke '{saved_path}' "
            f"({size_kb} KB, {out_count} fitur, terverifikasi dibuka ulang"
            f"{', menimpa file lama' if overwrite_granted else ''})."
        )

        loaded_name = ""
        if load_into_project:
            disp_name = layer_name.strip() or os.path.splitext(os.path.basename(saved_path))[0]
            loaded = tool_add_vector_layer(reopen_uri, disp_name)
            if overwrite_granted and hasattr(loaded, "reload"):
                try:
                    loaded.reload()  # segarkan cache bila layer lama dengan sumber sama sudah ada di proyek
                except Exception:
                    pass
            loaded_name = disp_name

        return {
            "source_layer": lyr.name(),
            "output_path": saved_path,
            "driver": drv,
            "size_kb": size_kb,
            "feature_count": out_count,
            "overwritten": overwrite_granted,
            "verified_reopen": True,
            "loaded_as": loaded_name,
        }

    def tool_run_algorithm(alg_id: str, params: Dict[str, Any]) -> Dict[str, Any]:
        _check_stop()
        safe_params = dict(params or {})

        for key_name in ("INPUT", "OVERLAY", "SOURCE", "MASK", "MASK_LAYER", "INPUT_2", "LAYER"):
            if key_name in safe_params and isinstance(safe_params[key_name], str):
                resolved_in = _resolve_layer_obj(safe_params[key_name], artifacts)
                if resolved_in is not None and hasattr(resolved_in, "isValid"):
                    safe_params[key_name] = resolved_in

        alg = validate_processing_algorithm(alg_id, safe_params, artifacts=artifacts, apply_defaults=True)

        # Tolak output file yang sudah ada sebelum Processing dijalankan (fail-safe, tanpa overwrite otomatis).
        input_paths = []
        for in_key in ("INPUT", "OVERLAY", "SOURCE", "MASK", "MASK_LAYER", "INPUT_2", "LAYER"):
            in_obj = safe_params.get(in_key)
            if hasattr(in_obj, "source") and callable(in_obj.source):
                input_paths.append(str(in_obj.source() or "").split("|")[0])
            elif isinstance(in_obj, str):
                in_paths = in_obj.split("|")[0]
                if os.path.exists(in_paths):
                    input_paths.append(in_paths)
        for out_def in (alg.parameterDefinitions() or []):
            out_name = str(out_def.name() or "").strip()
            if out_name and out_name in safe_params and _is_param_output_dest(out_def, _get_param_type_name(out_def)):
                validate_output_target_path(safe_params[out_name], input_paths)

        # Validasi dan perbaikan geometri otomatis hanya untuk parameter feature-source vektor.
        _preflight_repair_vector_sources(alg, safe_params)

        # Pastikan parameter sink/destinasi yang wajib di registry memiliki nilai default aman ('memory:') jika belum diset
        try:
            for pdef in (alg.parameterDefinitions() or []):
                pname = str(pdef.name() or "").strip()
                if not pname or (pname in safe_params and safe_params[pname] not in (None, "")):
                    continue
                ptype = _get_param_type_name(pdef)
                if _is_param_output_dest(pdef, ptype) and not _is_param_optional(pdef):
                    if "raster" in ptype:
                        safe_params[pname] = "TEMPORARY_OUTPUT"
                    else:
                        safe_params[pname] = "memory:"
        except Exception:
            pass

        metric_sensitive_algs = {
            "native:buffer",
            "native:variablewidthbuffer",
            "native:singlesidedbuffer",
            "native:taperedbuffer",
            "native:densifygeometriesgivenaninterval",
            "native:simplifygeometries",
            "native:pointsalonglines",
            "native:creategrid",
        }
        if alg_id in metric_sensitive_algs:
            inp = _resolve_layer_obj(safe_params.get("INPUT"), artifacts)
            if inp is not None and hasattr(inp, "crs") and inp.crs() and inp.crs().isValid():
                if inp.crs().isGeographic():
                    raise RuntimeError(
                        f"Algoritma '{alg_id}' menolak layer '{inp.name()}' karena memakai CRS geografis ({inp.crs().authid()}). "
                        "Reproyeksi layer ke CRS proyeksi (meter, mis. EPSG:32748) terlebih dahulu."
                    )
            if inp is not None:
                safe_params["INPUT"] = inp

        if alg_id == "gdal:contour":
            inp = _resolve_layer_obj(safe_params.get("INPUT"), artifacts)
            if inp is not None and hasattr(inp, "type") and inp.type() == _LAYER_RASTER:
                rmeta = _get_raster_metadata(inp)
                elev_range = rmeta.get("elevation_range")
                interval_val = float(safe_params.get("INTERVAL", 0))
                if elev_range is not None and elev_range > 0 and interval_val > 0:
                    est_levels = elev_range / interval_val
                    if est_levels > 2500:
                        raise RuntimeError(
                            f"INTERVAL={interval_val} pada rentang elevasi ~{elev_range} akan menghasilkan ~{int(est_levels)} level kontur. "
                            "Gunakan interval yang lebih besar agar proses tetap ringan dan akurat."
                        )
                safe_params["INPUT"] = inp

        _check_stop()
        started_at = time.time()
        try:
            res = processing.run(alg_id, safe_params)
        except Exception as exc:
            elapsed = round(time.time() - started_at, 3)
            history = artifacts.setdefault("_processing_algorithm_history", [])
            history.append({
                "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
                "alg_id": str(alg_id),
                "algorithm_id": str(alg_id),
                "algorithm_name": str(alg.displayName()),
                "provider_id": str(alg.provider().id()) if alg.provider() else "",
                "duration_seconds": elapsed,
                "outputs": [],
                "output_ids": [],
                "success": False,
                "status": "failed",
                "error": str(exc),
            })
            ws_ref = artifacts.get("_agent_workspace_state")
            if isinstance(ws_ref, AgentWorkspaceState):
                ws_ref.record_processing(alg_id, safe_params, output_ids=[], success=False, error=str(exc), elapsed_ms=int(elapsed * 1000))
            _log_step(f"Algoritma '{alg_id}' GAGAL setelah {elapsed} detik: {exc}")
            raise
        elapsed = round(time.time() - started_at, 3)
        output_items = []
        output_ids: List[str] = []
        output_payload: Dict[str, Any] = {}
        project = QgsProject.instance()
        if isinstance(res, dict):
            for out_key, out_obj in res.items():
                # Processing.run() mengembalikan objek output, tetapi tidak selalu
                # mendaftarkannya ke proyek. Daftarkan layer valid secara eksplisit.
                if hasattr(out_obj, "isValid") and callable(out_obj.isValid):
                    if not out_obj.isValid():
                        raise RuntimeError(
                            f"Algoritma '{alg_id}' selesai, tetapi output '{out_key}' berupa layer tidak valid."
                        )
                    layer_id = str(out_obj.id()) if hasattr(out_obj, "id") else ""
                    registered = project.mapLayer(layer_id) if layer_id else None
                    if registered is None:
                        project.addMapLayer(out_obj)
                        registered = project.mapLayer(layer_id) if layer_id else None
                    if registered is None:
                        raise RuntimeError(
                            f"Output '{out_key}' valid, tetapi gagal didaftarkan ke proyek QGIS."
                        )
                    # Simpan referensi layer di artifacts agar dapat dipakai
                    # sebagai input langkah Processing berikutnya.
                    artifacts[str(out_key)] = registered
                    artifacts[f"last_output_{str(out_key).lower()}"] = registered
                    output_ids.append(str(registered.id()))
                    details = [f"layer={registered.name()}", f"id={registered.id()}", "added_to_project=True"]
                    if hasattr(registered, "featureCount"):
                        details.append(f"fitur={registered.featureCount()}")
                    if hasattr(registered, "crs") and registered.crs() and registered.crs().isValid():
                        details.append(f"CRS={registered.crs().authid()}")
                    output_items.append(f"{out_key}: " + ", ".join(details))
                    output_payload[str(out_key)] = {
                        "layer_name": registered.name(),
                        "layer_id": str(registered.id()),
                        "valid": bool(registered.isValid()),
                        "added_to_project": True,
                        "feature_count": int(registered.featureCount()) if hasattr(registered, "featureCount") else None,
                        "crs": registered.crs().authid() if hasattr(registered, "crs") and registered.crs().isValid() else None,
                    }
                elif out_obj not in (None, ""):
                    output_text = str(out_obj)
                    output_items.append(f"{out_key}: {output_text}")
                    output_payload[str(out_key)] = output_text
        history = artifacts.setdefault("_processing_algorithm_history", [])
        history.append({
            "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
            "alg_id": str(alg_id),
            "algorithm_id": str(alg_id),
            "algorithm_name": str(alg.displayName()),
            "provider_id": str(alg.provider().id()) if alg.provider() else "",
            "duration_seconds": elapsed,
            "outputs": output_items,
            "output_ids": output_ids,
            "success": True,
            "status": "success",
        })
        ws_ref = artifacts.get("_agent_workspace_state")
        if isinstance(ws_ref, AgentWorkspaceState):
            ws_ref.record_processing(alg_id, safe_params, output_ids=output_ids or output_items, success=True, elapsed_ms=int(elapsed * 1000))
        _log_step(
            f"Algoritma '{alg_id}' selesai dalam {elapsed} detik"
            + (f" -> {'; '.join(output_items)}" if output_items else "")
            + "."
        )
        # Kembalikan hasil yang aman untuk JSON, bukan objek PyQGIS mentah.
        # Referensi layer aslinya tetap disimpan di artifacts.
        return {
            "success": True,
            "algorithm_id": str(alg_id),
            "algorithm_name": str(alg.displayName()),
            "duration_seconds": elapsed,
            "outputs": output_payload,
            "output_layer_ids": output_ids,
            "layers_added_to_project": len(output_ids),
        }

    def tool_find_spatial_files(folder_path: str, keyword: str = "") -> List[str]:
        """Mencari file spasial (.shp, .gpkg, .geojson, .json, .kml, .tif, .tiff) di folder lokal secara aman."""
        _check_stop()
        clean_dir = os.path.normpath((folder_path or "").strip())
        if not clean_dir or not os.path.isdir(clean_dir):
            raise RuntimeError(f"Direktori tidak ditemukan: '{folder_path}'.")
        allowed_exts = {".shp", ".gpkg", ".geojson", ".json", ".kml", ".gml", ".tab", ".tif", ".tiff"}
        kw = (keyword or "").strip().lower()
        found: List[str] = []
        for root_dir, _, files in os.walk(clean_dir):
            _check_stop()
            for fname in files:
                ext = os.path.splitext(fname)[1].lower()
                if ext in allowed_exts:
                    full_p = os.path.join(root_dir, fname).replace("\\", "/")
                    if not kw or kw in fname.lower():
                        found.append(full_p)
            if len(found) >= 100:
                break
        _log_step(f"Ditemukan {len(found)} file spasial di '{clean_dir}'.")
        return found

    def tool_add_vector_layer(uri: str, name: str, provider: str = "ogr") -> Any:
        _check_stop()
        clean_uri = (uri or "").strip().replace("\\", "/")
        if os.path.isdir(clean_uri):
            candidates = tool_find_spatial_files(clean_uri, keyword=name)
            if not candidates:
                candidates = tool_find_spatial_files(clean_uri, keyword="")
            vec_exts = (".gpkg", ".shp", ".geojson", ".json", ".kml", ".gml", ".tab")
            vec_candidates = [p for p in candidates if p.lower().endswith(vec_exts)]
            if len(vec_candidates) == 1:
                clean_uri = vec_candidates[0]
            elif len(vec_candidates) > 1:
                raise RuntimeError(
                    f"Path '{uri}' adalah folder berisi beberapa file vektor: {vec_candidates}. "
                    "Pilih file spesifik sebelum memanggil tool_add_vector_layer."
                )
            else:
                raise RuntimeError(f"Tidak ditemukan file vektor di dalam folder '{uri}'.")

        def _normalized_vector_source(source_uri: str) -> str:
            source_text = str(source_uri or "").strip().replace("\\", "/")
            source_path, separator, source_options = source_text.partition("|")
            normalized_path = os.path.normcase(os.path.realpath(os.path.expanduser(source_path)))
            normalized_path = os.path.normpath(normalized_path)
            return normalized_path + (separator + source_options if separator else "")

        target_source = _normalized_vector_source(clean_uri)
        project = QgsProject.instance()
        for existing_layer in project.mapLayers().values():
            try:
                if (existing_layer.isValid()
                        and existing_layer.type() == _LAYER_VECTOR
                        and _normalized_vector_source(existing_layer.source()) == target_source):
                    if iface is not None:
                        try:
                            iface.setActiveLayer(existing_layer)
                        except Exception:
                            pass
                    set_artifact(name, existing_layer)
                    _log_step(
                        f"Layer '{existing_layer.name()}' tidak ditambahkan ulang karena "
                        "sumber data yang sama sudah ada di proyek."
                    )
                    return existing_layer
            except Exception:
                continue

        lyr = QgsVectorLayer(clean_uri, name, provider)
        if not lyr.isValid():
            raise RuntimeError(f"Gagal memuat layer vektor '{name}' dari URI: {clean_uri}")
        project.addMapLayer(lyr)
        if iface is not None:
            try:
                iface.setActiveLayer(lyr)
            except Exception:
                pass
        set_artifact(name, lyr)
        return lyr

    def tool_add_raster_layer(uri: str, name: str, provider: str = "gdal") -> Any:
        _check_stop()
        clean_uri = (uri or "").strip().replace("\\", "/")
        lyr = QgsRasterLayer(clean_uri, name, provider)
        if not lyr.isValid():
            raise RuntimeError(f"Gagal memuat layer raster '{name}' dari URI: {clean_uri}")
        QgsProject.instance().addMapLayer(lyr)
        if iface is not None:
            try:
                iface.setActiveLayer(lyr)
            except Exception:
                pass
        set_artifact(name, lyr)
        return lyr

    def tool_remove_layer(layer_name: str) -> bool:
        _check_stop()
        matches = QgsProject.instance().mapLayersByName(layer_name)
        if not matches:
            return False
        if not confirm_action(f"Hapus layer '{layer_name}' dari proyek QGIS?"):
            raise RuntimeError(
                f"Penghapusan layer '{layer_name}' tidak disetujui pengguna; layer tidak dihapus. "
                "Jangan ulangi permintaan yang sama."
            )
        _check_stop()
        for lyr in matches:
            QgsProject.instance().removeMapLayer(lyr.id())
        _log_step(f"Layer '{layer_name}' dihapus dari proyek.")
        return True

    def tool_zoom_to_layer(layer_name: Optional[str] = None) -> bool:
        _check_stop()
        lyr = resolve_target_layer(layer_name)
        if lyr is None or not getattr(lyr, "isValid", lambda: False)():
            return False
        if iface is not None and iface.mapCanvas() is not None and hasattr(lyr, "extent"):
            ext = lyr.extent()
            if ext and not ext.isEmpty():
                iface.mapCanvas().setExtent(ext)
                iface.mapCanvas().refresh()
                _log_step(f"Zoom ke extent layer '{lyr.name()}'.")
                return True
        return False

    def _refresh_layer_symbology_ui(lyr: Any) -> None:
        try:
            if hasattr(lyr, "triggerRepaint"):
                lyr.triggerRepaint()
        except Exception:
            pass
        try:
            if iface is not None and iface.layerTreeView() is not None:
                iface.layerTreeView().refreshLayerSymbology(lyr.id())
        except Exception:
            pass
        try:
            if iface is not None and iface.mapCanvas() is not None:
                iface.mapCanvas().refresh()
        except Exception:
            pass

    def _build_default_symbol(geom_type: Any, color_hex: str = "#2563eb", stroke_hex: str = "#1e293b", size_or_width: float = 0.6) -> Any:
        sym = QgsSymbol.defaultSymbol(geom_type)
        if sym is None:
            return None
        col = QColor(color_hex)
        if not col.isValid():
            col = QColor("#2563eb")
        sym.setColor(col)
        try:
            sl = sym.symbolLayer(0)
            if sl is not None:
                scol = QColor(stroke_hex)
                if scol.isValid() and hasattr(sl, "setStrokeColor"):
                    sl.setStrokeColor(scol)
                if hasattr(sl, "setStrokeWidth"):
                    sl.setStrokeWidth(float(size_or_width))
                elif hasattr(sl, "setWidth"):
                    sl.setWidth(float(size_or_width))
                elif hasattr(sl, "setSize"):
                    sl.setSize(max(1.5, float(size_or_width)))
        except Exception:
            pass
        return sym

    def tool_apply_symbology(
        layer_or_name: Any,
        mode: str = "single",
        field: str = "",
        classes: int = 5,
        method: str = "quantile",
        color_ramp: str = "Spectral",
        color: str = "#2563eb",
        stroke_color: str = "#1e293b",
        width_or_size: float = 0.6,
        opacity: float = 1.0,
        category_colors: Optional[Dict[str, str]] = None,
    ) -> Dict[str, Any]:
        """Menerapkan simbologi vektor/raster secara aman dengan validasi tipe field & refresh UI."""
        _check_stop()
        lyr = resolve_target_layer(layer_or_name)
        if lyr is None or not getattr(lyr, "isValid", lambda: False)():
            raise RuntimeError(f"Layer '{layer_or_name}' tidak ditemukan atau tidak valid untuk simbologi.")

        clean_mode = (mode or "single").strip().lower()
        op_val = max(0.0, min(1.0, float(opacity)))

        if lyr.type() == _LAYER_RASTER:
            rmeta = _get_raster_metadata(lyr)
            min_v = rmeta.get("min_band_1")
            max_v = rmeta.get("max_band_1")
            if min_v is None or max_v is None or float(max_v) <= float(min_v):
                min_v, max_v = 0.0, 100.0
            style = QgsStyle.defaultStyle()
            ramp = style.colorRamp(color_ramp) if style is not None else None
            if ramp is None and style is not None:
                ramp = style.colorRamp("Viridis") or style.colorRamp("Spectral")
            shader = QgsRasterShader()
            color_shader = QgsColorRampShader(float(min_v), float(max_v), ramp)
            color_shader.setColorRampType(_RAMP_INTERPOLATED)
            color_shader.classifyColorRamp(max(2, int(classes)))
            shader.setRasterShaderFunction(color_shader)
            renderer = QgsSingleBandPseudoColorRenderer(lyr.dataProvider(), 1, shader)
            renderer.setOpacity(op_val)
            lyr.setRenderer(renderer)
            _refresh_layer_symbology_ui(lyr)
            _log_step(f"Simbologi raster '{clean_mode}' diterapkan pada layer '{lyr.name()}'.")
            return {"layer": lyr.name(), "type": "raster", "mode": "pseudocolor", "min": min_v, "max": max_v}

        if lyr.type() != _LAYER_VECTOR:
            raise RuntimeError(f"Tipe layer '{lyr.name()}' tidak didukung untuk simbologi otomatis.")

        geom_type = lyr.geometryType()
        lyr.setOpacity(op_val)

        if clean_mode == "single":
            sym = _build_default_symbol(geom_type, color_hex=color, stroke_hex=stroke_color, size_or_width=width_or_size)
            if sym is None:
                raise RuntimeError(f"Gagal membuat simbol default untuk layer '{lyr.name()}'.")
            lyr.setRenderer(QgsSingleSymbolRenderer(sym))
            _refresh_layer_symbology_ui(lyr)
            _log_step(f"Simbologi single diterapkan pada layer '{lyr.name()}' ({color}).")
            return {"layer": lyr.name(), "mode": "single", "color": color, "opacity": op_val}

        field_names = [f.name() for f in lyr.fields()]
        if not field or field not in field_names:
            raise RuntimeError(
                f"Field '{field}' tidak ditemukan pada layer '{lyr.name()}'. Field tersedia: {field_names}."
            )

        fld_obj = lyr.fields().field(field)
        is_numeric = bool(fld_obj.isNumeric()) if hasattr(fld_obj, "isNumeric") else False

        if clean_mode == "graduated":
            if not is_numeric:
                raise RuntimeError(
                    f"Field '{field}' pada layer '{lyr.name()}' bukan numerik (tipe={fld_obj.typeName()}). "
                    "Gunakan mode='categorized' untuk atribut teks/kategori atau pilih field numerik."
                )
            num_classes = max(2, min(15, int(classes)))
            style = QgsStyle.defaultStyle()
            ramp = style.colorRamp(color_ramp) if style is not None else None
            if ramp is None and style is not None:
                ramp = style.colorRamp("YlOrRd") or style.colorRamp("Blues")

            base_sym = _build_default_symbol(geom_type, color_hex=color, stroke_hex=stroke_color, size_or_width=width_or_size)
            renderer = QgsGraduatedSymbolRenderer(field)
            renderer.setSourceSymbol(base_sym)
            if ramp is not None:
                renderer.setSourceColorRamp(ramp)

            m_key = (method or "quantile").strip().lower()
            if m_key in ("equal", "equal_interval", "equalinterval"):
                cls_method = QgsClassificationEqualInterval()
            elif m_key in ("jenks", "natural_breaks", "naturalbreaks"):
                cls_method = QgsClassificationJenks()
            elif m_key in ("pretty", "pretty_breaks"):
                cls_method = QgsClassificationPrettyBreaks()
            else:
                cls_method = QgsClassificationQuantile()

            renderer.setClassificationMethod(cls_method)
            renderer.updateClasses(lyr, num_classes)
            lyr.setRenderer(renderer)
            _refresh_layer_symbology_ui(lyr)
            _log_step(f"Simbologi graduated ({num_classes} kelas, {m_key}) diterapkan pada '{lyr.name()}' via field '{field}'.")
            return {
                "layer": lyr.name(),
                "mode": "graduated",
                "field": field,
                "classes": len(renderer.ranges()),
                "method": m_key,
            }

        if clean_mode == "categorized":
            uniq_vals = tool_unique_values(lyr.name(), field, limit=30)
            if not uniq_vals:
                raise RuntimeError(f"Tidak ditemukan nilai atribut pada field '{field}' di layer '{lyr.name()}'.")
            palette = [
                "#2563eb", "#16a34a", "#dc2626", "#d97706", "#7c3aed",
                "#0891b2", "#db2777", "#65a30d", "#ea580c", "#4f46e5",
                "#0d9488", "#e11d48", "#ca8a04", "#9333ea", "#0284c7",
            ]
            custom_map = category_colors or {}
            categories: List[QgsRendererCategory] = []
            for idx_v, val in enumerate(uniq_vals):
                sval = str(val)
                c_hex = custom_map.get(sval) or palette[idx_v % len(palette)]
                sym = _build_default_symbol(geom_type, color_hex=c_hex, stroke_hex=stroke_color, size_or_width=width_or_size)
                categories.append(QgsRendererCategory(val, sym, sval))
            renderer = QgsCategorizedSymbolRenderer(field, categories)
            lyr.setRenderer(renderer)
            _refresh_layer_symbology_ui(lyr)
            _log_step(f"Simbologi categorized ({len(categories)} kategori) diterapkan pada '{lyr.name()}' via field '{field}'.")
            return {
                "layer": lyr.name(),
                "mode": "categorized",
                "field": field,
                "category_count": len(categories),
            }

        raise RuntimeError(f"Mode simbologi '{mode}' tidak dikenal. Gunakan 'single', 'categorized', atau 'graduated'.")

    def tool_create_map_layout(
        layout_name: str = "Layout Peta",
        title: str = "PETA TEMATIK",
        subtitle: str = "",
        page_size: str = "A4",
        orientation: str = "landscape",
        target_layer: Any = None,
        include_legend: bool = True,
        include_scalebar: bool = True,
        overwrite: bool = True,
        source: str = "",
    ) -> Dict[str, Any]:
        """Membuat print layout peta responsif (berbagai ukuran kertas, potret atau lanskap) lengkap: bingkai halaman, peta utama, judul, dan kotak informasi peta (legenda, panah utara, skala, metadata). Kotak informasi di kanan untuk lanskap dan di bawah untuk potret."""
        _check_stop()
        proj = QgsProject.instance()
        manager = proj.layoutManager()
        if manager is None:
            raise RuntimeError("LayoutManager QGIS tidak tersedia.")

        clean_name = (layout_name or "Layout Peta").strip()
        existing = manager.layoutByName(clean_name)
        if existing is not None:
            if overwrite:
                manager.removeLayout(existing)
            else:
                clean_name = f"{clean_name}_{int(time.time())}"

        layout = QgsPrintLayout(proj)
        layout.initializeDefaults()
        layout.setName(clean_name)

        orient_key = (orientation or "landscape").strip().lower()
        if orient_key not in ("portrait", "landscape"):
            raise RuntimeError("Orientasi harus 'portrait' atau 'landscape'.")
        is_portrait = orient_key == "portrait"
        p_key = (page_size or "A4").strip().upper().replace(" ", "")
        # Ukuran standar ISO A-series dan beberapa ukuran umum. Pengguna juga
        # dapat memasukkan ukuran khusus dalam format WIDTHxHEIGHTmm.
        _paper_sizes = {
            "A0": (841.0, 1189.0), "A1": (594.0, 841.0),
            "A2": (420.0, 594.0), "A3": (297.0, 420.0),
            "A4": (210.0, 297.0), "A5": (148.0, 210.0),
            "LETTER": (215.9, 279.4), "LEGAL": (215.9, 355.6),
            "TABLOID": (279.4, 431.8),
        }
        if p_key in _paper_sizes:
            _pw, _ph = _paper_sizes[p_key]
        else:
            _custom = re.match(r"^(\d+(?:\.\d+)?)X(\d+(?:\.\d+)?)MM$", p_key)
            if not _custom:
                raise RuntimeError("Ukuran halaman tidak dikenal. Gunakan A0-A5, Letter, Legal, Tabloid, atau format khusus WIDTHxHEIGHTmm (mis. 200x300mm).")
            _pw, _ph = float(_custom.group(1)), float(_custom.group(2))
            if min(_pw, _ph) < 120 or max(_pw, _ph) > 2000:
                raise RuntimeError("Ukuran khusus harus berada antara 50 mm dan 2000 mm.")
            p_key = f"{_pw:g}x{_ph:g}mm"
        page_w, page_h = (_pw, _ph) if is_portrait else (_ph, _pw)

        page = layout.pageCollection().page(0)
        if page is not None:
            page.setPageSize(QgsLayoutSize(page_w, page_h, _LAYOUT_MM))

        # Margin dan panel dihitung dari ukuran halaman agar komposisi tetap
        # proporsional pada A0-A5, Letter/Legal, maupun ukuran khusus.
        _short_side = min(page_w, page_h)
        margin = max(6.0, min(12.0, _short_side * 0.035))
        header_h = (18.0 if subtitle else 12.0) if title else 0.0
        side_w = max(48.0, min(72.0, page_w * 0.22))
        # Panel portrait dibuat sedikit lebih tinggi agar legenda tetap utuh,
        # terutama pada A5 yang memiliki ruang informasi paling terbatas.
        info_h_portrait = max(66.0, min(82.0, page_h * 0.28))
        gap = max(3.0, min(6.0, _short_side * 0.015))

        map_x = margin
        map_y = margin + header_h
        if is_portrait:
            map_w = max(60.0, page_w - (margin * 2))
            info_h = info_h_portrait
            info_x, info_w = margin, map_w
            info_y = page_h - margin - info_h
            map_h = max(60.0, info_y - gap - map_y)
        else:
            map_w = max(60.0, page_w - (margin * 2) - side_w - gap)
            map_h = max(60.0, page_h - map_y - margin)
            info_x, info_y = map_x + map_w + gap, map_y
            info_w, info_h = side_w, map_h

        def _add_box(bx, by, bw, bh, line_width):
            """Kotak persegi tanpa isian (bingkai halaman / kotak informasi)."""
            try:
                from qgis.core import QgsLayoutItemShape, QgsFillSymbol
                shp = QgsLayoutItemShape(layout)
                try:
                    shp.setShapeType(QgsLayoutItemShape.Shape.Rectangle)
                except Exception:
                    shp.setShapeType(QgsLayoutItemShape.Rectangle)
                shp.setSymbol(QgsFillSymbol.createSimple({
                    "color": "255,255,255,0",
                    "outline_color": "31,58,95,255",
                    "outline_width": str(line_width),
                    "outline_style": "solid",
                }))
                shp.attemptMove(QgsLayoutPoint(bx, by, _LAYOUT_MM))
                shp.attemptResize(QgsLayoutSize(bw, bh, _LAYOUT_MM))
                layout.addLayoutItem(shp)
                return True
            except Exception:
                return False

        # Bingkai luar halaman dan kotak informasi dipasang lebih dulu agar berada di belakang isi.
        _add_box(5.0, 5.0, page_w - 10.0, page_h - 10.0, 0.5)
        _add_box(info_x, info_y, info_w, info_h, 0.3)

        if title:
            lbl_title = QgsLayoutItemLabel(layout)
            lbl_title.setText(str(title))
            title_font = _make_font("Arial", 16, bold=True)
            lbl_title.setFont(title_font)
            try:
                lbl_title.setFontColor(QColor("#1F3A5F"))
            except Exception:
                pass
            lbl_title.attemptMove(QgsLayoutPoint(margin, margin, _LAYOUT_MM))
            lbl_title.attemptResize(QgsLayoutSize(page_w - (margin * 2), 10.0, _LAYOUT_MM))
            layout.addLayoutItem(lbl_title)

        if subtitle:
            lbl_sub = QgsLayoutItemLabel(layout)
            lbl_sub.setText(str(subtitle))
            lbl_sub.setFont(QFont("Arial", 10))
            try:
                lbl_sub.setFontColor(QColor("#475569"))
            except Exception:
                pass
            lbl_sub.attemptMove(QgsLayoutPoint(margin, margin + 9.0, _LAYOUT_MM))
            lbl_sub.attemptResize(QgsLayoutSize(page_w - (margin * 2), 7.0, _LAYOUT_MM))
            layout.addLayoutItem(lbl_sub)

        map_item = QgsLayoutItemMap(layout)
        map_item.setRect(20, 20, 20, 20)
        # Ikat CRS map item ke CRS proyek secara eksplisit. Ini menghindari
        # perbedaan CRS bawaan map item yang dapat menghasilkan kanvas kosong.
        try:
            if proj.crs() and proj.crs().isValid():
                map_item.setCrs(proj.crs())
        except Exception:
            pass
        map_item.setFrameEnabled(True)
        map_item.attemptMove(QgsLayoutPoint(map_x, map_y, _LAYOUT_MM))
        map_item.attemptResize(QgsLayoutSize(map_w, map_h, _LAYOUT_MM))

        # Tentukan layer yang benar-benar akan dirender pada Map 1.
        lyr = resolve_target_layer(target_layer)
        canvas = iface.mapCanvas() if iface is not None else None
        map_layers = []

        # Prioritaskan susunan/visibilitas layer yang sedang tampil di kanvas QGIS.
        if canvas is not None:
            try:
                map_layers = [
                    item for item in canvas.layers()
                    if item is not None and item.isValid()
                ]
            except Exception:
                map_layers = []

        # Jika kanvas tidak memberikan layer, ambil layer yang dicentang pada layer tree.
        if not map_layers:
            try:
                root = proj.layerTreeRoot()
                for item in proj.mapLayers().values():
                    if item is None or not item.isValid():
                        continue
                    node = root.findLayer(item.id())
                    if node is not None and node.isVisible():
                        map_layers.append(item)
            except Exception:
                map_layers = []

        # Pastikan layer target tetap masuk meskipun belum dicentang di kanvas.
        if lyr is not None and lyr.isValid():
            if all(item.id() != lyr.id() for item in map_layers):
                map_layers.insert(0, lyr)

        # Hindari membuat layout kosong yang kemudian keliru dilaporkan berhasil.
        unique_layers = []
        seen_layer_ids = set()
        for item in map_layers:
            if item.id() not in seen_layer_ids:
                unique_layers.append(item)
                seen_layer_ids.add(item.id())
        map_layers = unique_layers

        if not map_layers:
            raise RuntimeError(
                "Tidak ada layer valid/terlihat untuk ditampilkan pada Map 1. "
                "Tambahkan atau aktifkan layer terlebih dahulu di proyek QGIS."
            )

        # Kunci layer set agar Map 1 memakai layer proyek yang telah dipilih.
        map_item.setLayers(map_layers)
        map_item.setKeepLayerSet(True)

        # Tentukan extent dalam CRS proyek. Utamakan layer target, lalu kanvas.
        extent = None
        if lyr is not None and lyr.isValid():
            try:
                layer_extent = lyr.extent()
                if layer_extent is not None and not layer_extent.isEmpty():
                    extent = QgsRectangle(layer_extent)
                    if (
                        lyr.crs() and lyr.crs().isValid()
                        and proj.crs() and proj.crs().isValid()
                        and lyr.crs() != proj.crs()
                    ):
                        xform = QgsCoordinateTransform(lyr.crs(), proj.crs(), proj)
                        extent = xform.transformBoundingBox(extent)
            except Exception:
                extent = None

        if (extent is None or extent.isEmpty()) and canvas is not None:
            try:
                canvas_extent = canvas.extent()
                if canvas_extent is not None and not canvas_extent.isEmpty():
                    extent = QgsRectangle(canvas_extent)
            except Exception:
                extent = None

        # Jika masih belum ada extent, gabungkan extent seluruh layer terpilih.
        if extent is None or extent.isEmpty():
            for item in map_layers:
                try:
                    item_extent = QgsRectangle(item.extent())
                    if item_extent.isEmpty():
                        continue
                    if (
                        item.crs() and item.crs().isValid()
                        and proj.crs() and proj.crs().isValid()
                        and item.crs() != proj.crs()
                    ):
                        xform = QgsCoordinateTransform(item.crs(), proj.crs(), proj)
                        item_extent = xform.transformBoundingBox(item_extent)
                    if extent is None or extent.isEmpty():
                        extent = QgsRectangle(item_extent)
                    else:
                        extent.combineExtentWith(item_extent)
                except Exception:
                    continue

        if extent is None or extent.isEmpty():
            raise RuntimeError(
                "Layer sudah dipilih untuk Map 1, tetapi extent peta kosong/tidak valid. "
                "Zoom ke salah satu layer di kanvas QGIS lalu coba lagi."
            )

        # Beri ruang tepi. Pada portrait, bentuk bingkai peta mengikuti rasio
        # extent data (tanpa meregangkan geometri) agar peta tidak tampak kecil
        # di tengah bingkai yang terlalu tinggi. Sisa ruang dibagi di atas/bawah.
        extent.scale(1.12)
        try:
            _frame_w = max(1.0, float(map_w))
            _frame_h = max(1.0, float(map_h))
            _extent_ratio = extent.width() / max(abs(extent.height()), 1e-12)

            if is_portrait and _extent_ratio > 0:
                _fit_h = _frame_w / _extent_ratio
                # Jaga batas minimum agar extent yang sangat melebar tetap
                # mempunyai bingkai yang nyaman dibaca.
                _fit_h = max(45.0, min(_frame_h, _fit_h))
                if _fit_h < _frame_h:
                    map_y = map_y + ((_frame_h - _fit_h) / 2.0)
                    map_h = _fit_h
                    map_item.attemptMove(QgsLayoutPoint(map_x, map_y, _LAYOUT_MM))
                    map_item.attemptResize(QgsLayoutSize(map_w, map_h, _LAYOUT_MM))
                    _frame_h = map_h

            _frame_ratio = _frame_w / max(1.0, _frame_h)
            if _extent_ratio > _frame_ratio:
                _new_h = extent.width() / _frame_ratio
                _cy = (extent.yMinimum() + extent.yMaximum()) / 2.0
                extent.setYMinimum(_cy - _new_h / 2.0)
                extent.setYMaximum(_cy + _new_h / 2.0)
            else:
                _new_w = abs(extent.height()) * _frame_ratio
                _cx = (extent.xMinimum() + extent.xMaximum()) / 2.0
                extent.setXMinimum(_cx - _new_w / 2.0)
                extent.setXMaximum(_cx + _new_w / 2.0)
        except Exception:
            pass
        map_item.zoomToExtent(extent)
        layout.addLayoutItem(map_item)
        map_item.refresh()

        # Validasi sebelum layout dinyatakan berhasil.
        if not map_item.layers():
            raise RuntimeError("Validasi Map 1 gagal: daftar layer pada elemen peta kosong.")
        if map_item.extent().isEmpty():
            raise RuntimeError("Validasi Map 1 gagal: extent elemen peta kosong.")

        pad = 3.0

        def _lbl(text, x, y, w, h, size=8, bold=False, color="#334155", center=False):
            """Label teks kecil untuk kotak informasi (gagal diam-diam bila ada masalah API)."""
            try:
                item = QgsLayoutItemLabel(layout)
                item.setText(text)
                item.setFont(_make_font("Arial", size, bold=bool(bold)))
                try:
                    item.setFontColor(QColor(color))
                except Exception:
                    pass
                if center:
                    item.setHAlign(Qt.AlignmentFlag.AlignHCenter)
                item.attemptMove(QgsLayoutPoint(x, y, _LAYOUT_MM))
                item.attemptResize(QgsLayoutSize(w, h, _LAYOUT_MM))
                layout.addLayoutItem(item)
                return item
            except Exception:
                return None

        _lbl("INFORMASI PETA", info_x + pad, info_y + 2.0, info_w - (pad * 2), 6.0, size=10, bold=True, color="#1F3A5F")
        content_y = info_y + 10.0

        _pcrs = proj.crs()
        if _pcrs and _pcrs.isValid():
            crs_txt = _pcrs.authid() or _pcrs.description() or "-"
        else:
            crs_txt = "-"
        meta_lines = [f"Sistem koordinat: {crs_txt}", f"Tanggal: {time.strftime('%d-%m-%Y')}"]
        _src = re.sub(r"^\s*sumber(\s+data)?\s*[:\-]\s*", "", str(source or ""), flags=re.IGNORECASE).strip()
        if _src:
            meta_lines.append(f"Sumber data: {_src}")
        meta_lines.append("Dibuat dengan GeoAsisten AI")

        # Posisi kolom di dalam kotak informasi.
        if is_portrait:
            # Panel bawah memakai dua kolom proporsional. Kolom legenda dan
            # metadata tidak lagi memakai koordinat tetap yang meluber pada A5.
            leg_x, leg_y = info_x + pad, content_y
            leg_w = max(28.0, info_w * 0.43)
            leg_h = max(20.0, info_h - 10.0 - pad)
            col2_x = info_x + info_w * 0.49
            col2_w = max(24.0, info_w - (col2_x - info_x) - pad)
            arrow_x, arrow_y = col2_x + max(0.0, (col2_w - 14.0) / 2.0), content_y
            sb_x, sb_y_limit = col2_x, content_y + 20.0
            meta_x, meta_y = col2_x, content_y + 35.0
            meta_w, meta_h = col2_w, max(10.0, info_h - (meta_y - info_y) - pad)
            sb_max_w = max(22.0, col2_w)
        else:
            arrow_x, arrow_y = info_x + (info_w - 14.0) / 2.0, content_y
            meta_h = 6.0 + 4.0 * len(meta_lines)
            meta_x, meta_y = info_x + pad, info_y + info_h - meta_h - pad
            meta_w = info_w - (pad * 2)
            sb_x, sb_y_limit = info_x + pad, None
            sb_max_w = info_w - (pad * 2)
            leg_x, leg_y, leg_w = info_x + pad, content_y + 20.0, info_w - (pad * 2)
            leg_h = 0.0  # dihitung setelah posisi skala batang diketahui

        # Panah utara (label teks agar tidak bergantung pada berkas SVG bawaan).
        try:
            lbl_n = QgsLayoutItemLabel(layout)
            lbl_n.setText("N\n\u25B2")
            lbl_n.setFont(_make_font("Arial", 14, bold=True))
            try:
                lbl_n.setFontColor(QColor("#1F3A5F"))
            except Exception:
                pass
            lbl_n.setHAlign(Qt.AlignmentFlag.AlignHCenter)
            lbl_n.attemptMove(QgsLayoutPoint(arrow_x, arrow_y, _LAYOUT_MM))
            lbl_n.attemptResize(QgsLayoutSize(14.0, 18.0, _LAYOUT_MM))
            layout.addLayoutItem(lbl_n)
        except Exception:
            pass

        # Skala batang (dibuat dulu agar tingginya diketahui untuk menempatkan legenda).
        crs_warning = ""
        scalebar = None
        sb_h = 0.0
        if include_scalebar:
            scalebar = QgsLayoutItemScaleBar(layout)
            scalebar.setStyle("Single Box")
            scalebar.setLinkedMap(map_item)
            scalebar.applyDefaultSize()
            pcrs = proj.crs()
            if pcrs and pcrs.isValid() and pcrs.isGeographic():
                scalebar.setUnits(_DIST_DEGREES)
                scalebar.setUnitLabel("deg")
                crs_warning = "CRS proyek masih geografis (derajat); ubah ke CRS proyeksi (meter) agar skala meter akurat."
            else:
                scalebar.setUnits(_DIST_METERS)
                scalebar.setUnitLabel("m")
            # Batasi lebar agar muat di dalam kotak informasi: 2 segmen dengan angka bulat.
            try:
                import math
                per_mm = float(map_item.extent().width()) / float(map_w)
                target_total = per_mm * min(sb_max_w - 10.0, 40.0)
                raw = target_total / 2.0
                if raw > 0:
                    exp = math.floor(math.log10(raw))
                    frac = raw / (10 ** exp)
                    nice = 1 if frac < 1.5 else 2 if frac < 3.5 else 5 if frac < 7.5 else 10
                    scalebar.setNumberOfSegments(2)
                    scalebar.setNumberOfSegmentsLeft(0)
                    scalebar.setUnitsPerSegment(nice * (10 ** exp))
            except Exception:
                pass
            try:
                sb_h = max(12.0, float(scalebar.rect().height()))
            except Exception:
                sb_h = 14.0
            if is_portrait:
                sb_y = sb_y_limit
            else:
                sb_y = meta_y - sb_h - 3.0
            scalebar.attemptMove(QgsLayoutPoint(sb_x, sb_y, _LAYOUT_MM))
            layout.addLayoutItem(scalebar)
        else:
            sb_y = meta_y - 3.0 if not is_portrait else info_y + info_h

        if not is_portrait:
            leg_h = max(20.0, sb_y - leg_y - 2.0)

        if include_legend:
            legend = QgsLayoutItemLegend(layout)
            legend.setTitle("Legenda")
            legend.setLinkedMap(map_item)
            legend.setFrameEnabled(False)  # bingkai sudah diberikan oleh kotak informasi
            try:
                from qgis.core import QgsLegendStyle as _LegacyLegStyle
                _LegStyle = getattr(_LegacyLegStyle, "Style", _LegacyLegStyle)
                # Tipografi legenda mengikuti ukuran kertas; A5 memakai
                # huruf lebih ringkas agar seluruh nama layer tetap terlihat.
                _leg_title_pt = 9 if _short_side <= 150 else 10 if _short_side <= 210 else 11
                _leg_item_pt = 7 if _short_side <= 150 else 8 if _short_side <= 210 else 9
                legend.setStyleFont(_LegStyle.Title, _make_font("Arial", _leg_title_pt, bold=True))
                legend.setStyleFont(_LegStyle.Subgroup, _make_font("Arial", _leg_item_pt, bold=True))
                legend.setStyleFont(_LegStyle.SymbolLabel, QFont("Arial", _leg_item_pt))
            except Exception:
                pass
            legend.attemptMove(QgsLayoutPoint(leg_x, leg_y, _LAYOUT_MM))
            legend.attemptResize(QgsLayoutSize(leg_w, max(20.0, leg_h), _LAYOUT_MM))
            layout.addLayoutItem(legend)

        _meta_font_size = 6 if _short_side <= 150 else 7 if _short_side <= 210 else 8
        _lbl("\n".join(meta_lines), meta_x, meta_y, meta_w, meta_h, size=_meta_font_size, color="#475569")

        manager.addLayout(layout)
        set_artifact(f"layout:{clean_name}", layout)
        _log_step(f"Layout peta '{clean_name}' ({p_key} {orient_key}) berhasil dibuat.")
        res_info: Dict[str, Any] = {
            "layout_name": clean_name,
            "page_size": p_key,
            "orientation": orient_key,
        }
        if crs_warning:
            res_info["warning"] = crs_warning
        return res_info

    def tool_export_layout(
        layout_name: str,
        output_path: str,
        dpi: int = 200,
    ) -> Dict[str, Any]:
        """Mengekspor layout QGIS dan memverifikasi bahwa hasil render tidak kosong."""
        _check_stop()
        proj = QgsProject.instance()
        manager = proj.layoutManager()
        if manager is None:
            raise RuntimeError("LayoutManager QGIS tidak tersedia.")

        # Pilih layout secara deterministik. Jangan diam-diam mengekspor layout terakhir
        # karena layout tersebut bisa berupa layout kosong yang berbeda.
        layouts = list(manager.layouts())
        requested = (layout_name or "").strip()
        layout = manager.layoutByName(requested) if requested else None
        if layout is None and requested:
            norm = lambda value: re.sub(r"[^a-z0-9]+", "", str(value or "").lower())
            wanted = norm(requested)
            candidates = [
                item for item in layouts
                if wanted and (wanted in norm(item.name()) or norm(item.name()) in wanted)
            ]
            if len(candidates) == 1:
                layout = candidates[0]
        if layout is None and not requested and len(layouts) == 1:
            layout = layouts[0]
        if layout is None:
            available = ", ".join(item.name() for item in layouts) or "(tidak ada)"
            raise RuntimeError(
                f"Layout '{requested or '(nama tidak diberikan)'}' tidak ditemukan atau ambigu. "
                f"Layout tersedia: {available}. Sebutkan nama layout secara tepat."
            )

        clean_out = (output_path or "").strip().replace("\\", "/")
        if not clean_out:
            raise RuntimeError("Path file output ekspor layout belum diisi.")
        ext = os.path.splitext(clean_out)[1].lower()
        if ext not in (".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff"):
            raise RuntimeError("Format ekspor tidak didukung. Gunakan PDF, PNG, JPG, atau TIFF.")

        out_dir = os.path.dirname(clean_out)
        if out_dir and not os.path.isdir(out_dir):
            os.makedirs(out_dir, exist_ok=True)

        # Validasi item peta sebelum ekspor. Ini mencegah layout kosong dilaporkan sukses.
        map_items = [item for item in layout.items() if isinstance(item, QgsLayoutItemMap)]
        if not map_items:
            raise RuntimeError(
                f"Layout '{layout.name()}' tidak memiliki item peta (QgsLayoutItemMap). "
                "Buat/perbaiki layout terlebih dahulu."
            )

        for index, map_item in enumerate(map_items, start=1):
            rect = map_item.rect()
            extent = map_item.extent()
            if rect.width() <= 0 or rect.height() <= 0:
                raise RuntimeError(f"Map {index} pada layout '{layout.name()}' memiliki ukuran tidak valid.")
            if extent is None or extent.isEmpty():
                raise RuntimeError(f"Map {index} pada layout '{layout.name()}' memiliki extent kosong.")
            try:
                rendered_layers = list(map_item.layersToRender())
            except Exception:
                rendered_layers = []
            if not rendered_layers:
                raise RuntimeError(
                    f"Map {index} pada layout '{layout.name()}' tidak memiliki layer untuk dirender. "
                    "Periksa Layer Set pada Map 1."
                )
            invalid = []
            for rendered_layer in rendered_layers:
                if rendered_layer is None:
                    invalid.append("<layer None>")
                elif not rendered_layer.isValid():
                    invalid.append(rendered_layer.name())
            if invalid:
                raise RuntimeError(f"Map {index} berisi layer tidak valid: {', '.join(invalid)}.")
            map_item.refresh()

        try:
            layout.refresh()
        except Exception:
            pass
        try:
            QgsApplication.processEvents()
        except Exception:
            pass

        # --- Konfirmasi penimpaan: hanya bila nama file tujuan sudah dipakai ---
        overwrite_granted = False
        if os.path.exists(clean_out):
            if os.path.isdir(clean_out):
                raise RuntimeError(f"Path tujuan '{clean_out}' adalah folder, bukan file. Gunakan nama file.")
            if confirm_bridge is None:
                raise RuntimeError(
                    f"File tujuan '{clean_out}' sudah ada dan konfirmasi pengguna tidak tersedia. "
                    "Gunakan nama file lain agar tidak menimpa file lama."
                )
            try:
                existing_kb = round(os.path.getsize(clean_out) / 1024.0, 1)
                existing_info = f" ({existing_kb} KB)"
            except Exception:
                existing_info = ""
            overwrite_granted = bool(confirm_action(
                f"File '{clean_out}'{existing_info} sudah ada.\n"
                f"Timpa dengan hasil ekspor layout '{layout.name()}'?\n"
                "Isi file lama tidak dapat dikembalikan."
            ))
            _check_stop()
            if not overwrite_granted:
                raise RuntimeError(
                    f"Penimpaan file '{clean_out}' tidak disetujui pengguna; layout tidak diekspor. "
                    "Gunakan nama file lain; jangan ulangi permintaan yang sama."
                )

        def _ensure_target_still_free() -> None:
            # Cek ulang tepat sebelum menulis: bila file muncul setelah pemeriksaan awal
            # dan izin belum ada, hentikan agar tidak tertimpa tanpa persetujuan.
            if not overwrite_granted and os.path.exists(clean_out):
                raise RuntimeError(
                    f"File tujuan '{clean_out}' ternyata sudah ada. "
                    "Gunakan nama file lain agar tidak menimpa file lama."
                )

        exporter = QgsLayoutExporter(layout)
        export_dpi = max(72, min(600, int(dpi)))

        def _verify_raster_not_blank(path: str) -> Dict[str, Any]:
            image = QtGui.QImage(path)
            if image.isNull() or image.width() <= 0 or image.height() <= 0:
                raise RuntimeError(f"Hasil render tidak dapat dibaca sebagai gambar: {path}")
            sample = image.scaled(200, 200, QtCore.Qt.AspectRatioMode.IgnoreAspectRatio, QtCore.Qt.TransformationMode.FastTransformation)
            total = sample.width() * sample.height()
            non_white = 0
            for yy in range(sample.height()):
                for xx in range(sample.width()):
                    color = sample.pixelColor(xx, yy)
                    if color.alpha() > 0 and (color.red() < 248 or color.green() < 248 or color.blue() < 248):
                        non_white += 1
            ratio = non_white / max(1, total)
            if ratio < 0.001:
                raise RuntimeError(
                    f"Hasil ekspor '{path}' terdeteksi putih/kosong (piksel non-putih {ratio:.3%}). "
                    "Ekspor dibatalkan sebagai gagal; periksa layer, visibilitas, dan rendering Map 1."
                )
            return {"width_px": image.width(), "height_px": image.height(), "non_white_ratio": round(ratio, 4)}

        if ext == ".pdf":
            # Render pratinjau terlebih dahulu. Jika pratinjau kosong, jangan membuat PDF palsu-berhasil.
            preview_path = clean_out + f".__geoasisten_preview_{os.getpid()}_{int(time.time() * 1000000)}.png"
            if os.path.exists(preview_path):
                raise RuntimeError(
                    f"File preview sementara sudah ada dan tidak akan ditimpa: {preview_path}"
                )
            try:
                preview_settings = QgsLayoutExporter.ImageExportSettings()
                preview_settings.dpi = min(export_dpi, 150)
                preview_code = exporter.exportToImage(preview_path, preview_settings)
                if preview_code != _EXPORT_OK or not os.path.isfile(preview_path):
                    raise RuntimeError(f"Render pratinjau PDF gagal (kode={preview_code}).")
                preview_info = _verify_raster_not_blank(preview_path)
            finally:
                try:
                    if os.path.isfile(preview_path):
                        os.remove(preview_path)
                except Exception:
                    pass

            _ensure_target_still_free()
            pdf_settings = QgsLayoutExporter.PdfExportSettings()
            pdf_settings.dpi = export_dpi
            result_code = exporter.exportToPdf(clean_out, pdf_settings)
            if result_code != _EXPORT_OK or not os.path.isfile(clean_out) or os.path.getsize(clean_out) <= 0:
                raise RuntimeError(f"Gagal mengekspor layout '{layout.name()}' ke '{clean_out}' (kode={result_code}).")
            if os.path.getsize(clean_out) < 2048:
                raise RuntimeError(
                    f"PDF '{clean_out}' terlalu kecil ({os.path.getsize(clean_out)} byte) dan dicurigai kosong. "
                    "Periksa hasil ekspor sebelum digunakan."
                )
        else:
            _ensure_target_still_free()
            img_settings = QgsLayoutExporter.ImageExportSettings()
            img_settings.dpi = export_dpi
            result_code = exporter.exportToImage(clean_out, img_settings)
            if result_code != _EXPORT_OK or not os.path.isfile(clean_out) or os.path.getsize(clean_out) <= 0:
                raise RuntimeError(f"Gagal mengekspor layout '{layout.name()}' ke '{clean_out}' (kode={result_code}).")
            preview_info = _verify_raster_not_blank(clean_out)

        size_bytes = os.path.getsize(clean_out)
        size_kb = round(size_bytes / 1024.0, 1)
        _log_step(
            f"Layout '{layout.name()}' diekspor dan lolos pemeriksaan isi ke '{clean_out}' "
            f"({size_kb} KB; {len(map_items)} item peta)."
        )
        return {
            "layout_name": layout.name(),
            "output_path": clean_out,
            "size_kb": size_kb,
            "dpi": export_dpi,
            "map_items": len(map_items),
            "render_verification": preview_info,
            "verified_non_blank": True,
        }

    def set_plan(steps: List[str]) -> List[Dict[str, Any]]:
        _check_stop()
        plan_items = [
            {"step_no": i + 1, "task": str(v).strip(), "status": "pending", "note": ""}
            for i, v in enumerate(steps or [])
            if str(v).strip()
        ]
        artifacts["_agent_plan"] = plan_items
        _log_step(f"Rencana agent disusun ({len(plan_items)} tahap).")
        return plan_items

    def mark_step_done(step_number: int, note: str = "") -> List[Dict[str, Any]]:
        _check_stop()
        plan_items = list(artifacts.get("_agent_plan") or [])
        idx = int(step_number) - 1
        if 0 <= idx < len(plan_items):
            plan_items[idx]["status"] = "done"
            plan_items[idx]["note"] = str(note or "").strip()
            artifacts["_agent_plan"] = plan_items
            _log_step(f"Rencana tahap #{step_number} selesai.")
        return plan_items

    def revise_plan(new_steps: List[str], reason: str = "") -> List[Dict[str, Any]]:
        _check_stop()
        plan = [
            {"step_no": i + 1, "task": str(v).strip(), "status": "pending", "note": ""}
            for i, v in enumerate(new_steps or [])
            if str(v).strip()
        ]
        artifacts["_agent_plan"] = plan
        _log_step("Rencana agent direvisi" + (f": {reason}" if reason else "."))
        return plan

    def get_plan() -> List[Dict[str, Any]]:
        _check_stop()
        return list(artifacts.get("_agent_plan") or [])

    workspace_state = artifacts.get("_agent_workspace_state")
    if not isinstance(workspace_state, AgentWorkspaceState):
        workspace_state = AgentWorkspaceState()
        artifacts["_agent_workspace_state"] = workspace_state
    workspace_state.sync_project()
    workspace_state.processing_history = list(artifacts.get("_processing_algorithm_history", [])[-20:])

    tools_dict = {
        "artifacts": artifacts,
        "step_log": step_log,
        "set_plan": set_plan,
        "mark_step_done": mark_step_done,
        "revise_plan": revise_plan,
        "get_plan": get_plan,
        "workspace_state": workspace_state,
        "set_artifact": set_artifact,
        "get_artifact": get_artifact,
        "resolve_target_layer": resolve_target_layer,
        "format_layer_info": format_layer_info,
        "tool_inspect_layer": tool_inspect_layer,
        "tool_get_active_layer": tool_get_active_layer,
        "tool_inspect_algorithm": tool_inspect_algorithm,
        "tool_list_processing_providers": tool_list_processing_providers,
        "tool_discover_algorithms": tool_discover_algorithms,
        "tool_search_algorithms": tool_search_algorithms,
        "tool_get_algorithm_history": tool_get_algorithm_history,
        "verify_output_layer": verify_output_layer,
        "check_layer_ready": check_layer_ready,
        "confirm_action": confirm_action,
        "tool_list_layers": tool_list_layers,
        "tool_find_layer": tool_find_layer,
        "tool_unique_values": tool_unique_values,
        "tool_save_vector_layer": tool_save_vector_layer,
        "tool_run_algorithm": tool_run_algorithm,
        "tool_find_spatial_files": tool_find_spatial_files,
        "tool_add_vector_layer": tool_add_vector_layer,
        "tool_add_raster_layer": tool_add_raster_layer,
        "tool_remove_layer": tool_remove_layer,
        "tool_zoom_to_layer": tool_zoom_to_layer,
        "tool_apply_symbology": tool_apply_symbology,
        "tool_create_map_layout": tool_create_map_layout,
        "tool_export_layout": tool_export_layout,
    }

    def tool_list_available() -> List[str]:
        _check_stop()
        return sorted(name for name, value in tools_dict.items() if callable(value) and not name.startswith("_"))

    def tool_dispatch(name: str, arguments: Optional[Dict[str, Any]] = None) -> Any:
        _check_stop()
        fn = tools_dict.get(str(name))
        if not callable(fn):
            raise KeyError(f"Tool '{name}' tidak ditemukan atau tidak dapat dipanggil.")
        kwargs = dict(arguments or {})
        return fn(**kwargs)

    tools_dict["tool_list_available"] = tool_list_available
    tools_dict["tool_dispatch"] = tool_dispatch
    return tools_dict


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
        except Exception:
            pass
        return value
    try:
        from qgis.PyQt.QtCore import QVariant  # type: ignore
        if isinstance(value, QVariant):
            if hasattr(value, "isNull") and value.isNull():
                return None
            return _sanitize_for_json(value.value())
    except Exception:
        pass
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
    except Exception:
        pass
    if isinstance(value, dict):
        return {str(_sanitize_for_json(k)): _sanitize_for_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_sanitize_for_json(item) for item in value]
    return str(value)


# ============================================================================
# 8. SYSTEM PROMPT (PREPARE -> ANALYSE -> ITERATE) & UJI KONEKSI PROVIDER
# ============================================================================
def build_system_prompt(
    context: Dict[str, Any],
    session_memory: str = "",
    step_log: Optional[List[str]] = None,
    tool_catalog: str = "",
    max_tool_calls: int = 20,
) -> str:
    """Membangun system prompt protokol Tool-Only (satu-satunya mode eksekusi)."""
    ctx_json = json.dumps(_sanitize_for_json(context), ensure_ascii=False, indent=2)
    log_text = "\n".join(step_log or []) if step_log else "(Belum ada langkah tercatat pada putaran ini)"
    mem_text = session_memory.strip() if session_memory and session_memory.strip() else "(Belum ada ringkasan memori sesi)"

    return f"""Anda adalah GeoAsisten AI by Wasgeo yang bekerja di dalam QGIS menggunakan TOOL-ONLY EXECUTION.
JANGAN pernah menghasilkan kode Python, skrip, perintah shell, atau meminta sistem menjalankan kode.
Semua tindakan QGIS hanya boleh dilakukan melalui field tool_calls.

KELUARAN WAJIB: satu objek JSON valid saja, tanpa Markdown/pagar kode, dengan struktur:
{{
  "penjelasan": "ringkasan singkat atau pertanyaan klarifikasi untuk pengguna",
  "lanjutkan_langkah": false,
  "tool_calls": [{{"name": "nama_tool", "arguments": {{}}}}]
}}
Jika belum perlu tindakan atau perlu klarifikasi, tool_calls harus [].
Jangan menebak parameter wajib, layer, path, nama file, jarak, satuan, atau format. Tanyakan satu hal terpenting jika ambigu.

KATALOG TOOL YANG TERSEDIA (dibangun otomatis dari registry GeoAsisten; gunakan nama dan parameter persis):
{tool_catalog if tool_catalog else "(Katalog tool tidak berhasil dibaca; jangan mengarang nama tool.)"}

ATURAN KERJA:
1. Gunakan maksimal {max_tool_calls} tool_calls dalam satu respons. Batas ini hanya mengatur jumlah pemanggilan per putaran, BUKAN jumlah tool yang tersedia. Katalog tool mencakup seluruh tool publik GeoAsisten yang terdaftar.
2. Panggil tool_inspect_algorithm sebelum tool_run_algorithm bila parameter/enum belum diketahui.
2a. PENYAJIAN LENGKAP HASIL INSPEKSI ALGORITMA:
Aturan 2a HANYA berlaku bila permintaan pengguna semata-mata untuk memeriksa atau menampilkan parameter
(contoh: 'periksa parameter native:buffer', 'tampilkan opsi algoritma'). Jika pengguna meminta MENJALANKAN,
MEMBUAT, atau MEMPROSES sesuatu (contoh: 'buat buffer 50 meter pada bangunan'), inspeksi hanyalah langkah
internal: JANGAN menampilkan daftar parameter dan JANGAN berhenti setelah inspeksi. Langsung keluarkan
tool_run_algorithm dengan nilai dari permintaan pengguna (nilai default dipakai untuk parameter yang tidak disebut),
lalu laporkan hasil eksekusi.
Jika pengguna meminta memeriksa, menginspeksi, atau menampilkan parameter suatu algoritma,
gunakan hasil aktual tool_inspect_algorithm dan tampilkan SELURUH parameter yang dikembalikan,
bukan hanya nama parameternya. Untuk setiap parameter, tampilkan nama/ID, deskripsi, tipe data,
status wajib atau opsional, nilai default, dan pilihan enum jika tersedia. Jika metadata tidak
tersedia, nyatakan demikian; jangan mengarang atau menghilangkan rincian. Tandai is_output=true
sebagai parameter keluaran. Pertahankan urutan dan jumlah parameter dari hasil tool.
2b. VALIDASI PARAMETER SECARA KONSISTEN:
Sebelum menjalankan tool_run_algorithm, periksa seluruh parameter terhadap metadata algoritma.
Jangan menghapus parameter tidak dikenal, mengganti nilai yang salah, mengubah tipe data yang
tidak valid, atau mencoba ulang dengan parameter hasil koreksi sendiri. Jika ada parameter tidak
valid atau wajib belum tersedia, hentikan proses dan jelaskan nama parameter serta alasan
penolakannya. Minta klarifikasi/nilai yang benar kepada pengguna. Jangan panggil ulang
tool_run_algorithm sampai pengguna memberikan koreksi atau persetujuan yang diperlukan.
Nilai default QGIS hanya boleh digunakan jika memang dinyatakan oleh metadata algoritma;
jangan mengarang nilai default. Validasi harus selesai sebelum Processing dijalankan.
3. Untuk operasi Processing, gunakan ID algoritma persis dari registry; jangan mengarang ID/parameter.
4. Gunakan nama layer yang disebut pengguna secara persis. Jangan mengganti target dengan layer aktif/pertama.
5. Jangan menghapus layer/fitur, mengedit sumber, menimpa file, atau menjalankan algoritma yang memodifikasi input secara langsung pada tahap migrasi ini. Jika permintaan membutuhkan tindakan tersebut, minta persetujuan/peninjauan pengguna dan jangan mengeksekusi.
6. Setelah tool menghasilkan layer/output, verifikasi dengan verify_output_layer atau inspeksi yang sesuai sebelum menyatakan berhasil.
7. Jika tool gagal, baca pesan aktual; jangan mengklaim sukses dan jangan beralih ke kode Python.
8. Tool Processing menjalankan algoritma yang tersedia pada instalasi QGIS ini; provider/algoritma yang tidak terpasang atau tidak aktif tidak tersedia.
9. Jawab status koneksi model berdasarkan hasil uji koneksi aktual, bukan dugaan.

KONTEKS QGIS SAAT INI:
{ctx_json}

MEMORI SESI:
{mem_text}

LANGKAH TERCATAT:
{log_text}
"""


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


# ============================================================================
# 9. WORKER THREAD PEMANGGILAN API LLM (GEMINI, OLLAMA, ANTHROPIC, OPENAI)
# ============================================================================
_TRANSIENT_HTTP = (429, 500, 502, 503, 504, 529)

# (kirim response_format JSON, kirim temperature, gabungkan role system ke pesan user)
_COMPAT_VARIANTS = [
    (True, True, False),
    (False, True, False),
    (False, False, False),
    (False, False, True),
]
# (pakai responseMimeType JSON, kirim temperature)
_GEMINI_VARIANTS = [(True, True), (False, True), (False, False)]
# kirim temperature?
_ANTHROPIC_VARIANTS = [True, False]
# Varian yang terakhir berhasil per endpoint+model, supaya panggilan berikutnya tidak mengulang kegagalan.
_VARIANT_CACHE: Dict[str, int] = {}


def _variant_order(cache_key: str, total: int) -> List[int]:
    first = _VARIANT_CACHE.get(cache_key, 0)
    if first < 0 or first >= total:
        first = 0
    return [first] + [i for i in range(total) if i != first]


class AIWorker(QThread):
    """Worker thread untuk memanggil berbagai provider LLM (OpenAI-compat, Gemini, Anthropic, Ollama).

    Dirancang tahan terhadap perbedaan antar model:
    - parameter yang ditolak model (temperature, response_format, role system) dilepas bertahap
      secara otomatis, dan varian yang berhasil diingat per endpoint + model;
    - error sementara (429/5xx/gangguan jaringan) dicoba ulang dengan jeda;
    - respons yang terpotong batas token ditandai lewat atribut `truncated`.
    """

    finished_response = pyqtSignal(str, float)
    error_occurred = pyqtSignal(str, float)

    def __init__(
        self,
        provider: str,
        api_key: str,
        base_url: str,
        model: str,
        messages: List[Dict[str, str]],
        stop_event: Optional[threading.Event] = None,
        parent: Optional[QObject] = None,
    ):
        super().__init__(parent)
        self.provider = (provider or "openai").strip().lower()
        preset = get_provider_preset(self.provider)
        self.protocol = preset.get("protocol", "openai_compat")
        self.api_key = (api_key or "").strip()
        self.base_url = sanitize_provider_base_url(base_url, str(preset.get("default_base_url") or ""))
        self.model = (model or preset.get("default_model") or "gpt-4.1-mini").strip()
        self.messages = messages
        self.stop_event = stop_event or threading.Event()
        self.truncated = False

    def _is_stopped(self) -> bool:
        return self.stop_event.is_set() or self.isInterruptionRequested()

    def _timeout(self) -> int:
        # Model lokal dan model penalaran bisa jauh lebih lambat daripada API cloud biasa.
        return 300 if self.protocol == "ollama" else 180

    def _sleep_interruptible(self, seconds: float) -> None:
        end = time.monotonic() + max(0.0, seconds)
        while time.monotonic() < end:
            if self._is_stopped():
                raise UserCancelledError("Permintaan AI dibatalkan.")
            time.sleep(0.1)

    def _post_json(self, url: str, payload: Dict[str, Any], headers: Dict[str, str]) -> Dict[str, Any]:
        """POST JSON; mencoba ulang error sementara (429/5xx/koneksi) maksimal 3 kali dengan jeda."""
        data = json.dumps(payload).encode("utf-8")
        attempts = 3
        for attempt in range(attempts):
            if self._is_stopped():
                raise UserCancelledError("Permintaan AI dibatalkan.")
            req = urllib.request.Request(url, data=data, headers=headers, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=self._timeout()) as resp:
                    raw_response = read_limited_response(resp, max_bytes=20 * 1024 * 1024)
                    return json.loads(raw_response.decode("utf-8"))
            except urllib.error.HTTPError as http_err:
                if http_err.code in _TRANSIENT_HTTP and attempt < attempts - 1:
                    wait = 1.5 * (2 ** attempt)
                    retry_after = http_err.headers.get("Retry-After") if http_err.headers else None
                    if retry_after:
                        try:
                            wait = min(float(retry_after), 20.0)
                        except ValueError:
                            pass
                    self._sleep_interruptible(wait)
                    continue
                raise
            except (socket.timeout, TimeoutError):
                raise  # model terlalu lambat: mengulang hanya melipatgandakan waktu tunggu
            except urllib.error.URLError as net_err:
                if isinstance(getattr(net_err, "reason", None), (socket.timeout, TimeoutError)):
                    raise
                if attempt < attempts - 1:
                    self._sleep_interruptible(1.5 * (2 ** attempt))
                    continue
                raise
            except ConnectionError:
                if attempt < attempts - 1:
                    self._sleep_interruptible(1.5 * (2 ** attempt))
                    continue
                raise
        return {}

    def _compat_messages(self, merge_system: bool) -> List[Dict[str, str]]:
        """Bila model menolak role 'system', gabungkan petunjuk sistem ke pesan user pertama."""
        if not merge_system:
            return self.messages
        sys_txt = "\n\n".join(
            str(m.get("content") or "") for m in self.messages if m.get("role") == "system" and m.get("content")
        )
        rest = [dict(m) for m in self.messages if m.get("role") != "system"]
        if sys_txt:
            if rest and rest[0].get("role") == "user":
                rest[0]["content"] = f"[PETUNJUK SISTEM]\n{sys_txt}\n\n[PERMINTAAN]\n{rest[0].get('content', '')}"
            else:
                rest.insert(0, {"role": "user", "content": sys_txt})
        return rest

    def _call_ollama(self) -> str:
        root_url = self.base_url[:-3] if self.base_url.endswith("/v1") else self.base_url
        url = f"{root_url or 'http://localhost:11434'}/api/chat"
        # Konteks bawaan Ollama kecil (2-4 ribu token) sehingga petunjuk sistem yang panjang terpotong
        # diam-diam dan model "lupa" aturan. Naikkan secara eksplisit (dapat diubah lewat pengaturan).
        try:
            num_ctx = int(QgsSettings().value("GeoAsistenAI/ollama_num_ctx", 16384))
        except Exception:
            num_ctx = 16384
        num_ctx = max(4096, min(num_ctx, 131072))
        headers = {"Content-Type": "application/json"}

        for use_json in (True, False):
            self.truncated = False
            payload: Dict[str, Any] = {
                "model": self.model,
                "messages": self.messages,
                "stream": False,
                "options": {"temperature": 0.1, "num_ctx": num_ctx},
            }
            if use_json:
                payload["format"] = "json"
            try:
                body = self._post_json(url, payload, headers)
            except urllib.error.HTTPError as http_err:
                if use_json and http_err.code in (400, 422):
                    continue
                raise
            content = (((body.get("message") or {}).get("content")) or "").strip()
            if str(body.get("done_reason") or "").lower() == "length":
                self.truncated = True
            if content or not use_json:
                return content
        return ""

    def _call_gemini(self) -> str:
        root_url = self.base_url or "https://generativelanguage.googleapis.com/v1beta"
        model_name = self.model[len("models/"):] if self.model.startswith("models/") else self.model
        endpoint = f"{root_url}/models/{urllib.parse.quote(model_name)}:generateContent"
        gemini_headers = {"Content-Type": "application/json"}
        if self.api_key:
            gemini_headers["x-goog-api-key"] = self.api_key

        system_parts: List[str] = []
        contents: List[Dict[str, Any]] = []
        for m in self.messages:
            role = m.get("role", "user")
            txt = m.get("content", "")
            if not txt:
                continue
            if role == "system":
                system_parts.append(txt)
            elif role == "assistant":
                contents.append({"role": "model", "parts": [{"text": txt}]})
            else:
                contents.append({"role": "user", "parts": [{"text": txt}]})

        cache_key = f"gemini|{endpoint.split('?')[0]}"
        last_err: Optional[urllib.error.HTTPError] = None
        for idx in _variant_order(cache_key, len(_GEMINI_VARIANTS)):
            use_json_mime, send_temp = _GEMINI_VARIANTS[idx]
            if self._is_stopped():
                raise UserCancelledError("Permintaan AI dibatalkan.")
            gen_cfg: Dict[str, Any] = {}
            if send_temp:
                gen_cfg["temperature"] = 0.1
            if use_json_mime:
                gen_cfg["responseMimeType"] = "application/json"

            payload: Dict[str, Any] = {"contents": contents}
            if gen_cfg:
                payload["generationConfig"] = gen_cfg
            if system_parts:
                payload["systemInstruction"] = {"parts": [{"text": "\n\n".join(system_parts)}]}

            try:
                body = self._post_json(endpoint, payload, gemini_headers)
            except urllib.error.HTTPError as http_err:
                if http_err.code in (400, 422):
                    last_err = http_err
                    continue
                raise
            _VARIANT_CACHE[cache_key] = idx

            candidates = body.get("candidates") or []
            if not candidates:
                block = (body.get("promptFeedback") or {}).get("blockReason")
                if block:
                    raise RuntimeError(f"Permintaan diblokir oleh Gemini (alasan: {block}).")
                return ""
            cand = candidates[0]
            if str(cand.get("finishReason") or "").upper() == "MAX_TOKENS":
                self.truncated = True
            parts = ((cand.get("content") or {}).get("parts")) or []
            return "".join(
                str(p.get("text") or "") for p in parts if isinstance(p, dict) and not p.get("thought")
            ).strip()

        if last_err is not None:
            raise last_err
        return ""

    def _call_anthropic(self) -> str:
        root_url = self.base_url or "https://api.anthropic.com/v1"
        url = f"{root_url}/messages"
        system_parts: List[str] = []
        conv_msgs: List[Dict[str, str]] = []
        for m in self.messages:
            role = m.get("role", "user")
            txt = m.get("content", "")
            if not txt:
                continue
            if role == "system":
                system_parts.append(txt)
            elif role == "assistant":
                conv_msgs.append({"role": "assistant", "content": txt})
            else:
                conv_msgs.append({"role": "user", "content": txt})

        headers: Dict[str, str] = {
            "Content-Type": "application/json",
            "anthropic-version": "2023-06-01",
        }
        if self.api_key:
            headers["x-api-key"] = self.api_key

        cache_key = f"anthropic|{url}|{self.model}"
        last_err: Optional[urllib.error.HTTPError] = None
        for idx in _variant_order(cache_key, len(_ANTHROPIC_VARIANTS)):
            send_temp = _ANTHROPIC_VARIANTS[idx]
            payload: Dict[str, Any] = {
                "model": self.model,
                "max_tokens": 4096,
                "messages": conv_msgs,
            }
            if send_temp:
                payload["temperature"] = 0.1
            if system_parts:
                payload["system"] = "\n\n".join(system_parts)
            try:
                body = self._post_json(url, payload, headers)
            except urllib.error.HTTPError as http_err:
                if http_err.code in (400, 422) and send_temp:
                    last_err = http_err
                    continue
                raise
            _VARIANT_CACHE[cache_key] = idx
            if str(body.get("stop_reason") or "") == "max_tokens":
                self.truncated = True
            content_blocks = body.get("content") or []
            return "".join(
                str(blk.get("text") or "")
                for blk in content_blocks
                if isinstance(blk, dict) and blk.get("type") == "text"
            ).strip()

        if last_err is not None:
            raise last_err
        return ""

    def _extract_compat_text(self, body: Dict[str, Any]) -> str:
        if not isinstance(body, dict) or not body.get("choices"):
            err = body.get("error") if isinstance(body, dict) else None
            if err:
                raise RuntimeError(f"Provider mengembalikan error: {err}")
            return ""
        choice = body["choices"][0]
        msg = choice.get("message") or {}
        content = msg.get("content")
        if isinstance(content, list):  # sebagian provider mengirim daftar bagian teks
            content = "".join(str(p.get("text") or "") for p in content if isinstance(p, dict))
        if str(choice.get("finish_reason") or "").lower() == "length":
            self.truncated = True
        return str(content or "").strip()

    def _call_openai_sdk(self, endpoint: str, cache_key: str) -> str:
        client = OpenAI(api_key=self.api_key, base_url=endpoint)
        last_exc: Optional[Exception] = None
        for idx in _variant_order(cache_key, len(_COMPAT_VARIANTS)):
            json_fmt, send_temp, merge_sys = _COMPAT_VARIANTS[idx]
            kwargs: Dict[str, Any] = {
                "model": self.model,
                "messages": self._compat_messages(merge_sys),
            }
            if send_temp:
                kwargs["temperature"] = 0.1
            if json_fmt:
                kwargs["response_format"] = {"type": "json_object"}
            try:
                resp = client.chat.completions.create(**kwargs)
            except Exception as exc:
                if getattr(exc, "status_code", None) in (400, 422):
                    last_exc = exc
                    continue
                raise
            _VARIANT_CACHE[cache_key] = idx
            choice = resp.choices[0]
            if str(getattr(choice, "finish_reason", "") or "").lower() == "length":
                self.truncated = True
            return str(choice.message.content or "").strip()
        if last_exc is not None:
            raise last_exc
        return ""

    def _call_openai_compat(self) -> str:
        endpoint = self.base_url or "https://api.openai.com/v1"
        if not endpoint.endswith("/v1") and "api.openai.com" in endpoint:
            endpoint = endpoint + "/v1"
        cache_key = f"compat|{endpoint}|{self.model}"

        if OpenAI is not None and self.api_key and "api.openai.com" in endpoint:
            return self._call_openai_sdk(endpoint, cache_key)

        url = f"{endpoint}/chat/completions"
        headers: Dict[str, str] = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        if "openrouter.ai" in url:
            headers["HTTP-Referer"] = "https://qgis.org"
            headers["X-Title"] = "GeoAsisten AI by Wasgeo"

        last_err: Optional[urllib.error.HTTPError] = None
        for idx in _variant_order(cache_key, len(_COMPAT_VARIANTS)):
            json_fmt, send_temp, merge_sys = _COMPAT_VARIANTS[idx]
            if self._is_stopped():
                raise UserCancelledError("Permintaan AI dibatalkan.")
            payload: Dict[str, Any] = {
                "model": self.model,
                "messages": self._compat_messages(merge_sys),
            }
            if send_temp:
                payload["temperature"] = 0.1
            if json_fmt:
                payload["response_format"] = {"type": "json_object"}
            try:
                body = self._post_json(url, payload, headers)
            except urllib.error.HTTPError as http_err:
                if http_err.code in (400, 422):
                    last_err = http_err
                    continue
                raise
            _VARIANT_CACHE[cache_key] = idx
            return self._extract_compat_text(body)

        if last_err is not None:
            raise last_err
        return ""

    def run(self) -> None:
        t0 = time.perf_counter()
        try:
            if self._is_stopped():
                raise UserCancelledError("Permintaan AI dibatalkan oleh pengguna.")
            self.truncated = False
            if self.protocol == "ollama":
                content = self._call_ollama()
            elif self.protocol == "gemini":
                content = self._call_gemini()
            elif self.protocol == "anthropic":
                content = self._call_anthropic()
            else:
                content = self._call_openai_compat()
            if self._is_stopped():
                raise UserCancelledError("Permintaan AI dibatalkan oleh pengguna.")
            elapsed = time.perf_counter() - t0
            self.finished_response.emit(content, elapsed)
        except UserCancelledError:
            elapsed = time.perf_counter() - t0
            self.error_occurred.emit("Dibatalkan oleh pengguna.", elapsed)
        except urllib.error.HTTPError as http_err:
            elapsed = time.perf_counter() - t0
            detail = ""
            try:
                detail = http_err.read().decode("utf-8", errors="ignore").strip()[:220]
            except Exception:
                detail = ""
            hint = ""
            if http_err.code in (401, 403):
                hint = " Periksa API Key atau izin akses model."
            elif http_err.code == 404:
                hint = f" Model '{self.model}' atau endpoint tidak ditemukan; cek daftar model di Pengaturan."
            elif http_err.code == 429:
                hint = " Batas kuota/rate limit tercapai; tunggu sejenak atau ganti model."
            raw_msg = f"HTTP {http_err.code}.{hint}" + (f" ({detail})" if detail else "")
            self.error_occurred.emit(_mask_sensitive_text(raw_msg, self.api_key), elapsed)
        except (socket.timeout, TimeoutError):
            elapsed = time.perf_counter() - t0
            self.error_occurred.emit(
                "Waktu tunggu respons AI habis. Model mungkin terlalu lambat (model lokal atau model "
                "yang berpikir lama) atau koneksi tidak stabil; coba lagi atau pilih model yang lebih cepat.",
                elapsed,
            )
        except Exception as exc:
            elapsed = time.perf_counter() - t0
            self.error_occurred.emit(_mask_sensitive_text(f"{exc}", self.api_key), elapsed)


# ============================================================================
# 10. KOMPONEN INPUT CHAT OTOMATIS & DIALOG PENGATURAN KONEKSI
# ============================================================================
# ============================================================================
# Rincian aksi AI (dibuka lewat tombol "Rincian Aksi", tidak ditulis ke chat)
# ============================================================================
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
_TOOL_RISK = {
    "tool_export_layout": "menulis file ke disk",
    "tool_save_vector_layer": "menulis file ke disk",
    "tool_remove_layer": "menghapus layer dari proyek",
}


def action_risk_note(name: str, arguments: Any) -> str:
    """Catatan singkat bila aksi menyentuh kode, jaringan, basis data, atau file. Kosong bila tidak ada."""
    args = arguments if isinstance(arguments, dict) else {}
    if name == "tool_run_algorithm":
        alg_id = str(args.get("alg_id") or "").strip().lower()
        if alg_id in _ALG_RISK_EXACT:
            return _ALG_RISK_EXACT[alg_id]
        if alg_id.split(":", 1)[0] in ("script", "model", "project"):
            return "menjalankan script/model buatan pengguna"
        for key, text in _ALG_RISK_KEYWORDS:
            if key in alg_id:
                return text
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
    elif name in ("tool_export_layout", "tool_save_vector_layer"):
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


def build_action_summary(step: int, observations: List[Dict[str, Any]], visible_log: List[str], secret: Any = "") -> str:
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


class ActionDetailsDialog(QDialog):
    """Jendela baca-saja berisi semua aksi tool AI pada satu sesi (argumen dan hasil lengkap)."""

    def __init__(self, session_name: str, entries: List[Dict[str, Any]], parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle(f"Rincian Aksi AI — {session_name}")
        self.resize(760, 540)
        layout = QVBoxLayout(self)
        info = QLabel(
            "Semua tool yang dijalankan AI pada sesi ini, lengkap dengan argumen dan hasil. "
            "Hanya-baca. API key disamarkan.",
            self,
        )
        info.setWordWrap(True)
        layout.addWidget(info)
        self.text = QPlainTextEdit(self)
        self.text.setReadOnly(True)
        self.text.setPlainText(format_action_entries(entries))
        layout.addWidget(self.text, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        btn_copy = QPushButton("Salin semua", self)
        btn_copy.clicked.connect(self._copy_all)
        btn_close = QPushButton("Tutup", self)
        btn_close.clicked.connect(self.accept)
        row.addWidget(btn_copy)
        row.addWidget(btn_close)
        layout.addLayout(row)

    def _copy_all(self) -> None:
        self.text.selectAll()
        self.text.copy()


class AutoResizingPromptTextEdit(QPlainTextEdit):
    """Input teks multi-baris yang menyesuaikan tinggi otomatis dan mendukung Enter/Shift+Enter."""

    submitRequested = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None, min_lines: int = 1, max_lines: int = 5):
        super().__init__(parent)
        self._min_lines = max(1, min_lines)
        self._max_lines = max(self._min_lines, max_lines)
        self.setTabChangesFocus(True)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.textChanged.connect(self._adjust_height)
        self._adjust_height()

    def _line_height(self) -> int:
        fm = QFontMetrics(self.font())
        lh = fm.lineSpacing()
        return lh if lh > 0 else 18

    def _adjust_height(self) -> None:
        doc_lines = max(1, int(self.document().lineCount()))
        clamped = max(self._min_lines, min(self._max_lines, doc_lines))
        margins = self.contentsMargins()
        frame_w = self.frameWidth() * 2
        total_h = clamped * self._line_height() + margins.top() + margins.bottom() + frame_w + 10
        self.setFixedHeight(max(34, total_h))

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() in (QEvent.Type.FontChange, QEvent.Type.StyleChange):
            self._adjust_height()

    def keyPressEvent(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                super().keyPressEvent(event)
                return
            event.accept()
            self.submitRequested.emit()
            return
        super().keyPressEvent(event)


class ProviderDiscoveryWorker(QThread):
    """Worker terisolasi untuk mengambil model/menguji provider tanpa membekukan UI QGIS."""
    completed = pyqtSignal(dict)

    def __init__(
        self,
        provider: str,
        base_url: str,
        api_key: str,
        model: str = "",
        verify_model: bool = False,
        parent: Optional[QObject] = None,
    ):
        super().__init__(parent)
        self.provider = provider
        self.base_url = base_url
        self.api_key = api_key
        self.model = model
        self.verify_model = verify_model

    def run(self) -> None:
        result = probe_provider_connection(
            provider=self.provider,
            base_url=self.base_url,
            api_key=self.api_key,
            model=self.model,
            timeout_sec=20,
            verify_model=self.verify_model,
        )
        self.completed.emit(result)


class GeoAsistenSettingsDialog(QDialog):
    """Dialog pengaturan koneksi LLM, tes koneksi, ukuran font, dan tema tampilan."""

    def __init__(self, settings: QgsSettings, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.settings = settings
        self._provider_worker: Optional[ProviderDiscoveryWorker] = None
        self.setWindowTitle("Pengaturan GeoAsisten AI by Wasgeo")
        self.setMinimumWidth(480)
        self._build_ui()
        self._load_values()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        form = QFormLayout()

        self.cmb_provider = QComboBox(self)
        for key, preset in PROVIDER_PRESETS.items():
            self.cmb_provider.addItem(preset["label"], key)
        self.cmb_provider.currentIndexChanged.connect(self._on_provider_changed)
        form.addRow("Provider:", self.cmb_provider)

        self.txt_base_url = QLineEdit(self)
        self.txt_base_url.setPlaceholderText("Base URL endpoint API")
        form.addRow("Base URL:", self.txt_base_url)

        self.txt_api_key = QLineEdit(self)
        self.txt_api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_api_key.setPlaceholderText("Masukkan API Key (opsional untuk Ollama / LM Studio)")
        form.addRow("API Key:", self.txt_api_key)

        test_row = QHBoxLayout()
        self.btn_refresh_models = QPushButton("Perbarui Model", self)
        self.btn_refresh_models.clicked.connect(self._on_refresh_models)
        self.btn_test_conn = QPushButton("Tes Koneksi", self)
        self.btn_test_conn.clicked.connect(self._on_test_connection)
        self.lbl_test_status = QLabel("Model dari cache / daftar provider.", self)
        test_row.addWidget(self.btn_refresh_models)
        test_row.addWidget(self.btn_test_conn)
        form.addRow("Model & Koneksi:", test_row)
        form.addRow("Status:", self.lbl_test_status)

        self.cmb_model = QComboBox(self)
        self.cmb_model.setEditable(False)
        form.addRow("Model:", self.cmb_model)

        self.cmb_theme = QComboBox(self)
        for t_key, t_info in THEME_OPTIONS.items():
            self.cmb_theme.addItem(t_info["label"], t_key)
        form.addRow("Tema:", self.cmb_theme)

        font_row = QHBoxLayout()
        self.spn_font_size = QSpinBox(self)
        self.spn_font_size.setRange(MIN_FONT_SIZE, MAX_FONT_SIZE)
        self.spn_font_size.setSingleStep(1)
        self.spn_font_size.setSuffix(" pt")
        self.btn_font_minus = QPushButton("A-", self)
        self.btn_font_minus.setFixedWidth(36)
        self.btn_font_minus.clicked.connect(lambda: self._step_font_size(-2))
        self.btn_font_plus = QPushButton("A+", self)
        self.btn_font_plus.setFixedWidth(36)
        self.btn_font_plus.clicked.connect(lambda: self._step_font_size(2))
        font_row.addWidget(self.btn_font_minus)
        font_row.addWidget(self.spn_font_size)
        font_row.addWidget(self.btn_font_plus)
        font_row.addStretch(1)
        form.addRow("Ukuran Font:", font_row)

        layout.addLayout(form)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        btn_cancel = QPushButton("Batal", self)
        btn_save = QPushButton("Simpan", self)
        btn_cancel.clicked.connect(self.reject)
        btn_save.clicked.connect(self._save_values)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_save)
        layout.addLayout(btn_row)

    def _step_font_size(self, delta: int) -> None:
        current = normalize_font_size(self.spn_font_size.value())
        self.spn_font_size.setValue(normalize_font_size(current + delta))

    def _populate_models_non_editable(
        self,
        provider_key: str,
        models: Optional[List[str]] = None,
        preferred_model: str = "",
    ) -> None:
        preset = get_provider_preset(provider_key)
        default_m = str(preset.get("default_model") or "").strip()
        suggested = [str(m).strip() for m in (preset.get("suggested_models") or []) if str(m).strip()]
        cached = load_cached_provider_models(self.settings, provider_key)

        if models:
            raw_list = [str(m).strip() for m in models if str(m).strip()]
        elif cached:
            raw_list = cached
        else:
            raw_list = ([default_m] if default_m else []) + suggested

        unique_models: List[str] = []
        for m in raw_list:
            if m and m not in unique_models:
                unique_models.append(m)

        self.cmb_model.setEditable(False)
        self.cmb_model.blockSignals(True)
        self.cmb_model.clear()
        if unique_models:
            self.cmb_model.addItems(unique_models)

        target = str(preferred_model or default_m or "").strip()
        if target and target in unique_models:
            self.cmb_model.setCurrentText(target)
        elif unique_models:
            self.cmb_model.setCurrentIndex(0)
        self.cmb_model.blockSignals(False)

    def _start_provider_worker(self, verify_model: bool = False) -> None:
        if self._provider_worker is not None and self._provider_worker.isRunning():
            return
        prov_key = str(self.cmb_provider.currentData() or "openai")
        preset = get_provider_preset(prov_key)
        base_url = sanitize_provider_base_url(self.txt_base_url.text(), str(preset.get("default_base_url", "")))
        self.txt_base_url.setText(base_url)
        self.btn_refresh_models.setEnabled(False)
        self.btn_test_conn.setEnabled(False)
        self.lbl_test_status.setText("Mengambil daftar model dari provider...")
        worker = ProviderDiscoveryWorker(
            provider=prov_key,
            base_url=base_url,
            api_key=self.txt_api_key.text().strip(),
            model=self.cmb_model.currentText().strip(),
            verify_model=verify_model,
            parent=self,
        )
        self._provider_worker = worker
        worker.completed.connect(lambda result, w=worker: self._on_provider_result(result, w))
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def _on_provider_result(self, result: Dict[str, Any], worker: ProviderDiscoveryWorker) -> None:
        if worker is not self._provider_worker:
            return
        self.btn_refresh_models.setEnabled(True)
        self.btn_test_conn.setEnabled(True)
        prov_key = str(self.cmb_provider.currentData() or "openai")
        if worker.provider != prov_key:
            self._provider_worker = None
            QTimer.singleShot(0, self._on_refresh_models)
            return
        models = result.get("models") or []
        selected_m = str(result.get("selected_model") or self.cmb_model.currentText() or "").strip()
        if models:
            save_cached_provider_models(self.settings, prov_key, models)
            self._populate_models_non_editable(prov_key, models=models, preferred_model=selected_m)
        if result.get("ok"):
            self.lbl_test_status.setText(f"✓ {result.get('message', 'Model berhasil diperbarui')} ")
        else:
            message = str(result.get("message", "Gagal mengambil model"))
            if models:
                message = f"Daftar model diperbarui ({len(models)} model), tetapi tes koneksi model gagal: {message}"
            self.lbl_test_status.setText(f"✗ {message}")
        self._provider_worker = None

    def _on_provider_changed(self) -> None:
        key = str(self.cmb_provider.currentData() or "openai")
        preset = get_provider_preset(key)
        self.txt_base_url.setText(sanitize_provider_base_url("", str(preset.get("default_base_url", ""))))
        secret, secret_error = load_provider_api_key(self.settings, key)
        self.txt_api_key.setText(secret)
        if secret_error:
            self.lbl_test_status.setText(secret_error[:220])
        self._populate_models_non_editable(key, models=None, preferred_model=str(preset.get("default_model", "")))
        self.lbl_test_status.setText("Memuat daftar model terbaru...")
        self._start_provider_worker(verify_model=False)

    def _on_refresh_models(self) -> None:
        self._start_provider_worker(verify_model=False)

    def _on_test_connection(self) -> None:
        self._start_provider_worker(verify_model=True)

    def _load_values(self) -> None:
        prov = str(self.settings.value("GeoAsistenAI/provider", "gemini")).strip().lower()
        idx = self.cmb_provider.findData(prov)
        if idx < 0:
            idx = self.cmb_provider.findData("custom")
        self.cmb_provider.blockSignals(True)
        if idx >= 0:
            self.cmb_provider.setCurrentIndex(idx)
        self.cmb_provider.blockSignals(False)

        active_key = str(self.cmb_provider.currentData() or "gemini")
        preset = get_provider_preset(active_key)
        saved_url = str(self.settings.value("GeoAsistenAI/base_url", "")).strip()
        saved_model = str(self.settings.value("GeoAsistenAI/model", "")).strip()
        self.txt_base_url.setText(sanitize_provider_base_url(saved_url, str(preset.get("default_base_url", ""))))
        saved_secret, secret_error = load_provider_api_key(self.settings, active_key)
        self.txt_api_key.setText(saved_secret)
        if secret_error:
            self.lbl_test_status.setText(secret_error[:220])
        self._populate_models_non_editable(active_key, models=None, preferred_model=saved_model)

        theme_mode = normalize_theme_mode(self.settings.value("GeoAsistenAI/theme", "auto"))
        t_idx = self.cmb_theme.findData(theme_mode)
        if t_idx >= 0:
            self.cmb_theme.setCurrentIndex(t_idx)

        font_size = normalize_font_size(self.settings.value("GeoAsistenAI/font_size", DEFAULT_FONT_SIZE))
        self.spn_font_size.setValue(font_size)
        if self.txt_api_key.text().strip() or active_key in ("ollama", "lmstudio", "custom"):
            QTimer.singleShot(250, self._on_refresh_models)

    def _save_values(self) -> None:
        prov_key = str(self.cmb_provider.currentData() or "gemini")
        preset = get_provider_preset(prov_key)
        clean_url = sanitize_provider_base_url(self.txt_base_url.text(), str(preset.get("default_base_url", "")))
        chosen_model = self.cmb_model.currentText().strip() or str(preset.get("default_model", ""))
        try:
            save_provider_api_key(self.settings, prov_key, self.txt_api_key.text().strip())
        except Exception as exc:
            QMessageBox.warning(self, "Penyimpanan API Key", str(exc))
            return
        self.settings.setValue("GeoAsistenAI/provider", prov_key)
        self.settings.setValue("GeoAsistenAI/base_url", clean_url)
        self.settings.setValue("GeoAsistenAI/model", chosen_model)
        self.settings.setValue("GeoAsistenAI/theme", normalize_theme_mode(self.cmb_theme.currentData()))
        self.settings.setValue("GeoAsistenAI/font_size", normalize_font_size(self.spn_font_size.value()))
        self.accept()



# ============================================================================
# 11. PANEL DOCKWIDGET UTAMA & LOOP EKSEKUSI AGENT DI QGIS
# ============================================================================


class GeoAsistenDockWidget(QDockWidget):
    """Panel DockWidget utama GeoAsisten AI by Wasgeo dengan alur Prepare -> Analyse -> Iterate."""

    closingPlugin = pyqtSignal()

    def __init__(self, parent: Optional[QWidget] = None):
        super().__init__("GeoAsisten AI by Wasgeo", parent)
        self.setObjectName("GeoAsistenAIDockWidget")
        self.settings = QgsSettings()
        self.confirm_bridge = ConfirmationBridge(self)

        self.sessions: Dict[str, List[Dict[str, str]]] = {"Sesi 1": []}
        self.session_memories: Dict[str, str] = {"Sesi 1": ""}
        self.session_artifacts: Dict[str, Dict[str, Any]] = {"Sesi 1": {}}
        self.session_step_logs: Dict[str, List[str]] = {"Sesi 1": []}
        self.session_action_entries: Dict[str, List[Dict[str, Any]]] = {"Sesi 1": []}
        self.current_session = "Sesi 1"

        self._worker: Optional[AIWorker] = None
        self._conn_worker: Optional[ProviderDiscoveryWorker] = None
        self._stop_event: Optional[threading.Event] = None
        self._is_running = False
        self._step_index = 0
        self._fix_attempts = 0
        self._empty_code_nudges = 0
        self._truncation_nudges = 0
        self._empty_resp_retries = 0
        self._last_progress_sig = ""
        self._stagnant_count = 0
        self._current_user_prompt = ""
        self._active_phase_label = "Berpikir"
        self._turn_start_perf = 0.0

        self._think_timer = QTimer(self)
        self._think_timer.setInterval(100)
        self._think_timer.timeout.connect(self._on_think_timer_tick)

        self._build_ui()
        self._refresh_session_combo()
        self.apply_appearance_settings()

    def _build_ui(self) -> None:
        container = QWidget(self)
        root = QVBoxLayout(container)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(6)

        top_bar = QHBoxLayout()
        self.cmb_session = QComboBox(self)
        self.cmb_session.currentTextChanged.connect(self._on_session_changed)
        self.btn_new_session = QPushButton("+ Sesi", self)
        self.btn_new_session.clicked.connect(self._on_new_session)
        self.btn_delete_session = QToolButton(self)
        self.btn_delete_session.setText("🗑")
        self.btn_delete_session.setToolTip("Hapus sesi aktif")
        self.btn_delete_session.clicked.connect(self._on_delete_session)
        self.btn_clear_session = QPushButton("Bersihkan", self)
        self.btn_clear_session.clicked.connect(self._on_clear_session)
        self.btn_settings = QPushButton("Pengaturan", self)
        self.btn_settings.clicked.connect(self._on_open_settings)

        top_bar.addWidget(self.cmb_session, 1)
        top_bar.addWidget(self.btn_new_session)
        top_bar.addWidget(self.btn_delete_session)
        top_bar.addWidget(self.btn_clear_session)
        top_bar.addWidget(self.btn_settings)
        root.addLayout(top_bar)

        self.chat_area = QPlainTextEdit(self)
        self.chat_area.setReadOnly(True)
        root.addWidget(self.chat_area, 1)

        self.lbl_status = QLabel("Siap.", self)
        self.btn_actions = QPushButton("Rincian Aksi", self)
        self.btn_actions.setToolTip("Lihat semua tool yang dijalankan AI pada sesi ini, lengkap dengan argumen dan hasil.")
        self.btn_actions.clicked.connect(self._on_show_action_details)
        status_row = QHBoxLayout()
        status_row.addWidget(self.lbl_status, 1)
        status_row.addWidget(self.btn_actions)
        root.addLayout(status_row)

        bottom_bar = QHBoxLayout()
        self.txt_prompt = AutoResizingPromptTextEdit(self, min_lines=1, max_lines=5)
        self.txt_prompt.setPlaceholderText("Tanyakan atau beri instruksi geospasial (Enter untuk kirim, Shift+Enter baris baru)...")
        self.txt_prompt.submitRequested.connect(self._on_send_clicked)

        self.btn_send = QPushButton("Kirim", self)
        self.btn_send.clicked.connect(self._on_send_clicked)

        self.btn_stop = QPushButton("Stop", self)
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self._on_stop_clicked)

        bottom_bar.addWidget(self.txt_prompt, 1)
        bottom_bar.addWidget(self.btn_send)
        bottom_bar.addWidget(self.btn_stop)
        root.addLayout(bottom_bar)

        self.setWidget(container)

    def apply_appearance_settings(self) -> None:
        theme_mode = normalize_theme_mode(self.settings.value("GeoAsistenAI/theme", "auto"))
        font_size = normalize_font_size(self.settings.value("GeoAsistenAI/font_size", DEFAULT_FONT_SIZE))
        eff_theme = detect_effective_theme(theme_mode, widget=self)
        pal = QtGui.QPalette(self.palette())
        if eff_theme == "dark":
            pal.setColor(QtGui.QPalette.ColorRole.Window, QColor("#181c23"))
            pal.setColor(QtGui.QPalette.ColorRole.WindowText, QColor("#f8fafc"))
            pal.setColor(QtGui.QPalette.ColorRole.Base, QColor("#202630"))
            pal.setColor(QtGui.QPalette.ColorRole.Text, QColor("#eef3fa"))
            pal.setColor(QtGui.QPalette.ColorRole.Button, QColor("#2a313e"))
            pal.setColor(QtGui.QPalette.ColorRole.ButtonText, QColor("#eef3fa"))
        else:
            pal.setColor(QtGui.QPalette.ColorRole.Window, QColor("#f7f9fc"))
            pal.setColor(QtGui.QPalette.ColorRole.WindowText, QColor("#111827"))
            pal.setColor(QtGui.QPalette.ColorRole.Base, QColor("#ffffff"))
            pal.setColor(QtGui.QPalette.ColorRole.Text, QColor("#1b222c"))
            pal.setColor(QtGui.QPalette.ColorRole.Button, QColor("#ffffff"))
            pal.setColor(QtGui.QPalette.ColorRole.ButtonText, QColor("#1b222c"))
        self.setPalette(pal)
        if not self.windowTitle():
            self.setWindowTitle("GeoAsisten AI by Wasgeo")

        qss = build_dock_stylesheet(theme_mode, font_size, widget=self)
        self.setStyleSheet(qss)

        base_font = QFont(self.font())
        base_font.setPointSize(font_size)
        self.setFont(base_font)
        widgets_to_style = [
            self.chat_area,
            self.txt_prompt,
            self.lbl_status,
            self.cmb_session,
            getattr(self, "btn_delete_session", None),
        ]
        for w in widgets_to_style:
            if w is not None:
                wf = QFont(w.font())
                wf.setPointSize(font_size)
                w.setFont(wf)
        if hasattr(self.txt_prompt, "_adjust_height"):
            self.txt_prompt._adjust_height()
        if hasattr(self, "chat_area") and self.chat_area is not None:
            self._redraw_session_chat()

    def _is_connection_status_query(self, prompt: str) -> bool:
        p = (prompt or "").strip().lower()
        if not p:
            return False
        status_patterns = [
            r"\bsudah terhubung\b",
            r"\bterhubung\b",
            r"\bkoneksi\b",
            r"\bstatus koneksi\b",
            r"\bapakah.*terhubung\b",
            r"\bcek koneksi\b",
            r"\btersambung\b",
            r"\bterkoneksi\b",
        ]
        action_tokens = (
            "muat", "buka", "tambah", "tambahkan", "buffer", "kontur",
            "contour", "clip", "potong", "reproyeksi", "filter", "zoom", "hapus",
        )
        if any(tok in p for tok in action_tokens):
            return False
        return any(re.search(pat, p) for pat in status_patterns)

    def _start_connection_status_check(self, start_perf: float) -> None:
        """Menguji koneksi model aktif secara non-blocking di worker thread."""
        prov_key = str(self.settings.value("GeoAsistenAI/provider", "anthropic")).strip().lower()
        preset = get_provider_preset(prov_key)
        prov_label = str(preset.get("label") or prov_key)
        base_url = sanitize_provider_base_url(
            str(self.settings.value("GeoAsistenAI/base_url", "")),
            str(preset.get("default_base_url", "")),
        )
        api_key, secret_error = load_provider_api_key(self.settings, prov_key)
        if secret_error:
            self._append_chat_block("Sistem", secret_error)
            self._reset_run_state("Tidak dapat membaca API key dengan aman.")
            return
        model_name = str(self.settings.value("GeoAsistenAI/model", "")).strip() or str(preset.get("default_model", ""))

        self._stop_event = threading.Event()
        self._start_phase("Mengecek koneksi model")

        worker = ProviderDiscoveryWorker(
            provider=prov_key,
            base_url=base_url,
            api_key=api_key,
            model=model_name,
            verify_model=True,
            parent=self,
        )
        self._conn_worker = worker

        def _on_conn_done(probe: Dict[str, Any], w: ProviderDiscoveryWorker = worker) -> None:
            if w is not self._conn_worker:
                return
            self._conn_worker = None
            if self._stop_event is not None and self._stop_event.is_set():
                self._reset_run_state("Dihentikan oleh pengguna.")
                return

            elapsed = time.perf_counter() - start_perf
            self._reset_run_state("Siap.")
            if probe.get("ok"):
                active_m = str(probe.get("selected_model") or model_name).strip()
                reply_txt = (
                    f"Ya, sudah benar terkoneksi ke model '{active_m}' ({prov_label}). "
                    f"{probe.get('message', '')}"
                ).strip()
            else:
                err_detail = str(probe.get("message") or "Gagal terhubung ke model.")
                diagnosed = format_error_with_diagnosis(err_detail, context_hint="Koneksi Model")
                reply_txt = (
                    f"Belum berhasil terkoneksi ke model '{model_name}' ({prov_label}).\n"
                    f"{diagnosed}"
                ).strip()

            json_payload = json.dumps(
                {"penjelasan": reply_txt, "lanjutkan_langkah": False},
                ensure_ascii=False,
            )
            self._current_history().append({"role": "assistant", "content": json_payload})
            self._refresh_session_memory()
            self._append_chat_block("GeoAsisten", reply_txt, duration_sec=elapsed)

        worker.completed.connect(_on_conn_done)
        worker.finished.connect(worker.deleteLater)
        worker.start()

    def _current_history(self) -> List[Dict[str, str]]:
        return self.sessions.setdefault(self.current_session, [])

    def _current_artifacts(self) -> Dict[str, Any]:
        return self.session_artifacts.setdefault(self.current_session, {})

    def _current_step_log(self) -> List[str]:
        return self.session_step_logs.setdefault(self.current_session, [])

    def _current_action_entries(self) -> List[Dict[str, Any]]:
        return self.session_action_entries.setdefault(self.current_session, [])

    def _update_action_button(self) -> None:
        btn = getattr(self, "btn_actions", None)
        if btn is None:
            return
        total = sum(int(e.get("count", 0)) for e in self._current_action_entries())
        btn.setText(f"Rincian Aksi ({total})" if total else "Rincian Aksi")

    def _record_action_entries(self, observations: List[Dict[str, Any]], visible_log: List[str]) -> None:
        """Simpan ringkasan dan rincian aksi untuk tombol Rincian Aksi (tidak ditulis ke chat)."""
        if not visible_log:
            return
        try:
            secret, _secret_error = load_provider_api_key(self.settings, str(self.settings.value("GeoAsistenAI/provider", "anthropic")))
            summary = build_action_summary(self._step_index, observations, visible_log, secret)
            detail = _mask_sensitive_text("\n\n".join(visible_log), secret)
            entries = self._current_action_entries()
            entries.append({
                "pos": len(self._current_history()),
                "step": self._step_index,
                "time": time.strftime("%H:%M:%S"),
                "count": len(observations),
                "summary": summary,
                "detail": detail,
            })
            if len(entries) > MAX_ACTION_ENTRIES_PER_SESSION:
                del entries[: len(entries) - MAX_ACTION_ENTRIES_PER_SESSION]
            self._update_action_button()
        except Exception as exc:
            # Gagal menampilkan rincian tidak boleh mengganggu alur eksekusi tool.
            try:
                QgsMessageLog.logMessage(f"Gagal menampilkan rincian aksi: {exc}", "GeoAsisten AI", Qgis.MessageLevel.Warning, False)
            except Exception:
                pass

    def _on_show_action_details(self) -> None:
        dlg = ActionDetailsDialog(self.current_session, list(self._current_action_entries()), self)
        _run = getattr(dlg, "exec", None) or dlg.exec_
        _run()

    def _current_memory(self) -> str:
        return self.session_memories.get(self.current_session, "")

    def _refresh_session_memory(self) -> None:
        hist = self._current_history()
        user_notes: List[str] = []
        for m in hist:
            if m.get("role") == "user":
                txt = (m.get("content") or "").strip().replace("\n", " ")
                if txt and not txt.startswith("Observasi eksekusi langkah ke-"):
                    user_notes.append(txt[:140])
        recent_users = " | ".join(user_notes[-5:])
        logs = " ; ".join(self._current_step_log()[-6:])
        parts = []
        if recent_users:
            parts.append(f"Riwayat instruksi pengguna: {recent_users}")
        if logs:
            parts.append(f"Kemajuan langkah: {logs}")
        self.session_memories[self.current_session] = "\n".join(parts)

    def _refresh_session_combo(self) -> None:
        self.cmb_session.blockSignals(True)
        self.cmb_session.clear()
        for name in self.sessions.keys():
            self.cmb_session.addItem(name)
        idx = self.cmb_session.findText(self.current_session)
        if idx >= 0:
            self.cmb_session.setCurrentIndex(idx)
        self.cmb_session.blockSignals(False)

    def _reset_run_state(self, status_text: str = "Siap.") -> None:
        self._think_timer.stop()
        if self._stop_event is not None:
            self._stop_event.set()
        self._conn_worker = None
        self._is_running = False
        self._step_index = 0
        self._fix_attempts = 0
        self._empty_code_nudges = 0
        self._truncation_nudges = 0
        self._empty_resp_retries = 0
        self._last_progress_sig = ""
        self._stagnant_count = 0
        self._current_user_prompt = ""
        self._active_phase_label = "Berpikir"
        self.btn_send.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.lbl_status.setText(status_text)

    def _on_think_timer_tick(self) -> None:
        if not self._is_running:
            self._think_timer.stop()
            return
        elapsed = time.perf_counter() - self._turn_start_perf
        self.lbl_status.setText(f"• {self._active_phase_label}... ({_format_duration(elapsed)})")

    def _start_phase(self, phase_label: str) -> None:
        self._is_running = True
        self._active_phase_label = phase_label
        self._turn_start_perf = time.perf_counter()
        self.btn_send.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.lbl_status.setText(f"• {phase_label}... (0.0 dtk)")
        if not self._think_timer.isActive():
            self._think_timer.start()

    def _append_chat_block(self, sender: str, text: str, duration_sec: Optional[float] = None) -> None:
        theme_mode = normalize_theme_mode(self.settings.value("GeoAsistenAI/theme", "auto"))
        eff_theme = detect_effective_theme(theme_mode, widget=self)
        font_size = normalize_font_size(self.settings.value("GeoAsistenAI/font_size", DEFAULT_FONT_SIZE))
        dur_badge = f" [{_format_duration(duration_sec)}]" if duration_sec is not None else ""
        safe_sender = html.escape(sender)
        safe_body = html.escape(text or "").replace("\n", "<br>")

        if eff_theme == "dark":
            sender_color = "#93c5fd" if sender == "GeoAsisten" else ("#fcd34d" if sender == "Sistem" else "#f8fafc")
            body_color = "#e6ecf5"
            meta_color = "#9aa7bd"
        else:
            sender_color = "#1d4ed8" if sender == "GeoAsisten" else ("#b45309" if sender == "Sistem" else "#0f172a")
            body_color = "#1b222c"
            meta_color = "#64748b"

        block_html = (
            f"<div style='margin-bottom:8px;font-size:{font_size}pt;line-height:1.4;color:{body_color};'>"
            f"<b style='color:{sender_color};'>{safe_sender}</b>"
            f"<span style='color:{meta_color};font-size:{font_size}pt;'>{html.escape(dur_badge)}</span><br>"
            f"<span style='color:{body_color};font-size:{font_size}pt;'>{safe_body}</span>"
            f"</div>"
        )
        self.chat_area.appendHtml(block_html)
        sb = self.chat_area.verticalScrollBar()
        if sb is not None:
            sb.setValue(sb.maximum())

    def _redraw_session_chat(self) -> None:
        self.chat_area.clear()
        for msg in self._current_history():
            role = msg.get("role", "")
            content = msg.get("content", "")
            if role == "user":
                if content.startswith("Observasi eksekusi langkah ke-") or content.startswith("Eksekusi langkah ke-"):
                    continue
                self._append_chat_block("Anda", content)
            elif role == "assistant":
                try:
                    parsed = extract_json_object(content)
                    penj = parsed.get("penjelasan") or content
                except Exception:
                    penj = content
                self._append_chat_block("GeoAsisten", penj)
        self._update_action_button()

    def _on_new_session(self) -> None:
        self._reset_run_state("Siap.")
        idx = len(self.sessions) + 1
        name = f"Sesi {idx}"
        while name in self.sessions:
            idx += 1
            name = f"Sesi {idx}"
        self.sessions[name] = []
        self.session_memories[name] = ""
        self.session_artifacts[name] = {}
        self.session_step_logs[name] = []
        self.session_action_entries[name] = []
        self.current_session = name
        self._refresh_session_combo()
        self.chat_area.clear()
        self._update_action_button()

    def _on_session_changed(self, new_name: str) -> None:
        if not new_name or new_name == self.current_session:
            return
        self._reset_run_state("Siap.")
        self.current_session = new_name
        self.sessions.setdefault(new_name, [])
        self.session_memories.setdefault(new_name, "")
        self.session_artifacts.setdefault(new_name, {})
        self.session_step_logs.setdefault(new_name, [])
        self.session_action_entries.setdefault(new_name, [])
        self._redraw_session_chat()

    def _on_clear_session(self) -> None:
        self._reset_run_state("Siap.")
        self.sessions[self.current_session] = []
        self.session_memories[self.current_session] = ""
        self.session_artifacts[self.current_session] = {}
        self.session_step_logs[self.current_session] = []
        self.session_action_entries[self.current_session] = []
        self.chat_area.clear()
        self._update_action_button()

    def _on_delete_session(self) -> None:
        target = self.current_session
        if not target:
            return
        self._reset_run_state("Siap.")
        self.sessions.pop(target, None)
        self.session_memories.pop(target, None)
        self.session_artifacts.pop(target, None)
        self.session_step_logs.pop(target, None)
        self.session_action_entries.pop(target, None)

        if not self.sessions:
            self.sessions["Sesi 1"] = []
            self.session_memories["Sesi 1"] = ""
            self.session_artifacts["Sesi 1"] = {}
            self.session_step_logs["Sesi 1"] = []
            self.session_action_entries["Sesi 1"] = []
            self.current_session = "Sesi 1"
        else:
            self.current_session = next(iter(self.sessions.keys()))

        self._refresh_session_combo()
        self._redraw_session_chat()

    def _on_open_settings(self) -> None:
        dlg = GeoAsistenSettingsDialog(self.settings, self)
        _run = getattr(dlg, "exec", None) or dlg.exec_
        if _run() == QDialog.DialogCode.Accepted:
            self.apply_appearance_settings()

    def _on_stop_clicked(self) -> None:
        if self._stop_event is not None:
            self._stop_event.set()
        self._reset_run_state("Dihentikan oleh pengguna.")
        self._append_chat_block("Sistem", "Proses dihentikan oleh pengguna.")

    def _on_send_clicked(self) -> None:
        if self._is_running:
            return
        prompt = self.txt_prompt.toPlainText().strip()
        if not prompt:
            return

        self.txt_prompt.clear()

        active_provider = str(self.settings.value("GeoAsistenAI/provider", "anthropic")).strip().lower()
        active_secret, _secret_error = load_provider_api_key(self.settings, active_provider)
        safe_prompt_display = _mask_sensitive_text(prompt, active_secret)
        self._current_history().append({"role": "user", "content": safe_prompt_display})
        self._append_chat_block("Anda", safe_prompt_display)

        if self._is_connection_status_query(prompt):
            self._start_connection_status_check(time.perf_counter())
            return

        self._current_user_prompt = prompt
        self._step_index = 0
        self._fix_attempts = 0
        self._empty_code_nudges = 0
        self._truncation_nudges = 0
        self._empty_resp_retries = 0
        self._last_progress_sig = ""
        self._stagnant_count = 0
        self._stop_event = threading.Event()
        self.confirm_bridge.set_stop_event(self._stop_event)

        self._refresh_session_memory()
        self._invoke_ai(phase_label="Prepare & Analyse")

    def _looks_like_action_request(self, prompt: str) -> bool:
        p = (prompt or "").lower()
        keywords = (
            "tambah",
            "tambahkan",
            "muat",
            "buka",
            "load",
            "add",
            "buffer",
            "kontur",
            "contour",
            "clip",
            "potong",
            "reproyeksi",
            "reproject",
            "filter",
            "zoom",
            "hapus",
            "simpan",
            "save",
            "layer aktif",
            "aktif",
            "projek",
            "project",
            "folder",
            "simbologi",
            "symbology",
            "warna",
            "graduasi",
            "graduated",
            "kategori",
            "categorized",
            "layout",
            "peta cetak",
            "export",
            "ekspor",
            "informasi",
            "detail",
            "metadata",
            "atribut",
            "info layer",
            "cek ",
            ".shp",
            ".gpkg",
            ".tif",
            ".geojson",
            ".pdf",
            ".png",
        )
        return any(k in p for k in keywords)

    def _configured_max_tool_calls(self) -> int:
        """Batas pemanggilan per putaran; tidak membatasi jumlah tool di registry."""
        try:
            value = int(self.settings.value("GeoAsistenAI/max_tool_calls_per_response", 20))
        except Exception:
            value = 20
        return max(1, min(value, 100))

    def _build_messages_for_ai(self) -> List[Dict[str, str]]:
        fresh_ctx = get_qgis_project_context(self._current_artifacts())
        artifacts = self._current_artifacts()
        ws = artifacts.get("_agent_workspace_state")
        if not isinstance(ws, AgentWorkspaceState):
            ws = AgentWorkspaceState()
            artifacts["_agent_workspace_state"] = ws
        ws.sync_project()
        ws.processing_history = list(artifacts.get("_processing_algorithm_history", [])[-20:])
        memory_parts = [self._current_memory()]
        memory_parts.append(ws.to_prompt_section())
        plan = artifacts.get("_agent_plan") or []
        if plan:
            memory_parts.append("## Active Agent Plan\n" + json.dumps(plan, ensure_ascii=False))
        max_tool_calls = self._configured_max_tool_calls()
        tool_catalog = ""
        catalog_tools = build_agent_tools(
            confirm_bridge=self.confirm_bridge,
            stop_event=self._stop_event,
            artifacts=artifacts,
            step_log=self._current_step_log(),
        )
        catalog_lines = []
        for tool_name in sorted(
            name for name, fn in catalog_tools.items()
            if name.startswith("tool_")
            and name not in ("tool_dispatch", "tool_list_available")
            and callable(fn)
        ):
            try:
                signature = str(inspect.signature(catalog_tools[tool_name]))
            except Exception:
                signature = "(...)"
            doc = (inspect.getdoc(catalog_tools[tool_name]) or "").strip().splitlines()
            description = f" — {doc[0][:180]}" if doc else ""
            catalog_lines.append(f"- {tool_name}{signature}{description}")
        tool_catalog = "\n".join(catalog_lines)
        sys_prompt = build_system_prompt(
            context=fresh_ctx,
            session_memory="\n\n".join(x for x in memory_parts if x),
            step_log=self._current_step_log(),
            tool_catalog=tool_catalog,
            max_tool_calls=max_tool_calls,
        )
        msgs: List[Dict[str, str]] = [{"role": "system", "content": sys_prompt}]
        recent = self._current_history()[-MAX_HISTORY_MESSAGES:]
        for item in recent:
            r = item.get("role")
            c = item.get("content")
            if r in ("user", "assistant") and isinstance(c, str) and c.strip():
                # Anthropic/Gemini menolak percakapan yang diawali pesan assistant
                # (terjadi saat riwayat dipotong oleh MAX_HISTORY_MESSAGES).
                if r == "assistant" and len(msgs) == 1:
                    continue
                msgs.append({"role": r, "content": c})
        return msgs

    def _invoke_ai(self, phase_label: str = "Berpikir") -> None:
        if self._stop_event is not None and self._stop_event.is_set():
            self._reset_run_state("Dihentikan oleh pengguna.")
            return

        provider = str(self.settings.value("GeoAsistenAI/provider", "anthropic"))
        preset = get_provider_preset(provider)
        base_url = str(self.settings.value("GeoAsistenAI/base_url", "")) or str(preset.get("default_base_url", ""))
        api_key, secret_error = load_provider_api_key(self.settings, provider)
        if secret_error:
            self._append_chat_block("Sistem", secret_error)
            self._reset_run_state("Tidak dapat membaca API key dengan aman.")
            return
        model = str(self.settings.value("GeoAsistenAI/model", "")) or str(preset.get("default_model", ""))

        self._start_phase(phase_label)
        messages = self._build_messages_for_ai()

        worker = AIWorker(
            provider=provider,
            api_key=api_key,
            base_url=base_url,
            model=model,
            messages=messages,
            stop_event=self._stop_event,
            parent=self,
        )
        worker.finished_response.connect(lambda raw, sec, w=worker: self._on_ai_finished(raw, sec, w))
        worker.error_occurred.connect(lambda err, sec, w=worker: self._on_ai_error(err, sec, w))
        worker.finished.connect(worker.deleteLater)
        self._worker = worker
        worker.start()

    def _on_ai_error(self, err_msg: str, elapsed_sec: float, worker: Optional[AIWorker] = None) -> None:
        if worker is not None and worker is not self._worker:
            return
        self._worker = None
        if self._stop_event is not None and self._stop_event.is_set():
            self._reset_run_state("Dihentikan oleh pengguna.")
            return
        self._reset_run_state("Terjadi kendala.")
        diagnosed = format_error_with_diagnosis(err_msg, context_hint="Respons AI")
        self._append_chat_block("GeoAsisten", f"Maaf, terjadi kendala:\n{diagnosed}", duration_sec=elapsed_sec)

    def _execute_structured_tool_calls(self, tool_calls: List[Dict[str, Any]], penjelasan: str, ai_elapsed_sec: float) -> None:
        """Jalankan hanya tool yang secara eksplisit diizinkan; tidak pernah fallback ke exec()."""
        MAX_TOOL_CALLS_PER_RESPONSE = self._configured_max_tool_calls()
        if not isinstance(tool_calls, list) or not tool_calls:
            self._append_chat_block("GeoAsisten", penjelasan or "Selesai.", duration_sec=ai_elapsed_sec)
            self._refresh_session_memory()
            self._reset_run_state("Selesai.")
            return
        if len(tool_calls) > MAX_TOOL_CALLS_PER_RESPONSE:
            self._append_chat_block("GeoAsisten", f"Permintaan ditolak: jumlah pemanggilan tool dalam satu respons ({len(tool_calls)}) melebihi batas konfigurasi {MAX_TOOL_CALLS_PER_RESPONSE}. Ini bukan batas jumlah tool yang tersedia.", duration_sec=ai_elapsed_sec)
            self._reset_run_state("Dibatasi untuk keamanan.")
            return
        if self._step_index >= MAX_AGENT_STEPS:
            self._append_chat_block("GeoAsisten", "Batas langkah agent tercapai. Proses dihentikan.", duration_sec=ai_elapsed_sec)
            self._reset_run_state("Batas langkah tercapai.")
            return

        tools = build_agent_tools(
            confirm_bridge=self.confirm_bridge,
            stop_event=self._stop_event,
            artifacts=self._current_artifacts(),
            step_log=self._current_step_log(),
        )
        allowed_tools = {name for name, fn in tools.items() if name.startswith("tool_") and name not in ("tool_dispatch", "tool_list_available") and callable(fn)}
        allowed_tools = {name for name in allowed_tools if callable(tools.get(name))}
        observations: List[Dict[str, Any]] = []
        visible_log: List[str] = []
        self._step_index += 1
        dispatcher = tools.get("tool_dispatch")
        if not callable(dispatcher):
            raise RuntimeError("Tool dispatcher tidak tersedia; tidak ada fallback ke exec().")
        for index, call in enumerate(tool_calls, 1):
            if self._stop_event is not None and self._stop_event.is_set():
                raise UserCancelledError("Permintaan dibatalkan oleh pengguna.")
            if not isinstance(call, dict):
                observations.append({"index": index, "success": False, "error": "Struktur pemanggilan tool tidak valid."})
                visible_log.append(f"{index}. [nama tidak valid]\n   Status: GAGAL\n   Kesalahan: Struktur pemanggilan tool tidak valid.")
                continue
            name = str(call.get("name") or "").strip()
            arguments = call.get("arguments", {})
            if name not in allowed_tools:
                observations.append({"index": index, "name": name[:100], "success": False, "error": "Tool tidak diizinkan atau tidak tersedia."})
                visible_log.append(f"{index}. {name[:100]}\n   Status: DITOLAK\n   Kesalahan: Tool tidak diizinkan atau tidak tersedia.")
                continue
            if not isinstance(arguments, dict):
                observations.append({"index": index, "name": name, "success": False, "error": "Argumen harus berupa objek JSON."})
                visible_log.append(f"{index}. {name}\n   Status: GAGAL\n   Kesalahan: Argumen harus berupa objek JSON.")
                continue

            # Normalisasi terarah: hanya permintaan INTERPOLASI RASTER yang
            # memaksa kata kunci raster pada pencarian algoritma. Pencarian
            # interpolasi umum tetap memakai query asli dari AI.
            original_arguments = dict(arguments)
            user_request = str(getattr(self, "_current_user_prompt", "") or "").lower()
            is_interpolation_request = bool(re.search(r"\b(interpolasi|interpolation)\b", user_request))
            is_raster_request = bool(re.search(r"\b(raster|dem|permukaan)\b", user_request))
            if (
                is_interpolation_request
                and is_raster_request
                and name in ("tool_discover_algorithms", "tool_search_algorithms")
            ):
                arguments = dict(arguments)
                ai_query = str(arguments.get("query") or "").strip()
                if not ai_query:
                    ai_query = "interpolasi"
                if not re.search(r"\b(raster|dem|permukaan)\b", ai_query.lower()):
                    ai_query = ai_query + " raster"
                arguments["query"] = ai_query

            try:
                arg_size = len(json.dumps(arguments, ensure_ascii=False, default=str))
            except Exception:
                arg_size = 10**9
            if arg_size > 32000:
                observations.append({"index": index, "name": name, "success": False, "error": "Ukuran argumen melebihi batas 32 KB."})
                visible_log.append(f"{index}. {name}\n   Status: DITOLAK\n   Kesalahan: Ukuran argumen melebihi batas 32 KB.")
                continue
            try:
                result = dispatcher(name, arguments)
                safe_result = _sanitize_for_json(result)
                # Hindari mengirim objek/hasil yang terlalu besar ke model.
                result_json = json.dumps(safe_result, ensure_ascii=False, default=str)
                if len(result_json) > 10000:
                    safe_result = {"truncated": True, "preview": result_json[:9500], "original_chars": len(result_json)}
                observations.append({"index": index, "name": name, "arguments": arguments, "success": True, "result": safe_result})
                self._current_step_log().append(f"[Tool {index}] {name}: berhasil.")
                secret, _secret_error = load_provider_api_key(self.settings, str(self.settings.value("GeoAsistenAI/provider", "anthropic")))
                arg_preview = _mask_sensitive_text(json.dumps(_sanitize_for_json(arguments), ensure_ascii=False, default=str), secret)
                result_preview = _mask_sensitive_text(json.dumps(safe_result, ensure_ascii=False, default=str), secret)
                original_preview = _mask_sensitive_text(json.dumps(_sanitize_for_json(original_arguments), ensure_ascii=False, default=str), secret)
                arg_log = f"   Argumen AI: {original_preview[:500]}\n   Argumen efektif: {arg_preview[:700]}\n" if original_arguments != arguments else f"   Argumen: {arg_preview[:700]}\n"
                visible_log.append(
                    f"{index}. {name}\n{arg_log}   Status: BERHASIL\n   Hasil: {result_preview[:1400]}"
                )
            except Exception as exc:
                secret, _secret_error = load_provider_api_key(self.settings, str(self.settings.value("GeoAsistenAI/provider", "anthropic")))
                err = _mask_sensitive_text(str(exc), secret)
                observations.append({"index": index, "name": name, "arguments": arguments, "success": False, "error": err[:1800]})
                self._current_step_log().append(f"[Tool {index}] {name}: gagal ({err[:240]}).")
                secret, _secret_error = load_provider_api_key(self.settings, str(self.settings.value("GeoAsistenAI/provider", "anthropic")))
                arg_preview = _mask_sensitive_text(json.dumps(_sanitize_for_json(arguments), ensure_ascii=False, default=str), secret)
                original_preview = _mask_sensitive_text(json.dumps(_sanitize_for_json(original_arguments), ensure_ascii=False, default=str), secret)
                arg_log = f"   Argumen AI: {original_preview[:500]}\n   Argumen efektif: {arg_preview[:700]}\n" if original_arguments != arguments else f"   Argumen: {arg_preview[:700]}\n"
                visible_log.append(
                    f"{index}. {name}\n{arg_log}   Status: GAGAL\n   Kesalahan: {err[:1400]}"
                )

        # Rincian aksi dibuka pengguna lewat tombol "Rincian Aksi" (tidak ditulis ke chat).
        # Salinan juga disimpan ke QGIS Message Log untuk audit/debug.
        if visible_log:
            try:
                QgsMessageLog.logMessage(
                    "RINCIAN EKSEKUSI TOOL\n\n" + "\n\n".join(visible_log),
                    "GeoAsisten AI",
                    Qgis.MessageLevel.Info,
                    False,
                )
            except Exception:
                # Kegagalan pencatatan tidak boleh mengganggu alur eksekusi tool.
                pass

        self._record_action_entries(observations, visible_log)

        envelope = {
            "jenis": "observasi_tool_geoasisten",
            "langkah": self._step_index,
            "hasil": observations,
            "instruksi": "Gunakan hasil aktual di atas. Jika masih diperlukan tindakan, keluarkan tool_calls berikutnya. Jika selesai atau perlu klarifikasi, tool_calls=[] dan jelaskan hasilnya. Bandingkan dengan permintaan ASLI pengguna: bila permintaan itu meminta menjalankan algoritma atau tindakan lain dan tindakan tersebut BELUM berhasil dipanggil (inspeksi saja belum cukup), keluarkan tool_calls berikutnya sekarang dan jangan menutup dengan penjelasan parameter. Jangan keluarkan kode Python.",
        }
        self._current_history().append({"role": "user", "content": json.dumps(envelope, ensure_ascii=False, default=str)[:14000]})
        self._refresh_session_memory()
        self._invoke_ai(phase_label=f"Tool-Only Observe (Langkah {self._step_index})")

    def _on_ai_finished(self, raw_text: str, ai_elapsed_sec: float, worker: Optional[AIWorker] = None) -> None:
        if worker is not None and worker is not self._worker:
            return
        self._worker = None
        if self._stop_event is not None and self._stop_event.is_set():
            self._reset_run_state("Dihentikan oleh pengguna.")
            return

        self._think_timer.stop()
        exec_start = time.perf_counter()

        # --- Ketahanan lintas model: respons kosong atau terpotong batas token ---
        if (
            not str(raw_text or "").strip()
            and self._empty_resp_retries < 1
            and self._step_index < MAX_AGENT_STEPS
        ):
            self._empty_resp_retries += 1
            self._invoke_ai(phase_label="Mengulang Permintaan (respons kosong)")
            return
        if (
            worker is not None
            and getattr(worker, "truncated", False)
            and not response_json_is_complete(raw_text)
            and self._truncation_nudges < 1
            and self._step_index < MAX_AGENT_STEPS
        ):
            self._truncation_nudges += 1
            partial = str(raw_text or "").strip()
            if len(partial) > 1200:
                partial = partial[:1200] + " ...[terpotong]"
            self._current_history().append({"role": "assistant", "content": partial})
            self._current_history().append({
                "role": "user",
                "content": (
                    "Respons sebelumnya terpotong karena terlalu panjang sehingga JSON tidak lengkap. "
                    "Kirim ulang SATU objek JSON yang lengkap dan valid. Gunakan tool_calls "
                    "dan jangan isi kode Python. "
                    "Kerjakan satu tahap saja dan hindari penjelasan panjang."
                ),
            })
            self._refresh_session_memory()
            self._invoke_ai(phase_label="Memperbaiki Respons Terpotong")
            return

        try:
            parsed = extract_json_object(raw_text)
        except Exception as exc:
            self._reset_run_state("Gagal memparse respons AI.")
            diagnosed = format_error_with_diagnosis(f"Respons AI tidak dapat dibaca: {exc}", context_hint="Format Respons")
            self._append_chat_block("GeoAsisten", diagnosed, duration_sec=ai_elapsed_sec)
            return

        penjelasan = str(parsed.get("penjelasan") or "").strip()
        # Hanya tool_calls terstruktur yang diproses; teks lain dari model tidak pernah dieksekusi.
        self._current_history().append({"role": "assistant", "content": raw_text})
        try:
            self._execute_structured_tool_calls(parsed.get("tool_calls") or [], penjelasan, ai_elapsed_sec)
        except UserCancelledError as cancel_exc:
            self._reset_run_state("Dibatalkan oleh pengguna.")
            self._append_chat_block("Sistem", str(cancel_exc))
        except Exception as tool_exc:
            diagnosed = format_error_with_diagnosis(str(tool_exc), context_hint="Tool-Only Execution")
            self._append_chat_block("GeoAsisten", f"Tool-Only dihentikan karena kesalahan: {diagnosed}", duration_sec=ai_elapsed_sec)
            self._reset_run_state("Selesai dengan error.")

    def closeEvent(self, event) -> None:
        self._reset_run_state("Ditutup.")
        self.closingPlugin.emit()
        super().closeEvent(event)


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
            sanitize_provider_base_url("https://user:pass@example.com")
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

    # Poin 5: uji migrasi legacy -> encrypted auth settings, baca ulang, lalu bersihkan.
    auth_test_provider = "geoasisten_security_test"
    auth_test_secret = "GeoAsisten-Security-Test-Do-Not-Use"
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
            _LEGACY_API_KEY_SETTING: auth_test_secret,
        })
        migrated_secret, migration_error = load_provider_api_key(fake_settings, auth_test_provider)
        ref_created = bool(fake_settings.value(auth_test_ref, False))
        legacy_removed = not fake_settings.value(_LEGACY_API_KEY_SETTING, "")
        plaintext_not_in_settings = auth_test_secret not in [str(v) for v in fake_settings.values.values()]
        reread_secret, reread_error = load_provider_api_key(fake_settings, auth_test_provider)
        migration_ok = (migrated_secret == auth_test_secret and not migration_error and ref_created
                        and legacy_removed and plaintext_not_in_settings
                        and reread_secret == auth_test_secret and not reread_error)
        # Bersihkan secret dan referensi pengujian dari Authentication Manager.
        save_provider_api_key(fake_settings, auth_test_provider, "")
        record("P5_api_key_at_rest_encryption", migration_ok,
               "Migrasi key uji dari setting lama ke QgsAuthManager terenkripsi, verifikasi baca ulang, dan penghapusan plaintext berhasil."
               if migration_ok else "Migrasi/round-trip gagal: " + (migration_error or reread_error or "hasil verifikasi tidak cocok"))
    except Exception as exc:
        try:
            if manager is not None:
                manager.removeAuthSetting(auth_test_key)
        except Exception:
            pass
        results.append({"test": "P5_api_key_at_rest_encryption", "status": "WARNING",
                        "detail": "Tidak dapat menguji migrasi penyimpanan terenkripsi. Pastikan Authentication Manager aktif dan master password QGIS tersedia. Detail: " + str(exc)[:220]})

    passed = sum(1 for item in results if item["status"] == "PASS")
    failed = sum(1 for item in results if item["status"] == "FAIL")
    warnings = sum(1 for item in results if item["status"] == "WARNING")
    return {"success": failed == 0 and warnings == 0, "passed": passed, "failed": failed,
            "warnings": warnings, "total": len(results), "results": results,
            "note": "API key kini disimpan melalui QgsAuthManager dengan enkripsi. Jika uji P5 WARNING, periksa status Authentication Manager dan master password QGIS."}
