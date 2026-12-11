"""Factory returning the correct :class:`CodeParser` for a language."""

from __future__ import annotations

from typing import Callable, Dict, List

from codelens.parser.base import CodeParser
from codelens.parser.python_parser import PythonParser


class UnsupportedLanguageError(ValueError):
    """Raised when no parser is registered for the requested language."""


class ParserFactory:
    """Factory Method: callers ask for a language, never for a class."""

    _registry: Dict[str, Callable[[], CodeParser]] = {"python": PythonParser}

    @classmethod
    def register(cls, language: str, builder: Callable[[], CodeParser]) -> None:
        """Plug in a parser for another language (open for extension)."""
        cls._registry[language.lower()] = builder

    @classmethod
    def supported_languages(cls) -> List[str]:
        """Names of all registered languages."""
        return sorted(cls._registry)

    @classmethod
    def create(cls, language: str = "python") -> CodeParser:
        """Return a new parser for ``language``."""
        try:
            return cls._registry[language.lower()]()
        except KeyError:
            known = ", ".join(cls.supported_languages())
            raise UnsupportedLanguageError(
                f"No parser for '{language}'. Supported: {known}"
            ) from None
