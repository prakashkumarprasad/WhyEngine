import hashlib
import json
from datetime import date

import pandas as pd
import pytest

from scripts.make_manifest import (
    MANIFEST_NAME,
    main,
    sha256_file,
    verify_manifest,
    write_manifest,
)


def _write_parquet(path, row_count=2):
    frame = pd.DataFrame(
        {
            "week_start": [date(2021, 1, 4)] * row_count,
            "channel": ["store"] * row_count,
            "category": ["Books"] * row_count,
            "state": ["TX"] * row_count,
            "units": pd.Series([1] * row_count, dtype="int64"),
            "revenue": pd.Series([1.5] * row_count, dtype="float64"),
        }
    )
    frame.to_parquet(path, engine="pyarrow", compression="zstd", index=False)


def _load_manifest(data_dir):
    return json.loads((data_dir / MANIFEST_NAME).read_text(encoding="utf-8"))


def test_manifest_matches_untouched_file(tmp_path):
    data_file = tmp_path / "weekly_cells.parquet"
    _write_parquet(data_file, row_count=2)

    write_manifest(tmp_path)

    entry = _load_manifest(tmp_path)["weekly_cells.parquet"]
    assert entry["sha256"] == hashlib.sha256(data_file.read_bytes()).hexdigest()
    assert entry["sha256"] == sha256_file(data_file)
    assert entry["rows"] == 2
    assert entry["bytes"] == data_file.stat().st_size
    verify_manifest(tmp_path)


def test_manifest_fails_after_one_byte_changes(tmp_path):
    data_file = tmp_path / "weekly_cells.parquet"
    _write_parquet(data_file)
    write_manifest(tmp_path)

    content = bytearray(data_file.read_bytes())
    content[-1] ^= 0xFF
    data_file.write_bytes(content)

    with pytest.raises(ValueError, match="hash"):
        verify_manifest(tmp_path)


def test_manifest_fails_if_file_is_missing(tmp_path):
    data_file = tmp_path / "weekly_cells.parquet"
    _write_parquet(data_file)
    write_manifest(tmp_path)
    data_file.unlink()

    with pytest.raises(ValueError, match="missing"):
        verify_manifest(tmp_path)


def test_manifest_ignores_itself(tmp_path):
    _write_parquet(tmp_path / "weekly_cells.parquet")
    write_manifest(tmp_path)

    assert MANIFEST_NAME not in _load_manifest(tmp_path)


def test_manifest_ignores_hidden_files(tmp_path):
    _write_parquet(tmp_path / "weekly_cells.parquet")
    (tmp_path / ".gitkeep").write_text("", encoding="utf-8")
    write_manifest(tmp_path)

    assert ".gitkeep" not in _load_manifest(tmp_path)


def test_manifest_includes_json_with_null_rows(tmp_path):
    _write_parquet(tmp_path / "weekly_cells.parquet")
    validation = tmp_path / "validation.json"
    validation.write_text('{"seeds": [1]}', encoding="utf-8")

    write_manifest(tmp_path)

    manifest = _load_manifest(tmp_path)
    assert manifest["validation.json"]["rows"] is None
    assert manifest["validation.json"]["bytes"] == validation.stat().st_size
    assert manifest["validation.json"]["sha256"] == sha256_file(validation)
    verify_manifest(tmp_path)


def test_manifest_detects_changed_json(tmp_path):
    _write_parquet(tmp_path / "weekly_cells.parquet")
    validation = tmp_path / "validation.json"
    validation.write_text('{"seeds": [1]}', encoding="utf-8")
    write_manifest(tmp_path)

    validation.write_text('{"seeds": [1, 2]}', encoding="utf-8")

    with pytest.raises(ValueError, match="size|hash"):
        verify_manifest(tmp_path)


def test_manifest_fails_on_size_mismatch(tmp_path):
    data_file = tmp_path / "weekly_cells.parquet"
    _write_parquet(data_file)
    write_manifest(tmp_path)
    data_file.write_bytes(data_file.read_bytes() + b"x")

    with pytest.raises(ValueError, match="size"):
        verify_manifest(tmp_path)


def test_manifest_fails_on_row_count_mismatch(tmp_path):
    data_file = tmp_path / "weekly_cells.parquet"
    _write_parquet(data_file)
    write_manifest(tmp_path)
    manifest_path = tmp_path / MANIFEST_NAME
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["weekly_cells.parquet"]["rows"] += 1
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

    with pytest.raises(ValueError, match="row count"):
        verify_manifest(tmp_path)


def test_write_manifest_cleans_temp_file_on_failure(tmp_path, monkeypatch):
    import scripts.make_manifest as make_manifest

    _write_parquet(tmp_path / "weekly_cells.parquet")

    def fail_replace(source, target):
        raise OSError("replace failed")

    monkeypatch.setattr(make_manifest.os, "replace", fail_replace)

    with pytest.raises(OSError, match="replace failed"):
        make_manifest.write_manifest(tmp_path)
    assert not list(tmp_path.glob(".manifest-*.tmp"))


def test_main_writes_manifest(tmp_path):
    _write_parquet(tmp_path / "weekly_cells.parquet")

    main(tmp_path)

    assert (tmp_path / MANIFEST_NAME).is_file()
