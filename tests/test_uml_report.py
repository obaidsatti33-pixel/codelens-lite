import json
import unittest

from codelens.analyzer import analyze_project
from codelens.config import Config
from codelens.parser import ParserFactory
from codelens.report import html_report, text_report, write_reports
from codelens.uml import DiagramGenerator
from codelens.uml.base import display_member, safe_id, visibility
from codelens.uml.mermaid_writer import MermaidWriter
from codelens.uml.plantuml_writer import PlantUMLWriter
from tests.helpers import TempRepoTestCase

CODE = """
class Animal:
    def __init__(self, name):
        self.name = name
        self._secret = 1

    def speak(self, loud=False):
        return ""

    def _hidden(self):
        return 1

class Dog(Animal):
    def __init__(self, name, owner: "Owner"):
        super().__init__(name)
        self.owner = owner
        self.tail = Tail()

class Owner(Exception):
    pass

class Tail:
    pass
"""


class UmlTests(TempRepoTestCase):
    def setUp(self):
        super().setUp()
        self.write("zoo/__init__.py", "")
        self.write("zoo/animals.py", CODE)
        self.write("zoo/main.py", "from zoo import animals\nimport os\n")
        self.project = ParserFactory.create().parse_project(self.root)

    def test_plantuml_class_diagram(self):
        text = PlantUMLWriter().class_diagram(self.project)
        self.assertTrue(text.startswith("@startuml"))
        self.assertTrue(text.strip().endswith("@enduml"))
        self.assertIn('class "Dog" as Dog {', text)
        self.assertIn("+name", text)
        self.assertIn("#_hidden()", text)
        self.assertIn("+speak(loud)", text)  # self is hidden
        self.assertIn("Animal <|-- Dog", text)
        self.assertIn("Dog --> Tail", text)
        self.assertIn("Dog --> Owner", text)
        self.assertIn("<<external>>", text)  # Exception base of Owner

    def test_mermaid_class_diagram(self):
        text = MermaidWriter().class_diagram(self.project)
        self.assertTrue(text.startswith("classDiagram"))
        self.assertIn("Animal <|-- Dog", text)
        self.assertIn("Dog --> Tail", text)

    def test_package_diagrams_show_import_edges(self):
        puml = PlantUMLWriter().package_diagram(self.project)
        mmd = MermaidWriter().package_diagram(self.project)
        self.assertIn("zoo_main --> zoo_animals", puml)
        self.assertIn("zoo_main --> zoo_animals", mmd)
        self.assertNotIn("os", puml.split("@startuml")[1].replace("component", ""))

    def test_duplicate_class_names_get_unique_ids(self):
        self.write("zoo/other.py", "class Tail:\n    pass\n")
        project = ParserFactory.create().parse_project(self.root)
        text = PlantUMLWriter().class_diagram(project)
        self.assertIn("zoo_animals_Tail", text)
        self.assertIn("zoo_other_Tail", text)

    def test_generator_writes_files(self):
        out = self.root / "out"
        diagrams = DiagramGenerator().generate(self.project, out)
        names = sorted(p.name for p in out.iterdir())
        self.assertEqual(
            names,
            [
                "class_diagram.mmd",
                "class_diagram.puml",
                "package_diagram.mmd",
                "package_diagram.puml",
            ],
        )
        self.assertEqual(len(diagrams), 4)

    def test_generator_single_format_and_bad_format(self):
        diagrams = DiagramGenerator(["mermaid"]).generate(self.project, self.root / "o")
        self.assertEqual({d.syntax for d in diagrams}, {"mermaid"})
        with self.assertRaises(ValueError):
            DiagramGenerator(["visio"])

    def test_helpers(self):
        self.assertEqual(safe_id("a.b-c"), "a_b_c")
        self.assertEqual(display_member("f", ["self", "x"], True), "f(x)")
        self.assertEqual(display_member("f", ["self", "x"], False), "f(self, x)")
        self.assertEqual((visibility("a"), visibility("_a"), visibility("__a")), ("+", "#", "-"))
        self.assertEqual(visibility("__init__"), "+")


class ReportTests(TempRepoTestCase):
    def setUp(self):
        super().setUp()
        body = "\n".join(f"    x{i} = {i}" for i in range(12))
        self.write("m.py", f"import os, sys, re\n\ndef big():\n{body}\n")
        self.write("broken.py", "def (:\n")
        project = ParserFactory.create().parse_project(self.root)
        self.result = analyze_project(project, Config(max_method_lines=5, max_imports=2))
        self.diagrams = DiagramGenerator().generate(project, self.root / "out")

    def test_text_report_sections(self):
        text = text_report(self.result, self.diagrams, title="My report")
        for expected in (
            "My report",
            "METRICS",
            "SMELLS (2)",
            "Long Method",
            "High Coupling",
            "REFACTORING SUGGESTIONS",
            "SKIPPED FILES",
            "broken.py",
            "DIAGRAM FILES",
            "class_diagram.puml",
        ):
            self.assertIn(expected, text)

    def test_html_report_escapes_and_embeds_mermaid(self):
        html = html_report(self.result, self.diagrams)
        self.assertIn("<table>", html)
        self.assertIn("class='mermaid'", html)
        self.assertIn("mermaid", html.split("</body>")[0][-400:])
        self.assertNotIn("<script>alert", html)

    def test_html_report_without_smells(self):
        self.write("clean/ok.py", "x = 1\n")
        project = ParserFactory.create().parse_project(self.root / "clean")
        html = html_report(analyze_project(project), [])
        self.assertIn("No smells found", html)
        self.assertNotIn("mermaid.initialize", html)

    def test_write_reports(self):
        files = write_reports(self.result, self.root / "rep", self.diagrams)
        self.assertEqual(
            sorted(f.name for f in files), ["metrics.json", "report.html", "report.txt"]
        )
        data = json.loads((self.root / "rep" / "metrics.json").read_text())
        self.assertEqual(data["thresholds"]["max_imports"], 2)
        self.assertEqual(len(data["smells"]), 2)


if __name__ == "__main__":
    unittest.main()
