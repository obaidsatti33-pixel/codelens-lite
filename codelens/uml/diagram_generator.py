"""Generates diagram files for a project."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Sequence, Union

from codelens.parser.models import ProjectModel
from codelens.uml.base import DiagramWriter
from codelens.uml.mermaid_writer import MermaidWriter
from codelens.uml.plantuml_writer import PlantUMLWriter

WRITERS: Dict[str, DiagramWriter] = {
    "plantuml": PlantUMLWriter(),
    "mermaid": MermaidWriter(),
}


@dataclass
class GeneratedDiagram:
    """A diagram that was written to disk."""

    title: str
    syntax: str
    path: Path
    content: str


class DiagramGenerator:
    """Writes the class and package diagram in the requested syntaxes."""

    def __init__(self, formats: Sequence[str] = ("plantuml", "mermaid")) -> None:
        unknown = [f for f in formats if f not in WRITERS]
        if unknown:
            raise ValueError(f"Unknown diagram format: {', '.join(unknown)}")
        self.formats = list(formats)

    def generate(
        self, project: ProjectModel, out_dir: Union[str, Path]
    ) -> List[GeneratedDiagram]:
        """Write all diagrams into ``out_dir`` and describe them."""
        target = Path(out_dir)
        target.mkdir(parents=True, exist_ok=True)
        results: List[GeneratedDiagram] = []
        for fmt in self.formats:
            writer = WRITERS[fmt]
            jobs = (
                ("Class diagram", "class_diagram", writer.class_diagram(project)),
                ("Package diagram", "package_diagram", writer.package_diagram(project)),
            )
            for title, stem, content in jobs:
                path = target / f"{stem}{writer.extension}"
                path.write_text(content, encoding="utf-8")
                results.append(GeneratedDiagram(title, fmt, path, content))
        return results
