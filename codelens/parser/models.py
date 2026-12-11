"""Language-independent project model produced by the parser layer.

The model is walked with the Visitor pattern: every model class has an
``accept`` method and analysis code subclasses :class:`ModelVisitor`.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple


class ModelVisitor:
    """Visitor base class. Subclasses override only the hooks they need."""

    def visit_project(self, project: "ProjectModel") -> None:
        """Called once for the whole project, before any module."""

    def visit_module(self, module: "ModuleModel") -> None:
        """Called for each module, before its classes and functions."""

    def visit_class(self, cls: "ClassModel") -> None:
        """Called for each class, before its methods."""

    def visit_method(self, method: "MethodModel") -> None:
        """Called for each method and each module-level function."""


@dataclass
class MethodModel:
    """A method or module-level function."""

    name: str
    qualname: str
    module: str
    lineno: int
    end_lineno: int
    params: List[str] = field(default_factory=list)
    is_method: bool = False
    complexity: int = 0
    ast_node: Optional[ast.AST] = field(default=None, repr=False, compare=False)

    @property
    def length(self) -> int:
        """Number of physical lines, from ``def`` to the last statement."""
        return self.end_lineno - self.lineno + 1

    def accept(self, visitor: ModelVisitor) -> None:
        """Dispatch to the visitor."""
        visitor.visit_method(self)


@dataclass
class ClassModel:
    """A class with its attributes, methods and relations."""

    name: str
    module: str
    lineno: int
    end_lineno: int
    bases: List[str] = field(default_factory=list)
    attributes: List[str] = field(default_factory=list)
    methods: List[MethodModel] = field(default_factory=list)
    references: Set[str] = field(default_factory=set)

    @property
    def loc(self) -> int:
        """Number of physical lines in the class body."""
        return self.end_lineno - self.lineno + 1

    def accept(self, visitor: ModelVisitor) -> None:
        """Dispatch to the visitor, then to each method."""
        visitor.visit_class(self)
        for method in self.methods:
            method.accept(visitor)


@dataclass
class ImportInfo:
    """One import statement, with relative imports already resolved."""

    module: str
    names: List[str]
    lineno: int


@dataclass
class ModuleModel:
    """A parsed ``.py`` file."""

    name: str
    path: str
    is_package: bool = False
    total_lines: int = 0
    loc: int = 0
    imports: List[ImportInfo] = field(default_factory=list)
    classes: List[ClassModel] = field(default_factory=list)
    functions: List[MethodModel] = field(default_factory=list)
    lines: List[str] = field(default_factory=list, repr=False)

    def accept(self, visitor: ModelVisitor) -> None:
        """Dispatch to the visitor, then to classes and functions."""
        visitor.visit_module(self)
        for cls in self.classes:
            cls.accept(visitor)
        for func in self.functions:
            func.accept(visitor)


@dataclass
class ProjectModel:
    """All modules of an analysed repository."""

    root: Path
    modules: List[ModuleModel] = field(default_factory=list)
    skipped: List[Tuple[str, str]] = field(default_factory=list)

    def accept(self, visitor: ModelVisitor) -> None:
        """Dispatch to the visitor, then to every module."""
        visitor.visit_project(self)
        for module in self.modules:
            module.accept(visitor)

    def all_classes(self) -> List[ClassModel]:
        """Every class in the project."""
        return [c for m in self.modules for c in m.classes]

    def all_methods(self) -> List[MethodModel]:
        """Every method and module-level function in the project."""
        result: List[MethodModel] = []
        for module in self.modules:
            for cls in module.classes:
                result.extend(cls.methods)
            result.extend(module.functions)
        return result

    def get_module(self, name: str) -> Optional[ModuleModel]:
        """Find a module by its dotted name."""
        for module in self.modules:
            if module.name == name:
                return module
        return None

    def module_dependencies(self) -> Dict[str, Set[str]]:
        """Map each module to the project modules it imports.

        Dotted imports are also matched by suffix when the match is unique,
        so a ``src/`` layout (``src.pkg.mod`` imported as ``pkg.mod``) works.
        """
        known = {m.name for m in self.modules}
        suffixes: Dict[str, Set[str]] = {}
        for name in known:
            parts = name.split(".")
            for i in range(1, len(parts)):
                suffixes.setdefault(".".join(parts[i:]), set()).add(name)

        def resolve(candidate: str) -> Optional[str]:
            if candidate in known:
                return candidate
            matches = suffixes.get(candidate, set())
            if "." in candidate and len(matches) == 1:
                return next(iter(matches))
            return None

        deps: Dict[str, Set[str]] = {m.name: set() for m in self.modules}
        for module in self.modules:
            for imp in module.imports:
                targets = {resolve(f"{imp.module}.{n}") for n in imp.names}
                targets.discard(None)
                if not targets:  # nothing imported was a submodule
                    targets = {resolve(imp.module)}
                for target in targets:
                    if target and target != module.name:
                        deps[module.name].add(target)
        return deps
