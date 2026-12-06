# Bonsai 2.5 27B and Underdog Saluki 27B on one Tesla P100

Two different ways of squeezing Qwen3.8-27B into about 8 GB, tested overnight on kala's 16 GB Tesla P100 under
Vulkan against the Qwen2.5-14B kala was serving every day. PrismML's Bonsai 2.5 stores every weight as -1, 0 or +1.
Underdog's Saluki uses a mix of 2-bit formats. Write-ups:
https://hewcarroll.com/experiments/bonsai-27b-p100/ and https://hewcarroll.com/experiments/saluki-27b-p100/

## Results in short

- On 400 tasks from the Berkeley Function Calling Leaderboard v4 Bonsai passed 364, Saluki 357 and the 14B 354.
  None of the pairwise differences is statistically significant on this sample (exact McNemar p from 0.15 to 0.77). On 100 GSM8K problems they
  solved 92, 93 and 92.
- Both 27B models generated about 16.5 tokens a second against the 14B's 29.2, a little over half the speed.
- Left on llama.cpp's int8 dot-product path the P100 read Bonsai's Q2_0 prompts 22 times slower (167.2 to 7.64
  tokens a second) and Saluki's 4.9 times slower (158.88 to 32.75). `GGML_VK_DISABLE_INTEGER_DOT_PRODUCT=1` turns it off.
- Bonsai's multi-token prediction draft head added 15% under Vulkan (16.07 to 18.5 tokens a second) with identical
  answers. Drafting further ahead gained nothing and on the PTQ1_0 file it made generation slower.
- On WikiText-2 Saluki's perplexity is 7.03 against Bonsai's 10.27.

## What's new here, as far as I could find

- Bonsai 2.5 and Saluki numbers on a Pascal card under Vulkan.
- How much the P100's int8 trap costs these two formats in particular.
- PrismML's draft head measured under Vulkan, where its card gives no figure.
- An outside check of both models' tool calling with Berkeley's unmodified checker and published controls.

Others got here first on two counts. Junk GPU Lab ran Bonsai 2.5 on one P100 through CUDA 12.9 on December 2
(https://youtu.be/96BycgypxT4) and reports 40 tokens a second on a short reply with the PQ2_0 file and one draft token, about
twice my 18.5 with one draft token under Vulkan, measured on a different test. witcheer's RTX 5090 benchmarks checked Saluki on a frozen BFCL v4 slice with BFCL's checkers in October
(https://huggingface.co/datasets/witcheer/rtx-5090-benchmarks): 89.0% single-turn with reasoning off against 86.5% for
the full model at Q6_K, and 71 of 100 multi-turn tasks with reasoning on against the Q6_K model's 81. Their numbers
and mine are on different tests; see `methods/prior-work.md`.

Saluki's card reports 88 of 120 on its own Underdog Bench (full Qwen3.8-27B 84, Bonsai 2 70) and 42 of 100 BFCL
parallel tasks (full model 35). The 120 tasks aren't listed, which means I couldn't rerun that benchmark. On BFCL's
parallel category Saluki passed 72 of my 80. PrismML's card reports Bonsai 2.5 at 67.2 on BFCL v4 as a whole with
reasoning on, which covers multi-turn and agentic categories I didn't run.

## Setup

| | |
|---|---|
| GPU | NVIDIA Tesla P100 PCIe 16 GB (GP100, no fan of its own), a 120 mm Noctua on a duct at the card's end |
| Driver | NVIDIA 580.159.03, VBIOS 86.00.4D.00.01, power limit 250 W |
| Host | kala: Core i7-11700K, 32 GB RAM, ASUS Prime B560M-A, Pop!_OS 24.04 |
| Engine | llama.cpp b13002 (commit e339c7d31), the official `llama-b13002-bin-ubuntu-vulkan-x64.tar.gz` |
| Fork | PrismML llama.cpp `prism-b12220-41c86f7`, Vulkan build, for PQ2_0, PTQ1_0 and the draft head |
| Baseline engine | LM Studio's Vulkan runtime 2.17.0 (llama.cpp 5190c2e), which kala ran in production |
| Settings | `GGML_VK_DISABLE_INTEGER_DOT_PRODUCT=1` for every build except LM Studio's, `VK_ICD_FILENAMES` set to NVIDIA's ICD |

Models, all checked against their publishers' SHA-256:

| File | Bytes | SHA-256 | Source |
|---|---|---|---|
| Ternary-Bonsai-2.5-27B-Q2_0.gguf | 7,673,194,848 | 84496171…b3b9fa | huggingface.co/prism-ml/Ternary-Bonsai-2.5-27B-GGUF |
| Ternary-Bonsai-2.5-27B-PQ2_0-mtp.gguf | 7,492,338,944 | ededc9fc…aa6c23 | same |
| Ternary-Bonsai-2.5-27B-PTQ1_0-mtp.gguf | 6,232,818,944 | e0fc5f3d…ca431 | same |
| Underdog-Saluki-27B-1.0-IQ2-mix.gguf | 7,898,369,152 | 4a673518…5d9efb | huggingface.co/LoyalAI/Underdog-Saluki-27B-1.0 (was ConwayResearch) |
| Qwen2.5-14B-Instruct-Q4_K_S.gguf | 8,573,431,936 | 1350a659…e2c999 | huggingface.co/bartowski/Qwen2.5-14B-Instruct-GGUF |

The full hashes are in `scripts/fetch.sh` for the first four and here for the 14B:
`1350a659484c31b4d7123211733cc0deb4ab56e47ca8e2fc04b6a0c3b2e2c999`.

## What's in this folder

- `scripts/` holds everything exactly as it ran, plus two helpers written afterwards for replication:
  - `fetch.sh` downloads the models and both llama.cpp builds and checks every SHA-256.
  - `fetch_inputs.sh` (added afterwards) downloads the test data from its publishers at pinned versions, rebuilds the
    task files and checks them against `inputs.sha256`. Nothing third-party is republished here.
  - `run_all.sh` runs every configuration in order. `run_config.sh` runs one: llama-bench, perplexity, then
    llama-server with the speed prompts, BFCL and GSM8K, logging nvidia-smi once a second throughout.
  - `prepare_bfcl.py` and `prepare_gsm8k.py` draw the task samples. `run_tasks.py` sends tasks to the server and saves
    every raw reply. `grade.py` grades them. `make_controls.py` builds the grader controls. `summarize.py` tabulates
    speed, perplexity, telemetry and the draft head.
  - `grade_all.sh` (added afterwards) runs the grading, the controls and the summary in one go.
  - `bfcl_shim/` is the small stand-in for the parts of Berkeley's package that its checker imports. `fetch_inputs.sh`
    adds the checker itself.
- `data/runs/<configuration>/` is every run as it was written on kala: `config.txt`, `bench.json`,
  `bench-intdot-on.json`, `ppl.stdout` and `ppl.stderr`, `server.log`, `props.json`, `speed.jsonl`, `bfcl.jsonl`,
  `gsm8k.jsonl`, `gpu.csv` and `run.log`. `smoke-bonsai` is the short check run before the night's run.
- `data/graded/` holds the per-task verdicts and the score summaries. `data/controls/` holds the grader's controls.
  `data/summary.json` and `data/summary.txt` hold the speed, perplexity, telemetry and draft-head tables.
- `logs/` holds the night's `window.log` and `all.out` and the download log `fetch.log`.
- `screenshots/` holds the images on the write-ups. `screenshots/source/` holds the exact text each one was rendered
  from with a note of when and where the command ran.

## The test

Every model had the card to itself with kala's everyday llama-server stopped at 00:15:56 on December 5, 2026 and
restarted at 05:57:10 after the last run.

- **Speed:** `llama-bench -ngl 99 -fa 1 -p 512 -n 128 -r 5`, then `-r 3` with the int8 path left on.
- **Perplexity:** `llama-perplexity -ngl 99 -fa on -c 512 --chunks 40` on WikiText-2's test set.
- **Server:** `llama-server --device Vulkan0 -ngl 999 -fa on -c 16384 -np 1 -t 8 -b 1024 -ub 512 --jinja` for every
  model, the 14B included, which ran on LM Studio's engine with these same arguments.
- **Requests:** reasoning off through `chat_template_kwargs`, temperature 0, seed 1, at most 1,024 tokens (512 for
  the eight speed prompts).
- **Tool calling:** 80 tasks from each of BFCL v4's simple_python, multiple, parallel, parallel_multiple and
  irrelevance categories, drawn with seed 20261205 from gorilla commit 6ea57973. Functions are converted to OpenAI tools
  the way BFCL's own OpenAI function-calling handler does it. Berkeley's `ast_checker.py` grades the replies unchanged.
  An irrelevance task passes when the reply calls no function.
- **Math:** 100 GSM8K test problems drawn with the same seed, scored on the number after `####` or the last number.
- **Statistics:** Wilson 95% intervals and exact two-sided McNemar tests on the tasks two models split.
- **Grader controls:** replies built from Berkeley's answer key passed 400 of 400. Corrupted copies, with one argument
  changed in every call and a wrong call added on the irrelevance tasks, passed 0. Empty replies passed exactly the 80
  irrelevance tasks.

## Results

llama-bench, tokens a second (mean of five runs, three with the int8 path on):

| Configuration | Read 512 | Generate 128 | Int8 path on: read | Int8 path on: generate |
|---|---|---|---|---|
| Bonsai Q2_0, b13002 | 167.2 | 16.42 | 7.64 | 15.89 |
| Saluki IQ2 mix, b13002 | 158.88 | 16.80 | 32.75 | 13.63 |
| Bonsai PQ2_0, PrismML fork | 168.03 | 16.19 | | |
| Bonsai PTQ1_0, PrismML fork | 63.49 | 14.31 | | |
| Qwen2.5-14B Q4_K_S, b13002 | 265.4 | 29.81 | | |

Perplexity on WikiText-2 (40 chunks of 512): Saluki 7.0282 ± 0.17180, Bonsai PQ2_0 10.2643 ± 0.30499, Bonsai Q2_0
10.2688 ± 0.30514, where ± is llama.cpp's standard-error estimate.

Tasks:

| Model | BFCL (95% interval) | simple | multiple | parallel | parallel multiple | irrelevance | GSM8K |
|---|---|---|---|---|---|---|---|
| Bonsai 2.5 Q2_0 | 364/400 (87.8 to 93.4) | 78 | 78 | 71 | 67 | 70 | 92 |
| Saluki IQ2 mix | 357/400 (85.8 to 91.9) | 76 | 79 | 72 | 68 | 62 | 93 |
| Qwen2.5-14B | 354/400 (85.0 to 91.3) | 76 | 75 | 70 | 75 | 58 | 92 |

McNemar on BFCL: Bonsai against the 14B 25 to 15 (p 0.154), Bonsai against Saluki 19 to 12 (p 0.281), Saluki against
the 14B 25 to 22 (p 0.771). On GSM8K the pairs split 3 to 3, 1 to 2 and 3 to 4, all p 1.0.

Draft head on PrismML's fork, median of the eight speed prompts:

| Configuration | Generate, tok/s | Drafted tokens accepted | Answers identical to no drafting |
|---|---|---|---|
| PQ2_0, no drafting | 16.07 | | |
| PQ2_0, one ahead (`--spec-draft-n-max 1 --spec-draft-p-min 0.6`) | 18.50 | 1,338 of 1,480 (90%) | 8 of 8 |
| PQ2_0, up to three ahead (`--spec-draft-n-max 3 --spec-draft-p-min 0.1`) | 18.47 | 2,006 of 3,514 (57%) | 8 of 8 |
| PTQ1_0, no drafting | 14.18 | | |
| PTQ1_0, up to three ahead | 11.14 | 2,006 of 3,514 (57%) | 8 of 8 |

The two three-ahead runs accepted exactly the same drafts because PQ2_0 and PTQ1_0 hold the same ternary weights in
different layouts.

The P100's busy median clock was its full 1,328 MHz in every run with no thermal slowdown recorded, peaking at 69 °C
(the 14B) and 59 to 65 °C for everything else.

## How to replicate

1. Run `scripts/fetch.sh` on the machine with the GPU. It puts the models in `~/models/eval-2026-12-05` and the
   llama.cpp builds in `~/scratch-models-2026-12-05/bin`, which is where `run_all.sh` looks. For the 14B baseline
   download `Qwen2.5-14B-Instruct-Q4_K_S.gguf` from bartowski's repository and set `Q14` and `LMS` in `run_all.sh` to
   your copy and engine, or skip that step.
2. Run `scripts/fetch_inputs.sh`. It should end with ten `OK` lines.
3. Run `scripts/run_all.sh`, or name steps: `scripts/run_all.sh bonsai saluki`. It stops a systemd user service
   called `llama-server` first and starts it again on exit, which you may need to edit out. Results land in
   `scripts/runs/`.
4. Run `scripts/grade_all.sh scripts/runs my-results bonsai-q2_0-b13002 saluki-iq2mix-b13002 qwen14b-q4ks-lmstudio`.
   To regrade my runs point it at `data/runs` instead.

## Limits

One card, one run of each configuration and reasoning off throughout, though both 27B models think by default. Tool
calling at around 90% sits near the ceiling of these five categories. The draft head figures rest on eight prompts. I
didn't test coding, long contexts, vision or agentic work. Everything ran under Vulkan.

## How it was done

I asked for the test after watching a video about Bonsai, having picked Saluki for testing back in October, and
decided what got published. Claude Code downloaded the models, wrote the harness and the grader controls, ran the
tests on kala overnight and drafted the write-ups and this README in my voice. Codex then checked every number against the raw
data and every claim against its source over two rounds. Its reports are in `methods/`; every finding was
reproduced and fixed.

## Sources

- PrismML, Ternary Bonsai 2.5 27B GGUF model card: https://huggingface.co/prism-ml/Ternary-Bonsai-2.5-27B-GGUF
- Underdog Saluki 27B 1.0 model card: https://huggingface.co/LoyalAI/Underdog-Saluki-27B-1.0
- Berkeley Function Calling Leaderboard, gorilla commit 6ea57973:
  https://github.com/ShishirPatil/gorilla/tree/6ea57973c7a6097fd7c5915698c54c17c5b1b6c8/berkeley-function-call-leaderboard
- GSM8K: https://github.com/openai/grade-school-math
- WikiText-2 raw, the copy llama.cpp's CI uses: https://huggingface.co/datasets/ggml-org/ci
- llama.cpp b13002: https://github.com/ggml-org/llama.cpp/releases/tag/b13002
- PrismML's llama.cpp fork: https://github.com/PrismML-Eng/llama.cpp/releases/tag/prism-b12220-41c86f7
