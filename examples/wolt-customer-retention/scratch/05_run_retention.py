"""Run the deliverable SQL (retention_cohorts.sql, DuckDB dialect) and save outputs with Wilson 95% intervals."""

import math

import duckdb

RUN = "."
con = duckdb.connect(":memory:")
with open(f"{RUN}/retention_cohorts.sql") as f:
    con.execute(f.read())


def wilson(k, n, z=1.96):
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (c - h, c + h)


cells = con.execute("SELECT * FROM retention_cells ORDER BY cohort_product_line, cohort_month, month_number").df()
pooled = con.execute("SELECT * FROM retention_pooled ORDER BY cohort_product_line, month_number").df()
for df in (cells, pooled):
    n = df["cohort_users"] if "cohort_users" in df else df["users_at_risk"]
    for col in ("any_line", "same_line"):
        lo, hi = zip(*[wilson(k, m) for k, m in zip(df[f"retained_{col}"], n)])
        df[f"ci_lo_{col}"], df[f"ci_hi_{col}"] = lo, hi
cells.to_csv(f"{RUN}/scratch/out/retention_cells.csv", index=False)
pooled.to_csv(f"{RUN}/scratch/out/retention_pooled.csv", index=False)
print(con.execute("SELECT * FROM windows").fetchall())
print(con.execute("SELECT cohort_product_line, cohort_month, cohort_users FROM cohort_sizes ORDER BY 1,2").fetchall())
print(con.execute("SELECT count(*), count(DISTINCT user_id) FROM cohorts").fetchall())
with __import__("pandas").option_context("display.width", 250, "display.max_columns", 30, "display.max_rows", 200):
    c = cells.copy()
    c["any%"] = (100 * c.retention_any_line).round(1)
    c["same%"] = (100 * c.retention_same_line).round(1)
    c["ci_any"] = [f"[{100 * a:.1f},{100 * b:.1f}]" for a, b in zip(c.ci_lo_any_line, c.ci_hi_any_line)]
    print(c[["cohort_product_line", "cohort_month", "cohort_users", "month_number", "month_fully_observed", "cohort_month_complete",
             "retained_any_line", "any%", "ci_any", "same%"]].to_string())
    p = pooled.copy()
    p["any%"] = (100 * p.retention_any_line).round(2)
    p["ci_any"] = [f"[{100 * a:.1f},{100 * b:.1f}]" for a, b in zip(p.ci_lo_any_line, p.ci_hi_any_line)]
    p["same%"] = (100 * p.retention_same_line).round(2)
    p["ci_same"] = [f"[{100 * a:.1f},{100 * b:.1f}]" for a, b in zip(p.ci_lo_same_line, p.ci_hi_same_line)]
    print(p[["cohort_product_line", "month_number", "cohorts_contributing", "users_at_risk", "any%", "ci_any", "same%", "ci_same"]].to_string())
