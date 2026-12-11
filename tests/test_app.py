import ast
import json
import time
import tracemalloc
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

from scripts.make_manifest import write_manifest

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "app" / "streamlit_app.py"
REAL_DATA = ROOT / "data" / "gold"
DATA_ENV = "WHYENGINE_DATA_DIR"
GENERIC_ERROR = "Data could not be loaded."

TOTAL_COLUMNS = [
    "week_start",
    "revenue",
    "units",
    "baseline_revenue",
    "ratio",
    "growth_g",
    "expected_revenue",
    "anomaly",
    "z_score",
    "is_flagged",
]
DRIVER_COLUMNS = [
    "week_start",
    "rank",
    "conditions",
    "channel",
    "category",
    "state",
    "excess",
    "share_of_anomaly",
    "expected_value",
    "actual_value",
    "price_effect",
    "volume_effect",
    "mix_effect",
    "new_lost_effect",
]


def _totals_frame():
    empty = float("nan")
    rows = [
        {
            "week_start": pd.Timestamp("2000-01-03"),
            "revenue": 100.0,
            "units": 10,
            "baseline_revenue": empty,
            "ratio": empty,
            "growth_g": empty,
            "expected_revenue": empty,
            "anomaly": empty,
            "z_score": empty,
            "is_flagged": False,
        },
        {
            "week_start": pd.Timestamp("2000-02-28"),
            "revenue": 120.0,
            "units": 12,
            "baseline_revenue": 90.0,
            "ratio": 1.2,
            "growth_g": 1.1,
            "expected_revenue": 100.0,
            "anomaly": 20.0,
            "z_score": 4.0,
            "is_flagged": True,
        },
        {
            "week_start": pd.Timestamp("2000-03-13"),
            "revenue": 80.0,
            "units": 8,
            "baseline_revenue": 110.0,
            "ratio": 0.8,
            "growth_g": 0.9,
            "expected_revenue": 100.0,
            "anomaly": -20.0,
            "z_score": -4.0,
            "is_flagged": True,
        },
        {
            "week_start": pd.Timestamp("2000-04-03"),
            "revenue": 105.0,
            "units": 10,
            "baseline_revenue": 100.0,
            "ratio": 1.05,
            "growth_g": 1.0,
            "expected_revenue": 100.0,
            "anomaly": 5.0,
            "z_score": 1.0,
            "is_flagged": False,
        },
    ]
    return pd.DataFrame(rows, columns=TOTAL_COLUMNS)


def _driver_row(week, rank, conditions, excess, share):
    return {
        "week_start": pd.Timestamp(week),
        "rank": rank,
        "conditions": conditions,
        "channel": conditions.split("=")[1] if conditions.startswith("channel=") else None,
        "category": conditions.split("=")[1] if conditions.startswith("category=") else None,
        "state": None,
        "excess": excess,
        "share_of_anomaly": share,
        "expected_value": 100.0,
        "actual_value": 120.0,
        "price_effect": 1.0,
        "volume_effect": excess - 2.0,
        "mix_effect": 0.5,
        "new_lost_effect": 0.5,
    }


def _drivers_frame(fewer=False):
    rows = [
        _driver_row("2000-02-28", 1, "channel=store", 20.0, 0.6),
        _driver_row("2000-02-28", 2, "category=Books", 8.0, 0.4),
    ]
    if not fewer:
        rows.extend(
            [
                _driver_row("2000-03-13", 1, "channel=store", -15.0, 0.5),
                _driver_row("2000-03-13", 2, "channel=web", -5.0, 0.3),
                _driver_row("2000-03-13", 3, "category=Music", -2.0, 0.2),
            ]
        )
    return pd.DataFrame(rows, columns=DRIVER_COLUMNS)


def _narratives():
    return {
        "2000-02-28": {"text": "Week 2000-02-28 text.", "source": "template"},
        "2000-03-13": {"text": "Week 2000-03-13 text.", "source": "template"},
    }


def _validation():
    return {
        "metrics": {"detection_recall": {"mean": 0.15}},
        "targets": {
            "attribution_top3": {"target": 0.8, "value": 0.9, "met": True},
            "detection_recall": {"target": 0.9, "value": 0.15, "met": False},
            "false_alarm_rate": {"target": 0.05, "value": 0.036, "met": True},
            "beat_naive": {"target": "> naive", "value": 0.0017, "met": True},
        },
    }


def _make_data_dir(
    tmp_path,
    totals=None,
    drivers=None,
    narratives=None,
    validation=None,
    omit=(),
    corrupt=False,
):
    data_dir = tmp_path / "gold"
    data_dir.mkdir()
    files = {
        "weekly_total.parquet": totals if totals is not None else _totals_frame(),
        "drivers.parquet": drivers if drivers is not None else _drivers_frame(),
        "narratives.json": narratives if narratives is not None else _narratives(),
        "validation.json": validation if validation is not None else _validation(),
    }
    for name, value in files.items():
        if name in omit:
            continue
        if name.endswith(".parquet"):
            value.to_parquet(data_dir / name, index=False)
        else:
            (data_dir / name).write_text(json.dumps(value), encoding="utf-8", newline="\n")
    write_manifest(data_dir)
    if corrupt:
        path = data_dir / "MANIFEST.json"
        manifest = json.loads(path.read_text(encoding="utf-8"))
        manifest["weekly_total.parquet"]["sha256"] = "0" * 64
        path.write_text(json.dumps(manifest), encoding="utf-8", newline="\n")
    return data_dir


def _run(monkeypatch, data_dir):
    monkeypatch.setenv(DATA_ENV, str(data_dir))
    return AppTest.from_file(str(APP), default_timeout=30).run()


def _visible_text(at):
    chunks = []
    for collection in (at.error, at.warning, at.info, at.caption, at.text, at.markdown):
        for element in collection:
            chunks.append(str(element.value))
    return "\n".join(chunks)


def test_app_runs_on_real_data_and_selects_first_and_last_flagged_week(monkeypatch):
    monkeypatch.delenv(DATA_ENV, raising=False)
    at = AppTest.from_file(str(APP), default_timeout=30).run()

    assert not at.exception
    assert at.error == []
    assert at.title[0].value == "WhyEngine"
    assert "Synthetic TPC-DS benchmark data" in _visible_text(at)
    assert len(at.get("vega_lite_chart")) == 2

    options = at.selectbox[0].options
    assert len(options) == 6
    assert at.selectbox[0].value == options[0]

    at.selectbox[0].select(options[0])
    at.run()
    assert not at.exception

    at.selectbox[0].select(options[-1])
    at.run()
    assert not at.exception


def test_app_empty_data_shows_friendly_message(monkeypatch, tmp_path):
    empty_totals = _totals_frame().iloc[0:0]
    empty_drivers = _drivers_frame().iloc[0:0]
    data_dir = _make_data_dir(
        tmp_path,
        totals=empty_totals,
        drivers=empty_drivers,
        narratives={},
        validation={},
    )

    at = _run(monkeypatch, data_dir)

    assert not at.exception
    assert any("No flagged weeks" in element.value for element in at.info)
    assert at.error == []


@pytest.mark.parametrize(
    "missing",
    ["weekly_total.parquet", "drivers.parquet", "narratives.json", "validation.json"],
)
def test_app_missing_file_shows_generic_message(monkeypatch, tmp_path, missing):
    data_dir = _make_data_dir(tmp_path, omit=(missing,))

    at = _run(monkeypatch, data_dir)

    assert not at.exception
    assert any(element.value == GENERIC_ERROR for element in at.error)
    visible = _visible_text(at)
    assert missing not in visible
    assert str(data_dir) not in visible


def test_app_corrupted_manifest_shows_generic_message(monkeypatch, tmp_path):
    data_dir = _make_data_dir(tmp_path, corrupt=True)

    at = _run(monkeypatch, data_dir)

    assert not at.exception
    assert any(element.value == GENERIC_ERROR for element in at.error)
    visible = _visible_text(at)
    assert "weekly_total.parquet" not in visible
    assert str(data_dir) not in visible


def test_app_hostile_narrative_is_literal_plain_text(monkeypatch, tmp_path):
    hostile = '<script>alert("x")</script> **bold** [link](https://example.com)'
    narratives = {
        "2000-02-28": {"text": "Safe text.", "source": "template"},
        "2000-03-13": {"text": hostile, "source": "template"},
    }
    data_dir = _make_data_dir(tmp_path, narratives=narratives)

    at = _run(monkeypatch, data_dir)

    assert not at.exception
    assert any(element.value == hostile for element in at.text)
    assert all(hostile not in element.value for element in at.markdown)


def test_app_missing_narrative_for_week_shows_fallback(monkeypatch, tmp_path):
    narratives = {"2000-02-28": {"text": "Safe text.", "source": "template"}}
    data_dir = _make_data_dir(tmp_path, narratives=narratives)

    at = _run(monkeypatch, data_dir)

    assert not at.exception
    assert any("No narrative is available" in element.value for element in at.text)


def test_app_ignores_malformed_validation_target(monkeypatch, tmp_path):
    validation = {"targets": {"detection_recall": "not a mapping"}}
    data_dir = _make_data_dir(tmp_path, validation=validation)

    at = _run(monkeypatch, data_dir)

    assert not at.exception
    assert "Detection recall: n/a (target n/a, MISSED)" in _visible_text(at)


def test_week_with_fewer_than_top_k_drivers_renders(monkeypatch, tmp_path):
    data_dir = _make_data_dir(tmp_path, drivers=_drivers_frame(fewer=True))

    at = _run(monkeypatch, data_dir)
    at.selectbox[0].select("2000-02-28")
    at.run()

    assert not at.exception
    driver_tables = [table.value for table in at.dataframe if "rank" in table.value.columns]
    assert len(driver_tables) == 1
    assert len(driver_tables[0]) == 2


def test_app_source_has_no_forbidden_widgets_or_unsafe_html():
    source = APP.read_text(encoding="utf-8")
    forbidden = [
        "unsafe_allow_html",
        "st.file_uploader",
        "st.text_input",
        "st.text_area",
        "st.secrets",
        "weekly_cells",
        "requests",
        "urllib",
        "socket",
        "subprocess",
        "pickle",
        "eval(",
        "exec(",
    ]
    for token in forbidden:
        assert token not in source


def test_app_chart_marks_flagged_weeks_by_shape_and_colour():
    source = APP.read_text(encoding="utf-8")
    for token in ("color=alt.Color", "shape=alt.Shape", "diamond", "circle", "tooltip"):
        assert token in source


def test_app_limitations_mention_calendar_shift_artefacts_and_attribution(monkeypatch, tmp_path):
    data_dir = _make_data_dir(tmp_path)
    at = _run(monkeypatch, data_dir)
    assert not at.exception
    visible = _visible_text(at).lower()
    assert "calendar-shift artefact" in visible
    assert "missed its 0.9 target" in visible
    assert "attribution top-3" in visible
    assert "validated part" in visible


def test_app_imports_are_declared_in_requirements():
    declared = set()
    for line in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("-"):
            continue
        declared.add(line.split("==")[0].split("[")[0].strip().lower())

    tree = ast.parse(APP.read_text(encoding="utf-8"))
    roots = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            roots.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0
            roots.add(node.module.split(".")[0])

    standard_library = {"hashlib", "json", "logging", "os", "pathlib"}
    # Appendix C: Altair ships with Streamlit, so it is not a separate runtime pin.
    provided_by_streamlit = {"altair"}
    assert roots <= standard_library | declared | provided_by_streamlit
    assert roots.isdisjoint({"requests", "urllib", "http", "socket"})


@pytest.mark.slow
def test_app_cold_load_rerun_and_peak_memory(monkeypatch, tmp_path):
    data_dir = _make_data_dir(tmp_path)
    monkeypatch.setenv(DATA_ENV, str(data_dir))
    at = AppTest.from_file(str(APP), default_timeout=30)

    tracemalloc.start()
    start = time.perf_counter()
    at.run()
    cold_seconds = time.perf_counter() - start
    _, peak_bytes = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    start = time.perf_counter()
    at.run()
    rerun_seconds = time.perf_counter() - start

    assert not at.exception
    assert cold_seconds <= 20.0
    assert rerun_seconds <= 2.0
    assert peak_bytes < 500 * 1024 * 1024
    print(
        f"\napp cold={cold_seconds:.3f}s rerun={rerun_seconds:.3f}s "
        f"peak={peak_bytes / 1024 / 1024:.2f}MiB"
    )
