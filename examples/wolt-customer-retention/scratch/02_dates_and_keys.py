"""Determine date format and cross-table key structure (aggregates only). DuckDB SQL dialect."""

import duckdb

FP = "scratch/data/first_purchases.csv"
PU = "scratch/data/purchases.csv"
con = duckdb.connect(":memory:")
con.execute(f"CREATE TABLE fp AS SELECT * FROM read_csv('{FP}', all_varchar=true)")
con.execute(f"CREATE TABLE pu AS SELECT * FROM read_csv('{PU}', all_varchar=true)")


def q(sql):
    return con.execute(sql).fetchall()


for t, c in [("fp", "first_purchase_date"), ("pu", "purchase_date")]:
    r = q(f"""SELECT min(split_part({c},'.',1)::INT), max(split_part({c},'.',1)::INT),
                     min(split_part({c},'.',2)::INT), max(split_part({c},'.',2)::INT),
                     min(split_part({c},'.',3)::INT), max(split_part({c},'.',3)::INT),
                     count(DISTINCT split_part({c},'.',1)), count(DISTINCT split_part({c},'.',2)),
                     count(DISTINCT split_part({c},'.',3))
              FROM {t}""")[0]
    print(t, "part1 [min,max]", r[0:2], "part2", r[2:4], "part3", r[4:6], "distinct parts", r[6:9])

# parse as dd.mm.yy and check range and per-month day counts
for t, c in [("fp", "first_purchase_date"), ("pu", "purchase_date")]:
    print(t, "parse failures dd.mm.yy:", q(f"SELECT count(*) FROM {t} WHERE try_strptime({c}, '%d.%m.%y') IS NULL")[0][0])
    print(t, "range:", q(f"SELECT min(strptime({c}, '%d.%m.%y'))::DATE, max(strptime({c}, '%d.%m.%y'))::DATE FROM {t}")[0])
    print(t, "rows & distinct days per month:")
    for r in q(f"""SELECT date_trunc('month', strptime({c}, '%d.%m.%y'))::DATE m, count(*), count(DISTINCT {c}),
                          min(strptime({c}, '%d.%m.%y'))::DATE, max(strptime({c}, '%d.%m.%y'))::DATE
                   FROM {t} GROUP BY 1 ORDER BY 1"""):
        print("   ", r)

print("\n-- key overlap --")
print("fp purchase_id found in pu:", q("SELECT count(*) FROM fp WHERE purchase_id IN (SELECT purchase_id FROM pu)")[0][0])
print("pu users present in fp:", q("SELECT count(DISTINCT user_id) FROM pu WHERE user_id IN (SELECT user_id FROM fp)")[0][0],
      "of", q("SELECT count(DISTINCT user_id) FROM pu")[0][0])
print("pu rows whose user not in fp:", q("SELECT count(*) FROM pu WHERE user_id NOT IN (SELECT user_id FROM fp)")[0][0])
print("purchase_id overlap fp vs pu: ", q("SELECT count(*) FROM pu JOIN fp USING (purchase_id)")[0][0])
print("fp users with >=1 pu row:", q("SELECT count(*) FROM fp WHERE user_id IN (SELECT user_id FROM pu)")[0][0])
# timing of pu vs first purchase
print("pu rows dated before user's first purchase:", q("""SELECT count(*) FROM pu JOIN fp USING (user_id)
      WHERE strptime(pu.purchase_date,'%d.%m.%y') < strptime(fp.first_purchase_date,'%d.%m.%y')""")[0][0])
print("pu rows dated same day as first purchase:", q("""SELECT count(*) FROM pu JOIN fp USING (user_id)
      WHERE strptime(pu.purchase_date,'%d.%m.%y') = strptime(fp.first_purchase_date,'%d.%m.%y')""")[0][0])
print("pu rows same day AND same venue as first purchase:", q("""SELECT count(*) FROM pu JOIN fp USING (user_id)
      WHERE pu.purchase_date = fp.first_purchase_date AND pu.venue_id = fp.venue_id""")[0][0])
print("pu rows same month as first purchase:", q("""SELECT count(*) FROM pu JOIN fp USING (user_id)
      WHERE date_trunc('month', strptime(pu.purchase_date,'%d.%m.%y')) = date_trunc('month', strptime(fp.first_purchase_date,'%d.%m.%y'))""")[0][0])
# duplicates on (user, date, venue) in pu
print("pu dup (user,date,venue,product_line) groups >1:", q("""SELECT count(*), sum(n-1) FROM (SELECT count(*) n FROM pu
      GROUP BY user_id, purchase_date, venue_id, product_line HAVING count(*)>1)""")[0])
# venue -> product line consistency
print("venues with >1 product line in pu:", q("SELECT count(*) FROM (SELECT venue_id FROM pu GROUP BY 1 HAVING count(DISTINCT product_line)>1)")[0][0])
print("venues with >1 product line across fp+pu:", q("""SELECT count(*) FROM (SELECT venue_id FROM (SELECT venue_id, product_line FROM pu UNION ALL SELECT venue_id, product_line FROM fp)
      GROUP BY 1 HAVING count(DISTINCT product_line)>1)""")[0][0])
# purchase id shape: does it embed anything? check prefix relation to user id
print("purchase_id contains user_id:", q("SELECT count(*) FROM pu WHERE position(user_id IN purchase_id)>0")[0][0])
print("fp product line x pu product line (user-level any):")
for r in q("""SELECT fp.product_line fpl, pu.product_line ppl, count(*) n_rows, count(DISTINCT user_id) n_users
              FROM pu JOIN fp USING (user_id) GROUP BY 1,2 ORDER BY 1,2"""):
    print("   ", r)

print("\n-- orphan purchase users (not in fp): first pu date by month --")
for r in q("""SELECT date_trunc('month', mn)::DATE, count(*) users FROM (
                SELECT user_id, min(strptime(purchase_date,'%d.%m.%y')) mn FROM pu
                WHERE user_id NOT IN (SELECT user_id FROM fp) GROUP BY 1) GROUP BY 1 ORDER BY 1"""):
    print("   ", r)
print("orphan users whose first pu is after 2020-09-21:", q("""SELECT count(*) FROM (
                SELECT user_id, min(strptime(purchase_date,'%d.%m.%y')) mn FROM pu
                WHERE user_id NOT IN (SELECT user_id FROM fp) GROUP BY 1) WHERE mn > DATE '2020-09-21'""")[0][0])

print("\n-- daily pu rows around 2020-04-21 start, and daily fp rows around 2020-03-12 / 2020-09-21 --")
for r in q("""SELECT strptime(purchase_date,'%d.%m.%y')::DATE d, count(*) FROM pu
              WHERE strptime(purchase_date,'%d.%m.%y') < DATE '2020-05-01' GROUP BY 1 ORDER BY 1"""):
    print("   pu", r)
for r in q("""SELECT strptime(first_purchase_date,'%d.%m.%y')::DATE d, count(*) FROM fp
              WHERE strptime(first_purchase_date,'%d.%m.%y') < DATE '2020-03-20'
                 OR strptime(first_purchase_date,'%d.%m.%y') > DATE '2020-09-12' GROUP BY 1 ORDER BY 1"""):
    print("   fp", r)
print("pu daily rows, last 10 days:")
for r in q("""SELECT strptime(purchase_date,'%d.%m.%y')::DATE d, count(*) FROM pu
              WHERE strptime(purchase_date,'%d.%m.%y') > DATE '2020-10-21' GROUP BY 1 ORDER BY 1"""):
    print("   pu", r)

print("\n-- venues whose product line differs between fp and pu: rows affected --")
print(q("""WITH v AS (SELECT venue_id FROM (SELECT venue_id, product_line FROM pu UNION ALL SELECT venue_id, product_line FROM fp)
                      GROUP BY 1 HAVING count(DISTINCT product_line)>1)
           SELECT (SELECT count(*) FROM fp WHERE venue_id IN (SELECT venue_id FROM v)),
                  (SELECT count(*) FROM pu WHERE venue_id IN (SELECT venue_id FROM v))"""))
print("venues with >1 product line within fp:", q("SELECT count(*) FROM (SELECT venue_id FROM fp GROUP BY 1 HAVING count(DISTINCT product_line)>1)")[0][0])
print("first-purchase same-day repeats per user (max pu rows on first day):",
      q("""SELECT max(n) FROM (SELECT user_id, count(*) n FROM pu JOIN fp USING (user_id)
           WHERE pu.purchase_date = fp.first_purchase_date GROUP BY 1)""")[0][0])
