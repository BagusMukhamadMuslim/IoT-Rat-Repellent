# Panduan Pengujian k6 dan Lighthouse

Branch ini hanya berisi data optimasi, hasil pengujian, dan skrip uji; source aplikasi tidak disertakan. Jalankan Edge Server dari checkout lengkap proyek, lalu gunakan panduan ini untuk menguji URL server tersebut. Gunakan hanya server dan jaringan yang Anda miliki atau berwenang untuk uji.

## Persiapan

1. Dari checkout lengkap proyek, jalankan broker MQTT dan Edge Server. Pastikan URL `/health` mengembalikan status `ok`.
2. Instal k6 dan pastikan perintah `k6` tersedia di `PATH`.
3. Jika ingin mengaktifkan pencatatan event MQTT opsional, aktifkan virtual environment Python checkout lengkap dan set `EDGE_DIR` ke folder `edge` checkout tersebut. Tanpa `EDGE_DIR`, k6 tetap berjalan dan pencatatan event MQTT dilewati.

Jangan menuliskan password MQTT di skrip atau dokumen. Atur kredensial secara lokal pada environment terminal.

## Menjalankan k6

Dari root repository branch `optimasi`:

```bash
EDGE_DIR="/path/to/full-project/edge" \
./script-test/k6-run.sh \
  http://127.0.0.1:5000 \
  "$PWD/data-pengujian/optimized stat/k6-run" \
  "$PWD/script-test/sample.jpg" \
  0.4 \
  load
```

`EDGE_DIR` opsional dan hanya diperlukan untuk pencatatan event MQTT. Argumen skrip berurutan: URL Edge Server, direktori output, gambar sampel, laju upload, dan profil. Profil `load` menjalankan pemeriksaan halaman/health serta upload gambar selama sekitar dua menit. Skrip selalu menjalankan smoke test terlebih dahulu; profil `smoke` dapat dipilih sebagai profil utama argumen terakhir.

Ringkasan k6, log, dan penggunaan sistem disimpan dalam direktori output di bawah `data-pengujian/`. Untuk menyalin ringkasan load test ke lokasi perbandingan:

```bash
cp "data-pengujian/optimized stat/k6-run/k6-summary.json" \
  "data-pengujian/optimized stat/k6-summary.json"
```

Untuk baseline, gunakan direktori output `data-pengujian/initial stat/k6-run` dan salin ringkasannya ke `data-pengujian/initial stat/k6-summary.json`. Tinjau file output sebelum commit dan jangan menjalankan beban uji pada layanan produksi.

## Menjalankan Lighthouse dari Chrome DevTools

1. Buka dashboard yang ingin diuji, misalnya `http://127.0.0.1:5000/`.
2. Buka Chrome DevTools (`F12` atau `Ctrl+Shift+I`), lalu pilih tab **Lighthouse**. Jika tab tidak terlihat, buka menu DevTools `⋮` → **More tools** → **Lighthouse**.
3. Pilih mode **Navigation**, perangkat **Desktop** atau **Mobile**, dan kategori yang ingin dibandingkan (disarankan Performance, Accessibility, Best Practices, dan SEO).
4. Tekan **Analyze page load**. Tunggu audit selesai, lalu gunakan **Export** untuk menyimpan laporan sebagai JSON.
5. Simpan laporan baseline ke `data-pengujian/initial stat/lighthouse.json` dan laporan sesudah optimasi ke `data-pengujian/optimized stat/lighthouse.json`.

Bandingkan pengujian dengan URL, mode perangkat, kategori, dan kondisi jaringan yang sama. Catat perubahan kondisi yang dapat memengaruhi hasil. Periksa laporan sebelum commit: URL tunnel, data halaman, screenshot, atau informasi lingkungan yang tidak boleh dipublikasikan perlu dihapus atau disamarkan.

Hostname Cloudflare Tunnel pada laporan yang tersimpan di repository ini telah disamarkan menjadi `example.invalid`; skor dan metrik audit tetap dipertahankan.
