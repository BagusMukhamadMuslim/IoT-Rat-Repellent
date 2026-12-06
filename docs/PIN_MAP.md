# Peta Pin dan Pengkabelan — Prototipe Awal

## A. ESP32 DevKit V1

| Modul | Pin modul | DevKit GPIO / rail | Catatan |
|---|---|---:|---|
| PIR HC-SR501 | VCC | 5 V rail | Cek label modul |
| PIR HC-SR501 | GND | GND rail | Ground bersama |
| PIR HC-SR501 | OUT | GPIO27 | Input gerakan |
| HC-SR04 | VCC | 5 V rail | Daya sensor |
| HC-SR04 | GND | GND rail | Ground bersama |
| HC-SR04 | TRIG | GPIO19 | Output |
| HC-SR04 | ECHO | GPIO18 via pembagi 1kΩ/2kΩ | Jangan 5 V langsung ke GPIO |
| LDR digital | VCC | 3V3 jika modul mendukung | Pastikan DO tidak 5 V |
| LDR digital | GND | GND rail | Ground bersama |
| LDR digital | DO | GPIO26 | Firmware `LDR_MODE 0` |
| LDR analog | AO | GPIO34 | Default sketch `LDR_MODE 1`; membaca nilai ADC dan menghitung estimasi lux |
| Buzzer module | VCC | Sesuai label | Jangan asumsikan 5 V |
| Buzzer module | GND | GND rail | Ground bersama |
| Buzzer module | SIG/S | GPIO33 | Driver transistor jika input/arus modul perlu |
| IR LED module | IN/SIG | GPIO25 | Opsional; pakai driver sesuai beban, jangan hubungkan illuminator langsung ke GPIO |
| ESP32-CAM trigger | — | GPIO23 | Hanya mode GPIO |

## B. ESP32-CAM AI-Thinker + OV2640

| Sinyal OV2640 | GPIO |
|---|---:|
| PWDN | 32 |
| RESET | -1 / tidak dipakai |
| XCLK | 0 |
| SIOD/SCCB SDA | 26 |
| SIOC/SCCB SCL | 27 |
| Y2/D0 | 5 |
| Y3/D1 | 18 |
| Y4/D2 | 19 |
| Y5/D3 | 21 |
| Y6/D4 | 36 |
| Y7/D5 | 39 |
| Y8/D6 | 34 |
| Y9/D7 | 35 |
| VSYNC | 25 |
| HREF | 23 |
| PCLK | 22 |

GPIO13 pada ESP32-CAM dipakai sebagai input trigger pada mode GPIO. Jangan mengaktifkan microSD SD_MMC 4-bit pada saat yang sama, karena GPIO13 digunakan sebagai jalur data SD.

## C. Interkoneksi antar-board

| DevKit V1 | ESP32-CAM | Dipakai pada |
|---|---|---|
| GPIO23 | GPIO13 | Mode GPIO (`CAMERA_TRIGGER_MODE 0`) |
| GND | GND | Mode GPIO; wajib common ground |
| Wi-Fi ke broker | Wi-Fi ke broker | Kedua mode |

Gunakan resistor seri sekitar 1 kΩ pada jalur trigger dan jangan pernah menyambung pin GPIO ke 5 V.

## D. Distribusi daya

| Jalur | Hubungkan ke |
|---|---|
| Adaptor 12 V (+) | LM2596 IN+ |
| Adaptor 12 V (-) | LM2596 IN- |
| LM2596 OUT+ 5 V | 5 V rail breadboard/terminal |
| LM2596 OUT- | GND rail breadboard/terminal |
| 5 V rail | DevKit VIN/5V (sesuai label board), ESP32-CAM 5V, PIR VCC, HC-SR04 VCC |
| GND rail | GND semua board dan modul |
| DevKit 3V3 | VCC LDR jika modul mendukung 3,3 V |

Ukur 5 V LM2596 dengan multimeter sebelum menyambungkan board. Jangan memberi suplai USB dan suplai eksternal secara bersamaan kecuali board memang mendukung power-path tersebut.

## E. Pembagi tegangan ECHO HC-SR04

```text
ECHO ----[ 1 kΩ ]----+---- GPIO18
                    |
                  [ 2 kΩ ]
                    |
                   GND
```

Output ECHO sekitar 5 V diturunkan menjadi sekitar 3,3 V.

## F. Catatan LDR

- Modul tiga pin VCC/GND/DO: gunakan DO ke GPIO26; kemungkinan komparator/pembagi tegangan sudah berada pada modul.
- Modul empat pin VCC/GND/AO/DO: pilih AO ke GPIO34 untuk pembacaan ADC atau DO ke GPIO26 untuk status digital.
- Jangan memasang resistor pembagi LDR eksternal tanpa mengetahui rangkaian modul.
- Jika modul diberi 5 V, ukur tegangan DO sebelum menghubungkan ke GPIO ESP32. Input GPIO ESP32 tidak 5 V tolerant.
