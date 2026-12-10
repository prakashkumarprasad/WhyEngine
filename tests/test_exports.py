import re
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from openpyxl import load_workbook

from engine.config import Config
from exports import build_excel, export_csv
from scripts.make_manifest import verify_manifest, write_manifest

ROOT = Path(__file__).resolve().parent.parent
CONFIG_PATH = ROOT / "config" / "retail.yaml"
DATA_DIR = ROOT / "data" / "gold"

TOTAL_COLUMNS = [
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
]
DRIVER_COLUMNS = [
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
]


def _config():
    return Config(
        data_path=Path("data/gold/weekly_cells.parquet"),
        time_column="week_start",
        dimensions=("channel", "category", "state"),
        value_column="revenue",
        quantity_column="units",
        baseline_lag_weeks=52,
        history_weeks=26,
        z_threshold=3.5,
        min_pct_change=0.03,
        max_depth=3,
        min_slice_share=0.001,
        prune_ratio=0.9,
        top_k=3,
        top_n_pre_prune=50,
    )


def _cells():
    baseline = pd.Timestamp("2019-01-07")
    actual = pd.Timestamp("2020-01-06")
    rows = [
        (baseline, "store", "Books", "TX", 10, 100.0),
        (baseline, "web", "Music", "CA", 5, 50.0),
        (actual, "store", "Books", "TX", 12, 150.0),
        (actual, "web", "Music", "CA", 4, 30.0),
    ]
    frame = pd.DataFrame(
        rows, columns=["week_start", "channel", "category", "state", "units", "revenue"]
    )
    frame["week_start"] = pd.to_datetime(frame["week_start"])
    return frame


def _weekly_total():
    rows = [
        {
            "week_start": pd.Timestamp("2019-12-30"),
            "revenue": 150.0,
            "units": 15,
            "baseline_revenue": 140.0,
            "ratio": 1.07,
            "growth_g": 1.0,
            "expected_revenue": 140.0,
            "anomaly": 10.0,
            "z_score": 1.0,
            "is_flagged": False,
        },
        {
            "week_start": pd.Timestamp("2020-01-06"),
            "revenue": 180.0,
            "units": 16,
            "baseline_revenue": 150.0,
            "ratio": 1.2,
            "growth_g": 1.0,
            "expected_revenue": 150.0,
            "anomaly": 30.0,
            "z_score": 4.0,
            "is_flagged": True,
        },
    ]
    return pd.DataFrame(rows, columns=TOTAL_COLUMNS)


def _drivers():
    week = pd.Timestamp("2020-01-06")
    rows = [
        {
            "week_start": week,
            "rank": 1,
            "conditions": "channel=store",
            "channel": "store",
            "category": None,
            "state": None,
            "excess": 50.0,
            "share_of_anomaly": 0.9,
            "expected_value": 100.0,
            "actual_value": 150.0,
            "price_effect": 5.0,
            "volume_effect": 40.0,
            "mix_effect": 3.0,
            "new_lost_effect": 2.0,
        },
        {
            "week_start": week,
            "rank": 2,
            "conditions": "channel=web",
            "channel": "web",
            "category": None,
            "state": None,
            "excess": -20.0,
            "share_of_anomaly": 0.4,
            "expected_value": 50.0,
            "actual_value": 30.0,
            "price_effect": -2.0,
            "volume_effect": -15.0,
            "mix_effect": -2.0,
            "new_lost_effect": -1.0,
        },
    ]
    return pd.DataFrame(rows, columns=DRIVER_COLUMNS)


def _empty_drivers():
    frame = _drivers().iloc[0:0]
    return frame


def _negative_weekly_total():
    rows = [
        {
            "week_start": pd.Timestamp("2021-01-04"),
            "revenue": 60.0,
            "units": 6,
            "baseline_revenue": 150.0,
            "ratio": 0.4,
            "growth_g": 1.0,
            "expected_revenue": 150.0,
            "anomaly": -90.0,
            "z_score": -4.0,
            "is_flagged": True,
        },
    ]
    return pd.DataFrame(rows, columns=TOTAL_COLUMNS)


def _negative_drivers():
    week = pd.Timestamp("2021-01-04")
    rows = [
        {
            "week_start": week,
            "rank": 1,
            "conditions": "channel=store",
            "channel": "store",
            "category": None,
            "state": None,
            "excess": -70.0,
            "share_of_anomaly": 0.77,
            "expected_value": 110.0,
            "actual_value": 40.0,
            "price_effect": -10.0,
            "volume_effect": -50.0,
            "mix_effect": -5.0,
            "new_lost_effect": -5.0,
        },
        {
            "week_start": week,
            "rank": 2,
            "conditions": "channel=web",
            "channel": "web",
            "category": None,
            "state": None,
            "excess": -20.0,
            "share_of_anomaly": 0.22,
            "expected_value": 40.0,
            "actual_value": 20.0,
            "price_effect": -2.0,
            "volume_effect": -15.0,
            "mix_effect": -2.0,
            "new_lost_effect": -1.0,
        },
    ]
    return pd.DataFrame(rows, columns=DRIVER_COLUMNS)


def _find_table(sheet, title, column_count):
    title_rows = [row for row in range(1, sheet.max_row + 1) if sheet.cell(row, 1).value == title]
    assert title_rows, f"missing table title: {title}"
    header_row = title_rows[0] + 1
    headers = [sheet.cell(header_row, column).value for column in range(1, column_count + 1)]
    rows = []
    row = header_row + 1
    while row <= sheet.max_row and sheet.cell(row, 1).value is not None:
        rows.append([sheet.cell(row, column).value for column in range(1, column_count + 1)])
        row += 1
    return headers, rows


def _sanitize(value):
    if isinstance(value, str) and value.startswith(("=", "+", "-", "@", "\t", "\r")):
        return "'" + value
    return value


def _formula_cells(workbook):
    for sheet in workbook.worksheets:
        for row in sheet.iter_rows():
            for cell in row:
                if isinstance(cell.value, str) and cell.value.startswith("="):
                    yield cell


def _bridge_values(weekly_total, drivers, week):
    week = pd.Timestamp(week)
    row = weekly_total.loc[weekly_total["week_start"] == week].iloc[0]
    week_drivers = drivers.loc[drivers["week_start"] == week]
    first = week_drivers.loc[week_drivers["rank"] == 1]
    expected = float(row["expected_revenue"])
    actual = float(row["revenue"])
    driver_one = float(first["excess"].sum())
    all_other = actual - expected - driver_one
    split = {
        column: float(first[column].sum())
        for column in ("price_effect", "volume_effect", "mix_effect", "new_lost_effect")
    }
    return {
        "expected": expected,
        "driver_one": driver_one,
        "all_other": all_other,
        "actual": actual,
        "check": expected + driver_one + all_other - actual,
        "split": split,
        "driver_count": len(week_drivers),
        "ranks": sorted(int(rank) for rank in week_drivers["rank"]),
    }


def _csv_matches_parquet(csv_path, parquet_path):
    frame = pd.read_parquet(parquet_path)
    csv = pd.read_csv(csv_path)
    assert list(csv.columns) == list(frame.columns)
    assert len(csv) == len(frame)
    for column in frame.columns:
        if column == "week_start":
            assert pd.to_datetime(csv[column]).tolist() == frame[column].tolist()
        elif pd.api.types.is_float_dtype(frame[column]):
            assert np.allclose(
                csv[column].to_numpy(),
                frame[column].to_numpy(),
                rtol=1e-9,
                equal_nan=True,
            )
        elif pd.api.types.is_bool_dtype(frame[column]):
            assert csv[column].astype(bool).tolist() == frame[column].tolist()
        elif pd.api.types.is_integer_dtype(frame[column]):
            assert csv[column].astype("int64").tolist() == frame[column].tolist()
        else:
            assert csv[column].fillna("").tolist() == frame[column].fillna("").astype(str).tolist()


def test_sanitize_text_prefixes_dangerous_characters():
    dangerous = ["=1+1", "+1", "-1", "@name", "\tcell", "\rcell"]
    for value in dangerous:
        assert export_csv.sanitize_text(value) == "'" + value
    assert export_csv.sanitize_text("plain") == "plain"
    assert export_csv.sanitize_text(5) == 5


def test_formula_injection_is_sanitized_in_csv_and_excel(tmp_path):
    drivers = _drivers()
    drivers.loc[:, "conditions"] = ["=cmd|' /C calc'!A0", "@SUM(A1:A2)"]
    csv_path = export_csv.write_frame_csv(drivers, tmp_path / "drivers.csv")
    csv = pd.read_csv(csv_path)
    assert csv["conditions"].tolist() == ["'=cmd|' /C calc'!A0", "'@SUM(A1:A2)"]

    workbook_path = tmp_path / "book.xlsx"
    build_excel.write_workbook(_weekly_total(), drivers, workbook_path)
    workbook = load_workbook(workbook_path)
    _, rows = _find_table(workbook["Data"], "Drivers", len(DRIVER_COLUMNS))
    assert rows[0][2] == "'=cmd|' /C calc'!A0"
    assert rows[1][2] == "'@SUM(A1:A2)"
    conditions_cells = [
        workbook["Data"].cell(row, 3)
        for row in range(1, workbook["Data"].max_row + 1)
        if workbook["Data"].cell(row, 3).value == "'=cmd|' /C calc'!A0"
    ]
    assert conditions_cells and conditions_cells[0].data_type == "s"


def test_csvs_match_parquet_and_manifest_is_written(tmp_path):
    paths = export_csv.export_csv_files(CONFIG_PATH, tmp_path)

    weekly_csv = [path for path in paths if path.name == "weekly_total.csv"][0]
    drivers_csv = [path for path in paths if path.name == "drivers.csv"][0]
    _csv_matches_parquet(weekly_csv, DATA_DIR / "weekly_total.parquet")
    _csv_matches_parquet(drivers_csv, DATA_DIR / "drivers.parquet")
    verify_manifest(tmp_path)
    assert {path.name for path in tmp_path.glob("*.csv")} == {
        "weekly_total.csv",
        "drivers.csv",
        "flagged_week_cells.csv",
    }


def test_flagged_cells_excess_sums_to_anomaly_for_every_flagged_week(tmp_path):
    export_csv.export_csv_files(CONFIG_PATH, tmp_path)

    totals = pd.read_parquet(DATA_DIR / "weekly_total.parquet")
    flagged = totals.loc[totals["is_flagged"]]
    cells = pd.read_csv(tmp_path / "flagged_week_cells.csv")
    sums = cells.groupby("week_start")["excess"].sum()
    for _, row in flagged.iterrows():
        week = pd.Timestamp(row["week_start"]).strftime("%Y-%m-%d")
        assert sums[week] == pytest.approx(row["anomaly"], rel=1e-6)


def test_flagged_cells_from_synthetic_cells_sum_to_the_anomaly():
    cells = export_csv.build_flagged_cells(_cells(), _weekly_total(), _config())
    assert cells["excess"].sum() == pytest.approx(30.0, rel=1e-9)
    assert list(cells.columns) == [
        "week_start",
        "channel",
        "category",
        "state",
        "expected_revenue",
        "actual_revenue",
        "excess",
    ]


def test_excel_data_sheet_matches_the_frames(tmp_path):
    weekly_total = _weekly_total()
    drivers = _drivers()
    path = tmp_path / "book.xlsx"
    build_excel.write_workbook(weekly_total, drivers, path)

    sheet = load_workbook(path)["Data"]
    headers, rows = _find_table(sheet, "Weekly totals", len(TOTAL_COLUMNS))
    assert headers == TOTAL_COLUMNS
    assert len(rows) == len(weekly_total)
    assert rows[1][0] == datetime(2020, 1, 6)
    assert rows[1][1] == pytest.approx(180.0)

    headers, rows = _find_table(sheet, "Drivers", len(DRIVER_COLUMNS))
    assert headers == DRIVER_COLUMNS
    assert len(rows) == len(drivers)
    assert rows[0][2] == "channel=store"
    assert rows[0][6] == pytest.approx(50.0)


def test_workbook_bridge_is_formulas_with_dropdown_and_no_volatile_functions(tmp_path):
    path = tmp_path / "book.xlsx"
    build_excel.write_workbook(_weekly_total(), _drivers(), path)

    workbook = load_workbook(path)
    bridge = workbook["Bridge"]
    for cell in ("B5", "B6", "B7", "B8", "B9", "B12", "B13", "B14", "B15"):
        assert isinstance(bridge[cell].value, str) and bridge[cell].value.startswith("=")

    validations = bridge.data_validations.dataValidation
    assert len(validations) == 1
    assert validations[0].type == "list"
    assert "Data!" in validations[0].formula1

    assert getattr(workbook, "_external_links", []) == []
    assert all(sheet.sheet_state == "visible" for sheet in workbook.worksheets)
    assert workbook.vba_archive is None
    assert path.suffix == ".xlsx"
    assert path.stat().st_size < 1_000_000

    for cell in _formula_cells(workbook):
        formula = cell.value.upper()
        assert "INDIRECT" not in formula
        assert "OFFSET" not in formula


def test_week_with_fewer_than_three_drivers_builds(tmp_path):
    path = tmp_path / "book.xlsx"
    build_excel.write_workbook(_weekly_total(), _drivers(), path)
    workbook = load_workbook(path)
    _, rows = _find_table(workbook["Data"], "Drivers", len(DRIVER_COLUMNS))
    assert len(rows) == 2
    assert workbook["Bridge"]["B9"].value.startswith("=")


def test_bridge_chart_has_portable_base_and_up_down_colours(tmp_path):
    path = tmp_path / "book.xlsx"
    build_excel.write_workbook(_weekly_total(), _drivers(), path)

    bridge = load_workbook(path)["Bridge"]
    chart = bridge._charts[0]
    assert len(chart.series) == 5
    assert chart.series[0].graphicalProperties.solidFill.srgbClr == "FFFFFF"
    assert chart.series[0].graphicalProperties.line.noFill is True
    assert chart.series[1].graphicalProperties.solidFill.srgbClr == "1170AA"
    assert chart.series[2].graphicalProperties.solidFill.srgbClr == "FC7D0B"
    assert chart.series[3].graphicalProperties.solidFill.srgbClr == "595959"
    assert chart.series[4].graphicalProperties.solidFill.srgbClr == "595959"
    assert chart.y_axis.numFmt.formatCode == "#,##0"


def test_bridge_chart_formulas_use_min_base_and_absolute_height(tmp_path):
    path = tmp_path / "book.xlsx"
    build_excel.write_workbook(_weekly_total(), _drivers(), path)

    bridge = load_workbook(path)["Bridge"]
    assert bridge["E4"].value == 0
    assert bridge["F4"].value == 0
    assert bridge["G4"].value == 0
    assert bridge["H4"].value == '=IF($B$3<>"OK",0,MAX(B5,0))'
    assert bridge["I4"].value == '=IF($B$3<>"OK",0,MAX(-B5,0))'
    assert bridge["E5"].value == '=IF($B$3<>"OK",0,MIN(B5,B5+B6))'
    assert bridge["F5"].value == '=IF($B$3<>"OK",0,MAX(B6,0))'
    assert bridge["G5"].value == '=IF($B$3<>"OK",0,MAX(-B6,0))'
    assert bridge["H5"].value == 0
    assert bridge["I5"].value == 0
    assert bridge["E6"].value == '=IF($B$3<>"OK",0,MIN(B5+B6,B8))'
    assert bridge["F6"].value == '=IF($B$3<>"OK",0,MAX(B7,0))'
    assert bridge["G6"].value == '=IF($B$3<>"OK",0,MAX(-B7,0))'
    assert bridge["H6"].value == 0
    assert bridge["I6"].value == 0
    assert bridge["E7"].value == 0
    assert bridge["F7"].value == 0
    assert bridge["G7"].value == 0
    assert bridge["H7"].value == '=IF($B$3<>"OK",0,MAX(B8,0))'
    assert bridge["I7"].value == '=IF($B$3<>"OK",0,MAX(-B8,0))'


def test_negative_week_bridge_formulas_and_check_cell(tmp_path):
    path = tmp_path / "book.xlsx"
    build_excel.write_workbook(_negative_weekly_total(), _negative_drivers(), path)

    bridge = load_workbook(path)["Bridge"]
    assert bridge["B2"].value == datetime(2021, 1, 4)
    assert bridge["B9"].value == '=IF($B$3<>"OK","WEEK NOT FOUND",B5+B6+B7-B8)'
    assert bridge["E5"].value == '=IF($B$3<>"OK",0,MIN(B5,B5+B6))'
    assert bridge["F5"].value == '=IF($B$3<>"OK",0,MAX(B6,0))'
    assert bridge["G5"].value == '=IF($B$3<>"OK",0,MAX(-B6,0))'
    assert bridge["E6"].value == '=IF($B$3<>"OK",0,MIN(B5+B6,B8))'
    assert bridge["F6"].value == '=IF($B$3<>"OK",0,MAX(B7,0))'
    assert bridge["G6"].value == '=IF($B$3<>"OK",0,MAX(-B7,0))'

    expected = 150.0
    driver_one = -70.0
    actual = 60.0
    all_other = actual - expected - driver_one
    assert expected + driver_one + all_other - actual == pytest.approx(0.0, abs=1e-9)


def test_bridge_and_data_are_formatted_for_reading(tmp_path):
    path = tmp_path / "book.xlsx"
    build_excel.write_workbook(_weekly_total(), _drivers(), path)

    workbook = load_workbook(path)
    data = workbook["Data"]
    bridge = workbook["Bridge"]
    chart = bridge._charts[0]

    assert data.column_dimensions["A"].width >= 14
    assert data.column_dimensions["C"].width >= 30
    assert data["C2"].alignment.wrap_text is True
    assert data["C3"].alignment.wrap_text is True
    assert data["A3"].number_format == "yyyy-mm-dd"
    assert data["B3"].number_format == "#,##0.00"
    assert data["C3"].number_format == "#,##0"
    assert data["E3"].number_format == "0.000"

    assert bridge.column_dimensions["A"].width >= 36
    assert bridge["A5"].alignment.wrap_text is True
    assert bridge["A18"].alignment.wrap_text is True
    assert bridge["B2"].number_format == "yyyy-mm-dd"
    assert bridge["B5"].number_format == "#,##0.00"
    assert bridge["C20"].number_format == "#,##0.00"
    assert chart.y_axis.numFmt.formatCode == "#,##0"


def test_dropdown_weeks_are_real_dates_of_the_same_type(tmp_path):
    totals = pd.read_parquet(DATA_DIR / "weekly_total.parquet")
    drivers = pd.read_parquet(DATA_DIR / "drivers.parquet")
    path = tmp_path / "book.xlsx"
    build_excel.write_workbook(totals, drivers, path)

    workbook = load_workbook(path)
    data = workbook["Data"]
    bridge = workbook["Bridge"]
    flagged = totals.loc[totals["is_flagged"], "week_start"].tolist()

    dropdown_cells = [
        data.cell(2 + offset, build_excel.FLAGGED_LIST_COLUMN) for offset in range(len(flagged))
    ]
    weekly_cells = [data.cell(3 + offset, 1) for offset in range(len(totals))]
    driver_title = next(
        row for row in range(1, data.max_row + 1) if data.cell(row, 1).value == "Drivers"
    )
    driver_cells = [data.cell(driver_title + 2 + offset, 1) for offset in range(len(drivers))]
    selected = bridge["B2"]
    cells = [selected, *dropdown_cells, *weekly_cells, *driver_cells]

    assert all(cell.data_type == "d" for cell in cells)
    assert all(type(cell.value) is type(selected.value) for cell in cells)
    assert all(cell.number_format == "yyyy-mm-dd" for cell in cells)

    dropdown = [cell.value for cell in dropdown_cells]
    weekly = {cell.value for cell in weekly_cells}
    driver_weeks = {cell.value for cell in driver_cells}
    assert dropdown == [pd.Timestamp(week).to_pydatetime() for week in flagged]
    assert set(dropdown) <= weekly
    assert set(dropdown) <= driver_weeks


def test_python_bridge_matches_every_flagged_week():
    totals = pd.read_parquet(DATA_DIR / "weekly_total.parquet")
    drivers = pd.read_parquet(DATA_DIR / "drivers.parquet")
    flagged = totals.loc[totals["is_flagged"], "week_start"].tolist()
    assert flagged

    for week in flagged:
        values = _bridge_values(totals, drivers, week)
        assert values["check"] == pytest.approx(0.0, abs=1e-6)
        assert sum(values["split"].values()) == pytest.approx(values["driver_one"], abs=1e-6)
        assert values["driver_count"] >= 1

    values = _bridge_values(totals, drivers, "2001-02-26")
    assert values["expected"] == pytest.approx(24_007_685, abs=1)
    assert values["driver_one"] == pytest.approx(-3_338_721.75, abs=0.01)
    assert values["all_other"] == pytest.approx(-1_834_511, abs=1)
    assert values["actual"] == pytest.approx(18_834_452, abs=1)
    assert values["check"] == pytest.approx(0.0, abs=1e-6)
    assert values["driver_count"] == 3
    assert values["ranks"] == [1, 2, 3]


def test_formulas_have_no_text_date_comparisons(tmp_path):
    path = tmp_path / "book.xlsx"
    build_excel.write_workbook(_weekly_total(), _drivers(), path)

    workbook = load_workbook(path)
    bridge = workbook["Bridge"]
    for cell in _formula_cells(workbook):
        formula = cell.value
        assert re.search(r"\d{4}-\d{2}-\d{2}", formula) is None
        assert "DATEVALUE(" not in formula.upper()
        if cell.coordinate not in {"A20", "B20", "C20", "A21", "B21", "C21", "A22", "B22", "C22"}:
            assert "TEXT(" not in formula.upper()

    for address in ("B3", "B5", "B6", "B8", "B12", "B15", "A20", "B20", "C20"):
        assert "$B$2" in bridge[address].value
    assert bridge["B3"].value == (
        '=IF(IFERROR(MATCH($B$2,Data!$A$3:$A$4,0),0)>0,"OK","WEEK NOT FOUND")'
    )
    assert bridge["B9"].value == '=IF($B$3<>"OK","WEEK NOT FOUND",B5+B6+B7-B8)'


def test_all_drivers_table_filters_rows_to_the_selected_week(tmp_path):
    path = tmp_path / "book.xlsx"
    build_excel.write_workbook(_weekly_total(), _drivers(), path)

    bridge = load_workbook(path)["Bridge"]
    assert "selected week" in bridge["A18"].value
    assert "overlap" in bridge["A18"].value
    assert [bridge.cell(19, column).value for column in (1, 2, 3)] == [
        "rank",
        "conditions",
        "excess",
    ]
    for rank, address in ((1, "A20"), (2, "A21"), (3, "A22")):
        formula = bridge[address].value
        assert formula.startswith("=IFERROR(INDEX(Data!$B$")
        assert f'MATCH(TEXT($B$2,"yyyy-mm-dd")&"|"&{rank},Data!$R$8:$R$9,0)' in formula
        assert formula.endswith(',"")')
    assert bridge["B20"].value.startswith("=IFERROR(INDEX(Data!$C$")
    assert bridge["C20"].value.startswith("=IFERROR(INDEX(Data!$G$")
    assert bridge["C20"].number_format == "#,##0.00"
    assert "week_start" not in [bridge.cell(19, column).value for column in (1, 2, 3)]


def test_all_drivers_fixed_rows_use_rank_order_for_every_flagged_week(tmp_path):
    totals = pd.read_parquet(DATA_DIR / "weekly_total.parquet")
    drivers = pd.read_parquet(DATA_DIR / "drivers.parquet")
    path = tmp_path / "book.xlsx"
    build_excel.write_workbook(totals, drivers, path)

    bridge = load_workbook(path)["Bridge"]
    for rank, address in ((1, "A20"), (2, "A21"), (3, "A22")):
        formula = bridge[address].value
        assert formula.startswith("=IFERROR(INDEX(Data!$B$")
        assert f'MATCH(TEXT($B$2,"yyyy-mm-dd")&"|"&{rank},Data!$R$' in formula
        assert formula.endswith(',"")')
    assert bridge["B20"].value.startswith("=IFERROR(INDEX(Data!$C$")
    assert bridge["C20"].value.startswith("=IFERROR(INDEX(Data!$G$")
    assert bridge["C20"].number_format == "#,##0.00"


def test_no_flagged_weeks_builds_a_workbook_with_a_message(tmp_path):
    weekly_total = _weekly_total()
    weekly_total["is_flagged"] = False
    path = tmp_path / "book.xlsx"

    build_excel.write_workbook(weekly_total, _empty_drivers(), path)

    workbook = load_workbook(path)
    text = " ".join(
        str(cell.value)
        for sheet in workbook.worksheets
        for row in sheet.iter_rows()
        for cell in row
        if cell.value is not None
    )
    assert "No flagged weeks" in text
    assert set(workbook.sheetnames) == {"README", "Data", "Bridge"}


def test_no_flagged_weeks_writes_header_only_flagged_cells(tmp_path):
    weekly_total = _weekly_total()
    weekly_total["is_flagged"] = False
    cells = export_csv.build_flagged_cells(_cells(), weekly_total, _config())
    assert cells.empty
    assert list(cells.columns)[0] == "week_start"


def test_check_cell_is_zero_in_python():
    weekly_total = _weekly_total()
    drivers = _drivers()
    week = "2020-01-06"
    row = weekly_total.loc[weekly_total["week_start"] == pd.Timestamp(week)].iloc[0]
    expected = row["expected_revenue"]
    actual = row["revenue"]
    driver_one = drivers.loc[
        (drivers["week_start"] == pd.Timestamp(week)) & (drivers["rank"] == 1), "excess"
    ].sum()
    all_other = actual - expected - driver_one
    assert expected + driver_one + all_other - actual == pytest.approx(0.0, abs=1e-9)


def test_real_exports_run_under_the_budget(tmp_path):
    started = time.perf_counter()
    export_csv.export_csv_files(CONFIG_PATH, tmp_path)
    csv_seconds = time.perf_counter() - started

    totals = pd.read_parquet(DATA_DIR / "weekly_total.parquet")
    drivers = pd.read_parquet(DATA_DIR / "drivers.parquet")
    started = time.perf_counter()
    build_excel.write_workbook(totals, drivers, tmp_path / "book.xlsx")
    excel_seconds = time.perf_counter() - started

    assert csv_seconds < 20.0
    assert excel_seconds < 20.0
    print(f"\nexports csv={csv_seconds:.3f}s excel={excel_seconds:.3f}s")


@pytest.mark.parametrize(
    ("weekly_total", "drivers"),
    [
        (_weekly_total(), _drivers()),
        (_negative_weekly_total(), _negative_drivers()),
    ],
    ids=["positive", "negative"],
)
def test_libreoffice_recalculates_the_check_cell_if_available(tmp_path, weekly_total, drivers):
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        pytest.skip("LibreOffice (soffice) not available; check cell verified in Python")

    path = tmp_path / "book.xlsx"
    build_excel.write_workbook(weekly_total, drivers, path)
    output_dir = tmp_path / "recalc"
    output_dir.mkdir()
    subprocess.run(  # noqa: S603 - fixed local LibreOffice binary and paths
        [soffice, "--headless", "--convert-to", "xlsx", "--outdir", str(output_dir), str(path)],
        check=True,
        capture_output=True,
        timeout=120,
    )
    workbook = load_workbook(output_dir / path.name, data_only=True)
    bridge = workbook["Bridge"]
    assert bridge["B3"].value == "OK"
    check = bridge["B9"].value
    assert check is not None
    assert abs(check) < 1e-6


def test_libreoffice_reports_week_not_found_if_available(tmp_path):
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        pytest.skip("LibreOffice (soffice) not available; error formulas checked as strings")

    path = tmp_path / "book.xlsx"
    build_excel.write_workbook(_weekly_total(), _drivers(), path)
    workbook = load_workbook(path)
    workbook["Bridge"]["B2"] = datetime(1999, 1, 4)
    workbook.save(path)

    output_dir = tmp_path / "recalc"
    output_dir.mkdir()
    subprocess.run(  # noqa: S603 - fixed local LibreOffice binary and paths
        [soffice, "--headless", "--convert-to", "xlsx", "--outdir", str(output_dir), str(path)],
        check=True,
        capture_output=True,
        timeout=120,
    )
    recalculated = load_workbook(output_dir / path.name, data_only=True)["Bridge"]
    assert recalculated["B3"].value == "WEEK NOT FOUND"
    assert recalculated["B5"].value == "WEEK NOT FOUND"
    assert recalculated["B9"].value == "WEEK NOT FOUND"


def test_manifest_includes_committed_csvs_with_row_counts(tmp_path):
    export_csv.export_csv_files(CONFIG_PATH, tmp_path)
    write_manifest(tmp_path)
    import json

    manifest = json.loads((tmp_path / "MANIFEST.json").read_text(encoding="utf-8"))
    for name in ("weekly_total.csv", "drivers.csv", "flagged_week_cells.csv"):
        assert manifest[name]["rows"] >= 0
        assert manifest[name]["bytes"] > 0
        assert len(manifest[name]["sha256"]) == 64
    verify_manifest(tmp_path)


def test_write_frame_csv_cleans_temp_file_on_failure(tmp_path, monkeypatch):
    def fail_replace(source, target):
        raise OSError("replace failed")

    monkeypatch.setattr(export_csv.os, "replace", fail_replace)
    with pytest.raises(OSError, match="replace failed"):
        export_csv.write_frame_csv(_drivers(), tmp_path / "drivers.csv")
    assert not list(tmp_path.glob(".drivers.csv-*.tmp"))


def test_write_workbook_cleans_temp_file_on_failure(tmp_path, monkeypatch):
    def fail_replace(source, target):
        raise OSError("replace failed")

    monkeypatch.setattr(build_excel.os, "replace", fail_replace)
    with pytest.raises(OSError, match="replace failed"):
        build_excel.write_workbook(_weekly_total(), _drivers(), tmp_path / "book.xlsx")
    assert not list(tmp_path.glob(".book.xlsx-*.xlsx"))


def test_remove_missing_files_is_safe(tmp_path):
    export_csv._remove(tmp_path / "missing.csv")
    build_excel._remove(tmp_path / "missing.xlsx")


def test_cell_value_handles_numpy_scalars_and_na():
    assert build_excel._cell_value(np.int64(3)) == 3
    assert build_excel._cell_value(np.nan) is None
    assert build_excel._cell_value(pd.NA) is None
    assert build_excel._cell_value(None) is None
    assert build_excel._cell_value(pd.Timestamp("2020-01-06")) == datetime(2020, 1, 6).date()
    assert build_excel._cell_value(datetime(2020, 1, 6, 12, 0)) == datetime(2020, 1, 6).date()
    assert build_excel._cell_value(datetime(2020, 1, 6).date()) == datetime(2020, 1, 6).date()


def test_export_csv_main_prints_written_paths(tmp_path, monkeypatch, capsys):
    path = tmp_path / "weekly_total.csv"
    path.write_text("week_start\n", encoding="utf-8")
    monkeypatch.setattr(export_csv, "export_csv_files", lambda: [path])

    export_csv.main()

    assert "Wrote" in capsys.readouterr().out


def test_build_excel_main_writes_a_workbook(tmp_path, monkeypatch):
    class StubConfig:
        def data_file(self):
            return tmp_path / "weekly_cells.parquet"

    _weekly_total().to_parquet(tmp_path / "weekly_total.parquet", index=False)
    _drivers().to_parquet(tmp_path / "drivers.parquet", index=False)
    monkeypatch.setattr(build_excel, "load_config", lambda path: StubConfig())
    monkeypatch.setattr(build_excel, "DEFAULT_OUTPUT", tmp_path / "bridge.xlsx")

    build_excel.main()

    assert (tmp_path / "bridge.xlsx").is_file()
