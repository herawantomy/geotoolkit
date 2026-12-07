"""Small YAML configuration loader shared by all modules.

Configuration replaces hard-coded paths: every path, column name and threshold a workflow needs comes from a
YAML file. Relative paths are resolved against the folder that holds the YAML file, so an example
configuration works from any working directory.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


class ConfigError(ValueError):
    """Raised when a configuration file is missing required keys or has invalid values."""


def load_config(path: str | Path, required: tuple[str, ...] = ()) -> dict[str, Any]:
    """Load a YAML config, check required top-level keys and remember its folder as ``_base``."""
    path = Path(path)
    if not path.is_file():
        raise ConfigError(f"config file not found: {path}")
    with path.open(encoding="utf-8") as fh:
        cfg = yaml.safe_load(fh) or {}
    if not isinstance(cfg, dict):
        raise ConfigError(f"config must be a mapping, got {type(cfg).__name__}")
    missing = [k for k in required if k not in cfg]
    if missing:
        raise ConfigError(f"config {path.name} is missing required keys: {', '.join(missing)}")
    cfg["_base"] = path.parent.resolve()
    return cfg


def resolve(cfg: dict[str, Any], value: str | Path) -> Path:
    """Resolve a path from the config relative to the config file's folder."""
    p = Path(value)
    return p if p.is_absolute() else (cfg["_base"] / p).resolve()
