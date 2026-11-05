#!/bin/bash
# Run as root on kala: sudo bash ~/scratch-p100-2026-11-04/powercap_test.sh
# The root test the 10-29 write-up left open, now that the card no longer throttles: the same 10-request sustained run
# at power limits 250 (default), 200, 175, 150 and 125 W, each started from idle. Logs as hew; on any exit the limit
# goes back to 250 W and persistence mode back off. Takes about 45 minutes.
set -u
D=/home/hew/scratch-p100-2026-11-04
H=$(dirname "$(grep -l nct6798 /sys/class/hwmon/hwmon*/name)")
FL=""
restore() {
  [ -n "$FL" ] && kill "$FL" 2>/dev/null
  nvidia-smi -i 0 -pl 250 >/dev/null; nvidia-smi -i 0 -pm 0 >/dev/null
  echo "restored: power limit $(nvidia-smi --query-gpu=power.limit --format=csv,noheader), persistence $(nvidia-smi --query-gpu=persistence_mode --format=csv,noheader)"
}
trap restore EXIT
trap "exit 1" HUP INT TERM
nvidia-smi -i 0 -pm 1 >/dev/null
# fans and CPU temperature every 2 s, same columns as fans-session.csv (gpu-fan keeps driving the fans throughout)
sudo -u hew bash -c "echo time,epoch,cpu_mC,pwm1,pwm2,pwm4,fan1,fan2,fan3,fan4 > $D/fans-powercap.csv
  while true; do echo \"\$(date +%T),\$(date +%s),\$(cat $H/temp9_input),\$(cat $H/pwm1),\$(cat $H/pwm2),\$(cat $H/pwm4),\$(cat $H/fan1_input),\$(cat $H/fan2_input),\$(cat $H/fan3_input),\$(cat $H/fan4_input)\"; sleep 2; done >> $D/fans-powercap.csv" &
FL=$!
for pl in 250 200 175 150 125; do
  nvidia-smi -i 0 -pl "$pl" >/dev/null
  for _ in $(seq 1 180); do
    t=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits); [ "$t" -le 40 ] && break; sleep 5
  done
  echo "pl $pl W: limit now $(nvidia-smi --query-gpu=power.limit --format=csv,noheader), start at ${t} C $(date +%T)"
  sudo -H -u hew bash "$D/run_live14b.sh" "pl$pl" 10 512
done
