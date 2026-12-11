"""One-call analysis: metrics + smells + ranked suggestions."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Dict, List, Optional

from codelens.analyzer.metrics import ProjectMetrics, compute_metrics
from codelens.analyzer.rules import Smell
from codelens.analyzer.smell_detector import SmellDetector
from codelens.analyzer.suggestions import Suggestion, build_suggestions
from codelens.config import Config
from codelens.parser.models import ProjectModel


@dataclass
class AnalysisResult:
    """Everything the analyzer layer knows about a project."""

    project: ProjectModel
    metrics: ProjectMetrics
    smells: List[Smell]
    suggestions: List[Suggestion]
    config: Config

    @property
    def smell_counts(self) -> Dict[str, int]:
        """Number of smells per kind."""
        return dict(Counter(s.kind for s in self.smells))


def analyze_project(
    project: ProjectModel, config: Optional[Config] = None
) -> AnalysisResult:
    """Compute metrics, detect smells and rank refactoring suggestions."""
    config = config or Config()
    metrics = compute_metrics(project)
    smells = SmellDetector(config).detect(project)
    return AnalysisResult(
        project=project,
        metrics=metrics,
        smells=smells,
        suggestions=build_suggestions(project, smells),
        config=config,
    )
