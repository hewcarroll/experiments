#!/bin/bash
# case fans and CPU temperature every 2 s, appended to fans-session.csv (split out of run_all.sh, whose bare wait hung on it)
H=$(dirname "$(grep -l nct6798 /sys/class/hwmon/hwmon*/name)")
while true; do
  echo "$(date +%T),$(date +%s),$(cat $H/temp9_input),$(cat $H/pwm1),$(cat $H/pwm2),$(cat $H/pwm4),$(cat $H/fan1_input),$(cat $H/fan2_input),$(cat $H/fan3_input),$(cat $H/fan4_input)"
  sleep 2
done >> "$HOME/scratch-p100-2026-11-04/fans-session.csv"
