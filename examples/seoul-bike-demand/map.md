# map.md — Seoul bike-share demand & fleet planning
Updated: 2026-12-07T22:38:00Z  (checkpoint: packaging fidelity fixes after Delivery Audit — no analytical change)

## 1. Ask, Frame & Rules
- Estimand: system-wide rented bikes per hour (unit = hour); forecast accuracy = WAPE (sum|err|/sum actual) and signed bias, functioning hours.
- Population & period: 8,760 hours, 2017-12-01..2018-11-30 (one year); 8,465 functioning hours; 352 fully functioning days.
- Comparison design: weather effects = ratio of mean rentals, treated vs control hours inside hour x month x day-type strata, weighted by treated-hour count; holiday = month-matched daily totals with random-workday placebo; forecasts = rolling weekly expanding-window backtest, 39 weeks (2018-03-05..11-30), same 5,938 functioning hours for every method (566 functioning/outage-adjacent hours not scored: 295 non-functioning + 271 missing baseline); hyperparameters fixed a priori.
- Decision clocks: day-ahead (issued midnight D-1; calendar, holiday flag, demand history to D-1, yesterday's observed weather; target-day weather only via a forecast) and **2-hours-ahead** (issued at (t-2):00 once hour t-3 closes; adds demand + weather of hour t-3). Strict 3h lead reported alongside.
- Decision surface: Q1 diagnosis; Q2 forecast with known-before-deployment predictors; Q3 service-level/staffing/rebalancing; Q4 misleads + drift monitoring. Deliverable: forecasts, operational metrics, fleet-planning recommendation.
- Evidence coverage: system totals only. NOT in data: station flows, fleet size, trip duration, stock-outs, weather forecasts, outage reasons, a second year.
- Source sensitivity: sensitive (default). Aggregates only.

## 2. Data & System Links
- [+] Grain (date,hour) 8,760 = 8,760 keys, 24 h/day; d/m/yyyy, 0 parse failures (02). Independent SQL recompute matches totals/seasons/B1 error (08).
- [+] Functioning=No: 295 h all 0 rentals, every 0 is non-functioning; 12 full + 1 partial day; 11/13 autumn (02, 03).
- [+] Seasons meteorological; Holiday whole-day flag, 18 days (17 fully functioning) (02, 03).
- [+] Humidity=0 in 17 h (May 2018, kept); visibility capped 2000; no nulls (01, 02).

## 3. Competing Theories, Rivals & Checks
- Yardstick: within-month workday daily CV 0.27; random-dry-hour placebo ratio 0.98-1.03 (03).
- [+] Hour: workday peaks 08 (1,354/h), 18 (1,766/h), trough 04 (121/h); weekend peak 17 (1,186/h); 46% of workday rentals in 7-9 + 17-20; hours 04-06 below 25% of peak in all 8 season x day-group cells (03, 06).
- [+] Season: mean daily summer 24,818, autumn 22,175, spring 17,910, winter 5,413; peak month June (29,896/day) (03, 08). Temperature: rises to 25-30C (1,238/h), falls above 30C.
- [+] Rain: wet hours 0.18x comparable dry (n=497); <2mm 0.23x, >=2mm 0.10x; snow 0.62x; rainy day >=5mm 0.53x (n=47) (03).
- [+] Holiday: 0.81x month-matched workdays (placebo 0.815-1.146, edge), 0.87x weekends; shape = weekend (corr 0.99) — thin, not weather-adjusted, not a planning parameter (03).
- [~] Season vs growth: one year. Matched-temp late-Nov-18 vs early-Dec-17 ratio 1.83 on 65 hours (thin), outside adjacent-fortnight range 0.90-1.35 (06); trailing-28-day workday-18h P90 2,171 at 2018-11-30 vs 842 at 2018-02-28 and Dec-17 month 797 (11). Missing: second year. Consequence settled: last winter's levels are NOT used to size next winter.
- [+] Weather-free ML underperforms (ablation, 05): calendar-only ratio 28.1% ~ B1 28.7%; +lags 29.0%; +yesterday weather 35.2%; absolute trees M1a 38.6% (04).
- [+] Weather value (error sizes = labelled judgment): day-ahead with daily-resolution forecast weather 23.9% (good) / 25.8% (fair), scored per noise draw (review check2) vs B1 28.7%; perfect daily-resolution weather 21.6% (check1); 21.5% "good" in 05 only if hourly rain timing is right (05 keeps realized hourly timing); perfect hourly 17.2% = unreachable ceiling. Rainy-day hours: day-ahead perfect-daily 44.6% vs B1 50.1% vs 2h model 30.1% (review check1, n=1,865). [~] actual forecast skill: missing forecast archive.
- [+] Flip test (2h model vs B1): 18.0% vs 28.7%; wins 36/39 weeks; confirmation half (folds >= 2018-07-30) 14.7% vs 23.9%, 16/18 weeks; lower in all 9 months (04, 10, 11). Strict 3h lead: 21.4% (21.45%), 32/39 weeks (review check1). Ratio spec chosen on selection half (20.5% vs 28.9% absolute), confirmation 14.7% vs 16.4%, 13/18 weeks (11).
- [+] P90 band (prior-fold constant), common basis 5,602 banded h: 2h model 93.0% (workday peak 89.8%, off-peak 93.7%); B1 95.3% (11).
- [+] Other backtest descriptives used in the brief (04, 11): same-hour-last-week 34.9%; B1 weekly bias 5-95% -32%/+27%; B1 worst month April 43%; 2h-model WAPE-band breach days 13.
- [~] Censoring: station stock-outs unobservable (missing station availability); system tail smooth (484 h >=2000, 31 >=3000, 1 >=3500) (06).
- [~] Outage cause unknown (missing reason column). Rough model estimate of rentals lost ~313k (4.8% of potential), 268k Sep-Nov (06).
- [+] Fleet rule backtest (13; workday 18:00, 42 weeks Feb-Nov, 190 h): raw trailing-28-day P90 exceeded in 33% of hours, 3.4% of 18:00 rentals unserved, capacity/actual 1.23; with headroom k from prior weeks only (k 0.92-1.34, 1.13 at end) exceeded 8.9%, unserved 0.7%, capacity/actual 1.50 — misses concentrated Feb (82%) and Mar (38%) ramp, none Apr-Nov. Raw rule fails its own P90 intent (delta review check2: 29.7%).
- Not run: yesterday-weather ablation inside the 2h model (could only improve it; logged).
- Known-case: no negative predictions (04); in-sample total ratio 1.00001 (06).

## 4. Settled Blueprint & Triggers
Takeaway: Q1 commute-peaked (18:00 workday 15x the 04:00 trough), seasonal (summer 4.6x winter per day), rain-sensitive (wet hours ~1/5 of dry). Q2 without a weather forecast nothing beats the trailing 28-day hour profile (28.7%); a weather-fed day-ahead model reaches ~24-26% with daily-resolution forecasts (21.6% if daily weather were perfect); a 2-hours-ahead model on live data 18.0% (21.4% at 3h). Q3 three layers: (i) fleet: set on-street capacity weekly to trailing-28-day P90 of workday 18:00 rentals x headroom learned from prior weeks (2,171 x 1.13 = ~2,450/h for week of 3 Dec 2018; peak months June 3,405, Sept 3,269) — not last winter's 637-842; headroom trades +22% average capacity for unserved 18:00 rentals 3.4% -> 0.7% (cost side = judgment); step capacity up by early February, ahead of the Feb-Mar ramp (shortfalls already running in the first tested week, 12 Feb); conversion to bikes needs trip duration (judgment what-if); (ii) staffing day-ahead from weather-fed forecast, cut street crews on rain days (rainy day 0.53x); (iii) dispatch from 2h model before 07-09 / 17-20 workday peaks; maintenance/redistribution 04-07; heavy maintenance Dec-Jan, finished before the Feb ramp; any plannable downtime in Dec-Jan, away from Sep-Nov (conditional: causes unknown). Holidays: plan timing as weekends (shape corr 0.99); level 0.87x weekends on 17 days, not a parameter. Q4 misleads via censoring, forecast-vs-realized weather, single-year confound, transition lag, outage zeros, system-level aggregation, feedback; monitor with backtest-derived thresholds + persistence.
Reversal triggers (current | threshold | noise | first observable) — action:
- 2h model calendar-7-day bias | backtest median -5.4% | outside [-19.9%, +9.7%] for >=5 consecutive days | longest backtest breach run 4 days (14 breach days) | day 11 after go-live — retrain on latest data; dispatch from the 28-day hour profile meanwhile (11). Persistence rule fitted on the same backtest (zero in-sample false alarms by construction; live rate untested).
- 2h model calendar-7-day WAPE | median 18.3% | >31.0% for >=5 consecutive days | longest backtest run 4 days | day 11 — same action (11)
- 2h model 28-day P90 coverage | median 93.5% | <83.5% | backtest min 83.95%, p5 84.9% | day 28 — recompute band constant from latest 8 weeks (11)
- Fleet service level: rolling-4-week share of workday-18:00 hours above set capacity | backtest median 0% | >25% | headroom rule exceeded 8.9% overall; >25% only on 36 ramp days (Feb 2, Mar 31, Apr 3), when capacity was truly short | ~1 week into a ramp (about 5 straight shortfall days) — step capacity up that week, ahead of the trailing signal (13). Expanding k over-supplies Apr-Nov (capacity 1.44-1.68x actual); a rolling or seasonal k could trim it (not tested). Feb/Mar unserved under headroom rule 15.7%/5.6% sizes the ramp pre-positioning need.
- Weather-fed day-ahead vs 28-day profile, same hours | ~24-26% vs 28.7% | live pooled WAPE >= profile's over 8 weeks -> plan crews from profile | daily-res good/fair per draw 23.9/25.8% (check2) | 8 weeks (05, check2)
h2 outline: answer; commute shape; season+weather; holiday/functioning; forecast accuracy; plan (rec); misleads + monitoring; watch items; appendix; methods.
Watch items: spring ramp / growth (fleet service-level trigger), stock-outs (log empty/full-dock minutes), forecast skill, outage causes, holidays thin.

## 5. Packaging Plan
brief.html. Charts (render.py light): (1) hourly profile workday (blue) vs weekend (orange) line; (2) avg daily rentals by month bar (blue); (3) forecast error by method hbar (blue = runnable without weather forecast, orange = needs weather forecast, muted = reference/ceiling). Tables: weather/holiday effects; planning P50/P90 by season x block; monitoring triggers. Appendix: ablation & spec choice, P90 coverage, hygiene/recompute, fleet what-if (Little's law), lost rentals.
