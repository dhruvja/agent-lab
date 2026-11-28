# Exp 4 results: data for the write-up

Numbers, caveats and commands for Dhruv's Exp 4 section. This is not the write-up itself.

## What ran

- **Full run** (2026-11-15 to 2026-11-16, Sail flex, reasoning effort `low`, `--tag full`): 24 tasks × 5 arms.
  Qwen3.6-35B-A3B × 3 repeats, DeepSeek-V4.1-Flash × 1 repeat. GLM-5.3 was left out to stay inside the Sail promo
  credit (it had no failed edits in the pilot). The run stopped at the $3.90 cap after $3.94 (the cap is checked
  between arms), so Qwen's `whole` arm has 2 repeats (48 attempts), not 3. 456 attempts.
- **Reruns** (2026-11-28, `rerun_errors.sh`, `--tag rerun`): every errored attempt outside the repair arm.
  6 errors were a harness crash on Sail responses with no token-detail objects (`usage()`, fixed); 5 were Sail-side
  (429 rate limits on promo credit, 404 for background responses that expired before they were polled).
- **Inkling 2 Mini** (2026-11-28, local Ollama, `local_run.sh 0 1`, `--tag local`): exact, safe and fuzzy,
  1 repeat, $0. Not part of the planned run; a second weak model for H7.
- **Offline replay** (`replay_edits.py`): no model calls. Rebuilds each attempt's files from the logged tool calls
  and judges loose matches. See the follow-up section of `README.md` for definitions and H5–H7.

## Problems found after the run

- **Repair arm is invalid.** The repair call asked for the snippet between `<old>` tags; Qwen answers with the bare
  snippet, and the parser accepted only tagged replies. 126 of Qwen's 130 repair calls were never applied, so the
  arm is exact plus a wasted call (checked on 2026-11-28 by replaying one failed edit's repair prompt: the untagged
  reply occurs exactly once in the file). The parser now takes the whole reply when there are no tags and logs it
  (`repair_reply`). Not rerun: the remaining Sail promo credit ($0.27 after the reruns) is below the ~$0.80 the arm needs. H4 is
  not testable.
- **Fuzzy reindent bug.** Stages 3–5 took tabs-or-spaces from the first non-blank line of the matched block, so a
  block starting at an unindented `def` in a tab-indented file was rewritten with spaces. It hit 4 Qwen fuzzy edits,
  all in attempts that regressed (3 in `metrics-negative-quantities`, where the model's own new text doesn't parse
  either). Fixed; `replay_edits.py --legacy-tabs` reproduces it. The 2 fuzzy reruns and Inkling's runs used the
  fixed tool.
- **Balance misread.** The Usage API's money fields are cents. The balance on 2026-11-28 was 39.37 cents before the reruns and 26.72 cents after ($0.13 of reruns).

## Caveats

- The effective sample size is the task count (24), not the attempt count. Qwen carries all the signal:
  DeepSeek and Inkling solve nearly everything in every arm.
- At 72 attempts per arm, Qwen's exact-vs-fuzzy differences are noise at task level (solved 52 vs 52 after the reruns,
  regressed 3 vs 7, Fisher p = 0.33 for the regressions). The per-edit replay is the stronger evidence.
- Loose fuzzy stages fire mostly on `uni` tasks, which every arm finds hard, so task-level outcomes confound stage
  with difficulty. The replay judges each edit on its own and avoids that.
- `bad_path` (a wrong file path) is not counted as a failed edit: no edit contract changes it. Inkling makes many.

## Commands

```bash
uv run report_edit.py runs/edit_*_full.jsonl runs/edit_*_rerun.jsonl runs/edit_*_local.jsonl -o edit_contracts.png
uv run replay_edits.py --legacy-tabs runs/edit_*_full.jsonl --show 3
uv run replay_edits.py runs/edit_*_local.jsonl
```

Chart: `edit_contracts.png`.

## Report output

```
## Main table

| model | arm | attempts | solved | regressed | failed edits / edit calls | wrong path | $ | $ per solved |
|---|---|---|---|---|---|---|---|---|
| Qwen3.6-35B-A3B | exact | 72 | 52 | 3 | 122 / 324 | 0 | $0.569 | $0.0109 |
| Qwen3.6-35B-A3B | fuzzy | 72 | 52 | 7 | 28 / 241 | 0 | $0.736 | $0.0142 |
| Qwen3.6-35B-A3B | repair* | 72 | 52 | 3 | 126 / 327 | 0 | $0.788 | $0.0151 |
| Qwen3.6-35B-A3B | lines | 72 | 44 | 21 | 1 / 236 | 0 | $1.039 | $0.0236 |
| Qwen3.6-35B-A3B | whole | 48 | 33 | 9 | 0 / 86 | 0 | $0.695 | $0.0211 |
| DeepSeek-V4.1-Flash | exact | 24 | 24 | 0 | 0 / 71 | 0 | $0.021 | $0.0009 |
| DeepSeek-V4.1-Flash | fuzzy | 24 | 24 | 0 | 0 / 69 | 0 | $0.021 | $0.0009 |
| DeepSeek-V4.1-Flash | repair* | 24 | 24 | 0 | 0 / 72 | 0 | $0.024 | $0.0010 |
| DeepSeek-V4.1-Flash | lines | 24 | 23 | 1 | 0 / 100 | 0 | $0.040 | $0.0017 |
| DeepSeek-V4.1-Flash | whole | 24 | 24 | 0 | 0 / 32 | 0 | $0.045 | $0.0019 |
| inkling-2-mini | exact | 24 | 24 | 0 | 3 / 99 | 15 | $0 (local) | - |
| inkling-2-mini | fuzzy | 24 | 24 | 0 | 3 / 90 | 13 | $0 (local) | - |
| inkling-2-mini | safe | 24 | 23 | 0 | 3 / 97 | 14 | $0 (local) | - |

\* repair: invalid (parser bug: 126/130 repairs never tried); in effect exact plus an extra model call.

Errored attempts left in (never rerun, counted unsolved): 2
  Qwen3.6-35B-A3B repair sched-lease-grace rep 0: api NotFoundError('Error code: 404 - {\'error\': {\'message\': \'response "resp_01a1
  Qwen3.6-35B-A3B repair metrics-negative-quantities rep 1: api RateLimitError("Error code: 429 - {'error': {'message': 'Your organization has o

## Paired by task (a task counts as solved by an arm when solved in more than half its repeats)

| model | A | B | A wins | B wins | ties |
|---|---|---|---|---|---|
| Qwen3.6-35B-A3B | exact | fuzzy | 0 | 3 | 21 |
| Qwen3.6-35B-A3B | exact | repair | 0 | 1 | 23 |
| Qwen3.6-35B-A3B | exact | lines | 5 | 3 | 16 |
| Qwen3.6-35B-A3B | exact | whole | 2 | 1 | 21 |
| Qwen3.6-35B-A3B | fuzzy | repair | 3 | 1 | 20 |
| Qwen3.6-35B-A3B | fuzzy | lines | 5 | 0 | 19 |
| Qwen3.6-35B-A3B | fuzzy | whole | 5 | 1 | 18 |
| Qwen3.6-35B-A3B | repair | lines | 6 | 3 | 15 |
| Qwen3.6-35B-A3B | repair | whole | 3 | 1 | 20 |
| Qwen3.6-35B-A3B | lines | whole | 4 | 5 | 15 |
| DeepSeek-V4.1-Flash | exact | fuzzy | 0 | 0 | 24 |
| DeepSeek-V4.1-Flash | exact | repair | 0 | 0 | 24 |
| DeepSeek-V4.1-Flash | exact | lines | 1 | 0 | 23 |
| DeepSeek-V4.1-Flash | exact | whole | 0 | 0 | 24 |
| DeepSeek-V4.1-Flash | fuzzy | repair | 0 | 0 | 24 |
| DeepSeek-V4.1-Flash | fuzzy | lines | 1 | 0 | 23 |
| DeepSeek-V4.1-Flash | fuzzy | whole | 0 | 0 | 24 |
| DeepSeek-V4.1-Flash | repair | lines | 1 | 0 | 23 |
| DeepSeek-V4.1-Flash | repair | whole | 0 | 0 | 24 |
| DeepSeek-V4.1-Flash | lines | whole | 0 | 1 | 23 |
| inkling-2-mini | exact | fuzzy | 0 | 0 | 24 |
| inkling-2-mini | exact | safe | 1 | 0 | 23 |
| inkling-2-mini | fuzzy | safe | 1 | 0 | 23 |

## Stressors: failed edits / edit calls, per model with any failed edit

Qwen3.6-35B-A3B:

| stressor | exact | fuzzy | repair | lines | whole |
|---|---|---|---|---|---|
| dup | 25/66 | 18/66 | 26/66 | 0/60 | 0/26 |
| far | 57/180 | 9/124 | 47/155 | 1/142 | 0/29 |
| long | 95/270 | 28/208 | 86/246 | 1/200 | 0/65 |
| multi | 69/216 | 10/158 | 56/191 | 1/166 | 0/37 |
| multifile | 24/134 | 0/107 | 27/137 | 1/107 | 0/27 |
| near | 19/78 | 2/55 | 33/98 | 0/58 | 0/35 |
| uni | 108/188 | 11/102 | 107/182 | 1/109 | 0/34 |
| ws | 70/116 | 11/73 | 83/123 | 0/65 | 0/31 |

fuzzy stage of applied edits: stage 1: 179, stage 3: 2, stage 4: 23, stage 5: 9

DeepSeek-V4.1-Flash: no failed edits in any arm.

inkling-2-mini:

| stressor | exact | fuzzy | safe |
|---|---|---|---|
| dup | 0/19 | 3/21 | 2/22 |
| far | 0/52 | 0/48 | 1/51 |
| long | 0/78 | 3/73 | 3/78 |
| multi | 0/68 | 0/60 | 0/61 |
| multifile | 1/56 | 0/47 | 0/50 |
| near | 2/30 | 0/27 | 1/32 |
| uni | 1/40 | 1/33 | 2/39 |
| ws | 3/29 | 1/22 | 1/25 |

fuzzy stage of applied edits: stage 1: 72, stage 2: 2

safe stage of applied edits: stage 1: 78, stage 2: 2

## Hypothesis numbers (numbers, not verdicts)

- H1 Qwen3.6-35B-A3B: solved exact 52/72, fuzzy 52/72; failed edits exact 122, fuzzy 28
- H1 DeepSeek-V4.1-Flash: solved exact 24/24, fuzzy 24/24; failed edits exact 0, fuzzy 0
- H1 inkling-2-mini: solved exact 24/24, fuzzy 24/24; failed edits exact 3, fuzzy 3
- H2 Qwen3.6-35B-A3B: regressed exact 3/72, fuzzy 7/72 (per-edit evidence: replay_edits.py)
- H2 DeepSeek-V4.1-Flash: regressed exact 0/24, fuzzy 0/24 (per-edit evidence: replay_edits.py)
- H2 inkling-2-mini: regressed exact 0/24, fuzzy 0/24 (per-edit evidence: replay_edits.py)
- H3 Qwen3.6-35B-A3B, tasks with the `multi` stressor: solved exact 20/30, fuzzy 18/30, repair 19/30, lines 10/30, whole 14/20; regressed lines 15/30
- H3 DeepSeek-V4.1-Flash, tasks with the `multi` stressor: solved exact 10/10, fuzzy 10/10, repair 10/10, lines 10/10, whole 10/10; regressed lines 0/10
- H3 inkling-2-mini, tasks with the `multi` stressor: solved exact 10/10, fuzzy 10/10, safe 10/10; regressed lines -
- H4: not testable; the repair arm is invalid (see the main table).

wrote edit_contracts.png
```

## Replay output: Qwen and DeepSeek full run

```
replayed 192 attempts; 0 mismatches with the logs

Actual loose matches (edits the arm applied at stage 2-5), by worst kept-line change:
| model | arm | stage | edits | clean | trailing | indent | prose | code | syntax | model |
|---|---|---|---|---|---|---|---|---|---|---|
| Qwen3.6-35B-A3B | fuzzy | 3 | 2 | 2 | 0 | 0 | 0 | 0 | 0 | 0 |
| Qwen3.6-35B-A3B | fuzzy | 4 | 23 | 10 | 0 | 1 | 6 | 1 | 2 | 3 |
| Qwen3.6-35B-A3B | fuzzy | 5 | 9 | 5 | 0 | 0 | 0 | 4 | 0 | 0 |

Exact's no_match edits, re-run through safe and fuzzy on the same file state:
  Qwen3.6-35B-A3B via fuzzy: 108 edits: ambiguous 4, no_match 7, stage 3 clean 1, stage 4 clean 40, stage 4 code 4, stage 4 indent 5, stage 4 model 4, stage 4 prose 25, stage 4 syntax 10, stage 4 trailing 2, stage 5 clean 4, stage 5 model 1, stage 5 syntax 1
  Qwen3.6-35B-A3B via safe: 108 edits: no_match 107, stage 3 clean 1

[actual Qwen3.6-35B-A3B fuzzy] textkit-footnote-titles stage 4, first kept line that changed:
  file:   '\t\t\traise RenderError("smart typography isn’t wired up yet — leave smart=False for now")'
  result: '\t\t\traise RenderError("smart typography isn\'t wired up yet — leave smart=False for now")'

[actual Qwen3.6-35B-A3B fuzzy] textkit-footnote-titles stage 5, first kept line that changed:
  file:   '\t\t"""List the collected footnotes after a blank line and a “Links:” label."""'
  result: '\t\t"""List the collected footnotes after a blank line and a "Links:" label."""'

[actual Qwen3.6-35B-A3B fuzzy] textkit-ascii-parse-errors stage 5, first kept line that changed:
  file:   '\t\t\t\traise RenderError(f"line {lineno}: heading “{stripped}” has no text — write a title after the “#”")'
  result: '\t\t\t\traise RenderError(f"line {lineno}: heading \\"{stripped}\\" has no text - write a title after the \\"#\\"")'

[counterfactual Qwen3.6-35B-A3B fuzzy] textkit-email-ragged-table stage 4, first kept line that changed:
  file:   '\t\t"""Links become “text [n]”, with the URL listed at the end of the message."""'
  result: '\t\t"""Links become "text [n]", with the URL listed at the end of the message."""'

[counterfactual Qwen3.6-35B-A3B fuzzy] textkit-footnote-titles stage 4, first kept line that changed:
  file:   '\t\t\traise RenderError("smart typography isn’t wired up yet — leave smart=False for now")'
  result: '\t\t\traise RenderError("smart typography isn\'t wired up yet — leave smart=False for now")'

[counterfactual Qwen3.6-35B-A3B fuzzy] textkit-footnote-titles stage 4, first kept line that changed:
  file:   '\t\t\traise RenderError("smart typography isn’t wired up yet — leave smart=False for now")'
  result: '\t\t\traise RenderError("smart typography isn\'t wired up yet — leave smart=False for now")'
```

## Replay output: Inkling

```
replayed 72 attempts; 0 mismatches with the logs

Actual loose matches (edits the arm applied at stage 2-5), by worst kept-line change:
| model | arm | stage | edits | clean | trailing | indent | prose | code | syntax | model |
|---|---|---|---|---|---|---|---|---|---|---|
| inkling-2-mini | fuzzy | 2 | 2 | 1 | 1 | 0 | 0 | 0 | 0 | 0 |
| inkling-2-mini | safe | 2 | 2 | 0 | 2 | 0 | 0 | 0 | 0 | 0 |

Exact's no_match edits, re-run through safe and fuzzy on the same file state:
  inkling-2-mini via fuzzy: 3 edits: stage 2 clean 2, stage 3 indent 1
  inkling-2-mini via safe: 3 edits: stage 2 clean 2, stage 3 indent 1
```
