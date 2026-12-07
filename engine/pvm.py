import math

import numpy as np
import pandas as pd

MONDAY = 0
EXPECTED_UNITS = "expected_units"
EXPECTED_REVENUE = "expected_revenue"
ACTUAL_UNITS = "actual_units"
ACTUAL_REVENUE = "actual_revenue"
NUMERIC_COLUMNS = (EXPECTED_UNITS, EXPECTED_REVENUE, ACTUAL_UNITS, ACTUAL_REVENUE)
EFFECT_COLUMNS = ("price", "volume", "mix", "new_lost")


def align_week(cells: pd.DataFrame, week, g: float, config) -> pd.DataFrame:
    """Align one actual week with its baseline week scaled by growth g."""
    week = pd.Timestamp(week)
    if week.day_of_week != MONDAY:
        raise ValueError(f"week must be a Monday: {week.date()}")
    g = _growth(g)

    required = [
        config.time_column,
        *config.dimensions,
        config.quantity_column,
        config.value_column,
    ]
    missing = [column for column in required if column not in cells.columns]
    if missing:
        raise ValueError(f"missing required columns: {missing}")

    baseline_week = week - pd.Timedelta(weeks=config.baseline_lag_weeks)
    actual = _week_rows(cells, week, config)
    baseline = _week_rows(cells, baseline_week, config)
    if baseline.empty:
        raise ValueError(f"baseline week not found: {baseline_week.date()}")

    _check_numbers(actual[[config.quantity_column, config.value_column]], "actual cells")
    _check_numbers(baseline[[config.quantity_column, config.value_column]], "baseline cells")

    actual = actual.rename(
        columns={config.quantity_column: ACTUAL_UNITS, config.value_column: ACTUAL_REVENUE}
    )
    baseline = baseline.rename(
        columns={config.quantity_column: EXPECTED_UNITS, config.value_column: EXPECTED_REVENUE}
    )
    baseline[EXPECTED_UNITS] = baseline[EXPECTED_UNITS] * g
    baseline[EXPECTED_REVENUE] = baseline[EXPECTED_REVENUE] * g

    dimensions = list(config.dimensions)
    aligned = pd.merge(baseline, actual, on=dimensions, how="outer")
    aligned[list(NUMERIC_COLUMNS)] = aligned[list(NUMERIC_COLUMNS)].fillna(0.0).astype("float64")
    return aligned.sort_values(dimensions).reset_index(drop=True)


def decompose(aligned: pd.DataFrame) -> pd.DataFrame:
    """Add price, volume, mix and new/lost effects to aligned cells."""
    missing = [column for column in NUMERIC_COLUMNS if column not in aligned.columns]
    if missing:
        raise ValueError(f"missing required columns: {missing}")
    _check_numbers(aligned[list(NUMERIC_COLUMNS)], "aligned cells")
    _check_revenue_without_units(aligned)

    result = aligned.copy()
    expected_units = result[EXPECTED_UNITS]
    expected_revenue = result[EXPECTED_REVENUE]
    actual_units = result[ACTUAL_UNITS]
    actual_revenue = result[ACTUAL_REVENUE]
    continuing = (expected_units > 0) & (actual_units > 0)

    price = pd.Series(0.0, index=result.index)
    volume = pd.Series(0.0, index=result.index)
    mix = pd.Series(0.0, index=result.index)
    total_expected_units = expected_units[continuing].sum()
    if total_expected_units > 0:
        total_actual_units = actual_units[continuing].sum()
        expected_price = expected_revenue[continuing] / expected_units[continuing]
        actual_price = actual_revenue[continuing] / actual_units[continuing]
        expected_share = expected_units[continuing] / total_expected_units
        actual_share = actual_units[continuing] / total_actual_units
        price[continuing] = (actual_price - expected_price) * actual_units[continuing]
        volume[continuing] = (
            (total_actual_units - total_expected_units) * expected_share * expected_price
        )
        mix[continuing] = (actual_share - expected_share) * total_actual_units * expected_price

    new_lost = pd.Series(0.0, index=result.index)
    new_cells = (~continuing) & (expected_units == 0)
    lost_cells = (~continuing) & (actual_units == 0)
    new_lost[new_cells] = actual_revenue[new_cells]
    new_lost[lost_cells] = new_lost[lost_cells] - expected_revenue[lost_cells]

    result["price"] = price
    result["volume"] = volume
    result["mix"] = mix
    result["new_lost"] = new_lost
    return result


def _growth(value) -> float:
    try:
        g = float(value)
    except (TypeError, ValueError) as error:
        raise ValueError("g must be a finite non-negative number") from error
    if not math.isfinite(g) or g < 0:
        raise ValueError("g must be a finite non-negative number")
    return g


def _week_rows(cells: pd.DataFrame, week: pd.Timestamp, config) -> pd.DataFrame:
    columns = [*config.dimensions, config.quantity_column, config.value_column]
    return cells.loc[cells[config.time_column] == week, columns].copy()


def _check_numbers(values: pd.DataFrame, name: str) -> None:
    numbers = values.astype("float64")
    if numbers.isna().any().any():
        raise ValueError(f"NaN values in {name}")
    array = numbers.to_numpy()
    if not np.isfinite(array).all():
        raise ValueError(f"infinite values in {name}")
    if (array < 0).any():
        raise ValueError(f"negative values in {name}")


def _check_revenue_without_units(aligned: pd.DataFrame) -> None:
    expected_bad = (aligned[EXPECTED_REVENUE] > 0) & (aligned[EXPECTED_UNITS] == 0)
    actual_bad = (aligned[ACTUAL_REVENUE] > 0) & (aligned[ACTUAL_UNITS] == 0)
    if expected_bad.any():
        raise ValueError("expected revenue above 0 with expected units 0")
    if actual_bad.any():
        raise ValueError("actual revenue above 0 with actual units 0")
