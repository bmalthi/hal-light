import duckdb
import pandas as pd
import numpy as np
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
CREATE TEMP TABLE fl_us AS
SELECT
    LEAST(f.ORIGIN, f.DESTINATION) || '-' || GREATEST(f.ORIGIN, f.DESTINATION) AS route,
    f.OP_CARRIER,
    TRY_CAST(f.DISTANCE AS DOUBLE) AS distance
FROM flights_raw f
JOIN us_ap o ON f.ORIGIN = o.IATA_CODE
JOIN us_ap d ON f.DESTINATION = d.IATA_CODE
WHERE regexp_matches(f.FL_DATE, '^[0-9]{4}-[0-9]{2}-[0-9]{2}$')
  AND TRY_CAST(f.CANCELLED AS DOUBLE) = 0
""")

# Carrier breakdown per route
carriers_df = con.execute("""
    WITH c AS (
        SELECT route, OP_CARRIER, COUNT(*) AS legs
        FROM fl_us GROUP BY 1, 2
    ),
    tot AS (
        SELECT route, SUM(legs) AS tot_legs FROM c GROUP BY 1
    )
    SELECT
        c.route,
        STRING_AGG(c.OP_CARRIER || ':' || CAST(ROUND(100.0 * c.legs / t.tot_legs, 0) AS INT) || '%', ',' ORDER BY c.legs DESC) AS carrier_mix
    FROM c JOIN tot t USING (route)
    GROUP BY 1
""").fetchdf()

# Also list all OP_CARRIER codes in Flights.csv with total legs and avg distance
print("=== 1. ALL OPERATING CARRIERS IN FLIGHTS.CSV (US MED/LARGE NON-CANCELED) ===")
print(con.execute("""
    SELECT OP_CARRIER, COUNT(*) AS legs, COUNT(DISTINCT route) AS routes, ROUND(AVG(distance), 0) AS avg_dist
    FROM fl_us GROUP BY 1 ORDER BY legs DESC
""").fetchdf().to_string(index=False))

# Check ticket fare percentiles for top candidate routes
con.execute("""
CREATE TEMP TABLE tk_rt AS
SELECT DISTINCT
    ITIN_ID, ORIGIN, DESTINATION, REPORTING_CARRIER,
    LEAST(ORIGIN, DESTINATION) || '-' || GREATEST(ORIGIN, DESTINATION) AS route,
    TRY_CAST(PASSENGERS AS DOUBLE) AS pax,
    TRY_CAST(REPLACE(REPLACE(TRIM(ITIN_FARE), '$', ''), ' ', '') AS DOUBLE) AS fare
FROM tickets_raw
WHERE ROUNDTRIP = '1.0'
""")

master = pd.read_csv(SCRATCH / "07_master_with_od.csv").merge(carriers_df, on="route", how="left")

# Calculate implied local O&D RT passengers at system sampling rate (1.51% -> x66.2, or conservative 2.0% -> x50)
# Better: compute strictly from data! On high-O&D routes, let's check what tk_rt_equiv_pax / fl_rt_pax_est looks like,
# and also compute route's rank & percentile on tk_rt_pax and tk_to_fl_pct.
print("\n=== 2. Q2 TOP 15 MOST PROFITABLE ROUTES UNDER DIFFERENT TICKET EVIDENCE FLOORS ===")
for min_pax in [1, 30, 50, 100, 250, 500]:
    sub = master[(master["tk_pax_prim"] >= min_pax) & (master["tot_prof_prim"].notna())].sort_values("tot_prof_prim", ascending=False).head(12)
    print(f"\n--- Q2 with tk_pax_prim >= {min_pax} (top 12) ---")
    v = sub[["route", "airport_pair_type", "rt_equiv_half", "tk_pax_prim", "tk_to_fl_pct", "fare_prim", "fare_wmed", "tot_rev_prim", "total_cost", "tot_prof_prim", "prof_per_rt_prim", "otp_rate", "carrier_mix"]].copy()
    for c in ["tot_rev_prim", "total_cost", "tot_prof_prim"]:
        v[c] = (v[c]/1e6).round(2)
    v["tk_to_fl_pct"] = v["tk_to_fl_pct"].round(2)
    v["fare_prim"] = v["fare_prim"].round(1)
    v["fare_wmed"] = v["fare_wmed"].round(1)
    v["prof_per_rt_prim"] = v["prof_per_rt_prim"].round(0)
    v["otp_rate"] = (v["otp_rate"]*100).round(1)
    print(v.to_string(index=False))

print("\n=== 3. DETAILED DIAGNOSTICS OF TOP 20 ELIGIBLE CANDIDATES (BOTH >=100 PAX AND >=500 PAX) ===")
elig = master[
    (master["legs_ab"] > 0) & (master["legs_ba"] > 0) & (master["active_months"] == 3) &
    (master["rt_equiv_half"] >= 250.0) & (master["tk_pax_prim"] >= 100.0) &
    (master["otp_rate"] >= 0.781) & (master["cancel_rate"] < 0.030) & (master["prof_per_rt_prim"] > 0)
].copy()

print("\n--- A. Top 15 eligible (tk_pax >= 100) by 1-Aircraft Qtr Profit — WITH CARRIER MIX & O&D DEPTH ---")
top15_100 = elig.sort_values("ac_qtr_prof_prim", ascending=False).head(15)
v1 = top15_100[["route", "avg_dist_oneway", "rt_equiv_half", "tk_pax_prim", "tk_to_fl_pct", "fare_prim", "fare_wmed", "fare_comm", "prof_per_rt_prim", "ac_qtr_prof_prim", "be_rts_prim", "be_years_prim", "otp_rate", "cancel_rate", "carrier_mix"]].copy()
v1["ac_qtr_prof_prim"] = (v1["ac_qtr_prof_prim"]/1e6).round(2)
v1["tk_to_fl_pct"] = v1["tk_to_fl_pct"].round(2)
v1["fare_prim"] = v1["fare_prim"].round(1)
v1["fare_wmed"] = v1["fare_wmed"].round(1)
v1["fare_comm"] = v1["fare_comm"].round(1)
v1["prof_per_rt_prim"] = v1["prof_per_rt_prim"].round(0)
v1["be_rts_prim"] = v1["be_rts_prim"].round(0)
v1["be_years_prim"] = v1["be_years_prim"].round(2)
v1["otp_rate"] = (v1["otp_rate"]*100).round(1)
v1["cancel_rate"] = (v1["cancel_rate"]*100).round(2)
print(v1.to_string(index=False))

print("\n--- B. Top 15 eligible with LOCAL O&D DEPTH (tk_to_fl_pct >= 0.50% AND tk_pax >= 500) by 1-Aircraft Qtr Profit ---")
elig_od = elig[(elig["tk_to_fl_pct"] >= 0.50) & (elig["tk_pax_prim"] >= 500)].sort_values("ac_qtr_prof_prim", ascending=False).head(20)
v2 = elig_od[["route", "city_a", "city_b", "avg_dist_oneway", "rt_equiv_half", "tk_pax_prim", "tk_to_fl_pct", "fare_prim", "fare_wmed", "fare_comm", "prof_per_rt_prim", "ci95_prof_per_rt", "ac_qtr_prof_prim", "be_rts_prim", "be_years_prim", "otp_rate", "cancel_rate", "tot_prof_prim", "carrier_mix"]].copy()
v2["ac_qtr_prof_prim"] = (v2["ac_qtr_prof_prim"]/1e6).round(2)
v2["tot_prof_prim"] = (v2["tot_prof_prim"]/1e6).round(2)
v2["tk_to_fl_pct"] = v2["tk_to_fl_pct"].round(2)
v2["fare_prim"] = v2["fare_prim"].round(1)
v2["fare_wmed"] = v2["fare_wmed"].round(1)
v2["fare_comm"] = v2["fare_comm"].round(1)
v2["prof_per_rt_prim"] = v2["prof_per_rt_prim"].round(0)
v2["ci95_prof_per_rt"] = v2["ci95_prof_per_rt"].round(0)
v2["be_rts_prim"] = v2["be_rts_prim"].round(0)
v2["be_years_prim"] = v2["be_years_prim"].round(2)
v2["otp_rate"] = (v2["otp_rate"]*100).round(1)
v2["cancel_rate"] = (v2["cancel_rate"]*100).round(2)
print(v2.to_string(index=False))

# Check ticket fare breakdown for top routes in A & B (why is fare_prim ~$600 on PHL-RIC vs ~$400 on ATL-DCA?)
check_routes = list(dict.fromkeys(top15_100["route"].head(10).tolist() + elig_od["route"].head(10).tolist() + ["ATL-CLT", "CLT-FLO", "CLT-GSP", "JFK-LAX", "HNL-OGG"]))
placeholders = ",".join(f"'{r}'" for r in check_routes)
print("\n=== 4. TICKET FARE DISTRIBUTION & CARRIER BREAKDOWN FOR KEY ROUTES ===")
print(con.execute(f"""
    SELECT
        route,
        COUNT(*) AS n_rows,
        SUM(pax) AS sum_pax,
        ROUND(SUM(pax * fare) / SUM(pax), 1) AS wt_mean,
        ROUND(QUANTILE_CONT(fare, 0.25), 0) AS row_p25,
        ROUND(QUANTILE_CONT(fare, 0.50), 0) AS row_p50,
        ROUND(QUANTILE_CONT(fare, 0.75), 0) AS row_p75,
        ROUND(QUANTILE_CONT(fare, 0.90), 0) AS row_p90,
        ROUND(MAX(fare), 0) AS max_fare,
        COUNT(DISTINCT REPORTING_CARRIER) AS tk_carriers,
        STRING_AGG(DISTINCT REPORTING_CARRIER, ',') AS carriers
    FROM tk_rt
    WHERE route IN ({placeholders}) AND pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000
    GROUP BY 1
    ORDER BY wt_mean DESC
""").fetchdf().to_string(index=False))
