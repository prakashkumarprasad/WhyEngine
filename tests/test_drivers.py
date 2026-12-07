from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from hypothesis import assume, given, settings
from hypothesis import strategies as st

from engine.config import Config
from engine.drivers import find_drivers

DIMENSIONS = ("channel", "category", "state")
NUMERIC_COLUMNS = ["expected_units", "expected_revenue", "actual_units", "actual_revenue"]
TAIL_COLUMNS = [
    "excess",
    "share_of_anomaly",
    "expected_value",
    "actual_value",
    "price_effect",
    "volume_effect",
    "mix_effect",
    "new_lost_effect",
]


def _cfg(**overrides):
    values = {
        "data_path": Path("data/gold/weekly_cells.parquet"),
        "time_column": "week_start",
        "dimensions": DIMENSIONS,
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
    return Config(**values)


def _columns(dimensions):
    return ["rank", "conditions", *dimensions, *TAIL_COLUMNS]


def _aligned(rows, dimensions=DIMENSIONS):
    frame = pd.DataFrame(rows, columns=[*dimensions, *NUMERIC_COLUMNS])
    for dimension in dimensions:
        frame[dimension] = frame[dimension].astype("category")
    for column in NUMERIC_COLUMNS:
        frame[column] = frame[column].astype("float64")
    return frame


def _cell(channel, category, state, expected_units, expected_revenue, actual_units, actual_revenue):
    return (
        channel,
        category,
        state,
        expected_units,
        expected_revenue,
        actual_units,
        actual_revenue,
    )


def _steady(channel, category, state, units=100, revenue=1000.0):
    return _cell(channel, category, state, units, revenue, units, revenue)


def _effects(row):
    return row["price_effect"] + row["volume_effect"] + row["mix_effect"] + row["new_lost_effect"]


def _assert_schema(frame, dimensions):
    assert list(frame.columns) == _columns(dimensions)
    assert frame["rank"].dtype == "int64"
    assert str(frame["conditions"].dtype) == "string"
    for dimension in dimensions:
        assert str(frame[dimension].dtype) == "string"
    for column in TAIL_COLUMNS:
        assert frame[column].dtype == "float64"


def _single_cell_anomaly():
    return [
        _cell("store", "A", "TX", 100, 1000, 100, 800),
        _steady("store", "B", "CA"),
        _steady("web", "A", "TX"),
        _steady("web", "B", "CA"),
    ]


def test_nan_anomaly_returns_empty_with_schema():
    result = find_drivers(_aligned(_single_cell_anomaly()), float("nan"), _cfg())

    assert result.empty
    _assert_schema(result, DIMENSIONS)


def test_infinite_anomaly_returns_empty_with_schema():
    result = find_drivers(_aligned(_single_cell_anomaly()), float("inf"), _cfg())

    assert result.empty
    _assert_schema(result, DIMENSIONS)


def test_non_numeric_anomaly_returns_empty_with_schema():
    result = find_drivers(_aligned(_single_cell_anomaly()), "not a number", _cfg())

    assert result.empty
    _assert_schema(result, DIMENSIONS)


def test_zero_anomaly_returns_empty_with_schema():
    result = find_drivers(_aligned(_single_cell_anomaly()), 0.0, _cfg())

    assert result.empty
    _assert_schema(result, DIMENSIONS)


def test_empty_aligned_returns_empty_with_schema():
    result = find_drivers(_aligned([]), 100.0, _cfg())

    assert result.empty
    _assert_schema(result, DIMENSIONS)


def test_no_candidate_survives_filters_returns_empty():
    rows = [_cell("store", "A", "TX", 100, 1000, 100, 900)]
    result = find_drivers(_aligned(rows), 100.0, _cfg())

    assert result.empty
    _assert_schema(result, DIMENSIONS)


def test_single_cell_reported_over_its_parents():
    result = find_drivers(_aligned(_single_cell_anomaly()), -200.0, _cfg())

    assert len(result) == 1
    driver = result.iloc[0]
    assert driver["channel"] == "store"
    assert driver["category"] == "A"
    assert driver["state"] == "TX"
    assert driver["excess"] == pytest.approx(-200)
    assert driver["conditions"] == "channel=store & category=A & state=TX"


def test_category_spread_reports_category_not_children():
    rows = [
        _cell("store", "A", "TX", 100, 1000, 100, 1100),
        _cell("store", "A", "CA", 100, 1000, 100, 1100),
        _cell("web", "A", "NY", 100, 1000, 100, 1100),
        _steady("store", "B", "TX"),
        _steady("store", "B", "CA"),
        _steady("web", "B", "NY"),
    ]
    result = find_drivers(_aligned(rows), 300.0, _cfg())

    assert len(result) == 1
    driver = result.iloc[0]
    assert driver["conditions"] == "category=A"
    assert driver["category"] == "A"
    assert pd.isna(driver["channel"])
    assert pd.isna(driver["state"])
    assert driver["excess"] == pytest.approx(300)


def test_two_separate_anomalies_both_appear():
    rows = [
        _cell("store", "A", "TX", 100, 1000, 100, 1100),
        _cell("web", "B", "CA", 100, 1000, 100, 1150),
        _steady("store", "B", "CA"),
        _steady("web", "A", "TX"),
    ]
    result = find_drivers(_aligned(rows), 250.0, _cfg())

    assert len(result) == 2
    assert result.iloc[0]["excess"] == pytest.approx(150)
    assert result.iloc[1]["excess"] == pytest.approx(100)
    assert set(result["conditions"]) == {
        "channel=store & category=A & state=TX",
        "channel=web & category=B & state=CA",
    }


def test_child_explaining_eighty_percent_keeps_parent():
    rows = [
        _cell("store", "A", "TX", 100, 1000, 100, 1080),
        _cell("web", "A", "CA", 100, 1000, 100, 1020),
        _steady("store", "B", "TX"),
        _steady("web", "B", "CA"),
    ]
    result = find_drivers(_aligned(rows), 100.0, _cfg())

    assert len(result) == 1
    driver = result.iloc[0]
    assert driver["conditions"] == "category=A"
    assert driver["excess"] == pytest.approx(100)


def test_opposite_sign_slices_excluded():
    rows = [
        _cell("store", "A", "TX", 100, 1000, 100, 1100),
        _cell("web", "B", "CA", 100, 1000, 100, 990),
    ]
    result = find_drivers(_aligned(rows), 90.0, _cfg())

    assert not result.empty
    assert (result["excess"] > 0).all()
    assert not result["conditions"].str.contains("B").any()
    assert not result["conditions"].str.contains("CA").any()


def test_slices_below_min_slice_share_excluded():
    rows = [
        _cell("store", "A", "TX", 5000, 5000, 5000, 6000),
        _cell("web", "B", "CA", 5, 5, 5, 15),
    ]
    result = find_drivers(_aligned(rows), 1010.0, _cfg(min_slice_share=0.01))

    assert len(result) == 1
    driver = result.iloc[0]
    assert driver["channel"] == "store"
    assert driver["excess"] == pytest.approx(1000)


def test_zero_total_expected_keeps_candidates():
    rows = [_cell("store", "A", "TX", 0, 0, 100, 1000)]
    result = find_drivers(_aligned(rows), 1000.0, _cfg())

    assert len(result) == 1
    assert result.iloc[0]["new_lost_effect"] == pytest.approx(1000)


def test_top_k_caps_rows_and_keeps_largest():
    rows = [
        _cell("store", "A", "TX", 100, 1000, 100, 1100),
        _cell("web", "B", "CA", 100, 1000, 100, 1150),
        _steady("store", "B", "CA"),
        _steady("web", "A", "TX"),
    ]
    result = find_drivers(_aligned(rows), 250.0, _cfg(top_k=1))

    assert len(result) == 1
    assert result.iloc[0]["excess"] == pytest.approx(150)


def test_top_k_larger_than_candidates_returns_fewer():
    result = find_drivers(_aligned(_single_cell_anomaly()), -200.0, _cfg(top_k=10))

    assert len(result) == 1
    assert result.iloc[0]["rank"] == 1


def test_ties_have_stable_deterministic_order():
    rows = [
        _cell("store", "A", "TX", 100, 1000, 100, 1100),
        _cell("web", "B", "CA", 100, 1000, 100, 1100),
    ]
    first = find_drivers(_aligned(rows), 200.0, _cfg())
    second = find_drivers(_aligned(rows[::-1]), 200.0, _cfg())

    assert list(first["conditions"]) == list(second["conditions"])
    assert len(first) == 2
    assert first.iloc[0]["conditions"].startswith("channel=store")
    assert first.iloc[1]["conditions"].startswith("channel=web")


def test_max_depth_one_reports_single_dimension_slices():
    result = find_drivers(_aligned(_single_cell_anomaly()), -200.0, _cfg(max_depth=1))

    assert len(result) == 3
    assert result[list(DIMENSIONS)].notna().sum(axis=1).eq(1).all()
    assert (result["excess"] == -200).all()


def test_single_dimension_config_output_has_only_that_dimension():
    rows = [
        ("store", 100, 1000, 100, 1100),
        ("web", 100, 1000, 100, 1000),
    ]
    config = _cfg(dimensions=("channel",), max_depth=1)
    result = find_drivers(_aligned(rows, ("channel",)), 100.0, config)

    assert list(result.columns) == _columns(("channel",))
    assert len(result) == 1
    assert result.iloc[0]["channel"] == "store"
    assert "category" not in result.columns


def test_special_characters_in_dimension_values():
    weird_channel = "st&re"
    weird_category = "A = B"
    weird_state = 'x"y \u65e5\u672c z'
    rows = [
        _cell(weird_channel, weird_category, weird_state, 100, 1000, 100, 1100),
        _steady("store", "B", "CA"),
    ]
    result = find_drivers(_aligned(rows), 100.0, _cfg())

    assert len(result) == 1
    driver = result.iloc[0]
    assert driver["channel"] == weird_channel
    assert driver["category"] == weird_category
    assert driver["state"] == weird_state
    assert driver["conditions"] == (
        f"channel={weird_channel} & category={weird_category} & state={weird_state}"
    )


def test_effects_sum_to_excess_and_share_matches():
    result = find_drivers(_aligned(_single_cell_anomaly()), -200.0, _cfg())

    driver = result.iloc[0]
    assert _effects(driver) == pytest.approx(driver["excess"])
    assert driver["share_of_anomaly"] == pytest.approx(driver["excess"] / -200.0)
    assert driver["expected_value"] == pytest.approx(1000)
    assert driver["actual_value"] == pytest.approx(800)


def test_output_order_is_absolute_excess_descending():
    rows = [
        _cell("store", "A", "TX", 100, 1000, 100, 1100),
        _cell("web", "B", "CA", 100, 1000, 100, 1150),
        _steady("store", "B", "CA"),
        _steady("web", "A", "TX"),
    ]
    result = find_drivers(_aligned(rows), 250.0, _cfg())

    absolute = result["excess"].abs().to_numpy()
    assert np.all(absolute[:-1] >= absolute[1:])


def test_missing_required_column_raises():
    frame = pd.DataFrame({"channel": ["store"], "category": ["A"], "state": ["TX"]})

    with pytest.raises(ValueError, match="missing required"):
        find_drivers(frame, 1.0, _cfg())


def test_negative_values_raise():
    rows = [_cell("store", "A", "TX", 100, -1000, 100, 900)]

    with pytest.raises(ValueError, match="negative"):
        find_drivers(_aligned(rows), 1.0, _cfg())


def test_nan_values_raise():
    rows = [_cell("store", "A", "TX", 100, float("nan"), 100, 900)]

    with pytest.raises(ValueError, match="NaN"):
        find_drivers(_aligned(rows), 1.0, _cfg())


def test_infinite_values_raise():
    rows = [_cell("store", "A", "TX", 100, float("inf"), 100, 900)]

    with pytest.raises(ValueError, match="infinite"):
        find_drivers(_aligned(rows), 1.0, _cfg())


UNITS = st.integers(min_value=0, max_value=200)
PRICES = st.floats(min_value=0.0, max_value=20.0, allow_nan=False, allow_infinity=False)
CHANNELS = st.sampled_from(["store", "web"])
CATEGORIES = st.sampled_from(["A", "B", "C"])
STATES = st.sampled_from(["TX", "CA"])


@st.composite
def aligned_tables(draw):
    count = draw(st.integers(min_value=2, max_value=10))
    keys = draw(
        st.lists(
            st.tuples(CHANNELS, CATEGORIES, STATES),
            min_size=count,
            max_size=count,
            unique=True,
        )
    )
    rows = []
    for channel, category, state in keys:
        expected_units = draw(UNITS)
        actual_units = draw(UNITS)
        expected_price = draw(PRICES)
        actual_price = draw(PRICES)
        rows.append(
            (
                channel,
                category,
                state,
                float(expected_units),
                expected_units * expected_price,
                float(actual_units),
                actual_units * actual_price,
            )
        )
    return _aligned(rows)


def _anomaly(frame):
    return float(frame["actual_revenue"].sum() - frame["expected_revenue"].sum())


@given(aligned_tables())
@settings(max_examples=200, deadline=None)
def test_property_reported_drivers_are_consistent(frame):
    anomaly = _anomaly(frame)
    assume(abs(anomaly) > 1e-6)

    result = find_drivers(frame, anomaly, _cfg())

    if result.empty:
        return
    assert result["conditions"].is_unique
    absolute = result["excess"].abs().to_numpy()
    assert np.all(absolute[:-1] >= absolute[1:])
    assert ((result["excess"] > 0) == (anomaly > 0)).all()
    effects = result[["price_effect", "volume_effect", "mix_effect", "new_lost_effect"]].sum(axis=1)
    assert np.allclose(effects, result["excess"], rtol=1e-9, atol=1e-9)


@given(aligned_tables())
@settings(max_examples=100, deadline=None)
def test_property_single_dimension_groups_sum_to_anomaly(frame):
    anomaly = _anomaly(frame)
    frame = frame.assign(excess=frame["actual_revenue"] - frame["expected_revenue"])

    for dimension in DIMENSIONS:
        grouped = frame.groupby(dimension, observed=True)["excess"].sum()
        assert grouped.sum() == pytest.approx(anomaly, rel=1e-9, abs=1e-9)
