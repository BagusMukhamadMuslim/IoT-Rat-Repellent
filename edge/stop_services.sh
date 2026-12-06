#!/bin/bash
echo "Stopping RatHush services..."
sudo systemctl stop mosquitto
sudo systemctl stop iot-ap-interface
sudo systemctl stop hostapd
sudo systemctl stop dnsmasq
sudo pkill -f "edge_server.py"
echo "Done."   
