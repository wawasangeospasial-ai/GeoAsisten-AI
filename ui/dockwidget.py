# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Panel DockWidget utama dan loop eksekusi agent di QGIS."""

import html
import inspect
import json
import re
import threading
import time
from typing import Any, Dict, List, Optional

from qgis.core import (
    Qgis,
    QgsMessageLog,
    QgsSettings,
)
from qgis.PyQt import QtGui
from qgis.PyQt.QtCore import QTimer, pyqtSignal
from qgis.PyQt.QtGui import QColor, QFont
from qgis.PyQt.QtWidgets import QComboBox, QDialog, QDockWidget, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QToolButton, QVBoxLayout, QWidget

from ..ai.prompts import build_system_prompt
from ..ai.worker import AIWorker
from ..core.actions import MAX_ACTION_ENTRIES_PER_SESSION, build_action_summary
from ..core.confirmation import ConfirmationBridge
from ..core.constants import DEFAULT_FONT_SIZE, MAX_AGENT_STEPS, MAX_HISTORY_MESSAGES
from ..core.project_context import get_qgis_project_context
from ..core.providers import get_provider_preset, sanitize_provider_base_url
from ..core.response_parser import extract_json_object, response_json_is_complete
from ..core.settings_store import load_provider_api_key, normalize_font_size, normalize_theme_mode
from ..core.state import AgentWorkspaceState, UserCancelledError
from ..core.text_utils import _format_duration, _mask_sensitive_text, _sanitize_for_json, format_error_with_diagnosis
from ..tools.__init__ import build_agent_tools
from .settings_dialog import GeoAsistenSettingsDialog, ProviderDiscoveryWorker
from .theme import build_dock_stylesheet, detect_effective_theme
from .widgets import ActionDetailsDialog, AutoResizingPromptTextEdit
from ..core.safe_utils import swallow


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
        """True hanya bila pengguna jelas menanyakan koneksi MODEL AI.

        Kata seperti 'terhubung' juga lazim dipakai pada data (jalan yang terhubung dengan sungai,
        jaringan yang tersambung ke gardu), jadi pesan dialihkan ke tes koneksi hanya jika
        (a) pendek, (b) tidak memuat kata aksi/data, dan (c) menyebut model/AI/API atau berupa
        frasa status yang sangat pendek. Selain itu pesan diteruskan ke AI (arah yang aman).
        """
        p = (prompt or "").strip().lower()
        if not p:
            return False
        words = re.findall(r"[a-z0-9_\-]+", p)
        if not words or len(words) > 12:
            return False
        status_re = re.compile(r"\b(?:ter)?(?:hubung|sambung|koneksi)\w*\b|\bconnect\w*\b|\bstatus koneksi\b")
        if not status_re.search(p):
            return False
        # Kata aksi atau data: pesan ini permintaan kerja/analisis, bukan tanya status koneksi.
        blocked_prefixes = (
            "muat", "buka", "tambah", "buffer", "kontur", "contour", "clip", "potong", "reproyeksi",
            "filter", "zoom", "hapus", "pilih", "seleksi", "select", "hitung", "gabung", "analisis",
            "buat", "tampil", "cari", "temukan", "ukur", "simpan", "ekspor", "export", "layer", "lapisan",
            "jalan", "sungai", "jaringan", "gardu", "database", "postgis", "basis data", "tabel",
            "atribut", "poligon", "garis", "titik", "raster", "peta", "fitur",
        )
        if any(w.startswith(pref) for w in words for pref in blocked_prefixes if " " not in pref):
            return False
        if "basis data" in p:
            return False
        subject_re = re.compile(
            r"\b(?:model|ai|api|llm|plugin|geoasisten|asisten|provider|penyedia|server|internet|"
            r"ollama|lm studio|gemini|openai|anthropic|claude|openrouter)\b"
        )
        if subject_re.search(p):
            return True
        # Tanpa subjek: hanya frasa status sangat pendek, mis. 'cek koneksi', 'sudah terhubung?'.
        return len(words) <= 4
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
            except Exception as _exc:
                swallow(_exc, 'dockwidget')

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
            and name not in (
                "tool_dispatch", "tool_list_available",
                "tool_add_vector_layer", "tool_add_raster_layer",
                "tool_new_project", "tool_open_project",
                "tool_measure_features", "tool_measure_distance", "tool_measure_between_points",
                "tool_set_layer_visibility", "tool_set_layer_opacity",
                "tool_rename_layer", "tool_move_layer",
            )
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
            except Exception as _exc:
                # Kegagalan pencatatan tidak boleh mengganggu alur eksekusi tool.
                swallow(_exc, 'dockwidget')

        self._record_action_entries(observations, visible_log)

        envelope = {
            "jenis": "observasi_tool_geoasisten",
            "langkah": self._step_index,
            "hasil": observations,
            "instruksi": "Gunakan hasil aktual di atas. Jika masih diperlukan tindakan, keluarkan tool_calls berikutnya. Jika selesai atau perlu klarifikasi, tool_calls=[] dan jelaskan hasilnya. Bandingkan dengan permintaan ASLI pengguna: bila permintaan itu meminta menjalankan algoritma atau tindakan lain dan tindakan tersebut BELUM berhasil dipanggil (inspeksi saja belum cukup), keluarkan tool_calls berikutnya sekarang dan jangan menutup dengan penjelasan parameter. Jangan keluarkan kode di luar tool_calls.",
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
                    "dan jangan tulis kode di luar tool_calls. "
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
