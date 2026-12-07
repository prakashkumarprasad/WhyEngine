import math
from dataclasses import dataclass, fields
from pathlib import Path

import yaml

from pipeline.sqlutil import safe_identifier

REPO_ROOT = Path(__file__).resolve().parent.parent

MAX_CONFIG_BYTES = 64 * 1024
MIN_DIMENSIONS, MAX_DIMENSIONS = 1, 5
MIN_LAG_WEEKS, MAX_LAG_WEEKS = 1, 104
MIN_HISTORY_WEEKS, MAX_HISTORY_WEEKS = 8, 104
MIN_Z_THRESHOLD, MAX_Z_THRESHOLD = 2.0, 10.0
MIN_PCT_CHANGE, MAX_PCT_CHANGE = 0.0, 1.0
MIN_DEPTH, MAX_DEPTH = 1, 3
MIN_SLICE_SHARE, MAX_SLICE_SHARE = 0.0, 0.5
MIN_PRUNE_RATIO, MAX_PRUNE_RATIO = 0.5, 1.0
MIN_TOP_K, MAX_TOP_K = 1, 10
MIN_PRE_PRUNE, MAX_PRE_PRUNE = 10, 500
PARQUET_SUFFIX = ".parquet"


@dataclass(frozen=True)
class Config:
    data_path: Path
    time_column: str
    dimensions: tuple[str, ...]
    value_column: str
    quantity_column: str
    baseline_lag_weeks: int
    history_weeks: int
    z_threshold: float
    min_pct_change: float
    max_depth: int
    min_slice_share: float
    prune_ratio: float
    top_k: int
    top_n_pre_prune: int

    def data_file(self) -> Path:
        """Return the absolute data path inside the repository."""
        return (REPO_ROOT / self.data_path).resolve()


REQUIRED_KEYS = frozenset(field.name for field in fields(Config))


def _require_identifier(key: str, value: object) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{key} must be a string identifier")
    try:
        return safe_identifier(value)
    except ValueError as error:
        raise ValueError(f"{key} is not a valid identifier: {value!r}") from error


def _require_int(key: str, value: object, low: int, high: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{key} must be an integer")
    if not low <= value <= high:
        raise ValueError(f"{key} must be between {low} and {high}")
    return value


def _require_float(key: str, value: object, low: float, high: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{key} must be a number")
    number = float(value)
    if not math.isfinite(number) or not low <= number <= high:
        raise ValueError(f"{key} must be between {low} and {high}")
    return number


def _require_dimensions(value: object) -> tuple[str, ...]:
    if not isinstance(value, list) or not MIN_DIMENSIONS <= len(value) <= MAX_DIMENSIONS:
        raise ValueError("dimensions must be a list of 1 to 5 identifiers")
    names = [_require_identifier("dimensions", name) for name in value]
    if len(set(names)) != len(names):
        raise ValueError("dimensions must be unique")
    return tuple(names)


def _require_data_path(value: object) -> Path:
    if not isinstance(value, str) or not value:
        raise ValueError("data_path must be a relative parquet path")
    path = Path(value)
    if path.is_absolute():
        raise ValueError("data_path must be relative to the repository")
    if ".." in path.parts:
        raise ValueError("data_path must not contain '..'")
    if path.suffix != PARQUET_SUFFIX:
        raise ValueError("data_path must end with .parquet")
    if not (REPO_ROOT / path).resolve().is_relative_to(REPO_ROOT.resolve()):
        raise ValueError("data_path must stay inside the repository")
    return path


def load_config(path: str | Path) -> Config:
    """Read, validate and freeze a YAML configuration."""
    config_path = Path(path)
    if not config_path.is_file():
        raise FileNotFoundError(f"config file not found: {path}")
    if config_path.stat().st_size > MAX_CONFIG_BYTES:
        raise ValueError(f"config file is too large; limit is {MAX_CONFIG_BYTES} bytes")

    text = config_path.read_text(encoding="utf-8")
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise ValueError(f"invalid YAML: {error}") from error
    if not isinstance(raw, dict) or not raw:
        raise ValueError("config must be a non-empty mapping")

    unknown = set(raw) - REQUIRED_KEYS
    if unknown:
        raise ValueError(f"unknown config keys: {sorted(unknown)}")
    missing = REQUIRED_KEYS - set(raw)
    if missing:
        raise ValueError(f"missing config keys: {sorted(missing)}")

    dimensions = _require_dimensions(raw["dimensions"])
    return Config(
        data_path=_require_data_path(raw["data_path"]),
        time_column=_require_identifier("time_column", raw["time_column"]),
        dimensions=dimensions,
        value_column=_require_identifier("value_column", raw["value_column"]),
        quantity_column=_require_identifier("quantity_column", raw["quantity_column"]),
        baseline_lag_weeks=_require_int(
            "baseline_lag_weeks", raw["baseline_lag_weeks"], MIN_LAG_WEEKS, MAX_LAG_WEEKS
        ),
        history_weeks=_require_int(
            "history_weeks", raw["history_weeks"], MIN_HISTORY_WEEKS, MAX_HISTORY_WEEKS
        ),
        z_threshold=_require_float(
            "z_threshold", raw["z_threshold"], MIN_Z_THRESHOLD, MAX_Z_THRESHOLD
        ),
        min_pct_change=_require_float(
            "min_pct_change", raw["min_pct_change"], MIN_PCT_CHANGE, MAX_PCT_CHANGE
        ),
        max_depth=_require_int(
            "max_depth", raw["max_depth"], MIN_DEPTH, min(MAX_DEPTH, len(dimensions))
        ),
        min_slice_share=_require_float(
            "min_slice_share", raw["min_slice_share"], MIN_SLICE_SHARE, MAX_SLICE_SHARE
        ),
        prune_ratio=_require_float(
            "prune_ratio", raw["prune_ratio"], MIN_PRUNE_RATIO, MAX_PRUNE_RATIO
        ),
        top_k=_require_int("top_k", raw["top_k"], MIN_TOP_K, MAX_TOP_K),
        top_n_pre_prune=_require_int(
            "top_n_pre_prune", raw["top_n_pre_prune"], MIN_PRE_PRUNE, MAX_PRE_PRUNE
        ),
    )
