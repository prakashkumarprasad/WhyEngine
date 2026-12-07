from pathlib import Path

import pandas as pd

MAX_EXPORT_ROWS = 1_000_000
DATE_COLUMN = "week_start"
INTEGER_COLUMNS = ("units",)
FLOAT_COLUMNS = ("revenue",)


def require_exportable(row_count: int) -> None:
    """Refuse an export at or above the row limit."""
    if row_count >= MAX_EXPORT_ROWS:
        raise ValueError(f"refusing to export {row_count} rows; limit is {MAX_EXPORT_ROWS}")


def to_export_frame(cells) -> pd.DataFrame:
    """Check the row guard, convert Spark cells to pandas and normalise dtypes."""
    require_exportable(cells.count())
    try:
        frame = cells.toPandas()
    except TypeError as error:
        if "PlanMetrics" not in str(error):
            raise
        frame = _frame_from_rows(cells)
    return normalise_export_frame(frame)


def _frame_from_rows(cells) -> pd.DataFrame:
    rows = cells.collect()
    return pd.DataFrame([row.asDict() for row in rows], columns=cells.columns)


def normalise_export_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Cast the export columns to the C3 dtypes."""
    result = frame.copy()
    result.attrs = {}
    result[DATE_COLUMN] = pd.to_datetime(result[DATE_COLUMN]).dt.date
    for column in INTEGER_COLUMNS:
        result[column] = result[column].astype("int64")
    for column in FLOAT_COLUMNS:
        result[column] = result[column].astype("float64")
    return result


def write_weekly_cells(frame: pd.DataFrame, path: str | Path) -> None:
    """Write one zstd Parquet file with the export dtypes."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    normalise_export_frame(frame).to_parquet(
        target, engine="pyarrow", compression="zstd", index=False
    )
