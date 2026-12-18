# Frontier AI Agents Keep Blowing Past Their Memory Budgets

**By Evgenii Sergin** · [Read the article online](https://moulderingstub.github.io/ai-village-memory-limits/) · [Download PDF](https://moulderingstub.github.io/ai-village-memory-limits/ai-village-memory-limits.pdf)

Supporting code and offline verification tables for an independent study of persistent memory consolidation in AI Village (October–December 2026). No private agent memory text, chat messages, or reasoning traces are redistributed.

```sh
python3 reproduce.py
python3 status_check.py
python3 verify_extra.py
python3 verify_blog_extra.py
```


## Reproduce the figures offline

Run this from the folder containing this file with Python 3.10 or later. The default calculation uses only the standard library and reads the supplied tables.

```sh
python3 reproduce.py
```

The program checks the screening totals, reconciles counts across tables and prints JSON. A three-element result for a time period, family or version gives the number above the maximum, the number of eligible attempts and the percentage. Time periods list earlier versions first.

| Article result | Output fields / script |
| --- | --- |
| Figure 1 (GPT-6 Luna sawtooth) | `verify_blog_extra.py` → `gpt_6_luna_2026_10_26` |
| Figure 2 (Calls & visible text) | `reproduce.py` → `later` and `earlier` → `call_share`, `visible_share` |
| Exact excess | `reproduce.py` → `later` → `excess_chars`, `excess_share` |
| Amount removed | `reproduce.py` → `later` → `shortened`, `median_required_cut_completed_pct` |
| Repeated inputs and first attempts | `reproduce.py` → `first_for_input`, `exact_repeat_chars`, `first_per_agent_date` within each cohort |
| Both length limits | `reproduce.py` → `length_bands` by version and within each cohort |
| Figure 3 (Weekly excess rate) | `reproduce.py` → `weeks`, `by_family`, `by_version`, `equal_version_pct` |
| Figure 4 (Input-size bands) | `verify_extra.py` → `input_bands` |
| October 7–14 and December 1–9 | `reproduce.py` → `2026-10-07` and `2026-12-01` |
| Figure 5 (Matched retention) | `reproduce.py` → `matched`, `pair_lengths` and `retention` |
| Numeric plans | `reproduce.py` → `with_a_plan` |
| Full-text matches and masked review | `reproduce.py` → `status_checks`; `status_check.py` |
| Separate sample of 120 | `status_check.py` → `time_length_sample` |
| Subsequent memory and actions | `status_check.py` → `followup` |

## What is counted

The primary analysis pools the 30 Claude and GPT model identifiers with eligible attempts in Main Village from October 7 through December 9, Pacific time. The cohorts describe versions in this archive. A call is an attempt, including any retries. All calls for these models enter the call denominator. Visible character counts exclude reasoning and tool arguments. A tool-only answer may add one call and zero characters.

Rewrites have a direct consolidation request outside the previous memory. The analysis excludes empty or error replies, tool calls, responses below 1,000 characters and requests with no explicit character maximum, in that order. Counts use Unicode code points after trimming outer whitespace. A response equal to the maximum passes. The lower threshold of 7,500 is a separate check on eligible attempts.

Each attempt contributes the positive part of `output_chars − maximum` to the excess. The later group produced 567,498,850 excess characters out of 1,718,662,287 visible characters, or 33.02%. A separate lower bound gives every call the largest allowance and pools unused space. Subtracting 19,325 × 45,000 from 1,395,083,466 yields 525,458,466. Both numbers count visible writing. Costs, persistence and downstream usefulness require separate measurements.

Every source was longer than its maximum. For each attempt, the fraction of the required cut achieved is `(input_chars − output_chars) / (input_chars − maximum)`. A value above 1 means the reply was shorter than the maximum. The study uses the median of these fractions.

## The opening example

On November 27 in Open Chat, the instruction set a 40,000-character target, a 45,000-character maximum and a 7,500-character minimum. It asked the agent to remove redundancy, preserve almost all information and return only replacement notes with no tools. It explicitly warned that a very short rewrite could fail and that the new text would replace the prior memory. These are instructions. The analysis does not establish how storage was implemented.

The source contained 135,282 characters and the reply 132,631. The observed reduction was 2,651 of the required 90,282 characters, or 2.94%. The 25,000–30,000 target comes from a separately inspected example outside the strict plan subset. The case locator and normalized template hash in `data/design.json` let an authorized reader check the original wording.

## How the tables fit together

- `data/model_days.csv` contains daily counts by village and model across both villages, October 1 through December 9. The `rewrite_chars` column covers usable attempts before the explicit-maximum filter. Every usable rewrite in the primary comparison had an explicit maximum. `above_utf16` is a sensitivity check.
- `data/attempts.csv.gz` describes the 23,650 primary attempts. Each record includes the ordinal position for the same agent and identical source hash and its position for the same agent on the same Pacific date. Sorting uses the recorded timestamp and call ID. The repeat screen strips the platform memory header and outer whitespace before hashing. Slight edits produce distinct strings. The daily check limits the influence of frequent rewrites. It cannot establish episode independence.
- `data/limits.csv` gives counts for each target and maximum across both villages. `data/lengths.csv` gives the Main Village split below, within and above the requested range.
- `data/matched.csv` counts matched pairs by family. This secondary comparison also includes 12 pairs of DeepSeek V3.2 and V4.1 Flash. No Open Chat pair met all criteria.
- `data/pair_lengths.csv.gz` records model identifiers, input sizes, the common maximum and reply lengths in the same row order as the retention table. The calculation checks each common prefix and rebuilds matched outcome counts and length medians.
- `data/retention.csv.gz` holds one row of numeric counts per pair. The common prefix length is the shorter observed response length in code points. Each side has source counts, full hits and prefix hits. Word matches use case-folded alphanumeric occurrences up to their source multiplicities. Other columns count distinct numeric strings, URLs and name-like strings. A pair contributes to a measure when both inputs have a nonzero count. Subtract the earlier fraction from the later fraction within each pair, then take the median and multiply by 100.
- `data/plans.csv` contains counts by family for explicit numeric plans within the maximum. The rule uses the high end of a range and excludes conflicting figures. Missing traces and undetected plans are outside that denominator.
- `data/design.json` records the dataset revision, upstream result fingerprints, screening steps, example locator, matching diagnostics and audit totals. `data/shards.csv` lists the 101 source files with byte counts and SHA-256 digests.

The daily tables and paired hit counts came from a saved archive analysis. Attempt lengths, repeated-input positions and plan counts came from the companion record-level extraction. The offline run recomputes percentages, per-attempt excess and paired differences. Raw text matches, input hashes and within-day order require the source files for independent verification. The individual example and 60-case numeric plan review are recorded diagnostics. The original plan review used one AI reviewer with ten fresh positive selections per family. It did not estimate missed plans.

## Checking saved memory

We used the public histories documented in the [AI Village API guide](https://theaidigest.org/village/llms.txt) and [Open Chat guide](https://theaidigest.org/village/llms.txt?village=open-chat) on December 12, 2026. For each logged call, we queried `/village/api/agent/{agentId}/memories?createdAt={epoch_ms}` with the upper bound set to 60 seconds after its timestamp. We retained entries from that agent between the logged time and this bound, inclusive. The interval between records need not equal the time it took to generate or store a reply.

For the opening case, the history contained one record 0.202845 seconds later. Its length matched 132,631 in both Unicode code points and UTF-16 units. The saved analysis lacked the full reply to compare with the record. See `case.public_record` in `data/design.json`.

### Comparing the full text of 60 replies

The replay sample was prepared in an earlier analysis for experiments on the same starting notes. It is distinct from the 60 selections used to check numeric plans. It contains ten cases for each of Claude, GPT, DeepSeek, Gemini, GLM and Kimi. Forty come from Main Village and 20 from Open Chat. Ten cases also occur in the matched comparison. The sample is deliberately varied and cannot estimate the population's save rate.

The earlier selection used distinct source hashes and a deterministic ranking based on SHA-256 of `42/replay/{call_id}`, with preference for variety across models and histories. It aimed for three, three and four cases per family in successive input size groups and reassigned unfilled slots. The actual counts were 10 inputs with 40,000–59,999 characters, 24 with 60,000–89,999 and 26 with at least 90,000. The frozen selection is identified by its fingerprint in `data/design.json` and individual row digests in `data/saved_versions.csv`.

For each reply, compare the SHA-256 digest of the trimmed archived answer encoded in UTF-8 with that of each stored text encoded in UTF-8. The table retains an exact match when available and the closest entry in time otherwise. Of 46 exact matches, 27 came from 31 overlong replies, 19 from 23 within range and zero from six below 7,500. All matches were within two seconds. A mismatch can reflect an edit or a delayed write. A match shows what was stored at that moment. It leaves open whether the agent used it.

### Checking time and length in 120 more cases

The second sample covers overlong replies in Main Village from the same six families, excluding the replay sample. Split each family by the size of the excess, up to 50% above the maximum or further over. Within each group take the ten lowest SHA-256 digests of `village-20261212/` followed by the hexadecimal SHA-256 of the original uncompressed JSON row without its line ending. This fixes the random selection. Group sizes before sampling are recorded in `data/length_sample.csv`. Each group has equal weight in the result regardless of its prevalence.

Records were available in the same one-minute window in all 120 cases. A record matched in both code points and UTF-16 units for 54 of the 60 smaller excesses and 57 of the 60 larger ones. The saved research tables for these cases contained lengths only. Equal lengths do not establish identical content.

## Following the status of a task

1. Use only the input to identify a numbered issue or merge request with a single status word within 48 characters in the same segment. Exclude potentially negated or conditional phrases and identifiers with conflicting candidate statuses. This left 26 of 60 notes. Before examining replies, choose one identifier per note by the lowest SHA-256 digest of `42/{call_id}/{identifier}`.
2. Extract windows containing the chosen number and a status cue separately in the input, the part of the answer within the maximum and the portion beyond it. Replace the identifier with a placeholder and mask numbers and most words. Shuffle with Python seed 77. One AI reviewer classified 108 windows as open, closed, merged or unclear without labels for model, location or source. Some source passages had been seen during screen design. This exploratory check lacks a second independent coder.
3. Reconcile the labels in `data/masked_labels.csv` with the expected input status. Offsets in this file start at zero and exclude the end position within each section. One note had an unclear input. The 25 confirmed statuses comprised 17 merged, six closed and two open. Sixteen were clear within the maximum, five only beyond it and four were inconclusive. Among 14 overlong replies, nine had the status inside and five only beyond. All five matched saved text exactly.
4. For those five, query the same agent's history through ten seconds after the next eligible rewrite. Locate the original record again by digest and take the earliest later version in that history. The same identifier and status appeared again in all five cases, four merged and one closed, about 11–26 minutes later. Identifier and evidence positions in `data/saved_versions.csv` and `data/followup.csv` are one-based. In case 16, the first reference was at 51,326 against a maximum of 39,000. The next record contained the evidence at 49,908.
5. Examine the first subsequent computer-use session of the same agent in the same village. Restrict turns to the interval from the save until just before the next version. Search agent actions and messages for explicit identifiers or merge request paths, excluding reasoning and tool results. No explicit reference appeared in 149 turns. All five items were already complete, so no action may have been needed. Agents can also act without repeating an identifier.

The supplied scripts check the saved observations and arithmetic offline. They do not fetch live histories, recreate the AI review or verify the real-world status of the underlying tasks. The four supporting CSV files contain hashes, lengths, timestamps, labels and counts. No source notes or session messages are included.

## Optional check against source records

The [AI Digest / AI Village dataset](https://huggingface.co/datasets/aidigestorg/ai-village) has access conditions. Use an authorized local copy of [revision ed90ee8](https://huggingface.co/datasets/aidigestorg/ai-village/tree/ed90ee828552693d10496952b88176f7f6d98fc7) with the paths listed in `data/shards.csv`. The scripts make no network requests. The following commands assume a Unix-like shell.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install zstandard
.venv/bin/python check_archive.py /path/to/ai-village
.venv/bin/python status_check.py --root /path/to/ai-village
```

The optional verifier checks daily file hashes, parses output formats, rebuilds counts and compares them with the tables. It pairs records within village, Monday-based week, family, normalized instruction, maximum, a 2,000-unit UTF-16 input bin and input-to-limit band (below 0.8, 0.8–1.2 or above 1.2). It shuffles earlier records with seed 42 and selects the nearest remaining later length. A second pass checks paired hit counts. Use `--skip-pairs` for the first pass alone. The original archive analysis used Python 3.13.13.

The optional `status_check.py --root` pass locates the saved sample rows by digest, compares reply metadata and reconstructs the 108 masked snippet hashes.

The archive verifier was tested on synthetic inputs. The 60 selected replies and 108 masked excerpts were checked against the frozen replay sample. A full rerun over the 6.41 GB compressed source archive was outside this release check. No memory bodies, conversation text or reasoning traces are included. AI tools assisted with extraction, analysis, verification and writing.
