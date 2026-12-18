"""(a) Ablation: why does the weather-free day-ahead model (M1) not beat the 28-day profile (B1)?
(b) Day-ahead model with a FORECASTABLE weather subset (temp, humidity, wind, rain, snow) and
    what-if degradation when those inputs carry forecast-like error (error sizes are labelled
    illustrative judgment -- actual forecast skill is not in this data).
Same rolling weekly folds and common-row basis as 04. Aggregates only."""

import json
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, "scratch")
from features import CAL, HIST_R, D, fit_ratio, folds, load, pred_ratio  # noqa: E402

df = load()
WXF = ["temp", "temp_dev", "hum", "wind", "rain", "snow"]
SPECS = {
    "R_cal": CAL,
    "R_cal_lags": CAL + ["r_lag24", "r_lag168", "r_prevday", "r_mean7"],
    "M1": CAL + HIST_R,
    "M2f": CAL + HIST_R + WXF,
}
SCEN = {  # (temp daily error sd degC, humidity error sd pts, P(miss a rainy day), P(false alarm on dry day))
    "perfect": (0, 0, 0, 0),
    "good": (1.5, 8, 0.2, 0.1),
    "fair": (3.0, 12, 0.4, 0.2),
}
rng = np.random.default_rng(11)
rows = []
for ws, tr, te in folds(df):
    te["B1"] = te.prof28
    for m, cols in SPECS.items():
        mdl = fit_ratio(tr, cols)
        if m != "M2f":
            te[m] = pred_ratio(mdl, te, cols)
            continue
        for s, (tsd, hsd, pmiss, pfa) in SCEN.items():
            tp = te.copy()
            days = tp.date.unique()
            de = pd.Series(rng.normal(0, tsd, len(days)) if tsd else 0.0, index=days)
            he = pd.Series(rng.normal(0, hsd, len(days)) if hsd else 0.0, index=days)
            tp["temp"] = tp.temp + tp.date.map(de)
            tp["temp_dev"] = tp.temp_dev + tp.date.map(de)
            tp["hum"] = (tp.hum + tp.date.map(he)).clip(0, 100)
            rainy = tp.groupby("date").rain.sum() > 0
            u = pd.Series(rng.random(len(days)), index=days)
            miss = rainy & (u < pmiss)
            fa = (~rainy) & (u < pfa)
            tp.loc[tp.date.map(miss), "rain"] = 0.0
            fa_mask = tp.date.map(fa) & tp.hour.between(8, 20)
            tp.loc[fa_mask, "rain"] = 1.0
            te["M2f_" + s] = pred_ratio(mdl, tp, cols)
    rows.append(te)
P = pd.concat(rows)
E = P[P.func].dropna(subset=["B1", "lag168"])  # same common-row basis as 04 (B0 requires lag168)
cols = ["B1"] + [c for c in P.columns if c.startswith(("R_", "M1", "M2f_"))]
out = {"n_hours": len(E), "scenarios": {k: list(v) for k, v in SCEN.items()}}
out["WAPE"] = {c: float((E[c] - E.y).abs().sum() / E.y.sum()) for c in cols}
out["bias"] = {c: float((E[c] - E.y).sum() / E.y.sum()) for c in cols}
fw = E.groupby(E.date.dt.to_period("W-SUN")).apply(
    lambda g: pd.Series({c: (g[c] - g.y).abs().sum() / g.y.sum() for c in cols}), include_groups=False)
out["fold_wins_vs_B1"] = {c: int((fw[c] < fw.B1).sum()) for c in cols if c != "B1"}
out["n_folds"] = len(fw)
peak = E.workday.eq(1) & E.hour.isin([7, 8, 9, 17, 18, 19])
out["WAPE_workday_peak"] = {c: float((E[c] - E.y)[peak].abs().sum() / E.y[peak].sum()) for c in cols}
json.dump(out, open(D + "05_ablation_weather_noise.json", "w"), indent=1)
print(json.dumps(out, indent=1))
