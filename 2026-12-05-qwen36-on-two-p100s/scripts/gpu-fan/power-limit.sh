#!/bin/sh
# Cap kala's GPU power (watts) now and at every gpu-fan start. Run as root: sudo sh power-limit.sh 150 | off
# The 11-04 sweep (10 answers each): 150 W = -15 % energy, +5 % time (25.6 vs 27.0 tok/s); 125 W = -24 %, +14 %.
set -eu
D=/etc/systemd/system/gpu-fan.service.d
case "${1:-}" in
    off)
        rm -f /etc/systemd/system/gpu-fan.service.d/power-limit.conf
        systemctl daemon-reload
        nvidia-smi -pl 250
        ;;
    [0-9]*)
        W=$1
        if ! [ "$W" -ge 125 ] 2>/dev/null || ! [ "$W" -le 250 ]; then echo "125-250 W only" >&2; exit 2; fi
        mkdir -p "$D"
        printf '[Service]\nExecStartPre=-/usr/bin/nvidia-smi -pl %s\n' "$W" > "$D/power-limit.conf"
        systemctl daemon-reload
        nvidia-smi -pl "$W"
        ;;
    *)
        echo "usage: sudo sh power-limit.sh WATTS|off" >&2
        exit 2
        ;;
esac
nvidia-smi --query-gpu=index,power.limit --format=csv,noheader
