# WhyEngine architecture

WhyEngine turns a multi-million-row retail benchmark into a weekly revenue explanation. It is a
batch pipeline plus a small read-only app, not a streaming service.

```
TPC-DS sample catalog
        |
        v
Bronze (Spark, Databricks)          pipeline/notebooks/01_*
        |
        v
Silver (clean, channel-labelled)    pipeline/transforms.py
        |
        v
Gold weekly cells (small table)     data/gold/weekly_cells.parquet
        |
        +--> detect unusual weeks   engine/detect.py
        +--> price/volume/mix       engine/pvm.py
        +--> driver slices          engine/drivers.py
        +--> narratives             narrate/
        +--> CSV + Excel + BI       exports/
        |
        v
Streamlit app (read-only)           app/streamlit_app.py
```

## Layers

### 1. Bronze — raw copy (Spark)

Six source tables (`store_sales`, `web_sales`, `catalog_sales`, `item`, `date_dim`,
`customer_address`) are copied into `workspace.whyengine.bronze_*` with only the columns later
layers need. There is no `SELECT *`; identifiers are allow-listed (`pipeline/sqlutil.py`). Fact
revenue is the extended sales price and units is quantity (Decision D5).

### 2. Silver — cleaned, unified sales lines (Spark)

`pipeline/transforms.py::build_silver` joins the facts to item (category), address (state) and date,
drops rows by precedence (bad date, then units, then revenue), labels `channel`
(`store`/`web`/`catalog`), and computes `week_start` (Monday). Null or unmatched attributes become
`UNKNOWN`. The result is `workspace.whyengine.silver_sales` (contract C2). The report frame makes the
drop counts and revenue reconciliation auditable.

### 3. Gold — weekly cells (Spark aggregate, pandas export)

`build_weekly_cells` groups Silver to one row per `(week_start, channel, category, state)` and keeps
only **full weeks** (no partial edge weeks, sparse cells, no zero-filling). This is the boundary
where Spark stops: the table is small enough for pandas. It is exported to
`data/gold/weekly_cells.parquet` (C3) and hashed in `data/gold/MANIFEST.json` (C4).

### 4. Engine — detection, decomposition, drivers (pandas)

All of the analytical logic is plain pandas so it is easy to test and reason about:

- `engine/detect.py` builds weekly totals and a 52-week year-over-year baseline, then flags a week
  when the change is large enough **and** its robust (median/MAD) z-score is beyond
  `z_threshold` (default 3.5). Weeks without enough history stay `NaN`/not evaluated.
- `engine/pvm.py` aligns the flagged week with its baseline (outer join, missing = 0), scales the
  baseline by the median growth factor, and splits the gap into **price**, **volume**, **mix** and
  **new/lost**. The four effects sum exactly to `actual - expected` by construction.
- `engine/drivers.py` searches slices across all 1..`max_depth` dimensions, keeps slices large
  enough and on the anomaly's sign, pre-prunes to a bounded candidate set, removes slices dominated
  by a parent or a more specific child, and returns the top `k`. Each driver carries its own PVM
  split.
- `engine/run.py` is the batch runner: it writes `weekly_total.parquet` (C5) and `drivers.parquet`
  (C6), atomically, then rebuilds the manifest last.

### 5. Validation — planted anomalies (pandas)

`validation/plant.py` injects known shocks into the last 52 full weeks (non-overlapping three-week
windows, three shock types) and records the truth. `validation/evaluate.py` measures detection
recall, exact/partial/top-3 attribution, a naive baseline and false alarms, and writes
`data/gold/validation.json` (C8). Runtime is logged, not stored, so the file is byte-stable.
Results and the accepted recall miss are in `docs/validation.md`.

### 6. Narratives (template, optional LLM)

`narrate/template.py` writes a deterministic sentence per flagged week from the computed numbers.
`narrate/verify.py` confirms every number in the text matches the source. The optional LLM
(`narrate/llm.py`, opt-in `--llm`) only rewords those strings and is accepted only if the number
check passes. The shipped `data/gold/narratives.json` (C7) is template-only (Decision D36).

### 7. Outputs and audiences

- **Streamlit** (`app/streamlit_app.py`): read-only; verifies C4 hashes, then reads only the four
  small files (C5-C8). No write access, no secrets, no outbound calls.
- **CSV exports** (`exports/export_csv.py`): `weekly_total.csv` (C10), `drivers.csv` (C11) and
  `flagged_week_cells.csv` (C12), with a formula-injection guard and an exports manifest.
- **Excel bridge** (`exports/build_excel.py`): a formula-only workbook (C13) with a week dropdown,
  status cell, bridge rows, fixed all-driver rows and a portable chart. No macros or external links.
- **Tableau Public / Power BI**: built by the human from the CSV exports, for BI audiences.

## Data contracts

The authoritative column and grain definitions are contracts C1-C13 in `progress.md` (copied from
the plan). The important boundaries:

| Artifact | Grain | Size |
|---|---|---|
| Silver sales | one cleaned sales line | millions of rows |
| Gold weekly cells | unique `(week_start, channel, category, state)` | ~359k rows |
| Weekly totals | one row per week | 261 rows |
| Drivers | `(week_start, rank)`, rank 1..3 | 18 rows |
| Narratives | key `YYYY-MM-DD` | 6 entries |
| Validation | one file | deterministic JSON |

Only the small Gold and output files are committed. The app and BI tools never read the 400k-row
cells file except during the batch pipeline run.

## Integrity and reproducibility

- Every committed data file has an entry in a `MANIFEST.json` with SHA-256, bytes and row count
  (JSON files use `rows: null`). CI verifies both `data/gold/` and `exports/`.
- Text data files are pinned to LF and the workbook to binary in `.gitattributes`, so hashes match
  on Windows and Linux.
- Writes are atomic: a temp file is flushed and `os.replace`d into place; the manifest is rebuilt
  last.
- The validation file is deterministic (runtime is excluded), so re-runs do not churn the manifest.

## Design choices and trade-offs

- **Spark only aggregates.** The joins and row-level cleaning need scale; every decision after the
  weekly table is easier to trust and test in pandas.
- **52-week baseline.** Comparing with the same week last year cancels most seasonality, at the cost
  of calendar drift (a documented source of the six production flags).
- **Drivers overlap by design.** Slices at different depths can both be relevant, so shares are not
  forced to sum to 100%.
- **Conservative detection.** A 3.5-sigma threshold keeps false alarms under 5%, at the cost of
  detection recall — documented and accepted in Decision D30.
- **Read-only public app.** The app has no uploads, secrets or network calls, which keeps the free
  deployment's attack surface small.
- **Free tier only.** Databricks Free Edition for Spark, Streamlit Community Cloud for the app,
  Tableau Public and Power BI for the BI views.
