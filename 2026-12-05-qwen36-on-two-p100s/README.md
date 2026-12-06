# Qwen3.6-35B-A3B on two Tesla P100s

A second Tesla P100 gave kala 28 GB of video memory across two cards, enough for Qwen3.6-35B-A3B with its full
262,144-token context. This folder tests its speed, a long-context retrieval test I wrote out to 256,000 tokens and
the same tool-calling and math tasks as the one-card tests, against the Qwen2.5-14B kala had been serving. Write-up:
https://hewcarroll.com/experiments/qwen36-two-p100s/

## Results in short

- With its layers split 16 to 12 between the cards Qwen3.6 read a 512-token prompt at 444.8 tokens a second and
  generated 58.40, against the 14B's 265.4 and 29.81 on one card: about twice the generation speed and 68% faster
  reading. Splitting each layer across both cards instead
  (`-sm tensor`) read 23% faster and generated 20% slower.
- The full 262,144-token context fits with a 16-bit cache: 15,927 MiB on the 16 GB card and 11,479 MiB on the 12 GB one.
  Only 10 of its 40 layers keep a cache, about 20 KiB a token against 192 KiB for the 14B.
- Long-context test, questions right out of 11: Qwen3.6 11 at 8,000 tokens, 11 at 31,000, 9 at 64,000, 11 at 128,000,
  9 at 192,000 and 10 at 256,000. The 14B scored 9 at 8,000 and 6 at 31,000, close to its 32,768-token limit. Every
  wrong answer from either model was a real value planted elsewhere in the same document.
- On 400 BFCL v4 tasks both models passed 354 (exact McNemar p 1.0). On 100 GSM8K problems Qwen3.6 solved 93 and the
  14B 92. Of Qwen3.6's 46 tool-calling misses 20 were plain-text answers where it should have called a tool.
- My fan controller held both cards at a busy median of 70 °C with a busy median clock of 1,328 MHz and no thermal
  slowdown recorded.
- PXA, an engine written for P100 and V100 cards, reports this model on two P100s at 139.2 tokens a second without
  speculative decoding (https://github.com/poisonxa16/pxa/blob/main/RELEASE-NOTES-v4.0.md), against my 58.4. PXA's
  figure is 512 generated tokens with its own model files and mine is llama-bench's 128, so it isn't a controlled
  comparison, but it's a strong reason to try PXA and CUDA on kala.

## Setup

| | |
|---|---|
| GPUs | NVIDIA Tesla P100 PCIe 16 GB and 12 GB, both PCIe 3.0 x8, the 12 GB card on a riser |
| Cooling | a 120 mm Noctua high-static-pressure fan on a duct at each card's end, each on its own fan header |
| Fan control | `scripts/gpu-fan/gpu_fan.py` (gpu-fan v3), installed as `/usr/local/sbin/gpu-fan` |
| Host | kala: Core i7-11700K, 32 GB RAM, ASUS ROG Strix Z590-E (fitted that day), Pop!_OS 24.04 |
| Driver | NVIDIA 580.159.03 |
| Engine | llama.cpp b13002 (commit e339c7d31), the official Ubuntu Vulkan build, `GGML_VK_DISABLE_INTEGER_DOT_PRODUCT=1` |
| Baseline engine | LM Studio's Vulkan runtime 2.17.0 (llama.cpp 5190c2e), kala's production engine at the time |

Models:

| File | Bytes | SHA-256 | Source |
|---|---|---|---|
| Qwen3.6-35B-A3B-Q4_K_M.gguf | 21,166,757,728 | `4ac6a06bce551257267f49ad2226f8671a22519ccc1a4dde9d5b433d1f2a410d` | huggingface.co/lmstudio-community/Qwen3.6-35B-A3B-GGUF |
| Qwen2.5-14B-Instruct-Q4_K_S.gguf | 8,573,431,936 | `1350a659484c31b4d7123211733cc0deb4ab56e47ca8e2fc04b6a0c3b2e2c999` | huggingface.co/bartowski/Qwen2.5-14B-Instruct-GGUF |
| llama-b13002-bin-ubuntu-vulkan-x64.tar.gz | | `a29daa218a0d97d88371fbac51d4ec51be214bd6a807f77a3d18e497b825b3d1` | github.com/ggml-org/llama.cpp/releases/tag/b13002 |

Both model files match their publishers' hashes. From the model file's own metadata: architecture `qwen35moe`, 40
layers, `full_attention_interval` 4, 2 key-value heads of 256, 256 experts with 8 used per token, native context
262,144.

## What's in this folder

- `scripts/` holds everything exactly as it ran plus the replication helpers:
  - `run_qwen36.sh` is the main window: the 14B's long-context runs, llama-bench with layer and tensor split, then
    Qwen3.6's server with the smoke check, long-context test, speed prompts, BFCL and GSM8K.
  - `run_q36_256k.sh` is the 256,000-token follow-up that the main window's 45-minute guard skipped.
  - `longctx.py` is the long-context test. `python3 -I scripts/longctx.py --self-test` checks it without a server.
  - `run_tasks.py`, `grade.py`, `prepare_bfcl.py`, `prepare_gsm8k.py`, `make_controls.py` and `bfcl_shim/` are the
    same as in the one-card folder `2026-12-05-27b-models-on-one-p100`.
  - `fetch_inputs.sh` downloads the test data from its publishers at pinned versions and checks it.
  - `grade_all.sh` and `summarize_two_cards.py` (both written afterwards) regrade the runs and print every table.
  - `gpu-fan/` is the fan controller with its tests, the simulator it was tuned in, its systemd unit, installer and
    power-limit helper. `kala-load-test.sh` is the two-card heat test I ran before closing the case.
- `data/runs-2026-12-05b/` is the window as it was written on kala: `window.log`, `all.out`, `256k.out`, both
  `gpu.csv` telemetry files, each server's log and properties, `q14.longctx.jsonl`, `q36.longctx.jsonl`,
  `q36.bench.json`, `q36.bench-tensor.json`, `q36.speed.jsonl`, `q36.bfcl.jsonl`, `q36.gsm8k.jsonl` and the smoke check.
- `data/baseline-14b/` holds the 14B's speed, BFCL and GSM8K replies from the one-card window, copied here so this
  folder grades on its own.
- `data/graded/`, `data/controls/`, `data/summary.json` and `data/summary.txt` come from `grade_all.sh`.
- `data/model-metadata.txt` is both model files' header metadata, read with `scripts/gguf_meta.py`. The 14B's file
  gives no head size, which is its 5,120 embedding width over 40 heads, or 128.
- `screenshots/` holds the images on the write-up and `screenshots/source/` the exact text each was rendered from.

## The test

All on December 5, 2026 with kala's everyday llama-server stopped.

- **Speed:** `llama-bench -ngl 99 -fa 1 -sm layer -ts 16/12 -p 512 -n 128 -r 3`, then the same with `-sm tensor`.
- **Server:** `llama-server -ngl 999 -fa on -sm layer -ts 16,12 -c 262144 -ctk f16 -ctv f16 -np 1 -t 8 -b 2048
  -ub 512 --jinja -cram 0`. The script was ready to fall back to an 8-bit cache or 131,072 tokens and didn't need to.
- **Long-context test:** each length gets its own document cut from WikiText-2's training text. 23 records go in:
  five lift-station passphrases at roughly 5, 25, 50, 75 and 95% of the way through the paragraphs, twelve valve
  settings of which three are asked
  about, and three pairs saying which reservoir a crew works at and that reservoir's gate log number. The eleven
  questions follow the document. A code answer counts when the code appears in the reply after normalizing case and
  punctuation, and a valve answer when its first number matches. Values come from seed 20261205 and the
  length, the document is sized with the server's own tokenizer and the whole prompt goes in one request with the
  server's prompt cache off. Reasoning off, temperature 0, seed 1, at most 400 tokens.
- **14B long-context baseline:** its production command line on LM Studio's engine, `--device Vulkan0 -ngl 999
  --jinja -c 32768 --parallel 1 -t 8 -b 1024 -ub 512`, at 8,000 and 31,000 tokens.
- **Tool calling and math:** the same 400 BFCL v4 tasks and 100 GSM8K problems as the one-card folder with the same
  settings, graded by Berkeley's unmodified checker. Its controls passed 400 of 400, 0 of 400 and 80 of 400 as they
  should (corrupted copies change one argument in every call and add a wrong call on the irrelevance tasks).

## Results

Every table below is printed by `scripts/grade_all.sh` and saved in `data/summary.txt` and `data/graded/`.

| Long-context length | Qwen3.6 | single | valve | two-record | read, tok/s | generate, tok/s | time |
|---|---|---|---|---|---|---|---|
| 8,000 | 11/11 | 5/5 | 3/3 | 3/3 | 457.1 | 48.9 | 0.3 min |
| 31,000 | 11/11 | 5/5 | 3/3 | 3/3 | 370.8 | 33.5 | 1.4 min |
| 64,000 | 9/11 | 5/5 | 2/3 | 2/3 | 265.2 | 23.2 | 4.1 min |
| 128,000 | 11/11 | 5/5 | 3/3 | 3/3 | 162.8 | 14.7 | 13.2 min |
| 192,000 | 9/11 | 5/5 | 3/3 | 1/3 | 116.2 | 10.9 | 27.7 min |
| 256,000 | 10/11 | 5/5 | 3/3 | 2/3 | 86.3 | 8.7 | 49.7 min |
| 14B at 8,000 | 9/11 | 5/5 | 3/3 | 1/3 | 221.0 | 23.5 | 0.7 min |
| 14B at 31,000 | 6/11 | 4/5 | 2/3 | 0/3 | 149.3 | 15.6 | 3.6 min |

| BFCL v4 | total | simple | multiple | parallel | parallel multiple | irrelevance | GSM8K |
|---|---|---|---|---|---|---|---|
| Qwen3.6, two cards | 354/400 (85.0 to 91.3) | 73 | 70 | 68 | 72 | 71 | 93 |
| Qwen2.5-14B, one card | 354/400 (85.0 to 91.3) | 76 | 75 | 70 | 75 | 58 | 92 |

Server medians on the tool-calling tasks: Qwen3.6 generated 52.3 tokens a second against the 14B's 29.2.

Telemetry, once a second (busy means utilization of 50% or more):

| Card | Window max | Busy median | Clock | Busy power, mean | 256k run max | Thermal slowdown |
|---|---|---|---|---|---|---|
| 16 GB | 74 °C | 70 °C | 1,328 MHz | 147 W | 78 °C | none |
| 12 GB | 73 °C | 70 °C | 1,328 MHz | 125 W | 76 °C | none |

## How to replicate

1. Download Qwen3.6-35B-A3B Q4_K_M and llama.cpp b13002 and check them against the hashes above. Edit the paths at
   the top of `scripts/run_qwen36.sh` and `scripts/run_q36_256k.sh` to match.
2. Run `scripts/fetch_inputs.sh`. It should end with ten `OK` lines.
3. Run `scripts/run_qwen36.sh` and then `scripts/run_q36_256k.sh`. Both stop a systemd user service called
   `llama-server` first and start it again on exit, which you may need to edit out. `-ts 16,12` matches my two cards.
4. Run `scripts/grade_all.sh data/runs-2026-12-05b data/baseline-14b my-results` to regrade my runs, or point it at
   your own.

To use only the long-context test start any llama-server and run
`python3 -I scripts/longctx.py http://127.0.0.1:8080 scripts/wikitext-2-raw/wiki.train.raw out.jsonl --targets 8000,31000`
after `scripts/fetch_inputs.sh` has downloaded WikiText.

## Limits

One run per length with eleven questions each, which means a single miss moves a score by nine points. Planted
records likely stand out in Wikipedia text more than a fact in a real report would. Reasoning was off throughout. I
compared Qwen3.6 only with the 14B kala already ran. The 256,000-token length ran separately right after the main
window with the same settings. Power and temperature come from the cards' own sensors.

## How it was done

I fitted the second card and the new motherboard, asked what the extra memory could run and chose to switch kala's
everyday model to Qwen3.6 afterwards. Claude Code wrote the long-context test, the fan controller and the harness,
ran the tests and drafted the write-up and this README in my voice. Codex then checked every number against the raw
data and every claim against its source over two rounds. Its reports are in `methods/`; every finding was
reproduced and fixed.

## Sources

- Qwen3.6-35B-A3B GGUF: https://huggingface.co/lmstudio-community/Qwen3.6-35B-A3B-GGUF (base model Qwen/Qwen3.6-35B-A3B)
- llama.cpp b13002: https://github.com/ggml-org/llama.cpp/releases/tag/b13002
- Berkeley Function Calling Leaderboard, gorilla commit 6ea57973:
  https://github.com/ShishirPatil/gorilla/tree/6ea57973c7a6097fd7c5915698c54c17c5b1b6c8/berkeley-function-call-leaderboard
- GSM8K: https://github.com/openai/grade-school-math
- WikiText-2 raw, the copy llama.cpp's CI uses: https://huggingface.co/datasets/ggml-org/ci
- Junk GPU Lab, Qwen 3.8 27B at 67 tok/s on Two $78 Nvidia Tesla P100s: https://youtu.be/JvLUoJYUjDM
