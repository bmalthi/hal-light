"""Stage-1 delta review check. Aggregates only, in-memory DuckDB.
Discriminates the early-repeat gap: is it tied to days-since-first-purchase (=> M1 understated)
or to the first purchase's calendar month (=> only month 0 affected, M1 fine)?"""
import duckdb

RUN = "."
con = duckdb.connect(":memory:")
with open(f"{RUN}/retention_cohorts.sql") as f:
    con.execute(f.read())


def show(title, sql):
    print(f"\n== {title}")
    res = con.execute(sql)
    print([d[0] for d in res.description])
    for row in res.fetchall():
        print(row)


base = """
WITH e AS (
  SELECT user_id, first_purchase_date d0, day(first_purchase_date) dom,
         CASE WHEN day(first_purchase_date) <= 10 THEN '01-10'
              WHEN day(first_purchase_date) <= 20 THEN '11-20' ELSE '21-31' END dom_b
  FROM cohorts
  WHERE cohort_product_line = 'Restaurant'
    AND first_purchase_date BETWEEN DATE '2020-04-21' AND DATE '2020-08-31'),
r AS (
  SELECT e.user_id, datediff('day', e.d0, p.purchase_date) gap,
         date_trunc('month', p.purchase_date) = date_trunc('month', e.d0) same_month,
         date_trunc('month', p.purchase_date) = date_trunc('month', e.d0) + INTERVAL 1 MONTH next_month
  FROM e JOIN purchases p ON p.user_id = e.user_id AND p.purchase_date > e.d0),
u AS (
  SELECT e.user_id, e.dom, e.dom_b,
         coalesce(bool_or(r.next_month), false)::INT m1,
         coalesce(bool_or(r.same_month), false)::INT m0,
         coalesce(bool_or(r.gap <= 7), false)::INT d7,
         coalesce(bool_or(r.gap <= 30), false)::INT d30
  FROM e LEFT JOIN r USING (user_id) GROUP BY ALL)
"""

show("A. M1 retention and early returns by first-purchase day-of-month, Restaurant 04-21..08-31",
     base + """
SELECT dom_b, count(*) users, round(avg(m1), 4) m1_ret, round(avg(m0), 4) m0_ret,
       round(avg(d7), 4) ret_1_7d, round(avg(d30), 4) ret_1_30d
FROM u GROUP BY 1 ORDER BY 1""")

show("B. Purchase rows by days-since-first bucket x same-calendar-month flag",
     base + """
SELECT CASE WHEN gap<=7 THEN '01-07' WHEN gap<=14 THEN '08-14' WHEN gap<=21 THEN '15-21'
            WHEN gap<=30 THEN '22-30' WHEN gap<=45 THEN '31-45' ELSE '46-60' END gap_b,
       same_month, count(*) n_rows, count(DISTINCT user_id) users
FROM r WHERE gap <= 60 GROUP BY 1,2 ORDER BY 1,2""")

show("C. First purchase day 24+ (1-7d window lands in next month) vs day <=20 (lands in same month)",
     base + """
SELECT dom >= 24 late, count(*) users, round(avg(d7), 4) ret_1_7d
FROM u WHERE dom >= 24 OR dom <= 20 GROUP BY 1 ORDER BY 1""")

show("D. purchases per day Sep vs Oct",
     """SELECT date_trunc('month', purchase_date) m, count(*) n_rows, count(DISTINCT purchase_date) n_days,
               round(count(*)/count(DISTINCT purchase_date), 0) per_day
        FROM purchases WHERE purchase_date >= DATE '2020-09-01' GROUP BY 1 ORDER BY 1""")
