"""Small YAML configuration loader shared by all modules.

Configuration replaces hard-coded paths: every path, column name and threshold a workflow needs comes from a
YAML file. Relative paths are resolved against the folder that holds the YAML file, so an example
configuration works from any working directory.

Errors: every problem with the file itself (not found, unreadable, invalid YAML, not a mapping, a required key
missing or empty) raises :class:`~geotoolkit.common.ConfigError` naming the file.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from .errors import ConfigError

__all__ = ["ConfigError", "load_config", "resolve"]


def load_config(path: str | Path, required: tuple[str, ...] = ()) -> dict[str, Any]:
    """Load a YAML config, check required top-level keys and remember its folder as ``_base``.

    Args:
        path: YAML configuration file.
        required: top-level keys that must be present and have a value.

    Returns:
        The configuration mapping, with ``_base`` set to the absolute folder of the file.

    Raises:
        ConfigError: the file is missing or unreadable, is not valid UTF-8 YAML, is not a mapping, or a key in
            ``required`` is absent or has no value.
    """
    path = Path(path)
    if not path.is_file():
        raise ConfigError(f"config file not found: {path}")
    try:
        with path.open(encoding="utf-8") as fh:
            cfg = yaml.safe_load(fh) or {}
    except UnicodeDecodeError as exc:
        raise ConfigError(f"config {path.name} is not UTF-8 text: {exc}") from exc
    except yaml.YAMLError as exc:
        raise ConfigError(f"config {path.name} is not valid YAML: {exc}") from exc
    if not isinstance(cfg, dict):
        raise ConfigError(f"config must be a mapping, got {type(cfg).__name__}")
    missing = [k for k in required if k not in cfg]
    if missing:
        raise ConfigError(f"config {path.name} is missing required keys: {', '.join(missing)}")
    empty = [k for k in required if cfg[k] is None]
    if empty:
        raise ConfigError(f"config {path.name} has no value for required keys: {', '.join(empty)}")
    cfg["_base"] = path.parent.resolve()
    return cfg


def resolve(cfg: dict[str, Any], value: str | Path) -> Path:
    """Resolve a path from the config relative to the config file's folder.

    A config built in code (without :func:`load_config`) resolves relative paths against the working folder.

    Args:
        cfg: configuration mapping, normally from :func:`load_config`.
        value: path as written in the configuration.

    Returns:
        The absolute path (an absolute ``value`` is returned unchanged).

    Raises:
        ConfigError: ``value`` is empty (a path key with no value in the YAML file).
    """
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ConfigError("a path in the config has no value")
    p = Path(value)
    if p.is_absolute():
        return p
    return (Path(cfg.get("_base", Path.cwd())) / p).resolve()
