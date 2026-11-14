# Phase 01 - Trial slice

## Clean Context Start

Read `README.md`, `plan-state.yaml`, and this phase file. Read only earlier evidence named under Inputs. Do not use later phases as acceptance criteria.

Record the execution run and starting artifact or revision in `plan-state.yaml` before implementation begins.

Use the real session identifier when available. Otherwise generate a UUID at phase start.

## Goal

One small task repo, three tasks, all five edit tools and the runner working end to end: a live
attempt per arm on one cheap model lands in `runs/` with every field the README's "What gets
measured" lists. This proves the loop, the tools and the grading before writing the other ~21 tasks.

## Blocked by

None.

## Owned Paths

- `edit_tools.py`
- `edit_tasks.py`
- `run_edit.py`
- `test_edit_tools.py`
- `runs/edit_*trial*.jsonl`

## Inputs

- `run_search.py`: the Sail client, the `call`/poll code for background Responses on flex, retry
  handling, `FLEX_PRICES`.
- `repo_tasks.py`: the in-memory repo pattern and its self-check style.
- `tasks.py`: hidden-test grading in a temp dir.

## Implementation Steps

1. `edit_tools.py`: pure functions over an in-memory `{path: text}` dict, each returning
   `(new_files, result)` where `result` has `outcome` (`applied`, `no_match`, `ambiguous`,
   `out_of_range`, `bad_path`) and, for fuzzy, the matching `stage`.
   - `exact(files, path, old, new)`
   - `fuzzy(files, path, old, new)`: the five-stage chain from the README; two or more matches at a
     stage is `ambiguous`.
   - `lines(files, path, start, end, new)`: 1-based and inclusive.
   - `whole(files, path, content)`
   - Repair isn't a separate tool function. The runner calls `exact`, and on `no_match` or
     `ambiguous` makes one extra model call, then retries `exact` once with the returned snippet.
2. `test_edit_tools.py` (unittest, no model): at least one case per stressor (dup, ws, uni, multi,
   long) per tool. Include that fuzzy stage 3 re-indents `new`, and that `lines` shifts break a second
   edit planned from the original numbers.
3. `edit_tasks.py`: dataclasses for `Repo` and `Task`, holding the files, prompt, stressor labels,
   reference patch, public tests, hidden tests and regression tests. One Python repo of 150–400 lines
   with 3 tasks covering at least `dup`, `ws` and `multi`. `uv run edit_tasks.py` self-checks:
   - the original fails the hidden tests
   - the original passes the regression tests
   - the reference passes both
   - the labels match the files (for example, a `dup` task's target snippet occurs at least twice)
4. `run_edit.py`:
   - `--arm exact|fuzzy|repair|lines|whole`, plus `--models`, `--tasks`, `--repeats`, `--efforts`
     (default `low`), `--budget` (dollars; stop starting new attempts once spent) and `--tag`.
   - Tools: `list_files`, `read_file` (with line numbers only in the `lines` arm), `run_tests`
     (public tests) and the arm's edit tool.
   - Stop when the model makes no tool call, or after 20 tool calls.
   - Grade with the hidden and regression tests.
   - Write `runs/edit_<timestamp>_<tag>.jsonl` with the fields listed in the README.
5. Trial: `uv run run_edit.py --arm <each> --models deepseek-ai/DeepSeek-V4.1-Flash --repeats 1
   --budget 0.5 --tag trial`, all five arms over the 3 tasks.
6. Commit locally: `Add experiment 4 trial: edit-tool contracts harness`.

## Verification

- `uv run python -m unittest test_edit_tools -v` → all tests pass.
- `uv run edit_tasks.py` → self-check passes for all 3 tasks.
- Trial run → 15 rows in `runs/edit_*_trial.jsonl`. Every row has `solved`, `regressed`, per-call
  edit outcomes, tokens and `cost_usd`. Total cost is under $0.50, with no unhandled exceptions.
- `git log -1` → the trial commit exists, and `git status` shows Exps 1–3 files unchanged.

## Exit Criteria

- All four gates pass, with evidence (command output summary, run file path, cost) recorded in
  `plan-state.yaml`.
- Anything the trial taught that changes the design, such as a tool contract wording, a tool-call
  cap or a stressor that can't be built, is added to the README's Setup section before Phase 02.
- Update this phase in `plan-state.yaml`; completion requires every gate to pass with evidence.
- Record the resulting artifact or revision. If dependency evidence is reused, explain why under `shared_evidence_reason`.
