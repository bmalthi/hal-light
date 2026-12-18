import duckdb
import pandas as pd
from pathlib import Path

DATA_DIR = Path("scratch/data")
SCRATCH = Path("scratch")

con = duckdb.connect(":memory:")
con.execute(f"CREATE VIEW airports_raw AS SELECT * FROM read_csv('{DATA_DIR}/Airport_Codes.csv', all_varchar=true, header=true)")
con.execute(f"CREATE VIEW flights_raw AS SELECT * FROM read_csv('{DATA_DIR}/Flights.csv', all_varchar=true, header=true)")
con.execute(f"CREATE VIEW tickets_raw AS SELECT * FROM read_csv('{DATA_DIR}/Tickets.csv', all_varchar=true, header=true)")

con.execute("""
CREATE TEMP TABLE us_ap AS
SELECT IATA_CODE, TYPE FROM airports_raw
WHERE ISO_COUNTRY = 'US' AND TYPE IN ('medium_airport', 'large_airport')
  AND IATA_CODE IS NOT NULL AND TRIM(IATA_CODE) != ''
""")

con.execute("""
CREATE TEMP TABLE tk_all_dedup AS
SELECT DISTINCT
    ITIN_ID, ORIGIN, DESTINATION, ROUNDTRIP, REPORTING_CARRIER,
    TRY_CAST(PASSENGERS AS DOUBLE) AS pax,
    TRY_CAST(REPLACE(REPLACE(TRIM(ITIN_FARE), '$', ''), ' ', '') AS DOUBLE) AS fare
FROM tickets_raw
""")

con.execute("""
CREATE TEMP TABLE fl_us AS
SELECT
    LEAST(f.ORIGIN, f.DESTINATION) || '-' || GREATEST(f.ORIGIN, f.DESTINATION) AS route,
    TRY_CAST(f.DISTANCE AS DOUBLE) AS distance,
    TRY_CAST(f.OCCUPANCY_RATE AS DOUBLE) AS occ
FROM flights_raw f
JOIN us_ap o ON f.ORIGIN = o.IATA_CODE
JOIN us_ap d ON f.DESTINATION = d.IATA_CODE
WHERE regexp_matches(f.FL_DATE, '^[0-9]{4}-[0-9]{2}-[0-9]{2}$')
  AND TRY_CAST(f.CANCELLED AS DOUBLE) = 0
""")

print("=== 1. TOTAL SYSTEM PASSENGER COMPARISON: TICKETS VS FLIGHTS ===")
print(con.execute("""
    WITH tk_tot AS (
        SELECT
            SUM(pax) FILTER (WHERE ROUNDTRIP = '1.0') AS rt_pax,
            SUM(pax) FILTER (WHERE ROUNDTRIP = '0.0') AS ow_pax,
            SUM(CASE WHEN ROUNDTRIP = '1.0' THEN 2*pax ELSE pax END) AS tk_directional_legs
        FROM tk_all_dedup
        WHERE pax IS NOT NULL
    ),
    fl_tot AS (
        SELECT
            COUNT(*) AS fl_legs,
            SUM(200.0 * occ) AS fl_est_pax_legs
        FROM fl_us
    )
    SELECT
        t.rt_pax, t.ow_pax, t.tk_directional_legs,
        f.fl_legs, ROUND(f.fl_est_pax_legs, 0) AS fl_est_pax_legs,
        ROUND(100.0 * t.tk_directional_legs / f.fl_est_pax_legs, 3) AS tk_pct_of_flights_pax_legs
    FROM tk_tot t CROSS JOIN fl_tot f
""").fetchdf().to_string(index=False))

print("\n=== 2. ROUTE-LEVEL TICKET PAX VS FLIGHT VOLUME ON TOP 15 BUSIEST & TOP 15 Q2 & TOP 15 Q3 ROUTES ===")
master = pd.read_csv(SCRATCH / "06_master_routes.csv")
tk_route = con.execute("""
    SELECT
        LEAST(ORIGIN, DESTINATION) || '-' || GREATEST(ORIGIN, DESTINATION) AS route,
        SUM(pax) FILTER (WHERE ROUNDTRIP = '1.0' AND pax IS NOT NULL) AS tk_rt_pax,
        SUM(pax) FILTER (WHERE ROUNDTRIP = '0.0' AND pax IS NOT NULL) AS tk_ow_pax,
        SUM(CASE WHEN ROUNDTRIP = '1.0' THEN pax ELSE 0.5*pax END) FILTER (WHERE pax IS NOT NULL) AS tk_rt_equiv_pax
    FROM tk_all_dedup
    GROUP BY 1
""").fetchdf()

m = master.merge(tk_route, on="route", how="left")
# Flights RT passenger-equivalents = rt_equiv_half * 200 * avg_occ
m["fl_rt_pax_est"] = m["rt_equiv_half"] * 200.0 * m["avg_occ"]
# Ratio of sampled ticket RT pax to estimated flight RT pax (in %)
m["tk_to_fl_pct"] = 100.0 * m["tk_rt_pax"] / m["fl_rt_pax_est"]
m["tk_all_to_fl_pct"] = 100.0 * m["tk_rt_equiv_pax"] / m["fl_rt_pax_est"]
# Also check total sampled RT pax per 100 RTs in Flights
m["tk_rt_pax_per_100fl_rt"] = 100.0 * m["tk_rt_pax"] / m["rt_equiv_half"]

cols = ["route", "avg_dist_oneway", "rt_equiv_half", "tk_rt_pax", "tk_ow_pax", "fl_rt_pax_est", "tk_to_fl_pct", "tk_all_to_fl_pct", "fare_prim", "prof_per_rt_prim", "tot_prof_prim", "otp_rate", "n_carriers"]

print("\n--- A. TOP 15 BUSIEST ROUTES (LOCAL O&D TICKET RATIO) ---")
print(m.sort_values("rt_equiv_half", ascending=False).head(15)[cols].round(2).to_string(index=False))

print("\n--- B. TOP 15 Q2 PROFITABLE ROUTES (LOCAL O&D TICKET RATIO) ---")
print(m.dropna(subset=["tot_prof_prim"]).sort_values("tot_prof_prim", ascending=False).head(15)[cols].round(2).to_string(index=False))

print("\n--- C. TOP 15 ROUTES BY SAMPLED ROUND-TRIP PASSENGERS (DEEPEST LOCAL O&D MARKETS) ---")
print(m.dropna(subset=["tk_rt_pax"]).sort_values("tk_rt_pax", ascending=False).head(15)[cols].round(2).to_string(index=False))

print("\n--- D. DISTRIBUTION OF tk_rt_pax AND tk_to_fl_pct ACROSS ALL 2,791 MATCHED ROUTES ---")
print(m["tk_to_fl_pct"].describe(percentiles=[0.1, 0.25, 0.5, 0.75, 0.9, 0.95, 0.99]).to_string())

print("\n--- E. CHECK HIGH-LOCAL-DEMAND ELIGIBLE ROUTES (e.g. tk_rt_pax >= 500 AND >= 1000) ---")
elig_base = m[
    (m["legs_ab"] > 0) & (m["legs_ba"] > 0) & (m["active_months"] == 3) &
    (m["rt_equiv_half"] >= 250.0) & (m["otp_rate"] >= 0.781) & (m["cancel_rate"] < 0.030) &
    (m["prof_per_rt_prim"] > 0)
].copy()

for thresh in [500, 1000, 1500, 2000]:
    sub = elig_base[elig_base["tk_rt_pax"] >= thresh].sort_values("ac_qtr_prof_prim", ascending=False)
    print(f"\nEligible routes with tk_rt_pax >= {thresh} (n={len(sub)}): Top 10 by 1-Aircraft Qtr Profit:")
    print(sub.head(10)[["route", "city_a", "city_b", "avg_dist_oneway", "rt_equiv_half", "tk_rt_pax", "tk_to_fl_pct", "fare_prim", "otp_rate", "cancel_rate", "prof_per_rt_prim", "be_rts_prim", "ac_qtr_prof_prim", "be_years_prim", "tot_prof_prim", "n_carriers"]].round(2).to_string(index=False))

# Save text
out = SCRATCH / "07_od_demand_analysis.txt"
m.to_csv(SCRATCH / "07_master_with_od.csv", index=False)
