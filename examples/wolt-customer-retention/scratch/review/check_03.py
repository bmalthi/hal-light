"""Stage-1 pass-3 check: shape of the early-return hole (aggregates only, stdout only)."""

import duckdb

RUN = "."
con = duckdb.connect(":memory:")
with open(f"{RUN}/retention_cohorts.sql") as f:
    con.execute(f.read())

# eligible users: first purchase 2020-04-21..2020-08-31, Restaurant + Retail
E = """e AS (SELECT user_id, first_purchase_date d0, cohort_month cm, day(first_purchase_date) dd,
              CASE WHEN day(first_purchase_date)<=10 THEN 'a01-10' WHEN day(first_purchase_date)<=20 THEN 'b11-20' ELSE 'c21-31' END band
       FROM cohorts WHERE first_purchase_date BETWEEN DATE '2020-04-21' AND DATE '2020-08-31')"""

print("1) share of users with ANY return in gap window (days after d0), by band")
for lo, hi in [(1, 7), (8, 14), (15, 21), (22, 28), (29, 35), (36, 42), (43, 49)]:
    r = con.execute(f"""WITH {E}
    SELECT band, count(*), avg(CASE WHEN EXISTS (SELECT 1 FROM purchases p WHERE p.user_id=e.user_id
         AND datediff('day', e.d0, p.purchase_date) BETWEEN {lo} AND {hi}) THEN 1 ELSE 0 END)
    FROM e GROUP BY 1 ORDER BY 1""").fetchall()
    print(f"  gap {lo}-{hi}:", [(b, n, round(x, 4)) for b, n, x in r])

print("2) first-return gap (days) quantiles by band, among returners")
r = con.execute(f"""WITH {E}, fr AS (SELECT e.band, min(datediff('day', e.d0, p.purchase_date)) g
      FROM e JOIN purchases p ON p.user_id=e.user_id AND p.purchase_date > e.d0 GROUP BY e.user_id, e.band)
    SELECT band, count(*), quantile_cont(g, 0.05), quantile_cont(g, 0.25), quantile_cont(g, 0.5) FROM fr GROUP BY 1 ORDER BY 1""").fetchall()
for x in r:
    print("  ", x)

print("3) next-month purchases: day-of-month of purchase, min and p5, by first-purchase band")
r = con.execute(f"""WITH {E}
    SELECT band, count(*), min(day(p.purchase_date)), quantile_cont(day(p.purchase_date), 0.05),
           min(datediff('day', e.d0, p.purchase_date))
    FROM e JOIN purchases p ON p.user_id=e.user_id AND date_trunc('month', p.purchase_date) = e.cm + INTERVAL 1 MONTH
    GROUP BY 1 ORDER BY 1""").fetchall()
for x in r:
    print("  ", x)

print("4) same-month 1-7d return rows by first-purchase day-of-month band (all fp 04-21..09-21)")
r = con.execute("""SELECT CASE WHEN day(c.first_purchase_date)<=10 THEN 'a01-10' WHEN day(c.first_purchase_date)<=20 THEN 'b11-20' ELSE 'c21-31' END b,
      count(*) FROM cohorts c JOIN purchases p USING (user_id)
    WHERE c.first_purchase_date BETWEEN DATE '2020-04-21' AND DATE '2020-09-21'
      AND datediff('day', c.first_purchase_date, p.purchase_date) BETWEEN 1 AND 7 GROUP BY 1 ORDER BY 1""").fetchall()
print("  ", r)

print("5) month-0 (same calendar month, after d0) return rate by band")
r = con.execute(f"""WITH {E}
    SELECT band, count(*), avg(CASE WHEN EXISTS (SELECT 1 FROM purchases p WHERE p.user_id=e.user_id
        AND p.purchase_date > e.d0 AND date_trunc('month', p.purchase_date) = e.cm) THEN 1 ELSE 0 END)
    FROM e GROUP BY 1 ORDER BY 1""").fetchall()
print("  ", [(b, n, round(x, 4)) for b, n, x in r])
