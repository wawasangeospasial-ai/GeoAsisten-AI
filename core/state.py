# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Status bersama agent: pembatalan oleh pengguna dan ringkasan ruang kerja proyek."""

from typing import Any, Dict, List

from qgis.core import (
    QgsProject,
)

from .compat import _LAYER_RASTER, _LAYER_VECTOR
from .text_utils import _sanitize_for_json
from .safe_utils import swallow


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
            except Exception as _exc:
                swallow(_exc, 'state')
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
