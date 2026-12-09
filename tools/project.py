# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Tool proyek QGIS: simpan, proyek baru, dan buka proyek."""

import os
from typing import Any, Dict, List

from qgis.core import (
    QgsProject,
)

from .context import ToolContext
from ..core.safe_utils import swallow


def build_project_tools(ctx: ToolContext, shared: Dict[str, Any]) -> Dict[str, Any]:
    """Tool proyek QGIS: simpan, proyek baru, dan buka proyek."""
    _check_stop = ctx.check_stop
    _log_step = ctx.log_step
    artifacts = ctx.artifacts
    confirm_bridge = ctx.confirm_bridge
    confirm_action = ctx.confirm_action
    _refresh_canvas = shared["_refresh_canvas"]

    def tool_save_project(output_path: str) -> Dict[str, Any]:
        """Menyimpan proyek QGIS saat ini ke file .qgz atau .qgs (setara Project > Save As).

        - output_path wajib path absolut; ekstensi hanya .qgz atau .qgs (tanpa ekstensi -> .qgz).
        - File yang sudah ada TIDAK ditimpa tanpa persetujuan pengguna (dialog konfirmasi).
        - Hasil diverifikasi: file ada, ukuran > 0, dan isinya berupa proyek QGIS yang utuh.
        - Layer sementara (memory) dan layer yang bersumber dari folder Temp dilaporkan di
          'warnings' karena isinya hilang/tidak terbaca saat proyek dibuka lagi.
        - Setelah berhasil, proyek aktif QGIS memakai path baru (perilaku Save As).
        """
        import tempfile
        import zipfile
        _check_stop()

        clean_out = (output_path or "").strip().replace("\\", "/")
        if not clean_out:
            raise RuntimeError("Path file tujuan proyek belum diisi. Minta pengguna menyebut path lengkap, mis. D:/folder/proyek.qgz.")
        if not os.path.isabs(clean_out):
            raise RuntimeError("Path penyimpanan proyek harus berupa path lengkap/absolut.")

        ext = os.path.splitext(clean_out)[1].lower()
        if not ext:
            clean_out += ".qgz"
            ext = ".qgz"
        if ext not in (".qgz", ".qgs"):
            raise RuntimeError("Ekstensi proyek harus .qgz atau .qgs.")
        if os.path.isdir(clean_out):
            raise RuntimeError(f"Path tujuan '{clean_out}' adalah folder, bukan file.")

        out_dir = os.path.dirname(clean_out)
        if not out_dir or not os.path.isdir(out_dir):
            raise RuntimeError(f"Folder tujuan '{out_dir}' tidak ditemukan. Pilih folder yang sudah tersedia.")
        if not os.access(out_dir, os.W_OK):
            raise RuntimeError(f"Folder tujuan '{out_dir}' tidak memiliki izin tulis.")

        proj = QgsProject.instance()

        def _norm(path_value: Any) -> str:
            raw = str(path_value or "").split("|")[0].strip()
            return os.path.normcase(os.path.realpath(os.path.expanduser(raw)))

        # ---- Izin menimpa -------------------------------------------------------------
        overwrite_granted = False
        target_norm = _norm(clean_out)
        if os.path.exists(clean_out):
            if confirm_bridge is None:
                raise RuntimeError(
                    f"File tujuan '{clean_out}' sudah ada dan konfirmasi pengguna tidak tersedia. "
                    "Gunakan nama file lain agar tidak menimpa file lama."
                )
            warn_lines = [f"File proyek '{clean_out}' sudah ada. Timpa dengan proyek saat ini?"]
            try:
                if proj.fileName() and _norm(proj.fileName()) == target_norm:
                    warn_lines.append("File ini adalah file proyek yang sedang terbuka.")
            except Exception as _exc:
                swallow(_exc, 'project')
            warn_lines.append("Isi file lama tidak dapat dikembalikan.")
            overwrite_granted = bool(confirm_action("\n".join(warn_lines)))
            _check_stop()
            if not overwrite_granted:
                raise RuntimeError(
                    f"Penimpaan file '{clean_out}' tidak disetujui pengguna, proyek tidak disimpan. "
                    "Gunakan nama file lain; jangan ulangi permintaan yang sama."
                )

        # Cek ulang tepat sebelum menulis (file bisa muncul setelah pemeriksaan awal).
        if not overwrite_granted and os.path.exists(clean_out):
            raise RuntimeError(
                f"File tujuan '{clean_out}' ternyata sudah ada. Gunakan nama file lain agar tidak menimpa file lama."
            )

        # ---- Peringatan layer yang tidak akan bertahan --------------------------------
        warnings: List[str] = []
        try:
            temp_root = os.path.normcase(os.path.realpath(tempfile.gettempdir()))
            memory_layers: List[str] = []
            temp_layers: List[str] = []
            for other in proj.mapLayers().values():
                try:
                    if other.providerType() == "memory":
                        memory_layers.append(other.name())
                        continue
                    src = _norm(other.source())
                    if src.startswith(temp_root + os.sep):
                        temp_layers.append(other.name())
                except Exception as _exc:
                    swallow(_exc, 'project')
                    continue
            if memory_layers:
                warnings.append(
                    "Layer sementara (memory) tidak tersimpan isinya dan akan kosong/hilang saat proyek dibuka lagi: "
                    + ", ".join(memory_layers) + ". Simpan layer ke file lebih dulu."
                )
            if temp_layers:
                warnings.append(
                    "Layer bersumber dari folder Temp dan dapat hilang saat Temp dibersihkan: "
                    + ", ".join(temp_layers) + ". Simpan hasilnya ke file tetap."
                )
        except Exception as _exc:
            swallow(_exc, 'project')

        _check_stop()
        ok = bool(proj.write(clean_out))
        if not ok:
            err_text = ""
            try:
                err_text = str(proj.error() or "")
            except Exception as _exc:
                swallow(_exc, 'project')
            raise RuntimeError(f"Gagal menyimpan proyek ke '{clean_out}'. {err_text}".strip())

        # ---- Verifikasi hasil ---------------------------------------------------------
        if not os.path.isfile(clean_out):
            raise RuntimeError(f"QGIS melaporkan sukses, tetapi file '{clean_out}' tidak ditemukan di disk.")
        size_bytes = os.path.getsize(clean_out)
        if size_bytes <= 0:
            raise RuntimeError(f"File proyek '{clean_out}' kosong (0 byte).")
        if ext == ".qgz":
            if not zipfile.is_zipfile(clean_out):
                raise RuntimeError(f"File '{clean_out}' bukan arsip .qgz yang valid.")
            with zipfile.ZipFile(clean_out) as zf:
                if zf.testzip() is not None:
                    raise RuntimeError(f"Arsip '{clean_out}' rusak.")
                if not any(n.lower().endswith(".qgs") for n in zf.namelist()):
                    raise RuntimeError(f"Arsip '{clean_out}' tidak berisi berkas proyek (.qgs).")
        else:
            with open(clean_out, "rb") as fh:
                head = fh.read(2048)
            if b"<qgis" not in head:
                raise RuntimeError(f"File '{clean_out}' tidak tampak seperti proyek QGIS yang valid.")

        size_kb = round(size_bytes / 1024.0, 1)
        _log_step(
            f"Proyek disimpan ke '{clean_out}' ({size_kb} KB, {len(proj.mapLayers())} layer, terverifikasi"
            f"{', menimpa file lama' if overwrite_granted else ''})."
        )
        return {
            "output_path": clean_out,
            "format": ext.lstrip("."),
            "size_kb": size_kb,
            "layer_count": len(proj.mapLayers()),
            "overwritten": overwrite_granted,
            "verified": True,
            "project_file_now": clean_out,
            "warnings": warnings,
        }

    def _drop_layer_artifacts() -> None:
        for key in list(artifacts.keys()):
            if str(key).startswith("_"):
                continue
            if hasattr(artifacts.get(key), "isValid"):
                artifacts.pop(key, None)

    def _confirm_replace_project(action_label: str) -> None:
        proj = QgsProject.instance()
        layers = list(proj.mapLayers().values())
        dirty = bool(proj.isDirty())
        memory_names = []
        for lyr in layers:
            try:
                if hasattr(lyr, "providerType") and str(lyr.providerType()).lower() == "memory":
                    memory_names.append(lyr.name())
            except Exception as _exc:
                swallow(_exc, 'project')
                continue
        if not dirty and not memory_names:
            return
        if confirm_bridge is None:
            raise RuntimeError(
                f"{action_label} akan menutup proyek yang punya perubahan belum disimpan atau layer sementara, "
                "dan konfirmasi pengguna tidak tersedia sehingga tidak dijalankan."
            )
        lines = [f"{action_label}: proyek saat ini ({proj.fileName() or 'belum pernah disimpan'}) akan ditutup."]
        if dirty:
            lines.append("Ada perubahan yang BELUM disimpan; perubahan itu akan hilang.")
        if memory_names:
            lines.append("Layer sementara (memory) akan hilang: " + ", ".join(memory_names[:8]) + (" ..." if len(memory_names) > 8 else ""))
        lines.append("Lanjutkan?")
        approved = bool(confirm_action("\n".join(lines)))
        _check_stop()
        if not approved:
            raise RuntimeError(
                f"{action_label} tidak disetujui pengguna; proyek tidak diubah. "
                "Jangan mengulanginya atas inisiatif sendiri; bila pengguna memintanya lagi secara eksplisit, ajukan ulang."
            )

    def tool_new_project(title: str = "") -> Dict[str, Any]:
        """Membuat proyek QGIS baru yang kosong (menutup proyek saat ini; meminta konfirmasi bila ada perubahan atau layer sementara)."""
        _check_stop()
        _confirm_replace_project("Proyek baru")
        proj = QgsProject.instance()
        proj.clear()
        clean_title = str(title or "").strip()
        if clean_title:
            proj.setTitle(clean_title)
        _drop_layer_artifacts()
        _refresh_canvas()
        _log_step("Proyek baru dibuat.")
        return {"success": True, "judul": proj.title(), "jumlah_layer": len(proj.mapLayers())}

    def tool_open_project(project_path: str) -> Dict[str, Any]:
        """Membuka berkas proyek .qgz/.qgs (path lengkap); menutup proyek saat ini dan meminta konfirmasi bila ada perubahan atau layer sementara."""
        _check_stop()
        clean = str(project_path or "").strip().replace("\\", "/")
        if not clean:
            raise RuntimeError("Path proyek belum diisi. Minta pengguna menyebut path lengkap, mis. D:/folder/proyek.qgz.")
        if not os.path.isabs(clean):
            raise RuntimeError("Path proyek harus berupa path lengkap/absolut.")
        if os.path.splitext(clean)[1].lower() not in (".qgz", ".qgs"):
            raise RuntimeError("Ekstensi proyek harus .qgz atau .qgs.")
        if not os.path.isfile(clean):
            raise RuntimeError(f"Berkas proyek '{clean}' tidak ditemukan.")
        _confirm_replace_project("Buka proyek")
        proj = QgsProject.instance()
        ok = bool(proj.read(clean))
        if not ok:
            detail = ""
            try:
                detail = str(proj.error() or "")
            except Exception:
                detail = ""
            raise RuntimeError(f"Gagal membuka proyek '{clean}'. {detail}".strip())
        _drop_layer_artifacts()
        _refresh_canvas()
        layers = list(proj.mapLayers().values())
        invalid = [lyr_.name() for lyr_ in layers if hasattr(lyr_, "isValid") and not lyr_.isValid()]
        _log_step(f"Proyek '{clean}' dibuka ({len(layers)} layer).")
        result: Dict[str, Any] = {"success": True, "path": clean, "jumlah_layer": len(layers)}
        if invalid:
            result["layer_tidak_valid"] = invalid[:20]
        return result

    return {
        "tool_save_project": tool_save_project,
        "_drop_layer_artifacts": _drop_layer_artifacts,
        "_confirm_replace_project": _confirm_replace_project,
        "tool_new_project": tool_new_project,
        "tool_open_project": tool_open_project,
    }
