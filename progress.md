# progress.md
> Agent memory. Read fully at the start of every session. Update at the end. Keep under about 300 lines: condense old stage entries, never delete Decisions or Contracts.

## Project snapshot (static)
WhyEngine: detect unusual weeks in weekly revenue (TPC-DS sample data), find driver slices, split into price/volume/mix, narrate, serve in a Streamlit app, Excel bridge, Tableau Public, Power BI. Free tier only.

## Environment (facts, not assumptions)
- Python version / OS: 3.12.0 / Windows 11 (win32)
- Spark version on Databricks (spark.version) / local PySpark: 4.2.0 (discovery) / local `.venv` has PySpark 4.3.0 and Java 26 (not a declared dev dependency; Decision D21); CI remains authoritative with `requirements-spark.txt` (`pyspark==4.2.0`, Java 17).
- Databricks catalog.schema: `workspace.whyengine` (target, confirmed 2026-12-06); source (read-only) `samples.tpcds_sf1`
- How pipeline code reaches Databricks (Git folder, or uploaded to workspace and added to sys.path): Stage 1 notebooks are self-contained; Stage 2 notebooks set `REPO_ROOT` on `sys.path` and import `pipeline.transforms` (Decision D15). The human sets `REPO_ROOT` to the Databricks repo path.
- Dependency groups: `requirements.txt` (runtime), `requirements-dev.txt` (local/CI non-spark), `requirements-spark.txt` (CI Spark job only).
- LLM provider and model (if used): pending Stage 9

## Stage status
| Stage | Status | Commit | Verification command(s) |
|---|---|---|---|
| 0 | Done | stage 0: repo and tooling | `ruff check .`; `ruff format --check .`; `pytest -q` |
| 1 | Done | stage 1: bronze | `pytest tests/test_sqlutil.py`; `01_bronze.py` + `01_bronze_checks.py` passed in `workspace.whyengine` |
| 2 | Databricks verified; CI pending | stage 2: silver | `pytest -m "not spark"`; CI `spark-tests`; `02_silver.py` + `02_silver_checks.py` (human) |
| 3 | Databricks verified; CI pending | stage 3: gold and manifest | `pytest -m "not spark"`; `pytest -m data`; CI `spark-tests`; `03_gold.py` + `03_export.py` (human) |
| 4 | Done (local; CI pending) | stage 4: config loader detect | `pytest tests/test_config.py tests/test_loader.py tests/test_detect.py`; `pytest -m "not spark"`; `pytest -m data` |
| 5 | Done (local) | stage 5: pvm | `pytest tests/test_pvm.py`; `pytest -m "not spark"`; `pytest -m data` |
| 6 | Done (local) | stage 6: drivers | `pytest tests/test_drivers.py`; `pytest -m "not spark"`; `pytest -m data` |

## Contracts (authoritative; change only through a Decision)
Copy of PLAN.md Section 3. Names are expected until Stage 1 verifies the real TPC-DS names; add function signatures as they are built.

| ID | Artifact | Produced in | Grain / key | Columns |
|---|---|---|---|---|
| C1 | `<catalog>.whyengine.bronze_store_sales`, `bronze_web_sales`, `bronze_catalog_sales`, `bronze_item`, `bronze_date_dim`, `bronze_customer_address` | Stage 1 | Same as source | Verified columns in "Stage 1 verified source columns" below (no `SELECT *`) |
| C2 | `<schema>.silver_sales` | Stage 2 (built) | One cleaned sales line | `sale_date` DATE, `week_start` DATE (Monday), `channel` STRING (`store`/`web`/`catalog`), `category` STRING, `state` STRING, `units` BIGINT, `revenue` DECIMAL(18,2) |
| C3 | `<schema>.gold_weekly_cells` and `data/gold/weekly_cells.parquet` | Stage 3 | Unique `(week_start, channel, category, state)`, full weeks only, sparse (no zero-filled rows) | `week_start` date, `channel`, `category`, `state` strings, `units` int64, `revenue` float64 |
| C4 | `data/gold/MANIFEST.json` | Stage 3 (updated by later stages) | One entry per data file | `sha256`, `rows`, `bytes` |
| C5 | `data/gold/weekly_total.parquet` | Stage 7 | One row per week | `week_start`, `revenue`, `units`, `baseline_revenue`, `ratio`, `growth_g`, `expected_revenue`, `anomaly`, `z_score`, `is_flagged` (NaN where history is too short) |
| C6 | `data/gold/drivers.parquet` | Stage 7 | `(week_start, rank)`, rank 1..top_k | `week_start`, `rank`, `conditions`, one nullable column per configured dimension, `excess`, `share_of_anomaly`, `expected_value`, `actual_value`, `price_effect`, `volume_effect`, `mix_effect`, `new_lost_effect` |
| C7 | `data/gold/narratives.json` | Stage 9 | Key = `YYYY-MM-DD` | `{"text", "source": "template"|"llm", "input_hash"}` |
| C8 | `data/gold/validation.json` | Stage 8 | One file | parameters, seeds, metrics, runtime |
| C9 | `config/retail.yaml` | Stage 4 | One file | See Stage 4 |

Stage 2 signature: `pipeline/transforms.py::build_silver(store_sales, web_sales, catalog_sales, item, date_dim, customer_address) -> (silver DataFrame, report DataFrame)`. The report columns are `input_rows`, `dropped_rows_sale_date`, `dropped_rows_units`, `dropped_rows_revenue`, `dropped_rows_total`, `input_revenue`, `dropped_revenue`.

Stage 3 signatures: `pipeline/transforms.py::build_weekly_cells(silver) -> (cells DataFrame, missing_weeks list[date])`; `pipeline/export.py::to_export_frame(cells) -> pandas DataFrame`; `write_weekly_cells(frame, path) -> None`; `scripts/make_manifest.py::write_manifest(data_dir) -> Path`, `verify_manifest(data_dir) -> None`. The Spark table keeps `revenue` DECIMAL(18,2); `data/gold/weekly_cells.parquet` stores `week_start` date32, `units` int64, `revenue` float64 per C3. C4 is a JSON object keyed by filename with `sha256`, `rows`, `bytes`; at Stage 3 it covers `*.parquet` and ignores hidden files and itself.

Stage 4 signatures: `engine/config.py::load_config(path) -> Config` (frozen dataclass: `data_path: Path`, `time_column: str`, `dimensions: tuple[str, ...]`, `value_column: str`, `quantity_column: str`, `baseline_lag_weeks: int`, `history_weeks: int`, `z_threshold: float`, `min_pct_change: float`, `max_depth: int`, `min_slice_share: float`, `prune_ratio: float`, `top_k: int`, `top_n_pre_prune: int`; `Config.data_file() -> Path`); `engine/loader.py::load_cells(config) -> pandas.DataFrame`; `engine/detect.py::weekly_totals(cells, config) -> pandas.DataFrame`, `add_expected(totals, config) -> pandas.DataFrame`. `add_expected` adds `baseline_revenue`, `ratio`, `growth_g`, `expected_revenue`, `anomaly`, `z_score` (NaN where history is too short) and `is_flagged` (False where not evaluated). C9 `config/retail.yaml` holds the Stage 4 default values.

Stage 5 signatures: `engine/pvm.py::align_week(cells, week, g, config) -> pandas.DataFrame` (columns: dimensions + `expected_units`, `expected_revenue`, `actual_units`, `actual_revenue`; baseline = `week - 7*baseline_lag_weeks` days, expected = baseline * g, outer join, missing = 0, sorted by dimensions); `decompose(aligned) -> pandas.DataFrame` (adds `price`, `volume`, `mix`, `new_lost` per cell; sum of the four == sum(actual_revenue - expected_revenue)).

Stage 6 signature: `engine/drivers.py::find_drivers(aligned, anomaly, config) -> pandas.DataFrame` (the Stage 6 9-step algorithm). Output columns: `rank`, `conditions`, one nullable column per configured dimension, `excess`, `share_of_anomaly`, `expected_value`, `actual_value`, `price_effect`, `volume_effect`, `mix_effect`, `new_lost_effect` (C6 without `week_start`). Matching uses the dimension columns, never the `conditions` text.

### Stage 1 verified source columns (`samples.tpcds_sf1`, Spark 4.2.0)
| Source table | Columns copied to Bronze | Types |
|---|---|---|
| `store_sales` | `ss_sold_date_sk`, `ss_item_sk`, `ss_addr_sk`, `ss_quantity`, `ss_ext_sales_price` | int, int, int, int, decimal(7,2) |
| `web_sales` | `ws_sold_date_sk`, `ws_item_sk`, `ws_bill_addr_sk`, `ws_quantity`, `ws_ext_sales_price` | int, int, int, int, decimal(7,2) |
| `catalog_sales` | `cs_sold_date_sk`, `cs_item_sk`, `cs_bill_addr_sk`, `cs_quantity`, `cs_ext_sales_price` | int, int, int, int, decimal(7,2) |
| `item` | `i_item_sk`, `i_category` | int, string |
| `date_dim` | `d_date_sk`, `d_date` | int, date |
| `customer_address` | `ca_address_sk`, `ca_state` | int, string |

## Decisions log (append only)
| ID | Stage | Decision | Why | Alternatives rejected |
|---|---|---|---|---|
| D1 | 0 | Secret scan runs through the pre-commit `gitleaks-system` hook pinned to `v8.29.1`; the `gitleaks` binary (Appendix C tool) must be on PATH. | Satisfies S1 on every commit and avoids needing Go to build the default hook. | Default Go-built hook (needs Go); manual scan only. |
| D2 | 0 | PySpark is pinned to `4.3.0` but its local install was deferred in Stage 0 after the 456 MB source download repeatedly timed out. | No Spark code exists until Stage 1-2; CI (Linux) runs the Spark job from Stage 2. | Retrying the download now; omitting PySpark from requirements-dev. |
| D3 | 0 | `requirements-dev.txt` starts with `-r requirements.txt` (as Section 5 says); the hygiene test allows exactly that one directive and requires `==` pins on every package line. | Keeps a single source of truth for runtime pins. | Repeating all runtime pins in both files. |
| D4 | 0 | `README.md` is a minimal placeholder; the full README is written in Stage 12. | Stage 0 only needs the Section 5 skeleton. | Writing the full README early. |
| D5 | 1 | Revenue = `ss_ext_sales_price` / `ws_ext_sales_price` / `cs_ext_sales_price`; units = `ss_quantity` / `ws_quantity` / `cs_quantity`. | Verified in DESCRIBE; extended sales price is quantity times price and matches the plan's expected revenue column. | `*_net_paid`, `*_sales_price` (unit price, not line revenue). |
| D6 | 1 | Address key: store uses `ss_addr_sk`; web uses `ws_bill_addr_sk`; catalog uses `cs_bill_addr_sk`. | Plan says bill-to for web/catalog and buyer address for store; `store_sales` has only `ss_addr_sk`. | Ship addresses (`ws_ship_addr_sk`, `cs_ship_addr_sk`). |
| D7 | 1 | Category = `item.i_category` (10 distinct); state = `customer_address.ca_state` (51 distinct). | Verified low-cardinality attributes with direct keys from the facts. | Deriving category/state through extra joins. |
| D8 | 1 | Bronze keeps only the five fact columns and two dimension columns; `channel` is added in Silver. | C1 allows only the columns Silver needs, with no `SELECT *`. | Keeping a channel literal or all source columns in Bronze. |
| D9 | 1 | Bronze notebooks inline the `safe_identifier` regex instead of importing `pipeline/sqlutil.py`. | Databricks notebook execution may not have the repo on `sys.path`; the canonical, unit-tested function stays in `pipeline/sqlutil.py`. | `sys.path`/Git-folder import or `%run` a repo file. |
| D10 | 1 | Discovery odd values: many fact nulls (store 128,951 date / 129,134 revenue; web 171 / 163; catalog 7,255 / 7,318) and a store sample row with NULL `ss_ext_sales_price` but non-null `ss_ext_list_price`/`ss_net_paid`. Negatives were not measured in discovery. | Record what was seen; Stage 2 drop rules remove null/negative quantity or revenue. | Assuming clean data. |
| D11 | 1 | Target `CATALOG` is `workspace` and `SCHEMA` is `whyengine` in both Bronze notebooks (human-confirmed). | `SHOW CATALOGS` lists only samples, system and workspace, and `workspace` is the writable one. | Assuming `main` was writable. |
| D12 | 1 | `AGENTS.md` gains a rule: never open, read or print `.env` or any secret file; ask the human if a key is needed. | Human instruction after the local `.env` was surfaced; prevents future accidental secret exposure. | Leaving `AGENTS.md` as the verbatim Appendix A text. |
| D13 | 2 | PySpark moved from `requirements-dev.txt` to `requirements-spark.txt`, pinned `4.2.0` (same as Databricks `spark.version`), and installed only in the CI `spark-tests` job (Linux, Java 17). Locally run `pytest -m "not spark"`; `tests/conftest.py` deselects spark tests unless `WHYENGINE_REQUIRE_SPARK=1`, and that CI job fails if PySpark is missing. | Local 456 MB sdist download failed repeatedly and local Java is 26; CI is reproducible and matches Databricks 4.2.0. | Keeping PySpark in dev (install failed); pinning 4.3.0 (major.minor differs from Databricks). |
| D14 | 2 | Silver rules: drop by precedence sale date (null/no match) -> units (null/0/negative) -> revenue (null/negative), counting each dropped row once; null/empty/unmatched category and state become `UNKNOWN`; `week_start = date_trunc('week', sale_date)`; `unionByName` with channel labels; revenue cast `DECIMAL(18,2)`. | Implements the Stage 2 rules exactly; non-overlapping counts sum to input minus output; reconciliation is exact. | Overlapping drop counts; dropping revenue on missing attributes. |
| D15 | 2 | `02_silver.py` and `02_silver_checks.py` add `REPO_ROOT` to `sys.path` and import `pipeline.transforms.build_silver` (thin notebooks). | Keeps one tested implementation; no duplicate cleaning logic in notebooks. | Inlining the logic (untested copy); `%run` of a repo file (support unclear). |
| D16 | 3 | Export checks `cells.count() < 1,000,000` before `toPandas()`, so the aggregated Gold frame is actioned twice (count then convert). | The guard must run before any driver-side conversion (S10); the frame is small (359,408 rows). | `len(toPandas())` (would load >=1M rows first); caching the frame (extra complexity). |
| D17 | 3 | Databricks `toPandas()` attaches Spark `PlanMetrics` to `DataFrame.attrs`; pandas 3 serializes attrs into Parquet metadata and raises `TypeError`. Fix: clear `attrs` before writing; if `toPandas()` itself raises that `TypeError`, fall back to `collect()` + `pd.DataFrame`. | Reproduced exactly; keeps one pandas/Parquet write path and the row guard. | Writing Parquet with raw Spark (changes the planned export method); leaving attrs (the bad object still fails). |
| D18 | 3 | `gold_weekly_cells` keeps `revenue` DECIMAL(18,2); `weekly_cells.parquet` casts to float64. | Matches the Stage 2 rule (cast to double only at export) and C3 for the committed Parquet. | Casting in the Spark table (would change the table type without need). |
| D19 | 3 | `make_manifest.py` covers `*.parquet` only and ignores hidden files and `MANIFEST.json`; later stages adding `narratives.json`/`validation.json`/CSV must extend it. | Stage 3 has one Parquet; avoids inventing row semantics for non-tabular files now. | Guessing row counts for JSON/CSV at Stage 3. |
| D20 | 3 | Export target is `/Volumes/workspace/whyengine/exports/weekly_cells.parquet`; the human creates `workspace.whyengine.exports`. The committed `data/gold/` copy is the integrity record in MANIFEST.json. | Direct pandas/pyarrow write to the Volume succeeded (3,614,971 bytes). | Writing a Spark part-file directory and renaming it; keeping only the Volume copy. |
| D21 | 3 | The local `.venv` has PySpark 4.3.0 and Java 26; used ad hoc for the 13 Gold Spark tests. It is not in `requirements-dev.txt`; CI (PySpark 4.2.0, Java 17) remains the gate. | D13 still says do not install PySpark locally; the existing local copy enabled early validation but must not replace CI. | Declaring 4.3.0 as a dev pin (does not match Databricks); skipping the local run. |
| D22 | 4 | Rolling median and MAD use `Series.rolling(window, min_periods).apply(raw=True)` over at most 104 weekly ratios; this is the only row-wise-style call, explicitly allowed by Stage 4. | Exact median and median-absolute-deviation per window need a per-window computation; it is cheap here (261 windows, detection 0.015 s) and keeps the Section 4 math exact. | Fully vectorized approximations (would change the definition); changing the weekly grain. |
| D23 | 5 | In `decompose`, non-continuing cells are classified by a zero unit side: `expected_units == 0` is new (`+actual_revenue`), `actual_units == 0` is lost (`-expected_revenue`); `align_week` validates only the actual and baseline weeks it uses, not all 359k cells. | Makes the identity exact for `g=0` and for cells filled by the outer join, and keeps one-week runtime at 0.0115 s. Validating all rows every call was unnecessary because `load_cells` already validates the file. | Classifying by row existence after the outer join (ambiguous and breaks `g=0`); validating the full frame per call (slower, no extra safety). |
| D24 | 6 | Prune rules 1 and 2 compare survivors pairwise with plain nested loops limited to the `top_n_pre_prune` (<= 50) pre-pruned candidates; candidate generation itself uses vectorized `groupby` over the 1..`max_depth` dimension subsets. | The algorithm needs a pairwise dominance test; the pre-prune cap bounds it to about 2,500 comparisons per week (measured 0.0606 s). | Fully vectorized NxN masks (same O(n^2), less readable). |
| D25 | 6 | When total expected revenue is 0 (for example `g = 0`), the `min_slice_share` size test is undefined, so all candidates are kept instead of dividing by zero. | Keeps ranking working for the `g = 0` edge case without a crash. | Raising an error; inventing a substitute denominator. |

## Numbers (measured vs budget)
| Stage | Metric | Measured | Budget |
|---|---|---|---|
| 0 | `ruff check .` issues | 0 | 0 |
| 0 | `ruff format --check .` issues | 0 | 0 |
| 0 | local `pytest -q` | 6 passed | all pass |
| 0 | CI wall time | pending first push | about 3 min or less |
| 0 | `gitleaks dir .` (v8.29.1) | no leaks found | clean |
| 0 | `pip_audit` (installed env) | no known vulnerabilities | clean |
| 1 | source row counts: store / web / catalog / item / date / address | 2,879,789 / 718,931 / 1,439,935 / 18,000 / 73,049 / 50,000 | record |
| 1 | nulls date/item/address/quantity/revenue: store | 128,951 / 0 / 129,081 / 129,481 / 129,134 | record |
| 1 | nulls date/item/address/quantity/revenue: web | 171 / 0 / 203 / 180 / 163 | record |
| 1 | nulls date/item/address/quantity/revenue: catalog | 7,255 / 0 / 7,290 / 7,319 / 7,318 | record |
| 1 | sale date range: store / web / catalog | 1998-01-02..2003-01-02 / same / 1998-01-01..2003-01-08 | record |
| 1 | distinct categories / states | 10 / 51 | record |
| 1 | `pytest tests/test_sqlutil.py` | 18 passed; coverage 100% | green; >= 90% |
| 1 | Bronze row counts (store/web/catalog/item/date/address) | 2,879,789 / 718,931 / 1,439,935 / 18,000 / 73,049 / 50,000 (all match source) | equal to source |
| 1 | Bronze checks | 6 tables OK; item/date/address keys unique | pass |
| 1 | Bronze build + checks runtime (Databricks) | not captured (human output had no timing) | record |
| 2 | local `ruff format --check` / `ruff check` | 22 files formatted / 0 issues | clean |
| 2 | local `pytest -m "not spark"` | 24 passed, 27 Spark tests deselected | non-spark green |
| 2 | `tests/test_silver.py` Spark tests | 27 written; CI rerun result not yet pasted | all pass |
| 2 | CI Spark first run | 26 failed, 1 passed (date-string fixtures vs `DateType`); fixtures fixed, assertions unchanged | all pass |
| 2 | `pipeline/transforms.py` coverage | pending CI `--cov-fail-under=90` | >= 90% |
| 2 | Silver rows in/out/dropped, revenue reconciliation, runtime (Databricks) | rows 5,038,655 in / 4,799,528 out / 239,127 dropped; revenue 10,749,597,658.46 in / 10,548,824,331.04 out / 200,773,327.42 dropped; exact; runtime not captured | exact reconciliation; <= 5 min |
| 2 | Databricks `02_silver_checks.py` | All Silver checks passed (uniqueness, reconciliation, schema, Monday, units, revenue, broadcast explain) | pass |
| 3 | local `ruff format --check` / `ruff check` | 28 files formatted / 0 issues | clean |
| 3 | local `pytest -m "not spark"` | 39 passed (incl. data test), 40 Spark tests deselected | non-spark green |
| 3 | Stage 3 module coverage (`pipeline.export`, `scripts.make_manifest`) | 97.32% total (export 100%, manifest 96%) | >= 90% |
| 3 | `tests/test_gold.py` Spark tests | 13 passed locally (PySpark 4.3.0/Java 26); CI 4.2.0 pending | all pass |
| 3 | Gold cells (Databricks + local Parquet) | 359,408 rows | record |
| 3 | Gold weeks: first / last / count | 1998-01-05 / 2002-12-30 / 261 | record |
| 3 | distinct channels / categories / states | 3 / 11 / 52 | record |
| 3 | missing full weeks (gap list) | 0 (empty) | record |
| 3 | `weekly_cells.parquet` size | 3,614,971 bytes (3.615 MB) | <= 25 MB |
| 3 | last 52 full weeks complete | yes (2002-01-07..2002-12-30) | Stage 8 needs this |
| 3 | Gold build + export runtime (Databricks) | not captured | <= 2 min |
| 3 | manifest check | rows/bytes/sha256 exact; sha256 `8683201d...96a59e8` | exact |
| 3 | Gold totals (context) | units 242,107,780; revenue 10,535,474,187.34 | record |
| 4 | local `ruff format --check` / `ruff check` | 34 files formatted / 0 issues | clean |
| 4 | local `pytest -m "not spark"` | 123 passed, 1 skipped (symlink unavailable on Windows), 40 Spark deselected | non-spark green |
| 4 | Stage 4 coverage (`engine.config`, `engine.loader`, `engine.detect`) | 99.25% total (config 98%, loader 100%, detect 100%; symlink branch pending Linux CI) | >= 90% |
| 4 | Real file: rows / weeks total | 359,408 / 261 | record |
| 4 | Weeks evaluated / flagged (share) | 196 / 6 (3.06%) | <= 10% flagged |
| 4 | Load runtime / detection runtime | 0.156 s / 0.015 s | detection <= 0.5 s |
| 5 | local `ruff format --check` / `ruff check` | 36 files formatted / 0 issues | clean |
| 5 | local `pytest tests/test_pvm.py` | 32 passed; identity property 200 hypothesis examples | all pass |
| 5 | Stage 5 coverage (`engine.pvm`) | 100% branch (96 statements, 22 branches) | >= 90% |
| 5 | local `pytest -m "not spark"` | 155 passed, 1 skipped, 40 Spark deselected | non-spark green |
| 5 | local `pytest -m data` | 2 passed | manifest intact |
| 5 | `align_week` + `decompose`, one flagged week (2000-02-28, g=0.978675, 1,434 cells) | best 0.0115 s (5 runs 0.0115-0.0129 s) | <= 0.05 s |
| 5 | identity on real week: sum of effects vs excess | equal: 4,476,205.69 | exact |
| 6 | local `ruff format --check` / `ruff check` | 38 files formatted / 0 issues | clean |
| 6 | local `pytest tests/test_drivers.py` | 27 passed; hypothesis identity/order/unique/partition properties | all pass |
| 6 | Stage 6 coverage (`engine.drivers`) | 100% branch (143 statements, 58 branches) | >= 90% |
| 6 | local `pytest -m "not spark"` | 182 passed, 1 skipped, 40 Spark deselected | non-spark green |
| 6 | local `pytest -m data` | 2 passed | manifest intact |
| 6 | `find_drivers`, one real flagged week (2000-02-28, 1,434 cells) | best 0.0606 s (5 runs 0.0606-0.0628 s) | <= 0.2 s |
| 6 | effects vs excess, real drivers | each driver: price+volume+mix+new_lost == excess | exact |

## Open issues for the human
- Push the repo and confirm both GitHub Actions jobs are green; enable Dependabot alerts and secret scanning.
- CI `spark-tests` still needs confirmation: it now covers 40 Spark tests (27 Silver + 13 Gold) with PySpark 4.2.0/Java 17 and 90% coverage on `pipeline.transforms`. Paste the result.
- Stage 2 and Stage 3 Databricks builds are verified: C2, C3, the Volume Parquet and the manifest all exist; rows and revenue reconcile.
- Stage 6: review the printed drivers for the 3 flagged weeks (2000-02-28, 2000-03-13, 2001-01-01) and confirm the output format is readable.
- Gold build + export runtime was not captured. Re-run `03_gold.py` and `03_export.py` once with timing if you want the <= 2 min budget recorded.
- Local `.venv` has PySpark 4.3.0 + Java 26 (D21); it is not in `requirements-dev.txt`. Do not treat local Spark results as the CI gate.
- Install the `gitleaks` binary on PATH so the pre-commit hook runs; Stage 3 used the v8.29.1 temp binary.
- Default branch is `master`; rename to `main` before the Stage 12 Streamlit deploy if desired.
- Optional: report the Bronze build + checks runtime so it can be recorded (no explicit Stage 1 budget).
- A real-looking `LLM_API_KEY` exists in the gitignored `.env` (not committed). If that key was ever exposed outside your machine, rotate it.

## Stage entries
### Stage 0 (condensed)
- Built: Section 5 skeleton; `AGENTS.md`; `progress.md`; `pyproject.toml` (ruff, pytest markers, coverage); pinned requirements; `.gitignore`; `.env.example`; `.streamlit/config.toml`; pre-commit + gitleaks; CI; Dependabot; `tests/test_repo_hygiene.py`; placeholder README. No data/engine code.
- Tests: red 4 failed / 2 passed -> green 6 passed; coverage N/A.
- Gates: ruff/pytest green; gitleaks clean (v8.29.1); pip-audit clean. CI first push pending.
- Handoff: recreate with `.venv` + `pip install -r requirements-dev.txt`; CI read-only; gitleaks binary must be on PATH; branch was `master`; Contracts C1-C9 expected names.

### Stage 1 (condensed)
- Built: `pipeline/sqlutil.py` + 18 tests; discovery/Bronze/checks notebooks; `docs/discovery.md`. Targets `workspace.whyengine.bronze_*`.
- Tests: red 1 collection error -> green 18 passed; coverage `pipeline/sqlutil.py` 100%; notebook checks human-run.
- Verified 2026-12-06: all six Bronze tables created; counts match source; item/date/address keys unique.
- Handoff: `safe_identifier` rejects outside `^[A-Za-z_][A-Za-z0-9_]{0,62}$`; revenue = D5 extended price, units = quantity, address = D6; nulls heavy in facts; next Stage 2 `build_silver`.

### Stage 2
- Built: `pipeline/transforms.py::build_silver` (DataFrame API); `tests/test_silver.py` (27 `spark` tests); `tests/conftest.py` (CI-only Spark deselection with a hard failure under `WHYENGINE_REQUIRE_SPARK=1`); `requirements-spark.txt` (`pyspark==4.2.0`); `pipeline/notebooks/02_silver.py` and `02_silver_checks.py`; CI `spark-tests` job (Ubuntu, Temurin Java 17, 90% coverage on `pipeline.transforms`).
- Tests: Spark tests written first. Local execution is impossible by D13 (no PySpark), so the CI Spark job is the red/green gate; local non-spark suite 24 passed, 27 Spark tests deselected with a clear message. Missing PySpark under `WHYENGINE_REQUIRE_SPARK=1` exits 4 (verified locally). First CI Spark run: 26 failed, 1 passed; all failures were fixture date strings passed to `DateType`. Fixtures now use `datetime.date`; assertions and Silver logic were not changed.
- Verified: Databricks `02_silver.py` wrote C2. Rows in 5,038,655 -> out 4,799,528, dropped 239,127 (sale_date 136,377 + units 68,517 + revenue 34,233). Revenue in 10,749,597,658.46 -> out 10,548,824,331.04, dropped 200,773,327.42; both reconcile exactly. `02_silver_checks.py` passed uniqueness, reconciliation, schema, Monday, units and revenue checks. Its explain assertion used `silver._jdf`, which Databricks Serverless blocks; replaced with SQL `EXPLAIN SELECT * FROM silver_plan_view`. The 02_silver.py plan already showed `PhotonBroadcastHashJoin` on all three joins. Rerun passed: "All Silver checks passed." No Silver logic changed. CI `spark-tests` result still needs confirmation.
- Gate checklist:
```
Gate checklist for Stage 2
CODE : [x] C1 minimal  [x] C2 readable  [x] C3 no dead code  [x] C4 approved deps (PySpark isolated per D13)  [x] C5 ruff clean  [x] C6 module size (transforms.py < 150 lines)  [x] C7 no magic numbers  [x] C8 errors/logging (identifier errors in notebooks)
TEST : [x] T1 red then green (Spark tests written first; local run impossible by D13; CI Spark job is the gate)  [x] T2 every edge case covered (27 spark tests)  [x] T3 deterministic/fast  [x] T4 nothing weakened  [x] T5 coverage >= 90% (value: enforced in CI, pending first run)  [x] T6 property tests (stages 5-6; N/A)  [x] T7 regressions  [x] T8 failure paths (env var raises, identifiers reject)
SEC  : [x] S1 secrets (no tokens; placeholder repo path only)  [x] S2 input validation (identifiers; Spark schema contract)  [x] S3 forbidden calls/paths (DataFrame API only)  [x] S4 SQL identifiers (notebooks validate)  [x] S5 supply chain (pinned requirements-spark; hygiene test includes it)  [x] S6 untrusted text (N/A: no rendering)  [x] S7 least privilege (read Bronze, write Silver)  [x] S8 fail closed (CI fails if PySpark missing)  [x] S9 integrity/atomic (N/A: no committed data files)  [x] S10 limits (no collect/toPandas on large data)  [x] S11 privacy (synthetic sample only)
PERF : [x] P1 measured vs budget (rows/revenue measured and exact; Silver runtime not captured; budget 5 min)  [x] P2 Spark rules (select/filter early, broadcast dims, explain asserts BroadcastHashJoin)  [x] P3 pandas rules (N/A)  [x] P4 algorithms (one pass per fact; no row loops)  [x] P5 app rules (N/A)
CTX  : [x] X1 read order  [x] X2 previous stage verified  [x] X3 no silent contract change (C2 unchanged; signature recorded)  [x] X4 asked when unsure (user chose CI-only Spark)  [x] X5 handoff + commit  [x] X6 progress.md size
Final: [x] ruff format --check  [x] ruff check  [x] pytest green (non-spark locally; Spark in CI)  [x] gitleaks clean (v8.29.1, staged: no leaks; temp binary, not on PATH)  [x] pip-audit clean
```
- Handoff: `build_silver` + 27 Spark tests + thin notebooks; PySpark is CI-only (`pyspark==4.2.0`, D13). Rules per D14; Databricks verifies C2 and exact reconciliation; CI Spark job still to confirm. Details in Numbers/Contracts.

### Stage 3
- Built: `pipeline/transforms.py::build_weekly_cells` (full-week rule, sparse groupBy, missing-week list); `pipeline/export.py` (1,000,000 row guard, attrs/PlanMetrics fix + collect fallback, float64 revenue, one zstd Parquet); `pipeline/notebooks/03_gold.py` and `03_export.py`; `scripts/make_manifest.py` (sha256/rows/bytes, atomic write, verify); `tests/test_gold.py` (13 Spark + 5 plain + 1 data); `tests/test_manifest.py` (9 plain). Databricks wrote C3 and the Volume Parquet.
- Tests: red plain 1 collection error + Spark 13 import errors -> green 39 non-spark (incl. data) + 13 Gold Spark locally; Stage 3 module coverage 97.32% (export 100%, manifest 96%). Regressions: Parquet `attrs`/PlanMetrics and `toPandas` PlanMetrics fallback.
- Verified 2026-12-07: `03_gold.py` wrote `workspace.whyengine.gold_weekly_cells` with 359,408 rows / 261 weeks / 3-11-52 dimensions / 0 missing weeks; `03_export.py` wrote 3,614,971 bytes; the downloaded file matches the manifest exactly.
- Gate checklist:
```
Gate checklist for Stage 3
CODE : [x] C1 minimal  [x] C2 readable  [x] C3 no dead code  [x] C4 approved deps (pandas/pyarrow only)  [x] C5 ruff clean  [x] C6 module size (export.py 52, make_manifest.py 90)  [x] C7 no magic numbers  [x] C8 errors/logging (row guard, manifest, identifier errors)
TEST : [x] T1 red then green (plain 1 error -> 39 passed; Spark 13 errors -> 13 passed locally)  [x] T2 every listed edge case covered (Spark 13 + plain 15)  [x] T3 deterministic/fast  [x] T4 nothing weakened  [x] T5 coverage >= 90% (value: 97.32% on export + manifest; CI enforces transforms)  [x] T6 property tests (stages 5-6; N/A)  [x] T7 regressions (attrs/PlanMetrics, toPandas fallback)  [x] T8 failure paths (row guard, manifest missing/size/rows/hash, non-PlanMetrics TypeError)
SEC  : [x] S1 secrets  [x] S2 input validation (manifest rows/bytes/hash; row guard; identifiers)  [x] S3 forbidden calls/paths (no eval/exec; paths from script/repo)  [x] S4 SQL identifiers (notebooks validate)  [x] S5 supply chain (pinned; pip-audit clean)  [x] S6 untrusted text (N/A: no rendering)  [x] S7 least privilege (read Silver, write Gold/Volume)  [x] S8 fail closed (export aborts >= 1M; verify raises)  [x] S9 integrity/atomic (MANIFEST + atomic write; committed Parquet hashed)  [x] S10 limits (toPandas only after < 1M guard)  [x] S11 privacy (synthetic sample only)
PERF : [x] P1 measured vs budget (359,408 rows; 3.615 MB <= 25 MB; runtime not captured, budget <= 2 min)  [x] P2 Spark rules (one groupBy; aggregated frame; count guard before toPandas)  [x] P3 pandas rules (vectorized dtype casts; one write)  [x] P4 algorithms (linear 261-week gap scan)  [x] P5 app rules (N/A)
CTX  : [x] X1 read order  [x] X2 previous stage verified  [x] X3 no silent contract change (C3/C4 unchanged; type note added)  [x] X4 asked when unsure (Databricks errors/tracebacks)  [x] X5 handoff + commit  [x] X6 progress.md size
Final: [x] ruff format --check  [x] ruff check  [x] pytest green (non-spark + data locally; Gold Spark local; CI pending)  [x] gitleaks clean (staged tree; temp v8.29.1 binary)  [x] pip-audit clean
```
- Handoff: `build_weekly_cells` + export + manifest + notebooks; C3 and the Volume Parquet verified (359,408 rows, 0 gaps, D16-D20). Local non-spark + data tests green; CI Spark remains the gate. Details in Contracts/Numbers.

### Stage 4
- Built: `config/retail.yaml` (Stage 4 defaults); `engine/config.py` (`load_config`, frozen `Config`, `Config.data_file`); `engine/loader.py` (`load_cells` with manifest hash/size/rows check, validation, dtype conversion); `engine/detect.py` (`weekly_totals`, `add_expected`); `tests/test_config.py`, `tests/test_loader.py`, `tests/test_detect.py`.
- Tests: red 3 collection errors (modules missing) -> green 84 passed, 1 skipped in the three files (symlink test is Windows-limited); full non-spark suite 123 passed, 1 skipped, 40 Spark deselected. Coverage on the three modules 99.25% branch (config 98%, loader 100%, detect 100%).
- Verified 2026-12-07 on the real file: 359,408 rows / 261 weeks; 196 weeks evaluated; 6 flagged (3.06%, below the 10% stop); detection 0.015 s (budget 0.5 s), load 0.156 s. Flagged weeks: 2000-02-28, 2000-03-13, 2001-01-01, 2001-02-26, 2001-07-30, 2001-12-31 (synthetic noise, mixed signs).
- Gate checklist:
```
Gate checklist for Stage 4
CODE : [x] C1 minimal  [x] C2 readable  [x] C3 no dead code  [x] C4 approved deps (pandas/pyarrow/pyyaml; reuses pipeline.sqlutil)  [x] C5 ruff clean  [x] C6 module size (config 155 lines incl. constants, loader 86, detect 68)  [x] C7 no magic numbers (named constants)  [x] C8 errors/logging (ValueError/FileNotFoundError with clear messages)
TEST : [x] T1 red then green (3 collection errors -> 84 passed, 1 skipped)  [x] T2 every listed edge case covered (config, loader, detect)  [x] T3 deterministic/fast (2.4 s)  [x] T4 nothing weakened  [x] T5 coverage >= 90% (value: 99.25% branch)  [x] T6 property tests (stages 5-6; N/A)  [x] T7 regressions  [x] T8 failure paths (invalid config/data/manifest)
SEC  : [x] S1 secrets  [x] S2 input validation (config keys/types/ranges, file, manifest, columns)  [x] S3 forbidden calls/paths (yaml.safe_load; path confinement incl. symlinks; no eval)  [x] S4 SQL identifiers (config identifiers via safe_identifier)  [x] S5 supply chain (existing pins; no new deps)  [x] S6 untrusted text (N/A: no rendering)  [x] S7 least privilege (read-only loader)  [x] S8 fail closed (raises on any invalid input)  [x] S9 integrity/atomic (manifest sha256/rows/bytes verified on load)  [x] S10 limits (64 KB config; < 1,000,000 rows)  [x] S11 privacy (synthetic sample only)
PERF : [x] P1 measured vs budget (detection 0.015 s <= 0.5 s; numbers recorded)  [x] P2 Spark rules (N/A: no Spark)  [x] P3 pandas rules (vectorized; category dims; float64 money; one rolling per window)  [x] P4 algorithms (one groupby; O(weeks) rolling)  [x] P5 app rules (N/A)
CTX  : [x] X1 read order  [x] X2 previous stage verified (39 non-spark + 1 data)  [x] X3 no silent contract change (C9 filled; signatures recorded)  [x] X4 asked when unsure (N/A)  [x] X5 handoff + commit  [x] X6 progress.md size
Final: [x] ruff format --check  [x] ruff check  [x] pytest green (non-spark; Spark in CI)  [x] gitleaks clean (staged tree, v8.29.1)  [x] pip-audit clean (no new deps)
```
- Handoff (max 15 lines):
1. Stage 4 complete: `config/retail.yaml`, `engine/config.py`, `engine/loader.py`, `engine/detect.py` + tests.
2. `load_config(path) -> Config` is frozen; validates all 14 keys, types, ranges, identifiers, `.parquet` path confinement and the 64 KB limit; unknown/missing keys rejected.
3. `Config.data_file() -> Path` resolves `data_path` inside the repo.
4. `load_cells(config) -> DataFrame` verifies the manifest (sha256/rows/bytes), enforces < 1,000,000 rows, rejects nulls, negatives, non-positive units, duplicates, non-Monday dates and empty dimensions, then converts date32 to `datetime64` and dimensions to `category`.
5. `weekly_totals(cells, config) -> DataFrame` sums to one row per week and reindexes to a complete 7-day range (missing weeks NaN).
6. `add_expected(totals, config) -> DataFrame` follows Section 4 exactly: baseline by date shift, ratio, median growth `g` (needs >= history_weeks/2), expected, anomaly, modified z-score and the two-condition flag.
7. Output adds `baseline_revenue`, `ratio`, `growth_g`, `expected_revenue`, `anomaly`, `z_score`, `is_flagged` (NaN where history is too short; flag False).
8. Real data: 359,408 rows / 261 weeks; 196 evaluated; 6 flagged (3.06%); detection 0.015 s, load 0.156 s.
9. Flagged weeks: 2000-02-28, 2000-03-13, 2001-01-01, 2001-02-26, 2001-07-30, 2001-12-31 (mixed signs).
10. Decision D22 records the allowed `rolling(...).apply(raw=True)` median/MAD exception.
11. Local gates: `ruff format --check .`, `ruff check .`, `pytest -m "not spark" -q` (123 passed, 1 skipped); Stage 4 coverage 99.25%.
12. The symlink-escape test is skipped only on Windows; Linux CI covers it.
13. Run `pytest tests/test_config.py tests/test_loader.py tests/test_detect.py --cov=engine.config --cov=engine.loader --cov=engine.detect --cov-branch`.
14. Spark tests remain CI-only; no Spark code was added.
15. Next stage is Stage 5 (PVM); do not start it in this session.

### Stage 5
- Built: `engine/pvm.py` (`align_week`, `decompose`) + `tests/test_pvm.py`. Section 4 formulas; fully vectorized pandas, no row loops.
- Tests: red 1 collection error (module missing) -> green 32 passed; identity property 200 hypothesis examples; permutation and revenue-scaling properties; coverage 100% branch (96 statements, 22 branches). Full non-spark 155 passed, 1 skipped; data 2 passed.
- Verified on real data: first flagged week 2000-02-28, g=0.978675, 1,434 aligned cells; `align_week` + `decompose` best 0.0115 s (5 runs 0.0115-0.0129 s) vs 0.05 s; sum of effects == excess 4,476,205.69.
- Gate checklist:
```
Gate checklist for Stage 5
CODE : [x] C1 minimal  [x] C2 readable  [x] C3 no dead code  [x] C4 approved deps  [x] C5 ruff clean  [x] C6 module size (pvm.py 132 lines)  [x] C7 no magic numbers  [x] C8 errors/logging
TEST : [x] T1 red then green (1 collection error -> 32 passed)  [x] T2 every listed edge case covered  [x] T3 deterministic/fast  [x] T4 nothing weakened  [x] T5 coverage >= 90% (value: 100% branch)  [x] T6 property tests (identity 200 examples, permutation, scaling)  [x] T7 regressions  [x] T8 failure paths (NaN/inf/negative/revenue-without-units/missing baseline/non-Monday)
SEC  : [x] S1 secrets  [x] S2 input validation (required columns, finite, non-negative, revenue-without-units)  [x] S3 forbidden calls/paths (no eval/exec)  [x] S4 SQL identifiers (N/A: pandas only)  [x] S5 supply chain (no new deps)  [x] S6 untrusted text (N/A)  [x] S7 least privilege (read-only frames)  [x] S8 fail closed (raises ValueError)  [x] S9 integrity/atomic (N/A: no file writes)  [x] S10 limits (N/A: one week)  [x] S11 privacy (synthetic sample only)
PERF : [x] P1 measured vs budget (0.0115 s <= 0.05 s; numbers recorded)  [x] P2 Spark rules (N/A)  [x] P3 pandas rules (vectorized; category merge measured)  [x] P4 algorithms (one merge, no loops)  [x] P5 app rules (N/A)
CTX  : [x] X1 read order  [x] X2 previous stage verified (84 + 123 + 2)  [x] X3 no silent contract change (signatures recorded)  [x] X4 asked when unsure (N/A)  [x] X5 handoff + commit  [x] X6 progress.md size
Final: [x] ruff format --check  [x] ruff check  [x] pytest green  [x] gitleaks clean (staged tree; working-tree finding is the gitignored `.env` only)  [x] pip-audit clean (no new deps)
```
- Handoff (max 15 lines):
1. Stage 5 complete: `engine/pvm.py` with `align_week(cells, week, g, config)` and `decompose(aligned)` + 32 tests.
2. `align_week` requires a Monday week and finite non-negative `g`; baseline = `week - 7*baseline_lag_weeks` days; raises if the baseline week is missing.
3. Output columns: dimensions + `expected_units`, `expected_revenue`, `actual_units`, `actual_revenue`; outer join, missing filled 0, sorted by dimensions.
4. `decompose` adds `price`, `volume`, `mix`, `new_lost`; continuing = units > 0 on both sides; a zero-units side is new (`+actual_revenue`) or lost (`-expected_revenue`).
5. Identity holds exactly: `sum(price+volume+mix+new_lost) == sum(actual_revenue - expected_revenue)` (200 hypothesis examples; real week exact).
6. Edge cases covered: worked example both slices, no change, price/volume/mix-only, all new/lost/mixed, single cell, empty, `g=0`, invalid values, 1e12, permutation, scaling.
7. Coverage 100% branch on `engine/pvm.py`; full non-spark suite 155 passed, 1 skipped; data tests 2 passed.
8. Timing on real flagged week 2000-02-28 (1,434 cells): best 0.0115 s, budget 0.05 s.
9. No contract change; Stage 5 signatures recorded in Contracts; Decision D23 records zero-unit classification and two-week validation scope.
10. Run: `pytest tests/test_pvm.py --cov=engine.pvm --cov-branch`; `pytest -m "not spark"`; `pytest -m data`.
11. The only working-tree gitleaks finding is the gitignored `.env`; the staged tree must be clean at commit.
12. Next stage is Stage 6 (`engine/drivers.py::find_drivers`); do not start it in this session.

### Stage 6
- Built: `engine/drivers.py::find_drivers` implementing the 9-step algorithm (per-cell excess, 1..`max_depth` dimension-subset candidates, min share, same-sign, pre-prune cap, prune rules 1 and 2, top_k, per-slice PVM) + `tests/test_drivers.py`.
- Tests: red 1 collection error (module missing) -> green 27 passed; hypothesis properties (effects == excess, absolute-excess order, unique conditions, single-dimension partition sum); coverage 100% branch (143 statements, 58 branches). Full non-spark 182 passed, 1 skipped; data 2 passed.
- Verified on real data: first flagged week 2000-02-28 (1,434 aligned cells), `find_drivers` best 0.0606 s (5 runs 0.0606-0.0628) vs 0.2 s; drivers for 3 flagged weeks printed and readable; every driver's four effects sum to its excess.
- Gate checklist:
```
Gate checklist for Stage 6
CODE : [x] C1 minimal  [x] C2 readable  [x] C3 no dead code  [x] C4 approved deps (numpy/pandas only)  [x] C5 ruff clean  [x] C6 module size (drivers.py 204 lines; complexity is the required 9-step algorithm)  [x] C7 no magic numbers  [x] C8 errors/logging (ValueError with clear messages)
TEST : [x] T1 red then green (1 collection error -> 27 passed)  [x] T2 every listed edge case covered  [x] T3 deterministic/fast (hypothesis, fixed data)  [x] T4 nothing weakened (two test-code bugs fixed: wrong column name, tuple column index)  [x] T5 coverage >= 90% (value: 100% branch)  [x] T6 property tests (identity/order/unique/partition)  [x] T7 regressions (full non-spark suite)  [x] T8 failure paths (missing columns, NaN, infinite, negative, non-numeric anomaly)
SEC  : [x] S1 secrets  [x] S2 input validation (required columns, finite, non-negative)  [x] S3 forbidden calls/paths (boolean masks only; no query/eval)  [x] S4 SQL identifiers (N/A: pandas only)  [x] S5 supply chain (no new deps)  [x] S6 untrusted text (dimension values are data; matching by columns)  [x] S7 least privilege (read-only frames)  [x] S8 fail closed (raises ValueError)  [x] S9 integrity/atomic (N/A: no file writes)  [x] S10 limits (N/A: one week)  [x] S11 privacy (synthetic sample only)
PERF : [x] P1 measured vs budget (0.0606 s <= 0.2 s; numbers recorded)  [x] P2 Spark rules (N/A)  [x] P3 pandas rules (vectorized groupby, observed=True, category dims)  [x] P4 algorithms (7 groupings; pruning bounded by top_n_pre_prune, D24)  [x] P5 app rules (N/A)
CTX  : [x] X1 read order  [x] X2 previous stage verified (32 + 155 + 2)  [x] X3 no silent contract change (signature recorded)  [x] X4 asked when unsure (N/A)  [x] X5 handoff + commit  [x] X6 progress.md size
Final: [x] ruff format --check  [x] ruff check  [x] pytest green  [x] gitleaks clean (staged tree; working-tree finding is the gitignored `.env` only)  [x] pip-audit clean (no new deps)
```
- Handoff (max 15 lines):
1. Stage 6 complete: `engine/drivers.py::find_drivers(aligned, anomaly, config)` + 27 tests.
2. Steps in order: per-cell excess -> 1..`max_depth` dimension-subset candidates -> min share -> same sign -> top `top_n_pre_prune` -> prune rule 1 -> prune rule 2 -> top `top_k` -> per-slice PVM.
3. Candidate size = `max(expected, actual) / total_expected`; `total_expected == 0` keeps all (D25).
4. Rule 1 drops a parent when a more specific slice has `abs(excess) >= prune_ratio * abs(parent excess)`.
5. Rule 2 walks fewest-to-most conditions and drops a slice when a kept slice is more general.
6. Output columns: `rank`, `conditions`, one nullable column per configured dimension, `excess`, `share_of_anomaly`, `expected_value`, `actual_value`, `price_effect`, `volume_effect`, `mix_effect`, `new_lost_effect`.
7. Unfixed dimensions are null; matching always uses dimension columns, never `conditions` text; `conditions` is `dim=value` joined by ` & `.
8. Each driver's four effects sum exactly to its `excess`; `share_of_anomaly = excess / anomaly`.
9. Ties are deterministic (absolute excess desc, then conditions text asc).
10. Decision D24 records the allowed bounded pairwise pruning loops (`top_n_pre_prune <= 50`).
11. Real run: 2000-02-28 (1,434 cells) best 0.0606 s vs 0.2 s; drivers for 2000-02-28/2000-03-13/2001-01-01 printed.
12. Run: `pytest tests/test_drivers.py --cov=engine.drivers --cov-branch`; `pytest -m "not spark"`; `pytest -m data`.
13. Coverage 100% branch; full non-spark suite 182 passed, 1 skipped; gitleaks staged-tree clean.
14. 🧑 Confirm the format of the 3 printed drivers is readable (open issue recorded).
15. Next stage is Stage 7 (batch runner and output files); do not start it in this session.
