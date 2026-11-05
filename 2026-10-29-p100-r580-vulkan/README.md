# Tuning a throttling Tesla P100 from the driver up

**Date:** October 29, 2026, rerun November 4, 2026 · **Status:** done (a ducted fan fixed the throttling) ·
**Write-up:** https://hewcarroll.com/experiments/p100-r580-vulkan/

My server, kala, runs a 14-billion-parameter model on a passively cooled Tesla P100. On October 29 it generated 27
tokens a second for about a minute and then throttled to 7. I went through every software layer I could reach, from the
NVIDIA driver up to the inference engine, to find out what software can and can't do about it. On November 4 I put a
ducted 120 mm fan on the end of the card and reran every test. It now holds 27 tokens a second for the whole run.

## November 4: the ducted fan

A 120 mm Noctua high-static-pressure fan now sits in a duct on the end of the card and blows lengthwise through the
heatsink. Nothing else changed. The kernel, driver, VBIOS, both engine builds, the model and the server flags are the
same files as on October 29, checked by hash in `data/after-fan/probe/state.txt`. The tests are the same scripts
writing to a new folder (`scripts/after-fan/run_all.sh`).

The sustained test sends a 1,719-token prompt with 512 tokens out, back to back. The November 4 rerun sent 30 of them
instead of 10, so the first ten line up with October 29 and the rest show whether it holds.

| | Oct 29, three-fan shroud | Nov 4, fan on the BIOS curve | Nov 4, fan driven by GPU temperature |
|---|---|---|---|
| Generation, 1st answer | 26.9 tok/s | 26.9 tok/s | 27.0 tok/s |
| Generation, 10th answer | 6.8 tok/s | 19.7 tok/s | 27.0 tok/s, the same at the 30th |
| Prompt, 10th answer | 94 tok/s | 189 tok/s | 245 tok/s |
| Throttle starts | 73 s into the load | 116 s | never, in 13 minutes |
| Hottest | 80 °C | 80 °C | 67 °C |
| Core clock at the end | 405 MHz | about 800 MHz | 1328 MHz |
| Power at the end | 69 W | 114 W | 188 W |
| Energy per generated token at the end | 10.1 J | 5.8 J | 7.0 J |
| GPU energy for ten answers | 55.1 kJ | 42.3 kJ | 45.9 kJ |
| Time for ten answers | 10.7 min | 5.0 min | 4.3 min |
| Idle before the run | 44–45 °C | 36–37 °C | 37–38 °C |

Data: `data/sustained-14b/` (October 29), `data/after-fan/fan-steps/1-bios-curve/` and `data/after-fan/sustained-14b/`.
Energy is GPU board power only.

### Why it changed

- **More heat leaves the fins.** On October 29 the heatsink could shed about 69 W at 79 °C, so the driver cut the clock
  until the card drew no more than that. With the duct it sheds 188 W and levels off at 66 to 67 °C, 12 degrees under
  the throttle point. The duct sends all of the Noctua's air lengthwise through the fin channels, which is how NVIDIA
  rates this card's airflow (12 cubic feet a minute, fully ducted).
- **The fan header followed the CPU.** My first run with the fan still throttled, after about two minutes instead of
  70 seconds. The Noctua is on the motherboard's CHA_FAN2 header and the board's curve for that header reads the CPU
  temperature (`screenshots/fan-curve.png`). Under this load the CPU sits at 25 to 37 °C, which that curve answers with
  27 to 44 % duty. Just before the rerun's load the fan sat at 33 to 36 % and 1,240 to 1,320 rpm, against 2,770 at full
  speed. Forcing all three fan headers to full speed made the throttle go away
  (`data/after-fan/fan-steps/2-all-fans-full/`). To keep it that way
  `scripts/gpu-fan/` runs as a system service. It sets each header to the higher of its own BIOS curve and a ramp from
  the GPU's temperature (0 % at 45 °C up to 100 % at 60 °C). If it fails or stops it leaves every fan at full speed.
  It's written for this board's nct6798 chip and its header numbers.
- **Running cool costs less energy.** At full clock the card spends 6.5 to 7.0 J on each generated token. Pinned at its
  405 MHz floor on October 29 it spent 9.6 to 10.1 J. Ten answers now take 45.9 kJ instead of 55.1 kJ and 4.3 minutes
  instead of 10.7.
- **Partly throttled beat full speed.** I didn't expect this one. With the fan on the BIOS curve the card settled
  around 800 MHz at 114 to 116 W and spent only 5.7 to 5.8 J a token. Its ten answers used 42.3 kJ, 8 % less than at
  full speed, and took 15 % longer. Slowing the card part way saves energy while dropping it to the floor wastes it.
  That sent me to the power limit next, which turned out to do the same job better (see the power limits below).
- **Heat still costs a little.** At the same 1328 MHz the card drew 175 W in the first answer at 48 to 55 °C and 188 W
  at 66 to 67 °C, so energy per token rose from 6.5 to 7.0 J as it warmed. Hot silicon leaks more current, which is most
  likely what that is.
- **The other tests didn't change.** Every settings and engine test was built to start cool and finish before the
  throttle. They compared settings with each other, so the fan had nothing to fix there. Rerun on November 4 most
  rows matched October 29 within 1 %. Every single-request reply on the 14B model came out
  byte-identical to October 29's, speculation accepted the same 238 of 315 drafted tokens and the 8-bit trap still
  holds prompts to 18.3 tok/s. Side-by-side tables: `data/after-fan/*/compare.txt`. CH-PIB's benchmark
  (rust-hwbench c55a051, three runs in a row) scored the GPU at 2613 to 2617 against 2613 in October. Its GPU test
  lasts about four seconds and peaked at 44 °C, far too short to reach the throttle (`data/after-fan/chpib/`).

The rows that moved come down to three things and none of them is the fan's doing directly:

- **Where the clock started.** The short prompt probes rose 3 to 4 % on LM Studio's build and from 185 to 227 tok/s on
  b11988. On October 29 every test waited minutes to cool below 55 °C, which left the card at its 405 MHz idle clock
  with the idle flag set when the probe arrived. That first prompt paid for the climb back to full clock. On November 4
  the card cooled in seconds and was still at 1328 MHz. Measured that way the 8-bit trap makes prompts 12 times
  slower, not 10. The 3B parallel-slot prompts, at a third of a second each, moved the same way.
- **How the requests arrived.** Four parallel slots on the 14B model gave 50.5 tok/s combined instead of 46.2. On
  October 29 one of the four requests reached the server a second before the others
  (`logs/engine-14b/srv-lms_par4.log`) so the prompts went through in two groups and one reply came out different.
  This time all four started together and all four replies matched the single-request reply. The 3B four-slot run
  did the reverse: on November 4 one request arrived 0.4 s early and the combined rate fell 7 %.
- **Unexplained.** b11988's extraction prompt rose from 217 to 241 tok/s with the clock at 1328 MHz on both days. With
  speculation on, which doesn't touch prompt processing, the same build gave 241 on both days, so the October 29
  number is the odd one out. Two short 3B speculation jobs, two to three seconds long, moved 4 and 8 % with
  byte-identical replies. No thermal flag was set on any of these.

## Results from October 29

- Under sustained load the card reaches 79 °C in about 70 seconds and the driver walks the core clock down to its
  405 MHz floor. Generation falls from 26.9 to 6.8 tok/s, prompt processing from 250 to 94 tok/s. The heatsink as
  cooled at the time sheds about 69 W at that temperature, while the card draws about 185 W at full speed.
- Throttled, the card uses 40–50 % more energy per generated token (9.6–10.1 J against 6.7–7.0 J).
- NVIDIA driver R580 exposes no clock offsets on this card (an allowed range of 0 to 0 MHz), no clock locking, no
  target temperature and no lower power states. The power limit and application clocks work, but even their lowest
  settings sit above the throttled operating point, so they can't lift the ceiling. Probed again on November 4 with the
  same results. With the fan in, the power limit does help (see November 4: power limits).
- R580's Vulkan driver reports 4×8-bit integer dot products as *accelerated* on the P100, which has no DP4A
  instruction. Current llama.cpp builds trust that flag and take an int8 path that made prompts 10× slower here
  (185 → 18 tok/s, 12× on November 4 with the card already at full clock) and generation 30 % slower.
  `GGML_VK_DISABLE_INTEGER_DOT_PRODUCT=1` avoids it. LM Studio's Linux Vulkan runtime 2.17.0 has none of those kernels
  compiled in, so it is unaffected.
- Engine settings that helped: n-gram speculative decoding (`--spec-type ngram-simple
  --spec-ngram-simple-size-n 4 --spec-ngram-simple-size-m 16`) raised generation on a quote-heavy extraction job from
  27.5 to 34.8 tok/s with byte-identical output, and cost 2 % on free text. Four parallel slots gave 1.65× the
  combined throughput at the same power (1.8× on November 4). The same speculation setting on upstream b11988 *halved*
  extraction speed.

## What is new here, as far as I could find

- The root cause of the slow Vulkan prompts that Pascal owners have reported: the driver's "accelerated" flag on a GPU
  without DP4A, and llama.cpp's choice of the int8 path because of it.
- That LM Studio's 2.17.0 Linux Vulkan runtime ships without int8 kernels (0 against 476 in upstream b11988).
- The R580 clock-offset range on a P100 (0 to 0), measured through NVML.
- N-gram speculation and parallel-slot results on a P100, and the b11988 speculation regression.
- Energy per token cool against throttled on a P100, and that a partly throttled card used less than a full-speed one.
- A power-limit sweep on a cooled P100 PCIe: at 125 W the same work takes 24 % less GPU energy and 14 % longer.
- A measured before and after for an end-duct fan on a P100 PCIe, with every other layer held the same.

The prompt-speed collapse itself confirms an earlier report from TheTriumphantFox on two P100s under Ollama:
https://github.com/TheTriumphantFox/p100-model-tests

## Setup

| | |
|---|---|
| GPU | NVIDIA Tesla P100 PCIe 16 GB (GP100, sm_60), VBIOS 86.00.4D.00.01, PCIe 3.0 x16 |
| Cooling, October 29 | stock passive heatsink with a 3-fan shroud |
| Cooling, November 4 | the same heatsink with a Noctua 120 mm high-static-pressure fan in a duct on the card's end, on motherboard header CHA_FAN2, driven from the GPU temperature by `scripts/gpu-fan/` |
| Host | Intel i7-11700K, 31 GB RAM, ASUS PRIME B560M-A (fan chip Nuvoton nct6798) |
| OS | Pop!_OS 24.04, kernel 6.18.7 |
| Driver | NVIDIA 580.159.03, proprietary kernel module; Vulkan ICD 1.4.312 |
| Engine A | LM Studio llama.cpp Vulkan runtime 2.17.0 (`llama-server --version`: 5190c2e) |
| Engine B | llama.cpp b11988 (commit abb76ab38), official `llama-b11988-bin-ubuntu-vulkan-x64.tar.gz`, sha256 `28aecdd624c768e765402a4f75eac0ffb128afbe917883b803dd8ad237361848` |
| Model | Qwen2.5-14B-Instruct Q4_K_S (bartowski GGUF, 8.57 GB); stand-in tests used Qwen2.5-VL-3B-Instruct Q4_K_M as a text model |

## What's in this folder

| Path | Contents |
|---|---|
| `data/probe/` | `nvidia-smi -q`, the NVML probe output, `vulkaninfo`, the server unit and driver/build details (device serials and UUIDs removed) |
| `data/sustained-14b/` | 2 Hz GPU telemetry and per-request timings for the ten-request sustained run, plus the analysis |
| `data/settings-3b/`, `data/engine-3b/` | 3B stand-in runs: flash attention, batch size, FP16, speculation modes, parallel slots |
| `data/engine-14b/` | 14B runs on both engines with telemetry, results, a summary and every model reply |
| `data/after-fan/` | the November 4 rerun in the same layout, plus `compare.txt` in each folder (before and after side by side) |
| `data/after-fan/fan-steps/` | the three ten-request runs that found the fix: fan on the BIOS curve, all fans at full speed, then the gpu-fan service |
| `data/after-fan/fans-session.csv` | fan duty and rpm with the CPU temperature every 2 s through the whole rerun |
| `data/after-fan/probe/` | the November 4 probes, binary hashes and the gpu-fan service journal |
| `logs/`, `logs/after-fan/` | the raw `llama-server` log of every test server, the run logs, and the production server's journal for each sustained run |
| `screenshots/` | PNG captures of terminal output; `screenshots/source/` holds the exact text each one was rendered from |
| `scripts/` | everything used to run and analyse the tests; `scripts/after-fan/` the rerun and `scripts/gpu-fan/` the fan service |
| `methods/` | the research briefs and reports from Codex, and the local models' quote-checked extractions |

The fan logs have no header row. `fans-fullspeed-2026-11-04.csv` is time, CPU temperature in m°C, duty of pwm1, pwm2
and pwm4 (0–255), then fan1 to fan4 in rpm. `fans-gpufan-2026-11-04.csv` is time, GPU °C, CPU m°C, the three duties,
then fan1, fan2 and fan4 in rpm. `fans-session.csv` has its own header. On this board pwm1 is CHA_FAN1, pwm2 drives
CPU_FAN and CPU_OPT, and pwm4 is CHA_FAN2, the Noctua.

## How to replicate

The scripts were written for one machine; set the paths at the top of each before running.

1. **Probe the driver (read-only).**

   ```bash
   nvidia-smi -q
   python3 -I scripts/nvml_probe.py
   vulkaninfo | grep -E 'deviceName|driverInfo|shaderFloat16 |integerDotProduct4x8BitPacked'
   ```

2. **Measure sustained throttling.** Serve the model the way kala does, then run ten requests back to back while
   sampling the GPU twice a second:

   ```bash
   llama-server -m Qwen2.5-14B-Instruct-Q4_K_S.gguf --device Vulkan0 -ngl 999 --jinja -c 8192 --parallel 1 \
     -t 8 -b 1024 -ub 512 --port 1234
   bash scripts/run_live14b.sh mytag 10 512
   python3 -I scripts/analyze.py tele-mytag.csv load-mytag.jsonl
   python3 -I scripts/thermal_fit.py tele-mytag.csv
   ```

3. **Check for the int8 trap.** Run any llama.cpp Vulkan build twice on the same prompt, once with
   `GGML_VK_DISABLE_INTEGER_DOT_PRODUCT=1`, and compare the `prompt eval time` lines in the server log.
   `strings libggml-vulkan.so | grep -cE '^(matmul|mul_mat_vec)_[a-z0-9_]+_q8_1'` shows whether a build has the int8
   kernels at all. Make sure the card is already at full clock when the prompt arrives, or the climb from idle will
   be in the number.

4. **Compare engine settings.** `scripts/run_flags.sh` (flash attention, batch, FP16) and `scripts/run_layer2.sh`
   (speculation modes, parallel slots) use a small stand-in model on a second port. `scripts/run_14b_window.sh lms|up`
   runs the 14B tests; it stops and restarts a systemd user service called `llama-server`, so adapt it first. Every
   configuration waits for the GPU to cool below 55 °C and runs a burst short enough to finish before the throttle.

5. **Rerun everything after a hardware change.** `bash scripts/after-fan/setup.sh` copies the scripts into a new
   folder and `bash ~/scratch-p100-2026-11-04/run_all.sh` runs the probes, a 30-request sustained run, both 3B sets and
   both 14B windows (about half an hour with good cooling). Then compare any two result files:

   ```bash
   python3 -I scripts/after-fan/compare_runs.py data/engine-14b/results-all.jsonl data/after-fan/engine-14b/results-all.jsonl
   ```

6. **Find which header drives which fan.** `sudo bash scripts/after-fan/fanmax_test.sh` (needs the `nct6775` module)
   runs each controlled header at 100 % alone and logs every fan's rpm, then reruns the sustained test with all of them
   at 100 % and hands them back to the BIOS curve on exit.

7. **Re-render the screenshots** from their source text: `node ../tools/render-terminal.mjs OUT.png "Title"
   screenshots/source/NAME.txt`.

## November 4: power limits

With the throttle gone I ran the root test the October 29 write-up had left open. `scripts/after-fan/powercap_test.sh`
ran the same ten-answer test at five power limits, each started from an idle card at 37 to 40 °C, with the gpu-fan
service driving the fans throughout. It put the limit back to 250 W and persistence mode back off at the end.

| Limit | Generation, 10th answer | Average while generating | Energy per token | GPU energy, ten answers | Time | Hottest |
|---|---|---|---|---|---|---|
| 250 W (default) | 27.0 tok/s | 183 W | 6.6 J | 45.6 kJ | 4.33 min | 66 °C |
| 200 W | 27.0 tok/s | 184 W | 6.6 J | 45.9 kJ (+1 %) | 4.34 min | 66 °C |
| 175 W | 26.6 tok/s | 169 W | 6.2 J | 43.2 kJ (−5 %) | 4.39 min (+1 %) | 63 °C |
| 150 W | 25.6 tok/s | 145 W | 5.5 J | 38.9 kJ (−15 %) | 4.56 min (+5 %) | 60 °C |
| 125 W | 23.8 tok/s | 120 W | 4.9 J | 34.8 kJ (−24 %) | 4.93 min (+14 %) | 57 °C |

Data: `data/after-fan/powercap/` (summary, per-request analysis, telemetry, fan log), run log
`logs/after-fan/runs/powercap-run.txt`, screenshot `screenshots/powercap.png`. These figures come from
`summarize_powercap.py`, which adds up power over the whole load window, so they can differ from `analyze.py`'s
per-request sums by 0.1 kJ.

- **200 W does nothing.** The card draws about 185 to 195 W at full clock, so the cap never engages.
- **Below that every step saves more energy than it costs in time.** At 125 W, the lowest limit the driver accepts,
  ten answers take 24 % less GPU energy and 14 % longer. The clock settles around 1060 MHz instead of 1328.
- **A power cap beats a hot card.** The partly throttled BIOS-curve run took 15 % longer than full speed and saved
  8 % energy. The 125 W cap took 14 % longer and saved 24 %. At about the same power the capped card ran at 57 °C and
  around 1060 MHz, while the throttled one sat at 79 °C and around 800 MHz. A cooler chip leaks less, which leaves
  more of the same power for work. That's my reading of it rather than something I could measure on this card.
- **No thermal slowdown at any limit.** The clock-event bits never show it during these runs.

The application clocks (`-ac`) are still untested. The power limit resets at reboot.

```bash
sudo nvidia-smi -i 0 -pm 1              # keep settings while testing
sudo nvidia-smi -i 0 -pl 150            # a power cap, anywhere from 125 to 250 W
sudo nvidia-smi -i 0 -pl 250            # back to the default cap
sudo nvidia-smi -i 0 -ac 715,1037       # a clock cap (on Pascal this also turns boost off)
sudo nvidia-smi -i 0 -rac               # undo the clock cap; -ac 715,1189 would leave boost off
sudo nvidia-smi -i 0 -pm 0
```

## Limits

One card, one model, one cooling setup per run. Settings were compared in cool-started bursts, which compares
settings, not sustained speed. Some settings were screened on the 3B model first. Community numbers cited in the
write-up were not rerun here. Since driver 580.65.06, nvidia-smi reports clocks from before thermal slowdowns are
applied, so throttling was read from the clock-event reason bits and the measured token rates rather than the clock
column alone.

For the November 4 runs: the gpu-fan service ramps all three fan headers together, so the result is the Noctua plus
the other fans on those headers at full speed. I haven't measured the Noctua at full speed with the others left on
their curves. Room temperature wasn't logged and the BIOS-curve run was in the morning while the rest ran in the
evening. Energy figures are GPU board power and leave out the fans. The rerun script hung for five minutes after the
sustained run on a bare `wait` that also waited on its fan logger. I restarted the logger by hand and the run carried
on with no gap in either log (the fix is in `scripts/after-fan/run_all.sh`).

## How it was done

I picked the question, approved every change to the production server and decided what got published. I fitted the
fan and duct and ran the steps that needed root. Claude Code (Anthropic's Claude Opus 5.5) ran the probes and tests,
wrote the scripts including gpu-fan and did the analysis. Codex (OpenAI's gpt-6-astra) wrote sourced research briefs
and attacked the October 29 conclusions in three rounds; it caught an arithmetic error in the first energy figures,
which was fixed. Local models on my own machines (Qwen2.5-14B on this P100, Gemma 4 12B and Qwen3.6-35B-A3B) pulled
facts out of the sources, and every quote they returned was checked word for word against the source text. Their raw
output is in `methods/`.

## Sources

- NVIDIA, *Tesla P100 PCIe GPU Accelerator Product Brief* (PB-08248-001): thermal limits and airflow table.
  https://images.nvidia.com/content/tesla/pdf/NV-tesla-p100-pcie-PB-08248-001-v01.pdf
- NVIDIA, *Mixed-Precision Programming with CUDA 8* (DP4A on GP102/GP104/GP106; FP16 at 2× on P100).
  https://developer.nvidia.com/blog/mixed-precision-programming-cuda-8/
- NVIDIA data center driver 580.65.06 release notes (clock reporting change).
  https://docs.nvidia.com/datacenter/tesla/pdf/NVIDIA_Data_Center_GPU_Driver_Release_Notes_580_v1.0.pdf
- TheTriumphantFox, P100 model tests (Vulkan flags on two P100s).
  https://github.com/TheTriumphantFox/p100-model-tests
