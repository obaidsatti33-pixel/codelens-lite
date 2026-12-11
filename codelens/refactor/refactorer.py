"""Invoker for refactoring commands: history, undo and before/after metrics."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Union

from codelens.analyzer.analysis import AnalysisResult, analyze_project
from codelens.config import Config
from codelens.parser.parser_factory import ParserFactory
from codelens.refactor.base import Refactoring, RefactoringError, write_text

HISTORY_DIR = ".codelens/history"


@dataclass
class MetricsSnapshot:
    """The numbers compared before and after a refactoring."""

    loc: int
    methods: int
    average_complexity: float
    max_complexity: int
    smells: int

    @classmethod
    def from_result(cls, result: AnalysisResult) -> "MetricsSnapshot":
        """Condense an analysis result."""
        m = result.metrics
        return cls(
            loc=m.total_loc,
            methods=m.method_count + m.function_count,
            average_complexity=m.average_complexity,
            max_complexity=m.max_complexity,
            smells=len(result.smells),
        )


@dataclass
class MetricsComparison:
    """Before/after comparison for one refactoring."""

    description: str
    before: MetricsSnapshot
    after: MetricsSnapshot

    def rows(self) -> List[Tuple[str, float, float, float]]:
        """(label, before, after, delta) for each metric."""
        labels = [
            ("Lines of code", "loc"),
            ("Methods + functions", "methods"),
            ("Average complexity", "average_complexity"),
            ("Max complexity", "max_complexity"),
            ("Smells detected", "smells"),
        ]
        rows = []
        for label, attr in labels:
            old, new = getattr(self.before, attr), getattr(self.after, attr)
            rows.append((label, old, new, round(new - old, 2)))
        return rows


class Refactorer:
    """Runs commands against a repository and remembers them for undo."""

    def __init__(self, root: Union[str, Path], config: Optional[Config] = None) -> None:
        self.root = Path(root).resolve()
        self.config = config or Config()
        self.history_dir = self.root / HISTORY_DIR
        self._stack: Dict[int, Refactoring] = {}

    def _analyse(self) -> MetricsSnapshot:
        project = ParserFactory.create("python").parse_project(self.root)
        return MetricsSnapshot.from_result(analyze_project(project, self.config))

    def _next_id(self) -> int:
        ids = [int(p.stem) for p in self.history_dir.glob("*.json")]
        return max(ids, default=0) + 1

    def apply(self, command: Refactoring) -> MetricsComparison:
        """Execute ``command``, record it, and return before/after metrics."""
        before = self._analyse()
        command.execute()
        entry_id = self._next_id()
        self.history_dir.mkdir(parents=True, exist_ok=True)
        entry = {
            "description": command.description,
            "files": {
                str(p.relative_to(self.root)): text
                for p, text in command.originals.items()
            },
        }
        (self.history_dir / f"{entry_id:04d}.json").write_text(
            json.dumps(entry), encoding="utf-8"
        )
        self._stack[entry_id] = command
        return MetricsComparison(command.description, before, self._analyse())

    def history(self) -> List[Tuple[int, str]]:
        """(id, description) of every refactoring that can still be undone."""
        entries = []
        for path in sorted(self.history_dir.glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            entries.append((int(path.stem), data["description"]))
        return entries

    def undo_last(self) -> str:
        """Undo the most recent refactoring and return its description."""
        files = sorted(self.history_dir.glob("*.json")) if self.history_dir.exists() else []
        if not files:
            raise RefactoringError("Nothing to undo")
        last = files[-1]
        entry_id = int(last.stem)
        data = json.loads(last.read_text(encoding="utf-8"))
        command = self._stack.pop(entry_id, None)
        if command is not None:
            command.undo()
        else:  # command came from an earlier CLI run: restore from disk
            for relative, text in data["files"].items():
                write_text(self.root / relative, text)
        last.unlink()
        return data["description"]
