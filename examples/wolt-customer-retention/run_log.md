Source sensitivity: sensitive (default — user did not declare the files non-sensitive; folder name alone is not a basis). Local CSVs read in-memory by DuckDB; only aggregates printed.

# Run log — wolt-customer-retention

- 2026-12-07T00:00:00Z Run start. Tier: Full run (deliverable will be forwarded/assessed). No domain KB configured for these files — gap noted; CSV header names are the only schema doc.
  (Timestamp correction: the run actually started ~2026-12-07T18:10Z; the 00:00 stamp above was a placeholder.)
- Extra root deliverable: `retention_cohorts.sql` — the shareable SQL script (DuckDB dialect) requested in prompt.md Q1. Named here and in methodology.md.
- Query failure (05 first run): DuckDB `BinderException: Cannot mix aggregates with non-aggregated columns!` on `GROUP BY ALL` in retention_cells — fixed with explicit GROUP BY; not an empty result.
- Query failure (02 first run): DuckDB `ParserException: syntax error at or near "rows"` (reserved alias) — renamed alias.
- Hygiene exclusions: 3,311 purchase users / 10,145 purchase rows with no first-purchase record excluded from cohorts (cannot be placed); 39 same-day repeat rows excluded by `purchase_date > first_purchase_date` (month 0, not reported); March-cohort month 1 (April, purchases start 2020-04-21) reported as n/a. Partial-month cohorts (Mar from 12th, Sep to 21st) kept and flagged.
- Stage 1 Map Challenger pass 1 (fresh-context reviewer subagent): 0 blocker / 4 major / 4 minor → all majors fixed (October excluded from pooled curve + SQL flag; month-1 reframed; Retail scope; both Retail specifications shown). Subagent could not write files; parent saved findings verbatim in substance.
- ## Reset (partial) — month-1 reading: map line "M1<M2 = lag pattern [+]" reversed to "data gap, month 1 = lower bound" after review pass 2 day-of-month test (reproduced in scratch/10). 09(i) same-user gap test superseded (biased). Map rewritten; no brief existed yet.
- Stage 1 pass 2 (fresh-context reviewer subagent): 0 blocker / 1 major (fixed via scratch/10) / 3 minor (applied).
- 00_capture_outputs.py saves stdout of profiling scripts to scratch/out/*.txt so brief numbers trace to files.
- Stage 1 pass 3 (fresh-context reviewer subagent): 0 blocker / 0 major / 2 minor (applied; month-1 gap reworded as anchored on first purchase, "lower bound" hedged) → Stage 1 closed.
- Rounding fix: JSON outputs in 08/09/10 now stored at 6 decimals (4-decimal storage produced 24.3% vs true 24.4%); all re-run.
- Superseded chart file removed (combined Retail heatmap split into two SVGs to clear repeated-label lint).
- Stage 2 Delivery Audit pass 1: 1 blocker (month-1 cause stated as fact vs Watch Item) / 1 major (Retail claim scope) / 6 minor → all fixed by changing text. Pass 2: 0 blocker / 1 major (bottom-line Retail scope) / 5 minor → fixed. Pass 3: 0 blocker / 0 major / 5 minor → applied. Stage 2 closed.
- verify_brief.py --strict: pass.
- Open data-blocked gaps: origin of 2,976 Retail buyers without first-purchase record; cause of October drop; true month-1 retention (extract gap).
- Saved `scratch/` script index: `00_capture_outputs.py`, `01_profile.py`, `02_dates_and_keys.py`, `03_anomalies.py`, `04_orphan_origin.py`, `05_run_retention.py`, `06_time_structure.py`, `07_independent_recompute.py`, `08_rivals_and_sensitivity.py`, `09_revisions.py`, `10_month1_artifact.py`, `11_brief_data.py`, `12_charts.py`, `13_build_brief.py`.
