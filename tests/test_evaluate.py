import json
from dataclasses import replace

import numpy as np
import pandas as pd
import pytest

from engine.config import load_config
from scripts.make_manifest import verify_manifest
from validation.evaluate import (
    SIZE_BUCKETS,
    _aggregate,
    _best_match,
    _build_breakdowns,
    _expected_sign,
    _false_alarm_rate,
    _is_none_or_nan,
    _json_default,
    _naive_attribution,
    _naive_top_slices,
    _rate,
    _size_bucket,
    _write_json_atomic,
    compare_driver_to_truth,
    evaluate_shocks,
    main,
    run_validation,
    write_validation,
)
from validation.plant import SHOCK_TYPES, plant_shocks

VALIDATION = "validation.json"


def _tiny_cells(weeks=120):
    return pd.DataFrame(
        {
            "week_start": pd.date_range("2000-01-03", periods=weeks, freq="7D"),
            "channel": ["store"] * weeks,
            "category": ["A"] * weeks,
            "state": ["TX"] * weeks,
            "units": [100] * weeks,
            "revenue": [1000.0] * weeks,
        }
    )


@pytest.fixture
def config():
    return load_config("config/retail.yaml")


@pytest.fixture(scope="module")
def tiny_evaluation():
    config = load_config("config/retail.yaml")
    cells = _tiny_cells()
    shocked, truth = plant_shocks(cells, config, seed=42, n_shocks=1)
    return evaluate_shocks(shocked, truth, cells, config), config


def test_evaluate_returns_all_metric_keys(tiny_evaluation):
    result, _ = tiny_evaluation
    for key in (
        "detection_recall",
        "attribution_exact",
        "attribution_partial",
        "attribution_top3",
        "false_alarm_rate",
        "naive_attribution_top3",
        "breakdown_by_type",
        "breakdown_by_depth",
        "breakdown_by_size_bucket",
        "runtime_seconds",
    ):
        assert key in result


def test_evaluate_metric_values_in_range(tiny_evaluation):
    result, _ = tiny_evaluation
    for key in ("attribution_exact", "attribution_partial", "attribution_top3"):
        assert result[key] is None or 0.0 <= result[key] <= 1.0
    assert 0.0 <= result["false_alarm_rate"] <= 1.0


def test_breakdown_by_type_has_every_type(tiny_evaluation):
    result, _ = tiny_evaluation
    breakdown = result["breakdown_by_type"]
    assert set(breakdown) == set(SHOCK_TYPES)
    populated = [entry for entry in breakdown.values() if entry["shocks"] > 0]
    assert len(populated) == 1
    empty = [entry for entry in breakdown.values() if entry["shocks"] == 0]
    assert all(entry["detection_recall"] is None for entry in empty)


def test_breakdown_by_depth_has_every_depth(tiny_evaluation):
    result, config = tiny_evaluation
    breakdown = result["breakdown_by_depth"]
    assert set(breakdown) == {str(depth) for depth in range(1, config.max_depth + 1)}


def test_breakdown_by_size_has_every_bucket(tiny_evaluation):
    result, _ = tiny_evaluation
    breakdown = result["breakdown_by_size_bucket"]
    assert len(breakdown) == len(SIZE_BUCKETS) - 1


def test_breakdown_of_empty_truth_is_all_null(config):
    breakdowns = _build_breakdowns([], [], config)
    assert all(entry["detection_recall"] is None for entry in breakdowns["by_type"].values())
    assert all(entry["avg_impact_pct"] is None for entry in breakdowns["by_type"].values())


def test_naive_ranks_by_absolute_excess(config):
    one_dim = replace(config, dimensions=("channel",), max_depth=1)
    aligned = pd.DataFrame(
        {
            "channel": ["store", "web"],
            "expected_revenue": [100.0, 100.0],
            "actual_revenue": [10.0, 90.0],
        }
    )
    slices = _naive_top_slices(aligned, -100.0, one_dim)
    assert slices == [{"channel": "store"}, {"channel": "web"}]


def test_naive_keeps_same_sign_only(config):
    one_dim = replace(config, dimensions=("channel",), max_depth=1)
    aligned = pd.DataFrame(
        {
            "channel": ["store", "web"],
            "expected_revenue": [100.0, 100.0],
            "actual_revenue": [250.0, 90.0],
        }
    )
    slices = _naive_top_slices(aligned, 150.0, one_dim)
    assert slices == [{"channel": "store"}]


class TestCompareDriverToTruth:
    def test_exact_match(self):
        dims = {"channel": "store", "category": "A", "state": "TX"}
        assert compare_driver_to_truth(dims, dict(dims)) == "exact"

    def test_partial_ancestor(self):
        driver = {"channel": "store", "category": None, "state": None}
        truth = {"channel": "store", "category": "A", "state": "TX"}
        assert compare_driver_to_truth(driver, truth) == "partial"

    def test_partial_descendant(self):
        driver = {"channel": "store", "category": "A", "state": "TX"}
        truth = {"channel": "store", "category": "A", "state": None}
        assert compare_driver_to_truth(driver, truth) == "partial"

    def test_no_match(self):
        driver = {"channel": "web", "category": "B", "state": "CA"}
        truth = {"channel": "store", "category": "A", "state": "TX"}
        assert compare_driver_to_truth(driver, truth) == "miss"

    def test_handles_pandas_na(self):
        driver = {"channel": "store", "category": pd.NA, "state": None}
        truth = {"channel": "store", "category": "A", "state": "TX"}
        assert compare_driver_to_truth(driver, truth) == "partial"


def _fake_truth():
    return [
        {
            "weeks": ["2002-01-07"],
            "dimensions": {"channel": "store", "category": None, "state": None},
            "type": "volume_drop",
            "factor": 0.5,
            "expected_total_impact_pct": 24.0,
        }
    ]


def test_run_validation_aggregates(monkeypatch):
    import validation.evaluate as evaluate_module

    real_config = load_config("config/retail.yaml")
    monkeypatch.setattr(evaluate_module, "load_config", lambda _path: real_config)
    monkeypatch.setattr(evaluate_module, "load_cells", lambda _config: pd.DataFrame())
    monkeypatch.setattr(
        evaluate_module,
        "plant_shocks",
        lambda cells, config, seed, n_shocks=10: (pd.DataFrame(), _fake_truth()),
    )

    def fake_eval(shocked, truth, cells, config):
        return {
            "detection_recall": 1.0,
            "attribution_exact": 1.0,
            "attribution_partial": 0.0,
            "attribution_top3": 1.0,
            "false_alarm_rate": 0.0,
            "naive_attribution_top3": 0.5,
            "breakdown_by_type": {},
            "breakdown_by_depth": {},
            "breakdown_by_size_bucket": {},
            "runtime_seconds": 0.0,
            "week_records": [],
            "truth": truth,
        }

    monkeypatch.setattr(evaluate_module, "evaluate_shocks", fake_eval)

    summary = run_validation("x.yaml", seeds=[1, 2], n_shocks=1)

    assert summary["seeds"] == [1, 2]
    assert "runtime_seconds" not in summary
    assert summary["metrics"]["attribution_top3"]["mean"] == 1.0
    assert summary["metrics"]["beat_naive_gap"]["mean"] == 0.5
    assert summary["targets"]["attribution_top3"]["met"] is True
    assert len(summary["per_seed"]) == 2
    assert summary["breakdowns"]["by_type"]["volume_drop"]["shocks"] == 2


def test_write_validation_writes_file_and_manifest(monkeypatch, tmp_path):
    import validation.evaluate as evaluate_module

    summary = {
        "parameters": {},
        "seeds": [100, 101],
        "metrics": {},
        "breakdowns": {},
        "targets": {},
        "per_seed": [],
    }
    monkeypatch.setattr(
        evaluate_module, "run_validation", lambda config_path, seeds, n_shocks: summary
    )

    path = write_validation(seeds=[100, 101], n_shocks=1, output_dir=tmp_path)

    assert path == tmp_path / VALIDATION
    written = json.loads(path.read_text(encoding="utf-8"))
    assert written["seeds"] == [100, 101]
    assert "runtime_seconds" not in written
    manifest = json.loads((tmp_path / "MANIFEST.json").read_text(encoding="utf-8"))
    assert manifest[VALIDATION]["rows"] is None
    verify_manifest(tmp_path)


def test_main_writes_validation(monkeypatch):
    import validation.evaluate as evaluate_module

    calls = []
    monkeypatch.setattr(evaluate_module, "write_validation", lambda: calls.append(True))

    main()

    assert calls == [True]


def test_expected_sign_by_type():
    assert _expected_sign({"type": "price_cut", "factor": 0.8}) == -1
    assert _expected_sign({"type": "volume_surge", "factor": 1.3}) == 1
    assert _expected_sign({"type": "volume_drop", "factor": 0.6}) == -1


def test_size_bucket_range_and_fallback():
    assert _size_bucket(3.0) == "2-5"
    assert _size_bucket(150.0) == "10+"


def test_is_none_or_nan():
    assert _is_none_or_nan(None)
    assert _is_none_or_nan(float("nan"))
    assert _is_none_or_nan(pd.NA)
    assert _is_none_or_nan("")
    assert not _is_none_or_nan(0)
    assert not _is_none_or_nan("x")
    assert not _is_none_or_nan([1, 2])


def test_rate_empty_is_none():
    assert _rate([]) is None


def test_aggregate_empty():
    assert _aggregate([None, None]) == {"mean": None, "std": None, "median": None, "n": 0}


def test_json_default_converts_numpy():
    assert _json_default(np.int64(3)) == 3
    assert _json_default(np.float64(1.5)) == 1.5
    assert _json_default(np.bool_(True)) is True
    with pytest.raises(TypeError):
        _json_default(object())


def test_json_atomic_cleans_temp_on_failure(tmp_path, monkeypatch):
    import validation.evaluate as evaluate_module

    def fail_replace(_source, _target):
        raise OSError("replace failed")

    monkeypatch.setattr(evaluate_module.os, "replace", fail_replace)

    with pytest.raises(OSError, match="replace failed"):
        _write_json_atomic({"a": 1}, tmp_path / VALIDATION)

    assert not list(tmp_path.glob(".*.tmp"))
    assert not (tmp_path / VALIDATION).exists()


def test_best_match_exact_partial_miss(config):
    def drivers(rows):
        return pd.DataFrame(rows, columns=list(config.dimensions))

    truth = {"channel": "store", "category": "A", "state": "TX"}
    exact = drivers(
        [
            {"channel": "web", "category": "B", "state": "CA"},
            {"channel": "store", "category": "A", "state": "TX"},
        ]
    )
    assert _best_match(exact, truth, config) == "exact"
    ancestor = drivers([{"channel": "store", "category": None, "state": None}])
    assert _best_match(ancestor, truth, config) == "partial"
    miss = drivers([{"channel": "web", "category": "B", "state": "CA"}])
    assert _best_match(miss, truth, config) == "miss"


def test_compare_with_empty_side_is_miss():
    assert compare_driver_to_truth({"channel": None}, {"channel": "store"}) == "miss"
    assert compare_driver_to_truth({"channel": "store"}, {"channel": None}) == "miss"


def test_false_alarm_rate_no_non_shock_weeks(config):
    week = pd.Timestamp("2002-01-07")
    evaluated = pd.DataFrame({config.time_column: [week], "is_flagged": [True]})
    assert _false_alarm_rate(evaluated, {week: {"type": "volume_drop"}}, config) == 0.0


def test_naive_attribution_empty_is_none(config):
    assert _naive_attribution([], pd.DataFrame(), config) is None


def test_write_validation_defaults_to_reporting_seeds(monkeypatch, tmp_path):
    import validation.evaluate as evaluate_module

    captured = {}

    def fake_run(config_path, seeds, n_shocks):
        captured["seeds"] = list(seeds)
        return {
            "parameters": {},
            "seeds": list(seeds),
            "metrics": {},
            "breakdowns": {},
            "targets": {},
            "per_seed": [],
        }

    monkeypatch.setattr(evaluate_module, "run_validation", fake_run)

    write_validation(config_path="x.yaml", output_dir=tmp_path)

    assert captured["seeds"] == list(range(100, 120))
