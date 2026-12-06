#!/bin/sh
# Install gpu-fan on kala. Run from this folder: sudo sh install.sh
# Undo: sudo systemctl disable --now gpu-fan && sudo /usr/local/sbin/gpu-fan restore-bios
set -eu
cd "$(dirname "$0")"
install -m 0755 gpu_fan.py /usr/local/sbin/gpu-fan
install -m 0644 gpu-fan.service /etc/systemd/system/gpu-fan.service
echo nct6775 > /etc/modules-load.d/nct6775.conf
modprobe nct6775
systemctl daemon-reload
systemctl enable gpu-fan
systemctl restart gpu-fan
sleep 6
systemctl --no-pager --lines=8 status gpu-fan
