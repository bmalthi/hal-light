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
SELECT IATA_CODE, TYPE, NAME, MUNICIPALITY FROM airports_raw
WHERE ISO_COUNTRY = 'US' AND TYPE IN ('medium_airport', 'large_airport')
  AND IATA_CODE IS NOT NULL AND TRIM(IATA_CODE) != ''
""")

# Mainline jet carriers (standard DOT major/national mainline codes: WN, DL, AA, UA, B6, AS, NK, F9, G4, HA)
# Regional affiliate / commuter codes: OO, YX, MQ, OH, 9E, YV, EV, QX, PT, CP, ZW, G7, AX, C5, EM, KS
MAINLINE = ("WN", "DL", "AA", "UA", "B6", "AS", "NK", "F9", "G4", "HA")

con.execute(f"""
CREATE TEMP TABLE fl_us AS
SELECT
    TRY_STRPTIME(f.FL_DATE, '%Y-%m-%d')::DATE AS fl_date,
    EXTRACT(MONTH FROM TRY_STRPTIME(f.FL_DATE, '%Y-%m-%d')::DATE) AS fl_month,
    LEAST(f.ORIGIN, f.DESTINATION) || '-' || GREATEST(f.ORIGIN, f.DESTINATION) AS route,
    f.OP_CARRIER,
    CASE WHEN f.OP_CARRIER IN {MAINLINE} THEN 1 ELSE 0 END AS is_mainline,
    TRY_CAST(f.DEP_DELAY AS DOUBLE) AS dep_delay,
    TRY_CAST(f.ARR_DELAY AS DOUBLE) AS arr_delay,
    TRY_CAST(f.CANCELLED AS DOUBLE) AS cancelled
FROM flights_raw f
JOIN us_ap o ON f.ORIGIN = o.IATA_CODE
JOIN us_ap d ON f.DESTINATION = d.IATA_CODE
WHERE regexp_matches(f.FL_DATE, '^[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}$')
""")

extra_fl = con.execute("""
    SELECT
        route,
        AVG(CASE WHEN cancelled = 0 THEN is_mainline END) AS mainline_share,
        -- Monthly OTP & cancel stability (Jan, Feb, Mar)
        AVG(CASE WHEN cancelled = 0 AND fl_month = 1 THEN CASE WHEN dep_delay <= 15 AND arr_delay IS NOT NULL AND arr_delay <= 15 THEN 1.0 ELSE 0.0 END END) AS otp_jan,
        AVG(CASE WHEN cancelled = 0 AND fl_month = 2 THEN CASE WHEN dep_delay <= 15 AND arr_delay IS NOT NULL AND arr_delay <= 15 THEN 1.0 ELSE 0.0 END END) AS otp_feb,
        AVG(CASE WHEN cancelled = 0 AND fl_month = 3 THEN CASE WHEN dep_delay <= 15 AND arr_delay IS NOT NULL AND arr_delay <= 15 THEN 1.0 ELSE 0.0 END END) AS otp_mar,
        AVG(CASE WHEN fl_month IN (1,2) THEN cancelled END) AS canc_janfeb,
        AVG(CASE WHEN fl_month = 3 THEN cancelled END) AS canc_mar,
        COUNT(*) FILTER (WHERE cancelled = 0) AS noncanc_legs_check
    FROM fl_us
    GROUP BY 1
""").fetchdf()

# Carrier mix string
carriers_df = con.execute("""
    WITH c AS (SELECT route, OP_CARRIER, COUNT(*) AS legs FROM fl_us WHERE cancelled = 0 GROUP BY 1, 2),
    tot AS (SELECT route, SUM(legs) AS tot_legs FROM c GROUP BY 1)
    SELECT c.route,
           STRING_AGG(c.OP_CARRIER || ':' || CAST(ROUND(100.0 * c.legs / t.tot_legs, 0) AS INT) || '%', ',' ORDER BY c.legs DESC) AS carrier_mix
    FROM c JOIN tot t USING (route) GROUP BY 1
""").fetchdf()

m = pd.read_csv(SCRATCH / "07_master_with_od.csv").drop(columns=["otp_mar"], errors="ignore").merge(extra_fl, on="route", how="left").merge(carriers_df, on="route", how="left")

# System-wide sampling rate from script 07: 1.51035% (tk_directional_legs / fl_est_pax_legs)
SYS_SAMPLE_RATE = 3589402.0 / 237653456.0  # 0.01510351...
JFK_LAX_SAMPLE_RATE = 0.0231  # upper-bound pure O&D ratio (JFK-LAX)

m["ac_qtr_pax_needed"] = m["ac_rt_qtr"] * 200.0 * 0.65
m["implied_od_rt_pax_sys"] = m["tk_rt_equiv_pax"] / SYS_SAMPLE_RATE
m["implied_od_rt_pax_cons"] = m["tk_rt_equiv_pax"] / JFK_LAX_SAMPLE_RATE
m["req_od_share_sys"] = m["ac_qtr_pax_needed"] / m["implied_od_rt_pax_sys"]  # lower = deeper local market!
m["req_od_share_cons"] = m["ac_qtr_pax_needed"] / m["implied_od_rt_pax_cons"]

# Also compute 1-aircraft quarterly profit under alternative fare/occ specs
m["ac_qtr_prof_comm"] = m["prof_per_rt_comm"] * m["ac_rt_qtr"]
m["ac_qtr_prof_wmed"] = m["prof_per_rt_wmed"] * m["ac_rt_qtr"]
m["ac_qtr_prof_shrunk"] = m["prof_per_rt_shrunk_prim"] * m["ac_rt_qtr"]
m["ac_qtr_prof_ex_depr"] = m["prof_per_rt_ex_depr"] * m["ac_rt_qtr"]

m.to_csv(SCRATCH / "09_master_enriched.csv", index=False)

# Inspect ALL routes meeting base quality screens + Local O&D viability (req_od_share_sys <= 0.50 AND mainline_share >= 0.50)
base_screen = (
    (m["legs_ab"] > 0) & (m["legs_ba"] > 0) & (m["active_months"] == 3) &
    (m["rt_equiv_half"] >= 250.0) &
    (m["tk_pax_prim"] >= 100.0) &
    (m["otp_rate"] >= 0.781) &
    (m["cancel_rate"] < 0.030) &
    (m["prof_per_rt_prim"] > 0)
)

viab_screen = base_screen & (m["req_od_share_sys"] <= 0.50) & (m["mainline_share"] >= 0.50)

print(f"Total US med/large routes: {len(m)}")
print(f"Passing Seed screens (RT>=250, pax>=100, OTP>=78.1%, canc<3.0%): {base_screen.sum()}")
print(f"  + Local O&D absorption (1-plane <=50% of implied local O&D market): {(base_screen & (m['req_od_share_sys'] <= 0.50)).sum()}")
print(f"  + Mainline jet feasibility (>=50% mainline legs): {viab_screen.sum()}")

cols = [
    "route", "city_a", "city_b", "airport_pair_type", "avg_dist_oneway", "rt_equiv_half",
    "tk_pax_prim", "tk_rt_equiv_pax", "req_od_share_sys", "req_od_share_cons", "mainline_share",
    "fare_prim", "fare_wmed", "fare_comm", "prof_per_rt_prim", "ci95_prof_per_rt", "prof_per_rt_shrunk_prim",
    "be_rts_prim", "be_rts_ex_depr", "ac_qtr_prof_prim", "be_years_prim",
    "otp_rate", "otp_jan", "otp_feb", "otp_mar", "cancel_rate", "tot_prof_prim", "carrier_mix"
]

def show(df, title, sort_col="ac_qtr_prof_prim", n=20):
    print(f"\n==================== {title} ====================")
    s = df.sort_values(sort_col, ascending=False).head(n)[cols].copy()
    for c in ["req_od_share_sys", "req_od_share_cons", "mainline_share", "otp_rate", "otp_jan", "otp_feb", "otp_mar"]:
        s[c] = (s[c]*100).round(1)
    s["cancel_rate"] = (s["cancel_rate"]*100).round(2)
    for c in ["fare_prim", "fare_wmed", "fare_comm"]:
        s[c] = s[c].round(1)
    for c in ["prof_per_rt_prim", "ci95_prof_per_rt", "prof_per_rt_shrunk_prim", "be_rts_prim", "be_rts_ex_depr"]:
        s[c] = s[c].round(0)
    s["ac_qtr_prof_prim"] = (s["ac_qtr_prof_prim"]/1e6).round(2)
    s["tot_prof_prim"] = (s["tot_prof_prim"]/1e6).round(2)
    s["be_years_prim"] = s["be_years_prim"].round(2)
    print(s.to_string(index=False))

show(m[viab_screen], "TOP 20 VIABLE POINT-TO-POINT ROUTES (BY 1-AIRCRAFT QUARTERLY PROFIT)", "ac_qtr_prof_prim", 20)
show(m[viab_screen], "TOP 15 VIABLE POINT-TO-POINT ROUTES (BY PROFIT PER RT / FEWEST BREAKEVEN FLIGHTS)", "prof_per_rt_prim", 15)

# Check why top Seed-only routes failed the O&D / mainline viability upgrade
seed_only_top = m[base_screen & ~viab_screen].sort_values("ac_qtr_prof_prim", ascending=False).head(15)
show(seed_only_top, "TOP 15 SEED-ELIGIBLE ROUTES EXCLUDED BY O&D ABSORPTION OR MAINLINE FILTER", "ac_qtr_prof_prim", 15)

# Sensitivity matrix across 8 plausible alternatives (leaving base case out of survival count!)
print("\n==================== SENSITIVITY MATRIX (TOP 5 SURVIVAL ACROSS 8 ALTERNATIVES) ====================")
alts = {
    "BASE (Viable: OD<=50%, ML>=50%, OTP>=78.1%, Canc<3%, 1-AC Profit)": (viab_screen, "ac_qtr_prof_prim"),
    "A1: Rank by Profit/RT (Fewest BE Flights)": (viab_screen, "prof_per_rt_prim"),
    "A2: Commercial Paid Fares ($50-$5k)": (viab_screen, "ac_qtr_prof_comm"),
    "A3: Weighted Median Fare": (viab_screen, "ac_qtr_prof_wmed"),
    "A4: Shrunk Occupancy (65.0%)": (viab_screen, "ac_qtr_prof_shrunk"),
    "A5: Stricter O&D (<=35% local share)": (base_screen & (m["req_od_share_sys"] <= 0.35) & (m["mainline_share"] >= 0.50), "ac_qtr_prof_prim"),
    "A6: Stricter Punctuality (OTP>=80%, Canc<2%)": (viab_screen & (m["otp_rate"] >= 0.80) & (m["cancel_rate"] < 0.02), "ac_qtr_prof_prim"),
    "A7: Relaxed O&D (<=65% share, ML>=50%)": (base_screen & (m["req_od_share_sys"] <= 0.65) & (m["mainline_share"] >= 0.50), "ac_qtr_prof_prim"),
    "A8: Relaxed Punctuality (OTP>=75%, Canc<4%)": ((m["legs_ab"]>0)&(m["legs_ba"]>0)&(m["active_months"]==3)&(m["rt_equiv_half"]>=250)&(m["tk_pax_prim"]>=100)&(m["otp_rate"]>=0.75)&(m["cancel_rate"]<0.04)&(m["req_od_share_sys"]<=0.50)&(m["mainline_share"]>=0.50), "ac_qtr_prof_prim"),
    "A9: Excl $1.18/mi Depr Bundle (Cash Profit)": (viab_screen, "ac_qtr_prof_ex_depr"),
}

base_top5 = m[viab_screen].sort_values("ac_qtr_prof_prim", ascending=False).head(5)["route"].tolist()
survival = {r: 0 for r in base_top5}
all_top5_counts = {}

for name, (mask, scol) in alts.items():
    top5 = m[mask].sort_values(scol, ascending=False).head(5)["route"].tolist()
    top8 = m[mask].sort_values(scol, ascending=False).head(8)["route"].tolist()
    print(f"  {name:62s}: Top5={top5} | #6-8={top8[5:]}")
    if not name.startswith("BASE"):
        for r in top5:
            all_top5_counts[r] = all_top5_counts.get(r, 0) + 1
            if r in survival:
                survival[r] += 1

print("\nSurvival counts across 9 non-base alternatives (out of 9):")
for r, cnt in sorted(all_top5_counts.items(), key=lambda x: (-x[1], x[0])):
    in_b = " [BASE]" if r in base_top5 else ""
    print(f"  {r:8s}: {cnt}/9{in_b}")

# Also check Hub-Diversified Top 5 (at most 2 routes per endpoint airport)
def pick_diversified(df, sort_col, max_per_ap=2, k=5):
    picked = []
    counts = {}
    for _, row in df.sort_values(sort_col, ascending=False).iterrows():
        a, b = row["ap_a"], row["ap_b"]
        if counts.get(a, 0) < max_per_ap and counts.get(b, 0) < max_per_ap:
            picked.append(row["route"])
            counts[a] = counts.get(a, 0) + 1
            counts[b] = counts.get(b, 0) + 1
            if len(picked) == k:
                break
    return picked

print("\nDiversified Top 5 (max 2 routes per airport) across Base & Key Alts:")
for name, (mask, scol) in list(alts.items())[:7]:
    print(f"  {name:62s}: {pick_diversified(m[mask], scol, max_per_ap=2)}")
