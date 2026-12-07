# Databricks notebook source
# Gold: aggregate Silver sales lines into full-week cells.

import re
import sys

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

spark = SparkSession.builder.getOrCreate()

# Set this to the path of this repository in your Databricks workspace.
REPO_ROOT = "/Workspace/Repos/<you>/whyengine"
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from pipeline.transforms import build_weekly_cells  # noqa: E402 - repo path set above

CATALOG = "workspace"
SCHEMA = "whyengine"
SOURCE_TABLE = "silver_sales"
TARGET_TABLE = "gold_weekly_cells"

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
TARGET = qualified(TARGET_TABLE)
print("Source:", SOURCE)
print("Target:", TARGET)

# COMMAND ----------

silver = spark.table(SOURCE)
cells, missing_weeks = build_weekly_cells(silver)

print("gold cells:", cells.count())
print("full weeks present:", cells.select("week_start").distinct().count())
print("missing full weeks:", len(missing_weeks))
for week in missing_weeks:
    print("  missing:", week)

cells.createOrReplaceTempView("gold_weekly_cells_view")
spark.sql(f"CREATE OR REPLACE TABLE {TARGET} AS SELECT * FROM gold_weekly_cells_view")  # noqa: S608
print("Gold written:", TARGET)

# COMMAND ----------

summary = cells.agg(
    F.count("*").alias("rows"),
    F.countDistinct("week_start").alias("weeks"),
    F.countDistinct("channel").alias("channels"),
    F.countDistinct("category").alias("categories"),
    F.countDistinct("state").alias("states"),
    F.min("week_start").alias("first_week"),
    F.max("week_start").alias("last_week"),
).first()
print("Summary")
print("  rows:", summary["rows"])
print("  weeks:", summary["weeks"])
print("  channels:", summary["channels"])
print("  categories:", summary["categories"])
print("  states:", summary["states"])
print("  first week_start:", summary["first_week"])
print("  last week_start:", summary["last_week"])

assert cells.count() == spark.table(TARGET).count(), "written row count differs"
assert (
    cells.select("week_start", "channel", "category", "state").distinct().count() == cells.count()
), "gold key is not unique"
assert cells.filter(F.dayofweek("week_start") != 2).count() == 0, "week_start not Monday"
bad_dimension = (
    F.col("channel").isNull()
    | (F.trim("channel") == "")
    | F.col("category").isNull()
    | (F.trim("category") == "")
    | F.col("state").isNull()
    | (F.trim("state") == "")
)
assert cells.filter(bad_dimension).count() == 0, "null or empty dimension"
assert cells.filter(F.col("units") <= 0).count() == 0, "non-positive units"
print("All Gold checks passed.")
