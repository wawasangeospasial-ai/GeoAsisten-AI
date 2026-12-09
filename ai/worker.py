# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Worker thread pemanggilan API LLM (OpenAI-compatible, Gemini, Anthropic, Ollama)
dan loop agent."""

import json
import socket
import threading
import time
from typing import Any, Dict, List, Optional
import urllib.error
import urllib.parse
import urllib.request

from qgis.core import (
    QgsSettings,
)
from qgis.PyQt.QtCore import QObject, QThread, pyqtSignal

from ..core.http_utils import read_limited_response
from ..core.providers import get_provider_preset, sanitize_provider_base_url
from ..core.state import UserCancelledError
from ..core.text_utils import _mask_sensitive_text
from ..core.safe_utils import safe_urlopen


try:
    from openai import OpenAI  # type: ignore
except Exception:
    OpenAI = None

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
                with safe_urlopen(req, timeout=self._timeout()) as resp:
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
