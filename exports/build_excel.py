import os
import tempfile
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from engine.config import REPO_ROOT, load_config
from engine.run import DRIVERS_NAME, FLAG_COLUMN, WEEKLY_TOTAL_NAME
from exports.export_csv import sanitize_text

DEFAULT_CONFIG = REPO_ROOT / "config" / "retail.yaml"
DEFAULT_OUTPUT = Path(__file__).resolve().parent / "WhyEngine_Revenue_Bridge.xlsx"
TOTAL_COLUMNS = (
    "week_start",
    "revenue",
    "units",
    "baseline_revenue",
    "ratio",
    "growth_g",
    "expected_revenue",
    "anomaly",
    "z_score",
    "is_flagged",
)
DRIVER_COLUMNS = (
    "week_start",
    "rank",
    "conditions",
    "channel",
    "category",
    "state",
    "excess",
    "share_of_anomaly",
    "expected_value",
    "actual_value",
    "price_effect",
    "volume_effect",
    "mix_effect",
    "new_lost_effect",
)
FLAGGED_LIST_COLUMN = 12


def write_workbook(weekly_total: pd.DataFrame, drivers: pd.DataFrame, path) -> Path:
    """Write the bridge workbook atomically."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)

    workbook = Workbook()
    readme = workbook.active
    readme.title = "README"
    layout = _write_data(workbook.create_sheet("Data"), weekly_total, drivers)
    _write_bridge(workbook.create_sheet("Bridge"), layout, weekly_total)
    _write_readme(readme, layout)

    handle, temp_name = tempfile.mkstemp(
        dir=target.parent, prefix=f".{target.name}-", suffix=".xlsx"
    )
    os.close(handle)
    try:
        workbook.save(temp_name)
        os.replace(temp_name, target)
    except BaseException:
        _remove(temp_name)
        raise
    return target


def _write_data(sheet, weekly_total: pd.DataFrame, drivers: pd.DataFrame) -> dict:
    weekly = weekly_total[list(TOTAL_COLUMNS)]
    drivers = drivers[list(DRIVER_COLUMNS)]

    _write_table(sheet, 1, "Weekly totals", weekly)
    driver_title = len(weekly) + 4
    _write_table(sheet, driver_title, "Drivers", drivers)

    flagged = weekly.loc[weekly[FLAG_COLUMN]]
    sheet.cell(1, FLAGGED_LIST_COLUMN, "Flagged weeks")
    _bold(sheet.cell(1, FLAGGED_LIST_COLUMN))
    for offset, week in enumerate(flagged[WEEK_NAME]):
        sheet.cell(2 + offset, FLAGGED_LIST_COLUMN, _cell_value(week))

    driver_first = driver_title + 2
    return {
        "weekly_count": len(weekly),
        "driver_count": len(drivers),
        "flagged_count": len(flagged),
        "has_flagged": not flagged.empty,
        "driver_first": driver_first,
        "driver_last": max(driver_first, driver_title + 1 + len(drivers)),
    }


def _write_table(sheet, title_row: int, title: str, frame: pd.DataFrame) -> None:
    sheet.cell(title_row, 1, title)
    _bold(sheet.cell(title_row, 1))
    header_row = title_row + 1
    for column, name in enumerate(frame.columns, start=1):
        sheet.cell(header_row, column, name)
        _bold(sheet.cell(header_row, column))
    for row_offset, record in enumerate(frame.itertuples(index=False), start=header_row + 1):
        for column, value in enumerate(record, start=1):
            sheet.cell(row_offset, column, _cell_value(value))


def _write_bridge(sheet, layout: dict, weekly_total: pd.DataFrame) -> None:
    sheet["A1"] = "Revenue bridge"
    _bold(sheet["A1"])
    if not layout["has_flagged"]:
        sheet["A2"] = "No flagged weeks; nothing to bridge."
        return

    weeks = weekly_total.loc[weekly_total[FLAG_COLUMN], WEEK_NAME]
    selected = pd.Timestamp(weeks.max()).strftime("%Y-%m-%d")
    sheet["A2"] = "Selected flagged week"
    sheet["B2"] = selected

    list_letter = get_column_letter(FLAGGED_LIST_COLUMN)
    validation = DataValidation(
        type="list",
        formula1=(f"Data!${list_letter}$2:${list_letter}${1 + layout['flagged_count']}"),
        allow_blank=False,
    )
    sheet.add_data_validation(validation)
    validation.add("B2")

    weekly_count = layout["weekly_count"]
    last_week_row = 2 + weekly_count
    driver_first = layout["driver_first"]
    driver_last = layout["driver_last"]

    def week_range(column: str) -> str:
        return f"Data!${column}$3:${column}${last_week_row}"

    def driver_range(column: str) -> str:
        return f"Data!${column}${driver_first}:${column}${driver_last}"

    rows = (
        (
            "Expected total",
            f"=INDEX({week_range(EXPECTED_COLUMN)},MATCH($B$2,{week_range(WEEK_COLUMN)},0))",
        ),
        (
            "Driver 1 effect",
            f"=SUMIFS({driver_range(EXCESS_COLUMN)},{driver_range(WEEK_COLUMN)},$B$2,"
            f"{driver_range(RANK_COLUMN)},1)",
        ),
        ("All other cells", "=B8-B5-B6"),
        (
            "Actual total",
            f"=INDEX({week_range(REVENUE_COLUMN)},MATCH($B$2,{week_range(WEEK_COLUMN)},0))",
        ),
        ("Check (must be 0)", "=B5+B6+B7-B8"),
    )
    for row, (label, formula) in enumerate(rows, start=5):
        sheet.cell(row, 1, label)
        sheet.cell(row, 2, formula)

    sheet["A11"] = "Driver 1 split"
    _bold(sheet["A11"])
    split = (
        ("Price", PRICE_COLUMN),
        ("Volume", VOLUME_COLUMN),
        ("Mix", MIX_COLUMN),
        ("New/lost", NEW_LOST_COLUMN),
    )
    for row, (label, column) in enumerate(split, start=12):
        sheet.cell(row, 1, label)
        sheet.cell(
            row,
            2,
            f"=SUMIFS({driver_range(column)},{driver_range(WEEK_COLUMN)},$B$2,"
            f"{driver_range(RANK_COLUMN)},1)",
        )
    sheet["A16"] = "Split total"
    sheet["B16"] = "=SUM(B12:B15)"
    sheet["A17"] = "Split check (must match Driver 1)"
    sheet["B17"] = "=B16-B6"

    sheet["A18"] = "All drivers (ranks can overlap; only Driver 1 is bridged)"
    for column, name in enumerate(("week_start", "rank", "conditions", "excess"), start=1):
        sheet.cell(19, column, name)
        _bold(sheet.cell(19, column))
    for offset in range(layout["driver_count"]):
        data_row = driver_first + offset
        table_row = 20 + offset
        for column, source in enumerate(
            (WEEK_COLUMN, RANK_COLUMN, CONDITIONS_COLUMN, EXCESS_COLUMN), start=1
        ):
            sheet.cell(table_row, column, f"=Data!${source}${data_row}")

    for row in (*range(5, 10), *range(12, 18)):
        sheet.cell(row, 2).number_format = "#,##0.00"

    _write_chart(sheet)


def _write_chart(sheet) -> None:
    sheet["D3"] = "Bridge step"
    sheet["E3"] = "Base"
    sheet["F3"] = "Amount"
    steps = (
        ("Expected", 0, "=B5"),
        ("Driver 1", "=MIN(B5,B5+B6)", "=ABS(B6)"),
        ("All other", "=MIN(B5+B6,B8)", "=ABS(B7)"),
        ("Actual", 0, "=B8"),
    )
    for row, (label, base, amount) in enumerate(steps, start=4):
        sheet.cell(row, 4, label)
        sheet.cell(row, 5, base)
        sheet.cell(row, 6, amount)

    chart = BarChart()
    chart.type = "col"
    chart.grouping = "stacked"
    chart.overlap = 100
    chart.title = "Revenue bridge"
    chart.legend = None
    chart.height = 8
    chart.width = 14

    data = Reference(sheet, min_col=5, min_row=3, max_col=6, max_row=7)
    categories = Reference(sheet, min_col=4, min_row=4, max_row=7)
    chart.add_data(data, titles_from_data=True)
    chart.set_categories(categories)
    chart.series[0].graphicalProperties = GraphicalProperties(noFill=True)
    chart.series[1].graphicalProperties = GraphicalProperties(solidFill="0072B2")
    sheet.add_chart(chart, "H9")


def _write_readme(sheet, layout: dict) -> None:
    sheet["A1"] = "WhyEngine revenue bridge"
    _bold(sheet["A1"])
    sheet["A2"] = "Synthetic benchmark data."
    sheet["A3"] = "Pick a flagged week from the dropdown in Bridge!B2."
    sheet["A4"] = "Only Driver 1 is bridged; lower-ranked drivers can overlap it."
    sheet["A5"] = "Bridge cells are formulas: INDEX, MATCH and SUMIFS. No macros or links."
    if not layout["has_flagged"]:
        sheet["A6"] = "No flagged weeks; nothing to bridge."


def _bold(cell) -> None:
    cell.font = Font(bold=True)


def _cell_value(value):
    if value is None:
        return None
    if isinstance(value, pd.Timestamp):
        return value.strftime("%Y-%m-%d")
    if pd.isna(value):
        return None
    if hasattr(value, "item"):
        value = value.item()
    return sanitize_text(value)


def _remove(path) -> None:
    if os.path.exists(path):
        os.unlink(path)


def _column(name: str, columns: tuple[str, ...]) -> str:
    return get_column_letter(columns.index(name) + 1)


WEEK_NAME = "week_start"
WEEK_COLUMN = _column("week_start", TOTAL_COLUMNS)
REVENUE_COLUMN = _column("revenue", TOTAL_COLUMNS)
EXPECTED_COLUMN = _column("expected_revenue", TOTAL_COLUMNS)
RANK_COLUMN = _column("rank", DRIVER_COLUMNS)
CONDITIONS_COLUMN = _column("conditions", DRIVER_COLUMNS)
EXCESS_COLUMN = _column("excess", DRIVER_COLUMNS)
PRICE_COLUMN = _column("price_effect", DRIVER_COLUMNS)
VOLUME_COLUMN = _column("volume_effect", DRIVER_COLUMNS)
MIX_COLUMN = _column("mix_effect", DRIVER_COLUMNS)
NEW_LOST_COLUMN = _column("new_lost_effect", DRIVER_COLUMNS)


def main() -> None:
    config = load_config(DEFAULT_CONFIG)
    data_dir = config.data_file().parent
    weekly_total = pd.read_parquet(data_dir / WEEKLY_TOTAL_NAME)
    drivers = pd.read_parquet(data_dir / DRIVERS_NAME)
    print("Wrote", write_workbook(weekly_total, drivers, DEFAULT_OUTPUT))


if __name__ == "__main__":
    main()
