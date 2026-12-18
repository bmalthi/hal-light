"""Closes delta-review major 1: weekly fleet-capacity rule with ONLINE-calibrated headroom.
Rule (re-set each Monday):  capacity_w = trailing-28-day P90 of workday-18:00 rentals (as of the day
before) x k_w, where k_w = 90th pct of actual/trailing-P90 ratios over ALL PRIOR weeks' workday-18:00
hours (expanding, >= 8 prior weeks; nothing from week w or later). Compared with k = 1 (raw rule).
Reports out-of-sample exceedance share (target ~10%), unserved share, over-supply, by month, and the
rolling-4-week exceedance distribution for a service-level trigger. Aggregates only."""

import json
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, "scratch")
from features import D, load  # noqa: E402

df = load()
s = df[df.func & (df.workday == 1) & (df.hour == 18)].set_index("date").y
cal = pd.date_range(df.date.min(), df.date.max(), freq="D")
sc = s.reindex(cal)
p90_28 = sc.rolling("28D", min_periods=10).quantile(0.9).shift(1)  # as of the day before
mondays = [d for d in cal if d.dayofweek == 0 and pd.notna(p90_28.get(d))]
rows = []
for ws in mondays:
    wk = s[(s.index >= ws) & (s.index < ws + pd.Timedelta(days=7))]
    for d, y in wk.items():
        rows.append({"week": ws, "date": d, "y": y, "base": p90_28[ws]})
R = pd.DataFrame(rows)
R["ratio"] = R.y / R.base
weeks = sorted(R.week.unique())
R["k"] = np.nan
for i, w in enumerate(weeks):
    prior = R[R.week < w]
    if prior.week.nunique() >= 8:
        R.loc[R.week == w, "k"] = prior.ratio.quantile(0.9)
E = R.dropna(subset=["k"]).copy()
E["cap_raw"] = E.base
E["cap_k"] = E.base * E.k
res = {"n_weeks_evaluated": int(E.week.nunique()), "n_hours": len(E),
       "first_week": str(E.week.min().date()), "last_week": str(E.week.max().date()),
       "k_range": [float(E.k.min()), float(E.k.max())], "k_last": float(E.k.iloc[-1])}
for nm in ("cap_raw", "cap_k"):
    ex = E.y > E[nm]
    uns = (E.y - E[nm]).clip(lower=0)
    res[nm] = {"exceed_share": float(ex.mean()),
               "unserved_share_of_18h_rentals": float(uns.sum() / E.y.sum()),
               "capacity_sum_over_actual_sum": float(E[nm].sum() / E.y.sum()),
               "by_month_capacity_over_actual": (E.groupby(E.date.dt.month)[nm].sum()
                                                 / E.groupby(E.date.dt.month).y.sum()).round(2).to_dict(),
               "by_month_exceed": E.assign(ex=ex).groupby(E.date.dt.month).ex.mean().round(2).to_dict(),
               "by_month_unserved_pct": (E.assign(u=uns).groupby(E.date.dt.month).u.sum()
                                         / E.groupby(E.date.dt.month).y.sum() * 100).round(1).to_dict()}
# rolling 4-week exceedance share (calendar) for the k rule -> service-level trigger noise
daily = E.set_index("date").assign(ex=lambda x: (x.y > x.cap_k).astype(float)).ex.reindex(cal)
roll = daily.rolling("28D", min_periods=10).mean().dropna()
res["cap_k_rolling28_exceed"] = {"median": float(roll.median()), "p95": float(roll.quantile(0.95)),
                                 "max": float(roll.max()), "n_days": len(roll),
                                 "days_above_25pct_by_month": roll[roll > 0.25].groupby(
                                     roll[roll > 0.25].index.month).size().to_dict()}
# value as of 2018-12-03 (first Monday after data end): trailing P90 to 2018-11-30 x latest k
last_base = float(sc.rolling("28D", min_periods=10).quantile(0.9).iloc[-1])
all_ratio_k = float(R.ratio.quantile(0.9))
res["capacity_for_week_of_2018-12-03"] = {"trailing_p90": last_base, "k_all_weeks": all_ratio_k,
                                          "capacity": last_base * all_ratio_k}
json.dump(res, open(D + "13_fleet_rule.json", "w"), indent=1, default=str)
print(json.dumps(res, indent=1, default=str))
