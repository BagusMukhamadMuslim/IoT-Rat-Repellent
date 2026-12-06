import os

# Configure CPU thread pools before importing PyTorch/Ultralytics.
os.environ.setdefault("OMP_NUM_THREADS", os.getenv("TORCH_NUM_THREADS", "2"))
os.environ.setdefault("MKL_NUM_THREADS", os.getenv("TORCH_NUM_THREADS", "2"))
os.environ.setdefault("OPENBLAS_NUM_THREADS", os.getenv("TORCH_NUM_THREADS", "2"))

import gzip
import io
import json
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import paho.mqtt.client as mqtt
from flask import Flask, Response, jsonify, request, send_from_directory
from PIL import Image, UnidentifiedImageError
from ultralytics import YOLO

try:
    import psutil
except ImportError:
    psutil = None

try:
    import torch
except ImportError:
    torch = None

BASE_DIR = Path(__file__).resolve().parent
IMAGE_DIR = BASE_DIR / "images"
WEB_DIR = BASE_DIR / "web"
IMAGE_DIR.mkdir(parents=True, exist_ok=True)

BROKER_HOST = os.getenv("MQTT_HOST", "127.0.0.1")
BROKER_PORT = int(os.getenv("MQTT_PORT", "1883"))
MQTT_USER = os.getenv("MQTT_USER", "iotuser")
MQTT_PASSWORD = os.getenv("MQTT_PASSWORD", "")
MODEL_PATH = os.getenv("YOLO_MODEL", str(BASE_DIR / "models" / "best.pt"))
CONFIDENCE = float(os.getenv("YOLO_CONF", "0.45"))
# Keep 640 as the accuracy-preserving baseline. Benchmark 512 separately.
IMG_SIZE = int(os.getenv("YOLO_IMGSZ", "640"))
MAX_DET = int(os.getenv("YOLO_MAX_DET", "100"))
TORCH_NUM_THREADS = max(1, int(os.getenv("TORCH_NUM_THREADS", "2")))
MAX_STORED_IMAGES = int(os.getenv("MAX_STORED_IMAGES", "200"))
MAX_UPLOAD_BYTES = 6 *  1024 * 1024

TARGET_LABELS = {
    x.strip().lower()
    for x in os.getenv("TARGET_CLASSES", "rat,tikus,mouse").split(",")
    if x.strip()
}
OTHER_LIVING_LABELS = {"other_living", "human", "person", "cat", "dog", "bird"}
NON_LIVING_LABELS = {"non_living", "object", "inanimate"}

TOPIC_RESULT = "iot/tikus/inference/result"
TOPIC_CAMERA_STATUS = "iot/tikus/camera/status"
TOPIC_EDGE_METRICS = "iot/tikus/metrics/edge"

COMPRESSIBLE = {
    "text/html", "text/css", "text/plain", "text/javascript",
    "application/javascript", "application/json", "image/svg+xml",
}

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES

if torch is not None:
    try:
        torch.set_num_threads(TORCH_NUM_THREADS)
        torch.set_num_interop_threads(1)
    except RuntimeError:
        app.logger.warning("PyTorch thread pool sudah terinisialisasi.")

print(f"[EDGE] Loading YOLO model: {MODEL_PATH}")
model = YOLO(MODEL_PATH)
print("[EDGE] YOLO model loaded")

# One model instance is used serially. Queue wait is measured separately.
infer_lock = threading.Lock()

# Warm-up shifts one-time model initialization cost to server startup.
try:
    dummy = np.zeros((IMG_SIZE, IMG_SIZE, 3), dtype=np.uint8)
    with infer_lock:
        model.predict(dummy, imgsz=IMG_SIZE, conf=CONFIDENCE,
                      max_det=MAX_DET, verbose=False)
    print(f"[EDGE] Warm-up complete: imgsz={IMG_SIZE}")
except Exception:
    app.logger.exception("YOLO warm-up failed; continuing startup.")

_sys_lock = threading.Lock()
_sys_cache = {"at": 0.0, "data": None}
if psutil is not None:
    psutil.cpu_percent(interval=None)

mqtt_client = mqtt.Client(
    callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
    client_id="edge-yolo-server",
)
mqtt_client.username_pw_set(MQTT_USER, MQTT_PASSWORD)
mqtt_client.reconnect_delay_set(min_delay=1, max_delay=30)
mqtt_client.connect(BROKER_HOST, BROKER_PORT, keepalive=60)
mqtt_client.loop_start()


def system_snapshot(ttl=2.0):
    if psutil is None:
        return {"cpu_pct": None, "ram_pct": None,
                "ram_used_mb": None, "ram_total_mb": None}
    now = time.monotonic()
    with _sys_lock:
        if _sys_cache["data"] is not None and now - _sys_cache["at"] < ttl:
            return _sys_cache["data"]
        vm = psutil.virtual_memory()
        data = {
            "cpu_pct": round(psutil.cpu_percent(interval=None), 1),
            "ram_pct": round(vm.percent, 1),
            "ram_used_mb": round(vm.used / 1048576, 0),
            "ram_total_mb": round(vm.total / 1048576, 0),
        }
        _sys_cache.update(at=now, data=data)
        return data


def public_base_url():
    proto = request.headers.get("X-Forwarded-Proto", "").split(",")[0].strip()
    host = request.headers.get("X-Forwarded-Host", "").split(",")[0].strip()
    return f"{proto}://{host}" if proto and host else request.host_url.rstrip("/")


def save_image_atomic(path: Path, data: bytes):
    # Ensure a published image URL never points to a file still being written.
    tmp = path.with_suffix(".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)
    if MAX_STORED_IMAGES > 0:
        old = sorted(IMAGE_DIR.glob("*.jpg"),
                     key=lambda p: p.stat().st_mtime, reverse=True)
        for item in old[MAX_STORED_IMAGES:]:
            try:
                item.unlink(missing_ok=True)
            except OSError:
                app.logger.warning("Could not remove old image %s", item)


def classify_result(result):
    detections = []
    if result.boxes is not None:
        for box in result.boxes:
            cid = int(box.cls[0].item())
            conf = float(box.conf[0].item())
            detections.append({
                "class": str(result.names[cid]).strip(),
                "confidence": round(conf, 4),
            })

    targets = [d for d in detections
               if d["class"].lower() in TARGET_LABELS
               and d["confidence"] >= CONFIDENCE]
    if targets:
        decision = "RAT"
        confidence = max(d["confidence"] for d in targets)
    elif any(d["class"].lower() in OTHER_LIVING_LABELS for d in detections):
        decision = "OTHER_LIVING"
        confidence = max(d["confidence"] for d in detections)
    elif any(d["class"].lower() in NON_LIVING_LABELS for d in detections):
        decision = "NON_LIVING"
        confidence = max(d["confidence"] for d in detections)
    else:
        decision = "UNKNOWN"
        confidence = max((d["confidence"] for d in detections), default=0.0)
    return decision, confidence, detections


def publish(topic, payload, qos=0):
    try:
        info = mqtt_client.publish(
            topic, json.dumps(payload, separators=(",", ":")),
            qos=qos, retain=False
        )
        if info.rc != mqtt.MQTT_ERR_SUCCESS:
            app.logger.warning("MQTT publish rc=%s topic=%s", info.rc, topic)
    except Exception:
        app.logger.exception("MQTT publish exception: %s", topic)


@app.after_request
def response_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")

    if (
        "gzip" in request.headers.get("Accept-Encoding", "").lower()
        and 200 <= response.status_code < 300
        and not response.direct_passthrough
        and "Content-Encoding" not in response.headers
        and response.mimetype in COMPRESSIBLE
    ):
        body = response.get_data()
        if len(body) > 500:
            compressed = gzip.compress(body, compresslevel=5)
            response.set_data(compressed)
            response.headers["Content-Encoding"] = "gzip"
            response.headers["Content-Length"] = str(len(compressed))
            response.vary.add("Accept-Encoding")
    return response


@app.get("/health")
def health():
    response = jsonify({
        "status": "ok",
        "model": str(MODEL_PATH),
        "mqtt": mqtt_client.is_connected(),
        "imgsz": IMG_SIZE,
        "system": system_snapshot(),
    })
    response.headers["Cache-Control"] = "no-store"
    return response


@app.errorhandler(413)
def too_large(_error):
    return jsonify({"error": "gambar melebihi batas ukuran",
                    "max_bytes": MAX_UPLOAD_BYTES}), 413


@app.post("/upload")
def upload_image():
    started = time.perf_counter()
    raw = request.get_data(cache=False)
    received = time.perf_counter()

    if not raw:
        return jsonify({"error": "request body kosong"}), 400
    if len(raw) > MAX_UPLOAD_BYTES:
        return jsonify({"error": "gambar melebihi batas ukuran"}), 413

    raw_id = (request.args.get("capture_id")
              or request.headers.get("X-Capture-ID")
              or str(int(time.time() * 1000)))
    capture_id = re.sub(r"[^A-Za-z0-9_-]", "_", raw_id)[:64]
    image_path = IMAGE_DIR / f"{capture_id}.jpg"

    decode_started = time.perf_counter()
    try:
        with Image.open(io.BytesIO(raw)) as im:
            source = im.convert("RGB")
            width, height = source.size
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        return jsonify({"error": "gambar tidak valid", "detail": str(exc)}), 400
    decode_done = time.perf_counter()

    wait_started = time.perf_counter()
    try:
        with infer_lock:
            lock_acquired = time.perf_counter()
            infer_started = lock_acquired
            if torch is not None:
                with torch.inference_mode():
                    result = model.predict(
                        source=source, imgsz=IMG_SIZE, conf=CONFIDENCE,
                        max_det=MAX_DET, verbose=False
                    )[0]
            else:
                result = model.predict(
                    source=source, imgsz=IMG_SIZE, conf=CONFIDENCE,
                    max_det=MAX_DET, verbose=False
                )[0]
            decision, confidence, detections = classify_result(result)
            infer_done = time.perf_counter()
    except Exception as exc:
        app.logger.exception("YOLO inference failed")
        return jsonify({"error": "inferensi gagal", "detail": str(exc),
                        "capture_id": capture_id}), 500

    save_started = time.perf_counter()
    try:
        save_image_atomic(image_path, raw)
    except OSError as exc:
        app.logger.exception("Image save failed")
        return jsonify({"error": "gagal menyimpan gambar",
                        "detail": str(exc), "capture_id": capture_id}), 500
    save_done = time.perf_counter()
    done = time.perf_counter()

    metrics = {
        "image_bytes": len(raw),
        "image_kb": round(len(raw) / 1024, 1),
        "image_width": width,
        "image_height": height,
        "receive_ms": round((received - started) * 1000, 1),
        "decode_ms": round((decode_done - decode_started) * 1000, 1),
        "queue_wait_ms": round((lock_acquired - wait_started) * 1000, 1),
        "infer_ms": round((infer_done - infer_started) * 1000, 1),
        "save_ms": round((save_done - save_started) * 1000, 1),
        "total_edge_ms": round((done - received) * 1000, 1),
        "total_request_ms": round((done - started) * 1000, 1),
    }
    metrics["est_transfer_kbps"] = round(
        (len(raw) / 1024) / max((done - started), 1e-3), 1
    )

    base = public_base_url()
    image_url = f"{base}/images/{image_path.name}"
    timestamp = datetime.now(timezone.utc).isoformat()
    payload = {
        "capture_id": capture_id,
        "decision": decision,
        "confidence": confidence,
        "detections": detections,
        "image": image_path.name,
        "image_url": image_url,
        "metrics": metrics,
        "timestamp": timestamp,
    }

    # The image is fully written before publishing its URL.
    publish(TOPIC_RESULT, payload, qos=1)
    publish(TOPIC_CAMERA_STATUS, {
        "status": "uploaded", "capture_id": capture_id,
        "img_url": image_url, "decision": decision,
        "confidence": confidence,
    }, qos=1)
    publish(TOPIC_EDGE_METRICS, {
        "capture_id": capture_id, **metrics,
        "system": system_snapshot(), "timestamp": timestamp,
    }, qos=0)

    return jsonify(payload), 200


@app.route("/images/<filename>")
def serve_image(filename):
    response = send_from_directory(IMAGE_DIR, filename)
    response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    return response


@app.route("/favicon.ico")
def favicon():
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
           '<rect width="64" height="64" rx="14" fill="#020617"/>'
           '<text x="50%" y="54%" dominant-baseline="middle" '
           'text-anchor="middle" font-size="36">🐀</text></svg>')
    response = Response(svg, mimetype="image/svg+xml")
    response.headers["Cache-Control"] = "public, max-age=604800"
    return response


@app.route("/robots.txt")
def robots():
    response = Response("User-agent: *\nAllow: /\n", mimetype="text/plain")
    response.headers["Cache-Control"] = "public, max-age=86400"
    return response


@app.route("/")
def dashboard():
    response = send_from_directory(WEB_DIR, "index.html")
    response.headers["Cache-Control"] = "no-cache"
    return response


@app.route("/<path:filename>")
def static_file(filename):
    if filename.startswith(("images/", "models/", "certs/")):
        return jsonify({"error": "not found"}), 404
    response = send_from_directory(WEB_DIR, filename)
    response.headers["Cache-Control"] = "public, max-age=86400"
    return response


if __name__ == "__main__":
    print(f"[EDGE] HTTP 0.0.0.0:5000; MQTT={BROKER_HOST}:{BROKER_PORT}")
    print(f"[EDGE] imgsz={IMG_SIZE}, conf={CONFIDENCE}, torch_threads={TORCH_NUM_THREADS}")
    try:
        from waitress import serve
        print("[EDGE] Waitress production server (threads=8)")
        serve(app, host="0.0.0.0", port=5000, threads=8)
    except ImportError:
        print("[EDGE] Waitress unavailable; Flask threaded fallback")
        app.run(host="0.0.0.0", port=5000, threaded=True)
