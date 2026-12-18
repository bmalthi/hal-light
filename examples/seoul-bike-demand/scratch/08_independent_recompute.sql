-- Independent recompute (DuckDB SQL straight from the raw CSV, no shared pandas code).
-- Run via 08_independent_recompute.py. Aggregates only.
CREATE TEMP TABLE t AS
SELECT strptime("Date", '%d/%m/%Y')::DATE AS d,
       CAST("Hour" AS INT) AS h,
       CAST("Rented Bike Count" AS INT) AS y,
       CAST("Rainfall" AS DOUBLE) AS rain,
       CAST("Snowfall" AS DOUBLE) AS snow,
       "Seasons" AS season,
       ("Holiday" = 'Holiday') AS hol,
       ("Functioning Day" = 'Yes') AS func,
       (dayofweek(strptime("Date", '%d/%m/%Y')) IN (0, 6)) AS wkend
FROM read_csv('scratch/data/data.csv',
              all_varchar = true, header = true);

-- Q1: total rentals, mean per functioning hour
SELECT 'totals' AS k, sum(y) AS total, avg(y) FILTER (WHERE func) AS mean_func_hour FROM t;

-- Q2: mean daily total on fully functioning days by season
SELECT 'season_daily' AS k, season, avg(tot) AS mean_daily, count(*) AS n_days
FROM (SELECT d, season, sum(y) AS tot, bool_and(func) AS allf FROM t GROUP BY d, season)
WHERE allf GROUP BY season ORDER BY season;

-- Q3: workday (non-holiday weekday) 18:00 mean by season
SELECT 'wk18' AS k, season, avg(y) AS m FROM t
WHERE func AND NOT hol AND NOT wkend AND h = 18 GROUP BY season ORDER BY season;

-- Q4: B1 trailing-28-day same-hour x day-group profile, WAPE on the backtest common rows
WITH g AS (SELECT *, (NOT hol AND NOT wkend) AS wd FROM t),
prof AS (
  SELECT a.d, a.h, a.y, a.func,
         avg(b.y) AS b1, count(DISTINCT b.d) AS ndays
  FROM g a JOIN g b
    ON b.h = a.h AND b.wd = a.wd AND b.func
   AND b.d >= a.d - INTERVAL 28 DAY AND b.d < a.d
  GROUP BY a.d, a.h, a.y, a.func
),
lag AS (
  SELECT a.d, a.h FROM t a JOIN t b
    ON b.d = a.d - INTERVAL 7 DAY AND b.h = a.h AND b.func
)
SELECT 'B1_wape' AS k, sum(abs(b1 - p.y)) / sum(p.y) AS wape, count(*) AS n_rows
FROM prof p JOIN lag l ON l.d = p.d AND l.h = p.h
WHERE p.func AND p.d >= DATE '2018-03-05' AND p.ndays >= 2;
