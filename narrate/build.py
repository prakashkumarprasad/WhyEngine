import hashlib
import json
import logging
import os
import sys
import tempfile
from pathlib import Path

import pandas as pd

import narrate.llm as llm
from engine.config import load_config
from narrate.template import format_inputs, template_text
from narrate.verify import numbers_ok
from scripts.make_manifest import write_manifest

LOGGER = logging.getLogger(__name__)
NARRATIVES_NAME = "narratives.json"
WEEKLY_TOTAL_NAME = "weekly_total.parquet"
DRIVERS_NAME = "drivers.parquet"
DEFAULT_CONFIG = "config/retail.yaml"
FLAG_COLUMN = "is_flagged"
RANK_COLUMN = "rank"
CONDITIONS_COLUMN = "conditions"
SHARE_COLUMN = "share_of_anomaly"
EFFECT_COLUMNS = ("price_effect", "volume_effect", "mix_effect", "new_lost_effect")
TEMPLATE_SOURCE = "template"
LLM_SOURCE = "llm"


def build(config_path=DEFAULT_CONFIG, use_llm=False) -> Path:
    """Write one narrative per flagged week and refresh the manifest."""
    config = load_config(config_path)
    data_dir = config.data_file().parent
    weekly = _read_weekly_total(data_dir, config.time_column)
    drivers = _read_drivers(data_dir, config.time_column)
    existing = _read_existing(data_dir / NARRATIVES_NAME)
    top_by_week = _top_drivers(drivers, config.time_column)
    model = llm.model_name()
    use_llm = use_llm and bool(os.environ.get(llm.KEY_ENV, "").strip())

    entries = {}
    flagged = weekly.loc[weekly[FLAG_COLUMN].astype(bool)].sort_values(config.time_column)
    for _, week_row in flagged.iterrows():
        stamp = pd.Timestamp(week_row[config.time_column])
        date_key = stamp.strftime("%Y-%m-%d")
        inputs = format_inputs(week_row, top_by_week.get(stamp))
        template = template_text(inputs)
        text, source = template, TEMPLATE_SOURCE
        input_hash = _input_hash(inputs, model)
        cached = existing.get(date_key)
        if use_llm and _cache_matches(cached, input_hash, inputs):
            text, source = cached["text"], LLM_SOURCE
        elif use_llm:
            text, source = _try_llm(inputs, template)
        entries[date_key] = {"text": text, "source": source, "input_hash": input_hash}

    target = _write_narratives(data_dir, entries)
    write_manifest(data_dir)
    return target


def _try_llm(inputs, template) -> tuple[str, str]:
    try:
        candidate = llm.reword(inputs)
    except llm.LLMError:
        return template, TEMPLATE_SOURCE
    if numbers_ok(candidate, inputs):
        return candidate, LLM_SOURCE
    return template, TEMPLATE_SOURCE


def _cache_matches(cached, input_hash, inputs) -> bool:
    if not isinstance(cached, dict):
        return False
    if cached.get("source") != LLM_SOURCE or cached.get("input_hash") != input_hash:
        return False
    text = cached.get("text")
    return isinstance(text, str) and numbers_ok(text, inputs)


def _input_hash(inputs, model) -> str:
    canonical = json.dumps(inputs, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    payload = f"{canonical}|{model}|{llm.PROMPT_VERSION}"
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _read_weekly_total(data_dir, time_column) -> pd.DataFrame:
    columns = [time_column, "expected_revenue", "anomaly", FLAG_COLUMN]
    return _read_parquet(data_dir / WEEKLY_TOTAL_NAME, columns)


def _read_drivers(data_dir, time_column) -> pd.DataFrame:
    columns = [time_column, RANK_COLUMN, CONDITIONS_COLUMN, SHARE_COLUMN, *EFFECT_COLUMNS]
    return _read_parquet(data_dir / DRIVERS_NAME, columns)


def _read_parquet(path, columns) -> pd.DataFrame:
    if not path.is_file():
        raise FileNotFoundError(f"data file not found: {path.name}")
    try:
        return pd.read_parquet(path, columns=columns)
    except (KeyError, ValueError) as error:
        raise ValueError(f"missing required column: {error}") from error


def _top_drivers(drivers, time_column) -> dict:
    top = drivers.loc[drivers[RANK_COLUMN] == 1]
    return {pd.Timestamp(row[time_column]): row for _, row in top.iterrows()}


def _read_existing(path) -> dict:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError(f"existing {NARRATIVES_NAME} is not valid JSON") from error
    if not isinstance(data, dict):
        raise ValueError(f"existing {NARRATIVES_NAME} is not a JSON object")
    return data


def _write_narratives(data_dir, entries) -> Path:
    target = data_dir / NARRATIVES_NAME
    handle, temp_name = tempfile.mkstemp(dir=data_dir, prefix=f".{NARRATIVES_NAME}-", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(entries, stream, indent=2, sort_keys=True, ensure_ascii=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, target)
    except BaseException:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
        raise
    return target


def main(argv=None) -> None:
    """Run the narrative build from the command line."""
    args = sys.argv[1:] if argv is None else argv
    use_llm = False
    config_path = DEFAULT_CONFIG
    index = 0
    while index < len(args):
        if args[index] == "--llm":
            use_llm = True
        elif args[index] == "--config" and index + 1 < len(args):
            index += 1
            config_path = args[index]
        else:
            raise SystemExit("usage: python -m narrate.build [--llm] [--config config.yaml]")
        index += 1
    target = build(config_path, use_llm=use_llm)
    LOGGER.info("wrote %s", target)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    main()
