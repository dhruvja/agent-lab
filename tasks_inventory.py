"""Experiment 4 trial repo: inventory (a stateful service). Its tasks are the Phase 01 trial tasks."""
from edit_types import Repo, Task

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


REPO = Repo("inventory", {"inventory/__init__.py": "", "inventory/store.py": INVENTORY_STORE,
                            "inventory/pricing.py": INVENTORY_PRICING}, INVENTORY_PUBLIC)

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
        trial=True,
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
        trial=True,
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
        trial=True,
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
