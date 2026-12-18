import duckdb
from pathlib import Path

DATA_DIR = Path("scratch/data")
OUT_PATH = Path("scratch/05_coverage_and_utilization.txt")

con = duckdb.connect(":memory:")
con.execute(f"CREATE VIEW airports_raw AS SELECT * FROM read_csv('{DATA_DIR}/Airport_Codes.csv', all_varchar=true, header=true)")
con.execute(f"CREATE VIEW flights_raw AS SELECT ROW_NUMBER() OVER () AS rn, * FROM read_csv('{DATA_DIR}/Flights.csv', all_varchar=true, header=true)")
con.execute(f"CREATE VIEW tickets_raw AS SELECT ROW_NUMBER() OVER () AS rn, * FROM read_csv('{DATA_DIR}/Tickets.csv', all_varchar=true, header=true)")

lines = []
def log(s=""):
    lines.append(str(s))
    print(s)

con.execute("""
CREATE TEMP TABLE us_ap AS
SELECT IATA_CODE, TYPE, NAME, MUNICIPALITY, ISO_COUNTRY
FROM airports_raw
WHERE ISO_COUNTRY = 'US' AND TYPE IN ('medium_airport', 'large_airport')
  AND IATA_CODE IS NOT NULL AND TRIM(IATA_CODE) != ''
""")

con.execute("""
CREATE TEMP TABLE us_plus_terr_ap AS
SELECT IATA_CODE, TYPE, NAME, MUNICIPALITY, ISO_COUNTRY
FROM airports_raw
WHERE ISO_COUNTRY IN ('US', 'PR', 'VI', 'GU', 'MP', 'AS') AND TYPE IN ('medium_airport', 'large_airport')
  AND IATA_CODE IS NOT NULL AND TRIM(IATA_CODE) != ''
""")

# Compare ISO-only vs dedup+clean across all rows in Flights
con.execute("""
CREATE TEMP TABLE flights_iso AS
SELECT
    TRY_STRPTIME(FL_DATE, '%Y-%m-%d')::DATE AS fl_date,
    OP_CARRIER, TAIL_NUM, OP_CARRIER_FL_NUM,
    ORIGIN, DESTINATION,
    TRY_CAST(DEP_DELAY AS DOUBLE) AS dep_delay,
    TRY_CAST(ARR_DELAY AS DOUBLE) AS arr_delay,
    TRY_CAST(CANCELLED AS DOUBLE) AS cancelled,
    TRY_CAST(AIR_TIME AS DOUBLE) AS air_time,
    TRY_CAST(DISTANCE AS DOUBLE) AS distance,
    TRY_CAST(OCCUPANCY_RATE AS DOUBLE) AS occupancy_rate
FROM flights_raw
WHERE regexp_matches(FL_DATE, '^[0-9]{4}-[0-9]{2}-[0-9]{2}$')
""")

con.execute("""
CREATE TEMP TABLE tickets_rt_clean AS
SELECT DISTINCT
    ITIN_ID, ORIGIN, DESTINATION, REPORTING_CARRIER,
    TRY_CAST(PASSENGERS AS DOUBLE) AS passengers,
    TRY_CAST(REPLACE(REPLACE(TRIM(ITIN_FARE), '$', ''), ' ', '') AS DOUBLE) AS itin_fare
FROM tickets_raw
WHERE ROUNDTRIP = '1.0'
""")

log("=== 1. FLIGHTS CLEAN COUNTS (US MED/LARGE vs US+TERRITORIES, NON-CANCELED) ===")
log(con.execute("""
    SELECT 'All ISO rows' AS scope, COUNT(*) AS rows, COUNT(*) FILTER (WHERE cancelled = 0) AS non_canc FROM flights_iso
    UNION ALL
    SELECT 'US med/large (both endpoints)', COUNT(*), COUNT(*) FILTER (WHERE cancelled = 0)
    FROM flights_iso f JOIN us_ap o ON f.ORIGIN = o.IATA_CODE JOIN us_ap d ON f.DESTINATION = d.IATA_CODE
    UNION ALL
    SELECT 'US+Territories med/large', COUNT(*), COUNT(*) FILTER (WHERE cancelled = 0)
    FROM flights_iso f JOIN us_plus_terr_ap o ON f.ORIGIN = o.IATA_CODE JOIN us_plus_terr_ap d ON f.DESTINATION = d.IATA_CODE
""").fetchdf().to_string(index=False))

log("\n=== 2. CHECK JOIN COVERAGE BETWEEN FLIGHTS ROUTES AND TICKETS ROUTES (US MED/LARGE) ===")
log(con.execute("""
    WITH fl_r AS (
        SELECT LEAST(f.ORIGIN, f.DESTINATION) || '-' || GREATEST(f.ORIGIN, f.DESTINATION) AS route,
               COUNT(*) AS n_legs,
               COUNT(*) FILTER (WHERE f.ORIGIN < f.DESTINATION) AS n_ab,
               COUNT(*) FILTER (WHERE f.ORIGIN > f.DESTINATION) AS n_ba
        FROM flights_iso f
        JOIN us_ap o ON f.ORIGIN = o.IATA_CODE
        JOIN us_ap d ON f.DESTINATION = d.IATA_CODE
        WHERE f.cancelled = 0
        GROUP BY 1
    ),
    tk_r AS (
        SELECT LEAST(t.ORIGIN, t.DESTINATION) || '-' || GREATEST(t.ORIGIN, t.DESTINATION) AS route,
               COUNT(*) AS n_tk_rows,
               SUM(t.passengers) AS sum_pax,
               COUNT(*) FILTER (WHERE t.itin_fare IS NOT NULL AND t.passengers IS NOT NULL) AS n_valid_tk,
               SUM(t.passengers) FILTER (WHERE t.itin_fare IS NOT NULL AND t.passengers IS NOT NULL) AS valid_pax
        FROM tickets_rt_clean t
        JOIN us_ap o ON t.ORIGIN = o.IATA_CODE
        JOIN us_ap d ON t.DESTINATION = d.IATA_CODE
        GROUP BY 1
    )
    SELECT
        COUNT(*) AS flight_routes,
        COUNT(tk.route) AS matched_in_tickets,
        COUNT(*) - COUNT(tk.route) AS unmatched_routes,
        SUM(fl.n_legs) AS total_flight_legs,
        SUM(fl.n_legs) FILTER (WHERE tk.route IS NOT NULL) AS matched_flight_legs,
        ROUND(100.0 * SUM(fl.n_legs) FILTER (WHERE tk.route IS NOT NULL) / SUM(fl.n_legs), 3) AS pct_legs_matched,
        COUNT(*) FILTER (WHERE tk.valid_pax >= 10) AS routes_with_10plus_pax,
        COUNT(*) FILTER (WHERE tk.valid_pax >= 50) AS routes_with_50plus_pax,
        COUNT(*) FILTER (WHERE tk.valid_pax >= 100) AS routes_with_100plus_pax,
        COUNT(*) FILTER (WHERE tk.valid_pax >= 200) AS routes_with_200plus_pax,
        ROUND(100.0 * SUM(fl.n_legs) FILTER (WHERE tk.valid_pax >= 50) / SUM(fl.n_legs), 2) AS pct_legs_50plus_pax,
        ROUND(100.0 * SUM(fl.n_legs) FILTER (WHERE tk.valid_pax >= 100) / SUM(fl.n_legs), 2) AS pct_legs_100plus_pax
    FROM fl_r fl
    LEFT JOIN tk_r tk USING (route)
""").fetchdf().to_string(index=False))

log("\n=== 3. TICKETS DISTRIBUTION OF ROUTE SAMPLE SIZES & FARE SYMMETRY (A->B vs B->A) ===")
log(con.execute("""
    WITH tk_dir AS (
        SELECT LEAST(ORIGIN, DESTINATION) || '-' || GREATEST(ORIGIN, DESTINATION) AS route,
               CASE WHEN ORIGIN < DESTINATION THEN 'AB' ELSE 'BA' END AS dir,
               SUM(passengers) AS pax,
               SUM(passengers * itin_fare) / SUM(passengers) AS wt_fare
        FROM tickets_rt_clean
        WHERE itin_fare IS NOT NULL AND passengers IS NOT NULL AND itin_fare <= 5000
        GROUP BY 1, 2
    ),
    piv AS (
        SELECT route,
               MAX(CASE WHEN dir='AB' THEN pax END) AS pax_ab,
               MAX(CASE WHEN dir='BA' THEN pax END) AS pax_ba,
               MAX(CASE WHEN dir='AB' THEN wt_fare END) AS fare_ab,
               MAX(CASE WHEN dir='BA' THEN wt_fare END) AS fare_ba
        FROM tk_dir GROUP BY 1
        HAVING pax_ab >= 50 AND pax_ba >= 50
    )
    SELECT
        COUNT(*) AS n_routes_50plus_both_dirs,
        ROUND(AVG(ABS(fare_ab - fare_ba)), 2) AS mean_abs_dir_diff,
        ROUND(QUANTILE_CONT(ABS(fare_ab - fare_ba), 0.50), 2) AS median_abs_dir_diff,
        ROUND(AVG(ABS(fare_ab - fare_ba) / ((fare_ab + fare_ba)/2.0)) * 100, 2) AS mean_pct_dir_diff
    FROM piv
""").fetchdf().to_string(index=False))

log("\n=== 4. TICKETS: PASSENGERS IS NULL AND MULTI-ROW ITIN_ID IMPACT ===")
log(con.execute("""
    WITH tk_us AS (
        SELECT t.*
        FROM tickets_rt_clean t
        JOIN us_ap o ON t.ORIGIN = o.IATA_CODE
        JOIN us_ap d ON t.DESTINATION = d.IATA_CODE
    )
    SELECT
        COUNT(*) AS total_us_med_lg_rt_rows,
        COUNT(*) FILTER (WHERE passengers IS NULL) AS null_pax_rows,
        COUNT(*) FILTER (WHERE itin_fare IS NULL) AS null_fare_rows,
        COUNT(*) FILTER (WHERE itin_fare = 0) AS zero_fare_rows,
        COUNT(*) FILTER (WHERE itin_fare > 0 AND itin_fare <= 25) AS fee_only_1_25_rows,
        COUNT(*) FILTER (WHERE itin_fare > 5000) AS gt_5000_rows,
        ROUND(SUM(passengers * itin_fare) FILTER (WHERE passengers IS NOT NULL AND itin_fare IS NOT NULL) /
              SUM(passengers) FILTER (WHERE passengers IS NOT NULL AND itin_fare IS NOT NULL), 2) AS wt_fare_all,
        ROUND(SUM(passengers * itin_fare) FILTER (WHERE passengers IS NOT NULL AND itin_fare IS NOT NULL AND itin_fare <= 5000) /
              SUM(passengers) FILTER (WHERE passengers IS NOT NULL AND itin_fare IS NOT NULL AND itin_fare <= 5000), 2) AS wt_fare_le5000,
        ROUND(SUM(passengers * itin_fare) FILTER (WHERE passengers IS NOT NULL AND itin_fare >= 50 AND itin_fare <= 5000) /
              SUM(passengers) FILTER (WHERE passengers IS NOT NULL AND itin_fare >= 50 AND itin_fare <= 5000), 2) AS wt_fare_50_to_5000
    FROM tk_us
""").fetchdf().to_string(index=False))

log("\n=== 5. EMPIRICAL AIRCRAFT DAILY UTILIZATION FROM TAIL_NUM IN FLIGHTS.CSV ===")
log(con.execute("""
    WITH tail_day AS (
        SELECT TAIL_NUM, fl_date,
               COUNT(*) AS legs_per_day,
               SUM(air_time) / 60.0 AS air_hours_per_day,
               SUM(distance) AS miles_per_day,
               AVG(distance) AS avg_leg_miles
        FROM flights_iso
        WHERE cancelled = 0 AND TAIL_NUM IS NOT NULL AND air_time IS NOT NULL
        GROUP BY 1, 2
    ),
    tail_qtr AS (
        SELECT TAIL_NUM,
               COUNT(DISTINCT fl_date) AS active_days_in_q1,
               SUM(legs_per_day) AS legs_in_q1,
               SUM(legs_per_day) / 2.0 AS rt_equiv_in_q1,
               AVG(legs_per_day) AS avg_legs_per_active_day,
               AVG(air_hours_per_day) AS avg_air_hrs_per_active_day,
               AVG(avg_leg_miles) AS avg_leg_miles
        FROM tail_day
        GROUP BY 1
        HAVING COUNT(DISTINCT fl_date) >= 60
    )
    SELECT
        CASE
            WHEN avg_leg_miles < 500 THEN '<500 mi'
            WHEN avg_leg_miles < 1000 THEN '500-999 mi'
            WHEN avg_leg_miles < 1500 THEN '1000-1499 mi'
            WHEN avg_leg_miles < 2000 THEN '1500-1999 mi'
            ELSE '2000+ mi'
        END AS haul_band,
        COUNT(*) AS n_tails_60plus_days,
        ROUND(QUANTILE_CONT(active_days_in_q1, 0.50), 1) AS med_active_days,
        ROUND(QUANTILE_CONT(avg_air_hrs_per_active_day, 0.50), 2) AS med_air_hrs_day,
        ROUND(QUANTILE_CONT(avg_air_hrs_per_active_day, 0.75), 2) AS p75_air_hrs_day,
        ROUND(QUANTILE_CONT(avg_legs_per_active_day, 0.50), 2) AS med_legs_day,
        ROUND(QUANTILE_CONT(rt_equiv_in_q1, 0.50), 1) AS med_rt_qtr,
        ROUND(QUANTILE_CONT(rt_equiv_in_q1, 0.75), 1) AS p75_rt_qtr
    FROM tail_qtr
    GROUP BY 1
    ORDER BY MIN(avg_leg_miles)
""").fetchdf().to_string(index=False))

log("\n=== 6. ROUTE VOLUME, DELAY, AND CARRIER DISTRIBUTIONS (NO ROUTE NAMES - FOR PRE-COMMITTING SCREENS) ===")
log(con.execute("""
    WITH fl AS (
        SELECT LEAST(f.ORIGIN, f.DESTINATION) || '-' || GREATEST(f.ORIGIN, f.DESTINATION) AS route,
               f.OP_CARRIER, f.dep_delay, f.arr_delay, f.distance, f.air_time, f.fl_date
        FROM flights_iso f
        JOIN us_ap o ON f.ORIGIN = o.IATA_CODE
        JOIN us_ap d ON f.DESTINATION = d.IATA_CODE
        WHERE f.cancelled = 0
    ),
    r AS (
        SELECT route,
               COUNT(*) / 2.0 AS rt_equiv,
               COUNT(DISTINCT OP_CARRIER) AS n_carriers,
               COUNT(DISTINCT fl_date) AS active_days,
               AVG(distance) AS avg_dist,
               AVG(air_time) AS avg_air_time,
               AVG(CASE WHEN dep_delay <= 15 AND COALESCE(arr_delay, 999) <= 15 THEN 1.0 ELSE 0.0 END) AS otp_15_rate,
               AVG(GREATEST(COALESCE(dep_delay, 0) - 15, 0) + GREATEST(COALESCE(arr_delay, 0) - 15, 0)) AS mean_billable_delay_min
        FROM fl GROUP BY 1
    )
    SELECT
        COUNT(*) AS n_routes,
        ROUND(QUANTILE_CONT(rt_equiv, 0.25), 1) AS rt_p25,
        ROUND(QUANTILE_CONT(rt_equiv, 0.50), 1) AS rt_p50,
        ROUND(QUANTILE_CONT(rt_equiv, 0.75), 1) AS rt_p75,
        ROUND(QUANTILE_CONT(rt_equiv, 0.90), 1) AS rt_p90,
        ROUND(QUANTILE_CONT(otp_15_rate, 0.25), 3) AS otp_p25,
        ROUND(QUANTILE_CONT(otp_15_rate, 0.50), 3) AS otp_p50,
        ROUND(QUANTILE_CONT(otp_15_rate, 0.75), 3) AS otp_p75,
        ROUND(QUANTILE_CONT(mean_billable_delay_min, 0.25), 2) AS bdel_p25,
        ROUND(QUANTILE_CONT(mean_billable_delay_min, 0.50), 2) AS bdel_p50,
        ROUND(QUANTILE_CONT(mean_billable_delay_min, 0.75), 2) AS bdel_p75
    FROM r
""").fetchdf().to_string(index=False))

log("\n=== 7. FLIGHTS MONTH-TO-MONTH VOLUME & DELAY VARIATION (FOR NOISE YARDSTICK) ===")
log(con.execute("""
    SELECT
        strftime(f.fl_date, '%Y-%m') AS ym,
        COUNT(DISTINCT f.fl_date) AS days,
        COUNT(*) AS legs,
        ROUND(COUNT(*) * 1.0 / COUNT(DISTINCT f.fl_date), 1) AS legs_per_day,
        ROUND(AVG(CASE WHEN f.dep_delay <= 15 AND COALESCE(f.arr_delay, 999) <= 15 THEN 1.0 ELSE 0.0 END) * 100, 2) AS otp_pct,
        ROUND(AVG(GREATEST(COALESCE(f.dep_delay, 0) - 15, 0) + GREATEST(COALESCE(f.arr_delay, 0) - 15, 0)), 2) AS mean_billable_delay_min,
        ROUND(AVG(f.occupancy_rate), 4) AS mean_occ
    FROM flights_iso f
    JOIN us_ap o ON f.ORIGIN = o.IATA_CODE
    JOIN us_ap d ON f.DESTINATION = d.IATA_CODE
    WHERE f.cancelled = 0
    GROUP BY 1 ORDER BY 1
""").fetchdf().to_string(index=False))

OUT_PATH.write_text("\n".join(lines))
print(f"\nSaved to {OUT_PATH}")
