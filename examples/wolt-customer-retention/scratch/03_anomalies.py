"""Size the data anomalies found in 02 (aggregates only). DuckDB SQL dialect."""

import duckdb

FP = "scratch/data/first_purchases.csv"
PU = "scratch/data/purchases.csv"
con = duckdb.connect(":memory:")
con.execute(f"""CREATE TABLE fp AS SELECT user_id, purchase_id, venue_id, product_line,
                strptime(first_purchase_date,'%d.%m.%y')::DATE d FROM read_csv('{FP}', all_varchar=true)""")
con.execute(f"""CREATE TABLE pu AS SELECT user_id, purchase_id, venue_id, product_line,
                strptime(purchase_date,'%d.%m.%y')::DATE d FROM read_csv('{PU}', all_varchar=true)""")


def q(sql):
    return con.execute(sql).fetchall()


print("-- orphan purchase rows (user not in fp) by product line --")
for r in q("""SELECT product_line, count(*) n_rows, count(DISTINCT user_id) n_users FROM pu
              WHERE user_id NOT IN (SELECT user_id FROM fp) GROUP BY 1 ORDER BY 1"""):
    print("   ", r)
print("-- all pu rows by product line --", q("SELECT product_line, count(*), count(DISTINCT user_id) FROM pu GROUP BY 1 ORDER BY 1"))
print("-- orphan users: rows per user distribution (p50, p90, max) by product line majority --")
print(q("""SELECT quantile_cont(n,0.5), quantile_cont(n,0.9), max(n) FROM (SELECT user_id, count(*) n FROM pu
           WHERE user_id NOT IN (SELECT user_id FROM fp) GROUP BY 1)"""))
print("-- concentration: top 5 orphan users' share of orphan rows --")
print(q("""WITH u AS (SELECT user_id, count(*) n FROM pu WHERE user_id NOT IN (SELECT user_id FROM fp) GROUP BY 1)
           SELECT (SELECT sum(n) FROM (SELECT n FROM u ORDER BY n DESC LIMIT 5)) / sum(n) FROM u"""))
print("-- retail pu rows: concentration among users (top-10 users share) --")
print(q("""WITH u AS (SELECT user_id, count(*) n FROM pu WHERE product_line='Retail store' GROUP BY 1)
           SELECT count(*), (SELECT sum(n) FROM (SELECT n FROM u ORDER BY n DESC LIMIT 10)) / sum(n), max(n) FROM u"""))
print("-- retail pu rows by month, split cohort-user vs orphan --")
for r in q("""SELECT date_trunc('month', d)::DATE m,
                     count(*) FILTER (WHERE user_id IN (SELECT user_id FROM fp)) cohort_rows,
                     count(*) FILTER (WHERE user_id NOT IN (SELECT user_id FROM fp)) orphan_rows
              FROM pu WHERE product_line='Retail store' GROUP BY 1 ORDER BY 1"""):
    print("   ", r)
print("-- fp product line by month (users) --")
for r in q("""SELECT date_trunc('month', d)::DATE m, product_line, count(*) FROM fp GROUP BY 1,2 ORDER BY 1,2"""):
    print("   ", r)

print("\n-- venues labelled with both product lines inside fp --")
print(q("""WITH v AS (SELECT venue_id FROM fp GROUP BY 1 HAVING count(DISTINCT product_line)>1),
             lab AS (SELECT venue_id, product_line, count(*) n FROM fp WHERE venue_id IN (SELECT venue_id FROM v) GROUP BY 1,2),
             pul AS (SELECT DISTINCT venue_id, product_line pu_pl FROM pu WHERE venue_id IN (SELECT venue_id FROM v))
           SELECT count(DISTINCT lab.venue_id) venues, sum(n) fp_rows,
                  sum(n) FILTER (WHERE lab.product_line='Retail store') fp_retail_rows,
                  count(DISTINCT pul.venue_id) venues_seen_in_pu,
                  sum(n) FILTER (WHERE lab.product_line = pul.pu_pl) fp_rows_agree_with_pu,
                  sum(n) FILTER (WHERE lab.product_line <> pul.pu_pl) fp_rows_disagree_with_pu
           FROM lab LEFT JOIN pul USING (venue_id)"""))
print("-- per venue: minority-label share (venue anonymised by rank) --")
for r in q("""WITH lab AS (SELECT venue_id, product_line, count(*) n FROM fp GROUP BY 1,2),
                  v AS (SELECT venue_id, sum(n) tot, min(n) minority, arg_max(product_line, n) major_pl FROM lab GROUP BY 1 HAVING count(*)>1),
                  pul AS (SELECT DISTINCT venue_id, product_line pu_pl FROM pu)
              SELECT row_number() OVER (ORDER BY tot DESC) rk, tot, minority, major_pl, pu_pl FROM v LEFT JOIN pul USING (venue_id) ORDER BY tot DESC"""):
    print("   ", r)
print("-- per-venue label flips over time? (fp, the 11 venues: label by month) --")
for r in q("""WITH v AS (SELECT venue_id FROM fp GROUP BY 1 HAVING count(DISTINCT product_line)>1)
              SELECT date_trunc('month', d)::DATE m, product_line, count(*) FROM fp WHERE venue_id IN (SELECT venue_id FROM v)
              GROUP BY 1,2 ORDER BY 1,2"""):
    print("   ", r)
print("-- fp Retail users at those venues vs other retail venues --")
print(q("""WITH v AS (SELECT venue_id FROM fp GROUP BY 1 HAVING count(DISTINCT product_line)>1)
           SELECT count(*) FILTER (WHERE venue_id IN (SELECT venue_id FROM v)), count(*) FROM fp WHERE product_line='Retail store'"""))
