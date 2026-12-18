import duckdb
import json
import math
import numpy as np
import pandas as pd
from pathlib import Path

DATA_DIR = Path("scratch/data")
SCRATCH = Path("scratch")

m = pd.read_csv(SCRATCH / "10_master_final.csv")
con = duckdb.connect(":memory:")
con.execute(f"CREATE VIEW airports_raw AS SELECT * FROM read_csv('{DATA_DIR}/Airport_Codes.csv', all_varchar=true, header=true)")
con.execute(f"CREATE VIEW flights_raw AS SELECT * FROM read_csv('{DATA_DIR}/Flights.csv', all_varchar=true, header=true)")
con.execute(f"CREATE VIEW tickets_raw AS SELECT * FROM read_csv('{DATA_DIR}/Tickets.csv', all_varchar=true, header=true)")

# ==============================================================================
# 1. VERIFY REMAINING SENSITIVITIES: US+TERRITORIES, NULL PAX IMPUTE, MULTI-OD ITIN, METRO-OD
# ==============================================================================
print("=== 1. EXTRA HYGIENE SENSITIVITY CHECKS ===")
# (a) US + Territories Q2 check
terr_q2 = con.execute("""
    WITH ap AS (
        SELECT IATA_CODE, TYPE, ISO_COUNTRY, CASE WHEN TYPE='large_airport' THEN 10000.0 ELSE 5000.0 END AS fee
        FROM airports_raw
        WHERE ISO_COUNTRY IN ('US','PR','VI','GU','MP','AS') AND TYPE IN ('medium_airport','large_airport')
          AND IATA_CODE IS NOT NULL AND TRIM(IATA_CODE) != ''
    ),
    fl AS (
        SELECT LEAST(f.ORIGIN, f.DESTINATION) || '-' || GREATEST(f.ORIGIN, f.DESTINATION) AS route,
               o.ISO_COUNTRY || '-' || d.ISO_COUNTRY AS cpair,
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
        SELECT LEAST(ORIGIN, DESTINATION) || '-' || GREATEST(ORIGIN, DESTINATION) AS route,
               SUM(pax) AS sum_pax,
               SUM(pax * fare) / SUM(pax) AS wt_fare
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
    FROM fl f JOIN tk t USING (route)
    WHERE t.sum_pax >= 100
    ORDER BY prof_m DESC LIMIT 5
""").fetchdf()
print("Top 5 US-Territory routes by Q1 profit (tk_pax>=100):")
print(terr_q2.to_string(index=False))

# (b) Tickets sensitivity: imputing PASSENGERS=1 for 934 NULL pax rows & excluding 157 multi-OD ITIN_IDs
tk_sens = con.execute("""
    WITH ap AS (
        SELECT IATA_CODE FROM airports_raw
        WHERE ISO_COUNTRY = 'US' AND TYPE IN ('medium_airport','large_airport')
          AND IATA_CODE IS NOT NULL AND TRIM(IATA_CODE) != ''
    ),
    dedup AS (
        SELECT DISTINCT ITIN_ID, ORIGIN, DESTINATION, REPORTING_CARRIER,
               TRY_CAST(PASSENGERS AS DOUBLE) AS pax,
               TRY_CAST(REPLACE(REPLACE(TRIM(ITIN_FARE), '$', ''), ' ', '') AS DOUBLE) AS fare
        FROM tickets_raw WHERE ROUNDTRIP = '1.0'
    ),
    us_tk AS (
        SELECT d.*, LEAST(d.ORIGIN, d.DESTINATION) || '-' || GREATEST(d.ORIGIN, d.DESTINATION) AS route,
               COUNT(*) OVER (PARTITION BY d.ITIN_ID) AS itin_cnt
        FROM dedup d JOIN ap o ON d.ORIGIN = o.IATA_CODE JOIN ap dst ON d.DESTINATION = dst.IATA_CODE
        WHERE d.fare IS NOT NULL AND d.fare >= 0 AND d.fare <= 5000
    )
    SELECT route,
           ROUND(SUM(pax * fare) FILTER (WHERE pax IS NOT NULL) / SUM(pax) FILTER (WHERE pax IS NOT NULL), 2) AS fare_prim,
           ROUND(SUM(COALESCE(pax, 1.0) * fare) / SUM(COALESCE(pax, 1.0)), 2) AS fare_imp1,
           ROUND(SUM(pax * fare) FILTER (WHERE pax IS NOT NULL AND itin_cnt = 1) / SUM(pax) FILTER (WHERE pax IS NOT NULL AND itin_cnt = 1), 2) AS fare_no_multiod
    FROM us_tk
    WHERE route IN ('CLT-PHL', 'ATL-RDU', 'PHX-SAN', 'CLT-TPA', 'DTW-MSP', 'ATL-CLT', 'DCA-ORD', 'JFK-LAX')
    GROUP BY 1 ORDER BY 1
""").fetchdf()
print("\nTicket hygiene sensitivity (null pax imputed=1; multi-OD ITIN_ID excluded):")
print(tk_sens.to_string(index=False))

# (c) Metro-level O&D share sensitivity (what if O&D market is aggregated by metro_pair?)
metro_od = m.groupby("metro_pair")["tk_rt_equiv_pax"].sum().rename("metro_tk_rt_eq")
m = m.merge(metro_od, on="metro_pair", how="left")
SYS_SAMPLE_RATE = 3589402.0 / 237653456.0
m["req_metro_od_share"] = m["ac_qtr_pax_smooth"] / (m["metro_tk_rt_eq"] / SYS_SAMPLE_RATE)

base_screen = (
    (m["legs_ab"] > 0) & (m["legs_ba"] > 0) & (m["active_months"] == 3) &
    (m["rt_equiv_half"] >= 250.0) & (m["tk_pax_prim"] >= 100.0) &
    (m["otp_rate"] >= 0.781) & (m["cancel_rate"] < 0.030) & (m["prof_per_rt_prim"] > 0)
)
viab_metro = base_screen & (m["req_metro_od_share"] <= 0.50) & (m["mainline_share"] >= 0.50)

def top_unique_metro(df, sort_col, k=8):
    seen = set()
    rows = []
    for _, r in df.sort_values(sort_col, ascending=False).iterrows():
        if r["metro_pair"] not in seen:
            seen.add(r["metro_pair"])
            rows.append(r)
            if len(rows) == k:
                break
    return pd.DataFrame(rows)

metro_t8 = top_unique_metro(m[viab_metro], "ac_qtr_prof_smooth", 8)
print("\nMetro-level O&D screen (<=50% of combined metro O&D) Top 8:")
print(metro_t8[["route", "req_od_share_smooth", "req_metro_od_share", "ac_qtr_prof_smooth", "prof_per_rt_prim", "otp_rate", "cancel_rate"]].assign(
    req_od_share_smooth=lambda d: (d["req_od_share_smooth"]*100).round(1),
    req_metro_od_share=lambda d: (d["req_metro_od_share"]*100).round(1),
    ac_qtr_prof_smooth=lambda d: (d["ac_qtr_prof_smooth"]/1e6).round(2),
    prof_per_rt_prim=lambda d: d["prof_per_rt_prim"].round(0),
    otp_rate=lambda d: (d["otp_rate"]*100).round(1),
    cancel_rate=lambda d: (d["cancel_rate"]*100).round(2)
).to_string(index=False))

# ==============================================================================
# 2. Q1 MONTHLY ROUTE-LEVEL NOISE FOR THE 5 RECOMMENDED ROUTES (FOR REVERSAL TRIGGERS!)
# ==============================================================================
REC5 = ["CLT-PHL", "ATL-RDU", "PHX-SAN", "CLT-TPA", "DTW-MSP"]
rec_ph = ",".join(f"'{r}'" for r in REC5)
print("\n=== 2. MONTHLY STABILITY & NOISE YARDSTICK FOR RECOMMENDED 5 ROUTES ===")
monthly_rec = con.execute(f"""
    WITH ap AS (
        SELECT IATA_CODE, CASE WHEN TYPE='large_airport' THEN 10000.0 ELSE 5000.0 END AS fee
        FROM airports_raw
        WHERE ISO_COUNTRY = 'US' AND TYPE IN ('medium_airport','large_airport')
          AND IATA_CODE IS NOT NULL AND TRIM(IATA_CODE) != ''
    ),
    fl AS (
        SELECT
            EXTRACT(MONTH FROM TRY_STRPTIME(f.FL_DATE, '%Y-%m-%d')::DATE) AS mo,
            LEAST(f.ORIGIN, f.DESTINATION) || '-' || GREATEST(f.ORIGIN, f.DESTINATION) AS route,
            TRY_CAST(f.CANCELLED AS DOUBLE) AS canc,
            TRY_CAST(f.DEP_DELAY AS DOUBLE) AS dep_d,
            TRY_CAST(f.ARR_DELAY AS DOUBLE) AS arr_d,
            TRY_CAST(f.DISTANCE AS DOUBLE) AS dist,
            d.fee AS fee
        FROM flights_raw f
        JOIN ap o ON f.ORIGIN = o.IATA_CODE
        JOIN ap d ON f.DESTINATION = d.IATA_CODE
        WHERE regexp_matches(f.FL_DATE, '^[0-9]{{4}}-[0-9]{{2}}-[0-9]{{2}}$')
          AND LEAST(f.ORIGIN, f.DESTINATION) || '-' || GREATEST(f.ORIGIN, f.DESTINATION) IN ({rec_ph})
    )
    SELECT
        route, mo,
        COUNT(*) FILTER (WHERE canc = 0) / 2.0 AS rts,
        ROUND(100.0 * AVG(canc), 2) AS cancel_pct,
        ROUND(100.0 * AVG(CASE WHEN dep_d <= 15 AND arr_d IS NOT NULL AND arr_d <= 15 THEN 1.0 ELSE 0.0 END) FILTER (WHERE canc = 0), 1) AS otp_pct,
        ROUND(2.0 * AVG(75.0 * GREATEST(COALESCE(dep_d,0)-15, 0) + 75.0 * GREATEST(COALESCE(arr_d,0)-15, 0)) FILTER (WHERE canc = 0), 0) AS delay_cost_per_rt,
        ROUND(2.0 * AVG(9.18 * dist + fee + 75.0 * GREATEST(COALESCE(dep_d,0)-15, 0) + 75.0 * GREATEST(COALESCE(arr_d,0)-15, 0)) FILTER (WHERE canc = 0), 0) AS total_cost_per_rt
    FROM fl
    GROUP BY 1, 2
    ORDER BY 1, 2
""").fetchdf()
print(monthly_rec.to_string(index=False))

# Summarize monthly swing (max - min and half-range across Jan/Feb/Mar) per route
print("\nMonthly swing summary (Jan/Feb/Mar):")
swings = monthly_rec.groupby("route").agg(
    otp_min=("otp_pct", "min"), otp_max=("otp_pct", "max"),
    canc_min=("cancel_pct", "min"), canc_max=("cancel_pct", "max"),
    del_cost_min=("delay_cost_per_rt", "min"), del_cost_max=("delay_cost_per_rt", "max"),
    cost_rt_min=("total_cost_per_rt", "min"), cost_rt_max=("total_cost_per_rt", "max")
)
swings["otp_swing_pp"] = (swings["otp_max"] - swings["otp_min"]).round(1)
swings["canc_swing_pp"] = (swings["canc_max"] - swings["canc_min"]).round(2)
swings["del_cost_swing"] = (swings["del_cost_max"] - swings["del_cost_min"]).round(0)
print(swings.to_string())

# ==============================================================================
# 3. Q4 BREAKEVEN & STRESS-TEST MATRIX FOR THE 5 RECOMMENDED ROUTES
# ==============================================================================
print("\n=== 3. Q4 BREAKEVEN & STRESS-TEST MATRIX (RECOMMENDED 5 ROUTES) ===")
rec_df = m[m["route"].isin(REC5)].set_index("route").loc[REC5].reset_index()

q4_rows = []
stress_rows = []
for _, r in rec_df.iterrows():
    cost_rt = r["cost_per_rt"]
    cost_rt_ex_depr = cost_rt - r["depr_cost_per_rt"]
    fare = r["fare_prim"]
    occ = r["avg_occ"]
    ac_rt = r["ac_rt_qtr_smooth"]
    prof_rt = r["prof_per_rt_prim"]
    be_std = 90_000_000.0 / prof_rt
    be_yrs_std = be_std / (4.0 * ac_rt)
    be_shrunk = 90_000_000.0 / r["prof_per_rt_shrunk_prim"]
    be_yrs_shrunk = be_shrunk / (4.0 * ac_rt)
    be_ex_depr = 90_000_000.0 / r["prof_per_rt_ex_depr"]
    be_yrs_ex_depr = be_ex_depr / (4.0 * ac_rt)
    be_comm = 90_000_000.0 / r["prof_per_rt_comm"]
    be_yrs_comm = be_comm / (4.0 * ac_rt)

    # Zero-profit breakeven fare (at 65% occupancy) and zero-profit load factor (at Q1 fare)
    # 200 * 0.65 * (F_zero + 35) = cost_rt  => F_zero = cost_rt / 130 - 35
    f_zero = cost_rt / 130.0 - 35.0
    # 10-year payback threshold fare (need $9M/yr = $2.25M/qtr => profit/RT = 2,250,000 / ac_rt)
    req_prof_10yr = 2_250_000.0 / ac_rt
    f_10yr = (cost_rt + req_prof_10yr) / 130.0 - 35.0
    # 7-year payback threshold fare (need $12.86M/yr = $3.214M/qtr)
    req_prof_7yr = (90_000_000.0 / 28.0) / ac_rt
    f_7yr = (cost_rt + req_prof_7yr) / 130.0 - 35.0
    # Zero-profit load factor at Q1 fare: 200 * LF_zero * (fare + 35) = cost_rt
    lf_zero = cost_rt / (200.0 * (fare + 35.0))
    # 7-year payback load factor at Q1 fare
    lf_7yr = (cost_rt + req_prof_7yr) / (200.0 * (fare + 35.0))
    # 10-year payback load factor at Q1 fare
    lf_10yr = (cost_rt + req_prof_10yr) / (200.0 * (fare + 35.0))

    q4_rows.append({
        "route": r["route"],
        "cities": f"{r['city_a']} – {r['city_b']}",
        "dist_mi": round(r["avg_dist_oneway"], 0),
        "air_min": round(r["avg_air_time"], 0),
        "q1_rts": round(r["rt_equiv_half"], 1),
        "tk_pax": int(r["tk_pax_prim"]),
        "fare_prim": round(fare, 2),
        "avg_occ_pct": round(occ * 100, 1),
        "rev_per_rt": round(r["rev_per_rt_prim"], 0),
        "cost_per_rt": round(cost_rt, 0),
        "fuel_per_rt": round(r["fuel_cost_per_rt"], 0),
        "depr_per_rt": round(r["depr_cost_per_rt"], 0),
        "airport_per_rt": round(r["airport_cost_per_rt"], 0),
        "delay_per_rt": round(r["delay_cost_per_rt"], 0),
        "prof_per_rt": round(prof_rt, 0),
        "ci95_prof_rt": round(r["ci95_prof_per_rt"], 0),
        "be_rts_std": int(math.ceil(be_std)),
        "be_rts_exact": round(be_std, 1),
        "ac_rt_qtr": round(ac_rt, 1),
        "be_yrs_std": round(be_yrs_std, 2),
        "be_rts_shrunk": int(math.ceil(be_shrunk)),
        "be_yrs_shrunk": round(be_yrs_shrunk, 2),
        "be_rts_ex_depr": int(math.ceil(be_ex_depr)),
        "be_yrs_ex_depr": round(be_yrs_ex_depr, 2),
        "be_rts_comm": int(math.ceil(be_comm)),
        "be_yrs_comm": round(be_yrs_comm, 2),
        "otp_pct": round(r["otp_rate"] * 100, 1),
        "cancel_pct": round(r["cancel_rate"] * 100, 2),
        "od_share_pct": round(r["req_od_share_smooth"] * 100, 1),
        "f_zero": round(f_zero, 0),
        "f_10yr": round(f_10yr, 0),
        "f_7yr": round(f_7yr, 0),
        "fare_drop_to_7yr_pct": round(100.0 * (f_7yr - fare) / fare, 1),
        "fare_drop_to_10yr_pct": round(100.0 * (f_10yr - fare) / fare, 1),
        "lf_zero_pct": round(lf_zero * 100, 1),
        "lf_10yr_pct": round(lf_10yr * 100, 1),
        "lf_7yr_pct": round(lf_7yr * 100, 1),
        "carrier_mix": r["carrier_mix"],
    })

    # Stress scenarios: (fare_mult, lf)
    for label, fm, lf in [
        ("Base (0% fare, 65% LF)", 1.00, 0.65),
        ("Mild Compression (-10% fare, 65% LF)", 0.90, 0.65),
        ("Moderate Compression (-20% fare, 65% LF)", 0.80, 0.65),
        ("Low Load Factor (0% fare, 55% LF)", 1.00, 0.55),
        ("Combined Downside (-15% fare, 55% LF)", 0.85, 0.55),
        ("Upside (0% fare, 75% LF)", 1.00, 0.75),
    ]:
        p_rt = 200.0 * lf * (fare * fm + 35.0) - cost_rt
        be_r = (90_000_000.0 / p_rt) if p_rt > 0 else float("inf")
        be_y = (be_r / (4.0 * ac_rt)) if p_rt > 0 else float("inf")
        stress_rows.append({
            "route": r["route"], "scenario": label,
            "prof_per_rt": round(p_rt, 0),
            "be_rts": int(math.ceil(be_r)) if math.isfinite(be_r) else None,
            "be_yrs": round(be_y, 2) if math.isfinite(be_y) else None,
        })

q4_df = pd.DataFrame(q4_rows)
stress_df = pd.DataFrame(stress_rows)
print(q4_df[["route", "fare_prim", "prof_per_rt", "be_rts_std", "be_yrs_std", "be_rts_shrunk", "be_rts_ex_depr", "be_rts_comm", "f_zero", "f_7yr", "f_10yr", "fare_drop_to_7yr_pct", "lf_zero_pct", "lf_7yr_pct"]].to_string(index=False))

print("\nStress-test breakeven (years | RTs):")
piv_y = stress_df.pivot(index="route", columns="scenario", values="be_yrs").loc[REC5]
piv_r = stress_df.pivot(index="route", columns="scenario", values="be_rts").loc[REC5]
print("Calendar Years to Breakeven:")
print(piv_y.to_string())
print("\nRound-Trip Flights to Breakeven:")
print(piv_r.to_string())

# ==============================================================================
# 4. EXPORT CLEAN STRUCTURED JSON & CSV TABLES FOR BRIEF & --CLAIMS AUDIT
# ==============================================================================
q1_top10 = m.sort_values("rt_equiv_half", ascending=False).head(10).copy()
q2_top10 = m[m["tk_pax_prim"] >= 100].sort_values("tot_prof_prim", ascending=False).head(10).copy()
q2_thin4 = m[(m["tk_pax_prim"] < 100) & (m["tot_prof_prim"] > q2_top10["tot_prof_prim"].min())].sort_values("tot_prof_prim", ascending=False).copy()

def clean_records(df, cols):
    out = []
    for _, row in df[cols].iterrows():
        d = {}
        for c in cols:
            v = row[c]
            if pd.isna(v):
                d[c] = None
            elif isinstance(v, (np.integer, int)):
                d[c] = int(v)
            elif isinstance(v, (np.floating, float)):
                d[c] = round(float(v), 4)
            else:
                d[c] = str(v)
        out.append(d)
    return out

q1_cols = ["route", "city_a", "city_b", "airport_pair_type", "legs_ab", "legs_ba", "rt_equiv_half", "rt_pairs_min",
           "avg_dist_oneway", "n_carriers", "otp_rate", "cancel_rate", "fare_prim", "prof_per_rt_prim", "tot_prof_prim"]
q2_cols = ["route", "city_a", "city_b", "airport_pair_type", "rt_equiv_half", "rt_pairs_min", "avg_dist_oneway",
           "tk_pax_prim", "tk_to_fl_pct", "fare_prim", "fare_se_cluster", "avg_occ",
           "tk_rev_prim", "total_bag_rev", "tot_rev_prim",
           "total_fuel_maint_cost", "total_depr_ins_cost", "total_airport_cost", "total_delay_cost", "total_cost",
           "tot_prof_prim", "prof_per_rt_prim", "margin_pct_prim", "otp_rate", "cancel_rate", "n_carriers", "carrier_mix"]

# Fleet portfolio totals for the 5 recommended routes
port_qtr_prof_std = float(rec_df["ac_qtr_prof_smooth"].sum())
port_ann_prof_std = 4.0 * port_qtr_prof_std
port_capex = 5 * 90_000_000.0
port_payback_yrs = port_capex / port_ann_prof_std
port_qtr_prof_ex_depr = float(rec_df["ac_qtr_prof_smooth_ex_depr"].sum())
port_payback_yrs_ex_depr = port_capex / (4.0 * port_qtr_prof_ex_depr)

# System-wide summary stats
sys_summary = {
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
    "us_network_cancel_pct": round(100.0 * 50534 / 1878091, 2),
    "eligible_routes_final": 147,
    "portfolio_capex_m": 450.0,
    "portfolio_qtr_prof_m": round(port_qtr_prof_std / 1e6, 2),
    "portfolio_ann_prof_m": round(port_ann_prof_std / 1e6, 2),
    "portfolio_payback_yrs": round(port_payback_yrs, 2),
    "portfolio_payback_yrs_ex_depr": round(port_payback_yrs_ex_depr, 2),
    "portfolio_avg_be_rts": round(float(q4_df["be_rts_std"].mean()), 0),
    "portfolio_avg_otp_pct": round(float(rec_df["otp_rate"].mean() * 100), 1),
}

export = {
    "system_summary": sys_summary,
    "q1_top10_busiest": clean_records(q1_top10, q1_cols),
    "q2_top10_profitable": clean_records(q2_top10, q2_cols),
    "q2_excluded_thin_artifacts": clean_records(q2_thin4, q2_cols),
    "q3_q4_recommended_5": q4_rows,
    "q4_stress_matrix": stress_rows,
    "monthly_rec_stability": monthly_rec.to_dict(orient="records"),
}
(SCRATCH / "11_final_results.json").write_text(json.dumps(export, indent=2))
q1_top10[q1_cols].to_csv(SCRATCH / "11_q1_top10_busiest.csv", index=False)
q2_top10[q2_cols].to_csv(SCRATCH / "11_q2_top10_profitable.csv", index=False)
q4_df.to_csv(SCRATCH / "11_q3_q4_recommended5.csv", index=False)
stress_df.to_csv(SCRATCH / "11_q4_stress_matrix.csv", index=False)

print("\n=== 4. PORTFOLIO SUMMARY (5 AIRPLANES = $450M UPFRONT CAPEX) ===")
print(json.dumps(sys_summary, indent=2))
print("\n=== Q2 TOP 10 COMPLETE COMPONENT SUMMARY ($M) ===")
for idx, r in enumerate(export["q2_top10_profitable"], 1):
    print(f"#{idx:2d} {r['route']:7s} | RTs={r['rt_equiv_half']:6.1f} | Fare=${r['fare_prim']:5.1f} (pax={int(r['tk_pax_prim']):4d}) | "
          f"Rev=${r['tot_rev_prim']/1e6:6.2f}M (Tk=${r['tk_rev_prim']/1e6:6.2f}M, Bag=${r['total_bag_rev']/1e6:5.2f}M) | "
          f"Cost=${r['total_cost']/1e6:6.2f}M (Fuel=${r['total_fuel_maint_cost']/1e6:5.2f}M, Depr=${r['total_depr_ins_cost']/1e6:4.2f}M, AP=${r['total_airport_cost']/1e6:5.2f}M, Del=${r['total_delay_cost']/1e6:4.2f}M) | "
          f"Prof=${r['tot_prof_prim']/1e6:5.2f}M (${r['prof_per_rt_prim']:,.0f}/RT, {r['margin_pct_prim']:.1f}%)")
