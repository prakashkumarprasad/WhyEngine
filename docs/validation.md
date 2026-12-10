# Planted-anomaly validation

This is the credibility check for WhyEngine: we plant known anomalies into the data and
measure whether the engine finds them. The numbers below come from
`data/gold/validation.json`, written by `python -m validation.evaluate` on reporting seeds
**100-119** (200 shocks). Seeds **0-9** were used only to tune and freeze the config.

The data is **synthetic TPC-DS** sample data, aggregated to weekly cells
(`week_start, channel, category, state, units, revenue`). It is not company data.

## What we planted

- Shock windows: **3 consecutive weeks**, all inside the **last 52 full weeks**
  (2002-01-07..2002-12-30), so a shock can never contaminate a later week's last-year baseline.
- Windows never overlap and keep at least one empty week between them.
- Shock types and factors: `volume_drop` (units and revenue x 0.5-0.7),
  `price_cut` (revenue only x 0.75-0.9), `volume_surge` (units and revenue x 1.2-1.5).
- Slice: a random subset of dimensions (1..`max_depth`). A slice must be at least
  **15%** of the window's total revenue (Decision D28).
- `truth` records the weeks, slice, type, factor, and `expected_total_impact_pct`
  (the planted change as a percent of total revenue in those weeks).

## How we measure

- **Detection recall**: among shocks whose expected impact is **at least 5%**, the fraction of
  shock weeks the detector flags with the correct sign.
- **Attribution**: for every shock week (flagged or not) we run `find_drivers` on that week's own
  anomaly. A hit in the top 3 is **exact** if the driver slice equals the planted slice, and
  **partial** if it is a strict ancestor or descendant with the same sign.
- **False-alarm rate**: share of non-shock evaluated weeks flagged on the shocked data.
- **Naive baseline**: the same candidate slices, ranked only by `abs(actual - baseline)`
  (no growth adjustment, no pruning).

## Results (seeds 100-119)

| Metric | Mean | Std | Target | Met |
|---|---|---|---|---|
| Attribution top-3 (exact or partial) | **0.899** | 0.065 | >= 0.8 | yes |
| Attribution exact | 0.895 | 0.067 | record | - |
| Attribution partial | 0.003 | 0.010 | record | - |
| Naive attribution top-3 | 0.897 | 0.067 | record | - |
| Engine minus naive | +0.0017 | 0.013 | > 0 | yes (marginal) |
| False-alarm rate | **3.59%** | 0.02% | <= 5% | yes |
| Detection recall (impact >= 5%) | **0.150** | 0.081 | >= 0.9 | **no** |
| Runtime (logged, 20 seeds x 10 shocks) | 83-148 s | - | <= 300 s | yes |

`python -m validation.evaluate` logs the runtime: the first 20-seed run took **148.3 s**
(about 7.4 s/seed); a later run took 83.4 s. Runtime is **not** written to `validation.json`,
so re-runs of the file are byte-identical and the manifest does not churn (Decision D31).

### By shock type

| Type | Shocks | Avg impact | Detection recall | Attribution top-3 |
|---|---|---|---|---|
| volume_drop | 66 | 13.9% | 0.207 | 0.973 |
| volume_surge | 66 | 11.7% | 0.158 | 0.911 |
| price_cut | 68 | 5.8% | 0.030 | 0.815 |

### By size bucket (impact as % of total revenue)

Buckets with no shocks report `null`, never an error (PLAN Stage 8).

| Impact bucket | Shocks | Avg impact | Detection recall | Attribution top-3 |
|---|---|---|---|---|
| 0-0.5% | 0 | null | null | null |
| 0.5-1% | 0 | null | null | null |
| 1-2% | 3 | 1.8% | null (all < 5%) | 0.889 |
| 2-5% | 38 | 3.7% | null (all < 5%) | 0.661 |
| 5-10% | 63 | 7.3% | 0.051 | 0.915 |
| 10-100% | 96 | 15.3% | 0.213 | 0.986 |

### By slice depth

| Depth | Shocks | Detection recall | Attribution top-3 |
|---|---|---|---|
| 1 | 200 | 0.150 | 0.899 |
| 2 | 0 | null | null |
| 3 | 0 | null | null |

## The detection recall target is missed: why

The engine flags a week only when the modified z-score of the **weekly total ratio** reaches
`z_threshold = 3.5` (and the change is at least 3%). On this benchmark the week-to-week ratio
is noisy (MAD about 4%, standard deviation about 6.7%), so a 3.5-sigma threshold is roughly a
**23% deviation in total revenue**. A planted channel-level shock moves the total by
`(1 - factor) x channel_share`:

| Week 2002-06-03 | Total impact | Modified z | Flagged at 3.5 |
|---|---|---|---|
| store drop x0.5 | 23.7% | -3.42 | no |
| catalog drop x0.5 | 16.9% | -2.31 | no |
| web drop x0.5 | 9.3% | -1.06 | no |
| store drop x0.7 | 14.2% | -1.86 | no |
| catalog drop x0.7 | 10.2% | -1.20 | no |
| web drop x0.7 | 5.6% | -0.45 | no |

Even a ~24% total-revenue drop is borderline at this week's noise level. So only the largest
planted shocks are flagged, and recall on the >= 5% set is low. It still rises with impact size
(5-10%: 0.05; 10-100%: 0.21). That is the expected behaviour of a conservative 3.5-sigma detector
on noisy data, not a bug in the driver logic.

**Attribution does not depend on the flag.** It runs `find_drivers` on the week's own anomaly, so
the engine still names the right slice for weeks it does not flag: attribution top-3 is 0.90
overall and 0.99 for the largest shock bucket, against a naive baseline of 0.897. The naive
baseline is only marginally worse because these planted shocks are large and clean, so growth
adjustment and pruning rarely change the ranking here.

**Decision D30 accepts this miss.** The config keeps `z_threshold = 3.5` and we do not tune
further. The 0.9 target stays visible in `validation.json` (`targets.detection_recall.target`)
and is reported as **MISSED**; the target is never edited.

### Tuning (seeds 0-9 only)

We tested lowering the threshold. At `z_threshold = 3.0` detection recall rose from 0.144 to
**0.203** and attribution stayed at 0.914, but the false-alarm rate rose to **4.79%** (close to
the 5% budget) and recall was still far from 0.9. The binding limit is the data's noise, not the
threshold, so we kept the Stage 4 defaults (`z_threshold = 3.5`).

### Why every shock is depth 1

At the 15% minimum share, only channel-level slices clear the bar (store 47.9%, catalog 34.7%,
web 17.4% of total). Every depth-2 or depth-3 slice is under about 5% of total, so it cannot meet
the 15% share and the random-depth sampler falls back to depth 1, as the design allows. Smaller
slices also cannot clear the detector's noise floor with these factors. Deeper-slice matching is
still unit-tested directly (`compare_driver_to_truth`: ancestor and descendant hits).

## Honest limitations

- The data is **synthetic TPC-DS**, not real company data.
- Planted shocks are **clean, multiplicative** changes over exactly 3 weeks. Real anomalies are
  messier: partial, mixed price/volume/mix, gradual, seasonally correlated.
- Detection is on **total revenue only**; a shock that shifts mix without moving the total would
  not be flagged.
- Because of the noise floor above, this validation characterises **large** anomalies (roughly
  >= 10% of total). It says nothing about small ones, which the shipped detector deliberately does
  not flag.
- One dataset only; Stage 13 adds a second.

### Calendar-shift artefacts in the six production flags

The six flags in the shipped retail series (`weekly_total.parquet`) are not independent demand
anomalies. The detector compares each week with the same week **52 weeks (364 days)** earlier,
but that is not a calendar-year alignment: the date drifts by one or two days, and a year with
53 Mondays (2001) maps its last week to the first week of the same calendar year. At a seasonal
step, the current week and the matched week can sit on opposite sides of the step.

The table shows revenue in $M for the week before / the flagged week / the week after. "Current
step" is the week-over-week move into and out of the flag; "matched step" is the same pair around
the 52-week-matched week. The matched week is the middle value. Treat a clear step edge as a
neighbouring week-over-week move of at least 10% in either the current or the matched year.

| Flagged week | Current week ($M) | Matched week ($M) | Current step | Matched step | Reading |
|---|---|---:|---:|---:|---|
| 2000-02-28 | 22.8 / 24.1 / 23.1 | 23.4 / 20.1 / 23.3 | +5.9% / -4.3% | -14.4% / +15.9% | Matched week is a prior-year late-February trough; a +/-1-week baseline cuts the anomaly by 74%. Leap-week shift. |
| 2000-03-13 | 23.1 / 23.6 / 22.8 | 23.3 / 21.2 / 22.5 | +2.1% / -3.1% | -8.9% / +5.9% | **Borderline**: matched week is a smaller one-week trough; a +/-1-week baseline cuts the anomaly by 72%, so it likely belongs here. |
| 2001-01-01 | 79.5 / 27.9 / 24.0 | 77.4 / 24.0 / 22.1 | -64.9% / -14.0% | -69.1% / -7.6% | New Year step; the matched week is already post-step. |
| 2001-02-26 | 23.0 / 18.8 / 24.0 | 22.8 / 24.1 / 23.1 | -18.2% / +27.6% | +5.9% / -4.3% | Late-February trough; the matched leap week is normal/high. |
| 2001-07-30 | 22.7 / 37.4 / 54.1 | 23.2 / 48.0 / 54.1 | +64.9% / +44.7% | +106.8% / +12.8% | Back-to-school step; the matched week is already fully stepped up. |
| 2001-12-31 | 79.1 / 44.5 / 23.9 | 79.5 / 27.9 / 24.0 | -43.8% / -46.2% | -64.9% / -14.0% | New Year step; 2001 has 53 Mondays, so the matched week is 2001-01-01, not the prior-year holiday week. |

**Result: 5 of the 6 are clear step-edge artefacts; the sixth (2000-03-13) is a borderline
prior-year trough. Broadly, all 6 are calendar-alignment related.** The 3.06% flag rate therefore
overstates genuine demand anomalies. The engine was not changed; it has no calendar-seasonal
alignment or 53-week correction. This warning applies to the six production flags, not to the
planted-shock recall measurement above.

## Reproduce

```
python -m validation.evaluate
pytest tests/test_plant.py tests/test_evaluate.py
```

`python -m validation.evaluate` writes `data/gold/validation.json` atomically and refreshes
`data/gold/MANIFEST.json` (which now records JSON files with `"rows": null`). The file is
deterministic: runtime is logged to stdout, not stored, so a re-run does not change the file or
the manifest (D31).
