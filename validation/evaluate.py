import itertools
import json
import logging
import os
import tempfile
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from engine.config import load_config
from engine.detect import add_expected, weekly_totals
from engine.drivers import find_drivers
from engine.loader import load_cells
from engine.pvm import ACTUAL_REVENUE, EXPECTED_REVENUE, align_week
from scripts.make_manifest import write_manifest
from validation.plant import (
    MIN_PLANTED_SHARE,
    PRICE_CUT_RANGE,
    SHOCK_TYPES,
    VOLUME_DROP_RANGE,
    VOLUME_SURGE_RANGE,
    WEEKS_PER_SHOCK,
    plant_shocks,
)

LOGGER = logging.getLogger(__name__)
IMPACT_THRESHOLD_PCT = 5.0
SIZE_BUCKETS = (0.0, 0.5, 1.0, 2.0, 5.0, 10.0, 100.0)
DEFAULT_CONFIG = "config/retail.yaml"
VALIDATION_NAME = "validation.json"
TARGET_RECALL = 0.9
TARGET_FALSE_ALARM = 0.05
TARGET_ATTRIBUTION = 0.8
METRIC_NAMES = (
    "detection_recall",
    "attribution_exact",
    "attribution_partial",
    "attribution_top3",
    "false_alarm_rate",
    "naive_attribution_top3",
)
DRIVER_DIM_KEYS = ("channel", "category", "state")


def evaluate_shocks(
    shocked_cells: pd.DataFrame,
    truth: list[dict[str, Any]],
    original_cells: pd.DataFrame,
    config,
) -> dict[str, Any]:
    """Run the full validation evaluation on one shocked data set."""
    started = time.perf_counter()

    totals = add_expected(weekly_totals(shocked_cells, config), config)
    evaluated = totals[totals["growth_g"].notna()].copy()
    by_week = evaluated.set_index(config.time_column)

    shock_week_map = {}
    for shock in truth:
        for week_str in shock["weeks"]:
            shock_week_map[pd.Timestamp(week_str)] = shock

    week_records = []
    for week, shock in shock_week_map.items():
        if week not in by_week.index:
            continue
        row = by_week.loc[week]
        anomaly = float(row["anomaly"])
        growth = float(row["growth_g"])
        if pd.isna(anomaly) or pd.isna(growth):
            continue
        expected_sign = _expected_sign(shock)
        flagged = bool(row["is_flagged"])
        detected = flagged and np.sign(anomaly) == expected_sign
        aligned = align_week(shocked_cells, week, growth, config)
        drivers = find_drivers(aligned, anomaly, config)
        match = _best_match(drivers, shock["dimensions"], config)
        week_records.append(
            {
                "week": week,
                "shock": shock,
                "anomaly": anomaly,
                "detected": detected,
                "match": match,
                "high_impact": shock["expected_total_impact_pct"] >= IMPACT_THRESHOLD_PCT,
            }
        )

    detection_recall = _rate([r["detected"] for r in week_records if r["high_impact"]])
    attribution_exact = _rate([r["match"] == "exact" for r in week_records])
    attribution_partial = _rate([r["match"] == "partial" for r in week_records])
    attribution_top3 = _rate([r["match"] in ("exact", "partial") for r in week_records])
    false_alarm_rate = _false_alarm_rate(evaluated, shock_week_map, config)
    naive_attribution = _naive_attribution(week_records, shocked_cells, config)

    breakdowns = _build_breakdowns(truth, week_records, config)
    runtime = time.perf_counter() - started

    return {
        "detection_recall": detection_recall,
        "attribution_exact": attribution_exact,
        "attribution_partial": attribution_partial,
        "attribution_top3": attribution_top3,
        "false_alarm_rate": false_alarm_rate,
        "naive_attribution_top3": naive_attribution,
        "breakdown_by_type": breakdowns["by_type"],
        "breakdown_by_depth": breakdowns["by_depth"],
        "breakdown_by_size_bucket": breakdowns["by_size_bucket"],
        "runtime_seconds": runtime,
        "week_records": week_records,
        "truth": truth,
    }


def _expected_sign(shock: dict[str, Any]) -> int:
    if shock["type"] == "price_cut":
        return -1
    return 1 if shock["factor"] > 1 else -1


def _best_match(drivers: pd.DataFrame, truth_dims, config) -> str:
    """Return the best match among the top-3 drivers (exact preferred over partial)."""
    matches = []
    for _, driver in drivers.head(config.top_k).iterrows():
        driver_dims = {dim: driver[dim] for dim in config.dimensions}
        matches.append(compare_driver_to_truth(driver_dims, truth_dims))
    if "exact" in matches:
        return "exact"
    if "partial" in matches:
        return "partial"
    return "miss"


def _rate(values: list[bool]) -> float | None:
    if not values:
        return None
    return sum(values) / len(values)


def _false_alarm_rate(evaluated, shock_week_map, config) -> float:
    shock_weeks = set(shock_week_map)
    non_shock = evaluated[~evaluated[config.time_column].isin(shock_weeks)]
    if non_shock.empty:
        return 0.0
    return int(non_shock["is_flagged"].sum()) / len(non_shock)


def _naive_attribution(week_records, shocked_cells, config) -> float | None:
    """Naive baseline: same candidates, ranked by abs(actual - baseline), no growth/pruning."""
    if not week_records:
        return None
    hits = 0
    for record in week_records:
        aligned_naive = align_week(shocked_cells, record["week"], 1.0, config)
        slices = _naive_top_slices(aligned_naive, record["anomaly"], config)
        truth_dims = record["shock"]["dimensions"]
        if any(
            compare_driver_to_truth(slice_dims, truth_dims) in ("exact", "partial")
            for slice_dims in slices
        ):
            hits += 1
    return hits / len(week_records)


def _naive_top_slices(aligned_naive, anomaly: float, config) -> list[dict[str, Any]]:
    """Rank all candidate slices by abs(actual - baseline); no pruning, no growth scaling."""
    dimensions = list(config.dimensions)
    total_expected = float(aligned_naive[EXPECTED_REVENUE].sum())
    entries = []
    for size in range(1, config.max_depth + 1):
        for subset in itertools.combinations(dimensions, size):
            grouped = (
                aligned_naive.groupby(list(subset), observed=True, sort=False)[
                    [EXPECTED_REVENUE, ACTUAL_REVENUE]
                ]
                .sum()
                .reset_index()
            )
            grouped["excess"] = grouped[ACTUAL_REVENUE] - grouped[EXPECTED_REVENUE]
            if total_expected > 0:
                largest = grouped[[EXPECTED_REVENUE, ACTUAL_REVENUE]].max(axis=1)
                grouped = grouped.loc[largest / total_expected >= config.min_slice_share]
            if anomaly > 0:
                grouped = grouped.loc[grouped["excess"] > 0]
            else:
                grouped = grouped.loc[grouped["excess"] < 0]
            for _, row in grouped.iterrows():
                slice_dims = {
                    dim: (None if dim not in grouped.columns or pd.isna(row[dim]) else row[dim])
                    for dim in dimensions
                }
                entries.append((abs(float(row["excess"])), slice_dims))
    entries.sort(key=lambda item: item[0], reverse=True)
    return [slice_dims for _, slice_dims in entries[: config.top_k]]


def _build_breakdowns(truth, week_records, config) -> dict[str, Any]:
    depth_keys = [str(depth) for depth in range(1, config.max_depth + 1)]
    size_keys = [
        f"{SIZE_BUCKETS[i]:g}-{SIZE_BUCKETS[i + 1]:g}" for i in range(len(SIZE_BUCKETS) - 1)
    ]
    return {
        "by_type": _breakdown(list(SHOCK_TYPES), lambda shock: shock["type"], truth, week_records),
        "by_depth": _breakdown(depth_keys, lambda shock: str(_depth(shock)), truth, week_records),
        "by_size_bucket": _breakdown(
            size_keys,
            lambda shock: _size_bucket(shock["expected_total_impact_pct"]),
            truth,
            week_records,
        ),
    }


def _breakdown(defined_keys, key_func, truth, week_records) -> dict[str, Any]:
    acc = {
        key: {
            "shocks": 0,
            "impacts": [],
            "weeks": 0,
            "high_impact": 0,
            "detected": 0,
            "attributed": 0,
        }
        for key in defined_keys
    }
    for shock in truth:
        key = key_func(shock)
        acc[key]["shocks"] += 1
        acc[key]["impacts"].append(shock["expected_total_impact_pct"])
    for record in week_records:
        key = key_func(record["shock"])
        acc[key]["weeks"] += 1
        if record["high_impact"]:
            acc[key]["high_impact"] += 1
            if record["detected"]:
                acc[key]["detected"] += 1
        if record["match"] in ("exact", "partial"):
            acc[key]["attributed"] += 1
    result = {}
    for key, values in acc.items():
        result[key] = {
            "shocks": values["shocks"],
            "shock_weeks": values["weeks"],
            "avg_impact_pct": (float(np.mean(values["impacts"])) if values["impacts"] else None),
            "detection_recall": (
                values["detected"] / values["high_impact"] if values["high_impact"] > 0 else None
            ),
            "attribution_top3": (
                values["attributed"] / values["weeks"] if values["weeks"] > 0 else None
            ),
        }
    return result


def _depth(shock: dict[str, Any]) -> int:
    return sum(1 for value in shock["dimensions"].values() if not _is_none_or_nan(value))


def _size_bucket(impact: float) -> str:
    for index in range(len(SIZE_BUCKETS) - 1):
        low, high = SIZE_BUCKETS[index], SIZE_BUCKETS[index + 1]
        if low <= impact < high:
            return f"{low:g}-{high:g}"
    return f"{SIZE_BUCKETS[-2]:g}+"


def _is_none_or_nan(value) -> bool:
    """Check if a value is None, NaN, an empty string, or pandas NA."""
    if value is None:
        return True
    try:
        if pd.isna(value):
            return True
    except (TypeError, ValueError):
        pass
    return isinstance(value, str) and value == ""


def compare_driver_to_truth(driver_dims, truth_dims) -> str:
    """Compare a driver slice to a truth slice: exact, partial (ancestor/descendant), or miss."""
    driver_fixed = {k: v for k, v in driver_dims.items() if not _is_none_or_nan(v)}
    truth_fixed = {k: v for k, v in truth_dims.items() if not _is_none_or_nan(v)}
    if not driver_fixed or not truth_fixed:
        return "miss"
    if driver_fixed == truth_fixed:
        return "exact"
    is_ancestor = all(truth_fixed.get(key) == value for key, value in driver_fixed.items()) and len(
        driver_fixed
    ) < len(truth_fixed)
    is_descendant = all(
        driver_fixed.get(key) == value for key, value in truth_fixed.items()
    ) and len(truth_fixed) < len(driver_fixed)
    if is_ancestor or is_descendant:
        return "partial"
    return "miss"


def run_validation(config_path: str = DEFAULT_CONFIG, seeds=None, n_shocks: int = 10) -> dict:
    """Run planting + evaluation across seeds and return an aggregated summary."""
    config = load_config(config_path)
    cells = load_cells(config)
    seed_list = list(range(10)) if seeds is None else [int(seed) for seed in seeds]

    started = time.perf_counter()
    per_seed = []
    all_truth = []
    all_week_records = []
    for seed in seed_list:
        shocked, truth = plant_shocks(cells, config, seed=seed, n_shocks=n_shocks)
        result = evaluate_shocks(shocked, truth, cells, config)
        all_truth.extend(result["truth"])
        all_week_records.extend(result["week_records"])
        per_seed.append(
            {
                "seed": seed,
                **{name: result[name] for name in METRIC_NAMES},
                "runtime_seconds": result["runtime_seconds"],
            }
        )
    total_runtime = time.perf_counter() - started

    return _summarize(
        config,
        config_path,
        seed_list,
        n_shocks,
        per_seed,
        all_truth,
        all_week_records,
        total_runtime,
    )


def _summarize(config, config_path, seeds, n_shocks, per_seed, truth, week_records, runtime):
    metrics = {name: _aggregate([row[name] for row in per_seed]) for name in METRIC_NAMES}
    gaps = [
        row["attribution_top3"] - row["naive_attribution_top3"]
        for row in per_seed
        if row["attribution_top3"] is not None and row["naive_attribution_top3"] is not None
    ]
    metrics["beat_naive_gap"] = _aggregate(gaps)
    breakdowns = _build_breakdowns(truth, week_records, config)

    return {
        "parameters": _parameters(config, config_path, n_shocks, len(seeds)),
        "seeds": seeds,
        "metrics": metrics,
        "breakdowns": breakdowns,
        "targets": _targets(metrics),
        "runtime_seconds": float(runtime),
        "per_seed": per_seed,
    }


def _parameters(config, config_path: str, n_shocks: int, seed_count: int) -> dict[str, Any]:
    return {
        "config_path": config_path,
        "baseline_lag_weeks": config.baseline_lag_weeks,
        "history_weeks": config.history_weeks,
        "z_threshold": config.z_threshold,
        "min_pct_change": config.min_pct_change,
        "max_depth": config.max_depth,
        "min_slice_share": config.min_slice_share,
        "prune_ratio": config.prune_ratio,
        "top_k": config.top_k,
        "top_n_pre_prune": config.top_n_pre_prune,
        "n_shocks_per_seed": n_shocks,
        "seed_count": seed_count,
        "weeks_per_shock": WEEKS_PER_SHOCK,
        "min_planted_share": MIN_PLANTED_SHARE,
        "volume_drop_factor_range": list(VOLUME_DROP_RANGE),
        "price_cut_factor_range": list(PRICE_CUT_RANGE),
        "volume_surge_factor_range": list(VOLUME_SURGE_RANGE),
        "impact_threshold_pct": IMPACT_THRESHOLD_PCT,
    }


def _aggregate(values) -> dict[str, Any]:
    clean = [float(value) for value in values if value is not None]
    if not clean:
        return {"mean": None, "std": None, "median": None, "n": 0}
    return {
        "mean": float(np.mean(clean)),
        "std": float(np.std(clean)),
        "median": float(np.median(clean)),
        "n": len(clean),
    }


def _targets(metrics) -> dict[str, Any]:
    return {
        "detection_recall": _at_least(metrics["detection_recall"]["mean"], TARGET_RECALL),
        "false_alarm_rate": _at_most(metrics["false_alarm_rate"]["mean"], TARGET_FALSE_ALARM),
        "attribution_top3": _at_least(metrics["attribution_top3"]["mean"], TARGET_ATTRIBUTION),
        "beat_naive": {
            "target": "> naive attribution",
            "value": metrics["beat_naive_gap"]["mean"],
            "met": (metrics["beat_naive_gap"]["mean"] or 0.0) > 0.0,
        },
    }


def _at_least(value, target: float) -> dict[str, Any]:
    return {"target": target, "value": value, "met": value is not None and value >= target}


def _at_most(value, target: float) -> dict[str, Any]:
    return {"target": target, "value": value, "met": value is not None and value <= target}


def write_validation(
    seeds=None,
    n_shocks: int = 10,
    config_path: str = DEFAULT_CONFIG,
    output_dir=None,
) -> Path:
    """Run reporting-seed validation, write validation.json atomically, refresh the manifest."""
    if seeds is None:
        seeds = list(range(100, 120))
    summary = run_validation(config_path, seeds, n_shocks)
    data_dir = (
        Path(output_dir) if output_dir is not None else load_config(config_path).data_file().parent
    )
    target = data_dir / VALIDATION_NAME
    _write_json_atomic(summary, target)
    write_manifest(data_dir)
    return target


def _write_json_atomic(payload: dict, target: Path) -> None:
    handle, temp_name = tempfile.mkstemp(
        dir=target.parent, prefix=f".{target.name}-", suffix=".tmp"
    )
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(payload, stream, indent=2, sort_keys=True, default=_json_default)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, target)
    except BaseException:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
        raise


def _json_default(value):
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        return float(value)
    if isinstance(value, np.bool_):
        return bool(value)
    raise TypeError(f"not JSON serializable: {type(value)}")


def main() -> None:
    target = write_validation()
    LOGGER.info("wrote %s", target)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
