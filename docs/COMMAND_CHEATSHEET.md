# Ringkasan Perintah dan Direktori Eksekusi

Ganti `~/iot_tikus_starter` bila project berada di lokasi lain. Alamat default Access Point adalah `192.168.50.1`; sesuaikan alamat IP, SSID, dan kredensial dengan jaringan lab Anda. Jangan commit password atau sertifikat/private key lokal.

## 1. Instal broker Mosquitto

Jalankan di laptop Linux:

```bash
sudo apt update
sudo apt install -y mosquitto mosquitto-clients
sudo systemctl enable --now mosquitto
sudo mosquitto_passwd -c /etc/mosquitto/passwd iotuser
sudo nano /etc/mosquitto/conf.d/iot.conf
```

Isi konfigurasi MQTT:

```conf
listener 1883 0.0.0.0
allow_anonymous false
password_file /etc/mosquitto/passwd
persistence true
persistence_location /var/lib/mosquitto/
```

Konfigurasikan listener dashboard di `/etc/mosquitto/conf.d/iot-websocket.conf`:

```conf
listener 9002 0.0.0.0
protocol websockets
allow_anonymous false
password_file /etc/mosquitto/passwd
```

Atur izin dan restart:

```bash
sudo chown root:mosquitto /etc/mosquitto/passwd
sudo chmod 640 /etc/mosquitto/passwd
sudo systemctl restart mosquitto
sudo ss -lntp | grep -E '1883|9002'
```

Port 9002 menggunakan WebSocket tanpa TLS. Batasi akses kedua port pada jaringan lab tepercaya dan jangan buka ke internet.

## 2. Siapkan Python

Jalankan dari `~/iot_tikus_starter/edge`:

```bash
cd ~/iot_tikus_starter/edge
sudo apt install -y python3 python3-venv python3-pip python3-dev libgl1 libglib2.0-0
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Salin model YOLO yang dilatih ke `edge/models/best.pt`. Model dan gambar hasil capture sengaja tidak disertakan dalam Git.

## 3. Jalankan server YOLO dan monitor MQTT

Atur kredensial melalui environment pada setiap terminal:

```bash
cd ~/iot_tikus_starter/edge
source .venv/bin/activate
export MQTT_HOST=127.0.0.1 MQTT_PORT=1883
export MQTT_USER=iotuser MQTT_PASSWORD='PASSWORD_MQTT'
export YOLO_MODEL="$PWD/models/best.pt"
export YOLO_CONF=0.45 TARGET_CLASSES='rat,tikus'
python edge_server.py
```

Server melayani HTTP pada port 5000. Tes health check:

```bash
curl http://127.0.0.1:5000/health
```

Di terminal lain, gunakan environment MQTT yang sama lalu jalankan:

```bash
cd ~/iot_tikus_starter/edge
source .venv/bin/activate
export MQTT_HOST=127.0.0.1 MQTT_PORT=1883
export MQTT_USER=iotuser MQTT_PASSWORD='PASSWORD_MQTT'
python monitor.py
```

## 4. Set kredensial perangkat dan dashboard

- Kedua sketch Arduino: atur SSID/password Wi-Fi, IP broker, username, dan password MQTT sebelum mengunggah firmware.
- Dashboard: ubah opsi `password` pada `mqtt.connect` di `edge/web/app.js` ke password broker.
- Jangan commit kredensial nyata. Gunakan jaringan lab terisolasi karena perangkat memakai HTTP dan MQTT/WebSocket tanpa TLS.

## 5. Uji pemicu capture mode MQTT

Perintah ini hanya memicu kamera jika `CAMERA_TRIGGER_MODE` di kedua sketch disetel ke `1`:

```bash
mosquitto_pub -h 127.0.0.1 -p 1883 \
  -u iotuser -P 'PASSWORD_MQTT' \
  -t iot/tikus/camera/command \
  -m '{"command":"capture"}'
```

Untuk mode GPIO (`CAMERA_TRIGGER_MODE 0`), hubungkan GPIO23 DevKit ke GPIO13 ESP32-CAM dan satukan GND.
