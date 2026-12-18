"""Q2: rolling-origin (weekly, expanding window) backtest of hourly rented-bike forecasts.

Deployment clocks
  Day-ahead (issued 24:00 of D-1 for all 24 hours of D):
    B0  seasonal naive: same hour, same weekday last week
    B1  trailing-28-day profile: mean of same hour x day-group (workday / non-workday) over D-28..D-1
    M1  boosted trees, calendar + demand history + yesterday's observed weather (all known at issue)
    M2  M1 + target-hour realized weather  (ORACLE: perfect weather forecast; upper bound only)
  Intraday (issued at t-3 for hour t):
    M3  M1 + demand and weather observed at t-3
  Two specs per model:
    *a  absolute target (y) with level features -- first spec tried
    (no suffix) ratio-to-baseline: Poisson with offset log(B1), implemented as target y/B1 with
        sample_weight B1; features made scale-free. Added after *a under-forecast (trees cannot
        extrapolate above the training range in a single, rising year).
Evaluation: functioning hours only (non-functioning hours are recorded as 0 rentals by
construction; see 02_dates_keys). Hyperparameters fixed a priori, never tuned on test weeks.
P90 upper band: yhat + c*sqrt(yhat), c = 90th pct of standardized out-of-sample residuals from
PRIOR folds only (no test leakage).
"""

import json
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

SRC = "scratch/data/data.csv"
D = "scratch/"

raw = pd.read_csv(SRC, dtype=str)
raw.columns = ["date", "y", "hour", "temp", "hum", "wind", "vis", "dew", "sol", "rain",
               "snow", "season", "holiday", "fd"]
df = raw.copy()
df["date"] = pd.to_datetime(df["date"], format="%d/%m/%Y")
for c in ["y", "hour", "temp", "hum", "wind", "vis", "dew", "sol", "rain", "snow"]:
    df[c] = pd.to_numeric(df[c], errors="raise")
df = df.sort_values(["date", "hour"]).reset_index(drop=True)
df["ts"] = df["date"] + pd.to_timedelta(df["hour"], unit="h")
assert df.ts.is_monotonic_increasing and df.ts.diff().dropna().eq(pd.Timedelta("1h")).all()
df["func"] = df.fd.eq("Yes")
df["hol"] = df.holiday.eq("Holiday").astype(int)
df["dow"] = df.date.dt.dayofweek
df["wkend"] = (df.dow >= 5).astype(int)
df["workday"] = ((df.wkend == 0) & (df.hol == 0)).astype(int)
df["month"] = df.date.dt.month
df["yo"] = df.y.where(df.func)  # observed demand; NaN on non-functioning hours

# ---- day-ahead history features (all from D-1 or earlier) ----
df["lag24"] = df.yo.shift(24)
df["lag168"] = df.yo.shift(168)
daily = df.groupby("date").agg(dmean=("yo", "mean"), dtemp=("temp", "mean"), drain=("rain", "sum"),
                               dsnow=("snow", "max"), workday=("workday", "first")).reset_index()
daily["prev_dmean"] = daily.dmean.shift(1)
daily["prev_dtemp"] = daily.dtemp.shift(1)
daily["prev_drain"] = daily.drain.shift(1)
daily["prev_dsnow"] = daily.dsnow.shift(1)
daily["mean7"] = daily.dmean.shift(1).rolling(7, min_periods=4).mean()
daily["temp28"] = daily.dtemp.shift(1).rolling(28, min_periods=14).mean()
df = df.merge(daily[["date", "prev_dmean", "prev_dtemp", "prev_drain", "prev_dsnow", "mean7", "temp28"]],
              on="date")

# trailing 28-day same-hour x day-group profile (B1)
piv = df.pivot_table(index="date", columns="hour", values="yo", dropna=False).reindex(
    sorted(df.date.unique()))  # keep fully non-functioning days as all-NaN rows
grp = daily.set_index("date").workday
prof = {}
for d0 in piv.index:
    lo = d0 - pd.Timedelta(days=28)
    win = piv[(piv.index >= lo) & (piv.index < d0)]
    g = grp.loc[win.index]
    for wflag in (0, 1):
        sub = win[g == wflag]
        prof[(d0, wflag)] = sub.mean(axis=0) if len(sub) >= 2 else pd.Series(np.nan, index=piv.columns)
df["prof28"] = [prof[(d0, w)][h] for d0, w, h in zip(df.date, df.workday, df.hour)]
# day-level baseline mean (for scale-free yesterday ratio)
df["prof28_day"] = df.groupby("date").prof28.transform("mean")

# ---- intraday (t-3) features ----
df["y_tm3"] = df.yo.shift(3)
df["prof_tm3"] = df.prof28.shift(3)
df["temp_tm3"] = df.temp.shift(3)
df["rain_tm3"] = df.rain.shift(3)
df["hum_tm3"] = df.hum.shift(3)

# ---- scale-free features for ratio specs ----
base = df.prof28.clip(lower=1)
df["r_lag24"] = df.lag24 / base
df["r_lag168"] = df.lag168 / base
df["r_prevday"] = df.prev_dmean / df.prof28_day.clip(lower=1)
df["r_mean7"] = df.mean7 / df.prof28_day.clip(lower=1)
df["prev_dtemp_dev"] = df.prev_dtemp - df.temp28
df["temp_dev"] = df.temp - df.temp28
df["r_y_tm3"] = df.y_tm3 / df.prof_tm3.clip(lower=1)
df["temp_tm3_dev"] = df.temp_tm3 - df.temp28

CAL = ["hour", "dow", "wkend", "hol", "workday"]
HIST_A = ["lag24", "lag168", "prev_dmean", "mean7", "prof28", "prev_dtemp", "prev_drain", "prev_dsnow"]
WX = ["temp", "hum", "wind", "vis", "dew", "sol", "rain", "snow"]
HIST_R = ["r_lag24", "r_lag168", "r_prevday", "r_mean7", "prev_dtemp", "prev_dtemp_dev", "prev_drain",
          "prev_dsnow"]
SPECS = {
    "M1a": ("abs", CAL + HIST_A),
    "M2a": ("abs", CAL + HIST_A + WX),
    "M3a": ("abs", CAL + HIST_A + ["y_tm3", "temp_tm3", "rain_tm3", "hum_tm3"]),
    "M1": ("ratio", CAL + HIST_R),
    "M2": ("ratio", CAL + HIST_R + WX + ["temp_dev"]),
    "M3": ("ratio", CAL + HIST_R + ["r_y_tm3", "temp_tm3", "temp_tm3_dev", "rain_tm3", "hum_tm3"]),
}
MODELS = ["B0", "B1"] + list(SPECS)


def model():
    return HistGradientBoostingRegressor(loss="poisson", learning_rate=0.05, max_iter=400,
                                         max_leaf_nodes=31, min_samples_leaf=20, random_state=0)


start = pd.Timestamp("2018-03-05")  # Monday; >= 3 months of history before first test week
week_starts = pd.date_range(start, df.date.max(), freq="7D")
first_train = df.date.min() + pd.Timedelta(days=28)  # need profile history
preds = []
for ws in week_starts:
    we = ws + pd.Timedelta(days=7)
    tr = df[(df.date >= first_train) & (df.date < ws) & df.func]
    te = df[(df.date >= ws) & (df.date < we)].copy()
    te["fold"] = str(ws.date())
    te["B0"] = te.lag168
    te["B1"] = te.prof28
    for m, (kind, cols) in SPECS.items():
        if kind == "abs":
            te[m] = model().fit(tr[cols], tr.y).predict(te[cols])
        else:
            trr = tr[tr.prof28.notna()]
            b = trr.prof28.clip(lower=1)
            mdl = model().fit(trr[cols], trr.y / b, sample_weight=b)
            te[m] = mdl.predict(te[cols]) * te.prof28.clip(lower=1)
    preds.append(te)
P = pd.concat(preds)

# ---- P90 band: c from prior folds' standardized OOS residuals ----
BAND = ["B1", "M1", "M2", "M3"]
for m in BAND:
    P[m + "_p90"] = np.nan
folds = sorted(P.fold.unique())
cvals = {m: [] for m in BAND}
for i, f in enumerate(folds):
    if i < 2:
        continue
    prior = P[P.fold.isin(folds[:i]) & P.func]
    for m in BAND:
        pr = prior.dropna(subset=[m])
        z = (pr.y - pr[m]) / np.sqrt(pr[m].clip(lower=1))
        c = float(np.quantile(z, 0.9))
        cvals[m].append(c)
        cur = P.fold == f
        P.loc[cur, m + "_p90"] = P.loc[cur, m] + c * np.sqrt(P.loc[cur, m].clip(lower=1))

# Model outputs only (no observed counts or weather) so downstream scripts can re-join actuals
# in memory from the source. Deleted at run close; regenerate by re-running this script.
P[["ts", "fold"] + MODELS + [m + "_p90" for m in BAND]].to_csv(D + "04_backtest_predictions.csv", index=False)

# ---- metrics ----
E = P[P.func].copy()
peak = E.workday.eq(1) & E.hour.isin([7, 8, 9, 17, 18, 19])


def metr(sub, m):
    s = sub.dropna(subset=[m])
    e = s[m] - s.y
    return {"n_hours": len(s), "MAE": float(e.abs().mean()), "RMSE": float(np.sqrt((e ** 2).mean())),
            "WAPE": float(e.abs().sum() / s.y.sum()), "bias_pct": float(e.sum() / s.y.sum())}


common = E.dropna(subset=MODELS)  # same rows for every model
out = {"n_folds": len(folds), "test_window": [folds[0], str(E.date.max().date())],
       "functioning_test_hours": len(E), "common_rows": len(common),
       "excluded_rows_missing_baseline": int(len(E) - len(common)),
       "p90_c_last": {m: cvals[m][-1] for m in BAND}}
out["overall"] = {m: metr(common, m) for m in MODELS}
cp = common[peak.loc[common.index]]
out["workday_peak_hours"] = {m: metr(cp, m) for m in MODELS}
# selection half (Mar-Jul) vs confirmation half (Aug-Nov)
sel = common[common.date < "2018-08-01"]
con = common[common.date >= "2018-08-01"]
out["half_selection_MarJul"] = {m: metr(sel, m)["WAPE"] for m in MODELS}
out["half_confirm_AugNov"] = {m: metr(con, m)["WAPE"] for m in MODELS}
# daily totals over days whose 24 hours are all in `common`
cnt = common.groupby("date").y.count()
fd_ = cnt[cnt == 24].index
dd = common[common.date.isin(fd_)].groupby("date")[["y"] + MODELS].sum()
out["daily_total"] = {m: {"n_days": len(dd), "WAPE": float((dd[m] - dd.y).abs().sum() / dd.y.sum()),
                          "p90_abs_pct_err": float(((dd[m] - dd.y).abs() / dd.y).quantile(0.9))}
                      for m in MODELS}
fw = common.groupby("fold").apply(
    lambda g: pd.Series({m: (g[m] - g.y).abs().sum() / g.y.sum() for m in MODELS}), include_groups=False)
fb = common.groupby("fold").apply(
    lambda g: pd.Series({m: (g[m] - g.y).sum() / g.y.sum() for m in MODELS}), include_groups=False)
fw.to_csv(D + "04_fold_wape.csv")
fb.to_csv(D + "04_fold_bias.csv")
out["fold_wins"] = {"M1_beats_B1": int((fw.M1 < fw.B1).sum()), "M1a_beats_B1": int((fw.M1a < fw.B1).sum()),
                    "M1_beats_M1a": int((fw.M1 < fw.M1a).sum()),
                    "M2_beats_M1": int((fw.M2 < fw.M1).sum()), "M3_beats_M1": int((fw.M3 < fw.M1).sum()),
                    "M2_beats_B1": int((fw.M2 < fw.B1).sum()), "n": len(fw)}
out["fold_wape_quantiles"] = {m: {q: float(fw[m].quantile(q)) for q in (0.1, 0.5, 0.9, 0.95)} for m in MODELS}
out["fold_bias_quantiles"] = {m: {q: float(fb[m].quantile(q)) for q in (0.05, 0.5, 0.95)} for m in MODELS}
bm = common.groupby("month").apply(
    lambda g: pd.Series({**{m: (g[m] - g.y).abs().sum() / g.y.sum() for m in ["B1", "M1", "M2", "M3"]},
                         "n_hours": len(g)}), include_groups=False)
out["wape_by_month"] = bm.round(3).to_dict(orient="index")
cov = {}
for m in BAND:
    s = E.dropna(subset=[m + "_p90"])
    hit = s.y <= s[m + "_p90"]
    cov[m] = {"n_hours": len(s), "coverage": float(hit.mean()),
              "coverage_workday_peak": float(hit[peak.loc[s.index]].mean()),
              "n_workday_peak": int(peak.loc[s.index].sum()),
              "uplift_pct_over_point": float((s[m + "_p90"].sum() - s[m].sum()) / s[m].sum()),
              "uplift_pct_over_point_peak": float(
                  (s[m + "_p90"][peak.loc[s.index]].sum() - s[m][peak.loc[s.index]].sum())
                  / s[m][peak.loc[s.index]].sum())}
out["p90_coverage"] = cov
# known-case checks
out["known_case"] = {m: {"min_pred": float(P[m].min()), "n_negative": int((P[m] < 0).sum())}
                     for m in SPECS}
json.dump(out, open(D + "04_backtest_metrics.json", "w"), indent=1)
for k in ["overall", "workday_peak_hours"]:
    print(k, {m: (round(v["WAPE"], 3), round(v["bias_pct"], 3)) for m, v in out[k].items()})
for k in ["half_selection_MarJul", "half_confirm_AugNov", "fold_wins", "p90_coverage", "known_case",
          "common_rows", "excluded_rows_missing_baseline", "functioning_test_hours"]:
    print(k, out[k])
print("daily", {m: round(v["WAPE"], 3) for m, v in out["daily_total"].items()})
print("by_month", out["wape_by_month"])
print("fold_wape_q", {m: out["fold_wape_quantiles"][m] for m in ["B1", "M1", "M2"]})
print("fold_bias_q", {m: out["fold_bias_quantiles"][m] for m in ["B1", "M1", "M2"]})
