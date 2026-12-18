import duckdb
from pathlib import Path

DATA_DIR = Path("scratch/data")
OUT_PATH = Path("scratch/04_verify_anomalies.txt")

con = duckdb.connect(":memory:")
con.execute(f"CREATE VIEW airports_raw AS SELECT * FROM read_csv('{DATA_DIR}/Airport_Codes.csv', all_varchar=true, header=true)")
con.execute(f"CREATE VIEW flights_raw AS SELECT ROW_NUMBER() OVER () AS rn, * FROM read_csv('{DATA_DIR}/Flights.csv', all_varchar=true, header=true)")
con.execute(f"CREATE VIEW tickets_raw AS SELECT ROW_NUMBER() OVER () AS rn, * FROM read_csv('{DATA_DIR}/Tickets.csv', all_varchar=true, header=true)")

lines = []
def log(s=""):
    lines.append(str(s))
    print(s)

con.execute("""
CREATE TEMP TABLE flights_s AS
SELECT *,
    CASE
        WHEN regexp_matches(FL_DATE, '^[0-9]{4}-[0-9]{2}-[0-9]{2}$') THEN TRY_STRPTIME(FL_DATE, '%Y-%m-%d')::DATE
        WHEN regexp_matches(FL_DATE, '^[0-9]{1,2}/[0-9]{1,2}/[0-9]{2}$') THEN TRY_STRPTIME(FL_DATE, '%m/%d/%y')::DATE
        ELSE NULL
    END AS parsed_date,
    CASE WHEN regexp_matches(FL_DATE, '^[0-9]{4}-[0-9]{2}-[0-9]{2}$') THEN 'ISO' ELSE 'SLASH' END AS date_fmt,
    TRY_CAST(DISTANCE AS DOUBLE) AS dist_num,
    TRY_CAST(AIR_TIME AS DOUBLE) AS airtime_num,
    TRY_CAST(DEP_DELAY AS DOUBLE) AS dep_delay_num,
    TRY_CAST(ARR_DELAY AS DOUBLE) AS arr_delay_num,
    TRY_CAST(OCCUPANCY_RATE AS DOUBLE) AS occ_num,
    TRY_CAST(CANCELLED AS DOUBLE) AS cancelled_num
FROM flights_raw
""")

log("=== 1. FLIGHTS: ROW NUMBER RANGES OF ISO VS SLASH ===")
log(con.execute("""
    SELECT date_fmt, COUNT(*) AS n, MIN(rn) AS min_rn, MAX(rn) AS max_rn
    FROM flights_s GROUP BY 1 ORDER BY min_rn
""").fetchdf().to_string(index=False))

log("\n=== 2. FLIGHTS: CHECK THOSE 22 SLASH GROUPS THAT DIDN'T MATCH ISO ON 5-COL KEY ===")
log(con.execute("""
    WITH slash_distinct AS (
        SELECT DISTINCT parsed_date, FL_DATE, OP_CARRIER, TAIL_NUM, OP_CARRIER_FL_NUM, ORIGIN, DESTINATION, DEP_DELAY, ARR_DELAY, CANCELLED, DISTANCE, AIR_TIME, OCCUPANCY_RATE
        FROM flights_s WHERE date_fmt = 'SLASH'
    ),
    unmatched AS (
        SELECT s.*
        FROM slash_distinct s
        LEFT JOIN (
            SELECT DISTINCT parsed_date, OP_CARRIER, OP_CARRIER_FL_NUM, ORIGIN, DESTINATION
            FROM flights_s WHERE date_fmt = 'ISO'
        ) i USING (parsed_date, OP_CARRIER, OP_CARRIER_FL_NUM, ORIGIN, DESTINATION)
        WHERE i.parsed_date IS NULL
    )
    SELECT u.FL_DATE, u.OP_CARRIER, u.TAIL_NUM, u.OP_CARRIER_FL_NUM, u.ORIGIN, u.DESTINATION, u.DEP_DELAY, u.ARR_DELAY, u.DISTANCE,
           (SELECT COUNT(*) FROM flights_s f WHERE f.date_fmt = 'ISO' AND f.parsed_date = u.parsed_date AND f.OP_CARRIER = u.OP_CARRIER AND COALESCE(f.TAIL_NUM,'') = COALESCE(u.TAIL_NUM,'') AND COALESCE(f.DEP_DELAY,'') = COALESCE(u.DEP_DELAY,'') AND COALESCE(f.ARR_DELAY,'') = COALESCE(u.ARR_DELAY,'')) AS iso_match_by_tail_delay
    FROM unmatched u
    ORDER BY u.parsed_date, u.OP_CARRIER, u.TAIL_NUM
""").fetchdf().to_string(index=False))

log("\n=== 3. FLIGHTS: CHECK ISO ROWS ALONE FOR ANY DUPLICATES OR CORRUPTIONS ===")
log(con.execute("""
    WITH iso AS (SELECT * FROM flights_s WHERE date_fmt = 'ISO')
    SELECT
        COUNT(*) AS total_iso,
        COUNT(*) - (SELECT COUNT(*) FROM (SELECT DISTINCT parsed_date, OP_CARRIER, TAIL_NUM, OP_CARRIER_FL_NUM, ORIGIN, DESTINATION FROM iso)) AS dup_6col,
        COUNT(*) - (SELECT COUNT(*) FROM (SELECT DISTINCT parsed_date, OP_CARRIER, OP_CARRIER_FL_NUM, ORIGIN, DESTINATION FROM iso)) AS dup_5col,
        COUNT(*) FILTER (WHERE dist_num IS NULL OR NOT isfinite(dist_num) OR dist_num <= 0 OR dist_num > 6000) AS bad_dist,
        COUNT(*) FILTER (WHERE occ_num IS NULL OR occ_num < 0 OR occ_num > 1) AS bad_occ,
        COUNT(*) FILTER (WHERE ORIGIN = DESTINATION) AS self_loop,
        COUNT(*) FILTER (WHERE cancelled_num = 0 AND dep_delay_num IS NULL) AS noncanc_null_dep,
        COUNT(*) FILTER (WHERE cancelled_num = 0 AND arr_delay_num IS NULL) AS noncanc_null_arr,
        COUNT(*) FILTER (WHERE cancelled_num = 0 AND airtime_num IS NULL) AS noncanc_null_air,
        COUNT(*) FILTER (WHERE cancelled_num = 0 AND airtime_num <= 0) AS noncanc_neg_air,
        COUNT(*) FILTER (WHERE cancelled_num = 0 AND airtime_num > 1000) AS noncanc_huge_air
    FROM iso
""").fetchdf().to_string(index=False))

log("Check multi-distance OD pairs within ISO rows ONLY:")
log(con.execute("""
    WITH iso AS (SELECT * FROM flights_s WHERE date_fmt = 'ISO'),
    d AS (
        SELECT ORIGIN, DESTINATION, COUNT(DISTINCT dist_num) AS n_dist, MIN(dist_num) AS min_d, MAX(dist_num) AS max_d, COUNT(*) AS n_rows
        FROM iso GROUP BY 1, 2
    )
    SELECT COUNT(*) AS total_od, COUNT(*) FILTER (WHERE n_dist > 1) AS multi_dist, MAX(max_d - min_d) AS max_diff
    FROM d
""").fetchdf().to_string(index=False))

log("Check non-canceled ISO rows with ARR_DELAY IS NULL (likely diverted flights):")
log(con.execute("""
    SELECT
        COUNT(*) AS n,
        COUNT(*) FILTER (WHERE dep_delay_num IS NOT NULL) AS has_dep_delay,
        COUNT(*) FILTER (WHERE airtime_num IS NOT NULL) AS has_airtime,
        ROUND(AVG(dep_delay_num), 2) AS avg_dep_delay,
        COUNT(*) FILTER (WHERE dep_delay_num > 15) AS dep_gt_15
    FROM flights_s
    WHERE date_fmt = 'ISO' AND cancelled_num = 0 AND arr_delay_num IS NULL
""").fetchdf().to_string(index=False))

log("Check the 1 ISO row with airtime > 1000:")
log(con.execute("""
    SELECT FL_DATE, OP_CARRIER, OP_CARRIER_FL_NUM, ORIGIN, DESTINATION, DEP_DELAY, ARR_DELAY, AIR_TIME, DISTANCE, OCCUPANCY_RATE
    FROM flights_s
    WHERE date_fmt = 'ISO' AND cancelled_num = 0 AND airtime_num > 1000
""").fetchdf().to_string(index=False))

log("\n=== 4. FLIGHTS: OCCUPANCY_RATE ANOVA / ROUTE-LEVEL SIGNAL TEST (ISO NON-CANCELED US MED/LARGE) ===")
con.execute("""
CREATE TEMP TABLE us_ap AS
SELECT IATA_CODE, TYPE, NAME, MUNICIPALITY, ISO_COUNTRY
FROM airports_raw
WHERE ISO_COUNTRY = 'US' AND TYPE IN ('medium_airport', 'large_airport')
  AND IATA_CODE IS NOT NULL AND TRIM(IATA_CODE) != ''
""")
log(con.execute("""
    WITH fl AS (
        SELECT LEAST(f.ORIGIN, f.DESTINATION) || '-' || GREATEST(f.ORIGIN, f.DESTINATION) AS route,
               f.occ_num
        FROM flights_s f
        JOIN us_ap a1 ON f.ORIGIN = a1.IATA_CODE
        JOIN us_ap a2 ON f.DESTINATION = a2.IATA_CODE
        WHERE f.date_fmt = 'ISO' AND f.cancelled_num = 0
    ),
    g AS (
        SELECT AVG(occ_num) AS grand_mean, COUNT(*) AS N, COUNT(DISTINCT route) AS K FROM fl
    ),
    r AS (
        SELECT route, COUNT(*) AS n_r, AVG(occ_num) AS mean_r, VAR_SAMP(occ_num) AS var_r
        FROM fl GROUP BY 1
    ),
    anova AS (
        SELECT
            SUM(r.n_r * POWER(r.mean_r - g.grand_mean, 2)) / (g.K - 1) AS ms_between,
            SUM((r.n_r - 1) * COALESCE(r.var_r, 0)) / (g.N - g.K) AS ms_within,
            g.N, g.K, g.grand_mean
        FROM r CROSS JOIN g
        GROUP BY g.N, g.K, g.grand_mean
    )
    SELECT N, K, ROUND(grand_mean, 5) AS grand_mean,
           ROUND(ms_between, 6) AS ms_between,
           ROUND(ms_within, 6) AS ms_within,
           ROUND(ms_between / ms_within, 4) AS f_stat
    FROM anova
""").fetchdf().to_string(index=False))

log("\n=== 5. TICKETS: ROW NUMBER POSITION OF EXACT DUPLICATES ===")
log(con.execute("""
    WITH ranked AS (
        SELECT rn, ITIN_ID, YEAR, QUARTER, ORIGIN, DESTINATION, ROUNDTRIP, REPORTING_CARRIER, PASSENGERS, ITIN_FARE,
               ROW_NUMBER() OVER (PARTITION BY ITIN_ID, YEAR, QUARTER, ORIGIN, DESTINATION, ROUNDTRIP, REPORTING_CARRIER, PASSENGERS, ITIN_FARE ORDER BY rn) AS dup_idx
        FROM tickets_raw
    )
    SELECT
        dup_idx,
        COUNT(*) AS n_rows,
        MIN(rn) AS min_rn,
        MAX(rn) AS max_rn
    FROM ranked
    GROUP BY 1 ORDER BY 1
""").fetchdf().to_string(index=False))

log("\n=== 6. TICKETS: HISTOGRAM OF LOW FARES ($0-$50) AND HIGH FARES (>$2000) IN DEDUPED ROUNDTRIP=1.0 ===")
con.execute("""
CREATE TEMP TABLE tickets_rt_dedup AS
SELECT DISTINCT
    ITIN_ID, YEAR, QUARTER, ORIGIN, ORIGIN_COUNTRY, ORIGIN_STATE_ABR, ORIGIN_STATE_NM,
    ROUNDTRIP, REPORTING_CARRIER, DESTINATION,
    TRY_CAST(PASSENGERS AS DOUBLE) AS pax_num,
    TRY_CAST(REPLACE(REPLACE(TRIM(ITIN_FARE), '$', ''), ' ', '') AS DOUBLE) AS fare_clean
FROM tickets_raw
WHERE ROUNDTRIP = '1.0'
""")

log("Top 20 exact fare values in $0-$50 (deduped ROUNDTRIP=1.0):")
log(con.execute("""
    SELECT fare_clean, COUNT(*) AS n_rows, SUM(COALESCE(pax_num, 0)) AS sum_pax
    FROM tickets_rt_dedup
    WHERE fare_clean >= 0 AND fare_clean <= 50
    GROUP BY 1 ORDER BY n_rows DESC LIMIT 20
""").fetchdf().to_string(index=False))

log("Compare PASSENGERS distribution across fare buckets (why unwt_mean != pax_wt_mean):")
log(con.execute("""
    SELECT
        CASE
            WHEN fare_clean = 0 THEN '0'
            WHEN fare_clean <= 25 THEN '1-25 (award/fee)'
            WHEN fare_clean < 50 THEN '26-49'
            WHEN fare_clean < 200 THEN '50-199'
            WHEN fare_clean < 500 THEN '200-499'
            WHEN fare_clean < 1000 THEN '500-999'
            WHEN fare_clean < 2000 THEN '1000-1999'
            WHEN fare_clean < 5000 THEN '2000-4999'
            ELSE '5000+'
        END AS bucket,
        COUNT(*) AS n_rows,
        ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS pct_rows,
        SUM(COALESCE(pax_num, 0)) AS sum_pax,
        ROUND(100.0 * SUM(COALESCE(pax_num, 0)) / SUM(SUM(COALESCE(pax_num, 0))) OVER (), 2) AS pct_pax,
        ROUND(AVG(pax_num), 2) AS avg_pax_per_row,
        ROUND(AVG(fare_clean), 2) AS unwt_mean_fare
    FROM tickets_rt_dedup
    WHERE fare_clean IS NOT NULL
    GROUP BY 1
    ORDER BY MIN(fare_clean)
""").fetchdf().to_string(index=False))

log("Check US territories (PR, VI, GU, MP, AS) in Tickets:")
log(con.execute("""
    SELECT ORIGIN_STATE_ABR, ORIGIN_STATE_NM, COUNT(*) AS n_rows
    FROM tickets_rt_dedup
    WHERE ORIGIN_STATE_ABR IN ('PR', 'VI', 'TT', 'GU', 'MP', 'AS') OR ORIGIN IN ('SJU','STT','STX','BQN','PSE','GUM','SPN','PPG')
    GROUP BY 1, 2 ORDER BY n_rows DESC
""").fetchdf().to_string(index=False))

log("\n=== 7. CHECK ROUND-TRIP ROUTE DIRECTIONAL BALANCE IN FLIGHTS (ISO NON-CANCELED US MED/LARGE) ===")
log(con.execute("""
    WITH fl AS (
        SELECT f.ORIGIN, f.DESTINATION,
               LEAST(f.ORIGIN, f.DESTINATION) AS a,
               GREATEST(f.ORIGIN, f.DESTINATION) AS b
        FROM flights_s f
        JOIN us_ap a1 ON f.ORIGIN = a1.IATA_CODE
        JOIN us_ap a2 ON f.DESTINATION = a2.IATA_CODE
        WHERE f.date_fmt = 'ISO' AND f.cancelled_num = 0
    ),
    od AS (
        SELECT a || '-' || b AS route,
               COUNT(*) FILTER (WHERE ORIGIN = a) AS n_ab,
               COUNT(*) FILTER (WHERE ORIGIN = b) AS n_ba,
               COUNT(*) AS n_total
        FROM fl GROUP BY 1
    )
    SELECT
        COUNT(*) AS total_routes,
        COUNT(*) FILTER (WHERE n_ab = 0 OR n_ba = 0) AS one_way_only_routes,
        COUNT(*) FILTER (WHERE n_ab > 0 AND n_ba > 0) AS bidirectional_routes,
        SUM(n_total) AS total_legs,
        SUM(LEAST(n_ab, n_ba)) AS sum_min_pairs,
        SUM(FLOOR(n_total / 2.0)) AS sum_floor_half,
        ROUND(SUM(n_total) / 2.0, 1) AS sum_half_total,
        SUM(ABS(n_ab - n_ba)) AS sum_abs_imbalance
    FROM od
""").fetchdf().to_string(index=False))

OUT_PATH.write_text("\n".join(lines))
print(f"\nSaved to {OUT_PATH}")
