"""Smell rules. Each rule is a Strategy plugged into ``SmellDetector``."""

from __future__ import annotations

import re
from abc import ABC, abstractmethod
from collections import defaultdict
from dataclasses import dataclass
from typing import Dict, List, Tuple

from codelens.config import Config
from codelens.parser.models import ProjectModel

LONG_METHOD = "Long Method"
GOD_CLASS = "God Class"
HIGH_COUPLING = "High Coupling"
DUPLICATE_CODE = "Duplicate Code"


@dataclass
class Smell:
    """One detected code smell."""

    kind: str
    path: str
    line: int
    element: str
    message: str
    value: float
    threshold: float

    @property
    def impact(self) -> float:
        """How far the value is beyond its threshold (1.0 = just over)."""
        return round(self.value / self.threshold, 2) if self.threshold else 1.0


class SmellRule(ABC):
    """Strategy interface: one rule finds one kind of smell."""

    name = ""

    @abstractmethod
    def check(self, project: ProjectModel, config: Config) -> List[Smell]:
        """Return every smell of this kind found in ``project``."""


class LongMethodRule(SmellRule):
    """Method too long or too complex."""

    name = LONG_METHOD

    def check(self, project: ProjectModel, config: Config) -> List[Smell]:
        smells: List[Smell] = []
        for module in project.modules:
            methods = [m for c in module.classes for m in c.methods]
            for method in methods + module.functions:
                too_long = method.length > config.max_method_lines
                too_complex = method.complexity > config.max_complexity
                if not (too_long or too_complex):
                    continue
                reasons = []
                if too_long:
                    reasons.append(
                        f"{method.length} lines (limit {config.max_method_lines})"
                    )
                if too_complex:
                    reasons.append(
                        f"complexity {method.complexity} (limit {config.max_complexity})"
                    )
                ratio = max(
                    method.length / config.max_method_lines,
                    method.complexity / config.max_complexity,
                )
                smells.append(
                    Smell(
                        kind=self.name,
                        path=module.path,
                        line=method.lineno,
                        element=method.qualname,
                        message=", ".join(reasons),
                        value=round(ratio, 2),
                        threshold=1,
                    )
                )
        return smells


class GodClassRule(SmellRule):
    """Class with too many methods or too many lines."""

    name = GOD_CLASS

    def check(self, project: ProjectModel, config: Config) -> List[Smell]:
        smells: List[Smell] = []
        for module in project.modules:
            for cls in module.classes:
                many = len(cls.methods) > config.max_class_methods
                big = cls.loc > config.max_class_loc
                if not (many or big):
                    continue
                reasons = []
                if many:
                    reasons.append(
                        f"{len(cls.methods)} methods (limit {config.max_class_methods})"
                    )
                if big:
                    reasons.append(f"{cls.loc} lines (limit {config.max_class_loc})")
                ratio = max(
                    len(cls.methods) / config.max_class_methods,
                    cls.loc / config.max_class_loc,
                )
                smells.append(
                    Smell(
                        kind=self.name,
                        path=module.path,
                        line=cls.lineno,
                        element=cls.name,
                        message=", ".join(reasons),
                        value=round(ratio, 2),
                        threshold=1,
                    )
                )
        return smells


class HighCouplingRule(SmellRule):
    """Module that imports too many other modules."""

    name = HIGH_COUPLING

    def check(self, project: ProjectModel, config: Config) -> List[Smell]:
        smells: List[Smell] = []
        for module in project.modules:
            imported = {i.module for i in module.imports if i.module != "__future__"}
            if len(imported) > config.max_imports:
                smells.append(
                    Smell(
                        kind=self.name,
                        path=module.path,
                        line=1,
                        element=module.name,
                        message=(
                            f"imports {len(imported)} modules "
                            f"(limit {config.max_imports})"
                        ),
                        value=len(imported),
                        threshold=config.max_imports,
                    )
                )
        return smells


class DuplicateCodeRule(SmellRule):
    """Identical normalized blocks of at least ``duplicate_min_lines`` lines."""

    name = DUPLICATE_CODE
    MIN_CHARS = 40
    _BARE_LINE = re.compile(r"^([\w.*]+,?|[\]\[(){}],?|.*import.*\()$")

    @staticmethod
    def _normalize(lines: List[str]) -> List[Tuple[int, str]]:
        """Drop blanks and comments, collapse whitespace; keep line numbers."""
        result = []
        for number, text in enumerate(lines, start=1):
            stripped = text.strip()
            if stripped and not stripped.startswith("#"):
                result.append((number, " ".join(stripped.split())))
        return result

    def _is_trivial(self, texts: List[str]) -> bool:
        joined = "\n".join(texts)
        if len(joined) < self.MIN_CHARS or len(set(texts)) < 2:
            return True
        bare = sum(1 for t in texts if self._BARE_LINE.match(t))
        if bare * 2 >= len(texts):  # mostly name lists, e.g. multi-line imports
            return True
        return all(t.startswith(("import ", "from ")) for t in texts)

    def check(self, project: ProjectModel, config: Config) -> List[Smell]:
        size = config.duplicate_min_lines
        normalized = {m.path: self._normalize(m.lines) for m in project.modules}
        windows: Dict[Tuple[str, ...], List[Tuple[str, int]]] = defaultdict(list)
        for path, lines in normalized.items():
            for start in range(len(lines) - size + 1):
                texts = [t for _, t in lines[start : start + size]]
                if not self._is_trivial(texts):
                    windows[tuple(texts)].append((path, start))
        smells: List[Smell] = []
        covered = set()
        for locations in sorted(windows.values(), key=min):
            locations = self._drop_overlaps(locations, size)
            if len(locations) < 2 or all(loc in covered for loc in locations):
                continue
            length = self._extend(locations, normalized, size)
            for path, start in locations:
                covered.update((path, start + k) for k in range(length))
            first_path, first_start = locations[0]
            first_line = normalized[first_path][first_start][0]
            others = ", ".join(
                f"{p}:{normalized[p][s][0]}" for p, s in locations[1:]
            )
            smells.append(
                Smell(
                    kind=self.name,
                    path=first_path,
                    line=first_line,
                    element=f"{length}-line block",
                    message=f"{length} identical lines also in {others}",
                    value=length * len(locations),
                    threshold=size * 2,
                )
            )
        return smells

    @staticmethod
    def _drop_overlaps(
        locations: List[Tuple[str, int]], size: int
    ) -> List[Tuple[str, int]]:
        kept: List[Tuple[str, int]] = []
        for path, start in sorted(locations):
            if kept and kept[-1][0] == path and start < kept[-1][1] + size:
                continue
            kept.append((path, start))
        return kept

    @staticmethod
    def _extend(locations, normalized, size: int) -> int:
        length = size
        while True:
            texts = set()
            for path, start in locations:
                lines = normalized[path]
                if start + length >= len(lines):
                    return length
                texts.add(lines[start + length][1])
            if len(texts) != 1:
                return length
            length += 1


def default_rules() -> List[SmellRule]:
    """The four mandatory rules from the project brief."""
    return [LongMethodRule(), GodClassRule(), HighCouplingRule(), DuplicateCodeRule()]
