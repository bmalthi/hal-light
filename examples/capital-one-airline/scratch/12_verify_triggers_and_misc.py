import duckdb
import json
import pandas as pd
import numpy as np
from pathlib import Path

DATA_DIR = Path("scratch/data")
SCRATCH = Path("scratch")

m = pd.read_csv(SCRATCH / "10_master_final.csv")
REC5 = ["CLT-PHL", "ATL-RDU", "PHX-SAN", "CLT-TPA", "DTW-MSP"]
RUNNERS = ["ATL-DCA", "ATL-PBI", "HNL-KOA", "HOU-MSY", "DTW-SLC", "ATL-MSP"]

print("=== 1. EXACT FARE 95% CI AND TRIGGER MARGIN CHECK FOR RECOMMENDED 5 ===")
rec = m[m["route"].isin(REC5)].set_index("route").loc[REC5].reset_index()
rec["fare_ci95"] = 1.96 * rec["fare_se_cluster"]
rec["fare_lo95"] = rec["fare_prim"] - rec["fare_ci95"]
rec["f_7yr"] = (rec["cost_per_rt"] + (90_000_000.0 / 28.0) / rec["ac_rt_qtr_smooth"]) / 130.0 - 35.0
rec["f_10yr"] = (rec["cost_per_rt"] + 2_250_000.0 / rec["ac_rt_qtr_smooth"]) / 130.0 - 35.0
rec["trigger_fare"] = rec["f_10yr"].round(0)
rec["margin_below_lo95"] = rec["fare_lo95"] - rec["trigger_fare"]

for _, r in rec.iterrows():
    print(f"{r['route']:8s}: Fare=${r['fare_prim']:.2f} ± ${r['fare_ci95']:.2f} (95% lo=${r['fare_lo95']:.2f}) | "
          f"10yr-floor=${r['f_10yr']:.0f} (7yr-floor=${r['f_7yr']:.0f}) | "
          f"DelayCost/RT=${r['delay_cost_per_rt']:,.0f} | OTP={r['otp_rate']*100:.1f}% | Canc={r['cancel_rate']*100:.2f}% | "
          f"Margin(lo95 - 10yr_floor)=${r['margin_below_lo95']:.1f}")

print("\n=== 2. RUNNER-UPS SUMMARY (FOR BRIEF NEAREST-EXCLUSIONS TABLE) ===")
run = m[m["route"].isin(RUNNERS)].set_index("route").loc[RUNNERS].reset_index()
for _, r in run.iterrows():
    print(f"{r['route']:8s}: Prof/RT=${r['prof_per_rt_prim']:,.0f} (±${r['ci95_prof_per_rt']:,.0f}) | "
          f"1-AC Qtr=${r['ac_qtr_prof_smooth']/1e6:.2f}M ({r['be_years_smooth']:.2f} yrs, {r['be_rts_prim']:,.0f} RTs) | "
          f"OTP={r['otp_rate']*100:.1f}% | Canc={r['cancel_rate']*100:.2f}% | O&D_share={r['req_od_share_smooth']*100:.1f}% | "
          f"Q1_RTs={r['rt_equiv_half']:.1f} | Pax={int(r['tk_pax_prim'])} | Carriers={r['carrier_mix']}")

print("\n=== 3. SLASH-ROW DEDUP SENSITIVITY CHECK ===")
con = duckdb.connect(":memory:")
con.execute(f"CREATE VIEW flights_raw AS SELECT * FROM read_csv('{DATA_DIR}/Flights.csv', all_varchar=true, header=true)")
con.execute(f"CREATE VIEW airports_raw AS SELECT * FROM read_csv('{DATA_DIR}/Airport_Codes.csv', all_varchar=true, header=true)")
slash_valid = con.execute("""
    WITH ap AS (
        SELECT IATA_CODE FROM airports_raw WHERE ISO_COUNTRY='US' AND TYPE IN ('medium_airport','large_airport') AND IATA_CODE IS NOT NULL
    ),
    slash_u AS (
        SELECT DISTINCT
            TRY_STRPTIME(FL_DATE, '%m/%d/%y')::DATE AS fl_date,
            OP_CARRIER, TAIL_NUM, OP_CARRIER_FL_NUM, ORIGIN, DESTINATION,
            TRY_CAST(DISTANCE AS DOUBLE) AS dist, TRY_CAST(OCCUPANCY_RATE AS DOUBLE) AS occ,
            TRY_CAST(CANCELLED AS DOUBLE) AS canc
        FROM flights_raw
        WHERE NOT regexp_matches(FL_DATE, '^[0-9]{4}-[0-9]{2}-[0-9]{2}$')
    ),
    iso_k AS (
        SELECT DISTINCT
            TRY_STRPTIME(FL_DATE, '%Y-%m-%d')::DATE AS fl_date,
            OP_CARRIER, OP_CARRIER_FL_NUM, ORIGIN, DESTINATION
        FROM flights_raw
        WHERE regexp_matches(FL_DATE, '^[0-9]{4}-[0-9]{2}-[0-9]{2}$')
    )
    SELECT
        COUNT(*) AS distinct_slash_rows,
        COUNT(*) FILTER (WHERE i.fl_date IS NOT NULL) AS matched_iso_dups,
        COUNT(*) FILTER (WHERE i.fl_date IS NULL) AS unmatched_slash_rows,
        COUNT(*) FILTER (WHERE i.fl_date IS NULL AND canc = 0 AND ORIGIN != DESTINATION
                         AND TRY_CAST(s.OP_CARRIER_FL_NUM AS DOUBLE) IS NOT NULL
                         AND isfinite(dist) AND dist > 10 AND dist < 5000 AND occ IS NOT NULL
                         AND s.ORIGIN IN (SELECT IATA_CODE FROM ap) AND s.DESTINATION IN (SELECT IATA_CODE FROM ap)) AS plausibly_valid_extra_legs
    FROM slash_u s
    LEFT JOIN iso_k i USING (fl_date, OP_CARRIER, OP_CARRIER_FL_NUM, ORIGIN, DESTINATION)
""").fetchdf()
print(slash_valid.to_string(index=False))

print("\n=== 4. CHECK Q1 TOP 10 BUSIEST TOTAL PROFITABILITY CONTRAST ===")
q1 = m.sort_values("rt_equiv_half", ascending=False).head(10)
n_overlap_q1_q2 = len(set(q1["route"]).intersection(set(m[m["tk_pax_prim"] >= 100].sort_values("tot_prof_prim", ascending=False).head(10)["route"])))
print(f"Overlap between Q1 Top 10 Busiest and Q2 Top 10 Profitable: {n_overlap_q1_q2}/10 ({set(q1['route']).intersection(set(m[m['tk_pax_prim']>=100].sort_values('tot_prof_prim', ascending=False).head(10)['route']))})")
print(f"Q1 Top 10 negative profit routes: {q1[q1['tot_prof_prim'] < 0][['route', 'rt_equiv_half', 'tot_prof_prim', 'prof_per_rt_prim']].to_dict(orient='records')}")
print(f"Q1 Top 10 avg OTP: {q1['otp_rate'].mean()*100:.1f}%, avg profit/RT: ${q1['prof_per_rt_prim'].mean():,.0f}")
print(f"Q2 Top 10 avg OTP: {m[m['tk_pax_prim']>=100].sort_values('tot_prof_prim', ascending=False).head(10)['otp_rate'].mean()*100:.1f}%, avg profit/RT: ${m[m['tk_pax_prim']>=100].sort_values('tot_prof_prim', ascending=False).head(10)['prof_per_rt_prim'].mean():,.0f}")
print(f"Q3 Rec 5 avg OTP: {rec['otp_rate'].mean()*100:.1f}%, avg cancel: {rec['cancel_rate'].mean()*100:.2f}%, avg profit/RT: ${rec['prof_per_rt_prim'].mean():,.0f}")
