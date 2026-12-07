# GeoAsisten AI by Wasgeo — Beta 0.1

GeoAsisten adalah plugin QGIS yang menyediakan antarmuka asisten AI untuk membantu pengguna bekerja dengan proyek QGIS, menemukan algoritma Processing, menjalankan tool geospasial, dan membuat keluaran pemetaan.

> **Status:** kandidat beta untuk uji coba terbatas. Bukan pernyataan bahwa plugin telah tervalidasi untuk semua versi QGIS atau semua provider AI.

## Isi paket

- `geoasisten_ai_wasgeo/` — folder plugin untuk QGIS.
- `README.txt` — petunjuk singkat yang disertakan dalam paket plugin.
- `docs/PANDUAN_API_KEY.md` — konfigurasi provider dan kredensial.
- `docs/FITUR_DAN_CATATAN_RILIS.md` — fitur dan catatan rilis.
- `docs/KOMPATIBILITAS_QGIS.md` — versi QGIS dan batasan yang diketahui.

## Persyaratan awal

- QGIS Desktop **3.34 atau lebih baru** dengan Processing aktif.
- Koneksi jaringan ke provider AI, kecuali menggunakan provider lokal.
- API key aktif untuk provider cloud yang dipilih.
- QGIS Authentication Manager aktif dan Master Password QGIS telah dikonfigurasi untuk menyimpan API key dengan aman.

## Instalasi dari ZIP

1. Unduh file `GeoAsisten_AI_by_Wasgeo_Beta_0_1.zip`.
2. Buka QGIS.
3. Pilih **Plugins → Manage and Install Plugins…**.
4. Buka tab **Install from ZIP**.
5. Pilih ZIP plugin yang dibagikan.
6. Klik **Install Plugin**.
7. Pastikan plugin GeoAsisten AI by Wasgeo aktif pada daftar plugin.
8. Buka panel GeoAsisten dari menu/toolbar plugin.

Jika QGIS menolak ZIP, pastikan struktur arsip memiliki satu folder plugin bernama `geoasisten_ai_wasgeo` pada tingkat teratas dan berisi `metadata.txt`, `__init__.py`, serta berkas plugin lainnya.

## Konfigurasi awal

1. Buka panel GeoAsisten.
2. Buka **Pengaturan**.
3. Pilih provider AI.
4. Periksa **Base URL** dan pilih model yang sesuai.
5. Masukkan API key untuk provider cloud. API key tidak diperlukan untuk preset lokal yang tidak menggunakannya.
6. Klik **Tes Koneksi** dan pastikan status berhasil.
7. Klik **Simpan**.
8. Lihat `docs/PANDUAN_API_KEY.md` untuk detail provider dan keamanan kredensial.

## Penggunaan awal yang disarankan

Mulai dengan permintaan yang tidak mengubah proyek, misalnya:
- “Tampilkan daftar layer pada proyek saat ini.”
- “Periksa layer jalan_uji.”
- “Cari algoritma Processing yang berkaitan dengan slope.”
- “Periksa parameter algoritma native:buffer. Jangan jalankan.”

Sebelum menjalankan algoritma yang mengubah data/proyek, periksa layer input, parameter, satuan, dan lokasi output. Simpan salinan proyek/data penting.

## Keamanan

- **Tool-Only Execution** adalah satu-satunya mode eksekusi. Plugin tidak menjalankan kode Python buatan AI secara langsung; jalur kompatibilitas lama `exec()` telah dihapus dan semua tindakan berjalan lewat tool terstruktur.
- **Batasan penting:** asisten dapat memanggil algoritma Processing apa pun yang terpasang di QGIS Anda tanpa konfirmasi per algoritma. Konfirmasi hanya diminta untuk tindakan tertentu, misalnya menimpa file atau menghapus layer. Sebagian algoritma menerima kode atau perintah lewat parameternya, misalnya `qgis:advancedpythonfieldcalculator` (kode Python), algoritma pengunduh file, eksekusi SQL, dan impor ke basis data, begitu juga script atau model Processing buatan Anda. Artinya AI dapat secara tidak langsung memicu eksekusi kode, unduhan, atau perubahan basis data.
- **Rincian Aksi:** tombol **Rincian Aksi (n)** di samping status membuka daftar semua tool yang dijalankan AI pada sesi aktif: ringkasan per langkah (nama tool, algoritma, status) serta argumen dan hasil lengkap. Angka `n` bertambah setiap kali AI menjalankan tool. Aksi yang menyentuh kode, jaringan, basis data, atau file diberi tanda ⚠; tanda itu hanya penanda informasi, bukan penilaian aman atau tidak aman. Isinya dibuat plugin dari data eksekusi nyata, bukan dari teks tulisan AI. Chat sendiri tidak menampilkan blok aksi, dan rincian baru tersedia setelah aksi dijalankan, bukan sebelumnya, jadi klik tombol untuk memeriksa apa yang dikerjakan AI. Salinan yang sama masuk ke QGIS Message Log (tab “GeoAsisten AI”). Gunakan tombol Stop bila ada aksi yang tidak Anda inginkan.
- **Isi data dapat memengaruhi AI.** Teks di dalam data (nama layer, nama kolom, isi atribut) ikut dibaca AI dan bisa berisi instruksi tersembunyi. Jangan membuka data dari sumber yang tidak Anda percayai saat asisten aktif, dan gunakan salinan data.
- API key provider cloud disimpan melalui QGIS Authentication Manager dengan enkripsi QGIS; jangan menaruh API key di tangkapan layar, log, proyek, atau pesan dukungan.
- Gunakan HTTPS untuk endpoint provider jarak jauh. HTTP dibatasi untuk endpoint lokal seperti localhost.
- AI dapat membuat kesalahan. Tinjau setiap tindakan, parameter, dan output sebelum digunakan dalam pekerjaan produksi.

## Dukungan dan pelaporan masalah

Saat melaporkan masalah, sertakan:
- versi QGIS dan sistem operasi;
- provider dan nama model (jangan sertakan API key);
- langkah untuk mereproduksi;
- pesan kesalahan dan potongan Message Log yang relevan setelah menyamarkan informasi sensitif;
- apakah masalah terjadi pada profil QGIS baru.

Jangan mengirim API key, Master Password, data geospasial rahasia, atau proyek yang berisi informasi sensitif.

## Versi dan kompatibilitas

Versi metadata plugin di paket ini adalah **0.1** dan `qgisMinimumVersion` adalah **3.34**, sesuai lingkungan pengujian pengembang. `qgisMaximumVersion` adalah **3.99**. Versi QGIS 3.x lain belum diuji. QGIS 4 / Qt6 sudah disiapkan di kode tetapi **belum diuji**, sehingga plugin belum dinyatakan kompatibel dengan QGIS 4. Lihat `docs/KOMPATIBILITAS_QGIS.md`.

## Lisensi

GeoAsisten AI by Wasgeo dirilis di bawah GNU General Public License versi 2 atau (sesuai pilihan Anda) versi yang lebih baru. Teks lengkap ada pada berkas `LICENSE`.
