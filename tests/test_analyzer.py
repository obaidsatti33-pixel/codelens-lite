import ast
import textwrap
import unittest

from codelens.analyzer import SmellDetector, SmellRule, analyze_project, compute_metrics
from codelens.analyzer.metrics import count_loc, cyclomatic_complexity
from codelens.analyzer.rules import (
    DUPLICATE_CODE,
    GOD_CLASS,
    HIGH_COUPLING,
    LONG_METHOD,
    Smell,
)
from codelens.analyzer.suggestions import build_suggestions, find_extract_candidate
from codelens.config import Config, ConfigError
from codelens.parser import ParserFactory
from tests.helpers import TempRepoTestCase


def complexity_of(code):
    return cyclomatic_complexity(ast.parse(code).body[0])


class MetricsTests(unittest.TestCase):
    def test_complexity_counts_decisions(self):
        self.assertEqual(complexity_of("def f():\n    return 1"), 1)
        self.assertEqual(complexity_of("def f(a):\n    if a:\n        return 1\n    return 2"), 2)
        code = "def f(a, b):\n    for i in a:\n        if i and b:\n            pass\n"
        self.assertEqual(complexity_of(code), 4)
        code = "def f(a):\n    try:\n        pass\n    except E:\n        pass\n    return [x for x in a if x]"
        self.assertEqual(complexity_of(code), 4)

    def test_complexity_of_none_is_one(self):
        self.assertEqual(cyclomatic_complexity(None), 1)

    def test_count_loc(self):
        self.assertEqual(count_loc(["a = 1", "", "  # note", "b = 2"]), 2)


class MetricsProjectTests(TempRepoTestCase):
    def test_project_metrics(self):
        self.write(
            "m.py",
            """
            import os, sys
            class A:
                def one(self):
                    if self: return 1
                def two(self): return 2
            def util(x):
                return x
            """,
        )
        project = ParserFactory.create().parse_project(self.root)
        metrics = compute_metrics(project)
        self.assertEqual(metrics.class_count, 1)
        self.assertEqual(metrics.method_count, 2)
        self.assertEqual(metrics.function_count, 1)
        self.assertEqual(metrics.modules[0].coupling, 2)
        self.assertEqual(metrics.max_complexity, 2)
        self.assertEqual(metrics.average_complexity, 1.33)
        self.assertEqual(metrics.to_dict()["summary"]["classes"], 1)

    def test_empty_project(self):
        project = ParserFactory.create().parse_project(self.root)
        metrics = compute_metrics(project)
        self.assertEqual(metrics.average_complexity, 0.0)
        self.assertEqual(metrics.max_complexity, 0)


class RuleTests(TempRepoTestCase):
    def detect(self, **overrides):
        project = ParserFactory.create().parse_project(self.root)
        return SmellDetector(Config().with_overrides(**overrides)).detect(project)

    def kinds(self, smells):
        return [s.kind for s in smells]

    def test_long_method_by_lines(self):
        body = "\n".join(f"    x{i} = {i}" for i in range(12))
        self.write("m.py", f"def long_one():\n{body}\n")
        smells = self.detect(max_method_lines=10)
        self.assertEqual(self.kinds(smells), [LONG_METHOD])
        self.assertIn("lines", smells[0].message)

    def test_long_method_by_complexity(self):
        self.write(
            "m.py", "def f(a):\n" + "".join(f"    if a == {i}:\n        a += 1\n" for i in range(5))
        )
        smells = self.detect(max_complexity=3)
        self.assertEqual(self.kinds(smells), [LONG_METHOD])
        self.assertIn("complexity", smells[0].message)

    def test_short_method_is_fine(self):
        self.write("m.py", "def f():\n    return 1\n")
        self.assertEqual(self.detect(), [])

    def test_god_class_by_methods(self):
        methods = "\n".join(f"    def m{i}(self): pass" for i in range(6))
        self.write("m.py", f"class Big:\n{methods}\n")
        smells = self.detect(max_class_methods=5)
        self.assertEqual(self.kinds(smells), [GOD_CLASS])

    def test_god_class_by_loc(self):
        body = "\n".join(f"    a{i} = {i}" for i in range(12))
        self.write("m.py", f"class Big:\n{body}\n")
        smells = self.detect(max_class_loc=10)
        self.assertEqual(self.kinds(smells), [GOD_CLASS])
        self.assertIn("lines", smells[0].message)

    def test_high_coupling(self):
        self.write("m.py", "import os, sys, re, json\n")
        self.assertEqual(self.kinds(self.detect(max_imports=3)), [HIGH_COUPLING])
        self.assertEqual(self.detect(max_imports=4), [])

    def test_future_import_not_counted(self):
        self.write("m.py", "from __future__ import annotations\nimport os\n")
        self.assertEqual(self.detect(max_imports=1), [])

    def test_duplicate_code_across_files(self):
        block = textwrap.dedent("""
            def calculate(values):
                total = 0
                for value in values:
                    total += value * 2
                return total
            """)
        self.write("a.py", block)
        self.write("b.py", "x = 1\n" + block)
        smells = self.detect()
        self.assertEqual(self.kinds(smells), [DUPLICATE_CODE])
        self.assertIn("b.py", smells[0].message)

    def test_duplicate_ignores_whitespace_and_comments(self):
        a = "def f(v):\n    t = 0\n    for i in v:\n        t += i * 2\n    return t\n"
        b = "def f(v):\n    t   =  0\n\n    # comment\n    for i in v:\n        t += i * 2\n    return t\n"
        self.write("a.py", a)
        self.write("b.py", b)
        self.assertEqual(self.kinds(self.detect()).count(DUPLICATE_CODE), 1)

    def test_duplicate_threshold_is_configurable(self):
        block = "a = compute(1)\nb = compute(2)\nc = a + b\nreturn_value = c * 10\n"
        self.write("a.py", block)
        self.write("b.py", block)
        self.assertEqual(self.detect(), [])
        self.assertEqual(self.kinds(self.detect(duplicate_min_lines=4)), [DUPLICATE_CODE])

    def test_multiline_import_lists_are_not_duplicates(self):
        imports = "from pkg import (\n    alpha,\n    beta,\n    gamma,\n    delta,\n)\n"
        self.write("a.py", imports)
        self.write("b.py", imports)
        self.assertEqual(self.detect(), [])

    def test_custom_rule_can_be_plugged_in(self):
        class AlwaysRule(SmellRule):
            name = "Always"

            def check(self, project, config):
                return [Smell("Always", "x.py", 1, "x", "demo", 2, 1)]

        self.write("m.py", "x = 1\n")
        project = ParserFactory.create().parse_project(self.root)
        detector = SmellDetector()
        detector.add_rule(AlwaysRule())
        self.assertEqual(self.kinds(detector.detect(project)), ["Always"])


class SuggestionTests(TempRepoTestCase):
    def test_suggestions_are_ranked_by_impact(self):
        body = "\n".join(f"    x{i} = {i}" for i in range(20))
        self.write("m.py", f"def small_issue():\n{body}\nimport os, sys, re\n")
        self.write("n.py", "import os, sys, re, json, math, csv\n")
        project = ParserFactory.create().parse_project(self.root)
        result = analyze_project(project, Config(max_method_lines=10, max_imports=3))
        impacts = [s.impact for s in result.suggestions]
        self.assertEqual(impacts, sorted(impacts, reverse=True))
        self.assertGreaterEqual(len(result.suggestions), 2)
        self.assertEqual(result.smell_counts[LONG_METHOD], 1)

    def test_extract_candidate_and_command(self):
        code = (
            "def f(items):\n    total = 0\n"
            + "".join(f"    t{i} = {i}\n" for i in range(5))
            + "    for i in items:\n        total += i\n        total += 1\n    return total\n"
        )
        self.write("m.py", code)
        project = ParserFactory.create().parse_project(self.root)
        method = project.all_methods()[0]
        self.assertEqual(find_extract_candidate(method), (8, 10))
        result = analyze_project(project, Config(max_method_lines=5))
        self.assertIn("refactor extract", result.suggestions[0].command)

    def test_no_candidate_for_flat_function(self):
        self.write("m.py", "def f():\n    a = 1\n    b = 2\n    return a + b\n")
        project = ParserFactory.create().parse_project(self.root)
        self.assertIsNone(find_extract_candidate(project.all_methods()[0]))
        self.assertEqual(build_suggestions(project, []), [])


class ConfigTests(TempRepoTestCase):
    def test_defaults_match_brief(self):
        config = Config()
        self.assertEqual(
            (
                config.max_method_lines,
                config.max_complexity,
                config.max_class_methods,
                config.max_class_loc,
                config.max_imports,
                config.duplicate_min_lines,
            ),
            (30, 10, 15, 400, 8, 5),
        )

    def test_from_file_flat_and_nested(self):
        flat = self.write("flat.json", '{"max_imports": 3}')
        nested = self.write("nested.json", '{"thresholds": {"max_imports": 4}}')
        self.assertEqual(Config.from_file(flat).max_imports, 3)
        self.assertEqual(Config.from_file(nested).max_imports, 4)

    def test_invalid_configs(self):
        bad_json = self.write("bad.json", "{not json")
        unknown = self.write("unknown.json", '{"nope": 1}')
        negative = self.write("neg.json", '{"max_imports": 0}')
        not_obj = self.write("list.json", "[1]")
        for path in (bad_json, unknown, negative, not_obj):
            with self.assertRaises(ConfigError):
                Config.from_file(path)
        with self.assertRaises(ConfigError):
            Config.from_file(self.root / "missing.json")
        with self.assertRaises(ConfigError):
            Config().with_overrides(nope=1)

    def test_overrides_skip_none(self):
        config = Config().with_overrides(max_imports=2, max_class_loc=None)
        self.assertEqual((config.max_imports, config.max_class_loc), (2, 400))


if __name__ == "__main__":
    unittest.main()
