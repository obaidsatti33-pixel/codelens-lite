"""Abstract parser interface shared by all language back-ends."""

from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Tuple, Union

from codelens.parser.models import ModuleModel, ProjectModel


class CodeParser(ABC):
    """Turns source files into a :class:`ProjectModel`."""

    language: str = ""
    extensions: Tuple[str, ...] = ()

    @abstractmethod
    def parse_project(self, root: Union[str, Path]) -> ProjectModel:
        """Parse every source file below ``root``."""

    @abstractmethod
    def parse_source(self, source: str, rel_path: str) -> ModuleModel:
        """Parse one file's text. Raises ``SyntaxError`` on invalid code."""
