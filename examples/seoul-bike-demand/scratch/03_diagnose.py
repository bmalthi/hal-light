"""Q1 diagnosis: demand by hour, day type, season, weather, holiday, functioning-day.
All outputs aggregate. Writes scratch/03_diagnose.json."""

import json
import numpy as np
import pandas as pd

SRC = "scratch/data/data.csv"
OUT = "scratch/03_diagnose.json"

raw = pd.read_csv(SRC, dtype=str)
raw.columns = ["date", "y", "hour", "temp", "hum", "wind", "vis", "dew", "sol", "rain",
               "snow", "season", "holiday", "fd"]
df = raw.copy()
df["date"] = pd.to_datetime(df["date"], format="%d/%m/%Y")
for c in ["y", "hour", "temp", "hum", "wind", "vis", "dew", "sol", "rain", "snow"]:
    df[c] = pd.to_numeric(df[c], errors="raise")
df["dow"] = df["date"].dt.dayofweek
df["month"] = df["date"].dt.month
df["is_hol"] = df["holiday"].eq("Holiday")
df["is_wkend"] = df["dow"] >= 5
df["daytype"] = np.where(df["is_hol"], "holiday", np.where(df["is_wkend"], "weekend", "workday"))
df["functioning"] = df["fd"].eq("Yes")
F = df[df["functioning"]].copy()
res = {}

res["coverage"] = {
    "rows": len(df), "functioning_hours": int(df.functioning.sum()),
    "nonfunctioning_hours": int((~df.functioning).sum()),
    "first_date": str(df.date.min().date()), "last_date": str(df.date.max().date()),
    "total_rentals": int(df.y.sum()),
    "mean_per_functioning_hour": float(F.y.mean()),
}

# daily totals for fully functioning days
day = df.groupby("date").agg(y=("y", "sum"), nf=("functioning", lambda s: (~s).sum()),
                             season=("season", "first"), daytype=("daytype", "first"),
                             month=("month", "first"), rain=("rain", "sum"),
                             temp=("temp", "mean")).reset_index()
fullday = day[day.nf == 0]
res["daily_total_full_days"] = {
    "n_days": len(fullday), "mean": float(fullday.y.mean()), "median": float(fullday.y.median()),
    "p10": float(fullday.y.quantile(.1)), "p90": float(fullday.y.quantile(.9)),
    "min": int(fullday.y.min()), "max": int(fullday.y.max())}

# hour x daytype profile (functioning hours)
prof = F.groupby(["daytype", "hour"]).y.mean().unstack(0)
res["hour_profile_mean"] = {k: [round(v, 1) for v in prof[k].tolist()] for k in prof.columns}
res["hour_profile_n_days"] = F.groupby("daytype").date.nunique().to_dict()
wk = prof["workday"]
res["workday_peaks"] = {"am_peak_hour": int(wk.loc[5:11].idxmax()), "am_peak": float(wk.loc[5:11].max()),
                        "pm_peak_hour": int(wk.loc[12:23].idxmax()), "pm_peak": float(wk.loc[12:23].max()),
                        "trough_hour": int(wk.idxmin()), "trough": float(wk.min())}
we = prof["weekend"]
res["weekend_peak"] = {"hour": int(we.idxmax()), "mean": float(we.max())}
# share of workday rentals in commute windows 7-9 and 17-20
wF = F[F.daytype == "workday"]
res["workday_share_7_9_17_20"] = float(wF[wF.hour.isin([7, 8, 9, 17, 18, 19, 20])].y.sum() / wF.y.sum())

# season
seas = []
for s, g in df.groupby("season"):
    gF = g[g.functioning]
    gd = fullday[fullday.season == s]
    seas.append({"season": s, "n_days": int(g.date.nunique()), "nonfunc_hours": int((~g.functioning).sum()),
                 "mean_per_func_hour": float(gF.y.mean()), "mean_daily_full_days": float(gd.y.mean()),
                 "n_full_days": len(gd),
                 "p90_hourly": float(gF.y.quantile(.9)), "p95_hourly": float(gF.y.quantile(.95)),
                 "max_hourly": int(gF.y.max()),
                 "workday_18h_mean": float(gF[(gF.hour == 18) & (gF.daytype == "workday")].y.mean()),
                 "workday_4h_mean": float(gF[(gF.hour == 4) & (gF.daytype == "workday")].y.mean()),
                 "rentals_share": float(g.y.sum() / df.y.sum())})
res["season"] = seas
res["month_mean_daily_full_days"] = fullday.groupby("month").y.mean().round(0).to_dict()
# yardstick: within-month day-to-day CV of daily totals (same daytype=workday)
cv = fullday[fullday.daytype == "workday"].groupby("month").y.agg(lambda s: s.std() / s.mean())
res["workday_daily_cv_within_month_median"] = float(cv.median())

# temperature bands (functioning hours)
bins = list(range(-20, 45, 5))
F["tband"] = pd.cut(F.temp, bins, right=False)
tb = F.groupby("tband", observed=True).y.agg(["mean", "count"])
res["temp_band"] = [{"band": str(i), "mean": round(r["mean"], 1), "n_hours": int(r["count"])}
                    for i, r in tb.iterrows()]


# stratified weather effects: ratio of means within hour x month x daytype strata,
# weighted by n of 'treated' hours in each stratum
def strat_ratio(mask_treat, mask_ctrl, data):
    d = data.copy()
    d["t"] = mask_treat
    d["c"] = mask_ctrl
    num = den = 0.0
    nt = 0
    for _, g in d.groupby(["hour", "month", "daytype"]):
        gt, gc = g[g.t], g[g.c]
        if len(gt) == 0 or len(gc) < 3:
            continue
        num += len(gt) * gt.y.mean()
        den += len(gt) * gc.y.mean()
        nt += len(gt)
    return {"ratio": num / den if den else None, "n_treated_hours_matched": nt,
            "n_treated_hours_total": int(mask_treat.sum())}


res["rain_any_vs_dry"] = strat_ratio(F.rain > 0, (F.rain == 0) & (F.snow == 0), F)
res["rain_ge_2mm_vs_dry"] = strat_ratio(F.rain >= 2, (F.rain == 0) & (F.snow == 0), F)
res["rain_lt_2mm_vs_dry"] = strat_ratio((F.rain > 0) & (F.rain < 2), (F.rain == 0) & (F.snow == 0), F)
res["snow_any_vs_none"] = strat_ratio(F.snow > 0, (F.rain == 0) & (F.snow == 0), F)
res["humidity_ge_85_vs_lt_60_dry"] = strat_ratio((F.hum >= 85) & (F.rain == 0), (F.hum < 60) & (F.rain == 0), F)
# placebo for stratified ratio: random 'treatment' of the same size as rain hours, 200 draws
rng = np.random.default_rng(7)
dry = F[(F.rain == 0) & (F.snow == 0)]
k = int((F.rain > 0).sum())
plac = []
for _ in range(200):
    idx = rng.choice(dry.index, size=k, replace=False)
    m = dry.index.isin(idx)
    plac.append(strat_ratio(pd.Series(m, index=dry.index), pd.Series(~m, index=dry.index), dry)["ratio"])
res["placebo_ratio_random_dry_hours"] = {"p2.5": float(np.percentile(plac, 2.5)),
                                         "p97.5": float(np.percentile(plac, 97.5))}

# rain hour-share and day-level: rainy-day (>=5mm daily) vs dry-day daily totals within month/daytype
day_f = fullday.copy()
day_f["rainy"] = day_f.rain >= 5
num = den = 0.0
nr = 0
for _, g in day_f.groupby(["month", "daytype"]):
    a, b = g[g.rainy], g[~g.rainy & (g.rain == 0)]
    if len(a) and len(b) >= 3:
        num += len(a) * a.y.mean()
        den += len(a) * b.y.mean()
        nr += len(a)
res["rainy_day_ge5mm_vs_dry_day_ratio"] = {"ratio": num / den, "n_rainy_days": nr}

# holiday: daily total ratio vs workdays and vs weekends in same month (full days)
hol = fullday[fullday.daytype == "holiday"]


def month_matched(a, b):
    num = den = 0.0
    n = 0
    for m, g in a.groupby("month"):
        bb = b[b.month == m]
        if len(bb) >= 3:
            num += g.y.sum()
            den += len(g) * bb.y.mean()
            n += len(g)
    return num / den, n


r_wd, n1 = month_matched(hol, fullday[fullday.daytype == "workday"])
r_we, n2 = month_matched(hol, fullday[fullday.daytype == "weekend"])
res["holiday_vs_workday_daily_ratio"] = {"ratio": r_wd, "n_holiday_days": n1}
res["holiday_vs_weekend_daily_ratio"] = {"ratio": r_we, "n_holiday_days": n1}
# placebo: random sets of non-holiday workdays (same month counts) vs remaining workdays
wd = fullday[fullday.daytype == "workday"]
pl = []
cnt = hol.month.value_counts()
for _ in range(500):
    pick = pd.concat([wd[wd.month == m].sample(c, random_state=int(rng.integers(1e9)))
                      for m, c in cnt.items() if (wd.month == m).sum() > c + 3])
    rest = wd.drop(pick.index)
    pl.append(month_matched(pick, rest)[0])
res["holiday_placebo_workday_ratio"] = {"p2.5": float(np.percentile(pl, 2.5)),
                                        "p97.5": float(np.percentile(pl, 97.5))}
# holiday hour profile vs weekend (shape)
res["holiday_hour_profile_corr_with_weekend"] = float(np.corrcoef(prof["holiday"], prof["weekend"])[0, 1])
res["holiday_hour_profile_corr_with_workday"] = float(np.corrcoef(prof["holiday"], prof["workday"])[0, 1])

# functioning days
nfd = day[day.nf > 0]
res["nonfunctioning_days"] = {"n_days": len(nfd), "full": int((nfd.nf == 24).sum()),
                              "partial": int((nfd.nf < 24).sum()),
                              "by_season": nfd.season.value_counts().to_dict(),
                              "by_daytype": nfd.daytype.value_counts().to_dict(),
                              "dow": nfd.date.dt.dayofweek.value_counts().sort_index().to_dict()}
part = df[df.date.isin(nfd[nfd.nf < 24].date)]
res["partial_day_nonfunc_hours"] = part[~part.functioning].hour.tolist()

json.dump(res, open(OUT, "w"), indent=1, default=str)
for k_, v in res.items():
    if k_ not in ("hour_profile_mean",):
        print(k_, ":", v)
