import json
import shutil
import time
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
import pytest
import yaml

import engine.config as config_module
import engine.run as run_module
from engine.run import run
from scripts.make_manifest import sha256_file, write_manifest

START = pd.Timestamp("2021-01-04")
REPO_ROOT = Path(__file__).resolve().parents[1]
C5_COLUMNS = [
    "week_start",
    "revenue",
    "units",
    "baseline_revenue",
    "ratio",
    "growth_g",
    "expected_revenue",
    "anomaly",
    "z_score",
    "is_flagged",
]
NUMBER_COLUMNS = ["revenue", "baseline_revenue", "ratio", "growth_g", "expected_revenue"]
NUMBER_COLUMNS += ["anomaly", "z_score"]
DRIVER_TAIL = [
    "excess",
    "share_of_anomaly",
    "expected_value",
    "actual_value",
    "price_effect",
    "volume_effect",
    "mix_effect",
    "new_lost_effect",
]
WEEKLY_TOTAL = "weekly_total.parquet"
DRIVERS = "drivers.parquet"


def _payload(dimensions, data_path="weekly_cells.parquet", max_depth=None):
    if max_depth is None:
        max_depth = min(3, len(dimensions))
    return {
        "data_path": data_path,
        "time_column": "week_start",
        "dimensions": list(dimensions),
        "value_column": "revenue",
        "quantity_column": "units",
        "baseline_lag_weeks": 52,
        "history_weeks": 26,
        "z_threshold": 3.5,
        "min_pct_change": 0.03,
        "max_depth": max_depth,
        "min_slice_share": 0.001,
        "prune_ratio": 0.9,
        "top_k": 3,
        "top_n_pre_prune": 50,
    }


def _config_path(tmp_path, dimensions, data_path="weekly_cells.parquet", max_depth=None):
    path = tmp_path / "retail.yaml"
    payload = _payload(dimensions, data_path, max_depth)
    path.write_text(yaml.safe_dump(payload), encoding="utf-8")
    return path


def _setup(tmp_path, monkeypatch, frame, dimensions, max_depth=None):
    monkeypatch.setattr(config_module, "REPO_ROOT", tmp_path)
    config_path = _config_path(tmp_path, dimensions, max_depth=max_depth)
    target = tmp_path / "weekly_cells.parquet"
    frame.to_parquet(target, engine="pyarrow", compression="zstd", index=False)
    write_manifest(tmp_path)
    return config_path


def _rows(weeks, dims, revenue=1000.0, units=100):
    dates = pd.date_range(START, periods=weeks, freq="7D")
    return [[stamp, *dims, units, revenue] for stamp in dates]


def _frame(rows, dimensions):
    columns = ["week_start", *dimensions, "units", "revenue"]
    frame = pd.DataFrame(rows, columns=columns)
    frame["units"] = frame["units"].astype("int64")
    frame["revenue"] = frame["revenue"].astype("float64")
    return frame


def _anomaly_rows(weeks=70, dims=("store", "A", "TX")):
    rows = _rows(weeks, dims)
    rows[65][-2] = 50
    rows[65][-1] = 500.0
    return rows


def _driver_columns(dimensions):
    return ["week_start", "rank", "conditions", *dimensions, *DRIVER_TAIL]


def _assert_driver_dtypes(frame, dimensions):
    assert pd.api.types.is_datetime64_any_dtype(frame["week_start"])
    assert frame["rank"].dtype == "int64"
    assert str(frame["conditions"].dtype) == "string"
    for dimension in dimensions:
        assert str(frame[dimension].dtype) == "string"
    for column in DRIVER_TAIL:
        assert frame[column].dtype == "float64"


def test_no_flagged_weeks_writes_empty_drivers_with_exact_schema(tmp_path, monkeypatch):
    dimensions = ("channel", "category", "state")
    frame = _frame(_rows(70, ("store", "A", "TX")), dimensions)
    config_path = _setup(tmp_path, monkeypatch, frame, dimensions)

    run(config_path)

    assert (tmp_path / WEEKLY_TOTAL).is_file()
    assert (tmp_path / DRIVERS).is_file()
    weekly = pd.read_parquet(tmp_path / WEEKLY_TOTAL)
    drivers = pd.read_parquet(tmp_path / DRIVERS)
    assert list(weekly.columns) == C5_COLUMNS
    assert len(weekly) == 70
    assert not weekly["is_flagged"].any()
    assert drivers.empty
    assert list(drivers.columns) == _driver_columns(dimensions)
    _assert_driver_dtypes(drivers, dimensions)


def test_weekly_total_columns_and_dtypes(tmp_path, monkeypatch):
    dimensions = ("channel", "category", "state")
    frame = _frame(_rows(70, ("store", "A", "TX")), dimensions)
    config_path = _setup(tmp_path, monkeypatch, frame, dimensions)

    run(config_path)

    weekly = pd.read_parquet(tmp_path / WEEKLY_TOTAL)
    assert list(weekly.columns) == C5_COLUMNS
    assert pd.api.types.is_datetime64_any_dtype(weekly["week_start"])
    assert weekly["units"].dtype == "int64"
    for column in NUMBER_COLUMNS:
        assert weekly[column].dtype == "float64"
    assert weekly["is_flagged"].dtype == "bool"


def test_flagged_week_writes_nonempty_drivers(tmp_path, monkeypatch):
    dimensions = ("channel", "category", "state")
    frame = _frame(_anomaly_rows(), dimensions)
    config_path = _setup(tmp_path, monkeypatch, frame, dimensions)

    run(config_path)

    drivers = pd.read_parquet(tmp_path / DRIVERS)
    assert not drivers.empty
    assert list(drivers.columns) == _driver_columns(dimensions)
    _assert_driver_dtypes(drivers, dimensions)
    assert (drivers["week_start"] == START + pd.Timedelta(weeks=65)).all()
    assert drivers["rank"].tolist() == list(range(1, len(drivers) + 1))


def test_ranks_run_from_one_to_k_per_week(tmp_path, monkeypatch):
    dimensions = ("channel",)
    dates = pd.date_range(START, periods=70, freq="7D")
    rows = []
    for index, stamp in enumerate(dates):
        store_revenue, store_units = 1000.0, 100
        web_revenue, web_units = 1000.0, 100
        if index == 65:
            store_revenue, store_units = 500.0, 50
            web_revenue, web_units = 400.0, 40
        rows.append([stamp, "store", store_units, store_revenue])
        rows.append([stamp, "web", web_units, web_revenue])
    frame = _frame(rows, dimensions)
    config_path = _setup(tmp_path, monkeypatch, frame, dimensions, max_depth=1)

    run(config_path)

    drivers = pd.read_parquet(tmp_path / DRIVERS)
    assert not drivers.empty
    assert sorted(drivers["rank"].tolist()) == [1, 2]


def test_output_is_sorted_by_week_then_rank(tmp_path, monkeypatch):
    dimensions = ("channel", "category", "state")
    rows = _rows(75, ("store", "A", "TX"))
    for index in (65, 70):
        rows[index][-2] = 50
        rows[index][-1] = 500.0
    frame = _frame(rows, dimensions)
    config_path = _setup(tmp_path, monkeypatch, frame, dimensions)

    run(config_path)

    drivers = pd.read_parquet(tmp_path / DRIVERS)
    assert drivers["week_start"].nunique() == 2
    assert drivers["week_start"].is_monotonic_increasing
    for _, group in drivers.groupby("week_start", sort=True):
        assert sorted(group["rank"].tolist()) == list(range(1, len(group) + 1))


def test_rerun_produces_same_content(tmp_path, monkeypatch):
    dimensions = ("channel", "category", "state")
    frame = _frame(_anomaly_rows(), dimensions)
    config_path = _setup(tmp_path, monkeypatch, frame, dimensions)

    run(config_path)
    first_weekly = pd.read_parquet(tmp_path / WEEKLY_TOTAL)
    first_drivers = pd.read_parquet(tmp_path / DRIVERS)
    run(config_path)
    second_weekly = pd.read_parquet(tmp_path / WEEKLY_TOTAL)
    second_drivers = pd.read_parquet(tmp_path / DRIVERS)

    pd.testing.assert_frame_equal(first_weekly, second_weekly)
    pd.testing.assert_frame_equal(first_drivers, second_drivers)


def test_failure_leaves_old_files_and_manifest_untouched(tmp_path, monkeypatch):
    dimensions = ("channel", "category", "state")
    frame = _frame(_anomaly_rows(), dimensions)
    config_path = _setup(tmp_path, monkeypatch, frame, dimensions)
    old = _frame(_rows(2, ("old", "X", "TX")), dimensions)
    old.to_parquet(tmp_path / WEEKLY_TOTAL, engine="pyarrow", index=False)
    old.to_parquet(tmp_path / DRIVERS, engine="pyarrow", index=False)
    write_manifest(tmp_path)
    weekly_before = (tmp_path / WEEKLY_TOTAL).read_bytes()
    drivers_before = (tmp_path / DRIVERS).read_bytes()
    manifest_before = (tmp_path / "MANIFEST.json").read_bytes()

    def fail(*_args, **_kwargs):
        raise ValueError("baseline week not found: 2000-01-03")

    monkeypatch.setattr(run_module, "align_week", fail)

    with pytest.raises(ValueError, match="baseline week not found"):
        run(config_path)

    assert (tmp_path / WEEKLY_TOTAL).read_bytes() == weekly_before
    assert (tmp_path / DRIVERS).read_bytes() == drivers_before
    assert (tmp_path / "MANIFEST.json").read_bytes() == manifest_before


def test_manifest_entries_match_written_files(tmp_path, monkeypatch):
    dimensions = ("channel", "category", "state")
    frame = _frame(_anomaly_rows(), dimensions)
    config_path = _setup(tmp_path, monkeypatch, frame, dimensions)

    run(config_path)

    manifest = json.loads((tmp_path / "MANIFEST.json").read_text(encoding="utf-8"))
    for name in (WEEKLY_TOTAL, DRIVERS):
        path = tmp_path / name
        entry = manifest[name]
        assert entry["bytes"] == path.stat().st_size
        assert entry["rows"] == pq.read_metadata(path).num_rows
        assert entry["sha256"] == sha256_file(path)
    assert "weekly_cells.parquet" in manifest


def test_missing_config_path_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        run(tmp_path / "missing.yaml")


def test_data_path_outside_repo_raises(tmp_path, monkeypatch):
    monkeypatch.setattr(config_module, "REPO_ROOT", tmp_path)
    config_path = _config_path(
        tmp_path, ("channel", "category", "state"), data_path="../escape.parquet"
    )

    with pytest.raises(ValueError, match="must not contain"):
        run(config_path)


def test_two_dimension_config_writes_configured_dimension_columns(tmp_path, monkeypatch):
    dimensions = ("channel", "category")
    frame = _frame(_anomaly_rows(dims=("store", "A")), dimensions)
    config_path = _setup(tmp_path, monkeypatch, frame, dimensions)

    run(config_path)

    drivers = pd.read_parquet(tmp_path / DRIVERS)
    assert not drivers.empty
    assert list(drivers.columns) == _driver_columns(dimensions)


def test_write_temp_removes_temp_file_on_failure(tmp_path):
    class Broken:
        def to_parquet(self, *_args, **_kwargs):
            raise OSError("write failed")

    with pytest.raises(OSError, match="write failed"):
        run_module._write_temp(Broken(), tmp_path, "x.parquet")

    assert not list(tmp_path.glob(".*.tmp"))


def test_write_outputs_cleans_weekly_temp_when_drivers_write_fails(tmp_path, monkeypatch):
    weekly_temp = tmp_path / ".weekly-temp"

    def fake_write(frame, data_dir, name):
        if name == run_module.DRIVERS_NAME:
            raise OSError("drivers write failed")
        weekly_temp.write_text("x", encoding="utf-8")
        return str(weekly_temp)

    monkeypatch.setattr(run_module, "_write_temp", fake_write)

    with pytest.raises(OSError, match="drivers write failed"):
        run_module._write_outputs(pd.DataFrame(), pd.DataFrame(), tmp_path)

    assert not weekly_temp.exists()


def test_write_outputs_removes_temps_when_replace_fails(tmp_path, monkeypatch):
    def fail_replace(_source, _target):
        raise OSError("replace failed")

    monkeypatch.setattr(run_module.os, "replace", fail_replace)

    with pytest.raises(OSError, match="replace failed"):
        run_module._write_outputs(pd.DataFrame(), pd.DataFrame(), tmp_path)

    assert not list(tmp_path.glob(".*.tmp"))


def test_remove_ignores_missing_file(tmp_path):
    run_module._remove(tmp_path / "missing.tmp")

    assert not (tmp_path / "missing.tmp").exists()


def test_main_requires_one_config_argument():
    with pytest.raises(SystemExit, match="usage"):
        run_module.main([])


def test_main_runs_with_config_argument(monkeypatch):
    calls = []
    monkeypatch.setattr(run_module, "run", calls.append)

    run_module.main(["config.yaml"])

    assert calls == ["config.yaml"]


@pytest.mark.slow
def test_real_data_run_within_budget(tmp_path, monkeypatch):
    source = REPO_ROOT / "data" / "gold" / "weekly_cells.parquet"
    if not source.is_file():
        pytest.skip("committed weekly_cells.parquet is missing")
    monkeypatch.setattr(config_module, "REPO_ROOT", tmp_path)
    shutil.copyfile(source, tmp_path / "weekly_cells.parquet")
    write_manifest(tmp_path)
    config_path = _config_path(tmp_path, ("channel", "category", "state"))

    started = time.perf_counter()
    run(config_path)
    elapsed = time.perf_counter() - started

    assert elapsed < 60.0
    assert (tmp_path / WEEKLY_TOTAL).is_file()
    assert (tmp_path / DRIVERS).is_file()
