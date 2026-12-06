#!/bin/bash
# Downloads the test models and llama.cpp builds for the 2026-12-05 Bonsai/Saluki tests and checks SHA-256.
set -u
M=$HOME/models/eval-2026-12-05; B=$HOME/scratch-models-2026-12-05/bin
mkdir -p "$M" "$B"
get() { # url dest sha256
  local url=$1 dest=$2 sum=$3
  if [ -f "$dest" ] && echo "$sum  $dest" | sha256sum -c --status; then echo "OK (cached) $dest"; return; fi
  curl -sSfL --retry 5 -C - -o "$dest" "$url" || { echo "FAIL download $dest"; return 1; }
  if echo "$sum  $dest" | sha256sum -c --status; then echo "OK $dest"; else echo "FAIL sha256 $dest"; return 1; fi
}
HFB=https://huggingface.co/prism-ml/Ternary-Bonsai-2.5-27B-GGUF/resolve/main
HFS=https://huggingface.co/ConwayResearch/Underdog-Saluki-27B-1.0/resolve/main
get https://github.com/ggml-org/llama.cpp/releases/download/b13002/llama-b13002-bin-ubuntu-vulkan-x64.tar.gz "$B/llama-b13002-vulkan.tar.gz" a29daa218a0d97d88371fbac51d4ec51be214bd6a807f77a3d18e497b825b3d1
get https://github.com/PrismML-Eng/llama.cpp/releases/download/prism-b12220-41c86f7/llama-prism-b12220-41c86f7-bin-ubuntu-vulkan-x64.tar.gz "$B/llama-prism-b12220-vulkan.tar.gz" 63c4f59cd1c6055f49e58488b1d89b5ac0a6f4d9a3cbfa17597d9e6c0a13714b
get $HFB/Ternary-Bonsai-2.5-27B-Q2_0.gguf "$M/Ternary-Bonsai-2.5-27B-Q2_0.gguf" 84496171ca79d4d33fb45612a2afd8303ec494baf916281023b7dc9cb3b3b9fa
get $HFS/Underdog-Saluki-27B-1.0-IQ2-mix.gguf "$M/Underdog-Saluki-27B-1.0-IQ2-mix.gguf" 4a673518b11b1c4445f9b9a9d3c40356f5ba39f6a6260dcb25f3fbfd475d9efb
get $HFB/Ternary-Bonsai-2.5-27B-PQ2_0-mtp.gguf "$M/Ternary-Bonsai-2.5-27B-PQ2_0-mtp.gguf" ededc9fc0a8a6a8dd30914d107b2d2ce7674d789f1d05a1a481f240609aa6c23
get $HFB/Ternary-Bonsai-2.5-27B-PTQ1_0-mtp.gguf "$M/Ternary-Bonsai-2.5-27B-PTQ1_0-mtp.gguf" e0fc5f3d47b9c926d52677d303b19df356a2376614b3e1cb9973865fc04ca431
for t in "$B"/*.tar.gz; do d="${t%.tar.gz}"; mkdir -p "$d"; tar -xzf "$t" -C "$d"; done
ls -la "$M" "$B"; echo DONE
