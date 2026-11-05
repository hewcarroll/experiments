#!/bin/bash
# Make ~/scratch-p100-2026-11-04 from the 10-29 scripts, changing only the output folder.
set -eu
OLD="$HOME/scratch-p100-2026-10-29"; D="$HOME/scratch-p100-2026-11-04"
mkdir -p "$D"
cp "$OLD"/{loadtest.py,chatload.py,nvml_probe.py,workloads-14b.json,workloads-14b-short.json,workloads-collective.json,workloads-freewrite.json} "$D/"
for s in run_live14b.sh run_flags.sh run_layer2.sh run_14b_window.sh; do
  sed 's#^D="$HOME/scratch-p100-2026-10-29"#D="$HOME/scratch-p100-2026-11-04"#' "$OLD/$s" > "$D/$s"
done
ln -sfn "$OLD/b11988" "$D/b11988"
grep -H '^D=' "$D"/run_*.sh
