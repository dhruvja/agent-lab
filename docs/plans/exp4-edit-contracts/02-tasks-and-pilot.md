# Phase 02 - All tasks and the pilot

## Clean Context Start

Read `README.md`, `plan-state.yaml`, and this phase file. Read only earlier evidence named under Inputs. Do not use later phases as acceptance criteria.

Record the execution run and starting artifact or revision in `plan-state.yaml` before implementation begins.

Use the real session identifier when available. Otherwise generate a UUID at phase start.

## Goal

The full task set (about 24 tasks over 4 repos) passes its self-check, and a pilot over all arms and
models gives a real cost per attempt, a projection for the full run, and a list of tasks that carry
no signal.

## Blocked by

phase-01.

## Owned Paths

- `edit_tasks.py`
- `edit_tools.py`, `run_edit.py`, `test_edit_tools.py` (fixes only)
- `runs/edit_*pilot*.jsonl`
- `docs/plans/exp4-edit-contracts/pilot.md`

## Inputs

- Phase 01 evidence in `plan-state.yaml` and its trial run file.
- The README's Setup section, including any changes Phase 01 made.

## Implementation Steps

1. Add 3 more repos, each 150–400 lines per file and each a different kind of code, for example a
   parser, a stateful service and numeric code. Bring the total to about 24 tasks. Spread the
   stressors so that each of `dup`, `ws`, `uni`, `multi` and `long` appears on at least 6 tasks, and
   include some tasks with no stressor as a control.
2. Every task gets a reference patch, public tests (what `run_tests` shows), hidden tests, and
   regression tests on code the task doesn't touch.
3. Pilot: pick 6 tasks that cover every stressor. Run every arm on all 3 models
   (Qwen/Qwen3.6-35B-A3B, deepseek-ai/DeepSeek-V4.1-Flash, zai-org/GLM-5.3), 1 repeat, effort `low`,
   `--budget 3`, `--tag pilot`.
4. Write `pilot.md`. It is data, not prose for the README:
   - cost per attempt by model and arm
   - projected full-run cost with and without the `whole` arm
   - tasks solved by every arm or by none
   - harness failures (API errors, tool-call cap hits, malformed tool calls)
5. Apply the README's rule: keep `whole` only if the projection is at or under $25. If even 4 arms
   project over $25, stop here and ask Dhruv (options: fewer repeats, drop GLM-5.3 to the pilot
   subset, or raise the budget).
6. Replace tasks that every arm solved or no arm solved, and re-run the self-check.
7. Commit locally: `Add experiment 4 tasks and pilot runs`.

## Verification

- `uv run edit_tasks.py` → self-check passes for every task, and the stressor counts (printed by the
  self-check) meet step 1's minimums.
- `uv run python -m unittest test_edit_tools -v` → still passes.
- The pilot run file exists with 6 × arms × 3 rows, total cost is under $3, and `pilot.md` has every
  section from step 4.
- The full-run arm list and projected cost are recorded in `plan-state.yaml` evidence.

## Exit Criteria

- All gates pass with evidence in `plan-state.yaml`.
- The decision about the `whole` arm and the full-run configuration (arms, models, repeats, budget)
  is written in `pilot.md`.
- Update this phase in `plan-state.yaml`; completion requires every gate to pass with evidence.
- Record the resulting artifact or revision. If dependency evidence is reused, explain why under `shared_evidence_reason`.
