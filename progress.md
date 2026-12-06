# progress.md
> Agent memory. Read fully at the start of every session. Update at the end. Keep under about 300 lines: condense old stage entries, never delete Decisions or Contracts.

## Project snapshot (static)
WhyEngine: detect unusual weeks in weekly revenue (TPC-DS sample data), find driver slices, split into price/volume/mix, narrate, serve in a Streamlit app, Excel bridge, Tableau Public, Power BI. Free tier only.

## Environment (facts, not assumptions)
- Python version / OS: 3.12.0 / Windows 11 (win32)
- Spark version on Databricks (spark.version) / local PySpark: 4.2.0 (discovery) / PySpark 4.3.0 pinned in requirements-dev (local install deferred; not needed until Stage 2)
- Databricks catalog.schema: `workspace.whyengine` (target, confirmed 2026-12-06); source (read-only) `samples.tpcds_sf1`
- How pipeline code reaches Databricks (Git folder, or uploaded to workspace and added to sys.path): notebooks are self-contained (inline identifier check mirroring `pipeline/sqlutil.py`); no repo import required. Revisit if a Git folder is used later.
- LLM provider and model (if used): pending Stage 9

## Stage status
| Stage | Status | Commit | Verification command(s) |
|---|---|---|---|
| 0 | Done | stage 0: repo and tooling | `ruff check .`; `ruff format --check .`; `pytest -q` |
| 1 | Done | stage 1: bronze | `pytest tests/test_sqlutil.py`; `01_bronze.py` + `01_bronze_checks.py` passed in `workspace.whyengine` |

## Contracts (authoritative; change only through a Decision)
Copy of PLAN.md Section 3. Names are expected until Stage 1 verifies the real TPC-DS names; add function signatures as they are built.

| ID | Artifact | Produced in | Grain / key | Columns |
|---|---|---|---|---|
| C1 | `<catalog>.whyengine.bronze_store_sales`, `bronze_web_sales`, `bronze_catalog_sales`, `bronze_item`, `bronze_date_dim`, `bronze_customer_address` | Stage 1 | Same as source | Verified columns in "Stage 1 verified source columns" below (no `SELECT *`) |
| C2 | `<schema>.silver_sales` | Stage 2 | One cleaned sales line | `sale_date` DATE, `week_start` DATE (Monday), `channel` STRING (`store`/`web`/`catalog`), `category` STRING, `state` STRING, `units` BIGINT, `revenue` DECIMAL(18,2) |
| C3 | `<schema>.gold_weekly_cells` and `data/gold/weekly_cells.parquet` | Stage 3 | Unique `(week_start, channel, category, state)`, full weeks only, sparse (no zero-filled rows) | `week_start` date, `channel`, `category`, `state` strings, `units` int64, `revenue` float64 |
| C4 | `data/gold/MANIFEST.json` | Stage 3 (updated by later stages) | One entry per data file | `sha256`, `rows`, `bytes` |
| C5 | `data/gold/weekly_total.parquet` | Stage 7 | One row per week | `week_start`, `revenue`, `units`, `baseline_revenue`, `ratio`, `growth_g`, `expected_revenue`, `anomaly`, `z_score`, `is_flagged` (NaN where history is too short) |
| C6 | `data/gold/drivers.parquet` | Stage 7 | `(week_start, rank)`, rank 1..top_k | `week_start`, `rank`, `conditions`, one nullable column per configured dimension, `excess`, `share_of_anomaly`, `expected_value`, `actual_value`, `price_effect`, `volume_effect`, `mix_effect`, `new_lost_effect` |
| C7 | `data/gold/narratives.json` | Stage 9 | Key = `YYYY-MM-DD` | `{"text", "source": "template"|"llm", "input_hash"}` |
| C8 | `data/gold/validation.json` | Stage 8 | One file | parameters, seeds, metrics, runtime |
| C9 | `config/retail.yaml` | Stage 4 | One file | See Stage 4 |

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

## Open issues for the human
- Push the repo and confirm GitHub Actions is green; enable Dependabot alerts and secret scanning.
- Install PySpark 4.3.0 locally before Stage 2 if the Windows Spark tests must run there (CI covers Linux).
- Install the `gitleaks` binary (Appendix C tool) on PATH so the pre-commit hook runs; Stage 0 was verified with the v8.29.1 Windows binary.
- Default branch is `master`; rename to `main` before the Stage 12 Streamlit deploy if desired.
- Optional: report the Bronze build + checks runtime so it can be recorded (no explicit Stage 1 budget).
- A real-looking `LLM_API_KEY` exists in the gitignored `.env` (not committed). If that key was ever exposed outside your machine, rotate it.

## Stage entries
### Stage 0
- Built: Section 5 skeleton; `AGENTS.md`; `progress.md`; `pyproject.toml` (ruff, pytest markers, coverage); pinned `requirements.txt` and `requirements-dev.txt`; `.gitignore`; `.env.example`; `.streamlit/config.toml`; `.pre-commit-config.yaml` + `.gitleaks.toml`; `.github/workflows/ci.yml`; `.github/dependabot.yml`; `tests/test_repo_hygiene.py`; minimal `README.md`. No data or engine code.
- Tests: red 4 failed / 2 passed -> green 6 passed; coverage N/A (no stage modules yet; hygiene tests only).
- Gate checklist:
```
Gate checklist for Stage 0
CODE : [x] C1 minimal  [x] C2 readable  [x] C3 no dead code  [x] C4 approved deps  [x] C5 ruff clean  [x] C6 module size  [x] C7 no magic numbers  [x] C8 errors/logging
TEST : [x] T1 red then green (counts recorded)  [x] T2 every edge case covered  [x] T3 deterministic/fast  [x] T4 nothing weakened  [x] T5 coverage >= 90% (value: N/A - no stage modules)  [x] T6 property tests (stages 5-6)  [x] T7 regressions  [x] T8 failure paths
SEC  : [x] S1 secrets  [x] S2 input validation  [x] S3 forbidden calls/paths  [x] S4 SQL identifiers  [x] S5 supply chain  [x] S6 untrusted text  [x] S7 least privilege  [x] S8 fail closed  [x] S9 integrity/atomic  [x] S10 limits  [x] S11 privacy   (N/A where no code exists yet)
PERF : [x] P1 measured vs budget (numbers in progress.md)  [x] P2 Spark rules  [x] P3 pandas rules  [x] P4 algorithms  [x] P5 app rules
CTX  : [x] X1 read order  [x] X2 previous stage verified  [x] X3 no silent contract change  [x] X4 asked when unsure  [x] X5 handoff + commit  [x] X6 progress.md size
Final: [x] ruff format --check  [x] ruff check  [x] pytest green  [x] gitleaks clean (v8.29.1 binary, working tree: no leaks; hook needs binary on PATH)  [x] pip-audit clean
```
- Handoff (max 15 lines):
1. Stage 0 complete: skeleton, tooling, CI, memory files; no data/engine code.
2. Recreate the env: `python -m venv .venv`, then `.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt`.
3. Gates: `.\.venv\Scripts\python.exe -m ruff check .`, `... -m ruff format --check .`, `... -m pytest -q` (green locally).
4. CI runs the same on push with a read-only token; actions are pinned to commit SHAs.
5. Stage 1 needs the verified TPC-DS names pasted into `docs/discovery.md`.
6. `pipeline/__init__.py` exists; Spark transforms go in `pipeline/` during Stages 1-3.
7. `config/retail.yaml` is created in Stage 4 and is not present yet.
8. `data/gold/` stays empty until the Stage 3 export.
9. PySpark 4.3.0 is pinned but not installed locally (network aborted); install before Stage 2 Windows Spark tests.
10. gitleaks runs via pre-commit (`.pre-commit-config.yaml`, v8.29.1); install the binary on PATH, then `pre-commit install`.
11. Audit command: `.\.venv\Scripts\python.exe -m pip_audit`.
12. Human: push, confirm Actions green, enable Dependabot alerts + secret scanning.
13. Branch is `master`; rename to `main` before Stage 12 deploy if needed.
14. Contracts C1-C9 are copied from PLAN Section 3; names are expected until Stage 1 verifies them.
15. No engine/narrate/app logic exists yet.

### Stage 1
- Built: `pipeline/sqlutil.py` + `tests/test_sqlutil.py`; `pipeline/notebooks/01_discovery.py`; `docs/discovery.md` (filled); `pipeline/notebooks/01_bronze.py`; `pipeline/notebooks/01_bronze_checks.py`. Targets `workspace.whyengine.bronze_*`.
- Tests: red 1 collection error (module missing) -> green 18 passed; full suite 24 passed; coverage `pipeline/sqlutil.py` 100%. Notebook checks are human-run (no local Spark).
- Verified 2026-12-06: `01_bronze.py` created all six tables in `workspace.whyengine`; `01_bronze_checks.py` passed with source-matching counts and unique item/date/address keys.
- Gate checklist:
```
Gate checklist for Stage 1
CODE : [x] C1 minimal  [x] C2 readable  [x] C3 no dead code  [x] C4 approved deps  [x] C5 ruff clean  [x] C6 module size  [x] C7 no magic numbers  [x] C8 errors/logging
TEST : [x] T1 red then green (1 error -> 18 passed)  [x] T2 every edge case covered  [x] T3 deterministic/fast  [x] T4 nothing weakened  [x] T5 coverage >= 90% (value: 100% pipeline/sqlutil.py)  [x] T6 property tests (stages 5-6)  [x] T7 regressions  [x] T8 failure paths
SEC  : [x] S1 secrets (committed tree clean; local .env is gitignored)  [x] S2 input validation  [x] S3 forbidden calls/paths  [x] S4 SQL identifiers  [x] S5 supply chain  [x] S6 untrusted text  [x] S7 least privilege  [x] S8 fail closed  [x] S9 integrity/atomic (N/A: no committed data files)  [x] S10 limits (N/A)  [x] S11 privacy (synthetic sample only)
PERF : [x] P1 measured vs budget (source and Bronze counts match; runtime not captured)  [x] P2 Spark rules (column pruning; one count per table)  [x] P3 pandas rules (N/A)  [x] P4 algorithms (no row loops)  [x] P5 app rules (N/A)
CTX  : [x] X1 read order  [x] X2 previous stage verified  [x] X3 no silent contract change  [x] X4 asked when unsure  [x] X5 handoff + commit  [x] X6 progress.md size
Final: [x] ruff format --check  [x] ruff check  [x] pytest green  [x] gitleaks clean (staged tree; local .env ignored)  [x] pip-audit clean
```
- Handoff (max 15 lines):
1. Stage 1 complete: `safe_identifier` + Bronze verified in `workspace.whyengine`.
2. Verified source: `samples.tpcds_sf1`, Spark 4.2.0; all six tables exist; Contracts updated.
3. `pipeline/sqlutil.py::safe_identifier(name) -> str` rejects anything outside `^[A-Za-z_][A-Za-z0-9_]{0,62}$`.
4. Run `.\.venv\Scripts\python.exe -m pytest tests/test_sqlutil.py -q` (18 passed, 100% coverage).
5. Target is `workspace.whyengine`; both Bronze notebooks already use `CATALOG = "workspace"`.
6. Bronze was created and checks passed on 2026-12-06; re-run both after any change.
7. Bronze targets: `bronze_store_sales`, `bronze_web_sales`, `bronze_catalog_sales`, `bronze_item`, `bronze_date_dim`, `bronze_customer_address`.
8. Bronze row counts equal the source counts recorded in Numbers (verified).
9. Checks assert exact column lists and unique item/date/address keys.
10. Revenue Decision D5 = extended sales price; units = quantity.
11. Address Decision D6 = store `ss_addr_sk`, web `ws_bill_addr_sk`, catalog `cs_bill_addr_sk`.
12. Nulls are heavy in the facts (store about 129k); Stage 2 drops null/negative quantity or revenue.
13. The local `.env` is gitignored; gitleaks scans staged files, not it.
14. Stage 2 is next: build `build_silver` with Spark tests; C1 is confirmed.
15. No Silver/Gold/engine code exists yet; do not start Stage 2 in this session.
