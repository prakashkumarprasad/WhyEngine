import math

import numpy as np
import pandas as pd

MAD_FLOOR = 1e-9
MODIFIED_Z_SCALE = 0.6745
WEEK_FREQUENCY = "7D"
FLAG_COLUMN = "is_flagged"
EXPECTED_COLUMNS = (
    "baseline_revenue",
    "ratio",
    "growth_g",
    "expected_revenue",
    "anomaly",
    "z_score",
)


def weekly_totals(cells: pd.DataFrame, config) -> pd.DataFrame:
    """Sum cells into one row per week, including missing weeks as NaN."""
    columns = [config.value_column, config.quantity_column]
    grouped = cells.groupby(config.time_column, observed=True, sort=True)[columns].sum()
    full_weeks = pd.date_range(grouped.index.min(), grouped.index.max(), freq=WEEK_FREQUENCY)
    totals = grouped.reindex(full_weeks)
    totals.index.name = config.time_column
    return totals.reset_index()


def add_expected(totals: pd.DataFrame, config) -> pd.DataFrame:
    """Add baseline, ratio, growth, expected, anomaly, z-score and flag columns."""
    result = totals.copy()
    value = config.value_column
    baseline = result[value].shift(config.baseline_lag_weeks)
    ratio = (result[value] / baseline).where(baseline > 0)

    history = ratio.shift(1)
    minimum = math.ceil(config.history_weeks / 2)
    window = history.rolling(window=config.history_weeks, min_periods=minimum)
    growth = window.apply(_history_median, raw=True)
    mad = window.apply(_history_mad, raw=True)
    safe_mad = mad.mask(mad == 0, MAD_FLOOR)

    z_score = MODIFIED_Z_SCALE * (ratio - growth) / safe_mad
    expected = growth * baseline
    anomaly = result[value] - expected
    pct_change = (anomaly.abs() / expected).where(expected > 0)
    flagged = (z_score.abs() >= config.z_threshold) & (pct_change >= config.min_pct_change)

    result[EXPECTED_COLUMNS[0]] = baseline
    result[EXPECTED_COLUMNS[1]] = ratio
    result[EXPECTED_COLUMNS[2]] = growth
    result[EXPECTED_COLUMNS[3]] = expected
    result[EXPECTED_COLUMNS[4]] = anomaly
    result[EXPECTED_COLUMNS[5]] = z_score
    result[FLAG_COLUMN] = flagged.fillna(False).astype(bool)
    return result


def _history_median(values: np.ndarray) -> float:
    valid = values[~np.isnan(values)]
    return float(np.median(valid))


def _history_mad(values: np.ndarray) -> float:
    valid = values[~np.isnan(values)]
    median = np.median(valid)
    return float(np.median(np.abs(valid - median)))
