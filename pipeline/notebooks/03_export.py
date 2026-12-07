# Databricks notebook source
# Export: write the Gold weekly cells to one zstd Parquet file in a Unity Catalog Volume.

import os
import re
import sys

from pyspark.sql import SparkSession

spark = SparkSession.builder.getOrCreate()

# Set this to the path of this repository in your Databricks workspace.
REPO_ROOT = "/Workspace/Repos/<you>/whyengine"
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from pipeline.export import to_export_frame, write_weekly_cells  # noqa: E402

CATALOG = "workspace"
SCHEMA = "whyengine"
SOURCE_TABLE = "gold_weekly_cells"
VOLUME_DIR = "/Volumes/workspace/whyengine/exports"
OUTPUT_PATH = os.path.join(VOLUME_DIR, "weekly_cells.parquet")

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")


# Same rule as pipeline/sqlutil.py::safe_identifier.
def require_identifier(name):
    if not isinstance(name, str) or not _IDENTIFIER.fullmatch(name):
        raise ValueError(f"invalid SQL identifier: {name!r}")
    return name


def qualified(table):
    return ".".join(
        [
            require_identifier(CATALOG),
            require_identifier(SCHEMA),
            require_identifier(table),
        ]
    )


SOURCE = qualified(SOURCE_TABLE)
print("Source:", SOURCE)
print("Output:", OUTPUT_PATH)

# COMMAND ----------

cells = spark.table(SOURCE)
frame = to_export_frame(cells)
write_weekly_cells(frame, OUTPUT_PATH)

print("rows:", len(frame))
print("columns:", list(frame.columns))
print("bytes:", os.path.getsize(OUTPUT_PATH))
print("written:", OUTPUT_PATH)
print("Download this file from Catalog Explorer into data/gold/weekly_cells.parquet")
