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
SELECT IATA_CODE, TYPE, NAME, MUNICIPALITY,
       CASE WHEN TYPE='large_airport' THEN 10000.0 ELSE 5000.0 END AS fee,
       CASE WHEN TYPE='large_airport' THEN 'L' ELSE 'M' END AS sz
FROM airports_raw
WHERE ISO_COUNTRY = 'US' AND TYPE IN ('medium_airport', 'large_airport')
  AND IATA_CODE IS NOT NULL AND TRIM(IATA_CODE) != ''
""")

# ==============================================================================
# 1. BLOCKER 1: UNBIASED DIRECT UTILIZATION FIT (MAINLINE VS ALL TAILS)
# ==============================================================================
tails = con.execute(f"""
    WITH fl AS (
        SELECT
            TRY_STRPTIME(FL_DATE, '%Y-%m-%d')::DATE AS fl_date,
            TAIL_NUM,
            OP_CARRIER,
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
               COUNT(*) AS legs_day, SUM(air_time) AS air_min_day, AVG(distance) AS avg_dist
        FROM fl GROUP BY 1, 2
    )
    SELECT
        TAIL_NUM,
        MAX(is_ml) AS is_ml,
        ANY_VALUE(carrier) AS carrier,
        COUNT(DISTINCT fl_date) AS active_days,
        SUM(legs_day) / 2.0 AS rt_qtr,
        SUM(air_min_day) / SUM(legs_day) AS avg_air_min,
        AVG(avg_dist) AS avg_dist
    FROM td
    GROUP BY 1
    HAVING COUNT(DISTINCT fl_date) >= 60
""").fetchdf()

def haul_band(d):
    if d < 500: return "<500"
    if d < 1000: return "500-999"
    if d < 1500: return "1000-1499"
    if d < 2000: return "1500-1999"
    return "2000+"
tails["haul_band"] = tails["avg_dist"].apply(haul_band)

# Fit direct NLS & L1 on RT_qtr = T / (2 * (air_min + turn)) for BOTH all tails and mainline-only
def fit_direct(df, loss="l2"):
    x = df["avg_air_min"].to_numpy()
    y = df["rt_qtr"].to_numpy()
    def obj(params):
        T, turn = params
        if T <= 0 or turn <= 0:
            return 1e18
        pred = T / (2.0 * (x + turn))
        if loss == "l2":
            return float(np.mean((y - pred) ** 2))
        return float(np.mean(np.abs(y - pred)))
    res = minimize(obj, [60000.0, 60.0], method="Nelder-Mead")
    return float(res.x[0]), float(res.x[1])

T_all_nls, turn_all_nls = fit_direct(tails, "l2")
T_all_l1, turn_all_l1 = fit_direct(tails, "l1")
ml_tails = tails[tails["is_ml"] == 1].copy()
T_ml_nls, turn_ml_nls = fit_direct(ml_tails, "l2")
T_ml_l1, turn_ml_l1 = fit_direct(ml_tails, "l1")

# Also fit flexible power/log-linear direct NLS on mainline tails: RT_qtr = T / (2 * (air_min^alpha + turn)) or piecewise
# Check carrier breakdown of mainline tails to understand why turn=37 min on mainline!
print("=== 1. MAINLINE TAIL UTILIZATION BY CARRIER & HAUL BAND ===")
print(ml_tails.groupby("carrier").agg(
    n=("TAIL_NUM", "count"), med_dist=("avg_dist", "median"), med_air=("avg_air_min", "median"), med_rt=("rt_qtr", "median")
).sort_values("n", ascending=False).round(1).to_string())

print(f"\nAll tails (n={len(tails)}) direct NLS: T={T_all_nls:,.0f} min ({T_all_nls/60:.1f} hrs), turn={turn_all_nls:.1f} min/leg")
print(f"Mainline  (n={len(ml_tails)}) direct NLS: T={T_ml_nls:,.0f} min ({T_ml_nls/60:.1f} hrs), turn={turn_ml_nls:.1f} min/leg")

# Check haul-band accuracy of All-NLS vs Mainline-NLS (both on all tails and on mainline tails!)
for label, df_eval, T, turn in [
    ("All-tails NLS evaluated on All tails", tails, T_all_nls, turn_all_nls),
    ("All-tails NLS evaluated on Mainline tails", ml_tails, T_all_nls, turn_all_nls),
    ("Mainline NLS evaluated on Mainline tails", ml_tails, T_ml_nls, turn_ml_nls),
]:
    tmp = df_eval.copy()
    tmp["pred"] = T / (2.0 * (tmp["avg_air_min"] + turn))
    g = tmp.groupby("haul_band").agg(n=("rt_qtr", "count"), obs_med=("rt_qtr", "median"), pred_med=("pred", "median")).reindex(["<500","500-999","1000-1499","1500-1999","2000+"])
    g["err_pct"] = 100.0 * (g["pred_med"] - g["obs_med"]) / g["obs_med"]
    print(f"\n{label}:")
    print(g.round(2).to_string())

# ==============================================================================
# 2. BLOCKER 2: CLEAN TICKET-TO-FLIGHT SAMPLING RATE ON PURE POINT-TO-POINT ROUTES
# ==============================================================================
print("\n=== 2. CLEAN EMPIRICAL TICKET SAMPLING RATE ON PURE POINT-TO-POINT ROUTES ===")
m = pd.read_csv(SCRATCH / "10_master_final.csv")
# Look at pure point-to-point routes operated 100% by WN or HA (minimal hub-connecting traffic, mainline jets)
p2p_pure = m[
    (m["carrier_mix"].str.contains("^WN:100%|^HA:100%", regex=True, na=False)) &
    (m["rt_equiv_half"] >= 250) & (m["tk_pax_prim"] >= 200)
].copy()
# Compare matched-route ratio across different pure P2P subsets
print(f"Pure WN:100% or HA:100% routes (>=250 RTs, >=200 pax, n={len(p2p_pure)}):")
print(p2p_pure["tk_all_to_fl_pct"].describe(percentiles=[0.1, 0.25, 0.5, 0.75, 0.9]).round(3).to_string())
print("Hawaiian inter-island (HA:100%, pure zero-connecting local islands):")
ha_routes = m[m["carrier_mix"].str.contains("^HA:100%", regex=True, na=False) & (m["rt_equiv_half"] >= 250)]
print(ha_routes[["route", "avg_dist_oneway", "rt_equiv_half", "tk_rt_equiv_pax", "tk_all_to_fl_pct"]].round(2).to_string(index=False))
print("Top 15 deepest O&D US mainline routes (>=1000 RTs, >=80% mainline):")
deep_ml = m[(m["rt_equiv_half"] >= 1000) & (m["mainline_share"] >= 0.80)].sort_values("tk_all_to_fl_pct", ascending=False)
print(deep_ml[["route", "rt_equiv_half", "tk_rt_equiv_pax", "tk_all_to_fl_pct", "carrier_mix"]].head(15).round(2).to_string(index=False))

# ==============================================================================
# 3. BLOCKER 3: SYSTEM-WIDE EMPIRICAL HUB-ENTRY FARE DISCOUNT (WN/AS/B6 VS DL/AA/UA)
# ==============================================================================
print("\n=== 3. SYSTEM-WIDE CARRIER FARE CHASM AUDIT (TICKETS.CSV REPORTING_CARRIER) ===")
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

# Measure empirical fare gap on routes where BOTH a legacy (AA/DL/UA) and a bundled P2P (WN/AS/B6) carry >=30 sampled pax
head_to_head = con.execute(f"""
    WITH rc AS (
        SELECT route,
               CASE
                   WHEN REPORTING_CARRIER IN {LEGACY_HUB} THEN 'LEGACY'
                   WHEN REPORTING_CARRIER IN {BUNDLED_P2P} THEN 'BUNDLED_P2P'
                   WHEN REPORTING_CARRIER IN {ULCC} THEN 'ULCC'
                   ELSE 'OTHER'
               END AS grp,
               SUM(pax) AS pax,
               SUM(pax * fare) / SUM(pax) AS wt_fare
        FROM tk_us
        WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000
        GROUP BY 1, 2
    ),
    piv AS (
        SELECT route,
               MAX(CASE WHEN grp='LEGACY' THEN pax END) AS leg_pax,
               MAX(CASE WHEN grp='LEGACY' THEN wt_fare END) AS leg_fare,
               MAX(CASE WHEN grp='BUNDLED_P2P' THEN pax END) AS p2p_pax,
               MAX(CASE WHEN grp='BUNDLED_P2P' THEN wt_fare END) AS p2p_fare,
               MAX(CASE WHEN grp='ULCC' THEN pax END) AS ulcc_pax,
               MAX(CASE WHEN grp='ULCC' THEN wt_fare END) AS ulcc_fare
        FROM rc GROUP BY 1
    )
    SELECT p.*,
           (p.p2p_fare - p.leg_fare) / p.leg_fare AS p2p_vs_leg_pct
    FROM piv p
    WHERE p.leg_pax >= 30 AND p.p2p_pax >= 30
""").fetchdf()

# Merge with flight carrier dominance (top_carrier_share & dominant carrier)
dom_fl = con.execute("""
    WITH c AS (
        SELECT LEAST(f.ORIGIN, f.DESTINATION) || '-' || GREATEST(f.ORIGIN, f.DESTINATION) AS route,
               f.OP_CARRIER, COUNT(*) AS legs
        FROM flights_raw f
        JOIN us_ap o ON f.ORIGIN = o.IATA_CODE
        JOIN us_ap d ON f.DESTINATION = d.IATA_CODE
        WHERE regexp_matches(f.FL_DATE, '^[0-9]{4}-[0-9]{2}-[0-9]{2}$')
          AND TRY_CAST(f.CANCELLED AS DOUBLE) = 0
        GROUP BY 1, 2
    ),
    rk AS (
        SELECT route, OP_CARRIER AS dom_carrier, legs,
               legs * 1.0 / SUM(legs) OVER (PARTITION BY route) AS dom_share,
               ROW_NUMBER() OVER (PARTITION BY route ORDER BY legs DESC) AS rnk
        FROM c
    )
    SELECT route, dom_carrier, dom_share FROM rk WHERE rnk = 1
""").fetchdf()

h2h = head_to_head.merge(dom_fl, on="route", how="left")
h2h["is_fortress_legacy"] = h2h["dom_carrier"].isin(LEGACY_HUB) & (h2h["dom_share"] >= 0.70)
h2h["is_competitive_or_p2p"] = ~h2h["is_fortress_legacy"]

print("Bundled P2P (WN/AS/B6/HA) vs Legacy (AA/DL/UA) head-to-head fare gap (>=30 pax each):")
print(h2h.groupby("is_fortress_legacy").agg(
    n_routes=("route", "count"),
    med_leg_fare=("leg_fare", "median"),
    med_p2p_fare=("p2p_fare", "median"),
    med_gap_pct=("p2p_vs_leg_pct", lambda s: 100*np.median(s)),
    q25_gap_pct=("p2p_vs_leg_pct", lambda s: 100*np.percentile(s, 25)),
    q75_gap_pct=("p2p_vs_leg_pct", lambda s: 100*np.percentile(s, 75))
).round(1).to_string())

# ==============================================================================
# 4. SCORE ALL ELIGIBLE ROUTES ON BOTH POOLED & CHALLENGER-REALIZABLE FARES
#    USING UNBIASED DIRECT NLS UTILIZATION & CONSERVATIVE 2.31% O&D CHECK!
# ==============================================================================
# Compute per-route bundled P2P fare and non-dominant challenger fare from Tickets.csv
carr_fares = con.execute(f"""
    WITH rc AS (
        SELECT route,
               CASE
                   WHEN REPORTING_CARRIER IN {LEGACY_HUB} THEN 'LEGACY'
                   WHEN REPORTING_CARRIER IN {BUNDLED_P2P} THEN 'BUNDLED_P2P'
                   WHEN REPORTING_CARRIER IN {ULCC} THEN 'ULCC'
                   ELSE 'REGIONAL'
               END AS grp,
               SUM(pax) AS pax,
               SUM(pax * fare) / SUM(pax) AS wt_fare
        FROM tk_us
        WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000
        GROUP BY 1, 2
    )
    SELECT route,
           MAX(CASE WHEN grp='LEGACY' THEN pax END) AS leg_tk_pax,
           MAX(CASE WHEN grp='LEGACY' THEN wt_fare END) AS leg_tk_fare,
           MAX(CASE WHEN grp='BUNDLED_P2P' THEN pax END) AS p2p_tk_pax,
           MAX(CASE WHEN grp='BUNDLED_P2P' THEN wt_fare END) AS p2p_tk_fare,
           MAX(CASE WHEN grp='ULCC' THEN pax END) AS ulcc_tk_pax,
           MAX(CASE WHEN grp='ULCC' THEN wt_fare END) AS ulcc_tk_fare
    FROM rc GROUP BY 1
""").fetchdf()

m = m.merge(dom_fl, on="route", how="left").merge(carr_fares, on="route", how="left")

# Unbiased All-tails NLS utilization AND Mainline-only NLS utilization
m["ac_rt_nls"] = T_all_nls / (2.0 * (m["avg_air_time"] + turn_all_nls))
m["ac_rt_ml_nls"] = T_ml_nls / (2.0 * (m["avg_air_time"] + turn_ml_nls))

# Clean frequency-bucket pax SE (not cluster SE!)
# Recompute exact pax SE with N*(N-1) denominator directly from Tickets
se_pax_df = con.execute("""
    WITH b AS (
        SELECT route,
               SUM(pax) AS N,
               SUM(pax * fare) / SUM(pax) AS mu
        FROM tk_us
        WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000
        GROUP BY 1
    )
    SELECT t.route,
           SQRT(SUM(t.pax * POWER(t.fare - b.mu, 2)) / NULLIF(ANY_VALUE(b.N) * (ANY_VALUE(b.N) - 1.0), 0)) AS fare_se_bucket
    FROM tk_us t JOIN b USING (route)
    WHERE t.pax IS NOT NULL AND t.fare IS NOT NULL AND t.fare >= 0 AND t.fare <= 5000
    GROUP BY 1
""").fetchdf()
m = m.merge(se_pax_df, on="route", how="left")

# Exact 65.0% shrunk LF profit per RT (eliminates synthetic F=0.96 occupancy noise — resolves Major 8!)
# Profit/RT at 65% LF = 130 * (fare + 35) - cost_per_rt
m["prof_rt_65"] = 130.0 * (m["fare_prim"] + 35.0) - m["cost_per_rt"]
m["ac_qtr_nls_65"] = m["prof_rt_65"] * m["ac_rt_nls"]
m["be_rts_65"] = np.where(m["prof_rt_65"] > 0, 90_000_000.0 / m["prof_rt_65"], np.nan)
m["be_yrs_nls_65"] = np.where(m["ac_qtr_nls_65"] > 0, 90_000_000.0 / (4.0 * m["ac_qtr_nls_65"]), np.nan)

# Challenger-realizable fare:
# 1. If a bundled P2P carrier (WN/AS/B6/HA) already has >=30 sampled pax on the route, use min(pooled fare, actual observed bundled P2P fare)!
# 2. If it's a legacy fortress-hub monopoly (dom_carrier in AA/DL/UA & dom_share >= 70%) with NO bundled P2P carrier (>=30 pax), apply the empirically measured median fortress-hub P2P discount!
med_fortress_disc = float(h2h.loc[h2h["is_fortress_legacy"], "p2p_vs_leg_pct"].median())
print(f"\nEmpirically measured median bundled-P2P discount on legacy fortress-hub routes (>=70% share, n={h2h['is_fortress_legacy'].sum()}): {100*med_fortress_disc:.1f}%")

def challenger_fare(r):
    if pd.notna(r["p2p_tk_pax"]) and r["p2p_tk_pax"] >= 30 and pd.notna(r["p2p_tk_fare"]):
        return min(r["fare_prim"], r["p2p_tk_fare"])
    if r["dom_carrier"] in LEGACY_HUB and r["dom_share"] >= 0.70:
        # Use observed legacy fare * (1 + med_fortress_disc), capped at pooled fare
        base_f = r["leg_tk_fare"] if pd.notna(r["leg_tk_fare"]) else r["fare_prim"]
        return min(r["fare_prim"], base_f * (1.0 + med_fortress_disc))
    return r["fare_prim"]

m["fare_challenger"] = m.apply(challenger_fare, axis=1)
m["challenger_fare_src"] = m.apply(
    lambda r: "Observed P2P" if (pd.notna(r["p2p_tk_pax"]) and r["p2p_tk_pax"] >= 30)
              else ("Implied Hub Disc" if (r["dom_carrier"] in LEGACY_HUB and r["dom_share"] >= 0.70) else "Pooled (Comp)"),
    axis=1
)
m["prof_rt_chall_65"] = 130.0 * (m["fare_challenger"] + 35.0) - m["cost_per_rt"]
m["ac_qtr_chall_nls"] = m["prof_rt_chall_65"] * m["ac_rt_nls"]
m["be_rts_chall_65"] = np.where(m["prof_rt_chall_65"] > 0, 90_000_000.0 / m["prof_rt_chall_65"], np.nan)
m["be_yrs_chall_nls"] = np.where(m["ac_qtr_chall_nls"] > 0, 90_000_000.0 / (4.0 * m["ac_qtr_chall_nls"]), np.nan)

# Local O&D share at BOTH 1.51% (optimistic) AND 2.31% (conservative pure-O&D JFK-LAX rate) using unbiased NLS utilization!
# Also compute at 1.90% (midpoint / median pure P2P rate — check actual median from above!)
m["ac_qtr_pax_nls"] = m["ac_rt_nls"] * 130.0
m["od_share_nls_151"] = m["ac_qtr_pax_nls"] / (m["tk_rt_equiv_pax"] / 0.01510351)
m["od_share_nls_231"] = m["ac_qtr_pax_nls"] / (m["tk_rt_equiv_pax"] / 0.0231)

# Base quality screens (bidirectional all 3 months, >=250 RTs, >=100 RT pax, OTP>=78.1%, cancel<3.0%, mainline>=50%)
qual = (
    (m["legs_ab"] > 0) & (m["legs_ba"] > 0) & (m["active_months"] == 3) &
    (m["rt_equiv_half"] >= 250.0) & (m["tk_pax_prim"] >= 100.0) &
    (m["otp_rate"] >= 0.781) & (m["cancel_rate"] < 0.030) &
    (m["mainline_share"] >= 0.50) & (m["prof_rt_65"] > 0)
)

def top_uniq(df, scol, k=15):
    seen = set()
    rows = []
    for _, r in df.sort_values(scol, ascending=False).iterrows():
        if r["metro_pair"] not in seen:
            seen.add(r["metro_pair"])
            rows.append(r)
            if len(rows) == k: break
    return pd.DataFrame(rows)

def show_tbl(df, title):
    print(f"\n==================== {title} (n={len(df)}) ====================")
    cols = ["route", "city_a", "city_b", "avg_dist_oneway", "rt_equiv_half", "tk_rt_equiv_pax",
            "od_share_nls_151", "od_share_nls_231", "fare_prim", "fare_challenger", "challenger_fare_src",
            "prof_rt_65", "ac_qtr_nls_65", "be_yrs_nls_65",
            "prof_rt_chall_65", "ac_qtr_chall_nls", "be_yrs_chall_nls",
            "otp_rate", "cancel_rate", "carrier_mix"]
    v = df[cols].copy()
    for c in ["od_share_nls_151", "od_share_nls_231", "otp_rate"]: v[c] = (v[c]*100).round(1)
    v["cancel_rate"] = (v["cancel_rate"]*100).round(2)
    for c in ["fare_prim", "fare_challenger"]: v[c] = v[c].round(1)
    for c in ["prof_rt_65", "prof_rt_chall_65"]: v[c] = v[c].round(0)
    for c in ["ac_qtr_nls_65", "ac_qtr_chall_nls"]: v[c] = (v[c]/1e6).round(2)
    for c in ["be_yrs_nls_65", "be_yrs_chall_nls"]: v[c] = v[c].round(2)
    print(v.to_string(index=False))

# View 1: Conservative 2.31% O&D <= 50%, ranked by POOLED 1-AC profit
show_tbl(top_uniq(m[qual & (m["od_share_nls_231"] <= 0.50)], "ac_qtr_nls_65", 15),
         "VIEW 1: DEEP O&D (<=50% AT CONSERVATIVE 2.31% RATE) — RANKED BY POOLED-FARE 1-AC PROFIT")

# View 2: Conservative 2.31% O&D <= 50%, ranked by CHALLENGER-REALIZABLE 1-AC profit
show_tbl(top_uniq(m[qual & (m["od_share_nls_231"] <= 0.50)], "ac_qtr_chall_nls", 15),
         "VIEW 2: DEEP O&D (<=50% AT CONSERVATIVE 2.31% RATE) — RANKED BY CHALLENGER-REALIZABLE 1-AC PROFIT")

# View 3: Moderate O&D (<=65% at 2.31%, which ~ <=42% at 1.51% / <=50% at 1.78%), ranked by CHALLENGER-REALIZABLE 1-AC profit
show_tbl(top_uniq(m[qual & (m["od_share_nls_231"] <= 0.65)], "ac_qtr_chall_nls", 15),
         "VIEW 3: MODERATE-DEEP O&D (<=65% AT 2.31% RATE) — RANKED BY CHALLENGER-REALIZABLE 1-AC PROFIT")

# View 4: Standard 1.51% O&D <= 50% (NLS), ranked by POOLED vs CHALLENGER
show_tbl(top_uniq(m[qual & (m["od_share_nls_151"] <= 0.50)], "ac_qtr_nls_65", 15),
         "VIEW 4: 1.51% RATE O&D <= 50% (UNBIASED NLS) — RANKED BY POOLED-FARE 1-AC PROFIT")
show_tbl(top_uniq(m[qual & (m["od_share_nls_151"] <= 0.50)], "ac_qtr_chall_nls", 15),
         "VIEW 5: 1.51% RATE O&D <= 50% (UNBIASED NLS) — RANKED BY CHALLENGER-REALIZABLE 1-AC PROFIT")
