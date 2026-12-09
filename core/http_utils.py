# -*- coding: utf-8 -*-
# GeoAsisten AI by Wasgeo
# Copyright (C) 2026 wasgeo
#
# Program ini adalah perangkat lunak bebas; Anda dapat mendistribusikan dan/atau
# memodifikasinya di bawah ketentuan GNU General Public License versi 2 atau
# (sesuai pilihan Anda) versi yang lebih baru. Lihat berkas LICENSE.
"""Utilitas HTTP: pembacaan respons dengan batas ukuran."""

from typing import Any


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
