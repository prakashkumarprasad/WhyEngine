# AGENTS.md: rules for every session (WhyEngine)

Project: WhyEngine explains why a weekly revenue KPI changed: detect unusual weeks, find the driver slices, split into price/volume/mix, write a plain-English note. Plan: PLAN.md. State and decisions: progress.md.

## Session start (always)
1. Read progress.md fully. In PLAN.md read only the current stage (and Section 4 for Stages 4-9).
2. Run the previous stage's verification commands listed in progress.md. If any fail, stop and tell the human.
3. Say in 3 lines: what exists, what you will build, what you will NOT touch.

## Rules
- One stage per session. Never start the next stage.
- You cannot run Databricks, Tableau, Power BI or deploy. Write the code, tell the human exactly what to run, wait for pasted output.
- Tests first: write the stage's tests, see them fail, write the least code to pass, keep coverage >= 90% on the stage's modules.
- Code: minimal and beginner-friendly. Plain names, short functions, no dead code, no speculative features, no dependency outside Appendix C without a Decision.
- Never weaken, skip or delete a test to get green. Never change a contract or a recorded signature without a Decision entry.
- Security: no secrets anywhere; validate all inputs; yaml.safe_load only; no eval/exec/pickle/shell=True; SQL identifiers allow-listed; untrusted text never rendered as HTML; atomic file writes; pinned dependencies.
- Never open, read or print .env or any secret file. If a key is needed, ask the human.
- Performance: measure against the budgets; vectorized pandas; Spark selects/filters early and broadcasts small dimensions; no collect()/toPandas() on large data.
- If unsure, ask the human. Do not guess names, columns or limits.

## Session end (always, in this order)
1. ruff format --check, ruff check, pytest all green; gitleaks clean.
2. Update progress.md: stage entry, Decisions, Contracts, measured Numbers, tick the Appendix D checklist, write a handoff of at most 15 lines.
3. Commit "stage N: <summary>". Stop and tell the human what to verify.
