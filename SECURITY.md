# Security policy

WhyEngine is a portfolio project that demonstrates a weekly revenue root-cause workflow on
**synthetic TPC-DS benchmark data**. It does not process personal or company data.

## Supported versions

Security fixes are applied to the latest commit on the `main` branch only. There are no maintained
release branches.

## Reporting a vulnerability

Please **do not open a public issue** for a suspected vulnerability. Use the repository's
**Security** tab to open a private security advisory, or contact the maintainer through GitHub.

Include the affected file or URL, steps to reproduce, and the impact you expect. You can expect an
initial reply within a reasonable time; this is an unpaid project, so please allow for that.

## What is in scope

- The Python packages (`pipeline/`, `engine/`, `validation/`, `narrate/`, `app/`, `exports/`, `scripts/`).
- The Streamlit Community Cloud deployment of `app/streamlit_app.py`.
- The committed data files and their `MANIFEST.json` integrity records.
- The CI workflows in `.github/workflows/`.

## What is out of scope

- Vulnerabilities in third-party services (Databricks, Streamlit Community Cloud, Tableau Public,
  Power BI, Groq) — report those to the vendor.
- The synthetic data itself; it is not sensitive.
- Findings that require a compromised developer machine or physical access.

## Security model and controls

| Area | Control |
|---|---|
| **Secrets** | No secrets in code, notebooks, tests, logs or git history. `.env` is gitignored; `.env.example` holds placeholders only. The optional LLM key is read only from `LLM_API_KEY` and is never printed, logged or stored. |
| **Secret scanning** | gitleaks runs as a pre-commit hook and is run over the full git history before release. |
| **Input validation** | Config files are parsed with `yaml.safe_load` and validated at the boundary (types, ranges, dimensions, paths). Data files are validated (nulls, negatives, duplicates, dates) before use. |
| **Forbidden calls** | No `eval`, `exec`, `pickle`, `marshal`, `yaml.load`, `os.system`, or `subprocess(..., shell=True)`. |
| **SQL** | Identifiers are allow-listed against `^[A-Za-z_][A-Za-z0-9_]{0,62}$` or come from validated config; values are never interpolated into SQL strings. |
| **Untrusted text** | The app renders plain text only (no `unsafe_allow_html`). Text exported to CSV/Excel is prefixed with a single quote when it starts with `=`, `+`, `-`, `@`, tab or carriage return (formula-injection guard). LLM labels are treated as data. |
| **Least privilege** | The public app has no secrets, no write access, no uploads, no free-text input and no outbound calls. No Databricks personal access tokens are stored. |
| **Fail closed** | Invalid input stops the run; users see a generic error while details go to logs. Outputs are written atomically (temp file then `os.replace`). |
| **Integrity** | Every committed data file is listed in `MANIFEST.json` with SHA-256, size and row count. CI verifies the manifests and the app checks size and hash before reading. |
| **Resource limits** | Config files are size-limited; `toPandas()` runs only below 1,000,000 rows; the optional LLM has a timeout, a token limit and at most three retries with backoff. |
| **Supply chain** | Exact version pins in `requirements*.txt`. CI runs `pip-audit` against the runtime and development requirements. GitHub Actions are pinned to commit SHAs with `permissions: contents: read`. Dependabot PRs are merged only when CI is green. |
| **Privacy** | Public, synthetic data only; no personal columns. |

## LLM usage

The optional narrative rewording is **off by default** (`--llm`). When enabled, the model receives
already-computed, pre-formatted numbers and returns wording only. Its output is accepted only if the
number checker (`narrate/verify.py`) confirms every number matches the computed values. The key is
provided by the operator through `LLM_API_KEY` and is never committed or shown.

## Deployment

The Streamlit Community Cloud app is configured with **no secrets** and reads only the four small
committed files under `data/gold/`. If a secret is ever added to the deployment settings, that is a
misconfiguration and should be removed.
