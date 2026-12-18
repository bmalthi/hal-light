"""Delta re-review check (aggregates only).
A. Fleet rule backtest: capacity for week W = trailing-28-day P90 of workday-18h rentals as of the
   day before W; exceedance share of workday-18h hours in W (nominal 10%), by month; weekly-change
   trigger breaches by month.
B. Daily-resolution weather good/fair: WAPE per noise draw (not averaged predictions).
C. Coverage trigger (<84%) in-sample breach days from 11_monitor_series_M3.csv.
"""
import json
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, "scratch")
from features import CAL, HIST_R, D, fit_ratio, folds, load, pred_ratio  # noqa: E402

df = load()
out = {}
# A
F = df[df.func & (df.workday == 1) & (df.hour == 18)].set_index("date").y
allcal = pd.date_range(df.date.min(), df.date.max(), freq="D")
s = F.reindex(allcal)
p90 = s.rolling("28D", min_periods=10).quantile(0.9)
rows = []
for ws in pd.date_range("2018-01-01", df.date.max(), freq="7D"):
    cap = p90.loc[ws - pd.Timedelta(days=1)]
    wk = F[(F.index >= ws) & (F.index < ws + pd.Timedelta(days=7))]
    if np.isnan(cap) or len(wk) == 0:
        continue
    rows.append({"ws": ws, "month": ws.month, "cap": cap, "n": len(wk), "exc": int((wk > cap).sum()),
                 "short": float((wk - cap).clip(lower=0).sum()), "ysum": float(wk.sum())})
R = pd.DataFrame(rows)
out["fleet_rule_weeks"] = len(R)
out["fleet_rule_exceed_share_overall"] = round(float(R.exc.sum() / R.n.sum()), 3)
bym = R.groupby("month").agg(exc=("exc", "sum"), n=("n", "sum"), short=("short", "sum"), ysum=("ysum", "sum"))
out["fleet_rule_exceed_share_by_month"] = (bym.exc / bym.n).round(2).to_dict()
out["fleet_rule_unserved_pct_of_18h_rentals_by_month"] = (bym.short / bym.ysum * 100).round(1).to_dict()
R["chg"] = R.cap.pct_change()
br = R[(R.chg < -0.0922) | (R.chg > 0.237)]
out["weekly_change_trigger_breach_weeks"] = int(len(br))
out["weekly_change_trigger_breach_months"] = br.month.tolist()
# B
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
SCEN = {"good": (1.5, 8, 0.2, 0.1), "fair": (3.0, 12, 0.4, 0.2)}
ND = 3
rng = np.random.default_rng(321)
parts = []
for ws, tr, te in folds(df):
    mdl = fit_ratio(tr, M2d)
    wet_med = float(tr.groupby("date").d_rain.first().loc[lambda q: q > 0].median())
    days = te.date.unique()
    for sname, (tsd, hsd, pmiss, pfa) in SCEN.items():
        for k in range(ND):
            tp = te.copy()
            de = pd.Series(rng.normal(0, tsd, len(days)), index=days)
            he = pd.Series(rng.normal(0, hsd, len(days)), index=days)
            for c in ["d_temp", "d_tmax", "d_temp_dev"]:
                tp[c] = tp[c] + tp.date.map(de)
            tp["d_hum"] = (tp.d_hum + tp.date.map(he)).clip(0, 100)
            rainy = tp.groupby("date").d_rain.first() > 0
            u = pd.Series(rng.random(len(days)), index=days)
            tp.loc[tp.date.map(rainy & (u < pmiss)).astype(bool), "d_rain"] = 0.0
            tp.loc[tp.date.map((~rainy) & (u < pfa)).astype(bool), "d_rain"] = wet_med
            te[f"{sname}_{k}"] = pred_ratio(mdl, tp, M2d)
    parts.append(te)
P = pd.concat(parts)
E = P[P.func].dropna(subset=["prof28", "lag168"])
for sname in SCEN:
    w = [float((E[f"{sname}_{k}"] - E.y).abs().sum() / E.y.sum()) for k in range(ND)]
    avgpred = E[[f"{sname}_{k}" for k in range(ND)]].mean(axis=1)
    out[f"daily_{sname}_wape_per_draw"] = [round(x, 4) for x in w]
    out[f"daily_{sname}_wape_mean_of_draws"] = round(float(np.mean(w)), 4)
    out[f"daily_{sname}_wape_of_averaged_pred"] = round(float((avgpred - E.y).abs().sum() / E.y.sum()), 4)
out["n_hours"] = len(E)
# C
M = pd.read_csv(D + "11_monitor_series_M3.csv", parse_dates=["date"])
out["cov28_days_below_0.84"] = int((M.cov28 < 0.84).sum())
out["cov28_min"] = round(float(M.cov28.min()), 4)
print(json.dumps(out, indent=1, default=str))
json.dump(out, open("scratch/review/check2.json",
                    "w"), indent=1, default=str)
