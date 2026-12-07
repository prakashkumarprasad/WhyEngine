from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from engine.config import Config
from engine.detect import add_expected, weekly_totals

MONDAY = date(2020, 1, 6)


def _cfg(**overrides):
    values = {
        "data_path": Path("data/gold/weekly_cells.parquet"),
        "time_column": "week_start",
        "dimensions": ("channel", "category", "state"),
        "value_column": "revenue",
        "quantity_column": "units",
        "baseline_lag_weeks": 1,
        "history_weeks": 8,
        "z_threshold": 3.5,
        "min_pct_change": 0.03,
        "max_depth": 3,
        "min_slice_share": 0.001,
        "prune_ratio": 0.9,
        "top_k": 3,
        "top_n_pre_prune": 50,
    }
    values.update(overrides)
    return Config(**values)


def _cells(revenue, start=MONDAY):
    weeks = pd.date_range(start=start, periods=len(revenue), freq="7D")
    return pd.DataFrame(
        {
            "week_start": weeks,
            "revenue": [float(value) for value in revenue],
            "units": [1] * len(revenue),
        }
    )


def _detect(revenue, **cfg_overrides):
    config = _cfg(**cfg_overrides)
    return add_expected(weekly_totals(_cells(revenue), config), config)


def test_fewer_weeks_than_lag_plus_half_history_no_flags():
    config = _cfg(baseline_lag_weeks=4, history_weeks=8)
    totals = weekly_totals(_cells([100] * 7), config)

    result = add_expected(totals, config)

    assert result["is_flagged"].sum() == 0


def test_constant_series_no_flags():
    result = _detect([100] * 20)

    assert result["is_flagged"].sum() == 0


def test_spike_up_and_dip_down_flagged_with_sign():
    values = [100] * 12 + [150] + [100, 100] + [50] + [100] * 5

    result = _detect(values)

    assert bool(result.loc[12, "is_flagged"])
    assert result.loc[12, "anomaly"] > 0
    assert bool(result.loc[15, "is_flagged"])
    assert result.loc[15, "anomaly"] < 0


def test_change_under_min_pct_change_not_flagged():
    values = [100] * 12 + [102] + [100] * 4

    result = _detect(values)

    assert not bool(result.loc[12, "is_flagged"])


def test_mad_zero_with_real_change_flagged_via_floor():
    values = [100] * 12 + [120]

    result = _detect(values)

    assert bool(result.loc[12, "is_flagged"])
    assert abs(result.loc[12, "z_score"]) > 1e6


def test_missing_baseline_week_not_flagged():
    start = MONDAY
    weeks = pd.date_range(start, periods=15, freq="7D").delete(11)
    revenue = [100.0] * 11 + [200.0, 100.0, 100.0]
    cells = pd.DataFrame({"week_start": weeks, "revenue": revenue, "units": [1] * len(weeks)})
    config = _cfg()

    result = add_expected(weekly_totals(cells, config), config)

    assert pd.isna(result.loc[12, "baseline_revenue"])
    assert pd.isna(result.loc[12, "ratio"])
    assert not bool(result.loc[12, "is_flagged"])


def test_baseline_zero_not_flagged():
    values = [100] * 6 + [0] + [100] * 6

    result = _detect(values)

    assert result.loc[7, "baseline_revenue"] == 0
    assert pd.isna(result.loc[7, "ratio"])
    assert not bool(result.loc[7, "is_flagged"])


def test_shuffled_input_gives_same_output():
    values = [100, 110, 90, 130, 80, 105, 95, 115, 100, 125, 75, 130, 85, 110]
    config = _cfg()
    cells = _cells(values)

    first = add_expected(weekly_totals(cells, config), config)
    shuffled = cells.sample(frac=1, random_state=7).reset_index(drop=True)
    second = add_expected(weekly_totals(shuffled, config), config)

    pd.testing.assert_frame_equal(first.reset_index(drop=True), second.reset_index(drop=True))


def test_gap_does_not_shift_baseline():
    week_dates = pd.date_range(MONDAY, periods=9, freq="7D")
    revenue = [100, 200, 300, 400, 500, 600, 700, 800, 900]
    keep = [0, 1, 2, 4, 5, 6, 7, 8]
    cells = pd.DataFrame(
        {
            "week_start": week_dates[keep],
            "revenue": [float(revenue[index]) for index in keep],
            "units": [1] * len(keep),
        }
    )
    config = _cfg(baseline_lag_weeks=2)

    totals = weekly_totals(cells, config)
    result = add_expected(totals, config)

    by_date = totals.set_index("week_start")["revenue"]
    expected = result["week_start"].sub(pd.Timedelta(weeks=2)).map(by_date)
    pd.testing.assert_series_equal(result["baseline_revenue"], expected, check_names=False)


def _detect_with_start(revenue, start):
    config = _cfg()
    return add_expected(weekly_totals(_cells(revenue, start=start), config), config)


def test_year_boundary_weeks():
    start = date(2020, 12, 21)
    values = [100, 110, 120, 130, 140]

    result = _detect_with_start(values, start)

    assert result.loc[2, "week_start"] == pd.Timestamp("2021-01-04")
    assert result.loc[2, "baseline_revenue"] == 110


def test_large_values_no_overflow():
    values = [1e12] * 12 + [2e12] + [1e12] * 4

    result = _detect(values)

    assert bool(result.loc[12, "is_flagged"])
    assert np.isfinite(result.loc[12, "anomaly"])
    assert np.isfinite(result.loc[12, "z_score"])
    assert np.isfinite(result.loc[12, "expected_revenue"])


def test_growth_and_z_use_history_before_current_week():
    ratios = [1.0, 1.1, 0.9, 1.2, 0.8, 1.05, 0.95, 1.15, 1.0, 1.25, 0.75, 1.3, 0.85, 1.1, 1.4, 0.9]
    values = [100.0]
    for ratio in ratios:
        values.append(values[-1] * ratio)

    result = _detect(values)
    window = ratios[6:14]
    median = float(np.median(window))
    mad = float(np.median(np.abs(np.array(window) - median)))
    current = ratios[14]

    assert result.loc[15, "growth_g"] == pytest.approx(median)
    assert result.loc[15, "ratio"] == pytest.approx(current)
    assert result.loc[15, "z_score"] == pytest.approx(0.6745 * (current - median) / mad)


def test_expected_and_anomaly_follow_formula():
    values = [100, 110, 90, 130, 80, 105, 95, 115, 100, 125, 75, 130, 85, 110]

    result = _detect(values)
    evaluated = result["growth_g"].notna()

    assert np.allclose(
        result.loc[evaluated, "expected_revenue"],
        result.loc[evaluated, "growth_g"] * result.loc[evaluated, "baseline_revenue"],
    )
    assert np.allclose(
        result.loc[evaluated, "anomaly"],
        result.loc[evaluated, "revenue"] - result.loc[evaluated, "expected_revenue"],
    )


def test_repeated_runs_identical():
    values = [100, 110, 90, 130, 80, 105, 95, 115, 100, 125]

    first = _detect(values)
    second = _detect(values)

    pd.testing.assert_frame_equal(first, second)


def test_weekly_totals_sums_cells_and_fills_missing_weeks():
    week_dates = pd.date_range(MONDAY, periods=4, freq="7D")
    cells = pd.DataFrame(
        {
            "week_start": [week_dates[0], week_dates[0], week_dates[1], week_dates[3]],
            "revenue": [60.0, 40.0, 100.0, 200.0],
            "units": [6, 4, 10, 20],
        }
    )
    config = _cfg()

    totals = weekly_totals(cells, config)

    assert len(totals) == 4
    assert totals.loc[0, "revenue"] == 100.0
    assert totals.loc[0, "units"] == 10
    assert pd.isna(totals.loc[2, "revenue"])
