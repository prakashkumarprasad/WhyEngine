from typing import Any

import numpy as np
import pandas as pd

MIN_PLANTED_SHARE = 0.15
VOLUME_DROP_RANGE = (0.5, 0.7)
PRICE_CUT_RANGE = (0.75, 0.9)
VOLUME_SURGE_RANGE = (1.2, 1.5)
SHOCK_TYPES = ("volume_drop", "price_cut", "volume_surge")
WEEKS_PER_SHOCK = 3
MIN_GAP_WEEKS = 1


def plant_shocks(
    cells: pd.DataFrame,
    config,
    seed: int,
    n_shocks: int = 10,
    min_planted_share: float = MIN_PLANTED_SHARE,
    volume_drop_factor_range: tuple[float, float] = VOLUME_DROP_RANGE,
    price_cut_factor_range: tuple[float, float] = PRICE_CUT_RANGE,
    volume_surge_factor_range: tuple[float, float] = VOLUME_SURGE_RANGE,
) -> tuple[pd.DataFrame, list[dict[str, Any]]]:
    """
    Plant known anomalies (shocks) into weekly cells for validation.

    Args:
        cells: Weekly cells DataFrame with week_start, channel, category, state, units, revenue
        config: Config object with dimensions, time_column, etc.
        seed: Random seed for reproducibility
        n_shocks: Number of shocks to plant
        min_planted_share: Minimum expected share of total revenue for a slice
        volume_drop_factor_range: Factor range for volume_drop shocks (units & revenue)
        price_cut_factor_range: Factor range for price_cut shocks (revenue only)
        volume_surge_factor_range: Factor range for volume_surge shocks (units & revenue)

    Returns:
        (shocked_cells, truth) where shocked_cells is a new DataFrame with shocks applied,
        and truth is a list of dicts describing each planted shock.
    """
    if not isinstance(seed, int):
        raise ValueError("seed must be an integer")
    if n_shocks <= 0:
        raise ValueError("n_shocks must be positive")
    if not 0 < min_planted_share <= 1:
        raise ValueError("min_planted_share must be in (0, 1]")
    if not 0 < volume_drop_factor_range[0] <= volume_drop_factor_range[1] < 1:
        raise ValueError("volume_drop_factor_range must be in (0, 1)")
    if not 0 < price_cut_factor_range[0] <= price_cut_factor_range[1] < 1:
        raise ValueError("price_cut_factor_range must be in (0, 1)")
    if not 1 < volume_surge_factor_range[0] <= volume_surge_factor_range[1]:
        raise ValueError("volume_surge_factor_range must be > 1")

    rng = np.random.default_rng(seed)
    shocked = cells.copy()
    time_col = config.time_column
    dim_cols = list(config.dimensions)

    last_52_start, last_52_end = _get_last_52_weeks(cells, time_col)
    candidate_weeks = shocked[
        (shocked[time_col] >= last_52_start) & (shocked[time_col] <= last_52_end)
    ][time_col].unique()
    candidate_weeks = np.sort(candidate_weeks)
    if len(candidate_weeks) < WEEKS_PER_SHOCK * n_shocks + MIN_GAP_WEEKS * (n_shocks - 1):
        raise ValueError(f"cannot fit {n_shocks} shocks in available weeks")

    weekly_totals = _compute_weekly_totals(shocked, time_col, config.value_column)

    truth = []
    available_starts = candidate_weeks[: -WEEKS_PER_SHOCK + 1]

    for _ in range(n_shocks):
        max_attempts = 100
        for _attempt in range(max_attempts):
            if len(available_starts) == 0:
                raise ValueError("cannot place more shocks: no available weeks")

            start_idx = rng.integers(0, len(available_starts))
            start_week = available_starts[start_idx]
            shock_weeks = pd.date_range(start_week, periods=WEEKS_PER_SHOCK, freq="7D")

            total_revenue = sum(weekly_totals.get(w, 0) for w in shock_weeks)
            if total_revenue <= 0:
                available_starts = np.delete(available_starts, start_idx)
                continue

            slice_info = _sample_slice(
                shocked,
                dim_cols,
                time_col,
                config.value_column,
                shock_weeks,
                total_revenue,
                min_planted_share,
                rng,
            )
            if slice_info is None:
                available_starts = np.delete(available_starts, start_idx)
                continue

            shock_type = rng.choice(SHOCK_TYPES)
            if shock_type == "volume_drop":
                factor = rng.uniform(*volume_drop_factor_range)
            elif shock_type == "price_cut":
                factor = rng.uniform(*price_cut_factor_range)
            else:
                factor = rng.uniform(*volume_surge_factor_range)

            _apply_shock(shocked, time_col, dim_cols, shock_weeks, slice_info, shock_type, factor)

            impact_pct = _compute_impact_pct(
                shocked, cells, time_col, dim_cols, shock_weeks, slice_info, total_revenue
            )

            full_dimensions = {dim: slice_info.get(dim) for dim in dim_cols}

            truth.append(
                {
                    "weeks": [w.strftime("%Y-%m-%d") for w in shock_weeks],
                    "dimensions": full_dimensions,
                    "type": shock_type,
                    "factor": float(factor),
                    "expected_total_impact_pct": float(impact_pct),
                }
            )

            blocked = _block_weeks(available_starts, start_week, WEEKS_PER_SHOCK, MIN_GAP_WEEKS)
            available_starts = np.setdiff1d(available_starts, blocked)
            break
        else:
            raise ValueError("failed to place shock after max attempts")

    return shocked, truth


def _get_last_52_weeks(cells: pd.DataFrame, time_col: str) -> tuple[pd.Timestamp, pd.Timestamp]:
    max_week = cells[time_col].max()
    last_52_end = max_week
    last_52_start = max_week - pd.Timedelta(weeks=51)
    return last_52_start, last_52_end


def _compute_weekly_totals(
    cells: pd.DataFrame, time_col: str, value_col: str
) -> dict[pd.Timestamp, float]:
    return cells.groupby(time_col, observed=True)[value_col].sum().to_dict()


def _sample_slice(
    cells: pd.DataFrame,
    dim_cols: list[str],
    time_col: str,
    value_col: str,
    shock_weeks: pd.DatetimeIndex,
    total_revenue: float,
    min_planted_share: float,
    rng: np.random.Generator,
) -> dict[str, str] | None:
    slice_cells = cells[cells[time_col].isin(shock_weeks)]
    if slice_cells.empty:
        return None

    max_depth = len(dim_cols)
    depths = rng.permutation(max_depth) + 1
    for depth in depths:
        candidates = []
        for combo in _dimension_combinations(dim_cols, int(depth)):
            grouped = slice_cells.groupby(list(combo), observed=True)[value_col].sum()
            for idx, val in grouped.items():
                share = val / total_revenue if total_revenue > 0 else 0
                if share >= min_planted_share:
                    slice_dict = dict(
                        zip(combo, idx if isinstance(idx, tuple) else (idx,), strict=True)
                    )
                    candidates.append(slice_dict)
        if candidates:
            return rng.choice(candidates)
    return None


def _dimension_combinations(dim_cols: list[str], depth: int):
    import itertools

    return list(itertools.combinations(dim_cols, depth))


def _apply_shock(
    shocked: pd.DataFrame,
    time_col: str,
    dim_cols: list[str],
    shock_weeks: pd.DatetimeIndex,
    slice_info: dict[str, str],
    shock_type: str,
    factor: float,
) -> None:
    mask = shocked[time_col].isin(shock_weeks)
    for dim, val in slice_info.items():
        mask &= shocked[dim] == val

    if shock_type in ("volume_drop", "volume_surge"):
        scaled_units = (shocked.loc[mask, "units"] * factor).round().astype("int64")
        shocked.loc[mask, "units"] = scaled_units.clip(lower=1)
        shocked.loc[mask, "revenue"] = shocked.loc[mask, "revenue"] * factor
    elif shock_type == "price_cut":
        shocked.loc[mask, "revenue"] = shocked.loc[mask, "revenue"] * factor


def _compute_impact_pct(
    shocked: pd.DataFrame,
    original: pd.DataFrame,
    time_col: str,
    dim_cols: list[str],
    shock_weeks: pd.DatetimeIndex,
    slice_info: dict[str, str],
    total_revenue: float,
) -> float:
    mask = shocked[time_col].isin(shock_weeks)
    for dim, val in slice_info.items():
        mask &= shocked[dim] == val

    original_slice = original.loc[mask]
    shocked_slice = shocked.loc[mask]

    original_sum = original_slice["revenue"].sum()
    shocked_sum = shocked_slice["revenue"].sum()

    if total_revenue <= 0:
        return 0.0
    return abs(shocked_sum - original_sum) / total_revenue * 100


def _block_weeks(
    available_starts: np.ndarray,
    start_week: pd.Timestamp,
    shock_length: int,
    gap_weeks: int,
) -> np.ndarray:
    blocked_weeks = pd.date_range(
        start_week - pd.Timedelta(weeks=gap_weeks), periods=shock_length + 2 * gap_weeks, freq="7D"
    )
    return np.intersect1d(available_starts, blocked_weeks)
