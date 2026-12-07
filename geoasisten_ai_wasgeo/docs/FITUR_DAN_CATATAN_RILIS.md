# Fitur dan catatan rilis

## Identitas paket

- Nama: GeoAsisten AI by Wasgeo
- Versi metadata plugin: 0.1
- Status distribusi yang disarankan: Beta / uji coba terbatas
- Author metadata: wasgeo
- `qgisMinimumVersion`: 3.34 (sesuai lingkungan pengujian)
- `qgisMaximumVersion`: 3.99 (QGIS 4 belum diuji)

## Fitur yang telah diuji dalam rangkaian pengujian pengembang

Berdasarkan hasil pengujian yang dilaporkan selama pengembangan:

- Operasi Clip dan Buffer.
- Operasi Slope dan penambahan raster hasil ke proyek.
- Inspeksi layer dan pemeriksaan keberadaan/validitas layer.
- Penanganan layer yang tidak ditemukan.
- Penyimpanan proyek.
- Pencarian algoritma Processing secara dinamis dari registry QGIS.
- Pencarian algoritma terkait Buffer dan Slope.
- Pencarian interpolasi raster yang difokuskan pada `qgis:idwinterpolation` dan `qgis:tininterpolation`.
- Inspeksi metadata algoritma Processing, termasuk nama, ID, deskripsi, tipe, status required, default, pilihan enum, dan penanda output.
- Penolakan nilai parameter dengan tipe yang salah pada pengujian `SEGMENTS="abc"` (respons AI).
- Penolakan parameter tidak dikenal pada pengujian `PARAMETER_TIDAK_VALID` (respons AI).
- Penolakan nilai enum tidak valid pada pengujian `END_CAP_STYLE=99` (respons AI).
- Tool-Only Execution sebagai satu-satunya mode eksekusi.
- Pengelolaan API key melalui QGIS Authentication Manager.
- Instalasi dan konfigurasi pada profil QGIS baru, sebagaimana dilaporkan pengembang.

## Catatan penting tentang hasil pengujian

Pada tiga skenario validasi parameter terakhir, respons AI menyatakan proses dibatalkan dan tidak ada pemanggilan `tool_run_algorithm` pada potongan log yang dilaporkan. Namun, tidak tersedia log khusus lengkap untuk membuktikan seluruh jalur pencegahan eksekusi pada setiap skenario. Karena itu, dokumentasikan hasil tersebut sebagai pengujian perilaku AI, bukan sebagai audit eksekusi menyeluruh.

## Perbaikan yang termasuk dalam paket kandidat beta ini

- Penegasan instruksi agar AI menyajikan seluruh metadata parameter hasil `tool_inspect_algorithm`.
- Penegasan aturan agar AI tidak menghapus, mengabaikan, atau mengoreksi otomatis parameter yang tidak valid.
- Validasi fail-closed ketika argumen parameter bukan dictionary atau metadata definisi parameter gagal dibaca.
- Penyesuaian pencarian interpolasi raster agar query raster dinormalisasi dan hasilnya difokuskan pada IDW dan TIN.
- Jalur kompatibilitas lama `exec()` dihapus; plugin tidak menjalankan kode Python buatan AI secara langsung. Catatan: algoritma Processing tertentu (mis. `qgis:advancedpythonfieldcalculator`) menerima kode lewat parameternya; lihat bagian Keamanan di README.
- Rincian aksi AI kini dapat dilihat lewat tombol **Rincian Aksi** di panel chat (ringkasan, argumen, dan hasil); sebelumnya hanya masuk ke QGIS Message Log.
- API key Google Gemini dikirim lewat header `x-goog-api-key`, tidak lagi lewat parameter URL.
- Kode mati sisa mode eksekusi kode lama dihapus (validator AST, builtins terbatas, prompt lama, dan kunci `kode` pada format respons).
- Penyesuaian awal untuk Qt6/QGIS 4 (enum bertingkat, tanpa impor `QVariant` di level atas, `QAction` dari `QtGui`); belum diuji di QGIS 4.
- Minimum QGIS dinaikkan ke 3.34; ditambahkan berkas LICENSE (GPL v2 atau lebih baru); metadata dilengkapi; `experimental=True` selama beta.

## Batasan yang diketahui

- Pengujian utama yang tercatat dilakukan pada QGIS 3.34 di Windows; kompatibilitas penuh pada versi lebih lama belum dibuktikan.
- QGIS 4 / Qt6: kode disiapkan tetapi belum pernah dijalankan di sana; `qgisMaximumVersion` sengaja 3.99 sampai checklist di `KOMPATIBILITAS_QGIS.md` lulus.
- Algoritma Processing yang tersedia bergantung pada provider yang terpasang dan aktif pada instalasi QGIS.
- Ketersediaan model, endpoint, kuota, dan perilaku provider AI dapat berubah.
- Pengujian respons AI yang benar tidak selalu sama dengan bukti independen bahwa algoritma tidak pernah dipanggil; periksa log ketika melakukan audit eksekusi.

## Catatan rilis 0.1 — Kandidat Beta

Paket ini menggabungkan versi plugin yang menjadi dasar pengujian pengembang, perbaikan penyajian metadata inspeksi algoritma, dan penegasan validasi parameter. Tidak ada klaim bahwa seluruh kombinasi QGIS/provider/model telah diuji.

Sebelum distribusi publik, lakukan uji lintas versi QGIS yang memang ingin didukung dan tinjau ulang seluruh klaim kompatibilitas.
- Ekspor layout kini meminta konfirmasi pengguna bila file tujuan (PDF/PNG/JPG/TIFF) sudah ada; tanpa persetujuan file lama tidak ditimpa, dan file baru diekspor tanpa pertanyaan.
- Layout peta dirapikan: bingkai halaman, bingkai peta utama yang mengisi halaman, dan kotak informasi peta (legenda, panah utara, skala batang, sistem koordinat, tanggal, sumber data opsional). Kotak informasi di kanan untuk A4 lanskap dan di bawah untuk A4 potret. Hanya ukuran A4 yang didukung.
