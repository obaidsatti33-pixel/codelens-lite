"""Code metrics: LOC, class/method counts, complexity and coupling."""

from __future__ import annotations

import ast
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Iterable, List, Optional

from codelens.parser.models import (
    ClassModel,
    MethodModel,
    ModelVisitor,
    ModuleModel,
    ProjectModel,
)

_BRANCH_NODES = (
    ast.If,
    ast.IfExp,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.ExceptHandler,
    ast.Assert,
    ast.comprehension,
)


def count_loc(lines: Iterable[str]) -> int:
    """Count lines that are neither blank nor comment-only."""
    return sum(1 for ln in lines if ln.strip() and not ln.strip().startswith("#"))


def cyclomatic_complexity(node: Optional[ast.AST]) -> int:
    """McCabe complexity: 1 + number of decision points in ``node``."""
    if node is None:
        return 1
    score = 1
    for sub in ast.walk(node):
        if isinstance(sub, _BRANCH_NODES):
            score += 1
            if isinstance(sub, ast.comprehension):
                score += len(sub.ifs)
        elif isinstance(sub, ast.BoolOp):
            score += len(sub.values) - 1
        elif hasattr(ast, "match_case") and isinstance(sub, ast.match_case):
            score += 1
    return score


@dataclass
class MethodMetrics:
    """Metrics of one method or function."""

    qualname: str
    module: str
    path: str
    lineno: int
    length: int
    complexity: int


@dataclass
class ModuleMetrics:
    """Metrics of one module."""

    name: str
    path: str
    loc: int
    classes: int = 0
    methods: int = 0
    functions: int = 0
    coupling: int = 0  # distinct modules imported
    internal_coupling: int = 0  # of those, modules inside the project


@dataclass
class ProjectMetrics:
    """Aggregated metrics for a whole project."""

    modules: List[ModuleMetrics] = field(default_factory=list)
    methods: List[MethodMetrics] = field(default_factory=list)

    @property
    def total_loc(self) -> int:
        """Sum of code lines over all modules."""
        return sum(m.loc for m in self.modules)

    @property
    def class_count(self) -> int:
        """Number of classes."""
        return sum(m.classes for m in self.modules)

    @property
    def method_count(self) -> int:
        """Number of methods defined inside classes."""
        return sum(m.methods for m in self.modules)

    @property
    def function_count(self) -> int:
        """Number of module-level functions."""
        return sum(m.functions for m in self.modules)

    @property
    def average_complexity(self) -> float:
        """Mean cyclomatic complexity over all methods and functions."""
        if not self.methods:
            return 0.0
        return round(sum(m.complexity for m in self.methods) / len(self.methods), 2)

    @property
    def max_complexity(self) -> int:
        """Highest cyclomatic complexity of any method or function."""
        return max((m.complexity for m in self.methods), default=0)

    def to_dict(self) -> Dict[str, Any]:
        """JSON-friendly representation."""
        return {
            "summary": {
                "modules": len(self.modules),
                "loc": self.total_loc,
                "classes": self.class_count,
                "methods": self.method_count,
                "functions": self.function_count,
                "average_complexity": self.average_complexity,
                "max_complexity": self.max_complexity,
            },
            "modules": [asdict(m) for m in self.modules],
            "methods": [asdict(m) for m in self.methods],
        }


class MetricsVisitor(ModelVisitor):
    """Visitor that walks the project model and gathers all metrics."""

    def __init__(self) -> None:
        self.result = ProjectMetrics()
        self._current: Optional[ModuleMetrics] = None
        self._path = ""
        self._dependencies: Dict[str, set] = {}

    def visit_project(self, project: ProjectModel) -> None:
        self._dependencies = project.module_dependencies()

    def visit_module(self, module: ModuleModel) -> None:
        imported = {i.module for i in module.imports if i.module != "__future__"}
        self._path = module.path
        self._current = ModuleMetrics(
            name=module.name,
            path=module.path,
            loc=module.loc,
            functions=len(module.functions),
            coupling=len(imported),
            internal_coupling=len(self._dependencies.get(module.name, ())),
        )
        self.result.modules.append(self._current)

    def visit_class(self, cls: ClassModel) -> None:
        if self._current:
            self._current.classes += 1
            self._current.methods += len(cls.methods)

    def visit_method(self, method: MethodModel) -> None:
        method.complexity = cyclomatic_complexity(method.ast_node)
        self.result.methods.append(
            MethodMetrics(
                qualname=method.qualname,
                module=method.module,
                path=self._path,
                lineno=method.lineno,
                length=method.length,
                complexity=method.complexity,
            )
        )


def compute_metrics(project: ProjectModel) -> ProjectMetrics:
    """Compute all metrics (and store complexity on each method model)."""
    visitor = MetricsVisitor()
    project.accept(visitor)
    return visitor.result
