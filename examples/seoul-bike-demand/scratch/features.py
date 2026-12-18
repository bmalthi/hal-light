"""Shared loader + feature builder (same definitions as 04_model_backtest.py).
Imported by 05+ scripts via an explicit sys.path entry. Returns an in-memory frame only."""

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

SRC = "scratch/data/data.csv"
D = "scratch/"


def load():
    raw = pd.read_csv(SRC, dtype=str)
    raw.columns = ["date", "y", "hour", "temp", "hum", "wind", "vis", "dew", "sol", "rain",
                   "snow", "season", "holiday", "fd"]
    df = raw.copy()
    df["date"] = pd.to_datetime(df["date"], format="%d/%m/%Y")
    for c in ["y", "hour", "temp", "hum", "wind", "vis", "dew", "sol", "rain", "snow"]:
        df[c] = pd.to_numeric(df[c], errors="raise")
    df = df.sort_values(["date", "hour"]).reset_index(drop=True)
    df["ts"] = df["date"] + pd.to_timedelta(df["hour"], unit="h")
    df["func"] = df.fd.eq("Yes")
    df["hol"] = df.holiday.eq("Holiday").astype(int)
    df["dow"] = df.date.dt.dayofweek
    df["wkend"] = (df.dow >= 5).astype(int)
    df["workday"] = ((df.wkend == 0) & (df.hol == 0)).astype(int)
    df["month"] = df.date.dt.month
    df["yo"] = df.y.where(df.func)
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
    piv = df.pivot_table(index="date", columns="hour", values="yo", dropna=False).reindex(
        sorted(df.date.unique()))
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
    df["prof28_day"] = df.groupby("date").prof28.transform("mean")
    df["y_tm3"] = df.yo.shift(3)
    df["prof_tm3"] = df.prof28.shift(3)
    df["temp_tm3"] = df.temp.shift(3)
    df["rain_tm3"] = df.rain.shift(3)
    df["hum_tm3"] = df.hum.shift(3)
    base = df.prof28.clip(lower=1)
    df["r_lag24"] = df.lag24 / base
    df["r_lag168"] = df.lag168 / base
    df["r_prevday"] = df.prev_dmean / df.prof28_day.clip(lower=1)
    df["r_mean7"] = df.mean7 / df.prof28_day.clip(lower=1)
    df["prev_dtemp_dev"] = df.prev_dtemp - df.temp28
    df["temp_dev"] = df.temp - df.temp28
    df["r_y_tm3"] = df.y_tm3 / df.prof_tm3.clip(lower=1)
    df["temp_tm3_dev"] = df.temp_tm3 - df.temp28
    return df


CAL = ["hour", "dow", "wkend", "hol", "workday"]
HIST_R = ["r_lag24", "r_lag168", "r_prevday", "r_mean7", "prev_dtemp", "prev_dtemp_dev", "prev_drain",
          "prev_dsnow"]
WX = ["temp", "hum", "wind", "vis", "dew", "sol", "rain", "snow"]


def model():
    return HistGradientBoostingRegressor(loss="poisson", learning_rate=0.05, max_iter=400,
                                         max_leaf_nodes=31, min_samples_leaf=20, random_state=0)


def fit_ratio(tr, cols):
    trr = tr[tr.prof28.notna()]
    b = trr.prof28.clip(lower=1)
    return model().fit(trr[cols], trr.y / b, sample_weight=b)


def pred_ratio(mdl, te, cols):
    return mdl.predict(te[cols]) * te.prof28.clip(lower=1)


START = pd.Timestamp("2018-03-05")


def folds(df):
    first_train = df.date.min() + pd.Timedelta(days=28)
    for ws in pd.date_range(START, df.date.max(), freq="7D"):
        we = ws + pd.Timedelta(days=7)
        tr = df[(df.date >= first_train) & (df.date < ws) & df.func]
        te = df[(df.date >= ws) & (df.date < we)].copy()
        yield ws, tr, te
