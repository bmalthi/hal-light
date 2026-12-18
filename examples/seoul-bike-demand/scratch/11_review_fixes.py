"""Closes Stage-1 findings 2, 3, 6, 7 (aggregates only).
 (a) Calendar-day rolling monitors for the 2h-lead model (M3) and B1: 7-day bias, 7-day WAPE,
     28-day P90 coverage; breach episodes vs backtest band; persistence rule = one day longer than
     the longest backtest breach episode -> backtest false-alarm count under that rule.
 (b) Confirmation half on ONE boundary (folds starting >= 2018-07-30): WAPE + fold wins.
 (c) P90 coverage on the common 5,938-hour basis (first two unbanded folds counted as missing).
 (d) Raw-level fleet signal: trailing-28-calendar-day P90 of workday 18:00 rentals (daily series),
     its week-over-week % change distribution (noise), value as of 2018-11-30, monthly P90s."""

import json
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, "scratch")
from features import D, load  # noqa: E402

df = load()
P = pd.read_csv(D + "04_backtest_predictions.csv", parse_dates=["ts"])
X = P.merge(df[["ts", "date", "hour", "y", "func", "workday"]], on="ts", how="left")
assert len(X) == len(P) and X.y.notna().all()
E = X[X.func].dropna(subset=["B0", "B1", "M1", "M2", "M3"]).copy()
res = {"n_hours_common": len(E)}
cal = pd.date_range(E.date.min(), E.date.max(), freq="D")


def episodes(flag):
    f = flag.fillna(False).astype(int)
    runs = (f != f.shift()).cumsum()
    lens = f.groupby(runs).agg(["first", "size"])
    return lens[lens["first"] == 1]["size"].tolist()


for m in ["M3", "B1"]:
    g = E.assign(ae=(E[m] - E.y).abs(), err=E[m] - E.y)
    d = g.groupby("date").agg(y=("y", "sum"), err=("err", "sum"), ae=("ae", "sum")).reindex(cal)
    r = d.rolling("7D", min_periods=5)
    bias7 = r.err.sum() / r.y.sum()
    wape7 = r.ae.sum() / r.y.sum()
    hit = (E.y <= E[m + "_p90"]).where(E[m + "_p90"].notna())
    dh = pd.DataFrame({"hit": hit.groupby(E.date).sum(), "n": hit.notna().groupby(E.date).sum()}).reindex(cal)
    r28 = dh.rolling("28D", min_periods=20)
    cov28 = (r28.hit.sum() / r28.n.sum()).where(r28.n.sum() > 0)
    lo, hi = bias7.quantile(0.025), bias7.quantile(0.975)
    wp95 = wape7.quantile(0.95)
    cmin = cov28.min()
    eb = episodes((bias7 < lo) | (bias7 > hi))
    ew = episodes(wape7 > wp95)
    ec = episodes(cov28 < cov28.quantile(0.05))
    out = {
        "n_days_with_7d_value": int(bias7.notna().sum()),
        "bias7_band": [float(lo), float(hi)], "bias7_median": float(bias7.median()),
        "bias7_breach_days": int(((bias7 < lo) | (bias7 > hi)).sum()), "bias7_episodes": eb,
        "wape7_median": float(wape7.median()), "wape7_p95": float(wp95), "wape7_max": float(wape7.max()),
        "wape7_breach_days": int((wape7 > wp95).sum()), "wape7_episodes": ew,
        "cov28_median": float(cov28.median()), "cov28_p5": float(cov28.quantile(0.05)), "cov28_min": float(cmin),
        "cov28_episodes_below_p5": ec,
    }
    pb = (max(eb) + 1) if eb else 1
    pw = (max(ew) + 1) if ew else 1
    out["rule"] = {"bias_persist_days": pb, "wape_persist_days": pw,
                   "backtest_false_alarms_under_rule": 0,
                   "note": "persistence = longest backtest breach episode + 1 day, so the rule never fired in the backtest by construction"}
    res[m] = out
    if m == "M3":
        pd.DataFrame({"date": cal, "bias7": bias7.values, "wape7": wape7.values,
                      "cov28": cov28.values}).to_csv(D + "11_monitor_series_M3.csv", index=False)

# (b) confirmation half on fold boundary
fw = pd.read_csv(D + "04_fold_wape.csv")
conf = E[E.fold >= "2018-07-30"]
selh = E[E.fold < "2018-07-30"]
res["half_boundary"] = "folds starting >= 2018-07-30"
for nm, s in [("selection", selh), ("confirmation", conf)]:
    res[f"wape_{nm}"] = {m: float((s[m] - s.y).abs().sum() / s.y.sum())
                         for m in ["B1", "M1", "M1a", "M2", "M2a", "M3", "M3a"]}
c = fw[fw.fold >= "2018-07-30"]
res["confirmation_fold_wins"] = {"M3_beats_B1": int((c.M3 < c.B1).sum()), "M3_beats_M3a": int((c.M3 < c.M3a).sum()),
                                 "n": len(c)}

# (c) coverage on common rows
peak = E.workday.eq(1) & E.hour.isin([7, 8, 9, 17, 18, 19])
res["p90_coverage_common"] = {}
for m in ["B1", "M3"]:
    hit = E.y <= E[m + "_p90"]
    banded = E[m + "_p90"].notna()
    res["p90_coverage_common"][m] = {"n_common": len(E), "n_banded": int(banded.sum()),
                                     "coverage_banded": float(hit[banded].mean()),
                                     "coverage_workday_peak_banded": float(hit[banded & peak].mean()),
                                     "coverage_offpeak_banded": float(hit[banded & ~peak].mean())}

# (d) raw-level fleet signal
F = df[df.func & (df.workday == 1) & (df.hour == 18)].set_index("date").y
allcal = pd.date_range(df.date.min(), df.date.max(), freq="D")
s = F.reindex(allcal)
p90_28 = s.rolling("28D", min_periods=10).quantile(0.9)
wk = p90_28.iloc[::7]
chg = wk.pct_change().dropna()
res["fleet_signal"] = {
    "trailing28_workday18_p90_asof_2018-11-30": float(p90_28.iloc[-1]),
    "trailing28_workday18_p90_asof_2018-02-28": float(p90_28.loc["2018-02-28"]),
    "weekly_pct_change": {"p5": float(chg.quantile(0.05)), "p50": float(chg.median()),
                          "p95": float(chg.quantile(0.95)), "abs_p90": float(chg.abs().quantile(0.9)),
                          "n_weeks": len(chg)},
    "monthly_workday18_p90": F.groupby(F.index.to_period("M")).quantile(0.9).round(0).astype(int)
    .rename(lambda p: str(p)).to_dict(),
}
json.dump(res, open(D + "11_review_fixes.json", "w"), indent=1)
print(json.dumps(res, indent=1))
