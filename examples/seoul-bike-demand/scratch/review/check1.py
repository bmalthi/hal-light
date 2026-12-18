"""Stage-1 challenger check (aggregates only).
A. M3 at a strict 3h lead: issued at clock (t-3):00, the last COMPLETE hour is t-4 -> shift(4).
B. Weather-fed day-ahead with DAILY-resolution forecastable weather (no hourly rain timing /
   hourly humidity), perfect/good/fair noise as in 05 (multiple noise draws).
C. Monthly workday-18h level (mean, P90) and winter fleet parameter vs Dec-2018 forecast.
D. Trigger false-alarm rates inside the M3 backtest (07 thresholds).
"""
import json
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, "scratch")
from features import CAL, HIST_R, D, fit_ratio, folds, load, pred_ratio  # noqa: E402

df = load()
# A. strict-lead features
df["y_tm4"] = df.yo.shift(4)
df["prof_tm4"] = df.prof28.shift(4)
df["r_y_tm4"] = df.y_tm4 / df.prof_tm4.clip(lower=1)
df["temp_tm4"] = df.temp.shift(4)
df["temp_tm4_dev"] = df.temp_tm4 - df.temp28
df["rain_tm4"] = df.rain.shift(4)
df["hum_tm4"] = df.hum.shift(4)
M3c = CAL + HIST_R + ["r_y_tm3", "temp_tm3", "temp_tm3_dev", "rain_tm3", "hum_tm3"]
M3s = CAL + HIST_R + ["r_y_tm4", "temp_tm4", "temp_tm4_dev", "rain_tm4", "hum_tm4"]
# B. daily-resolution target-day weather
g = df.groupby("date")
df["d_temp"] = g.temp.transform("mean")
df["d_tmax"] = g.temp.transform("max")
df["d_hum"] = g.hum.transform("mean")
df["d_wind"] = g.wind.transform("mean")
df["d_rain"] = g.rain.transform("sum")
df["d_snow"] = g.snow.transform("max")
df["d_temp_dev"] = df.d_temp - df.temp28
WXD = ["d_temp", "d_tmax", "d_temp_dev", "d_hum", "d_wind", "d_rain", "d_snow"]
M2d = CAL + HIST_R + WXD
SCEN = {"perfect": (0, 0, 0, 0), "good": (1.5, 8, 0.2, 0.1), "fair": (3.0, 12, 0.4, 0.2)}
NDRAW = 3
rng = np.random.default_rng(123)
rows = []
for ws, tr, te in folds(df):
    te["B1"] = te.prof28
    te["M3c"] = pred_ratio(fit_ratio(tr, M3c), te, M3c)
    te["M3s"] = pred_ratio(fit_ratio(tr, M3s), te, M3s)
    mdl = fit_ratio(tr, M2d)
    wet_med = float(tr.groupby("date").d_rain.first().loc[lambda s: s > 0].median())
    days = te.date.unique()
    for s, (tsd, hsd, pmiss, pfa) in SCEN.items():
        acc = np.zeros(len(te))
        nd = 1 if s == "perfect" else NDRAW
        for _ in range(nd):
            tp = te.copy()
            de = pd.Series(rng.normal(0, tsd, len(days)) if tsd else 0.0, index=days)
            he = pd.Series(rng.normal(0, hsd, len(days)) if hsd else 0.0, index=days)
            for c in ["d_temp", "d_tmax", "d_temp_dev"]:
                tp[c] = tp[c] + tp.date.map(de)
            tp["d_hum"] = (tp.d_hum + tp.date.map(he)).clip(0, 100)
            rainy = tp.groupby("date").d_rain.first() > 0
            u = pd.Series(rng.random(len(days)), index=days)
            miss = rainy & (u < pmiss)
            fa = (~rainy) & (u < pfa)
            tp.loc[tp.date.map(miss).astype(bool), "d_rain"] = 0.0
            tp.loc[tp.date.map(fa).astype(bool), "d_rain"] = wet_med
            acc += pred_ratio(mdl, tp, M2d)
        te["M2d_" + s] = acc / nd
    rows.append(te)
P = pd.concat(rows)
E = P[P.func].dropna(subset=["B1", "lag168"])
cols = ["B1", "M3c", "M3s", "M2d_perfect", "M2d_good", "M2d_fair"]
out = {"n_hours": len(E)}
out["WAPE"] = {c: round(float((E[c] - E.y).abs().sum() / E.y.sum()), 4) for c in cols}
out["bias"] = {c: round(float((E[c] - E.y).sum() / E.y.sum()), 4) for c in cols}
E["wk"] = E.date.dt.to_period("W-SUN")
fw = E.groupby("wk").apply(lambda q: pd.Series({c: (q[c] - q.y).abs().sum() / q.y.sum() for c in cols}),
                           include_groups=False)
out["weeks_beating_B1"] = {c: int((fw[c] < fw.B1).sum()) for c in cols if c != "B1"}
out["n_weeks"] = len(fw)
pk = E.workday.eq(1) & E.hour.isin([7, 8, 9, 17, 18, 19])
out["WAPE_workday_peak"] = {c: round(float((E[c] - E.y)[pk].abs().sum() / E.y[pk].sum()), 4) for c in cols}
# rainy-day hours only (daily rain > 0): where timing matters
rd = E.d_rain > 0
out["WAPE_rainy_days"] = {c: round(float((E[c] - E.y)[rd].abs().sum() / E.y[rd].sum()), 4) for c in cols}
out["n_rainy_day_hours"] = int(rd.sum())

# C. monthly workday 18h level
F = df[df.func]
w18 = F[(F.workday == 1) & (F.hour == 18)]
out["workday18_by_month"] = {str(k): {"mean": round(float(v.mean())), "p90": round(float(v.quantile(0.9))),
                                      "n": int(len(v))}
                             for k, v in w18.groupby(w18.date.dt.to_period("M")).y}
dec1 = w18[(w18.date >= "2017-12-01") & (w18.date <= "2017-12-14")].y
out["workday18_2017-12-01..14_mean"] = round(float(dec1.mean()))
nov2 = w18[(w18.date >= "2018-11-17") & (w18.date <= "2018-11-30")].y
out["workday18_2018-11-17..30_mean"] = round(float(nov2.mean()))
out["temp_mean_dec2017_first2wk_vs_nov2018_last2wk"] = [
    round(float(F[(F.date >= "2017-12-01") & (F.date <= "2017-12-14")].temp.mean()), 1),
    round(float(F[(F.date >= "2018-11-17") & (F.date <= "2018-11-30")].temp.mean()), 1)]

# D. trigger false alarms inside backtest (M3)
r = pd.read_csv(D + "07_rolling_M3.csv", parse_dates=["date"]).dropna()
bias_br = (r.rolling7_bias < -0.1747) | (r.rolling7_bias > 0.1132)
wape_br = r.rolling7_wape > 0.30


def episodes(m):
    m = m.astype(int).values
    return int(((m[1:] == 1) & (m[:-1] == 0)).sum() + (m[0] == 1))


out["M3_backtest_days_evaluated"] = int(len(r))
out["M3_bias_trigger_breach_days"] = int(bias_br.sum())
out["M3_bias_trigger_episodes"] = episodes(bias_br)
out["M3_wape_trigger_breach_days"] = int(wape_br.sum())
out["M3_wape_trigger_episodes"] = episodes(wape_br)
out["M3_any_trigger_breach_days"] = int((bias_br | wape_br).sum())
# span of the 7-row windows in calendar days (07 rolls over rows, not calendar days)
dd = pd.Series(sorted(E.date.unique()))
span = (dd - dd.shift(6)).dt.days + 1
out["rolling7_windows_spanning_gt7_calendar_days"] = int((span > 7).sum())
out["rolling7_max_calendar_span"] = int(span.max())
# hours per day in the monitor basis (partial days)
hp = E.groupby("date").size()
out["days_with_lt24_hours_in_basis"] = int((hp < 24).sum())
print(json.dumps(out, indent=1))
json.dump(out, open("scratch/review/check1.json",
                    "w"), indent=1)
