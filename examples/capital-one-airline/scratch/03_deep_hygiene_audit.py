import duckdb
from pathlib import Path

DATA_DIR = Path("scratch/data")
OUT_PATH = Path("scratch/03_deep_hygiene_audit.txt")

con = duckdb.connect(":memory:")
con.execute(f"CREATE VIEW airports_raw AS SELECT * FROM read_csv('{DATA_DIR}/Airport_Codes.csv', all_varchar=true, header=true)")
con.execute(f"CREATE VIEW flights_raw AS SELECT * FROM read_csv('{DATA_DIR}/Flights.csv', all_varchar=true, header=true)")
con.execute(f"CREATE VIEW tickets_raw AS SELECT * FROM read_csv('{DATA_DIR}/Tickets.csv', all_varchar=true, header=true)")

lines = []
def log(s=""):
    lines.append(str(s))
    print(s)

# 1. FLIGHTS: parse dates, investigate M/D/YY rows and duplicates
con.execute("""
CREATE TEMP TABLE flights_stage AS
SELECT *,
    CASE
        WHEN regexp_matches(FL_DATE, '^[0-9]{4}-[0-9]{2}-[0-9]{2}$') THEN TRY_STRPTIME(FL_DATE, '%Y-%m-%d')::DATE
        WHEN regexp_matches(FL_DATE, '^[0-9]{1,2}/[0-9]{1,2}/[0-9]{2}$') THEN TRY_STRPTIME(FL_DATE, '%m/%d/%y')::DATE
        WHEN regexp_matches(FL_DATE, '^[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}$') THEN TRY_STRPTIME(FL_DATE, '%m/%d/%Y')::DATE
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

log("=== 1. FLIGHTS: WHY WERE MAX DISTANCE/AIR_TIME NaN? CHECK LITERAL NaN/INF/LARGE ===")
log(con.execute("""
    SELECT
        COUNT(*) FILTER (WHERE isnan(dist_num)) AS dist_nan,
        COUNT(*) FILTER (WHERE isinf(dist_num)) AS dist_inf,
        MAX(dist_num) FILTER (WHERE isfinite(dist_num)) AS dist_max_finite,
        COUNT(*) FILTER (WHERE dist_num > 6000 AND isfinite(dist_num)) AS dist_gt_6000,
        COUNT(*) FILTER (WHERE isnan(airtime_num)) AS air_nan,
        COUNT(*) FILTER (WHERE isinf(airtime_num)) AS air_inf,
        MAX(airtime_num) FILTER (WHERE isfinite(airtime_num)) AS air_max_finite,
        COUNT(*) FILTER (WHERE airtime_num > 1000 AND isfinite(airtime_num)) AS air_gt_1000
    FROM flights_stage
""").fetchdf().to_string(index=False))

log("Raw strings where dist_num is NaN/Inf or > 6000:")
log(con.execute("""
    SELECT DISTANCE, COUNT(*) AS n
    FROM flights_stage
    WHERE isnan(dist_num) OR isinf(dist_num) OR dist_num > 6000 OR dist_num <= 0
    GROUP BY 1 ORDER BY n DESC LIMIT 25
""").fetchdf().to_string(index=False))

log("Raw strings where airtime_num is NaN/Inf or > 1000 or <= 0:")
log(con.execute("""
    SELECT AIR_TIME, COUNT(*) AS n
    FROM flights_stage
    WHERE isnan(airtime_num) OR isinf(airtime_num) OR airtime_num > 1000 OR airtime_num <= 0
    GROUP BY 1 ORDER BY n DESC LIMIT 25
""").fetchdf().to_string(index=False))

log("\n=== 2. FLIGHTS: SLASH DATES VS DUPLICATES ===")
log(con.execute("""
    WITH k AS (
        SELECT parsed_date, OP_CARRIER, OP_CARRIER_FL_NUM, ORIGIN, DESTINATION,
               COUNT(*) AS n_rows,
               COUNT(*) FILTER (WHERE date_fmt = 'ISO') AS n_iso,
               COUNT(*) FILTER (WHERE date_fmt = 'SLASH') AS n_slash,
               COUNT(DISTINCT TAIL_NUM) AS n_tail,
               COUNT(DISTINCT DEP_DELAY) AS n_depd,
               COUNT(DISTINCT ARR_DELAY) AS n_arrd,
               COUNT(DISTINCT DISTANCE) AS n_dist,
               COUNT(DISTINCT OCCUPANCY_RATE) AS n_occ,
               COUNT(DISTINCT CANCELLED) AS n_canc
        FROM flights_stage
        GROUP BY 1, 2, 3, 4, 5
    )
    SELECT
        n_rows, n_iso, n_slash,
        COUNT(*) AS n_groups,
        SUM(n_rows) AS total_rows,
        COUNT(*) FILTER (WHERE n_tail <= 1 AND n_depd <= 1 AND n_arrd <= 1 AND n_dist <= 1 AND n_occ <= 1 AND n_canc <= 1) AS identical_payload
    FROM k
    WHERE n_rows > 1 OR n_slash > 0
    GROUP BY 1, 2, 3
    ORDER BY total_rows DESC
""").fetchdf().to_string(index=False))

log("Check rows where n_rows > 1 and payload differs:")
log(con.execute("""
    WITH k AS (
        SELECT parsed_date, OP_CARRIER, OP_CARRIER_FL_NUM, ORIGIN, DESTINATION,
               COUNT(*) AS n_rows,
               COUNT(DISTINCT COALESCE(TAIL_NUM,'_')) AS n_tail,
               COUNT(DISTINCT COALESCE(DEP_DELAY,'_')) AS n_depd,
               COUNT(DISTINCT COALESCE(ARR_DELAY,'_')) AS n_arrd,
               COUNT(DISTINCT COALESCE(DISTANCE,'_')) AS n_dist,
               COUNT(DISTINCT COALESCE(AIR_TIME,'_')) AS n_air,
               COUNT(DISTINCT COALESCE(OCCUPANCY_RATE,'_')) AS n_occ,
               COUNT(DISTINCT COALESCE(CANCELLED,'_')) AS n_canc
        FROM flights_stage
        GROUP BY 1, 2, 3, 4, 5
        HAVING COUNT(*) > 1
    )
    SELECT
        COUNT(*) AS dup_groups,
        SUM(n_rows - 1) AS excess_rows,
        COUNT(*) FILTER (WHERE n_tail > 1) AS diff_tail,
        COUNT(*) FILTER (WHERE n_depd > 1) AS diff_depd,
        COUNT(*) FILTER (WHERE n_arrd > 1) AS diff_arrd,
        COUNT(*) FILTER (WHERE n_dist > 1) AS diff_dist,
        COUNT(*) FILTER (WHERE n_air > 1) AS diff_air,
        COUNT(*) FILTER (WHERE n_occ > 1) AS diff_occ,
        COUNT(*) FILTER (WHERE n_canc > 1) AS diff_canc
    FROM k
""").fetchdf().to_string(index=False))

log("Inspect 10 sample non-identical natural-key duplicate groups:")
log(con.execute("""
    WITH dupk AS (
        SELECT parsed_date, OP_CARRIER, OP_CARRIER_FL_NUM, ORIGIN, DESTINATION
        FROM flights_stage
        GROUP BY 1, 2, 3, 4, 5
        HAVING COUNT(*) > 1 AND (
            COUNT(DISTINCT COALESCE(DEP_DELAY,'_')) > 1 OR
            COUNT(DISTINCT COALESCE(OCCUPANCY_RATE,'_')) > 1 OR
            COUNT(DISTINCT COALESCE(DISTANCE,'_')) > 1 OR
            COUNT(DISTINCT COALESCE(TAIL_NUM,'_')) > 1
        )
        LIMIT 8
    )
    SELECT f.FL_DATE, f.OP_CARRIER, f.TAIL_NUM, f.OP_CARRIER_FL_NUM, f.ORIGIN, f.DESTINATION,
           f.DEP_DELAY, f.ARR_DELAY, f.CANCELLED, f.DISTANCE, f.OCCUPANCY_RATE
    FROM flights_stage f
    JOIN dupk d USING (parsed_date, OP_CARRIER, OP_CARRIER_FL_NUM, ORIGIN, DESTINATION)
    ORDER BY f.parsed_date, f.OP_CARRIER, f.OP_CARRIER_FL_NUM, f.FL_DATE
""").fetchdf().to_string(index=False))

log("Check where all corrupted rows (SLASH dates, **** distance, $$$ airtime, non-num fl_num, negative dist/airtime, null occ) live (row order / overlap):")
log(con.execute("""
    SELECT
        date_fmt,
        COUNT(*) AS n,
        COUNT(*) FILTER (WHERE dist_num IS NULL OR NOT isfinite(dist_num) OR dist_num <= 0) AS bad_dist,
        COUNT(*) FILTER (WHERE airtime_num IS NULL OR NOT isfinite(airtime_num) OR airtime_num <= 0) AS bad_air,
        COUNT(*) FILTER (WHERE occ_num IS NULL) AS null_occ,
        COUNT(*) FILTER (WHERE TRY_CAST(OP_CARRIER_FL_NUM AS DOUBLE) IS NULL) AS bad_flnum,
        COUNT(*) FILTER (WHERE ORIGIN = DESTINATION) AS self_loop,
        COUNT(*) FILTER (WHERE cancelled_num = 1) AS cancelled
    FROM flights_stage
    GROUP BY 1
""").fetchdf().to_string(index=False))

log("\n=== 3. FLIGHTS: NON-CANCELED NULLS & ANOMALIES ===")
log(con.execute("""
    SELECT
        COUNT(*) AS n_non_canc,
        COUNT(*) FILTER (WHERE dep_delay_num IS NULL) AS null_dep_delay,
        COUNT(*) FILTER (WHERE arr_delay_num IS NULL) AS null_arr_delay,
        COUNT(*) FILTER (WHERE airtime_num IS NULL) AS null_airtime,
        COUNT(*) FILTER (WHERE dist_num IS NULL OR NOT isfinite(dist_num) OR dist_num <= 0) AS bad_dist,
        COUNT(*) FILTER (WHERE occ_num IS NULL) AS null_occ,
        COUNT(*) FILTER (WHERE ORIGIN = DESTINATION) AS self_loop
    FROM flights_stage
    WHERE cancelled_num = 0
""").fetchdf().to_string(index=False))

log("Check whether DISTANCE is constant per (ORIGIN, DESTINATION) on clean finite positive rows:")
log(con.execute("""
    WITH d AS (
        SELECT ORIGIN, DESTINATION, COUNT(DISTINCT dist_num) AS n_dist, MIN(dist_num) AS min_d, MAX(dist_num) AS max_d, COUNT(*) AS n_rows
        FROM flights_stage
        WHERE isfinite(dist_num) AND dist_num > 0
        GROUP BY 1, 2
    )
    SELECT
        COUNT(*) AS total_od_pairs,
        COUNT(*) FILTER (WHERE n_dist = 1) AS exact_single_dist,
        COUNT(*) FILTER (WHERE n_dist > 1) AS multi_dist,
        MAX(max_d - min_d) AS max_diff
    FROM d
""").fetchdf().to_string(index=False))

log("Show any OD pairs with >1 positive finite distance:")
log(con.execute("""
    SELECT ORIGIN, DESTINATION, COUNT(DISTINCT dist_num) AS n_dist, MIN(dist_num) AS min_d, MAX(dist_num) AS max_d, COUNT(*) AS n_rows
    FROM flights_stage
    WHERE isfinite(dist_num) AND dist_num > 0
    GROUP BY 1, 2 HAVING COUNT(DISTINCT dist_num) > 1
    ORDER BY (max_d - min_d) DESC LIMIT 15
""").fetchdf().to_string(index=False))

log("\n=== 4. FLIGHTS: AIRPORT JOIN COVERAGE ===")
log(con.execute("""
    WITH ap_all AS (
        SELECT IATA_CODE,
               STRING_AGG(DISTINCT COALESCE(ISO_COUNTRY,'?') || ':' || COALESCE(TYPE,'?'), ', ') AS ap_types
        FROM airports_raw
        WHERE IATA_CODE IS NOT NULL AND TRIM(IATA_CODE) != ''
        GROUP BY 1
    ),
    fl_codes AS (
        SELECT ORIGIN AS code, COUNT(*) AS n_fl FROM flights_stage WHERE cancelled_num = 0 GROUP BY 1
        UNION ALL
        SELECT DESTINATION AS code, COUNT(*) AS n_fl FROM flights_stage WHERE cancelled_num = 0 GROUP BY 1
    ),
    fl_agg AS (
        SELECT code, SUM(n_fl) AS n_touch FROM fl_codes GROUP BY 1
    )
    SELECT
        COALESCE(a.ap_types, 'UNMATCHED') AS ap_type,
        COUNT(*) AS n_airports,
        SUM(f.n_touch) AS flight_touches,
        STRING_AGG(f.code, ',' ORDER BY f.n_touch DESC)[:80] AS sample_codes
    FROM fl_agg f
    LEFT JOIN ap_all a ON f.code = a.IATA_CODE
    GROUP BY 1
    ORDER BY flight_touches DESC
""").fetchdf().to_string(index=False))

log("\n=== 5. FLIGHTS: OCCUPANCY_RATE DISTRIBUTION CHECK ===")
log(con.execute("""
    SELECT
        ROUND(AVG(occ_num), 5) AS mean_occ,
        ROUND(STDDEV(occ_num), 5) AS sd_occ,
        ROUND(QUANTILE_CONT(occ_num, 0.25), 5) AS q25,
        ROUND(QUANTILE_CONT(occ_num, 0.50), 5) AS q50,
        ROUND(QUANTILE_CONT(occ_num, 0.75), 5) AS q75
    FROM flights_stage WHERE cancelled_num = 0 AND occ_num IS NOT NULL
""").fetchdf().to_string(index=False))

log("Occupancy rate by month and by top 10 busiest OD pairs (is it uniform random ~0.65 everywhere?):")
log(con.execute("""
    SELECT strftime(parsed_date, '%Y-%m') AS ym, COUNT(*) AS n, ROUND(AVG(occ_num), 5) AS mean_occ, ROUND(STDDEV(occ_num), 5) AS sd_occ
    FROM flights_stage WHERE cancelled_num = 0 AND occ_num IS NOT NULL
    GROUP BY 1 ORDER BY 1
""").fetchdf().to_string(index=False))

log(con.execute("""
    SELECT LEAST(ORIGIN, DESTINATION) || '-' || GREATEST(ORIGIN, DESTINATION) AS route,
           COUNT(*) AS n_legs, ROUND(AVG(occ_num), 5) AS mean_occ, ROUND(STDDEV(occ_num), 5) AS sd_occ
    FROM flights_stage WHERE cancelled_num = 0 AND occ_num IS NOT NULL
    GROUP BY 1 ORDER BY n_legs DESC LIMIT 10
""").fetchdf().to_string(index=False))

log("\n=== 6. TICKETS: DEEP HYGIENE (ROUNDTRIP=1.0) ===")
con.execute("""
CREATE TEMP TABLE tickets_rt AS
SELECT *,
    TRY_CAST(PASSENGERS AS DOUBLE) AS pax_num,
    TRY_CAST(REPLACE(REPLACE(TRIM(ITIN_FARE), '$', ''), ' ', '') AS DOUBLE) AS fare_clean,
    TRY_CAST(ITIN_FARE AS DOUBLE) AS fare_raw_num
FROM tickets_raw
WHERE ROUNDTRIP = '1.0'
""")

log("All non-numeric raw ITIN_FARE strings in ROUNDTRIP=1.0:")
log(con.execute("""
    SELECT ITIN_FARE, fare_clean, COUNT(*) AS n
    FROM tickets_rt
    WHERE ITIN_FARE IS NOT NULL AND fare_raw_num IS NULL
    GROUP BY 1, 2 ORDER BY n DESC LIMIT 30
""").fetchdf().to_string(index=False))

log("Summary of ROUNDTRIP=1.0 tickets (nulls, duplicates, ITIN_ID):")
log(con.execute("""
    SELECT
        COUNT(*) AS total_rt_rows,
        COUNT(*) - (SELECT COUNT(*) FROM (SELECT DISTINCT * FROM tickets_rt)) AS exact_dups,
        COUNT(DISTINCT ITIN_ID) AS dist_itin_id,
        COUNT(*) FILTER (WHERE pax_num IS NULL) AS null_pax,
        COUNT(*) FILTER (WHERE fare_clean IS NULL) AS null_fare_after_clean,
        COUNT(*) FILTER (WHERE fare_clean = 0) AS zero_fare,
        COUNT(*) FILTER (WHERE fare_clean < 0) AS neg_fare,
        COUNT(*) FILTER (WHERE fare_clean > 0 AND fare_clean < 50) AS fare_1_to_49,
        COUNT(*) FILTER (WHERE fare_clean >= 50 AND fare_clean <= 2000) AS fare_50_to_2000,
        COUNT(*) FILTER (WHERE fare_clean > 2000 AND fare_clean <= 5000) AS fare_2001_to_5000,
        COUNT(*) FILTER (WHERE fare_clean > 5000 AND fare_clean <= 10000) AS fare_5001_to_10000,
        COUNT(*) FILTER (WHERE fare_clean > 10000) AS fare_gt_10000
    FROM tickets_rt
""").fetchdf().to_string(index=False))

log("Inspect duplicate ITIN_IDs in ROUNDTRIP=1.0 where exact rows differ:")
log(con.execute("""
    WITH uniq AS (SELECT DISTINCT * FROM tickets_rt),
    d AS (SELECT ITIN_ID FROM uniq GROUP BY 1 HAVING COUNT(*) > 1)
    SELECT
        (SELECT COUNT(*) FROM d) AS dup_itin_after_exact_dedup,
        (SELECT COUNT(*) FROM uniq WHERE ITIN_ID IN (SELECT ITIN_ID FROM d)) AS rows_in_those_itins
""").fetchdf().to_string(index=False))

log("Sample of ITIN_IDs with >1 distinct row in ROUNDTRIP=1.0:")
log(con.execute("""
    WITH uniq AS (SELECT DISTINCT * FROM tickets_rt),
    d AS (SELECT ITIN_ID FROM uniq GROUP BY 1 HAVING COUNT(*) > 1 LIMIT 8)
    SELECT ITIN_ID, ORIGIN, DESTINATION, REPORTING_CARRIER, PASSENGERS, ITIN_FARE
    FROM uniq WHERE ITIN_ID IN (SELECT ITIN_ID FROM d)
    ORDER BY ITIN_ID, ORIGIN, DESTINATION
""").fetchdf().to_string(index=False))

log("Inspect ITIN_FARE extreme tail (top 25 highest fares in ROUNDTRIP=1.0 after exact dedup):")
log(con.execute("""
    WITH uniq AS (SELECT DISTINCT * FROM tickets_rt)
    SELECT ORIGIN, DESTINATION, REPORTING_CARRIER, pax_num, fare_clean, ITIN_FARE
    FROM uniq
    WHERE fare_clean IS NOT NULL
    ORDER BY fare_clean DESC
    LIMIT 25
""").fetchdf().to_string(index=False))

log("ITIN_FARE percentiles (exact-deduped ROUNDTRIP=1.0, fare_clean IS NOT NULL):")
log(con.execute("""
    WITH uniq AS (SELECT DISTINCT * FROM tickets_rt WHERE fare_clean IS NOT NULL)
    SELECT
        COUNT(*) AS n_rows,
        SUM(COALESCE(pax_num, 0)) AS sum_pax,
        ROUND(AVG(fare_clean), 2) AS unwt_mean,
        ROUND(SUM(fare_clean * pax_num) / SUM(pax_num), 2) AS pax_wt_mean,
        QUANTILE_CONT(fare_clean, 0.01) AS p01,
        QUANTILE_CONT(fare_clean, 0.05) AS p05,
        QUANTILE_CONT(fare_clean, 0.25) AS p25,
        QUANTILE_CONT(fare_clean, 0.50) AS p50,
        QUANTILE_CONT(fare_clean, 0.75) AS p75,
        QUANTILE_CONT(fare_clean, 0.95) AS p95,
        QUANTILE_CONT(fare_clean, 0.99) AS p99,
        QUANTILE_CONT(fare_clean, 0.999) AS p999,
        MAX(fare_clean) AS max_fare
    FROM uniq
""").fetchdf().to_string(index=False))

log("Check if ITIN_FARE > 10000 rows are concentrated in specific routes or specific pattern (e.g. multiplied by 100):")
log(con.execute("""
    WITH uniq AS (SELECT DISTINCT * FROM tickets_rt WHERE fare_clean IS NOT NULL)
    SELECT
        CASE
            WHEN fare_clean = 0 THEN '0'
            WHEN fare_clean < 50 THEN '1-49'
            WHEN fare_clean < 200 THEN '50-199'
            WHEN fare_clean < 500 THEN '200-499'
            WHEN fare_clean < 1000 THEN '500-999'
            WHEN fare_clean < 2000 THEN '1000-1999'
            WHEN fare_clean < 5000 THEN '2000-4999'
            WHEN fare_clean < 10000 THEN '5000-9999'
            ELSE '10000+'
        END AS bucket,
        COUNT(*) AS n_rows,
        SUM(COALESCE(pax_num, 0)) AS sum_pax,
        ROUND(AVG(fare_clean), 2) AS mean_fare,
        COUNT(*) FILTER (WHERE fare_clean % 100 = 0) AS mult_of_100
    FROM uniq
    GROUP BY 1
    ORDER BY MIN(fare_clean)
""").fetchdf().to_string(index=False))

OUT_PATH.write_text("\n".join(lines))
print(f"\nSaved deep hygiene audit to {OUT_PATH}")
