# Experiment 4 (draft): which edit tool should an open-model coding agent get?

Status: approved 2026-11-14. Compact phased plan; machine state in [plan-state.yaml](plan-state.yaml).

## Question

When an open model edits code through a tool, which contract gets the most correct changes per dollar?

1. **exact**: replace `old` with `new`; `old` must match exactly once (Claude Code's contract).
2. **fuzzy**: the same call, but if the exact match fails, try a short chain of looser matches
   (OpenCode, Aider and Hermes style).
3. **repair**: exact match, and on a miss, one extra model call shows the file and asks for the exact
   snippet (Gemini CLI's edit fixer).
4. **lines**: replace lines `start..end` with `new`, the contract the paper says to avoid.
5. **whole** (cost baseline, kept only if the pilot is cheap): rewrite the whole file.

## Why this, why now

- Harness Engineering (arXiv 2609.00006), Recommendation 5: use exact matching for frontier models and a
  fuzzy chain for open or weaker ones, and never use line numbers. The paper only reads source code, so
  this is a claim about what systems do, not a measurement (its section 15.6 says so).
- An Empirical Study of Harness Design (arXiv 2609.20804) ablates planning, tools and context management
  across 4 models. It does not test edit contracts.
- Prior art to read before building: Aider's edit-format benchmarks (whole file vs diff vs udiff, and how
  often each model follows the format). Those compare text formats in the reply; this compares tool-call
  contracts on current open models, and counts edits that land in the wrong place.

## Hypotheses (written before any run)

- **H1:** fuzzy helps the weakest model more than the strongest. Rec 5 predicts this.
- **H2:** fuzzy causes more silent wrong-place edits than exact. These show up as regression-test
  failures in code the task never asked to change.
- **H3:** lines fails most on tasks with several edits in one file, because each edit shifts the line
  numbers under the next.
- **H4:** repair reaches fuzzy's success rate at a higher cost per task.

## Follow-up hypotheses (written 2026-11-28, after the Qwen full run, before any Inkling or offline-replay result)

Full run on Qwen3.6-35B-A3B, 72 attempts per arm: fuzzy cut failed edits from 122 to 28 against exact but solved
50 against 52 (p = 0.85), with regressions 7 against 3 (p = 0.33). Fuzzy attempts that used stage 4 or 5 regressed
6 of 21 times, the rest 1 of 51 (p = 0.002), but those stages fire mostly on the `uni` tasks that every arm finds
hard. Two follow-ups:

- **`safe` arm:** fuzzy cut to stages 1–3 (`edit_tools.fuzzy(max_stage=3)`).
- **Offline replay** (`replay_edits.py`, no model calls): rebuild each attempt's file state from the logged tool
  calls and judge every edit that matched loosely. An edit's **kept lines** are the lines that the model's
  `old_string → new_string` diff leaves unchanged. A loose match causes **collateral change** when a kept line in
  the result differs from that line in the file: it is *whitespace-only* when the lines are equal after stripping both ends,
  otherwise *content*. A change in leading whitespace is reported apart from a trailing-only one, since indentation is code in Python. Content collateral means the edit rewrote code the model meant to keep.

Predictions:

- **H5:** most logged stage-4/5 matches cause content collateral. Stage 2–3 matches cause none.
- **H6:** replaying exact's failed edits through `safe` and `fuzzy`: `safe` rescues some, with no content
  collateral; nearly all of fuzzy's extra rescues (stage 4/5) carry content collateral.
- **H7:** on Inkling 2 Mini (local, Ollama), repeat 0: if exact has fewer than 10 failed edits, Inkling is at the
  ceiling, as DeepSeek was, and repeats 1–2 are not run. Otherwise fuzzy has fewer failed edits than exact and
  solves within noise of it, `safe` sits between them on failed edits, and `safe` has no more regressions than fuzzy.
  (Written when 4 of Inkling's 24 exact attempts had finished, with 2 failed edits between them.)

### Results (2026-11-28)

**Harness bug found by the replay.** Before 2026-11-28, fuzzy stages 3–5 took the tab-or-spaces style from the
first non-blank line of the matched block. A block starting at an unindented `def` in a tab-indented file was
rewritten with spaces. It hit 4 Qwen fuzzy edits, all in attempts that regressed (3 in
`metrics-negative-quantities`, where the model's own edit text doesn't parse either). Fixed in `edit_tools._splice`
(style from the whole block); `legacy_tabs=True` / `replay_edits.py --legacy-tabs` reproduces it, and with it the
replay matches all 192 logged exact/fuzzy attempts. Inkling's safe and fuzzy arms run on the fixed tool.

Replay (`uv run replay_edits.py --legacy-tabs runs/edit_*_full.jsonl`), Qwen only (DeepSeek had no loose matches):

| set | edits | clean | whitespace | prose only | code changed | no longer parses | model's own text broken |
|---|---|---|---|---|---|---|---|
| actual fuzzy matches, stage 3 | 2 | 2 | 0 | 0 | 0 | 0 | 0 |
| actual fuzzy matches, stage 4–5 | 32 | 15 | 1 | 6 | 5 | 2 | 3 |
| exact's 108 no_match edits via fuzzy, stage 3 | 1 | 1 | 0 | 0 | 0 | 0 | 0 |
| exact's 108 no_match edits via fuzzy, stage 4–5 | 96 | 44 | 7 | 25 | 4 | 11 | 5 |
| exact's 108 no_match edits via safe | 1 | 1 | 0 | 0 | 0 | 0 | 0 |

Of exact's other no_match edits, fuzzy left 7 unmatched and 4 ambiguous; safe left 107 unmatched.

- **H5: not supported as worded.** Half of the stage 4–5 matches (16/32) changed a kept line, not most, and 6 of
  those 16 touched only docstrings or comments. 7/32 changed code or broke parsing (example: a stage 5 match
  rewrote a kept `backoff_factor: float = 2.0` to `5.0`). Stage 2–3 matches: none changed a kept line (3/3 clean).
- **H6: not supported.** `safe` rescued 1 of Qwen's 108 misses. Qwen's misses are almost all Unicode: it types
  straight quotes and dashes where the file has curly ones, so only stage 4 reaches them. Fuzzy's 96 stage 4–5
  rescues were about half clean (44), not nearly all harmful; 15 changed code or broke parsing.
- **Consequence:** `safe` on Qwen would behave like exact, so it isn't run.
- **H7: ceiling.** Inkling repeat 0, all arms finished: exact 24/24, safe 23/24, fuzzy 24/24 solved, 0 regressions
  anywhere, and fuzzy never reached stage 4 or 5 (2 stage-2 matches). Exact alone: 24/24 solved, 0 regressions, 3 no_match (all whitespace or
  indentation; `safe` rescues all 3) and 15 `bad_path` (wrong file paths, which no edit contract changes). The rule
  counted failed edits without saying whether `bad_path` counts; read as match failures, 3 < 10. Repeats 1–2 are
  not run.
- Task-level differences at 72 attempts per arm will not be significant. H5 and H6 are the evidence for the
  mechanism; H7 checks that the pattern isn't Qwen-specific.

## Setup

**Harness.** The paper's minimum viable harness (section 16.10): a plain loop with no planning step and
no sub-agents. Four tools: `list_files`, `read_file`, `run_tests` (public tests only) and the arm's
edit tool. Files live in memory, as in Exp 3, and are written to a temp dir only to run tests. Only
the edit tool changes between arms, along with one sentence of system prompt describing it. A run ends
when the model stops calling tools or after 20 tool calls.

**Fuzzy chain**, in order. The first stage with exactly one match wins; a stage with two or more
matches is an error, as in exact mode.

1. exact
2. ignore trailing whitespace on each line
3. ignore indentation differences, then re-indent `new` to match the file
4. normalize Unicode quotes, dashes and non-breaking spaces
5. a line block with difflib ratio ≥ 0.9, only if one block clears the bar

The tool result names the stage that matched, so every log line shows how loose each edit was.

**Tasks.** About 24 hand-written tasks over 4 Python repos (main files 400–800 lines), with a
reference solution, public tests and hidden tests. The hidden tests include regression tests for
code the task doesn't touch. Each task is labeled before any run with the stressors it contains:

- `dup`: a block of 5+ lines appears verbatim at least twice, and only one copy may change
- `near`: the edit target has a near-twin elsewhere in the file (difflib ratio ≥ 0.9) that must not change
- `ws`: the edited file is tab-indented and has trailing whitespace
- `uni`: the text being changed contains curly quotes or dashes
- `multi`: three or more separate edits in one file
- `far`: edit sites in one file at least 150 lines apart, so a single block edit is expensive
- `multifile`: the change spans two or more files
- `long`: an edited file is 400+ lines

(Stricter than the trial's definitions, which no model failed.)

`uv run edit_tasks.py` self-checks each task: the original fails the hidden tests, the reference
passes them, and the stressor labels match the files.

**Models**, chosen for a spread of strength, all with reasoning effort `low` (GLM-5.3 rejects `none`):
Qwen3.6-35B-A3B (weakest), DeepSeek-V4.1-Flash and GLM-5.3 (strongest). All run on Sail flex through
background Responses, as in Exp 3.

**Size.** 24 tasks × 4 arms × 3 models × 3 repeats = 864 attempts. Rough cost: under $20 at the flex
prices in `run_search.py`, mostly from GLM-5.3. The pilot gives a real figure; the runner gets a
budget cap like Exp 2's.

**Phase 01 lessons** (2026-11-14):

- Tab and trailing-whitespace files are built in code from space-indented source with `<TRAIL>`
  markers, because editors strip trailing whitespace from literals.
- The trial repo's `store.py` is 112 lines, under the 150–400 target. Phase 02 grows it or adds longer
  files, and the `long` stressor needs a file over 300 lines anyway.
- In the smoke attempt, DeepSeek-V4.1-Flash quoted an 8-line `old_string` that reached the unique
  `self.log.append(("ship", ...))` line, so the duplicated guard never caused a miss. If the trial shows
  the same, Phase 02 `dup` tasks should duplicate whole blocks, so even a long quote stays ambiguous.

- Trial, 2026-11-14 (3 tasks × 5 arms × 3 models, 1 repeat, plus 6 Qwen whole-file reruns; $0.07 total):
  **45/45 solved, 0 failed edits out of 120 edit calls.** The tab file, the duplicated guard and the
  four-function change didn't cause one miss on any model. On the four-function task, most attempts
  made a single edit spanning all four functions, so line numbers rarely went stale (GLM-5.3 made 8
  small edits in the exact, fuzzy and repair arms). **Ceiling:** at this difficulty the edit contract
  makes no measurable difference. Phase 02 can't go ahead as written until Dhruv picks a direction
  (see `plan-state.yaml`, phase-02 blocker).
- Qwen3.6-35B-A3B sometimes sends tool arguments that aren't valid JSON (5 of 45 trial attempts).
  The runner first crashed those attempts. Replaying the history then failed too, because Sail
  rejects malformed arguments in the input. The runner now replays those calls with `{}` and
  returns an error to the model, and counts `malformed_calls`. Verified in
  `runs/edit_20261114-210015_whole_trial.jsonl`: one attempt sent 3 malformed calls, recovered and
  solved the task, but cost $0.020 against about $0.0007 for the others. The rows with `error` set in
  the earlier trial files predate the fix.

## What gets measured

Per attempt, in `runs/edit_<timestamp>.jsonl`:

- `solved`: every hidden test passes, including the regression tests
- `regressed`: a regression test fails, meaning collateral damage
- for each edit call: the outcome (`applied`, `no_match`, `ambiguous`, `out_of_range`) and, in fuzzy
  mode, the stage that matched
- `recovered`: a failed edit followed by a successful one on the same file
- tool calls, input/cached/output tokens and dollars, with repair calls counted in the repair arm

Reporting:

- **Main table:** solved / attempts per arm × model, plus $ per solved task.
- **Paired view:** a task has the same content in every arm, so for each pair of arms count the tasks
  where one beats the other. With about 24 tasks, that count is the effective sample size, not the
  attempt count (the Exp 3 lesson).
- **Stressor view:** edit-failure rate per stressor label, which tests H3 and shows which traps each
  contract handles.

## Decided (2026-11-14)

- Whole-file-rewrite arm: in the pilot; kept for the full run only if the pilot projects the full run
  at or under the budget below.
- `run_tests` (public tests) stays available to the agent.
- Hand-written Python tasks with stressor labels, not a SWE-bench Lite subset.
- No Kimi K3 for now.
- Exp 3 goes first: committed locally as `eb7c4a1`, unpushed until the Exp 3 README section is written.
- After the trial hit the ceiling (0/120 failed edits), Dhruv chose harder, realistic tasks: real-repo-size
  files and stricter stressors (below). Correctness stays the question; cost ($ per solved task and output
  tokens) becomes a co-primary metric. The 3 trial tasks are kept, marked `trial`, and left out of the pilot
  and the full run.

## Constraints

- **Money.** Phase 01's trial stays under $0.50, the Phase 02 pilot under $3, and the Phase 03 full
  run under $25. Every runner call takes `--budget`. If the pilot projects the full run over $25,
  stop and ask before Phase 03.
- **Prose.** README sections and any public write-up are written by Dhruv. Phases produce code,
  raw runs, tables and charts only.
- **Git.** One local commit per phase in agent-lab's existing style (`Co-Authored-By` trailer).
  Push nothing until Dhruv has written the Exp 3 section, so the README stays in experiment order.
- **Repo conventions.** uv, Python 3.13, the openai SDK against Sail's OpenAI-compatible API, the flex
  window through background Responses polled (reuse `run_search.py`), raw runs in `runs/*.jsonl`.
  Don't change files from Exps 1–3.

## Phases

| Phase | File | Blocked by | Delivers |
|---|---|---|---|
| phase-01 | [01-trial-slice.md](01-trial-slice.md) | None | One repo, 3 tasks, all edit tools, the runner, a live trial on one model |
| phase-02 | [02-tasks-and-pilot.md](02-tasks-and-pilot.md) | phase-01 | All ~24 tasks, pilot on 6 tasks × all arms × 3 models, cost projection |
| phase-03 | [03-full-run-and-report.md](03-full-run-and-report.md) | phase-02 | Full run, `report_edit.py`, tables and chart for Dhruv's write-up |

Initial frontier: phase-01.

## Clean Context Agent Protocol

Read this README, [plan-state.yaml](plan-state.yaml), and your assigned phase file. Read earlier
evidence only where your phase's Inputs name it. Do not use later phase files as acceptance criteria
for the current phase. Record your run, starting revision and result in `plan-state.yaml`; a phase
is complete only when every verification gate passes with evidence.
