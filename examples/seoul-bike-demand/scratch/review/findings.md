Reviewed: 2026-12-07T22:16:47Z
## Stage 1 — Map Challenger

(Saved verbatim by the parent from the reviewer's hand-back; the reviewer's harness blocked its own write.)
Inputs: prompt.md, map.md, scratch/*.py|sql|json|csv (run_log.md not read). One check script: scratch/review/check1.py -> scratch/review/check1.json (aggregates only).

### Step 1 — Rivals / hard constraints named from prompt.md alone
- R1. Leakage: target-period realized weather or not-yet-observed demand fed into the "deployable" model.
- R2. Single-year season vs growth confound; censored demand; non-functioning zero hours.
- R1 handled for M1/B1/M2, but the "3h" model's lead is off by one hour (#1) and the weather what-if keeps realized hourly timing (#4). R2 marked [~] with second year named, but the plan still sets a winter fleet level contradicted by the run's own scratch outputs, with no trigger able to fire (#2).

### Findings
1. [major] "3-hours-ahead" model is effectively a 2-hour-lead model. features.py:54-58 / 04_model_backtest.py:79-83 use shift(3): hour t-3 completes at (t-2):00. Strict 3h lead (shift 4) gives WAPE 21.45% (bias -6.8%), beats B1 32/39 weeks (check1.json). Fix: relabel as 2h lead, or report 21.5%.
Disposition: fixed (exit 1, changed parameter) — relabelled 2-hours-ahead throughout map/brief; strict 3h lead 21.4% / 32 of 39 reported beside it. Verified closed in delta re-review.
2. [major] Winter fleet level (790/h, 24% of summer) contradicted by the run's own Dec-2018 forecast (10: workday 18h P90 2,286) and growth evidence (matched ratio 1.83; workday-18h late Nov-18 1,632 vs early Dec-17 644); ratio-to-trailing models absorb level shifts so the bias trigger cannot see growth; no trigger on the fleet parameter. Fix: size winter from latest data or state as lower bound; add a raw-level fleet trigger.
Disposition: fixed (exit 1, changed parameter) — last-winter sizing dropped; fleet layer re-specified (11, then 13 after delta re-review: trailing P90 x prior-week headroom, service-level trigger).
3. [major] M3 triggers sit inside normal noise and name no action: replay on backtest breaches on 25/242 days (bias 14 days/7 episodes; WAPE 14 days/6 episodes); 28-day coverage trigger already tripped in-sample (min 83.5%); rolling windows count rows not calendar days (60 windows span >7 days, up to 15). Fix: persistence rule, report false-alarm rate, calendar-day windows, named actions.
Disposition: fixed (exit 1) — calendar-day windows, 5-day persistence, named actions, coverage threshold <83.5% (11). Verified closed in delta re-review (coverage threshold adjusted per delta minor 3).
4. [minor] Weather what-if keeps realized hourly rain timing; 17.2% ceiling unreachable day-ahead. Daily-resolution: perfect 21.6%; rainy-day hours: day-ahead perfect 44.6% vs B1 50.1% vs M3 30.1%.
5. [minor] Fleet parameter is rentals/h not bikes; season pooling hides peak months (June P90 3,405; Sept 3,269).
6. [minor] Confirmation-half boundary inconsistent (folds >= 2018-07-30 vs date >= 2018-08-01).
7. [minor] P90 coverage computed on 5,873 h, not the common 5,938; global c over-covers off-peak.
8. [minor] Outage/restart hours (566) never scored; "move planned downtime" assumes outages were planned — keep conditional.
9. [minor] M3 keeps the yesterday-weather block the ablation shows hurts day-ahead; never ablated inside M3.
10. [minor] Lost-rentals estimate is a model-dependent extrapolation (NaN lags on consecutive outage days); label rough.
11. [minor] Holiday effect not weather-adjusted, borderline vs placebo; don't promote to planning parameter.
12. [minor] map.md timestamp later than review clock; correct.

### Checked and cleared
Grain/dedup; day-ahead leakage (lags, shift(1) daily features, prof28 window D-28..D-1, train date < week start); P90 constant prior folds only; WAPE and stratified-ratio denominators; map numbers match scratch.

Counts: 0 [blocker], 3 [major], 9 [minor]
Minor dispositions: 4 upgraded to major in delta pass (see D2); 5 fleet stated as served demand + Little's-law judgment table; 6/7 fixed in 11; 8 downtime advice made conditional, 566 unscored hours stated; 9 not run (could only improve the 2h model), logged in methodology; 10 labelled rough; 11 holiday not used as planning parameter; 12 timestamp corrected.

Reviewed: 2026-12-07T22:25:47Z
## Stage 1 — Delta re-review
(Reviewer check script scratch/review/check2.py -> check2.json.) Majors 1 and 3 verified closed; major 2 half-closed; minors 6/7 closed; parent's reasoning on check1 noise-draw averaging confirmed (per-draw daily good 23.9%, fair 25.8%).
D1. [major] Trailing-28-day P90 fleet rule does not deliver P90 service out-of-sample: 29.7% of workday-18h hours exceed capacity over 48 weeks; Feb-Jun 47-60%, unserved up to 15.1% (Mar); weekly-change trigger is a season detector (6/48 weeks).
Disposition: fixed (exit 1, changed parameter/rule) — 13_fleet_rule.py: capacity = trailing P90 x headroom k from prior weeks only; out-of-sample exceedance 8.9%, unserved 0.7% (vs raw 33%/3.4%) at capacity/actual 1.50 vs 1.23; misses concentrated in Feb/Mar ramp stated inline; weekly-change trigger replaced by service-level trigger (rolling-4-week exceedance >25%, fired only on ramp days when capacity was short).
D2. [major] Day-ahead weather headline 21.5-25.4% relies on realized hourly rain timing (05 keeps hourly amounts/humidity); daily-resolution per-draw: good 23.9%, fair 25.8%.
Disposition: fixed (exit 1, changed headline) — headline now ~24-26% with daily-resolution forecasts (check2 per-draw), 21.6% if daily weather perfect, 21.5% only with correct hourly rain timing; chart and trigger row updated.
D3. [minor] Coverage trigger <84% tripped in-sample (min 83.95%). Disposition: threshold set <83.5%.
D4. [minor] 2h-trigger fallback named the day-ahead plan. Disposition: fallback now "dispatch from the 28-day hour profile".
D5. [minor] Persistence rule fitted on the same backtest. Disposition: stated in map and brief (live false-alarm rate untested).
Counts: 0 [blocker], 2 [major], 3 [minor]

Reviewed: 2026-12-07T22:32:45Z
## Stage 1 — Second delta re-review (D1, D2)
D1 closed (no look-ahead in k; map matches 13_fleet_rule.json; concentration and over-supply disclosed; service-level trigger timely, no false alarms). D2 closed (24-26% headline, 21.6% ceiling, hourly-timing caveat consistent).
Minors: expanding k over-supplies Apr-Nov (1.44-1.68x); ramp pre-positioning unsized (Feb/Mar unserved 15.7%/5.6%); trigger first-observable ~1 week not 4; no per-draw weekly-wins figure; 21.4 vs 21.5 rounding.
Disposition: over-supply and ramp sizing added to map + brief; first-observable corrected; weekly-wins figure dropped from brief (no per-draw value); rounding unified to 21.4% (21.45%). Zero extra rounds.
Counts: 0 [blocker], 0 [major], 5 [minor]

## Stage 2 — Delivery Audit (first pass; auditor used fallback timestamp 2026-12-07T22:45:00Z, actual clock ~22:36Z)
A1. [blocker] Rec Maintenance row "January–February heavy maintenance" contradicts Fleet row step-up and appendix (Feb 82% hours short even with headroom).
Disposition: fixed — heavy maintenance moved to December–January, finished by early February; downtime advice to December–January.
A2. [major] Forecast h2 / bottom line "no model beat the 28-day average" contradicted by the 2h model and calendar-only 28.1%.
Disposition: fixed — "no day-ahead model clearly beat … without a weather forecast"; body says "at best matched".
A3. [major] Chart bar "Day-ahead model, no weather" (35.2%) is actually + yesterday's weather; calendar-only 28.1% not plotted.
Disposition: fixed — relabelled "Day-ahead + yesterday's weather" (grey); added "Day-ahead, calendar only" 28.1% (blue); appendix h3 renamed.
A4. [major] "Late February" step-up later than evidence (shortfalls from first tested week 12 Feb); February partial not flagged.
Disposition: fixed — "by early February"; appendix lead states 12 Feb – 30 Nov, February = 12–28 Feb.
A5. [major] Watch Items 2–4 phrased as facts; Item 2 reads as reversing the crew-roster row.
Disposition: fixed — all Watch Items in "If…, then…" form.
A6. [major] Bottom line overclaims "data settles … forecast accuracy" while weather-fed accuracy rests on illustrative forecast errors.
Disposition: fixed — bottom line names the weather-fed ~24–26% as resting on unmeasured forecast errors (labelled judgment).
A7–A13 [minor]: holiday range now 0.815–1.146; holiday level 0.87× weekends on 17 days added; season h2 drops "most"; August added to raw-rule shortfall months; monitor table retitled "Drift and service monitors"; review meta-text removed from methodology backmatter; extra descriptives (34.9%, −32%/+27%, April 43%, 13 breach days) now cited in map.md Block 3.
Counts: 1 [blocker], 5 [major], 7 [minor]

Delivery-Audit: 2026-12-07T22:50:00Z
## Stage 2 — Delta Delivery Audit (auditor fallback timestamp; no shell available to it)
A1–A6 verified fixed; A7–A13 applied; no recommended pick trips its own trigger beyond disclosed ramp days; all brief numbers in map.md.
Minors: (1) claims_stdout.txt stale and map Updated stamp precedes audit; (2) December maintenance justified with last winter's averages and overlaps the ~2,450/h capacity week.
Disposition: (1) --claims re-run on the rebuilt brief and claims_stdout.txt refreshed; brief rebuilt after map so brief is newer than map (map Updated 22:38Z precedes this audit, as required). (2) Maintenance row now says to use only bikes beyond the weekly capacity setting. Zero extra rounds.
Counts: 0 [blocker], 0 [major], 2 [minor]
