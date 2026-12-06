from datetime import date
from decimal import Decimal

import pytest

pytestmark = pytest.mark.spark

FACT_SCHEMAS = {
    "store": (
        "ss_sold_date_sk int, ss_item_sk int, ss_addr_sk int, "
        "ss_quantity int, ss_ext_sales_price decimal(7,2)"
    ),
    "web": (
        "ws_sold_date_sk int, ws_item_sk int, ws_bill_addr_sk int, "
        "ws_quantity int, ws_ext_sales_price decimal(7,2)"
    ),
    "catalog": (
        "cs_sold_date_sk int, cs_item_sk int, cs_bill_addr_sk int, "
        "cs_quantity int, cs_ext_sales_price decimal(7,2)"
    ),
}

DATE_SCHEMA = "d_date_sk int, d_date date"
ITEM_SCHEMA = "i_item_sk int, i_category string"
ADDRESS_SCHEMA = "ca_address_sk int, ca_state string"

EXPECTED_SCHEMA = [
    ("sale_date", "date"),
    ("week_start", "date"),
    ("channel", "string"),
    ("category", "string"),
    ("state", "string"),
    ("units", "bigint"),
    ("revenue", "decimal(18,2)"),
]

VALID_DATE = (1, date(2021, 1, 4))
VALID_ITEM = (10, "Books")
VALID_ADDRESS = (100, "TX")
VALID_STORE_ROW = (1, 10, 100, 2, Decimal("20.00"))


@pytest.fixture(scope="session")
def spark():
    from pyspark.sql import SparkSession

    session = (
        SparkSession.builder.master("local[2]")
        .appName("whyengine-silver-tests")
        .config("spark.ui.enabled", "false")
        .config("spark.sql.shuffle.partitions", "1")
        .config("spark.sql.broadcastTimeout", "60")
        .getOrCreate()
    )
    session.sparkContext.setLogLevel("ERROR")
    yield session
    session.stop()


@pytest.fixture(scope="session")
def build_silver_fn():
    from pipeline.transforms import build_silver

    return build_silver


@pytest.fixture(scope="session")
def functions():
    from pyspark.sql import functions

    return functions


def _frame(spark, rows, schema):
    return spark.createDataFrame(list(rows), schema)


def _run(
    spark,
    build_silver_fn,
    store=(),
    web=(),
    catalog=(),
    dates=(),
    items=(),
    addresses=(),
):
    return build_silver_fn(
        _frame(spark, store, FACT_SCHEMAS["store"]),
        _frame(spark, web, FACT_SCHEMAS["web"]),
        _frame(spark, catalog, FACT_SCHEMAS["catalog"]),
        _frame(spark, items, ITEM_SCHEMA),
        _frame(spark, dates, DATE_SCHEMA),
        _frame(spark, addresses, ADDRESS_SCHEMA),
    )


def _valid_run(spark, build_silver_fn, store=(VALID_STORE_ROW,), items=(VALID_ITEM,)):
    return _run(
        spark,
        build_silver_fn,
        store=store,
        dates=(VALID_DATE,),
        items=items,
        addresses=(VALID_ADDRESS,),
    )


def _assert_contract_schema(frame):
    actual = [(field.name, field.dataType.simpleString()) for field in frame.schema.fields]
    assert actual == EXPECTED_SCHEMA


def test_null_date_key_is_dropped(spark, build_silver_fn):
    silver, report = _run(
        spark,
        build_silver_fn,
        store=[(None, 10, 100, 2, Decimal("20.00"))],
        dates=[VALID_DATE],
        items=[VALID_ITEM],
        addresses=[VALID_ADDRESS],
    )
    assert silver.count() == 0
    assert report.first()["dropped_rows_sale_date"] == 1


def test_unmatched_date_key_is_dropped(spark, build_silver_fn):
    silver, report = _run(
        spark,
        build_silver_fn,
        store=[(99, 10, 100, 2, Decimal("20.00"))],
        dates=[VALID_DATE],
        items=[VALID_ITEM],
        addresses=[VALID_ADDRESS],
    )
    assert silver.count() == 0
    assert report.first()["dropped_rows_sale_date"] == 1


def test_null_item_key_becomes_unknown(spark, build_silver_fn):
    silver, _ = _valid_run(spark, build_silver_fn, store=[(1, None, 100, 1, Decimal("1.00"))])
    assert silver.first()["category"] == "UNKNOWN"


def test_unmatched_item_key_becomes_unknown(spark, build_silver_fn):
    silver, _ = _valid_run(spark, build_silver_fn, store=[(1, 99, 100, 1, Decimal("1.00"))])
    assert silver.first()["category"] == "UNKNOWN"


def test_null_address_key_becomes_unknown(spark, build_silver_fn):
    silver, _ = _valid_run(spark, build_silver_fn, store=[(1, 10, None, 1, Decimal("1.00"))])
    assert silver.first()["state"] == "UNKNOWN"


def test_unmatched_address_key_becomes_unknown(spark, build_silver_fn):
    silver, _ = _valid_run(spark, build_silver_fn, store=[(1, 10, 99, 1, Decimal("1.00"))])
    assert silver.first()["state"] == "UNKNOWN"


def test_null_category_becomes_unknown(spark, build_silver_fn):
    silver, _ = _valid_run(spark, build_silver_fn, items=[(10, None)])
    assert silver.first()["category"] == "UNKNOWN"


def test_empty_category_becomes_unknown(spark, build_silver_fn):
    silver, _ = _valid_run(spark, build_silver_fn, items=[(10, "")])
    assert silver.first()["category"] == "UNKNOWN"


def test_null_state_becomes_unknown(spark, build_silver_fn):
    silver, _ = _run(
        spark,
        build_silver_fn,
        store=[VALID_STORE_ROW],
        dates=[VALID_DATE],
        items=[VALID_ITEM],
        addresses=[(100, None)],
    )
    assert silver.first()["state"] == "UNKNOWN"


def test_empty_state_becomes_unknown(spark, build_silver_fn):
    silver, _ = _run(
        spark,
        build_silver_fn,
        store=[VALID_STORE_ROW],
        dates=[VALID_DATE],
        items=[VALID_ITEM],
        addresses=[(100, "")],
    )
    assert silver.first()["state"] == "UNKNOWN"


def test_quantity_zero_is_dropped(spark, build_silver_fn):
    silver, report = _valid_run(spark, build_silver_fn, store=[(1, 10, 100, 0, Decimal("1.00"))])
    assert silver.count() == 0
    assert report.first()["dropped_rows_units"] == 1


def test_quantity_negative_is_dropped(spark, build_silver_fn):
    silver, report = _valid_run(spark, build_silver_fn, store=[(1, 10, 100, -1, Decimal("1.00"))])
    assert silver.count() == 0
    assert report.first()["dropped_rows_units"] == 1


def test_quantity_null_is_dropped(spark, build_silver_fn):
    silver, report = _valid_run(spark, build_silver_fn, store=[(1, 10, 100, None, Decimal("1.00"))])
    assert silver.count() == 0
    assert report.first()["dropped_rows_units"] == 1


def test_revenue_null_is_dropped(spark, build_silver_fn):
    silver, report = _valid_run(spark, build_silver_fn, store=[(1, 10, 100, 1, None)])
    assert silver.count() == 0
    assert report.first()["dropped_rows_revenue"] == 1


def test_revenue_negative_is_dropped(spark, build_silver_fn):
    silver, report = _valid_run(spark, build_silver_fn, store=[(1, 10, 100, 1, Decimal("-1.00"))])
    assert silver.count() == 0
    assert report.first()["dropped_rows_revenue"] == 1


def test_revenue_zero_is_kept(spark, build_silver_fn):
    silver, _ = _valid_run(spark, build_silver_fn, store=[(1, 10, 100, 1, Decimal("0.00"))])
    assert silver.count() == 1
    assert silver.first()["revenue"] == Decimal("0.00")


def test_sunday_and_next_monday_fall_in_different_weeks(spark, build_silver_fn):
    silver, _ = _run(
        spark,
        build_silver_fn,
        store=[(1, 10, 100, 1, Decimal("1.00")), (2, 10, 100, 1, Decimal("1.00"))],
        dates=[(1, date(2021, 1, 3)), (2, date(2021, 1, 4))],
        items=[VALID_ITEM],
        addresses=[VALID_ADDRESS],
    )
    weeks = {row["sale_date"]: row["week_start"] for row in silver.collect()}
    assert weeks[date(2021, 1, 3)] == date(2020, 12, 28)
    assert weeks[date(2021, 1, 4)] == date(2021, 1, 4)


def test_year_boundary_dates_fall_in_same_week(spark, build_silver_fn):
    silver, _ = _run(
        spark,
        build_silver_fn,
        store=[(1, 10, 100, 1, Decimal("1.00")), (2, 10, 100, 1, Decimal("1.00"))],
        dates=[(1, date(2020, 12, 31)), (2, date(2021, 1, 1))],
        items=[VALID_ITEM],
        addresses=[VALID_ADDRESS],
    )
    assert {row["week_start"] for row in silver.collect()} == {date(2020, 12, 28)}


def test_leap_day_week_starts_on_monday(spark, build_silver_fn):
    silver, _ = _run(
        spark,
        build_silver_fn,
        store=[(1, 10, 100, 1, Decimal("1.00"))],
        dates=[(1, date(2020, 2, 29))],
        items=[VALID_ITEM],
        addresses=[VALID_ADDRESS],
    )
    assert silver.first()["week_start"] == date(2020, 2, 24)


def test_duplicate_dimension_key_multiplies_rows(spark, build_silver_fn):
    # This documents the risk the checks notebook catches with a uniqueness assertion.
    silver, _ = _valid_run(spark, build_silver_fn, items=[(10, "Books"), (10, "Music")])
    assert silver.count() == 2


def test_join_keeps_row_count_with_unique_dimensions(spark, build_silver_fn):
    store = [
        (1, 10, 100, 1, Decimal("1.00")),
        (1, 10, 100, 2, Decimal("2.00")),
        (1, 10, 100, 3, Decimal("3.00")),
    ]
    silver, report = _valid_run(spark, build_silver_fn, store=store)
    assert silver.count() == 3
    assert report.first()["input_rows"] == 3


def test_one_row_per_channel_gives_three_channel_labels(spark, build_silver_fn):
    silver, _ = _run(
        spark,
        build_silver_fn,
        store=[VALID_STORE_ROW],
        web=[(1, 10, 100, 1, Decimal("5.00"))],
        catalog=[(1, 10, 100, 1, Decimal("6.00"))],
        dates=[VALID_DATE],
        items=[VALID_ITEM],
        addresses=[VALID_ADDRESS],
    )
    assert {row["channel"] for row in silver.collect()} == {"store", "web", "catalog"}


def test_empty_input_returns_empty_with_exact_schema(spark, build_silver_fn):
    silver, report = _run(spark, build_silver_fn)
    assert silver.count() == 0
    _assert_contract_schema(silver)
    row = report.first()
    assert row["input_rows"] == 0
    assert row["dropped_rows_total"] == 0
    assert row["input_revenue"] == Decimal("0.00")
    assert row["dropped_revenue"] == Decimal("0.00")


def test_output_columns_and_types_match_contract(spark, build_silver_fn):
    silver, _ = _valid_run(spark, build_silver_fn)
    _assert_contract_schema(silver)


def test_drop_counts_by_reason(spark, build_silver_fn):
    store = [
        (None, 10, 100, 1, Decimal("1.00")),
        (99, 10, 100, 1, Decimal("1.00")),
        (1, 10, 100, 0, Decimal("1.00")),
        (1, 10, 100, -2, Decimal("1.00")),
        (1, 10, 100, 1, Decimal("-1.00")),
        (1, 10, 100, 1, Decimal("2.00")),
    ]
    silver, report = _valid_run(spark, build_silver_fn, store=store)
    row = report.first()
    assert row["input_rows"] == 6
    assert row["dropped_rows_sale_date"] == 2
    assert row["dropped_rows_units"] == 2
    assert row["dropped_rows_revenue"] == 1
    assert row["dropped_rows_total"] == 5
    assert silver.count() == 1


def test_reconciliation_holds_exactly(spark, build_silver_fn, functions):
    store = [
        (1, 10, 100, 2, Decimal("20.00")),
        (1, 10, 100, 1, Decimal("-5.00")),
        (99, 10, 100, 1, Decimal("7.00")),
        (1, 10, 100, 0, Decimal("4.00")),
    ]
    silver, report = _valid_run(spark, build_silver_fn, store=store)
    row = report.first()
    output_revenue = silver.agg(
        functions.coalesce(
            functions.sum("revenue"),
            functions.lit(0).cast("decimal(18,2)"),
        )
    ).first()[0]
    output_rows = silver.count()
    assert row["input_revenue"] == output_revenue + row["dropped_revenue"]
    assert row["input_rows"] == output_rows + row["dropped_rows_total"]


def test_explain_shows_broadcast_hash_join(spark, build_silver_fn):
    silver, _ = _valid_run(spark, build_silver_fn)
    plan = silver._jdf.queryExecution().executedPlan().toString()
    assert "BroadcastHashJoin" in plan
