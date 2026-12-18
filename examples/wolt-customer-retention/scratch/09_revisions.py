"""Checks for Stage-1 review findings. Aggregates only. DuckDB SQL (+ pandas).
(i)  like-for-like lag test: per user, gap first purchase -> first return vs first return -> next purchase
(ii) pooled curves excl. October with Wilson CIs (any + same line), plus excl. partial cohorts sensitivity
(iii) cohort-level Retail vs Restaurant comparison
(iv) product-line mix of Retail-first returners vs orphan Retail buyers"""

import json
import math

import duckdb

RUN = "."
con = duckdb.connect(":memory:")
with open(f"{RUN}/retention_cohorts.sql") as f:
    con.execute(f.read())
out = {}


def wilson(k, n, z=1.96):
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return round(c - h, 6), round(c + h, 6)


# (i) like-for-like gaps, same users. Eligible: first purchase 2020-04-21..2020-06-30 (pu observed from day 1,
# >=4 months follow-up). Per user with >=2 later purchases: g0 = days first purchase -> 1st return,
# g1 = days 1st return -> 2nd return.
r = con.execute("""
WITH e AS (SELECT user_id, first_purchase_date d0 FROM cohorts WHERE first_purchase_date BETWEEN DATE '2020-04-21' AND DATE '2020-06-30'),
     p AS (SELECT p.user_id, p.purchase_date d, row_number() OVER (PARTITION BY p.user_id ORDER BY p.purchase_date, p.purchase_id) rn
           FROM purchases p JOIN e USING (user_id) WHERE p.purchase_date > e.d0),
     g AS (SELECT e.user_id, datediff('day', e.d0, p1.d) g0, datediff('day', p1.d, p2.d) g1
           FROM e JOIN p p1 ON p1.user_id=e.user_id AND p1.rn=1 JOIN p p2 ON p2.user_id=e.user_id AND p2.rn=2)
SELECT count(*), quantile_cont(g0,0.5), quantile_cont(g1,0.5),
       avg(CASE WHEN g0<=7 THEN 1 ELSE 0 END), avg(CASE WHEN g1<=7 THEN 1 ELSE 0 END),
       avg(CASE WHEN g0<=14 THEN 1 ELSE 0 END), avg(CASE WHEN g1<=14 THEN 1 ELSE 0 END)
FROM g""").fetchone()
out["i_same_users_gap"] = dict(users=int(r[0]), median_days_first_to_return=r[1], median_days_return_to_next=r[2],
                               share_first_return_within_7d=round(r[3], 6), share_next_within_7d=round(r[4], 6),
                               share_first_return_within_14d=round(r[5], 6), share_next_within_14d=round(r[6], 6))
r = con.execute("""
WITH e AS (SELECT user_id, first_purchase_date d0 FROM cohorts WHERE first_purchase_date BETWEEN DATE '2020-04-21' AND DATE '2020-06-30')
SELECT count(*),
       avg(CASE WHEN EXISTS (SELECT 1 FROM purchases p WHERE p.user_id=e.user_id AND p.purchase_date BETWEEN e.d0+1 AND e.d0+7) THEN 1 ELSE 0 END),
       avg(CASE WHEN EXISTS (SELECT 1 FROM purchases p WHERE p.user_id=e.user_id AND p.purchase_date BETWEEN e.d0+1 AND e.d0+30) THEN 1 ELSE 0 END),
       avg(CASE WHEN EXISTS (SELECT 1 FROM purchases p WHERE p.user_id=e.user_id AND p.purchase_date BETWEEN e.d0+31 AND e.d0+60) THEN 1 ELSE 0 END)
FROM e""").fetchone()
out["i_eligible_cohort_return_rates"] = dict(users=int(r[0]), within_7d=round(r[1], 6), days_1_30=round(r[2], 6), days_31_60=round(r[3], 6))

# (ii) pooled excl October, with CIs
rows = con.execute("SELECT * FROM retention_pooled_excl_oct ORDER BY cohort_product_line, month_number").df()
pooled = []
for _, x in rows.iterrows():
    pooled.append(dict(line=x.cohort_product_line, k=int(x.month_number), cohorts=int(x.cohorts_contributing), users=int(x.users_at_risk),
                       any=round(x.retention_any_line, 6), any_ci=wilson(x.retained_any_line, x.users_at_risk),
                       same=round(x.retention_same_line, 6), same_ci=wilson(x.retained_same_line, x.users_at_risk)))
out["ii_pooled_excl_oct"] = pooled
with open(f"{RUN}/scratch/out/retention_pooled_excl_oct.csv", "w") as f:
    f.write("line,k,cohorts,users,any,any_lo,any_hi,same,same_lo,same_hi\n")
    for p in pooled:
        f.write(f"{p['line']},{p['k']},{p['cohorts']},{p['users']},{p['any']},{p['any_ci'][0]},{p['any_ci'][1]},{p['same']},{p['same_ci'][0]},{p['same_ci'][1]}\n")
sens = con.execute("""SELECT cohort_product_line, month_number, sum(retained_any_line)/sum(cohort_users), sum(cohort_users)
                      FROM retention_cells WHERE month_fully_observed AND NOT is_october_2020 AND cohort_month_complete
                      GROUP BY ALL ORDER BY 1,2""").fetchall()
out["ii_pooled_excl_oct_complete_cohorts_only"] = [dict(line=a, k=int(b), any=round(c, 6), users=int(d)) for a, b, c, d in sens]

# (iii) cohort level: users-weighted mean over each cohort's fully observed, non-October cells
coh = con.execute("""
WITH c AS (SELECT cohort_product_line l, cohort_month m, month_number k, retention_any_line a, retention_same_line s
           FROM retention_cells WHERE month_fully_observed AND NOT is_october_2020)
SELECT r.m, avg(t.a - r.a) gap_any, avg(t.s - r.s) gap_same, count(*) cells
FROM c r JOIN c t ON t.m=r.m AND t.k=r.k AND r.l='Restaurant' AND t.l='Retail store' GROUP BY 1 ORDER BY 1""").fetchall()
out["iii_cohort_level"] = [dict(cohort=str(m), mean_gap_any=round(a, 6), mean_gap_same=round(s, 6), cells=int(n)) for m, a, s, n in coh]
out["iii_cohorts_retail_higher_any"] = sum(1 for x in coh if x[1] > 0)
out["iii_cohorts_retail_higher_same"] = sum(1 for x in coh if x[2] > 0)
out["iii_cohorts_compared"] = len(coh)
coh_all = con.execute("""
WITH c AS (SELECT cohort_product_line l, cohort_month m, month_number k, retention_any_line a, retention_same_line s
           FROM retention_cells WHERE month_fully_observed)
SELECT r.m, avg(t.a - r.a), avg(t.s - r.s) FROM c r JOIN c t ON t.m=r.m AND t.k=r.k AND r.l='Restaurant' AND t.l='Retail store' GROUP BY 1""").fetchall()
out["iii_incl_oct_cohorts_retail_higher_any"] = sum(1 for x in coh_all if x[1] > 0)
out["iii_incl_oct_cohorts_retail_higher_same"] = sum(1 for x in coh_all if x[2] > 0)
n = len(coh)
k = out["iii_cohorts_retail_higher_any"]
out["iii_sign_test_one_sided_p_any"] = round(sum(math.comb(n, i) for i in range(k, n + 1)) / 2**n, 6)

# (iv) line mix of later purchases
mix = con.execute("""
WITH u AS (SELECT p.user_id, bool_or(p.product_line='Retail store') rt, bool_or(p.product_line='Restaurant') rs
           FROM purchases p JOIN cohorts c USING (user_id) WHERE c.cohort_product_line='Retail store' AND p.purchase_date > c.first_purchase_date GROUP BY 1)
SELECT count(*) FILTER (WHERE rt AND NOT rs), count(*) FILTER (WHERE rs AND NOT rt), count(*) FILTER (WHERE rt AND rs) FROM u""").fetchone()
out["iv_retail_first_returners_retail_only_restaurant_only_both"] = [int(x) for x in mix]
mix2 = con.execute("""
WITH u AS (SELECT user_id, bool_or(product_line='Retail store') rt, bool_or(product_line='Restaurant') rs
           FROM purchases WHERE user_id NOT IN (SELECT user_id FROM cohorts) GROUP BY 1)
SELECT count(*) FILTER (WHERE rt AND NOT rs), count(*) FILTER (WHERE rs AND NOT rt), count(*) FILTER (WHERE rt AND rs) FROM u""").fetchone()
out["iv_orphans_retail_only_restaurant_only_both"] = [int(x) for x in mix2]
out["iv_retail_first_users_total"] = int(con.execute("SELECT count(*) FROM cohorts WHERE cohort_product_line='Retail store'").fetchone()[0])
out["iv_restaurant_first_users_buying_retail_later"] = int(con.execute("""SELECT count(DISTINCT p.user_id) FROM purchases p JOIN cohorts c USING (user_id)
    WHERE c.cohort_product_line='Restaurant' AND p.product_line='Retail store'""").fetchone()[0])

with open(f"{RUN}/scratch/out/revisions.json", "w") as f:
    json.dump(out, f, indent=1, default=str)
print(json.dumps(out, indent=1, default=str))
