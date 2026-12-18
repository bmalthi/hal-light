"""Explain two shapes in the triangle: (a) month-1 < month-2 for every cohort, (b) October dip on every cohort.
Daily volumes, days-since-first-purchase histogram, and weekly active cohort users. Aggregates only. DuckDB SQL."""

import duckdb

RUN = "."
con = duckdb.connect(":memory:")
with open(f"{RUN}/retention_cohorts.sql") as f:
    con.execute(f.read())


def q(sql):
    return con.execute(sql).fetchall()


print("-- weekly pu rows / distinct users, all users and cohort users --")
rows = q("""SELECT date_trunc('week', purchase_date)::DATE w, count(*), count(DISTINCT user_id),
                   count(*) FILTER (WHERE user_id IN (SELECT user_id FROM cohorts)),
                   count(DISTINCT user_id) FILTER (WHERE user_id IN (SELECT user_id FROM cohorts)),
                   count(DISTINCT purchase_date)
            FROM purchases GROUP BY 1 ORDER BY 1""")
for r in rows:
    print("   ", r)
print("-- weekly first purchases --")
for r in q("SELECT date_trunc('week', first_purchase_date)::DATE w, count(*), count(DISTINCT first_purchase_date) FROM first_purchases GROUP BY 1 ORDER BY 1"):
    print("   ", r)

print("\n-- days since first purchase of each repeat purchase (cohort users): counts by day 0..70 --")
hist = q("""SELECT datediff('day', c.first_purchase_date, p.purchase_date) dd, count(*), count(DISTINCT p.user_id)
            FROM purchases p JOIN cohorts c USING (user_id) GROUP BY 1 ORDER BY 1""")
print("   ", [(d, n) for d, n, _ in hist if d <= 70])
print("max days:", max(d for d, _, _ in hist))

print("\n-- restricted to cohorts whose first 70 days are fully inside the pu window (first purchase >= 2020-04-21, <= 2020-08-22) --")
hist2 = q("""SELECT datediff('day', c.first_purchase_date, p.purchase_date) dd, count(*)
             FROM purchases p JOIN cohorts c USING (user_id)
             WHERE c.first_purchase_date BETWEEN DATE '2020-04-21' AND DATE '2020-08-22' GROUP BY 1 ORDER BY 1""")
d = dict(hist2)
for lo in range(0, 70, 7):
    print(f"   days {lo:2d}-{lo + 6:2d}: {sum(d.get(i, 0) for i in range(lo, lo + 7))}")

print("\n-- share of cohort users with ANY repeat purchase within 30 days, by first-purchase week (eligible weeks) --")
for r in q("""SELECT date_trunc('week', c.first_purchase_date)::DATE w, count(*) users,
                     avg(CASE WHEN EXISTS (SELECT 1 FROM purchases p WHERE p.user_id=c.user_id
                          AND p.purchase_date > c.first_purchase_date AND p.purchase_date <= c.first_purchase_date + 30) THEN 1 ELSE 0 END) r30
              FROM cohorts c WHERE c.first_purchase_date BETWEEN DATE '2020-04-21' AND DATE '2020-09-21' GROUP BY 1 ORDER BY 1"""):
    print("   ", r)
