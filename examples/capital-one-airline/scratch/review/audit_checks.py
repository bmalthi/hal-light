import duckdb
import math
import numpy as np
import pandas as pd
from pathlib import Path
from scipy.optimize import minimize

ROOT = Path(".")
DATA_DIR = ROOT / "scratch/data/extracted"
SCRATCH = ROOT / "scratch"
OUT_PATH = SCRATCH / "review/audit_checks.txt"

con = duckdb.connect(":memory:")
con.execute(f"CREATE VIEW airports_raw AS SELECT * FROM read_csv('{DATA_DIR}/Airport_Codes.csv', all_varchar=true, header=true)")
con.execute(f"CREATE VIEW flights_raw AS SELECT * FROM read_csv('{DATA_DIR}/Flights.csv', all_varchar=true, header=true)")
con.execute(f"CREATE VIEW tickets_raw AS SELECT * FROM read_csv('{DATA_DIR}/Tickets.csv', all_varchar=true, header=true)")

lines = []
def log(s=""):
    lines.append(str(s))
    print(s)

con.execute("""
CREATE TEMP TABLE us_ap AS
SELECT IATA_CODE, TYPE, NAME, MUNICIPALITY,
       CASE WHEN TYPE = 'large_airport' THEN 10000.0 ELSE 5000.0 END AS fee
FROM airports_raw
WHERE ISO_COUNTRY = 'US' AND TYPE IN ('medium_airport', 'large_airport')
  AND IATA_CODE IS NOT NULL AND TRIM(IATA_CODE) != ''
""")

con.execute("""
CREATE TEMP TABLE fl_us AS
SELECT
    TRY_STRPTIME(f.FL_DATE, '%Y-%m-%d')::DATE AS fl_date,
    EXTRACT(MONTH FROM TRY_STRPTIME(f.FL_DATE, '%Y-%m-%d')::DATE) AS fl_month,
    f.OP_CARRIER, f.TAIL_NUM, f.ORIGIN, f.DESTINATION,
    LEAST(f.ORIGIN, f.DESTINATION) || '-' || GREATEST(f.ORIGIN, f.DESTINATION) AS route,
    TRY_CAST(f.DEP_DELAY AS DOUBLE) AS dep_delay,
    TRY_CAST(f.ARR_DELAY AS DOUBLE) AS arr_delay,
    TRY_CAST(f.CANCELLED AS DOUBLE) AS cancelled,
    TRY_CAST(f.AIR_TIME AS DOUBLE) AS air_time,
    TRY_CAST(f.DISTANCE AS DOUBLE) AS distance,
    TRY_CAST(f.OCCUPANCY_RATE AS DOUBLE) AS occ
FROM flights_raw f
JOIN us_ap o ON f.ORIGIN = o.IATA_CODE
JOIN us_ap d ON f.DESTINATION = d.IATA_CODE
WHERE regexp_matches(f.FL_DATE, '^[0-9]{4}-[0-9]{2}-[0-9]{2}$')
""")

con.execute("""
CREATE TEMP TABLE tk_all AS
SELECT DISTINCT
    ITIN_ID, ORIGIN, DESTINATION, ROUNDTRIP, REPORTING_CARRIER,
    LEAST(ORIGIN, DESTINATION) || '-' || GREATEST(ORIGIN, DESTINATION) AS route,
    TRY_CAST(PASSENGERS AS DOUBLE) AS pax,
    TRY_CAST(REPLACE(REPLACE(TRIM(ITIN_FARE), '$', ''), ' ', '') AS DOUBLE) AS fare
FROM tickets_raw
""")

m = pd.read_csv(SCRATCH / "10_master_final.csv")
REC5 = ["CLT-PHL", "ATL-RDU", "PHX-SAN", "CLT-TPA", "DTW-MSP"]

# ==============================================================================
# CHECK 1: SAMPLING RATE (1.51%) COVERAGE MISMATCH & O&D ABSORPTION SENSITIVITY
# ==============================================================================
log("=== CHECK 1: SAMPLING RATE DENOMINATOR / NUMERATOR COVERAGE & O&D ABSORPTION ===")
log(con.execute("""
    WITH fl_routes AS (SELECT DISTINCT route FROM fl_us WHERE cancelled = 0),
    fl_tot AS (SELECT COUNT(*) AS fl_legs, SUM(200.0 * occ) AS fl_pax_legs FROM fl_us WHERE cancelled = 0),
    tk_scope AS (
        SELECT
            CASE
                WHEN o.IATA_CODE IS NULL OR d.IATA_CODE IS NULL THEN 'Non-US-med/large'
                WHEN fr.route IS NOT NULL THEN 'US-med/large WITH nonstop flights'
                ELSE 'US-med/large CONNECTING-ONLY (no nonstop in Flights)'
            END AS bucket,
            COUNT(*) AS tk_rows,
            SUM(CASE WHEN t.ROUNDTRIP='1.0' THEN t.pax ELSE 0 END) AS rt_pax,
            SUM(CASE WHEN t.ROUNDTRIP='0.0' THEN t.pax ELSE 0 END) AS ow_pax,
            SUM(CASE WHEN t.ROUNDTRIP='1.0' THEN 2*t.pax ELSE t.pax END) AS tk_dir_legs
        FROM tk_all t
        LEFT JOIN us_ap o ON t.ORIGIN = o.IATA_CODE
        LEFT JOIN us_ap d ON t.DESTINATION = d.IATA_CODE
        LEFT JOIN fl_routes fr ON t.route = fr.route
        WHERE t.pax IS NOT NULL
        GROUP BY 1
    )
    SELECT bucket, tk_rows, rt_pax, ow_pax, tk_dir_legs,
           ROUND(100.0 * tk_dir_legs / SUM(tk_dir_legs) OVER (), 2) AS pct_of_tk,
           ROUND(100.0 * tk_dir_legs / (SELECT fl_pax_legs FROM fl_tot), 3) AS pct_of_fl_200seat_legs
    FROM tk_scope
    ORDER BY tk_dir_legs DESC
""").fetchdf().to_string(index=False))

# Check mainline share of Flights.csv legs
MAINLINE = ("WN", "DL", "AA", "UA", "B6", "AS", "NK", "F9", "G4", "HA")
log("\nMainline vs Regional legs in Flights.csv (US med/large non-canceled):")
log(con.execute(f"""
    SELECT CASE WHEN OP_CARRIER IN {MAINLINE} THEN 'Mainline' ELSE 'Regional' END AS carrier_type,
           COUNT(*) AS legs, ROUND(100.0 * COUNT(*) / SUM(COUNT(*)) OVER (), 2) AS pct_legs
    FROM fl_us WHERE cancelled = 0 GROUP BY 1
""").fetchdf().to_string(index=False))

# Check implied O&D shares on Rec 5 + runner-ups at 1.51% (sys), 2.31% (JFK-LAX/cons), and 2.5% (realistic DB1B/O&D)
log("\nRec 5 & Runner-ups: req_od_share_smooth at 1.51% (map.md) vs 2.31% (cons, in 10_master_final.csv) vs 1.24% (matched-only):")
SYS_R = 3589402.0 / 237653456.0
for r in REC5 + ["ATL-DCA", "ATL-PBI", "HNL-KOA", "HOU-MSY", "ATL-MSP", "SMF-SNA"]:
    row = m[m["route"] == r].iloc[0]
    s_sys = row["req_od_share_smooth"] * 100
    s_cons = row["req_od_share_smooth_cons"] * 100
    log(f"  {r:8s}: ac_rt_qtr={row['ac_rt_qtr_smooth']:5.1f} | tk_rt_eq={row['tk_rt_equiv_pax']:6.1f} | @1.51%={s_sys:5.1f}% | @2.31%={s_cons:5.1f}% | tk_all/fl={row['tk_all_to_fl_pct']:.2f}%")

# ==============================================================================
# CHECK 2: SMOOTH UTILIZATION MODEL (1/RT_qtr OLS vs NLS vs MEDIAN vs MAINLINE-ONLY)
# ==============================================================================
log("\n=== CHECK 2: SMOOTH AIRCRAFT UTILIZATION — JENSEN BIAS & MAINLINE-ONLY FIT ===")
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
        SELECT TAIL_NUM, fl_date, COUNT(*) AS legs_day, SUM(air_time) AS air_min_day,
               AVG(distance) AS avg_dist, MAX(is_ml) AS is_ml
        FROM fl GROUP BY 1, 2
    )
    SELECT TAIL_NUM, COUNT(DISTINCT fl_date) AS active_days,
           SUM(legs_day) / 2.0 AS rt_qtr,
           SUM(air_min_day) / SUM(legs_day) AS avg_air_min,
           AVG(avg_dist) AS avg_dist,
           AVG(is_ml) AS ml_share
    FROM td GROUP BY 1 HAVING COUNT(DISTINCT fl_date) >= 60
""").fetchdf()

def haul_band(d):
    if d < 500: return "<500"
    if d < 1000: return "500-999"
    if d < 1500: return "1000-1499"
    if d < 2000: return "1500-1999"
    return "2000+"
tails["haul_band"] = tails["avg_dist"].apply(haul_band)

# Model 1: Original 1/RT_qtr OLS (all 5,032 tails)
x = tails["avg_air_min"].to_numpy()
y = tails["rt_qtr"].to_numpy()
slope_inv, int_inv = np.polyfit(x, 1.0 / y, 1)

# Model 2: Direct NLS on RT_qtr = T / (2*(x + turn)) (all 5,032 tails)
res_nls = minimize(lambda p: np.mean((y - p[0] / (2.0 * (x + p[1]))) ** 2), [60000.0, 60.0], bounds=[(10000, 120000), (10, 200)])
T_nls, turn_nls = res_nls.x

# Model 3: Direct L1/Median fit on RT_qtr (all 5,032 tails)
res_l1 = minimize(lambda p: np.mean(np.abs(y - p[0] / (2.0 * (x + p[1])))), [60000.0, 60.0], method="Nelder-Mead")
T_l1, turn_l1 = res_l1.x

# Model 4: Mainline-only tails (ml_share >= 0.9) Direct NLS and L1
tails_ml = tails[tails["ml_share"] >= 0.9].copy()
xm, ym = tails_ml["avg_air_min"].to_numpy(), tails_ml["rt_qtr"].to_numpy()
res_ml_nls = minimize(lambda p: np.mean((ym - p[0] / (2.0 * (xm + p[1]))) ** 2), [60000.0, 60.0], bounds=[(10000, 120000), (10, 200)])
T_ml_nls, turn_ml_nls = res_ml_nls.x
res_ml_l1 = minimize(lambda p: np.mean(np.abs(ym - p[0] / (2.0 * (xm + p[1])))), [60000.0, 60.0], method="Nelder-Mead")
T_ml_l1, turn_ml_l1 = res_ml_l1.x

log(f"All tails (n={len(tails)}):")
log(f"  Original 1/RT OLS : T={2/slope_inv:,.0f} min ({2/slope_inv/60:.1f} hrs), turn={int_inv/slope_inv:.1f} min")
log(f"  Direct NLS on RT  : T={T_nls:,.0f} min ({T_nls/60:.1f} hrs), turn={turn_nls:.1f} min")
log(f"  Direct L1 on RT   : T={T_l1:,.0f} min ({T_l1/60:.1f} hrs), turn={turn_l1:.1f} min")
log(f"Mainline-only tails (n={len(tails_ml)} of {len(tails)}):")
log(f"  Mainline NLS on RT: T={T_ml_nls:,.0f} min ({T_ml_nls/60:.1f} hrs), turn={turn_ml_nls:.1f} min")
log(f"  Mainline L1 on RT : T={T_ml_l1:,.0f} min ({T_ml_l1/60:.1f} hrs), turn={turn_ml_l1:.1f} min")

tails["p_inv"] = 1.0 / (int_inv + slope_inv * tails["avg_air_min"])
tails["p_nls"] = T_nls / (2.0 * (tails["avg_air_min"] + turn_nls))
tails["p_l1"] = T_l1 / (2.0 * (tails["avg_air_min"] + turn_l1))
tails["p_ml_l1"] = T_ml_l1 / (2.0 * (tails["avg_air_min"] + turn_ml_l1))

log("\nHaul-band median error comparison (All 5,032 tails):")
for b in ["<500", "500-999", "1000-1499", "1500-1999", "2000+"]:
    sub = tails[tails["haul_band"] == b]
    obs = sub["rt_qtr"].median()
    obs_ml = tails_ml[tails_ml["haul_band"] == b]["rt_qtr"].median()
    e_inv = 100 * (sub["p_inv"].median() - obs) / obs
    e_nls = 100 * (sub["p_nls"].median() - obs) / obs
    e_l1 = 100 * (sub["p_l1"].median() - obs) / obs
    e_ml = 100 * (tails_ml[tails_ml["haul_band"] == b]["avg_air_min"].apply(lambda a: T_ml_l1 / (2*(a+turn_ml_l1))).median() - obs_ml) / obs_ml
    log(f"  {b:9s}: obs_all={obs:5.1f} (obs_ml={obs_ml:5.1f}) | 1/RT_OLS err={e_inv:+6.2f}% | NLS err={e_nls:+6.2f}% | L1 err={e_l1:+6.2f}% | ML_L1 err={e_ml:+6.2f}%")

# Test Q3 eligibility & Top 5 under NLS, L1, and Mainline L1!
base_screen = (
    (m["legs_ab"] > 0) & (m["legs_ba"] > 0) & (m["active_months"] == 3) &
    (m["rt_equiv_half"] >= 250.0) & (m["tk_pax_prim"] >= 100.0) &
    (m["otp_rate"] >= 0.781) & (m["cancel_rate"] < 0.030) & (m["prof_per_rt_prim"] > 0) &
    (m["mainline_share"] >= 0.50)
)
def top_unique_metro(df, sort_col, k=8):
    seen, rows = set(), []
    for _, r in df.sort_values(sort_col, ascending=False).iterrows():
        if r["metro_pair"] not in seen:
            seen.add(r["metro_pair"])
            rows.append(r)
            if len(rows) == k: break
    return pd.DataFrame(rows)

log("\nImpact of utilization model on Rec 5 O&D share & Top 8 ranking:")
for label, T_p, turn_p in [
    ("Original 1/RT OLS", 2/slope_inv, int_inv/slope_inv),
    ("All-tails NLS    ", T_nls, turn_nls),
    ("All-tails L1     ", T_l1, turn_l1),
    ("Mainline NLS     ", T_ml_nls, turn_ml_nls),
    ("Mainline L1      ", T_ml_l1, turn_ml_l1),
]:
    ac_rt = T_p / (2.0 * (m["avg_air_time"] + turn_p))
    od_sh = (ac_rt * 130.0) / (m["tk_rt_equiv_pax"] / SYS_R)
    qprof = m["prof_per_rt_prim"] * ac_rt
    tmp = m.copy()
    tmp["ac_rt_test"] = ac_rt
    tmp["od_test"] = od_sh
    tmp["qprof_test"] = qprof
    t8 = top_unique_metro(tmp[base_screen & (tmp["od_test"] <= 0.50)], "qprof_test", 8)
    rec_od = {r: f"{tmp.loc[tmp['route']==r, 'od_test'].iloc[0]*100:.1f}%" for r in REC5}
    log(f"  {label}: Top5={t8['route'].head(5).tolist()} | #6-8={t8['route'].iloc[5:8].tolist()}")
    log(f"    Rec5 O&D shares: {rec_od}")

# ==============================================================================
# CHECK 3: CARRIER-LEVEL FARES ON REC 5 & RUNNER-UPS (INCUMBENT VS CHALLENGER!)
# ==============================================================================
log("\n=== CHECK 3: REPORTING_CARRIER FARE BREAKDOWN ON REC 5 + RUNNER-UPS ===")
ph = ",".join(f"'{r}'" for r in REC5 + ["ATL-DCA", "HOU-MSY", "HNL-KOA", "SMF-SNA"])
log(con.execute(f"""
    SELECT
        route, REPORTING_CARRIER AS carr,
        COUNT(*) AS rows,
        SUM(pax) AS sum_pax,
        ROUND(100.0 * SUM(pax) / SUM(SUM(pax)) OVER (PARTITION BY route), 1) AS pax_pct,
        ROUND(SUM(pax * fare) / SUM(pax), 1) AS wt_mean_fare,
        ROUND(MIN(fare), 0) AS min_f,
        ROUND(MAX(fare), 0) AS max_f,
        MAX(pax) AS max_row_pax
    FROM tk_all
    WHERE ROUNDTRIP = '1.0' AND route IN ({ph})
      AND pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000
    GROUP BY 1, 2
    HAVING SUM(pax) >= 10
    ORDER BY route, sum_pax DESC
""").fetchdf().to_string(index=False))

# ==============================================================================
# CHECK 4: FREQUENCY-BUCKET (fare_se_pax) VS CLUSTER (fare_se_cluster) SE & DTW-MSP BUCKETS
# ==============================================================================
log("\n=== CHECK 4: SE FORMULA COMPARISON (CLUSTER VS PAX FREQUENCY BUCKET) & DTW-MSP BIG ROWS ===")
for r in REC5 + ["ATL-DCA", "ATL-PBI", "HNL-KOA"]:
    row = m[m["route"] == r].iloc[0]
    se_cl = row["fare_se_cluster"]
    se_px = row["fare_se_pax"]
    ci_prof_cl = row["ci95_prof_per_rt"]
    var_occ = ((200.0 * (row["fare_prim"] + 35.0)) ** 2) * ((row["sd_occ"] ** 2) / row["total_legs"])
    var_cost = 4.0 * ((row["sd_leg_cost"] ** 2) / row["total_legs"])
    ci_prof_px = 1.96 * math.sqrt((200.0 * row["avg_occ"] * se_px) ** 2 + var_occ + var_cost)
    q_cl = ci_prof_cl * row["ac_rt_qtr_smooth"] / 1e6
    q_px = ci_prof_px * row["ac_rt_qtr_smooth"] / 1e6
    log(f"  {r:8s}: Fare=${row['fare_prim']:6.2f} | 95%CI_cl=±${1.96*se_cl:6.2f} vs 95%CI_pax=±${1.96*se_px:5.2f} | QtrProf=${row['ac_qtr_prof_smooth']/1e6:.2f}M ± ${q_cl:.2f}M (cl) vs ± ${q_px:.2f}M (pax)")

log("\nTop 10 largest PASSENGERS rows on DTW-MSP:")
log(con.execute("""
    SELECT ITIN_ID, ORIGIN, DESTINATION, REPORTING_CARRIER, pax, fare
    FROM tk_all
    WHERE ROUNDTRIP = '1.0' AND route = 'DTW-MSP' AND pax IS NOT NULL AND fare IS NOT NULL AND fare <= 5000
    ORDER BY pax DESC LIMIT 10
""").fetchdf().to_string(index=False))

# ==============================================================================
# CHECK 5: Q2 SENSITIVITY MATRIX WITH >=100 PAX FLOOR APPLIED! (CATCHING MAP.MD BUG!)
# ==============================================================================
log("\n=== CHECK 5: Q2 SENSITIVITY MATRIX WITH >=100 PAX EVIDENCE FLOOR APPLIED ===")
m100 = m[m["tk_pax_prim"] >= 100].copy()
specs = {
    "Primary (pax-wt <=5k)": "tot_prof_prim",
    "Commercial ($50-5k)": "tot_prof_comm",
    "Uncapped (pax-wt all)": "tot_prof_uncap",
    "Unweighted (<=5k)": "tot_prof_unwt",
    "Weighted Median (<=5k)": "tot_prof_wmed",
    "Paired min(AB,BA)": "tot_prof_paired_prim",
    "Excl Diverted": "tot_prof_nondiv_prim",
}
prim100 = set(m100.dropna(subset=["tot_prof_prim"]).sort_values("tot_prof_prim", ascending=False).head(10)["route"])
for label, col in specs.items():
    sub = m100.dropna(subset=[col]).sort_values(col, ascending=False).head(10)
    rlist = sub["route"].tolist()
    ov = len(prim100.intersection(rlist))
    out_r = sorted(prim100 - set(rlist))
    in_r = sorted(set(rlist) - prim100)
    log(f"  {label:24s} ({ov:2d}/10): {', '.join(rlist)}")
    if ov < 10:
        log(f"     OUT={out_r} | IN={in_r}")

log("\nCheck tk_pax_prim of CLT-MYR and SLC-TWF:")
log(m[m["route"].isin(["CLT-MYR", "SLC-TWF", "CLT-FLO", "CLT-GSP", "CLT-GSO", "CLT-ILM"])][
    ["route", "rt_equiv_half", "tk_pax_prim", "fare_prim", "fare_comm", "fare_uncapped", "tot_prof_prim", "tot_prof_comm", "tot_prof_uncap"]
].to_string(index=False))

# ==============================================================================
# CHECK 6: DIVERTED FLIGHTS, PHX-SAN MARCH CANCELLATIONS, & US TERRITORIES FIX
# ==============================================================================
log("\n=== CHECK 6A: DIVERTED LEGS ON REC 5 & Q2 TOP 10 ===")
q2_10 = m100.sort_values("tot_prof_prim", ascending=False).head(10)["route"].tolist()
log(m[m["route"].isin(set(REC5 + q2_10))][["route", "total_legs", "rt_equiv_half", "diverted_legs", "delay_cost_per_rt", "prof_per_rt_prim"]].assign(
    div_pct=lambda d: (100*d["diverted_legs"]/d["total_legs"]).round(3),
    extra_cost_if_180m_per_rt=lambda d: (d["diverted_legs"] * 75.0 * (180-15) / d["rt_equiv_half"]).round(0)
).sort_values("diverted_legs", ascending=False).to_string(index=False))

log("\n=== CHECK 6B: PHX-SAN CANCELLATIONS BY MONTH, CARRIER, & PRE/POST MAR-13 (737 MAX) ===")
log(con.execute("""
    SELECT fl_month, OP_CARRIER,
           CASE WHEN fl_date < DATE '2019-03-13' THEN 'Pre-Mar13' ELSE 'Post-Mar13' END AS max_window,
           COUNT(*) AS sched_legs,
           SUM(cancelled) AS canc_legs,
           ROUND(100.0 * AVG(cancelled), 2) AS canc_pct
    FROM fl_us
    WHERE route = 'PHX-SAN'
    GROUP BY 1, 2, 3
    ORDER BY 1, 3, 2
""").fetchdf().to_string(index=False))

log("\n=== CHECK 6C: CORRECTED US+TERRITORIES UNDIRECTED Q1 & Q2 CHECK ===")
log(con.execute("""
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
        FROM flights_raw f
        JOIN ap o ON f.ORIGIN = o.IATA_CODE
        JOIN ap d ON f.DESTINATION = d.IATA_CODE
        WHERE regexp_matches(f.FL_DATE, '^[0-9]{4}-[0-9]{2}-[0-9]{2}$') AND TRY_CAST(f.CANCELLED AS DOUBLE) = 0
          AND (o.ISO_COUNTRY != 'US' OR d.ISO_COUNTRY != 'US')
        GROUP BY 1, 2
    ),
    tk AS (
        SELECT route, SUM(pax) AS sum_pax, SUM(pax * fare) / SUM(pax) AS wt_fare
        FROM tk_all
        WHERE ROUNDTRIP = '1.0' AND pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000
        GROUP BY 1
    )
    SELECT f.route, f.cpair, f.legs/2.0 AS rts, t.sum_pax, ROUND(t.wt_fare,1) AS fare,
           ROUND((f.legs*100.0*f.occ*t.wt_fare + f.bag_rev - f.cost)/1e6, 2) AS prof_m
    FROM fl f LEFT JOIN tk t USING (route)
    ORDER BY rts DESC LIMIT 5
""").fetchdf().to_string(index=False))

log("\nTop 5 US-Territory routes by Q1 profit (CORRECTED undirected, tk_pax>=100):")
log(con.execute("""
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
        FROM flights_raw f
        JOIN ap o ON f.ORIGIN = o.IATA_CODE
        JOIN ap d ON f.DESTINATION = d.IATA_CODE
        WHERE regexp_matches(f.FL_DATE, '^[0-9]{4}-[0-9]{2}-[0-9]{2}$') AND TRY_CAST(f.CANCELLED AS DOUBLE) = 0
          AND (o.ISO_COUNTRY != 'US' OR d.ISO_COUNTRY != 'US')
        GROUP BY 1, 2
    ),
    tk AS (
        SELECT route, SUM(pax) AS sum_pax, SUM(pax * fare) / SUM(pax) AS wt_fare
        FROM tk_all
        WHERE ROUNDTRIP = '1.0' AND pax IS NOT NULL AND fare IS NOT NULL AND fare >= 0 AND fare <= 5000
        GROUP BY 1
    )
    SELECT f.route, f.cpair, f.legs/2.0 AS rts, t.sum_pax, ROUND(t.wt_fare,1) AS fare,
           ROUND((f.legs*100.0*f.occ*t.wt_fare + f.bag_rev - f.cost)/1e6, 2) AS prof_m
    FROM fl f JOIN tk t USING (route)
    WHERE t.sum_pax >= 100
    ORDER BY prof_m DESC LIMIT 5
""").fetchdf().to_string(index=False))

OUT_PATH.write_text("\n".join(lines))
print(f"\nSaved audit output to {OUT_PATH}")
