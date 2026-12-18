"""Q3 operational metrics + rival checks. Aggregates only.
 (a) planning table: season x day-group x hour block -> mean, P90 hourly rentals (functioning hours)
 (b) low-demand windows: hours with mean < 25% of the season/day-group peak-hour mean
 (c) rain incidence by season (share of functioning hours with rain), wet-hour P90 vs dry
 (d) season-vs-growth rival: matched-temperature comparison of the two fortnights ~1 year apart
     (2017-12-01..14 vs 2018-11-17..30) and spring vs autumn, within hour x day-group x 2.5C bins
 (e) censoring scan: upper-tail shape of hourly counts (a hard system cap would pile hours near max)
 (f) rentals lost on non-functioning hours: weather-informed ratio model trained on all
     functioning hours, predicting the 295 non-functioning hours (model estimate)
 (g) Little's-law conversion of P90 peak-hour rentals into bikes simultaneously in use at
     illustrative trip durations (duration is NOT in the data)"""

import json
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, "scratch")
from features import CAL, HIST_R, D, fit_ratio, load, pred_ratio  # noqa: E402

df = load()
F = df[df.func].copy()
F["dgroup"] = np.where(F.workday == 1, "workday", "weekend/holiday")
blocks = {"night 0-5": range(0, 6), "early 6": [6], "AM peak 7-9": range(7, 10), "midday 10-16": range(10, 17),
          "PM peak 17-20": range(17, 21), "late 21-23": range(21, 24)}
F["block"] = F.hour.map({h: b for b, hs in blocks.items() for h in hs})
res = {}
tab = F.groupby(["season", "dgroup", "block"]).y.agg(
    mean="mean", p90=lambda s: s.quantile(0.9), n="count").reset_index()
tab.to_csv(D + "06_planning_table.csv", index=False)
res["planning_table_rows"] = len(tab)
# season x hour P90 for workdays (for chart)
hp = F.groupby(["season", "dgroup", "hour"]).y.agg(mean="mean", p90=lambda s: s.quantile(0.9)).reset_index()
hp.to_csv(D + "06_hour_profile_season.csv", index=False)

# (b) low-demand windows
low = {}
for (s, g), sub in hp.groupby(["season", "dgroup"]):
    pk = sub["mean"].max()
    hrs = sub[sub["mean"] < 0.25 * pk].hour.tolist()
    low[f"{s}|{g}"] = {"peak_mean": round(pk, 0), "peak_hour": int(sub.loc[sub["mean"].idxmax(), "hour"]),
                       "hours_below_25pct_of_peak": hrs,
                       "peak_to_trough": round(pk / sub["mean"].min(), 1)}
res["low_demand_windows"] = low

# (c) rain incidence by season
res["rain_hour_share_by_season"] = F.groupby("season").apply(lambda g: float((g.rain > 0).mean()),
                                                             include_groups=False).round(3).to_dict()
res["rainy_day_share_by_season"] = F.groupby(["season", "date"]).rain.sum().gt(0).groupby(
    "season").mean().round(3).to_dict()

# (d) season-vs-growth rival
F["tbin"] = np.floor(F.temp / 2.5)


def matched(a, b):
    num = den = 0.0
    n = 0
    for k, ga in a.groupby(["hour", "dgroup", "tbin"]):
        gb = b[(b.hour == k[0]) & (b.dgroup == k[1]) & (b.tbin == k[2])]
        if len(gb) >= 1:
            num += ga.y.sum()
            den += len(ga) * gb.y.mean()
            n += len(ga)
    return {"ratio": num / den, "matched_hours": n, "hours_a": len(a)}


dry = F[(F.rain == 0) & (F.snow == 0)]
a = dry[(dry.date >= "2018-11-17") & (dry.date <= "2018-11-30")]
b = dry[(dry.date >= "2017-12-01") & (dry.date <= "2017-12-14")]
res["late_nov_2018_vs_early_dec_2017_matched"] = matched(a, b)
res["fortnight_mean_temp"] = {"2018-11-17..30": float(a.temp.mean()), "2017-12-01..14": float(b.temp.mean())}
res["fortnight_raw_mean_rentals"] = {"2018-11-17..30": float(a.y.mean()), "2017-12-01..14": float(b.y.mean())}
sp = dry[dry.season == "Spring"]
au = dry[dry.season == "Autumn"]
res["autumn_vs_spring_matched"] = matched(au, sp)
# placebo yardstick for the fortnight comparison: adjacent fortnights inside the year, same method
pl = []
for st in pd.date_range("2018-01-01", "2018-10-15", freq="14D"):
    x = dry[(dry.date >= st + pd.Timedelta(days=14)) & (dry.date < st + pd.Timedelta(days=28))]
    y_ = dry[(dry.date >= st) & (dry.date < st + pd.Timedelta(days=14))]
    if len(x) > 100 and len(y_) > 100:
        pl.append(matched(x, y_)["ratio"])
res["adjacent_fortnight_matched_ratio_range"] = {"n": len(pl), "min": float(np.min(pl)),
                                                 "p10": float(np.percentile(pl, 10)),
                                                 "p90": float(np.percentile(pl, 90)), "max": float(np.max(pl))}

# (e) censoring scan
top = F.y
res["upper_tail_hours"] = {f">={t}": int((top >= t).sum()) for t in (2000, 2500, 3000, 3250, 3500)}
res["max_hourly"] = int(top.max())

# (f) lost rentals on non-functioning hours
WXF = ["temp", "temp_dev", "hum", "wind", "rain", "snow"]
cols = CAL + HIST_R + WXF
mdl = fit_ratio(F, cols)
nf = df[~df.func].copy()
nf_ok = nf[nf.prof28.notna()]
est = pred_ratio(mdl, nf_ok, cols)
res["lost_rentals_nonfunctioning"] = {"hours": len(nf), "hours_estimable": len(nf_ok),
                                      "estimate_total": float(est.sum()),
                                      "share_of_year_rentals": float(est.sum() / (df.y.sum() + est.sum())),
                                      "by_month": est.groupby(nf_ok.month).sum().round(0).to_dict()}
# in-sample known-case check: model on its own training rows reproduces the total
fit_in = pred_ratio(mdl, F[F.prof28.notna()], cols)
res["known_case_in_sample_total_ratio"] = float(fit_in.sum() / F[F.prof28.notna()].y.sum())

# (g) Little's law conversion (illustrative durations)
pk = F[(F.dgroup == "workday") & (F.hour == 18)].groupby("season").y.quantile(0.9)
res["p90_workday_18h_by_season"] = pk.round(0).to_dict()
res["bikes_in_use_at_p90_18h_by_duration_min"] = {
    s: {m: round(v * m / 60) for m in (15, 25, 40)} for s, v in pk.items()}
json.dump(res, open(D + "06_ops_metrics.json", "w"), indent=1, default=str)
print(json.dumps(res, indent=1, default=str))
