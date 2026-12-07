from datetime import date
from pathlib import Path

import pandas as pd
import pytest
import yaml

import engine.config as config_module
from engine.config import load_config
from engine.loader import MAX_ROWS, load_cells
from scripts.make_manifest import write_manifest

REPO_ROOT = Path(__file__).resolve().parents[1]


def _payload():
    return {
        "data_path": "weekly_cells.parquet",
        "time_column": "week_start",
        "dimensions": ["channel", "category", "state"],
        "value_column": "revenue",
        "quantity_column": "units",
        "baseline_lag_weeks": 52,
        "history_weeks": 26,
        "z_threshold": 3.5,
        "min_pct_change": 0.03,
        "max_depth": 3,
        "min_slice_share": 0.001,
        "prune_ratio": 0.9,
        "top_k": 3,
        "top_n_pre_prune": 50,
    }


def _make_config(tmp_path, monkeypatch):
    monkeypatch.setattr(config_module, "REPO_ROOT", tmp_path)
    path = tmp_path / "retail.yaml"
    path.write_text(yaml.safe_dump(_payload()), encoding="utf-8")
    return load_config(path)


def _default_frame():
    return pd.DataFrame(
        {
            "week_start": [date(2021, 1, 4), date(2021, 1, 11), date(2021, 1, 18)],
            "channel": ["store", "web", "store"],
            "category": ["Books", "Shoes", "Men"],
            "state": ["TX", "CA", "VA"],
            "units": pd.Series([3, 5, 7], dtype="int64"),
            "revenue": pd.Series([30.0, 50.0, 70.0], dtype="float64"),
        }
    )


def _write_cells(tmp_path, frame):
    path = tmp_path / "weekly_cells.parquet"
    frame.to_parquet(path, engine="pyarrow", compression="zstd", index=False)
    write_manifest(tmp_path)
    return path


def test_missing_file_raises(tmp_path, monkeypatch):
    config = _make_config(tmp_path, monkeypatch)

    with pytest.raises(FileNotFoundError):
        load_cells(config)


def test_missing_manifest_raises(tmp_path, monkeypatch):
    config = _make_config(tmp_path, monkeypatch)
    _default_frame().to_parquet(tmp_path / "weekly_cells.parquet", index=False)

    with pytest.raises(FileNotFoundError):
        load_cells(config)


def test_manifest_hash_mismatch_raises(tmp_path, monkeypatch):
    config = _make_config(tmp_path, monkeypatch)
    path = _write_cells(tmp_path, _default_frame())

    content = bytearray(path.read_bytes())
    content[len(content) // 2] ^= 0xFF
    path.write_bytes(content)

    with pytest.raises(ValueError, match="hash"):
        load_cells(config)


def test_manifest_size_mismatch_raises(tmp_path, monkeypatch):
    config = _make_config(tmp_path, monkeypatch)
    path = _write_cells(tmp_path, _default_frame())
    path.write_bytes(path.read_bytes() + b"x")

    with pytest.raises(ValueError, match="size"):
        load_cells(config)


def test_manifest_missing_entry_raises(tmp_path, monkeypatch):
    config = _make_config(tmp_path, monkeypatch)
    _write_cells(tmp_path, _default_frame())
    manifest_path = tmp_path / "MANIFEST.json"
    manifest_path.write_text("{}", encoding="utf-8")

    with pytest.raises(ValueError, match="manifest"):
        load_cells(config)


def test_manifest_row_count_mismatch_raises(tmp_path, monkeypatch):
    import json

    config = _make_config(tmp_path, monkeypatch)
    _write_cells(tmp_path, _default_frame())
    manifest_path = tmp_path / "MANIFEST.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["weekly_cells.parquet"]["rows"] += 1
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(ValueError, match="row count"):
        load_cells(config)


def test_missing_required_column_raises(tmp_path, monkeypatch):
    config = _make_config(tmp_path, monkeypatch)
    _write_cells(tmp_path, _default_frame().drop(columns=["state"]))

    with pytest.raises(ValueError, match="column"):
        load_cells(config)


@pytest.mark.parametrize("column", ["channel", "category", "state", "revenue", "units"])
def test_nulls_rejected(tmp_path, monkeypatch, column):
    config = _make_config(tmp_path, monkeypatch)
    frame = _default_frame()
    frame.loc[0, column] = None
    _write_cells(tmp_path, frame)

    with pytest.raises(ValueError, match="null"):
        load_cells(config)


def test_negative_revenue_rejected(tmp_path, monkeypatch):
    config = _make_config(tmp_path, monkeypatch)
    frame = _default_frame()
    frame.loc[0, "revenue"] = -1.0
    _write_cells(tmp_path, frame)

    with pytest.raises(ValueError, match="negative"):
        load_cells(config)


@pytest.mark.parametrize("units", [0, -1])
def test_non_positive_units_rejected(tmp_path, monkeypatch, units):
    config = _make_config(tmp_path, monkeypatch)
    frame = _default_frame()
    frame.loc[0, "units"] = units
    _write_cells(tmp_path, frame)

    with pytest.raises(ValueError, match="units"):
        load_cells(config)


def test_empty_dimension_rejected(tmp_path, monkeypatch):
    config = _make_config(tmp_path, monkeypatch)
    frame = _default_frame()
    frame.loc[0, "state"] = ""
    _write_cells(tmp_path, frame)

    with pytest.raises(ValueError, match="empty"):
        load_cells(config)


def test_duplicate_keys_rejected(tmp_path, monkeypatch):
    config = _make_config(tmp_path, monkeypatch)
    frame = _default_frame()
    frame = pd.concat([frame, frame.iloc[[0]]], ignore_index=True)
    _write_cells(tmp_path, frame)

    with pytest.raises(ValueError, match="duplicate"):
        load_cells(config)


def test_non_monday_date_rejected(tmp_path, monkeypatch):
    config = _make_config(tmp_path, monkeypatch)
    frame = _default_frame()
    frame.loc[0, "week_start"] = date(2021, 1, 5)
    _write_cells(tmp_path, frame)

    with pytest.raises(ValueError, match="Monday"):
        load_cells(config)


def test_row_limit_is_one_million():
    assert MAX_ROWS == 1_000_000


def test_at_or_above_row_limit_rejected(tmp_path, monkeypatch):
    config = _make_config(tmp_path, monkeypatch)
    _write_cells(tmp_path, _default_frame())
    monkeypatch.setattr("engine.loader.MAX_ROWS", 3)

    with pytest.raises(ValueError, match="rows"):
        load_cells(config)


def test_date32_becomes_datetime64_and_dimensions_are_category(tmp_path, monkeypatch):
    config = _make_config(tmp_path, monkeypatch)
    _write_cells(tmp_path, _default_frame())

    frame = load_cells(config)

    assert pd.api.types.is_datetime64_any_dtype(frame["week_start"])
    assert frame["week_start"].iloc[0] == pd.Timestamp("2021-01-04")
    for column in ("channel", "category", "state"):
        assert isinstance(frame[column].dtype, pd.CategoricalDtype)
    assert frame["revenue"].dtype == "float64"


def test_valid_load_returns_needed_columns(tmp_path, monkeypatch):
    config = _make_config(tmp_path, monkeypatch)
    _write_cells(tmp_path, _default_frame())

    frame = load_cells(config)

    assert list(frame.columns) == [
        "week_start",
        "channel",
        "category",
        "state",
        "revenue",
        "units",
    ]
    assert frame["revenue"].tolist() == [30.0, 50.0, 70.0]


@pytest.mark.data
def test_load_real_data():
    config = load_config(REPO_ROOT / "config" / "retail.yaml")

    frame = load_cells(config)

    assert len(frame) == 359_408
    assert frame["week_start"].nunique() == 261
    assert frame["week_start"].dt.day_of_week.eq(0).all()
    assert isinstance(frame["category"].dtype, pd.CategoricalDtype)
