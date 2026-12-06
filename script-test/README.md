# Panduan Pengujian k6 dan Lighthouse

Panduan ini menjalankan k6 dari terminal dan Lighthouse melalui Chrome DevTools. Gunakan hanya server dan jaringan yang Anda miliki atau berwenang untuk uji.

## Persiapan

1. Pastikan broker MQTT aktif dan konfigurasi `MQTT_HOST`, `MQTT_PORT`, `MQTT_USER`, serta `MQTT_PASSWORD` tersedia pada terminal yang menjalankan Edge Server.
2. Jalankan Edge Server mengikuti [README proyek](../README.md), lalu pastikan `http://127.0.0.1:5000/health` mengembalikan status `ok`.
3. Instal k6 dan pastikan perintah `k6` tersedia di `PATH`.
4. Di terminal pengujian, aktifkan virtual environment Python proyek. `k6-run.sh` menjalankan `monitor.py` sebagai bagian dari uji, sehingga dependensi Python proyek harus tersedia.

Jangan menuliskan password MQTT di skrip atau dokumen. Atur kredensial secara lokal pada environment terminal.

## Menjalankan k6

Dari root repository:

```bash
source edge/.venv/bin/activate

./script-test/k6-run.sh \
  http://127.0.0.1:5000 \
  "$PWD/edge/artifacts/optimasi/k6" \
  "$PWD/script-test/sample.jpg" \
  0.4 \
  load
```

Argumen skrip berurutan: URL Edge Server, direktori output sementara, gambar sampel, laju upload, dan profil. Profil bawaan `load` menjalankan pemeriksaan halaman/health serta upload gambar selama sekitar dua menit. Skrip selalu menjalankan smoke test terlebih dahulu; profil `smoke` dapat dipilih sebagai profil utama argumen terakhir.

Hasil lengkap seperti log monitor dan penggunaan sistem disimpan di `edge/artifacts/optimasi/k6/` (folder ini diabaikan Git). Untuk menyimpan ringkasan load test yang akan dibandingkan, jalankan perintah berikut dari root repository:

```bash
mkdir -p "data-pengujian/optimized stat"
cp "edge/artifacts/optimasi/k6/k6-summary.json" \
  "data-pengujian/optimized stat/k6-summary.json"
```

Untuk baseline, gunakan nama output yang berbeda dan salin ringkasannya ke `data-pengujian/initial stat/k6-summary.json`. Jangan menjalankan beban uji pada layanan produksi.

## Menjalankan Lighthouse dari Chrome DevTools

1. Buka dashboard yang ingin diuji, misalnya `http://127.0.0.1:5000/`.
2. Buka Chrome DevTools (`F12` atau `Ctrl+Shift+I`), lalu pilih tab **Lighthouse**. Jika tab tidak terlihat, buka menu DevTools `⋮` → **More tools** → **Lighthouse**.
3. Pilih mode **Navigation**, perangkat **Desktop** atau **Mobile**, dan kategori yang ingin dibandingkan (disarankan Performance, Accessibility, Best Practices, dan SEO).
4. Tekan **Analyze page load**. Tunggu audit selesai, lalu gunakan **Export** untuk menyimpan laporan sebagai JSON.
5. Simpan laporan baseline ke `data-pengujian/initial stat/lighthouse.json` dan laporan sesudah optimasi ke `data-pengujian/optimized stat/lighthouse.json`.

Bandingkan pengujian dengan URL, mode perangkat, kategori, dan kondisi jaringan yang sama. Catat perubahan kondisi yang dapat memengaruhi hasil. Periksa laporan sebelum commit: URL tunnel, data halaman, screenshot, atau informasi lingkungan yang tidak boleh dipublikasikan perlu dihapus atau disamarkan.

Hostname Cloudflare Tunnel pada laporan yang tersimpan di repository ini telah disamarkan menjadi `example.invalid`; skor dan metrik audit tetap dipertahankan.
