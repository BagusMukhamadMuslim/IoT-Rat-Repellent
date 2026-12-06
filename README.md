# Starter Project — AI-IoT Deteksi Tikus

Panduan ini berlaku untuk prototipe awal dengan komponen:

- ESP32 DevKit V1 sebagai pengendali sensor dan buzzer.
- ESP32-CAM AI-Thinker + OV2640 sebagai kamera.
- PIR HC-SR501, HC-SR04, dan modul LDR.
- Laptop Linux Ubuntu/Debian sebagai Mosquitto broker, HTTP image server, YOLO edge inference, dan CLI monitor.
- Relay, LED indikator, dan microSD belum digunakan. Firmware menyediakan kontrol IR pada GPIO25, tetapi jangan aktifkan sebelum modul/driver IR dipasang.

Dua opsi pemicu kamera tersedia:

- **Mode GPIO (`CAMERA_TRIGGER_MODE 0`)**: DevKit GPIO23 mengirim pulsa ke ESP32-CAM GPIO13. MQTT tetap digunakan untuk status kamera dan hasil inferensi, bukan untuk trigger capture.
- **Mode MQTT (`CAMERA_TRIGGER_MODE 1`)**: DevKit publish perintah ke broker dan ESP32-CAM subscribe topic perintah.

Kedua mode mengirim JPEG dari ESP32-CAM ke laptop melalui HTTP. YOLO berjalan di laptop. Hasil YOLO dikirim kembali melalui MQTT ke DevKit untuk mengendalikan buzzer.

> **Catatan keamanan:** HTTP dan MQTT-over-WebSocket pada konfigurasi ini tidak mengenkripsi lalu lintas. Gunakan hanya pada jaringan lab tepercaya yang terisolasi; jangan buka port broker/server ke internet.

---

# 0. Struktur direktori project

Setelah ZIP diekstrak, struktur yang digunakan adalah:

```text
iot_tikus_starter/
├── .gitignore
├── README.md
├── docs/
│   ├── PIN_MAP.md
│   └── COMMAND_CHEATSHEET.md
├── firmware/
│   ├── devkit_controller/
│   │   └── devkit/
│   │       └── devkit.ino
│   └── esp32cam_camera/
│       └── esp32cam_camera.ino
└── edge/
    ├── edge_server.py            # HTTP upload endpoint + YOLO + MQTT publish
    ├── monitor.py                # CLI MQTT monitor
    ├── requirements.txt
    ├── models/
    │   ├── README.txt
    │   └── best.pt               # model hasil training (tidak disertakan di Git)
    ├── images/
    │   └── .gitkeep               # gambar hasil upload lokal tidak disertakan
    └── certs/
        └── README.txt             # sertifikat lokal opsional; tidak dipakai alur default
```

**Lokasi kerja perintah penting:**

| Pekerjaan | Direktori kerja |
|---|---|
| Instalasi Mosquitto dan konfigurasi service | Bisa dari direktori mana pun; perlu `sudo` |
| Membuat virtual environment dan memasang Python packages | `~/iot_tikus_starter/edge/` |
| Mengonfigurasi listener MQTT WebSocket | Bisa dari direktori mana pun; perlu `sudo` |
| Menjalankan server YOLO/HTTP | `~/iot_tikus_starter/edge/` |
| Menjalankan CLI monitor | `~/iot_tikus_starter/edge/` pada terminal lain |
| Sketch ESP32 DevKit | Buka `firmware/devkit_controller/devkit/devkit.ino` di Arduino IDE |
| Sketch ESP32-CAM | Buka `firmware/esp32cam_camera/esp32cam_camera.ino` di Arduino IDE |

## 0.1 Dapatkan source project

Clone repository GitHub (ganti URL dengan URL repository Anda):

```bash
git clone https://github.com/USERNAME/REPOSITORY.git ~/iot_tikus_starter
cd ~/iot_tikus_starter
pwd
```

Hasil `pwd` seharusnya berakhir dengan `iot_tikus_starter`.

Atau, jika menggunakan ZIP, ekstrak ke folder home:

```bash
cd ~/Downloads
unzip iot_tikus_starter.zip -d ~/
cd ~/iot_tikus_starter
```

---

# 1. Pemetaan pin dan perakitan perangkat

Baca juga `docs/PIN_MAP.md` sebelum memasang kabel. Tabel singkatnya sebagai berikut.

## 1.1 Pin ESP32 DevKit V1

| Komponen | Pin komponen | Pin ESP32 DevKit V1 | Keterangan |
|---|---|---:|---|
| PIR HC-SR501 | VCC | Jalur 5 V | Daya sensor |
| PIR HC-SR501 | GND | GND | Ground bersama |
| PIR HC-SR501 | OUT | GPIO27 | Input gerakan |
| HC-SR04 | VCC | Jalur 5 V | Daya sensor |
| HC-SR04 | GND | GND | Ground bersama |
| HC-SR04 | TRIG | GPIO19 | Output trigger ultrasonik |
| HC-SR04 | ECHO | GPIO18 melalui pembagi tegangan | Jangan hubungkan ECHO 5 V langsung ke GPIO |
| Modul LDR digital | VCC | 3V3, jika modul mendukung | Gunakan suplai 3,3 V agar DO tidak menjadi 5 V |
| Modul LDR digital | GND | GND | Ground bersama |
| Modul LDR digital | DO/OUT | GPIO26 | `LDR_MODE 0` |
| Modul LDR analog (jika tersedia AO) | AO | GPIO34 | `LDR_MODE 1`; jangan sambungkan AO ke GPIO26 |
| Buzzer module | VCC | Sesuai label modul | Tahap awal; periksa tegangan/arus modul |
| Buzzer module | GND | GND | Ground bersama |
| Buzzer module | SIG/S | GPIO33 | Pastikan input modul dapat dipicu logika 3,3 V; gunakan driver transistor bila perlu |
| Trigger kamera (mode GPIO saja) | — | GPIO23 | Output pulsa menuju ESP32-CAM GPIO13 |

### Pembagi tegangan HC-SR04

Gunakan resistor 1 kΩ dan 2 kΩ:

```text
HC-SR04 ECHO ----[ 1 kΩ ]----+---- GPIO18 ESP32
                            |
                          [ 2 kΩ ]
                            |
                           GND
```

Tegangan ECHO 5 V diturunkan menjadi sekitar 3,3 V pada titik GPIO18.

### Pembagi tegangan LDR

Jika Anda menggunakan **modul LDR dengan pin VCC, GND, DO**, umumnya pembagi tegangan/komparator sudah berada di modul. Jangan menambahkan resistor 10 kΩ eksternal sebelum mengetahui tipe modul.

- Mode digital: `LDR_MODE 0`, DO ke GPIO26.
- Mode analog: jika modul memiliki AO, `LDR_MODE 1`, AO ke GPIO34.
- Periksa tulisan pin pada PCB. Jika DO modul diberi catu 5 V, keluarannya berpotensi 5 V; gunakan 3,3 V hanya jika modul mendukungnya atau tambahkan level shifter/pembagi yang sesuai.
- `LDR_DARK_LEVEL` dan `LDR_DARK_THRESHOLD` harus dikalibrasi dari hasil pengukuran, bukan diasumsikan.

## 1.2 Distribusi daya

| Asal | Tujuan | Keterangan |
|---|---|---|
| Adaptor 12 V (+/-) | LM2596 IN+ / IN- | Masukan regulator |
| LM2596 OUT+ yang sudah disetel 5 V | Jalur positif breadboard/terminal distribusi | Cabang 5 V |
| LM2596 OUT- | Jalur GND breadboard/terminal distribusi | Ground bersama |
| Jalur 5 V | Pin 5V/VIN DevKit sesuai label board | Catu DevKit |
| Jalur 5 V | Pin 5V ESP32-CAM | Catu kamera |
| Jalur 5 V | VCC PIR dan HC-SR04 | Catu sensor |
| Jalur 3V3 DevKit | VCC LDR | Hanya jika modul LDR mendukung 3,3 V |
| Jalur 5 V | VCC buzzer module | Hanya jika label buzzer menyatakan 5 V dan input SIG kompatibel 3,3 V |

**Penting:** atur LM2596 ke 5,0 V menggunakan multimeter sebelum board atau sensor disambungkan. Periksa kemampuan arus LM2596 dan adaptor. Hindari memberi daya melalui USB dan jalur 5 V eksternal secara bersamaan jika board tidak mempunyai rangkaian power-path yang mendukungnya. Semua GND rangkaian kontrol harus menjadi satu referensi bersama.

## 1.3 Sambungan antar-board untuk mode GPIO

| ESP32 DevKit V1 | ESP32-CAM AI-Thinker | Keterangan |
|---|---|---|
| GPIO23 | GPIO13 | Request capture, seri resistor sekitar 1 kΩ |
| GND | GND | Wajib common ground |
| 5 V dari distribusi daya | 5V | Catu daya masing-masing board dari regulator bersama yang kapasitasnya cukup; bukan jalur sinyal |

**Jangan hubungkan GPIO ke 5 V.** GPIO23 DevKit mengeluarkan logika 3,3 V ke GPIO13 ESP32-CAM.

GPIO13 pada ESP32-CAM juga dipakai sebagai salah satu jalur SD_MMC 4-bit. Karena itu microSD tidak digunakan pada tahap ini. Jangan aktifkan SD_MMC 4-bit bersamaan dengan trigger GPIO13.

## 1.4 Pin kamera ESP32-CAM AI-Thinker yang sudah digunakan

Pemetaan berikut sudah tertanam pada sketch kamera dan jangan dipakai untuk sensor eksternal:

| Sinyal kamera OV2640 | GPIO ESP32-CAM |
|---|---:|
| PWDN | GPIO32 |
| RESET | Tidak digunakan (-1) |
| XCLK | GPIO0 |
| SIOD / SCCB SDA | GPIO26 |
| SIOC / SCCB SCL | GPIO27 |
| Y2 / D0 | GPIO5 |
| Y3 / D1 | GPIO18 |
| Y4 / D2 | GPIO19 |
| Y5 / D3 | GPIO21 |
| Y6 / D4 | GPIO36 |
| Y7 / D5 | GPIO39 |
| Y8 / D6 | GPIO34 |
| Y9 / D7 | GPIO35 |
| VSYNC | GPIO25 |
| HREF | GPIO23 |
| PCLK | GPIO22 |

ESP32-CAM tidak membaca PIR/HC-SR04/LDR pada rancangan ini. Sensor terhubung ke DevKit saja.

---

# 2. Instalasi Mosquitto broker pada laptop

Langkah berikut dijalankan pada laptop Linux. Direktori kerja bebas, misalnya home (`~`).

## 2.1 Instalasi

```bash
sudo apt update
sudo apt install -y mosquitto mosquitto-clients
sudo systemctl enable --now mosquitto
sudo systemctl status mosquitto --no-pager
```

## 2.2 Buat akun MQTT

```bash
sudo mosquitto_passwd -c /etc/mosquitto/passwd iotuser
```

Masukkan password saat diminta. Simpan password ini karena dipakai oleh firmware, server edge, dan monitor.

## 2.3 Konfigurasi listener LAN

```bash
sudo nano /etc/mosquitto/conf.d/iot.conf
```

Isi:

```conf
listener 1883 0.0.0.0
allow_anonymous false
password_file /etc/mosquitto/passwd
persistence true
persistence_location /var/lib/mosquitto/
```

Simpan file, lalu jalankan:

```bash
sudo chown root:mosquitto /etc/mosquitto/passwd
sudo chmod 640 /etc/mosquitto/passwd
sudo systemctl restart mosquitto
sudo systemctl status mosquitto --no-pager
sudo ss -lntp | grep 1883
```

## 2.4 Cari IP laptop

Jalankan dari direktori mana pun:

```bash
ip -br -4 addr
```

Pada Access Point proyek, alamat edge server adalah `192.168.50.1`. Jika memakai interface Wi-Fi lain, catat alamat IPv4 laptop sebagai `IP_LAPTOP` dan gunakan alamat tersebut secara konsisten. Jangan gunakan `127.0.0.1` pada firmware; alamat itu hanya berlaku pada laptop.

## 2.5 Firewall (sesuaikan subnet)

Contoh untuk Access Point proyek (`192.168.50.0/24`):

```bash
sudo ufw allow from 192.168.50.0/24 to any port 1883 proto tcp
sudo ufw allow from 192.168.50.0/24 to any port 5000 proto tcp
sudo ufw allow from 192.168.50.0/24 to any port 9002 proto tcp
```

Port 9002 digunakan dashboard melalui MQTT-over-WebSocket tanpa TLS. Konfigurasikan listener setelah broker memiliki autentikasi. Jangan membuka port ini ke internet publik.
Jika menggunakan Wi-Fi/LAN lain, ganti subnet pada aturan firewall sesuai jaringan itu.

## 2.6 Tes broker

Buka **Terminal 1**:

```bash
mosquitto_sub -h 127.0.0.1 -p 1883 -u iotuser -P 'PASSWORD_MQTT' -t 'lab/test' -v
```

Buka **Terminal 2**:

```bash
mosquitto_pub -h 127.0.0.1 -p 1883 -u iotuser -P 'PASSWORD_MQTT' -t 'lab/test' -m 'broker-berfungsi'
```

Terminal 1 harus menampilkan `lab/test broker-berfungsi`. Ganti `PASSWORD_MQTT` dengan password Anda.

---

# 3. Menyiapkan Python, server HTTP, dan YOLO

## 3.1 Masuk ke direktori edge

Semua perintah Python berikut dijalankan dari direktori project `edge`:

```bash
cd ~/iot_tikus_starter/edge
pwd
```

Pastikan hasil `pwd` berakhir dengan `/iot_tikus_starter/edge`.

## 3.2 Instal dependensi sistem dan virtual environment

```bash
sudo apt install -y python3 python3-venv python3-pip python3-dev libgl1 libglib2.0-0
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Jika terminal baru dibuka, aktifkan kembali virtual environment dengan:

```bash
cd ~/iot_tikus_starter/edge
source .venv/bin/activate
```

## 3.3 Tempatkan model YOLO

Salin model hasil training Anda ke:

```text
iot_tikus_starter/edge/models/best.pt
```

Contoh perintah jika model berada di Downloads:

```bash
cp ~/Downloads/best.pt ~/iot_tikus_starter/edge/models/best.pt
```

Nama kelas dalam model harus cocok dengan `TARGET_CLASSES`. Default server adalah `rat,tikus,mouse`. Untuk menguji instalasi sebelum model tikus tersedia, gunakan model pretrained ringan `yolo26n.pt`; hasilnya hanya menguji pipeline YOLO, bukan validasi deteksi tikus.

Uji model hasil training dari direktori `edge`:

```bash
yolo predict model=models/best.pt source=/path/ke/gambar-uji.jpg imgsz=640 conf=0.45
```

Jika model pretrained diunduh dan diuji:

```bash
yolo predict model=yolo26n.pt source=/path/ke/gambar-uji.jpg imgsz=640 conf=0.45
```

## 3.4 Konfigurasikan MQTT-over-WebSocket untuk dashboard

Dashboard menggunakan `ws://IP_LAPTOP:9002`. Tambahkan listener WebSocket pada Mosquitto:

```bash
sudo tee /etc/mosquitto/conf.d/iot-websocket.conf >/dev/null <<'EOF'
listener 9002 0.0.0.0
protocol websockets
allow_anonymous false
password_file /etc/mosquitto/passwd
EOF
sudo systemctl restart mosquitto
sudo ss -lntp | grep 9002
```

Ubah password dashboard di `edge/web/app.js` pada opsi `password` dalam `mqtt.connect` agar sama dengan password broker. Buka port 9002 hanya untuk subnet lab tepercaya.

Tes kesehatan server setelah server aktif:

```bash
curl http://192.168.50.1:5000/health
```

## 3.5 Jalankan server edge

Jalankan dari `~/iot_tikus_starter/edge`, dengan `.venv` aktif:

```bash
cd ~/iot_tikus_starter/edge
source .venv/bin/activate

export MQTT_HOST=127.0.0.1
export MQTT_PORT=1883
export MQTT_USER=iotuser
export MQTT_PASSWORD='PASSWORD_MQTT'
export YOLO_MODEL="$PWD/models/best.pt"
export YOLO_CONF=0.45
export TARGET_CLASSES='rat,tikus'

python edge_server.py
```

Server mendengarkan HTTP pada `0.0.0.0:5000`.

Endpoint:

- `GET http://IP_LAPTOP:5000/health`
- `POST http://IP_LAPTOP:5000/upload?capture_id=ID` dengan body JPEG mentah dan header `Content-Type: image/jpeg`.

Gambar tersimpan di `edge/images/`. Hasil YOLO dipublikasikan ke `iot/tikus/inference/result`.

Untuk uji pipeline tanpa `best.pt`:

```bash
cd ~/iot_tikus_starter/edge
source .venv/bin/activate
export MQTT_HOST=127.0.0.1 MQTT_PORT=1883 MQTT_USER=iotuser MQTT_PASSWORD='PASSWORD_MQTT'
export YOLO_MODEL='yolo26n.pt'
python edge_server.py
```

Model pretrained umum bukan model klasifikasi tikus. Untuk sistem utama, kembalikan `YOLO_MODEL` ke `models/best.pt`.

---

# 4. Instalasi Arduino IDE dan library

Dilakukan pada laptop.

1. Instal Arduino IDE.
2. Pada Preferences, tambahkan URL Boards Manager ESP32 dari dokumentasi Espressif.
3. Buka Boards Manager, cari `esp32 by Espressif Systems`, lalu instal paket board.
4. Buka Library Manager dan instal:
   - `PubSubClient`
   - `ArduinoJson`
5. `WiFi.h`, `HTTPClient.h`, dan `esp_camera.h` disediakan oleh paket/core ESP32 yang sesuai.

Board yang digunakan:

- Sketch DevKit: `ESP32 Dev Module`.
- Sketch kamera: `AI Thinker ESP32-CAM` jika tersedia pada paket board. Jika tidak, pilih konfigurasi board ESP32-CAM yang sesuai dengan AI-Thinker.

Aktifkan PSRAM jika terdapat opsi PSRAM pada menu board. Buka Serial Monitor pada 115200 baud.

## 4.1 Sketch DevKit

Buka file:

```text
~/iot_tikus_starter/firmware/devkit_controller/devkit/devkit.ino
```

Ubah SSID, password Wi-Fi, IP laptop, username, dan password MQTT. Gunakan kredensial lab sendiri; jangan commit password nyata. Pin awal di file ini:

```cpp
#define CAMERA_TRIGGER_MODE 0
#define LDR_MODE 1

const int PIR_PIN = 27;
const int TRIG_PIN = 19;
const int ECHO_PIN = 18;
const int LDR_DO_PIN = 26;
const int LDR_AO_PIN = 34;
const int BUZZER_PIN = 33;
const int CAMERA_REQUEST_PIN = 23;
```

Sketch yang disertakan menggunakan `LDR_MODE 1` (AO ke GPIO34). Jika modul hanya memiliki keluaran digital DO, ubah ke `LDR_MODE 0` dan hubungkan DO ke GPIO26. Gunakan mode yang sesuai dengan wiring.

## 4.2 Sketch ESP32-CAM

Buka file:

```text
~/iot_tikus_starter/firmware/esp32cam_camera/esp32cam_camera.ino
```

Ubah SSID, password Wi-Fi, IP laptop pada `MQTT_HOST` dan `EDGE_SERVER_URL`, username, dan password MQTT. Sketch mengirim gambar melalui HTTP; tidak diperlukan sertifikat CA.

Pastikan `CAMERA_TRIGGER_MODE` di KEDUA sketch sama:

- `0`: GPIO langsung.
- `1`: MQTT subscribe.

Default kedua sketch pada paket revisi adalah `0` (GPIO langsung). Untuk menguji MQTT subscribe, ubah keduanya menjadi `1`.

---

# 5. Opsi pemicu capture kamera

## Opsi A — GPIO langsung

Pada kedua sketch, ubah:

```cpp
#define CAMERA_TRIGGER_MODE 0
```

Hubungkan:

| DevKit | ESP32-CAM | Catatan |
|---|---|---|
| GPIO23 | GPIO13 | Request capture; resistor seri sekitar 1 kΩ |
| GND | GND | Ground bersama |

Ketika sensor DevKit memenuhi kondisi PIR HIGH dan jarak valid <= ambang, DevKit memberi pulsa HIGH 120 ms pada GPIO23. ESP32-CAM mendeteksi rising edge pada GPIO13, mengambil gambar, dan mengunggahnya melalui HTTP.

MQTT **tetap aktif** dalam mode ini untuk status ESP32-CAM dan hasil YOLO. Bedanya, topic `iot/tikus/camera/command` tidak digunakan untuk memicu kamera.

## Opsi B — MQTT subscribe

Pada kedua sketch, ubah:

```cpp
#define CAMERA_TRIGGER_MODE 1
```

Tidak ada kabel sinyal GPIO antara kedua board. Kedua board harus berada pada Wi-Fi/LAN yang sama dan menggunakan IP laptop yang sama sebagai broker.

DevKit publish JSON ke `iot/tikus/camera/command`:

```json
{"command":"capture","requested_at_ms":12345}
```

ESP32-CAM subscribe topic tersebut dan mulai capture ketika menerima `command=capture`.

---

# 6. Menjalankan CLI monitor

Jalankan pada **terminal kedua**, jangan hentikan terminal yang menjalankan `edge_server.py`.

Direktori kerja: `~/iot_tikus_starter/edge`.

```bash
cd ~/iot_tikus_starter/edge
source .venv/bin/activate

export MQTT_HOST=127.0.0.1
export MQTT_PORT=1883
export MQTT_USER=iotuser
export MQTT_PASSWORD='PASSWORD_MQTT'

python monitor.py
```

Monitor subscribe ke `iot/tikus/#` dan menampilkan:

- Telemetri dan status PIR, jarak, serta LDR.
- Status kamera: online, capturing, uploaded, atau error.
- Hasil inferensi YOLO dan confidence.
- Status buzzer dan alasan aktivasi.
- Event terbaru.

Tekan `Ctrl+C` untuk menghentikan monitor.

---

# 7. Daftar topic MQTT

| Topic | Publisher | Subscriber | Isi |
|---|---|---|---|
| `iot/tikus/sensor/telemetry` | DevKit | CLI monitor | PIR, jarak, LDR, trigger condition |
| `iot/tikus/control` | Dashboard/laptop | DevKit | Perintah aktuator, threshold, dan capture manual |
| `iot/tikus/camera/command` | DevKit atau laptop | ESP32-CAM | Perintah capture (mode MQTT) |
| `iot/tikus/camera/status` | ESP32-CAM | CLI monitor | online/capturing/uploaded/error |
| `iot/tikus/inference/result` | Server edge | DevKit dan CLI | RAT/OTHER_LIVING/NON_LIVING/UNKNOWN + confidence |
| `iot/tikus/actuator/status` | DevKit | CLI monitor | Status buzzer |
| `iot/tikus/event` | DevKit | CLI monitor | Event sensor/capture/aktuator |

---

# 8. Urutan pengujian dari awal sampai akhir

1. **Daya:** ukur keluaran LM2596 harus 5,0 V sebelum board dipasang.
2. **Broker:** uji `mosquitto_sub` dan `mosquitto_pub` pada `lab/test`.
3. **Python:** buat dan aktifkan `.venv`, instal `requirements.txt`.
4. **YOLO:** uji `best.pt` pada gambar lokal.
5. **HTTP:** jalankan `edge_server.py`, lalu tes `/health` menggunakan `curl http://IP_LAPTOP:5000/health`.
6. **ESP32-CAM mandiri:** unggah sketch kamera, buka Serial Monitor 115200, pastikan OV2640 dan Wi-Fi aktif.
7. **DevKit mandiri:** unggah sketch DevKit, pastikan PIR, jarak HC-SR04, dan LDR terbaca.
8. **Trigger:** uji satu opsi saja (GPIO atau MQTT) dan pastikan ESP32-CAM menerima perintah.
9. **Upload:** periksa gambar baru pada `edge/images/`.
10. **Inferensi:** periksa topic `iot/tikus/inference/result`.
11. **Aktuator:** pastikan buzzer hanya aktif pada hasil `RAT` dengan confidence >= 0,55; uji jenis dan polaritas buzzer terlebih dahulu.
12. **Monitoring:** jalankan `monitor.py` dan pastikan data sensor, status kamera, hasil YOLO, aktuator, dan event terlihat.

Untuk uji capture manual pada **mode MQTT**, jalankan dari direktori mana pun di laptop:

```bash
mosquitto_pub -h 127.0.0.1 -p 1883 \
  -u iotuser -P 'PASSWORD_MQTT' \
  -t iot/tikus/camera/command \
  -m '{"command":"capture"}'
```

Perintah manual ini tidak memicu kamera pada mode GPIO.
Tombol **Capture** pada dashboard mengirim perintah ke DevKit, sehingga tetap berfungsi pada mode GPIO maupun MQTT.

---

# 9. Catatan keselamatan dan troubleshooting

- **Jangan memasukkan 5 V ke GPIO ESP32.** ECHO HC-SR04 wajib memakai pembagi tegangan.
- **Jangan memasok illuminator langsung dari GPIO.** GPIO25 hanya sinyal kontrol; gunakan driver sesuai arus modul IR.
- Pastikan 5 V LM2596 stabil dan arus cukup untuk dua board, sensor, dan buzzer.
- Periksa label tegangan modul LDR. Jika DO berlogika 5 V, jangan sambungkan langsung ke GPIO.
- Pastikan buzzer module cocok dengan sinyal 3,3 V atau gunakan transistor/MOSFET driver.
- Bila MQTT gagal: periksa IP laptop, listener port 1883, username/password, dan firewall.
- Bila upload HTTP gagal: periksa IP `EDGE_SERVER_URL`, firewall port 5000, dan pastikan server edge berjalan.
- Bila kamera gagal: periksa tipe board, kabel fleksibel OV2640, PSRAM, dan suplai 5 V.
- Bila trigger GPIO gagal: pastikan mode `0` pada kedua sketch, GPIO23 ke GPIO13, dan GND bersama.
- Bila trigger MQTT gagal: pastikan mode `1`, ESP32-CAM subscribe topic, dan broker bisa dijangkau kedua board.
- Bila LDR terbalik: ubah `LDR_DARK_LEVEL` atau kalibrasi `LDR_DARK_THRESHOLD`.
- Bila ESP32-CAM restart ketika Wi-Fi/capture: periksa kestabilan regulator dan kabel daya.

## Referensi teknis

- Mosquitto authentication: https://www.mosquitto.org/documentation/authentication-methods/
- Espressif ESP32 Camera Driver: https://github.com/espressif/esp32-camera
- Ultralytics Python usage: https://docs.ultralytics.com/usage/python/
- Arduino ESP32 documentation: https://docs.espressif.com/projects/arduino-esp32/en/latest/
