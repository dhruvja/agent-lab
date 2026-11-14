# Phase 03 - Full run and report

## Clean Context Start

Read `README.md`, `plan-state.yaml`, and this phase file. Read only earlier evidence named under Inputs. Do not use later phases as acceptance criteria.

Record the execution run and starting artifact or revision in `plan-state.yaml` before implementation begins.

Use the real session identifier when available. Otherwise generate a UUID at phase start.

## Goal

The full run is done, and `report_edit.py` turns the run files into the three views the README asks
for: the main table, the paired comparison by task and the stressor table. It also produces one
chart, so Dhruv has every number needed to write the Exp 4 section.

## Blocked by

phase-02.

## Owned Paths

- `report_edit.py`
- `runs/edit_*full*.jsonl`
- `edit_contracts.png`
- `docs/plans/exp4-edit-contracts/results.md`

## Inputs

- `pilot.md`, for the full-run configuration (arms, models, repeats, budget).
- Phase 02 evidence in `plan-state.yaml`.

## Implementation Steps

1. Full run with the configuration from `pilot.md`: `--tag full` and `--budget` set to the projected
   cost plus 20%, at most $25. Run it in the background and record the progress log under
   `runs/*.log`, which is gitignored.
2. Re-run any attempt lost to an API error, as Exp 2 did. Record the reruns in `results.md`.
3. `report_edit.py <run files>` prints:
   - **Main table:** solved / attempts, regressed, and $ per solved task, by arm × model.
   - **Paired table:** for each pair of arms, the tasks where A beats B, B beats A, and ties. A task
     counts as solved by an arm when it was solved in the majority of repeats.
   - **Stressor table:** the edit-failure rate (`no_match` + `ambiguous` + `out_of_range` over edit
     calls) per stressor × arm, plus the fuzzy stage distribution.
   - **Hypothesis lines:** H1–H4, each with the numbers that bear on it. These are numbers, not
     verdicts.
4. `edit_contracts.png`: solved rate by arm for each model, with $ per solved task as a label. Style
   it like `think_vs_verify.png`.
5. `results.md`: the report output, the chart path, caveats (effective n is the task count, the
   noise seen in the pilot, any reruns) and the exact commands. It is data for Dhruv's write-up, not
   the write-up itself.
6. Commit locally: `Add experiment 4 full runs and report`. Do not edit `README.md` at the repo root.

## Verification

- `uv run report_edit.py runs/edit_*_full.jsonl` → prints all four sections and exits 0.
- Full-run row count = tasks × arms × models × repeats, minus failures listed in `results.md`. Total
  cost is at or under the budget.
- `edit_contracts.png` exists and opens.
- `git status` → root `README.md` is unchanged, and nothing has been pushed (`git status -sb` shows
  `ahead`).

## Exit Criteria

- All gates pass with evidence in `plan-state.yaml`.
- `results.md` lists the exact commands that regenerate every number.
- Update this phase in `plan-state.yaml`; completion requires every gate to pass with evidence.
- Record the resulting artifact or revision. If dependency evidence is reused, explain why under `shared_evidence_reason`.
