# WhyEngine

Explains why a weekly revenue KPI changed: detect unusual weeks, find driver slices,
split the gap into price/volume/mix and write a plain-English note.

See `PLAN.md` for the full build plan and `progress.md` for current state.

This is a work in progress; the full README is written in Stage 12.

## Narratives (Stage 9)
`python -m narrate.build` writes a deterministic plain-English note for every flagged week to `data/gold/narratives.json` (`source: "template"`). The shipped file is template-only.

AI wording was tested as an **opt-in** (`--llm`) and is **not shipped by default**. The LLM only rewords pre-formatted strings, and its output is accepted only if `verify.numbers_ok` passes; it was not clearly better than the template. The number checker remains available for anyone who sets `LLM_API_KEY` and runs `python -m narrate.build --llm`; the key comes only from the `LLM_API_KEY` environment variable and is never printed, logged or stored.
