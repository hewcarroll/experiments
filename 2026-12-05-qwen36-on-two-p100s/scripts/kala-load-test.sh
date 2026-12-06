#!/bin/bash
# Load BOTH P100s at once and record temperatures, clocks, fans and PCIe errors. No sudo.
#   bash ~/kala-load-test.sh [SECONDS] [TAG]      e.g. 300 open-case   or   1800 closed-shelf
# GPU0 (16 GB): long answers from the production llama-server on :1234 (left running).
# GPU1 (12 GB, on the riser): llama-bench with Qwen2.5-14B over and over.
# Stops early if either GPU reaches 80 C.
set -u
DUR=${1:-300}; TAG=${2:-test}
OUT=$HOME/kala-load-test/$TAG-$(date +%m%d-%H%M); mkdir -p "$OUT"
B=$HOME/scratch-models-2026-12-05/bin/llama-b13002-vulkan/llama-b13002
Q14=$HOME/.lmstudio/models/bartowski/Qwen2.5-14B-Instruct-GGUF/Qwen2.5-14B-Instruct-Q4_K_S.gguf
G=/usr/bin/grep
HW=$(for d in /sys/class/hwmon/hwmon*; do [ "$(cat $d/name)" = nct6798 ] && echo $d; done)
START=$(date '+%F %T'); END=$(( $(date +%s) + DUR ))
echo "load test $TAG for $DUR s from $START -> $OUT"
nvidia-smi -q | $G -E "^GPU |Replays Since Reset" > "$OUT/replays-before.txt"

nvidia-smi --query-gpu=timestamp,index,temperature.gpu,clocks.sm,power.draw,utilization.gpu,memory.used,clocks_throttle_reasons.active \
  --format=csv,noheader,nounits -l 1 > "$OUT/gpu.csv" &
P_SMI=$!
( while :; do l="$(date +%T)"; for f in 1 2 3 4 5 6 7; do l="$l,$(cat $HW/fan${f}_input 2>/dev/null)"; done
    for f in 1 2 3 4 5 6 7; do l="$l,$(cat $HW/pwm$f 2>/dev/null)"; done; echo "$l"; sleep 2; done ) > "$OUT/fans.csv" &
P_FAN=$!
( export LD_LIBRARY_PATH=$B VK_ICD_FILENAMES=/usr/share/vulkan/icd.d/nvidia_icd.json GGML_VK_DISABLE_INTEGER_DOT_PRODUCT=1
  i=0; while [ "$(date +%s)" -lt $END ]; do i=$((i+1))
    "$B/llama-bench" -m "$Q14" -dev Vulkan1 -ngl 99 -fa 1 -p 512 -n 256 -r 2 -o json > "$OUT/bench-$i.json" 2>> "$OUT/bench.stderr"
  done ) &
P_BENCH=$!
python3 -I - "$END" > "$OUT/server.jsonl" 2> "$OUT/server.stderr" <<'PYEOF' &
import json, sys, time, urllib.request
end = int(sys.argv[1]); n = 0
topics = ["how a suspension bridge carries load", "the history of the printing press", "how a city water system works",
          "how glaciers shape valleys", "how a jet engine works", "the life cycle of a star"]
while time.time() < end:
    body = {"messages": [{"role": "user", "content": f"Write a detailed 900-word explanation of {topics[n % len(topics)]}."}],
            "max_tokens": 900, "temperature": 0.7}
    req = urllib.request.Request("http://127.0.0.1:1234/v1/chat/completions", json.dumps(body).encode(),
                                 {"Content-Type": "application/json"})
    t = time.time()
    try:
        r = json.load(urllib.request.urlopen(req, timeout=600)); tm = r.get("timings", {})
        print(json.dumps({"n": n, "wall": round(time.time() - t, 1), "gen_tok_s": tm.get("predicted_per_second"),
                          "gen_n": tm.get("predicted_n")}), flush=True)
    except Exception as e:
        print(json.dumps({"n": n, "error": repr(e)}), flush=True); time.sleep(5)
    n += 1
PYEOF
P_SRV=$!

STOP=""
while kill -0 $P_BENCH 2>/dev/null; do
  hot=$(nvidia-smi --query-gpu=temperature.gpu --format=csv,noheader | sort -n | tail -1)
  if [ "$hot" -ge 80 ]; then STOP="stopped early: a GPU reached ${hot} C"; echo "$STOP"; kill $P_BENCH $P_SRV 2>/dev/null; pkill -f "[l]lama-bench -m $Q14"; break; fi
  sleep 5
done
wait $P_SRV 2>/dev/null
sleep 20   # catch the cool-down in the logs
kill $P_SMI $P_FAN 2>/dev/null; wait 2>/dev/null
nvidia-smi -q | $G -E "^GPU |Replays Since Reset" > "$OUT/replays-after.txt"
journalctl -k --since "$START" --no-pager -q | $G -i -E "aer|pcie bus error|xid|nvrm" > "$OUT/kernel-errors.txt"
echo "${STOP:-ran full time}" > "$OUT/result.txt"

python3 -I - "$OUT" <<'PYEOF' | tee -a "$OUT/result.txt"
import glob, json, statistics as st, sys
out = sys.argv[1]; g = {}
for line in open(f"{out}/gpu.csv"):
    p = [x.strip() for x in line.split(",")]
    try: g.setdefault(int(p[1]), []).append((int(p[2]), int(p[3]), float(p[4]), int(p[5]), int(p[7], 16)))
    except (ValueError, IndexError): pass
for i, rows in sorted(g.items()):
    busy = [r for r in rows if r[3] >= 50]
    reasons = 0
    for r in busy: reasons |= r[4]
    print(f"GPU{i}: max {max(r[0] for r in rows)} C, busy samples {len(busy)}/{len(rows)}, "
          f"median busy clock {st.median(r[1] for r in busy) if busy else '-'} MHz, "
          f"mean busy power {round(st.mean(r[2] for r in busy), 1) if busy else '-'} W, "
          f"clock limit reasons while busy 0x{reasons:x} (0x20/0x40 = thermal)")
fans = [l.strip().split(",") for l in open(f"{out}/fans.csv") if l.count(",") == 14]
for k in range(7):
    rpm = [int(f[1 + k]) for f in fans if f[1 + k].isdigit()]; pwm = [int(f[8 + k]) for f in fans if f[8 + k].isdigit()]
    if rpm and max(rpm) > 0:
        print(f"fan{k+1}: {min(rpm)}-{max(rpm)} rpm, pwm{k+1} {min(pwm)}-{max(pwm)}")
tg, pp = [], []
for f in glob.glob(f"{out}/bench-*.json"):
    try:
        for r in json.load(open(f)):
            (pp if r["n_prompt"] else tg).append(r["avg_ts"])
    except Exception: pass
if tg: print(f"GPU1 llama-bench Qwen14B: pp512 {round(st.mean(pp), 1)} tok/s, tg256 {round(st.mean(tg), 2)} tok/s ({len(tg)} runs)")
s = [json.loads(l) for l in open(f"{out}/server.jsonl")]
ok = [x["gen_tok_s"] for x in s if x.get("gen_tok_s")]
print(f"GPU0 server: {len(ok)} answers, median {round(st.median(ok), 2) if ok else '-'} tok/s, errors {sum(1 for x in s if 'error' in x)}")
PYEOF
echo "-- PCIe replays (riser health), before -> after:"; paste "$OUT/replays-before.txt" "$OUT/replays-after.txt" | $G -i replay
echo "-- kernel PCIe/GPU errors: $(wc -l < "$OUT/kernel-errors.txt")"
