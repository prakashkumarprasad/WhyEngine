import itertools
import math

import numpy as np
import pandas as pd

from engine.pvm import (
    ACTUAL_REVENUE,
    ACTUAL_UNITS,
    EFFECT_COLUMNS,
    EXPECTED_REVENUE,
    EXPECTED_UNITS,
    decompose,
)

RANK = "rank"
CONDITIONS = "conditions"
EXCESS = "excess"
SHARE = "share_of_anomaly"
EXPECTED_VALUE = "expected_value"
ACTUAL_VALUE = "actual_value"
OUTPUT_EFFECTS = ("price_effect", "volume_effect", "mix_effect", "new_lost_effect")
NUMBER_COLUMNS = (EXPECTED_UNITS, EXPECTED_REVENUE, ACTUAL_UNITS, ACTUAL_REVENUE)


def find_drivers(aligned: pd.DataFrame, anomaly: float, config) -> pd.DataFrame:
    """Find and rank the slices that best explain one week's anomaly."""
    dimensions = list(config.dimensions)
    _validate(aligned, dimensions)
    anomaly_value = _usable_anomaly(anomaly)
    if anomaly_value is None or aligned.empty:
        return _to_frame([], dimensions)

    candidates = _build_candidates(aligned, dimensions, config.max_depth)
    total_expected = float(aligned[EXPECTED_REVENUE].sum())
    candidates = _apply_size_filter(candidates, total_expected, config.min_slice_share)
    candidates = _same_sign(candidates, anomaly_value)
    if candidates.empty:
        return _to_frame([], dimensions)

    candidates[CONDITIONS] = candidates[CONDITIONS].astype("string")
    candidates["abs_excess"] = candidates[EXCESS].abs()
    candidates = candidates.sort_values(["abs_excess", CONDITIONS], ascending=[False, True]).head(
        config.top_n_pre_prune
    )

    survivors = _prune_dominated_parents(candidates, dimensions, config.prune_ratio)
    survivors = _prune_redundant_children(survivors, dimensions)
    survivors = survivors.sort_values(["abs_excess", CONDITIONS], ascending=[False, True]).head(
        config.top_k
    )

    rows = []
    for rank, (_, slice_row) in enumerate(survivors.iterrows(), start=1):
        mask = _slice_mask(aligned, dimensions, slice_row)
        effects = decompose(aligned.loc[mask])[list(EFFECT_COLUMNS)].sum()
        record = {RANK: rank, CONDITIONS: slice_row[CONDITIONS]}
        for dimension in dimensions:
            record[dimension] = None if pd.isna(slice_row[dimension]) else slice_row[dimension]
        record[EXCESS] = slice_row[EXCESS]
        record[SHARE] = slice_row[EXCESS] / anomaly_value
        record[EXPECTED_VALUE] = slice_row[EXPECTED_VALUE]
        record[ACTUAL_VALUE] = slice_row[ACTUAL_VALUE]
        for source, target in zip(EFFECT_COLUMNS, OUTPUT_EFFECTS, strict=True):
            record[target] = float(effects[source])
        rows.append(record)
    return _to_frame(rows, dimensions)


def _build_candidates(aligned: pd.DataFrame, dimensions: list[str], max_depth: int) -> pd.DataFrame:
    frames = []
    for size in range(1, max_depth + 1):
        for subset in itertools.combinations(dimensions, size):
            grouped = (
                aligned.groupby(list(subset), observed=True, sort=False)[
                    [EXPECTED_REVENUE, ACTUAL_REVENUE]
                ]
                .sum()
                .reset_index()
            )
            for dimension in subset:
                grouped[dimension] = grouped[dimension].astype(object)
            grouped[CONDITIONS] = _conditions_text(grouped, subset)
            grouped[EXCESS] = grouped[ACTUAL_REVENUE] - grouped[EXPECTED_REVENUE]
            grouped[EXPECTED_VALUE] = grouped[EXPECTED_REVENUE]
            grouped[ACTUAL_VALUE] = grouped[ACTUAL_REVENUE]
            grouped["n_conditions"] = size
            frames.append(
                grouped[[*subset, CONDITIONS, EXCESS, EXPECTED_VALUE, ACTUAL_VALUE, "n_conditions"]]
            )
    return pd.concat(frames, ignore_index=True)


def _conditions_text(grouped: pd.DataFrame, subset: tuple[str, ...]) -> pd.Series:
    text = subset[0] + "=" + grouped[subset[0]].astype(str)
    for dimension in subset[1:]:
        text = text + " & " + dimension + "=" + grouped[dimension].astype(str)
    return text


def _apply_size_filter(
    candidates: pd.DataFrame, total_expected: float, min_slice_share: float
) -> pd.DataFrame:
    if total_expected <= 0:
        return candidates.copy()
    largest = candidates[[EXPECTED_VALUE, ACTUAL_VALUE]].max(axis=1)
    return candidates.loc[largest / total_expected >= min_slice_share].copy()


def _same_sign(candidates: pd.DataFrame, anomaly: float) -> pd.DataFrame:
    if anomaly > 0:
        return candidates.loc[candidates[EXCESS] > 0].copy()
    return candidates.loc[candidates[EXCESS] < 0].copy()


def _prune_dominated_parents(
    candidates: pd.DataFrame, dimensions: list[str], prune_ratio: float
) -> pd.DataFrame:
    values = candidates[dimensions].to_numpy()
    absolute = candidates[EXCESS].abs().to_numpy()
    dominated = np.zeros(len(candidates), dtype=bool)
    for parent in range(len(candidates)):
        for child in range(len(candidates)):
            if (
                parent != child
                and _is_more_specific(values[parent], values[child])
                and absolute[child] >= prune_ratio * absolute[parent]
            ):
                dominated[parent] = True
                break
    return candidates.loc[~dominated].copy()


def _prune_redundant_children(survivors: pd.DataFrame, dimensions: list[str]) -> pd.DataFrame:
    ordered = survivors.sort_values(
        ["n_conditions", "abs_excess", CONDITIONS], ascending=[True, False, True]
    )
    kept_values = []
    kept_index = []
    for index, slice_row in ordered.iterrows():
        row_values = slice_row[dimensions].to_numpy()
        if any(_is_more_specific(general, row_values) for general in kept_values):
            continue
        kept_values.append(row_values)
        kept_index.append(index)
    return survivors.loc[kept_index]


def _is_more_specific(parent_values, child_values) -> bool:
    has_extra = False
    for parent_value, child_value in zip(parent_values, child_values, strict=True):
        if pd.isna(parent_value):
            if not pd.isna(child_value):
                has_extra = True
        elif pd.isna(child_value) or child_value != parent_value:
            return False
    return has_extra


def _slice_mask(aligned: pd.DataFrame, dimensions: list[str], slice_row) -> pd.Series:
    mask = pd.Series(True, index=aligned.index)
    for dimension in dimensions:
        value = slice_row[dimension]
        if not pd.isna(value):
            mask &= aligned[dimension] == value
    return mask


def _usable_anomaly(anomaly):
    try:
        value = float(anomaly)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value) or value == 0:
        return None
    return value


def _validate(aligned: pd.DataFrame, dimensions: list[str]) -> None:
    required = [*dimensions, *NUMBER_COLUMNS]
    missing = [column for column in required if column not in aligned.columns]
    if missing:
        raise ValueError(f"missing required columns: {missing}")
    numbers = aligned[list(NUMBER_COLUMNS)].astype("float64")
    if numbers.isna().any().any():
        raise ValueError("NaN values in aligned cells")
    array = numbers.to_numpy()
    if not np.isfinite(array).all():
        raise ValueError("infinite values in aligned cells")
    if (array < 0).any():
        raise ValueError("negative values in aligned cells")


def _to_frame(rows: list[dict], dimensions: list[str]) -> pd.DataFrame:
    columns = [RANK, CONDITIONS, *dimensions, EXCESS, SHARE, EXPECTED_VALUE, ACTUAL_VALUE]
    columns.extend(OUTPUT_EFFECTS)
    frame = pd.DataFrame(rows, columns=columns)
    frame[RANK] = frame[RANK].astype("int64")
    frame[CONDITIONS] = frame[CONDITIONS].astype("string")
    for dimension in dimensions:
        frame[dimension] = frame[dimension].astype("string")
    for column in [EXCESS, SHARE, EXPECTED_VALUE, ACTUAL_VALUE, *OUTPUT_EFFECTS]:
        frame[column] = frame[column].astype("float64")
    return frame[columns]
