"""Month-1 artifact test (from Stage-1 delta review): month-1 retention by day-of-month of the first purchase,
and early (<=7 / <=14 day) returns split by whether they fall in the same or the next calendar month.
Under complete data, late-month starters should NOT have lower month-1 retention (their month 1 starts sooner).
Aggregates only. DuckDB SQL."""

import json

import duckdb

RUN = "."
con = duckdb.connect(":memory:")
with open(f"{RUN}/retention_cohorts.sql") as f:
    con.execute(f.read())
out = {}

# eligible: first purchase 2020-04-21..2020-08-31 (pu observed from the day after, next month fully observed, not October)
base = """
WITH e AS (SELECT user_id, cohort_product_line l, first_purchase_date d0, cohort_month cm,
                  CASE WHEN day(first_purchase_date) <= 10 THEN '01-10' WHEN day(first_purchase_date) <= 20 THEN '11-20' ELSE '21-31' END band
           FROM cohorts WHERE first_purchase_date BETWEEN DATE '2020-04-21' AND DATE '2020-08-31'),
     m1 AS (SELECT DISTINCT e.user_id FROM e JOIN purchases p ON p.user_id=e.user_id
            AND date_trunc('month', p.purchase_date) = e.cm + INTERVAL 1 MONTH)
"""
rows = con.execute(base + """
SELECT l, band, count(*) n, avg(CASE WHEN m1.user_id IS NOT NULL THEN 1 ELSE 0 END) m1_rate
FROM e LEFT JOIN m1 USING (user_id) GROUP BY 1,2 ORDER BY 1,2""").fetchall()
out["month1_by_first_purchase_day_band"] = [dict(line=a, band=b, users=int(n), month1=round(r, 6)) for a, b, n, r in rows]

rows = con.execute("""
WITH e AS (SELECT user_id, first_purchase_date d0 FROM cohorts WHERE first_purchase_date BETWEEN DATE '2020-04-21' AND DATE '2020-09-21')
SELECT count(*) FILTER (WHERE datediff('day', e.d0, p.purchase_date) BETWEEN 1 AND 7
                          AND date_trunc('month', p.purchase_date) = date_trunc('month', e.d0)) same_month_le7,
       count(*) FILTER (WHERE datediff('day', e.d0, p.purchase_date) BETWEEN 1 AND 7
                          AND date_trunc('month', p.purchase_date) > date_trunc('month', e.d0)) next_month_le7,
       count(*) FILTER (WHERE datediff('day', e.d0, p.purchase_date) BETWEEN 8 AND 14
                          AND date_trunc('month', p.purchase_date) > date_trunc('month', e.d0)) next_month_8_14,
       count(*) FILTER (WHERE datediff('day', e.d0, p.purchase_date) BETWEEN 15 AND 21
                          AND date_trunc('month', p.purchase_date) > date_trunc('month', e.d0)) next_month_15_21,
       count(*) FILTER (WHERE datediff('day', e.d0, p.purchase_date) BETWEEN 22 AND 28
                          AND date_trunc('month', p.purchase_date) > date_trunc('month', e.d0)) next_month_22_28
FROM e JOIN purchases p USING (user_id)""").fetchone()
out["early_return_rows_by_calendar_side"] = dict(zip(["same_month_1_7d", "next_month_1_7d", "next_month_8_14d", "next_month_15_21d", "next_month_22_28d"], [int(x) for x in rows]))

# users starting on day >= 24: any return within 7 days?
r = con.execute("""
WITH e AS (SELECT user_id, first_purchase_date d0 FROM cohorts WHERE first_purchase_date BETWEEN DATE '2020-04-21' AND DATE '2020-09-21'
           AND day(first_purchase_date) >= 24)
SELECT count(*), avg(CASE WHEN EXISTS (SELECT 1 FROM purchases p WHERE p.user_id=e.user_id AND p.purchase_date BETWEEN e.d0+1 AND e.d0+7) THEN 1 ELSE 0 END)
FROM e""").fetchone()
out["late_month_starters_day24plus_return_within_7d"] = dict(users=int(r[0]), rate=round(r[1], 6))

# minimum gap (days) from first purchase to a purchase in the next calendar month, overall
r = con.execute("""SELECT min(datediff('day', c.first_purchase_date, p.purchase_date)), quantile_cont(datediff('day', c.first_purchase_date, p.purchase_date), 0.01)
                   FROM purchases p JOIN cohorts c USING (user_id)
                   WHERE date_trunc('month', p.purchase_date) = c.cohort_month + INTERVAL 1 MONTH""").fetchone()
out["next_month_purchase_min_gap_days_and_p1"] = [int(r[0]), r[1]]

# month 2 by day band (control: should be flat-ish if only the first weeks are affected)
rows = con.execute(base.replace("INTERVAL 1 MONTH", "INTERVAL 2 MONTH").replace("'2020-08-31'", "'2020-07-31'") + """
SELECT l, band, count(*) n, avg(CASE WHEN m1.user_id IS NOT NULL THEN 1 ELSE 0 END)
FROM e LEFT JOIN m1 USING (user_id) GROUP BY 1,2 ORDER BY 1,2""").fetchall()
out["month2_by_first_purchase_day_band_control"] = [dict(line=a, band=b, users=int(n), month2=round(r, 6)) for a, b, n, r in rows]

# (review pass 3) is the gap tied to the month boundary or to the first purchase? Return rates by days-since-first
# window, by first-purchase day band. Eligible first purchases 2020-04-21..2020-08-31 (all windows <= 35 days observed).
rows = con.execute("""
WITH e AS (SELECT user_id, first_purchase_date d0,
                  CASE WHEN day(first_purchase_date) <= 10 THEN '01-10' WHEN day(first_purchase_date) <= 20 THEN '11-20' ELSE '21-31' END band
           FROM cohorts WHERE first_purchase_date BETWEEN DATE '2020-04-21' AND DATE '2020-08-31')
SELECT band, count(*) n,
  avg(CASE WHEN EXISTS (SELECT 1 FROM purchases p WHERE p.user_id=e.user_id AND p.purchase_date BETWEEN e.d0+1 AND e.d0+7) THEN 1 ELSE 0 END) d1_7,
  avg(CASE WHEN EXISTS (SELECT 1 FROM purchases p WHERE p.user_id=e.user_id AND p.purchase_date BETWEEN e.d0+8 AND e.d0+14) THEN 1 ELSE 0 END) d8_14,
  avg(CASE WHEN EXISTS (SELECT 1 FROM purchases p WHERE p.user_id=e.user_id AND p.purchase_date BETWEEN e.d0+15 AND e.d0+21) THEN 1 ELSE 0 END) d15_21,
  avg(CASE WHEN EXISTS (SELECT 1 FROM purchases p WHERE p.user_id=e.user_id AND p.purchase_date BETWEEN e.d0+29 AND e.d0+35) THEN 1 ELSE 0 END) d29_35,
  avg(CASE WHEN EXISTS (SELECT 1 FROM purchases p WHERE p.user_id=e.user_id AND p.purchase_date > e.d0
                        AND date_trunc('month', p.purchase_date) = date_trunc('month', e.d0)) THEN 1 ELSE 0 END) month0
FROM e GROUP BY 1 ORDER BY 1""").fetchall()
out["return_rate_by_days_since_first_by_band"] = [dict(band=b, users=int(n), d1_7=round(a, 6), d8_14=round(c, 6), d15_21=round(d, 6),
                                                       d29_35=round(x, 6), month0=round(m0, 6)) for b, n, a, c, d, x, m0 in rows]

with open(f"{RUN}/scratch/out/month1_artifact.json", "w") as f:
    json.dump(out, f, indent=1, default=str)
print(json.dumps(out, indent=1, default=str))
