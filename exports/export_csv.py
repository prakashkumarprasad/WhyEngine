import os
import sys
import tempfile
from pathlib import Path

import pandas as pd

from engine.config import REPO_ROOT, load_config
from engine.loader import load_cells
from engine.pvm import ACTUAL_REVENUE, EXPECTED_REVENUE, align_week
from engine.run import DRIVERS_NAME, FLAG_COLUMN, WEEKLY_TOTAL_NAME
from scripts.make_manifest import write_manifest

DEFAULT_CONFIG = REPO_ROOT / "config" / "retail.yaml"
OUTPUT_DIR = Path(__file__).resolve().parent
WEEKLY_CSV_NAME = "weekly_total.csv"
DRIVERS_CSV_NAME = "drivers.csv"
FLAGGED_CSV_NAME = "flagged_week_cells.csv"
EXCESS_COLUMN = "excess"
DANGEROUS_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def sanitize_text(value):
    """Prefix spreadsheet formula triggers so they are stored as text."""
    if isinstance(value, str) and value.startswith(DANGEROUS_PREFIXES):
        return "'" + value
    return value


def sanitize_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Return a copy with dangerous text cells made safe for spreadsheets."""
    result = frame.copy()
    for column in result.columns:
        if pd.api.types.is_object_dtype(result[column]) or pd.api.types.is_string_dtype(
            result[column]
        ):
            result[column] = result[column].map(sanitize_text)
    return result


def write_frame_csv(frame: pd.DataFrame, path) -> Path:
    """Write a sanitized CSV atomically with line feeds."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    safe = sanitize_frame(frame)
    handle, temp_name = tempfile.mkstemp(
        dir=target.parent, prefix=f".{target.name}-", suffix=".tmp"
    )
    os.close(handle)
    try:
        safe.to_csv(temp_name, index=False, encoding="utf-8", lineterminator="\n")
        os.replace(temp_name, target)
    except BaseException:
        _remove(temp_name)
        raise
    return target


def build_flagged_cells(cells: pd.DataFrame, weekly_total: pd.DataFrame, config) -> pd.DataFrame:
    """Return one row per cell for every flagged week."""
    columns = [
        config.time_column,
        *config.dimensions,
        EXPECTED_REVENUE,
        ACTUAL_REVENUE,
        EXCESS_COLUMN,
    ]
    flagged = weekly_total.loc[weekly_total[FLAG_COLUMN]]
    frames = []
    for _, row in flagged.iterrows():
        week = pd.Timestamp(row[config.time_column])
        aligned = align_week(cells, week, row["growth_g"], config)
        part = aligned[[*config.dimensions, EXPECTED_REVENUE, ACTUAL_REVENUE]].copy()
        part.insert(0, config.time_column, week)
        part[EXCESS_COLUMN] = part[ACTUAL_REVENUE] - part[EXPECTED_REVENUE]
        frames.append(part[columns])
    if not frames:
        return _empty_flagged(config)
    combined = pd.concat(frames, ignore_index=True)
    combined = combined.sort_values([config.time_column, *config.dimensions], ignore_index=True)
    return combined[columns]


def export_csv_files(config_path=DEFAULT_CONFIG, output_dir=None) -> list[Path]:
    """Write the three committed CSVs and update their manifest."""
    config = load_config(config_path)
    data_dir = config.data_file().parent
    weekly_total = pd.read_parquet(data_dir / WEEKLY_TOTAL_NAME)
    drivers = pd.read_parquet(data_dir / DRIVERS_NAME)
    cells = load_cells(config)

    target = Path(output_dir) if output_dir is not None else OUTPUT_DIR
    flagged = build_flagged_cells(cells, weekly_total, config)
    paths = [
        write_frame_csv(weekly_total, target / WEEKLY_CSV_NAME),
        write_frame_csv(drivers, target / DRIVERS_CSV_NAME),
        write_frame_csv(flagged, target / FLAGGED_CSV_NAME),
    ]
    write_manifest(target)
    return paths


def _empty_flagged(config) -> pd.DataFrame:
    columns = [
        config.time_column,
        *config.dimensions,
        EXPECTED_REVENUE,
        ACTUAL_REVENUE,
        EXCESS_COLUMN,
    ]
    data = {config.time_column: pd.Series(dtype="datetime64[ns]")}
    for dimension in config.dimensions:
        data[dimension] = pd.Series(dtype="string")
    for column in (EXPECTED_REVENUE, ACTUAL_REVENUE, EXCESS_COLUMN):
        data[column] = pd.Series(dtype="float64")
    return pd.DataFrame(data)[columns]


def _remove(path) -> None:
    if os.path.exists(path):
        os.unlink(path)


def main() -> None:
    paths = export_csv_files()
    for path in paths:
        print("Wrote", path)


if __name__ == "__main__":
    sys.exit(main())
