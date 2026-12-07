# Panduan konfigurasi provider dan API key

## 1. Buka pengaturan GeoAsisten

1. Buka QGIS dan panel GeoAsisten.
2. Buka **Pengaturan**.
3. Pada dialog pengaturan, tersedia bidang **Provider**, **Base URL**, **API Key**, **Model**, tombol **Perbarui Model**, tombol **Tes Koneksi**, serta **Simpan**.

Nama menu untuk membuka panel dapat sedikit berbeda bergantung pada antarmuka QGIS dan pemasangan plugin.

## 2. Pilih provider

Preset provider yang terdapat dalam kode paket ini:

| Provider | Base URL default | API key |
|---|---|---|
| Anthropic | `https://api.anthropic.com/v1` | Wajib |
| OpenAI | `https://api.openai.com/v1` | Wajib |
| Groq | `https://api.groq.com/openai/v1` | Wajib |
| OpenRouter | `https://openrouter.ai/api/v1` | Wajib |
| Google Gemini | `https://generativelanguage.googleapis.com/v1beta` | Wajib |
| Google Gemini (OpenAI-Compat) | `https://generativelanguage.googleapis.com/v1beta/openai` | Wajib |
| DeepSeek | `https://api.deepseek.com/v1` | Wajib |
| Mistral | `https://api.mistral.ai/v1` | Wajib |
| xAI (Grok) | `https://api.x.ai/v1` | Wajib |
| Ollama (Local) | `http://localhost:11434` | Tidak wajib |
| LM Studio | `http://localhost:1234/v1` | Tidak wajib |
| Custom / OpenAI-Compatible | `http://localhost:8000/v1` | Tidak wajib secara preset; bergantung server |

Base URL dan daftar model dapat berubah mengikuti layanan provider. Periksa dokumentasi provider untuk endpoint dan model yang masih aktif. Model yang ditampilkan plugin berasal dari preset/cache atau hasil permintaan ke provider.

## 3. Siapkan QGIS Authentication Manager

API key disimpan menggunakan QGIS Authentication Manager, bukan sebagai teks biasa di pengaturan plugin.

Sebelum menyimpan API key cloud:

1. Buka pengaturan autentikasi QGIS (Authentication) melalui pengaturan QGIS.
2. Konfigurasikan Master Password QGIS.
3. Pastikan Master Password dapat dibuka/diverifikasi oleh QGIS.
4. Pastikan Authentication Manager tidak dinonaktifkan.
5. Kembali ke dialog pengaturan GeoAsisten.

Jika QGIS meminta Master Password, masukkan melalui dialog resmi QGIS. Jangan menuliskannya di chat, log, proyek, atau dokumen.

## 4. Masukkan API key dan tes koneksi

1. Pilih provider yang digunakan.
2. Periksa Base URL.
3. Masukkan API key ke bidang **API Key**. Bidang ini menggunakan mode password sehingga karakter disamarkan.
4. Klik **Perbarui Model** untuk meminta daftar model yang tersedia, jika didukung provider.
5. Pilih model dari daftar.
6. Klik **Tes Koneksi**.
7. Pastikan status menunjukkan koneksi/model berhasil.
8. Klik **Simpan** untuk menyimpan konfigurasi.

Untuk Ollama atau LM Studio, jalankan server lokal terlebih dahulu dan pastikan alamat/port sesuai. API key biasanya tidak diperlukan untuk preset lokal.

## 5. Keamanan API key

- Jangan pernah membagikan API key atau Master Password.
- Jangan menaruh kredensial di tangkapan layar atau laporan bug.
- Jangan mengirim ZIP profil QGIS yang mungkin berisi data autentikasi.
- Gunakan endpoint HTTPS untuk provider jarak jauh.
- Untuk Google Gemini, API key dikirim melalui header HTTP `x-goog-api-key`, bukan lewat parameter URL.
- Kode plugin memvalidasi URL: HTTP hanya diizinkan untuk host lokal seperti `localhost`, `127.0.0.1`, dan `::1`.
- Jika Master Password tidak tersedia atau Authentication Manager gagal, penyimpanan API key dapat gagal. Selesaikan masalah autentikasi QGIS, lalu ulangi penyimpanan.

## 6. Pemecahan masalah

**Tes koneksi gagal**
- Periksa koneksi internet atau status server lokal.
- Periksa provider, Base URL, dan model.
- Klik **Perbarui Model**, lalu pilih model yang benar.
- Pastikan API key aktif dan memiliki akses/kuota pada provider.

**API key tidak dapat disimpan**
- Pastikan QGIS Authentication Manager aktif.
- Pastikan Master Password sudah dikonfigurasi dan dapat dibuka.
- Jangan menyalin API key ke pengaturan lain sebagai jalan pintas.

**Model lokal tidak ditemukan**
- Pastikan Ollama/LM Studio sedang berjalan.
- Pastikan model sudah diunduh/dimuat di server lokal.
- Periksa port dan Base URL.

## 7. Catatan biaya dan privasi

Penggunaan provider cloud dapat menimbulkan biaya sesuai ketentuan provider. Data prompt dan konteks yang dikirim ke provider diproses sesuai kebijakan privasi provider tersebut. Jangan kirim data geospasial atau informasi sensitif tanpa otorisasi.
