# Exp 4 pilot

Six tasks covering every stressor × 5 arms × 3 models × 1 repeat, effort `low`. The first pass
(`runs/edit_20261114-224045_*_pilot.jsonl`) hit Sail's promo-credit rate limit on 77 of 90 attempts.
Those 77 were rerun with the request throttle (`--rpm 30 --workers 4 --rerun-from`, files
`runs/edit_*_pilot-rerun.jsonl`). API-failed rows are excluded from every table below and were never scored.

## Pilot data

90 scored attempts over 6 tasks (77 API failures excluded), total spend $0.586.

### Solved and cost by model × arm

| model | arm | solved | regressed | edit fails / calls | $ / attempt | out tok / attempt |
|---|---|---|---|---|---|---|
| Qwen3.6-35B-A3B | exact | 4/6 | 0 | 10/33 | $0.00909 | 16154 |
| Qwen3.6-35B-A3B | fuzzy | 5/6 | 0 | 1/22 | $0.00592 | 10886 |
| Qwen3.6-35B-A3B | repair | 4/6 | 1 | 15/30 | $0.01148 | 21347 |
| Qwen3.6-35B-A3B | lines | 4/6 | 2 | 0/22 | $0.01641 | 31771 |
| Qwen3.6-35B-A3B | whole | 3/6 | 0 | 0/9 | $0.00450 | 6917 |
| DeepSeek-V4.1-Flash | exact | 6/6 | 0 | 0/16 | $0.00069 | 1454 |
| DeepSeek-V4.1-Flash | fuzzy | 6/6 | 0 | 0/16 | $0.00061 | 1310 |
| DeepSeek-V4.1-Flash | repair | 6/6 | 0 | 0/16 | $0.00072 | 1572 |
| DeepSeek-V4.1-Flash | lines | 6/6 | 0 | 0/24 | $0.00177 | 3286 |
| DeepSeek-V4.1-Flash | whole | 6/6 | 0 | 0/8 | $0.00164 | 5897 |
| GLM-5.3 | exact | 6/6 | 0 | 0/17 | $0.00470 | 825 |
| GLM-5.3 | fuzzy | 5/6 | 0 | 0/16 | $0.00475 | 675 |
| GLM-5.3 | repair | 6/6 | 0 | 0/18 | $0.00597 | 775 |
| GLM-5.3 | lines | 5/6 | 0 | 0/24 | $0.01040 | 589 |
| GLM-5.3 | whole | 6/6 | 0 | 0/13 | $0.01766 | 6166 |

### Edit failures by stressor × arm (failed / edit calls, tasks carrying the label)

| stressor | exact | fuzzy | repair | lines | whole |
|---|---|---|---|---|---|
| dup | 1/28 | 0/26 | 0/28 | 0/43 | 0/13 |
| far | 1/30 | 1/29 | 11/31 | 0/31 | 0/13 |
| long | 2/37 | 1/34 | 11/38 | 0/41 | 0/17 |
| multi | 1/42 | 1/41 | 11/43 | 0/48 | 0/18 |
| multifile | 1/33 | 1/32 | 11/34 | 0/32 | 0/14 |
| near | 9/24 | 0/13 | 4/21 | 0/22 | 0/12 |
| uni | 8/32 | 1/23 | 15/31 | 0/20 | 0/13 |
| ws | 2/27 | 1/25 | 11/27 | 0/22 | 0/13 |

### Fuzzy stage distribution

stage 1: 51, stage 4: 2, stage None: 1

### Projected full run (24 tasks × 3 models × 3 repeats)

- exact: $1.04
- fuzzy: $0.81
- repair: $1.31
- lines: $2.06
- whole: $1.71
- total with whole: $6.93; without whole: $5.22

### Tasks by signal

- ledger-closing-entry-flag: exact 3/3, fuzzy 3/3, repair 3/3, lines 2/3, whole 3/3  [signal]
- ledger-credit-retired-accounts: exact 3/3, fuzzy 3/3, repair 3/3, lines 3/3, whole 2/3  [signal]
- metrics-format-bytes-pib: exact 3/3, fuzzy 3/3, repair 3/3, lines 2/3, whole 3/3  [signal]
- sched-lease-grace: exact 3/3, fuzzy 3/3, repair 2/3, lines 3/3, whole 2/3  [signal]
- textkit-american-dashes: exact 2/3, fuzzy 3/3, repair 3/3, lines 3/3, whole 3/3  [signal]
- textkit-smart-typography: exact 2/3, fuzzy 1/3, repair 2/3, lines 2/3, whole 2/3  [signal]

### Harness failures

- errors: 0
- malformed tool calls: 24 in 14 attempts
- tool-call cap hits: 4
- repair calls: 17

### Per-attempt detail behind the failures (all Qwen3.6-35B-A3B)

- Every failed edit, malformed tool call, cap hit and regression came from Qwen. DeepSeek and GLM
  failed 0 of 168 edit calls.
- exact: textkit-american-dashes 7/9 edits failed (unsolved, cap hit); textkit-smart-typography 1/12 (unsolved, cap hit).
- repair: textkit-smart-typography 11/13 failed even after repair (unsolved, cap hit); textkit-american-dashes 4/7 (solved).
- fuzzy: 1 failed edit in 22; the stage-4 Unicode match landed 2 edits that exact would have rejected.
- lines: 0 failed edits, but 2 regressions (metrics-format-bytes-pib, textkit-smart-typography): the
  edit landed on the wrong lines and broke untouched code.
- Malformed tool JSON: 24 calls in 14 attempts, all Qwen. Replayed as `{}` with an error, as designed.

## Decisions

- **Stop rules:** neither fires. The pilot has failed edits (26 of 284 calls), and the projection is under $25.
- **`whole` stays.** All 5 arms project to $6.93, under the $25 cap.
- **Tasks:** none of the 6 piloted tasks was solved by every arm or by none, so none is replaced. The
  other 18 tasks haven't been run on a model yet; the full run is their first test.
- **Signal is concentrated in Qwen.** DeepSeek and GLM solved almost everything with 0 failed edits.
  They stay in as the "strong open model" contrast, but most of the arm differences will come from Qwen.

## Full-run configuration

- Arms: exact, fuzzy, repair, lines, whole
- Models: Qwen/Qwen3.6-35B-A3B, deepseek-ai/DeepSeek-V4.1-Flash, zai-org/GLM-5.3
- Tasks: all 24 non-trial tasks; 3 repeats; effort `low`; `--max-tools 20`
- 5 × 3 × 24 × 3 = 1,080 attempts
- Projected cost $6.93; `--budget 9` per the whole run (split as `--budget 1.8` per arm), tag `full`
- Wall time at the promo-credit cap (`--rpm 30`): the reruns managed 77 attempts in 133 minutes, about
  0.58 per minute. 1,080 attempts would take about 31 hours. Without the cap, raise `--rpm` and `--workers`.

### Revised 2026-11-15: stay inside the Sail promo balance

Dhruv chose to stay inside the promo credits. On 2026-11-15 the Usage API showed a $4.33 balance, below the
$6.93 projection, so the run was cut down:

- Qwen3.6-35B-A3B: 5 arms × 24 tasks × 3 repeats = 360 attempts, about $3.41.
- DeepSeek-V4.1-Flash: 5 arms × 24 tasks × 1 repeat = 120 attempts, about $0.13.
- GLM-5.3 is left out. It had 0 failed edits in the pilot, and even one repeat (about $1.04) would push the total over the balance.
- `full_run.sh` runs one repeat at a time across all arms and stops starting runs once the full-run files
  reach $3.90, so a cap stop still leaves complete repeats.
