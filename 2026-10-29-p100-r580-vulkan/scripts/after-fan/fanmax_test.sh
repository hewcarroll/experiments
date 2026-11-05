#!/bin/bash
# Run as root: sudo bash fanmax_test.sh
# 1) Map headers: each controlled header (pwm1/2/4) at 100% alone for 12 s, record every fan's RPM.
# 2) All three at 100%, rerun the 10-request sustained-load test as hew, logging fans every 2 s.
# 3) On any exit, hand the headers back to the BIOS curve (pwm_enable=5, SmartFan IV).
set -u
H=$(dirname "$(grep -l nct6798 /sys/class/hwmon/hwmon*/name)")
D=/home/hew/scratch-p100-2026-10-29
PWMS="1 2 4"
FL=""
rpms() { echo "$(cat $H/fan1_input)/$(cat $H/fan2_input)/$(cat $H/fan3_input)/$(cat $H/fan4_input)"; }
restore() {
  [ -n "$FL" ] && kill "$FL" 2>/dev/null
  for n in $PWMS; do echo 5 > "$H/pwm${n}_enable"; done
  chown hew:hew "$D"/fans-fullspeed-2026-11-04.csv 2>/dev/null
  echo "restored automatic fan control: pwm1/2/4 enable = $(cat $H/pwm1_enable)/$(cat $H/pwm2_enable)/$(cat $H/pwm4_enable)"
}
trap restore EXIT
trap "exit 1" HUP INT TERM
echo "baseline        rpm1/2/3/4 = $(rpms)"
for n in $PWMS; do
  echo 1 > "$H/pwm${n}_enable"; echo 255 > "$H/pwm$n"; sleep 12
  echo "pwm$n alone 100% rpm1/2/3/4 = $(rpms)"
  echo 5 > "$H/pwm${n}_enable"; sleep 8
done
for n in $PWMS; do echo 1 > "$H/pwm${n}_enable"; echo 255 > "$H/pwm$n"; done
sleep 10
echo "all at 100%     rpm1/2/3/4 = $(rpms)"
( while true; do echo "$(date +%T),$(cat $H/temp9_input),$(cat $H/pwm1),$(cat $H/pwm2),$(cat $H/pwm4),$(rpms | tr / ,)"; sleep 2; done ) \
  > "$D/fans-fullspeed-2026-11-04.csv" &
FL=$!
sudo -H -u hew bash "$D/run_live14b.sh" fullspeed-2026-11-04 10 512
