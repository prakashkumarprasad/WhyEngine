from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest
import yaml

import engine.config as config_module
from engine.config import Config, load_config


def _config_dict(**overrides):
    values = {
        "data_path": "data/gold/weekly_cells.parquet",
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
    values.update(overrides)
    return values


def _write(tmp_path, payload=None, text=None):
    path = tmp_path / "retail.yaml"
    if text is not None:
        path.write_text(text, encoding="utf-8")
    else:
        path.write_text(yaml.safe_dump(payload or _config_dict()), encoding="utf-8")
    return path


def test_load_config_reads_defaults(tmp_path):
    config = load_config(_write(tmp_path))

    assert isinstance(config, Config)
    assert config.data_path == Path("data/gold/weekly_cells.parquet")
    assert config.time_column == "week_start"
    assert config.dimensions == ("channel", "category", "state")
    assert config.value_column == "revenue"
    assert config.quantity_column == "units"
    assert config.baseline_lag_weeks == 52
    assert config.history_weeks == 26
    assert config.z_threshold == 3.5
    assert config.min_pct_change == 0.03
    assert config.max_depth == 3
    assert config.min_slice_share == 0.001
    assert config.prune_ratio == 0.9
    assert config.top_k == 3
    assert config.top_n_pre_prune == 50


def test_config_is_frozen(tmp_path):
    config = load_config(_write(tmp_path))

    with pytest.raises(FrozenInstanceError):
        config.top_k = 1


def test_unknown_key_rejected(tmp_path):
    payload = _config_dict(unexpected=1)

    with pytest.raises(ValueError, match="unknown"):
        load_config(_write(tmp_path, payload))


def test_missing_key_rejected(tmp_path):
    payload = _config_dict()
    del payload["top_k"]

    with pytest.raises(ValueError, match="missing"):
        load_config(_write(tmp_path, payload))


@pytest.mark.parametrize(
    "key,value",
    [
        ("baseline_lag_weeks", "52"),
        ("history_weeks", True),
        ("z_threshold", "3.5"),
        ("top_k", 3.5),
    ],
)
def test_wrong_type_rejected(tmp_path, key, value):
    payload = _config_dict(**{key: value})

    with pytest.raises(ValueError, match=key):
        load_config(_write(tmp_path, payload))


@pytest.mark.parametrize(
    "key,value",
    [
        ("baseline_lag_weeks", 0),
        ("baseline_lag_weeks", 105),
        ("history_weeks", 7),
        ("history_weeks", 105),
        ("z_threshold", 1.9),
        ("z_threshold", 10.1),
        ("min_pct_change", -0.1),
        ("min_pct_change", 1.1),
        ("min_slice_share", -0.1),
        ("min_slice_share", 0.6),
        ("prune_ratio", 0.4),
        ("prune_ratio", 1.1),
        ("top_k", 0),
        ("top_k", 11),
        ("top_n_pre_prune", 9),
        ("top_n_pre_prune", 501),
    ],
)
def test_out_of_range_rejected(tmp_path, key, value):
    payload = _config_dict(**{key: value})

    with pytest.raises(ValueError, match=key):
        load_config(_write(tmp_path, payload))


@pytest.mark.parametrize(
    "dimensions",
    [
        [],
        ["channel", "channel"],
        ["channel", "bad name"],
        ["a", "b", "c", "d", "e", "f"],
        "channel",
    ],
)
def test_invalid_dimensions_rejected(tmp_path, dimensions):
    payload = _config_dict(dimensions=dimensions)

    with pytest.raises(ValueError, match="dimensions"):
        load_config(_write(tmp_path, payload))


@pytest.mark.parametrize("max_depth", [0, 2, 3, 4])
def test_max_depth_larger_than_dimensions_rejected(tmp_path, max_depth):
    payload = _config_dict(dimensions=["channel"], max_depth=max_depth)

    with pytest.raises(ValueError, match="max_depth"):
        load_config(_write(tmp_path, payload))


def test_max_depth_may_equal_dimension_count(tmp_path):
    payload = _config_dict(dimensions=["channel", "category"], max_depth=2)

    config = load_config(_write(tmp_path, payload))

    assert config.max_depth == 2


@pytest.mark.parametrize(
    "data_path",
    [
        "../weekly_cells.parquet",
        "data/../weekly_cells.parquet",
        "data/gold/weekly_cells.csv",
    ],
)
def test_bad_relative_path_rejected(tmp_path, data_path):
    payload = _config_dict(data_path=data_path)

    with pytest.raises(ValueError, match="data_path"):
        load_config(_write(tmp_path, payload))


def test_absolute_data_path_rejected(tmp_path):
    payload = _config_dict(data_path=str(tmp_path / "weekly_cells.parquet"))

    with pytest.raises(ValueError, match="data_path"):
        load_config(_write(tmp_path, payload))


def test_symlink_escape_rejected(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    target = outside / "cells.parquet"
    target.write_bytes(b"")
    link = repo / "cells.parquet"
    try:
        link.symlink_to(target)
    except (OSError, NotImplementedError):
        pytest.skip("symlinks are not available on this platform")

    monkeypatch.setattr(config_module, "REPO_ROOT", repo)
    payload = _config_dict(data_path="cells.parquet")

    with pytest.raises(ValueError, match="data_path"):
        load_config(_write(tmp_path, payload))


def test_oversized_config_rejected(tmp_path):
    text = "#" + "x" * (70 * 1024) + "\n"

    with pytest.raises(ValueError, match="large"):
        load_config(_write(tmp_path, text=text))


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   \n",
        ": bad: [unclosed",
        "data_path: !!python/object/apply:os.system ['echo hacked']\n",
    ],
)
def test_bad_yaml_rejected(tmp_path, text):
    with pytest.raises(ValueError):
        load_config(_write(tmp_path, text=text))


def test_non_string_identifier_rejected(tmp_path):
    payload = _config_dict(time_column=5)

    with pytest.raises(ValueError, match="time_column"):
        load_config(_write(tmp_path, payload))


def test_empty_data_path_rejected(tmp_path):
    payload = _config_dict(data_path="")

    with pytest.raises(ValueError, match="data_path"):
        load_config(_write(tmp_path, payload))


def test_missing_config_file_raises(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_config(tmp_path / "absent.yaml")
