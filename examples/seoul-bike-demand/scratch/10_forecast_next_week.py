"""(a) Fold-level M3 vs B1 robustness (wins, by half) from 04_fold_wape.csv.
(b) Weather-free day-ahead planning forecast for the week after the data ends (2018-12-01..07),
    from the trailing-28-day profile (B1) as of 2018-12-01, with the P90 band constant c taken
    from the last backtest fold. Weather-free by necessity: no weather forecast in the data.
Aggregates only."""

import json
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, "scratch")
from features import D, load  # noqa: E402

fw = pd.read_csv(D + "04_fold_wape.csv")
bt = json.load(open(D + "04_backtest_metrics.json"))
res = {"M3_beats_B1_folds": int((fw.M3 < fw.B1).sum()), "n_folds": len(fw),
       "M3_beats_B1_folds_AugNov": int(((fw.M3 < fw.B1) & (fw.fold >= "2018-07-30")).sum()),
       "n_folds_AugNov": int((fw.fold >= "2018-07-30").sum()),
       "M2_beats_B1_folds": int((fw.M2 < fw.B1).sum())}

df = load()
F = df[df.func & (df.date >= "2018-11-03") & (df.date <= "2018-11-30")]
wd = F[F.workday == 1].groupby("hour").y.mean()
we = F[F.workday == 0].groupby("hour").y.mean()
c = bt["p90_c_last"]["B1"]
p90 = lambda s: s + c * np.sqrt(s.clip(lower=1))  # noqa: E731
res["as_of"] = "2018-12-01 (trailing 28 days 2018-11-03..30)"
res["n_days_in_window"] = {"workday": int(F[F.workday == 1].date.nunique()),
                           "non_workday": int(F[F.workday == 0].date.nunique())}
res["p90_c"] = c
for name, s in [("workday", wd), ("weekend_holiday", we)]:
    res[name] = {"daily_total": float(s.sum()), "daily_total_p90_hourly_sum": float(p90(s).sum()),
                 "peak_hour": int(s.idxmax()), "peak_mean": float(s.max()), "peak_p90": float(p90(s).max()),
                 "am_8h": float(s[8]), "pm_18h": float(s[18]), "trough_4h": float(s[4]),
                 "hourly": [round(v) for v in s.tolist()],
                 "hourly_p90": [round(v) for v in p90(s).tolist()]}
days = pd.date_range("2018-12-01", "2018-12-07")
res["week"] = [{"date": str(d.date()), "dow": d.day_name(),
                "group": "workday" if d.dayofweek < 5 else "weekend_holiday"} for d in days]
res["note"] = "Dec 2018 holidays not in data; assumes none fall in the week."
json.dump(res, open(D + "10_forecast_next_week.json", "w"), indent=1)
print(json.dumps({k: v for k, v in res.items() if k not in ("week",)}, indent=1))
