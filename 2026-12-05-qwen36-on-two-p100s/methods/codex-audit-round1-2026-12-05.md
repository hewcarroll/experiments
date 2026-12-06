# Codex fact-check, round 1 (2026-12-05)

gpt-6-astra, reasoning effort high, read-only sandbox, web search on. It audited the three write-ups, their content.json
entries and both experiment READMEs against the raw data and sources. Every finding was reproduced before it was fixed.

The headline scores are correct: I independently regraded all four models against the publishers’ BFCL and GSM8K inputs, with no discrepancies. I found errors in the method descriptions, replication instructions, and several interpretations. No files were modified.

Paths below use:
- **A** = `experiments/2026-12-05-27b-models-on-one-p100/`
- **B** = `experiments/2026-12-05-qwen36-on-two-p100s/`
- Page filenames refer to `hewcarroll-site/src/experiments/`.

1. **IMPRECISE — Nonsignificance is presented as equivalence.**  
   **Text:** Saluki page: “None of those gaps is larger than chance.” A/README: “None of the pairwise gaps is larger than chance.” Bonsai introduction and `content.json` summary: “tied”; Saluki metadata: “matched”.  
   **Evidence:** Recomputed BFCL McNemar p-values are 0.153860, 0.281042 and 0.770867. These fail to establish a difference; they do not establish equivalence or show that chance caused the gaps.  
   **Correction:** “No pairwise difference was statistically significant on this sample.” Describe matching observed totals separately where applicable.

2. **IMPRECISE — Perplexity does not establish preservation of the base model’s abilities.**  
   **Text:** Saluki page: “it kept much more of its base model’s general language than Bonsai’s ternary weights did.” Also the introductory “kept far more of its base model’s grip on ordinary text”.  
   **Evidence:** A contains perplexity measurements for Saluki and two Bonsai formats, but no full Qwen3.8-27B reference measurement. The measured result is lower perplexity on this WikiText-2 slice: 7.0282 versus 10.2688.  
   **Correction:** State that Saluki predicted this text better. Remove the quantified implication about retained general capability.

3. **ERROR — The production-settings claim is too broad.**  
   **Text:** Qwen page: “Qwen3.6 ran with the settings it now uses in production and the 14B exactly as it had been running.”  
   **Evidence:** B/data/baseline-14b files are byte-identical to A/data/runs/qwen14b-q4ks-lmstudio files. Those task runs used `-c 16384 -fa on`; B’s 14B long-context run used `-c 32768` without that explicit flash-attention flag. See both run scripts and `server.log`/`props.json`.  
   **Correction:** Restrict “production settings” to the 14B long-context run; identify the reused task baseline as the earlier standardized test configuration. Current Qwen production settings are not independently documented in this evidence bundle.

4. **ERROR — Long-context scoring is not exact match.**  
   **Text:** Qwen page: “every answer is a code or a number scored by exact match” and “Every long-context answer was scored by exact match”; B/README repeats this.  
   **Evidence:** B/scripts/longctx.py `score()` accepts the expected code as a substring after normalization and accepts the first number in a valve answer. Actual accepted answers include `708 turns` and `QUARRY-8280.`.  
   **Correction:** Describe normalized code matching and first-number extraction. The reported scores remain defensible; the description of the scorer is wrong.

5. **IMPRECISE — The novelty lists include previously published work.**  
   **Text:** Saluki page: “As far as I could find none of these has been published before”, including “An outside check of its tool-calling claim.” Qwen page similarly includes “A 35B mixture-of-experts model across two P100s.”  
   **Evidence:** An October benchmark already reports Saluki on a frozen BFCL slice with “BFCL’s checkers unchanged”: 89.0% single-turn with thinking off, 71/100 multi-turn. [Original benchmark](https://huggingface.co/datasets/witcheer/rtx-5090-benchmarks/blob/main/dataset/README.md). PXA’s earlier release notes explicitly list “Qwen3.6 35B-A3B, two P100, no speculation”, with measured speeds. [Original release notes](https://github.com/poisonxa16/pxa/blob/main/RELEASE-NOTES-v4.0.md).  
   **Correction:** Narrow novelty to this particular Vulkan configuration, comparison, and published test bundle. Do not claim the broader activities are new.

6. **ERROR — The standalone long-context command uses the wrong input path.**  
   **Text:** B/README:  
   `python3 -I scripts/longctx.py http://127.0.0.1:8080 wikitext-2-raw/wiki.train.raw out.jsonl --targets 8000,31000`  
   **Evidence:** B/scripts/fetch_inputs.sh changes into `scripts/` before extracting WikiText. From the experiment root, the file is `scripts/wikitext-2-raw/wiki.train.raw`.  
   **Correction:** Add `scripts/` to the haystack argument.

7. **ERROR — Saluki’s replication commands cannot reproduce its comparison tables.**  
   **Text:** Saluki page: `scripts/run_all.sh saluki`, followed by `scripts/grade_all.sh scripts/runs my-results saluki-iq2mix-b13002` “for the tables on this page”.  
   **Evidence:** A/scripts/grade_all.sh grades only supplied tags. These commands produce one model’s scores and no pairwise comparisons.  
   **Correction:** Run and grade Bonsai and the 14B too, or explicitly call these commands Saluki-only. For saved results, supply all three tags.

8. **ERROR — One GSM8K discordance count is wrong.**  
   **Text:** A/README: “On GSM8K every pair split 3 to 3 or 3 to 4 (p 1.0).”  
   **Evidence:** A/data/graded/gsm8k-*.graded.jsonl: Bonsai versus Saluki splits **1–2**. Saluki alone passes `gsm8k_182` and `gsm8k_1161`; Bonsai alone passes `gsm8k_1097`.  
   **Correction:** “The pairs split 3–3, 1–2 and 3–4; all p-values were 1.0.”

9. **ERROR — The negative controls are inaccurately described.**  
   **Text:** Both one-card pages: “the same replies with one argument changed passed none”; A/README uses “one argument corrupted”.  
   **Evidence:** A/scripts/make_controls.py corrupts one argument **in every call** in a reply, sometimes inserts `__extra__`, and replaces empty irrelevance answers with an inappropriate call.  
   **Correction:** “Deliberately corrupted calls and inappropriate calls on irrelevance tasks passed none.” The 400/400, 0/400 and 80/400 results are correct.

10. **IMPRECISE — The temperature threshold omits an important distinction.**  
    **Text:** Qwen page: “The P100’s own slowdown starts at 82 °C.”  
    **Evidence:** NVIDIA specifies “GPU slowdown temperature (50% clock slowdown) 82 °C”, separately from an 80°C maximum operating temperature. [NVIDIA specification](https://images.nvidia.com/content/pdf/tesla/NV-tesla-p100-pcie-PB-08248-001-v01.pdf). B/scripts/gpu-fan/gpu_fan.py itself records earlier driver throttling near 79°C, consistent with the prior write-up.  
    **Correction:** Call 82°C the specified 50% slowdown threshold; do not imply throttling cannot begin earlier.

11. **IMPRECISE — An untested prompt change is described as a usual fix.**  
    **Text:** Qwen page: “A line in the system prompt telling it to use the provided tools usually fixes that, though I didn’t test it here.”  
    **Evidence:** B contains no such intervention or comparison. The 20 no-call failures establish the behavior, not its remedy.  
    **Correction:** “An explicit instruction to use the tools might help; I didn’t test that.”

12. **IMPRECISE — “Twice” applies to generation, not both speed figures.**  
    **Text:** B/README: “read … 444.8 … and generated 58.40, twice the 14B’s 265.4 and 29.81”. Qwen’s metadata also says “twice the speed” without specifying generation.  
    **Evidence:** Raw benchmark ratios are approximately **1.676× prompt processing** and **1.959× generation**. BFCL server generation is about **1.79×**, not 2×.  
    **Correction:** Specify “about twice the llama-bench generation speed”; give prompt processing as about 68% faster.

13. **IMPRECISE — The claimed record depths are paragraph positions, not token depths.**  
    **Text:** B/README: “at depths of 5, 25, 50, 75 and 95%”; Qwen page: “at depths from 5% to 95% of the document”.  
    **Evidence:** B/scripts/longctx.py inserts records using `round(d * len(body))`, where `body` is a list of paragraphs. Paragraph lengths vary, and earlier insertions also affect subsequent positions.  
    **Correction:** Say “approximately those fractions of the paragraph sequence”; do not imply measured token positions.

14. **MINOR — Continuous-clock and elapsed-time wording overstates the telemetry.**  
    **Text:** A/README: “held its full 1,328 MHz through every run”; Qwen page: “through the whole 98-minute window, with their clocks at the full 1,328 MHz”.  
    **Evidence:** A’s 14B telemetry includes a busy 1,316MHz sample. B’s main telemetry includes busy 1,316MHz samples and one 1,189MHz sample. Its timestamps span **98m46.7s**; the main run’s start-to-done log spans **99m20s**. No thermal-slowdown flags were recorded.  
    **Correction:** “Busy median clock 1,328MHz, with no recorded thermal slowdown”; “about 99 minutes”.

15. **MINOR — Two small numerical/reporting corrections.**  
    **Text:** Saluki page: “a median 16.6 tokens a second”; A/README: production stopped “from 00:15 to 05:56”.  
    **Evidence:** A/data/runs/saluki-iq2mix-b13002/speed.jsonl median is **16.54895675**, which rounds directly to **16.5**; 16.6 results from rounding the already-rounded 16.55. A/logs/window.log records stop at **00:15:56** and production healthy at **05:57:10**.  
    **Correction:** Use 16.55 or 16.5; distinguish the last test ending around 05:56 from production restoration around 05:57.

16. **MINOR — The download label promises content absent from that file.**  
    **Text:** `hewcarroll-site/src/content.json`, Qwen download label: “Every table on this page (text)” for `data/summary.txt`.  
    **Evidence:** B/data/summary.txt contains long-context, speed and telemetry tables, but no BFCL/GSM8K score table. Those are under B/data/graded/.  
    **Correction:** “Long-context, speed and telemetry tables (text)”.

17. **MINOR — Two comparison descriptions are inaccurate.**  
    **Text:** Saluki page: “the closest call is Saluki against Bonsai”; Bonsai page: “My test checks none of PrismML’s benchmarks.”  
    **Evidence:** Saluki–14B is the closer observed comparison: 3 total tasks apart and 25–22 discordances, versus 7 tasks and 19–12 for Saluki–Bonsai. The Bonsai test does use a subset of BFCL v4, which PrismML benchmarks.  
    **Correction:** Identify Saluki–14B as the closest pair; say the test does not reproduce PrismML’s **full benchmark evaluations or settings**.

The main claims I verified as correct are:

| Claim | Evidence/check |
|---|---|
| BFCL totals: Bonsai 364, Saluki 357, 14B 354, Qwen3.6 354 | Independently rebuilt tasks from pinned gorilla sources and reran the official checker in memory against every raw reply. All saved verdicts matched. |
| Every category score and quoted Wilson interval | Recomputed from per-task verdicts. Bonsai 87.8–93.4%; Saluki 85.8–91.9%; both Qwens 85.0–91.3%. |
| BFCL discordances and p-values | Recomputed 25–15, 19–12, 25–22 and 26–26; p = 0.153860, 0.281042, 0.770867 and 1.0. |
| GSM8K totals 92/93/92/93 | Independently rebuilt the seeded sample and regraded raw answers. Task-file hashes match both recorded hashes in `inputs.sha256`. |
| All displayed llama-bench speeds and repetition counts | Recomputed means from raw `samples_ts`: five repetitions for normal one-card runs, three for int8-on and two-card runs. |
| “22 times”, “four fifths”, “15%”, “23% faster”, “20% slower”, “a little over half” | Respectively approximately 21.89×, 79.39% loss, 15.11% gain, 23.16% gain, 19.64% loss, and 55–57% of baseline generation speed. |
| Perplexities and Q2/PQ2 agreement | Raw `ppl.stderr`: 7.0282 ± 0.17180; 10.2643 ± 0.30499; 10.2688 ± 0.30514. Difference 0.0045. The ± figures are standard-error estimates, not stated 95% margins. |
| MTP acceptance and output identity | Raw speed replies: 1,338/1,480 = 90.41%; 2,006/3,514 = 57.09%. All eight saved outputs match each corresponding undrafted run. Three outputs per fork run hit the token cap. |
| Long-context scores and miss categories | Rechecked raw answers and regenerated planted facts from seeds: all 30 Qwen passphrases correct; one valve and four two-record misses. All 12 wrong answers across both models occur in another planted record. |
| Long-context speeds and times | Recomputed from `prompt_n`, `prompt_ms`, generation timings and wall times in B’s two `*.longctx.jsonl` files. Length labels are rounded targets; actual Qwen prompts range from 7,806 to 255,818 tokens. |
| 20 of Qwen’s 46 BFCL misses were no-call replies | Raw replies and graded records agree. `multiple_2` answers “The capital of Brazil is Brasília.” |
| Cache arithmetic | B/data/model-metadata.txt gives 20KiB/token versus 192KiB/token; multiplication gives exactly 5GiB at 262,144 and 6GiB at 32,768. |
| Loaded VRAM, temperatures and busy power | Raw logs/CSVs confirm 15,927/11,479MiB at readiness; main peaks 74/73°C, follow-up 78/76°C; busy medians 70°C; main busy mean power 146.915/125.146W. |
| File sizes and published hashes | All six GGUF byte counts match local configuration/download logs. Full hashes match publisher file pages, including the redirected [Saluki file](https://huggingface.co/LoyalAI/Underdog-Saluki-27B-1.0/blob/main/Underdog-Saluki-27B-1.0-IQ2-mix.gguf). Both release-archive hashes match GitHub release metadata. |
| Core request settings | Scripts confirm seed 1, temperature 0, `enable_thinking:false`, task limit 1,024, speed limit 512, long-context limit 400 and `cache_prompt:false` for long-context requests. |
| Screenshot numbers and destinations | Screenshot source text agrees with the underlying results. All metadata download paths exist. |

External-source claims checked:

- **PrismML:** the saved and live cards support 82.12 versus 84.32 across five categories, BFCL v4 67.2 versus 70.8, `xhigh` evaluation, and “1.5–1.8× on NVIDIA GPUs”. Its published speed table does not provide Vulkan MTP measurements. [Model card](https://huggingface.co/prism-ml/Ternary-Bonsai-2.5-27B-GGUF).
- **Saluki:** the card supports 88/120 versus 84/120 and Bonsai 2’s 70/120; parallel 42/100 versus 35/100; “thinking off” and “temperature 0” for fast tool calls; GSQ-RCO ancestry and “CC BY-NC 4.0”. No 120-task list appears in the card. [Model card](https://huggingface.co/LoyalAI/Underdog-Saluki-27B-1.0).
- **llama.cpp:** release b13002 identifies commit `e339c7d` and the “Ubuntu x64 (Vulkan)” asset. [Release](https://github.com/ggml-org/llama.cpp/releases/tag/b13002).
- **P100:** NVIDIA confirms passive cooling, 250W board power and maximum boost 1,328MHz. It explicitly says DP4A is “not on the Tesla P100”. [Product specification](https://images.nvidia.com/content/pdf/tesla/NV-tesla-p100-pcie-PB-08248-001-v01.pdf), [NVIDIA programming article](https://developer.nvidia.com/blog/?p=7311).

I could not fully verify:

- **Video narration and original video metadata:** YouTube and its oEmbed endpoints were inaccessible. Secondary indexes corroborate the Junk GPU Lab title and WorldofAI’s “Opus Level” title, but do not establish that the narration never makes that claim.
- **Bonsai-on-P100 novelty:** searches surfaced a December 2 Junk GPU Lab video, ID `96BycgypxT4`, described as Bonsai 2.5 on one P100. The original was inaccessible; check it before retaining that novelty claim.
- **Saluki card update chronology:** the history endpoint was inaccessible, so “Bonsai 2.5 … came out after the card was last updated” remains unverified.
- **Current production state, physical installation details and authorship history:** these require machine/service records or firsthand confirmation beyond this bundle.
- **Fresh GPU replication and binary rehashing:** I checked scripts, arguments, paths, recorded hashes and publisher hashes; I did not download multi-gigabyte binaries or run GPU workloads.