import csv
import json
import math
import os
import time
from collections import defaultdict, deque
from datetime import datetime
from pathlib import Path
from threading import Lock

import paho.mqtt.client as mqtt
from rich import box
from rich.console import Console, Group
from rich.live import Live
from rich.panel import Panel
from rich.table import Table

try:
    import psutil
except ImportError:
    psutil = None

BROKER_HOST = os.getenv("MQTT_HOST", "127.0.0.1")
BROKER_PORT = int(os.getenv("MQTT_PORT", "1883"))
MQTT_USER = os.getenv("MQTT_USER", "iotuser")
MQTT_PASSWORD = os.getenv("MQTT_PASSWORD", "")
MQTT_TOPIC_FILTER = os.getenv("MQTT_TOPIC", "iot/tikus/#")

TOPIC_EDGE_METRICS = "iot/tikus/metrics/edge"
TOPIC_BROWSER_METRICS = "iot/tikus/metrics/browser"
BROWSER_TIMEOUT_SEC = float(os.getenv("BROWSER_TIMEOUT_SEC", "15"))
TELEMETRY_TIMEOUT_SEC = float(os.getenv("TELEMETRY_TIMEOUT_SEC", "15"))
LOG_FILE = os.getenv("MONITOR_LOG_FILE", "").strip()

lock = Lock()
latest = {
    "sensor": {},
    "camera": {},
    "inference": {},
    "actuator": {},
    "edge_img": {},
    "browser": {},
}
stats = {
    "upload_count": 0,
    "total_image_bytes": 0,
    "msg_total": 0,
    "msg_by_category": defaultdict(int),
    "reconnect_count": 0,
    "has_connected_once": False,
    "infer_history_ms": deque(maxlen=100),
    "edge_total_history_ms": deque(maxlen=100),
    "transfer_kbps_history": deque(maxlen=100),
    "capture_intervals_ms": deque(maxlen=100),
    "last_capture_mono": None,
    "last_telemetry_mono": None,
    "telemetry_intervals_ms": deque(maxlen=100),
    "last_browser_mono": None,
}
net_tracker = {
    "last_mono": None,
    "last_sent": None,
    "last_recv": None,
    "tx_kbps": None,
    "rx_kbps": None,
}
events = deque(maxlen=25)
connected = False
console = Console()
csv_writer = None
csv_file_handle = None


def init_optional_logger():
    global csv_file_handle, csv_writer
    if not LOG_FILE:
        return
    log_path = Path(LOG_FILE)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    file_exists = log_path.exists() and log_path.stat().st_size > 0
    csv_file_handle = open(log_path, mode="a", newline="", encoding="utf-8")
    csv_writer = csv.writer(csv_file_handle)
    if not file_exists:
        csv_writer.writerow(["timestamp", "kind", "message"])


def close_optional_logger():
    global csv_file_handle, csv_writer
    if csv_file_handle is not None:
        csv_file_handle.flush()
        csv_file_handle.close()
        csv_file_handle = None
        csv_writer = None


def log_event(kind: str, msg: str):
    now_dt = datetime.now()
    now_str = now_dt.strftime("%H:%M:%S")
    events.appendleft((now_str, kind, msg))
    if csv_writer is not None:
        try:
            csv_writer.writerow([now_dt.isoformat(timespec="seconds"), kind, msg])
            if csv_file_handle is not None:
                csv_file_handle.flush()
        except OSError:
            pass


def percentile(values, p: float):
    if not values:
        return None
    s = sorted(values)
    idx = (len(s) - 1) * p
    lo = math.floor(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return s[lo]
    return s[lo] + (s[hi] - s[lo]) * (idx - lo)


def summarize_ms(values):
    if not values:
        return "—"
    avg_v = sum(values) / len(values)
    p95_v = percentile(values, 0.95)
    max_v = max(values)
    return f"{avg_v:.1f}ms (p95 {p95_v:.1f} / max {max_v:.1f})"


def compute_jitter_ms(intervals):
    if len(intervals) < 2:
        return None
    diffs = [abs(intervals[i] - intervals[i - 1]) for i in range(1, len(intervals))]
    return sum(diffs) / len(diffs)


def update_network_rates(now_mono: float):
    if psutil is None:
        return "N/A", "N/A"
    try:
        io = psutil.net_io_counters()
    except Exception:
        return "N/A", "N/A"

    sent = float(io.bytes_sent)
    recv = float(io.bytes_recv)
    prev_mono = net_tracker["last_mono"]
    prev_sent = net_tracker["last_sent"]
    prev_recv = net_tracker["last_recv"]

    if prev_mono is not None and prev_sent is not None and prev_recv is not None:
        dt = now_mono - prev_mono
        if dt > 0.05:
            net_tracker["tx_kbps"] = max(0.0, (sent - prev_sent) / 1024.0 / dt)
            net_tracker["rx_kbps"] = max(0.0, (recv - prev_recv) / 1024.0 / dt)

    net_tracker["last_mono"] = now_mono
    net_tracker["last_sent"] = sent
    net_tracker["last_recv"] = recv

    tx_str = f"{net_tracker['tx_kbps']:.1f} KB/s" if net_tracker["tx_kbps"] is not None else "mengukur..."
    rx_str = f"{net_tracker['rx_kbps']:.1f} KB/s" if net_tracker["rx_kbps"] is not None else "mengukur..."
    return tx_str, rx_str


def on_connect(client, userdata, flags, reason_code, properties):
    global connected
    is_ok = getattr(reason_code, "value", reason_code) == 0
    with lock:
        connected = is_ok
        if is_ok:
            if stats["has_connected_once"]:
                stats["reconnect_count"] += 1
            stats["has_connected_once"] = True
    if is_ok:
        client.subscribe(MQTT_TOPIC_FILTER, qos=0)
        log_event("MQTT", f"Terhubung ke {BROKER_HOST}:{BROKER_PORT} ({MQTT_TOPIC_FILTER})")
    else:
        log_event("ERROR", f"Connect gagal: {reason_code}")


def on_disconnect(client, userdata, disconnect_flags, reason_code, properties):
    global connected
    with lock:
        connected = False
    log_event("WARN", f"Terputus dari broker ({reason_code})")


def on_message(client, userdata, message):
    text = message.payload.decode("utf-8", errors="replace")
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        data = {"raw": text}

    topic = message.topic
    now_mono = time.monotonic()

    with lock:
        stats["msg_total"] += 1

        if topic.endswith("/sensor/telemetry"):
            stats["msg_by_category"]["telemetry"] += 1
            if stats["last_telemetry_mono"] is not None:
                dt_ms = (now_mono - stats["last_telemetry_mono"]) * 1000.0
                if 0 < dt_ms < 60000.0:
                    stats["telemetry_intervals_ms"].append(dt_ms)
            stats["last_telemetry_mono"] = now_mono
            latest["sensor"] = data

        elif topic == TOPIC_EDGE_METRICS:
            stats["msg_by_category"]["edge_metrics"] += 1
            latest["edge_img"] = data
            stats["upload_count"] += 1
            img_b = int(data.get("image_bytes", 0) or 0)
            stats["total_image_bytes"] += max(0, img_b)

            infer_ms = data.get("infer_ms")
            if isinstance(infer_ms, (int, float)) and infer_ms >= 0:
                stats["infer_history_ms"].append(float(infer_ms))

            total_edge_ms = data.get("total_edge_ms")
            if isinstance(total_edge_ms, (int, float)) and total_edge_ms >= 0:
                stats["edge_total_history_ms"].append(float(total_edge_ms))

            est_kbps = data.get("est_transfer_kbps")
            if isinstance(est_kbps, (int, float)) and est_kbps >= 0:
                stats["transfer_kbps_history"].append(float(est_kbps))

            if stats["last_capture_mono"] is not None:
                gap_ms = (now_mono - stats["last_capture_mono"]) * 1000.0
                if 0 < gap_ms < 300000.0:
                    stats["capture_intervals_ms"].append(gap_ms)
            stats["last_capture_mono"] = now_mono

        elif topic == TOPIC_BROWSER_METRICS:
            stats["msg_by_category"]["browser"] += 1
            latest["browser"] = data
            stats["last_browser_mono"] = now_mono

        elif topic.endswith("/camera/status"):
            stats["msg_by_category"]["camera"] += 1
            latest["camera"] = data
            st = data.get("status", "?")
            if st in ("capturing", "uploaded", "upload_error"):
                log_event("CAMERA", f"{st} — {data.get('capture_id', '')}")

        elif topic.endswith("/inference/result"):
            stats["msg_by_category"]["inference"] += 1
            latest["inference"] = data
            dec = data.get("decision", "UNKNOWN")
            conf = data.get("confidence", 0)
            conf_pct = f"{conf * 100:.0f}%" if isinstance(conf, (int, float)) else "—"
            log_event("YOLO", f"{dec} ({conf_pct})")

        elif topic.endswith("/actuator/status"):
            stats["msg_by_category"]["actuator"] += 1
            latest["actuator"] = data

        elif topic.endswith("/event"):
            stats["msg_by_category"]["event"] += 1
            evt = data.get("event", "?")
            detail = data.get("detail", "")
            log_event("EVENT", f"{evt}: {detail}")

        else:
            stats["msg_by_category"]["other"] += 1
            log_event(topic.split("/")[-1][:10], text[:80])


def get_edge_system_metrics(edge_snap: dict):
    if psutil is not None:
        cpu = psutil.cpu_percent(interval=None)
        vm = psutil.virtual_memory()
        return (
            f"{cpu:.1f}%",
            f"{vm.percent:.1f}% ({vm.used / (1024 * 1024):.0f}/{vm.total / (1024 * 1024):.0f} MB)",
        )
    sys_info = edge_snap.get("system") or {}
    if sys_info.get("cpu_pct") is not None:
        return (
            f"{sys_info['cpu_pct']}%",
            f"{sys_info['ram_pct']}% ({sys_info['ram_used_mb']:.0f}/{sys_info['ram_total_mb']:.0f} MB)",
        )
    try:
        load1, _, _ = os.getloadavg()
        return f"Load1: {load1:.2f}", "install psutil utk detail RAM"
    except OSError:
        return "N/A", "N/A"


def build_view():
    now_mono = time.monotonic()
    tx_str, rx_str = update_network_rates(now_mono)

    with lock:
        is_conn = connected
        sensor = dict(latest["sensor"])
        camera = dict(latest["camera"])
        inference = dict(latest["inference"])
        actuator = dict(latest["actuator"])
        edge_img = dict(latest["edge_img"])
        browser = dict(latest["browser"])
        recent_events = list(events)

        msg_total = stats["msg_total"]
        reconnect_cnt = stats["reconnect_count"]
        upload_count = stats["upload_count"]
        total_mb = stats["total_image_bytes"] / (1024 * 1024)
        infer_list = list(stats["infer_history_ms"])
        edge_total_list = list(stats["edge_total_history_ms"])
        kbps_list = list(stats["transfer_kbps_history"])
        cap_gap_list = list(stats["capture_intervals_ms"])
        telem_gap_list = list(stats["telemetry_intervals_ms"])
        last_telem = stats["last_telemetry_mono"]
        last_browser = stats["last_browser_mono"]

    cpu_str, ram_str = get_edge_system_metrics(edge_img)

    # ===== TOP STATUS BAR =====
    status = Table.grid(expand=True)
    status.add_column(ratio=1)
    status.add_column(ratio=1)
    status.add_column(ratio=1)
    status.add_row(
        f"[bold]Broker:[/bold] {'[green]● CONNECTED[/green]' if is_conn else '[red]● DISCONNECTED[/red]'} [dim](reconn: {reconnect_cnt})[/dim]",
        f"[bold]Waktu:[/bold] {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"[bold]MQTT Msg:[/bold] {msg_total} | [bold]Mode:[/bold] {actuator.get('mode', '—')}",
    )

    # ===== 1. EDGE SERVER, PENGIRIMAN GAMBAR, LATENCY & BANDWIDTH =====
    last_img_kb = f"{edge_img['image_kb']} KB" if "image_kb" in edge_img else "—"
    last_kbps = f"{edge_img['est_transfer_kbps']} KB/s" if "est_transfer_kbps" in edge_img else "—"
    avg_kbps = f"{sum(kbps_list) / len(kbps_list):.1f} KB/s" if kbps_list else "—"
    infer_summary = summarize_ms(infer_list)
    edge_total_summary = summarize_ms(edge_total_list)
    avg_cap_gap = f"{sum(cap_gap_list) / len(cap_gap_list) / 1000.0:.2f} s" if cap_gap_list else "—"

    edge_table = Table(
        title="Edge Server, Pengiriman Gambar, Latency & Bandwidth",
        box=box.SIMPLE_HEAVY,
        expand=True,
    )
    edge_table.add_column("Metrik", style="cyan")
    edge_table.add_column("Nilai", justify="right")
    edge_table.add_row("CPU / RAM Edge", f"{cpu_str} | {ram_str}")
    edge_table.add_row("Jaringan OS (TX Up / RX Down)", f"{tx_str} / {rx_str}")
    edge_table.add_row("Ukuran Gambar Terakhir", last_img_kb)
    edge_table.add_row("Est. Transfer Gambar (Last / Avg)", f"{last_kbps} / {avg_kbps}")
    edge_table.add_row("YOLO Inferensi (Avg / P95 / Max)", infer_summary)
    edge_table.add_row("Total Proses Edge (Avg / P95 / Max)", edge_total_summary)
    edge_table.add_row("Interval Antar-Capture (Avg)", avg_cap_gap)
    edge_table.add_row("Total Gambar / Volume Data", f"{upload_count} img ({total_mb:.2f} MB)")

    # ===== 2. PERANGKAT IoT (ESP32, KAMERA, AKTUATOR) =====
    telem_age = f"{now_mono - last_telem:.1f}s lalu" if last_telem is not None else "belum ada"
    telem_alive = last_telem is not None and (now_mono - last_telem) <= TELEMETRY_TIMEOUT_SEC
    avg_telem_gap = f"{sum(telem_gap_list) / len(telem_gap_list):.0f} ms" if telem_gap_list else "—"
    jitter_val = compute_jitter_ms(telem_gap_list)
    jitter_str = f"{jitter_val:.0f} ms" if jitter_val is not None else "—"

    pir = sensor.get("pir", False)
    distance = sensor.get("distance", None)
    lux = sensor.get("lux", None)
    ldr_raw = sensor.get("ldr_raw", None)
    rssi = sensor.get("rssi", None)

    pir_str = "[red bold]MOTION[/red bold]" if pir else "[dim]STANDBY[/dim]"
    dist_str = (
        f"{distance:.1f} cm"
        if isinstance(distance, (int, float)) and distance >= 0
        else "[dim]NO ECHO[/dim]"
    )
    lux_str = (
        f"{lux:.0f} lux"
        if isinstance(lux, (int, float))
        else (f"raw {ldr_raw}" if ldr_raw is not None else "—")
    )
    rssi_str = f"{rssi} dBm" if rssi is not None else "—"
    cam_status = camera.get("status", "belum ada data")
    buzzer = actuator.get("buzzer", "—")
    ir_led = actuator.get("ir_led", "—")
    inf_decision = inference.get("decision", "—")
    inf_conf = inference.get("confidence", None)
    conf_str = f"{inf_conf:.0%}" if isinstance(inf_conf, (int, float)) else "—"

    iot_table = Table(
        title="Perangkat IoT (ESP32, Kamera, Aktuator)",
        box=box.SIMPLE_HEAVY,
        expand=True,
    )
    iot_table.add_column("Parameter", style="cyan")
    iot_table.add_column("Status / Nilai", justify="right")
    iot_table.add_row(
        "Status Telemetri",
        f"{'[green]ONLINE[/green]' if telem_alive else '[red]OFFLINE/STALE[/red]'} ({telem_age})",
    )
    iot_table.add_row("Interval Telemetri / Jitter", f"{avg_telem_gap} / {jitter_str}")
    iot_table.add_row("PIR / Ultrasonik / Cahaya", f"{pir_str} | {dist_str} | {lux_str}")
    iot_table.add_row("Wi-Fi RSSI", rssi_str)
    iot_table.add_row("Kamera / Capture ID", f"{cam_status} ({camera.get('capture_id', '—')})")
    iot_table.add_row("Hasil YOLO Terakhir", f"{inf_decision} ({conf_str})")
    iot_table.add_row("Aktuator (Buzzer / IR LED)", f"{buzzer} / {ir_led}")

    # ===== 3. WEB BROWSER MONITOR =====
    browser_online = last_browser is not None and (now_mono - last_browser) <= BROWSER_TIMEOUT_SEC
    browser_age = f"{now_mono - last_browser:.1f}s lalu" if last_browser is not None else "belum ada heartbeat"
    rtt_ms = browser.get("rtt_ms")
    rtt_str = f"{rtt_ms} ms" if isinstance(rtt_ms, (int, float)) else "—"
    active_tab = browser.get("tab", "—")
    origin_host = browser.get("host", "—")
    proto_str = browser.get("protocol", "—")

    browser_table = Table(
        title="Web Browser Client",
        box=box.SIMPLE_HEAVY,
        expand=True,
    )
    browser_table.add_column("Parameter", style="cyan")
    browser_table.add_column("Nilai", justify="right")
    browser_table.add_row(
        "Status Klien",
        "[green]ACTIVE[/green]" if browser_online else "[yellow]IDLE / NO TELEMETRY[/yellow]",
    )
    browser_table.add_row("Heartbeat Terakhir", browser_age)
    browser_table.add_row("Browser RTT / Latency", rtt_str)
    browser_table.add_row("Protokol / Host", f"{proto_str} | {origin_host}")
    browser_table.add_row("Tab Aktif", active_tab)

    # ===== EVENT LOG =====
    event_table = Table(title="Event Terbaru", box=box.SIMPLE, expand=True)
    event_table.add_column("Waktu", width=10, style="dim")
    event_table.add_column("Jenis", width=10, style="bold")
    event_table.add_column("Pesan", overflow="fold")
    for row in recent_events[:10]:
        event_table.add_row(*map(str, row))
    if not recent_events:
        event_table.add_row("—", "—", "[dim]Belum ada event[/dim]")

    return Group(
        Panel(status, title="[bold]RatHush — Enhanced Performance Monitor[/bold]", border_style="cyan"),
        edge_table,
        iot_table,
        browser_table,
        event_table,
    )


def main():
    init_optional_logger()
    if psutil is not None:
        psutil.cpu_percent(interval=None)
        update_network_rates(time.monotonic())

    client = mqtt.Client(
        callback_api_version=mqtt.CallbackAPIVersion.VERSION2,
        client_id="rathush-cli-monitor",
    )
    client.username_pw_set(MQTT_USER, MQTT_PASSWORD)
    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message
    client.connect(BROKER_HOST, BROKER_PORT, keepalive=60)
    client.loop_start()

    console.print("[dim]Tekan Ctrl+C untuk berhenti[/dim]\n")
    try:
        with Live(build_view(), console=console, refresh_per_second=2, screen=True) as live:
            while True:
                live.update(build_view())
                time.sleep(0.5)
    except KeyboardInterrupt:
        console.print("\n[green]Monitor dihentikan.[/green]")
    finally:
        client.loop_stop()
        client.disconnect()
        close_optional_logger()


if __name__ == "__main__":
    main()
