import duckdb
import math
import numpy as np
import pandas as pd
from pathlib import Path

DATA_DIR = Path("scratch/data")
SCRATCH = Path("scratch")
OUT = SCRATCH / "review" / "audit_r2_checks.txt"

con = duckdb.connect(":memory:")
con.execute(f"CREATE VIEW airports_raw AS SELECT * FROM read_csv('{DATA_DIR}/Airport_Codes.csv', all_varchar=true, header=true)")
con.execute(f"CREATE VIEW flights_raw AS SELECT * FROM read_csv('{DATA_DIR}/Flights.csv', all_varchar=true, header=true)")
con.execute(f"CREATE VIEW tickets_raw AS SELECT * FROM read_csv('{DATA_DIR}/Tickets.csv', all_varchar=true, header=true)")

m = pd.read_csv(SCRATCH / "15_master_canonical.csv")
lines = []
def log(s=""):
    print(s)
    lines.append(str(s))

# ------------------------------------------------------------------
# CHECK 1: HA 420.25 RT upside & S4 Mainline NLS on HNL-KOA / HNL-OGG
# ------------------------------------------------------------------
log("=== CHECK 1: HAWAII 420.25 RT UPSIDE & MAINLINE NLS O&D CHECK ===")
jfk_rate = float(m.loc[m["route"] == "JFK-LAX", "tk_to_fl_all_pct"].iloc[0]) / 100.0
pure_mask = m["carrier_mix"].str.contains("^WN:100%|^HA:100%", regex=True, na=False) & (m["rt_equiv_half"] >= 250) & (m["tk_pax_prim"] >= 200)
p2p_rate = float(m.loc[pure_mask, "tk_to_fl_all_pct"].mean()) / 100.0
log(f"Exact jfk_lax_rate = {jfk_rate*100:.5f}% | pure_p2p_mean_rate = {p2p_rate*100:.5f}% (n={pure_mask.sum()})")

for rname in ["PHX-SAN", "HNL-KOA", "SMF-SNA", "HNL-OGG", "MCI-PHX", "HNL-ITO", "HNL-LIH"]:
    r = m[m["route"] == rname].iloc[0]
    od_420_230 = (420.25 * 130.0) / (r["tk_rt_eq_clean"] / jfk_rate) * 100
    od_420_149 = (420.25 * 130.0) / (r["tk_rt_eq_clean"] / p2p_rate) * 100
    log(f"  {rname:7s}: q1_rts={r['rt_equiv_half']:6.1f} | tk_eq={r['tk_rt_eq_clean']:6.1f} | "
        f"nls_rt={r['ac_rt_nls']:5.1f} (od230={r['od_231_nls']*100:4.1f}%, od149={r['od_149_nls']*100:4.1f}%) | "
        f"ml_rt={r['ac_rt_ml_nls']:5.1f} (od230_ml={r['od_231_ml']*100:4.1f}%) | "
        f"at_420.25: od230={od_420_230:4.1f}%, od149={od_420_149:4.1f}%, add_rt_pct={420.25/r['rt_equiv_half']*100:4.1f}%")

# Inspect HA inter-island tails
ha_tails = con.execute("""
    WITH fl AS (
        SELECT TRY_STRPTIME(FL_DATE, '%Y-%m-%d')::DATE AS fl_date, TAIL_NUM, OP_CARRIER,
               ORIGIN, DESTINATION, TRY_CAST(AIR_TIME AS DOUBLE) AS air_time, TRY_CAST(DISTANCE AS DOUBLE) AS dist
        FROM flights_raw
        WHERE regexp_matches(FL_DATE, '^[0-9]{4}-[0-9]{2}-[0-9]{2}$') AND TRY_CAST(CANCELLED AS DOUBLE)=0
          AND OP_CARRIER='HA' AND TAIL_NUM IS NOT NULL AND TRY_CAST(AIR_TIME AS DOUBLE) > 0
    )
    SELECT TAIL_NUM, COUNT(DISTINCT fl_date) AS days, COUNT(*)/2.0 AS rt_qtr,
           ROUND(AVG(air_time),1) AS avg_air, ROUND(AVG(dist),1) AS avg_dist
    FROM fl GROUP BY 1 HAVING COUNT(DISTINCT fl_date) >= 60 AND AVG(dist) < 500
    ORDER BY rt_qtr DESC
""").fetchdf()
log(f"HA inter-island tails (n={len(ha_tails)}): med={ha_tails['rt_qtr'].median():.2f}, mean={ha_tails['rt_qtr'].mean():.2f}, min={ha_tails['rt_qtr'].min():.1f}, max={ha_tails['rt_qtr'].max():.1f}, med_air={ha_tails['avg_air'].median():.1f}m")

# ------------------------------------------------------------------
# CHECK 2: <$50 TICKETS ANOMALY (WHY DID PHX-SNA JUMP TO #2 IN S5?)
# ------------------------------------------------------------------
log("\n=== CHECK 2: <$50 AWARD/LOW-FARE TICKET BREAKDOWN ON TOP CANDIDATES ===")
con.execute("""
CREATE TEMP TABLE us_ap AS
SELECT IATA_CODE, TYPE FROM airports_raw
WHERE ISO_COUNTRY='US' AND TYPE IN ('medium_airport','large_airport') AND IATA_CODE IS NOT NULL AND TRIM(IATA_CODE)!=''
""")
con.execute("""
CREATE TEMP TABLE tk_rt AS
WITH dedup AS (
    SELECT DISTINCT ITIN_ID, ORIGIN, DESTINATION, ROUNDTRIP, REPORTING_CARRIER,
           TRY_CAST(PASSENGERS AS DOUBLE) AS pax,
           TRY_CAST(REPLACE(REPLACE(TRIM(ITIN_FARE), '$', ''), ' ', '') AS DOUBLE) AS fare
    FROM tickets_raw WHERE ROUNDTRIP='1.0'
)
SELECT d.*, LEAST(d.ORIGIN, d.DESTINATION) || '-' || GREATEST(d.ORIGIN, d.DESTINATION) AS route
FROM dedup d JOIN us_ap o ON d.ORIGIN=o.IATA_CODE JOIN us_ap dst ON d.DESTINATION=dst.IATA_CODE
WHERE d.pax IS NOT NULL AND d.fare IS NOT NULL AND d.fare >= 0 AND d.fare <= 5000
""")

cands = ["PHX-SAN", "HNL-KOA", "SMF-SNA", "HNL-OGG", "MCI-PHX", "PHX-SNA", "OAK-SNA", "ATL-TPA", "AUS-PHX", "ATL-AUS", "IAH-PHL", "ATL-DFW", "ATL-MSP"]
cands_sql = ",".join(f"'{c}'" for c in cands)
low_df = con.execute(f"""
    SELECT route, REPORTING_CARRIER AS carr,
           SUM(pax) AS tot_pax,
           SUM(pax) FILTER (WHERE fare < 50) AS pax_lt50,
           ROUND(100.0 * COALESCE(SUM(pax) FILTER (WHERE fare < 50),0) / SUM(pax), 1) AS pct_lt50,
           ROUND(SUM(pax * fare) / SUM(pax), 2) AS fare_all,
           ROUND(SUM(pax * fare) FILTER (WHERE fare >= 50) / NULLIF(SUM(pax) FILTER (WHERE fare >= 50),0), 2) AS fare_ge50,
           ROUND(SUM(pax * fare) FILTER (WHERE fare < 50) / NULLIF(SUM(pax) FILTER (WHERE fare < 50),0), 2) AS avg_lt50
    FROM tk_rt WHERE route IN ({cands_sql})
    GROUP BY 1, 2 HAVING SUM(pax) >= 20
    ORDER BY route, tot_pax DESC
""").fetchdf()
log(low_df.to_string(index=False))

# Also show top 10 routes in S5 (Commercial Paid Fares $50-$5k, Challenger)
log("\nS5 (Commercial $50-$5k, Challenger, base_mask) Top 10:")
base_elig = (
    (m["legs_ab"] > 0) & (m["legs_ba"] > 0) & (m["active_months"] == 3) &
    (m["rt_equiv_half"] >= 250.0) & (m["tk_pax_prim"] >= 100.0) &
    (m["otp_rate"] >= 0.781) & (m["cancel_rate"] < 0.030) &
    (m["mainline_share"] >= 0.50) & (m["prof_rt_pool_65"] > 0) &
    (~m["is_slot_l3"]) & (m["od_231_nls"] <= 0.50) & (m["prof_rt_chall_65"] > 0)
)
log(m[base_elig].sort_values("qtr_chall_comm", ascending=False)[
    ["route", "fare_prim", "fare_chall", "fare_comm", "fare_chall_comm", "qtr_chall_nls", "qtr_chall_comm", "od_231_nls", "otp_rate", "carrier_mix"]
].head(12).to_string(index=False))

# Check exact <$50 fare values on PHX-SNA
log("\nPHX-SNA <$50 ticket rows (top 10 by pax):")
phx_sna_lt50 = con.execute("""
    SELECT REPORTING_CARRIER, fare, SUM(pax) AS pax, COUNT(*) AS rows
    FROM tk_rt WHERE route='PHX-SNA' AND fare < 50
    GROUP BY 1, 2 ORDER BY pax DESC LIMIT 10
""").fetchdf()
log(phx_sna_lt50.to_string(index=False))

# ------------------------------------------------------------------
# CHECK 3: NONSTOP-ONLY vs CONNECTING H2H DISCOUNT & MONOPOLY VS DUOPOLY P2P
# ------------------------------------------------------------------
log("\n=== CHECK 3: NONSTOP-ONLY H2H BUNDLED-P2P VS LEGACY DISCOUNT ===")
# Which routes actually have nonstop flights by BOTH a legacy hub carrier AND a bundled P2P carrier?
fl_carr = con.execute("""
    SELECT LEAST(f.ORIGIN, f.DESTINATION) || '-' || GREATEST(f.ORIGIN, f.DESTINATION) AS route,
           MAX(CASE WHEN f.OP_CARRIER IN ('AA','DL','UA') THEN 1 ELSE 0 END) AS has_ns_leg,
           MAX(CASE WHEN f.OP_CARRIER IN ('WN','AS','B6','HA') THEN 1 ELSE 0 END) AS has_ns_p2p
    FROM flights_raw f
    JOIN us_ap o ON f.ORIGIN=o.IATA_CODE JOIN us_ap d ON f.DESTINATION=d.IATA_CODE
    WHERE regexp_matches(f.FL_DATE, '^[0-9]{4}-[0-9]{2}-[0-9]{2}$') AND TRY_CAST(f.CANCELLED AS DOUBLE)=0
    GROUP BY 1
""").fetchdf()
m2 = m.merge(fl_carr, on="route", how="left")
h2h = m2[(m2["leg_tk_pax"] >= 30) & (m2["p2p_tk_pax"] >= 30)].copy()
h2h["gap"] = (h2h["p2p_tk_fare"] - h2h["leg_tk_fare"]) / h2h["leg_tk_fare"]
h2h["is_fortress"] = h2h["dom_carrier"].isin(["AA", "DL", "UA"]) & (h2h["dom_share"] >= 0.70)
h2h["both_ns"] = (h2h["has_ns_leg"] == 1) & (h2h["has_ns_p2p"] == 1)
for fort in [True, False]:
    for bns in [True, False]:
        sub = h2h[(h2h["is_fortress"] == fort) & (h2h["both_ns"] == bns)]
        log(f"  fortress={str(fort):5s} | both_nonstop={str(bns):5s} | n={len(sub):3d} | med_gap={sub['gap'].median()*100:6.1f}% | q25={sub['gap'].quantile(0.25)*100:6.1f}% | q75={sub['gap'].quantile(0.75)*100:6.1f}%")

# Also check WN:100% monopoly fares vs WN+competitor fares on short-haul (200-500 mi) routes!
log("\nShort-haul (100-500 mi) WN/HA monopoly vs competitive P2P fare/mile:")
sh = m[(m["avg_dist_oneway"] >= 90) & (m["avg_dist_oneway"] <= 500) & (m["rt_equiv_half"] >= 250) & (m["tk_pax_prim"] >= 100)].copy()
sh["fare_per_mi"] = sh["fare_prim"] / sh["avg_dist_oneway"]
sh["grp"] = np.where(sh["carrier_mix"].str.startswith("HA:100%"), "HA:100% Monopoly",
            np.where(sh["carrier_mix"].str.startswith("WN:100%"), "WN:100% Monopoly",
            np.where(sh["dom_carrier"].isin(["WN","AS","B6"]) & (sh["n_carriers"] >= 2), "P2P Competitive (2+)", "Legacy/Other")))
log(sh.groupby("grp").agg(n=("route","count"), med_dist=("avg_dist_oneway","median"), med_fare=("fare_prim","median"), med_fpm=("fare_per_mi","median")).round(2).to_string())

# ------------------------------------------------------------------
# CHECK 4: SMF-SNA, MCI-PHX, Q2 THIN ARTIFACTS, JFK-LAX, SE & TRIGGERS
# ------------------------------------------------------------------
log("\n=== CHECK 4: SPECIFIC ROUTE & FORMULA AUDITS ===")
# 4a. SMF-SNA carrier tickets, fare_wmed, p2p_se_bucket vs fare_se_bucket
for rt in ["PHX-SAN", "HNL-KOA", "SMF-SNA", "HNL-OGG", "MCI-PHX", "PHX-SNA"]:
    r = m[m["route"] == rt].iloc[0]
    log(f"  {rt:7s}: fare_prim={r['fare_prim']:6.2f} | fare_wmed={r['fare_wmed']:6.2f} | fare_chall={r['fare_chall']:6.2f} | "
        f"fare_se={r['fare_se_bucket']:5.2f} | p2p_se={r['p2p_se_bucket']:5.2f} | sd_leg_cost={r['sd_leg_cost']:7.1f} | "
        f"ci95_prof_rt={r['ci95_prof_rt_65']:6.1f} | fare_only_ci95={1.96*130*r['fare_se_bucket']:6.1f}")

# 4b. Check Q2 unfiltered Top 15 vs settled >=100 pax Top 10
log("\nQ2 Unfiltered Top 15 (showing exact count of excluded thin routes above #10 MSP-ORD $41.79M):")
log(m.sort_values("tot_prof_prim", ascending=False)[["route", "tk_pax_prim", "fare_prim", "tot_prof_prim", "carrier_mix"]].head(15).to_string(index=False))

# 4c. JFK-LAX exact figures under canonical NLS
jfk = m[m["route"] == "JFK-LAX"].iloc[0]
log(f"\nJFK-LAX canonical NLS: ac_rt_nls={jfk['ac_rt_nls']:.2f} | qtr_pool_nls=${jfk['qtr_pool_nls']/1e6:.3f}M | be_yrs_pool_65={jfk['be_yrs_pool_65']:.2f} yrs | qtr_chall_nls=${jfk['qtr_chall_nls']/1e6:.3f}M | be_yrs_chall_65={jfk['be_yrs_chall_65']:.2f} yrs")

# 4d. PHX-SAN March cancellations by carrier
log("\nPHX-SAN monthly cancellations by carrier:")
phx_m = con.execute("""
    SELECT EXTRACT(MONTH FROM TRY_STRPTIME(FL_DATE, '%Y-%m-%d')::DATE) AS mo, OP_CARRIER,
           COUNT(*) AS sched, COUNT(*) FILTER (WHERE TRY_CAST(CANCELLED AS DOUBLE)=1) AS canc,
           ROUND(100.0 * AVG(TRY_CAST(CANCELLED AS DOUBLE)), 2) AS canc_pct
    FROM flights_raw
    WHERE regexp_matches(FL_DATE, '^[0-9]{4}-[0-9]{2}-[0-9]{2}$')
      AND ((ORIGIN='PHX' AND DESTINATION='SAN') OR (ORIGIN='SAN' AND DESTINATION='PHX'))
    GROUP BY 1, 2 ORDER BY 1, 2
""").fetchdf()
log(phx_m.to_string(index=False))

# 4e. SNA airport profile in Flights.csv
log("\nSNA (John Wayne Airport) profile in Flights.csv:")
sna_p = con.execute("""
    SELECT OP_CARRIER, COUNT(*) AS legs, ROUND(100.0*COUNT(*)/SUM(COUNT(*)) OVER(), 1) AS pct
    FROM flights_raw
    WHERE regexp_matches(FL_DATE, '^[0-9]{4}-[0-9]{2}-[0-9]{2}$') AND TRY_CAST(CANCELLED AS DOUBLE)=0
      AND (ORIGIN='SNA' OR DESTINATION='SNA')
    GROUP BY 1 ORDER BY legs DESC
""").fetchdf()
log(sna_p.to_string(index=False))

# 4f. Check MCI-PHX vs #6 OAK-SNA, #7 ATL-TPA, #8 AUS-PHX, #9 PHX-SNA statistical separation & margins
log("\nClose-call #5 MCI-PHX vs runner-ups (#6-#10 in base_mask):")
log(m[base_elig].sort_values("qtr_chall_nls", ascending=False)[
    ["route", "qtr_chall_nls", "ci95_qtr_chall", "prof_rt_chall_65", "ac_rt_nls", "be_yrs_chall_65", "od_231_nls", "otp_rate", "cancel_rate", "carrier_mix"]
].head(12).to_string(index=False))

# 4g. Check S4 Mainline-Only NLS Top 10 & why HNL-KOA dropped
log("\nS4 (Mainline-Only NLS) — check HNL-KOA & Top 10:")
s4_elig = (
    (m["legs_ab"] > 0) & (m["legs_ba"] > 0) & (m["active_months"] == 3) &
    (m["rt_equiv_half"] >= 250.0) & (m["tk_pax_prim"] >= 100.0) &
    (m["otp_rate"] >= 0.781) & (m["cancel_rate"] < 0.030) &
    (m["mainline_share"] >= 0.50) & (m["prof_rt_pool_65"] > 0) &
    (~m["is_slot_l3"]) & (m["od_231_ml"] <= 0.50) & (m["prof_rt_chall_65"] > 0)
)
log(m[s4_elig].sort_values("qtr_chall_ml", ascending=False)[
    ["route", "ac_rt_ml_nls", "od_231_ml", "qtr_chall_ml", "otp_rate"]
].head(10).to_string(index=False))

# 4h. Check binomial vs Uniform LF SE for Rec 5
log("\nLF SE check (binomial pax vs synthetic Uniform leg SE):")
for rt in ["PHX-SAN", "HNL-KOA", "SMF-SNA", "HNL-OGG", "MCI-PHX"]:
    r = m[m["route"] == rt].iloc[0]
    n_legs_1ac = 2.0 * r["ac_rt_nls"]
    se_binom = math.sqrt(0.65 * 0.35 / (n_legs_1ac * 200.0)) * 100
    se_unif_leg = (0.202 / math.sqrt(n_legs_1ac)) * 100
    log(f"  {rt:7s}: 1ac_legs={n_legs_1ac:5.1f} | binom_se={se_binom:.3f} pp | unif_leg_se={se_unif_leg:.2f} pp (95%CI +/-{1.96*se_unif_leg:.2f} pp)")

OUT.write_text("\n".join(lines))
print(f"\nSaved to {OUT}")
