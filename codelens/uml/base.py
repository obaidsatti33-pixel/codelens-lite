"""Shared UML plumbing: a Visitor that collects classes, and the writer API."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from collections import Counter
from dataclasses import dataclass, field
from typing import Dict, List, Set, Tuple

from codelens.parser.models import ClassModel, ModelVisitor, ProjectModel


def safe_id(text: str) -> str:
    """Turn any name into an identifier all diagram tools accept."""
    return re.sub(r"\W", "_", text) or "_"


def display_member(method_name: str, params: List[str], is_method: bool) -> str:
    """Format ``name(params)`` hiding the implicit self/cls parameter."""
    shown = params[1:] if is_method and params and params[0] in ("self", "cls") else params
    return f"{method_name}({', '.join(shown)})"


def visibility(name: str) -> str:
    """UML visibility marker from a Python naming convention."""
    if name.startswith("__") and not name.endswith("__"):
        return "-"
    return "#" if name.startswith("_") and not name.startswith("__") else "+"


@dataclass
class ClassInfo:
    """A class together with the unique id used in diagrams."""

    model: ClassModel
    ident: str
    members: List[str] = field(default_factory=list)
    operations: List[str] = field(default_factory=list)


class ClassCollector(ModelVisitor):
    """Visitor that gathers class information for class diagrams."""

    def __init__(self) -> None:
        self.classes: List[ClassInfo] = []
        self._counts: Counter = Counter()

    def visit_project(self, project: ProjectModel) -> None:
        self._counts = Counter(c.name for c in project.all_classes())

    def visit_class(self, cls: ClassModel) -> None:
        if self._counts[cls.name] > 1:
            ident = safe_id(f"{cls.module}_{cls.name}")
        else:
            ident = safe_id(cls.name)
        info = ClassInfo(model=cls, ident=ident)
        info.members = [f"{visibility(a)}{a}" for a in cls.attributes]
        info.operations = [
            visibility(m.name) + display_member(m.name, m.params, True)
            for m in cls.methods
        ]
        self.classes.append(info)

    def relations(self) -> Tuple[List[Tuple[str, str]], List[Tuple[str, str]], Set[str]]:
        """Return (inheritance, associations, external base names)."""
        by_name: Dict[str, List[ClassInfo]] = {}
        for info in self.classes:
            by_name.setdefault(info.model.name, []).append(info)
        inheritance: List[Tuple[str, str]] = []
        associations: List[Tuple[str, str]] = []
        external: Set[str] = set()
        for info in self.classes:
            for base in info.model.bases:
                short = base.split("[")[0].split(".")[-1]
                if short in by_name:
                    inheritance.append((by_name[short][0].ident, info.ident))
                elif short not in ("object", ""):
                    external.add(short)
                    inheritance.append((f"ext_{safe_id(short)}", info.ident))
            for ref in sorted(info.model.references):
                if ref in by_name and ref != info.model.name:
                    associations.append((info.ident, by_name[ref][0].ident))
        return inheritance, associations, external


class DiagramWriter(ABC):
    """Renders the project as diagram text in one concrete syntax."""

    name = ""
    extension = ""

    @abstractmethod
    def class_diagram(self, project: ProjectModel) -> str:
        """Class diagram: classes, attributes, methods, inheritance, associations."""

    @abstractmethod
    def package_diagram(self, project: ProjectModel) -> str:
        """Module dependency diagram built from the import structure."""
