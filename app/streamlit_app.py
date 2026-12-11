import hashlib
import json
import logging
import os
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

DATA_FILES = ("weekly_total.parquet", "drivers.parquet", "narratives.json", "validation.json")
MANIFEST_NAME = "MANIFEST.json"
DATA_DIR_ENV = "WHYENGINE_DATA_DIR"
DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "gold"
GENERIC_ERROR = "Data could not be loaded."
NOTICE = "Synthetic TPC-DS benchmark data; batch-processed, not real time."
NORMAL_COLOR = "#0072B2"
FLAGGED_COLOR = "#D55E00"
CHUNK_SIZE = 1024 * 1024
POINT_SIZE = 60
VALIDATION_ITEMS = (
    ("detection_recall", "Detection recall"),
    ("false_alarm_rate", "False-alarm rate"),
    ("attribution_top3", "Attribution top-3"),
    ("naive_attribution_top3", "Naive attribution top-3"),
    ("beat_naive", "Engine minus naive"),
)
logger = logging.getLogger(__name__)


def sha256_file(path):
    """Return the hex SHA-256 of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


def verify_manifest(data_dir):
    """Raise when a required file is missing or does not match the manifest."""
    manifest = json.loads((data_dir / MANIFEST_NAME).read_text(encoding="utf-8"))
    for name in DATA_FILES:
        entry = manifest[name]
        path = data_dir / name
        if path.stat().st_size != entry["bytes"] or sha256_file(path) != entry["sha256"]:
            raise ValueError(f"manifest mismatch for {name}")


@st.cache_data(show_spinner=False)
def load_data(data_dir_text):
    """Verify and load the four small output files once per data directory."""
    data_dir = Path(data_dir_text)
    verify_manifest(data_dir)
    totals = pd.read_parquet(
        data_dir / "weekly_total.parquet",
        columns=["week_start", "revenue", "expected_revenue", "is_flagged"],
    )
    drivers = pd.read_parquet(
        data_dir / "drivers.parquet",
        columns=["week_start", "rank", "conditions", "excess", "share_of_anomaly"]
        + ["price_effect", "volume_effect", "mix_effect", "new_lost_effect"],
    )
    narratives = json.loads((data_dir / "narratives.json").read_text(encoding="utf-8"))
    validation = json.loads((data_dir / "validation.json").read_text(encoding="utf-8"))
    totals["week_label"] = pd.to_datetime(totals["week_start"]).dt.strftime("%Y-%m-%d")
    drivers["week_label"] = pd.to_datetime(drivers["week_start"]).dt.strftime("%Y-%m-%d")
    return totals, drivers, narratives, validation


def timeline_chart(totals):
    """Return a line chart with flagged weeks marked by colour and shape."""
    frame = totals.copy()
    frame["flag"] = frame["is_flagged"].map({True: "Flagged", False: "Normal"})
    base = alt.Chart(frame).encode(
        x=alt.X("week_start:T", title="Week"),
        y=alt.Y("revenue:Q", title="Weekly revenue"),
        tooltip=["week_start:T", alt.Tooltip("revenue:Q", format=",.0f")],
    )
    points = base.mark_point(filled=True, size=POINT_SIZE).encode(
        color=alt.Color(
            "flag:N",
            scale=alt.Scale(domain=["Normal", "Flagged"], range=[NORMAL_COLOR, FLAGGED_COLOR]),
            title=None,
        ),
        shape=alt.Shape(
            "flag:N",
            scale=alt.Scale(domain=["Normal", "Flagged"], range=["circle", "diamond"]),
            title=None,
        ),
    )
    return base.mark_line(color=NORMAL_COLOR) + points


def effects_chart(driver):
    """Return a bar chart of the rank-1 driver's four effects."""
    effects = pd.DataFrame(
        {
            "effect": ["Price", "Volume", "Mix", "New/lost"],
            "value": driver[["price_effect", "volume_effect", "mix_effect"]].tolist()
            + [driver["new_lost_effect"]],
        }
    )
    return (
        alt.Chart(effects)
        .mark_bar()
        .encode(
            x=alt.X("effect:N", sort=None, title=None),
            y=alt.Y("value:Q", title="Effect on revenue"),
            color=alt.Color("value:Q", scale=alt.Scale(scheme="redblue"), legend=None),
            tooltip=["effect:N", alt.Tooltip("value:Q", format=",.0f")],
        )
    )


def display_value(value):
    """Return a short plain-text value for the validation lines."""
    if isinstance(value, float):
        return f"{value:.3f}"
    return "n/a" if value is None else str(value)


def render_validation(validation):
    """Show the measured numbers and the honest limitations."""
    st.subheader("Validation")
    targets = validation.get("targets", {}) if isinstance(validation, dict) else {}
    for key, label in VALIDATION_ITEMS:
        item = targets.get(key, {})
        if not isinstance(item, dict):
            item = {}
        status = "met" if item.get("met") else "MISSED"
        value = display_value(item.get("value"))
        target = display_value(item.get("target"))
        st.write(f"{label}: {value} (target {target}, {status})")
    st.caption(
        "Detection recall is below its 0.9 target on this noisy synthetic data: the 3.5-sigma "
        "rule is deliberately conservative. Planted shocks are channel-level only because "
        "finer slices are a small share of revenue."
    )


def render(totals, drivers, narratives, validation):
    """Draw the page parts for loaded data."""
    flagged = totals[totals["is_flagged"]].copy()
    if flagged.empty:
        st.info("No flagged weeks to explain.")
    else:
        st.altair_chart(timeline_chart(totals), width="stretch")
        st.caption(
            "Weekly revenue over time. Flagged weeks are orange diamonds; other weeks "
            "are blue circles. Hover a point for the week and revenue."
        )
        weeks = sorted(flagged["week_label"].tolist(), reverse=True)
        selected = st.selectbox("Flagged week", weeks)
        row = totals[totals["week_label"] == selected].iloc[0]
        expected = row["expected_revenue"]
        gap = row["revenue"] - expected
        gap_percent = gap / expected if expected else float("nan")
        columns = st.columns(4)
        columns[0].metric("Actual revenue", f"{row['revenue']:,.0f}")
        columns[1].metric("Expected revenue", f"{expected:,.0f}")
        columns[2].metric("Gap", f"{gap:,.0f}")
        columns[3].metric("Gap %", f"{gap_percent:.1%}")
        item = narratives.get(selected) if isinstance(narratives, dict) else None
        text = item.get("text") if isinstance(item, dict) else None
        st.text(text if isinstance(text, str) else "No narrative is available for this week.")
        week_drivers = drivers[drivers["week_label"] == selected].sort_values("rank")
        st.subheader("Drivers")
        st.dataframe(week_drivers.drop(columns=["week_start", "week_label"]), hide_index=True)
        st.caption("Drivers can overlap, so shares may not add up to 100%.")
        rank_one = week_drivers[week_drivers["rank"] == 1]
        if rank_one.empty:
            st.info("No rank-1 driver for this week.")
        else:
            st.altair_chart(effects_chart(rank_one.iloc[0]), width="stretch")

    render_validation(validation)
    with st.expander("How it works"):
        st.write(
            "A batch pipeline finds unusual weeks, ranks the slices that drove the gap, "
            "splits the gap into price, volume, mix and new/lost, and writes a plain-English note."
        )
    with st.expander("Limitations"):
        st.write(
            "The data is synthetic TPC-DS benchmark data, not real company results. "
            "On this synthetic data most flagged weeks are calendar-shift artefacts of "
            "seasonal steps: 5 of the 6 flagged weeks sit at a step edge "
            "(see docs/validation.md). Read flagged weeks with caution. "
            "Detection recall missed its 0.9 target; attribution top-3 (exact or partial) "
            "is the validated part (about 0.90). Detection is on total revenue only, so a "
            "mix shift without a total move is not flagged. Driver slices can overlap and "
            "shares may not add to 100%."
        )


def main():
    """Run the WhyEngine page."""
    st.set_page_config(page_title="WhyEngine", layout="wide")
    st.title("WhyEngine")
    st.write("Explains why weekly revenue moved, which slices drove the gap, and what it means.")
    st.caption(NOTICE)
    data_dir = Path(os.environ.get(DATA_DIR_ENV, str(DEFAULT_DATA_DIR)))
    try:
        totals, drivers, narratives, validation = load_data(str(data_dir))
    except Exception:
        logger.exception("App data load failed")
        st.error(GENERIC_ERROR)
        st.stop()
    render(totals, drivers, narratives, validation)


main()
