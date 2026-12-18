import csv
import duckdb
import json
import math
import numpy as np
import pandas as pd
from pathlib import Path
from scipy.optimize import minimize

DATA_DIR = Path("scratch/data")
SCRATCH = Path("scratch")

con = duckdb.connect(":memory:")
con.execute(f"CREATE VIEW airports_raw AS SELECT * FROM read_csv('{DATA_DIR}/Airport_Codes.csv', all_varchar=true, header=true)")
con.execute(f"CREATE VIEW flights_raw AS SELECT * FROM read_csv('{DATA_DIR}/Flights.csv', all_varchar=true, header=true)")
con.execute(f"CREATE VIEW tickets_raw AS SELECT * FROM read_csv('{DATA_DIR}/Tickets.csv', all_varchar=true, header=true)")

MAINLINE = ("WN", "DL", "AA", "UA", "B6", "AS", "NK", "F9", "G4", "HA")
LEGACY_HUB = ("AA", "DL", "UA")
BUNDLED_P2P = ("WN", "AS", "B6", "HA")
ULCC = ("F9", "NK", "G4")

# ==============================================================================
# 1. CLEAN BASE TABLES
# ==============================================================================
con.execute("""
CREATE TEMP TABLE us_ap AS
SELECT
    IATA_CODE, TYPE, NAME, MUNICIPALITY,
    CASE WHEN TYPE = 'large_airport' THEN 10000.0 ELSE 5000.0 END AS landing_fee,
    CASE WHEN TYPE = 'large_airport' THEN 'L' ELSE 'M' END AS sz
FROM airports_raw
WHERE ISO_COUNTRY = 'US'
  AND TYPE IN ('medium_airport', 'large_airport')
  AND IATA_CODE IS NOT NULL AND TRIM(IATA_CODE) != ''
""")

con.execute(f"""
CREATE TEMP TABLE fl_us_all AS
SELECT
    TRY_STRPTIME(f.FL_DATE, '%Y-%m-%d')::DATE AS fl_date,
    EXTRACT(MONTH FROM TRY_STRPTIME(f.FL_DATE, '%Y-%m-%d')::DATE) AS fl_month,
    f.OP_CARRIER,
    CASE WHEN f.OP_CARRIER IN {MAINLINE} THEN 1 ELSE 0 END AS is_mainline,
    f.TAIL_NUM,
    f.OP_CARRIER_FL_NUM,
    f.ORIGIN,
    f.DESTINATION,
    LEAST(f.ORIGIN, f.DESTINATION) AS ap_a,
    GREATEST(f.ORIGIN, f.DESTINATION) AS ap_b,
    LEAST(f.ORIGIN, f.DESTINATION) || '-' || GREATEST(f.ORIGIN, f.DESTINATION) AS route,
    TRY_CAST(f.DEP_DELAY AS DOUBLE) AS dep_delay,
    TRY_CAST(f.ARR_DELAY AS DOUBLE) AS arr_delay,
    TRY_CAST(f.CANCELLED AS DOUBLE) AS cancelled,
    TRY_CAST(f.AIR_TIME AS DOUBLE) AS air_time,
    TRY_CAST(f.DISTANCE AS DOUBLE) AS distance,
    TRY_CAST(f.OCCUPANCY_RATE AS DOUBLE) AS occ,
    o.sz AS orig_sz, o.landing_fee AS orig_fee, o.MUNICIPALITY AS orig_city,
    d.sz AS dest_sz, d.landing_fee AS dest_fee, d.MUNICIPALITY AS dest_city
FROM flights_raw f
JOIN us_ap o ON f.ORIGIN = o.IATA_CODE
JOIN us_ap d ON f.DESTINATION = d.IATA_CODE
WHERE regexp_matches(f.FL_DATE, '^[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}$')
""")

# Tickets: exact dedup, parse currency, filter US med/large
con.execute("""
CREATE TEMP TABLE tk_us_all AS
WITH dedup AS (
    SELECT DISTINCT
        ITIN_ID, ORIGIN, DESTINATION, ROUNDTRIP, REPORTING_CARRIER,
        TRY_CAST(PASSENGERS AS DOUBLE) AS pax,
        TRY_CAST(REPLACE(REPLACE(TRIM(ITIN_FARE), '$', ''), ' ', '') AS DOUBLE) AS fare
    FROM tickets_raw
)
SELECT
    d.*,
    LEAST(d.ORIGIN, d.DESTINATION) || '-' || GREATEST(d.ORIGIN, d.DESTINATION) AS route
FROM dedup d
JOIN us_ap o ON d.ORIGIN = o.IATA_CODE
JOIN us_ap dst ON d.DESTINATION = dst.IATA_CODE
""")

con.execute("CREATE TEMP TABLE tk_rt AS SELECT * FROM tk_us_all WHERE ROUNDTRIP = '1.0'")

# ==============================================================================
# 2. UNBIASED DIRECT NLS AIRCRAFT UTILIZATION MODEL (FIXES BLOCKER 1)
# ==============================================================================
tails_df = con.execute(f"""
    WITH fl AS (
        SELECT
            TRY_STRPTIME(FL_DATE, '%Y-%m-%d')::DATE AS fl_date,
            TAIL_NUM, OP_CARRIER,
            CASE WHEN OP_CARRIER IN {MAINLINE} THEN 1 ELSE 0 END AS is_ml,
            TRY_CAST(AIR_TIME AS DOUBLE) AS air_time,
            TRY_CAST(DISTANCE AS DOUBLE) AS distance
        FROM flights_raw
        WHERE regexp_matches(FL_DATE, '^[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}$')
          AND TRY_CAST(CANCELLED AS DOUBLE) = 0
          AND TAIL_NUM IS NOT NULL
          AND TRY_CAST(AIR_TIME AS DOUBLE) > 0 AND TRY_CAST(AIR_TIME AS DOUBLE) < 1000
    ),
    td AS (
        SELECT TAIL_NUM, fl_date, MAX(is_ml) AS is_ml, ANY_VALUE(OP_CARRIER) AS carrier,
               COUNT(*) AS legs, SUM(air_time) AS air_m, AVG(distance) AS dist
        FROM fl GROUP BY 1, 2
    )
    SELECT TAIL_NUM, MAX(is_ml) AS is_ml, ANY_VALUE(carrier) AS carrier,
           COUNT(DISTINCT fl_date) AS active_days,
           SUM(legs) / 2.0 AS rt_qtr,
           SUM(air_m) / SUM(legs) AS avg_air_min,
           AVG(dist) AS avg_dist
    FROM td GROUP BY 1 HAVING COUNT(DISTINCT fl_date) >= 60
""").fetchdf()

def fit_nls(df):
    x, y = df["avg_air_min"].to_numpy(), df["rt_qtr"].to_numpy()
    res = minimize(lambda p: 1e18 if (p[0] <= 0 or p[1] <= 0) else float(np.mean((y - p[0] / (2.0 * (x + p[1]))) ** 2)),
                   [60000.0, 60.0], method="Nelder-Mead")
    return float(res.x[0]), float(res.x[1])

T_all_nls, turn_all_nls = fit_nls(tails_df)
T_ml_nls, turn_ml_nls = fit_nls(tails_df[tails_df["is_ml"] == 1])

def get_haul(d):
    if d < 500: return "<500"
    if d < 1000: return "500-999"
    if d < 1500: return "1000-1499"
    if d < 2000: return "1500-1999"
    return "2000+"

tails_df["haul_band"] = tails_df["avg_dist"].apply(get_haul)
tails_df["pred_nls"] = T_all_nls / (2.0 * (tails_df["avg_air_min"] + turn_all_nls))
util_validation = tails_df.groupby("haul_band").agg(
    n_tails=("TAIL_NUM", "count"),
    obs_med_rt=("rt_qtr", "median"),
    pred_med_rt=("pred_nls", "median"),
    mae_rt=("rt_qtr", lambda s: float(np.mean(np.abs(s - tails_df.loc[s.index, "pred_nls"]))))
).reindex(["<500", "500-999", "1000-1499", "1500-1999", "2000+"])
util_validation["err_pct"] = 100.0 * (util_validation["pred_med_rt"] - util_validation["obs_med_rt"]) / util_validation["obs_med_rt"]

ha_inter = tails_df[(tails_df["carrier"] == "HA") & (tails_df["avg_dist"] < 500)]
ha_inter_med_rt = float(ha_inter["rt_qtr"].median())

# ==============================================================================
# 3. ROUTE-LEVEL FLIGHTS, CARRIER STRUCTURE, AND FARES (FIXES BLOCKERS 2 & 3, MAJOR 9)
# ==============================================================================
# Route flights
rf = con.execute("""
WITH canc AS (
    SELECT route, COUNT(*) AS sched_legs,
           COUNT(*) FILTER (WHERE cancelled = 1) AS canc_legs,
           COUNT(*) FILTER (WHERE cancelled = 1) * 1.0 / COUNT(*) AS cancel_rate
    FROM fl_us_all GROUP BY 1
),
cs AS (
    SELECT route, OP_CARRIER, COUNT(*) AS c_legs
    FROM fl_us_all WHERE cancelled = 0 GROUP BY 1, 2
),
dom AS (
    SELECT route,
           COUNT(DISTINCT OP_CARRIER) AS n_carriers,
           SUM(POWER(c_legs * 1.0 / tot_legs, 2)) AS carrier_hhi,
           MAX(c_legs * 1.0 / tot_legs) AS dom_share,
           ARG_MAX(OP_CARRIER, c_legs) AS dom_carrier,
           STRING_AGG(OP_CARRIER || ':' || CAST(ROUND(100.0 * c_legs / tot_legs, 0) AS INT) || '%', ',' ORDER BY c_legs DESC) AS carrier_mix
    FROM (SELECT route, OP_CARRIER, c_legs, SUM(c_legs) OVER (PARTITION BY route) AS tot_legs FROM cs)
    GROUP BY 1
),
leg AS (
    SELECT
        route, ap_a, ap_b, ORIGIN, DESTINATION, fl_month, is_mainline,
        orig_sz, dest_sz, orig_fee, dest_fee, orig_city, dest_city,
        distance, air_time, dep_delay, arr_delay, occ,
        8.00 * distance AS fuel_cost,
        1.18 * distance AS depr_cost,
        dest_fee AS airport_cost,
        75.0 * GREATEST(COALESCE(dep_delay, 0.0) - 15.0, 0.0) AS dep_del_cost,
        75.0 * GREATEST(COALESCE(arr_delay, 0.0) - 15.0, 0.0) AS arr_del_cost,
        3500.0 * occ AS bag_rev,
        CASE WHEN dep_delay <= 15.0 AND arr_delay IS NOT NULL AND arr_delay <= 15.0 THEN 1.0 ELSE 0.0 END AS is_otp,
        CASE WHEN arr_delay IS NULL THEN 1 ELSE 0 END AS is_diverted
    FROM fl_us_all WHERE cancelled = 0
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
        AVG(is_mainline) AS mainline_share,
        SUM(is_diverted) AS diverted_legs,
        AVG(distance) AS avg_dist_oneway,
        AVG(air_time) AS avg_air_time,
        AVG(occ) AS avg_occ,
        STDDEV_SAMP(occ) AS sd_occ,
        AVG(is_otp) AS otp_rate,
        AVG(CASE WHEN fl_month = 1 THEN is_otp END) AS otp_jan,
        AVG(CASE WHEN fl_month = 2 THEN is_otp END) AS otp_feb,
        AVG(CASE WHEN fl_month = 3 THEN is_otp END) AS otp_mar,
        SUM(fuel_cost) AS total_fuel_maint_cost,
        SUM(depr_cost) AS total_depr_ins_cost,
        SUM(airport_cost) AS total_airport_cost,
        SUM(dep_del_cost + arr_del_cost) AS total_delay_cost,
        SUM(fuel_cost + depr_cost + airport_cost + dep_del_cost + arr_del_cost) AS total_cost,
        SUM(bag_rev) AS total_bag_rev,
        STDDEV_SAMP(fuel_cost + depr_cost + airport_cost + dep_del_cost + arr_del_cost) AS sd_leg_cost,
        -- Non-diverted sums
        COUNT(*) FILTER (WHERE is_diverted = 0) AS nondiv_legs,
        AVG(occ) FILTER (WHERE is_diverted = 0) AS nondiv_avg_occ,
        SUM(bag_rev) FILTER (WHERE is_diverted = 0) AS nondiv_bag_rev,
        SUM(fuel_cost + depr_cost + airport_cost + dep_del_cost + arr_del_cost) FILTER (WHERE is_diverted = 0) AS nondiv_total_cost,
        -- Directional averages for strict paired check
        AVG(occ) FILTER (WHERE ORIGIN = ap_a) AS avg_occ_ab,
        AVG(occ) FILTER (WHERE ORIGIN = ap_b) AS avg_occ_ba,
        AVG(fuel_cost + depr_cost + airport_cost + dep_del_cost + arr_del_cost) FILTER (WHERE ORIGIN = ap_a) AS mean_cost_ab,
        AVG(fuel_cost + depr_cost + airport_cost + dep_del_cost + arr_del_cost) FILTER (WHERE ORIGIN = ap_b) AS mean_cost_ba
    FROM leg GROUP BY 1
)
SELECT
    a.*,
    LEAST(a.sz_a, a.sz_b) || '-' || GREATEST(a.sz_a, a.sz_b) AS airport_pair_type,
    a.fee_a + a.fee_b AS rt_airport_fee,
    c.sched_legs, c.canc_legs, c.cancel_rate,
    d.n_carriers, d.carrier_hhi, d.dom_share, d.dom_carrier, d.carrier_mix
FROM agg a
JOIN canc c USING (route)
JOIN dom d USING (route)
""").fetchdf()

# Route fares (including exact DB1B passenger frequency-bucket SE, carrier breakdown, and clean O&D pax!)
tk_stats = con.execute(f"""
WITH base AS (
    SELECT
        route,
        COUNT(*) FILTER (WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000) AS tk_rows_prim,
        SUM(pax) FILTER (WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000) AS tk_pax_prim,
        SUM(pax * fare) FILTER (WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000) /
            NULLIF(SUM(pax) FILTER (WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000), 0) AS fare_prim,
        SUM(pax * fare) FILTER (WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare >= 50 AND fare <= 5000) /
            NULLIF(SUM(pax) FILTER (WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare >= 50 AND fare <= 5000), 0) AS fare_comm,
        SUM(pax * fare) FILTER (WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0) /
            NULLIF(SUM(pax) FILTER (WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0), 0) AS fare_uncapped,
        AVG(fare) FILTER (WHERE fare IS NOT NULL AND fare >= 0 AND fare <= 5000) AS fare_unwt,
        -- Carrier group fares
        SUM(pax) FILTER (WHERE REPORTING_CARRIER IN {LEGACY_HUB} AND pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000) AS leg_tk_pax,
        SUM(pax * fare) FILTER (WHERE REPORTING_CARRIER IN {LEGACY_HUB} AND pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000) /
            NULLIF(SUM(pax) FILTER (WHERE REPORTING_CARRIER IN {LEGACY_HUB} AND pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000), 0) AS leg_tk_fare,
        SUM(pax) FILTER (WHERE REPORTING_CARRIER IN {BUNDLED_P2P} AND pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000) AS p2p_tk_pax,
        SUM(pax * fare) FILTER (WHERE REPORTING_CARRIER IN {BUNDLED_P2P} AND pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000) /
            NULLIF(SUM(pax) FILTER (WHERE REPORTING_CARRIER IN {BUNDLED_P2P} AND pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000), 0) AS p2p_tk_fare,
        SUM(pax * fare) FILTER (WHERE REPORTING_CARRIER IN {BUNDLED_P2P} AND pax IS NOT NULL AND fare IS NOT NULL AND fare >= 50 AND fare <= 5000) /
            NULLIF(SUM(pax) FILTER (WHERE REPORTING_CARRIER IN {BUNDLED_P2P} AND pax IS NOT NULL AND fare IS NOT NULL AND fare >= 50 AND fare <= 5000), 0) AS p2p_tk_fare_comm,
        SUM(pax) FILTER (WHERE REPORTING_CARRIER IN {ULCC} AND pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000) AS ulcc_tk_pax,
        SUM(pax * fare) FILTER (WHERE REPORTING_CARRIER IN {ULCC} AND pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000) /
            NULLIF(SUM(pax) FILTER (WHERE REPORTING_CARRIER IN {ULCC} AND pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000), 0) AS ulcc_tk_fare
    FROM tk_rt GROUP BY 1
),
se_pool AS (
    SELECT t.route,
           SQRT(SUM(t.pax * POWER(t.fare - b.fare_prim, 2)) / NULLIF(ANY_VALUE(b.tk_pax_prim) * (ANY_VALUE(b.tk_pax_prim) - 1.0), 0)) AS fare_se_bucket
    FROM tk_rt t JOIN base b USING (route)
    WHERE t.pax IS NOT NULL AND t.fare IS NOT NULL AND t.fare >= 0 AND t.fare <= 5000
    GROUP BY 1
),
se_p2p AS (
    SELECT t.route,
           SQRT(SUM(t.pax * POWER(t.fare - b.p2p_tk_fare, 2)) / NULLIF(ANY_VALUE(b.p2p_tk_pax) * (ANY_VALUE(b.p2p_tk_pax) - 1.0), 0)) AS p2p_se_bucket
    FROM tk_rt t JOIN base b USING (route)
    WHERE t.REPORTING_CARRIER IN {BUNDLED_P2P} AND t.pax IS NOT NULL AND t.fare IS NOT NULL AND t.fare >= 0 AND t.fare <= 5000
    GROUP BY 1
),
od_clean AS (
    SELECT route,
           SUM(CASE WHEN ROUNDTRIP = '1.0' THEN pax ELSE 0.5 * pax END) AS tk_rt_eq_clean
    FROM tk_us_all
    WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000
    GROUP BY 1
)
SELECT b.*, sp.fare_se_bucket, s2.p2p_se_bucket, oc.tk_rt_eq_clean
FROM base b
LEFT JOIN se_pool sp USING (route)
LEFT JOIN se_p2p s2 USING (route)
LEFT JOIN od_clean oc USING (route)
""").fetchdf()

# Exact interpolated weighted median per route
tk_pairs = con.execute("""
    SELECT route, fare, pax FROM tk_rt
    WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000
    ORDER BY route, fare
""").fetchdf()
wmed = {}
for route, grp in tk_pairs.groupby("route", sort=False):
    f, w = grp["fare"].to_numpy(), grp["pax"].to_numpy()
    cum = np.cumsum(w)
    half = cum[-1] * 0.5
    i_lo = int(np.searchsorted(cum, half, side="left"))
    i_hi = int(np.searchsorted(cum, half, side="right"))
    if i_lo < len(f) and cum[i_lo] == half and i_hi < len(f):
        wmed[route] = 0.5 * (float(f[i_lo]) + float(f[i_hi]))
    else:
        wmed[route] = float(f[min(i_lo, len(f) - 1)])
wmed_df = pd.DataFrame({"route": list(wmed.keys()), "fare_wmed": list(wmed.values())})

m = rf.merge(tk_stats, on="route", how="left").merge(wmed_df, on="route", how="left")

# Measure empirical system-wide bundled P2P vs Legacy discounts directly from m!
h2h = m[(m["leg_tk_pax"] >= 30) & (m["p2p_tk_pax"] >= 30)].copy()
h2h["gap"] = (h2h["p2p_tk_fare"] - h2h["leg_tk_fare"]) / h2h["leg_tk_fare"]
h2h["is_fortress"] = h2h["dom_carrier"].isin(LEGACY_HUB) & (h2h["dom_share"] >= 0.70)
n_fortress_h2h = int(h2h["is_fortress"].sum())
n_comp_h2h = int((~h2h["is_fortress"]).sum())
med_fortress_disc = float(h2h.loc[h2h["is_fortress"], "gap"].median())
med_nonfortress_disc = float(h2h.loc[~h2h["is_fortress"], "gap"].median())

# Measure pure P2P sampling rate on WN:100% / HA:100% routes (>=250 RTs, >=200 pax)
m_fl_rt_pax = m["rt_equiv_half"] * 200.0 * m["avg_occ"]
m_tk_all_pct = 100.0 * m["tk_rt_eq_clean"] / m_fl_rt_pax
pure_p2p_mask = m["carrier_mix"].str.contains("^WN:100%|^HA:100%", regex=True, na=False) & (m["rt_equiv_half"] >= 250) & (m["tk_pax_prim"] >= 200)
pure_p2p_mean_rate = float(m_tk_all_pct[pure_p2p_mask].mean()) / 100.0
pure_p2p_med_rate = float(m_tk_all_pct[pure_p2p_mask].median()) / 100.0
pure_p2p_p90_rate = float(m_tk_all_pct[pure_p2p_mask].quantile(0.90)) / 100.0
jfk_lax_rate = float(m_tk_all_pct[m["route"] == "JFK-LAX"].iloc[0]) / 100.0  # ~2.31%

# Compute challenger-realizable fares
def calc_chall_fare(r):
    if pd.notna(r["p2p_tk_pax"]) and r["p2p_tk_pax"] >= 30 and pd.notna(r["p2p_tk_fare"]):
        return min(r["fare_prim"], r["p2p_tk_fare"])
    if r["dom_carrier"] in LEGACY_HUB and r["dom_share"] >= 0.70:
        base_f = r["leg_tk_fare"] if pd.notna(r["leg_tk_fare"]) else r["fare_prim"]
        return min(r["fare_prim"], base_f * (1.0 + med_fortress_disc))
    if r["dom_carrier"] in LEGACY_HUB:
        base_f = r["leg_tk_fare"] if pd.notna(r["leg_tk_fare"]) else r["fare_prim"]
        return min(r["fare_prim"], base_f * (1.0 + med_nonfortress_disc))
    return r["fare_prim"]

def calc_chall_comm(r):
    if pd.notna(r["p2p_tk_pax"]) and r["p2p_tk_pax"] >= 30 and pd.notna(r["p2p_tk_fare_comm"]):
        return min(r["fare_comm"], r["p2p_tk_fare_comm"])
    if r["dom_carrier"] in LEGACY_HUB and r["dom_share"] >= 0.70:
        return r["fare_comm"] * (1.0 + med_fortress_disc)
    if r["dom_carrier"] in LEGACY_HUB:
        return r["fare_comm"] * (1.0 + med_nonfortress_disc)
    return r["fare_comm"]

# Assemble derived metrics cleanly in one concat (zero fragmentation warnings!)
METRO_MAP = {
    "HOU": "HOUSTON", "IAH": "HOUSTON", "DAL": "DALLAS", "DFW": "DALLAS",
    "JFK": "NYC", "LGA": "NYC", "EWR": "NYC", "DCA": "DC", "IAD": "DC", "BWI": "DC",
    "ORD": "CHICAGO", "MDW": "CHICAGO", "LAX": "LA", "BUR": "LA", "LGB": "LA", "SNA": "LA", "ONT": "LA",
    "SFO": "BAY", "OAK": "BAY", "SJC": "BAY", "MIA": "SFL", "FLL": "SFL", "PBI": "SFL",
}

d = {}
d["metro_pair"] = m.apply(lambda r: "-".join(sorted([METRO_MAP.get(r["ap_a"], r["ap_a"]), METRO_MAP.get(r["ap_b"], r["ap_b"])])), axis=1)
d["is_slot_l3"] = m["ap_a"].isin(["JFK", "LGA", "DCA"]) | m["ap_b"].isin(["JFK", "LGA", "DCA"])
d["tk_to_fl_all_pct"] = m_tk_all_pct
d["tk_to_fl_rt_pct"] = 100.0 * m["tk_pax_prim"] / m_fl_rt_pax

# Historical Q2 accounting (realized Q1 avg_occ)
for suf, fcol in [("prim", "fare_prim"), ("comm", "fare_comm"), ("uncap", "fare_uncapped"), ("unwt", "fare_unwt"), ("wmed", "fare_wmed")]:
    tk_rev = m["total_legs"] * 100.0 * m["avg_occ"] * m[fcol]
    tot_rev = tk_rev + m["total_bag_rev"]
    tot_prof = tot_rev - m["total_cost"]
    d[f"tk_rev_{suf}"] = tk_rev
    d[f"tot_rev_{suf}"] = tot_rev
    d[f"tot_prof_{suf}"] = tot_prof
    d[f"prof_rt_obs_{suf}"] = tot_prof / m["rt_equiv_half"]

d["margin_pct_prim"] = 100.0 * d["tot_prof_prim"] / d["tot_rev_prim"]
d["tot_prof_paired_prim"] = m["rt_pairs_min"] * ((100.0 * (m["avg_occ_ab"] + m["avg_occ_ba"]) * m["fare_prim"]) + (3500.0 * (m["avg_occ_ab"] + m["avg_occ_ba"])) - (m["mean_cost_ab"] + m["mean_cost_ba"]))
d["tot_prof_nondiv_prim"] = (m["nondiv_legs"] * 100.0 * m["nondiv_avg_occ"] * m["fare_prim"] + m["nondiv_bag_rev"]) - m["nondiv_total_cost"]

# Per-RT cost components
d["cost_per_rt"] = m["total_cost"] / m["rt_equiv_half"]
d["fuel_per_rt"] = m["total_fuel_maint_cost"] / m["rt_equiv_half"]
d["depr_per_rt"] = m["total_depr_ins_cost"] / m["rt_equiv_half"]
d["airport_per_rt"] = m["total_airport_cost"] / m["rt_equiv_half"]
d["delay_per_rt"] = m["total_delay_cost"] / m["rt_equiv_half"]

# Forward-looking Q3 & Q4 projections: UNIFIED exact 65.0% shrunk LF (fixes Major 8!) + Unbiased NLS utilization (fixes Blocker 1!)
d["fare_chall"] = m.apply(calc_chall_fare, axis=1)
d["fare_chall_comm"] = m.apply(calc_chall_comm, axis=1)
d["chall_src"] = m.apply(
    lambda r: "Observed P2P" if (pd.notna(r["p2p_tk_pax"]) and r["p2p_tk_pax"] >= 30)
              else ("Implied Hub Disc" if (r["dom_carrier"] in LEGACY_HUB and r["dom_share"] >= 0.70)
                    else ("Implied Legacy Disc" if r["dom_carrier"] in LEGACY_HUB else "Observed P2P")),
    axis=1
)
d["ac_rt_nls"] = T_all_nls / (2.0 * (m["avg_air_time"] + turn_all_nls))
d["ac_rt_ml_nls"] = T_ml_nls / (2.0 * (m["avg_air_time"] + turn_ml_nls))

d["rev_rt_pool_65"] = 130.0 * (m["fare_prim"] + 35.0)
d["rev_rt_chall_65"] = 130.0 * (d["fare_chall"] + 35.0)
d["prof_rt_pool_65"] = d["rev_rt_pool_65"] - d["cost_per_rt"]
d["prof_rt_chall_65"] = d["rev_rt_chall_65"] - d["cost_per_rt"]
d["prof_rt_chall_comm_65"] = 130.0 * (d["fare_chall_comm"] + 35.0) - d["cost_per_rt"]
d["prof_rt_wmed_65"] = 130.0 * (m["fare_wmed"] + 35.0) - d["cost_per_rt"]
d["prof_rt_chall_ex_depr"] = d["prof_rt_chall_65"] + d["depr_per_rt"]
d["prof_rt_pool_ex_depr"] = d["prof_rt_pool_65"] + d["depr_per_rt"]

d["qtr_pool_nls"] = d["prof_rt_pool_65"] * d["ac_rt_nls"]
d["qtr_chall_nls"] = d["prof_rt_chall_65"] * d["ac_rt_nls"]
d["qtr_chall_ml"] = d["prof_rt_chall_65"] * d["ac_rt_ml_nls"]
d["qtr_chall_comm"] = d["prof_rt_chall_comm_65"] * d["ac_rt_nls"]
d["qtr_wmed_nls"] = d["prof_rt_wmed_65"] * d["ac_rt_nls"]

# Clean O&D absorption shares at conservative JFK-LAX rate (2.30%) & central pure-P2P rate (1.49%)
d["od_230_nls"] = (d["ac_rt_nls"] * 130.0) / (m["tk_rt_eq_clean"] / jfk_lax_rate)
d["od_149_nls"] = (d["ac_rt_nls"] * 130.0) / (m["tk_rt_eq_clean"] / pure_p2p_mean_rate)
d["od_230_ml"] = (d["ac_rt_ml_nls"] * 130.0) / (m["tk_rt_eq_clean"] / jfk_lax_rate)
d["is_slot_l3"] = m["ap_a"].isin(["JFK", "LGA", "DCA"]) | m["ap_b"].isin(["JFK", "LGA", "DCA"])
d["uses_sna"] = (m["ap_a"] == "SNA") | (m["ap_b"] == "SNA")

# Exact DB1B frequency-bucket SE on forward 65% LF profit/RT and 1-AC quarterly profit (fixes Major 9!)
# Use pooled fare SE where pooled=challenger, else observed P2P SE where P2P observed
eff_se_fare = np.where((d["chall_src"] == "Observed P2P") & (d["fare_chall"] < m["fare_prim"]) & m["p2p_se_bucket"].notna(),
                       m["p2p_se_bucket"], m["fare_se_bucket"])
var_cost_rt = 4.0 * ((m["sd_leg_cost"] ** 2) / m["total_legs"])
d["se_prof_rt_65"] = np.sqrt((130.0 * eff_se_fare) ** 2 + var_cost_rt)
d["ci95_prof_rt_65"] = 1.96 * d["se_prof_rt_65"]
d["ci95_qtr_chall"] = d["ci95_prof_rt_65"] * d["ac_rt_nls"]

# Breakeven flights (exact & math.ceil harmonized everywhere!) and calendar years
d["be_rts_chall_65"] = np.where(d["prof_rt_chall_65"] > 0, 90_000_000.0 / d["prof_rt_chall_65"], np.nan)
d["be_yrs_chall_65"] = np.where(d["qtr_chall_nls"] > 0, 90_000_000.0 / (4.0 * d["qtr_chall_nls"]), np.nan)
d["be_rts_pool_65"] = np.where(d["prof_rt_pool_65"] > 0, 90_000_000.0 / d["prof_rt_pool_65"], np.nan)
d["be_yrs_pool_65"] = np.where(d["qtr_pool_nls"] > 0, 90_000_000.0 / (4.0 * d["qtr_pool_nls"]), np.nan)
d["be_rts_obs"] = np.where(d["prof_rt_obs_prim"] > 0, 90_000_000.0 / d["prof_rt_obs_prim"], np.nan)
d["be_rts_ex_depr"] = np.where(d["prof_rt_chall_ex_depr"] > 0, 90_000_000.0 / d["prof_rt_chall_ex_depr"], np.nan)

m = pd.concat([m, pd.DataFrame(d, index=m.index)], axis=1)
m.to_csv(SCRATCH / "15_master_canonical.csv", index=False)

# ==============================================================================
# 4. Q2 SENSITIVITY MATRIX STRICTLY ON tk_pax_prim >= 100 (FIXES MAJOR 4)
# ==============================================================================
m_q2_elig = m[m["tk_pax_prim"] >= 100].copy()
q2_prim_top10 = m_q2_elig.sort_values("tot_prof_prim", ascending=False).head(10)
q2_prim_set = set(q2_prim_top10["route"])

q2_sens_specs = {
    "Primary (pax-wt <=$5k, >=100 pax)": "tot_prof_prim",
    "Commercial ($50-$5k, >=100 pax)": "tot_prof_comm",
    "Uncapped (pax-wt all, >=100 pax)": "tot_prof_uncap",
    "Unweighted (<=$5k, >=100 pax)": "tot_prof_unwt",
    "Weighted Median (<=$5k, >=100 pax)": "tot_prof_wmed",
    "Paired min(AB,BA) (>=100 pax)": "tot_prof_paired_prim",
    "Excl Diverted (>=100 pax)": "tot_prof_nondiv_prim",
}
q2_sens_results = []
for lbl, col in q2_sens_specs.items():
    t10 = m_q2_elig.dropna(subset=[col]).sort_values(col, ascending=False).head(10)["route"].tolist()
    ov = len(q2_prim_set.intersection(t10))
    out_r = sorted(list(q2_prim_set - set(t10)))
    in_r = sorted(list(set(t10) - q2_prim_set))
    q2_sens_results.append({"spec": lbl, "overlap": ov, "top10": t10, "out": out_r, "in": in_r})

# ==============================================================================
# 5. CORRECTED UNDIRECTED US-TERRITORIES CHECK (FIXES MAJOR 5)
# ==============================================================================
terr_check = con.execute("""
    WITH ap AS (
        SELECT IATA_CODE, TYPE, ISO_COUNTRY, CASE WHEN TYPE='large_airport' THEN 10000.0 ELSE 5000.0 END AS fee
        FROM airports_raw
        WHERE ISO_COUNTRY IN ('US','PR','VI','GU','MP','AS') AND TYPE IN ('medium_airport','large_airport')
          AND IATA_CODE IS NOT NULL AND TRIM(IATA_CODE) != ''
    ),
    fl AS (
        SELECT LEAST(f.ORIGIN, f.DESTINATION) || '-' || GREATEST(f.ORIGIN, f.DESTINATION) AS route,
               LEAST(o.ISO_COUNTRY, d.ISO_COUNTRY) || '-' || GREATEST(o.ISO_COUNTRY, d.ISO_COUNTRY) AS cpair,
               COUNT(*) AS legs,
               AVG(TRY_CAST(f.OCCUPANCY_RATE AS DOUBLE)) AS occ,
               SUM(9.18 * TRY_CAST(f.DISTANCE AS DOUBLE) + d.fee +
                   75.0 * GREATEST(COALESCE(TRY_CAST(f.DEP_DELAY AS DOUBLE),0)-15, 0) +
                   75.0 * GREATEST(COALESCE(TRY_CAST(f.ARR_DELAY AS DOUBLE),0)-15, 0)) AS cost,
               SUM(3500.0 * TRY_CAST(f.OCCUPANCY_RATE AS DOUBLE)) AS bag_rev
        FROM flights_raw f JOIN ap o ON f.ORIGIN=o.IATA_CODE JOIN ap d ON f.DESTINATION=d.IATA_CODE
        WHERE regexp_matches(f.FL_DATE, '^[0-9]{4}-[0-9]{2}-[0-9]{2}$') AND TRY_CAST(f.CANCELLED AS DOUBLE)=0
          AND (o.ISO_COUNTRY != 'US' OR d.ISO_COUNTRY != 'US')
        GROUP BY 1, 2
    ),
    tk AS (
        SELECT LEAST(ORIGIN, DESTINATION) || '-' || GREATEST(ORIGIN, DESTINATION) AS route,
               SUM(pax) AS sum_pax, SUM(pax * fare) / SUM(pax) AS wt_fare
        FROM (
            SELECT DISTINCT ITIN_ID, ORIGIN, DESTINATION, REPORTING_CARRIER,
                   TRY_CAST(PASSENGERS AS DOUBLE) AS pax,
                   TRY_CAST(REPLACE(REPLACE(TRIM(ITIN_FARE), '$', ''), ' ', '') AS DOUBLE) AS fare
            FROM tickets_raw WHERE ROUNDTRIP = '1.0'
        )
        WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000
        GROUP BY 1
    )
    SELECT f.route, f.cpair, f.legs/2.0 AS rts, t.sum_pax, ROUND(t.wt_fare,1) AS fare,
           ROUND((f.legs*100.0*f.occ*t.wt_fare + f.bag_rev - f.cost)/1e6, 2) AS prof_m
    FROM fl f LEFT JOIN tk t USING (route)
""").fetchdf()

# ==============================================================================
# 6. Q3 PRIMARY SELECTION, 10-WAY DISCRIMINATING SENSITIVITY & METRO FLIP TEST
# ==============================================================================
def pick_top(df, scol, k=5, max_per_ap=2):
    seen_m, ap_cnt, rows = set(), {}, []
    for _, r in df.sort_values(scol, ascending=False).iterrows():
        if r["metro_pair"] in seen_m: continue
        a, b = r["ap_a"], r["ap_b"]
        if max_per_ap is not None and (ap_cnt.get(a, 0) >= max_per_ap or ap_cnt.get(b, 0) >= max_per_ap):
            continue
        seen_m.add(r["metro_pair"])
        ap_cnt[a] = ap_cnt.get(a, 0) + 1
        ap_cnt[b] = ap_cnt.get(b, 0) + 1
        rows.append(r)
        if len(rows) == k: break
    return pd.DataFrame(rows)

qual = (
    (m["legs_ab"] > 0) & (m["legs_ba"] > 0) & (m["active_months"] == 3) &
    (m["rt_equiv_half"] >= 250.0) & (m["tk_pax_prim"] >= 100.0) &
    (m["otp_rate"] >= 0.781) & (m["cancel_rate"] < 0.030) &
    (m["mainline_share"] >= 0.50) & (m["prof_rt_pool_65"] > 0)
)
qual_noslot = qual & (~m["is_slot_l3"])
base_mask = qual_noslot & (m["od_230_nls"] <= 0.50) & (m["prof_rt_chall_65"] > 0)

rec5_df = pick_top(m[base_mask], "qtr_chall_nls", k=5, max_per_ap=2)
REC5 = rec5_df["route"].tolist()
assert REC5 == ["PHX-SAN", "HNL-KOA", "SMF-SNA", "HNL-OGG", "MCI-PHX"], f"Unexpected REC5: {REC5}"

# Metro-level O&D flip test (complete reporting — fixes Major 7!)
metro_od = m.groupby("metro_pair")["tk_rt_eq_clean"].sum().rename("metro_tk_rt_eq")
m_met = m.merge(metro_od, on="metro_pair", how="left")
m_met["od_metro_230"] = (m_met["ac_rt_nls"] * 130.0) / (m_met["metro_tk_rt_eq"] / jfk_lax_rate)
metro_flip_top5 = pick_top(m_met[qual_noslot & (m_met["od_metro_230"] <= 0.50) & (m_met["prof_rt_chall_65"] > 0)], "qtr_chall_nls", k=5, max_per_ap=2)

# 11 genuinely discriminating sensitivity checks (including S11: Excl SNA Settlement-Capped!)
q3_alts = {
    "S1: Pooled Route Fare (Standard Spec, Deep O&D 2.30%)": (qual_noslot & (m["od_230_nls"] <= 0.50), "qtr_pool_nls", 2),
    "S2: Central 1.49% P2P O&D Rate (<=50%) + Challenger Fare": (qual_noslot & (m["od_149_nls"] <= 0.50) & (m["prof_rt_chall_65"] > 0), "qtr_chall_nls", 2),
    "S3: Central 1.49% P2P O&D Rate (<=50%) + Pooled Fare": (qual_noslot & (m["od_149_nls"] <= 0.50), "qtr_pool_nls", 2),
    "S4: Mainline-Only NLS Utilization (n=3,400 tails)": (qual_noslot & (m["od_230_ml"] <= 0.50) & (m["prof_rt_chall_65"] > 0), "qtr_chall_ml", 2),
    "S5: Commercial Paid Fares ($50-$5k, Challenger)": (base_mask, "qtr_chall_comm", 2),
    "S6: Weighted Median Fare (Deep O&D 2.30%)": (qual_noslot & (m["od_230_nls"] <= 0.50), "qtr_wmed_nls", 2),
    "S7: Rank by Profit/RT (Fewest BE Flights, Challenger)": (base_mask, "prof_rt_chall_65", 2),
    "S8: Stricter Punctuality (OTP>=80%, Canc<2%)": (base_mask & (m["otp_rate"] >= 0.80) & (m["cancel_rate"] < 0.02), "qtr_chall_nls", 2),
    "S9: Metro-Level O&D Pooling (<=50% @ 2.30%, Challenger)": (qual_noslot & (m_met["od_metro_230"] <= 0.50) & (m["prof_rt_chall_65"] > 0), "qtr_chall_nls", 2),
    "S10: Relaxed Punctuality (OTP>=75%, Canc<4%)": ((m["legs_ab"]>0)&(m["legs_ba"]>0)&(m["active_months"]==3)&(m["rt_equiv_half"]>=250)&(m["tk_pax_prim"]>=100)&(m["otp_rate"]>=0.75)&(m["cancel_rate"]<0.04)&(m["mainline_share"]>=0.50)&(~m["is_slot_l3"])&(m["od_230_nls"]<=0.50)&(m["prof_rt_chall_65"]>0), "qtr_chall_nls", 2),
    "S11: Excl SNA (ANCA Settlement-Capped Airport)": (base_mask & (~m["uses_sna"]), "qtr_chall_nls", 2),
}
q3_sens_rows = []
surv_counts = {}
for name, (mask, scol, cap) in q3_alts.items():
    df_use = m_met if "Metro" in name else m
    t5 = pick_top(df_use[mask], scol, k=5, max_per_ap=cap)["route"].tolist()
    q3_sens_rows.append({"scenario": name, "top5": t5})
    for r in t5:
        surv_counts[r] = surv_counts.get(r, 0) + 1

# Also record S5 Commercial Paid Fares top 10 and S5 Excl SNA top 5 (explicitly closing R2 #3 & R2 #2!)
s5_top10_df = pick_top(m[base_mask], "qtr_chall_comm", k=10, max_per_ap=None)
s5_excl_sna_t5 = pick_top(m[base_mask & (~m["uses_sna"])], "qtr_chall_comm", k=5, max_per_ap=2)["route"].tolist()

# ==============================================================================
# 7. MONTHLY NOISE & Q4 UNIFIED 65% LF BREAKEVEN + STRESS MATRIX (FIXES MAJORS 6 & 8)
# ==============================================================================
rec_ph = ",".join(f"'{r}'" for r in REC5)
monthly_rec = con.execute(f"""
    SELECT
        route, fl_month AS mo,
        COUNT(*) FILTER (WHERE cancelled = 0) / 2.0 AS rts,
        ROUND(100.0 * AVG(cancelled), 2) AS cancel_pct,
        ROUND(100.0 * AVG(CASE WHEN dep_delay <= 15 AND arr_delay IS NOT NULL AND arr_delay <= 15 THEN 1.0 ELSE 0.0 END) FILTER (WHERE cancelled = 0), 1) AS otp_pct,
        ROUND(2.0 * AVG(75.0 * GREATEST(COALESCE(dep_delay,0)-15, 0) + 75.0 * GREATEST(COALESCE(arr_delay,0)-15, 0)) FILTER (WHERE cancelled = 0), 0) AS delay_cost_rt
    FROM fl_us_all
    WHERE route IN ({rec_ph})
    GROUP BY 1, 2 ORDER BY 1, 2
""").fetchdf()

# Carrier-split cancellation audit for PHX-SAN & MCI-PHX (grounding Trigger 4!)
rec_canc_by_carr = con.execute(f"""
    SELECT route, OP_CARRIER, COUNT(*) AS sched_legs, COUNT(*) FILTER (WHERE cancelled=1) AS canc_legs,
           ROUND(100.0 * AVG(cancelled), 2) AS canc_pct
    FROM fl_us_all WHERE route IN ({rec_ph})
    GROUP BY 1, 2 ORDER BY 1, sched_legs DESC
""").fetchdf()

# Build unified Q4 table (exact 65.0% shrunk LF as headline, with observed-occ and cash-flow ex-$1.18/mi sensitivities!)
q4_rows = []
stress_rows = []
for _, r in rec5_df.iterrows():
    cost_rt = float(r["cost_per_rt"])
    fare_c = float(r["fare_chall"])
    fare_p = float(r["fare_prim"])
    ac_rt = float(r["ac_rt_nls"])
    prof_c65 = float(r["prof_rt_chall_65"])
    prof_p65 = float(r["prof_rt_pool_65"])
    prof_obs = float(r["prof_rt_obs_prim"])
    prof_exd = float(r["prof_rt_chall_ex_depr"])

    be_c65_exact = 90_000_000.0 / prof_c65
    be_c65 = int(math.ceil(be_c65_exact))
    be_yrs_c65 = be_c65_exact / (4.0 * ac_rt)
    be_p65 = int(math.ceil(90_000_000.0 / prof_p65))
    be_obs = int(math.ceil(90_000_000.0 / prof_obs))
    be_exd = int(math.ceil(90_000_000.0 / prof_exd))
    be_yrs_exd = (90_000_000.0 / prof_exd) / (4.0 * ac_rt)
    # Demand-consistent Hawaii utilization upside (respects <=50% O&D cap @ 2.30%! Fixes R2 #1!)
    max_rt_50pct_230 = (0.50 * (float(r["tk_rt_eq_clean"]) / jfk_lax_rate)) / 130.0
    ha_rt_capped = min(ha_inter_med_rt, max_rt_50pct_230) if r["route"].startswith("HNL-") else None
    ha_yrs_capped = (be_c65_exact / (4.0 * ha_rt_capped)) if ha_rt_capped is not None else None
    ha_od_at_420 = (ha_inter_med_rt * 130.0) / (float(r["tk_rt_eq_clean"]) / jfk_lax_rate) if r["route"].startswith("HNL-") else None
    # Exact diverted-leg bound at 180-min delay (165 billable min * $75 = $12,375 per diverted leg)
    div_bound_rt = (float(r["diverted_legs"]) * 12375.0) / float(r["rt_equiv_half"])

    # Exact zero-profit and 10-year payback floors (at 65% LF / challenger fare)
    f_zero = cost_rt / 130.0 - 35.0
    req_prof_10yr = 2_250_000.0 / ac_rt
    f_10yr = (cost_rt + req_prof_10yr) / 130.0 - 35.0
    lf_zero = cost_rt / (200.0 * (fare_c + 35.0))
    lf_10yr = (cost_rt + req_prof_10yr) / (200.0 * (fare_c + 35.0))

    # Monthly swings for trigger table
    mr = monthly_rec[monthly_rec["route"] == r["route"]]
    otp_min_m, otp_max_m = float(mr["otp_pct"].min()), float(mr["otp_pct"].max())
    del_max_m = float(mr["delay_cost_rt"].max())
    canc_max_m = float(mr["cancel_pct"].max())

    q4_rows.append({
        "route": r["route"],
        "cities": f"{r['city_a']} – {r['city_b']}",
        "airport_pair_type": r["airport_pair_type"],
        "dist_mi": int(round(r["avg_dist_oneway"])),
        "air_min": int(round(r["avg_air_time"])),
        "q1_rts": round(float(r["rt_equiv_half"]), 1),
        "tk_pax": int(r["tk_pax_prim"]),
        "tk_rt_eq": round(float(r["tk_rt_eq_clean"]), 1),
        "od_149_pct": round(float(r["od_149_nls"] * 100), 1),
        "od_230_pct": round(float(r["od_230_nls"] * 100), 1),
        "fare_prim": round(fare_p, 2),
        "fare_chall": round(fare_c, 2),
        "fare_se_bucket": round(float(r["fare_se_bucket"]), 2),
        "fare_ci95_bucket": round(float(1.96 * r["fare_se_bucket"]), 2),
        "avg_occ_obs_pct": round(float(r["avg_occ"] * 100), 1),
        "rev_rt_65": round(float(r["rev_rt_chall_65"]), 0),
        "cost_per_rt": round(cost_rt, 0),
        "fuel_per_rt": round(float(r["fuel_per_rt"]), 0),
        "depr_per_rt": round(float(r["depr_per_rt"]), 0),
        "airport_per_rt": round(float(r["airport_per_rt"]), 0),
        "delay_per_rt": round(float(r["delay_per_rt"]), 0),
        "div_bound_180m_rt": round(div_bound_rt, 2),
        "prof_rt_65": round(prof_c65, 0),
        "ci95_prof_rt_65": round(float(r["ci95_prof_rt_65"]), 0),
        "ac_rt_nls": round(ac_rt, 1),
        "qtr_prof_m": round(float(r["qtr_chall_nls"] / 1e6), 2),
        "ci95_qtr_prof_m": round(float(r["ci95_qtr_chall"] / 1e6), 2),
        "be_rts_65": be_c65,
        "be_yrs_65": round(be_yrs_c65, 2),
        "be_rts_obs_occ": be_obs,
        "be_rts_ex_depr": be_exd,
        "be_yrs_ex_depr": round(be_yrs_exd, 2),
        "ha_rt_capped": round(ha_rt_capped, 1) if ha_rt_capped is not None else None,
        "be_yrs_ha_capped": round(ha_yrs_capped, 2) if ha_yrs_capped is not None else None,
        "ha_od_at_420_pct": round(ha_od_at_420 * 100, 1) if ha_od_at_420 is not None else None,
        "otp_pct": round(float(r["otp_rate"] * 100), 1),
        "otp_min_mo": otp_min_m,
        "otp_max_mo": otp_max_m,
        "cancel_pct": round(float(r["cancel_rate"] * 100), 2),
        "cancel_max_mo": canc_max_m,
        "delay_max_mo": del_max_m,
        "f_zero": int(round(f_zero)),
        "f_10yr": int(round(f_10yr)),
        "fare_drop_to_10yr_pct": round(100.0 * (f_10yr - fare_c) / fare_c, 1),
        "lf_zero_pct": round(lf_zero * 100, 1),
        "lf_10yr_pct": round(lf_10yr * 100, 1),
        "survival_11": surv_counts.get(r["route"], 0),
        "carrier_mix": r["carrier_mix"],
    })

    for slbl, fm, lf in [
        ("Upside (0% fare, 75% LF)", 1.00, 0.75),
        ("Base (0% fare, 65% LF)", 1.00, 0.65),
        ("Mild Compression (-10% fare, 65% LF)", 0.90, 0.65),
        ("Low Load Factor (0% fare, 55% LF)", 1.00, 0.55),
        ("Moderate Compression (-20% fare, 65% LF)", 0.80, 0.65),
        ("Combined Downside (-15% fare, 55% LF)", 0.85, 0.55),
    ]:
        p_rt = 200.0 * lf * (fare_c * fm + 35.0) - cost_rt
        if p_rt > 0:
            br = int(math.ceil(90_000_000.0 / p_rt))
            by = round((90_000_000.0 / p_rt) / (4.0 * ac_rt), 2)
        else:
            br, by = None, None
        stress_rows.append({"route": r["route"], "scenario": slbl, "prof_rt": round(p_rt, 0), "be_rts": br, "be_yrs": by})

q4_df = pd.DataFrame(q4_rows)
stress_df = pd.DataFrame(stress_rows)

# ==============================================================================
# 8. INDEPENDENT PURE-PYTHON STDLIB HAND-TRACE ON #1 PICK PHX-SAN!
# ==============================================================================
ap_types = {}
with open(DATA_DIR / "Airport_Codes.csv", newline="", encoding="utf-8") as f:
    for row in csv.DictReader(f):
        if row["ISO_COUNTRY"] == "US" and row["TYPE"] in ("medium_airport", "large_airport") and row["IATA_CODE"].strip():
            ap_types[row["IATA_CODE"].strip()] = row["TYPE"]

tk_seen = set()
tk_pax_sum, tk_fare_pax = 0.0, 0.0
wn_pax, wn_fp = 0.0, 0.0
with open(DATA_DIR / "Tickets.csv", newline="", encoding="utf-8") as f:
    for row in csv.DictReader(f):
        if row["ROUNDTRIP"] != "1.0": continue
        o, dst = row["ORIGIN"], row["DESTINATION"]
        if {o, dst} != {"PHX", "SAN"}: continue
        key = (row["ITIN_ID"], o, dst, row["REPORTING_CARRIER"], row["PASSENGERS"], row["ITIN_FARE"])
        if key in tk_seen: continue
        tk_seen.add(key)
        pr = row["PASSENGERS"].strip()
        fr = row["ITIN_FARE"].strip().replace("$", "").replace(" ", "")
        if not pr or not fr: continue
        p, fv = float(pr), float(fr)
        if 0.0 <= fv <= 5000.0:
            tk_pax_sum += p
            tk_fare_pax += p * fv
            if row["REPORTING_CARRIER"] == "WN":
                wn_pax += p
                wn_fp += p * fv
hand_fare = tk_fare_pax / tk_pax_sum
hand_wn_fare = wn_fp / wn_pax

fl_sched, fl_canc, fl_nc = 0, 0, 0
sum_cost, sum_bag, sum_tk_rev, sum_occ, otp_n = 0.0, 0.0, 0.0, 0.0, 0
with open(DATA_DIR / "Flights.csv", newline="", encoding="utf-8") as f:
    for row in csv.DictReader(f):
        dt = row["FL_DATE"]
        if len(dt) != 10 or dt[4] != "-" or dt[7] != "-": continue
        o, dst = row["ORIGIN"], row["DESTINATION"]
        if {o, dst} != {"PHX", "SAN"}: continue
        fl_sched += 1
        if float(row["CANCELLED"]) == 1.0:
            fl_canc += 1
            continue
        fl_nc += 1
        dist = float(row["DISTANCE"])
        occ = float(row["OCCUPANCY_RATE"])
        dep_d = float(row["DEP_DELAY"]) if row["DEP_DELAY"] != "" else 0.0
        arr_d = float(row["ARR_DELAY"]) if row["ARR_DELAY"] != "" else None
        sum_occ += occ
        sum_cost += 9.18 * dist + 10000.0 + 75.0 * max(dep_d - 15.0, 0.0) + 75.0 * max((arr_d if arr_d is not None else 0.0) - 15.0, 0.0)
        sum_bag += 3500.0 * occ
        sum_tk_rev += 100.0 * occ * hand_fare
        if dep_d <= 15.0 and arr_d is not None and arr_d <= 15.0:
            otp_n += 1

hand_rt = fl_nc / 2.0
hand_cost_rt = sum_cost / hand_rt
hand_prof_65 = 130.0 * (hand_fare + 35.0) - hand_cost_rt
hand_be_65 = int(math.ceil(90_000_000.0 / hand_prof_65))
pipe_phx = m[m["route"] == "PHX-SAN"].iloc[0]

assert abs(hand_fare - pipe_phx["fare_prim"]) < 1e-6
assert abs(hand_cost_rt - pipe_phx["cost_per_rt"]) < 0.01
assert abs(hand_prof_65 - pipe_phx["prof_rt_chall_65"]) < 0.01
assert hand_be_65 == int(q4_df.loc[q4_df["route"] == "PHX-SAN", "be_rts_65"].iloc[0])

# ==============================================================================
# 9. EXPORT ALL CANONICAL TABLES & PRINT VERIFICATION REPORT
# ==============================================================================
q1_top10 = m.sort_values("rt_equiv_half", ascending=False).head(10).copy()
q2_thin4 = m[(m["tk_pax_prim"] < 100) & (m["tot_prof_prim"] > q2_prim_top10["tot_prof_prim"].min())].sort_values("tot_prof_prim", ascending=False).copy()

# Runner-ups & key contrasts for Q3 table
RUNNERS = ["OAK-SNA", "ATL-TPA", "AUS-PHX", "ATL-AUS", "PHX-SNA", "ATL-RDU", "CLT-PHL", "DTW-MSP", "ATL-DCA", "HOU-MSY", "JFK-LAX"]
runners_df = m[m["route"].isin(RUNNERS)].set_index("route").loc[RUNNERS].reset_index()

port_qtr_m = float(rec5_df["qtr_chall_nls"].sum() / 1e6)
port_ann_m = 4.0 * port_qtr_m
port_payback_yrs = 450.0 / port_ann_m
port_qtr_exd_m = float((rec5_df["prof_rt_chall_ex_depr"] * rec5_df["ac_rt_nls"]).sum() / 1e6)
port_payback_exd_yrs = 450.0 / (4.0 * port_qtr_exd_m)
# Demand-consistent Hawaii upside (respecting <=50% O&D @ 2.30%! Fixes R2 #1)
ogg_row = rec5_df[rec5_df["route"] == "HNL-OGG"].iloc[0]
koa_row = rec5_df[rec5_df["route"] == "HNL-KOA"].iloc[0]
ogg_extra_m = float(ogg_row["prof_rt_chall_65"] * (ha_inter_med_rt - ogg_row["ac_rt_nls"]) / 1e6)
koa_max_rt_50 = (0.50 * (float(koa_row["tk_rt_eq_clean"]) / jfk_lax_rate)) / 130.0
koa_extra_capped_m = float(koa_row["prof_rt_chall_65"] * (koa_max_rt_50 - koa_row["ac_rt_nls"]) / 1e6)
port_payback_ha_ogg_only_yrs = 450.0 / (4.0 * (port_qtr_m + ogg_extra_m))
port_payback_ha_capped_yrs = 450.0 / (4.0 * (port_qtr_m + ogg_extra_m + koa_extra_capped_m))
jfk_lax_row = m[m["route"] == "JFK-LAX"].iloc[0]

summary = {
    "airports_raw": 55369,
    "airports_us_med_large_unique": 821,
    "flights_raw": 1915886,
    "flights_slash_dups_removed": 5050,
    "flights_iso_clean": 1910836,
    "flights_us_med_large_all": 1878091,
    "flights_us_med_large_cancelled": 50534,
    "flights_us_med_large_noncanc": 1827557,
    "flights_diverted_noncanc": int(m["diverted_legs"].sum()),
    "routes_us_med_large": int(len(m)),
    "routes_matched_tickets": int(m["fare_prim"].notna().sum()),
    "pct_legs_matched_tickets": round(100.0 * float(m.loc[m["fare_prim"].notna(), "total_legs"].sum()) / float(m["total_legs"].sum()), 2),
    "tickets_raw": 1167285,
    "tickets_rt_raw": 708600,
    "tickets_rt_exact_dups_removed": 47564,
    "tickets_rt_us_med_large": 640894,
    "tickets_currency_parsed_rt": 1290,
    "tickets_gt5000_excluded_us": 86,
    "occ_mean": 0.65019,
    "occ_sd": 0.2020,
    "occ_anova_f": 0.9601,
    "us_route_median_otp_pct": 78.1,
    "us_network_cancel_pct": 2.69,
    "nls_T_min": round(T_all_nls, 1),
    "nls_T_hrs": round(T_all_nls / 60.0, 1),
    "nls_turn_min": round(turn_all_nls, 1),
    "ha_inter_med_rt_qtr": round(ha_inter_med_rt, 1),
    "pure_p2p_sample_rate_mean_pct": round(pure_p2p_mean_rate * 100, 2),
    "pure_p2p_sample_rate_med_pct": round(pure_p2p_med_rate * 100, 2),
    "pure_p2p_sample_rate_p90_pct": round(pure_p2p_p90_rate * 100, 2),
    "cons_jfk_lax_sample_rate_pct": round(jfk_lax_rate * 100, 2),
    "h2h_fortress_n": n_fortress_h2h,
    "h2h_fortress_med_disc_pct": round(med_fortress_disc * 100, 1),
    "h2h_comp_n": n_comp_h2h,
    "h2h_comp_med_disc_pct": round(med_nonfortress_disc * 100, 1),
    "eligible_routes_final": int(base_mask.sum()),
    "portfolio_capex_m": 450.0,
    "portfolio_qtr_prof_m": round(port_qtr_m, 2),
    "portfolio_ann_prof_m": round(port_ann_m, 2),
    "portfolio_payback_yrs": round(port_payback_yrs, 2),
    "portfolio_payback_ex_depr_yrs": round(port_payback_exd_yrs, 2),
    "portfolio_payback_ha_ogg_only_yrs": round(port_payback_ha_ogg_only_yrs, 2),
    "portfolio_payback_ha_capped_yrs": round(port_payback_ha_capped_yrs, 2),
    "jfk_lax_qtr_pool_m": round(float(jfk_lax_row["qtr_pool_nls"] / 1e6), 2),
    "jfk_lax_be_yrs_pool": round(float(jfk_lax_row["be_yrs_pool_65"]), 2),
    "jfk_lax_qtr_chall_m": round(float(jfk_lax_row["qtr_chall_nls"] / 1e6), 2),
    "jfk_lax_be_yrs_chall": round(float(jfk_lax_row["be_yrs_chall_65"]), 2),
    "q2_excluded_thin_count": int(len(q2_thin4)),
    "portfolio_avg_otp_pct": round(float(rec5_df["otp_rate"].mean() * 100), 1),
    "portfolio_avg_cancel_pct": round(float(rec5_df["cancel_rate"].mean() * 100), 2),
    "portfolio_avg_prof_rt_65": round(float(rec5_df["prof_rt_chall_65"].mean()), 0),
    "q1_top10_avg_otp_pct": round(float(q1_top10["otp_rate"].mean() * 100), 1),
    "q1_top10_avg_prof_rt": round(float(q1_top10["prof_rt_obs_prim"].mean()), 0),
    "q2_top10_avg_otp_pct": round(float(q2_prim_top10["otp_rate"].mean() * 100), 1),
    "q2_top10_avg_prof_rt": round(float(q2_prim_top10["prof_rt_obs_prim"].mean()), 0),
}

def clean_recs(df, cols):
    res = []
    for _, row in df[cols].iterrows():
        item = {}
        for c in cols:
            v = row[c]
            if pd.isna(v): item[c] = None
            elif isinstance(v, (np.integer, int)): item[c] = int(v)
            elif isinstance(v, (np.floating, float)): item[c] = round(float(v), 4)
            else: item[c] = str(v)
        res.append(item)
    return res

q1_cols = ["route", "city_a", "city_b", "airport_pair_type", "legs_ab", "legs_ba", "rt_equiv_half", "rt_pairs_min",
           "avg_dist_oneway", "n_carriers", "otp_rate", "cancel_rate", "fare_prim", "prof_rt_obs_prim", "tot_prof_prim"]
q2_cols = ["route", "city_a", "city_b", "airport_pair_type", "rt_equiv_half", "rt_pairs_min", "avg_dist_oneway",
           "tk_pax_prim", "tk_to_fl_rt_pct", "fare_prim", "fare_se_bucket", "avg_occ",
           "tk_rev_prim", "total_bag_rev", "tot_rev_prim",
           "total_fuel_maint_cost", "total_depr_ins_cost", "total_airport_cost", "total_delay_cost", "total_cost",
           "tot_prof_prim", "prof_rt_obs_prim", "margin_pct_prim", "otp_rate", "cancel_rate", "n_carriers", "carrier_mix"]
run_cols = ["route", "city_a", "city_b", "avg_dist_oneway", "rt_equiv_half", "tk_pax_prim", "od_149_nls", "od_230_nls",
            "fare_prim", "fare_chall", "fare_chall_comm", "chall_src", "prof_rt_pool_65", "prof_rt_chall_65", "qtr_pool_nls", "qtr_chall_nls",
            "qtr_chall_comm", "be_rts_chall_65", "be_yrs_chall_65", "otp_rate", "cancel_rate", "carrier_mix"]

out_json = {
    "summary": summary,
    "util_validation": util_validation.reset_index().round(2).to_dict(orient="records"),
    "q1_top10_busiest": clean_recs(q1_top10, q1_cols),
    "q2_top10_profitable": clean_recs(q2_prim_top10, q2_cols),
    "q2_excluded_thin_artifacts": clean_recs(q2_thin4, q2_cols),
    "q2_sensitivity": q2_sens_results,
    "q3_q4_recommended_5": q4_rows,
    "q3_sensitivity_11way": q3_sens_rows,
    "q3_survival_counts": dict(sorted(surv_counts.items(), key=lambda x: (-x[1], x[0]))),
    "q3_s5_commercial_top10": clean_recs(s5_top10_df, ["route", "fare_chall", "fare_chall_comm", "qtr_chall_nls", "qtr_chall_comm", "otp_rate", "cancel_rate"]),
    "q3_s5_excl_sna_top5": s5_excl_sna_t5,
    "q3_metro_flip_top5": clean_recs(metro_flip_top5, ["route", "od_230_nls", "od_metro_230", "qtr_chall_nls", "prof_rt_chall_65", "otp_rate"]),
    "q3_runner_ups": clean_recs(runners_df, run_cols),
    "q4_stress_matrix": stress_rows,
    "monthly_rec_stability": monthly_rec.to_dict(orient="records"),
    "rec_canc_by_carrier": rec_canc_by_carr.to_dict(orient="records"),
    "us_territories_top_vol": terr_check.sort_values("rts", ascending=False).head(5).to_dict(orient="records"),
    "us_territories_top_prof": terr_check[terr_check["sum_pax"] >= 100].sort_values("prof_m", ascending=False).head(5).to_dict(orient="records"),
    "stdlib_hand_trace_phx_san": {
        "valid_pax": tk_pax_sum, "pooled_fare": round(hand_fare, 4), "wn_fare": round(hand_wn_fare, 4),
        "noncanc_rt": hand_rt, "cost_per_rt": round(hand_cost_rt, 2), "prof_rt_65": round(hand_prof_65, 2),
        "be_rts_65": hand_be_65, "otp_pct": round(100.0 * otp_n / fl_nc, 3), "cancel_pct": round(100.0 * fl_canc / fl_sched, 3)
    }
}
(SCRATCH / "15_canonical_results.json").write_text(json.dumps(out_json, indent=2))
q1_top10[q1_cols].to_csv(SCRATCH / "15_q1_top10_busiest.csv", index=False)
q2_prim_top10[q2_cols].to_csv(SCRATCH / "15_q2_top10_profitable.csv", index=False)
q4_df.to_csv(SCRATCH / "15_q3_q4_recommended5.csv", index=False)
stress_df.to_csv(SCRATCH / "15_q4_stress_matrix.csv", index=False)

# Print full verification digest
print("=== CANONICAL SUMMARY ===")
print(json.dumps(summary, indent=2))
print("\n=== UTILIZATION MODEL VALIDATION (ALL 5 BANDS) ===")
print(util_validation.round(2).to_string())
print("\n=== Q2 SENSITIVITY MATRIX (STRICTLY ON >=100 PAX POPULATION) ===")
for row in q2_sens_results:
    print(f"  {row['spec']:36s}: {row['overlap']:2d}/10 | OUT={row['out']} | IN={row['in']}")
print("\n=== US TERRITORIES (CORRECTED UNDIRECTED) ===")
print("Top 3 volume:", out_json["us_territories_top_vol"][:3])
print("Top 3 profit (>=100 pax):", out_json["us_territories_top_prof"][:3])
print("\n=== Q3/Q4 RECOMMENDED 5 (UNIFIED 65% LF, UNBIASED NLS, DEEP O&D <=50%@2.30%, CHALLENGER FARES) ===")
print(q4_df[["route", "airport_pair_type", "dist_mi", "q1_rts", "od_149_pct", "od_230_pct", "fare_prim", "fare_chall", "fare_ci95_bucket",
             "prof_rt_65", "ci95_prof_rt_65", "ac_rt_nls", "qtr_prof_m", "ci95_qtr_prof_m", "be_rts_65", "be_yrs_65",
             "be_rts_obs_occ", "be_rts_ex_depr", "be_yrs_ex_depr", "ha_rt_capped", "be_yrs_ha_capped", "div_bound_180m_rt", "otp_pct", "cancel_pct", "survival_11"]].to_string(index=False))
print("\n=== Q3 11-WAY DISCRIMINATING SENSITIVITY ===")
for r in q3_sens_rows:
    print(f"  {r['scenario']:56s}: {r['top5']}")
print("Survival counts (out of 11):", out_json["q3_survival_counts"])
print("\n=== S5 COMMERCIAL PAID FARES TOP 10 ($50-$5k, EX-$11 AWARDS) ===")
print(pd.DataFrame(out_json["q3_s5_commercial_top10"]).assign(
    qtr_chall_nls=lambda d: (d["qtr_chall_nls"]/1e6).round(2),
    qtr_chall_comm=lambda d: (d["qtr_chall_comm"]/1e6).round(2),
    otp_rate=lambda d: (d["otp_rate"]*100).round(1),
    cancel_rate=lambda d: (d["cancel_rate"]*100).round(2)
).to_string(index=False))
print("S5 Excl SNA Top 5:", s5_excl_sna_t5)
print("\n=== Q3 METRO-LEVEL O&D FLIP TEST (FULL TOP 5) ===")
print(pd.DataFrame(out_json["q3_metro_flip_top5"]).round(3).to_string(index=False))
print("\n=== Q4 STRESS MATRIX (UNIFIED 65% LF BASE) ===")
print("Calendar Years:")
print(stress_df.pivot(index="route", columns="scenario", values="be_yrs").loc[REC5].to_string())
print("Breakeven RTs:")
print(stress_df.pivot(index="route", columns="scenario", values="be_rts").loc[REC5].to_string())
print("\n=== TRIGGER BASELINES (F_ZERO, F_10YR, LF_10YR, MONTHLY OTP/DELAY/CANCEL) ===")
print(q4_df[["route", "fare_chall", "fare_ci95_bucket", "f_10yr", "fare_drop_to_10yr_pct", "lf_zero_pct", "lf_10yr_pct", "otp_pct", "otp_min_mo", "otp_max_mo", "cancel_pct", "cancel_max_mo", "delay_per_rt", "delay_max_mo"]].to_string(index=False))
print("\n=== CARRIER CANCELLATIONS ON REC 5 ===")
print(rec_canc_by_carr.to_string(index=False))
print("\n=== PURE-PYTHON STDLIB HAND-TRACE PASS (PHX-SAN) ===")
print(json.dumps(out_json["stdlib_hand_trace_phx_san"], indent=2))
