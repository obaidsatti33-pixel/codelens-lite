"""Command pattern: every refactoring has ``execute()`` and ``undo()``."""

from __future__ import annotations

import ast
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Dict, Union


class RefactoringError(Exception):
    """Raised when a refactoring is unsafe, impossible or invalid."""


def read_text(path: Path) -> str:
    """Read a file keeping its original line endings."""
    return path.read_bytes().decode("utf-8")


def write_text(path: Path, text: str) -> None:
    """Write a file without translating line endings."""
    path.write_bytes(text.encode("utf-8"))


class Refactoring(ABC):
    """Abstract command. Subclasses only implement :meth:`_plan`."""

    description = ""

    def __init__(self, root: Union[str, Path]) -> None:
        self.root = Path(root).resolve()
        self.originals: Dict[Path, str] = {}
        self.executed = False

    @abstractmethod
    def _plan(self) -> Dict[Path, str]:
        """Return ``{file: new_text}`` without touching the disk."""

    def resolve(self, relative: str) -> Path:
        """Resolve a repo-relative path, refusing to leave the repo."""
        path = (self.root / relative).resolve()
        if self.root not in path.parents and path != self.root:
            raise RefactoringError(f"Path is outside the repository: {relative}")
        if not path.is_file():
            raise RefactoringError(f"File not found: {relative}")
        return path

    def execute(self) -> None:
        """Apply the refactoring. Nothing is written if validation fails."""
        if self.executed:
            raise RefactoringError("Refactoring was already executed")
        changes = self._plan()
        for path, text in changes.items():
            try:
                ast.parse(text)
            except SyntaxError as exc:
                raise RefactoringError(
                    f"Refactoring would produce invalid code in {path.name}: {exc}"
                ) from exc
        self.originals = {path: read_text(path) for path in changes}
        for path, text in changes.items():
            write_text(path, text)
        self.executed = True

    def undo(self) -> None:
        """Restore every file touched by :meth:`execute`."""
        if not self.executed:
            raise RefactoringError("Nothing to undo: refactoring was not executed")
        for path, text in self.originals.items():
            write_text(path, text)
        self.executed = False
