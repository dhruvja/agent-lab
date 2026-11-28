"""Experiment 4: the edit-tool contracts under test, as pure functions over an in-memory repo.

Each tool takes `files` ({path: text}) and returns (new_files, result). `files` is never mutated.
result["outcome"] is one of: applied, no_match, ambiguous, out_of_range, bad_path.

  exact  old must occur exactly once (Claude Code's contract)
  fuzzy  try exact, then four looser line-based stages; the first stage with exactly one match wins,
         a stage with two or more matches is `ambiguous` (stops the chain)
  safe   fuzzy with max_stage=3: whitespace and indentation only, never Unicode folding or similarity
  lines  replace lines start..end (1-based, inclusive)
  whole  replace the whole file
The repair arm reuses `exact`; its extra model call lives in run_edit.py.
"""
import difflib
import re

UNICODE_MAP = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-", " ": " "})
FUZZY_RATIO = 0.9


def _result(outcome, **kw):
    return {"outcome": outcome, **kw}


def _check_path(files, path):
    return path in files


def exact(files, path, old, new):
    if not _check_path(files, path):
        return files, _result("bad_path", message=f"no such file: {path}")
    text = files[path]
    if not old:
        return files, _result("no_match", message="old_string is empty")
    n = text.count(old)
    if n == 0:
        return files, _result("no_match", message="old_string was not found in the file")
    if n > 1:
        return files, _result("ambiguous", message=f"old_string occurs {n} times; include more surrounding lines")
    return {**files, path: text.replace(old, new, 1)}, _result("applied")


def _lines(s):
    """Split into lines without their newline; a single trailing newline doesn't add an empty line."""
    return s[:-1].split("\n") if s.endswith("\n") else s.split("\n")


def _leading(line):
    return line[: len(line) - len(line.lstrip(" \t"))]


def _reindent(new_lines, old_base, file_base, use_tabs):
    """Move new_lines from old's base indent to the file's, converting tabs/spaces to the file's style."""
    cols = lambda ws: len(ws.replace("\t", "    "))
    out = []
    for line in new_lines:
        if not line.strip():
            out.append("")
            continue
        width = max(0, cols(_leading(line)) - cols(old_base))  # indentation beyond old's first line
        rel = "\t" * (width // 4) + " " * (width % 4) if use_tabs else " " * width
        out.append(file_base + rel + line.lstrip(" \t"))
    return out


def _norm_ws(line):
    return line.rstrip()


def _norm_indent(line):
    return line.strip()


def _norm_unicode(line):
    return line.translate(UNICODE_MAP).strip()


def fuzzy(files, path, old, new, max_stage=5, legacy_tabs=False):
    files2, res = exact(files, path, old, new)
    if res["outcome"] != "no_match" or not _check_path(files, path) or not old.strip():
        return files2, {**res, "stage": 1 if res["outcome"] == "applied" else None}
    text = files[path]
    trailing_nl = text.endswith("\n")
    flines, olines, nlines = _lines(text), _lines(old), _lines(new) if new else []
    k = len(olines)
    stages = [(2, _norm_ws, False), (3, _norm_indent, True), (4, _norm_unicode, True)]
    for stage, norm, reindent in stages[:max_stage - 1]:
        target = [norm(l) for l in olines]
        hits = [i for i in range(len(flines) - k + 1) if [norm(l) for l in flines[i:i + k]] == target]
        if len(hits) > 1:
            return files, _result("ambiguous", stage=stage, message=f"old_string matches {len(hits)} places; include more surrounding lines")
        if len(hits) == 1:
            return _splice(files, path, flines, hits[0], k, nlines, olines, reindent, trailing_nl, stage, legacy_tabs)
    if max_stage < 5:
        return files, _result("no_match", stage=None, message="old_string was not found in the file, even ignoring whitespace and indentation")
    # stage 5: one block of the same length with a difflib ratio >= FUZZY_RATIO
    target = "\n".join(_norm_unicode(l) for l in olines)
    scored = [(difflib.SequenceMatcher(None, target, "\n".join(_norm_unicode(l) for l in flines[i:i + k])).ratio(), i)
              for i in range(len(flines) - k + 1)]
    good = [i for r, i in scored if r >= FUZZY_RATIO]
    if len(good) > 1:
        return files, _result("ambiguous", stage=5, message=f"old_string is close to {len(good)} places; include more surrounding lines")
    if len(good) == 1:
        return _splice(files, path, flines, good[0], k, nlines, olines, True, trailing_nl, 5, legacy_tabs)
    return files, _result("no_match", stage=None, message="old_string was not found in the file, even ignoring whitespace and punctuation")


def _splice(files, path, flines, i, k, nlines, olines, reindent, trailing_nl, stage, legacy_tabs):
    if reindent:
        old_base = _leading(next((l for l in olines if l.strip()), ""))
        file_base = _leading(next((l for l in flines[i:i + k] if l.strip()), ""))
        # the style comes from the whole matched block: a block that starts at an unindented `def` is still tab-indented.
        # legacy_tabs reproduces the pre-2026-11-28 bug (style from the block's first line only) for replaying old runs.
        use_tabs = file_base.startswith("\t") if legacy_tabs else any(l.startswith("\t") for l in flines[i:i + k])
        nlines = _reindent(nlines, old_base, file_base, use_tabs)
    out = flines[:i] + nlines + flines[i + k:]
    return {**files, path: "\n".join(out) + ("\n" if trailing_nl else "")}, _result("applied", stage=stage, line=i + 1)


def lines(files, path, start, end, new):
    if not _check_path(files, path):
        return files, _result("bad_path", message=f"no such file: {path}")
    text = files[path]
    flines = _lines(text)
    if not (isinstance(start, int) and isinstance(end, int) and 1 <= start <= end <= len(flines)):
        return files, _result("out_of_range", message=f"lines {start}..{end} are outside 1..{len(flines)}")
    out = flines[:start - 1] + (_lines(new) if new else []) + flines[end:]
    return {**files, path: "\n".join(out) + ("\n" if text.endswith("\n") else "")}, _result("applied")


def whole(files, path, content):
    if not _check_path(files, path):
        return files, _result("bad_path", message=f"no such file: {path}")
    return {**files, path: content}, _result("applied")


def numbered(text):
    """read_file output in the lines arm: `  12| code`."""
    ls = _lines(text)
    width = len(str(len(ls)))
    return "\n".join(f"{n:>{width}}| {l}" for n, l in enumerate(ls, 1))


_TRAILING = re.compile(r"[ \t]+$", re.M)


def has_trailing_ws(text):
    return bool(_TRAILING.search(text))
