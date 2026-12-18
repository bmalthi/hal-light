"""Independent recompute of the retention triangle with pandas (no SQL, separate parsing/joins),
plus aggregate invariants. Prints only aggregates and the diff vs the SQL output."""

import pandas as pd

RUN = "."
FP = "scratch/data/first_purchases.csv"
PU = "scratch/data/purchases.csv"

fp = pd.read_csv(FP, dtype=str)
pu = pd.read_csv(PU, dtype=str)
fp["d"] = pd.to_datetime(fp["first_purchase_date"], format="%d.%m.%y")
pu["d"] = pd.to_datetime(pu["purchase_date"], format="%d.%m.%y")
fp["cm"] = fp["d"].dt.year * 12 + fp["d"].dt.month
pu["am"] = pu["d"].dt.year * 12 + pu["d"].dt.month

m = pu.merge(fp[["user_id", "product_line", "cm", "d"]], on="user_id", how="inner", suffixes=("", "_fp"))
assert len(m) == len(pu[pu.user_id.isin(fp.user_id)]), "join fan-out"
m = m[m["d"] > m["d_fp"]]
m["k"] = m["am"] - m["cm"]
act = m[(m.k >= 1) & (m.k <= 7)].drop_duplicates(["user_id", "k"])
same = m[(m.k >= 1) & (m.k <= 7) & (m.product_line == m.product_line_fp)].drop_duplicates(["user_id", "k"])

size = fp.groupby(["product_line", "cm"]).size().rename("n")
r_any = act.groupby(["product_line_fp", "cm", "k"]).size().rename("ret_any")
r_same = same.groupby(["product_line_fp", "cm", "k"]).size().rename("ret_same")
tri = pd.concat([r_any, r_same], axis=1).fillna(0).reset_index()
tri.columns = ["product_line", "cm", "k", "ret_any", "ret_same"]

sql = pd.read_csv(f"{RUN}/scratch/out/retention_cells.csv", parse_dates=["cohort_month"])
sql["cm"] = sql.cohort_month.dt.year * 12 + sql.cohort_month.dt.month
cmp = sql.merge(tri, left_on=["cohort_product_line", "cm", "month_number"], right_on=["product_line", "cm", "k"], how="left").fillna(
    {"ret_any": 0, "ret_same": 0}
)
cmp = cmp.merge(size.reset_index(), left_on=["cohort_product_line", "cm"], right_on=["product_line", "cm"], how="left")
print("cells compared:", len(cmp))
print("cohort size mismatches:", int((cmp.n != cmp.cohort_users).sum()))
print("retained_any mismatches:", int((cmp.ret_any != cmp.retained_any_line).sum()))
print("retained_same mismatches:", int((cmp.ret_same != cmp.retained_same_line).sum()))
print("pandas cells with k<=7 not in SQL grid:", len(tri) - len(cmp[cmp.ret_any > 0]))

# invariants
print("\n-- invariants --")
print("retained <= cohort size everywhere:", bool((sql.retained_any_line <= sql.cohort_users).all()))
print("same-line <= any-line everywhere:", bool((sql.retained_same_line <= sql.retained_any_line).all()))
print("sum cohort sizes (one row per cohort) == fp users:", sql.drop_duplicates(["cohort_product_line", "cm"]).cohort_users.sum(), len(fp))
print("sum retained_any over cells == distinct (user, k in 1..7) pairs:", int(sql.retained_any_line.sum()), len(act))
# hand-trace style: one cohort cell rebuilt from per-user flags (Retail, 2020-05 cohort, k=2) — counts only
u = fp[(fp.product_line == "Retail store") & (fp.cm == 2020 * 12 + 5)].user_id
flag = m[m.user_id.isin(u) & (m.k == 2)].user_id.nunique()
print("trace Retail May-2020 cohort, k=2: cohort users", len(u), "users with a purchase in July:", flag,
      "| SQL:", sql[(sql.cohort_product_line == "Retail store") & (sql.cm == 2020 * 12 + 5) & (sql.month_number == 2)][["cohort_users", "retained_any_line"]].values.tolist())
