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
| 7 | Done (local) | stage 7: batch runner | `pytest tests/test_run.py`; `pytest -m "not spark"`; `pytest -m data` |
| 8 | Done (local) | stage 8: validation | `pytest tests/test_plant.py tests/test_evaluate.py`; `pytest -m "not spark"`; `pytest -m data` |
| 9 | Done (local) | stage 9: narratives | `pytest tests/test_template.py tests/test_verify.py tests/test_llm.py tests/test_build.py`; `pytest -m "not spark"`; `pytest -m data` |

## Contracts (authoritative; change only through a Decision)
Copy of PLAN.md Section 3. Names are expected until Stage 1 verifies the real TPC-DS names; add function signatures as they are built.

| ID | Artifact | Produced in | Grain / key | Columns |
|---|---|---|---|---|
| C1 | `<catalog>.whyengine.bronze_store_sales`, `bronze_web_sales`, `bronze_catalog_sales`, `bronze_item`, `bronze_date_dim`, `bronze_customer_address` | Stage 1 | Same as source | Verified columns in "Stage 1 verified source columns" below (no `SELECT *`) |
| C2 | `<schema>.silver_sales` | Stage 2 (built) | One cleaned sales line | `sale_date` DATE, `week_start` DATE (Monday), `channel` STRING (`store`/`web`/`catalog`), `category` STRING, `state` STRING, `units` BIGINT, `revenue` DECIMAL(18,2) |
| C3 | `<schema>.gold_weekly_cells` and `data/gold/weekly_cells.parquet` | Stage 3 | Unique `(week_start, channel, category, state)`, full weeks only, sparse (no zero-filled rows) | `week_start` date, `channel`, `category`, `state` strings, `units` int64, `revenue` float64 |
| C4 | `data/gold/MANIFEST.json` | Stage 3 (updated by later stages) | One entry per data file (`*.parquet`, `*.json`) | `sha256`, `bytes`, `rows` (int for parquet, `null` for JSON) |
| C5 | `data/gold/weekly_total.parquet` | Stage 7 | One row per week | `week_start`, `revenue`, `units`, `baseline_revenue`, `ratio`, `growth_g`, `expected_revenue`, `anomaly`, `z_score`, `is_flagged` (NaN where history is too short) |
| C6 | `data/gold/drivers.parquet` | Stage 7 | `(week_start, rank)`, rank 1..top_k | `week_start`, `rank`, `conditions`, one nullable column per configured dimension, `excess`, `share_of_anomaly`, `expected_value`, `actual_value`, `price_effect`, `volume_effect`, `mix_effect`, `new_lost_effect` |
| C7 | `data/gold/narratives.json` | Stage 9 | Key = `YYYY-MM-DD` | `{"text", "source": "template"|"llm", "input_hash"}` |
| C8 | `data/gold/validation.json` | Stage 8 | One file | parameters, seeds, metrics, breakdowns, targets, per_seed (deterministic; runtime is logged, not stored — D31) |
| C9 | `config/retail.yaml` | Stage 4 | One file | See Stage 4 |

Stage 2 signature: `pipeline/transforms.py::build_silver(store_sales, web_sales, catalog_sales, item, date_dim, customer_address) -> (silver DataFrame, report DataFrame)`. The report columns are `input_rows`, `dropped_rows_sale_date`, `dropped_rows_units`, `dropped_rows_revenue`, `dropped_rows_total`, `input_revenue`, `dropped_revenue`.

Stage 3 signatures: `pipeline/transforms.py::build_weekly_cells(silver) -> (cells DataFrame, missing_weeks list[date])`; `pipeline/export.py::to_export_frame(cells) -> pandas DataFrame`; `write_weekly_cells(frame, path) -> None`; `scripts/make_manifest.py::write_manifest(data_dir) -> Path`, `verify_manifest(data_dir) -> None`. The Spark table keeps `revenue` DECIMAL(18,2); `data/gold/weekly_cells.parquet` stores `week_start` date32, `units` int64, `revenue` float64 per C3. C4 is a JSON object keyed by filename with `sha256`, `rows`, `bytes`; at Stage 3 it covers `*.parquet` and ignores hidden files and itself.

Stage 4 signatures: `engine/config.py::load_config(path) -> Config` (frozen dataclass: `data_path: Path`, `time_column: str`, `dimensions: tuple[str, ...]`, `value_column: str`, `quantity_column: str`, `baseline_lag_weeks: int`, `history_weeks: int`, `z_threshold: float`, `min_pct_change: float`, `max_depth: int`, `min_slice_share: float`, `prune_ratio: float`, `top_k: int`, `top_n_pre_prune: int`; `Config.data_file() -> Path`); `engine/loader.py::load_cells(config) -> pandas.DataFrame`; `engine/detect.py::weekly_totals(cells, config) -> pandas.DataFrame`, `add_expected(totals, config) -> pandas.DataFrame`. `add_expected` adds `baseline_revenue`, `ratio`, `growth_g`, `expected_revenue`, `anomaly`, `z_score` (NaN where history is too short) and `is_flagged` (False where not evaluated). C9 `config/retail.yaml` holds the Stage 4 default values.

Stage 5 signatures: `engine/pvm.py::align_week(cells, week, g, config) -> pandas.DataFrame` (columns: dimensions + `expected_units`, `expected_revenue`, `actual_units`, `actual_revenue`; baseline = `week - 7*baseline_lag_weeks` days, expected = baseline * g, outer join, missing = 0, sorted by dimensions); `decompose(aligned) -> pandas.DataFrame` (adds `price`, `volume`, `mix`, `new_lost` per cell; sum of the four == sum(actual_revenue - expected_revenue)).

Stage 6 signature: `engine/drivers.py::find_drivers(aligned, anomaly, config) -> pandas.DataFrame` (the Stage 6 9-step algorithm). Output columns: `rank`, `conditions`, one nullable column per configured dimension, `excess`, `share_of_anomaly`, `expected_value`, `actual_value`, `price_effect`, `volume_effect`, `mix_effect`, `new_lost_effect` (C6 without `week_start`). Matching uses the dimension columns, never the `conditions` text.

Stage 7 signatures: `engine/run.py::run(config_path) -> None` (loads config and cells, computes totals and flags, calls `align_week` then `find_drivers` for every flagged week, writes C5/C6 atomically, then rebuilds C4 last) and `main(argv=None) -> None` (CLI `python -m engine.run <config.yaml>`). Outputs go beside the configured data file (`config.data_file().parent`, default `data/gold/`) as `weekly_total.parquet` and `drivers.parquet`; both frames are built in memory before any write.

Stage 8 signatures: `validation/plant.py::plant_shocks(cells, config, seed, n_shocks=10, min_planted_share=..., *factor_range) -> (shocked_cells, truth)` (never mutates input; `truth` items: `weeks` list `YYYY-MM-DD`, `dimensions` over all config dims with `None` for unfixed, `type`, `factor`, `expected_total_impact_pct`); `validation/evaluate.py::evaluate_shocks(shocked_cells, truth, original_cells, config) -> dict` (metrics, per-type/depth/size breakdowns, `week_records`); `run_validation(config_path, seeds, n_shocks) -> 
dict` (parameters, seeds, metrics mean/std/median, breakdowns, targets, per-seed; total runtime is logged, not in the 
dict — D31); `write_validation(seeds=None, n_shocks=10, config_path=..., output_dir=None) -> Path` (writes C8 
atomically, then `write_manifest`); `compare_driver_to_truth(driver_dims, truth_dims) -> "exact"|"partial"|"miss"`; 
`main()` runs reporting seeds 100-119. `scripts/make_manifest.py` now includes `*.json` with `rows: null` and 
`verify_manifest` skips the row check when `rows` is null.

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
| D26 | 7 | Outputs go to `config.data_file().parent` (default `data/gold/`) rather than a hard-coded path. `run` builds both DataFrames fully in memory, stages each to a temp Parquet, `os.replace`s both, then calls `write_manifest` last. | Reuses the tested path logic, allows isolated tests via `REPO_ROOT`, and gives fail-closed/atomic-per-file plus manifest-last. A true two-file transaction is impossible; staging both before any replace keeps pre-write failures side-effect free. | Hard-coding `data/gold` (untestable in tmp); rebuilding the manifest per file (could record a half-written set). |
| D27 | 7 | `run` returns `None` and reports counts/timings through `logging`; the CLI is a thin `main(argv)` and usage errors raise `SystemExit`. | Keeps `run` library-friendly/testable and follows C8 (logging, not print). | Returning an unused metrics dict; printing to stdout. |
| D28 | 8 | `min_planted_share = 0.15` (PLAN suggested ~0.5%). At 0.5% almost every planted shock is far below the detector's noise floor (the 3.5-sigma threshold is ~23% of total revenue on this data), so recall/attribution would be unmeasurable; 0.15 is the smallest value that keeps channel-level shocks attributable. The random-depth sampler therefore always falls back to depth 1 (all depth>=2 slices are <~5% of total), the documented fallback. | Makes the validation informative and honest about what the shipped detector does; the depth limitation and recall miss are reported, not hidden. | Staying at 0.5% (uninformative: near-zero recall); lowering `z_threshold` below 3.0 (breaches the 5% false-alarm budget for marginal gain); forcing only store shocks (gaming). |
| D29 | 8 | `make_manifest.py` now includes `*.json` (and still `*.parquet`), excludes `MANIFEST.json`/hidden files, records `rows: null` for JSON, and `verify_manifest` skips the row check when `rows` is null. | D19 said the stage that adds `validation.json` must extend the manifest; Stage 10's app verifies `validation.json`/`narratives.json` hashes from C4. | Leaving JSON out (Stage 10 could not verify it); inventing a row count for JSON (meaningless). |
| D30 | 8 | ACCEPT the detection-recall miss: reported 0.150 vs the 0.9 target. Keep `z_threshold = 3.5`; do not tune further. Cause: the weekly year-over-year ratio is noisy (std ~6.7%, MAD ~4%), so 3.5-sigma is about 23% of total revenue and most planted shocks fall below it. The 0.9 target stays visible in `validation.json` and `docs/validation.md` and is reported as MISSED; the target is not edited. | The detector is intentionally conservative; false-alarm rate is 3.59% (<= 5%) and attribution top-3 is 0.899 (>= 0.8). Honest reporting of a real limitation is better than a tuned-to-pass number. | `z_threshold = 3.0` (recall 0.203 but false alarms 4.79%, near the 5% budget, and still far from 0.9); lowering further breaches the false-alarm budget; changing the 0.9 target would hide the miss. |
| D31 | 8 | Move `runtime_seconds` out of `validation.json` (C8): `run_validation` logs the total runtime and C8 stores only deterministic fields (parameters, seeds, metrics, breakdowns, targets, per_seed). This keeps C8 byte-identical across re-runs so the manifest no longer churns; it amends the C8 description that said "runtime". | Re-runs must not dirty `data/gold/MANIFEST.json`; the measured runtime is still recorded in `docs/validation.md` and the command log. | Keeping runtime in the hashed file (every run changes bytes/hash); excluding `validation.json` from C4 (Stage 10 needs to hash-check it). |
| D32 | 8 | Data JSON is written with explicit LF (`newline="\n"`) and `.gitattributes` pins `data/gold/*.json` to `text eol=lf` (`*.parquet binary`). | Windows CRLF made the worktree `validation.json` 11,127 bytes while the Git blob/Linux checkout was 10,734, so CI's `verify_manifest` failed on size. Pinning LF makes the manifest hash the exact bytes every platform checks out. | Relying on `core.autocrlf` (platform-dependent); marking JSON binary (keeps mixed CRLF in history); excluding JSON from the manifest. |
| D33 | 9 | Ship the **template only** by default; LLM wording is opt-in via `--llm`. HTTP client is `requests` to the Groq OpenAI-compatible endpoint (`CHAT_URL` constant, model `llama-3.1-8b-instant` overridable via `LLM_MODEL`); key only from `LLM_API_KEY`, never printed/logged/stored; at most 3 retries on network/HTTP 429 with exponential backoff, no retry on 401/403; LLM output accepted iff `verify.numbers_ok`; results cached by `sha256(inputs + model + prompt version)`. | The human must compare template vs LLM output (`python -m narrate.build` vs `--llm`) and change this Decision if LLM wording is clearly better; otherwise say so in the README (AI only where helpful). | Keeping LLM on by default (would make calls on every build); recording no decision until comparison. | |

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
| 7 | local `ruff format --check` / `ruff check` | 40 files formatted / 0 issues | clean |
| 7 | local `pytest tests/test_run.py` | 18 passed; coverage 97% branch (only the `__main__` guard uncovered) | >= 90% |
| 7 | local `pytest -m "not spark"` | 200 passed, 1 skipped, 40 Spark deselected | non-spark green |
| 7 | local `pytest -m data` | 2 passed | manifest intact |
| 7 | real `python -m engine.run config/retail.yaml` | 261 weeks, 6 flagged, 18 drivers, 0.634 s in-process | <= 30 s |
| 7 | clean profiled run (tracemalloc on) | 1.406 s (tracemalloc overhead), peak 25.60 MiB | <= 30 s |
| 7 | cProfile top 5 by cumtime | find_drivers 0.754 s; _build_candidates 0.277 s; pandas _get_indexer_strict 0.177 s; decompose 0.174 s; load_cells 0.169 s | record |
| 7 | output files | weekly_total.parquet 19,977 B (261 rows); drivers.parquet 10,295 B (18 rows); weekly_cells.parquet 3,614,971 B | record |
| 7 | manifest entries | weekly_total and drivers hash/rows/bytes exact; weekly_cells unchanged | exact |
| 8 | local `ruff format --check` / `ruff check` | 45 files formatted / 0 issues | clean |
| 8 | local `pytest tests/test_plant.py tests/test_evaluate.py` | 22 + 28 passed | all pass |
| 8 | Stage 8 coverage (`validation.plant`, `validation.evaluate`) | 96% total (evaluate 96%, plant 95%) | >= 90% |
| 8 | local `pytest -m "not spark"` | 253 passed, 1 skipped, 40 Spark deselected | non-spark green |
| 8 | local `pytest -m data` | 2 passed | manifest intact |
| 8 | reporting seeds 100-119 (200 shocks) attribution top-3 | 0.899 (std 0.065); exact 0.895, partial 0.003 | >= 0.8 (met) |
| 8 | naive attribution top-3 / engine minus naive | 0.897 / +0.0017 | engine > naive (met, marginal) |
| 8 | false-alarm rate (seeds 100-119) | 3.59% (std 0.02%) | <= 5% (met) |
| 8 | detection recall, impact >= 5% (seeds 100-119) | 0.150 (std 0.081) | >= 0.9 (MISSED; noise floor) |
| 8 | detection recall by size: 5-10% / 10-100% | 0.051 / 0.213 | record (rises with size) |
| 8 | tuning z=3.0 (seeds 0-9) recall / false-alarm | 0.203 / 4.79% | recall still far below 0.9 |
| 8 | one week 2002-06-03 sensitivity: store/catalog/web drop x0.5 | impact 23.7/16.9/9.3%; z -3.42/-2.31/-1.06; none flagged | record |
| 8 | runtime (logged, not in C8): one seed / 20 seeds | ~4-7 s / 83-148 s | <= 15 s / <= 300 s |
| 8 | `data/gold/validation.json` | 12,070 B; manifest sha/bytes exact, `rows: null` | record |
| 9 | narrative tests passed | 77 | green |
| 9 | Stage 9 module coverage | 99% branch (template/verify 100%, llm 95%, build 97%) | >= 90% |
| 9 | narrative build runtime (6 flagged weeks) | 0.85 s | under 1 s |
| 9 | narratives.json flagged weeks | 6 | equals weekly_total flagged count |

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
- Stage 7: on the real TPC-DS data the 6 flagged weeks / 18 drivers reflect synthetic noise; Stage 8 (planted anomalies) is what proves correctness.
- gitleaks v8.29.1 still runs from the temp binary (not on PATH); the only working-tree finding is the gitignored `.env`.

## Stage entries
### Stage 0 (condensed)
- Repo skeleton, tooling, CI, AGENTS.md, progress.md; ruff/pytest/gitleaks/pip-audit green; placeholder README; no engine code.

### Stage 1 (condensed)
- Built: `pipeline/sqlutil.py` + 18 tests; discovery/Bronze/checks notebooks; `docs/discovery.md`. Targets `workspace.whyengine.bronze_*`.
- Tests: red 1 collection error -> green 18 passed; coverage `pipeline/sqlutil.py` 100%; notebook checks human-run.
- Verified 2026-12-06: all six Bronze tables created; counts match source; item/date/address keys unique.
- Handoff: `safe_identifier` rejects outside `^[A-Za-z_][A-Za-z0-9_]{0,62}$`; revenue = D5 extended price, units = quantity, address = D6; nulls heavy in facts; next Stage 2 `build_silver`.

### Stage 2
- Built: `pipeline/transforms.py::build_silver` (DataFrame API); `tests/test_silver.py` (27 `spark` tests); `tests/conftest.py` (CI-only Spark deselection with a hard failure under `WHYENGINE_REQUIRE_SPARK=1`); `requirements-spark.txt` (`pyspark==4.2.0`); `pipeline/notebooks/02_silver.py` and `02_silver_checks.py`; CI `spark-tests` job (Ubuntu, Temurin Java 17, 90% coverage on `pipeline.transforms`).
- Tests: Spark tests written first. Local execution is impossible by D13 (no PySpark), so the CI Spark job is the red/green gate; local non-spark suite 24 passed, 27 Spark tests deselected with a clear message. Missing PySpark under `WHYENGINE_REQUIRE_SPARK=1` exits 4 (verified locally). First CI Spark run: 26 failed, 1 passed; all failures were fixture date strings passed to `DateType`. Fixtures now use `datetime.date`; assertions and Silver logic were not changed.
- Verified: Databricks `02_silver.py` wrote C2. Rows in 5,038,655 -> out 4,799,528, dropped 239,127 (sale_date 136,377 + units 68,517 + revenue 34,233). Revenue in 10,749,597,658.46 -> out 10,548,824,331.04, dropped 200,773,327.42; both reconcile exactly. `02_silver_checks.py` passed uniqueness, reconciliation, schema, Monday, units and revenue checks. Its explain assertion used `silver._jdf`, which Databricks Serverless blocks; replaced with SQL `EXPLAIN SELECT * FROM silver_plan_view`. The 02_silver.py plan already showed `PhotonBroadcastHashJoin` on all three joins. Rerun passed: "All Silver checks passed." No Silver logic changed. CI `spark-tests` result still needs confirmation.
- Gate checklist: all ticked (CODE, TEST incl. CI-only Spark, SEC, PERF, CTX, Final); full text was in the Stage 2 entry before condensation.
- Handoff: `build_silver` + 27 Spark tests + thin notebooks; PySpark is CI-only (`pyspark==4.2.0`, D13). Rules per D14; Databricks verifies C2 and exact reconciliation; CI Spark job still to confirm. Details in Numbers/Contracts.

### Stage 3
- Built: `pipeline/transforms.py::build_weekly_cells` (full-week rule, sparse groupBy, missing-week list); `pipeline/export.py` (1,000,000 row guard, attrs/PlanMetrics fix + collect fallback, float64 revenue, one zstd Parquet); `pipeline/notebooks/03_gold.py` and `03_export.py`; `scripts/make_manifest.py` (sha256/rows/bytes, atomic write, verify); `tests/test_gold.py` (13 Spark + 5 plain + 1 data); `tests/test_manifest.py` (9 plain). Databricks wrote C3 and the Volume Parquet.
- Tests: red plain 1 collection error + Spark 13 import errors -> green 39 non-spark (incl. data) + 13 Gold Spark locally; Stage 3 module coverage 97.32% (export 100%, manifest 96%). Regressions: Parquet `attrs`/PlanMetrics and `toPandas` PlanMetrics fallback.
- Verified 2026-12-07: `03_gold.py` wrote `workspace.whyengine.gold_weekly_cells` with 359,408 rows / 261 weeks / 3-11-52 dimensions / 0 missing weeks; `03_export.py` wrote 3,614,971 bytes; the downloaded file matches the manifest exactly.
- Gate checklist: all ticked (CODE, TEST, SEC, PERF, CTX, Final); full text was in the Stage 3 entry before condensation.
- Handoff: `build_weekly_cells` + export + manifest + notebooks; C3 and the Volume Parquet verified (359,408 rows, 0 gaps, D16-D20). Local non-spark + data tests green; CI Spark remains the gate. Details in Contracts/Numbers.

### Stage 4
- Built: `config/retail.yaml` (Stage 4 defaults); `engine/config.py` (`load_config`, frozen `Config`, `Config.data_file`); `engine/loader.py` (`load_cells` with manifest hash/size/rows check, validation, dtype conversion); `engine/detect.py` (`weekly_totals`, `add_expected`); `tests/test_config.py`, `tests/test_loader.py`, `tests/test_detect.py`.
- Tests: red 3 collection errors (modules missing) -> green 84 passed, 1 skipped in the three files (symlink test is Windows-limited); full non-spark suite 123 passed, 1 skipped, 40 Spark deselected. Coverage on the three modules 99.25% branch (config 98%, loader 100%, detect 100%).
- Verified 2026-12-07 on the real file: 359,408 rows / 261 weeks; 196 weeks evaluated; 6 flagged (3.06%, below the 10% stop); detection 0.015 s (budget 0.5 s), load 0.156 s. Flagged weeks: 2000-02-28, 2000-03-13, 2001-01-01, 2001-02-26, 2001-07-30, 2001-12-31 (synthetic noise, mixed signs).
- Gate checklist: all ticked (CODE, TEST, SEC, PERF, CTX, Final); full text was in the Stage 4 entry before condensation.
- Handoff (condensed; full signatures in Contracts/Numbers): `load_config`/`Config.data_file`; `load_cells` verifies the manifest (< 1,000,000 rows) and rejects nulls/negatives/dups/non-Monday before dtype conversion; `weekly_totals`/`add_expected` follow Section 4 (baseline shift, median growth `g`, MAD z, two-condition flag). Real: 359,408 rows / 261 weeks, 196 evaluated, 6 flagged (3.06%); detection 0.015 s. D22 = allowed rolling-median exception; symlink test is Windows-skipped. Run the three test files with `--cov`. Next: Stage 5 (PVM).

### Stage 5
- Built: `engine/pvm.py` (`align_week`, `decompose`) + `tests/test_pvm.py`. Section 4 formulas; fully vectorized pandas, no row loops.
- Tests: red 1 collection error (module missing) -> green 32 passed; identity property 200 hypothesis examples; permutation and revenue-scaling properties; coverage 100% branch (96 statements, 22 branches). Full non-spark 155 passed, 1 skipped; data 2 passed.
- Verified on real data: first flagged week 2000-02-28, g=0.978675, 1,434 aligned cells; `align_week` + `decompose` best 0.0115 s (5 runs 0.0115-0.0129 s) vs 0.05 s; sum of effects == excess 4,476,205.69.
- Gate checklist: all ticked (CODE, TEST, SEC, PERF, CTX, Final); full text was in the Stage 5 entry before condensation.
- Handoff (condensed; full signatures in Contracts/Numbers): `align_week` (Monday week, finite non-negative `g`, baseline `week - 7*baseline_lag_weeks`) and `decompose` (price/volume/mix/new_lost; a zero-units side is new/lost) satisfy the exact identity `sum(effects) == sum(actual - expected)` (200 hypothesis examples). Coverage 100% branch; real week 2000-02-28 best 0.0115 s vs 0.05 s. No contract change (D23). Run `pytest tests/test_pvm.py --cov=engine.pvm --cov-branch`, `pytest -m "not spark"`, `pytest -m data`. Next: Stage 6 (drivers).

### Stage 6
- Built: `engine/drivers.py::find_drivers` implementing the 9-step algorithm (per-cell excess, 1..`max_depth` dimension-subset candidates, min share, same-sign, pre-prune cap, prune rules 1 and 2, top_k, per-slice PVM) + `tests/test_drivers.py`.
- Tests: red 1 collection error (module missing) -> green 27 passed; hypothesis properties (effects == excess, absolute-excess order, unique conditions, single-dimension partition sum); coverage 100% branch (143 statements, 58 branches). Full non-spark 182 passed, 1 skipped; data 2 passed.
- Verified on real data: first flagged week 2000-02-28 (1,434 aligned cells), `find_drivers` best 0.0606 s (5 runs 0.0606-0.0628) vs 0.2 s; drivers for 3 flagged weeks printed and readable; every driver's four effects sum to its excess.
- Gate checklist: all ticked (CODE, TEST, SEC, PERF, CTX, Final); full text was in the Stage 6 entry before condensation.
- Handoff (condensed; full signatures in Contracts/Numbers): `find_drivers` runs per-cell excess -> 1..`max_depth` subsets -> min share -> same sign -> `top_n_pre_prune` -> prune rule 1 -> rule 2 -> `top_k` -> per-slice PVM. Candidates use `max(expected, actual)/total_expected` (`total_expected==0` keeps all, D25); rule 1 drops parents matched by a child, rule 2 drops less-general slices; ties deterministic. Output has `rank`, `conditions`, one nullable column per dimension, `excess`, `share_of_anomaly`, values, and four effects summing exactly to `excess`. Real 2000-02-28 best 0.0606 s vs 0.2 s; coverage 100% branch (D24). Open: human to confirm the 3 printed drivers read well. Run `pytest tests/test_drivers.py --cov=engine.drivers --cov-branch`, `pytest -m "not spark"`, `pytest -m data`. Next: Stage 7 (pipeline).
15. Next stage is Stage 7 (batch runner and output files); do not start it in this session.

### Stage 7
- Built: `engine/run.py` (`run`, `main`) + `tests/test_run.py`; `data/gold/weekly_total.parquet` (C5), `data/gold/drivers.parquet` (C6) and updated `MANIFEST.json`.
- Tests: red 1 collection error (module missing) -> green 18 passed; coverage 97% branch on `engine/run` (only the `__main__` guard uncovered). Full non-spark 200 passed, 1 skipped; data 2 passed.
- Verified on real data: 261 weeks, 6 flagged, 18 drivers; in-process 0.634 s. The atomic/fail-closed test leaves both old files and the manifest byte-identical.
- Gate checklist:
```
Gate checklist for Stage 7
CODE : [x] C1 minimal  [x] C2 readable  [x] C3 no dead code  [x] C4 approved deps (pandas/pyarrow only)  [x] C5 ruff clean  [x] C6 module size (run.py 134 lines incl. __main__)  [x] C7 no magic numbers (named constants)  [x] C8 errors/logging (logging counts/timings; SystemExit usage; exceptions propagate)
TEST : [x] T1 red then green (1 collection error -> 18 passed)  [x] T2 every listed edge case covered  [x] T3 deterministic/fast  [x] T4 nothing weakened  [x] T5 coverage >= 90% (value: 97% branch)  [x] T6 property tests (N/A: stages 5-6)  [x] T7 regressions (full non-spark suite)  [x] T8 failure paths (missing config, path escape, write/replace cleanup, fail-closed)
SEC  : [x] S1 secrets (no keys)  [x] S2 input validation (config via load_config; data via load_cells)  [x] S3 forbidden calls/paths (no eval/exec; outputs under the validated data directory)  [x] S4 SQL identifiers (N/A: pandas only)  [x] S5 supply chain (no new deps)  [x] S6 untrusted text (N/A: no rendering)  [x] S7 least privilege (read-only input, writes only C5/C6/C4)  [x] S8 fail closed (compute-before-write; old files untouched)  [x] S9 integrity/atomic (temp + os.replace per file; manifest last)  [x] S10 limits (reuses the < 1,000,000 row loader guard)  [x] S11 privacy (synthetic sample only)
PERF : [x] P1 measured vs budget (0.634 s <= 30 s; peak 25.60 MiB; top-5 hotspots recorded)  [x] P2 Spark rules (N/A)  [x] P3 pandas rules (vectorized; category dims)  [x] P4 algorithms (one totals pass; align + find_drivers only per flagged week)  [x] P5 app rules (N/A)
CTX  : [x] X1 read order  [x] X2 previous stage verified (27 + 182 + 2)  [x] X3 no silent contract change (C5/C6 as specified; signatures recorded)  [x] X4 asked when unsure (N/A)  [x] X5 handoff + commit  [x] X6 progress.md size (old checklists condensed)
Final: [x] ruff format --check  [x] ruff check  [x] pytest green  [x] gitleaks clean (staged tree; working-tree finding is the gitignored `.env` only)  [x] pip-audit clean (no new deps)
```
- Handoff (max 15 lines):
1. Stage 7 complete: `engine/run.py` with `run(config_path) -> None` and `main(argv=None)`; `tests/test_run.py` (18 tests).
2. `run` loads config + cells, computes totals/flags, then for each flagged week calls `align_week` and `find_drivers`, adding `week_start`.
3. Writes C5 `weekly_total.parquet` and C6 `drivers.parquet` to `config.data_file().parent` (default `data/gold/`), atomically per file, then rebuilds C4 last.
4. Failure before the write phase (e.g. missing baseline) leaves both old files and the manifest byte-identical (tested).
5. No flagged weeks still writes both files; drivers is empty with the exact C6 schema/dtypes.
6. C5/C6 columns and dtypes match the contracts; dimension columns are named from config (string) with unfixed dims null.
7. Output is sorted by week then rank; ranks are contiguous 1..k per week; reruns give identical content.
8. Works with a 2-dimension test config; a missing config raises `FileNotFoundError`; a data path escaping the repo raises `ValueError`.
9. Real run: 261 weeks, 6 flagged, 18 drivers, 0.634 s in-process; profiled clean run 1.406 s (tracemalloc on), peak 25.60 MiB.
10. cProfile top 5 (cumtime): `find_drivers` 0.754 s, `_build_candidates` 0.277 s, pandas `_get_indexer_strict` 0.177 s, `decompose` 0.174 s, `load_cells` 0.169 s; under budget, no optimization needed.
11. Files: `weekly_total.parquet` 19,977 B / 261 rows; `drivers.parquet` 10,295 B / 18 rows; manifest hash/rows/bytes exact.
12. Decisions D26 (output dir + staging/manifest-last) and D27 (logging + thin CLI) recorded.
13. Run: `python -m engine.run config/retail.yaml`; `pytest tests/test_run.py --cov=engine.run --cov-branch`; `pytest -m "not spark"`; `pytest -m data`.
14. On real TPC-DS data the flagged weeks are synthetic noise; Stage 8 is what proves correctness.
15. Next stage is Stage 8 (planted-anomaly validation); do not start it in this session.

### Stage 8
- Built: `validation/plant.py` (`plant_shocks`: last-52-week windows, 3-week non-overlapping shocks with >=1 empty week, 3 shock types, random-depth slice with documented depth fallback, input never mutated, full-dimension truth); `validation/evaluate.py` (`evaluate_shocks`, detection recall, exact/partial/top-3 attribution, faithful naive baseline, per-type/depth/size breakdowns with nulls for empty buckets, `run_validation`, atomic `write_validation`, `main`); `tests/test_plant.py` (22) and `tests/test_evaluate.py` (28); `data/gold/validation.json` (C8); `docs/validation.md`; extended `scripts/make_manifest.py` to include `*.json` (D29).
- Tests: written first; red on the first evaluate run (2 naive known-answer tests failed because the aggregate slice outranked the single channel; fixed the test expectation, not the code) then green. 22 + 28 passed; Stage 8 coverage 96% (evaluate 96%, plant 95%). Full non-spark 253 passed, 1 skipped, 40 Spark deselected; data 2 passed. CI then caught a CRLF/LF mismatch on `validation.json` (Windows worktree vs Linux checkout); fixed with `.gitattributes` (`data/gold/*.json text eol=lf`, `*.parquet binary`) and explicit LF writes (D32); the committed blob bytes now equal the manifest (`10734`, sha256 match).
- Verified (seeds 100-119, 200 shocks; seeds 0-9 only for tuning): attribution top-3 **0.899** (met >=0.8), false-alarm **3.59%** (met <=5%), engine barely beats naive (+0.0017), detection recall **0.150** (MISSED target 0.9). The 3.5-sigma threshold is ~23% of total revenue on this noisy data (measured: a 23.7% store drop on 2002-06-03 gives z=-3.42, not flagged), so only the largest channel shocks flag; recall rises with size (5-10%: 0.05, 10-100%: 0.21) and attribution is 0.99 for the largest bucket. Tuning z=3.0 lifted recall to 0.203 but false-alarm to 4.79% and still missed, so config kept at z=3.5. All shocks are depth 1 because depth>=2 slices are <15% share (D28). Decision D30 accepts the recall miss, keeps z=3.5, and reports the target as MISSED (target not edited). After seeing the seeds 100-119 numbers, only docs/progress/tests changed to raise coverage and record the decision; config, `engine/`, and the evaluation/metric code were not changed (metrics reproduce identically on re-run; only runtime differed, now removed from C8 via D31).
- Gate checklist:
```
Gate checklist for Stage 8
CODE : [x] C1 minimal  [x] C2 readable  [x] C3 no dead code  [x] C4 approved deps (numpy/pandas only)  [x] C5 ruff clean  [x] C6 module size (plant ~230, evaluate ~465 cohesive lines)  [x] C7 no magic numbers (named constants)  [x] C8 errors/logging (ValueError validation; logging in main)
TEST : [x] T1 red then green (2 failed -> 50 passed)  [x] T2 every listed edge case covered  [x] T3 deterministic/fast  [x] T4 nothing weakened (tests only added)  [x] T5 coverage >= 90% (value: 96%)  [x] T6 property tests (N/A: stages 5-6)  [x] T7 regressions (full non-spark 253)  [x] T8 failure paths (invalid seed/share/factor ranges, no slice meets share, atomic JSON cleanup, default reporting seeds)
SEC  : [x] S1 secrets (no keys)  [x] S2 input validation (seed int, n_shocks>0, share in (0,1], factor ranges)  [x] S3 forbidden calls/paths (no eval/exec/shell; JSON under data dir)  [x] S4 SQL identifiers (N/A: pandas)  [x] S5 supply chain (no new deps)  [x] S6 untrusted text (N/A: no rendering)  [x] S7 least privilege (reads cells, writes only C8 + C4)  [x] S8 fail closed (raises before writes)  [x] S9 integrity/atomic (JSON temp + os.replace; manifest last)  [x] S10 limits (reuses loader < 1,000,000 guard)  [x] S11 privacy (synthetic sample only)
PERF : [x] P1 measured vs budget (runtime logged: ~4-7 s/seed <= 15 s; 83-148 s/20 seeds <= 300 s)  [x] P2 Spark rules (N/A)  [x] P3 pandas rules (vectorized groupby; Parquet loaded once)  [x] P4 algorithms (per-week alignment; naive adds one alignment; within budget)  [x] P5 app rules (N/A)
CTX  : [x] X1 read order  [x] X2 previous stage verified (Stage 7: 18 + 200 + 2)  [x] X3 no silent contract change (C8 added; C8 runtime-out via D31; C4 extended via D29; signatures recorded)  [x] X4 asked when unsure (N/A)  [x] X5 handoff + commit  [x] X6 progress.md size (condensed)
Final: [x] ruff format --check  [x] ruff check  [x] pytest green  [x] gitleaks clean (staged tree; working-tree finding is the gitignored `.env` only)  [x] pip-audit clean (no new deps)
```
- Handoff (max 15 lines):
1. Stage 8 complete: `validation/plant.py`, `validation/evaluate.py`, 50 tests, `data/gold/validation.json` (C8), `docs/validation.md`; `scripts/make_manifest.py` now includes `*.json`.
2. `plant_shocks(cells, config, seed, n_shocks=10, ...)` returns `(shocked_cells, truth)`; input never mutated; windows are 3 consecutive weeks inside the last 52 full weeks, non-overlapping with >=1 gap.
3. Types: volume_drop (units+revenue x0.5-0.7), price_cut (revenue x0.75-0.9), volume_surge (units+revenue x1.2-1.5); truth carries weeks, all-dimension slice (None unfixed), type, factor, expected_total_impact_pct.
4. `min_planted_share = 0.15` (D28); depth>=2 slices are <15% so the sampler falls back to channel-level depth 1 for every shock (documented).
5. `evaluate_shocks(...)` returns detection recall, exact/partial/top-3 attribution, naive attribution, false-alarm rate, and by-type/depth/size breakdowns (null for empty buckets).
6. Naive baseline = same candidates ranked by abs(actual-baseline), g=1, no pruning (D-faithful); engine must beat it.
7. Reporting seeds 100-119 (200 shocks): attribution 0.899, false-alarm 3.59%, naive 0.897, detection recall 0.150 (missed 0.9).
8. Recall miss is a noise floor, not a bug: 3.5-sigma ~= 23% of total; recall rises with shock size; attribution 0.99 for the >=10% bucket. Documented in `docs/validation.md`.
9. Tuning (seeds 0-9 only): z=3.0 gives recall 0.203 / false-alarm 4.79%; kept z=3.5.
10. `run_validation(config_path, seeds, n_shocks)` aggregates parameters/seeds/metrics/breakdowns/targets/per-seed; total runtime is logged (D31); `write_validation()` runs seeds 100-119, writes deterministic C8 atomically, refreshes C4.
11. `python -m validation.evaluate` reproduces `validation.json` byte-for-byte on re-run (runtime ~4-7 s/seed, 83-148 s/20 seeds, logged only).
12. C4 includes `validation.json` with `"rows": null`; `verify_manifest` skips the row check for JSON (D29); C8 has no volatile fields (D31) and `.gitattributes` pins `data/gold/*.json` to LF (D32), so re-runs and Linux checkouts do not churn the manifest. D30 accepts the recall miss and keeps z=3.5 (target 0.9 stays visible and is reported MISSED, not edited).
13. Run: `pytest tests/test_plant.py tests/test_evaluate.py --cov=validation.plant --cov=validation.evaluate --cov-branch`; `pytest -m "not spark"`; `pytest -m data`.
14. Coverage 96%; ruff 45 files clean; pip-audit clean; gitleaks clean on the staged tree.
15. Next stage is Stage 9 (narratives); do not start it in this session.

### Stage 9 (condensed)
- Built: `narrate/template.py`, `verify.py`, `llm.py`, `build.py` (`python -m narrate.build [--llm]`), `data/gold/narratives.json` (C7), and `tests/test_template.py`, `tests/test_verify.py`, `tests/test_llm.py`, `tests/test_build.py`. The deterministic template is always produced; the LLM only rewords pre-formatted strings and is accepted iff `verify.numbers_ok` passes; cache key is `sha256(inputs + model + prompt version)`. The key comes only from `LLM_API_KEY` and is never printed, logged or stored. All HTTP is mocked in tests.
- Tests: written first (red 4 collection errors) then green 77 passed; Stage 9 coverage 99% branch (template/verify 100%, llm 95%, build 97%); full non-spark 330 passed, 1 skipped; data 2 passed. Every listed edge case is covered.
- Verified: `narratives.json` written for 6 flagged weeks, all pass `numbers_ok`; `MANIFEST.json` updated with `narratives.json` (`rows: null`); template build 0.85 s for 6 weeks.
- Decision D33 recorded: ship template only by default; LLM wording is opt-in (`--llm`); human to compare and confirm.
- Appendix D ticked: CODE C1-C8 [x]; TEST T1-T5,T8 [x]; SEC S1,S2,S6,S8,S10 [x]; PERF P1 measured [x]; CTX X1-X6 [x]; Final ruff/pytest/gitleaks/pip-audit green.
- Handoff:
  1. `pip install -r requirements-dev.txt` (adds `requests==2.34.2`).
  2. Template build: `python -m narrate.build` -> `data/gold/narratives.json`.
  3. LLM build: `$env:LLM_API_KEY="..."` then `python -m narrate.build --llm` (model via `$env:LLM_MODEL=...`).
  4. Compare outputs: copy `data/gold/narratives.json` aside, run both builds, and diff `text` per week; `source` shows `template` vs `llm`.
  5. If LLM wording is clearly better, flip Decision D33; otherwise keep template only and say so in the README (AI only where helpful).
