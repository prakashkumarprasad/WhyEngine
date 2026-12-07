from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from engine.config import Config
from engine.pvm import align_week, decompose

MONDAY = pd.Timestamp("2020-01-13")
EFFECTS = ["price", "volume", "mix", "new_lost"]
NUMERIC_COLUMNS = ["expected_units", "expected_revenue", "actual_units", "actual_revenue"]


def _cfg(**overrides):
    values = {
        "data_path": Path("data/gold/weekly_cells.parquet"),
        "time_column": "week_start",
        "dimensions": ("channel", "category", "state"),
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


def _aligned(rows):
    frame = pd.DataFrame(rows, columns=NUMERIC_COLUMNS)
    return frame.astype("float64")


def _sum_effects(frame):
    return decompose(frame)[EFFECTS].sum()


def _excess(frame):
    return float(frame["actual_revenue"].sum() - frame["expected_revenue"].sum())


def test_worked_example_slice_a():
    frame = _aligned([(100, 1000, 80, 800)])

    effects = _sum_effects(frame)

    assert effects["volume"] == pytest.approx(-200)
    assert effects["price"] == 0
    assert effects["mix"] == 0
    assert effects["new_lost"] == 0
    assert effects.sum() == pytest.approx(-200)


def test_worked_example_slice_a_and_b():
    frame = _aligned([(100, 1000, 80, 800), (100, 2000, 100, 2000)])

    effects = _sum_effects(frame)

    assert effects["volume"] == pytest.approx(-300)
    assert effects["price"] == 0
    assert effects["mix"] == pytest.approx(100)
    assert effects["new_lost"] == 0
    assert effects.sum() == pytest.approx(-200)


def test_no_change_gives_zero_effects():
    frame = _aligned([(100, 1000, 100, 1000), (50, 500, 50, 500)])

    effects = _sum_effects(frame)

    assert effects.to_dict() == {"price": 0.0, "volume": 0.0, "mix": 0.0, "new_lost": 0.0}


def test_price_only_change():
    frame = _aligned([(100, 1000, 100, 1200)])

    effects = _sum_effects(frame)

    assert effects["price"] == pytest.approx(200)
    assert effects["volume"] == 0
    assert effects["mix"] == 0
    assert effects["new_lost"] == 0


def test_volume_only_change():
    frame = _aligned([(100, 1000, 120, 1200)])

    effects = _sum_effects(frame)

    assert effects["volume"] == pytest.approx(200)
    assert effects["price"] == 0
    assert effects["mix"] == 0
    assert effects["new_lost"] == 0


def test_mix_only_change():
    frame = _aligned([(100, 1000, 50, 500), (100, 2000, 150, 3000)])

    effects = _sum_effects(frame)

    assert effects["mix"] == pytest.approx(500)
    assert effects["price"] == 0
    assert effects["volume"] == 0
    assert effects["new_lost"] == 0
    assert effects.sum() == pytest.approx(500)


def test_single_cell_mix_is_zero():
    result = decompose(_aligned([(100, 1000, 80, 800)]))

    assert result["mix"].sum() == 0


def test_all_cells_new():
    frame = _aligned([(0, 0, 10, 50), (0, 0, 20, 40)])

    effects = _sum_effects(frame)

    assert effects["new_lost"] == pytest.approx(90)
    assert effects["price"] == 0
    assert effects["volume"] == 0
    assert effects["mix"] == 0


def test_all_cells_lost():
    frame = _aligned([(10, 50, 0, 0), (20, 40, 0, 0)])

    effects = _sum_effects(frame)

    assert effects["new_lost"] == pytest.approx(-90)
    assert effects["price"] == 0
    assert effects["volume"] == 0
    assert effects["mix"] == 0


def test_mix_of_new_lost_and_continuing_cells():
    frame = _aligned([(100, 1000, 80, 800), (50, 500, 0, 0), (0, 0, 20, 300)])

    effects = _sum_effects(frame)

    assert effects["new_lost"] == pytest.approx(-200)
    assert effects.sum() == pytest.approx(_excess(frame))


def test_empty_input_returns_empty_result_with_columns():
    result = decompose(_aligned([]))

    assert result.empty
    for column in [*NUMERIC_COLUMNS, *EFFECTS]:
        assert column in result.columns


def test_very_large_values_keep_identity():
    frame = _aligned(
        [
            (1_000_000, 1_000_000_000_000, 800_000, 800_000_000_000),
            (2_000_000, 2_000_000_000_000, 2_200_000, 2_200_000_000_000),
        ]
    )

    result = decompose(frame)

    assert result[EFFECTS].sum(axis=1).sum() == pytest.approx(_excess(frame), rel=1e-9)


UNITS = st.integers(min_value=0, max_value=500)
PRICES = st.floats(min_value=0.0, max_value=50.0, allow_nan=False, allow_infinity=False)


@st.composite
def aligned_tables(draw):
    count = draw(st.integers(min_value=0, max_value=20))
    rows = []
    for _ in range(count):
        expected_units = draw(UNITS)
        actual_units = draw(UNITS)
        expected_price = draw(PRICES)
        actual_price = draw(PRICES)
        rows.append(
            (
                float(expected_units),
                expected_units * expected_price,
                float(actual_units),
                actual_units * actual_price,
            )
        )
    return _aligned(rows)


@given(aligned_tables())
@settings(max_examples=200)
def test_identity_holds_exactly(frame):
    result = decompose(frame)

    total = float(result[EFFECTS].sum(axis=1).sum())
    excess = _excess(frame)

    assert np.isclose(total, excess, rtol=1e-9, atol=1e-9)


@given(aligned_tables())
@settings(max_examples=100)
def test_row_order_does_not_matter(frame):
    first = decompose(frame).sort_values(NUMERIC_COLUMNS).reset_index(drop=True)
    second = decompose(frame.iloc[::-1]).sort_values(NUMERIC_COLUMNS).reset_index(drop=True)

    pd.testing.assert_frame_equal(first, second)


@given(aligned_tables(), st.floats(min_value=0.1, max_value=10.0, allow_nan=False))
@settings(max_examples=100)
def test_revenue_scaling_scales_every_effect(frame, factor):
    base = _sum_effects(frame)
    scaled = frame.copy()
    scaled["expected_revenue"] = scaled["expected_revenue"] * factor
    scaled["actual_revenue"] = scaled["actual_revenue"] * factor

    result = _sum_effects(scaled)

    for column in EFFECTS:
        assert result[column] == pytest.approx(base[column] * factor, rel=1e-9, abs=1e-9)


def _cells():
    baseline = MONDAY - pd.Timedelta(weeks=1)
    return pd.DataFrame(
        {
            "week_start": [baseline, baseline, MONDAY, MONDAY],
            "channel": ["store", "web", "store", "catalog"],
            "units": [100, 50, 80, 20],
            "revenue": [1000.0, 500.0, 800.0, 300.0],
        }
    )


def test_align_week_outer_join_and_expected_scaling():
    config = _cfg(dimensions=("channel",), baseline_lag_weeks=1)

    aligned = align_week(_cells(), MONDAY, 2.0, config).set_index("channel")

    assert set(aligned.index) == {"store", "web", "catalog"}
    assert aligned.loc["store", "expected_units"] == 200
    assert aligned.loc["store", "expected_revenue"] == 2000
    assert aligned.loc["store", "actual_units"] == 80
    assert aligned.loc["store", "actual_revenue"] == 800
    assert aligned.loc["web", "actual_units"] == 0
    assert aligned.loc["web", "actual_revenue"] == 0
    assert aligned.loc["catalog", "expected_units"] == 0
    assert aligned.loc["catalog", "expected_revenue"] == 0


def test_align_week_baseline_missing_raises():
    config = _cfg(dimensions=("channel",), baseline_lag_weeks=1)
    cells = _cells().loc[lambda frame: frame["week_start"] == MONDAY]

    with pytest.raises(ValueError, match="baseline week"):
        align_week(cells, MONDAY, 1.0, config)


def test_align_week_non_monday_raises():
    config = _cfg(dimensions=("channel",), baseline_lag_weeks=1)

    with pytest.raises(ValueError, match="Monday"):
        align_week(_cells(), pd.Timestamp("2020-01-14"), 1.0, config)


def test_align_week_g_zero_makes_all_revenue_new():
    config = _cfg(dimensions=("channel",), baseline_lag_weeks=1)

    aligned = align_week(_cells(), MONDAY, 0.0, config)
    result = decompose(aligned)

    assert result["expected_units"].eq(0).all()
    assert result["expected_revenue"].eq(0).all()
    assert result["price"].sum() == 0
    assert result["volume"].sum() == 0
    assert result["mix"].sum() == 0
    assert result["new_lost"].sum() == pytest.approx(1100)


def test_align_week_rejects_negative_growth():
    config = _cfg(dimensions=("channel",), baseline_lag_weeks=1)

    with pytest.raises(ValueError, match="g must be"):
        align_week(_cells(), MONDAY, -1.0, config)


def test_align_week_rejects_non_finite_growth():
    config = _cfg(dimensions=("channel",), baseline_lag_weeks=1)

    with pytest.raises(ValueError, match="g must be"):
        align_week(_cells(), MONDAY, float("nan"), config)


def test_align_week_rejects_non_numeric_growth():
    config = _cfg(dimensions=("channel",), baseline_lag_weeks=1)

    with pytest.raises(ValueError, match="g must be"):
        align_week(_cells(), MONDAY, "not a number", config)


def test_align_week_rejects_negative_values():
    config = _cfg(dimensions=("channel",), baseline_lag_weeks=1)
    cells = _cells()
    cells.loc[0, "revenue"] = -1.0

    with pytest.raises(ValueError, match="negative"):
        align_week(cells, MONDAY, 1.0, config)


def test_align_week_rejects_missing_column():
    config = _cfg(dimensions=("channel",), baseline_lag_weeks=1)

    with pytest.raises(ValueError, match="missing required"):
        align_week(_cells().drop(columns="units"), MONDAY, 1.0, config)


@pytest.mark.parametrize(
    "frame",
    [
        _aligned([(10, float("nan"), 10, 100)]),
        _aligned([(10, 100, 10, float("inf"))]),
        _aligned([(-1, 100, 10, 100)]),
        _aligned([(0, 5, 10, 100)]),
        _aligned([(10, 100, 0, 5)]),
    ],
)
def test_decompose_rejects_invalid_values(frame):
    with pytest.raises(ValueError):
        decompose(frame)


def test_decompose_rejects_missing_column():
    with pytest.raises(ValueError, match="missing required"):
        decompose(pd.DataFrame({"expected_units": [1.0]}))


def test_align_week_uses_date_arithmetic_not_row_position():
    config = _cfg(dimensions=("channel",), baseline_lag_weeks=2)
    rows = [
        (MONDAY - pd.Timedelta(weeks=3), "store", 99, 999.0),
        (MONDAY - pd.Timedelta(weeks=2), "store", 10, 100.0),
        (MONDAY - pd.Timedelta(weeks=1), "store", 20, 400.0),
        (MONDAY, "store", 30, 900.0),
    ]
    cells = pd.DataFrame(rows, columns=["week_start", "channel", "units", "revenue"])

    aligned = align_week(cells, MONDAY, 1.0, config)

    assert aligned.loc[0, "expected_units"] == 10
    assert aligned.loc[0, "expected_revenue"] == 100


def test_date_type_week_is_accepted():
    config = _cfg(dimensions=("channel",), baseline_lag_weeks=1)

    aligned = align_week(_cells(), date(2020, 1, 13), 1.0, config)

    assert len(aligned) == 3
