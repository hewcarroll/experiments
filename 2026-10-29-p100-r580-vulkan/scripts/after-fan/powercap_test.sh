#!/bin/bash
# Run as root on kala: sudo bash ~/scratch-p100-2026-11-04/powercap_test.sh
# The root test the 10-29 write-up left open, now that the card no longer throttles: the same 10-request sustained run
# at power limits 250 (default), 200, 175, 150 and 125 W, each started from idle. Logs as hew; on any exit the limit
# goes back to 250 W and persistence mode back off. Takes about 45 minutes.
set -u
D=/home/hew/scratch-p100-2026-11-04
restore() {
  nvidia-smi -i 0 -pl 250 >/dev/null; nvidia-smi -i 0 -pm 0 >/dev/null
  echo "restored: power limit $(nvidia-smi --query-gpu=power.limit --format=csv,noheader), persistence $(nvidia-smi --query-gpu=persistence_mode --format=csv,noheader)"
}
trap restore EXIT
trap "exit 1" HUP INT TERM
nvidia-smi -i 0 -pm 1 >/dev/null
for pl in 250 200 175 150 125; do
  nvidia-smi -i 0 -pl "$pl" >/dev/null
  for _ in $(seq 1 180); do
    t=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits); [ "$t" -le 40 ] && break; sleep 5
  done
  echo "pl $pl W: limit now $(nvidia-smi --query-gpu=power.limit --format=csv,noheader), start at ${t} C $(date +%T)"
  sudo -H -u hew bash "$D/run_live14b.sh" "pl$pl" 10 512
done
