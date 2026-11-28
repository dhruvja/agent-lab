"""Unit tests for edit_tools.py, one or more cases per stressor. Run: uv run python -m unittest test_edit_tools -v"""
import unittest

import edit_tools as T

DUP = '''def ship(qty):
    if qty <= 0:
        raise ValueError("quantity must be positive")
    return qty


def reserve(qty):
    if qty <= 0:
        raise ValueError("quantity must be positive")
    return qty
'''

TABS = "def price(units, unit_price):\n\ttotal = units * unit_price   \n\tif units > 10:\n\t\ttotal *= 0.9\n\treturn total\n"

UNI = 'def msg():\n    return "can’t ship – out of stock"\n'


class Exact(unittest.TestCase):
    def test_applies_unique(self):
        f, r = T.exact({"a.py": "x = 1\ny = 2\n"}, "a.py", "y = 2", "y = 3")
        self.assertEqual(r["outcome"], "applied")
        self.assertEqual(f["a.py"], "x = 1\ny = 3\n")

    def test_dup_is_ambiguous(self):
        files = {"s.py": DUP}
        f, r = T.exact(files, "s.py", '    if qty <= 0:\n        raise ValueError("quantity must be positive")', "    pass")
        self.assertEqual(r["outcome"], "ambiguous")
        self.assertIs(f, files)

    def test_dup_with_context_applies(self):
        f, r = T.exact({"s.py": DUP}, "s.py", "def ship(qty):\n    if qty <= 0:", "def ship(qty):\n    if qty < 0:")
        self.assertEqual(r["outcome"], "applied")
        self.assertEqual(f["s.py"].count("if qty < 0:"), 1)

    def test_ws_spaces_for_tabs_misses(self):
        _, r = T.exact({"p.py": TABS}, "p.py", "    total = units * unit_price", "x")
        self.assertEqual(r["outcome"], "no_match")

    def test_uni_straight_quote_misses(self):
        _, r = T.exact({"m.py": UNI}, "m.py", "can't ship", "cannot ship")
        self.assertEqual(r["outcome"], "no_match")

    def test_bad_path_and_empty(self):
        self.assertEqual(T.exact({}, "nope.py", "a", "b")[1]["outcome"], "bad_path")
        self.assertEqual(T.exact({"a.py": "a"}, "a.py", "", "b")[1]["outcome"], "no_match")


class Fuzzy(unittest.TestCase):
    def test_stage1_exact(self):
        _, r = T.fuzzy({"a.py": "x = 1\n"}, "a.py", "x = 1", "x = 2")
        self.assertEqual((r["outcome"], r["stage"]), ("applied", 1))

    def test_stage2_trailing_ws(self):
        f, r = T.fuzzy({"p.py": TABS}, "p.py", "\ttotal = units * unit_price\n\tif units > 10:", "\ttotal = units * unit_price\n\tif units >= 10:")
        self.assertEqual((r["outcome"], r["stage"]), ("applied", 2))
        self.assertIn("\tif units >= 10:\n", f["p.py"])

    def test_stage3_reindents_spaces_to_tabs(self):
        old = "    if units > 10:\n        total *= 0.9"
        new = "    if units > 10:\n        total *= 0.85\n    elif units > 5:\n        total *= 0.95"
        f, r = T.fuzzy({"p.py": TABS}, "p.py", old, new)
        self.assertEqual((r["outcome"], r["stage"]), ("applied", 3))
        self.assertIn("\tif units > 10:\n\t\ttotal *= 0.85\n\telif units > 5:\n\t\ttotal *= 0.95\n", f["p.py"])
        compile(f["p.py"], "p.py", "exec")  # no TabError

    def test_stage3_block_from_unindented_def_keeps_tabs(self):
        old = "def price(units, unit_price):\n    total = units * unit_price"  # space-indented copy of a tab file
        new = "def price(units, unit_price):\n    total = units * unit_price * 2"
        f, r = T.fuzzy({"p.py": TABS}, "p.py", old, new)
        self.assertEqual((r["outcome"], r["stage"]), ("applied", 3))
        self.assertIn("\n\ttotal = units * unit_price * 2\n", f["p.py"])

    def test_stage3_dup_is_ambiguous(self):
        old = 'if qty <= 0:\n    raise ValueError("quantity must be positive")'  # dedented copy of a duplicated block
        _, r = T.fuzzy({"s.py": DUP}, "s.py", old, "pass")
        self.assertEqual((r["outcome"], r["stage"]), ("ambiguous", 3))

    def test_stage4_unicode(self):
        f, r = T.fuzzy({"m.py": UNI}, "m.py", '    return "can\'t ship - out of stock"', '    return "cannot ship - out of stock"')
        self.assertEqual((r["outcome"], r["stage"]), ("applied", 4))
        self.assertIn('"cannot ship - out of stock"', f["m.py"])

    def test_stage5_near_match(self):
        src = "def area(w, h):\n    return w * h\n\n\ndef perimeter(w, h):\n    return 2 * (w + h)\n"
        f, r = T.fuzzy({"g.py": src}, "g.py", "def perimeter(w, h):\n    return 2 * (w+h)", "def perimeter(w, h):\n    return 2 * w + 2 * h")
        self.assertEqual((r["outcome"], r["stage"]), ("applied", 5))
        self.assertIn("return 2 * w + 2 * h", f["g.py"])
        self.assertIn("return w * h", f["g.py"])

    def test_no_match(self):
        _, r = T.fuzzy({"a.py": "x = 1\n"}, "a.py", "something else entirely", "y")
        self.assertEqual(r["outcome"], "no_match")

    def test_safe_keeps_ws_and_indent_stages(self):
        _, r = T.fuzzy({"p.py": TABS}, "p.py", "    if units > 10:\n        total *= 0.9", "    pass", max_stage=3)
        self.assertEqual((r["outcome"], r["stage"]), ("applied", 3))

    def test_safe_skips_unicode_and_similarity(self):
        files = {"m.py": UNI}
        f, r = T.fuzzy(files, "m.py", '    return "can\'t ship - out of stock"', '    return "x"', max_stage=3)
        self.assertEqual(r["outcome"], "no_match")
        self.assertIs(f, files)
        src = {"g.py": "def perimeter(w, h):\n    return 2 * (w + h)\n"}
        _, r = T.fuzzy(src, "g.py", "def perimeter(w, h):\n    return 2 * (w+h)", "pass", max_stage=3)
        self.assertEqual(r["outcome"], "no_match")

    def test_multi_sequential_edits(self):
        files = {"s.py": DUP}
        files, r1 = T.fuzzy(files, "s.py", "def ship(qty):", "def ship(qty, note=''):")
        files, r2 = T.fuzzy(files, "s.py", "def reserve(qty):", "def reserve(qty, note=''):")
        self.assertEqual([r1["outcome"], r2["outcome"]], ["applied", "applied"])
        self.assertEqual(files["s.py"].count("note=''"), 2)


class Lines(unittest.TestCase):
    def test_replace_range(self):
        f, r = T.lines({"a.py": "a\nb\nc\n"}, "a.py", 2, 2, "B1\nB2")
        self.assertEqual(r["outcome"], "applied")
        self.assertEqual(f["a.py"], "a\nB1\nB2\nc\n")

    def test_out_of_range(self):
        self.assertEqual(T.lines({"a.py": "a\nb\n"}, "a.py", 2, 5, "x")[1]["outcome"], "out_of_range")
        self.assertEqual(T.lines({"a.py": "a\nb\n"}, "a.py", 0, 1, "x")[1]["outcome"], "out_of_range")

    def test_multi_stale_numbers_hit_wrong_lines(self):
        # both edits planned from the original numbering; the first inserts a line, so the second lands one line early
        files = {"s.py": DUP}
        files, _ = T.lines(files, "s.py", 1, 1, "def ship(qty):\n    # shipping")
        files, r = T.lines(files, "s.py", 7, 7, "def reserve(qty, note=''):")
        self.assertEqual(r["outcome"], "applied")
        self.assertNotIn("def reserve(qty, note=''):\n    if qty <= 0:", files["s.py"])

    def test_numbered(self):
        self.assertEqual(T.numbered("a\nb\n"), "1| a\n2| b")


class Whole(unittest.TestCase):
    def test_whole(self):
        f, r = T.whole({"a.py": "x"}, "a.py", "y")
        self.assertEqual((r["outcome"], f["a.py"]), ("applied", "y"))
        self.assertEqual(T.whole({}, "a.py", "y")[1]["outcome"], "bad_path")


if __name__ == "__main__":
    unittest.main()
