GEOASISTEN AI BY WASGEO — BETA 0.1
=====================================

Asisten AI untuk analisis, pengolahan, dan pemetaan otomatis di QGIS.

DOKUMENTASI
-----------
- README.md: ringkasan, instalasi, dan penggunaan awal.
- PANDUAN_API_KEY.md: konfigurasi provider, API key, dan tes koneksi.
- FITUR_DAN_CATATAN_RILIS.md: daftar fitur dan catatan versi.
- KOMPATIBILITAS_QGIS.md: informasi kompatibilitas dan batasan yang diketahui.

INSTALASI
---------
1. Buka QGIS.
2. Pilih Plugins > Manage and Install Plugins.
3. Buka tab Install from ZIP.
4. Pilih file ZIP GeoAsisten.
5. Klik Install Plugin.
6. Aktifkan GeoAsisten melalui daftar plugin jika belum aktif.

KEAMANAN KREDENSIAL
-------------------
API key provider AI disimpan melalui QGIS Authentication Manager.
Konfigurasikan Master Password QGIS dan jangan membagikan API key
atau Master Password kepada pihak lain.

MODE EKSEKUSI
-------------
Tool-Only Execution adalah satu-satunya mode. Tindakan QGIS dilakukan
melalui pemanggilan tool terstruktur; plugin tidak menjalankan kode
Python buatan AI secara langsung (jalur lama exec() telah dihapus).

BATASAN PENTING
---------------
- Asisten dapat memanggil algoritma Processing apa pun yang terpasang
  di QGIS Anda tanpa konfirmasi per algoritma. Konfirmasi hanya diminta
  untuk tindakan tertentu (mis. menimpa file, menghapus layer).
- Sebagian algoritma menerima kode atau perintah lewat parameternya,
  mis. qgis:advancedpythonfieldcalculator (kode Python), pengunduh file,
  eksekusi SQL, impor ke basis data, serta script/model buatan Anda.
  Jadi AI dapat secara tidak langsung memicu eksekusi kode, unduhan,
  atau perubahan basis data.
- Isi data (nama layer, nama kolom, atribut) ikut dibaca AI dan bisa
  berisi instruksi tersembunyi. Jangan membuka data dari sumber yang
  tidak tepercaya saat asisten aktif. Gunakan salinan data.

RINCIAN AKSI
------------
Tombol "Rincian Aksi (n)" di samping status membuka daftar semua tool
yang dijalankan AI pada sesi aktif: ringkasan per langkah serta
argumen dan hasil lengkap. Angka n bertambah setiap AI menjalankan
tool. Aksi yang menyentuh kode, jaringan, basis data, atau file diberi
tanda peringatan (hanya penanda informasi). Chat tidak menampilkan
blok aksi, dan rincian tersedia setelah aksi dijalankan; klik tombol
untuk memeriksa, dan gunakan tombol Stop untuk menghentikan. Salinan
juga ada di QGIS Message Log (tab GeoAsisten AI).

CATATAN RILIS
-------------
Versi metadata plugin pada paket ini: 0.1.
Paket ini merupakan kandidat beta berdasarkan pengujian internal yang
dilaporkan pengembang. Dirancang dan diuji pada QGIS 3.34 (minimum 3.34, maksimum 3.99). Versi lain
belum dibuktikan. QGIS 4 / Qt6 disiapkan di kode tetapi belum diuji. Lihat KOMPATIBILITAS_QGIS.md.

Lisensi: GNU GPL versi 2 atau yang lebih baru. Lihat berkas LICENSE.
