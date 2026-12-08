import json

import pandas as pd
import pytest
import yaml

import engine.config as config_module
import narrate.build as build_module
import narrate.llm as llm
from narrate.build import build
from scripts.make_manifest import sha256_file, write_manifest

WEEK_ONE = pd.Timestamp("2000-02-28")
WEEK_TWO = pd.Timestamp("2001-02-26")
WEEK_THREE = pd.Timestamp("2001-01-01")
TEMPLATE_ONE = (
    "Revenue for the week of 2000-02-28 was 22.8% above expectation (4,476,206). "
    "67% of the gap came from channel store, mainly volume (2,588,498)."
)
TEMPLATE_TWO = (
    "Revenue for the week of 2001-02-26 was 21.5% below expectation (5,173,233). "
    "No single slice explains the gap."
)
FAKE_KEY = "sk-fake-SECRET-123"


def _payload():
    return {
        "data_path": "weekly_cells.parquet",
        "time_column": "week_start",
        "dimensions": ["channel", "category", "state"],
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


def _weekly():
    return pd.DataFrame(
        {
            "week_start": [WEEK_ONE, WEEK_THREE, WEEK_TWO],
            "revenue": [24120199.67, 27889399.99, 18834452.16],
            "units": pd.Series([554624, 649582, 433182], dtype="int64"),
            "baseline_revenue": [20072024.19, 23957944.39, 24120199.67],
            "ratio": [1.201682, 1.164098, 0.780858],
            "growth_g": [0.978675, 0.991209, 0.995335],
            "expected_revenue": [19643990.0, 23747320.0, 24007680.0],
            "anomaly": [4476205.69, 4142077.0, -5173233.0],
            "z_score": [5.561186, 8.407851, -8.363864],
            "is_flagged": [True, False, True],
        }
    )


def _drivers():
    return pd.DataFrame(
        {
            "week_start": [WEEK_ONE, WEEK_ONE],
            "rank": pd.Series([1, 2], dtype="int64"),
            "conditions": ["channel=store", "category=Books"],
            "share_of_anomaly": [0.669989, 0.182010],
            "price_effect": [292424.77, 35657.25],
            "volume_effect": [2588498.0, 727837.5],
            "mix_effect": [-24889.48, 26880.73],
            "new_lost_effect": [142976.46, 24337.36],
        }
    )


def _setup(tmp_path, monkeypatch, weekly=None, drivers=None):
    monkeypatch.setattr(config_module, "REPO_ROOT", tmp_path)
    monkeypatch.delenv(llm.KEY_ENV, raising=False)
    monkeypatch.delenv(llm.MODEL_ENV, raising=False)
    config_path = tmp_path / "retail.yaml"
    config_path.write_text(yaml.safe_dump(_payload()), encoding="utf-8")
    (weekly if weekly is not None else _weekly()).to_parquet(
        tmp_path / "weekly_total.parquet", index=False
    )
    (drivers if drivers is not None else _drivers()).to_parquet(
        tmp_path / "drivers.parquet", index=False
    )
    write_manifest(tmp_path)
    return config_path


def _entries(tmp_path):
    return json.loads((tmp_path / "narratives.json").read_text(encoding="utf-8"))


def _valid_reword(calls):
    def reword(inputs):
        calls.append(inputs)
        return (
            f"Week {inputs['date']} moved {inputs['gap_percent']} "
            f"{inputs['direction']} ({inputs['gap_amount']})."
        )

    return reword


def test_template_build_writes_all_flagged_weeks(tmp_path, monkeypatch):
    config_path = _setup(tmp_path, monkeypatch)

    target = build(config_path)

    assert target == tmp_path / "narratives.json"
    entries = _entries(tmp_path)
    assert set(entries) == {"2000-02-28", "2001-02-26"}
    assert entries["2000-02-28"]["source"] == "template"
    assert entries["2000-02-28"]["text"] == TEMPLATE_ONE
    assert entries["2001-02-26"]["text"] == TEMPLATE_TWO
    assert len(entries["2000-02-28"]["input_hash"]) == 64
    assert "2001-01-01" not in entries


def test_template_build_is_byte_identical_on_rerun(tmp_path, monkeypatch):
    config_path = _setup(tmp_path, monkeypatch)

    build(config_path)
    first = (tmp_path / "narratives.json").read_bytes()
    build(config_path)

    assert (tmp_path / "narratives.json").read_bytes() == first


def test_manifest_lists_narratives_json(tmp_path, monkeypatch):
    config_path = _setup(tmp_path, monkeypatch)

    build(config_path)

    manifest = json.loads((tmp_path / "MANIFEST.json").read_text(encoding="utf-8"))
    entry = manifest["narratives.json"]
    path = tmp_path / "narratives.json"
    assert entry["rows"] is None
    assert entry["bytes"] == path.stat().st_size
    assert entry["sha256"] == sha256_file(path)


def test_llm_text_using_allowed_numbers_is_accepted(tmp_path, monkeypatch):
    config_path = _setup(tmp_path, monkeypatch)
    monkeypatch.setenv(llm.KEY_ENV, FAKE_KEY)
    calls = []
    monkeypatch.setattr(build_module.llm, "reword", _valid_reword(calls))

    build(config_path, use_llm=True)

    entries = _entries(tmp_path)
    assert entries["2000-02-28"]["source"] == "llm"
    assert entries["2000-02-28"]["text"].startswith("Week 2000-02-28 moved 22.8%")
    assert len(calls) == 2


def test_llm_extra_number_is_rejected_and_template_kept(tmp_path, monkeypatch):
    config_path = _setup(tmp_path, monkeypatch)
    monkeypatch.setenv(llm.KEY_ENV, FAKE_KEY)
    bad = "Week 2000-02-28 moved 22.8% above (4,476,206) and 999 more."
    monkeypatch.setattr(build_module.llm, "reword", lambda inputs: bad)

    build(config_path, use_llm=True)

    entries = _entries(tmp_path)
    assert entries["2000-02-28"]["source"] == "template"
    assert entries["2000-02-28"]["text"] == TEMPLATE_ONE


def test_llm_rounding_mismatch_is_rejected(tmp_path, monkeypatch):
    config_path = _setup(tmp_path, monkeypatch)
    monkeypatch.setenv(llm.KEY_ENV, FAKE_KEY)
    bad = "Week 2000-02-28 was 23% above expectation (4,476,206)."
    monkeypatch.setattr(build_module.llm, "reword", lambda inputs: bad)

    build(config_path, use_llm=True)

    assert _entries(tmp_path)["2000-02-28"]["source"] == "template"


def test_llm_error_falls_back_to_template(tmp_path, monkeypatch):
    config_path = _setup(tmp_path, monkeypatch)
    monkeypatch.setenv(llm.KEY_ENV, FAKE_KEY)

    def boom(_inputs):
        raise llm.LLMError("boom")

    monkeypatch.setattr(build_module.llm, "reword", boom)

    build(config_path, use_llm=True)

    assert _entries(tmp_path)["2000-02-28"]["text"] == TEMPLATE_ONE


def test_missing_key_never_calls_the_llm(tmp_path, monkeypatch):
    config_path = _setup(tmp_path, monkeypatch)

    def fail(_inputs):
        raise AssertionError("must not call the LLM without a key")

    monkeypatch.setattr(build_module.llm, "reword", fail)

    build(config_path, use_llm=True)

    assert _entries(tmp_path)["2000-02-28"]["source"] == "template"


def test_cache_hit_makes_no_call(tmp_path, monkeypatch):
    config_path = _setup(tmp_path, monkeypatch)
    monkeypatch.setenv(llm.KEY_ENV, FAKE_KEY)
    calls = []
    monkeypatch.setattr(build_module.llm, "reword", _valid_reword(calls))
    build(config_path, use_llm=True)
    first_text = _entries(tmp_path)["2000-02-28"]["text"]
    assert len(calls) == 2

    def fail(_inputs):
        raise AssertionError("cache miss")

    monkeypatch.setattr(build_module.llm, "reword", fail)

    build(config_path, use_llm=True)

    entries = _entries(tmp_path)
    assert entries["2000-02-28"]["source"] == "llm"
    assert entries["2000-02-28"]["text"] == first_text


def test_changed_model_rebuilds(tmp_path, monkeypatch):
    config_path = _setup(tmp_path, monkeypatch)
    monkeypatch.setenv(llm.KEY_ENV, FAKE_KEY)
    calls = []
    monkeypatch.setattr(build_module.llm, "reword", _valid_reword(calls))
    build(config_path, use_llm=True)

    monkeypatch.setenv(llm.MODEL_ENV, "other-model")
    calls.clear()
    build(config_path, use_llm=True)

    assert len(calls) == 2


def test_changed_inputs_rebuilds(tmp_path, monkeypatch):
    config_path = _setup(tmp_path, monkeypatch)
    monkeypatch.setenv(llm.KEY_ENV, FAKE_KEY)
    calls = []
    monkeypatch.setattr(build_module.llm, "reword", _valid_reword(calls))
    build(config_path, use_llm=True)

    weekly = _weekly()
    weekly.loc[0, "anomaly"] = 5000000.0
    weekly.to_parquet(tmp_path / "weekly_total.parquet", index=False)
    calls.clear()
    build(config_path, use_llm=True)

    assert len(calls) == 1
    assert calls[0]["date"] == "2000-02-28"


def test_invalid_existing_narratives_raises_and_is_untouched(tmp_path, monkeypatch):
    config_path = _setup(tmp_path, monkeypatch)
    target = tmp_path / "narratives.json"
    target.write_text("not json", encoding="utf-8")

    with pytest.raises(ValueError, match="narratives"):
        build(config_path)

    assert target.read_text(encoding="utf-8") == "not json"


def test_missing_weekly_total_raises(tmp_path, monkeypatch):
    config_path = _setup(tmp_path, monkeypatch)
    (tmp_path / "weekly_total.parquet").unlink()

    with pytest.raises(FileNotFoundError):
        build(config_path)


def test_missing_drivers_raises(tmp_path, monkeypatch):
    config_path = _setup(tmp_path, monkeypatch)
    (tmp_path / "drivers.parquet").unlink()

    with pytest.raises(FileNotFoundError):
        build(config_path)


def test_build_error_never_contains_the_key(tmp_path, monkeypatch):
    config_path = _setup(tmp_path, monkeypatch)
    monkeypatch.setenv(llm.KEY_ENV, FAKE_KEY)
    (tmp_path / "weekly_total.parquet").unlink()

    with pytest.raises(FileNotFoundError) as error:
        build(config_path, use_llm=True)

    assert FAKE_KEY not in str(error.value)


def test_main_usage_error():
    with pytest.raises(SystemExit, match="usage"):
        build_module.main(["--unknown"])


def test_main_passes_llm_flag_and_config(monkeypatch):
    calls = []

    def fake_build(config_path, use_llm=False):
        calls.append((config_path, use_llm))
        return config_path

    monkeypatch.setattr(build_module, "build", fake_build)

    build_module.main(["--llm", "--config", "custom.yaml"])

    assert calls == [("custom.yaml", True)]


def test_missing_required_weekly_column_raises(tmp_path, monkeypatch):
    config_path = _setup(tmp_path, monkeypatch)
    _weekly().drop(columns=["expected_revenue"]).to_parquet(
        tmp_path / "weekly_total.parquet", index=False
    )

    with pytest.raises(ValueError, match="missing required column"):
        build(config_path)


def test_existing_narratives_must_be_an_object(tmp_path, monkeypatch):
    config_path = _setup(tmp_path, monkeypatch)
    (tmp_path / "narratives.json").write_text("[]", encoding="utf-8")

    with pytest.raises(ValueError, match="not a JSON object"):
        build(config_path)


def test_write_narratives_cleans_temp_when_replace_fails(tmp_path, monkeypatch):
    def fail_replace(_source, _target):
        raise OSError("replace failed")

    monkeypatch.setattr(build_module.os, "replace", fail_replace)

    with pytest.raises(OSError, match="replace failed"):
        build_module._write_narratives(tmp_path, {"2000-02-28": {}})

    assert not list(tmp_path.glob(".*.tmp"))
