-- =====================================================================================
-- Wolt cohort-based monthly customer retention, per product line
-- SQL dialect: DuckDB SQL (tested with DuckDB 1.x via the Python client, in-memory DB)
--
-- Definitions
--   Cohort            : users grouped by the calendar month of their FIRST EVER purchase
--                       (first_purchases.csv) and by the product line of that first purchase.
--   Month number k    : calendar-month offset between the cohort month and the month of a
--                       later purchase (k = 1 is the calendar month after the first purchase).
--   Retained in k     : the user made >= 1 purchase (purchases.csv) in month k.
--                       Main measure  = purchase in ANY product line ("still uses Wolt").
--                       Variant       = purchase in the SAME product line as the first purchase.
--   Retention rate    : retained users / users in the cohort (all cohort users stay in the
--                       denominator; zero-retention cells are kept, not dropped).
--   Observability     : a cell is reported only when its whole calendar month lies inside
--                       the purchases.csv observation window (computed from the data).
--                       Partially observed cells are flagged, not silently mixed in.
-- =====================================================================================

-- 1. Load raw files as text and parse dates with an explicit format (dd.mm.yy, e.g. 21.04.20)
CREATE OR REPLACE TEMP TABLE first_purchases AS
SELECT
    trim(user_id)                                          AS user_id,
    trim(purchase_id)                                      AS purchase_id,
    trim(venue_id)                                         AS venue_id,
    trim(product_line)                                     AS product_line,
    strptime(first_purchase_date, '%d.%m.%y')::DATE        AS first_purchase_date
FROM read_csv('scratch/data/first_purchases.csv',
              header = true, all_varchar = true);

CREATE OR REPLACE TEMP TABLE purchases AS
SELECT
    trim(user_id)                                          AS user_id,
    trim(purchase_id)                                      AS purchase_id,
    trim(venue_id)                                         AS venue_id,
    trim(product_line)                                     AS product_line,
    strptime(purchase_date, '%d.%m.%y')::DATE              AS purchase_date
FROM read_csv('scratch/data/purchases.csv',
              header = true, all_varchar = true);

-- 2. Observation windows, taken from the data rather than assumed
CREATE OR REPLACE TEMP TABLE windows AS
SELECT
    (SELECT min(first_purchase_date) FROM first_purchases) AS fp_start,
    (SELECT max(first_purchase_date) FROM first_purchases) AS fp_end,
    (SELECT min(purchase_date) FROM purchases)             AS pu_start,
    (SELECT max(purchase_date) FROM purchases)             AS pu_end;

-- 3. One row per user (first_purchases is already unique per user; enforce it anyway)
CREATE OR REPLACE TEMP TABLE cohorts AS
SELECT
    user_id,
    arg_min(product_line, first_purchase_date)             AS cohort_product_line,
    min(first_purchase_date)                               AS first_purchase_date,
    date_trunc('month', min(first_purchase_date))::DATE    AS cohort_month
FROM first_purchases
GROUP BY user_id;

-- 4. Distinct user x activity month for cohort users (users without a first-purchase
--    record cannot be placed in a cohort and are excluded by the inner join).
--    Purchases on or before the first-purchase date are not counted as returns.
CREATE OR REPLACE TEMP TABLE user_month_activity AS
SELECT
    c.user_id,
    c.cohort_product_line,
    c.cohort_month,
    date_trunc('month', p.purchase_date)::DATE             AS activity_month,
    bool_or(p.product_line = c.cohort_product_line)        AS bought_same_line
FROM cohorts c
JOIN purchases p
  ON p.user_id = c.user_id
 AND p.purchase_date > c.first_purchase_date
GROUP BY ALL;

-- 5. Full cohort x month-number grid (k = 1..7), so cells with zero returners stay visible
CREATE OR REPLACE TEMP TABLE cohort_sizes AS
SELECT cohort_product_line, cohort_month, count(*) AS cohort_users
FROM cohorts
GROUP BY ALL;

CREATE OR REPLACE TEMP TABLE grid AS
SELECT
    s.cohort_product_line,
    s.cohort_month,
    s.cohort_users,
    k.month_number,
    (s.cohort_month + to_months(k.month_number))::DATE     AS activity_month
FROM cohort_sizes s
CROSS JOIN range(1, 8) AS k(month_number)
WHERE (s.cohort_month + to_months(k.month_number))::DATE
      <= date_trunc('month', (SELECT pu_end FROM windows));

-- 6. Retention cells
CREATE OR REPLACE TEMP TABLE retention_cells AS
SELECT
    g.cohort_product_line,
    g.cohort_month,
    g.cohort_users,
    g.month_number,
    g.activity_month,
    -- whole activity month inside the purchases window?
    (g.activity_month >= w.pu_start AND last_day(g.activity_month) <= w.pu_end) AS month_fully_observed,
    -- whole cohort month inside the first-purchase window?
    (g.cohort_month >= w.fp_start AND last_day(g.cohort_month) <= w.fp_end)     AS cohort_month_complete,
    -- October 2020: purchases/day fall ~48% vs September for every cohort at once
    -- (a calendar-month effect, not ageing); flagged so the age curve can exclude it
    (g.activity_month = DATE '2020-10-01')                                     AS is_october_2020,
    count(a.user_id)                                                            AS retained_any_line,
    count(a.user_id) FILTER (WHERE a.bought_same_line)                          AS retained_same_line,
    count(a.user_id) / g.cohort_users                                           AS retention_any_line,
    count(a.user_id) FILTER (WHERE a.bought_same_line) / g.cohort_users         AS retention_same_line
FROM grid g
CROSS JOIN windows w
LEFT JOIN user_month_activity a
  ON a.cohort_product_line = g.cohort_product_line
 AND a.cohort_month        = g.cohort_month
 AND a.activity_month      = g.activity_month
GROUP BY g.cohort_product_line, g.cohort_month, g.cohort_users, g.month_number, g.activity_month,
         w.pu_start, w.pu_end, w.fp_start, w.fp_end;

-- 7. Pooled retention curve per product line: users-weighted across cohorts,
--    fully observed cells only (the set of contributing cohorts shrinks as k grows)
CREATE OR REPLACE TEMP TABLE retention_pooled AS
SELECT
    cohort_product_line,
    month_number,
    count(*)                                       AS cohorts_contributing,
    sum(cohort_users)                              AS users_at_risk,
    sum(retained_any_line)                         AS retained_any_line,
    sum(retained_same_line)                        AS retained_same_line,
    sum(retained_any_line)  / sum(cohort_users)    AS retention_any_line,
    sum(retained_same_line) / sum(cohort_users)    AS retention_same_line
FROM retention_cells
WHERE month_fully_observed
GROUP BY ALL;

-- 8. Same pooled curve without October cells: the age curve used for the headline numbers.
--    (An October drop that hits every cohort at once would otherwise read as ageing,
--     because month 7 is only observed in October and month 6 half in October.)
CREATE OR REPLACE TEMP TABLE retention_pooled_excl_oct AS
SELECT
    cohort_product_line,
    month_number,
    count(*)                                       AS cohorts_contributing,
    sum(cohort_users)                              AS users_at_risk,
    sum(retained_any_line)                         AS retained_any_line,
    sum(retained_same_line)                        AS retained_same_line,
    sum(retained_any_line)  / sum(cohort_users)    AS retention_any_line,
    sum(retained_same_line) / sum(cohort_users)    AS retention_same_line
FROM retention_cells
WHERE month_fully_observed AND NOT is_october_2020
GROUP BY ALL;

-- 9. Results
SELECT * FROM retention_cells            ORDER BY cohort_product_line, cohort_month, month_number;
SELECT * FROM retention_pooled           ORDER BY cohort_product_line, month_number;
SELECT * FROM retention_pooled_excl_oct  ORDER BY cohort_product_line, month_number;
