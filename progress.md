# progress.md
> Agent memory. Read fully at the start of every session. Update at the end. Keep under about 300 lines: condense old stage entries, never delete Decisions or Contracts.

## Project snapshot (static)
WhyEngine: detect unusual weeks in weekly revenue (TPC-DS sample data), find driver slices, split into price/volume/mix, narrate, serve in a Streamlit app, Excel bridge, Tableau Public, Power BI. Free tier only.

## Environment (facts, not assumptions)
- Python version / OS: 3.12.0 / Windows 11 (win32)
- Spark version on Databricks (spark.version) / local PySpark: pending Stage 1 / PySpark 4.3.0 pinned in requirements-dev (local install deferred; not needed until Stage 2)
- Databricks catalog and schema: pending Stage 1
- How pipeline code reaches Databricks (Git folder, or uploaded to workspace and added to sys.path): pending Stage 1
- LLM provider and model (if used): pending Stage 9

## Stage status
| Stage | Status | Commit | Verification command(s) |
|---|---|---|---|
| 0 | Done | stage 0: repo and tooling | `ruff check .`; `ruff format --check .`; `pytest -q` |

## Contracts (authoritative; change only through a Decision)
Copy of PLAN.md Section 3. Names are expected until Stage 1 verifies the real TPC-DS names; add function signatures as they are built.

| ID | Artifact | Produced in | Grain / key | Columns |
|---|---|---|---|---|
| C1 | `<schema>.bronze_store_sales`, `bronze_web_sales`, `bronze_catalog_sales`, `bronze_item`, `bronze_date_dim`, `bronze_customer_address` | Stage 1 | Same as source | Only the columns Silver needs (no `SELECT *`) |
| C2 | `<schema>.silver_sales` | Stage 2 | One cleaned sales line | `sale_date` DATE, `week_start` DATE (Monday), `channel` STRING (`store`/`web`/`catalog`), `category` STRING, `state` STRING, `units` BIGINT, `revenue` DECIMAL(18,2) |
| C3 | `<schema>.gold_weekly_cells` and `data/gold/weekly_cells.parquet` | Stage 3 | Unique `(week_start, channel, category, state)`, full weeks only, sparse (no zero-filled rows) | `week_start` date, `channel`, `category`, `state` strings, `units` int64, `revenue` float64 |
| C4 | `data/gold/MANIFEST.json` | Stage 3 (updated by later stages) | One entry per data file | `sha256`, `rows`, `bytes` |
| C5 | `data/gold/weekly_total.parquet` | Stage 7 | One row per week | `week_start`, `revenue`, `units`, `baseline_revenue`, `ratio`, `growth_g`, `expected_revenue`, `anomaly`, `z_score`, `is_flagged` (NaN where history is too short) |
| C6 | `data/gold/drivers.parquet` | Stage 7 | `(week_start, rank)`, rank 1..top_k | `week_start`, `rank`, `conditions`, one nullable column per configured dimension, `excess`, `share_of_anomaly`, `expected_value`, `actual_value`, `price_effect`, `volume_effect`, `mix_effect`, `new_lost_effect` |
| C7 | `data/gold/narratives.json` | Stage 9 | Key = `YYYY-MM-DD` | `{"text", "source": "template"|"llm", "input_hash"}` |
| C8 | `data/gold/validation.json` | Stage 8 | One file | parameters, seeds, metrics, runtime |
| C9 | `config/retail.yaml` | Stage 4 | One file | See Stage 4 |

## Decisions log (append only)
| ID | Stage | Decision | Why | Alternatives rejected |
|---|---|---|---|---|
| D1 | 0 | Secret scan runs through the pre-commit `gitleaks-system` hook pinned to `v8.29.1`; the `gitleaks` binary (Appendix C tool) must be on PATH. | Satisfies S1 on every commit and avoids needing Go to build the default hook. | Default Go-built hook (needs Go); manual scan only. |
| D2 | 0 | PySpark is pinned to `4.3.0` but its local install was deferred in Stage 0 after the 456 MB source download repeatedly timed out. | No Spark code exists until Stage 1-2; CI (Linux) runs the Spark job from Stage 2. | Retrying the download now; omitting PySpark from requirements-dev. |
| D3 | 0 | `requirements-dev.txt` starts with `-r requirements.txt` (as Section 5 says); the hygiene test allows exactly that one directive and requires `==` pins on every package line. | Keeps a single source of truth for runtime pins. | Repeating all runtime pins in both files. |
| D4 | 0 | `README.md` is a minimal placeholder; the full README is written in Stage 12. | Stage 0 only needs the Section 5 skeleton. | Writing the full README early. |

## Numbers (measured vs budget)
| Stage | Metric | Measured | Budget |
|---|---|---|---|
| 0 | `ruff check .` issues | 0 | 0 |
| 0 | `ruff format --check .` issues | 0 | 0 |
| 0 | local `pytest -q` | 6 passed | all pass |
| 0 | CI wall time | pending first push | about 3 min or less |
| 0 | `gitleaks dir .` (v8.29.1) | no leaks found | clean |
| 0 | `pip_audit` (installed env) | no known vulnerabilities | clean |

## Open issues for the human
- Push the repo and confirm GitHub Actions is green; enable Dependabot alerts and secret scanning.
- Install PySpark 4.3.0 locally before Stage 2 if the Windows Spark tests must run there (CI covers Linux).
- Install the `gitleaks` binary (Appendix C tool) on PATH so the pre-commit hook runs; Stage 0 was verified with the v8.29.1 Windows binary.
- Default branch is `master`; rename to `main` before the Stage 12 Streamlit deploy if desired.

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
