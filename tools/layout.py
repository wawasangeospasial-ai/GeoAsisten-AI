# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Tool layout peta (A4) dan ekspor layout."""

import os
import re
import time
from typing import Any, Dict

from qgis.core import (
    QgsApplication,
    QgsCoordinateTransform,
    QgsLayoutExporter,
    QgsLayoutItemLabel,
    QgsLayoutItemLegend,
    QgsLayoutItemMap,
    QgsLayoutItemScaleBar,
    QgsLayoutPoint,
    QgsLayoutSize,
    QgsPrintLayout,
    QgsProject,
    QgsRectangle,
)
from qgis.PyQt import QtCore, QtGui
from qgis.PyQt.QtCore import Qt
from qgis.PyQt.QtGui import QColor, QFont
from qgis.utils import iface

from ..core.compat import _DIST_DEGREES, _DIST_METERS, _EXPORT_OK, _LAYOUT_MM, _make_font
from .context import ToolContext
from ..core.safe_utils import swallow


def build_layout_tools(ctx: ToolContext, shared: Dict[str, Any]) -> Dict[str, Any]:
    """Tool layout peta (A4) dan ekspor layout."""
    _check_stop = ctx.check_stop
    _log_step = ctx.log_step
    confirm_bridge = ctx.confirm_bridge
    confirm_action = ctx.confirm_action
    resolve_target_layer = ctx.resolve_target_layer
    set_artifact = ctx.set_artifact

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
            except Exception as _exc:
                swallow(_exc, 'layout')
            lbl_title.attemptMove(QgsLayoutPoint(margin, margin, _LAYOUT_MM))
            lbl_title.attemptResize(QgsLayoutSize(page_w - (margin * 2), 10.0, _LAYOUT_MM))
            layout.addLayoutItem(lbl_title)

        if subtitle:
            lbl_sub = QgsLayoutItemLabel(layout)
            lbl_sub.setText(str(subtitle))
            lbl_sub.setFont(QFont("Arial", 10))
            try:
                lbl_sub.setFontColor(QColor("#475569"))
            except Exception as _exc:
                swallow(_exc, 'layout')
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
        except Exception as _exc:
            swallow(_exc, 'layout')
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
                except Exception as _exc:
                    swallow(_exc, 'layout')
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
        except Exception as _exc:
            swallow(_exc, 'layout')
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
                except Exception as _exc:
                    swallow(_exc, 'layout')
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
            except Exception as _exc:
                swallow(_exc, 'layout')
            lbl_n.setHAlign(Qt.AlignmentFlag.AlignHCenter)
            lbl_n.attemptMove(QgsLayoutPoint(arrow_x, arrow_y, _LAYOUT_MM))
            lbl_n.attemptResize(QgsLayoutSize(14.0, 18.0, _LAYOUT_MM))
            layout.addLayoutItem(lbl_n)
        except Exception as _exc:
            swallow(_exc, 'layout')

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
            except Exception as _exc:
                swallow(_exc, 'layout')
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
            except Exception as _exc:
                swallow(_exc, 'layout')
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
            def norm(value):
                return re.sub(r"[^a-z0-9]+", "", str(value or "").lower())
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
        except Exception as _exc:
            swallow(_exc, 'layout')
        try:
            QgsApplication.processEvents()
        except Exception as _exc:
            swallow(_exc, 'layout')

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
                except Exception as _exc:
                    swallow(_exc, 'layout')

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

    return {
        "tool_create_map_layout": tool_create_map_layout,
        "tool_export_layout": tool_export_layout,
    }
