# Kompatibilitas QGIS dan batasan

## Deklarasi metadata

Berkas `metadata.txt` pada paket menyatakan:

- `qgisMinimumVersion=3.34`
- `qgisMaximumVersion=3.99`
- `version=0.1`

Minimum 3.34 dipilih karena sesuai lingkungan pengujian pengembang. Kode memakai API yang membutuhkan QGIS 3.30 ke atas (`Qgis.LayerType`, `Qgis.GeometryType`, `Qgis.DistanceUnit`, `writeAsVectorFormatV3`) dan Python 3.9 ke atas (`str.removeprefix`), sehingga versi lebih lama tidak didukung. Versi di antara 3.30 dan 3.34 mungkin berjalan tetapi belum diuji.

Maksimum dinyatakan **3.99 secara sengaja**: plugin ini belum diuji di QGIS 4. Tanpa baris ini repositori resmi tetap menganggap batas atas 3.99, tetapi menyatakannya eksplisit mencegah salah paham. Flag `supportsQt6=True` pada dokumentasi lama sudah dihapus dari QGIS dan tidak lagi dikenali; satu-satunya penentu daftar "QGIS 4 ready" adalah `qgisMaximumVersion` (4.99 atau lebih).

## Status QGIS 4 / Qt6

**Status: disiapkan, belum diuji.** Tidak ada pengujian pada build QGIS 4 atau PyQt6 untuk paket ini.

Perubahan yang sudah dilakukan agar satu basis kode dapat berjalan di PyQt5 (QGIS 3.34) dan PyQt6 (QGIS 4):

- Enum Qt memakai nama bertingkat (`Qt.AlignmentFlag.AlignHCenter`, `Qt.DockWidgetArea.RightDockWidgetArea`, `QMessageBox.StandardButton.Yes`, `QPalette.ColorRole.Window`, dan sejenisnya). Bentuk lama tanpa tingkat tidak diterima PyQt6.
- `QVariant` tidak lagi diimpor di level atas modul (PyQt6 tidak menyediakannya). Satu-satunya pemakaian, konversi nilai ke JSON, berada dalam impor yang dijaga `try/except`. Nilai `NULL` diambil dari `qgis.core`.
- `QAction` diimpor dari `QtGui` lebih dulu, dengan fallback ke `QtWidgets` untuk Qt5.
- `QFont` dibuat lewat fungsi bantu (`setBold`) karena konstruktor dengan bobot enum ditolak PyQt6.
- Enum QGIS memakai nama baru (`Qgis.LayerType`, `Qgis.GeometryType`, `Qgis.DistanceUnit`, `Qgis.MessageLevel`). Enum yang namanya berbeda antar rilis QGIS 3.x/4 dirujuk lewat `_enum_first()` yang mencoba beberapa nama berurutan.
- Bendera parameter opsional pada Processing tidak lagi memakai nilai cadangan angka `1` (nilai sebenarnya `1 << 3`), yang akan salah pada QGIS yang tidak lagi menyediakan nama lama.

Yang belum terjamin tanpa pengujian di QGIS 4: perilaku `QgsLegendStyle`, `QgsLayoutItemShape`, ekspor layout, penulisan vektor, `QgsColorRampShader`, dan tampilan dock/dialog. Perilaku Qt6 yang bukan soal nama enum (mis. penanganan tipe yang lebih ketat) hanya bisa ditemukan dengan menjalankan plugin.

### Checklist sebelum menaikkan `qgisMaximumVersion` ke 4.99

1. Muat plugin di QGIS 4 pada profil baru; pastikan tidak ada traceback saat impor (Message Log tab Python Errors).
2. Jalankan pemeriksaan statis resmi: gambar Docker `qgis/pyqgis4-checker` atau skrip `pyqt5_to_pyqt6.py` dari repositori QGIS, dan pastikan tidak ada temuan baru.
3. Buka panel dan dialog Pengaturan, simpan API key, dan jalankan Tes Koneksi.
4. Jalankan seluruh matriks pada bagian "Rencana matriks kompatibilitas" di bawah, termasuk pembuatan layout, ekspor PDF/PNG, simbologi (single, categorized, graduated, raster pseudocolor), dan penyimpanan vektor.
5. Jalankan `geoasisten_security_self_test()` dan pastikan semua PASS.
6. Hanya setelah semuanya lulus, ubah `qgisMaximumVersion=4.99` dan perbarui dokumen ini.

## Lingkungan pengujian yang diketahui

Riwayat pengujian pengembang yang menjadi dasar paket ini terutama menggunakan QGIS 3.34 pada Windows. Plugin juga dilaporkan dipasang dan dikonfigurasi pada profil QGIS baru.

Informasi ini bukan pengujian matriks penuh lintas sistem operasi dan versi QGIS.

## Rekomendasi penggunaan beta

- Gunakan versi QGIS yang sama atau mendekati lingkungan pengujian pengembang untuk uji coba awal.
- Sebelum digunakan pada pekerjaan penting, buat salinan proyek dan data.
- Uji pada profil QGIS terpisah terlebih dahulu.
- Pastikan provider Processing yang diperlukan sudah terpasang dan aktif.
- Pastikan Authentication Manager dan Master Password QGIS dapat digunakan jika memakai API key cloud.
- Pertahankan Tool-Only Execution aktif.

## Yang belum dapat diklaim

Berdasarkan bukti yang tersedia, paket ini belum boleh mengklaim:

- Kompatibilitas teruji pada seluruh rilis QGIS 3.x.
- Kompatibilitas dengan QGIS 4 / Qt6 (disiapkan, belum diuji).
- Kompatibilitas pada QGIS di bawah 3.34.
- Kompatibilitas lintas Windows, macOS, dan Linux secara menyeluruh.
- Ketersediaan seluruh algoritma Processing pada semua instalasi.
- Dukungan permanen untuk semua model dan endpoint provider AI.

## Rencana matriks kompatibilitas sebelum rilis publik

Untuk setiap versi QGIS yang ingin dinyatakan didukung, uji sekurang-kurangnya:

1. Instalasi plugin dan aktivasi.
2. Pembukaan panel dan dialog pengaturan.
3. Penyimpanan API key dan tes koneksi provider.
4. Pembacaan daftar layer dan inspeksi layer.
5. Discovery dan inspeksi algoritma Processing.
6. Validasi parameter salah, parameter tidak dikenal, dan enum.
7. Eksekusi algoritma pada data uji.
8. Penambahan output ke proyek dan penyimpanan proyek.
9. Pemeriksaan Message Log dan penanganan error.

Cantumkan hanya versi dan sistem operasi yang benar-benar telah diuji.
