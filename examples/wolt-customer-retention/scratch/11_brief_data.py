"""Assemble the numbers the brief quotes into one JSON (from saved outputs; plus excl.-October cell count)."""

import json

import pandas as pd

RUN = "."
cells = pd.read_csv(f"{RUN}/scratch/out/retention_cells.csv", parse_dates=["cohort_month", "activity_month"])
pooled = pd.read_csv(f"{RUN}/scratch/out/retention_pooled_excl_oct.csv")
rev = json.load(open(f"{RUN}/scratch/out/revisions.json"))
riv = json.load(open(f"{RUN}/scratch/out/rivals_and_sensitivity.json"))
m1 = json.load(open(f"{RUN}/scratch/out/month1_artifact.json"))

obs = cells[cells.month_fully_observed & (cells.activity_month != "2020-10-01")]
rt = obs[obs.cohort_product_line == "Retail store"].set_index(["cohort_month", "month_number"])
rs = obs[obs.cohort_product_line == "Restaurant"].set_index(["cohort_month", "month_number"])
j = rt.join(rs, lsuffix="_rt", rsuffix="_rs", how="inner")
out = {
    "cells_excl_oct": len(j),
    "cells_excl_oct_retail_higher_any": int((j.retention_any_line_rt > j.retention_any_line_rs).sum()),
    "cells_excl_oct_retail_higher_same": int((j.retention_same_line_rt > j.retention_same_line_rs).sum()),
    "restaurant_users": int(cells[cells.cohort_product_line == "Restaurant"].drop_duplicates("cohort_month").cohort_users.sum()),
    "retail_users": int(cells[cells.cohort_product_line == "Retail store"].drop_duplicates("cohort_month").cohort_users.sum()),
    "pooled_excl_oct": pooled.to_dict(orient="records"),
    "cohort_level": {k: rev[k] for k in rev if k.startswith("iii")},
    "line_mix": {k: rev[k] for k in rev if k.startswith("iv")},
    "month1_artifact": m1,
    "sep_vs_oct": riv["d_sep_vs_oct"],
    "purchases_per_day_by_month": riv["d_purchases_per_day_by_month"],
    "orphans": {k: riv[k] for k in riv if k.startswith("f_")},
    "venue_relabel": {k: riv[k] for k in riv if k.startswith("b_")},
    "noise": {k: riv[k] for k in riv if k.startswith("e_")},
    "complete_cohorts_only": rev["ii_pooled_excl_oct_complete_cohorts_only"],
}
json.dump(out, open(f"{RUN}/scratch/out/brief_numbers.json", "w"), indent=1, default=str)
print({k: out[k] for k in list(out)[:5]})
