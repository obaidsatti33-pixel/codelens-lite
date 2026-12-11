"""Refactoring suggestions, ranked by estimated impact."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from typing import List, Optional, Tuple

from codelens.analyzer.rules import (
    DUPLICATE_CODE,
    GOD_CLASS,
    HIGH_COUPLING,
    LONG_METHOD,
    Smell,
)
from codelens.parser.models import MethodModel, ProjectModel

TECHNIQUES = {
    LONG_METHOD: "Extract Method",
    GOD_CLASS: "Extract Class / Move Method",
    HIGH_COUPLING: "Introduce Facade / Move Method",
    DUPLICATE_CODE: "Extract Method",
}

ADVICE = {
    LONG_METHOD: "Split into smaller methods that each do one thing.",
    GOD_CLASS: "Group related methods and fields into a new class.",
    HIGH_COUPLING: "Hide several dependencies behind one facade module.",
    DUPLICATE_CODE: "Move the repeated block into one shared function.",
}


@dataclass
class Suggestion:
    """A recommended refactoring for one smell."""

    smell: Smell
    technique: str
    advice: str
    impact: float
    command: str = ""


def find_extract_candidate(method: MethodModel) -> Optional[Tuple[int, int]]:
    """Pick the largest nested block (loop, if, try, with) as an extraction hint."""
    node = method.ast_node
    if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
        return None
    best: Optional[Tuple[int, int]] = None
    compound = (ast.For, ast.While, ast.If, ast.Try, ast.With)
    for stmt in node.body:
        if not isinstance(stmt, compound) or stmt.end_lineno is None:
            continue
        span = stmt.end_lineno - stmt.lineno + 1
        if span < 3 or span >= method.length - 1:
            continue
        if best is None or span > best[1] - best[0] + 1:
            best = (stmt.lineno, stmt.end_lineno)
    return best


def _find_method(project: ProjectModel, path: str, qualname: str):
    for module in project.modules:
        if module.path != path:
            continue
        for method in project.all_methods():
            if method.module == module.name and method.qualname == qualname:
                return method
    return None


def build_suggestions(project: ProjectModel, smells: List[Smell]) -> List[Suggestion]:
    """Create one suggestion per smell, highest impact first."""
    suggestions: List[Suggestion] = []
    for smell in smells:
        command = ""
        if smell.kind == LONG_METHOD:
            method = _find_method(project, smell.path, smell.element)
            span = find_extract_candidate(method) if method else None
            if span:
                command = (
                    f"codelens refactor extract <repo> {smell.path} "
                    f"{smell.element} {span[0]} {span[1]} <new_name>"
                )
        suggestions.append(
            Suggestion(
                smell=smell,
                technique=TECHNIQUES.get(smell.kind, "Review manually"),
                advice=ADVICE.get(smell.kind, ""),
                impact=smell.impact,
                command=command,
            )
        )
    return sorted(suggestions, key=lambda s: s.impact, reverse=True)
