"""Runs smell rules (Strategy pattern context)."""

from __future__ import annotations

from typing import List, Optional, Sequence

from codelens.analyzer.metrics import compute_metrics
from codelens.analyzer.rules import Smell, SmellRule, default_rules
from codelens.config import Config
from codelens.parser.models import ProjectModel


class SmellDetector:
    """Applies a list of interchangeable :class:`SmellRule` strategies."""

    def __init__(
        self, config: Optional[Config] = None, rules: Optional[Sequence[SmellRule]] = None
    ) -> None:
        self.config = config or Config()
        self.rules: List[SmellRule] = list(rules) if rules else default_rules()

    def add_rule(self, rule: SmellRule) -> None:
        """Plug in an extra rule without touching the detector."""
        self.rules.append(rule)

    def detect(self, project: ProjectModel) -> List[Smell]:
        """Run every rule and return smells ordered by file and line."""
        compute_metrics(project)  # makes sure method complexity is filled in
        smells: List[Smell] = []
        for rule in self.rules:
            smells.extend(rule.check(project, self.config))
        return sorted(smells, key=lambda s: (s.path, s.line, s.kind))
