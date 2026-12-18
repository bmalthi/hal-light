import duckdb
import json
import math
import numpy as np
import pandas as pd
from pathlib import Path

DATA_DIR = Path("scratch/data")
SCRATCH = Path("scratch")

con = duckdb.connect(":memory:")
con.execute(f"CREATE VIEW airports_raw AS SELECT * FROM read_csv('{DATA_DIR}/Airport_Codes.csv', all_varchar=true, header=true)")
con.execute(f"CREATE VIEW flights_raw AS SELECT * FROM read_csv('{DATA_DIR}/Flights.csv', all_varchar=true, header=true)")
con.execute(f"CREATE VIEW tickets_raw AS SELECT * FROM read_csv('{DATA_DIR}/Tickets.csv', all_varchar=true, header=true)")

# 1. Clean airports (US medium & large only)
con.execute("""
CREATE TEMP TABLE us_ap AS
SELECT
    IATA_CODE,
    TYPE,
    NAME,
    MUNICIPALITY,
    CASE WHEN TYPE = 'large_airport' THEN 10000.0 ELSE 5000.0 END AS landing_fee,
    CASE WHEN TYPE = 'large_airport' THEN 'L' ELSE 'M' END AS sz
FROM airports_raw
WHERE ISO_COUNTRY = 'US'
  AND TYPE IN ('medium_airport', 'large_airport')
  AND IATA_CODE IS NOT NULL AND TRIM(IATA_CODE) != ''
""")

con.execute("""
CREATE TEMP TABLE us_terr_ap AS
SELECT
    IATA_CODE,
    TYPE,
    NAME,
    MUNICIPALITY,
    ISO_COUNTRY,
    CASE WHEN TYPE = 'large_airport' THEN 10000.0 ELSE 5000.0 END AS landing_fee,
    CASE WHEN TYPE = 'large_airport' THEN 'L' ELSE 'M' END AS sz
FROM airports_raw
WHERE ISO_COUNTRY IN ('US', 'PR', 'VI', 'GU', 'MP', 'AS')
  AND TYPE IN ('medium_airport', 'large_airport')
  AND IATA_CODE IS NOT NULL AND TRIM(IATA_CODE) != ''
""")

# 2. Clean flights (ISO rows only — excludes the 5,050-row 10x corrupted duplicate tail)
con.execute("""
CREATE TEMP TABLE flights_clean AS
SELECT
    TRY_STRPTIME(FL_DATE, '%Y-%m-%d')::DATE AS fl_date,
    EXTRACT(MONTH FROM TRY_STRPTIME(FL_DATE, '%Y-%m-%d')::DATE) AS fl_month,
    OP_CARRIER,
    TAIL_NUM,
    OP_CARRIER_FL_NUM,
    ORIGIN,
    DESTINATION,
    LEAST(ORIGIN, DESTINATION) AS ap_a,
    GREATEST(ORIGIN, DESTINATION) AS ap_b,
    LEAST(ORIGIN, DESTINATION) || '-' || GREATEST(ORIGIN, DESTINATION) AS route,
    TRY_CAST(DEP_DELAY AS DOUBLE) AS dep_delay,
    TRY_CAST(ARR_DELAY AS DOUBLE) AS arr_delay,
    TRY_CAST(CANCELLED AS DOUBLE) AS cancelled,
    TRY_CAST(AIR_TIME AS DOUBLE) AS air_time,
    TRY_CAST(DISTANCE AS DOUBLE) AS distance,
    TRY_CAST(OCCUPANCY_RATE AS DOUBLE) AS occ
FROM flights_raw
WHERE regexp_matches(FL_DATE, '^[0-9]{4}-[0-9]{2}-[0-9]{2}$')
""")

# Filter to US med/large endpoints (both total including canceled for cancel rate, and non-canceled)
con.execute("""
CREATE TEMP TABLE fl_us_all AS
SELECT
    f.*,
    o.TYPE AS orig_type, o.sz AS orig_sz, o.landing_fee AS orig_fee, o.MUNICIPALITY AS orig_city,
    d.TYPE AS dest_type, d.sz AS dest_sz, d.landing_fee AS dest_fee, d.MUNICIPALITY AS dest_city,
    CASE WHEN f.ORIGIN = f.ap_a THEN o.sz || '-' || d.sz ELSE d.sz || '-' || o.sz END AS route_types_raw
FROM flights_clean f
JOIN us_ap o ON f.ORIGIN = o.IATA_CODE
JOIN us_ap d ON f.DESTINATION = d.IATA_CODE
""")

# Empirical aircraft utilization by haul band (median RT/quarter per active tail >= 60 days)
util_df = con.execute("""
    WITH tail_day AS (
        SELECT TAIL_NUM, fl_date, COUNT(*) AS legs_day, AVG(distance) AS avg_miles
        FROM flights_clean
        WHERE cancelled = 0 AND TAIL_NUM IS NOT NULL AND air_time IS NOT NULL
        GROUP BY 1, 2
    ),
    tail_qtr AS (
        SELECT TAIL_NUM,
               COUNT(DISTINCT fl_date) AS active_days,
               SUM(legs_day) / 2.0 AS rt_qtr,
               AVG(avg_miles) AS avg_miles
        FROM tail_day
        GROUP BY 1
        HAVING COUNT(DISTINCT fl_date) >= 60
    )
    SELECT
        CASE
            WHEN avg_miles < 500 THEN '<500'
            WHEN avg_miles < 1000 THEN '500-999'
            WHEN avg_miles < 1500 THEN '1000-1499'
            WHEN avg_miles < 2000 THEN '1500-1999'
            ELSE '2000+'
        END AS haul_band,
        COUNT(*) AS n_tails,
        QUANTILE_CONT(rt_qtr, 0.50) AS med_rt_qtr,
        QUANTILE_CONT(rt_qtr, 0.75) AS p75_rt_qtr
    FROM tail_qtr
    GROUP BY 1
""").fetchdf()
util_map = dict(zip(util_df["haul_band"], util_df["med_rt_qtr"]))
print("Empirical aircraft median RT/quarter by haul band:", util_map)

# 3. Clean Tickets (ROUNDTRIP = 1.0, exact dedup, parse currency strings, US med/large)
con.execute("""
CREATE TEMP TABLE tk_us_dedup AS
WITH dedup AS (
    SELECT DISTINCT
        ITIN_ID, ORIGIN, DESTINATION, REPORTING_CARRIER,
        TRY_CAST(PASSENGERS AS DOUBLE) AS pax,
        TRY_CAST(REPLACE(REPLACE(TRIM(ITIN_FARE), '$', ''), ' ', '') AS DOUBLE) AS fare
    FROM tickets_raw
    WHERE ROUNDTRIP = '1.0'
)
SELECT
    d.*,
    LEAST(d.ORIGIN, d.DESTINATION) || '-' || GREATEST(d.ORIGIN, d.DESTINATION) AS route
FROM dedup d
JOIN us_ap o ON d.ORIGIN = o.IATA_CODE
JOIN us_ap dst ON d.DESTINATION = dst.IATA_CODE
""")

# Compute route-level ticket fare stats under multiple specs (including weighted SE!)
con.execute("""
CREATE TEMP TABLE route_fares AS
WITH base AS (
    SELECT
        route,
        -- Primary: pax-weighted mean, 0 <= fare <= 5000
        COUNT(*) FILTER (WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000) AS tk_rows_prim,
        SUM(pax) FILTER (WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000) AS tk_pax_prim,
        SUM(pax * fare) FILTER (WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000) /
            NULLIF(SUM(pax) FILTER (WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000), 0) AS fare_prim,
        -- Commercial paid fares only: 50 <= fare <= 5000
        SUM(pax) FILTER (WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare >= 50 AND fare <= 5000) AS tk_pax_comm,
        SUM(pax * fare) FILTER (WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare >= 50 AND fare <= 5000) /
            NULLIF(SUM(pax) FILTER (WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare >= 50 AND fare <= 5000), 0) AS fare_comm,
        -- Uncapped pax-weighted mean (fare >= 0)
        SUM(pax * fare) FILTER (WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0) /
            NULLIF(SUM(pax) FILTER (WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0), 0) AS fare_uncapped,
        -- Unweighted mean (0 <= fare <= 5000)
        AVG(fare) FILTER (WHERE fare IS NOT NULL AND fare >= 0 AND fare <= 5000) AS fare_unwt,
        -- Share of award/low-fee tickets (fare <= 25)
        SUM(pax) FILTER (WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare <= 25) /
            NULLIF(SUM(pax) FILTER (WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000), 0) AS award_pax_share,
        -- Count of extreme >5000 tickets
        COUNT(*) FILTER (WHERE fare > 5000) AS n_gt5000,
        MAX(fare) AS max_raw_fare,
        -- Sum of pax^2 for Kish effective sample size
        SUM(pax * pax) FILTER (WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000) AS sum_pax_sq
    FROM tk_us_dedup
    GROUP BY 1
),
var_calc AS (
    SELECT
        t.route,
        -- Weighted variance & SE of passenger-weighted mean (treating each ticket row as cluster of size pax)
        SUM(t.pax * t.pax * POWER(t.fare - b.fare_prim, 2)) / NULLIF(POWER(ANY_VALUE(b.tk_pax_prim), 2), 0) AS var_fare_cluster,
        -- Also standard passenger-level variance / sum_pax
        SUM(t.pax * POWER(t.fare - b.fare_prim, 2)) / NULLIF(POWER(ANY_VALUE(b.tk_pax_prim), 2), 0) AS var_fare_pax
    FROM tk_us_dedup t
    JOIN base b ON t.route = b.route
    WHERE t.pax IS NOT NULL AND t.fare IS NOT NULL AND t.fare >= 0 AND t.fare <= 5000
    GROUP BY 1
)
SELECT
    b.*,
    SQRT(COALESCE(v.var_fare_cluster, 0)) AS fare_se_cluster,
    SQRT(COALESCE(v.var_fare_pax, 0)) AS fare_se_pax
FROM base b
LEFT JOIN var_calc v ON b.route = v.route
""")

# Weighted median fare per route in Python (fast & exact)
tk_pairs = con.execute("""
    SELECT route, fare, pax
    FROM tk_us_dedup
    WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000
    ORDER BY route, fare
""").fetchdf()

def weighted_medians(df):
    res = {}
    for route, grp in df.groupby("route", sort=False):
        fares = grp["fare"].to_numpy()
        w = grp["pax"].to_numpy()
        cum = np.cumsum(w)
        idx = np.searchsorted(cum, cum[-1] * 0.5)
        res[route] = float(fares[min(idx, len(fares) - 1)])
    return res

wmed_map = weighted_medians(tk_pairs)
wmed_df = pd.DataFrame({"route": list(wmed_map.keys()), "fare_wmed": list(wmed_map.values())})
con.register("wmed_df", wmed_df)

# 4. Route-level flights aggregation (both all scheduled for cancel rate, and non-canceled for operations & cost)
con.execute("""
CREATE TEMP TABLE route_flights AS
WITH canc_stats AS (
    SELECT
        route,
        COUNT(*) AS sched_legs,
        COUNT(*) FILTER (WHERE cancelled = 1) AS canc_legs,
        COUNT(*) FILTER (WHERE cancelled = 1) * 1.0 / COUNT(*) AS cancel_rate
    FROM fl_us_all
    GROUP BY 1
),
carrier_shares AS (
    SELECT route, OP_CARRIER, COUNT(*) AS c_legs
    FROM fl_us_all
    WHERE cancelled = 0
    GROUP BY 1, 2
),
hhi_tbl AS (
    SELECT
        route,
        COUNT(DISTINCT OP_CARRIER) AS n_carriers,
        SUM(POWER(c_legs * 1.0 / tot_legs, 2)) AS carrier_hhi,
        MAX(c_legs * 1.0 / tot_legs) AS top_carrier_share
    FROM (
        SELECT route, OP_CARRIER, c_legs, SUM(c_legs) OVER (PARTITION BY route) AS tot_legs
        FROM carrier_shares
    )
    GROUP BY 1
),
leg_calc AS (
    SELECT
        route, ap_a, ap_b, ORIGIN, DESTINATION, fl_month,
        orig_sz, dest_sz, orig_fee, dest_fee, orig_city, dest_city,
        distance, air_time, dep_delay, arr_delay, occ,
        -- Per-leg operating costs
        8.00 * distance AS fuel_maint_cost,
        1.18 * distance AS depr_ins_cost,
        dest_fee AS airport_cost,
        75.0 * GREATEST(COALESCE(dep_delay, 0.0) - 15.0, 0.0) AS dep_delay_cost,
        75.0 * GREATEST(COALESCE(arr_delay, 0.0) - 15.0, 0.0) AS arr_delay_cost,
        -- Per-leg baggage rev: 200 * occ * 0.5 * $35 = 3500 * occ
        3500.0 * occ AS bag_rev,
        -- On-time flag (<= 15 min on both dep and arr; diverted NULL arr_delay = not on time)
        CASE WHEN dep_delay <= 15.0 AND arr_delay IS NOT NULL AND arr_delay <= 15.0 THEN 1.0 ELSE 0.0 END AS is_otp,
        CASE WHEN arr_delay IS NULL THEN 1 ELSE 0 END AS is_diverted
    FROM fl_us_all
    WHERE cancelled = 0
),
agg AS (
    SELECT
        route,
        ANY_VALUE(ap_a) AS ap_a,
        ANY_VALUE(ap_b) AS ap_b,
        MAX(CASE WHEN ORIGIN = ap_a THEN orig_sz ELSE dest_sz END) AS sz_a,
        MAX(CASE WHEN ORIGIN = ap_a THEN dest_sz ELSE orig_sz END) AS sz_b,
        MAX(CASE WHEN ORIGIN = ap_a THEN orig_fee ELSE dest_fee END) AS fee_a,
        MAX(CASE WHEN ORIGIN = ap_a THEN dest_fee ELSE orig_fee END) AS fee_b,
        MAX(CASE WHEN ORIGIN = ap_a THEN orig_city ELSE dest_city END) AS city_a,
        MAX(CASE WHEN ORIGIN = ap_a THEN dest_city ELSE orig_city END) AS city_b,
        COUNT(*) AS total_legs,
        COUNT(*) FILTER (WHERE ORIGIN = ap_a) AS legs_ab,
        COUNT(*) FILTER (WHERE ORIGIN = ap_b) AS legs_ba,
        LEAST(COUNT(*) FILTER (WHERE ORIGIN = ap_a), COUNT(*) FILTER (WHERE ORIGIN = ap_b)) AS rt_pairs_min,
        COUNT(*) / 2.0 AS rt_equiv_half,
        COUNT(DISTINCT fl_month) AS active_months,
        COUNT(*) FILTER (WHERE fl_month = 1) / 2.0 AS rt_jan,
        COUNT(*) FILTER (WHERE fl_month = 2) / 2.0 AS rt_feb,
        COUNT(*) FILTER (WHERE fl_month = 3) / 2.0 AS rt_mar,
        SUM(is_diverted) AS diverted_legs,
        AVG(distance) AS avg_dist_oneway,
        AVG(air_time) AS avg_air_time,
        AVG(occ) AS avg_occ,
        STDDEV_SAMP(occ) AS sd_occ,
        AVG(is_otp) AS otp_rate,
        AVG(CASE WHEN fl_month IN (1,2) THEN is_otp END) AS otp_janfeb,
        AVG(CASE WHEN fl_month = 3 THEN is_otp END) AS otp_mar,
        AVG(dep_delay) AS mean_dep_delay,
        AVG(arr_delay) AS mean_arr_delay,
        QUANTILE_CONT(arr_delay, 0.90) AS p90_arr_delay,
        AVG(GREATEST(COALESCE(dep_delay, 0.0) - 15.0, 0.0) + GREATEST(COALESCE(arr_delay, 0.0) - 15.0, 0.0)) AS mean_billable_delay_leg,
        -- Total Q1 leg sums
        SUM(distance) AS total_miles,
        SUM(fuel_maint_cost) AS total_fuel_maint_cost,
        SUM(depr_ins_cost) AS total_depr_ins_cost,
        SUM(airport_cost) AS total_airport_cost,
        SUM(dep_delay_cost) AS total_dep_delay_cost,
        SUM(arr_delay_cost) AS total_arr_delay_cost,
        SUM(dep_delay_cost + arr_delay_cost) AS total_delay_cost,
        SUM(fuel_maint_cost + depr_ins_cost + airport_cost + dep_delay_cost + arr_delay_cost) AS total_cost,
        SUM(bag_rev) AS total_bag_rev,
        -- Per-leg means & SDs for uncertainty
        AVG(fuel_maint_cost + depr_ins_cost + airport_cost + dep_delay_cost + arr_delay_cost) AS mean_leg_cost,
        STDDEV_SAMP(fuel_maint_cost + depr_ins_cost + airport_cost + dep_delay_cost + arr_delay_cost) AS sd_leg_cost,
        -- Non-diverted sums for sensitivity
        COUNT(*) FILTER (WHERE is_diverted = 0) AS nondiv_legs,
        SUM(fuel_maint_cost + depr_ins_cost + airport_cost + dep_delay_cost + arr_delay_cost) FILTER (WHERE is_diverted = 0) AS nondiv_total_cost,
        SUM(bag_rev) FILTER (WHERE is_diverted = 0) AS nondiv_bag_rev,
        AVG(occ) FILTER (WHERE is_diverted = 0) AS nondiv_avg_occ,
        -- Directional averages for strict paired RT sensitivity
        AVG(occ) FILTER (WHERE ORIGIN = ap_a) AS avg_occ_ab,
        AVG(occ) FILTER (WHERE ORIGIN = ap_b) AS avg_occ_ba,
        AVG(fuel_maint_cost + depr_ins_cost + airport_cost + dep_delay_cost + arr_delay_cost) FILTER (WHERE ORIGIN = ap_a) AS mean_cost_ab,
        AVG(fuel_maint_cost + depr_ins_cost + airport_cost + dep_delay_cost + arr_delay_cost) FILTER (WHERE ORIGIN = ap_b) AS mean_cost_ba
    FROM leg_calc
    GROUP BY 1
)
SELECT
    a.*,
    LEAST(a.sz_a, a.sz_b) || '-' || GREATEST(a.sz_a, a.sz_b) AS airport_pair_type,
    a.fee_a + a.fee_b AS rt_airport_fee,
    c.sched_legs,
    c.canc_legs,
    c.cancel_rate,
    h.n_carriers,
    h.carrier_hhi,
    h.top_carrier_share
FROM agg a
JOIN canc_stats c USING (route)
JOIN hhi_tbl h USING (route)
""")

# 5. Master route table combining flights + fares + utilization
master = con.execute("""
SELECT
    f.*,
    t.tk_rows_prim,
    t.tk_pax_prim,
    t.fare_prim,
    t.tk_pax_comm,
    t.fare_comm,
    t.fare_uncapped,
    t.fare_unwt,
    w.fare_wmed,
    t.award_pax_share,
    t.n_gt5000,
    t.max_raw_fare,
    t.fare_se_cluster,
    t.fare_se_pax
FROM route_flights f
LEFT JOIN route_fares t USING (route)
LEFT JOIN wmed_df w USING (route)
""").fetchdf()

# Derived economics (leg-sum primary accounting: each leg carries occ*200*(fare/2) = 100*occ*fare ticket rev)
# Note: SUM(100 * occ * fare) = total_legs * 100 * avg_occ * fare = rt_equiv_half * 200 * avg_occ * fare
def compute_economics(df, fare_col, suffix):
    fare = df[fare_col]
    tk_rev = df["total_legs"] * 100.0 * df["avg_occ"] * fare
    tot_rev = tk_rev + df["total_bag_rev"]
    tot_prof = tot_rev - df["total_cost"]
    prof_per_rt = tot_prof / df["rt_equiv_half"]
    # Also shrunk occupancy (0.65) profit per RT for forward-looking projection!
    rev_per_rt_shrunk = 200.0 * 0.65 * (fare + 35.0)
    cost_per_rt = df["total_cost"] / df["rt_equiv_half"]
    prof_per_rt_shrunk = rev_per_rt_shrunk - cost_per_rt
    df[f"tk_rev_{suffix}"] = tk_rev
    df[f"tot_rev_{suffix}"] = tot_rev
    df[f"tot_prof_{suffix}"] = tot_prof
    df[f"prof_per_rt_{suffix}"] = prof_per_rt
    df[f"prof_per_rt_shrunk_{suffix}"] = prof_per_rt_shrunk
    return df

master = compute_economics(master, "fare_prim", "prim")
master = compute_economics(master, "fare_comm", "comm")
master = compute_economics(master, "fare_uncapped", "uncap")
master = compute_economics(master, "fare_unwt", "unwt")
master = compute_economics(master, "fare_wmed", "wmed")

# Strict paired accounting (min(legs_ab, legs_ba)) for primary fare
master["rt_rev_paired_prim"] = (100.0 * (master["avg_occ_ab"] + master["avg_occ_ba"]) * master["fare_prim"]) + (3500.0 * (master["avg_occ_ab"] + master["avg_occ_ba"]))
master["rt_cost_paired"] = master["mean_cost_ab"] + master["mean_cost_ba"]
master["tot_prof_paired_prim"] = master["rt_pairs_min"] * (master["rt_rev_paired_prim"] - master["rt_cost_paired"])

# Non-diverted accounting
master["tot_prof_nondiv_prim"] = (master["nondiv_legs"] * 100.0 * master["nondiv_avg_occ"] * master["fare_prim"] + master["nondiv_bag_rev"]) - master["nondiv_total_cost"]

# Haul band & empirical aircraft quarterly capacity
def get_haul(d):
    if d < 500: return "<500"
    if d < 1000: return "500-999"
    if d < 1500: return "1000-1499"
    if d < 2000: return "1500-1999"
    return "2000+"

master["haul_band"] = master["avg_dist_oneway"].apply(get_haul)
master["ac_rt_qtr"] = master["haul_band"].map(util_map)
master["ac_share_of_mkt"] = master["ac_rt_qtr"] / master["rt_equiv_half"]

# Per-RT unit economics (primary)
master["rev_per_rt_prim"] = master["tot_rev_prim"] / master["rt_equiv_half"]
master["cost_per_rt"] = master["total_cost"] / master["rt_equiv_half"]
master["margin_pct_prim"] = 100.0 * master["tot_prof_prim"] / master["tot_rev_prim"]
master["fuel_cost_per_rt"] = master["total_fuel_maint_cost"] / master["rt_equiv_half"]
master["depr_cost_per_rt"] = master["total_depr_ins_cost"] / master["rt_equiv_half"]
master["delay_cost_per_rt"] = master["total_delay_cost"] / master["rt_equiv_half"]
master["airport_cost_per_rt"] = master["total_airport_cost"] / master["rt_equiv_half"]

# Profit per RT excluding $1.18/mi Depreciation/Insurance/Other bundle (for Q4 cash-flow sensitivity)
master["prof_per_rt_ex_depr"] = master["prof_per_rt_prim"] + master["depr_cost_per_rt"]

# Breakeven flights ($90M) & estimated quarterly/annual profit per dedicated aircraft
master["be_rts_prim"] = np.where(master["prof_per_rt_prim"] > 0, 90_000_000.0 / master["prof_per_rt_prim"], np.nan)
master["be_rts_shrunk"] = np.where(master["prof_per_rt_shrunk_prim"] > 0, 90_000_000.0 / master["prof_per_rt_shrunk_prim"], np.nan)
master["be_rts_ex_depr"] = np.where(master["prof_per_rt_ex_depr"] > 0, 90_000_000.0 / master["prof_per_rt_ex_depr"], np.nan)
master["ac_qtr_prof_prim"] = master["prof_per_rt_prim"] * master["ac_rt_qtr"]
master["ac_qtr_prof_shrunk"] = master["prof_per_rt_shrunk_prim"] * master["ac_rt_qtr"]
master["be_years_prim"] = np.where(master["ac_qtr_prof_prim"] > 0, 90_000_000.0 / (4.0 * master["ac_qtr_prof_prim"]), np.nan)
master["be_years_shrunk"] = np.where(master["ac_qtr_prof_shrunk"] > 0, 90_000_000.0 / (4.0 * master["ac_qtr_prof_shrunk"]), np.nan)

# Uncertainty (SE of profit per RT): combines fare cluster SE, occupancy sampling SE, and leg cost SE
# Profit/RT = 200*occ*(fare + 35) - 2*mean_leg_cost
# Var(Profit/RT) ~= (200*occ)^2 * Var(fare) + (200*(fare+35))^2 * (var_occ / total_legs) + 4 * (var_leg_cost / total_legs)
var_from_fare = (200.0 * master["avg_occ"] * master["fare_se_cluster"]) ** 2
var_from_occ = ((200.0 * (master["fare_prim"] + 35.0)) ** 2) * ((master["sd_occ"] ** 2) / master["total_legs"])
var_from_cost = 4.0 * ((master["sd_leg_cost"] ** 2) / master["total_legs"])
master["se_prof_per_rt"] = np.sqrt(var_from_fare + var_from_occ + var_from_cost)
master["ci95_prof_per_rt"] = 1.96 * master["se_prof_per_rt"]
# For forward-looking (shrunk occ = 0.65), fare + cost uncertainty (no historical occ noise)
master["se_prof_per_rt_shrunk"] = np.sqrt((200.0 * 0.65 * master["fare_se_cluster"]) ** 2 + var_from_cost)

# Save full master CSV to scratch
master.to_csv(SCRATCH / "06_master_routes.csv", index=False)

# ---- REPORT SUMMARY OUTPUT ----
lines = []
def log(s=""):
    lines.append(str(s))
    print(s)

log("======================================================================")
log("Q1: TOP 15 BUSIEST ROUND-TRIP ROUTES (US MED/LARGE, NON-CANCELED, Q1 2019)")
log("======================================================================")
q1 = master.sort_values("rt_equiv_half", ascending=False).head(15)
q1_cols = ["route", "city_a", "city_b", "airport_pair_type", "legs_ab", "legs_ba", "rt_equiv_half", "rt_pairs_min", "n_carriers", "avg_dist_oneway", "otp_rate", "cancel_rate"]
log(q1[q1_cols].to_string(index=False))

# Check if ranking differs between rt_equiv_half vs rt_pairs_min or US+territories
q1_min = master.sort_values("rt_pairs_min", ascending=False).head(12)["route"].tolist()
q1_half = master.sort_values("rt_equiv_half", ascending=False).head(12)["route"].tolist()
log(f"\nQ1 Top-10 match (half vs min): same_order={q1_half[:10] == q1_min[:10]}, same_set={set(q1_half[:10]) == set(q1_min[:10])}")
if q1_half[:10] != q1_min[:10]:
    log(f"  half[:10]: {q1_half[:10]}")
    log(f"  min[:10] : {q1_min[:10]}")

# Check US territories impact on Q1
terr_top = con.execute("""
    SELECT LEAST(f.ORIGIN, f.DESTINATION) || '-' || GREATEST(f.ORIGIN, f.DESTINATION) AS route,
           o.ISO_COUNTRY || '-' || d.ISO_COUNTRY AS countries,
           COUNT(*) / 2.0 AS rt_equiv
    FROM flights_clean f
    JOIN us_terr_ap o ON f.ORIGIN = o.IATA_CODE
    JOIN us_terr_ap d ON f.DESTINATION = d.IATA_CODE
    WHERE f.cancelled = 0 AND (o.ISO_COUNTRY != 'US' OR d.ISO_COUNTRY != 'US')
    GROUP BY 1, 2 ORDER BY rt_equiv DESC LIMIT 5
""").fetchdf()
log("\nTop 5 US-Territory routes by volume (checking if any enter Top 10):")
log(terr_top.to_string(index=False))

log("\n======================================================================")
log("Q2: TOP 15 MOST PROFITABLE ROUND-TRIP ROUTES (PRIMARY: PAX-WT FARE <= $5,000)")
log("======================================================================")
q2 = master.dropna(subset=["tot_prof_prim"]).sort_values("tot_prof_prim", ascending=False).head(15)
q2_view = q2[["route", "airport_pair_type", "rt_equiv_half", "fare_prim", "tk_pax_prim", "avg_occ", "avg_dist_oneway",
              "tot_rev_prim", "total_cost", "tot_prof_prim", "prof_per_rt_prim", "margin_pct_prim", "otp_rate", "n_carriers"]].copy()
for c in ["tot_rev_prim", "total_cost", "tot_prof_prim"]:
    q2_view[c] = (q2_view[c] / 1e6).round(2)
q2_view["fare_prim"] = q2_view["fare_prim"].round(1)
q2_view["avg_occ"] = (q2_view["avg_occ"] * 100).round(1)
q2_view["prof_per_rt_prim"] = q2_view["prof_per_rt_prim"].round(0)
q2_view["margin_pct_prim"] = q2_view["margin_pct_prim"].round(1)
q2_view["otp_rate"] = (q2_view["otp_rate"] * 100).round(1)
log("(tot_rev, total_cost, tot_prof in $M)")
log(q2_view.to_string(index=False))

log("\n--- Q2 SENSITIVITY MATRIX: TOP 10 ROUTES ACROSS ALTERNATIVE SPECIFICATIONS ---")
specs = {
    "Primary (pax-wt <=5k)": "tot_prof_prim",
    "Commercial ($50-5k)": "tot_prof_comm",
    "Uncapped (pax-wt all)": "tot_prof_uncap",
    "Unweighted (<=5k)": "tot_prof_unwt",
    "Weighted Median (<=5k)": "tot_prof_wmed",
    "Paired min(AB,BA)": "tot_prof_paired_prim",
    "Excl Diverted": "tot_prof_nondiv_prim",
}
prim_top10 = set(master.dropna(subset=["tot_prof_prim"]).sort_values("tot_prof_prim", ascending=False).head(10)["route"])
for label, col in specs.items():
    top10 = master.dropna(subset=[col]).sort_values(col, ascending=False).head(10)
    rlist = top10["route"].tolist()
    overlap = len(prim_top10.intersection(rlist))
    log(f"  {label:24s} (overlap={overlap}/10): {', '.join(rlist)}")

log("\n======================================================================")
log("Q3: PRE-COMMITTED ELIGIBLE UNIVERSE & CANDIDATE RANKINGS")
log("======================================================================")
# Apply pre-committed screens
elig = master[
    (master["legs_ab"] > 0) &
    (master["legs_ba"] > 0) &
    (master["active_months"] == 3) &
    (master["rt_equiv_half"] >= 250.0) &
    (master["tk_pax_prim"] >= 100.0) &
    (master["otp_rate"] >= 0.781) &
    (master["cancel_rate"] < 0.030) &
    (master["prof_per_rt_prim"] > 0)
].copy()

log(f"Total US med/large routes: {len(master)}")
log(f"  Bidirectional & active 3 months: {len(master[(master['legs_ab']>0)&(master['legs_ba']>0)&(master['active_months']==3)])}")
log(f"  + >=250 RTs in Q1: {len(master[(master['legs_ab']>0)&(master['legs_ba']>0)&(master['active_months']==3)&(master['rt_equiv_half']>=250)])}")
log(f"  + >=100 valid ticket pax: {len(master[(master['legs_ab']>0)&(master['legs_ba']>0)&(master['active_months']==3)&(master['rt_equiv_half']>=250)&(master['tk_pax_prim']>=100)])}")
log(f"  + OTP >= 78.1% & cancel < 3.0% & profit > 0 (ELIGIBLE): {len(elig)}")

def fmt_q3(df):
    v = df[["route", "city_a", "city_b", "airport_pair_type", "rt_equiv_half", "tk_pax_prim", "n_carriers", "avg_dist_oneway",
            "fare_prim", "avg_occ", "otp_rate", "cancel_rate", "prof_per_rt_prim", "ci95_prof_per_rt", "prof_per_rt_shrunk_prim",
            "be_rts_prim", "ac_rt_qtr", "ac_qtr_prof_prim", "be_years_prim", "ac_share_of_mkt", "tot_prof_prim"]].copy()
    v["fare_prim"] = v["fare_prim"].round(1)
    v["avg_occ"] = (v["avg_occ"]*100).round(1)
    v["otp_rate"] = (v["otp_rate"]*100).round(1)
    v["cancel_rate"] = (v["cancel_rate"]*100).round(2)
    v["prof_per_rt_prim"] = v["prof_per_rt_prim"].round(0)
    v["ci95_prof_per_rt"] = v["ci95_prof_per_rt"].round(0)
    v["prof_per_rt_shrunk_prim"] = v["prof_per_rt_shrunk_prim"].round(0)
    v["be_rts_prim"] = v["be_rts_prim"].round(0)
    v["ac_qtr_prof_prim"] = (v["ac_qtr_prof_prim"]/1e6).round(2)
    v["be_years_prim"] = v["be_years_prim"].round(2)
    v["ac_share_of_mkt"] = (v["ac_share_of_mkt"]*100).round(1)
    v["tot_prof_prim"] = (v["tot_prof_prim"]/1e6).round(2)
    return v

log("\n--- Q3 VIEW A: TOP 15 ELIGIBLE BY 1-AIRCRAFT QUARTERLY PROFIT (FASTEST CALENDAR PAYBACK) ---")
log(fmt_q3(elig.sort_values("ac_qtr_prof_prim", ascending=False).head(15)).to_string(index=False))

log("\n--- Q3 VIEW B: TOP 15 ELIGIBLE BY PROFIT PER ROUND TRIP (FEWEST BREAKEVEN FLIGHTS) ---")
log(fmt_q3(elig.sort_values("prof_per_rt_prim", ascending=False).head(15)).to_string(index=False))

log("\n--- Q3 VIEW C: TOP 15 ELIGIBLE BY Q1 TOTAL MARKET PROFIT ---")
log(fmt_q3(elig.sort_values("tot_prof_prim", ascending=False).head(15)).to_string(index=False))

log("\n--- NEAREST EXCLUDED HIGH-PROFIT ROUTES (WHY THEY FAILED PRE-COMMITTED SCREENS) ---")
excl = master[~master["route"].isin(elig["route"]) & (master["prof_per_rt_prim"] > 0)].copy()
def fail_reason(r):
    reasons = []
    if r["legs_ab"] == 0 or r["legs_ba"] == 0 or r["active_months"] < 3:
        reasons.append(f"months={int(r['active_months'])}")
    if r["rt_equiv_half"] < 250:
        reasons.append(f"RT={r['rt_equiv_half']:.0f}<250")
    if pd.isna(r["tk_pax_prim"]) or r["tk_pax_prim"] < 100:
        reasons.append(f"pax={0 if pd.isna(r['tk_pax_prim']) else r['tk_pax_prim']:.0f}<100")
    if r["otp_rate"] < 0.781:
        reasons.append(f"OTP={r['otp_rate']*100:.1f}%<78.1%")
    if r["cancel_rate"] >= 0.030:
        reasons.append(f"canc={r['cancel_rate']*100:.2f}%>=3.0%")
    return "; ".join(reasons)

excl["fail_reason"] = excl.apply(fail_reason, axis=1)
log("Top 12 excluded by 1-Aircraft Quarterly Profit (with >= 100 RTs and >= 50 pax):")
excl_big = excl[(excl["rt_equiv_half"] >= 100) & (excl["tk_pax_prim"] >= 50)]
log(excl_big.sort_values("ac_qtr_prof_prim", ascending=False).head(12)[
    ["route", "airport_pair_type", "rt_equiv_half", "tk_pax_prim", "fare_prim", "otp_rate", "cancel_rate", "prof_per_rt_prim", "ac_qtr_prof_prim", "tot_prof_prim", "fail_reason"]
].to_string(index=False))

log("\nTop 10 excluded by Total Market Profit:")
log(excl.sort_values("tot_prof_prim", ascending=False).head(10)[
    ["route", "airport_pair_type", "rt_equiv_half", "tk_pax_prim", "fare_prim", "otp_rate", "cancel_rate", "prof_per_rt_prim", "ac_qtr_prof_prim", "tot_prof_prim", "fail_reason"]
].to_string(index=False))

(SCRATCH / "06_core_analysis_summary.txt").write_text("\n".join(lines))
print(f"\nSaved full summary to {SCRATCH / '06_core_analysis_summary.txt'}")
