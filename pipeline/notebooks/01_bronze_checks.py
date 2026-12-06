# Databricks notebook source
# Bronze checks: row counts, exact columns and dimension key uniqueness.

import re

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

spark = SparkSession.builder.getOrCreate()

SOURCE_CATALOG = "samples"
SOURCE_SCHEMA = "tpcds_sf1"

# Must match 01_bronze.py.
CATALOG = "workspace"
SCHEMA = "whyengine"

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")


def require_identifier(name):
    if not isinstance(name, str) or not _IDENTIFIER.fullmatch(name):
        raise ValueError(f"invalid SQL identifier: {name!r}")
    return name


def qualified(catalog, schema, table):
    return ".".join(
        [
            require_identifier(catalog),
            require_identifier(schema),
            require_identifier(table),
        ]
    )


EXPECTED_COLUMNS = {
    "bronze_store_sales": [
        "ss_sold_date_sk",
        "ss_item_sk",
        "ss_addr_sk",
        "ss_quantity",
        "ss_ext_sales_price",
    ],
    "bronze_web_sales": [
        "ws_sold_date_sk",
        "ws_item_sk",
        "ws_bill_addr_sk",
        "ws_quantity",
        "ws_ext_sales_price",
    ],
    "bronze_catalog_sales": [
        "cs_sold_date_sk",
        "cs_item_sk",
        "cs_bill_addr_sk",
        "cs_quantity",
        "cs_ext_sales_price",
    ],
    "bronze_item": ["i_item_sk", "i_category"],
    "bronze_date_dim": ["d_date_sk", "d_date"],
    "bronze_customer_address": ["ca_address_sk", "ca_state"],
}

SOURCE_TABLES = {
    "bronze_store_sales": "store_sales",
    "bronze_web_sales": "web_sales",
    "bronze_catalog_sales": "catalog_sales",
    "bronze_item": "item",
    "bronze_date_dim": "date_dim",
    "bronze_customer_address": "customer_address",
}

DIMENSION_KEYS = {
    "bronze_item": "i_item_sk",
    "bronze_date_dim": "d_date_sk",
    "bronze_customer_address": "ca_address_sk",
}

print("Checking Bronze against", f"{SOURCE_CATALOG}.{SOURCE_SCHEMA}")

# COMMAND ----------

for target_table, expected_columns in EXPECTED_COLUMNS.items():
    target = spark.table(qualified(CATALOG, SCHEMA, target_table))
    source = spark.table(qualified(SOURCE_CATALOG, SOURCE_SCHEMA, SOURCE_TABLES[target_table]))
    assert target.columns == expected_columns, (target_table, target.columns)
    target_rows = target.count()
    source_rows = source.count()
    assert target_rows == source_rows, (target_table, target_rows, source_rows)
    print(f"OK {target_table}: {target_rows} rows, columns match source")

# COMMAND ----------

for target_table, key in DIMENSION_KEYS.items():
    frame = spark.table(qualified(CATALOG, SCHEMA, target_table))
    row_count, distinct_keys = frame.agg(
        F.count("*").alias("row_count"),
        F.countDistinct(require_identifier(key)).alias("distinct_keys"),
    ).first()
    assert row_count == distinct_keys, (target_table, row_count, distinct_keys)
    print(f"OK {target_table}: key {key} unique ({row_count} rows)")
