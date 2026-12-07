import json
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import pandas as pd
import pytest

SILVER_SCHEMA = (
    "sale_date date, week_start date, channel string, category string, "
    "state string, units bigint, revenue decimal(18,2)"
)

GOLD_SCHEMA = [
    ("week_start", "date"),
    ("channel", "string"),
    ("category", "string"),
    ("state", "string"),
    ("units", "bigint"),
    ("revenue", "decimal(18,2)"),
]

GOLD_COLUMNS = ["week_start", "channel", "category", "state", "units", "revenue"]

DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "gold"


@pytest.fixture(scope="session")
def spark():
    from pyspark.sql import SparkSession

    session = (
        SparkSession.builder.master("local[2]")
        .appName("whyengine-gold-tests")
        .config("spark.ui.enabled", "false")
        .config("spark.sql.shuffle.partitions", "1")
        .getOrCreate()
    )
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()


@pytest.fixture(scope="session")
def build_weekly_cells_fn():
    from pipeline.transforms import build_weekly_cells

    return build_weekly_cells


@pytest.fixture(scope="session")
def functions():
    from pyspark.sql import functions

    return functions


def _row(
    sale_date,
    week_start,
    units=1,
    revenue=Decimal("1.00"),
    channel="store",
    category="Books",
    state="TX",
):
    return (sale_date, week_start, channel, category, state, units, revenue)


def _frame(spark, rows):
    return spark.createDataFrame(list(rows), SILVER_SCHEMA)


def _assert_gold_schema(frame):
    actual = [(field.name, field.dataType.simpleString()) for field in frame.schema.fields]
    assert actual == GOLD_SCHEMA


def _weeks(frame):
    return {row["week_start"] for row in frame.select("week_start").distinct().collect()}


@pytest.mark.spark
def test_partial_first_week_is_dropped(spark, build_weekly_cells_fn):
    rows = [
        _row(date(2021, 1, 5), date(2021, 1, 4), units=2),
        _row(date(2021, 1, 11), date(2021, 1, 11), units=3),
        _row(date(2021, 1, 17), date(2021, 1, 11), units=4),
    ]
    cells, missing = build_weekly_cells_fn(_frame(spark, rows))
    assert _weeks(cells) == {date(2021, 1, 11)}
    assert missing == []


@pytest.mark.spark
def test_partial_last_week_is_dropped(spark, build_weekly_cells_fn):
    rows = [
        _row(date(2021, 1, 4), date(2021, 1, 4), units=2),
        _row(date(2021, 1, 10), date(2021, 1, 4), units=3),
        _row(date(2021, 1, 12), date(2021, 1, 11), units=4),
    ]
    cells, missing = build_weekly_cells_fn(_frame(spark, rows))
    assert _weeks(cells) == {date(2021, 1, 4)}
    assert missing == []


@pytest.mark.spark
def test_monday_to_sunday_keeps_everything(spark, build_weekly_cells_fn):
    start = date(2021, 1, 4)
    rows = [_row(start + timedelta(days=offset), start) for offset in range(7)]
    cells, missing = build_weekly_cells_fn(_frame(spark, rows))
    assert cells.count() == 1
    assert cells.first()["units"] == 7
    assert _weeks(cells) == {start}
    assert missing == []


@pytest.mark.spark
def test_single_full_week_works(spark, build_weekly_cells_fn):
    rows = [
        _row(date(2021, 1, 4), date(2021, 1, 4), units=2),
        _row(date(2021, 1, 10), date(2021, 1, 4), units=3),
    ]
    cells, missing = build_weekly_cells_fn(_frame(spark, rows))
    assert cells.count() == 1
    assert cells.first()["units"] == 5
    assert missing == []


@pytest.mark.spark
def test_fewer_than_seven_days_returns_empty(spark, build_weekly_cells_fn):
    start = date(2021, 1, 4)
    rows = [_row(start + timedelta(days=offset), start) for offset in range(6)]
    cells, missing = build_weekly_cells_fn(_frame(spark, rows))
    assert cells.count() == 0
    _assert_gold_schema(cells)
    assert missing == []


@pytest.mark.spark
def test_duplicate_lines_aggregate_into_one_cell(spark, build_weekly_cells_fn):
    rows = [
        _row(date(2021, 1, 4), date(2021, 1, 4), units=2, revenue=Decimal("2.00")),
        _row(date(2021, 1, 5), date(2021, 1, 4), units=3, revenue=Decimal("3.00")),
        _row(
            date(2021, 1, 10),
            date(2021, 1, 4),
            units=5,
            revenue=Decimal("5.00"),
            category="Music",
        ),
    ]
    cells, _ = build_weekly_cells_fn(_frame(spark, rows))
    books = cells.filter(cells["category"] == "Books").first()
    assert books["units"] == 5
    assert books["revenue"] == Decimal("5.00")
    assert cells.count() == 2


@pytest.mark.spark
def test_empty_silver_returns_empty_with_exact_schema(spark, build_weekly_cells_fn):
    cells, missing = build_weekly_cells_fn(_frame(spark, []))
    assert cells.count() == 0
    _assert_gold_schema(cells)
    assert missing == []


@pytest.mark.spark
def test_totals_reconcile_with_silver_for_kept_weeks(spark, build_weekly_cells_fn, functions):
    rows = [
        _row(date(2021, 1, 4), date(2021, 1, 4), units=2, revenue=Decimal("2.00")),
        _row(date(2021, 1, 10), date(2021, 1, 4), units=3, revenue=Decimal("3.00")),
        _row(date(2021, 1, 12), date(2021, 1, 11), units=7, revenue=Decimal("7.00")),
    ]
    silver = _frame(spark, rows)
    cells, _ = build_weekly_cells_fn(silver)
    output_weeks = [row["week_start"] for row in cells.select("week_start").distinct().collect()]
    kept = silver.filter(functions.col("week_start").isin(output_weeks))
    silver_units, silver_revenue = kept.agg(
        functions.sum("units"), functions.sum("revenue")
    ).first()
    gold_units, gold_revenue = cells.agg(functions.sum("units"), functions.sum("revenue")).first()
    assert gold_units == silver_units == 5
    assert gold_revenue == silver_revenue == Decimal("5.00")


@pytest.mark.spark
def test_key_is_unique_and_week_starts_on_monday(spark, build_weekly_cells_fn, functions):
    rows = [
        _row(date(2021, 1, 4), date(2021, 1, 4), channel="store"),
        _row(date(2021, 1, 4), date(2021, 1, 4), channel="web"),
        _row(date(2021, 1, 10), date(2021, 1, 4), channel="store", state="CA"),
        _row(date(2021, 1, 10), date(2021, 1, 4), channel="store", state="CA"),
    ]
    cells, _ = build_weekly_cells_fn(_frame(spark, rows))
    keys = cells.select("week_start", "channel", "category", "state").distinct().count()
    assert keys == cells.count()
    assert cells.filter(functions.dayofweek("week_start") != 2).count() == 0


@pytest.mark.spark
def test_dimensions_have_no_null_or_empty_values(spark, build_weekly_cells_fn, functions):
    rows = [
        _row(date(2021, 1, 4), date(2021, 1, 4), category="UNKNOWN", state="UNKNOWN"),
        _row(date(2021, 1, 10), date(2021, 1, 4), category="Books", state="TX"),
    ]
    cells, _ = build_weekly_cells_fn(_frame(spark, rows))
    for column in ("channel", "category", "state"):
        bad = cells.filter(functions.col(column).isNull() | (functions.trim(column) == ""))
        assert bad.count() == 0


@pytest.mark.spark
def test_units_are_positive(spark, build_weekly_cells_fn, functions):
    rows = [
        _row(date(2021, 1, 4), date(2021, 1, 4), units=2),
        _row(date(2021, 1, 10), date(2021, 1, 4), units=3),
    ]
    cells, _ = build_weekly_cells_fn(_frame(spark, rows))
    assert cells.filter(functions.col("units") <= 0).count() == 0


@pytest.mark.spark
def test_missing_weeks_are_reported_not_filled(spark, build_weekly_cells_fn):
    rows = [
        _row(date(2021, 1, 4), date(2021, 1, 4)),
        _row(date(2021, 1, 25), date(2021, 1, 25)),
        _row(date(2021, 1, 31), date(2021, 1, 25)),
    ]
    cells, missing = build_weekly_cells_fn(_frame(spark, rows))
    assert _weeks(cells) == {date(2021, 1, 4), date(2021, 1, 25)}
    assert missing == [date(2021, 1, 11), date(2021, 1, 18)]
    assert cells.count() == 2


@pytest.mark.spark
def test_output_schema_matches_contract(spark, build_weekly_cells_fn):
    rows = [
        _row(date(2021, 1, 4), date(2021, 1, 4)),
        _row(date(2021, 1, 10), date(2021, 1, 4)),
    ]
    cells, _ = build_weekly_cells_fn(_frame(spark, rows))
    _assert_gold_schema(cells)


def test_row_guard_rejects_one_million_rows():
    from pipeline.export import require_exportable

    require_exportable(999_999)
    with pytest.raises(ValueError):
        require_exportable(1_000_000)
    with pytest.raises(ValueError):
        require_exportable(1_000_001)


def test_parquet_round_trip_keeps_columns_and_dtypes(tmp_path):
    from pipeline.export import write_weekly_cells

    frame = pd.DataFrame(
        {
            "week_start": [date(2021, 1, 4), date(2021, 1, 11)],
            "channel": ["store", "web"],
            "category": ["Books", "Music"],
            "state": ["TX", "CA"],
            "units": pd.Series([1, 2], dtype="int64"),
            "revenue": pd.Series([1.5, 2.5], dtype="float64"),
        }
    )
    target = tmp_path / "weekly_cells.parquet"
    write_weekly_cells(frame, target)

    result = pd.read_parquet(target)
    assert list(result.columns) == GOLD_COLUMNS
    assert result["units"].dtype == "int64"
    assert result["revenue"].dtype == "float64"
    assert result["week_start"].map(type).eq(date).all()
    for column in ("channel", "category", "state"):
        assert pd.api.types.is_string_dtype(result[column])


def test_export_ignores_unserializable_dataframe_attrs(tmp_path):
    from pipeline.export import write_weekly_cells

    class PlanMetrics:
        pass

    frame = pd.DataFrame(
        {
            "week_start": [date(2021, 1, 4)],
            "channel": ["store"],
            "category": ["Books"],
            "state": ["TX"],
            "units": pd.Series([1], dtype="int64"),
            "revenue": pd.Series([1.5], dtype="float64"),
        }
    )
    frame.attrs["plan_metrics"] = PlanMetrics()
    target = tmp_path / "weekly_cells.parquet"

    write_weekly_cells(frame, target)

    assert target.is_file()


def test_export_falls_back_when_to_pandas_raises_plan_metrics():
    from pipeline.export import to_export_frame

    class FakeRow:
        def __init__(self, values):
            self._values = values

        def asDict(self):
            return self._values

    class FakeCells:
        columns = GOLD_COLUMNS

        def __init__(self, rows):
            self._rows = rows

        def count(self):
            return len(self._rows)

        def toPandas(self):
            raise TypeError("Object of type PlanMetrics is not JSON serializable")

        def collect(self):
            return self._rows

    rows = [
        FakeRow(
            {
                "week_start": date(2021, 1, 4),
                "channel": "store",
                "category": "Books",
                "state": "TX",
                "units": 1,
                "revenue": 1.5,
            }
        )
    ]

    result = to_export_frame(FakeCells(rows))

    assert list(result.columns) == GOLD_COLUMNS
    assert result["units"].dtype == "int64"
    assert result["revenue"].dtype == "float64"


def test_export_reraises_other_type_errors():
    from pipeline.export import to_export_frame

    class FakeCells:
        def count(self):
            return 1

        def toPandas(self):
            raise TypeError("not a plan metrics error")

    with pytest.raises(TypeError, match="not a plan metrics error"):
        to_export_frame(FakeCells())


@pytest.mark.data
def test_committed_weekly_cells_match_contract_and_manifest():
    from scripts.make_manifest import MANIFEST_NAME, verify_manifest

    path = DATA_DIR / "weekly_cells.parquet"
    assert path.is_file()
    verify_manifest(DATA_DIR)

    frame = pd.read_parquet(path)
    assert list(frame.columns) == GOLD_COLUMNS
    assert frame["units"].dtype == "int64"
    assert frame["revenue"].dtype == "float64"
    assert frame["week_start"].map(date.weekday).eq(0).all()
    keys = ["week_start", "channel", "category", "state"]
    assert not frame.duplicated(keys).any()
    assert frame["units"].gt(0).all()
    for column in ("channel", "category", "state"):
        assert frame[column].notna().all()
        assert frame[column].astype(str).str.len().gt(0).all()

    manifest = json.loads((DATA_DIR / MANIFEST_NAME).read_text(encoding="utf-8"))
    entry = manifest["weekly_cells.parquet"]
    assert entry["rows"] == len(frame)
    assert entry["bytes"] == path.stat().st_size
