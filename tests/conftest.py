import importlib.util
import os

import pytest

SPARK_MARKER = "spark"
REQUIRE_SPARK_ENV = "WHYENGINE_REQUIRE_SPARK"


def _spark_installed():
    return importlib.util.find_spec("pyspark") is not None


def pytest_collection_modifyitems(config, items):
    """Keep Spark tests CI-only, but fail hard when CI asks for them."""
    if os.environ.get(REQUIRE_SPARK_ENV) == "1":
        if not _spark_installed():
            raise pytest.UsageError(
                "PySpark is required (WHYENGINE_REQUIRE_SPARK=1) but is not installed."
            )
        return

    selected = []
    deselected = []
    for item in items:
        if item.get_closest_marker(SPARK_MARKER):
            deselected.append(item)
        else:
            selected.append(item)
    if deselected:
        config.hook.pytest_deselected(items=deselected)
        items[:] = selected
        config._spark_deselected_count = len(deselected)


def pytest_terminal_summary(terminalreporter, config):
    count = getattr(config, "_spark_deselected_count", 0)
    if count:
        terminalreporter.write_sep(
            "-",
            f"{count} Spark tests deselected: they run only in CI (Linux, Java 17). "
            f"Set {REQUIRE_SPARK_ENV}=1 with PySpark installed to run them.",
        )
