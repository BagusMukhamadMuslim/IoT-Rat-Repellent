/*
  ESP32 DevKit V1 - Sensor Controller + IR LED + Buzzer (Aktif)
  Buzzer: AKTIF — digitalWrite HIGH/LOW
  Pattern: 
    - Trigger terpicu: Berbunyi 2 detik.
    - YOLO Konfirmasi Tikus (RAT): Berbunyi 10 detik (4s ON -> 2s OFF -> 4s ON).
*/

#include <WiFi.h>
#include <PubSubClient.h>
#include <ArduinoJson.h>
#include <Preferences.h>

#define CAMERA_TRIGGER_MODE 0
#define LDR_MODE 1

// ==================== KONFIGURASI ====================
const char* WIFI_SSID = "GANTI_DENGAN_SSID_WIFI";
const char* WIFI_PASSWORD = "GANTI_DENGAN_PASSWORD_WIFI";
const char* MQTT_HOST = "192.168.50.1";
const uint16_t MQTT_PORT = 1883;
const char* MQTT_USER = "iotuser";
const char* MQTT_PASSWORD = "GANTI_DENGAN_PASSWORD_MQTT";

// ==================== PIN ====================
const int PIR_PIN = 27;
const int TRIG_PIN = 19;
const int ECHO_PIN = 18;
const int LDR_DO_PIN = 26;
const int LDR_AO_PIN = 34;
const int BUZZER_PIN = 33;
const int IR_LED_PIN = 25;
const int CAMERA_REQUEST_PIN = 23;

// ==================== KALIBRASI ====================
float distanceThresholdCm = 50.0f;
float luxThreshold = 80.0f;
const unsigned long TELEMETRY_INTERVAL_MS = 1000;
const unsigned long CAPTURE_COOLDOWN_MS = 8000;
const int LDR_DARK_LEVEL = HIGH;

// --- BUZZER (AKTIF: HIGH = bunyi, LOW = mati) ---
enum BuzzerMode { BUZZER_OFF_MODE, BUZZER_TRIGGER_MODE, BUZZER_YOLO_MODE };
BuzzerMode currentBuzzerMode = BUZZER_OFF_MODE;

unsigned long buzzerPhaseStartMs = 0;
int buzzerPhaseStep = 0;
bool buzzerOn = false;
const unsigned int BUZZER_FREQ = 2000;

// ==================== TOPIK ====================
const char* TOPIC_TELEMETRY = "iot/tikus/sensor/telemetry";
const char* TOPIC_EVENT = "iot/tikus/event";
const char* TOPIC_ACTUATOR = "iot/tikus/actuator/status";
const char* TOPIC_CONTROL = "iot/tikus/control";
const char* TOPIC_CAMERA_CMD = "iot/tikus/camera/command";
const char* TOPIC_INFERENCE = "iot/tikus/inference/result";

// ==================== STATE ====================
WiFiClient wifiClient;
PubSubClient mqttClient(wifiClient);
Preferences preferences;

unsigned long lastTelemetryMs = 0;
unsigned long lastTriggerMs = 0;
unsigned long lastMqttAttemptMs = 0;
unsigned long lastUltrasonicMs = 0;
float lastDistanceCm = -1.0f;
int ultrasonicFailCount = 0;
bool lastTriggerCondition = false;
bool irLedOn = false;
bool irLedAuto = true;
bool isAutoMode = true;

// Forward declaration
void publishActuatorStatus();
void publishEvent(const char* eventName, const char* detail);

// ==================== SENSOR ====================
float readDistanceCm() {
  if (millis() - lastUltrasonicMs < 60) {
    return lastDistanceCm;
  }
  lastUltrasonicMs = millis();

  digitalWrite(TRIG_PIN, LOW);
  delayMicroseconds(5);
  digitalWrite(TRIG_PIN, HIGH);
  delayMicroseconds(15);
  digitalWrite(TRIG_PIN, LOW);

  unsigned long duration = pulseIn(ECHO_PIN, HIGH, 35000UL);
  if (duration == 0) {
    ultrasonicFailCount++;
    if (ultrasonicFailCount >= 3) {
      lastDistanceCm = -1.0f;
    }
    return lastDistanceCm;
  }

  ultrasonicFailCount = 0;
  lastDistanceCm = (duration * 0.0343f) / 2.0f;
  return lastDistanceCm;
}

int readLdrRaw() {
#if LDR_MODE == 0
  return digitalRead(LDR_DO_PIN);
#else
  return analogRead(LDR_AO_PIN);
#endif
}

float readLux(int ldrRaw) {
#if LDR_MODE == 0
  return (ldrRaw == LDR_DARK_LEVEL) ? 0.0f : 1000.0f;
#else
  if (ldrRaw <= 0) return 0.0f;
  if (ldrRaw >= 4095) return 10000.0f;
  float rLdr = 10000.0f * ((4095.0f / (float)ldrRaw) - 1.0f);
  return powf((50.0f * 1000.0f * powf(10.0f, 0.7f)) / rLdr, 1.0f / 0.7f);
#endif
}

bool isDark(float lux) {
  return lux < luxThreshold;
}

// ==================== IR LED ====================
void setIrLed(bool on) {
  if (irLedOn == on) return;
  irLedOn = on;
  digitalWrite(IR_LED_PIN, on ? HIGH : LOW);
  publishActuatorStatus();
  publishEvent("IR_LED_CHANGE", on ? "IR LED ON" : "IR LED OFF");
}

void setIrLedMode(const char* mode) {
  if (strcmp(mode, "ON") == 0) {
    irLedAuto = false;
    setIrLed(true);
  } else if (strcmp(mode, "OFF") == 0) {
    irLedAuto = false;
    setIrLed(false);
  } else {
    irLedAuto = true;
    int ldrRaw = readLdrRaw();
    setIrLed(isDark(readLux(ldrRaw)));
  }
  publishEvent("IR_LED_MODE", mode);
}

// ==================== BUZZER LOGIC ====================
void startBuzzerTrigger() {
  currentBuzzerMode = BUZZER_TRIGGER_MODE;
  buzzerPhaseStartMs = millis();
  buzzerPhaseStep = 0;
  tone(BUZZER_PIN, BUZZER_FREQ);
  buzzerOn = true;
  publishActuatorStatus();
  publishEvent("BUZZER_CHANGE", "Buzzer Trigger 2s ON");
}

void startBuzzerYoloCycle() {
  currentBuzzerMode = BUZZER_YOLO_MODE;
  buzzerPhaseStartMs = millis();
  buzzerPhaseStep = 0; // Step 0: 4s ON
  tone(BUZZER_PIN, BUZZER_FREQ);
  buzzerOn = true;
  publishActuatorStatus();
  publishEvent("BUZZER_CHANGE", "Buzzer YOLO Cycle Started (10s)");
}

void stopBuzzer() {
  currentBuzzerMode = BUZZER_OFF_MODE;
  buzzerOn = false;
  noTone(BUZZER_PIN);
  digitalWrite(BUZZER_PIN, LOW);
  publishActuatorStatus();
  publishEvent("BUZZER_CHANGE", "Buzzer OFF");
}

void updateBuzzer() {
  if (currentBuzzerMode == BUZZER_OFF_MODE) return;
  unsigned long elapsed = millis() - buzzerPhaseStartMs;

  if (currentBuzzerMode == BUZZER_TRIGGER_MODE) {
    // Berbunyi selama 2 detik saat trigger terpicu
    if (elapsed >= 2000) {
      stopBuzzer();
    }
  } 
  else if (currentBuzzerMode == BUZZER_YOLO_MODE) {
    // Pola YOLO 10 detik: 4s ON -> 2s OFF -> 4s ON
    if (buzzerPhaseStep == 0) { // 4 detik ON pertama
      if (elapsed >= 4000) {
        buzzerPhaseStep = 1;
        buzzerPhaseStartMs = millis();
        noTone(BUZZER_PIN);
        digitalWrite(BUZZER_PIN, LOW);
        buzzerOn = false;
        publishActuatorStatus();
      }
    } else if (buzzerPhaseStep == 1) { // 2 detik OFF
      if (elapsed >= 2000) {
        buzzerPhaseStep = 2;
        buzzerPhaseStartMs = millis();
        tone(BUZZER_PIN, BUZZER_FREQ);
        buzzerOn = true;
        publishActuatorStatus();
      }
    } else if (buzzerPhaseStep == 2) { // 4 detik ON terakhir
      if (elapsed >= 4000) {
        stopBuzzer();
      }
    }
  }
}

// ==================== PUBLISH ====================
template <size_t N>
void publishJson(const char* topic, StaticJsonDocument<N>& doc) {
  if (!mqttClient.connected()) return;
  char buffer[512];
  size_t n = serializeJson(doc, buffer, sizeof(buffer));
  mqttClient.publish(topic, (const uint8_t*)buffer, n, false);
}

void publishEvent(const char* eventName, const char* detail) {
  StaticJsonDocument<192> doc;
  doc["event"] = eventName;
  doc["detail"] = detail;
  doc["ts"] = millis();
  publishJson(TOPIC_EVENT, doc);
}

void publishActuatorStatus() {
  StaticJsonDocument<256> doc;
  doc["buzzer"] = buzzerOn ? "ON" : "OFF";
  doc["ir_led"] = irLedOn ? "ON" : "OFF";
  doc["ir_mode"] = irLedAuto ? "AUTO" : (irLedOn ? "MANUAL_ON" : "MANUAL_OFF");
  doc["mode"] = isAutoMode ? "AUTO" : "MANUAL";
  doc["distance_threshold_cm"] = distanceThresholdCm;
  doc["lux_threshold"] = luxThreshold;
  publishJson(TOPIC_ACTUATOR, doc);
}

void publishTelemetry(int pir, float distance, int ldrRaw, float lux, bool dark, bool trigger) {
  StaticJsonDocument<320> doc;
  doc["pir"] = pir == HIGH;
  doc["distance"] = distance;
  doc["ldr_raw"] = ldrRaw;
  doc["lux"] = roundf(lux * 10.0f) / 10.0f;
  doc["dark"] = dark;
  doc["rssi"] = WiFi.RSSI();
  doc["trigger"] = trigger;
  publishJson(TOPIC_TELEMETRY, doc);
}

// ==================== TRIGGER KAMERA ====================
void triggerCamera(const char* reason) {
#if CAMERA_TRIGGER_MODE == 0
  digitalWrite(CAMERA_REQUEST_PIN, HIGH);
  delay(120);
  digitalWrite(CAMERA_REQUEST_PIN, LOW);
  publishEvent("CAPTURE_GPIO", reason);
#else
  StaticJsonDocument<96> doc;
  doc["command"] = "capture";
  doc["reason"] = reason;
  char buffer[96];
  size_t n = serializeJson(doc, buffer, sizeof(buffer));
  bool sent = mqttClient.publish(TOPIC_CAMERA_CMD, (const uint8_t*)buffer, n, false);
  publishEvent(sent ? "CAPTURE_MQTT" : "CAPTURE_FAILED", reason);
#endif
}

// ==================== MQTT CALLBACK ====================
void onMqttMessage(char* topic, byte* payload, unsigned int length) {
  if (strcmp(topic, TOPIC_INFERENCE) == 0) {
    StaticJsonDocument<512> doc;
    if (deserializeJson(doc, payload, length)) return;

    const char* decision = doc["decision"] | "UNKNOWN";
    float confidence = doc["confidence"] | 0.0f;

    if (isAutoMode && strcmp(decision, "RAT") == 0 && confidence >= 0.55f) {
      startBuzzerYoloCycle(); // Berbunyi siklus 10 detik khusus deteksi tikus
      char detailBuf[64];
      snprintf(detailBuf, sizeof(detailBuf), "conf=%.2f", confidence);
      publishEvent("YOLO_RAT_CONFIRMED", detailBuf);
    }
    return;
  }

  if (strcmp(topic, TOPIC_CONTROL) != 0) return;

  StaticJsonDocument<256> doc;
  if (deserializeJson(doc, payload, length)) return;
  const char* command = doc["command"] | "";

  if (strcmp(command, "CAPTURE") == 0) {
    triggerCamera("Manual Web");
  } else if (strcmp(command, "BUZZER_ON") == 0) {
    startBuzzerTrigger();
  } else if (strcmp(command, "BUZZER_OFF") == 0) {
    stopBuzzer();
  } else if (strcmp(command, "IR_ON") == 0) {
    setIrLedMode("ON");
  } else if (strcmp(command, "IR_OFF") == 0) {
    setIrLedMode("OFF");
  } else if (strcmp(command, "IR_AUTO") == 0) {
    setIrLedMode("AUTO");
  } else if (strcmp(command, "MODE_AUTO") == 0) {
    isAutoMode = true;
    publishEvent("MODE_CHANGE", "AUTO");
    publishActuatorStatus();
  } else if (strcmp(command, "MODE_MANUAL") == 0) {
    isAutoMode = false;
    publishEvent("MODE_CHANGE", "MANUAL");
    publishActuatorStatus();
  } else if (strcmp(command, "GET_STATUS") == 0) {
    publishActuatorStatus();
  } else if (strcmp(command, "SET_THRESHOLD") == 0) {
    if (doc.containsKey("distance_cm")) {
      float newDist = doc["distance_cm"].as<float>();
      if (!isnan(newDist) && newDist >= 2.0f && newDist <= 400.0f) {
        distanceThresholdCm = newDist;
        preferences.putFloat("dist_cm", distanceThresholdCm);
      }
    }
    if (doc.containsKey("lux")) {
      float newLux = doc["lux"].as<float>();
      if (!isnan(newLux) && newLux >= 0.0f) {
        luxThreshold = newLux;
        preferences.putFloat("lux_th", luxThreshold);
      }
    }
    char detailBuf[96];
    snprintf(detailBuf, sizeof(detailBuf), "Jarak: %.1f cm, Lux: %.1f lux", distanceThresholdCm, luxThreshold);
    publishEvent("THRESHOLD_UPDATE", detailBuf);
    publishActuatorStatus();
  }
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
  Serial.print("IP DevKit: ");
  Serial.println(WiFi.localIP());
}

void ensureMqtt() {
  if (mqttClient.connected() || millis() - lastMqttAttemptMs < 3000) return;
  lastMqttAttemptMs = millis();
  String clientId = "rathush-devkit-" + String((uint32_t)ESP.getEfuseMac(), HEX);
  if (mqttClient.connect(clientId.c_str(), MQTT_USER, MQTT_PASSWORD)) {
    mqttClient.subscribe(TOPIC_CONTROL, 1);
    mqttClient.subscribe(TOPIC_INFERENCE, 1);
    publishEvent("DEVICE_ONLINE", "ESP32 DevKit online");
    publishActuatorStatus();
  } else {
    Serial.printf("MQTT gagal, state=%d\n", mqttClient.state());
  }
}

void setup() {
  Serial.begin(115200);
  pinMode(PIR_PIN, INPUT);
  pinMode(TRIG_PIN, OUTPUT);
  pinMode(ECHO_PIN, INPUT);
  pinMode(BUZZER_PIN, OUTPUT);
  pinMode(IR_LED_PIN, OUTPUT);
  digitalWrite(TRIG_PIN, LOW);
  digitalWrite(BUZZER_PIN, LOW);
  digitalWrite(IR_LED_PIN, LOW);

#if LDR_MODE == 0
  pinMode(LDR_DO_PIN, INPUT);
#endif
#if CAMERA_TRIGGER_MODE == 0
  pinMode(CAMERA_REQUEST_PIN, OUTPUT);
  digitalWrite(CAMERA_REQUEST_PIN, LOW);
#endif

  preferences.begin("rathush", false);
  distanceThresholdCm = preferences.getFloat("dist_cm", 50.0f);
  if (isnan(distanceThresholdCm) || distanceThresholdCm < 2.0f || distanceThresholdCm > 400.0f) {
    distanceThresholdCm = 50.0f;
  }
  luxThreshold = preferences.getFloat("lux_th", 80.0f);
  if (isnan(luxThreshold) || luxThreshold < 0.0f) {
    luxThreshold = 80.0f;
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

  int pir = digitalRead(PIR_PIN);
  float distance = readDistanceCm();
  int ldrRaw = readLdrRaw();
  float lux = readLux(ldrRaw);
  bool dark = isDark(lux);
  bool distanceValid = distance > 0.0f && distance <= 450.0f;
  bool triggerCondition = (pir == HIGH && distanceValid && distance <= distanceThresholdCm);

  updateBuzzer();

  if (millis() - lastTelemetryMs >= TELEMETRY_INTERVAL_MS) {
    lastTelemetryMs = millis();
    publishTelemetry(pir, distance, ldrRaw, lux, dark, triggerCondition);

    Serial.printf("[SENSOR] PIR=%d | Jarak=%.1f cm (Th=%.1f cm) | Lux=%.1f (Th=%.1f)\n",
      pir, distance, distanceThresholdCm, lux, luxThreshold);

    if (irLedAuto) {
      setIrLed(dark);
    }
  }

  if (triggerCondition && !lastTriggerCondition && millis() - lastTriggerMs >= CAPTURE_COOLDOWN_MS) {
    lastTriggerMs = millis();
    triggerCamera("PIR + Ultrasonik");
    startBuzzerTrigger(); // Buzzer menyala 2 detik saat trigger awal terpicu

    char detailBuf[96];
    snprintf(detailBuf, sizeof(detailBuf), "Jarak: %dcm, Cahaya: %.1f lux%s",
      (int)distance, lux, dark ? " (gelap)" : "");
    publishEvent("DETECTION", detailBuf);
  }
  lastTriggerCondition = triggerCondition;

  delay(5);
}
