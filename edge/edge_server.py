import json
import os
import re
import time
from datetime import datetime, timezone
from pathlib import Path

import paho.mqtt.client as mqtt
from flask import Flask, jsonify, request, send_from_directory
from ultralytics import YOLO

try:
    import psutil
except ImportError:
    psutil = None

BASE_DIR = Path(__file__).resolve().parent
IMAGE_DIR = BASE_DIR / "images"
IMAGE_DIR.mkdir(parents=True, exist_ok=True)
WEB_DIR = BASE_DIR / "web"

BROKER_HOST = os.getenv("MQTT_HOST", "127.0.0.1")
BROKER_PORT = int(os.getenv("MQTT_PORT", "1883"))
MQTT_USER = os.getenv("MQTT_USER", "iotuser")
MQTT_PASSWORD = os.getenv("MQTT_PASSWORD", "")
MODEL_PATH = os.getenv("YOLO_MODEL", str(BASE_DIR / "models" / "best.pt"))
CONFIDENCE = float(os.getenv("YOLO_CONF", "0.45"))
IMG_SIZE = int(os.getenv("YOLO_IMGSZ", "640"))
TARGET_LABELS = {
    x.strip().lower()
    for x in os.getenv("TARGET_CLASSES", "rat,tikus,mouse").split(",")
    if x.strip()
}

TOPIC_RESULT = "iot/tikus/inference/result"
TOPIC_CAMERA_STATUS = "iot/tikus/camera/status"
TOPIC_EDGE_METRICS = "iot/tikus/metrics/edge"

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 6 * 1024 * 1024

print(f"[EDGE] Loading YOLO model: {MODEL_PATH}")
model = YOLO(MODEL_PATH)
print("[EDGE] YOLO model loaded")

if psutil is not None:
    psutil.cpu_percent(interval=None)

mqtt_client = mqtt.Client(
    callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
    client_id="edge-yolo-server",
)
mqtt_client.username_pw_set(MQTT_USER, MQTT_PASSWORD)
mqtt_client.connect(BROKER_HOST, BROKER_PORT, keepalive=60)
mqtt_client.loop_start()


def build_public_base_url() -> str:
    forwarded_proto = request.headers.get("X-Forwarded-Proto", "").split(",")[0].strip()
    forwarded_host = request.headers.get("X-Forwarded-Host", "").split(",")[0].strip()
    if forwarded_proto and forwarded_host:
        return f"{forwarded_proto}://{forwarded_host}"
    return request.host_url.rstrip("/")


def get_system_snapshot() -> dict:
    if psutil is None:
        return {"cpu_pct": None, "ram_pct": None, "ram_used_mb": None, "ram_total_mb": None}
    vm = psutil.virtual_memory()
    return {
        "cpu_pct": round(psutil.cpu_percent(interval=None), 1),
        "ram_pct": round(vm.percent, 1),
        "ram_used_mb": round(vm.used / (1024 * 1024), 0),
        "ram_total_mb": round(vm.total / (1024 * 1024), 0),
    }


def classify_result(result):
    names = result.names
    detections = []
    if result.boxes is not None:
        for box in result.boxes:
            class_id = int(box.cls[0].item())
            confidence = float(box.conf[0].item())
            label = str(names[class_id]).strip()
            detections.append({"class": label, "confidence": round(confidence, 4)})

    target = [
        d
        for d in detections
        if d["class"].lower() in TARGET_LABELS and d["confidence"] >= CONFIDENCE
    ]
    other_living_labels = {"other_living", "human", "person", "cat", "dog", "bird"}
    non_living_labels = {"non_living", "object", "inanimate"}

    if target:
        decision = "RAT"
        confidence = max(d["confidence"] for d in target)
    elif any(d["class"].lower() in other_living_labels for d in detections):
        decision = "OTHER_LIVING"
        confidence = max(d["confidence"] for d in detections)
    elif any(d["class"].lower() in non_living_labels for d in detections):
        decision = "NON_LIVING"
        confidence = max(d["confidence"] for d in detections)
    else:
        decision = "UNKNOWN"
        confidence = max((d["confidence"] for d in detections), default=0.0)

    return decision, confidence, detections


@app.get("/health")
def health():
    return jsonify(
        {
            "status": "ok",
            "model": str(MODEL_PATH),
            "mqtt": mqtt_client.is_connected(),
            "system": get_system_snapshot(),
        }
    )


@app.post("/upload")
def upload_image():
    t_start = time.perf_counter()
    image_bytes = request.get_data(cache=False)
    if not image_bytes:
        return jsonify({"error": "request body kosong"}), 400
    if len(image_bytes) > app.config["MAX_CONTENT_LENGTH"]:
        return jsonify({"error": "gambar melebihi batas ukuran"}), 413

    raw_id = (
        request.args.get("capture_id")
        or request.headers.get("X-Capture-ID")
        or str(int(time.time() * 1000))
    )
    capture_id = re.sub(r"[^A-Za-z0-9_-]", "_", raw_id)[:64]
    image_path = IMAGE_DIR / f"{capture_id}.jpg"
    image_path.write_bytes(image_bytes)

    t_infer_start = time.perf_counter()
    try:
        prediction = model.predict(
            source=str(image_path), imgsz=IMG_SIZE, conf=CONFIDENCE, verbose=False
        )[0]
        decision, confidence, detections = classify_result(prediction)
    except Exception as exc:
        app.logger.exception("YOLO inference failed")
        return (
            jsonify(
                {"error": "inferensi gagal", "detail": str(exc), "capture_id": capture_id}
            ),
            500,
        )
    t_end = time.perf_counter()

    img_bytes_len = len(image_bytes)
    infer_ms = round((t_end - t_infer_start) * 1000, 1)
    total_edge_ms = round((t_end - t_start) * 1000, 1)
    est_kbps = round((img_bytes_len / 1024) / max((t_end - t_start), 1e-3), 1)

    base_url = build_public_base_url()
    image_url = f"{base_url}/images/{capture_id}.jpg"

    payload = {
        "capture_id": capture_id,
        "decision": decision,
        "confidence": confidence,
        "detections": detections,
        "image": image_path.name,
        "image_url": image_url,
        "metrics": {
            "image_bytes": img_bytes_len,
            "image_kb": round(img_bytes_len / 1024, 1),
            "infer_ms": infer_ms,
            "total_edge_ms": total_edge_ms,
            "est_transfer_kbps": est_kbps,
        },
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }

    try:
        info = mqtt_client.publish(TOPIC_RESULT, json.dumps(payload), qos=1, retain=False)
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            app.logger.warning("MQTT publish returned rc=%s", info.rc)
    except Exception:
        app.logger.exception("Failed publishing inference result to MQTT")

    try:
        cam_status = {
            "status": "uploaded",
            "capture_id": capture_id,
            "img_url": image_url,
            "decision": decision,
            "confidence": confidence,
        }
        mqtt_client.publish(TOPIC_CAMERA_STATUS, json.dumps(cam_status), qos=1)
    except Exception:
        app.logger.exception("Failed publishing camera status to MQTT")

    try:
        edge_metrics = {
            "capture_id": capture_id,
            "image_bytes": img_bytes_len,
            "image_kb": round(img_bytes_len / 1024, 1),
            "infer_ms": infer_ms,
            "total_edge_ms": total_edge_ms,
            "est_transfer_kbps": est_kbps,
            "system": get_system_snapshot(),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        mqtt_client.publish(TOPIC_EDGE_METRICS, json.dumps(edge_metrics), qos=0)
    except Exception:
        app.logger.exception("Failed publishing edge metrics to MQTT")

    return jsonify(payload), 200


@app.route("/images/<filename>")
def serve_image(filename):
    return send_from_directory(IMAGE_DIR, filename)


@app.route("/")
def serve_dashboard():
    return send_from_directory(WEB_DIR, "index.html")


@app.route("/<path:filename>")
def serve_static(filename):
    if filename.startswith(("images/", "models/", "certs/")):
        return jsonify({"error": "not found"}), 404
    return send_from_directory(WEB_DIR, filename)


if __name__ == "__main__":
    print(f"[EDGE] HTTP 0.0.0.0:5000; broker={BROKER_HOST}:{BROKER_PORT}")
    app.run(host="0.0.0.0", port=5000)
