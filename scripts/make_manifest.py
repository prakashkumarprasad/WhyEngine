import csv
import hashlib
import json
import os
import tempfile
from pathlib import Path

import pyarrow.parquet as pq

MANIFEST_NAME = "MANIFEST.json"
CHUNK_SIZE = 1024 * 1024
DATA_SUFFIXES = (".parquet", ".json", ".csv")
DEFAULT_DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "gold"


def sha256_file(path: Path) -> str:
    """Return the hex SHA-256 of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(CHUNK_SIZE), b""):
            digest.update(chunk)
    return digest.hexdigest()


def parquet_rows(path: Path) -> int:
    """Return the row count from the Parquet footer."""
    return pq.read_metadata(path).num_rows


def csv_rows(path: Path) -> int:
    """Return the number of data rows in a CSV file, excluding the header."""
    with path.open("r", encoding="utf-8", newline="") as stream:
        reader = csv.reader(stream)
        rows = sum(1 for _ in reader)
    return max(rows - 1, 0)


def file_rows(path: Path) -> int | None:
    """Return the row count for a supported file, or None when unknown."""
    if path.suffix == ".parquet":
        return parquet_rows(path)
    if path.suffix == ".csv":
        return csv_rows(path)
    return None


def data_files(data_dir: Path) -> list[Path]:
    """Return the data files, skipping hidden files and the manifest itself."""
    return sorted(
        path
        for path in data_dir.iterdir()
        if path.is_file()
        and path.suffix in DATA_SUFFIXES
        and not path.name.startswith(".")
        and path.name != MANIFEST_NAME
    )


def build_manifest(data_dir: Path) -> dict:
    """Return one manifest entry per data file (rows is null for JSON files)."""
    return {path.name: _entry(path) for path in data_files(data_dir)}


def _entry(path: Path) -> dict:
    return {
        "sha256": sha256_file(path),
        "rows": file_rows(path),
        "bytes": path.stat().st_size,
    }


def write_manifest(data_dir: Path) -> Path:
    """Write MANIFEST.json atomically and return its path."""
    manifest = build_manifest(data_dir)
    target = data_dir / MANIFEST_NAME
    handle, temp_name = tempfile.mkstemp(dir=data_dir, prefix=".manifest-", suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(manifest, stream, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp_name, target)
    except BaseException:
        if os.path.exists(temp_name):
            os.unlink(temp_name)
        raise
    return target


def verify_manifest(data_dir: Path) -> None:
    """Raise ValueError when a data file is missing or does not match."""
    manifest = json.loads((data_dir / MANIFEST_NAME).read_text(encoding="utf-8"))
    for name, entry in manifest.items():
        path = data_dir / name
        if not path.is_file():
            raise ValueError(f"missing data file: {name}")
        if path.stat().st_size != entry["bytes"]:
            raise ValueError(f"size mismatch for {name}")
        if sha256_file(path) != entry["sha256"]:
            raise ValueError(f"hash mismatch for {name}")
        if entry.get("rows") is not None and file_rows(path) != entry["rows"]:
            raise ValueError(f"row count mismatch for {name}")


def main(data_dir: Path = DEFAULT_DATA_DIR) -> None:
    target = write_manifest(data_dir)
    print("Wrote", target)


if __name__ == "__main__":
    main()
