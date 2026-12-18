import csv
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

# ==============================================================================
# 1. SMOOTH EMPIRICAL AIRCRAFT UTILIZATION CURVE (FROM 5,032 ACTIVE TAILS)
# ==============================================================================
tails = con.execute("""
    WITH fl AS (
        SELECT
            TRY_STRPTIME(FL_DATE, '%Y-%m-%d')::DATE AS fl_date,
            TAIL_NUM,
            TRY_CAST(AIR_TIME AS DOUBLE) AS air_time,
            TRY_CAST(DISTANCE AS DOUBLE) AS distance
        FROM flights_raw
        WHERE regexp_matches(FL_DATE, '^[0-9]{4}-[0-9]{2}-[0-9]{2}$')
          AND TRY_CAST(CANCELLED AS DOUBLE) = 0
          AND TAIL_NUM IS NOT NULL
          AND TRY_CAST(AIR_TIME AS DOUBLE) IS NOT NULL
          AND TRY_CAST(AIR_TIME AS DOUBLE) > 0
          AND TRY_CAST(AIR_TIME AS DOUBLE) < 1000
    ),
    td AS (
        SELECT TAIL_NUM, fl_date, COUNT(*) AS legs_day, SUM(air_time) AS air_min_day, AVG(air_time) AS avg_air_min, AVG(distance) AS avg_dist
        FROM fl GROUP BY 1, 2
    )
    SELECT
        TAIL_NUM,
        COUNT(DISTINCT fl_date) AS active_days,
        SUM(legs_day) / 2.0 AS rt_qtr,
        AVG(legs_day) AS legs_per_active_day,
        SUM(air_min_day) / SUM(legs_day) AS avg_air_min,
        AVG(avg_dist) AS avg_dist
    FROM td
    GROUP BY 1
    HAVING COUNT(DISTINCT fl_date) >= 60
""").fetchdf()

# Physical utilization model: legs_per_quarter = T_qtr / (avg_air_min + turnaround_min)
# Equivalently, 1 / rt_qtr = (2 / T_qtr) * avg_air_min + (2 * turnaround_min / T_qtr)
# Fit linear regression of (1 / rt_qtr) on avg_air_min!
x = tails["avg_air_min"].to_numpy()
y_inv = 1.0 / tails["rt_qtr"].to_numpy()
slope, intercept = np.polyfit(x, y_inv, 1)
# Implied active quarterly operating minutes T_qtr = 2 / slope, turnaround_min = intercept / slope
T_qtr_min = 2.0 / slope
turn_min = intercept / slope
med_active_days = float(np.median(tails["active_days"]))
implied_hrs_per_active_day = (T_qtr_min / 60.0) / med_active_days

tails["pred_rt_qtr"] = 1.0 / (intercept + slope * tails["avg_air_min"])
# Check fit across haul bands (known-case validation!)
def haul_band(d):
    if d < 500: return "<500"
    if d < 1000: return "500-999"
    if d < 1500: return "1000-1499"
    if d < 2000: return "1500-1999"
    return "2000+"
tails["haul_band"] = tails["avg_dist"].apply(haul_band)

print("=== 1. SMOOTH EMPIRICAL AIRCRAFT UTILIZATION MODEL (KNOWN-CASE CHECK) ===")
print(f"Fitted on {len(tails)} active tails (>=60 days): 1/RT_qtr = {intercept:.7f} + {slope:.7f} * avg_air_min")
print(f"Implied parameters: T_qtr = {T_qtr_min:,.0f} min ({T_qtr_min/60:.1f} hrs/qtr = {implied_hrs_per_active_day:.2f} hrs/active day across {med_active_days:.0f} days), turnaround+taxi = {turn_min:.1f} min/leg")
band_check = tails.groupby("haul_band").agg(
    n_tails=("TAIL_NUM", "count"),
    med_air_min=("avg_air_min", "median"),
    obs_med_rt=("rt_qtr", "median"),
    pred_med_rt=("pred_rt_qtr", "median"),
    mae_rt=("rt_qtr", lambda s: float(np.mean(np.abs(s - tails.loc[s.index, "pred_rt_qtr"]))))
).reindex(["<500", "500-999", "1000-1499", "1500-1999", "2000+"])
band_check["err_pct"] = 100.0 * (band_check["pred_med_rt"] - band_check["obs_med_rt"]) / band_check["obs_med_rt"]
print(band_check.round(2).to_string())

# ==============================================================================
# 2. RE-SCORE ALL ROUTES WITH SMOOTH UTILIZATION + METRO CITY-PAIR DEDUP
# ==============================================================================
m = pd.read_csv(SCRATCH / "09_master_enriched.csv").copy()
# Smooth RT/quarter per dedicated aircraft using route's actual avg_air_time
m["ac_rt_qtr_smooth"] = 1.0 / (intercept + slope * m["avg_air_time"])
SYS_SAMPLE_RATE = 3589402.0 / 237653456.0
JFK_LAX_SAMPLE_RATE = 0.0231

m["ac_qtr_pax_smooth"] = m["ac_rt_qtr_smooth"] * 200.0 * 0.65
m["req_od_share_smooth"] = m["ac_qtr_pax_smooth"] / (m["tk_rt_equiv_pax"] / SYS_SAMPLE_RATE)
m["req_od_share_smooth_cons"] = m["ac_qtr_pax_smooth"] / (m["tk_rt_equiv_pax"] / JFK_LAX_SAMPLE_RATE)

# 1-aircraft quarterly profit & calendar years to breakeven (smooth utilization)
m["ac_qtr_prof_smooth"] = m["prof_per_rt_prim"] * m["ac_rt_qtr_smooth"]
m["ac_qtr_prof_smooth_shrunk"] = m["prof_per_rt_shrunk_prim"] * m["ac_rt_qtr_smooth"]
m["ac_qtr_prof_smooth_comm"] = m["prof_per_rt_comm"] * m["ac_rt_qtr_smooth"]
m["ac_qtr_prof_smooth_wmed"] = m["prof_per_rt_wmed"] * m["ac_rt_qtr_smooth"]
m["ac_qtr_prof_smooth_ex_depr"] = m["prof_per_rt_ex_depr"] * m["ac_rt_qtr_smooth"]
m["be_years_smooth"] = np.where(m["ac_qtr_prof_smooth"] > 0, 90_000_000.0 / (4.0 * m["ac_qtr_prof_smooth"]), np.nan)
m["be_years_smooth_shrunk"] = np.where(m["ac_qtr_prof_smooth_shrunk"] > 0, 90_000_000.0 / (4.0 * m["ac_qtr_prof_smooth_shrunk"]), np.nan)
m["be_years_smooth_ex_depr"] = np.where(m["ac_qtr_prof_smooth_ex_depr"] > 0, 90_000_000.0 / (4.0 * m["ac_qtr_prof_smooth_ex_depr"]), np.nan)

# Metro-area mapping for city-pair deduplication (prevent flying two airports in the exact same metro pair!)
METRO_MAP = {
    "HOU": "HOUSTON", "IAH": "HOUSTON",
    "DAL": "DALLAS", "DFW": "DALLAS",
    "JFK": "NYC", "LGA": "NYC", "EWR": "NYC",
    "DCA": "DC", "IAD": "DC", "BWI": "DC",
    "ORD": "CHICAGO", "MDW": "CHICAGO",
    "LAX": "LA", "BUR": "LA", "LGB": "LA", "SNA": "LA", "ONT": "LA",
    "SFO": "BAY", "OAK": "BAY", "SJC": "BAY",
    "MIA": "SFL", "FLL": "SFL", "PBI": "SFL",
}
m["metro_a"] = m["ap_a"].map(lambda x: METRO_MAP.get(x, x))
m["metro_b"] = m["ap_b"].map(lambda x: METRO_MAP.get(x, x))
m["metro_pair"] = m.apply(lambda r: "-".join(sorted([r["metro_a"], r["metro_b"]])), axis=1)

# Base screen + viability (smooth O&D <= 50%, mainline >= 50%)
base_screen = (
    (m["legs_ab"] > 0) & (m["legs_ba"] > 0) & (m["active_months"] == 3) &
    (m["rt_equiv_half"] >= 250.0) &
    (m["tk_pax_prim"] >= 100.0) &
    (m["otp_rate"] >= 0.781) &
    (m["cancel_rate"] < 0.030) &
    (m["prof_per_rt_prim"] > 0)
)
viab_smooth = base_screen & (m["req_od_share_smooth"] <= 0.50) & (m["mainline_share"] >= 0.50)

def top_unique_metro(df, sort_col, k=15):
    seen = set()
    rows = []
    for _, r in df.sort_values(sort_col, ascending=False).iterrows():
        if r["metro_pair"] not in seen:
            seen.add(r["metro_pair"])
            rows.append(r)
            if len(rows) == k:
                break
    return pd.DataFrame(rows)

print(f"\n=== 2. TOP 15 VIABLE UNIQUE METRO-PAIR ROUTES (SMOOTH AIRCRAFT UTILIZATION, n_eligible={viab_smooth.sum()}) ===")
top15 = top_unique_metro(m[viab_smooth], "ac_qtr_prof_smooth", 15)
disp = top15[[
    "route", "city_a", "city_b", "avg_dist_oneway", "avg_air_time", "rt_equiv_half", "tk_pax_prim", "tk_rt_equiv_pax",
    "ac_rt_qtr_smooth", "req_od_share_smooth", "fare_prim", "fare_wmed", "fare_comm", "award_pax_share",
    "prof_per_rt_prim", "ci95_prof_per_rt", "be_rts_prim", "be_rts_ex_depr", "ac_qtr_prof_smooth", "be_years_smooth",
    "otp_rate", "otp_jan", "otp_feb", "otp_mar", "cancel_rate", "carrier_mix"
]].copy()
disp["avg_air_time"] = disp["avg_air_time"].round(0)
disp["ac_rt_qtr_smooth"] = disp["ac_rt_qtr_smooth"].round(1)
for c in ["req_od_share_smooth", "award_pax_share", "otp_rate", "otp_jan", "otp_feb", "otp_mar"]:
    disp[c] = (disp[c]*100).round(1)
disp["cancel_rate"] = (disp["cancel_rate"]*100).round(2)
for c in ["fare_prim", "fare_wmed", "fare_comm"]:
    disp[c] = disp[c].round(1)
for c in ["prof_per_rt_prim", "ci95_prof_per_rt", "be_rts_prim", "be_rts_ex_depr"]:
    disp[c] = disp[c].round(0)
disp["ac_qtr_prof_smooth"] = (disp["ac_qtr_prof_smooth"]/1e6).round(2)
disp["be_years_smooth"] = disp["be_years_smooth"].round(2)
print(disp.to_string(index=False))

# Check sensitivity matrix with smooth utilization + unique metro pairs!
print("\n=== 3. 10-WAY SENSITIVITY MATRIX (SMOOTH UTILIZATION, UNIQUE METRO PAIRS) ===")
alts = {
    "BASE (Smooth, OD<=50%, ML>=50%, OTP>=78.1%, Canc<3%)": (viab_smooth, "ac_qtr_prof_smooth"),
    "A1: Step-band utilization (original 500-mi bands)": (base_screen & (m["req_od_share_sys"]<=0.50) & (m["mainline_share"]>=0.50), "ac_qtr_prof_prim"),
    "A2: Rank by Profit/RT (Fewest BE Flights)": (viab_smooth, "prof_per_rt_prim"),
    "A3: Commercial Paid Fares ($50-$5k)": (viab_smooth, "ac_qtr_prof_smooth_comm"),
    "A4: Weighted Median Fare": (viab_smooth, "ac_qtr_prof_smooth_wmed"),
    "A5: Shrunk Occupancy (65.0%)": (viab_smooth, "ac_qtr_prof_smooth_shrunk"),
    "A6: Stricter O&D (<=35% local share)": (base_screen & (m["req_od_share_smooth"]<=0.35) & (m["mainline_share"]>=0.50), "ac_qtr_prof_smooth"),
    "A7: Stricter Punctuality (OTP>=80%, Canc<2%)": (viab_smooth & (m["otp_rate"]>=0.80) & (m["cancel_rate"]<0.02), "ac_qtr_prof_smooth"),
    "A8: Relaxed O&D (<=65% local share)": (base_screen & (m["req_od_share_smooth"]<=0.65) & (m["mainline_share"]>=0.50), "ac_qtr_prof_smooth"),
    "A9: Relaxed Punctuality (OTP>=75%, Canc<4%)": ((m["legs_ab"]>0)&(m["legs_ba"]>0)&(m["active_months"]==3)&(m["rt_equiv_half"]>=250)&(m["tk_pax_prim"]>=100)&(m["otp_rate"]>=0.75)&(m["cancel_rate"]<0.04)&(m["req_od_share_smooth"]<=0.50)&(m["mainline_share"]>=0.50), "ac_qtr_prof_smooth"),
    "A10: Excl $1.18/mi Depr Bundle (Cash Profit)": (viab_smooth, "ac_qtr_prof_smooth_ex_depr"),
}
base_t5 = top_unique_metro(m[viab_smooth], "ac_qtr_prof_smooth", 5)["route"].tolist()
surv = {}
for name, (mask, scol) in alts.items():
    t8 = top_unique_metro(m[mask], scol, 8)["route"].tolist()
    t5 = t8[:5]
    print(f"  {name:55s}: Top5={t5} | #6-8={t8[5:]}")
    if not name.startswith("BASE"):
        for r in t5:
            surv[r] = surv.get(r, 0) + 1

print("\nSurvival counts across 10 non-base alternatives (out of 10):")
for r, cnt in sorted(surv.items(), key=lambda x: (-x[1], x[0])):
    flag = " [BASE TOP 5]" if r in base_t5 else ""
    print(f"  {r:8s}: {cnt}/10{flag}")

# ==============================================================================
# 4. CHECK PAIRWISE SEPARABILITY (95% CI OVERLAP) AMONG TOP 10 VIABLE CANDIDATES
# ==============================================================================
print("\n=== 4. PAIRWISE SEPARABILITY OF TOP 10 CANDIDATES (1-AC QUARTERLY PROFIT $M ± 95% CI) ===")
t10 = top_unique_metro(m[viab_smooth], "ac_qtr_prof_smooth", 10).copy()
t10["ac_qtr_se"] = t10["se_prof_per_rt"] * t10["ac_rt_qtr_smooth"]
t10["ac_qtr_ci95"] = 1.96 * t10["ac_qtr_se"]
t10["lo"] = (t10["ac_qtr_prof_smooth"] - t10["ac_qtr_ci95"]) / 1e6
t10["hi"] = (t10["ac_qtr_prof_smooth"] + t10["ac_qtr_ci95"]) / 1e6
for idx, (_, r) in enumerate(t10.iterrows(), 1):
    print(f"  #{idx:2d} {r['route']:8s}: ${r['ac_qtr_prof_smooth']/1e6:.2f}M/qtr [95% CI: ${r['lo']:.2f}M, ${r['hi']:.2f}M] | Prof/RT=${r['prof_per_rt_prim']:,.0f} ± ${r['ci95_prof_per_rt']:,.0f} | OTP={r['otp_rate']*100:.1f}% | Canc={r['cancel_rate']*100:.2f}% | O&D_share={r['req_od_share_smooth']*100:.1f}%")

# Check Houston-New Orleans combined metro O&D demand!
hou_msy_tot = m[m["metro_pair"] == "HOUSTON-MSY"][["route", "rt_equiv_half", "tk_pax_prim", "tk_rt_equiv_pax", "fare_prim", "prof_per_rt_prim", "otp_rate", "cancel_rate"]]
print("\n=== 5. HOUSTON-NEW ORLEANS COMBINED METRO MARKET (HOU-MSY + IAH-MSY) ===")
print(hou_msy_tot.to_string(index=False))
comb_pax = hou_msy_tot["tk_rt_equiv_pax"].sum()
hou_ac_pax = float(m.loc[m["route"] == "HOU-MSY", "ac_qtr_pax_smooth"].iloc[0])
print(f"Combined metro sampled RT-eq pax: {comb_pax:.1f} -> 1 plane on HOU-MSY requires {100*hou_ac_pax/(comb_pax/SYS_SAMPLE_RATE):.1f}% of combined metro O&D (or {100*hou_ac_pax/(comb_pax/JFK_LAX_SAMPLE_RATE):.1f}% conservative)")

# ==============================================================================
# 6. INSPECT DTW-MSP AWARD TICKET ANOMALY & CLT-TPA / PHX-SAN / ATL-RDU / ATL-MSP
# ==============================================================================
print("\n=== 6. DETAILED TICKET DIAGNOSTICS FOR TOP 8 VIABLE ROUTES ===")
top8_routes = t10["route"].head(8).tolist()
ph = ",".join(f"'{r}'" for r in top8_routes)
print(con.execute(f"""
    WITH tk AS (
        SELECT DISTINCT
            ITIN_ID, ORIGIN, DESTINATION, REPORTING_CARRIER,
            LEAST(ORIGIN, DESTINATION) || '-' || GREATEST(ORIGIN, DESTINATION) AS route,
            TRY_CAST(PASSENGERS AS DOUBLE) AS pax,
            TRY_CAST(REPLACE(REPLACE(TRIM(ITIN_FARE), '$', ''), ' ', '') AS DOUBLE) AS fare
        FROM tickets_raw
        WHERE ROUNDTRIP = '1.0'
    )
    SELECT
        route,
        COUNT(*) FILTER (WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare <= 5000) AS n_rows,
        SUM(pax) FILTER (WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare <= 5000) AS sum_pax,
        ROUND(100.0 * SUM(pax) FILTER (WHERE fare <= 25) / SUM(pax) FILTER (WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare <= 5000), 1) AS pct_award_le25,
        ROUND(100.0 * SUM(pax) FILTER (WHERE fare > 25 AND fare < 50) / SUM(pax) FILTER (WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare <= 5000), 1) AS pct_26_49,
        ROUND(SUM(pax * fare) FILTER (WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare <= 5000) / SUM(pax) FILTER (WHERE pax IS NOT NULL AND fare IS NOT NULL AND fare <= 5000), 1) AS mean_all,
        ROUND(SUM(pax * fare) FILTER (WHERE pax IS NOT NULL AND fare >= 50 AND fare <= 5000) / SUM(pax) FILTER (WHERE pax IS NOT NULL AND fare >= 50 AND fare <= 5000), 1) AS mean_comm,
        MAX(pax) AS max_pax_single_row
    FROM tk
    WHERE route IN ({ph})
    GROUP BY 1
    ORDER BY mean_all DESC
""").fetchdf().to_string(index=False))

# ==============================================================================
# 7. INDEPENDENT RECOMPUTATION & SINGLE-ROUTE HAND-TRACE (PURE PYTHON STDLIB!)
#    Route: ATL-RDU (no DuckDB, no pandas — direct CSV scan)
# ==============================================================================
print("\n=== 7. INDEPENDENT PURE-PYTHON STDLIB HAND-TRACE FOR ATL-RDU ===")
ap_types = {}
with open(DATA_DIR / "Airport_Codes.csv", newline="", encoding="utf-8") as f:
    for row in csv.DictReader(f):
        if row["ISO_COUNTRY"] == "US" and row["TYPE"] in ("medium_airport", "large_airport") and row["IATA_CODE"].strip():
            ap_types[row["IATA_CODE"].strip()] = row["TYPE"]

assert ap_types["ATL"] == "large_airport" and ap_types["RDU"] == "large_airport"

# Scan Tickets.csv directly for ATL-RDU ROUNDTRIP=1.0
tk_seen = set()
tk_pax_sum = 0.0
tk_fare_pax_sum = 0.0
tk_rows_valid = 0
with open(DATA_DIR / "Tickets.csv", newline="", encoding="utf-8") as f:
    for row in csv.DictReader(f):
        if row["ROUNDTRIP"] != "1.0":
            continue
        o, d = row["ORIGIN"], row["DESTINATION"]
        if {o, d} != {"ATL", "RDU"}:
            continue
        key = (row["ITIN_ID"], o, d, row["REPORTING_CARRIER"], row["PASSENGERS"], row["ITIN_FARE"])
        if key in tk_seen:
            continue
        tk_seen.add(key)
        p_raw = row["PASSENGERS"].strip()
        f_raw = row["ITIN_FARE"].strip().replace("$", "").replace(" ", "")
        if not p_raw or not f_raw:
            continue
        p = float(p_raw)
        fv = float(f_raw)
        if 0.0 <= fv <= 5000.0:
            tk_rows_valid += 1
            tk_pax_sum += p
            tk_fare_pax_sum += p * fv

hand_fare = tk_fare_pax_sum / tk_pax_sum

# Scan Flights.csv directly for ATL-RDU ISO dates
fl_sched = 0
fl_canc = 0
fl_noncanc = 0
fl_ab = 0
fl_ba = 0
sum_fuel = 0.0
sum_depr = 0.0
sum_ap = 0.0
sum_del = 0.0
sum_bag = 0.0
sum_tk_rev = 0.0
sum_occ = 0.0
otp_cnt = 0

with open(DATA_DIR / "Flights.csv", newline="", encoding="utf-8") as f:
    for row in csv.DictReader(f):
        dt = row["FL_DATE"]
        if len(dt) != 10 or dt[4] != "-" or dt[7] != "-":
            continue
        o, d = row["ORIGIN"], row["DESTINATION"]
        if {o, d} != {"ATL", "RDU"}:
            continue
        fl_sched += 1
        if float(row["CANCELLED"]) == 1.0:
            fl_canc += 1
            continue
        fl_noncanc += 1
        if o == "ATL": fl_ab += 1
        else: fl_ba += 1
        dist = float(row["DISTANCE"])
        occ = float(row["OCCUPANCY_RATE"])
        dep_d = float(row["DEP_DELAY"]) if row["DEP_DELAY"] != "" else 0.0
        arr_d = float(row["ARR_DELAY"]) if row["ARR_DELAY"] != "" else None
        sum_occ += occ
        sum_fuel += 8.0 * dist
        sum_depr += 1.18 * dist
        sum_ap += 10000.0  # both ATL and RDU are large_airport
        sum_del += 75.0 * max(dep_d - 15.0, 0.0) + 75.0 * max((arr_d if arr_d is not None else 0.0) - 15.0, 0.0)
        sum_bag += 200.0 * occ * 0.5 * 35.0
        sum_tk_rev += 200.0 * occ * (hand_fare / 2.0)
        if dep_d <= 15.0 and arr_d is not None and arr_d <= 15.0:
            otp_cnt += 1

hand_rt = fl_noncanc / 2.0
hand_rev = sum_tk_rev + sum_bag
hand_cost = sum_fuel + sum_depr + sum_ap + sum_del
hand_prof = hand_rev - hand_cost
hand_prof_rt = hand_prof / hand_rt
hand_be = 90_000_000.0 / hand_prof_rt

row_duck = m[m["route"] == "ATL-RDU"].iloc[0]
print(f"ATL-RDU Hand-Trace (Pure Python stdlib) vs DuckDB/Pandas Pipeline:")
print(f"  Valid ticket pax: hand={tk_pax_sum:.1f} vs pipe={row_duck['tk_pax_prim']:.1f} (diff={abs(tk_pax_sum-row_duck['tk_pax_prim']):.6f})")
print(f"  Weighted fare   : hand=${hand_fare:.6f} vs pipe=${row_duck['fare_prim']:.6f} (diff=${abs(hand_fare-row_duck['fare_prim']):.6f})")
print(f"  Non-canc RT eq  : hand={hand_rt:.1f} (AB={fl_ab}, BA={fl_ba}) vs pipe={row_duck['rt_equiv_half']:.1f}")
print(f"  Total Revenue   : hand=${hand_rev:,.2f} vs pipe=${row_duck['tot_rev_prim']:,.2f} (diff=${abs(hand_rev-row_duck['tot_rev_prim']):.4f})")
print(f"  Total Cost      : hand=${hand_cost:,.2f} vs pipe=${row_duck['total_cost']:,.2f} (diff=${abs(hand_cost-row_duck['total_cost']):.4f})")
print(f"    Fuel/Maint    : ${sum_fuel:,.2f} | Depr/Ins: ${sum_depr:,.2f} | Airport: ${sum_ap:,.2f} | Delay: ${sum_del:,.2f}")
print(f"  Total Profit    : hand=${hand_prof:,.2f} vs pipe=${row_duck['tot_prof_prim']:,.2f} (diff=${abs(hand_prof-row_duck['tot_prof_prim']):.4f})")
print(f"  Profit / RT     : hand=${hand_prof_rt:,.2f} vs pipe=${row_duck['prof_per_rt_prim']:,.2f} (diff=${abs(hand_prof_rt-row_duck['prof_per_rt_prim']):.4f})")
print(f"  Breakeven RTs   : hand={hand_be:,.2f} vs pipe={row_duck['be_rts_prim']:,.2f}")
print(f"  OTP / Cancel    : hand={100*otp_cnt/fl_noncanc:.3f}% / {100*fl_canc/fl_sched:.3f}% vs pipe={100*row_duck['otp_rate']:.3f}% / {100*row_duck['cancel_rate']:.3f}%")

assert abs(hand_prof - row_duck["tot_prof_prim"]) < 0.01, "HAND TRACE MISMATCH!"
assert abs(hand_rev - row_duck["tot_rev_prim"]) < 0.01, "REV MISMATCH!"
assert abs(hand_cost - row_duck["total_cost"]) < 0.01, "COST MISMATCH!"
print("  [PASS] Exact penny-level reconciliation (<$0.01) between independent stdlib recompute and DuckDB pipeline!")

# Save updated master with smooth utilization & metro pairs
m.to_csv(SCRATCH / "10_master_final.csv", index=False)
