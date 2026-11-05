#!/bin/bash
# Rerun the 2026-10-29 P100 battery after the cooling fix (Noctua 120 mm on the end duct, driven by gpu-fan).
# Same scripts, same flags, same model, new output folder; the 10-29 data in scratch-p100-2026-10-29 is untouched.
# Changes nothing on the system except the two 14B windows, which stop the production llama-server and always restart it.
set -u
D="$HOME/scratch-p100-2026-11-04"; OLD="$HOME/scratch-p100-2026-10-29"
LMS="$HOME/.lmstudio/extensions/backends/llama.cpp-linux-x86_64-vulkan-avx2-2.17.0"
UP="$OLD/b11988/llama-b11988"
mkdir -p "$D/probe" "$D/captures" "$D/runs"
export VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/nvidia_icd.json VK_DRIVER_FILES=/usr/share/vulkan/icd.d/nvidia_icd.json
H=$(dirname "$(grep -l nct6798 /sys/class/hwmon/hwmon*/name)")

# case fans and CPU temperature every 2 s for the whole session (join with the GPU telemetry by time)
( echo "time,epoch,cpu_mC,pwm1,pwm2,pwm4,fan1,fan2,fan3,fan4"
  while true; do
    echo "$(date +%T),$(date +%s),$(cat $H/temp9_input),$(cat $H/pwm1),$(cat $H/pwm2),$(cat $H/pwm4),$(cat $H/fan1_input),$(cat $H/fan2_input),$(cat $H/fan3_input),$(cat $H/fan4_input)"
    sleep 2
  done ) > "$D/fans-session.csv" &
FL=$!
trap 'kill $FL 2>/dev/null' EXIT

cap() {  # name, shell command shown and run
  local name="$1" cmd="$2"
  { echo "\$ $cmd"; bash -c "$cmd" 2>&1; } > "$D/captures/$name.txt"
  echo "# captured on $(hostname) $(date '+%Y-%m-%d %H:%M:%S %Z')" > "$D/captures/$name.when"
}
CSV_CMD="nvidia-smi --query-gpu=name,driver_version,temperature.gpu,clocks.sm,power.draw,clocks_event_reasons.active --format=csv"
Q_CMD="nvidia-smi -q -d PERFORMANCE | sed -n '/Performance State/,/Clocks Event Reasons Counters/p'"

echo "== probe $(date +%T)"
cap smi-idle "$CSV_CMD"
cap nvml-offsets "python3 -I $D/nvml_probe.py | grep -E 'VfOffset|ClockOffsets|PerformanceModes|TemperatureThreshold (SHUTDOWN|SLOWDOWN|GPU_MAX)'"
cap vulkaninfo-intdot "$OLD/vt/usr/bin/vulkaninfo 2>/dev/null | grep -E 'deviceName|driverInfo|shaderFloat16 |integerDotProduct4x8BitPacked|VK_KHR_cooperative_matrix'"
nvidia-smi -q > "$D/probe/nvidia-smi-q-idle.txt" 2>&1
python3 -I "$D/nvml_probe.py" > "$D/probe/nvml-probe.txt" 2>&1
{ echo "# same binaries as 10-29?"; sha256sum "$LMS/llama-server" "$LMS/libggml-vulkan.so" "$UP/llama-server" "$UP/libggml-vulkan.so";
  echo "# production unit"; systemctl --user show llama-server -p ExecStart --no-pager;
  echo "# fan service"; systemctl is-active gpu-fan; sha256sum "$HOME/gpu-fan/gpu_fan.py"; cat "$HOME/gpu-fan/gpu-fan.service";
  echo "# kernel / driver"; uname -r; nvidia-smi --query-gpu=driver_version,vbios_version,pcie.link.gen.current,pcie.link.width.current --format=csv; } \
  > "$D/probe/state.txt" 2>&1

echo "== wait for idle (<=40 C) $(date +%T)"
for _ in $(seq 1 180); do
  t=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader,nounits); [ "$t" -le 40 ] && break; sleep 5
done
echo "idle at ${t} C $(date +%T)"

echo "== sustained 30 x 512 on production $(date +%T)"
( for _ in $(seq 1 1200); do   # capture the -q PERFORMANCE pair once 25 answers are done (the hottest stretch)
    n=$(wc -l < "$D/load-sustained30.jsonl" 2>/dev/null || echo 0); [ "${n:-0}" -ge 25 ] && break; sleep 1
  done
  csv=$(bash -c "$CSV_CMD" 2>&1); q=$(bash -c "$Q_CMD" 2>&1); when=$(date '+%Y-%m-%d %H:%M:%S %Z')
  { echo "\$ $CSV_CMD"; echo "$csv"; } > "$D/captures/smi-load.txt"; echo "# captured on $(hostname) $when" > "$D/captures/smi-load.when"
  { echo "\$ $Q_CMD"; echo "$q"; } > "$D/captures/smi-load-q.txt"; echo "# captured on $(hostname) $when" > "$D/captures/smi-load-q.when"
) &
CAP=$!
bash "$D/run_live14b.sh" sustained30 30 512 > "$D/runs/sustained30-run.txt" 2>&1
wait "$CAP"   # the 11-04 run had a bare "wait" here, which also waited on the fan logger and hung; the logger was
              # restarted by hand (fanlog.sh) at 19:34:18 and the run carried on, with no gap in either log

echo "== 3B settings $(date +%T)";      bash "$D/run_flags.sh"  > "$D/runs/flags-run.txt"  2>&1
echo "== 3B speculation/slots $(date +%T)"; bash "$D/run_layer2.sh" > "$D/runs/layer2-run.txt" 2>&1
echo "== 14B window lms $(date +%T)";   bash "$D/run_14b_window.sh" lms > "$D/runs/w14b-lms.txt" 2>&1
echo "== 14B window up $(date +%T)";    bash "$D/run_14b_window.sh" up  > "$D/runs/w14b-up.txt"  2>&1
cap smi-after "$CSV_CMD"
echo "== done $(date +%T); production $(systemctl --user is-active llama-server) $(curl -s http://127.0.0.1:1234/health)"
