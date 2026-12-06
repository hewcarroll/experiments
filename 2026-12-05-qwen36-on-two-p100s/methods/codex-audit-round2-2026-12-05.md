# Codex fact-check, round 2 (2026-12-05)

Same session, resumed: it checked each round-1 fix and every sentence added since. Its five remaining points were fixed
after this report.

**15 findings are fixed; 2 are partly fixed.** Three new interpretations need correction. No files changed.

Below, **Bonsai**, **Saluki**, and **Qwen** mean the three HTML fragments; **R27** and **R36** mean their respective experiment READMEs. Evidence paths beginning `27/` and `36/` refer to those experiment folders.

The remaining findings, most serious first:

1. **ERROR — Saluki: the new conclusion misrepresents witcheer’s results.**

   > “Neither test backs the card's claim that Saluki beats the full model at tool calling.”

   With reasoning **off**, witcheer reports Saluki **89.0% versus Q6_K 86.5%**, with 53 Saluki-only successes versus 32 Q6_K-only successes; exact p = **0.02946**, unadjusted. The report calls this “a similar direction on a different slice and a different reference file.” Its **71 versus 81** multi-turn comparison used reasoning **on**, which the new paragraph omits. Your experiment did not test the full base model. [Source](https://huggingface.co/datasets/witcheer/rtx-5090-benchmarks/blob/main/reports/toolcall-v1.md)

   **Correction:** Report the mixed result: Saluki led the Q6_K reference on single-turn tasks with reasoning off, but trailed it on multi-turn tasks with reasoning on. Neither experiment reproduces the card’s comparison against the unquantized base.

2. **IMPRECISE — Qwen: the PXA comparison does not isolate Vulkan’s cost.**

   > “PXA does compare…”  
   > “Vulkan clearly leaves much of these cards unused…”

   The **139.2/58.398665 = 2.384×** calculation is correct. But PXA specifies “Decode rows are greedy, 512 generated tokens”; your result is llama-bench **tg128**. PXA uses its own model-file formats, and its two-P100 row has no mainline llama.cpp comparator. These are different workloads and implementations, not a controlled backend comparison. [Release notes](https://github.com/poisonxa16/pxa/blob/main/RELEASE-NOTES-v4.0.md); `36/data/runs-2026-12-05b/q36.bench.json`.

   **Correction:** Keep the attributed speed, identify the different benchmark/file setup, and replace the causal conclusion with a reason to test PXA on kala.

3. **IMPRECISE — Bonsai: qualify the CUDA comparisons and conclusion.**

   > “well under half of what Junk GPU Lab got through CUDA”  
   > “Junk GPU Lab's CUDA numbers on the same card are more than twice mine”  
   > “The card itself isn't the limit, then.”

   Against the supplied **40.0 short-reply** result, the arithmetic works: **16.422145/40 = 41.1%**, and **40/18.503597 = 2.162×**. But the first comparison uses your **Q2_0 without drafting** against **PQ2_0 with MTP**. The blanket “numbers” wording also encompasses the reported **29.1 at 96K**, which is only **1.573×** your 18.50. These comparisons do not isolate the reason for your smaller MTP gain. Your evidence: `27/data/runs/bonsai-q2_0-b13002/bench.json` and `bonsai-pq2_0-prism-mtp1/speed.jsonl`. The long-context figure is also corroborated by this [video index](https://aletux.de/source/docs/youtube-channels.md.html).

   **Correction:** Explicitly compare the **40-token/s short reply** with your **18.50-token/s eight-prompt median**, acknowledge the different tests, and hedge the hardware/backend inference.

4. **IMPRECISE — content.json: round-1 finding 1 remains partly unresolved.**

   > “Saluki scored within chance of Bonsai 2.5 and my everyday 14B…”

   `27/data/graded/bfcl-summary.json` supports nonsignificant paired differences, not a finding that the differences were caused by chance.

   **Correction:** “Saluki’s score did not differ significantly from Bonsai 2.5 or my everyday 14B on these 400 tasks.”

5. **MINOR — Bonsai: round-1 finding 14 still has an unqualified occurrence.**

   > “The P100 held its full 1,328 MHz throughout…”

   `27/data/runs/bonsai-q2_0-b13002/gpu.csv` includes **405, 1,189 and 1,316 MHz** samples. All **7,862 samples with utilization ≥50%** were 1,328 MHz.

   **Correction:** Add “under load,” or use the revised “busy median” wording.

Disposition of all 17 original findings:

| # | Status | Current text and verification |
|---|---|---|
| 1 | **PARTLY** | R27: “None of the pairwise differences is statistically significant on this sample.” Correct. Saluki metadata still says “within chance”; see finding 4 above. |
| 2 | **FIXED** | Saluki: “Whether that reflects more of the base model's ability I can't say without measuring the full model.” Correctly limits the perplexity inference. |
| 3 | **FIXED** | Qwen: “its tool-calling and math replies come from the one-card test's standard settings.” Matches the copied baseline replies and the different command lines in `27/scripts/run_config.sh` and `36/scripts/run_qwen36.sh`. Production deployment itself remains unverified below. |
| 4 | **FIXED** | R36: “A code answer counts when the code appears in the reply after normalizing case and punctuation, and a valve answer when its first number matches.” Matches `36/scripts/longctx.py:84–104`. |
| 5 | **FIXED** | Bonsai acknowledges Junk GPU Lab; Saluki says witcheer “already checked Saluki's tool calling in October”; Qwen acknowledges PXA. The cited prior-work omissions are addressed. This does not establish exhaustive novelty. |
| 6 | **FIXED** | R36 command now uses `scripts/wikitext-2-raw/wiki.train.raw`. Matches `scripts/fetch_inputs.sh`’s destination. |
| 7 | **FIXED** | Saluki now runs `scripts/run_all.sh saluki bonsai qwen14b` and supplies all three corresponding tags to `grade_all.sh`. Matches the scripts’ interfaces and output names. |
| 8 | **FIXED** | R27: “the pairs split 3 to 3, 1 to 2 and 3 to 4, all p 1.0.” Matches the saved GSM8K verdicts. |
| 9 | **FIXED** | R27: “one argument changed in every call and a wrong call added on the irrelevance tasks.” Matches `make_controls.py` and the saved controls. There are no zero-argument calls in these positive controls. |
| 10 | **FIXED** | Qwen: “80 °C at most” and “a 50% clock slowdown at 82 °C.” Matches NVIDIA’s table: “GPU maximum operating temperature” **80°C**, “GPU slowdown temperature (50% clock slowdown)” **82°C**. [Specification](https://images.nvidia.com/content/pdf/tesla/NV-tesla-p100-pcie-PB-08248-001-v01.pdf#page=8) |
| 11 | **FIXED** | Qwen: “might help. I haven't tested that.” Correctly identifies the system-prompt suggestion as untested. |
| 12 | **FIXED** | R36: “about twice the generation speed and 68% faster reading.” Recomputed **1.959× generation**, **67.594% faster prompt processing**. Metadata now specifies generation. |
| 13 | **FIXED** | Qwen: “5% to 95% of the way through its paragraphs”; R36 likewise specifies paragraphs. Matches placement in `longctx.py`. |
| 14 | **PARTLY** | Qwen: “roughly 99-minute window” and “Their busy median clock…”; R27 likewise uses “busy median.” These fixes match telemetry. Bonsai’s “throughout” remains; see finding 5. |
| 15 | **FIXED** | Saluki: “median 16.5 tokens a second”; raw median **16.548956750**, correctly rounded. R27 now gives **00:15:56–05:57:10**, matching `logs/window.log`. |
| 16 | **FIXED** | content.json: “Long-context, speed and telemetry tables (text).” Correctly describes `36/data/summary.txt`; tool/math tables reside under `data/graded/`. |
| 17 | **FIXED** | Saluki: “Against the 14B Saluki won 25 and lost 22, the closest pair of the three.” Correct. Bonsai: “My test doesn't reproduce PrismML's benchmark runs or their settings.” Correctly replaces the claim of no benchmark overlap. |

Other new claims verified:

- **witcheer’s date, methodology and quoted scores:** October session; frozen BFCL slice; BFCL checkers; Saluki **89.0% reasoning off**, **71/100 multi-turn**, reference **81/100**. Recomputed multi-turn exact p = **0.0413895**. The numbers are right; the interpretation and omitted reasoning setting need the correction above. [Report](https://huggingface.co/datasets/witcheer/rtx-5090-benchmarks/blob/main/reports/toolcall-v1.md)
- **PXA’s attributed result:** its row explicitly says “Qwen3.6 35B-A3B, two P100, no speculation” and reports **139.2 / 139.2 / 139.3** for prose/code/chat. R36’s attribution is accurate. [Release notes](https://github.com/poisonxa16/pxa/blob/main/RELEASE-NOTES-v4.0.md)
- **Reworded controls, scoring, paragraph placement, rounding and telemetry:** agree with the scripts and saved records identified above. No changed score or table value failed verification.

Could not independently verify:

- **“40 tokens a second … with one draft token.”** YouTube watch and oEmbed access both failed. Your supplied description establishes PQ2_0+MTP, CUDA 12.9 and 40.0, but does **not** specify draft width. Keep “one draft token” only with a saved source excerpt or timestamp; otherwise omit it.
- **Qwen’s subsequent production settings:** the experiment records establish the tested configuration, but do not independently establish what was deployed afterward.
- **Every sentence added since round 1:** the available Git baseline predates these drafts, so it does not provide an exact round-1-to-round-2 diff. I checked the current six documents, all 17 recorded findings, and the identifiable additions.