"""Configuration and configurable smell thresholds for CodeLens Lite."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path
from typing import Any, Dict, Union


class ConfigError(Exception):
    """Raised when a configuration file or override value is invalid."""


@dataclass(frozen=True)
class Config:
    """Smell thresholds. Defaults follow the project brief (section 4.3)."""

    max_method_lines: int = 30
    max_complexity: int = 10
    max_class_methods: int = 15
    max_class_loc: int = 400
    max_imports: int = 8
    duplicate_min_lines: int = 5

    def __post_init__(self) -> None:
        for field in fields(self):
            value = getattr(self, field.name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ConfigError(
                    f"'{field.name}' must be a positive integer, got {value!r}"
                )

    @classmethod
    def from_file(cls, path: Union[str, Path]) -> "Config":
        """Load thresholds from a JSON file (flat, or under a 'thresholds' key)."""
        try:
            data = json.loads(Path(path).read_text(encoding="utf-8"))
        except OSError as exc:
            raise ConfigError(f"Cannot read config file: {exc}") from exc
        except json.JSONDecodeError as exc:
            raise ConfigError(f"Config file is not valid JSON: {exc}") from exc
        if isinstance(data, dict) and "thresholds" in data:
            data = data["thresholds"]
        if not isinstance(data, dict):
            raise ConfigError("Config file must contain a JSON object")
        known = {f.name for f in fields(cls)}
        unknown = sorted(set(data) - known)
        if unknown:
            raise ConfigError(f"Unknown config keys: {', '.join(unknown)}")
        return cls(**data)

    def with_overrides(self, **overrides: Any) -> "Config":
        """Return a copy with every non-None override applied."""
        clean = {k: v for k, v in overrides.items() if v is not None}
        known = {f.name for f in fields(self)}
        unknown = sorted(set(clean) - known)
        if unknown:
            raise ConfigError(f"Unknown config keys: {', '.join(unknown)}")
        return replace(self, **clean)

    def to_dict(self) -> Dict[str, int]:
        """Return the thresholds as a plain dictionary."""
        return asdict(self)
