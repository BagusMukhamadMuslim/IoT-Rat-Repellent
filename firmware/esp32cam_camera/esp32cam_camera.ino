/*
  ESP32-CAM AI-Thinker + OV2640 (RAT HUSH)
  Upload JPEG via HTTP ke Edge Server (Flask + YOLO)
  Trigger: rising edge GPIO13 dari ESP32 DevKit GPIO23
*/

#include <WiFi.h>
#include <WiFiClient.h>
#include <HTTPClient.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include "esp_camera.h"

#define CAMERA_TRIGGER_MODE 0   // 0 = rising edge lewat kabel GPIO13

// ==================== KONFIGURASI JARINGAN ====================
const char* WIFI_SSID       = "GANTI_DENGAN_SSID_WIFI";
const char* WIFI_PASSWORD   = "GANTI_DENGAN_PASSWORD_WIFI";
const char* MQTT_HOST       = "192.168.50.1";
const uint16_t MQTT_PORT    = 1883;
const char* MQTT_USER       = "iotuser";
const char* MQTT_PASSWORD   = "GANTI_DENGAN_PASSWORD_MQTT";
const char* EDGE_SERVER_URL = "http://192.168.50.1:5000";

// ==================== PIN KAMERA (AI-Thinker) ====================
#define PWDN_GPIO_NUM     32
#define RESET_GPIO_NUM    -1
#define XCLK_GPIO_NUM      0
#define SIOD_GPIO_NUM     26
#define SIOC_GPIO_NUM     27
#define Y9_GPIO_NUM       35
#define Y8_GPIO_NUM       34
#define Y7_GPIO_NUM       39
#define Y6_GPIO_NUM       36
#define Y5_GPIO_NUM       21
#define Y4_GPIO_NUM       19
#define Y3_GPIO_NUM       18
#define Y2_GPIO_NUM        5
#define VSYNC_GPIO_NUM    25
#define HREF_GPIO_NUM     23
#define PCLK_GPIO_NUM     22

// Pin Trigger dari ESP32 DevKit (GPIO 23 -> GPIO 13 ESP32-CAM)
const int CAMERA_TRIGGER_PIN = 13;

// ==================== TOPIK MQTT ====================
const char* TOPIC_CAMERA_CMD    = "iot/tikus/camera/command";
const char* TOPIC_CAMERA_STATUS = "iot/tikus/camera/status";
const char* TOPIC_EVENT         = "iot/tikus/event";

// ==================== STATE ====================
WiFiClient mqttNetClient;
PubSubClient mqttClient(mqttNetClient);
bool captureRequested = false;
bool lastGpioLevel = false;
unsigned long lastCaptureMs = 0;
const unsigned long CAMERA_COOLDOWN_MS = 3000;
unsigned long lastMqttAttemptMs = 0;

// ==================== PUBLISH MQTT ====================
template<size_t CAPACITY>
void publishJson(const char* topic, StaticJsonDocument<CAPACITY>& doc) {
  if (!mqttClient.connected()) return;
  char buffer[256];
  size_t n = serializeJson(doc, buffer, sizeof(buffer));
  mqttClient.publish(topic, (const uint8_t*)buffer, n, false);
}

void publishCameraStatus(const char* status, const String& captureId, const char* detail = "", const char* imgUrl = "") {
  StaticJsonDocument<384> doc;
  doc["status"] = status;
  doc["capture_id"] = captureId;
  doc["detail"] = detail;
  if (strlen(imgUrl) > 0) {
    doc["img_url"] = imgUrl;
  }
  doc["ts"] = millis();
  publishJson(TOPIC_CAMERA_STATUS, doc);
}

void publishEvent(const char* eventName, const char* detail) {
  StaticJsonDocument<128> doc;
  doc["event"] = eventName;
  doc["detail"] = detail;
  doc["ts"] = millis();
  publishJson(TOPIC_EVENT, doc);
}

void onMqttMessage(char* topic, byte* payload, unsigned int length) {
#if CAMERA_TRIGGER_MODE == 1
  if (strcmp(topic, TOPIC_CAMERA_CMD) != 0) return;
  StaticJsonDocument<128> doc;
  if (deserializeJson(doc, payload, length)) return;
  const char* command = doc["command"] | "";
  if (strcmp(command, "capture") == 0) captureRequested = true;
#endif
}

void connectWiFi() {
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  Serial.print("Menghubungkan Wi-Fi");
  unsigned long start = millis();
  while (WiFi.status() != WL_CONNECTED && millis() - start < 30000) {
    delay(400);
    Serial.print(".");
  }
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("\nGagal WiFi. Restart...");
    delay(2000);
    ESP.restart();
  }
  Serial.println();
  Serial.print("IP ESP32-CAM: ");
  Serial.println(WiFi.localIP());
}

void ensureMqtt() {
  if (mqttClient.connected() || millis() - lastMqttAttemptMs < 3000) return;
  lastMqttAttemptMs = millis();
  String clientId = "rathush-cam-" + String((uint32_t)ESP.getEfuseMac(), HEX);
  if (mqttClient.connect(clientId.c_str(), MQTT_USER, MQTT_PASSWORD)) {
#if CAMERA_TRIGGER_MODE == 1
    mqttClient.subscribe(TOPIC_CAMERA_CMD, 1);
#endif
    publishCameraStatus("online", "-", "ESP32-CAM online (GPIO Trigger Mode)");
  } else {
    Serial.printf("MQTT gagal, state=%d\n", mqttClient.state());
  }
}

bool initCamera() {
  camera_config_t config;
  config.ledc_channel = LEDC_CHANNEL_0;
  config.ledc_timer = LEDC_TIMER_0;
  config.pin_d0 = Y2_GPIO_NUM;
  config.pin_d1 = Y3_GPIO_NUM;
  config.pin_d2 = Y4_GPIO_NUM;
  config.pin_d3 = Y5_GPIO_NUM;
  config.pin_d4 = Y6_GPIO_NUM;
  config.pin_d5 = Y7_GPIO_NUM;
  config.pin_d6 = Y8_GPIO_NUM;
  config.pin_d7 = Y9_GPIO_NUM;
  config.pin_xclk = XCLK_GPIO_NUM;
  config.pin_pclk = PCLK_GPIO_NUM;
  config.pin_vsync = VSYNC_GPIO_NUM;
  config.pin_href = HREF_GPIO_NUM;
  config.pin_sccb_sda = SIOD_GPIO_NUM;
  config.pin_sccb_scl = SIOC_GPIO_NUM;
  config.pin_pwdn = PWDN_GPIO_NUM;
  config.pin_reset = RESET_GPIO_NUM;
  config.xclk_freq_hz = 20000000;
  config.pixel_format = PIXFORMAT_JPEG;
  config.frame_size = FRAMESIZE_VGA;
  config.jpeg_quality = 12;
  config.fb_count = psramFound() ? 2 : 1;
  config.grab_mode = CAMERA_GRAB_LATEST;
  config.fb_location = psramFound() ? CAMERA_FB_IN_PSRAM : CAMERA_FB_IN_DRAM;

  esp_err_t err = esp_camera_init(&config);
  if (err != ESP_OK) {
    Serial.printf("Kamera gagal: 0x%x\n", err);
    return false;
  }
  return true;
}

bool uploadJpeg(camera_fb_t* fb, const String& captureId, String& outImgUrl) {
  WiFiClient client;
  HTTPClient http;
  String url = String(EDGE_SERVER_URL) + "/upload?capture_id=" + captureId;
  
  if (!http.begin(client, url)) {
    Serial.println("HTTP begin gagal");
    return false;
  }

  http.setTimeout(20000);
  http.addHeader("Content-Type", "image/jpeg");
  http.addHeader("X-Capture-ID", captureId);
  
  int statusCode = http.POST(fb->buf, fb->len);
  String response = http.getString();
  Serial.printf("HTTP status: %d | %s\n", statusCode, response.c_str());
  
  bool success = (statusCode >= 200 && statusCode < 300);
  if (success) {
    outImgUrl = String(EDGE_SERVER_URL) + "/images/" + captureId + ".jpg";
  }
  
  http.end();
  return success;
}

void captureAndUpload() {
  String captureId = String((uint32_t)ESP.getEfuseMac(), HEX) + "-" + String(millis());
  Serial.println("Trigger GPIO diterima! Mengambil foto instan...");

  camera_fb_t* oldFrame = esp_camera_fb_get();
  if (oldFrame) esp_camera_fb_return(oldFrame);

  camera_fb_t* fb = esp_camera_fb_get();
  if (!fb) {
    publishCameraStatus("capture_error", captureId, "Gagal ambil frame dari sensor");
    return;
  }

  publishCameraStatus("capturing", captureId, "Foto berhasil diambil, mengunggah ke edge...");
  Serial.printf("JPEG Size: %u bytes\n", (unsigned int)fb->len);

  String imgUrl = "";
  bool uploaded = uploadJpeg(fb, captureId, imgUrl);
  esp_camera_fb_return(fb);

  if (uploaded) {
    publishCameraStatus("uploaded", captureId, "Terkirim ke edge server", imgUrl.c_str());
    publishEvent("CAPTURE_UPLOADED", captureId.c_str());
  } else {
    publishCameraStatus("upload_error", captureId, "HTTP upload gagal");
    publishEvent("CAPTURE_FAILED", "Upload ke edge server gagal");
  }
}

void setup() {
  Serial.begin(115200);
#if CAMERA_TRIGGER_MODE == 0
  pinMode(CAMERA_TRIGGER_PIN, INPUT_PULLDOWN);
#endif

  if (!initCamera()) {
    Serial.println("Kamera gagal. Periksa wiring & PSRAM.");
    while (true) delay(1000);
  }

  connectWiFi();
  mqttClient.setServer(MQTT_HOST, MQTT_PORT);
  mqttClient.setCallback(onMqttMessage);
  mqttClient.setBufferSize(512);
}

void loop() {
  if (WiFi.status() != WL_CONNECTED) connectWiFi();
  ensureMqtt();
  mqttClient.loop();

#if CAMERA_TRIGGER_MODE == 0
  bool currentLevel = digitalRead(CAMERA_TRIGGER_PIN) == HIGH;
  if (currentLevel && !lastGpioLevel) {
    captureRequested = true;
  }
  lastGpioLevel = currentLevel;
#endif

  if (captureRequested && millis() - lastCaptureMs >= CAMERA_COOLDOWN_MS) {
    captureRequested = false;
    lastCaptureMs = millis();
    captureAndUpload();
  }
  delay(2);
}
