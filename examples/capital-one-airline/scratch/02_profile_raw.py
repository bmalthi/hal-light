import duckdb
import json
from pathlib import Path

DATA_DIR = Path("scratch/data")
OUT_PATH = Path("scratch/02_profile_summary.txt")

con = duckdb.connect(":memory:")

lines = []
def log(s=""):
    lines.append(str(s))
    print(s)

for name, fname in [("airports", "Airport_Codes.csv"), ("flights", "Flights.csv"), ("tickets", "Tickets.csv")]:
    fpath = str(DATA_DIR / fname)
    con.execute(f"CREATE VIEW {name}_raw AS SELECT * FROM read_csv('{fpath}', all_varchar=true, header=true, ignore_errors=false)")
    cnt = con.execute(f"SELECT COUNT(*) FROM {name}_raw").fetchone()[0]
    cols = [r[0] for r in con.execute(f"DESCRIBE {name}_raw").fetchall()]
    log(f"\n================ {name.upper()} ({fname}) ================")
    log(f"Total rows: {cnt:,} | Columns ({len(cols)}): {cols}")
    for c in cols:
        n_null, n_blank, n_dist = con.execute(f"""
            SELECT
                COUNT(*) FILTER (WHERE "{c}" IS NULL),
                COUNT(*) FILTER (WHERE "{c}" IS NOT NULL AND TRIM("{c}") = ''),
                COUNT(DISTINCT "{c}")
            FROM {name}_raw
        """).fetchone()
        log(f"  {c:20s}: null={n_null:>9,}, blank={n_blank:>7,}, distinct={n_dist:>10,}")

# ---- AIRPORTS DEEP PROFILE ----
log("\n--- AIRPORTS: ISO_COUNTRY & TYPE ---")
log(con.execute("""
    SELECT ISO_COUNTRY, TYPE, COUNT(*) AS n, COUNT(IATA_CODE) AS non_null_iata, COUNT(DISTINCT IATA_CODE) AS dist_iata
    FROM airports_raw
    WHERE ISO_COUNTRY = 'US'
    GROUP BY 1, 2
    ORDER BY n DESC
""").fetchdf().to_string(index=False))

log("\n--- AIRPORTS: Duplicate IATA_CODE overall vs US vs US medium/large ---")
log("Overall duplicate IATA codes:")
log(con.execute("""
    SELECT COUNT(*) AS dup_codes, SUM(n) AS total_rows_in_dups
    FROM (SELECT IATA_CODE, COUNT(*) AS n FROM airports_raw WHERE IATA_CODE IS NOT NULL AND TRIM(IATA_CODE) != '' GROUP BY 1 HAVING COUNT(*) > 1)
""").fetchdf().to_string(index=False))

log("US duplicate IATA codes (all types):")
log(con.execute("""
    SELECT IATA_CODE, COUNT(*) AS n, STRING_AGG(TYPE || ':' || COALESCE(NAME,''), ' | ') AS details
    FROM airports_raw
    WHERE ISO_COUNTRY = 'US' AND IATA_CODE IS NOT NULL AND TRIM(IATA_CODE) != ''
    GROUP BY 1 HAVING COUNT(*) > 1
    ORDER BY n DESC, IATA_CODE
    LIMIT 30
""").fetchdf().to_string(index=False))

log("US medium/large duplicate IATA codes:")
log(con.execute("""
    SELECT IATA_CODE, COUNT(*) AS n, STRING_AGG(TYPE || ':' || COALESCE(NAME,''), ' | ') AS details
    FROM airports_raw
    WHERE ISO_COUNTRY = 'US' AND TYPE IN ('medium_airport', 'large_airport')
      AND IATA_CODE IS NOT NULL AND TRIM(IATA_CODE) != ''
    GROUP BY 1 HAVING COUNT(*) > 1
""").fetchdf().to_string(index=False))

log("US medium/large with NULL/blank IATA_CODE:")
log(con.execute("""
    SELECT TYPE, COUNT(*) AS n
    FROM airports_raw
    WHERE ISO_COUNTRY = 'US' AND TYPE IN ('medium_airport', 'large_airport')
      AND (IATA_CODE IS NULL OR TRIM(IATA_CODE) = '')
    GROUP BY 1
""").fetchdf().to_string(index=False))

log("Same IATA_CODE appearing in US and non-US:")
log(con.execute("""
    SELECT IATA_CODE, COUNT(*) AS n, STRING_AGG(COALESCE(ISO_COUNTRY,'NULL') || ':' || COALESCE(TYPE,'NULL'), ' | ') AS details
    FROM airports_raw
    WHERE IATA_CODE IN (SELECT DISTINCT IATA_CODE FROM airports_raw WHERE ISO_COUNTRY = 'US' AND TYPE IN ('medium_airport', 'large_airport'))
    GROUP BY 1 HAVING COUNT(*) > 1
    ORDER BY n DESC
    LIMIT 30
""").fetchdf().to_string(index=False))

# ---- FLIGHTS DEEP PROFILE ----
log("\n--- FLIGHTS: FL_DATE patterns ---")
log(con.execute("""
    SELECT regexp_replace(FL_DATE, '[0-9]', 'D', 'g') AS pattern, COUNT(*) AS n, MIN(FL_DATE) AS min_raw, MAX(FL_DATE) AS max_raw
    FROM flights_raw
    GROUP BY 1 ORDER BY n DESC
""").fetchdf().to_string(index=False))

log("\n--- FLIGHTS: CANCELLED values ---")
log(con.execute("""
    SELECT CANCELLED, COUNT(*) AS n FROM flights_raw GROUP BY 1 ORDER BY n DESC
""").fetchdf().to_string(index=False))

for numcol in ["DEP_DELAY", "ARR_DELAY", "AIR_TIME", "DISTANCE", "OCCUPANCY_RATE", "OP_CARRIER_FL_NUM", "ORIGIN_AIRPORT_ID", "DEST_AIRPORT_ID"]:
    log(f"\n--- FLIGHTS: {numcol} non-numeric / extreme / null check ---")
    res = con.execute(f"""
        SELECT
            COUNT(*) FILTER (WHERE "{numcol}" IS NULL OR TRIM("{numcol}") = '') AS n_null_blank,
            COUNT(*) FILTER (WHERE "{numcol}" IS NOT NULL AND TRIM("{numcol}") != '' AND TRY_CAST("{numcol}" AS DOUBLE) IS NULL) AS n_non_numeric,
            MIN(TRY_CAST("{numcol}" AS DOUBLE)) AS min_val,
            QUANTILE_CONT(TRY_CAST("{numcol}" AS DOUBLE), 0.01) AS p01,
            QUANTILE_CONT(TRY_CAST("{numcol}" AS DOUBLE), 0.50) AS p50,
            QUANTILE_CONT(TRY_CAST("{numcol}" AS DOUBLE), 0.99) AS p99,
            MAX(TRY_CAST("{numcol}" AS DOUBLE)) AS max_val,
            COUNT(*) FILTER (WHERE TRY_CAST("{numcol}" AS DOUBLE) < 0) AS n_neg,
            COUNT(*) FILTER (WHERE TRY_CAST("{numcol}" AS DOUBLE) = 0) AS n_zero
        FROM flights_raw
    """).fetchdf()
    log(res.to_string(index=False))
    non_num = con.execute(f"""
        SELECT "{numcol}" AS raw_val, COUNT(*) AS n
        FROM flights_raw
        WHERE "{numcol}" IS NOT NULL AND TRIM("{numcol}") != '' AND TRY_CAST("{numcol}" AS DOUBLE) IS NULL
        GROUP BY 1 ORDER BY n DESC LIMIT 20
    """).fetchdf()
    if len(non_num) > 0:
        log("  Non-numeric samples:\n" + non_num.to_string(index=False))

log("\n--- FLIGHTS: OCCUPANCY_RATE > 1 or < 0 ---")
log(con.execute("""
    SELECT
        COUNT(*) FILTER (WHERE TRY_CAST(OCCUPANCY_RATE AS DOUBLE) > 1.0) AS gt_1,
        COUNT(*) FILTER (WHERE TRY_CAST(OCCUPANCY_RATE AS DOUBLE) < 0.0) AS lt_0,
        COUNT(*) FILTER (WHERE TRY_CAST(OCCUPANCY_RATE AS DOUBLE) = 0.0) AS eq_0,
        COUNT(*) FILTER (WHERE TRY_CAST(OCCUPANCY_RATE AS DOUBLE) BETWEEN 0.0 AND 1.0) AS in_0_1
    FROM flights_raw
""").fetchdf().to_string(index=False))

log("\n--- FLIGHTS: Exact duplicates & business key duplicates (after date parse) ---")
con.execute("""
    CREATE VIEW flights_parsed_dates AS
    SELECT *,
        CASE
            WHEN regexp_matches(FL_DATE, '^[0-9]{4}-[0-9]{2}-[0-9]{2}$') THEN TRY_STRPTIME(FL_DATE, '%Y-%m-%d')::DATE
            WHEN regexp_matches(FL_DATE, '^[0-9]{1,2}/[0-9]{1,2}/[0-9]{2}$') THEN TRY_STRPTIME(FL_DATE, '%m/%d/%y')::DATE
            WHEN regexp_matches(FL_DATE, '^[0-9]{1,2}/[0-9]{1,2}/[0-9]{4}$') THEN TRY_STRPTIME(FL_DATE, '%m/%d/%Y')::DATE
            ELSE NULL
        END AS parsed_date
    FROM flights_raw
""")
log(con.execute("""
    SELECT
        COUNT(*) AS total_rows,
        COUNT(parsed_date) AS parsed_dates,
        MIN(parsed_date) AS min_date,
        MAX(parsed_date) AS max_date,
        COUNT(DISTINCT parsed_date) AS dist_dates
    FROM flights_parsed_dates
""").fetchdf().to_string(index=False))

log("Month breakdown of parsed_date:")
log(con.execute("""
    SELECT strftime(parsed_date, '%Y-%m') AS ym, COUNT(*) AS n
    FROM flights_parsed_dates
    GROUP BY 1 ORDER BY 1
""").fetchdf().to_string(index=False))

log("Exact full-row duplicates vs parsed-date natural key duplicates:")
log(con.execute("""
    SELECT
        COUNT(*) AS total_rows,
        COUNT(*) - (SELECT COUNT(*) FROM (SELECT DISTINCT * FROM flights_raw)) AS exact_row_dups,
        COUNT(*) - (SELECT COUNT(*) FROM (SELECT DISTINCT parsed_date, OP_CARRIER, TAIL_NUM, OP_CARRIER_FL_NUM, ORIGIN, DESTINATION FROM flights_parsed_dates)) AS natkey_6col_dups,
        COUNT(*) - (SELECT COUNT(*) FROM (SELECT DISTINCT parsed_date, OP_CARRIER, OP_CARRIER_FL_NUM, ORIGIN, DESTINATION FROM flights_parsed_dates)) AS natkey_5col_dups
    FROM flights_parsed_dates
""").fetchdf().to_string(index=False))

log("Flights where ORIGIN == DESTINATION:")
log(con.execute("SELECT COUNT(*) AS self_loops FROM flights_raw WHERE UPPER(TRIM(ORIGIN)) = UPPER(TRIM(DESTINATION))").fetchdf().to_string(index=False))

# ---- TICKETS DEEP PROFILE ----
log("\n--- TICKETS: YEAR, QUARTER, ROUNDTRIP, ORIGIN_COUNTRY ---")
log(con.execute("""
    SELECT YEAR, QUARTER, ROUNDTRIP, ORIGIN_COUNTRY, COUNT(*) AS n
    FROM tickets_raw
    GROUP BY 1, 2, 3, 4
    ORDER BY n DESC
""").fetchdf().to_string(index=False))

for numcol in ["PASSENGERS", "ITIN_FARE"]:
    log(f"\n--- TICKETS: {numcol} non-numeric / extreme / null check ---")
    log(con.execute(f"""
        SELECT
            COUNT(*) FILTER (WHERE "{numcol}" IS NULL OR TRIM("{numcol}") = '') AS n_null_blank,
            COUNT(*) FILTER (WHERE "{numcol}" IS NOT NULL AND TRIM("{numcol}") != '' AND TRY_CAST("{numcol}" AS DOUBLE) IS NULL) AS n_non_numeric,
            MIN(TRY_CAST("{numcol}" AS DOUBLE)) AS min_val,
            QUANTILE_CONT(TRY_CAST("{numcol}" AS DOUBLE), 0.01) AS p01,
            QUANTILE_CONT(TRY_CAST("{numcol}" AS DOUBLE), 0.50) AS p50,
            QUANTILE_CONT(TRY_CAST("{numcol}" AS DOUBLE), 0.99) AS p99,
            QUANTILE_CONT(TRY_CAST("{numcol}" AS DOUBLE), 0.999) AS p999,
            MAX(TRY_CAST("{numcol}" AS DOUBLE)) AS max_val,
            COUNT(*) FILTER (WHERE TRY_CAST("{numcol}" AS DOUBLE) < 0) AS n_neg,
            COUNT(*) FILTER (WHERE TRY_CAST("{numcol}" AS DOUBLE) = 0) AS n_zero
        FROM tickets_raw
    """).fetchdf().to_string(index=False))
    non_num = con.execute(f"""
        SELECT "{numcol}" AS raw_val, COUNT(*) AS n
        FROM tickets_raw
        WHERE "{numcol}" IS NOT NULL AND TRIM("{numcol}") != '' AND TRY_CAST("{numcol}" AS DOUBLE) IS NULL
        GROUP BY 1 ORDER BY n DESC LIMIT 30
    """).fetchdf()
    if len(non_num) > 0:
        log("  Non-numeric samples:\n" + non_num.to_string(index=False))

log("\n--- TICKETS: Exact duplicates & ITIN_ID uniqueness ---")
log(con.execute("""
    SELECT
        COUNT(*) AS total_rows,
        COUNT(DISTINCT ITIN_ID) AS dist_itin_id,
        COUNT(*) - (SELECT COUNT(*) FROM (SELECT DISTINCT * FROM tickets_raw)) AS exact_row_dups,
        COUNT(*) FILTER (WHERE ROUNDTRIP = '1.0' OR ROUNDTRIP = '1') AS rt_rows,
        COUNT(DISTINCT ITIN_ID) FILTER (WHERE ROUNDTRIP = '1.0' OR ROUNDTRIP = '1') AS rt_dist_itin_id
    FROM tickets_raw
""").fetchdf().to_string(index=False))

log("Sample duplicate ITIN_IDs in Tickets (aggregate check):")
log(con.execute("""
    WITH d AS (
        SELECT ITIN_ID, COUNT(*) AS n_rows, COUNT(DISTINCT ORIGIN || '-' || DESTINATION) AS n_od,
               COUNT(DISTINCT ITIN_FARE) AS n_fares, COUNT(DISTINCT PASSENGERS) AS n_pax,
               COUNT(DISTINCT REPORTING_CARRIER) AS n_carriers
        FROM tickets_raw
        GROUP BY 1
        HAVING COUNT(*) > 1
    )
    SELECT
        COUNT(*) AS dup_itin_ids,
        SUM(n_rows) AS rows_in_dup_itins,
        COUNT(*) FILTER (WHERE n_od = 1 AND n_fares = 1 AND n_pax = 1 AND n_carriers = 1) AS identical_all_key_cols,
        COUNT(*) FILTER (WHERE n_od > 1) AS diff_od,
        COUNT(*) FILTER (WHERE n_fares > 1) AS diff_fare,
        COUNT(*) FILTER (WHERE n_pax > 1) AS diff_pax,
        COUNT(*) FILTER (WHERE n_carriers > 1) AS diff_carrier
    FROM d
""").fetchdf().to_string(index=False))

OUT_PATH.write_text("\n".join(lines))
print(f"\nSaved profile to {OUT_PATH}")
