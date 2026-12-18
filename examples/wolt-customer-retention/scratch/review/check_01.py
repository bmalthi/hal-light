"""Stage 1 reviewer checks (aggregates only, in-memory DuckDB).
(1) date-part ranges; (2) October daily volume for cohort users vs September (cliff vs level shift);
(3) first-return lag shape for cohorts with >=120 days follow-up; (4) orphan vs Retail-first product mix;
(5) cohort-level (not cell-level) Retail vs Restaurant sign count; (6) pooled curve incl/excl Oct and partial cohorts."""

import duckdb

FP = "scratch/data/first_purchases.csv"
PU = "scratch/data/purchases.csv"
RUN = "."
con = duckdb.connect(":memory:")
with open(f"{RUN}/retention_cohorts.sql") as f:
    con.execute(f.read())
con.execute(f"CREATE TABLE fpr AS SELECT * FROM read_csv('{FP}', all_varchar=true)")
con.execute(f"CREATE TABLE pur AS SELECT * FROM read_csv('{PU}', all_varchar=true)")


def q(sql):
    return con.execute(sql).fetchall()


print("(0) headers fp:", [r[0] for r in q("DESCRIBE fpr")], "pu:", [r[0] for r in q("DESCRIBE pur")])
print("(1) date parts [min,max] p1,p2,p3; count p1>12")
for t, c in [("fpr", "first_purchase_date"), ("pur", "purchase_date")]:
    print("  ", t, q(f"""SELECT min(split_part({c},'.',1)::INT), max(split_part({c},'.',1)::INT),
                min(split_part({c},'.',2)::INT), max(split_part({c},'.',2)::INT),
                min(split_part({c},'.',3)::INT), max(split_part({c},'.',3)::INT),
                count(*) FILTER (WHERE split_part({c},'.',1)::INT > 12) FROM {t}""")[0])

print("\n(2) cohort-user purchases/day and distinct buyers/day by half-month, Aug..Oct; days present per month")
for r in q("""SELECT date_trunc('month', purchase_date)::DATE m, (day(purchase_date) > 15) second_half,
                     count(DISTINCT purchase_date) n_days,
                     round(count(*) FILTER (WHERE user_id IN (SELECT user_id FROM cohorts)) / count(DISTINCT purchase_date), 1) cohort_rows_per_day,
                     round(count(*) FILTER (WHERE user_id NOT IN (SELECT user_id FROM cohorts)) / count(DISTINCT purchase_date), 1) orphan_rows_per_day
              FROM purchases WHERE purchase_date >= DATE '2020-08-01' GROUP BY 1,2 ORDER BY 1,2"""):
    print("  ", r)
print("  Oct daily cohort-user rows (day, n) summarised by week:")
for r in q("""SELECT date_trunc('week', purchase_date)::DATE w, count(DISTINCT purchase_date) d,
                     round(count(*) FILTER (WHERE user_id IN (SELECT user_id FROM cohorts)) / count(DISTINCT purchase_date), 1)
              FROM purchases WHERE purchase_date >= DATE '2020-09-07' GROUP BY 1 ORDER BY 1"""):
    print("    ", r)
print("  min/max daily rows in Oct:", q("""SELECT min(n), max(n) FROM (SELECT purchase_date, count(*) n FROM purchases
          WHERE purchase_date >= DATE '2020-10-01' GROUP BY 1)""")[0])

print("\n(3) first-return day after first purchase, cohorts 2020-04-21..2020-06-22 (>=130 days follow-up); share of users by 10-day bin")
for r in q("""WITH c AS (SELECT * FROM cohorts WHERE first_purchase_date BETWEEN DATE '2020-04-21' AND DATE '2020-06-22'),
                  fr AS (SELECT c.user_id, min(datediff('day', c.first_purchase_date, p.purchase_date)) d
                         FROM c JOIN purchases p ON p.user_id=c.user_id AND p.purchase_date > c.first_purchase_date GROUP BY 1)
              SELECT (d-1)//10 bin, count(*), round(count(*)/(SELECT count(*) FROM c),4) FROM fr WHERE d <= 130 GROUP BY 1 ORDER BY 1"""):
    print("  ", r)
print("  same cohorts: users, min first-return day, users returning within 3 days:",
      q("""WITH c AS (SELECT * FROM cohorts WHERE first_purchase_date BETWEEN DATE '2020-04-21' AND DATE '2020-06-22'),
              fr AS (SELECT c.user_id, min(datediff('day', c.first_purchase_date, p.purchase_date)) d
                     FROM c JOIN purchases p ON p.user_id=c.user_id AND p.purchase_date > c.first_purchase_date GROUP BY 1)
           SELECT (SELECT count(*) FROM c), min(d), count(*) FILTER (WHERE d<=3) FROM fr""")[0])
print("  all purchases (any user) by days since that user's previous purchase, bins 1-7,8-14,15-30,31-60,61+ (inter-purchase gap shape):")
print("   ", q("""WITH x AS (SELECT user_id, purchase_date d, lag(purchase_date) OVER (PARTITION BY user_id ORDER BY purchase_date) pd FROM purchases),
              g AS (SELECT datediff('day', pd, d) gap FROM x WHERE pd IS NOT NULL)
           SELECT count(*) FILTER (WHERE gap=0), count(*) FILTER (WHERE gap BETWEEN 1 AND 7), count(*) FILTER (WHERE gap BETWEEN 8 AND 14),
                  count(*) FILTER (WHERE gap BETWEEN 15 AND 30), count(*) FILTER (WHERE gap BETWEEN 31 AND 60), count(*) FILTER (WHERE gap>60) FROM g"""))

print("\n(4) product mix: orphans vs fp cohort users (users with >=1 pu row)")
print("   orphans: only Retail, only Restaurant, both:", q("""SELECT count(*) FILTER (WHERE r>0 AND s=0), count(*) FILTER (WHERE r=0 AND s>0), count(*) FILTER (WHERE r>0 AND s>0)
     FROM (SELECT user_id, count(*) FILTER (WHERE product_line='Retail store') r, count(*) FILTER (WHERE product_line='Restaurant') s
           FROM purchases WHERE user_id NOT IN (SELECT user_id FROM cohorts) GROUP BY 1)""")[0])
print("   Retail-first returners: only Retail, only Restaurant, both:", q("""SELECT count(*) FILTER (WHERE r>0 AND s=0), count(*) FILTER (WHERE r=0 AND s>0), count(*) FILTER (WHERE r>0 AND s>0)
     FROM (SELECT user_id, count(*) FILTER (WHERE product_line='Retail store') r, count(*) FILTER (WHERE product_line='Restaurant') s
           FROM purchases WHERE user_id IN (SELECT user_id FROM cohorts WHERE cohort_product_line='Retail store') GROUP BY 1)""")[0])
print("   Restaurant-first returners: only Retail, only Restaurant, both:", q("""SELECT count(*) FILTER (WHERE r>0 AND s=0), count(*) FILTER (WHERE r=0 AND s>0), count(*) FILTER (WHERE r>0 AND s>0)
     FROM (SELECT user_id, count(*) FILTER (WHERE product_line='Retail store') r, count(*) FILTER (WHERE product_line='Restaurant') s
           FROM purchases WHERE user_id IN (SELECT user_id FROM cohorts WHERE cohort_product_line='Restaurant') GROUP BY 1)""")[0])
print("   orphan users first seen by month, split first-row line (users):")
for r in q("""SELECT date_trunc('month', d0)::DATE, pl0, count(*) FROM (SELECT user_id, min(purchase_date) d0, arg_min(product_line, purchase_date) pl0
              FROM purchases WHERE user_id NOT IN (SELECT user_id FROM cohorts) GROUP BY 1) GROUP BY 1,2 ORDER BY 1,2"""):
    print("     ", r)
print("   orphans: purchase rows per user median, and share of orphans with rows in >=3 distinct months:",
      q("""SELECT median(n), avg((nm>=3)::INT) FROM (SELECT user_id, count(*) n, count(DISTINCT date_trunc('month', purchase_date)) nm
           FROM purchases WHERE user_id NOT IN (SELECT user_id FROM cohorts) GROUP BY 1)""")[0])
print("   fp cohort returners: same stats:",
      q("""SELECT median(n), avg((nm>=3)::INT) FROM (SELECT user_id, count(*) n, count(DISTINCT date_trunc('month', purchase_date)) nm
           FROM purchases WHERE user_id IN (SELECT user_id FROM cohorts) GROUP BY 1)""")[0])

print("\n(5) cohort-level comparison: mean over fully observed k of (Retail - Restaurant), any & same, per cohort month")
for r in q("""WITH c AS (SELECT * FROM retention_cells WHERE month_fully_observed)
              SELECT a.cohort_month, count(*), round(avg(a.retention_any_line - b.retention_any_line),4),
                     round(avg(a.retention_same_line - b.retention_same_line),4),
                     round(avg(a.retention_any_line - b.retention_any_line) FILTER (WHERE a.activity_month < DATE '2020-10-01'),4)
              FROM c a JOIN c b ON a.cohort_month=b.cohort_month AND a.month_number=b.month_number
              WHERE a.cohort_product_line='Retail store' AND b.cohort_product_line='Restaurant' GROUP BY 1 ORDER BY 1"""):
    print("  ", r)

print("\n(6) pooled any-line by k: incl Oct | excl Oct | excl Oct & partial cohorts (Mar, Sep)")
for r in q("""SELECT cohort_product_line, month_number,
                     round(sum(retained_any_line)/sum(cohort_users),4),
                     round(sum(retained_any_line) FILTER (WHERE activity_month < DATE '2020-10-01')/sum(cohort_users) FILTER (WHERE activity_month < DATE '2020-10-01'),4),
                     round(sum(retained_any_line) FILTER (WHERE activity_month < DATE '2020-10-01' AND cohort_month_complete)
                           /sum(cohort_users) FILTER (WHERE activity_month < DATE '2020-10-01' AND cohort_month_complete),4),
                     sum(cohort_users) FILTER (WHERE activity_month < DATE '2020-10-01' AND cohort_month_complete)
              FROM retention_cells WHERE month_fully_observed GROUP BY 1,2 ORDER BY 1,2"""):
    print("  ", r)
