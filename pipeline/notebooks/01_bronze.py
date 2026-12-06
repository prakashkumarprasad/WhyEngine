# Databricks notebook source
# Bronze: copy only the columns Silver needs from the read-only sample catalog.

import re

from pyspark.sql import SparkSession

spark = SparkSession.builder.getOrCreate()

SOURCE_CATALOG = "samples"
SOURCE_SCHEMA = "tpcds_sf1"

# Set CATALOG to a catalog you own if "main" is not writable in your workspace.
CATALOG = "main"
SCHEMA = "whyengine"

_IDENTIFIER = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,62}$")


# Same rule as pipeline/sqlutil.py::safe_identifier, inlined so this notebook
# runs without adding the repo to sys.path.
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


SOURCE = f"{require_identifier(SOURCE_CATALOG)}.{require_identifier(SOURCE_SCHEMA)}"
TARGET = f"{require_identifier(CATALOG)}.{require_identifier(SCHEMA)}"

# target Bronze table -> (source table, columns Silver needs)
COLUMN_SETS = {
    "bronze_store_sales": (
        "store_sales",
        [
            "ss_sold_date_sk",
            "ss_item_sk",
            "ss_addr_sk",
            "ss_quantity",
            "ss_ext_sales_price",
        ],
    ),
    "bronze_web_sales": (
        "web_sales",
        [
            "ws_sold_date_sk",
            "ws_item_sk",
            "ws_bill_addr_sk",
            "ws_quantity",
            "ws_ext_sales_price",
        ],
    ),
    "bronze_catalog_sales": (
        "catalog_sales",
        [
            "cs_sold_date_sk",
            "cs_item_sk",
            "cs_bill_addr_sk",
            "cs_quantity",
            "cs_ext_sales_price",
        ],
    ),
    "bronze_item": ("item", ["i_item_sk", "i_category"]),
    "bronze_date_dim": ("date_dim", ["d_date_sk", "d_date"]),
    "bronze_customer_address": ("customer_address", ["ca_address_sk", "ca_state"]),
}

print("Source:", SOURCE)
print("Target:", TARGET)

# COMMAND ----------

spark.sql(f"CREATE SCHEMA IF NOT EXISTS {TARGET}")
print("Schema ready:", TARGET)

# COMMAND ----------

for target_table, (source_table, columns) in COLUMN_SETS.items():
    column_list = ", ".join(require_identifier(column) for column in columns)
    target_name = qualified(CATALOG, SCHEMA, target_table)
    source_name = qualified(SOURCE_CATALOG, SOURCE_SCHEMA, source_table)
    query = (
        f"CREATE OR REPLACE TABLE {target_name} "  # noqa: S608 - ids validated
        f"AS SELECT {column_list} FROM {source_name}"
    )
    spark.sql(query)
    print("Created", target_name)
