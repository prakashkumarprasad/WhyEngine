from datetime import date, timedelta
from decimal import Decimal

from pyspark.sql import DataFrame
from pyspark.sql import functions as F
from pyspark.sql.types import DateType, DecimalType, LongType

UNKNOWN = "UNKNOWN"
ZERO = Decimal("0.00")
WEEK_DAYS = 7
FULL_WEEK_DAYS = 6
GOLD_COLUMNS = ("week_start", "channel", "category", "state", "units", "revenue")

_FACT_COLUMNS = {
    "store": {
        "date": "ss_sold_date_sk",
        "item": "ss_item_sk",
        "address": "ss_addr_sk",
        "units": "ss_quantity",
        "revenue": "ss_ext_sales_price",
    },
    "web": {
        "date": "ws_sold_date_sk",
        "item": "ws_item_sk",
        "address": "ws_bill_addr_sk",
        "units": "ws_quantity",
        "revenue": "ws_ext_sales_price",
    },
    "catalog": {
        "date": "cs_sold_date_sk",
        "item": "cs_item_sk",
        "address": "cs_bill_addr_sk",
        "units": "cs_quantity",
        "revenue": "cs_ext_sales_price",
    },
}


def build_silver(
    store_sales: DataFrame,
    web_sales: DataFrame,
    catalog_sales: DataFrame,
    item: DataFrame,
    date_dim: DataFrame,
    customer_address: DataFrame,
) -> tuple[DataFrame, DataFrame]:
    """Return cleaned sales lines and a one-row drop/revenue report."""
    facts = (("store", store_sales), ("web", web_sales), ("catalog", catalog_sales))
    date_data = F.broadcast(date_dim.select("d_date_sk", "d_date"))
    item_data = F.broadcast(item.select("i_item_sk", "i_category"))
    address_data = F.broadcast(customer_address.select("ca_address_sk", "ca_state"))

    silver_parts = []
    report_parts = []
    for channel, fact in facts:
        prepared = _prepare_fact(fact, channel)
        joined = prepared.join(date_data, prepared["date_sk"] == date_data["d_date_sk"], "left")
        bad_date = F.col("d_date").isNull()
        bad_units = F.col("units").isNull() | (F.col("units") <= 0)
        bad_revenue = F.col("revenue").isNull() | (F.col("revenue") < 0)
        drop_date = bad_date
        drop_units = ~bad_date & bad_units
        drop_revenue = ~bad_date & ~bad_units & bad_revenue
        drop_any = drop_date | drop_units | drop_revenue

        zero = F.lit(ZERO).cast(DecimalType(18, 2))
        report_parts.append(
            joined.agg(
                F.count("*").alias("input_rows"),
                F.coalesce(F.sum(F.when(drop_date, 1).otherwise(0)), F.lit(0)).alias(
                    "dropped_rows_sale_date"
                ),
                F.coalesce(F.sum(F.when(drop_units, 1).otherwise(0)), F.lit(0)).alias(
                    "dropped_rows_units"
                ),
                F.coalesce(F.sum(F.when(drop_revenue, 1).otherwise(0)), F.lit(0)).alias(
                    "dropped_rows_revenue"
                ),
                F.coalesce(F.sum(F.when(drop_any, F.col("revenue"))), zero).alias(
                    "dropped_revenue"
                ),
                F.coalesce(F.sum(F.col("revenue")), zero).alias("input_revenue"),
            )
        )

        cleaned = (
            joined.filter(~drop_any)
            .join(item_data, F.col("item_sk") == item_data["i_item_sk"], "left")
            .join(address_data, F.col("addr_sk") == address_data["ca_address_sk"], "left")
            .withColumn("category", _clean_attribute("i_category"))
            .withColumn("state", _clean_attribute("ca_state"))
            .withColumn("week_start", F.date_trunc("week", F.col("d_date")).cast(DateType()))
            .select(
                F.col("d_date").cast(DateType()).alias("sale_date"),
                F.col("week_start"),
                F.col("channel"),
                F.col("category"),
                F.col("state"),
                F.col("units").cast(LongType()).alias("units"),
                F.col("revenue").cast(DecimalType(18, 2)).alias("revenue"),
            )
        )
        silver_parts.append(cleaned)

    silver = silver_parts[0]
    for part in silver_parts[1:]:
        silver = silver.unionByName(part)

    report = report_parts[0]
    for part in report_parts[1:]:
        report = report.unionByName(part)
    report = report.agg(
        F.sum("input_rows").alias("input_rows"),
        F.sum("dropped_rows_sale_date").alias("dropped_rows_sale_date"),
        F.sum("dropped_rows_units").alias("dropped_rows_units"),
        F.sum("dropped_rows_revenue").alias("dropped_rows_revenue"),
        F.sum("dropped_revenue").alias("dropped_revenue"),
        F.sum("input_revenue").alias("input_revenue"),
    ).withColumn(
        "dropped_rows_total",
        F.col("dropped_rows_sale_date")
        + F.col("dropped_rows_units")
        + F.col("dropped_rows_revenue"),
    )
    report = report.select(
        "input_rows",
        "dropped_rows_sale_date",
        "dropped_rows_units",
        "dropped_rows_revenue",
        "dropped_rows_total",
        "input_revenue",
        "dropped_revenue",
    )
    return silver, report


def build_weekly_cells(silver: DataFrame) -> tuple[DataFrame, list[date]]:
    """Aggregate Silver into full-week cells and list any missing full weeks."""
    bounds = silver.agg(
        F.min("sale_date").alias("min_date"),
        F.max("sale_date").alias("max_date"),
    ).first()
    min_date, max_date = bounds["min_date"], bounds["max_date"]
    if min_date is None:
        return _aggregate_cells(silver), []

    first_monday = _monday_on_or_after(min_date)
    last_week_start = _monday_on_or_before(max_date - timedelta(days=FULL_WEEK_DAYS))
    if last_week_start < first_monday:
        return _aggregate_cells(silver.filter(F.lit(False))), []

    kept = silver.filter(
        (F.col("week_start") >= F.lit(first_monday))
        & (F.date_add(F.col("week_start"), FULL_WEEK_DAYS) <= F.lit(max_date))
    )
    cells = _aggregate_cells(kept)
    present = {row["week_start"] for row in cells.select("week_start").distinct().collect()}
    missing = []
    week = first_monday
    while week <= last_week_start:
        if week not in present:
            missing.append(week)
        week += timedelta(days=WEEK_DAYS)
    return cells, missing


def _aggregate_cells(silver: DataFrame) -> DataFrame:
    return (
        silver.groupBy("week_start", "channel", "category", "state")
        .agg(
            F.sum("units").cast(LongType()).alias("units"),
            F.sum("revenue").cast(DecimalType(18, 2)).alias("revenue"),
        )
        .select(*GOLD_COLUMNS)
    )


def _monday_on_or_after(value: date) -> date:
    return value + timedelta(days=(-value.weekday()) % WEEK_DAYS)


def _monday_on_or_before(value: date) -> date:
    return value - timedelta(days=value.weekday())


def _prepare_fact(fact: DataFrame, channel: str) -> DataFrame:
    columns = _FACT_COLUMNS[channel]
    return fact.select(
        F.col(columns["date"]).alias("date_sk"),
        F.col(columns["item"]).alias("item_sk"),
        F.col(columns["address"]).alias("addr_sk"),
        F.col(columns["units"]).alias("units"),
        F.col(columns["revenue"]).alias("revenue"),
    ).withColumn("channel", F.lit(channel))


def _clean_attribute(column_name: str):
    value = F.col(column_name)
    return F.when(value.isNull() | (F.trim(value) == ""), UNKNOWN).otherwise(value)
