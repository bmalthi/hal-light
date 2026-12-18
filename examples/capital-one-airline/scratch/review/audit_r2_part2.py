import duckdb
import math
import numpy as np
import pandas as pd
from pathlib import Path

DATA_DIR = Path("scratch/data")
SCRATCH = Path("scratch")
OUT = SCRATCH / "review" / "audit_r2_part2.txt"

con = duckdb.connect(":memory:")
con.execute(f"CREATE VIEW airports_raw AS SELECT * FROM read_csv('{DATA_DIR}/Airport_Codes.csv', all_varchar=true, header=true)")
con.execute(f"CREATE VIEW flights_raw AS SELECT * FROM read_csv('{DATA_DIR}/Flights.csv', all_varchar=true, header=true)")
con.execute(f"CREATE VIEW tickets_raw AS SELECT * FROM read_csv('{DATA_DIR}/Tickets.csv', all_varchar=true, header=true)")

m = pd.read_csv(SCRATCH / "15_master_canonical.csv")
lines = []
def log(s=""):
    print(s)
    lines.append(str(s))

# 1. Inspect the exact PHX-SNA, OAK-SNA, ATL-TPA <$50 rows (are they bulk DB1B $11 award buckets?)
log("=== 1. EXACT <$50 ROWS ON PHX-SNA, OAK-SNA, ATL-TPA, MCI-PHX ===")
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

for rt in ["PHX-SNA", "OAK-SNA", "ATL-TPA", "MCI-PHX", "PHX-SAN", "SMF-SNA"]:
    sub = con.execute(f"""
        SELECT ITIN_ID, ORIGIN, DESTINATION, REPORTING_CARRIER AS carr, pax, fare
        FROM tk_rt WHERE route='{rt}' AND fare < 50
        ORDER BY pax DESC LIMIT 8
    """).fetchdf()
    log(f"\n{rt} top <$50 rows:")
    log(sub.to_string(index=False))

# System-wide $0-$15 award ticket prevalence across US med/large RT tickets
log("\nSystem-wide <$50 RT ticket share by carrier (top 10 carriers):")
sys_lt50 = con.execute("""
    SELECT REPORTING_CARRIER AS carr,
           SUM(pax) AS tot_pax,
           SUM(pax) FILTER (WHERE fare < 50) AS pax_lt50,
           SUM(pax) FILTER (WHERE fare IN (0, 5, 6, 11, 12)) AS pax_award_exact,
           ROUND(100.0 * COALESCE(SUM(pax) FILTER (WHERE fare < 50),0) / SUM(pax), 2) AS pct_lt50,
           ROUND(100.0 * COALESCE(SUM(pax) FILTER (WHERE fare = 11),0) / SUM(pax), 2) AS pct_eq11
    FROM tk_rt GROUP BY 1 HAVING SUM(pax) >= 5000 ORDER BY tot_pax DESC
""").fetchdf()
log(sys_lt50.to_string(index=False))

# Check if PHX-SNA's 264 pax @ $11 are on a SINGLE or FEW huge-pax rows (keypunch/group/award bucket?)
log("\nCheck largest single-row PAX counts on PHX-SNA (all fares):")
phx_sna_big = con.execute("""
    SELECT ITIN_ID, ORIGIN, DESTINATION, REPORTING_CARRIER AS carr, pax, fare
    FROM tk_rt WHERE route='PHX-SNA' ORDER BY pax DESC LIMIT 12
""").fetchdf()
log(phx_sna_big.to_string(index=False))

# 2. Check SNA exclusion sensitivity & Hawaii constrained upside
log("\n=== 2. EXCLUDING SNA (SETTLEMENT AGREEMENT ADD SLOTS + CURFEW + 5,700FT RUNWAY) ===")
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

base_mask = (
    (m["legs_ab"] > 0) & (m["legs_ba"] > 0) & (m["active_months"] == 3) &
    (m["rt_equiv_half"] >= 250.0) & (m["tk_pax_prim"] >= 100.0) &
    (m["otp_rate"] >= 0.781) & (m["cancel_rate"] < 0.030) &
    (m["mainline_share"] >= 0.50) & (m["prof_rt_pool_65"] > 0) &
    (~m["is_slot_l3"]) & (m["od_231_nls"] <= 0.50) & (m["prof_rt_chall_65"] > 0)
)
no_sna = base_mask & (~m["ap_a"].eq("SNA")) & (~m["ap_b"].eq("SNA"))
log("Base excluding SNA: " + str(pick_top(m[no_sna], "qtr_chall_nls")["route"].tolist()))
log("S5 Commercial ($50-$5k) excluding SNA: " + str(pick_top(m[no_sna], "qtr_chall_comm")["route"].tolist()))
log("Base excluding ALL 100% monopolies (n_carriers >= 2): " + str(pick_top(m[base_mask & (m["n_carriers"] >= 2)], "qtr_chall_nls")["route"].tolist()))
log("S5 Commercial excluding ALL 100% monopolies (n_carriers >= 2): " + str(pick_top(m[base_mask & (m["n_carriers"] >= 2)], "qtr_chall_comm")["route"].tolist()))

# Check Hawaii O&D-capped upside (HNL-KOA capped at 50% O&D @ 2.30%, HNL-OGG at 420.25 RTs)
jfk_rate = float(m.loc[m["route"] == "JFK-LAX", "tk_to_fl_all_pct"].iloc[0]) / 100.0
koa = m[m["route"] == "HNL-KOA"].iloc[0]
ogg = m[m["route"] == "HNL-OGG"].iloc[0]
koa_max_rt_50 = 0.50 * (koa["tk_rt_eq_clean"] / jfk_rate) / 130.0
koa_yrs_cap50 = (90_000_000.0 / koa["prof_rt_chall_65"]) / (4.0 * koa_max_rt_50)
rec5 = m[m["route"].isin(["PHX-SAN", "HNL-KOA", "SMF-SNA", "HNL-OGG", "MCI-PHX"])]
base_qtr_m = rec5["qtr_chall_nls"].sum() / 1e6
ogg_extra = (ogg["prof_rt_chall_65"] * (420.25 - ogg["ac_rt_nls"])) / 1e6
koa_extra_cap50 = (koa["prof_rt_chall_65"] * (koa_max_rt_50 - koa["ac_rt_nls"])) / 1e6
port_yrs_ogg_only = 450.0 / (4.0 * (base_qtr_m + ogg_extra))
port_yrs_cap50 = 450.0 / (4.0 * (base_qtr_m + ogg_extra + koa_extra_cap50))
log(f"\nHNL-KOA max RTs inside <=50% O&D @2.30%: {koa_max_rt_50:.1f} RTs/qtr (payback {koa_yrs_cap50:.2f} yrs vs 5.03 base vs 3.68 unfeas. 420 RTs)")
log(f"Portfolio payback: Base={450/(4*base_qtr_m):.2f} yrs | OGG-only@420={port_yrs_ogg_only:.2f} yrs | OGG@420 + KOA@50%cap={port_yrs_cap50:.2f} yrs | Claimed both@420=4.65 yrs")

# 3. Clean comparison: 100% Monopoly P2P vs Non-ULCC 2+ Carrier P2P Duopoly (100-500 mi)
log("\n=== 3. SHORT-HAUL (100-500 MI) MONOPOLY P2P VS NON-ULCC COMPETITIVE P2P ===")
sh = m[(m["avg_dist_oneway"] >= 90) & (m["avg_dist_oneway"] <= 500) & (m["rt_equiv_half"] >= 250) & (m["tk_pax_prim"] >= 100)].copy()
has_ulcc = sh["carrier_mix"].str.contains("NK:|F9:|G4:", regex=True, na=False)
sh["fare_per_mi"] = sh["fare_prim"] / sh["avg_dist_oneway"]
sh["grp"] = np.where(sh["carrier_mix"].str.startswith("HA:100%"), "HA:100% Monopoly",
            np.where(sh["carrier_mix"].str.startswith("WN:100%"), "WN:100% Monopoly",
            np.where(sh["dom_carrier"].isin(["WN","AS","B6"]) & (sh["n_carriers"] >= 2) & (~has_ulcc), "P2P Non-ULCC Comp (2+)",
            np.where(sh["dom_carrier"].isin(["WN","AS","B6"]) & (sh["n_carriers"] >= 2) & (has_ulcc), "P2P w/ ULCC Comp (2+)", "Legacy/Other"))))
log(sh.groupby("grp").agg(n=("route","count"), med_dist=("avg_dist_oneway","median"), med_fare=("fare_prim","median"), med_fpm=("fare_per_mi","median")).round(2).to_string())

# 4. Check Q3 eligibility funnel counts & verify all 5 Rec5 metrics independently
log("\n=== 4. VERIFY REC 5 METRICS & CHECK FOR ANY SUBTLE BUGS ===")
for rt in ["PHX-SAN", "HNL-KOA", "SMF-SNA", "HNL-OGG", "MCI-PHX"]:
    r = m[m["route"] == rt].iloc[0]
    # Check rev_rt_chall_65 = 130*(fare_chall+35), prof = rev - cost, be = ceil(90M/prof)
    rev_chk = 130.0 * (r["fare_chall"] + 35.0)
    prof_chk = rev_chk - r["cost_per_rt"]
    be_chk = math.ceil(90_000_000.0 / prof_chk)
    yrs_chk = (90_000_000.0 / prof_chk) / (4.0 * r["ac_rt_nls"])
    # Check deterministic landing fee variance effect on ci95_prof_rt_65
    # Exact cost_per_rt = 2 * mean_leg_cost. If ap_a != ap_b in size, landing fees alternate 5k/10k deterministically!
    log(f"  {rt:7s}: rev_diff={abs(rev_chk-r['rev_rt_chall_65']):.4f} | prof_diff={abs(prof_chk-r['prof_rt_chall_65']):.4f} | "
        f"be={be_chk} | yrs={yrs_chk:.2f} | f_10yr={(r['cost_per_rt'] + 2250000/r['ac_rt_nls'])/130 - 35:.1f} | "
        f"lf_10yr={(r['cost_per_rt'] + 2250000/r['ac_rt_nls'])/(200*(r['fare_chall']+35))*100:.1f}% | "
        f"diverted_legs={int(r['diverted_legs'])} (max_180m_impact=${180*75*r['diverted_legs']/r['rt_equiv_half']:.1f}/RT)")

# Check PHX-SNA commercial 50-5k breakeven and payback!
ps = m[m["route"] == "PHX-SNA"].iloc[0]
log(f"\nPHX-SNA comparison: Base (incl 26.3% $11 awards): fare_chall=${ps['fare_chall']:.2f}, prof/RT=${ps['prof_rt_chall_65']:.0f}, qtr=${ps['qtr_chall_nls']/1e6:.2f}M, payback={ps['be_yrs_chall_65']:.2f} yrs")
prof_ps_comm = 130.0 * (ps["fare_chall_comm"] + 35.0) - ps["cost_per_rt"]
qtr_ps_comm = prof_ps_comm * ps["ac_rt_nls"]
log(f"PHX-SNA Commercial ($50-$5k, ex-$11 awards):      fare_chall=${ps['fare_chall_comm']:.2f}, prof/RT=${prof_ps_comm:.0f}, qtr=${qtr_ps_comm/1e6:.2f}M, payback={90e6/(4*qtr_ps_comm):.2f} yrs, BE={math.ceil(90e6/prof_ps_comm)} RTs")

# Check MCI-PHX exact payback at AA's observed Q1 fare ($372.33 all / $430.68 comm)
mp = m[m["route"] == "MCI-PHX"].iloc[0]
prof_mp_aa = 130.0 * (372.33 + 35.0) - mp["cost_per_rt"]
log(f"MCI-PHX at AA all-fare ($372.33): prof/RT=${prof_mp_aa:.0f}, payback={90e6/(4*prof_mp_aa*mp['ac_rt_nls']):.2f} yrs (AA comm $430.68 -> {90e6/(4*(130*(430.68+35)-mp['cost_per_rt'])*mp['ac_rt_nls']):.2f} yrs)")

# Check Q1/Q2/Q3 numbers parity: does m['diverted_legs'] impact on Rec 5 match '<=$9/RT' claimed in map.md:14?
log("\nCheck map.md:14 '<=$9/RT' diverted-leg bound on Rec 5 (assuming 180 min penalty):")
for rt in ["PHX-SAN", "HNL-KOA", "SMF-SNA", "HNL-OGG", "MCI-PHX"]:
    r = m[m["route"] == rt].iloc[0]
    imp = 180.0 * 75.0 * r["diverted_legs"] / r["rt_equiv_half"]
    log(f"  {rt:7s}: diverted_legs={int(r['diverted_legs'])}, q1_rts={r['rt_equiv_half']}, 180m_penalty/RT=${imp:.2f}")

OUT.write_text("\n".join(lines))
print(f"\nSaved to {OUT}")
