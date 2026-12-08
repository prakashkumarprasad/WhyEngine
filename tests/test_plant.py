import pandas as pd
import pytest

from engine.config import load_config
from engine.loader import load_cells
from validation.plant import plant_shocks


@pytest.fixture
def config():
    return load_config("config/retail.yaml")


@pytest.fixture
def cells(config):
    return load_cells(config)


class TestPlantShocks:
    def test_same_seed_gives_identical_output(self, cells, config):
        shocked1, truth1 = plant_shocks(cells, config, seed=42, n_shocks=3)
        shocked2, truth2 = plant_shocks(cells, config, seed=42, n_shocks=3)
        pd.testing.assert_frame_equal(shocked1, shocked2)
        assert truth1 == truth2

    def test_different_seeds_differ(self, cells, config):
        shocked1, _ = plant_shocks(cells, config, seed=42, n_shocks=3)
        shocked2, _ = plant_shocks(cells, config, seed=43, n_shocks=3)
        with pytest.raises(AssertionError):
            pd.testing.assert_frame_equal(shocked1, shocked2)

    def test_input_frame_not_mutated(self, cells, config):
        original = cells.copy()
        plant_shocks(cells, config, seed=1, n_shocks=3)
        pd.testing.assert_frame_equal(cells, original)

    def test_windows_inside_last_52_weeks(self, cells, config):
        shocked, truth = plant_shocks(cells, config, seed=1, n_shocks=10)
        last_week = cells["week_start"].max()
        last_52_start = last_week - pd.Timedelta(weeks=51)
        last_52_end = last_week
        for shock in truth:
            for week_str in shock["weeks"]:
                week = pd.Timestamp(week_str)
                assert week >= last_52_start, f"week {week} before last 52 start"
                assert week <= last_52_end, f"week {week} after last 52 end"

    def test_windows_non_overlapping_with_gap(self, cells, config):
        shocked, truth = plant_shocks(cells, config, seed=1, n_shocks=10)
        all_weeks = []
        for shock in truth:
            weeks = [pd.Timestamp(w) for w in shock["weeks"]]
            assert len(weeks) == 3
            assert weeks[1] == weeks[0] + pd.Timedelta(weeks=1)
            assert weeks[2] == weeks[1] + pd.Timedelta(weeks=1)
            all_weeks.extend(weeks)
        all_weeks = sorted(set(all_weeks))
        for i in range(len(all_weeks) - 1):
            diff = (all_weeks[i + 1] - all_weeks[i]).days
            assert diff >= 7, f"shock windows overlap or gap < 1 week: {diff} days"

    def test_volume_shock_changes_both_columns(self, cells, config):
        shocked, truth = plant_shocks(cells, config, seed=1, n_shocks=10)
        for shock in truth:
            if shock["type"] == "volume_drop":
                for week_str in shock["weeks"]:
                    week = pd.Timestamp(week_str)
                    mask = shocked["week_start"] == week
                    for dim, val in shock["dimensions"].items():
                        if val is not None:
                            mask &= shocked[dim] == val
                    shocked_slice = shocked.loc[mask]
                    original_slice = cells.loc[mask]
                    if len(shocked_slice) > 0 and len(original_slice) > 0:
                        assert (shocked_slice["units"] <= original_slice["units"]).all()
                        assert (shocked_slice["revenue"] <= original_slice["revenue"]).all()
                        assert (shocked_slice["units"] < original_slice["units"]).any()
                        assert (shocked_slice["revenue"] < original_slice["revenue"]).any()

    def test_price_shock_changes_revenue_only(self, cells, config):
        shocked, truth = plant_shocks(cells, config, seed=2, n_shocks=10)
        for shock in truth:
            if shock["type"] == "price_cut":
                for week_str in shock["weeks"]:
                    week = pd.Timestamp(week_str)
                    mask = shocked["week_start"] == week
                    for dim, val in shock["dimensions"].items():
                        if val is not None:
                            mask &= shocked[dim] == val
                    shocked_slice = shocked.loc[mask]
                    original_slice = cells.loc[mask]
                    if len(shocked_slice) > 0 and len(original_slice) > 0:
                        assert (shocked_slice["units"] == original_slice["units"]).all()
                        assert (shocked_slice["revenue"] <= original_slice["revenue"]).all()
                        assert (shocked_slice["revenue"] < original_slice["revenue"]).any()

    def test_volume_surge_changes_both_columns(self, cells, config):
        shocked, truth = plant_shocks(cells, config, seed=3, n_shocks=10)
        for shock in truth:
            if shock["type"] == "volume_surge":
                for week_str in shock["weeks"]:
                    week = pd.Timestamp(week_str)
                    mask = shocked["week_start"] == week
                    for dim, val in shock["dimensions"].items():
                        if val is not None:
                            mask &= shocked[dim] == val
                    shocked_slice = shocked.loc[mask]
                    original_slice = cells.loc[mask]
                    if len(shocked_slice) > 0 and len(original_slice) > 0:
                        assert (shocked_slice["units"] >= original_slice["units"]).all()
                        assert (shocked_slice["revenue"] >= original_slice["revenue"]).all()
                        assert (shocked_slice["units"] > original_slice["units"]).any()
                        assert (shocked_slice["revenue"] > original_slice["revenue"]).any()

    def test_untouched_cells_equal(self, cells, config):
        shocked, truth = plant_shocks(cells, config, seed=1, n_shocks=3)
        all_shocked_weeks = set()
        for shock in truth:
            for week_str in shock["weeks"]:
                all_shocked_weeks.add(pd.Timestamp(week_str))
        mask_shocked = shocked["week_start"].isin(all_shocked_weeks)
        for shock in truth:
            for dim, val in shock["dimensions"].items():
                if val is not None:
                    mask_shocked = mask_shocked | (shocked[dim] == val)
        untouched = shocked[~mask_shocked]
        original_untouched = cells[~mask_shocked]
        pd.testing.assert_frame_equal(
            untouched.sort_values(shocked.columns.tolist()).reset_index(drop=True),
            original_untouched.sort_values(cells.columns.tolist()).reset_index(drop=True),
        )

    def test_planted_values_exist_in_data(self, cells, config):
        shocked, truth = plant_shocks(cells, config, seed=1, n_shocks=5)
        for shock in truth:
            mask = pd.Series(True, index=cells.index)
            for dim, val in shock["dimensions"].items():
                if val is not None:
                    mask &= cells[dim] == val
            assert mask.any(), f"planted slice {shock['dimensions']} not found in original data"

    def test_too_little_history_raises(self, config):
        # With only 2 weeks, can't fit a 3-week shock window
        tiny_cells = pd.DataFrame(
            {
                "week_start": pd.date_range("2000-01-03", periods=2, freq="7D"),
                "channel": ["store"] * 2,
                "category": ["A"] * 2,
                "state": ["TX"] * 2,
                "units": [100] * 2,
                "revenue": [1000.0] * 2,
            }
        )
        with pytest.raises(ValueError, match="cannot fit|available weeks"):
            plant_shocks(tiny_cells, config, seed=1, n_shocks=1)

    def test_too_many_shocks_raises(self, cells, config):
        with pytest.raises(ValueError, match="too many|cannot fit|window"):
            plant_shocks(cells, config, seed=1, n_shocks=1000)

    def test_invalid_factor_raises(self, cells, config):
        with pytest.raises(ValueError):
            plant_shocks(cells, config, seed=1, n_shocks=1, volume_drop_factor_range=(1.5, 2.0))

    def test_invalid_share_raises(self, cells, config):
        with pytest.raises(ValueError):
            plant_shocks(cells, config, seed=1, n_shocks=1, min_planted_share=1.5)

    def test_truth_fields_complete(self, cells, config):
        shocked, truth = plant_shocks(cells, config, seed=1, n_shocks=3)
        for shock in truth:
            assert "weeks" in shock
            assert len(shock["weeks"]) == 3
            assert "dimensions" in shock
            assert set(shock["dimensions"].keys()) == {"channel", "category", "state"}
            assert "type" in shock
            assert shock["type"] in ("volume_drop", "price_cut", "volume_surge")
            assert "factor" in shock
            assert "expected_total_impact_pct" in shock
            assert isinstance(shock["expected_total_impact_pct"], (int, float))

    def test_truth_dimensions_includes_none_for_unfixed(self, cells, config):
        shocked, truth = plant_shocks(cells, config, seed=1, n_shocks=5)
        for shock in truth:
            for dim in ["channel", "category", "state"]:
                assert dim in shock["dimensions"]
                # Values can be None (unfixed) or a string (fixed)


class TestPlantShocksTinyData:
    def test_known_answer_on_tiny_data(self):
        # Create 60 weeks of data so last 52 weeks has enough room
        tiny_cells = pd.DataFrame(
            {
                "week_start": pd.date_range("2000-01-03", periods=60, freq="7D"),
                "channel": ["store"] * 60,
                "category": ["A"] * 60,
                "state": ["TX"] * 60,
                "units": [100] * 60,
                "revenue": [1000.0] * 60,
            }
        )
        config = load_config("config/retail.yaml")
        shocked, truth = plant_shocks(tiny_cells, config, seed=42, n_shocks=1)
        assert len(truth) == 1
        shock = truth[0]
        assert len(shock["weeks"]) == 3
        assert shock["type"] in ("volume_drop", "price_cut", "volume_surge")
        assert 0.5 <= shock["factor"] <= 1.5
        assert shock["expected_total_impact_pct"] > 0
        # All dimensions present in truth
        assert set(shock["dimensions"].keys()) == {"channel", "category", "state"}


class TestPlantShocksValidation:
    def test_invalid_seed_raises(self, cells, config):
        with pytest.raises(ValueError, match="seed"):
            plant_shocks(cells, config, seed="not-an-int", n_shocks=1)

    def test_invalid_n_shocks_raises(self, cells, config):
        with pytest.raises(ValueError, match="n_shocks"):
            plant_shocks(cells, config, seed=1, n_shocks=0)

    def test_invalid_price_and_surge_ranges_raise(self, cells, config):
        with pytest.raises(ValueError, match="price_cut"):
            plant_shocks(cells, config, seed=1, n_shocks=1, price_cut_factor_range=(1.1, 1.2))
        with pytest.raises(ValueError, match="volume_surge"):
            plant_shocks(cells, config, seed=1, n_shocks=1, volume_surge_factor_range=(0.5, 0.6))

    def test_no_slice_meets_share_raises(self, config):
        rows = []
        for week in pd.date_range("2000-01-03", periods=10, freq="7D"):
            for channel in ("store", "web"):
                for category in ("A", "B"):
                    for state in ("TX", "CA"):
                        rows.append([week, channel, category, state, 100, 1000.0])
        cells = pd.DataFrame(
            rows, columns=["week_start", "channel", "category", "state", "units", "revenue"]
        )
        with pytest.raises(ValueError, match="no available weeks|failed to place"):
            plant_shocks(cells, config, seed=1, n_shocks=1, min_planted_share=1.0)

    def test_compute_impact_pct_zero_total_returns_zero(self):
        from validation.plant import _compute_impact_pct

        frame = pd.DataFrame(
            {
                "week_start": [pd.Timestamp("2000-01-03")],
                "channel": ["store"],
                "category": ["A"],
                "state": ["TX"],
                "units": [1],
                "revenue": [100.0],
            }
        )
        weeks = pd.DatetimeIndex(["2000-01-03"])
        value = _compute_impact_pct(
            frame, frame, "week_start", ["channel"], weeks, {"channel": "store"}, 0.0
        )
        assert value == 0.0
