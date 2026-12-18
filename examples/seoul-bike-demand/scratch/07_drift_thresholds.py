"""Q4: drift-monitoring thresholds from the deployed models' OWN out-of-sample backtest errors
(04_backtest_predictions.csv joined to actuals in memory). Aggregates only.
 - weekly WAPE and weekly signed bias distribution per model (39 weeks)
 - rolling 7-day bias distribution (daily step)
 - rolling 28-day P90-band coverage distribution
 - longest run of consecutive days with same-sign daily bias (persistence yardstick)"""

import json
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, "scratch")
from features import D, load  # noqa: E402

df = load()[["ts", "date", "hour", "y", "func", "workday"]]
P = pd.read_csv(D + "04_backtest_predictions.csv", parse_dates=["ts"])
X = P.merge(df, on="ts", how="left")
assert len(X) == len(P) and X.y.notna().all()
E = X[X.func].dropna(subset=["B0", "B1", "M1", "M2", "M3"])
res = {"n_hours": len(E)}
for m in ["B1", "M2", "M3"]:
    d = E.groupby("date").agg(y=("y", "sum"), p=(m, "sum"), ae=(m, lambda s: 0))
    d["ae"] = E.assign(ae=(E[m] - E.y).abs()).groupby("date").ae.sum()
    d["bias"] = (d.p - d.y) / d.y
    r7 = (d.p.rolling(7).sum() - d.y.rolling(7).sum()) / d.y.rolling(7).sum()
    w7 = d.ae.rolling(7).sum() / d.y.rolling(7).sum()
    s = np.sign(d.bias)
    runs = (s != s.shift()).cumsum()
    longest = int(s.groupby(runs).size().max())
    cov = None
    if m + "_p90" in E:
        hit = (E.y <= E[m + "_p90"]).where(E[m + "_p90"].notna())
        dh = hit.groupby(E.date).mean()
        cov28 = dh.rolling(28, min_periods=20).mean().dropna()
        cov = {"p5": float(cov28.quantile(0.05)), "median": float(cov28.median()),
               "min": float(cov28.min())}
    res[m] = {
        "rolling7_wape": {"median": float(w7.median()), "p95": float(w7.quantile(0.95)), "max": float(w7.max())},
        "rolling7_bias": {"p2.5": float(r7.quantile(0.025)), "median": float(r7.median()),
                          "p97.5": float(r7.quantile(0.975))},
        "daily_bias": {"p5": float(d.bias.quantile(0.05)), "p95": float(d.bias.quantile(0.95))},
        "longest_same_sign_daily_bias_run_days": longest,
        "rolling28_p90_coverage": cov,
    }
    if m == "M3":
        out = pd.DataFrame({"date": d.index, "rolling7_bias": r7.values, "rolling7_wape": w7.values})
        out.to_csv(D + "07_rolling_M3.csv", index=False)
json.dump(res, open(D + "07_drift_thresholds.json", "w"), indent=1)
print(json.dumps(res, indent=1))
