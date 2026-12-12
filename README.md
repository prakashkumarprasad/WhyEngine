# WhyEngine

**Live app:** https://whyengine-demo.streamlit.app/

Explain why a weekly revenue KPI moved: flag the unusual week, name the slices that drove it, split the gap into price, volume and mix, and write a plain-English note.

## Live app

- **Streamlit app:** https://whyengine-demo.streamlit.app/
- **Tableau Public:** [WhyEngine root-cause explorer](https://public.tableau.com/views/WhyEngineRoot-CauseExplorer/WhyEngineRoot-CauseExplorer?:language=en-US&publish=yes&:sid=&:redirect=auth&:display_count=n&:origin=viz_share_link)
- **Power BI:** screenshots in `docs/img/powerbi-overview.png` and `docs/img/powerbi-drivers.png`

The app shows a synthetic-data notice on every page and uses no secrets.

## The problem

Every week a business leader asks the same question: "Revenue moved — why?". A weekly
revenue number on its own cannot answer it. Someone has to find the unusual week, work out which
channel, category or state drove the change, separate a price effect from a volume effect, and
then explain it in a sentence a busy person can act on. Done by hand that is slow, and it is easy
to disagree about the answer.

## The solution

WhyEngine automates that loop on weekly revenue sliced by a few low-cardinality dimensions:

1. **Detect** unusual weeks. The baseline is the same week 52 weeks earlier; the engine measures
   the year-over-year ratio, computes a robust (median/MAD) z-score, and flags a week only when
   it both moves enough and looks statistically unusual.
2. **Decompose** each flagged week's gap into **price**, **volume**, **mix** and **new/lost**
   effects. The four effects add up exactly to the gap (unit-tested, property-based).
3. **Rank drivers.** The engine searches every combination of up to three dimensions, prunes
   slices dominated by parents or children, and returns the top three slices with their own
   price/volume/mix split. Shares can overlap, so they may not add to 100%.
4. **Narrate** each flagged week with a deterministic template, and check every number in the
   text against the computed values before showing it.

The shipped result is a read-only Streamlit page, CSV exports, a formula-only Excel revenue bridge,
a Tableau Public workbook and a Power BI report.

## Architecture

```mermaid
flowchart LR
    SRC[TPC-DS sample catalog<br/>store, web, catalog sales] --> BRONZE[Bronze<br/>Spark on Databricks]
    BRONZE --> SILVER[Silver<br/>clean, label channel, weekly]
    SILVER --> GOLD[Gold weekly cells<br/>week, channel, category, state]
    GOLD --> DETECT[Detect unusual weeks<br/>pandas]
    DETECT --> PVM[Price / volume / mix<br/>and new/lost]
    PVM --> DRIVERS[Rank driver slices<br/>pandas]
    DRIVERS --> NARRATE[Plain-English note<br/>template or checked LLM]
    GOLD --> APP[Streamlit app<br/>read-only]
    DRIVERS --> APP
    NARRATE --> APP
    DRIVERS --> CSV[CSV exports]
    CSV --> EXCEL[Excel revenue bridge]
    CSV --> TABLEAU[Tableau Public]
    CSV --> PBI[Power BI]
```

The committed `data/gold/` files are the product of the batch pipeline, so the app and the BI files
can be reproduced without Databricks. Every committed data file is hashed in a `MANIFEST.json`;
the app checks size and SHA-256 before reading anything.

See `docs/architecture.md` for the full data flow and design choices.

## Validation results

The engine is validated on **planted anomalies**, not real company data: known shocks are added to
the synthetic weekly cells and the engine is measured against the known truth. Numbers below are
copied from `data/gold/validation.json` for reporting seeds **100-119** (**20 seeds, 200 shocks**).

| Metric | Result | Target | Met |
|---|---|---|---|
| Attribution top-3 (exact or partial) | **0.899** (std 0.065) | >= 0.8 | yes |
| Attribution exact | 0.895 (std 0.067) | record | - |
| Attribution partial | 0.003 (std 0.010) | record | - |
| Naive attribution top-3 | 0.897 (std 0.067) | record | - |
| Engine minus naive | +0.0017 (std 0.013) | > 0 | yes (marginal) |
| False-alarm rate | **3.59%** (std 0.02%) | <= 5% | yes |
| Detection recall (impact >= 5%) | **0.150** (std 0.081) | >= 0.9 | **MISSED** |

In plain words: when the engine explains a week, its top-3 drivers contain the planted slice
about 90% of the time, and it flags normal weeks as anomalies only about 3.6% of the time. It does
**not** meet the 0.9 detection-recall target on this noisy benchmark. That miss is reported, not
hidden; the cause and the acceptance decision are in `docs/validation.md` (Decision D30).

## Run it locally

Python 3.12. The app needs only the runtime requirements; the committed `data/gold/` files are
included, so no pipeline run is required.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
streamlit run app/streamlit_app.py
```

To rebuild the outputs yourself (development dependencies):

```powershell
pip install -r requirements-dev.txt
python -m engine.run config/retail.yaml
python -m narrate.build
python -m exports.export_csv
python -m exports.build_excel
```

The Spark stages run as Databricks notebooks (`pipeline/notebooks/`) against
`samples.tpcds_sf1`; the local suite excludes them unless PySpark and Java 17 are present
(`pytest -m spark` in CI). Run the whole non-Spark suite with:

```powershell
pytest -m "not spark"
```

## Tech and why

| Tool | Used for | Why |
|---|---|---|
| **Apache Spark on Databricks (Free Edition)** | Joining and aggregating millions of source rows into weekly cells | Scales the only heavy step; the free tier is enough. Spark is deliberately *only* the aggregation layer. |
| **pandas** | Detection, price/volume/mix, driver search, validation | The logic is easier to read, test and reason about exactly on the small weekly table. |
| **Streamlit Community Cloud** | The public read-only app | Free hosting, Python-only, no server to manage, and it reads only small committed files. |
| **Excel (formula-only workbook)** | A finance-friendly revenue bridge | Analysts can pick a week from a dropdown and recalculate without Python. No macros, no external links. |
| **Tableau Public** | Exploratory root-cause views for a BI audience | Familiar drag-and-drop exploration on the exported CSVs. |
| **Power BI** | A second BI rendering for a Microsoft audience | Shows the same data model works in another common tool. |
| **Optional LLM (Groq)** | Rewording the deterministic template | AI is used *only* to reword already-computed numbers, and output is accepted only if the number checker passes. The shipped file is template-only. |

### Dashboards

The CSV exports (`exports/weekly_total.csv`, `drivers.csv`, `flagged_week_cells.csv`) feed the BI
tools. The Excel bridge is `exports/WhyEngine_Revenue_Bridge.xlsx`. The Tableau Public link is at
the top of this README; the Power BI screenshots are in `docs/img/`.

## Limitations

- **Synthetic data only.** The data is the TPC-DS benchmark sample, not any company's results.
- **Batch, not real time.** The outputs are rebuilt by a batch run; the app does not ingest live data.
- **Total revenue detection only.** A change that shifts mix without moving the weekly total is not flagged.
- **Planted shocks are cleaner than real life.** They are multiplicative, exactly three weeks long,
  and channel-level. Real anomalies are messier and only large ones are expected to clear the
  detector's noise floor.
- **Detection recall missed its target.** On this noisy series a 3.5-sigma threshold is roughly a
  23% move in total revenue, so many planted shocks are never flagged. Attribution still works on
  weeks the detector does not flag.
- **The six production flags are calendar-shift artefacts.** The shipped series flags six weeks;
  five are step edges and one is a borderline prior-year trough caused by 52-week (not calendar-year)
  alignment. See `docs/validation.md`.
- **Free-tier behaviour.** Streamlit Community Cloud apps sleep after a period without traffic
  (about 12 hours), so the first visit may be slow; there are no keep-alive tricks.
- **Drivers can overlap**, so their shares may not add to 100%.

## Security

The public app is read-only: no secrets, no uploads, no free-text input, no outbound calls. Data
and LLM text are treated as untrusted: the app renders plain text only and never HTML, and any text
exported to CSV/Excel is guarded against formula injection. Dependencies are pinned; CI runs
`pip-audit`, and gitleaks scans the repository. The optional LLM key comes only from an environment
variable and is never printed, logged or stored.

Report a vulnerability privately as described in [SECURITY.md](SECURITY.md).

## Data attribution

The data is the **TPC-DS** benchmark sample data available in the Databricks sample catalog
(`samples.tpcds_sf1`). It is synthetic and is used here to demonstrate the method. This project is
**not** an official TPC-DS result and is not endorsed by the Transaction Processing Performance
Council. No personal or company data is included.
