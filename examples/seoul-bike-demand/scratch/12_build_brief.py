"""Assemble brief.html from scratch outputs + rendered SVGs. Derived display numbers are written to
scratch/12_brief_numbers.json so every figure in the brief traces to a scratch file."""

import json
import re

RUN = ""
D = RUN + "scratch/"
TPL = "../../.claude/skills/analyse/assets/brief_template.html"


def J(name):
    return json.load(open(D + name))


dg, bt, ab, ops, dr, fx, ck, rc = (J("03_diagnose.json"), J("04_backtest_metrics.json"),
                                   J("05_ablation_weather_noise.json"), J("06_ops_metrics.json"),
                                   J("07_drift_thresholds.json"), J("11_review_fixes.json"),
                                   J("review/check1.json"), J("10_forecast_next_week.json"))
fr, ck2 = J("13_fleet_rule.json"), J("review/check2.json")
cap_next = fr["capacity_for_week_of_2018-12-03"]
css = re.search(r"<style>.*?</style>", open(TPL).read(), re.S).group(0)
svg = {k: open(D + f"charts/{k}.svg").read() for k in ("hour_profile", "month_daily", "accuracy")}


def pct(x, d=0):
    return f"{x * 100:.{d}f}%"


def n0(x):
    return f"{x:,.0f}"


# ---------- derived numbers ----------
prof = dg["hour_profile_mean"]
wk18, wk8, wk4 = prof["workday"][18], prof["workday"][8], prof["workday"][4]
seas = {s["season"]: s for s in dg["season"]}
sum_win = seas["Summer"]["mean_daily_full_days"] / seas["Winter"]["mean_daily_full_days"]
o = bt["overall"]
m3 = fx["M3"]
fs = fx["fleet_signal"]
latest_p90 = fs["trailing28_workday18_p90_asof_2018-11-30"]
mp90 = fs["monthly_workday18_p90"]
winter_lo, winter_hi = min(mp90[k] for k in ("2017-12", "2018-01", "2018-02")), max(
    mp90[k] for k in ("2017-12", "2018-01", "2018-02"))
lost = ops["lost_rentals_nonfunctioning"]
lost_sepnov = sum(v for k, v in lost["by_month"].items() if k in ("9", "10", "11"))
littles = {"Capacity rule, week of 3 Dec 2018 (with headroom)": cap_next["capacity"],
           "Latest trailing 28 days (30 Nov 2018)": latest_p90, "June 2018 (peak month)": mp90["2018-06"],
           "September 2018": mp90["2018-09"], "Winter 2017-18 (highest month)": winter_hi}
lit_tab = {k: {m: round(v * m / 60) for m in (15, 25, 40)} for k, v in littles.items()}
nums = {"peak_to_trough_workday": wk18 / wk4, "summer_vs_winter_daily": sum_win,
        "lost_sepnov": lost_sepnov, "littles_law_bikes_in_use": lit_tab,
        "rain_any_pct_drop": 1 - dg["rain_any_vs_dry"]["ratio"]}
json.dump(nums, open(D + "12_brief_numbers.json", "w"), indent=1)

wx = [("Any rain in the hour", dg["rain_any_vs_dry"]["ratio"], f'{dg["rain_any_vs_dry"]["n_treated_hours_matched"]} hours'),
      ("Light rain (under 2 mm)", dg["rain_lt_2mm_vs_dry"]["ratio"], f'{dg["rain_lt_2mm_vs_dry"]["n_treated_hours_matched"]} hours'),
      ("Heavier rain (2 mm or more)", dg["rain_ge_2mm_vs_dry"]["ratio"], f'{dg["rain_ge_2mm_vs_dry"]["n_treated_hours_matched"]} hours'),
      ("Snowfall recorded", dg["snow_any_vs_none"]["ratio"], f'{dg["snow_any_vs_none"]["n_treated_hours_matched"]} hours'),
      ("Rainy day, 5 mm or more (daily total)", dg["rainy_day_ge5mm_vs_dry_day_ratio"]["ratio"], f'{dg["rainy_day_ge5mm_vs_dry_day_ratio"]["n_rainy_days"]} days'),
      ("Public holiday vs workday, same month (daily total)", dg["holiday_vs_workday_daily_ratio"]["ratio"], f'{dg["holiday_vs_workday_daily_ratio"]["n_holiday_days"]} days (thin)'),
      ("Public holiday vs weekend, same month (daily total)", dg["holiday_vs_weekend_daily_ratio"]["ratio"], f'{dg["holiday_vs_weekend_daily_ratio"]["n_holiday_days"]} days (thin)')]
wx_rows = "\n".join(f'<tr><td>{a}</td><td class="r">{b:.2f}×</td><td class="r">{c}</td></tr>' for a, b, c in wx)
pl = dg["placebo_ratio_random_dry_hours"]
hp = dg["holiday_placebo_workday_ratio"]

# planning table (appendix)
import csv  # noqa: E402

pt = list(csv.DictReader(open(D + "06_planning_table.csv")))
ptd = {(r["season"], r["dgroup"], r["block"]): r for r in pt}
plan_rows = []
for s in ("Spring", "Summer", "Autumn", "Winter"):
    for g in ("workday", "weekend/holiday"):
        def cell(b):
            r = ptd[(s, g, b)]
            return f'{n0(float(r["mean"]))}<br><span class="sub">P90 {n0(float(r["p90"]))}</span>'
        plan_rows.append(f'<tr><td>{s}</td><td>{g.replace("/", " / ")}</td><td class="r">{cell("night 0-5")}</td>'
                         f'<td class="r">{cell("AM peak 7-9")}</td><td class="r">{cell("midday 10-16")}</td>'
                         f'<td class="r">{cell("PM peak 17-20")}</td><td class="r">{cell("late 21-23")}</td></tr>')
plan_rows = "\n".join(plan_rows)
lit_rows = "\n".join(f'<tr><td>{k}</td><td class="r">{n0(littles[k])}</td>' + "".join(
    f'<td class="r">{n0(v)}</td>' for v in lit_tab[k].values()) + "</tr>" for k in littles)
w = ab["WAPE"]
c1 = ck["WAPE"]

html = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Seoul bike-share demand: forecasts and fleet plan</title>
{css}
</head>
<body>
<main class="page">

  <div class="kicker">Fleet availability · Seoul bike share</div>
  <h1>Demand follows the commute and the weather: dispatch from a 2-hour live forecast, roster crews from the weather forecast, and re-set fleet capacity every week</h1>
  <div class="byline">System-wide hourly rentals, 1 Dec 2017 – 30 Nov 2018 (8,760 hours) · forecasts backtested week by week, Mar–Nov 2018</div>
  <div class="rule-bar"></div>

  <section class="bottomline">
    <p>Workday rentals peak at 18:00 (<span class="num">{n0(wk18)}</span> an hour on average, <span class="num">{wk18 / wk4:.0f}×</span> the 04:00 trough). Summer days carry <span class="num">{sum_win:.1f}×</span> winter's rentals, and an hour with rain keeps only about <span class="num">{pct(dg["rain_any_vs_dry"]["ratio"])}</span> of a comparable dry hour's rentals.
    <b>Plan in three layers.</b> Dispatch rebalancing from a 2-hours-ahead forecast on live counts (<span class="num">{pct(o["M3"]["WAPE"])}</span> hourly error vs <span class="num">{pct(o["B1"]["WAPE"])}</span> for a trailing 28-day average). Build the day-ahead crew plan on a weather forecast: without one, no day-ahead model clearly beat the 28-day average. Re-set on-street capacity each week to the recent 90th-percentile 18:00 workday demand plus a headroom learned from past weeks (<span class="num">{n0(cap_next["trailing_p90"])}</span> × <span class="num">{cap_next["k_all_weeks"]:.2f}</span> ≈ <span class="num">{n0(round(cap_next["capacity"], -1))}</span> rentals an hour for the first week of December 2018), not to last winter's levels.</p>
    <p>The data settles the demand patterns and the accuracy of the live-data and 28-day methods. Two things are labelled judgment. The weather-fed plan's ~24–26% assumes forecast errors that could not be measured here, because no forecast archive exists. How many bikes the demand needs depends on trip duration and stock-outs, which the file does not hold. Revisit the plan if the live forecast's 7-day bias stays outside −20% to +10% for 5 days in a row, or if the 28-day average beats the weather-fed plan over the first 8 weeks.</p>
  </section>

  <section class="finding" data-claim="scratch/03_diagnose.json">
    <h2>Workdays have two commute peaks, the evening one largest, and 04:00–07:00 is nearly empty in every season</h2>
    <p class="lead">Workday 08:00 {n0(wk8)}/h and 18:00 {n0(wk18)}/h vs 04:00 {n0(wk4)}/h; weekends peak once, at 17:00 ({n0(dg["weekend_peak"]["mean"])}/h)</p>
    <p>The seven commute hours (07–09 and 17–20) carry <span class="num">{pct(dg["workday_share_7_9_17_20"])}</span> of workday rentals. Hours 04–06 run below a quarter of the peak hour in all eight season × day-type combinations, which makes them the natural window for redistribution and maintenance. Public holidays follow the weekend shape (hour-by-hour correlation {dg["holiday_hour_profile_corr_with_weekend"]:.2f} with weekends vs {dg["holiday_hour_profile_corr_with_workday"]:.2f} with workdays), so plan their timing as weekends. Their daily level ran {dg["holiday_vs_weekend_daily_ratio"]["ratio"]:.2f}× weekends, on only 17 days.</p>
    <figure class="fig">
      {svg["hour_profile"]}
      <figcaption>Mean rentals per hour over functioning hours only. Labelled points: workday morning peak, evening peak and overnight trough.</figcaption>
    </figure>
  </section>

  <section class="finding" data-claim="scratch/03_diagnose.json">
    <h2>Season and rain swing daily demand: summer days carry 4.6× winter's rentals, and wet hours drop to about a fifth</h2>
    <p class="lead">Mean daily rentals: summer {n0(seas["Summer"]["mean_daily_full_days"])}, autumn {n0(seas["Autumn"]["mean_daily_full_days"])}, spring {n0(seas["Spring"]["mean_daily_full_days"])}, winter {n0(seas["Winter"]["mean_daily_full_days"])} (fully functioning days)</p>
    <p>Rentals climb with temperature up to the 25–30°C band ({n0(dg["temp_band"][9]["mean"])}/h) and fall above 30°C. June is the peak month. July–August dip below June and September, a pattern consistent with hotter, wetter weeks, but this run did not isolate it. Rain effects below compare each rainy hour with dry hours at the same hour of day, month and day type. Randomly relabelled dry hours land at {pl["p2.5"]:.2f}–{pl["p97.5"]:.2f}×, so every weather effect is far outside chance. The holiday effect is not: at {dg["holiday_vs_workday_daily_ratio"]["ratio"]:.2f}× it sits at the edge of the {hp["p2.5"]:.3f}–{hp["p97.5"]:.3f}× range for random workdays, on only 17 days.</p>
    <figure class="fig">
      {svg["month_daily"]}
      <figcaption>Average rentals per fully functioning day, rounded to the nearest 100.</figcaption>
    </figure>
    <div class="tbl-title">Rentals relative to comparable baseline hours or days</div>
    <table class="bridge compact">
      <thead><tr><th>Condition</th><th class="r">Rentals vs baseline</th><th class="r">Sample</th></tr></thead>
      <tbody>
{wx_rows}
      </tbody>
    </table>
  </section>

  <section class="finding" data-claim="scratch/06_ops_metrics.json">
    <h2>Non-functioning days are recorded zeros, not low demand, and most fell in busy autumn</h2>
    <p class="lead">{dg["nonfunctioning_days"]["n_days"]} days ({lost["hours"]} hours) with the service off; a rough model estimate puts the missed rentals near {n0(round(lost["estimate_total"], -3))}, about {pct(lost["share_of_year_rentals"], 1)} of the year's potential</p>
    <p>Every hour flagged non-functioning records exactly zero rentals, and every zero-rental hour is non-functioning. {dg["nonfunctioning_days"]["by_season"]["Autumn"]} of the {dg["nonfunctioning_days"]["n_days"]} days fell in September–November, when an average day carried {n0(seas["Autumn"]["mean_daily_full_days"])} rentals, against {n0(seas["Winter"]["mean_daily_full_days"])} in winter. These hours are excluded from every demand figure and model here. Left in, they would read as demand collapses. The data records no reason for the outages, so whether they could have been scheduled is unknown.</p>
  </section>

  <section class="finding" data-claim="scratch/04_backtest_metrics.json">
    <h2>Without a weather forecast, no day-ahead model clearly beat a trailing 28-day average; live counts and weather are what buy accuracy</h2>
    <p class="lead">Hourly error: 28-day average {pct(o["B1"]["WAPE"], 1)} → 2-hours-ahead live model {pct(o["M3"]["WAPE"], 1)}, better in {fx["confirmation_fold_wins"]["M3_beats_B1"]} of {fx["confirmation_fold_wins"]["n"]} later-half weeks and in all 9 test months</p>
    <p>Each method was refitted every week on all earlier data and scored on the following week, which mimics deployment. Every method was scored on the same 5,938 functioning hours. Without target-day weather, a day-ahead model at best matched the plain 28-day average: calendar only scored <span class="num">{pct(w["R_cal"], 1)}</span>, and adding yesterday's weather made it worse (<span class="num">{pct(ab["WAPE"]["M1"], 1)}</span>). Day-to-day swings come mostly from the target day's weather, which only a forecast can supply. Fed daily weather forecasts with illustrative errors, the day-ahead model reached <span class="num">{pct(ck2["daily_good_wape_mean_of_draws"], 1)}</span>–<span class="num">{pct(ck2["daily_fair_wape_mean_of_draws"], 1)}</span>, and <span class="num">{pct(c1["M2d_perfect"], 1)}</span> if the day's weather were known exactly. The 2-hours-ahead model reads live counts and weather from the hour that has just closed and beat the 28-day average in {fx["confirmation_fold_wins"]["M3_beats_B1"]} of {fx["confirmation_fold_wins"]["n"]} weeks of the later half (Aug–Nov), with <span class="num">{pct(fx["wape_confirmation"]["M3"], 1)}</span> vs <span class="num">{pct(fx["wape_confirmation"]["B1"], 1)}</span>. With a full 3-hour lead it scores <span class="num">{pct(c1["M3s"], 1)}</span>.</p>
    <figure class="fig">
      {svg["accuracy"]}
      <figcaption>Blue: runnable from data the operator holds. Orange: needs a weather forecast (*illustrative forecast-error sizes, since actual forecast skill is not in the data). Grey: reference methods and an unreachable ceiling that assumes perfectly known hourly weather.</figcaption>
    </figure>
    <div class="tbl-title">Predictors and when each is known</div>
    <table class="bridge compact">
      <thead><tr><th>Predictor</th><th>Day-ahead plan (issued midnight)</th><th>2-hours-ahead dispatch</th></tr></thead>
      <tbody>
        <tr><td>Hour, weekday, public-holiday calendar</td><td>Known</td><td>Known</td></tr>
        <tr><td>Rentals up to yesterday; trailing 28-day hourly average</td><td>Known</td><td>Known</td></tr>
        <tr><td>Rentals and weather in the hour just closed</td><td>Not yet</td><td>Known</td></tr>
        <tr><td>Yesterday's observed weather</td><td>Known</td><td>Known</td></tr>
        <tr><td>Target-hour temperature, rain, humidity</td><td>Only as a forecast</td><td>Not used</td></tr>
        <tr><td>Whether the service will be running</td><td>Only if the outage is planned</td><td>Known</td></tr>
      </tbody>
    </table>
    <p class="note">Note: realized target-hour weather was used only for the grey ceiling row, never in a method recommended for use.</p>
  </section>

  <section class="rec">
    <h2>Recommendation</h2>
    <table class="bridge compact">
      <thead><tr><th>Layer</th><th>Run it on</th><th>Action</th></tr></thead>
      <tbody>
        <tr><td>Fleet capacity, weekly</td><td>Recent 18:00 demand × learned headroom</td><td>Size on-street bikes to that demand (<span class="nw">≈{n0(round(cap_next["capacity"], -1))}/h</span> for the week of 3 Dec 2018; June peaked at {n0(mp90["2018-06"])}/h) times average trip length, plus station buffer. Backtested, the headroom cut hours short of capacity from {pct(fr["cap_raw"]["exceed_share"])} to {pct(fr["cap_k"]["exceed_share"])}, for about {pct(fr["cap_k"]["capacity_sum_over_actual_sum"] / fr["cap_raw"]["capacity_sum_over_actual_sum"] - 1)} more capacity. The shortfalls that remain fall in the February–March ramp-up (already under way by mid-February, the earliest week tested), so step capacity up by early February, ahead of the signal. Do not cut to last winter's {n0(winter_lo)}–{n0(winter_hi)}/h until the weekly signal itself falls.</td></tr>
        <tr><td>Crew roster, day-ahead</td><td>Weather-fed day-ahead forecast</td><td>Size street crews to the forecast. On days with 5 mm+ of rain forecast, expect about half a dry day's rentals ({dg["rainy_day_ge5mm_vs_dry_day_ratio"]["ratio"]:.2f}×) and move crews to workshop work.</td></tr>
        <tr><td>Rebalancing dispatch, intraday</td><td>2-hours-ahead live forecast, with its 90th-percentile band</td><td>Stage bikes before 07:00 and before 17:00 on workdays. On weekends, pre-position by noon for the 13:00–20:00 plateau. Size to the upper band at peaks: it covered {pct(fx["p90_coverage_common"]["M3"]["coverage_workday_peak_banded"])} of workday peak hours.</td></tr>
        <tr><td>Maintenance and redistribution</td><td>Hour-of-day profile</td><td>Use 04:00–07:00 daily. Do heavy maintenance in December–January (averages of {n0(dg["month_mean_daily_full_days"]["12"])} and {n0(dg["month_mean_daily_full_days"]["1"])} rentals/day) and finish it by early February, before the ramp-up. Use only bikes beyond the weekly capacity setting: last winter's levels may understate this one.</td></tr>
        <tr><td>Planned downtime</td><td>Seasonal profile</td><td>If any outages are plannable, schedule them in December–January rather than September–November, which held {dg["nonfunctioning_days"]["by_season"]["Autumn"]} of the {dg["nonfunctioning_days"]["n_days"]} outage days. Outage causes are not recorded, so this applies only to plannable work.</td></tr>
      </tbody>
    </table>
    <p><b>What rests on data vs judgment.</b> Peak timing, seasonal and rain effects, and the forecast errors come from this data. Converting demand into bike counts, the station buffer, and the forecast-error sizes behind the orange bars are labelled judgment (see the appendix table). <b>Next evidence:</b> starting now, archive each day's issued weather forecast and log empty-dock and full-dock minutes per station. After 8 weeks, the first shows the real day-ahead accuracy and the second shows where rentals understate demand.</p>
  </section>

  <section class="finding" data-claim="scratch/11_review_fixes.json">
    <h2>A demand model misleads where rentals stop measuring demand, where weather is forecast rather than known, and when the demand level shifts</h2>
    <ul>
      <li><b>Rentals are served demand.</b> When a station runs empty, the lost trip never appears, so a model trained on rentals understates peak need exactly where bikes are short. The system-wide upper tail shows no ceiling ({ops["upper_tail_hours"][">=3000"]} hours at or above 3,000/h, {ops["upper_tail_hours"][">=3500"]} above 3,500/h), but station stock-outs cannot be seen in system totals.</li>
      <li><b>Known vs forecast weather.</b> With perfectly known hourly weather the error would be {pct(w["M2f_perfect"], 1)}. With weather known only at daily resolution it is {pct(c1["M2d_perfect"], 1)}, and with forecast-like daily errors {pct(ck2["daily_good_wape_mean_of_draws"], 1)}–{pct(ck2["daily_fair_wape_mean_of_draws"], 1)}. A model trained on observed weather looks better in testing than it will on live forecasts. On rainy days, when staffing changes matter most, even the day-ahead model with perfect daily weather was {pct(ck["WAPE_rainy_days"]["M2d_perfect"])} wrong vs {pct(ck["WAPE_rainy_days"]["B1"])} for the 28-day average and {pct(ck["WAPE_rainy_days"]["M3c"])} for the 2-hour model.</li>
      <li><b>One year cannot separate season from growth.</b> At matched temperatures, late November 2018 ran {ops["late_nov_2018_vs_early_dec_2017_matched"]["ratio"]:.1f}× early December 2017. That is outside the 0.9–1.35× range of neighbouring fortnights, but rests on only {ops["late_nov_2018_vs_early_dec_2017_matched"]["matched_hours"]} matched hours. Last winter's levels may therefore understate next winter, which is why capacity follows the weekly signal.</li>
      <li><b>Trailing methods lag transitions.</b> The 28-day average's weekly bias ranged from {pct(bt["fold_bias_quantiles"]["B1"]["0.05"])} to +{pct(bt["fold_bias_quantiles"]["B1"]["0.95"])} (5th–95th percentile). Its worst month was April, at {pct(bt["wape_by_month"]["4"]["B1"])} error, as demand climbed.</li>
      <li><b>Outage zeros, holidays and system totals.</b> Zeros must stay out of training. Holiday estimates rest on 17 days. System-wide totals say nothing about which stations need rebalancing: that needs station-level flows.</li>
      <li><b>Feedback.</b> Better rebalancing raises rentals at stations that used to run dry, so later rentals partly reflect the plan, not just demand.</li>
    </ul>
    <div class="tbl-title">Drift and service monitors (2-hours-ahead forecast and fleet capacity), with thresholds from their own backtests</div>
    <table class="bridge compact">
      <thead><tr><th>Signal</th><th class="r">Normal (backtest median)</th><th>Alert when</th><th>Action</th></tr></thead>
      <tbody>
        <tr><td>7-day bias (forecast − actual) / actual</td><td class="r">{pct(m3["bias7_median"], 1)}</td><td>Outside {pct(m3["bias7_band"][0])} to +{pct(m3["bias7_band"][1])} for {m3["rule"]["bias_persist_days"]}+ days in a row</td><td>Retrain on latest data; dispatch from the 28-day hour average meanwhile</td></tr>
        <tr><td>7-day weighted error</td><td class="r">{pct(m3["wape7_median"], 1)}</td><td>Above {pct(m3["wape7_p95"])} for {m3["rule"]["wape_persist_days"]}+ days in a row</td><td>Same</td></tr>
        <tr><td>28-day share of hours under the upper band</td><td class="r">{pct(m3["cov28_median"], 1)}</td><td>Below 83.5%</td><td>Recompute the band from the latest 8 weeks</td></tr>
        <tr><td>4-week share of workday 18:00 hours above set fleet capacity</td><td class="r">{pct(fr["cap_k_rolling28_exceed"]["median"])}</td><td>Above 25%</td><td>Step capacity up that week, ahead of the trailing signal</td></tr>
      </tbody>
    </table>
    <p class="note">Note: breaches of the bias and error bands alone occurred on {m3["bias7_breach_days"]} and {m3["wape7_breach_days"]} backtest days, in runs of at most 4 days. The 5-day rule was set from that same backtest, so it never fired there by construction, and its live false-alarm rate is untested. The first alert can come about 11 days after go-live. The fleet alert fired only during the February–April ramp-up, on {sum(fr["cap_k_rolling28_exceed"]["days_above_25pct_by_month"].values())} days when capacity really was short. With continuous history it trips about a week into a ramp.</p>
  </section>

  <h2>Watch Items</h2>
  <ul>
    <li>If more than a quarter of workday 18:00 hours over four weeks exceed capacity, add bikes that week rather than waiting for the trailing signal. This is most likely in the spring ramp-up, already under way by mid-February.</li>
    <li>If live weather forecasts score worse than the 28-day average over the first 8 weeks, drop the weather-fed day-ahead model and plan crews from the 28-day average. In the backtest its margin was only about 3–5 points with forecast-like errors.</li>
    <li>If station logs show frequent empty docks at peaks, raise peak capacity above the forecast, because forecasts trained on rentals understate demand there.</li>
    <li>If outage causes turn out to be plannable, move that work out of September–November.</li>
  </ul>

  <section class="appendix">
    <h2>Appendix: Supporting Results</h2>

    <section class="finding" data-claim="scratch/06_planning_table.csv">
      <h3>Seasonal planning baseline: average and 90th-percentile rentals per hour by time block</h3>
      <p class="lead">Each cell shows average rentals per hour with the 90th percentile (P90) beneath, over functioning hours, Dec 2017 – Nov 2018. Use as a floor if growth continues.</p>
      <div class="scroll">
      <table class="bridge tight">
        <thead><tr><th>Season</th><th>Day type</th><th class="r">00–05</th><th class="r">07–09</th><th class="r">10–16</th><th class="r">17–20</th><th class="r">21–23</th></tr></thead>
        <tbody>
{plan_rows}
        </tbody>
      </table>
      </div>
    </section>

    <section class="finding" data-claim="scratch/13_fleet_rule.json">
      <h3>A trailing capacity rule without headroom falls short of demand in a third of workday 18:00 hours</h3>
      <p class="lead">Weekly capacity backtested on workday 18:00 rentals, {fr["n_weeks_evaluated"]} weeks from 12 Feb to 30 Nov 2018 ({fr["n_hours"]} hours). February covers only 12–28 Feb. Headroom is learned only from earlier weeks.</p>
      <table class="bridge compact">
        <thead><tr><th>Capacity rule</th><th class="r">Hours over capacity</th><th class="r">18:00 rentals unserved</th><th class="r">Capacity ÷ actual</th><th>Where shortfalls fall</th></tr></thead>
        <tbody>
          <tr><td>Trailing 28-day 90th percentile</td><td class="r">{pct(fr["cap_raw"]["exceed_share"])}</td><td class="r">{pct(fr["cap_raw"]["unserved_share_of_18h_rentals"], 1)}</td><td class="r">{fr["cap_raw"]["capacity_sum_over_actual_sum"]:.2f}</td><td>February–June, August and September</td></tr>
          <tr class="pick"><td>Same × learned headroom ({fr["k_range"][0]:.2f}–{fr["k_range"][1]:.2f})</td><td class="r">{pct(fr["cap_k"]["exceed_share"], 1)}</td><td class="r">{pct(fr["cap_k"]["unserved_share_of_18h_rentals"], 1)}</td><td class="r">{fr["cap_k"]["capacity_sum_over_actual_sum"]:.2f}</td><td>February ({pct(fr["cap_k"]["by_month_exceed"]["2"])}) and March ({pct(fr["cap_k"]["by_month_exceed"]["3"])}) only</td></tr>
        </tbody>
      </table>
      <p>With headroom, {pct(fr["cap_k"]["by_month_unserved_pct"]["2"] / 100, 1)} of February and {pct(fr["cap_k"]["by_month_unserved_pct"]["3"] / 100, 1)} of March 18:00 rentals still went unserved. That is the gap the early-February step-up has to cover. From April to November the rule over-supplied (capacity {fr["cap_k"]["by_month_capacity_over_actual"]["4"]:.2f}–{fr["cap_k"]["by_month_capacity_over_actual"]["7"]:.2f}× actual), because the learned headroom never forgets the spring ramp. A headroom learned over a rolling window could trim this, but it was not tested.</p>
      <p class="note">Note: "unserved" assumes no rental above the capacity line would happen, a simplification. Whether the extra capacity pays depends on bike holding cost against the value of a lost rental, neither of which is in the data.</p>
    </section>

    <section class="finding" data-claim="scratch/12_brief_numbers.json">
      <h3>Converting peak demand into bikes in use depends on trip length, which the data does not hold</h3>
      <p class="lead">Bikes in use at once ≈ rentals per hour × average trip minutes ÷ 60. Trip lengths below are illustrative judgment, not data.</p>
      <table class="bridge compact">
        <thead><tr><th>Workday 18:00 demand basis</th><th class="r">90th pct rentals/h</th><th class="r">15-min trips</th><th class="r">25-min trips</th><th class="r">40-min trips</th></tr></thead>
        <tbody>
{lit_rows}
        </tbody>
      </table>
      <p class="note">Note: add station buffer stock on top. Its size depends on stock-out data not in this file.</p>
    </section>

    <section class="finding" data-claim="scratch/05_ablation_weather_noise.json">
      <h3>Day-ahead models without target-day weather at best match the 28-day average, and yesterday's weather makes them worse</h3>
      <p>Building up the day-ahead model on the same hours: calendar only {pct(w["R_cal"], 1)}; adding demand history {pct(w["R_cal_lags"], 1)}; adding yesterday's weather {pct(w["M1"], 1)}, against the 28-day average at {pct(w["B1"], 1)}. A first version predicting raw counts failed worse ({pct(o["M1a"]["WAPE"], 1)}, {pct(o["M1a"]["bias_pct"])} bias): tree models cannot forecast above levels they have seen, and demand rose through spring. All models were therefore re-specified to predict the ratio to the 28-day average. That choice was made on Mar–Jul and confirmed on Aug–Nov, where the 2-hour model scored {pct(fx["wape_confirmation"]["M3"], 1)} vs {pct(fx["wape_confirmation"]["M3a"], 1)} for the raw-count version ({fx["confirmation_fold_wins"]["M3_beats_M3a"]} of {fx["confirmation_fold_wins"]["n"]} weeks).</p>
    </section>

    <section class="finding" data-claim="scratch/11_review_fixes.json">
      <h3>The upper band is about right overall and slightly thin at workday peaks</h3>
      <p>The band constant came only from earlier weeks. On the 5,602 banded hours, actual rentals fell under the 2-hour model's upper band in {pct(fx["p90_coverage_common"]["M3"]["coverage_banded"], 1)} of hours ({pct(fx["p90_coverage_common"]["M3"]["coverage_workday_peak_banded"], 1)} at workday peaks, {pct(fx["p90_coverage_common"]["M3"]["coverage_offpeak_banded"], 1)} off-peak), against a 90% target.</p>
    </section>

    <section class="finding" data-claim="scratch/08_independent_recompute.json">
      <h3>Data checks passed, and the headline figures reproduce by an independent query</h3>
      <p>8,760 rows match 8,760 distinct date-hour keys: 365 days × 24 hours, no gaps, no nulls, and dates parsed day-first with zero failures. Humidity reads 0 in 17 hours over 5 days in May 2018 (likely a sensor fault, kept). Visibility is capped at 2,000. A separate SQL query from the raw file reproduces total rentals ({n0(dg["coverage"]["total_rentals"])}), the four seasonal daily averages, and the 28-day average's {pct(o["B1"]["WAPE"], 1)} error on the same 5,938 hours.</p>
    </section>
  </section>

  <section class="backmatter">
    <h2>Methodology &amp; Technical Details</h2>
    <div class="method">
      <p>Source: data.csv, 8,760 hourly system-wide records (rented bike count, hour, temperature, humidity, wind, visibility, dew point, solar radiation, rainfall, snowfall, season, holiday, functioning day), 1 Dec 2017 – 30 Nov 2018. The file does not contain station-level flows, fleet size, trip duration, stock-outs, weather forecasts, outage reasons or a second year, so those parts of the question are answered as labelled judgment or monitoring steps. Demand figures use the 8,465 functioning hours. Weather effects are ratios of mean rentals inside hour × month × day-type strata, weighted by treated hours, with a random-relabel placebo. Holiday effects use month-matched daily totals with a random-workday placebo.</p>
      <p>Forecasts: rolling-origin backtest, 39 weekly folds (5 Mar – 30 Nov 2018), expanding window, refitted weekly, scored on a common set of 5,938 functioning hours. Not scored: 295 non-functioning hours, and 271 functioning hours (mostly right after outages) that lacked baseline history. Metric: weighted absolute percentage error (sum of absolute errors ÷ sum of actuals) and signed bias. Models: gradient-boosted trees with Poisson loss and fixed hyperparameters, predicting the ratio to the trailing 28-day same-hour × workday/non-workday average (Poisson offset). Weather what-ifs feed the day-ahead model daily-resolution weather (daily temperature, humidity, wind, rain, snow) with day-level temperature (±1.5/3°C) and humidity error, and drop or invent rainy days (20/40% missed, 10/20% false alarms). Each noise draw was scored separately and the three draws averaged. These error sizes are illustrative, not measured. Fleet capacity rule: trailing 28-day 90th percentile of workday 18:00 rentals (as of the day before each Monday) × the 90th percentile of actual-to-trailing ratios over all earlier weeks. The 90th-percentile band is ŷ + c√ŷ, with c taken from earlier folds' standardized residuals. Monitor thresholds come from the 2-hour model's own out-of-sample residuals on calendar-day windows.</p>
    </div>
  </section>

</main>
</body>
</html>
"""
open(RUN + "brief.html", "w").write(html)
print("brief written", len(html))
