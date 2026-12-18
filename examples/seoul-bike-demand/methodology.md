# Methodology — Seoul bike-share demand, forecasts and fleet plan

## Ask and framing
Advise a city bike-share operator on fleet availability. The four questions (prompt.md) are: diagnose demand by hour, season, weather, holiday and functioning day; build a forecast with predictors known before deployment; recommend service-level, staffing and rebalancing actions; and explain where a model misleads and how to monitor drift. Tier: Full run. Deliverable: brief.html.

Framing decisions:
- **Unit and estimand.** System-wide rentals per hour. Forecast quality is the weighted absolute percentage error (WAPE = Σ|forecast − actual| / Σ actual) plus signed bias, over functioning hours.
- **Two decision clocks.** (a) Day-ahead, issued at midnight before day D. It may use the calendar, the holiday flag, rentals up to D-1 and D-1's observed weather; target-day weather enters only as a forecast. (b) 2-hours-ahead dispatch, issued at (t-2):00 once hour t-3 has closed, using rentals and weather from hour t-3. The first review caught that this model had been mislabelled "3-hours-ahead". A strict 3-hour lead is reported alongside it.
- **Non-functioning hours.** They are excluded from every demand statistic and from model training and evaluation, and treated separately. All 295 record exactly 0 rentals, and every 0 is non-functioning.
- **Fleet sizing.** Expressed as served demand to cover (rentals/hour). Converting it to bikes needs trip duration and station buffer, which the file does not hold, so the conversion is labelled judgment (Little's-law what-if table).

## Source
- `data.csv`, a local user-supplied file: 8,760 rows × 14 columns, 1 Dec 2017 – 30 Nov 2018. No data dictionary ships with it. No domain knowledge base is configured.
- Sensitivity: sensitive, the default; the user did not declare it non-sensitive. The file was read in memory and scripts print aggregates only. Backtest model outputs were saved without observed counts or weather (`04_backtest_predictions.csv`) and deleted at run close; re-running `04_model_backtest.py` regenerates them.

## Data handling (counts)
- Read as text first, then parsed. Dates come in four d/m/yyyy shapes, with 0 parse failures under `%d/%m/%Y` (365 days). 8,760 rows = 8,760 distinct (date, hour) keys, 24 hours every day. No nulls, no duplicates (01, 02).
- Seasons are meteorological. Holiday is a whole-day flag on 18 days, 17 of them fully functioning.
- Humidity = 0 in 17 hours over 5 days in May 2018, a suspected sensor fault; kept, and immaterial to tree models. Visibility is capped at 2,000 in 2,245 hours.
- Non-functioning: 295 hours on 13 days (12 full days, plus one partial day covering hours 0–6); 11 of the 13 days fall in Sep–Nov.

## Definitions and methods
- **Weather and holiday effects (03).** Ratio of mean rentals in treated vs control hours inside hour × month × day-type strata, weighted by the number of treated hours. Placebo: 200 random relabellings of dry hours (2.5–97.5% range 0.98–1.03). Holidays use month-matched daily totals against workdays and against weekends, with a placebo of 500 random workday sets (range 0.815–1.146).
- **Season vs growth (06).** Matched-temperature comparison of late Nov 2018 against early Dec 2017, set against the range of adjacent-fortnight ratios. It rests on only 65 matched hours, which is thin.
- **Forecast backtest (04).** Rolling origin, 39 weekly folds from 5 Mar to 30 Nov 2018, with an expanding window refitted every week. All methods are scored on the same 5,938 functioning hours. Not scored: 295 non-functioning hours, and 271 functioning hours without baseline history, mostly right after outages.
  - B0: same hour last week.
  - B1: trailing-28-day mean for the same hour, separately for workdays and non-workdays.
  - M-models: HistGradientBoosting with Poisson loss and fixed hyperparameters (lr 0.05, 400 iterations, 31 leaves, minimum 20 samples per leaf; never tuned on test). They predict the ratio to B1, i.e. a Poisson offset implemented as target y/B1 with sample weight B1.
  - The first specification used absolute targets (M1a/M2a/M3a). It under-forecast by 13% because trees cannot extrapolate above the training range in a year where demand was rising. The ratio specification was chosen on the Mar–Jul folds and confirmed on Aug–Nov (folds starting on or after 2018-07-30): 14.7% vs 16.4%, better in 13 of 18 weeks.
- **Weather what-ifs (05; review check2).**
  - Realized target-hour weather is used only as an unreachable ceiling (17.2%).
  - Day-ahead with daily-resolution weather: perfect 21.6%; with illustrative forecast error, scored per noise draw, "good" 23.9% and "fair" 25.8%. Good = daily temperature σ 1.5°C, humidity σ 8 points, 20% of rainy days missed, 10% false alarms. Fair = 3°C, 12 points, 40%, 20%.
  - The 21.5% / 25.4% figures in 05 keep realized hourly rain timing, so they are not used as the headline.
- **Prediction band.** ŷ + c√ŷ, where c is the 90th percentile of standardized out-of-sample residuals from earlier folds only.
- **Drift monitors (07, 11).** Calendar-day windows over the 2-hour model's out-of-sample errors.
  - 7-day bias band [−19.9%, +9.7%] and 7-day WAPE above 31.0%, each requiring 5 consecutive days. The persistence was set from the same backtest (longest breach run 4 days), so the live false-alarm rate is untested.
  - 28-day band coverage below 83.5% (backtest minimum 83.95%).
- **Fleet capacity rule (13).** Trailing-28-day P90 of workday-18:00 rentals as of the day before each Monday, × k, where k is the 90th percentile of actual/trailing ratios over all prior weeks (at least 8).
  - Out-of-sample over 42 weeks: 8.9% of hours exceed capacity, against 33% with no headroom; 0.7% vs 3.4% of 18:00 rentals unserved; capacity/actual 1.50 vs 1.23. The misses fall in February and March.
  - Service-level trigger: more than 25% of workday-18:00 hours over capacity across a rolling 4 weeks.
- **Rough lost-rentals estimate (06).** A weather-fed ratio model trained on all functioning hours, predicting the 295 non-functioning hours: about 313k rentals, 4.8% of potential. In-sample total ratio 1.00001.

## Checks run
- Independent recompute (08): DuckDB SQL straight from the raw CSV reproduces total rentals 6,172,314, the four seasonal daily means, workday 18:00 means, and B1's 28.7% on the same 5,938 rows.
- Flip test: the 2-hour model against B1 is better in 36/39 weeks, 16/18 in the confirmation half, and in all 9 months. At a strict 3-hour lead it scores 21.4% and wins 32/39.
- Ablation (05): calendar-only ratio model 28.1%; adding demand lags 29.0%; adding yesterday's weather 35.2%; against B1 at 28.7%.
- Known-case: no negative predictions; in-sample totals reproduce.
- Review: Stage 1 Map Challenger (3 majors), then a delta pass (2 new majors), then a second delta pass. All majors were closed by changing the parameter or rule (scratch/review/findings.md). Stage 2 Delivery Audit was done after the brief was built.

## Not run, and why
- Yesterday-weather ablation inside the 2-hour model. It could only improve that model, so it cannot change the call.
- Real day-ahead accuracy with archived weather forecasts: not in the data. This is the next evidence step.
- Station-level stock-outs and censored demand: no station availability data. The recommendation is to log empty-dock and full-dock minutes.
- Outage causes: no reason column, so the downtime advice is conditional on outages being plannable.
- Season vs year-on-year growth: one year only. The fleet rule follows the trailing signal instead of last year's levels.
- A weather-free forecast for Dec 2018 (10_forecast_next_week) was computed but not shipped as a forecast, because the trailing profile lags the winter transition. Only its fold-win counts are used.

## Files
Root: prompt.md, map.md, run_log.md, methodology.md, brief.html. All scripts and outputs are in scratch/; review files are in scratch/review/.
