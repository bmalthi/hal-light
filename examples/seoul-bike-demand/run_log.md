Source sensitivity: sensitive (default; user did not declare the file non-sensitive and no published-source URL was verified this run). Local file read in memory; scripts print aggregates only.

# Run log — seoul-bike-demand

- 2026-12-07T21:42:39Z Run start. Tier: Full run (forecast + operational recommendation).
- 2026-12-07T21:50Z Query failure: 02_dates_keys.py DuckDB `ParserException: syntax error at or near "temp"` (alias `temp` reserved); renamed alias, re-ran.
- 2026-12-07T21:55Z Hygiene: 295 non-functioning hours all record 0 rentals (and every 0 is non-functioning) -> excluded from demand statistics and model training/evaluation; analysed separately. Humidity=0 in 17 hours (5 days, May 2018) kept as recorded (sensor-fault suspicion, immaterial to tree models). No nulls, no duplicate (date,hour) keys.
- 2026-12-07T22:05Z Query failure: 04_model_backtest.py `KeyError: (Timestamp('2018-04-11'), 1)` — pivot dropped fully non-functioning days; fixed with reindex.
- 2026-12-07T22:10Z Model spec change (pre-set reason, logged before choosing): absolute-target trees (M1a/M2a/M3a) under-forecast (-13% bias on M1a) because trees cannot extrapolate above training range in a rising single year; added ratio-to-baseline (Poisson offset) specs M1/M2/M3. Selection guarded by split: Mar-Jul = selection half, Aug-Nov = confirmation half, both reported.
- 2026-12-07T22:12Z Row-level treatment: backtest model outputs saved without observed counts or weather (04_backtest_predictions.csv); actuals re-joined in memory only. File to be deleted at run close.
- 2026-12-07T22:30Z Query failure: 08_independent_recompute.py `ParserException ... near "no"` (semicolon inside SQL comment split the statement); fixed comment.
- 2026-12-07T22:16Z Stage 1 Map Challenger (fresh-context reviewer subagent): 0 blocker, 3 major, 9 minor. Reviewer harness blocked its write; parent saved findings verbatim to scratch/review/findings.md. Reviewer check script scratch/review/check1.py/.json.
## Reset — 2026-12-07T22:30Z
- Major 1 closed by change: "3-hours-ahead" relabelled 2-hours-ahead (issued at (t-2):00); strict 3h lead 21.5% reported alongside.
- Major 2 closed by change: winter fleet sizing from last winter (790/h) dropped; fleet layer re-specified as trailing-28-day workday-18h P90 re-set weekly (2,171/h at 2018-11-30) with raw-level weekly-change trigger (11_review_fixes.json).
- Major 3 closed by change: monitors rebuilt on calendar-day windows, persistence rule (>= longest backtest breach run + 1 = 5 days), named actions; coverage threshold below backtest min (11).
- Minors: 6/7 fixed (single fold boundary; coverage on common basis, 11); 4/5/8/10/11 handled as wording/labels in map + brief; 9 not run (could only improve the 2h model), logged in methodology; 12 timestamp corrected.
- Dropped deliverable element: 10_forecast_next_week weather-free Dec-2018 forecast not shipped as a forecast (trailing profile lags the winter transition); its trailing level used only as fleet signal context.
- 2026-12-07T22:25Z Stage 1 delta re-review: 0 blocker, 2 major (D1 fleet rule fails P90 out-of-sample; D2 day-ahead weather headline relies on hourly rain timing), 3 minor.
## Reset — 2026-12-07T22:30Z
- D1 closed by change: 13_fleet_rule.py (trailing P90 x prior-week headroom; 8.9% exceedance vs 33%); weekly-change trigger replaced by service-level trigger. D2 closed by change: headline ~24-26% from per-draw daily-resolution scoring (review check2). Minors applied.
- 2026-12-07T22:32Z Stage 1 second delta re-review: 0 blocker, 0 major, 5 minor (applied, zero extra rounds).
- 2026-12-07T22:36Z Stage 2 Delivery Audit (fresh-context reviewer subagent; read-only): 1 blocker, 5 major, 7 minor — all packaging/fidelity (maintenance window vs Feb ramp; over-broad h2; mislabelled chart bar; step-up timing; Watch Items as facts; bottom-line overclaim). All closed by change in brief + map Block 4 wording; dispositions in scratch/review/findings.md.
- 2026-12-07T22:50Z Delta Delivery Audit: 0 blocker, 0 major, 2 minor (applied; zero extra rounds).
- Run close: deleted scratch/04_backtest_predictions.csv (model outputs; regenerate via 04_model_backtest.py). Root holds only prompt.md, map.md, run_log.md, methodology.md, brief.html.
- 2026-12-07T21:42:39Z No domain knowledge base configured for this repo; noted as gap. No README/data dictionary ships beside data.csv.
- Saved `scratch/` script index: `01_profile.py`, `02_dates_keys.py`, `03_diagnose.py`, `04_model_backtest.py`, `05_ablation_weather_noise.py`, `06_ops_metrics.py`, `07_drift_thresholds.py`, `08_independent_recompute.py`, `08_independent_recompute.sql`, `09_chart_specs.py`, `10_forecast_next_week.py`, `11_review_fixes.py`, `12_build_brief.py`, `13_fleet_rule.py`, `features.py`.
