# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Dialog pengaturan koneksi provider AI."""

from typing import Any, Dict, List, Optional

from qgis.core import (
    QgsSettings,
)
from qgis.PyQt.QtCore import QObject, QThread, QTimer, pyqtSignal
from qgis.PyQt.QtWidgets import QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox, QVBoxLayout, QWidget

from ..ai.provider_api import probe_provider_connection
from ..core.constants import DEFAULT_FONT_SIZE, MAX_FONT_SIZE, MIN_FONT_SIZE, THEME_OPTIONS
from ..core.providers import PROVIDER_PRESETS, get_provider_preset, sanitize_provider_base_url
from ..core.settings_store import load_cached_provider_models, load_provider_api_key, normalize_font_size, normalize_theme_mode, save_cached_provider_models, save_provider_api_key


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
