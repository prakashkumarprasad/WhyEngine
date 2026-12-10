import os
import tempfile
from datetime import date, datetime
from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.styles import Alignment, Font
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
DRIVER_KEY_COLUMN = 18
MONEY_COLUMNS = frozenset(
    {
        "revenue",
        "baseline_revenue",
        "expected_revenue",
        "anomaly",
        "excess",
        "expected_value",
        "actual_value",
        "price_effect",
        "volume_effect",
        "mix_effect",
        "new_lost_effect",
    }
)
DECIMAL_COLUMNS = frozenset({"ratio", "growth_g", "share_of_anomaly"})
DATA_WIDTHS = {
    "A": 14,
    "B": 16,
    "C": 34,
    "D": 16,
    "E": 10,
    "F": 10,
    "G": 16,
    "H": 16,
    "I": 10,
    "J": 10,
    "K": 20,
    "L": 18,
    "M": 18,
    "N": 18,
    "R": 18,
}
BRIDGE_WIDTHS = {"A": 38, "B": 40, "C": 18, "D": 24, "E": 14, "F": 14, "G": 14, "H": 14, "I": 14}
UP_COLOUR = "1170AA"
DOWN_COLOUR = "FC7D0B"
BASE_COLOUR = "FFFFFF"
TOTAL_COLOUR = "595959"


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
    _wrap(sheet.cell(1, FLAGGED_LIST_COLUMN))
    for offset, week in enumerate(flagged[WEEK_NAME]):
        cell = sheet.cell(2 + offset, FLAGGED_LIST_COLUMN, _cell_value(week))
        cell.number_format = "yyyy-mm-dd"
        _wrap(cell)

    driver_title = len(weekly) + 4
    _write_table(sheet, driver_title, "Drivers", drivers)
    key_header = sheet.cell(driver_title + 1, DRIVER_KEY_COLUMN, "Week|rank key")
    _bold(key_header)
    _wrap(key_header)
    for offset, record in enumerate(drivers.itertuples(index=False), start=driver_title + 2):
        key_cell = sheet.cell(
            offset,
            DRIVER_KEY_COLUMN,
            sanitize_text(f"{pd.Timestamp(record.week_start):%Y-%m-%d}|{record.rank}"),
        )
        _wrap(key_cell)

    _set_widths(sheet, DATA_WIDTHS)
    driver_first = driver_title + 2
    return {
        "weekly_count": len(weekly),
        "driver_count": len(drivers),
        "flagged_count": len(flagged),
        "has_flagged": not flagged.empty,
        "driver_first": driver_first,
        "driver_last": max(driver_first, driver_title + 1 + len(drivers)),
        "driver_key_column": DRIVER_KEY_COLUMN,
    }


def _write_table(sheet, title_row: int, title: str, frame: pd.DataFrame) -> None:
    title_cell = sheet.cell(title_row, 1, title)
    _bold(title_cell)
    _wrap(title_cell)
    header_row = title_row + 1
    for column, name in enumerate(frame.columns, start=1):
        header = sheet.cell(header_row, column, name)
        _bold(header)
        _wrap(header)
    number_formats = [_number_format(name) for name in frame.columns]
    for row_offset, record in enumerate(frame.itertuples(index=False), start=header_row + 1):
        for column, value in enumerate(record, start=1):
            cell = sheet.cell(row_offset, column, _cell_value(value))
            _wrap(cell)
            number_format = number_formats[column - 1]
            if number_format is not None:
                cell.number_format = number_format


def _write_bridge(sheet, layout: dict, weekly_total: pd.DataFrame) -> None:
    _set_widths(sheet, BRIDGE_WIDTHS)
    sheet["A1"] = "Revenue bridge"
    _bold(sheet["A1"])
    if not layout["has_flagged"]:
        sheet["A2"] = "No flagged weeks; nothing to bridge."
        _wrap_used_range(sheet)
        return

    weeks = weekly_total.loc[weekly_total[FLAG_COLUMN], WEEK_NAME]
    selected = pd.Timestamp(weeks.max()).date()
    sheet["A2"] = "Selected flagged week"
    sheet["B2"] = selected
    sheet["B2"].number_format = "yyyy-mm-dd"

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

    sheet["A3"] = "Status"
    _bold(sheet["A3"])
    sheet["B3"] = f'=IF(IFERROR(MATCH($B$2,{week_range(WEEK_COLUMN)},0),0)>0,"OK","WEEK NOT FOUND")'

    rows = (
        (
            "Expected total",
            f'=IF($B$3<>"OK","WEEK NOT FOUND",INDEX({week_range(EXPECTED_COLUMN)},'
            f"MATCH($B$2,{week_range(WEEK_COLUMN)},0)))",
        ),
        (
            "Driver 1 effect",
            f'=IF($B$3<>"OK","WEEK NOT FOUND",SUMIFS({driver_range(EXCESS_COLUMN)},'
            f"{driver_range(WEEK_COLUMN)},$B$2,{driver_range(RANK_COLUMN)},1))",
        ),
        ("All other cells", '=IF($B$3<>"OK","WEEK NOT FOUND",B8-B5-B6)'),
        (
            "Actual total",
            f'=IF($B$3<>"OK","WEEK NOT FOUND",INDEX({week_range(REVENUE_COLUMN)},'
            f"MATCH($B$2,{week_range(WEEK_COLUMN)},0)))",
        ),
        ("Check (must be 0)", '=IF($B$3<>"OK","WEEK NOT FOUND",B5+B6+B7-B8)'),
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
            f'=IF($B$3<>"OK","WEEK NOT FOUND",SUMIFS({driver_range(column)},'
            f"{driver_range(WEEK_COLUMN)},$B$2,{driver_range(RANK_COLUMN)},1))",
        )
    sheet["A16"] = "Split total"
    sheet["B16"] = '=IF($B$3<>"OK","WEEK NOT FOUND",SUM(B12:B15))'
    sheet["A17"] = "Split check (must match Driver 1)"
    sheet["B17"] = '=IF($B$3<>"OK","WEEK NOT FOUND",B16-B6)'

    sheet["A18"] = "All drivers for the selected week (ranks can overlap; only Driver 1 is bridged)"
    for column, name in enumerate(("rank", "conditions", "excess"), start=1):
        header = sheet.cell(19, column, name)
        _bold(header)
        _wrap(header)
    key_letter = get_column_letter(DRIVER_KEY_COLUMN)
    key_range = f"Data!${key_letter}${driver_first}:${key_letter}${driver_last}"
    for offset in range(3):
        rank = offset + 1
        table_row = 20 + offset
        match_key = f'TEXT($B$2,"yyyy-mm-dd")&"|"&{rank}'
        sheet.cell(
            table_row,
            1,
            f'=IFERROR(INDEX(Data!$B${driver_first}:$B${driver_last},MATCH({match_key},{key_range},0)),"")',
        )
        sheet.cell(
            table_row,
            2,
            f'=IFERROR(INDEX(Data!$C${driver_first}:$C${driver_last},MATCH({match_key},{key_range},0)),"")',
        )
        excess_cell = sheet.cell(
            table_row,
            3,
            f'=IFERROR(INDEX(Data!$G${driver_first}:$G${driver_last},MATCH({match_key},{key_range},0)),"")',
        )
        excess_cell.number_format = "#,##0.00"

    for row in (*range(5, 10), *range(12, 18)):
        sheet.cell(row, 2).number_format = "#,##0.00"

    _write_chart(sheet)
    _wrap_used_range(sheet)


def _write_chart(sheet) -> None:
    sheet["D3"] = "Bridge step"
    sheet["E3"] = "Base"
    sheet["F3"] = "Driver up"
    sheet["G3"] = "Driver down"
    sheet["H3"] = "Totals up"
    sheet["I3"] = "Totals down"
    steps = (
        ("Expected", 0, 0, 0, '=IF($B$3<>"OK",0,MAX(B5,0))', '=IF($B$3<>"OK",0,MAX(-B5,0))'),
        (
            "Driver 1",
            '=IF($B$3<>"OK",0,MIN(B5,B5+B6))',
            '=IF($B$3<>"OK",0,MAX(B6,0))',
            '=IF($B$3<>"OK",0,MAX(-B6,0))',
            0,
            0,
        ),
        (
            "All other",
            '=IF($B$3<>"OK",0,MIN(B5+B6,B8))',
            '=IF($B$3<>"OK",0,MAX(B7,0))',
            '=IF($B$3<>"OK",0,MAX(-B7,0))',
            0,
            0,
        ),
        ("Actual", 0, 0, 0, '=IF($B$3<>"OK",0,MAX(B8,0))', '=IF($B$3<>"OK",0,MAX(-B8,0))'),
    )
    for row, (label, base, driver_up, driver_down, total_up, total_down) in enumerate(
        steps, start=4
    ):
        sheet.cell(row, 4, label)
        sheet.cell(row, 5, base)
        sheet.cell(row, 6, driver_up)
        sheet.cell(row, 7, driver_down)
        sheet.cell(row, 8, total_up)
        sheet.cell(row, 9, total_down)
        for column in (5, 6, 7, 8, 9):
            sheet.cell(row, column).number_format = "#,##0.00"

    chart = BarChart()
    chart.type = "col"
    chart.grouping = "stacked"
    chart.overlap = 100
    chart.title = "Revenue bridge"
    chart.legend = None
    chart.height = 8
    chart.width = 14

    data = Reference(sheet, min_col=5, min_row=3, max_col=9, max_row=7)
    categories = Reference(sheet, min_col=4, min_row=4, max_row=7)
    chart.add_data(data, titles_from_data=True)
    chart.set_categories(categories)

    base = GraphicalProperties(solidFill=BASE_COLOUR)
    base.line.noFill = True
    chart.series[0].graphicalProperties = base
    chart.series[1].graphicalProperties = GraphicalProperties(solidFill=UP_COLOUR)
    chart.series[2].graphicalProperties = GraphicalProperties(solidFill=DOWN_COLOUR)
    chart.series[3].graphicalProperties = GraphicalProperties(solidFill=TOTAL_COLOUR)
    chart.series[4].graphicalProperties = GraphicalProperties(solidFill=TOTAL_COLOUR)
    chart.y_axis.numFmt = "#,##0"
    sheet.add_chart(chart, "I9")


def _write_readme(sheet, layout: dict) -> None:
    sheet["A1"] = "WhyEngine revenue bridge"
    _bold(sheet["A1"])
    sheet["A2"] = "Synthetic benchmark data."
    sheet["A3"] = "Pick a flagged week in Bridge!B2; B3 shows OK or WEEK NOT FOUND."
    sheet["A4"] = "Only Driver 1 is bridged; lower-ranked drivers can overlap it."
    sheet["A5"] = "Bridge cells are formulas: INDEX, MATCH and SUMIFS. No macros or links."
    if not layout["has_flagged"]:
        sheet["A6"] = "No flagged weeks; nothing to bridge."


def _bold(cell) -> None:
    cell.font = Font(bold=True)


def _wrap(cell) -> None:
    cell.alignment = Alignment(wrap_text=True, vertical="top")


def _wrap_used_range(sheet) -> None:
    for row in sheet.iter_rows():
        for cell in row:
            _wrap(cell)


def _set_widths(sheet, widths: dict[str, int]) -> None:
    for column, width in widths.items():
        sheet.column_dimensions[column].width = width


def _number_format(name: str) -> str | None:
    if name == WEEK_NAME:
        return "yyyy-mm-dd"
    if name in MONEY_COLUMNS:
        return "#,##0.00"
    if name in ("units", "rank"):
        return "#,##0"
    if name in DECIMAL_COLUMNS:
        return "0.000"
    if name == "z_score":
        return "#,##0.00"
    return None


def _cell_value(value):
    if value is None:
        return None
    if isinstance(value, pd.Timestamp):
        return value.date()
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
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
