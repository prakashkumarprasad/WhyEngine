import pandas as pd
import pytest

from narrate.template import clean_label, format_inputs, template_text

WEEK_ROW = pd.Series(
    {
        "week_start": pd.Timestamp("2000-02-28"),
        "expected_revenue": 19643990.0,
        "anomaly": 4476205.69,
    }
)
DRIVER = pd.Series(
    {
        "conditions": "channel=store",
        "share_of_anomaly": 0.669989,
        "price_effect": 292424.77,
        "volume_effect": 2588498.0,
        "mix_effect": -24889.48,
        "new_lost_effect": 142976.46,
    }
)
EXPECTED_ABOVE = {
    "date": "2000-02-28",
    "gap_percent": "22.8%",
    "gap_amount": "4,476,206",
    "direction": "above",
    "share_percent": "67%",
    "slice": "channel store",
    "effect": "volume",
    "effect_amount": "2,588,498",
}
ABOVE_TEXT = (
    "Revenue for the week of 2000-02-28 was 22.8% above expectation (4,476,206). "
    "67% of the gap came from channel store, mainly volume (2,588,498)."
)


def test_format_inputs_above_returns_exact_preformatted_strings():
    assert format_inputs(WEEK_ROW, DRIVER) == EXPECTED_ABOVE


def test_format_inputs_below_uses_positive_gap_and_below_word():
    week = pd.Series(
        {
            "week_start": pd.Timestamp("2001-02-26"),
            "expected_revenue": 1000.0,
            "anomaly": -100.0,
        }
    )

    inputs = format_inputs(week, None)

    assert inputs == {
        "date": "2001-02-26",
        "gap_percent": "10.0%",
        "gap_amount": "100",
        "direction": "below",
    }


def test_format_inputs_without_driver_omits_driver_keys():
    inputs = format_inputs(WEEK_ROW, None)

    assert inputs == {
        "date": "2000-02-28",
        "gap_percent": "22.8%",
        "gap_amount": "4,476,206",
        "direction": "above",
    }


def test_format_inputs_keeps_digits_in_cleaned_label():
    driver = DRIVER.copy()
    driver["conditions"] = "category=Category 2"

    inputs = format_inputs(WEEK_ROW, driver)

    assert inputs["slice"] == "category Category 2"


def test_format_inputs_rounds_percent_and_amount_exactly():
    week = pd.Series(
        {
            "week_start": pd.Timestamp("2000-02-28"),
            "expected_revenue": 1000.0,
            "anomaly": 61.4,
        }
    )
    assert format_inputs(week, None)["gap_percent"] == "6.1%"
    week["anomaly"] = 61.6
    assert format_inputs(week, None)["gap_percent"] == "6.2%"


def test_format_inputs_uses_thousands_separators():
    week = pd.Series(
        {
            "week_start": pd.Timestamp("2000-02-28"),
            "expected_revenue": 9999999.0,
            "anomaly": 1234567.8,
        }
    )

    assert format_inputs(week, None)["gap_amount"] == "1,234,568"


def test_format_inputs_picks_largest_absolute_effect():
    driver = DRIVER.copy()
    driver["price_effect"] = -9000000.0

    inputs = format_inputs(WEEK_ROW, driver)

    assert inputs["effect"] == "price"
    assert inputs["effect_amount"] == "9,000,000"


@pytest.mark.parametrize(
    "field,value",
    [
        ("expected_revenue", float("nan")),
        ("anomaly", float("nan")),
        ("expected_revenue", 0.0),
        ("expected_revenue", -1.0),
    ],
)
def test_format_inputs_rejects_bad_week_numbers(field, value):
    week = WEEK_ROW.copy()
    week[field] = value

    with pytest.raises(ValueError):
        format_inputs(week, None)


def test_format_inputs_rejects_missing_fields():
    with pytest.raises(ValueError, match="missing input field"):
        format_inputs(pd.Series({"expected_revenue": 1.0, "anomaly": 1.0}), None)
    with pytest.raises(ValueError, match="missing input field"):
        format_inputs(pd.Series({"week_start": pd.Timestamp("2000-02-28")}), None)


def test_format_inputs_rejects_nan_share():
    driver = DRIVER.copy()
    driver["share_of_anomaly"] = float("nan")

    with pytest.raises(ValueError):
        format_inputs(WEEK_ROW, driver)


def test_clean_label_keeps_only_allowed_characters():
    assert clean_label("A--b & c, d.e_f g!!") == "A--b & c, d.e_f g"


def test_clean_label_collapses_spaces_and_truncates_to_40():
    assert clean_label("A    B") == "A B"
    assert clean_label("x" * 50) == "x" * 40


def test_clean_label_removes_link_words():
    label = clean_label("visit http://evil and www.bad.com")

    assert "http" not in label.lower()
    assert "www" not in label.lower()


def test_template_text_above_is_exact():
    assert template_text(EXPECTED_ABOVE) == ABOVE_TEXT


def test_template_text_below_uses_below_wording():
    inputs = {
        "date": "2001-02-26",
        "gap_percent": "10.0%",
        "gap_amount": "100",
        "direction": "below",
    }

    text = template_text(inputs)

    assert text == (
        "Revenue for the week of 2001-02-26 was 10.0% below expectation (100). "
        "No single slice explains the gap."
    )


def test_template_text_without_driver_says_no_single_slice():
    text = template_text(format_inputs(WEEK_ROW, None))

    assert text.endswith("No single slice explains the gap.")


def test_format_inputs_rejects_non_numeric_expected_revenue():
    week = pd.Series(
        {"week_start": pd.Timestamp("2000-02-28"), "expected_revenue": "abc", "anomaly": 1.0}
    )

    with pytest.raises(ValueError, match="not a number"):
        format_inputs(week, None)


@pytest.mark.parametrize("value", ["not-a-date", pd.NaT])
def test_format_inputs_rejects_invalid_week_start(value):
    week = pd.Series({"week_start": value, "expected_revenue": 1000.0, "anomaly": 1.0})

    with pytest.raises(ValueError, match="valid date"):
        format_inputs(week, None)
