import textwrap
import unittest

from codelens.parser import ParserFactory
from codelens.parser.parser_factory import UnsupportedLanguageError
from codelens.parser.python_parser import PythonParser
from tests.helpers import TempRepoTestCase

SAMPLE = textwrap.dedent(
    '''
    import os
    from collections import OrderedDict
    from . import sibling

    class Base:
        kind = "base"

    class Child(Base):
        helper: "Base"

        def __init__(self, repo: Base):
            self.repo = repo
            self.engine = Engine()

        def run(self, a, *args, flag=False, **kw):
            return a

    class Engine:
        pass

    def top_level(x):
        return x
    '''
)


class ParserTests(TempRepoTestCase):
    def test_parse_source_extracts_structure(self):
        module = PythonParser().parse_source(SAMPLE, "pkg/mod.py")
        self.assertEqual(module.name, "pkg.mod")
        names = [c.name for c in module.classes]
        self.assertEqual(names, ["Base", "Child", "Engine"])
        child = module.classes[1]
        self.assertEqual(child.bases, ["Base"])
        self.assertIn("repo", child.attributes)
        self.assertIn("engine", child.attributes)
        self.assertIn("Engine", child.references)
        self.assertIn("Base", child.references)
        self.assertEqual([m.name for m in child.methods], ["__init__", "run"])
        self.assertEqual(child.methods[1].params, ["self", "a", "*args", "flag", "**kw"])
        self.assertEqual([f.name for f in module.functions], ["top_level"])

    def test_relative_import_is_resolved(self):
        module = PythonParser().parse_source(SAMPLE, "pkg/mod.py")
        targets = {i.module for i in module.imports}
        self.assertEqual(targets, {"os", "collections", "pkg"})

    def test_package_init_naming(self):
        module = PythonParser().parse_source("x = 1\n", "pkg/__init__.py")
        self.assertEqual(module.name, "pkg")
        self.assertTrue(module.is_package)

    def test_nested_classes_get_qualified_names(self):
        code = "class A:\n    class B:\n        pass\n"
        module = PythonParser().parse_source(code, "a.py")
        self.assertEqual([c.name for c in module.classes], ["A", "A.B"])

    def test_syntax_error_file_is_skipped_not_fatal(self):
        self.write("good.py", "def f():\n    return 1\n")
        self.write("bad.py", "def broken(:\n")
        project = PythonParser().parse_project(self.root)
        self.assertEqual([m.name for m in project.modules], ["good"])
        self.assertEqual(len(project.skipped), 1)
        self.assertEqual(project.skipped[0][0], "bad.py")

    def test_ignored_folders_are_not_scanned(self):
        self.write("a.py", "x = 1\n")
        self.write("venv/lib.py", "y = 2\n")
        self.write(".git/hook.py", "z = 3\n")
        project = PythonParser().parse_project(self.root)
        self.assertEqual([m.name for m in project.modules], ["a"])

    def test_loc_ignores_blank_and_comment_lines(self):
        module = PythonParser().parse_source("# c\n\nx = 1\n\ny = 2\n", "m.py")
        self.assertEqual(module.loc, 2)
        self.assertEqual(module.total_lines, 5)

    def test_module_dependencies(self):
        self.write("app/__init__.py", "")
        self.write("app/a.py", "from app import b\nimport app.c\n")
        self.write("app/b.py", "")
        self.write("app/c.py", "from .b import thing\n")
        deps = PythonParser().parse_project(self.root).module_dependencies()
        self.assertEqual(deps["app.a"], {"app.b", "app.c"})
        self.assertEqual(deps["app.c"], {"app.b"})

    def test_src_layout_suffix_matching(self):
        self.write("src/pkg/__init__.py", "")
        self.write("src/pkg/a.py", "import pkg.b\n")
        self.write("src/pkg/b.py", "")
        deps = PythonParser().parse_project(self.root).module_dependencies()
        self.assertEqual(deps["src.pkg.a"], {"src.pkg.b"})


class FactoryTests(unittest.TestCase):
    def test_creates_python_parser(self):
        self.assertIsInstance(ParserFactory.create("Python"), PythonParser)

    def test_unknown_language_raises(self):
        with self.assertRaises(UnsupportedLanguageError):
            ParserFactory.create("cobol")

    def test_register_new_language(self):
        ParserFactory.register("fake", PythonParser)
        self.addCleanup(ParserFactory._registry.pop, "fake")
        self.assertIn("fake", ParserFactory.supported_languages())


if __name__ == "__main__":
    unittest.main()
