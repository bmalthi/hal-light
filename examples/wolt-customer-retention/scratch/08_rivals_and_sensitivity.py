"""Rival / sensitivity checks on the retention triangle. Aggregates only. DuckDB SQL + pandas.
(a) Retail vs Restaurant per-cell gaps + Restaurant-mix-standardised Retail rate
(b) venue product-line relabel sensitivity
(c) 30-day-window lag check (days 1-30 vs 31-60)
(d) calendar vs age: October drop across cohorts
(e) Retail noise yardstick
(f) orphan Retail arrivals per day vs Retail first purchases per day"""

import json
import math

import duckdb
import pandas as pd

RUN = "."
con = duckdb.connect(":memory:")
with open(f"{RUN}/retention_cohorts.sql") as f:
    con.execute(f.read())
out = {}
cells = pd.read_csv(f"{RUN}/scratch/out/retention_cells.csv", parse_dates=["cohort_month", "activity_month"])
obs = cells[cells.month_fully_observed]

# (a) per-cell gaps
rt = obs[obs.cohort_product_line == "Retail store"].set_index(["cohort_month", "month_number"])
rs = obs[obs.cohort_product_line == "Restaurant"].set_index(["cohort_month", "month_number"])
j = rt.join(rs, lsuffix="_rt", rsuffix="_rs", how="inner")
j["gap_any"] = j.retention_any_line_rt - j.retention_any_line_rs
j["gap_same"] = j.retention_same_line_rt - j.retention_same_line_rs
gaps = {}
for k, g in j.groupby(level="month_number"):
    std_any = (g.retention_any_line_rt * g.cohort_users_rs).sum() / g.cohort_users_rs.sum()
    std_same = (g.retention_same_line_rt * g.cohort_users_rs).sum() / g.cohort_users_rs.sum()
    rs_pool = (g.retained_any_line_rs.sum()) / g.cohort_users_rs.sum()
    rs_pool_same = (g.retained_same_line_rs.sum()) / g.cohort_users_rs.sum()
    gaps[int(k)] = dict(
        cells=len(g),
        cells_retail_higher_any=int((g.gap_any > 0).sum()),
        cells_retail_higher_same=int((g.gap_same > 0).sum()),
        retail_std_to_restaurant_mix_any=round(std_any, 6),
        restaurant_pooled_any=round(rs_pool, 6),
        retail_std_to_restaurant_mix_same=round(std_same, 6),
        restaurant_pooled_same=round(rs_pool_same, 6),
        min_gap_any=round(g.gap_any.min(), 6),
        max_gap_any=round(g.gap_any.max(), 6),
    )
out["a_retail_vs_restaurant_by_k"] = gaps
# sign test on all fully observed cells (any line)
n_cells = len(j)
n_pos = int((j.gap_any > 0).sum())
p_sign = sum(math.comb(n_cells, i) for i in range(n_pos, n_cells + 1)) / 2**n_cells
out["a_sign_test_any"] = dict(cells=n_cells, retail_higher=n_pos, one_sided_p=p_sign)
n_pos_s = int((j.gap_same > 0).sum())
out["a_sign_test_same"] = dict(cells=n_cells, retail_higher=n_pos_s)

# (b) venue relabel: cohort product line := product line the venue carries in purchases.csv (where known)
relabel = con.execute("""
WITH vpl AS (SELECT venue_id, any_value(product_line) pl FROM purchases GROUP BY 1),
     fp2 AS (SELECT f.user_id, coalesce(v.pl, f.product_line) pl, f.product_line orig,
                    date_trunc('month', f.first_purchase_date)::DATE cm, f.first_purchase_date d
             FROM first_purchases f LEFT JOIN vpl v USING (venue_id)),
     act AS (SELECT f.user_id, f.pl, f.cm, date_trunc('month', p.purchase_date)::DATE am
             FROM fp2 f JOIN purchases p ON p.user_id=f.user_id AND p.purchase_date > f.d GROUP BY ALL),
     sizes AS (SELECT pl, cm, count(*) n FROM fp2 GROUP BY ALL),
     cells AS (SELECT s.pl, s.cm, s.n, k.k, count(a.user_id) r
               FROM sizes s CROSS JOIN range(1,4) k(k)
               LEFT JOIN act a ON a.pl=s.pl AND a.cm=s.cm AND a.am = (s.cm + to_months(k.k))::DATE
               WHERE (s.cm + to_months(k.k))::DATE BETWEEN DATE '2020-05-01' AND DATE '2020-10-01'
               GROUP BY ALL)
SELECT pl, k, sum(n), sum(r), sum(r)/sum(n),
       (SELECT count(*) FROM fp2 WHERE pl<>orig) changed
FROM cells GROUP BY pl, k ORDER BY pl, k""").fetchall()
out["b_venue_relabel_pooled_k1_3"] = [dict(line=r[0], k=r[1], users=int(r[2]), retained=int(r[3]), rate=round(r[4], 6)) for r in relabel]
out["b_users_relabelled"] = int(relabel[0][5])
out["b_retail_cohort_size_after_relabel"] = int(con.execute("""
  WITH vpl AS (SELECT venue_id, any_value(product_line) pl FROM purchases GROUP BY 1)
  SELECT count(*) FROM first_purchases f LEFT JOIN vpl v USING (venue_id) WHERE coalesce(v.pl, f.product_line)='Retail store'""").fetchone()[0])

# (c) 30-day windows: eligible first purchases 2020-04-20..2020-08-01 so days 1-60 lie inside 2020-04-21..2020-09-30
lag = con.execute("""
SELECT c.cohort_product_line, count(*) users,
       avg(CASE WHEN EXISTS (SELECT 1 FROM purchases p WHERE p.user_id=c.user_id AND p.purchase_date BETWEEN c.first_purchase_date + 1 AND c.first_purchase_date + 30) THEN 1 ELSE 0 END) d1_30,
       avg(CASE WHEN EXISTS (SELECT 1 FROM purchases p WHERE p.user_id=c.user_id AND p.purchase_date BETWEEN c.first_purchase_date + 31 AND c.first_purchase_date + 60) THEN 1 ELSE 0 END) d31_60
FROM cohorts c WHERE c.first_purchase_date BETWEEN DATE '2020-04-20' AND DATE '2020-08-01' GROUP BY 1 ORDER BY 1""").fetchall()
out["c_rolling_30d"] = [dict(line=r[0], users=int(r[1]), days_1_30=round(r[2], 6), days_31_60=round(r[3], 6)) for r in lag]
wk = con.execute("""
SELECT (datediff('day', c.first_purchase_date, p.purchase_date) - 1) // 7 + 1 AS week_after, count(*) purchases
FROM purchases p JOIN cohorts c USING (user_id)
WHERE c.first_purchase_date BETWEEN DATE '2020-04-20' AND DATE '2020-08-01'
  AND p.purchase_date > c.first_purchase_date AND datediff('day', c.first_purchase_date, p.purchase_date) <= 70
GROUP BY 1 ORDER BY 1""").fetchall()
out["c_repeat_purchases_by_week_after_first"] = {int(w): int(n) for w, n in wk}

# (d) October vs September for every cohort that has both (restaurant and retail)
oct_rows = []
for (line, cm), g in obs.groupby(["cohort_product_line", "cohort_month"]):
    s = g[g.activity_month == "2020-09-01"]
    o = g[g.activity_month == "2020-10-01"]
    if len(s) and len(o):
        oct_rows.append(dict(line=line, cohort=str(cm.date()), sep_k=int(s.month_number.iloc[0]), sep=round(float(s.retention_any_line.iloc[0]), 6),
                             oct=round(float(o.retention_any_line.iloc[0]), 6)))
out["d_sep_vs_oct"] = oct_rows
out["d_restaurant_cohorts_oct_below_sep"] = sum(1 for r in oct_rows if r["line"] == "Restaurant" and r["oct"] < r["sep"])
out["d_restaurant_cohorts_with_both"] = sum(1 for r in oct_rows if r["line"] == "Restaurant")
monthly = con.execute("""SELECT date_trunc('month', purchase_date)::DATE m, count(*) / count(DISTINCT purchase_date) per_day,
                                count(DISTINCT user_id) users FROM purchases GROUP BY 1 ORDER BY 1""").fetchall()
out["d_purchases_per_day_by_month"] = {str(m): round(p, 1) for m, p, _ in monthly}
# pooled restaurant/retail curve excluding October cells
ex = obs[obs.activity_month != "2020-10-01"].groupby(["cohort_product_line", "month_number"])[["cohort_users", "retained_any_line"]].sum()
ex["rate"] = (ex.retained_any_line / ex.cohort_users).round(4)
out["d_pooled_excl_october"] = {f"{a}|{b}": dict(users=int(r.cohort_users), rate=float(r.rate)) for (a, b), r in ex.iterrows()}

# (e) Retail noise yardstick: cell sizes and CI half-widths
rtc = obs[obs.cohort_product_line == "Retail store"]
hw = (rtc.ci_hi_any_line - rtc.ci_lo_any_line) / 2
out["e_retail_cell_users_min_max"] = [int(rtc.cohort_users.min()), int(rtc.cohort_users.max())]
out["e_retail_ci_halfwidth_any_median_max"] = [round(hw.median(), 6), round(hw.max(), 6)]
rsc = obs[obs.cohort_product_line == "Restaurant"]
hw2 = (rsc.ci_hi_any_line - rsc.ci_lo_any_line) / 2
out["e_restaurant_ci_halfwidth_any_median_max"] = [round(hw2.median(), 6), round(hw2.max(), 6)]
# smallest cohort-to-cohort difference detectable for two retail cohorts of n=60 at p=0.35 (80% power, 5% two-sided)
p, n = 0.35, 60
out["e_retail_mde_two_cohorts_n60_p35"] = round((1.96 + 0.84) * math.sqrt(2 * p * (1 - p) / n), 3)

# (f) orphan Retail arrivals per day vs Retail first purchases per day
orph = con.execute("""
WITH o AS (SELECT user_id, min(purchase_date) d0 FROM purchases WHERE user_id NOT IN (SELECT user_id FROM cohorts)
           AND product_line='Retail store' GROUP BY 1)
SELECT date_trunc('month', d0)::DATE m, count(*) users, count(*) / count(DISTINCT d0) FROM o GROUP BY 1 ORDER BY 1""").fetchall()
days_in = {4: 10, 5: 31, 6: 30, 7: 31, 8: 31, 9: 30, 10: 31}
out["f_orphan_retail_first_seen_per_day"] = {str(m): round(u / days_in[m.month], 1) for m, u, _ in orph}
fpr = con.execute("""SELECT date_trunc('month', first_purchase_date)::DATE m, count(*), count(DISTINCT first_purchase_date)
                     FROM first_purchases WHERE product_line='Retail store' GROUP BY 1 ORDER BY 1""").fetchall()
fdays = {3: 20, 4: 30, 5: 31, 6: 30, 7: 31, 8: 31, 9: 21}
out["f_retail_first_purchases_per_day"] = {str(m): round(u / fdays[m.month], 1) for m, u, _ in fpr}
orow = con.execute("""SELECT count(DISTINCT user_id), count(*),
        (SELECT count(*) FROM purchases WHERE product_line='Retail store') FROM purchases
        WHERE product_line='Retail store' AND user_id NOT IN (SELECT user_id FROM cohorts)""").fetchone()
out["f_orphan_retail_users_rows_totalretailrows"] = [int(x) for x in orow]
out["f_orphan_users_rows_all"] = [int(x) for x in con.execute(
    "SELECT count(DISTINCT user_id), count(*) FROM purchases WHERE user_id NOT IN (SELECT user_id FROM cohorts)").fetchone()]

with open(f"{RUN}/scratch/out/rivals_and_sensitivity.json", "w") as f:
    json.dump(out, f, indent=1, default=str)
print(json.dumps(out, indent=1, default=str))
