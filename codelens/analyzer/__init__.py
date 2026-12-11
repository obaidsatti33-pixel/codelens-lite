"""Analyzer layer: metrics, smell detection and suggestions."""

from codelens.analyzer.analysis import AnalysisResult, analyze_project
from codelens.analyzer.metrics import ProjectMetrics, compute_metrics
from codelens.analyzer.rules import Smell, SmellRule
from codelens.analyzer.smell_detector import SmellDetector

__all__ = [
    "AnalysisResult",
    "ProjectMetrics",
    "Smell",
    "SmellDetector",
    "SmellRule",
    "analyze_project",
    "compute_metrics",
]
