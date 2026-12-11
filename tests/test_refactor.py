import textwrap
import unittest

from codelens.refactor import (
    ExtractMethodRefactoring,
    Refactorer,
    RefactoringError,
    RenameRefactoring,
)
from tests.helpers import TempRepoTestCase

SHOP = textwrap.dedent("""
    class Cart:
        def __init__(self, items, tax):
            self.items = items
            self.tax = tax

        def report(self, discount):
            total = 0
            names = []
            for name, price in self.items:
                if price > 100:
                    price = price - discount
                total += price
                names.append(name)
            taxed = total * (1 + self.tax)
            return taxed, names


    def helper(x):
        y = x + 1
        z = y * 2
        return z
    """).lstrip("\n")


def run(source):
    namespace = {}
    exec(compile(source, "<test>", "exec"), namespace)
    return namespace


class RenameTests(TempRepoTestCase):
    def test_rename_across_files_skips_strings_and_comments(self):
        self.write("a.py", "def old_name():\n    return 'old_name'  # old_name\n")
        self.write("b.py", "from a import old_name\nold_name()\n")
        cmd = RenameRefactoring(self.root, "old_name", "new_name")
        cmd.execute()
        self.assertEqual(
            (self.root / "a.py").read_text(),
            "def new_name():\n    return 'old_name'  # old_name\n",
        )
        self.assertIn("new_name()", (self.root / "b.py").read_text())

    def test_undo_restores_files(self):
        path = self.write("a.py", "value = 1\nprint(value)\n")
        cmd = RenameRefactoring(self.root, "value", "amount")
        cmd.execute()
        self.assertIn("amount", path.read_text())
        cmd.undo()
        self.assertEqual(path.read_text(), "value = 1\nprint(value)\n")

    def test_rename_limited_to_one_file(self):
        self.write("a.py", "x = 1\n")
        self.write("b.py", "x = 2\n")
        RenameRefactoring(self.root, "x", "y", file="a.py").execute()
        self.assertEqual((self.root / "a.py").read_text(), "y = 1\n")
        self.assertEqual((self.root / "b.py").read_text(), "x = 2\n")

    def test_errors(self):
        self.write("a.py", "x = 1\ny = 2\n")
        cases = [
            ("x", "class"),  # keyword
            ("x", "1bad"),  # not an identifier
            ("x", "x"),  # same name
            ("missing", "other"),  # not found
            ("x", "y"),  # clash
        ]
        for old, new in cases:
            with self.subTest(old=old, new=new):
                with self.assertRaises(RefactoringError):
                    RenameRefactoring(self.root, old, new).execute()
        with self.assertRaises(RefactoringError):
            RenameRefactoring(self.root, "x", "z", file="nope.py").execute()
        with self.assertRaises(RefactoringError):
            RenameRefactoring(self.root, "x", "z", file="../outside.py").execute()

    def test_undo_before_execute_fails(self):
        self.write("a.py", "x = 1\n")
        with self.assertRaises(RefactoringError):
            RenameRefactoring(self.root, "x", "z").undo()

    def test_cannot_execute_twice(self):
        self.write("a.py", "x = 1\n")
        cmd = RenameRefactoring(self.root, "x", "z")
        cmd.execute()
        with self.assertRaises(RefactoringError):
            cmd.execute()


class ExtractMethodTests(TempRepoTestCase):
    def extract(self, function, start, end, name="extracted", source=SHOP):
        path = self.write("shop.py", source)
        cmd = ExtractMethodRefactoring(self.root, "shop.py", function, start, end, name)
        return path, cmd

    def test_extract_from_method_preserves_behaviour(self):
        path, cmd = self.extract("Cart.report", 9, 14, "compute_total")
        before = run(SHOP)["Cart"]([("a", 150), ("b", 20)], 0.1).report(10)
        cmd.execute()
        new_source = path.read_text()
        self.assertIn("def compute_total(self, discount, total, names):", new_source)
        self.assertIn("taxed = self.compute_total(discount, total, names)", new_source)
        after = run(new_source)["Cart"]([("a", 150), ("b", 20)], 0.1).report(10)
        self.assertEqual(before, after)

    def test_extract_from_plain_function(self):
        path, cmd = self.extract("helper", 19, 20, "double_it")
        cmd.execute()
        source = path.read_text()
        self.assertIn("z = double_it(x)", source)
        self.assertEqual(run(source)["helper"](3), 8)

    def test_extract_generator_scope(self):
        source = (
            "def f(xs, limit):\n"
            "    check = any(b > limit for a, b in xs)\n"
            "    pairs = [(a, b) for a, b in xs]\n"
            "    return check, pairs\n"
        )
        path, cmd = self.extract("f", 2, 2, "check_part", source)
        cmd.execute()
        args = ([(1, 5), (2, 9)], 6)
        self.assertEqual(
            run(source)["f"](*args),
            run(path.read_text())["f"](*args),
        )

    def test_extract_list_comprehension_scope(self):
        self._check_comprehension("[x * factor for x in xs]")

    def test_extract_set_comprehension_scope(self):
        self._check_comprehension("{x * factor for x in xs}")

    def test_extract_dict_comprehension_scope(self):
        self._check_comprehension("{x: x * factor for x in xs}")

    def _check_comprehension(self, expression):
        source = (
            "def f(xs, factor):\n"
            f"    result = {expression}\n"
            "    x = 10\n"
            "    return result, x\n"
        )
        path, cmd = self.extract("f", 2, 2, "part", source)
        cmd.execute()
        self.assertEqual(
            run(source)["f"]([1, 2, 3], 2),
            run(path.read_text())["f"]([1, 2, 3], 2),
        )

    def test_extract_lambda_scope(self):
        source = (
            "def f(x, factor):\n"
            "    result = (lambda x: x * factor)(3)\n"
            "    return result, x\n"
        )
        path, cmd = self.extract("f", 2, 2, "part", source)
        cmd.execute()
        updated = path.read_text()
        self.assertIn("def part(factor):", updated)
        self.assertEqual(run(source)["f"](9, 2), run(updated)["f"](9, 2))

    def test_undo_restores_original(self):
        path, cmd = self.extract("Cart.report", 9, 14)
        cmd.execute()
        cmd.undo()
        self.assertEqual(path.read_text(), SHOP)

    def test_method_name_without_class_prefix(self):
        _, cmd = self.extract("report", 9, 14)
        cmd.execute()

    def test_rejects_bad_ranges_and_names(self):
        bad = [
            ("Cart.report", 9, 12, "x1"),  # cuts through a loop
            ("Cart.report", 1, 3, "x2"),  # outside the function
            ("Cart.nope", 9, 14, "x3"),  # unknown function
            ("Cart.report", 9, 14, "not valid"),  # bad identifier
            ("Cart.report", 9, 14, "report"),  # name taken
            ("nope", 1, 2, "x4"),
        ]
        for function, start, end, name in bad:
            with self.subTest(function=function, start=start, end=end, name=name):
                path, cmd = self.extract(function, start, end, name)
                with self.assertRaises(RefactoringError):
                    cmd.execute()
                self.assertEqual(path.read_text(), SHOP)  # nothing was written

    def test_rejects_return_inside_block(self):
        source = "def f(x):\n    a = 1\n    if x:\n        return a\n    return 0\n"
        _, cmd = self.extract("f", 3, 4, "part", source)
        with self.assertRaises(RefactoringError):
            cmd.execute()

    def test_rejects_break_outside_loop_but_allows_inside(self):
        ok = "def f(xs):\n    n = 0\n    for x in xs:\n        if x:\n            break\n        n += 1\n    return n\n"
        _, cmd = self.extract("f", 3, 6, "loop_part", ok)
        cmd.execute()  # the whole loop contains its own break
        bad = "def f(xs):\n    for x in xs:\n        y = 1\n        if x:\n            break\n"
        _, cmd = self.extract("f", 4, 5, "bad_part", bad)
        with self.assertRaises(RefactoringError):
            cmd.execute()

    def test_rejects_static_methods(self):
        source = "class A:\n    @staticmethod\n    def f(x):\n        y = x\n        z = y\n        return z\n"
        _, cmd = self.extract("A.f", 4, 5, "part", source)
        with self.assertRaises(RefactoringError):
            cmd.execute()

    def test_ambiguous_method_name(self):
        source = (
            "class A:\n    def f(self):\n        pass\n\nclass B:\n    def f(self):\n        pass\n"
        )
        _, cmd = self.extract("f", 3, 3, "part", source)
        with self.assertRaises(RefactoringError):
            cmd.execute()

    def test_crlf_line_endings_are_kept(self):
        path = self.root / "shop.py"
        path.write_bytes(SHOP.replace("\n", "\r\n").encode())
        cmd = ExtractMethodRefactoring(self.root, "shop.py", "helper", 19, 20, "dbl")
        cmd.execute()
        data = path.read_bytes()
        self.assertNotIn(b"\n", data.replace(b"\r\n", b""))

    def test_syntax_error_file(self):
        self.write("broken.py", "def f(:\n")
        cmd = ExtractMethodRefactoring(self.root, "broken.py", "f", 1, 1, "x")
        with self.assertRaises(RefactoringError):
            cmd.execute()


class RefactorerTests(TempRepoTestCase):
    def test_apply_returns_comparison_and_undo_works(self):
        path = self.write("shop.py", SHOP)
        refactorer = Refactorer(self.root)
        cmd = ExtractMethodRefactoring(self.root, "shop.py", "Cart.report", 9, 14, "calc")
        comparison = refactorer.apply(cmd)
        labels = [row[0] for row in comparison.rows()]
        self.assertIn("Max complexity", labels)
        self.assertEqual(len(refactorer.history()), 1)
        self.assertEqual(refactorer.undo_last(), cmd.description)
        self.assertEqual(path.read_text(), SHOP)
        self.assertEqual(refactorer.history(), [])

    def test_undo_from_a_new_session_restores_from_disk(self):
        path = self.write("a.py", "x = 1\nprint(x)\n")
        Refactorer(self.root).apply(RenameRefactoring(self.root, "x", "y"))
        self.assertIn("y", path.read_text())
        Refactorer(self.root).undo_last()  # fresh object, like a new CLI run
        self.assertEqual(path.read_text(), "x = 1\nprint(x)\n")

    def test_undo_with_empty_history(self):
        with self.assertRaises(RefactoringError):
            Refactorer(self.root).undo_last()

    def test_undo_order_is_last_in_first_out(self):
        path = self.write("a.py", "x = 1\ny = x\n")
        refactorer = Refactorer(self.root)
        refactorer.apply(RenameRefactoring(self.root, "x", "a"))
        refactorer.apply(RenameRefactoring(self.root, "a", "b"))
        refactorer.undo_last()
        self.assertEqual(path.read_text(), "a = 1\ny = a\n")
        refactorer.undo_last()
        self.assertEqual(path.read_text(), "x = 1\ny = x\n")


if __name__ == "__main__":
    unittest.main()
