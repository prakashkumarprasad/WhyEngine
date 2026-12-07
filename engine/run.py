import logging
import os
import sys
import tempfile
import time

import pandas as pd

from engine.config import load_config
from engine.detect import add_expected, weekly_totals
from engine.drivers import find_drivers
from engine.loader import load_cells
from engine.pvm import align_week
from scripts.make_manifest import write_manifest

LOGGER = logging.getLogger(__name__)
WEEKLY_TOTAL_NAME = "weekly_total.parquet"
DRIVERS_NAME = "drivers.parquet"
FLAG_COLUMN = "is_flagged"
RANK_COLUMN = "rank"
CONDITIONS_COLUMN = "conditions"
DRIVER_TAIL_COLUMNS = (
    "excess",
    "share_of_anomaly",
    "expected_value",
    "actual_value",
    "price_effect",
    "volume_effect",
    "mix_effect",
    "new_lost_effect",
)


def run(config_path) -> None:
    """Compute weekly totals and drivers, then write them atomically."""
    started = time.perf_counter()
    config = load_config(config_path)
    cells = load_cells(config)
    weekly_total = add_expected(weekly_totals(cells, config), config)
    drivers = _build_drivers(cells, weekly_total, config)
    data_dir = config.data_file().parent
    _write_outputs(weekly_total, drivers, data_dir)
    LOGGER.info(
        "wrote %d weeks (%d flagged) and %d drivers in %.3f s",
        len(weekly_total),
        int(weekly_total[FLAG_COLUMN].sum()),
        len(drivers),
        time.perf_counter() - started,
    )


def _build_drivers(cells, weekly_total, config):
    flagged = weekly_total.loc[weekly_total[FLAG_COLUMN]]
    frames = []
    for _, week_row in flagged.iterrows():
        week = pd.Timestamp(week_row[config.time_column])
        aligned = align_week(cells, week, week_row["growth_g"], config)
        drivers = find_drivers(aligned, week_row["anomaly"], config)
        drivers[config.time_column] = pd.Series(week, index=drivers.index, dtype="datetime64[ns]")
        frames.append(drivers)
    if not frames:
        return _empty_drivers(config)
    combined = pd.concat(frames, ignore_index=True)
    combined = combined.sort_values([config.time_column, RANK_COLUMN], ignore_index=True)
    return combined[_driver_columns(config)]


def _driver_columns(config):
    return [
        config.time_column,
        RANK_COLUMN,
        CONDITIONS_COLUMN,
        *config.dimensions,
        *DRIVER_TAIL_COLUMNS,
    ]


def _empty_drivers(config):
    data = {
        config.time_column: pd.Series(dtype="datetime64[ns]"),
        RANK_COLUMN: pd.Series(dtype="int64"),
        CONDITIONS_COLUMN: pd.Series(dtype="string"),
    }
    for dimension in config.dimensions:
        data[dimension] = pd.Series(dtype="string")
    for column in DRIVER_TAIL_COLUMNS:
        data[column] = pd.Series(dtype="float64")
    return pd.DataFrame(data)[_driver_columns(config)]


def _write_outputs(weekly_total, drivers, data_dir):
    weekly_temp = _write_temp(weekly_total, data_dir, WEEKLY_TOTAL_NAME)
    try:
        drivers_temp = _write_temp(drivers, data_dir, DRIVERS_NAME)
    except BaseException:
        _remove(weekly_temp)
        raise
    try:
        os.replace(weekly_temp, data_dir / WEEKLY_TOTAL_NAME)
        os.replace(drivers_temp, data_dir / DRIVERS_NAME)
    except BaseException:
        _remove(weekly_temp)
        _remove(drivers_temp)
        raise
    write_manifest(data_dir)


def _write_temp(frame, data_dir, name):
    handle, temp_name = tempfile.mkstemp(dir=data_dir, prefix=f".{name}-", suffix=".tmp")
    os.close(handle)
    try:
        frame.to_parquet(temp_name, engine="pyarrow", compression="zstd", index=False)
    except BaseException:
        _remove(temp_name)
        raise
    return temp_name


def _remove(path):
    if os.path.exists(path):
        os.unlink(path)


def main(argv=None) -> None:
    """Run the batch pipeline from a config file path."""
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        raise SystemExit("usage: python -m engine.run <config.yaml>")
    run(args[0])


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
