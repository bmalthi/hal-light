"""Discriminating cut: are orphan purchasers (no first-purchase row) pre-window customers or missing new customers?
Uses user_id numeric ordering vs first-purchase date, and venue coverage. Aggregates only. DuckDB SQL dialect."""

import duckdb

FP = "scratch/data/first_purchases.csv"
PU = "scratch/data/purchases.csv"
con = duckdb.connect(":memory:")
con.execute(f"""CREATE TABLE fp AS SELECT user_id::BIGINT uid, venue_id, product_line,
                strptime(first_purchase_date,'%d.%m.%y')::DATE d FROM read_csv('{FP}', all_varchar=true)""")
con.execute(f"""CREATE TABLE pu AS SELECT user_id::BIGINT uid, venue_id, product_line,
                strptime(purchase_date,'%d.%m.%y')::DATE d FROM read_csv('{PU}', all_varchar=true)""")


def q(sql):
    return con.execute(sql).fetchall()


print("-- fp: user_id quantiles by first-purchase month (is ID assignment chronological?) --")
for r in q("""SELECT date_trunc('month', d)::DATE m, count(*), quantile_cont(uid,0.05)::BIGINT, quantile_cont(uid,0.5)::BIGINT,
                     quantile_cont(uid,0.95)::BIGINT FROM fp GROUP BY 1 ORDER BY 1"""):
    print("   ", r)
print("rank corr(user_id, first purchase date) in fp:", q("SELECT corr(rank() OVER (ORDER BY uid), rank() OVER (ORDER BY d)) FROM fp")[0][0] if False else
      q("WITH r AS (SELECT rank() OVER (ORDER BY uid) a, rank() OVER (ORDER BY d) b FROM fp) SELECT corr(a,b) FROM r")[0][0])

print("-- orphans: user_id quantiles by month of first appearance in pu, split by product line of first pu row --")
for r in q("""WITH o AS (SELECT uid, min(d) d0, arg_min(product_line, d) pl0 FROM pu WHERE uid NOT IN (SELECT uid FROM fp) GROUP BY 1)
              SELECT pl0, date_trunc('month', d0)::DATE, count(*), quantile_cont(uid,0.05)::BIGINT, quantile_cont(uid,0.5)::BIGINT,
                     quantile_cont(uid,0.95)::BIGINT FROM o GROUP BY 1,2 ORDER BY 1,2"""):
    print("   ", r)
print("fp user_id overall [min, max]:", q("SELECT min(uid), max(uid) FROM fp")[0])
print("orphans with user_id < min fp user_id:", q("SELECT count(DISTINCT uid) FROM pu WHERE uid NOT IN (SELECT uid FROM fp) AND uid < (SELECT min(uid) FROM fp)")[0][0])
print("orphans with user_id > max fp user_id:", q("SELECT count(DISTINCT uid) FROM pu WHERE uid NOT IN (SELECT uid FROM fp) AND uid > (SELECT max(uid) FROM fp)")[0][0])

print("\n-- venue coverage: retail venues in pu never seen in fp --")
print(q("""SELECT count(DISTINCT venue_id), count(DISTINCT venue_id) FILTER (WHERE venue_id NOT IN (SELECT venue_id FROM fp))
           FROM pu WHERE product_line='Retail store'"""))
print("retail pu rows at venues never in fp:", q("""SELECT count(*), count(DISTINCT uid) FROM pu WHERE product_line='Retail store'
           AND venue_id NOT IN (SELECT venue_id FROM fp)""")[0])
print("restaurant venues in pu / never in fp:", q("""SELECT count(DISTINCT venue_id), count(DISTINCT venue_id) FILTER (WHERE venue_id NOT IN (SELECT venue_id FROM fp))
           FROM pu WHERE product_line='Restaurant'""")[0])
print("orphan retail rows at venues present in fp as retail venues:", q("""SELECT count(*) FROM pu WHERE product_line='Retail store'
           AND uid NOT IN (SELECT uid FROM fp) AND venue_id IN (SELECT venue_id FROM fp WHERE product_line='Retail store')""")[0][0])
print("distinct retail venues in fp:", q("SELECT count(DISTINCT venue_id) FROM fp WHERE product_line='Retail store'")[0][0])
