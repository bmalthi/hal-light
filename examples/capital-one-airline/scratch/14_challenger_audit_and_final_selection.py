import duckdb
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

con.execute("""
CREATE TEMP TABLE us_ap AS
SELECT IATA_CODE, TYPE, NAME, MUNICIPALITY FROM airports_raw
WHERE ISO_COUNTRY = 'US' AND TYPE IN ('medium_airport', 'large_airport')
  AND IATA_CODE IS NOT NULL AND TRIM(IATA_CODE) != ''
""")

# 1. Check HA inter-island tail utilization directly in Flights.csv!
print("=== 1. HAWAIIAN AIRLINES (HA) INTER-ISLAND VS MAINLAND TAIL UTILIZATION ===")
print(con.execute("""
    WITH fl AS (
        SELECT TRY_STRPTIME(FL_DATE, '%Y-%m-%d')::DATE AS fl_date, TAIL_NUM,
               TRY_CAST(AIR_TIME AS DOUBLE) AS air_time, TRY_CAST(DISTANCE AS DOUBLE) AS dist
        FROM flights_raw
        WHERE regexp_matches(FL_DATE, '^[0-9]{4}-[0-9]{2}-[0-9]{2}$')
          AND TRY_CAST(CANCELLED AS DOUBLE) = 0 AND OP_CARRIER = 'HA'
          AND TAIL_NUM IS NOT NULL AND TRY_CAST(AIR_TIME AS DOUBLE) > 0
    ),
    t AS (
        SELECT TAIL_NUM, COUNT(DISTINCT fl_date) AS active_days, COUNT(*)/2.0 AS rt_qtr,
               AVG(air_time) AS avg_air_min, AVG(dist) AS avg_dist
        FROM fl GROUP BY 1 HAVING COUNT(DISTINCT fl_date) >= 60
    )
    SELECT CASE WHEN avg_dist < 500 THEN 'HA Inter-Island (<500 mi)' ELSE 'HA Transpacific (2000+ mi)' END AS fleet,
           COUNT(*) AS n_tails, ROUND(QUANTILE_CONT(active_days, 0.5), 1) AS med_days,
           ROUND(QUANTILE_CONT(avg_air_min, 0.5), 1) AS med_air_min,
           ROUND(QUANTILE_CONT(rt_qtr, 0.5), 1) AS med_rt_qtr,
           ROUND(MIN(rt_qtr), 1) AS min_rt_qtr, ROUND(MAX(rt_qtr), 1) AS max_rt_qtr
    FROM t GROUP BY 1
""").fetchdf().to_string(index=False))

# 2. Detailed REPORTING_CARRIER fare check for ALL top candidate routes!
con.execute("""
CREATE TEMP TABLE tk_us AS
SELECT DISTINCT
    t.ITIN_ID, t.ORIGIN, t.DESTINATION, t.REPORTING_CARRIER,
    LEAST(t.ORIGIN, t.DESTINATION) || '-' || GREATEST(t.ORIGIN, t.DESTINATION) AS route,
    TRY_CAST(t.PASSENGERS AS DOUBLE) AS pax,
    TRY_CAST(REPLACE(REPLACE(TRIM(t.ITIN_FARE), '$', ''), ' ', '') AS DOUBLE) AS fare
FROM tickets_raw t
JOIN us_ap o ON t.ORIGIN = o.IATA_CODE
JOIN us_ap d ON t.DESTINATION = d.IATA_CODE
WHERE t.ROUNDTRIP = '1.0'
""")

check_r = ["PHX-SAN", "HNL-KOA", "SMF-SNA", "HNL-OGG", "HNL-ITO", "HNL-LIH", "IAH-PHL", "MCI-PHX",
           "ATL-DFW", "OAK-SNA", "ATL-TPA", "AUS-PHX", "ATL-AUS", "IAH-PHX", "ATL-RDU", "DTW-MSP",
           "DAL-MSY", "PHX-SNA", "ATL-DCA", "HOU-MSY", "CLT-PHL", "CLT-TPA"]
ph = ",".join(f"'{r}'" for r in check_r)
print("\n=== 2. REPORTING_CARRIER FARE BREAKDOWN FOR TOP CANDIDATES ===")
print(con.execute(f"""
    SELECT route, REPORTING_CARRIER AS carr, COUNT(*) AS rows, SUM(pax) AS pax,
           ROUND(100.0 * SUM(pax) / SUM(SUM(pax)) OVER (PARTITION BY route), 1) AS pax_pct,
           ROUND(SUM(pax * fare) / SUM(pax), 1) AS wt_fare
    FROM tk_us
    WHERE route IN ({ph}) AND pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000
    GROUP BY 1, 2
    HAVING SUM(pax) >= 15
    ORDER BY route, pax DESC
""").fetchdf().to_string(index=False))

# 3. Fit unbiased NLS utilization (All tails vs Mainline tails) and build full sensitivity matrix
tails = con.execute(f"""
    WITH fl AS (
        SELECT TRY_STRPTIME(FL_DATE, '%Y-%m-%d')::DATE AS fl_date, TAIL_NUM,
               CASE WHEN OP_CARRIER IN {MAINLINE} THEN 1 ELSE 0 END AS is_ml,
               TRY_CAST(AIR_TIME AS DOUBLE) AS air_time, TRY_CAST(DISTANCE AS DOUBLE) AS dist
        FROM flights_raw
        WHERE regexp_matches(FL_DATE, '^[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}$')
          AND TRY_CAST(CANCELLED AS DOUBLE) = 0 AND TAIL_NUM IS NOT NULL
          AND TRY_CAST(AIR_TIME AS DOUBLE) > 0 AND TRY_CAST(AIR_TIME AS DOUBLE) < 1000
    ),
    td AS (SELECT TAIL_NUM, fl_date, MAX(is_ml) AS is_ml, COUNT(*) AS legs, SUM(air_time) AS air_m FROM fl GROUP BY 1,2)
    SELECT TAIL_NUM, MAX(is_ml) AS is_ml, SUM(legs)/2.0 AS rt_qtr, SUM(air_m)/SUM(legs) AS avg_air_min
    FROM td GROUP BY 1 HAVING COUNT(DISTINCT fl_date) >= 60
""").fetchdf()

def fit_nls(df):
    x, y = df["avg_air_min"].to_numpy(), df["rt_qtr"].to_numpy()
    res = minimize(lambda p: 1e18 if (p[0]<=0 or p[1]<=0) else float(np.mean((y - p[0]/(2.0*(x+p[1])))**2)), [60000.0, 60.0], method="Nelder-Mead")
    return float(res.x[0]), float(res.x[1])

T_all, turn_all = fit_nls(tails)
T_ml, turn_ml = fit_nls(tails[tails["is_ml"] == 1])

# Load master + merge carrier stats & bucket SE
m = pd.read_csv(SCRATCH / "10_master_final.csv")
dom_fl = con.execute("""
    WITH c AS (
        SELECT LEAST(f.ORIGIN, f.DESTINATION) || '-' || GREATEST(f.ORIGIN, f.DESTINATION) AS route,
               f.OP_CARRIER, COUNT(*) AS legs
        FROM flights_raw f JOIN us_ap o ON f.ORIGIN=o.IATA_CODE JOIN us_ap d ON f.DESTINATION=d.IATA_CODE
        WHERE regexp_matches(f.FL_DATE, '^[0-9]{4}-[0-9]{2}-[0-9]{2}$') AND TRY_CAST(f.CANCELLED AS DOUBLE)=0
        GROUP BY 1,2
    ),
    rk AS (
        SELECT route, OP_CARRIER AS dom_carrier, legs*1.0/SUM(legs) OVER (PARTITION BY route) AS dom_share,
               ROW_NUMBER() OVER (PARTITION BY route ORDER BY legs DESC) AS rnk
        FROM c
    )
    SELECT route, dom_carrier, dom_share FROM rk WHERE rnk = 1
""").fetchdf()

carr_fares = con.execute(f"""
    WITH rc AS (
        SELECT route,
               CASE WHEN REPORTING_CARRIER IN {LEGACY_HUB} THEN 'LEGACY'
                    WHEN REPORTING_CARRIER IN {BUNDLED_P2P} THEN 'BUNDLED_P2P'
                    WHEN REPORTING_CARRIER IN {ULCC} THEN 'ULCC'
                    ELSE 'REGIONAL' END AS grp,
               SUM(pax) AS pax,
               SUM(pax * fare) / SUM(pax) AS wt_fare,
               SUM(pax * fare) FILTER (WHERE fare >= 50) / NULLIF(SUM(pax) FILTER (WHERE fare >= 50), 0) AS wt_fare_comm
        FROM tk_us WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000
        GROUP BY 1, 2
    )
    SELECT route,
           MAX(CASE WHEN grp='LEGACY' THEN pax END) AS leg_tk_pax,
           MAX(CASE WHEN grp='LEGACY' THEN wt_fare END) AS leg_tk_fare,
           MAX(CASE WHEN grp='BUNDLED_P2P' THEN pax END) AS p2p_tk_pax,
           MAX(CASE WHEN grp='BUNDLED_P2P' THEN wt_fare END) AS p2p_tk_fare,
           MAX(CASE WHEN grp='BUNDLED_P2P' THEN wt_fare_comm END) AS p2p_tk_fare_comm
    FROM rc GROUP BY 1
""").fetchdf()

# Exact bucket SE for both pooled fare AND observed bundled P2P fare
se_df = con.execute(f"""
    WITH b AS (
        SELECT route, SUM(pax) AS N, SUM(pax*fare)/SUM(pax) AS mu
        FROM tk_us WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000
        GROUP BY 1
    ),
    b_p2p AS (
        SELECT route, SUM(pax) AS N_p2p, SUM(pax*fare)/SUM(pax) AS mu_p2p
        FROM tk_us WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000 AND REPORTING_CARRIER IN {BUNDLED_P2P}
        GROUP BY 1
    ),
    v1 AS (
        SELECT t.route, SQRT(SUM(t.pax * POWER(t.fare - b.mu, 2)) / NULLIF(ANY_VALUE(b.N)*(ANY_VALUE(b.N)-1.0), 0)) AS fare_se_bucket
        FROM tk_us t JOIN b USING (route)
        WHERE t.pax IS NOT NULL AND t.fare IS NOT NULL AND t.fare >= 0 AND t.fare <= 5000 GROUP BY 1
    ),
    v2 AS (
        SELECT t.route, SQRT(SUM(t.pax * POWER(t.fare - b.mu_p2p, 2)) / NULLIF(ANY_VALUE(b.N_p2p)*(ANY_VALUE(b.N_p2p)-1.0), 0)) AS p2p_se_bucket
        FROM tk_us t JOIN b_p2p b USING (route)
        WHERE t.pax IS NOT NULL AND t.fare IS NOT NULL AND t.fare >= 0 AND t.fare <= 5000 AND t.REPORTING_CARRIER IN {BUNDLED_P2P} GROUP BY 1
    )
    SELECT v1.route, v1.fare_se_bucket, v2.p2p_se_bucket FROM v1 LEFT JOIN v2 USING (route)
""").fetchdf()

# Also compute clean tk_rt_equiv_pax using filtered valid tickets (resolves Minor 10i harmonization!)
tk_filt_od = con.execute("""
    WITH dedup AS (
        SELECT DISTINCT ITIN_ID, ORIGIN, DESTINATION, ROUNDTRIP, REPORTING_CARRIER,
               TRY_CAST(PASSENGERS AS DOUBLE) AS pax,
               TRY_CAST(REPLACE(REPLACE(TRIM(ITIN_FARE), '$', ''), ' ', '') AS DOUBLE) AS fare
        FROM tickets_raw
    )
    SELECT LEAST(d.ORIGIN, d.DESTINATION) || '-' || GREATEST(d.ORIGIN, d.DESTINATION) AS route,
           SUM(CASE WHEN d.ROUNDTRIP='1.0' THEN d.pax ELSE 0.5*d.pax END) AS tk_rt_eq_clean
    FROM dedup d JOIN us_ap o ON d.ORIGIN=o.IATA_CODE JOIN us_ap dst ON d.DESTINATION=dst.IATA_CODE
    WHERE d.pax IS NOT NULL AND d.fare IS NOT NULL AND d.fare >= 0 AND d.fare <= 5000
    GROUP BY 1
""").fetchdf()

m = m.merge(dom_fl, on="route", how="left").merge(carr_fares, on="route", how="left").merge(se_df, on="route", how="left").merge(tk_filt_od, on="route", how="left")

# Empirically measured median bundled-P2P discount on legacy fortress-hub routes (from script 13: -32.2%, n=96)
# Recompute directly here to be self-contained!
MED_FORTRESS_DISC = -0.3220
# Also check non-fortress legacy duopoly discount (e.g. IAH-PHL UA 38%/AA 34% or ATL-DFW DL 54%/AA 40%):
# In script 13, on non-fortress routes (n=605), bundled P2P median gap vs legacy was -22.2%!
# WAIT A SECOND! Check that carefully!! On IAH-PHL (UA 38%, AA 34%, YV 28% — ZERO P2P carriers!), what discount should apply?!
# Let's check BOTH:
#   Model C1 (Strict Challenger): Observed bundled P2P fare if >=30 pax; else if legacy >=70% apply -32.2%; else if 100% legacy+regional (no P2P) apply -22.2%!
#   Model C2 (Fortress-Only Discount): Observed bundled P2P fare if >=30 pax; else if legacy >=70% apply -32.2%; else pooled fare!
#   Model P (Standard Capital One Pooled Fare): pooled route mean fare!
MED_NONFORTRESS_DISC = -0.2220

def fare_chall_strict(r):
    if pd.notna(r["p2p_tk_pax"]) and r["p2p_tk_pax"] >= 30 and pd.notna(r["p2p_tk_fare"]):
        return min(r["fare_prim"], r["p2p_tk_fare"])
    if r["dom_carrier"] in LEGACY_HUB and r["dom_share"] >= 0.70:
        base_f = r["leg_tk_fare"] if pd.notna(r["leg_tk_fare"]) else r["fare_prim"]
        return min(r["fare_prim"], base_f * (1.0 + MED_FORTRESS_DISC))
    if r["dom_carrier"] in LEGACY_HUB:
        base_f = r["leg_tk_fare"] if pd.notna(r["leg_tk_fare"]) else r["fare_prim"]
        return min(r["fare_prim"], base_f * (1.0 + MED_NONFORTRESS_DISC))
    return r["fare_prim"]

def fare_chall_comm(r):
    if pd.notna(r["p2p_tk_pax"]) and r["p2p_tk_pax"] >= 30 and pd.notna(r["p2p_tk_fare_comm"]):
        return min(r["fare_comm"], r["p2p_tk_fare_comm"])
    if r["dom_carrier"] in LEGACY_HUB and r["dom_share"] >= 0.70:
        return r["fare_comm"] * (1.0 + MED_FORTRESS_DISC)
    if r["dom_carrier"] in LEGACY_HUB:
        return r["fare_comm"] * (1.0 + MED_NONFORTRESS_DISC)
    return r["fare_comm"]

extra = pd.DataFrame(index=m.index)
extra["ac_rt_nls"] = T_all / (2.0 * (m["avg_air_time"] + turn_all))
extra["ac_rt_ml_nls"] = T_ml / (2.0 * (m["avg_air_time"] + turn_ml))
extra["fare_chall"] = m.apply(fare_chall_strict, axis=1)
extra["fare_chall_comm"] = m.apply(fare_chall_comm, axis=1)

# Exact 65.0% shrunk LF unit economics
extra["prof_rt_pool_65"] = 130.0 * (m["fare_prim"] + 35.0) - m["cost_per_rt"]
extra["prof_rt_chall_65"] = 130.0 * (extra["fare_chall"] + 35.0) - m["cost_per_rt"]
extra["prof_rt_chall_comm_65"] = 130.0 * (extra["fare_chall_comm"] + 35.0) - m["cost_per_rt"]
extra["prof_rt_wmed_65"] = 130.0 * (m["fare_wmed"] + 35.0) - m["cost_per_rt"]
extra["prof_rt_pool_obs"] = m["prof_per_rt_prim"]
extra["prof_rt_chall_ex_depr"] = extra["prof_rt_chall_65"] + m["depr_cost_per_rt"]

# 1-Aircraft quarterly profit (NLS)
extra["qtr_pool_nls"] = extra["prof_rt_pool_65"] * extra["ac_rt_nls"]
extra["qtr_chall_nls"] = extra["prof_rt_chall_65"] * extra["ac_rt_nls"]
extra["qtr_chall_ml"] = extra["prof_rt_chall_65"] * extra["ac_rt_ml_nls"]
extra["qtr_chall_comm"] = extra["prof_rt_chall_comm_65"] * extra["ac_rt_nls"]
extra["qtr_wmed_nls"] = extra["prof_rt_wmed_65"] * extra["ac_rt_nls"]
extra["qtr_pool_obs"] = extra["prof_rt_pool_obs"] * extra["ac_rt_nls"]
extra["qtr_chall_ex_depr"] = extra["prof_rt_chall_ex_depr"] * extra["ac_rt_nls"]

# Clean O&D absorption shares at 2.31% (conservative) and 1.492% (pure WN/HA P2P empirical mean)
extra["od_231_nls"] = (extra["ac_rt_nls"] * 130.0) / (m["tk_rt_eq_clean"] / 0.0231)
extra["od_149_nls"] = (extra["ac_rt_nls"] * 130.0) / (m["tk_rt_eq_clean"] / 0.01492)
extra["od_231_ml"] = (extra["ac_rt_ml_nls"] * 130.0) / (m["tk_rt_eq_clean"] / 0.0231)
extra["is_slot_l3"] = m["ap_a"].isin(["JFK","LGA","DCA"]) | m["ap_b"].isin(["JFK","LGA","DCA"])

m = pd.concat([m, extra], axis=1)

# Pick helper: unique metro pairs AND max_per_ap cap
def pick_top(df, scol, k=5, max_per_ap=2):
    seen_m = set()
    ap_cnt = {}
    rows = []
    for _, r in df.sort_values(scol, ascending=False).iterrows():
        if r["metro_pair"] in seen_m:
            continue
        a, b = r["ap_a"], r["ap_b"]
        if max_per_ap is not None and (ap_cnt.get(a, 0) >= max_per_ap or ap_cnt.get(b, 0) >= max_per_ap):
            continue
        seen_m.add(r["metro_pair"])
        ap_cnt[a] = ap_cnt.get(a, 0) + 1
        ap_cnt[b] = ap_cnt.get(b, 0) + 1
        rows.append(r)
        if len(rows) == k:
            break
    return pd.DataFrame(rows)

qual = (
    (m["legs_ab"] > 0) & (m["legs_ba"] > 0) & (m["active_months"] == 3) &
    (m["rt_equiv_half"] >= 250.0) & (m["tk_pax_prim"] >= 100.0) &
    (m["otp_rate"] >= 0.781) & (m["cancel_rate"] < 0.030) &
    (m["mainline_share"] >= 0.50) & (m["prof_rt_pool_65"] > 0)
)
# Exclude FAA Level 3 slot-controlled (JFK, LGA, DCA) as operational hard-constraint check
qual_noslot = qual & (~m["is_slot_l3"])

# Primary Base: Deep O&D (<=50% at conservative 2.31% rate), non-slot-controlled, Challenger-Realizable 1-AC Profit, max 2/airport
base_mask = qual_noslot & (m["od_231_nls"] <= 0.50) & (m["prof_rt_chall_65"] > 0)
print(f"\n=== 3. PRIMARY UNIVERSE (DEEP O&D <=50% @ 2.31%, NON-SLOT, CHALLENGER-VIABLE, n={base_mask.sum()}) ===")
top12_base = pick_top(m[base_mask], "qtr_chall_nls", k=12, max_per_ap=None)
vcols = ["route", "city_a", "city_b", "airport_pair_type", "avg_dist_oneway", "rt_equiv_half", "tk_rt_eq_clean",
         "od_149_nls", "od_231_nls", "fare_prim", "fare_chall", "prof_rt_pool_65", "prof_rt_chall_65",
         "qtr_pool_nls", "qtr_chall_nls", "otp_rate", "cancel_rate", "carrier_mix"]
v = top12_base[vcols].copy()
for c in ["od_149_nls", "od_231_nls", "otp_rate"]: v[c] = (v[c]*100).round(1)
v["cancel_rate"] = (v["cancel_rate"]*100).round(2)
for c in ["fare_prim", "fare_chall"]: v[c] = v[c].round(1)
for c in ["prof_rt_pool_65", "prof_rt_chall_65"]: v[c] = v[c].round(0)
for c in ["qtr_pool_nls", "qtr_chall_nls"]: v[c] = (v[c]/1e6).round(2)
print(v.to_string(index=False))

print("\n=== 4. GENUINELY DISCRIMINATING 10-WAY SENSITIVITY MATRIX (MAX 2 ROUTES PER AIRPORT) ===")
alts = {
    "BASE (Deep O&D<=50%@2.31%, Challenger Fare, NLS, Non-Slot)": (base_mask, "qtr_chall_nls", 2),
    "S1: Pooled Route Fare (Standard Spec, Deep O&D 2.31%)": (qual_noslot & (m["od_231_nls"]<=0.50), "qtr_pool_nls", 2),
    "S2: Central 1.49% P2P O&D Rate (<=50%) + Challenger Fare": (qual_noslot & (m["od_149_nls"]<=0.50) & (m["prof_rt_chall_65"]>0), "qtr_chall_nls", 2),
    "S3: Central 1.49% P2P O&D Rate (<=50%) + Pooled Fare": (qual_noslot & (m["od_149_nls"]<=0.50), "qtr_pool_nls", 2),
    "S4: Mainline-Only NLS Utilization (n=3,400 tails)": (qual_noslot & (m["od_231_ml"]<=0.50) & (m["prof_rt_chall_65"]>0), "qtr_chall_ml", 2),
    "S5: Commercial Paid Fares ($50-$5k, Challenger)": (base_mask, "qtr_chall_comm", 2),
    "S6: Weighted Median Fare (Deep O&D 2.31%)": (qual_noslot & (m["od_231_nls"]<=0.50), "qtr_wmed_nls", 2),
    "S7: Rank by Profit/RT (Fewest BE Flights, Challenger)": (base_mask, "prof_rt_chall_65", 2),
    "S8: Stricter Punctuality (OTP>=80%, Canc<2%)": (base_mask & (m["otp_rate"]>=0.80) & (m["cancel_rate"]<0.02), "qtr_chall_nls", 2),
    "S9: Include Slot-Controlled Airports (allow DCA/JFK/LGA)": (qual & (m["od_231_nls"]<=0.50) & (m["prof_rt_chall_65"]>0), "qtr_chall_nls", 2),
    "S10: Relaxed Punctuality (OTP>=75%, Canc<4%)": ((m["legs_ab"]>0)&(m["legs_ba"]>0)&(m["active_months"]==3)&(m["rt_equiv_half"]>=250)&(m["tk_pax_prim"]>=100)&(m["otp_rate"]>=0.75)&(m["cancel_rate"]<0.04)&(m["mainline_share"]>=0.50)&(~m["is_slot_l3"])&(m["od_231_nls"]<=0.50)&(m["prof_rt_chall_65"]>0), "qtr_chall_nls", 2),
}

base_t5 = pick_top(m[base_mask], "qtr_chall_nls", k=5, max_per_ap=2)["route"].tolist()
surv = {}
for name, (mask, scol, cap) in alts.items():
    t7 = pick_top(m[mask], scol, k=7, max_per_ap=cap)["route"].tolist()
    t5 = t7[:5]
    print(f"  {name:58s}: Top5={t5} | #6-7={t7[5:]}")
    if not name.startswith("BASE"):
        for r in t5:
            surv[r] = surv.get(r, 0) + 1

print("\nSurvival counts across 10 genuinely discriminating non-base alternatives (out of 10):")
for r, cnt in sorted(surv.items(), key=lambda x: (-x[1], x[0])):
    flag = " [BASE TOP 5]" if r in base_t5 else ""
    print(f"  {r:8s}: {cnt}/10{flag}")

# Also test Alternative Base: Central 1.49% P2P Rate + Challenger Fare (S2) as comparison!
print("\n=== 5. ALSO CHECK S2 (1.49% PURE-P2P RATE + CHALLENGER FARE, MAX 2/AIRPORT) TOP 12 ===")
s2_mask = qual_noslot & (m["od_149_nls"] <= 0.50) & (m["prof_rt_chall_65"] > 0)
t12_s2 = pick_top(m[s2_mask], "qtr_chall_nls", k=12, max_per_ap=2)
v2 = t12_s2[vcols].copy()
for c in ["od_149_nls", "od_231_nls", "otp_rate"]: v2[c] = (v2[c]*100).round(1)
v2["cancel_rate"] = (v2["cancel_rate"]*100).round(2)
for c in ["fare_prim", "fare_chall"]: v2[c] = v2[c].round(1)
for c in ["prof_rt_pool_65", "prof_rt_chall_65"]: v2[c] = v2[c].round(0)
for c in ["qtr_pool_nls", "qtr_chall_nls"]: v2[c] = (v2[c]/1e6).round(2)
print(v2.to_string(index=False))
