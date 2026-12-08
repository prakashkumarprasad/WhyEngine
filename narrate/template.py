import math
import re

import pandas as pd

MAX_LABEL_LENGTH = 40
PERCENT_DECIMALS = 1
ALLOWED_LABEL_CHARS = re.compile(r"[^A-Za-z0-9 &,._-]")
LINK_WORDS = re.compile(r"https?|www", re.IGNORECASE)
SPACE_RUN = re.compile(r"\s+")
EFFECTS = (
    ("price", "price_effect"),
    ("volume", "volume_effect"),
    ("mix", "mix_effect"),
    ("new/lost", "new_lost_effect"),
)


def clean_label(value) -> str:
    """Keep only safe label characters, collapse spaces and truncate to 40."""
    text = ALLOWED_LABEL_CHARS.sub("", str(value))
    text = LINK_WORDS.sub("", text)
    text = SPACE_RUN.sub(" ", text).strip()
    return text[:MAX_LABEL_LENGTH]


def format_inputs(week_row, top_driver) -> dict[str, str]:
    """Return the pre-formatted strings used by the template and the checker."""
    date = _date(_field(week_row, "week_start"))
    expected = _number(week_row, "expected_revenue")
    if expected <= 0:
        raise ValueError("expected_revenue must be positive")
    anomaly = _number(week_row, "anomaly")

    inputs = {
        "date": date,
        "gap_percent": f"{abs(anomaly) / expected * 100:.{PERCENT_DECIMALS}f}%",
        "gap_amount": f"{abs(anomaly):,.0f}",
        "direction": "above" if anomaly >= 0 else "below",
    }
    if top_driver is not None:
        inputs.update(_driver_inputs(top_driver))
    return inputs


def template_text(inputs) -> str:
    """Build the deterministic two-sentence narrative."""
    first = (
        f"Revenue for the week of {inputs['date']} was {inputs['gap_percent']} "
        f"{inputs['direction']} expectation ({inputs['gap_amount']})."
    )
    if "share_percent" in inputs:
        second = (
            f"{inputs['share_percent']} of the gap came from {inputs['slice']}, "
            f"mainly {inputs['effect']} ({inputs['effect_amount']})."
        )
    else:
        second = "No single slice explains the gap."
    return f"{first} {second}"


def _driver_inputs(driver) -> dict[str, str]:
    share = _number(driver, "share_of_anomaly")
    effect_name, effect_value = _largest_effect(driver)
    label = str(_field(driver, "conditions")).replace("=", " ").replace(" & ", ", ")
    return {
        "share_percent": f"{share * 100:.0f}%",
        "slice": clean_label(label),
        "effect": effect_name,
        "effect_amount": f"{abs(effect_value):,.0f}",
    }


def _largest_effect(driver) -> tuple[str, float]:
    values = [(name, _number(driver, column)) for name, column in EFFECTS]
    return max(values, key=lambda item: abs(item[1]))


def _field(row, name):
    try:
        return row[name]
    except (KeyError, IndexError) as error:
        raise ValueError(f"missing input field: {name}") from error


def _number(row, name) -> float:
    value = _field(row, name)
    try:
        number = float(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"input field is not a number: {name}") from error
    if not math.isfinite(number):
        raise ValueError(f"input field is not finite: {name}")
    return number


def _date(value) -> str:
    try:
        stamp = pd.Timestamp(value)
    except (TypeError, ValueError) as error:
        raise ValueError("input field is not a valid date: week_start") from error
    if pd.isna(stamp):
        raise ValueError("input field is not a valid date: week_start")
    return stamp.strftime("%Y-%m-%d")
