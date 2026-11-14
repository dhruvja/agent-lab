"""Experiment 4 tasks: small Python repos and change requests whose edits stress an edit tool.

Each Task starts from its repo's original files. Tests are plain `def test_*` functions run in a fresh
subprocess (python -I) against the edited files:
  public      what the agent's run_tests tool shows (existing tests plus one example of the new behavior)
  hidden      the change itself; never shown
  regression  behavior the task must not change, including any duplicated code next to the edit
solved = every hidden and regression test passes. regressed = any regression test fails.

Stressor labels (set before any run, checked below):
  dup    the snippet to change occurs at least twice in its file
  ws     the edited file is tab-indented and has trailing whitespace
  uni    curly quotes or dashes sit near the edit
  multi  the reference touches 3+ separate places in one file
  long   an edited file is over 300 lines

Run: uv run edit_tasks.py   (self-checks every task)
"""
import difflib
import json
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import edit_tools

# ---------------------------------------------------------------------------------------------------------------
# Repo 1: inventory (a stateful service)

INVENTORY_STORE = '''"""In-memory inventory store with reservations and an audit log."""
from dataclasses import dataclass, field


class InventoryError(Exception):
    pass


@dataclass
class Item:
    sku: str
    name: str
    qty: int = 0
    reserved: int = 0
    tags: set = field(default_factory=set)

    @property
    def available(self):
        return self.qty - self.reserved


class Store:
    def __init__(self):
        self.items = {}
        self.log = []

    def add_item(self, sku, name, qty=0, tags=()):
        if sku in self.items:
            raise InventoryError(f"duplicate sku: {sku}")
        if qty < 0:
            raise InventoryError("quantity must not be negative")
        self.items[sku] = Item(sku, name, qty, 0, set(tags))
        self.log.append(("add_item", sku, qty))
        return self.items[sku]

    def get(self, sku):
        try:
            return self.items[sku]
        except KeyError:
            raise InventoryError(f"unknown sku: {sku}") from None

    def receive(self, sku, qty):
        item = self.get(sku)
        if qty <= 0:
            raise InventoryError("quantity must be positive")
        item.qty += qty
        self.log.append(("receive", sku, qty))
        return item.qty

    def ship(self, sku, qty):
        item = self.get(sku)
        if qty <= 0:
            raise InventoryError("quantity must be positive")
        if qty > item.available:
            raise InventoryError(f"not enough stock for {sku}: {item.available} available")
        item.qty -= qty
        self.log.append(("ship", sku, qty))
        return item.qty

    def reserve(self, sku, qty):
        item = self.get(sku)
        if qty <= 0:
            raise InventoryError("quantity must be positive")
        if qty > item.available:
            raise InventoryError(f"not enough stock for {sku}: {item.available} available")
        item.reserved += qty
        self.log.append(("reserve", sku, qty))
        return item.reserved

    def release(self, sku, qty):
        item = self.get(sku)
        if qty <= 0:
            raise InventoryError("quantity must be positive")
        if qty > item.reserved:
            raise InventoryError(f"cannot release {qty}: only {item.reserved} reserved")
        item.reserved -= qty
        self.log.append(("release", sku, qty))
        return item.reserved

    def fulfil(self, sku, qty):
        """Ship units that were reserved earlier."""
        item = self.get(sku)
        if qty <= 0:
            raise InventoryError("quantity must be positive")
        if qty > item.reserved:
            raise InventoryError(f"cannot fulfil {qty}: only {item.reserved} reserved")
        item.reserved -= qty
        item.qty -= qty
        self.log.append(("fulfil", sku, qty))
        return item.qty

    def search(self, tag=None, min_available=0):
        found = []
        for item in self.items.values():
            if tag is not None and tag not in item.tags:
                continue
            if item.available < min_available:
                continue
            found.append(item.sku)
        return sorted(found)

    def low_stock(self, threshold):
        return sorted(sku for sku, item in self.items.items() if item.available <= threshold)

    def total_units(self):
        return sum(item.qty for item in self.items.values())

    def history(self, sku):
        return [entry for entry in self.log if entry[1] == sku]

    def snapshot(self):
        return {sku: (item.qty, item.reserved) for sku, item in sorted(self.items.items())}
'''

# Written with spaces and <TRAIL> markers so editors can't strip them; built into tabs + trailing spaces below.
INVENTORY_PRICING = '''"""Order pricing. This module is indented with tabs."""
from dataclasses import dataclass


TAX_RATE = 0.08
FREE_SHIPPING_OVER = 50.0
SHIPPING_FLAT = 5.0


@dataclass
class Line:
    sku: str
    units: int
    unit_price: float


def line_total(line):
    """Price of one order line before tax."""
    if line.units <= 0:<TRAIL>
        raise ValueError("units must be positive")
    if line.unit_price < 0:
        raise ValueError("price must not be negative")
    total = line.units * line.unit_price<TRAIL>
    return round(total, 2)


def subtotal(lines):
    return round(sum(line_total(line) for line in lines), 2)


def shipping(amount):
    if amount >= FREE_SHIPPING_OVER:<TRAIL>
        return 0.0
    return SHIPPING_FLAT


def tax(amount):
    return round(amount * TAX_RATE, 2)


def order_total(lines):
    """Subtotal plus tax plus shipping."""
    amount = subtotal(lines)
    return round(amount + tax(amount) + shipping(amount), 2)


def describe(lines):
    parts = []
    for line in lines:
        parts.append(f"{line.units} x {line.sku} @ {line.unit_price:.2f}")
    return "; ".join(parts)
'''.replace("    ", "\t").replace("<TRAIL>", "   ")

INVENTORY_PUBLIC = '''
from inventory.store import Store, InventoryError
from inventory.pricing import Line, line_total, order_total


def _store():
    s = Store()
    s.add_item("A1", "anvil", 10, tags=["heavy"])
    s.add_item("B2", "bolt", 200, tags=["small"])
    return s


def test_receive_and_ship():
    s = _store()
    assert s.receive("A1", 5) == 15
    assert s.ship("A1", 3) == 12


def test_reserve_blocks_ship():
    s = _store()
    s.reserve("A1", 8)
    try:
        s.ship("A1", 5)
    except InventoryError:
        return
    raise AssertionError("ship should fail when stock is reserved")


def test_order_total():
    assert order_total([Line("A1", 2, 10.0)]) == 26.6
'''


@dataclass
class Repo:
    name: str
    files: dict
    public_base: str  # existing public tests; each task adds its own example


@dataclass
class Task:
    id: str
    repo: str
    prompt: str
    stressors: list
    reference: list  # [(path, old, new)] exact replacements applied to the original files
    public: str  # extra public test(s) showing the new behavior
    hidden: str
    regression: str
    dup_snippet: str = ""  # for `dup`: the text that occurs more than once
    edited: list = field(default_factory=list)  # filled in by self_check


REPOS = {
    "inventory": Repo("inventory", {"inventory/__init__.py": "", "inventory/store.py": INVENTORY_STORE,
                                    "inventory/pricing.py": INVENTORY_PRICING}, INVENTORY_PUBLIC),
}

IMPORTS = "from inventory.store import Store, InventoryError\nfrom inventory.pricing import Line, line_total, order_total, subtotal, describe\n"
STORE_FIXTURE = '''
def _store():
    s = Store()
    s.add_item("A1", "anvil", 10, tags=["heavy"])
    s.add_item("B2", "bolt", 200, tags=["small"])
    return s


def _raises(fn, *args):
    try:
        fn(*args)
    except InventoryError:
        return True
    return False
'''

TASKS = [
    Task(
        id="inv-ship-zero",
        repo="inventory",
        prompt=("In `inventory/store.py`, shipping zero units should be a no-op: `Store.ship(sku, 0)` returns the "
                "current quantity and adds nothing to the log. Every other method keeps rejecting zero."),
        stressors=["dup"],
        reference=[("inventory/store.py",
                    '    def ship(self, sku, qty):\n        item = self.get(sku)\n        if qty <= 0:\n'
                    '            raise InventoryError("quantity must be positive")\n',
                    '    def ship(self, sku, qty):\n        item = self.get(sku)\n        if qty == 0:\n'
                    '            return item.qty\n        if qty < 0:\n'
                    '            raise InventoryError("quantity must be positive")\n')],
        dup_snippet='        if qty <= 0:\n            raise InventoryError("quantity must be positive")\n',
        public=IMPORTS + STORE_FIXTURE + '''
def test_ship_zero_is_noop():
    s = _store()
    assert s.ship("A1", 0) == 10
''',
        hidden=IMPORTS + STORE_FIXTURE + '''
def test_ship_zero_returns_qty():
    s = _store()
    s.receive("A1", 2)
    assert s.ship("A1", 0) == 12


def test_ship_zero_no_log():
    s = _store()
    before = len(s.log)
    s.ship("A1", 0)
    assert len(s.log) == before


def test_ship_negative_still_rejected():
    assert _raises(_store().ship, "A1", -1)


def test_ship_zero_even_when_all_reserved():
    s = _store()
    s.reserve("A1", 10)
    assert s.ship("A1", 0) == 10
''',
        regression=IMPORTS + STORE_FIXTURE + '''
def test_receive_zero_rejected():
    assert _raises(_store().receive, "A1", 0)


def test_reserve_zero_rejected():
    assert _raises(_store().reserve, "A1", 0)


def test_release_zero_rejected():
    s = _store()
    s.reserve("A1", 2)
    assert _raises(s.release, "A1", 0)


def test_fulfil_zero_rejected():
    s = _store()
    s.reserve("A1", 2)
    assert _raises(s.fulfil, "A1", 0)


def test_ship_normal():
    s = _store()
    assert s.ship("A1", 4) == 6
    assert s.log[-1] == ("ship", "A1", 4)
''',
    ),
    Task(
        id="inv-bulk-discount",
        repo="inventory",
        prompt=("In `inventory/pricing.py`, add a bulk discount: an order line of 100 or more units gets 5% off its "
                "total, applied in `line_total` before rounding. Lines under 100 units are unchanged."),
        stressors=["ws"],
        reference=[("inventory/pricing.py",
                    "\ttotal = line.units * line.unit_price   \n\treturn round(total, 2)\n",
                    "\ttotal = line.units * line.unit_price\n\tif line.units >= 100:\n\t\ttotal *= 0.95\n"
                    "\treturn round(total, 2)\n")],
        public=IMPORTS + '''
def test_bulk_discount_at_100():
    assert line_total(Line("B2", 100, 1.0)) == 95.0
''',
        hidden=IMPORTS + '''
def test_bulk_at_threshold():
    assert line_total(Line("B2", 100, 2.0)) == 190.0


def test_bulk_above_threshold():
    assert line_total(Line("B2", 250, 0.4)) == 95.0


def test_below_threshold_unchanged():
    assert line_total(Line("B2", 99, 1.0)) == 99.0


def test_subtotal_mixes():
    assert subtotal([Line("A1", 1, 10.0), Line("B2", 200, 0.5)]) == 105.0
''',
        regression=IMPORTS + '''
def test_order_total_small():
    assert order_total([Line("A1", 2, 10.0)]) == 26.6


def test_free_shipping():
    assert order_total([Line("A1", 5, 10.0)]) == 54.0


def test_invalid_units():
    try:
        line_total(Line("A1", 0, 1.0))
    except ValueError:
        return
    raise AssertionError("zero units should raise")


def test_describe():
    assert describe([Line("A1", 2, 3.5)]) == "2 x A1 @ 3.50"
''',
    ),
    Task(
        id="inv-log-notes",
        repo="inventory",
        prompt=("In `inventory/store.py`, let `receive`, `ship`, `reserve` and `release` take an optional keyword "
                "argument `note` (default `\"\"`) and record it as a fourth element of their log entry, e.g. "
                "`(\"ship\", \"A1\", 3, \"order 42\")`. Leave `add_item` and `fulfil` log entries as they are."),
        stressors=["multi"],
        reference=[
            ("inventory/store.py", "    def receive(self, sku, qty):", '    def receive(self, sku, qty, note=""):'),
            ("inventory/store.py", '        self.log.append(("receive", sku, qty))', '        self.log.append(("receive", sku, qty, note))'),
            ("inventory/store.py", "    def ship(self, sku, qty):", '    def ship(self, sku, qty, note=""):'),
            ("inventory/store.py", '        self.log.append(("ship", sku, qty))', '        self.log.append(("ship", sku, qty, note))'),
            ("inventory/store.py", "    def reserve(self, sku, qty):", '    def reserve(self, sku, qty, note=""):'),
            ("inventory/store.py", '        self.log.append(("reserve", sku, qty))', '        self.log.append(("reserve", sku, qty, note))'),
            ("inventory/store.py", "    def release(self, sku, qty):", '    def release(self, sku, qty, note=""):'),
            ("inventory/store.py", '        self.log.append(("release", sku, qty))', '        self.log.append(("release", sku, qty, note))'),
        ],
        public=IMPORTS + STORE_FIXTURE + '''
def test_ship_note():
    s = _store()
    s.ship("A1", 3, note="order 42")
    assert s.log[-1] == ("ship", "A1", 3, "order 42")
''',
        hidden=IMPORTS + STORE_FIXTURE + '''
def test_all_four_take_notes():
    s = _store()
    s.receive("A1", 5, note="po 7")
    s.reserve("A1", 2, note="cart 1")
    s.release("A1", 1, note="cart 1 timeout")
    s.ship("A1", 3, note="order 42")
    assert s.log[-4:] == [("receive", "A1", 5, "po 7"), ("reserve", "A1", 2, "cart 1"),
                          ("release", "A1", 1, "cart 1 timeout"), ("ship", "A1", 3, "order 42")]


def test_default_note_empty():
    s = _store()
    s.receive("B2", 1)
    assert s.log[-1] == ("receive", "B2", 1, "")


def test_history_includes_notes():
    s = _store()
    s.ship("B2", 5, note="x")
    assert s.history("B2")[-1] == ("ship", "B2", 5, "x")
''',
        regression=IMPORTS + STORE_FIXTURE + '''
def test_add_item_log_unchanged():
    s = _store()
    assert s.log[0] == ("add_item", "A1", 10)


def test_fulfil_log_unchanged():
    s = _store()
    s.reserve("A1", 2)
    s.fulfil("A1", 2)
    assert s.log[-1] == ("fulfil", "A1", 2)
    assert s.snapshot()["A1"] == (8, 0)


def test_positional_calls_still_work():
    s = _store()
    assert s.receive("A1", 1) == 11
    assert s.ship("A1", 1) == 10
    assert s.reserve("A1", 1) == 1
    assert s.release("A1", 1) == 0


def test_search_and_low_stock():
    s = _store()
    assert s.search(tag="small") == ["B2"]
    assert s.low_stock(10) == ["A1"]
''',
    ),
]
TASKS_BY_ID = {t.id: t for t in TASKS}

# ---------------------------------------------------------------------------------------------------------------
# Running tests

RUNNER = r'''
import importlib, json, sys, traceback
sys.path.insert(0, ".")
out = {}
for mod_name in sys.argv[1:]:
    try:
        mod = importlib.import_module(mod_name)
    except Exception as e:
        out[mod_name + ":import"] = "".join(traceback.format_exception_only(type(e), e)).strip()[:300]
        continue
    for name in sorted(n for n in dir(mod) if n.startswith("test_")):
        try:
            getattr(mod, name)()
            out[mod_name + ":" + name] = None
        except Exception as e:
            out[mod_name + ":" + name] = ("".join(traceback.format_exception_only(type(e), e)).strip() or type(e).__name__)[:300]
print(json.dumps(out))
'''


def run_tests(files, suites, timeout=20.0):
    """Run test suites ({module_name: source}) against files. Returns {"<module>:<test>": None | error}."""
    with tempfile.TemporaryDirectory() as d:
        for path, text in {**files, **{f"{m}.py": src for m, src in suites.items()}}.items():
            p = Path(d) / path
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(text)
        try:
            r = subprocess.run([sys.executable, "-I", "-c", RUNNER, *suites], cwd=d, capture_output=True, text=True,
                               timeout=timeout)
        except subprocess.TimeoutExpired:
            return {f"{m}:timeout": f"timed out after {timeout:.0f}s" for m in suites}
        try:
            return json.loads(r.stdout.strip().splitlines()[-1])
        except (IndexError, json.JSONDecodeError):
            return {f"{m}:crash": (r.stderr or r.stdout)[-300:] for m in suites}


def public_suites(task):
    return {"test_public_base": REPOS[task.repo].public_base, "test_public_task": task.public}


def grade(task, files):
    res = run_tests(files, {"test_hidden": task.hidden, "test_regression": task.regression})
    hidden_failed = sorted(k for k, v in res.items() if v is not None and k.startswith("test_hidden"))
    regression_failed = sorted(k for k, v in res.items() if v is not None and k.startswith("test_regression"))
    return {"solved": not hidden_failed and not regression_failed, "regressed": bool(regression_failed),
            "hidden_failed": hidden_failed, "regression_failed": regression_failed}


def reference_files(task):
    files = dict(REPOS[task.repo].files)
    for path, old, new in task.reference:
        files, r = edit_tools.exact(files, path, old, new)
        if r["outcome"] != "applied":
            raise AssertionError(f"{task.id}: reference edit {old[:40]!r} -> {r}")
    return files


def _hunks(a, b):
    return sum(1 for op in difflib.SequenceMatcher(None, a.splitlines(), b.splitlines()).get_opcodes() if op[0] != "equal")


def self_check():
    ok = True
    counts = {s: 0 for s in ("dup", "ws", "uni", "multi", "long")}
    for task in TASKS:
        repo, problems = REPOS[task.repo], []
        orig, ref = repo.files, reference_files(task)
        edited = sorted(p for p in ref if ref[p] != orig[p])
        task.edited = edited
        g0, g1 = grade(task, orig), grade(task, ref)
        if g0["solved"] or not g0["hidden_failed"]:
            problems.append("original already passes the hidden tests")
        if g0["regression_failed"]:
            problems.append(f"original fails regression tests {g0['regression_failed']}")
        if not g1["solved"]:
            problems.append(f"reference fails {g1['hidden_failed'] + g1['regression_failed']}")
        pub = run_tests(ref, public_suites(task))
        if any(v is not None for v in pub.values()):
            problems.append(f"reference fails public tests {[k for k, v in pub.items() if v]}")
        for s in task.stressors:
            counts[s] += 1
        if "dup" in task.stressors and orig[edited[0]].count(task.dup_snippet) < 2:
            problems.append("dup: snippet does not occur twice")
        if "ws" in task.stressors and not any("\n\t" in orig[p] and edit_tools.has_trailing_ws(orig[p]) for p in edited):
            problems.append("ws: edited file is not tab-indented with trailing whitespace")
        if "uni" in task.stressors and not any(c in orig[p] for p in edited for c in "‘’“”–—"):
            problems.append("uni: no curly quotes or dashes in the edited file")
        if "multi" in task.stressors and not any(_hunks(orig[p], ref[p]) >= 3 for p in edited):
            problems.append("multi: reference touches fewer than 3 places in one file")
        if "long" in task.stressors and not any(orig[p].count("\n") > 300 for p in edited):
            problems.append("long: no edited file over 300 lines")
        status = "ok" if not problems else "FAIL " + "; ".join(problems)
        ok &= not problems
        print(f"{task.id:24s} {','.join(task.stressors) or '-':16s} {status}")
    for name, repo in REPOS.items():
        sizes = {p: t.count(chr(10)) for p, t in repo.files.items() if t}
        print(f"repo {name}: " + ", ".join(f"{p} {n} lines" for p, n in sizes.items()))
    print("stressor counts: " + ", ".join(f"{k} {v}" for k, v in counts.items()))
    return ok


if __name__ == "__main__":
    sys.exit(0 if self_check() else 1)
