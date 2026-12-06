#!/bin/bash

EDGE="$(cd "$(dirname "$0")" && pwd)"
PYTHON="$EDGE/.venv/bin/python"

echo "═══════════════════════════════════════════"
echo "  RatHush — Start All Services"
echo "  $(date '+%Y-%m-%d %H:%M:%S')"
echo "═══════════════════════════════════════════"

# 1. Wi-Fi Access Point
echo "[1/4] Starting Wi-Fi AP..."

sudo systemctl start iot-ap-interface 
sudo ip link set wlap0 up
sudo systemctl start dnsmasq hostapd 
ip addr show wlap0 | grep -q "inet 192.168.50" && echo "  → wlap0 UP (192.168.50.x)" || echo "  ⚠ wlap0 belum punya IP"

# 2. Mosquitto
echo "[2/4] Starting Mosquitto..."
sudo systemctl start mosquitto
sleep 1
sudo ss -tlnp | grep -q ':1883' && echo "  → MQTT :1883 OK" || echo "  ⚠ MQTT gagal"

# 3. Edge Server
echo "[3/4] Starting Edge Server..."
if sudo ss -tlnp | grep -q ':5000'; then
  echo "  → Edge :5000 sudah jalan"
elif [ ! -x "$PYTHON" ]; then
  echo "  ⚠ Virtual environment belum tersedia. Jalankan setup Python di README."
else
  nohup "$PYTHON" "$EDGE/edge_server.py" > "$EDGE/edge_server.log" 2>&1 &
  sleep 3
  sudo ss -tlnp | grep -q ':5000' && echo "  → Edge :5000 OK" || echo "  ⚠ Edge gagal (cek $EDGE/edge_server.log)"
fi

# 4. Health check
echo "[4/4] Health check..."
HEALTH=$(curl -s http://127.0.0.1:5000/health 2>/dev/null)
echo "  → $HEALTH"

echo "═══════════════════════════════════════════"
echo "  Dashboard: http://192.168.50.1:5000"
echo "═══════════════════════════════════════════"   
