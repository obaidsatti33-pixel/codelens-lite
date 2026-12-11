"""Rename refactoring: token-based, so strings and comments are never touched."""

from __future__ import annotations

import io
import keyword
import tokenize
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple, Union

from codelens.refactor.base import Refactoring, RefactoringError, read_text

IGNORED_DIRS = {".git", ".codelens", "__pycache__", "venv", ".venv", "node_modules"}


def _name_positions(source: str) -> List[Tuple[int, int, str]]:
    """(row, col, name) of every NAME token in ``source``."""
    found = []
    try:
        for tok in tokenize.generate_tokens(io.StringIO(source).readline):
            if tok.type == tokenize.NAME:
                found.append((tok.start[0], tok.start[1], tok.string))
    except (tokenize.TokenError, IndentationError) as exc:
        raise RefactoringError(f"Cannot tokenize file: {exc}") from exc
    return found


class RenameRefactoring(Refactoring):
    """Rename an identifier (variable, function, method, class, attribute)."""

    def __init__(
        self,
        root: Union[str, Path],
        old_name: str,
        new_name: str,
        file: Optional[str] = None,
    ) -> None:
        super().__init__(root)
        self.old_name = old_name
        self.new_name = new_name
        self.file = file
        scope = file or "whole project"
        self.description = f"Rename '{old_name}' -> '{new_name}' ({scope})"

    def _validate_names(self) -> None:
        for label, name in (("old", self.old_name), ("new", self.new_name)):
            if not name.isidentifier() or keyword.iskeyword(name):
                raise RefactoringError(f"The {label} name '{name}' is not valid")
        if self.old_name == self.new_name:
            raise RefactoringError("Old and new names are identical")

    def _target_files(self) -> List[Path]:
        if self.file:
            return [self.resolve(self.file)]
        files = []
        for path in sorted(self.root.rglob("*.py")):
            relative = path.relative_to(self.root).parts
            if not IGNORED_DIRS.intersection(relative):
                files.append(path)
        return files

    def _plan(self) -> Dict[Path, str]:
        self._validate_names()
        changes: Dict[Path, str] = {}
        used_new: Set[Path] = set()
        for path in self._target_files():
            source = read_text(path)
            try:
                positions = _name_positions(source)
            except RefactoringError:
                continue  # unreadable files are left alone
            if any(name == self.new_name for _, _, name in positions):
                used_new.add(path)
            hits = [(r, c) for r, c, name in positions if name == self.old_name]
            if hits:
                changes[path] = self._apply(source, hits)
        if not changes:
            raise RefactoringError(f"'{self.old_name}' was not found")
        if used_new:
            names = ", ".join(sorted(p.name for p in used_new))
            raise RefactoringError(
                f"'{self.new_name}' already exists in {names}; "
                "renaming would cause a name clash"
            )
        return changes

    def _apply(self, source: str, hits: List[Tuple[int, int]]) -> str:
        lines = source.split("\n")
        for row, col in sorted(hits, reverse=True):
            line = lines[row - 1]
            lines[row - 1] = line[:col] + self.new_name + line[col + len(self.old_name) :]
        return "\n".join(lines)
