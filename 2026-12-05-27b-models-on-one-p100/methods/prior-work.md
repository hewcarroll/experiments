# Prior work found after the first draft (checked 2026-12-05)

Short excerpts, quoted for verification. Each source is someone else's work; read it there.

## Junk GPU Lab, "Ternary Bonsai 2.5 27B on One P100: 15 to 29 tok/s at 96K Context" (published 2026-12-02)

https://youtu.be/96BycgypxT4 — from the video's description:

> The card: one Tesla P100 16 GB (2016, Pascal), power cap 175 W, driver 580, CUDA 12.9.
> Speed (200 tokens written, temperature 0, 1 MTP draft):
> - short reply: 40.0 tok/s before, 40.4 after
> - full 96K context (97,483-token prompt): 14.9 before, 29.1 after

The model file named there is the PQ2_0 + MTP file (7.49 GB), the same file as `data/runs/bonsai-pq2_0-prism-mtp1`.
My comparable figure is 18.50 tok/s, the median of eight prompts of up to 512 tokens under Vulkan with one draft token.

## witcheer, rtx-5090-benchmarks, toolcall-v1 (October 2026)

https://huggingface.co/datasets/witcheer/rtx-5090-benchmarks (report: reports/toolcall-v1.md). From its README table
(a frozen BFCL v4 slice, raw mode, BFCL's checkers unchanged, greedy, one run per leg):

| Model | Quant | Single-turn, thinking on | Single-turn, thinking off | Multi-turn /100 |
|---|---|---|---|---|
| Qwen3.8-27B | Q6_K | 88.2 | 86.5 | 81 |
| Underdog-Saluki-27B-1.0 | IQ2-mix | 86.2 | 89.0 | 71 |

Its limits note says the multi-turn test ran with thinking on only.
