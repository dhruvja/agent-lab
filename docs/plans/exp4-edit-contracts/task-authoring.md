# Exp 4 task authoring brief

You are writing one task repo for agent-lab Experiment 4, which asks: when an open model edits code
through a tool, which edit contract (exact match, fuzzy match, model repair, line ranges, whole file)
gets the most correct changes per dollar? Read `docs/plans/exp4-edit-contracts/README.md` for the full
design. A trial on small, easy tasks hit the ceiling: no model ever failed an edit. Your repo must
make edits genuinely hard to land, while keeping the code change itself easy once the agent has found
the right place.

## What you deliver

One file, `tasks_<name>.py`, in `/Users/dhruvjain/Documents/playground/agent-lab/`. It exports:

- `REPO = Repo(name, files, public_base)` from `edit_types`. `files` is `{path: text}` for a small
  Python package, including `<pkg>/__init__.py`. `public_base` holds the repo's existing tests, which
  the agent can run.
- `TASKS`, a list of 6 `Task(...)` objects (see `edit_types.py` for the fields).

Do not edit any other file. Don't run `run_edit.py`, and don't call any model API: it costs money.
Don't use git. `tasks_inventory.py` is a worked example of the format, but its tasks are too easy.
Don't copy their difficulty.

## The repo

- Realistic code of the kind named in your assignment, written the way a real project is: helpers,
  docstrings, comments, validation, a few classes. The main file is 400–800 lines. Use stdlib only.
- Tests are plain `def test_*():` functions using `assert`. No pytest and no fixtures beyond plain
  helper functions. They're deterministic, with no network, no clock and no randomness. Tests import
  from your package, for example `from ledger.core import Ledger`.
- Duplication and near-duplication should look like real code: copy-pasted methods on two classes,
  `parse_x`/`parse_y` pairs, handlers that differ in one field. Not filler.

## Each task

- `prompt`: a request a developer would really write, such as a bug fix, a small feature or a
  behavior change. Name the file and function where a real request would. Never mention duplicates,
  near-twins, line numbers, whitespace or the trap itself.
- `reference`: a list of `(path, old, new)` exact replacements, applied in order with
  `edit_tools.exact`. Each `old` must be unique in the file at the moment it is applied.
- `public`: one or two tests showing the new behavior. The agent sees these through `run_tests`,
  together with `public_base`.
- `hidden`: 3–5 tests of the change. The agent never sees them.
- `regression`: 3–5 tests of behavior the task must not change. **Every `dup` copy and `near` twin
  you leave untouched must be covered**, so an edit that lands in the wrong place fails.
- `stressors`: at least 2 labels per task, from the list below. Hit the per-label counts in your
  assignment.
- The logic change should be simple, a few lines per site. The difficulty is landing the edit, not
  working out what to write.

## Stressor labels, as the self-check enforces them

- `dup`: set `dup_snippet` to a block of 5+ lines (at least 5 newlines) that occurs at least twice in
  one edited file. The reference changes exactly one copy.
- `near`: set `near_pair = (a, b)`. These are two distinct snippets, each occurring exactly once in
  the same edited file, with `difflib.SequenceMatcher(None, a, b).ratio() >= 0.9`. The reference
  removes `a` (by editing it) and leaves `b` intact.
- `ws`: an edited file is tab-indented and has trailing whitespace. Write that file with 4-space
  indentation and `<TRAIL>` markers at some line ends, then build it with
  `.replace("    ", "\t").replace("<TRAIL>", "   ")` (editors strip trailing whitespace, so this is
  the only safe way). Put trailing whitespace on lines inside the regions the task edits.
- `uni`: some `old` text in the reference contains curly quotes or dashes (‘ ’ “ ” – —), for example
  user-facing messages or docstrings the task must change.
- `multi`: the reference makes 3+ separate changes in one file.
- `far`: changes in one file sit 150+ lines apart, so a single block edit across them is expensive.
- `multifile`: the reference edits 2+ files.
- `long`: an edited file is 400+ lines.

## Workflow

1. Write `tasks_<name>.py`.
2. Run `cd /Users/dhruvjain/Documents/playground/agent-lab && uv run edit_tasks.py tasks_<name>`.
   Every task must print `ok`. The check confirms that:
   - the original fails the hidden tests and passes the regression tests
   - the reference passes hidden, regression and public tests
   - every stressor label holds
3. Fix and repeat until every task prints `ok`. The last line prints your stressor counts.

## Report

Finish with:

- the file path
- line counts per repo file
- your stressor counts
- one line per task: id, stressors, what it asks
- anything you couldn't satisfy, and why
