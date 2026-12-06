# Prior work found after the first draft (checked 2026-12-05)

## PXA 4.0 release notes

https://github.com/poisonxa16/pxa/blob/main/RELEASE-NOTES-v4.0.md — PXA is an inference engine for Tesla P100 and V100
cards. Its speed table includes (prose / code / chat, tokens a second; its decode rows are greedy with 512 generated
tokens, on PXA's own model files):

> | Qwen3.6 35B-A3B, two P100, tensor split, MTP | 89.9 / 110.8 / 81.5 | - | 159.1 / 186.6 / 153.2 | ...
> | Qwen3.6 35B-A3B, two P100, no speculation | 73.5 / 73.7 / 73.6 | - | 139.2 / 139.2 / 139.3 | ...

My comparable figure is llama-bench's tg128 of 58.40 with stock llama.cpp b13002 under Vulkan, so the two are not a
controlled comparison.

## Junk GPU Lab, "Qwen 3.8 27B at 67 tok/s on Two $78 Nvidia Tesla P100s"

https://youtu.be/JvLUoJYUjDM — a dense 27B model through CUDA with speculative decoding; a different model and stack.
