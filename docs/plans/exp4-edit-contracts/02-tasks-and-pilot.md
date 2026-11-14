# Phase 02 - All tasks and the pilot

## Clean Context Start

Read `README.md`, `plan-state.yaml`, and this phase file. Read only earlier evidence named under Inputs. Do not use later phases as acceptance criteria.

Record the execution run and starting artifact or revision in `plan-state.yaml` before implementation begins.

Use the real session identifier when available. Otherwise generate a UUID at phase start.

## Goal

A harder task set (about 24 tasks over 4 new repos, main files 400–800 lines, the stricter stressors in the
README) passes its self-check. A pilot over all arms and models gives a real cost per attempt, a projection
for the full run, and the list of tasks that carry no signal.

## Blocked by

phase-01.

## Owned Paths

- `edit_types.py`, `edit_tasks.py` (shared types, test runner, registry, self-check)
- `tasks_*.py`: one module per repo, each exporting `REPO` and `TASKS`
- `edit_tools.py`, `run_edit.py`, `test_edit_tools.py` (fixes only)
- `runs/edit_*pilot*.jsonl`
- `docs/plans/exp4-edit-contracts/pilot.md`

## Inputs

- Phase 01 evidence in `plan-state.yaml`, the trial runs, and the README's Phase 01 lessons.
- The README's stressor definitions (stricter than Phase 01's).

## Implementation Steps

1. Move `Repo` and `Task` into `edit_types.py`. Add `trial` (bool) and the per-stressor evidence fields
   that the self-check reads: `dup_snippet` and `near_pair`. `edit_tasks.py` registers every `tasks_*.py`
   module, marks the inventory tasks `trial=True`, and teaches the self-check the new stressors:
   - `dup`: a 5+ line block occurs at least twice, and the reference changes exactly one copy
   - `near`: two distinct snippets with difflib ratio ≥ 0.9; the reference edits one and leaves the other
   - `ws`, `uni`: as in the README
   - `multi`: the reference has 3+ hunks in one file
   - `far`: hunks in one file at least 150 lines apart
   - `multifile`: 2+ files edited
   - `long`: an edited file is 400+ lines

   `run_edit.py` skips trial tasks unless they are named with `--tasks`.
2. Build 4 new repos, one module each, each a different kind of code with a main file of 400–800 lines and
   6 tasks. Every task carries at least two stressors. Across the 24 tasks, each stressor appears on at least
   6. Every task has a reference (a list of exact replacements), public tests, hidden tests, and regression
   tests that cover any `dup` or `near` twin.
3. Pilot: 6 tasks covering every stressor × all 5 arms × 3 models (Qwen/Qwen3.6-35B-A3B,
   deepseek-ai/DeepSeek-V4.1-Flash, zai-org/GLM-5.3) × 1 repeat, effort `low`, `--budget 3`, `--tag pilot`.
4. Write `pilot.md`. It is data, not README prose:
   - cost per attempt by model and arm
   - edit-failure counts by stressor
   - projected full-run cost with and without the `whole` arm
   - tasks solved by every arm or by none
   - harness failures (API errors, malformed calls, tool-call cap hits)
5. Keep `whole` only if the projection is at or under $25. If even 4 arms project over $25, stop and ask
   Dhruv. If the pilot shows 0 failed edits again, stop and ask Dhruv before Phase 03.
6. Replace tasks that every arm solved or no arm solved, and re-run the self-check.
7. Commit locally: `Add experiment 4 tasks and pilot runs`.

## Verification

- `uv run edit_tasks.py` → self-check passes for every task, and the printed stressor counts meet step 2's
  minimums.
- `uv run python -m unittest test_edit_tools -v` → still passes.
- The pilot run files exist with 6 × arms × 3 rows, total cost is under $3, and `pilot.md` has every
  section from step 4.
- The full-run configuration and projected cost are recorded in `plan-state.yaml` evidence.

## Exit Criteria

- All gates pass with evidence in `plan-state.yaml`.
- The `whole` decision and the full-run configuration (arms, models, repeats, budget) are in `pilot.md`.
- Update this phase in `plan-state.yaml`; completion requires every gate to pass with evidence.
- Record the resulting artifact or revision. If dependency evidence is reused, explain why under `shared_evidence_reason`.
