import json

import pandas as pd
import pyarrow.parquet as pq

from scripts.make_manifest import MANIFEST_NAME, sha256_file

MAX_ROWS = 1_000_000
MONDAY = 0


def load_cells(config) -> pd.DataFrame:
    """Load, integrity-check and validate the weekly cells for a config."""
    path = config.data_file()
    if not path.is_file():
        raise FileNotFoundError(f"data file not found: {config.data_path}")
    _verify_manifest(path)

    row_count = pq.read_metadata(path).num_rows
    if row_count >= MAX_ROWS:
        raise ValueError(f"refusing to load {row_count} rows; limit is {MAX_ROWS}")

    columns = list(
        dict.fromkeys(
            [
                config.time_column,
                *config.dimensions,
                config.value_column,
                config.quantity_column,
            ]
        )
    )
    try:
        frame = pd.read_parquet(path, columns=columns)
    except (KeyError, ValueError) as error:
        raise ValueError(f"missing required column: {error}") from error

    _validate(frame, config)
    frame[config.time_column] = pd.to_datetime(frame[config.time_column])
    frame[config.value_column] = frame[config.value_column].astype("float64")
    for dimension in config.dimensions:
        frame[dimension] = frame[dimension].astype("category")
    return frame


def _verify_manifest(path) -> None:
    manifest_path = path.parent / MANIFEST_NAME
    if not manifest_path.is_file():
        raise FileNotFoundError(f"manifest not found: {manifest_path.name}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entry = manifest.get(path.name)
    if entry is None:
        raise ValueError(f"no manifest entry for {path.name}")
    if path.stat().st_size != entry["bytes"]:
        raise ValueError(f"size mismatch for {path.name}")
    if sha256_file(path) != entry["sha256"]:
        raise ValueError(f"hash mismatch for {path.name}")
    if pq.read_metadata(path).num_rows != entry["rows"]:
        raise ValueError(f"row count mismatch for {path.name}")


def _validate(frame: pd.DataFrame, config) -> None:
    required = [
        config.time_column,
        *config.dimensions,
        config.value_column,
        config.quantity_column,
    ]
    for column in required:
        if frame[column].isna().any():
            raise ValueError(f"null values in {column}")
    for dimension in config.dimensions:
        if frame[dimension].astype(str).str.len().eq(0).any():
            raise ValueError(f"empty values in {dimension}")
    if (frame[config.value_column] < 0).any():
        raise ValueError(f"negative values in {config.value_column}")
    if (frame[config.quantity_column] <= 0).any():
        raise ValueError(f"non-positive values in {config.quantity_column}")

    keys = [config.time_column, *config.dimensions]
    if frame.duplicated(keys).any():
        raise ValueError("duplicate keys found")

    weekdays = pd.to_datetime(frame[config.time_column]).dt.day_of_week
    if weekdays.ne(MONDAY).any():
        raise ValueError(f"{config.time_column} must be a Monday")
