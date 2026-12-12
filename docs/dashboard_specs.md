# Dashboard specs (Stage 11)

Synthetic benchmark data only. Do not connect personal or confidential data.

Inputs, all committed in `exports/`:

| File | Rows | Grain | Use |
|---|---|---|---|
| `weekly_total.csv` | 261 | one week | timeline, KPI cards |
| `drivers.csv` | 18 | `(week_start, rank)` | top drivers, effects |
| `flagged_week_cells.csv` | 8,730 | `(week_start, channel, category, state)` | excess heatmap |

`flagged_week_cells.csv` contains only the six flagged weeks. For each week, `excess`
sums to that week's `anomaly` in `weekly_total.csv` (tolerance 1e-6 relative).
Text values that start with `=`, `+`, `-`, `@`, tab or carriage return are prefixed
with a single quote in both the CSVs and the workbook; keep that prefix.

Build the workbooks from these files. Record the final Tableau Public link and the
Power BI screenshot paths in your local (uncommitted) progress notes.

## Tableau Public

Tableau Public is free, but every published workbook is public. Use only this
synthetic data.

### Connect

1. Open Tableau Public Desktop.
2. Connect to Text file: `exports/weekly_total.csv`.
3. Add the other two files as separate data sources: `drivers.csv`,
   `flagged_week_cells.csv`.
4. Confirm `week_start` is a Date and `is_flagged` is Boolean. For
   `weekly_total`, set the default date format to `yyyy-mm-dd`.

### Sheet 1: timeline with flagged weeks

1. Data source: `weekly_total`.
2. Drag `week_start` (continuous, exact date) to Columns.
3. Drag `revenue` to Rows; set the mark type to Line.
4. Create `Flagged Revenue`:
   `IF [is_flagged] THEN [revenue] END`
5. Drag `Flagged Revenue` to Rows, right-click the second axis, and choose
   Dual Axis; synchronise the axes. For the second mark, use Circle or Diamond,
   colour orange, and increase the size.
6. Optional reference line: `expected_revenue` using `AVG(expected_revenue)`.
7. Tooltip: week, revenue, expected revenue, anomaly, z-score.
8. Add the caption: "Orange marks = flagged weeks".

Colour-blind-safe palette used throughout:

- blue `#1170AA` (normal / positive)
- orange `#FC7D0B` (flagged / negative)
- grey `#A3ACB9` (expected or context)
- dark grey `#57606C` (text)

Never encode meaning with red versus green alone. Flagged weeks also carry a
different mark shape, so colour is not the only cue.

### Sheet 2: top drivers for the selected week

1. Data source: `drivers`.
2. Rows: `conditions`. Columns: `SUM(excess)`.
3. Sort by `SUM(excess)` descending. Filter to the top 10 conditions.
4. Colour by sign with the blue/orange palette; label `excess` and
   `share_of_anomaly` in the tooltip.
5. Add a text note: "Only rank 1 is additive in the bridge; lower-ranked
   drivers can overlap it."

### Sheet 3: excess heatmap

1. Data source: `flagged_week_cells`.
2. Rows: `category`. Columns: `state`. Colour: `SUM(excess)`.
3. Use a diverging orange-blue palette with zero in the middle (no red/green).
4. Marks: Square. Size is optional. Blank cells are combinations with no sales.
5. Tooltip: week, channel, category, state, expected, actual, excess.

### Dashboard

1. New dashboard, size 1200 x 800.
2. Title: **Synthetic benchmark data**. Subtitle: "WhyEngine revenue change".
3. Place sheet 1 across the top, sheet 2 bottom-left, sheet 3 bottom-right.
4. Add one week filter. Use a dashboard filter action from sheet 1
   ("Use as Filter") so clicking a week filters sheets 2 and 3. Keep a visible
   week filter card or selected-week text so the state is obvious.
5. Add a short text box: "Detection is conservative; see limitations."
6. Save to Tableau Public, then record the workbook URL in your local (uncommitted) progress notes.

## Power BI Desktop

Use it as a portfolio file. Publishing to the web generally needs a paid licence
(verify the current plan before relying on it). Save the `.pbix` only if it stays
a few MB; otherwise commit screenshots in `docs/img/`.

### Load and model

1. Get Data -> Text/CSV for the three files in `exports/`.
2. Mark `weekly_total[week_start]` as a date.
3. Relationships (single direction, weekly_total on the one side):
   - `weekly_total[week_start]` -> `drivers[week_start]`
   - `weekly_total[week_start]` -> `flagged_week_cells[week_start]`
4. Do not join `flagged_week_cells` to `drivers`; keep them separate to avoid a
   many-to-many join.

### Measures (DAX)

```DAX
Expected = SUM ( weekly_total[expected_revenue] )
Actual = SUM ( weekly_total[revenue] )
Gap = [Actual] - [Expected]
Gap % = DIVIDE ( [Gap], [Expected] )
Flagged Week Count =
    CALCULATE ( COUNTROWS ( weekly_total ), weekly_total[is_flagged] = TRUE () )
Driver 1 Excess =
    CALCULATE ( SUM ( drivers[excess] ), drivers[rank] = 1 )
Driver 1 Price =
    CALCULATE ( SUM ( drivers[price_effect] ), drivers[rank] = 1 )
Driver 1 Volume =
    CALCULATE ( SUM ( drivers[volume_effect] ), drivers[rank] = 1 )
Driver 1 Mix =
    CALCULATE ( SUM ( drivers[mix_effect] ), drivers[rank] = 1 )
Driver 1 New/Lost =
    CALCULATE ( SUM ( drivers[new_lost_effect] ), drivers[rank] = 1 )
```

### Page 1: KPIs and timeline

1. Cards: `Expected`, `Actual`, `Gap %`, `Flagged Week Count`.
2. Line chart: axis `week_start`, values `Actual` and `Expected`.
3. Flag markers: add `revenue` again with a line chart, filter
   `is_flagged = TRUE`, and format the line as no line with orange markers.
4. Add a `week_start` slicer (between or dropdown). The cards and charts respond.
5. Title: "Synthetic benchmark data".

### Page 2: drivers and effects

1. Table: `week_start`, `rank`, `conditions`, `excess`, `share_of_anomaly`,
   `expected_value`, `actual_value`.
2. Keep the slicer or add a page-level week filter. Add a text note: "Only rank 1
   is additive in the bridge; lower-ranked drivers can overlap it."
3. Effects bar chart for the selected week:
   - Simplest: four card/bar visuals using `Driver 1 Price`, `Driver 1 Volume`,
     `Driver 1 Mix`, `Driver 1 New/Lost`.
   - Or unpivot `price_effect`, `volume_effect`, `mix_effect`,
     `new_lost_effect` in Power Query for rank 1, then use one clustered bar
     chart with `Effect` on the axis and `Value` as the measure.
4. Use the same blue/orange palette. Sort conditions by `excess` descending.

### Finish

1. File -> Save as `exports/WhyEngine_PowerBI.pbix` only if it is a few MB;
   otherwise keep it outside the repo.
2. File -> Export -> PNG for each page; save as
   `docs/img/powerbi-page1.png` and `docs/img/powerbi-page2.png`.
3. Record the screenshot paths (and the Tableau Public URL) in your local (uncommitted) progress notes.
4. Do not publish confidential data; this dataset is synthetic benchmark data.
