#!/usr/bin/env python3
"""Build self-contained executive brief.html programmatically from canonical scratch outputs."""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

import pandas as pd

RUN_DIR = Path(".")
SCRATCH = RUN_DIR / "scratch"
TEMPLATE = Path("../../.agents/skills/analyse/assets/brief_template.html")
OUT_HTML = RUN_DIR / "brief.html"

DATA = json.loads((SCRATCH / "15_canonical_results.json").read_text(encoding="utf-8"))
MASTER = pd.read_csv(SCRATCH / "15_master_canonical.csv")
S = DATA["summary"]


def extract_template_style() -> str:
    raw = TEMPLATE.read_text(encoding="utf-8")
    m = re.search(r"<style>.*?</style>", raw, flags=re.S | re.I)
    if not m:
        raise RuntimeError("Could not extract <style> from brief_template.html")
    return m.group(0)


def load_svg(filename: str) -> str:
    svg = (SCRATCH / "charts" / filename).read_text(encoding="utf-8").strip()
    svg = re.sub(r"^<\?xml[^>]*\?>\s*", "", svg)
    return svg


def esc(text: str) -> str:
    return html.escape(str(text), quote=True)


def fmt_route(r: str) -> str:
    return r.replace("-", "&ndash;")


def fmt_int(x: float | int) -> str:
    return f"{int(round(float(x))):,}"


def fmt_rt(x: float) -> str:
    if abs(x - round(x)) < 1e-6:
        return f"{int(round(x)):,}"
    return f"{x:,.1f}"


def fmt_m(x: float) -> str:
    val = x / 1e6
    if val < 0:
        return f"&minus;${abs(val):,.2f}M"
    return f"${val:,.2f}M"


def fmt_d(x: float, decimals: int = 0) -> str:
    if x < 0:
        return f"&minus;${abs(x):,.{decimals}f}"
    return f"${x:,.{decimals}f}"


def build_q1_table() -> str:
    rows = []
    q1_list = DATA["q1_top10_busiest"]
    for idx, r in enumerate(q1_list, 1):
        is_pick = r["route"] == "HNL-OGG"
        tr_cls = ' class="pick"' if is_pick else ""
        prof_str = (
            f'<span class="down">{fmt_m(r["tot_prof_prim"])}</span>'
            if r["tot_prof_prim"] < 0
            else f'<b>{fmt_m(r["tot_prof_prim"])}</b>'
        )
        otp_pct = r["otp_rate"] * 100.0
        otp_str = (
            f'<span class="down">{otp_pct:.1f}%</span>'
            if otp_pct < 75.0
            else (f'<span class="up">{otp_pct:.1f}%</span>' if otp_pct >= 85.0 else f"{otp_pct:.1f}%")
        )
        badge = ' <span class="sub">(Launch pick)</span>' if is_pick else (
            ' <span class="sub">(Q2 #3)</span>' if r["route"] == "JFK-LAX" else ""
        )
        rows.append(
            f"<tr{tr_cls}>"
            f'<td><b>{idx}. {fmt_route(r["route"])}</b>{badge}'
            f'<div class="sub">{esc(r["city_a"])}&ndash;{esc(r["city_b"])} &middot; {int(r["avg_dist_oneway"]):,} mi &middot; {r["n_carriers"]} {"carrier" if r["n_carriers"]==1 else "carriers"}</div></td>'
            f'<td class="nw">{esc(r["airport_pair_type"].replace("-", "–"))}</td>'
            f'<td class="r nw"><b>{fmt_rt(r["rt_equiv_half"])}</b><div class="sub">min {fmt_int(r["rt_pairs_min"])}</div></td>'
            f'<td class="r nw">{fmt_d(r["fare_prim"], 0)}</td>'
            f'<td class="r nw">{prof_str}<div class="sub">{fmt_d(r["prof_rt_obs_prim"], 0)}/RT</div></td>'
            f'<td class="r nw">{otp_str}<div class="sub">{r["cancel_rate"]*100:.2f}% canc.</div></td>'
            f"</tr>"
        )
    avg_rts = sum(r["rt_equiv_half"] for r in q1_list) / len(q1_list)
    avg_fare = sum(r["fare_prim"] for r in q1_list) / len(q1_list)
    avg_prof = sum(r["tot_prof_prim"] for r in q1_list) / len(q1_list)
    avg_canc = sum(r["cancel_rate"] * 100.0 for r in q1_list) / len(q1_list)
    avg_line = (
        '<tr class="total">'
        '<td colspan="2">Top 10 Busiest Unweighted Average</td>'
        f'<td class="r nw">{avg_rts:,.1f}<div class="sub">avg RTs</div></td>'
        f'<td class="r nw">{fmt_d(avg_fare, 0)}<div class="sub">avg fare</div></td>'
        f'<td class="r nw">{fmt_m(avg_prof)}<div class="sub">{fmt_d(S["q1_top10_avg_prof_rt"], 0)}/RT</div></td>'
        f'<td class="r nw">{S["q1_top10_avg_otp_pct"]:.1f}%<div class="sub">{avg_canc:.2f}% canc.</div></td>'
        "</tr>"
    )
    return (
        '<table class="bridge compact striped">'
        "<thead><tr>"
        '<th>Route &amp; Market</th><th>Pair</th>'
        '<th class="r">Completed RTs</th><th class="r">Avg Fare</th>'
        '<th class="r">Q1 Profit</th><th class="r">On-Time</th>'
        "</tr></thead>"
        f"<tbody>{''.join(rows)}{avg_line}</tbody>"
        "</table>"
    )


def build_q2_table() -> str:
    rows = []
    q2 = DATA["q2_top10_profitable"]
    for idx, r in enumerate(q2, 1):
        mile_tot = r["total_fuel_maint_cost"] + r["total_depr_ins_cost"]
        air_del = r["total_airport_cost"] + r["total_delay_cost"]
        rows.append(
            "<tr>"
            f'<td><b>{idx}. {fmt_route(r["route"])}</b>'
            f'<div class="sub">{esc(r["city_a"])}&ndash;{esc(r["city_b"])}<br>n={fmt_int(r["tk_pax_prim"])} &middot; {r["otp_rate"]*100:.1f}% OTP</div></td>'
            f'<td class="r nw"><b>{fmt_rt(r["rt_equiv_half"])}</b><div class="sub">{int(r["avg_dist_oneway"]):,} mi &middot; {esc(r["airport_pair_type"].replace("-", "–"))}<br>{r["avg_occ"]*100:.1f}% occ.</div></td>'
            f'<td class="r nw"><b>{fmt_m(r["tot_rev_prim"])}</b><div class="sub">{fmt_m(r["tk_rev_prim"])} tkt ({fmt_d(r["fare_prim"], 0)})<br>{fmt_m(r["total_bag_rev"])} bag</div></td>'
            f'<td class="r nw">{fmt_m(mile_tot)}<div class="sub">{fmt_m(r["total_fuel_maint_cost"])} fuel<br>{fmt_m(r["total_depr_ins_cost"])} depr.</div></td>'
            f'<td class="r nw">{fmt_m(air_del)}<div class="sub">{fmt_m(r["total_airport_cost"])} air<br>{fmt_m(r["total_delay_cost"])} del.</div></td>'
            f'<td class="r nw"><b>{fmt_m(r["total_cost"])}</b></td>'
            f'<td class="r nw"><b>{fmt_m(r["tot_prof_prim"])}</b><div class="sub">{fmt_d(r["prof_rt_obs_prim"], 0)}/RT<br>{r["margin_pct_prim"]:.1f}% mgn</div></td>'
            "</tr>"
        )
    tot_rts = sum(r["rt_equiv_half"] for r in q2)
    tot_tk = sum(r["tk_rev_prim"] for r in q2)
    tot_bag = sum(r["total_bag_rev"] for r in q2)
    tot_rev = sum(r["tot_rev_prim"] for r in q2)
    tot_fm = sum(r["total_fuel_maint_cost"] for r in q2)
    tot_dep = sum(r["total_depr_ins_cost"] for r in q2)
    tot_air = sum(r["total_airport_cost"] for r in q2)
    tot_del = sum(r["total_delay_cost"] for r in q2)
    tot_cost = sum(r["total_cost"] for r in q2)
    tot_prof = sum(r["tot_prof_prim"] for r in q2)
    tot_margin = tot_prof / tot_rev * 100.0
    total_row = (
        '<tr class="total">'
        f'<td>Top 10 Total / Avg<div class="sub">{S["q2_top10_avg_otp_pct"]:.1f}% avg OTP</div></td>'
        f'<td class="r nw">{fmt_rt(tot_rts)}</td>'
        f'<td class="r nw">{fmt_m(tot_rev)}<div class="sub">{fmt_m(tot_tk)} tkt<br>{fmt_m(tot_bag)} bag</div></td>'
        f'<td class="r nw">{fmt_m(tot_fm + tot_dep)}<div class="sub">{fmt_m(tot_fm)} fuel<br>{fmt_m(tot_dep)} depr.</div></td>'
        f'<td class="r nw">{fmt_m(tot_air + tot_del)}<div class="sub">{fmt_m(tot_air)} air<br>{fmt_m(tot_del)} del.</div></td>'
        f'<td class="r nw">{fmt_m(tot_cost)}</td>'
        f'<td class="r nw">{fmt_m(tot_prof)}<div class="sub">route avg {fmt_d(S["q2_top10_avg_prof_rt"], 0)}/RT<br>{tot_margin:.1f}% mgn</div></td>'
        "</tr>"
    )
    return (
        '<table class="bridge tight striped">'
        "<thead><tr>"
        '<th>Route &amp; Sample</th><th class="r">RTs &amp; Dist</th>'
        '<th class="r">Total Rev (Tkt + Bag)</th><th class="r">Mileage (Fuel + Depr)</th>'
        '<th class="r">Airport + Delay</th><th class="r">Total Cost</th>'
        '<th class="r">Q1 Profit</th>'
        "</tr></thead>"
        f"<tbody>{''.join(rows)}{total_row}</tbody>"
        "</table>"
    )


def build_q3_rec_table() -> str:
    rows = []
    rec5 = DATA["q3_q4_recommended_5"]
    roles = {
        "PHX-SAN": "Firm #1 &middot; Duopoly",
        "HNL-KOA": "Firm #2 &middot; P2P Monopoly",
        "SMF-SNA": "Firm #3 &middot; P2P Monopoly&dagger;",
        "HNL-OGG": "Firm #4 &middot; P2P Monopoly",
        "MCI-PHX": "Close Call #5 &middot; Duopoly",
    }
    for r in rec5:
        is_close = r["route"] == "MCI-PHX"
        tr_cls = "" if is_close else ' class="pick"'
        fare_note = (
            f'pooled {fmt_d(r["fare_prim"], 2)}<br>&plusmn;{fmt_d(r["fare_ci95_bucket"], 2)} CI'
            if abs(r["fare_prim"] - r["fare_chall"]) > 0.05
            else f'&plusmn;{fmt_d(r["fare_ci95_bucket"], 2)} (95% CI)'
        )
        mix_short = esc(r["carrier_mix"].replace(",", ", "))
        rows.append(
            f"<tr{tr_cls}>"
            f'<td><b>{fmt_route(r["route"])}</b>'
            f'<div class="sub">{esc(r["cities"])} &middot; {roles[r["route"]]}<br>{mix_short} &middot; {int(r["dist_mi"]):,} mi ({esc(r["airport_pair_type"].replace("-", "–"))})</div></td>'
            f'<td class="r nw"><b>{r["ac_rt_nls"]:.1f}</b><div class="sub">{fmt_int(r["q1_rts"])} mkt</div></td>'
            f'<td class="r nw"><b>{r["od_230_pct"]:.1f}%</b><div class="sub">{r["od_149_pct"]:.1f}% @1.49%</div></td>'
            f'<td class="r nw"><b>{fmt_d(r["fare_chall"], 2)}</b><div class="sub">{fare_note}</div></td>'
            f'<td class="r nw"><b>${r["qtr_prof_m"]:.2f}M</b><div class="sub">&plusmn;${r["ci95_qtr_prof_m"]:.2f}M</div></td>'
            f'<td class="r nw">{r["otp_pct"]:.1f}%<div class="sub">{r["cancel_pct"]:.2f}% canc.</div></td>'
            f'<td class="r nw"><b>{r["survival_11"]}/11</b></td>'
            "</tr>"
        )
    tot_ac_rts = sum(r["ac_rt_nls"] for r in rec5)
    total_row = (
        '<tr class="total">'
        f'<td>5-Aircraft Portfolio ($450M Capital)<div class="sub">Avg profit {fmt_d(S["portfolio_avg_prof_rt_65"], 0)}/RT</div></td>'
        f'<td class="r nw">{tot_ac_rts:,.1f}<div class="sub">RTs/qtr</div></td>'
        '<td class="r nw">23%&ndash;46%<div class="sub">all &le;50%</div></td>'
        '<td class="r nw">$188&ndash;$429<div class="sub">route range</div></td>'
        f'<td class="r nw"><b>${S["portfolio_qtr_prof_m"]:.2f}M</b><div class="sub">${S["portfolio_ann_prof_m"]:.2f}M/yr</div></td>'
        f'<td class="r nw">{S["portfolio_avg_otp_pct"]:.1f}%<div class="sub">{S["portfolio_avg_cancel_pct"]:.2f}% canc.</div></td>'
        '<td class="r nw">4 firm + 1</td>'
        "</tr>"
    )
    return (
        '<table class="bridge tight striped">'
        "<thead><tr>"
        '<th>Route, Conviction &amp; Incumbent Mix</th><th class="r">1-AC RTs</th>'
        '<th class="r">Local Share<br>(2.30%)</th><th class="r">Challenger Fare</th>'
        '<th class="r">Qtr Profit<br>(65% LF)</th><th class="r">OTP / Canc.</th>'
        '<th class="r">11-Way</th>'
        "</tr></thead>"
        f"<tbody>{''.join(rows)}{total_row}</tbody>"
        "</table>"
    )


def build_q3_contrast_table() -> str:
    specs = [
        ("PHX-SNA", "Paid-fare swap-in (#2 in S5; 26.3% WN $11 awards)"),
        ("OAK-SNA", "Mainline utilization swap-in (#6 base, #5 S5)"),
        ("ATL-TPA", "SNA-excluded & strict-punctuality swap-in (S11, S8)"),
        ("ATL-AUS", "Paid-fare swap-in if SNA excluded (#4 in S5 ex-SNA)"),
        ("HOU-MSY", "Metro-pooled O&D #1 (86.2% airport share; 43.0% metro)"),
        ("ATL-RDU", "Excluded legacy hub: WN $296 vs DL $440; 60.4% O&D"),
        ("ATL-MSP", "Excluded legacy hub: WN $240 loses -$2,561/RT"),
        ("CLT-PHL", "Excluded legacy fortress: AA 94% ($569 vs F9 $100); 76.5% O&D"),
        ("JFK-LAX", "Excluded slot hub & transcon: 81.5 RTs/qtr, 79.8-yr payback"),
    ]
    rows = []
    for rt, reason in specs:
        m = MASTER.loc[MASTER["route"] == rt].iloc[0]
        od_pct = m["od_230_nls"] * 100.0
        qtr_chall_str = (
            f'<span class="down">{fmt_m(m["qtr_chall_nls"])}</span>'
            if m["qtr_chall_nls"] < 0
            else f'<b>{fmt_m(m["qtr_chall_nls"])}</b>'
        )
        od_str = f'<span class="down">{od_pct:.1f}%</span>' if od_pct > 50.0 else f"{od_pct:.1f}%"
        rows.append(
            "<tr>"
            f'<td><b>{fmt_route(rt)}</b><div class="sub">{esc(m["carrier_mix"].replace(",", ", "))}</div></td>'
            f'<td class="r nw">{fmt_d(m["fare_prim"], 0)}</td>'
            f'<td class="r nw">{fmt_d(m["fare_chall"], 0)}<div class="sub">{fmt_d(m["fare_chall_comm"], 0)} paid</div></td>'
            f'<td class="r nw">{fmt_m(m["qtr_pool_nls"])}</td>'
            f'<td class="r nw">{qtr_chall_str}<div class="sub">{fmt_m(m["qtr_chall_comm"])} paid</div></td>'
            f'<td class="r nw">{od_str}</td>'
            f'<td class="r nw">{m["otp_rate"]*100:.1f}%</td>'
            f"<td>{esc(reason)}</td>"
            "</tr>"
        )
    return (
        '<table class="bridge tight striped">'
        "<thead><tr>"
        '<th>Route &amp; Mix</th><th class="r">Pooled Fare</th><th class="r">Challenger Fare</th>'
        '<th class="r">Pooled Qtr</th><th class="r">Challenger Qtr</th>'
        '<th class="r">Local Share</th><th class="r">OTP</th><th>Role / Reason Excluded</th>'
        "</tr></thead>"
        f"<tbody>{''.join(rows)}</tbody>"
        "</table>"
    )


def build_q4_unit_table() -> str:
    rows = []
    rec5 = DATA["q3_q4_recommended_5"]
    for r in rec5:
        is_close = r["route"] == "MCI-PHX"
        tr_cls = "" if is_close else ' class="pick"'
        bag_rev = 200.0 * 0.65 * 35.0
        tkt_rev = r["rev_rt_65"] - bag_rev
        mile_rt = r["fuel_per_rt"] + r["depr_per_rt"]
        air_del_rt = r["airport_per_rt"] + r["delay_per_rt"]
        if r["be_yrs_ha_capped"] is not None:
            be_extra = f'<br>{r["be_yrs_ha_capped"]:.2f}y HA cap &middot; {fmt_int(r["be_rts_obs_occ"])} obs'
        else:
            be_extra = f'<br>{fmt_int(r["be_rts_obs_occ"])} obs occ'
        floor_txt = f'{fmt_d(r["f_10yr"], 0)} ({r["fare_drop_to_10yr_pct"]:.1f}%)'
        floor_span = f'<span class="down">{floor_txt}</span>' if abs(r["fare_drop_to_10yr_pct"]) < 10.0 else floor_txt
        rows.append(
            f"<tr{tr_cls}>"
            f'<td><b>{fmt_route(r["route"])}</b><div class="sub">{int(r["dist_mi"]):,} mi &middot; {r["ac_rt_nls"]:.1f} RTs/qtr</div></td>'
            f'<td class="r nw"><b>{fmt_d(r["rev_rt_65"], 0)}</b><div class="sub">{fmt_d(tkt_rev, 0)} tkt<br>{fmt_d(bag_rev, 0)} bag</div></td>'
            f'<td class="r nw">{fmt_d(mile_rt, 0)}<div class="sub">{fmt_d(r["fuel_per_rt"], 0)} fuel<br>{fmt_d(r["depr_per_rt"], 0)} depr.</div></td>'
            f'<td class="r nw">{fmt_d(air_del_rt, 0)}<div class="sub">{fmt_d(r["airport_per_rt"], 0)} air<br>{fmt_d(r["delay_per_rt"], 0)} del.</div></td>'
            f'<td class="r nw"><b>{fmt_d(r["prof_rt_65"], 0)}</b><div class="sub">&plusmn;{fmt_d(r["ci95_prof_rt_65"], 0)}</div></td>'
            f'<td class="r nw"><b>{fmt_int(r["be_rts_65"])} RTs</b><div class="sub">{r["be_yrs_65"]:.2f} yrs{be_extra}</div></td>'
            f'<td class="r nw">{fmt_int(r["be_rts_ex_depr"])} RTs ({r["be_yrs_ex_depr"]:.2f}y)<div class="sub">{floor_span}<br>{r["lf_10yr_pct"]:.1f}% 10-yr LF</div></td>'
            "</tr>"
        )
    tot_be = sum(r["be_rts_65"] for r in rec5)
    tot_ex = sum(r["be_rts_ex_depr"] for r in rec5)
    total_row = (
        '<tr class="total">'
        '<td colspan="4">5-Aircraft Portfolio ($450M Capital; Demand-Capped Hawaii Upside: 4.91 yrs / 4.99 yrs OGG-only)</td>'
        f'<td class="r nw">{fmt_d(S["portfolio_avg_prof_rt_65"], 0)}<div class="sub">avg/RT</div></td>'
        f'<td class="r nw">{fmt_int(tot_be)} RTs<div class="sub">{S["portfolio_payback_yrs"]:.2f} yrs</div></td>'
        f'<td class="r nw">{fmt_int(tot_ex)} RTs ({S["portfolio_payback_ex_depr_yrs"]:.2f}y)<div class="sub">4 firm &ge;19% buffer</div></td>'
        "</tr>"
    )
    return (
        '<table class="bridge tight striped">'
        "<thead><tr>"
        '<th>Route &amp; Pace</th><th class="r">Rev / RT<br>(Tkt + Bag)</th>'
        '<th class="r">Mileage / RT<br>(Fuel + Depr)</th><th class="r">Air + Delay<br>/ RT</th>'
        '<th class="r">Profit / RT</th><th class="r">Base Breakeven<br>($90M, 65% LF)</th>'
        '<th class="r">Ex-$1.18/mi &amp;<br>10-Yr Floors</th>'
        "</tr></thead>"
        f"<tbody>{''.join(rows)}{total_row}</tbody>"
        "</table>"
    )


def build_q4_stress_table() -> str:
    order = [
        ("Upside (0% fare, 75% LF)", "Upside<br>(75% LF)"),
        ("Base (0% fare, 65% LF)", "Base<br>(65% LF)"),
        ("Mild Compression (-10% fare, 65% LF)", "Mild Fare<br>(&minus;10%)"),
        ("Low Load Factor (0% fare, 55% LF)", "Low LF<br>(55% LF)"),
        ("Moderate Compression (-20% fare, 65% LF)", "Mod. Fare<br>(&minus;20%)"),
        ("Combined Downside (-15% fare, 55% LF)", "Combined<br>(&minus;15%, 55%)"),
    ]
    lookup = {(x["route"], x["scenario"]): x for x in DATA["q4_stress_matrix"]}
    rows = []
    for r in DATA["q3_q4_recommended_5"]:
        rt = r["route"]
        is_close = rt == "MCI-PHX"
        tr_cls = "" if is_close else ' class="pick"'
        cells = [f'<td class="nw"><b>{fmt_route(rt)}</b></td>']
        for sc_key, _ in order:
            x = lookup[(rt, sc_key)]
            yrs = x["be_yrs"]
            rts = x["be_rts"]
            if yrs > 10.0:
                yr_str = f'<span class="down">{yrs:.2f} yrs</span>'
            elif sc_key.startswith("Upside"):
                yr_str = f'<span class="up">{yrs:.2f} yrs</span>'
            else:
                yr_str = f"<b>{yrs:.2f} yrs</b>"
            cells.append(f'<td class="r nw">{yr_str}<div class="sub">{fmt_int(rts)} RTs</div></td>')
        rows.append(f"<tr{tr_cls}>{''.join(cells)}</tr>")
    headers = "".join(f'<th class="r">{label}</th>' for _, label in order)
    return (
        '<table class="bridge tight striped">'
        f"<thead><tr><th>Route</th>{headers}</tr></thead>"
        f"<tbody>{''.join(rows)}</tbody>"
        "</table>"
    )


def build_appendix_a1() -> str:
    thin_rows = []
    for r in DATA["q2_excluded_thin_artifacts"]:
        thin_rows.append(
            "<tr>"
            f'<td class="nw"><b>{fmt_route(r["route"])}</b></td>'
            f'<td>{esc(r["city_a"])} &ndash; {esc(r["city_b"])}</td>'
            f'<td class="r nw">{fmt_int(r["tk_pax_prim"])}</td>'
            f'<td class="r nw">{fmt_d(r["fare_prim"], 0)}</td>'
            f'<td class="r nw">{fmt_rt(r["rt_equiv_half"])}</td>'
            f'<td class="r nw">{fmt_m(r["tot_prof_prim"])}</td>'
            f'<td>{esc(r["carrier_mix"].replace(",", ", "))}</td>'
            "</tr>"
        )
    sens_rows = []
    for s in DATA["q2_sensitivity"]:
        out_s = ", ".join(fmt_route(x) for x in s["out"]) if s["out"] else "None"
        in_s = ", ".join(fmt_route(x) for x in s["in"]) if s["in"] else "None"
        sens_rows.append(
            "<tr>"
            f'<td>{esc(s["spec"])}</td>'
            f'<td class="r nw"><b>{s["overlap"]}/10</b></td>'
            f"<td>{out_s}</td>"
            f"<td>{in_s}</td>"
            "</tr>"
        )
    return (
        '<div class="tbl-title">Excluded thin-sample Charlotte regional hub feeders exceeding Q2 #10 profit ($41.79M)</div>'
        '<table class="bridge compact striped">'
        '<thead><tr><th>Route</th><th>City Pair</th><th class="r">Sampled Pax</th>'
        '<th class="r">Avg Fare</th><th class="r">Q1 RTs</th><th class="r">Unfiltered Profit</th>'
        '<th>Carrier Mix</th></tr></thead>'
        f"<tbody>{''.join(thin_rows)}</tbody></table>"
        '<div class="tbl-title">Q2 Top 10 robustness across seven alternative specifications (evaluated strictly on &ge;100 sampled passengers)</div>'
        '<table class="bridge compact striped">'
        '<thead><tr><th>Specification</th><th class="r">Overlap</th><th>Routes Out</th><th>Routes In</th></tr></thead>'
        f"<tbody>{''.join(sens_rows)}</tbody></table>"
    )


def build_appendix_a2() -> str:
    clean_labels = {
        "S4: Mainline-Only NLS Utilization (n=3,400 tails)": "S4: Mainline-Only Tail Utilization (n=3,400 tails)",
        "S11: Excl SNA (ANCA Settlement-Capped Airport)": "S11: Excl SNA (Local Settlement-Capped Airport)",
    }
    s11_rows = []
    rec_set = {r["route"] for r in DATA["q3_q4_recommended_5"]}
    for item in DATA["q3_sensitivity_11way"]:
        picks_fmt = []
        for rt in item["top5"]:
            label = fmt_route(rt)
            picks_fmt.append(f"<b>{label}</b>" if rt in rec_set else label)
        sc_lbl = clean_labels.get(item["scenario"], item["scenario"])
        s11_rows.append(
            "<tr>"
            f"<td>{esc(sc_lbl)}</td>"
            f"<td>{', '.join(picks_fmt)}</td>"
            "</tr>"
        )
    s5_rows = []
    master_otp = dict(zip(MASTER["route"], MASTER["otp_rate"]))
    master_canc = dict(zip(MASTER["route"], MASTER["cancel_rate"]))
    for idx, item in enumerate(DATA["q3_s5_commercial_top10"], 1):
        tr_cls = ' class="pick"' if item["route"] in rec_set else ""
        otp_exact = master_otp.get(item["route"], item["otp_rate"]) * 100.0
        canc_exact = master_canc.get(item["route"], item["cancel_rate"]) * 100.0
        s5_rows.append(
            f"<tr{tr_cls}>"
            f'<td class="r">{idx}</td>'
            f'<td class="nw"><b>{fmt_route(item["route"])}</b></td>'
            f'<td class="r nw">{fmt_d(item["fare_chall"], 2)}</td>'
            f'<td class="r nw">{fmt_d(item["fare_chall_comm"], 2)}</td>'
            f'<td class="r nw">{fmt_m(item["qtr_chall_nls"])}</td>'
            f'<td class="r nw"><b>{fmt_m(item["qtr_chall_comm"])}</b></td>'
            f'<td class="r nw">{otp_exact:.1f}%</td>'
            f'<td class="r nw">{canc_exact:.2f}%</td>'
            "</tr>"
        )
    return (
        '<div class="tbl-title">Eleven-way launch route sensitivity (recommended five bolded; max two routes per airport)</div>'
        '<table class="bridge compact striped">'
        "<thead><tr><th>Scenario</th><th>Top 5 Ranked Routes</th></tr></thead>"
        f"<tbody>{''.join(s11_rows)}</tbody></table>"
        '<p class="note">Survival across all 11 scenarios: PHX&ndash;SAN (10/11), HNL&ndash;KOA (9/11), SMF&ndash;SNA (7/11), HNL&ndash;OGG (7/11), MCI&ndash;PHX (2/11). Under S5 Commercial Paid Fares excluding SNA, the Top 5 becomes PHX&ndash;SAN, HNL&ndash;KOA, HNL&ndash;OGG, ATL&ndash;AUS, and MCI&ndash;PHX.</p>'
        '<div class="tbl-title">Commercial paid fares sensitivity (S5: $50&ndash;$5,000, excluding $11 loyalty awards) &mdash; Top 10 deep-demand routes</div>'
        '<table class="bridge compact striped">'
        '<thead><tr><th class="r">#</th><th>Route</th><th class="r">All-Fare Chall.</th>'
        '<th class="r">Paid-Fare Chall.</th><th class="r">All-Fare Qtr</th>'
        '<th class="r">Paid-Fare Qtr</th><th class="r">OTP</th><th class="r">Canc.</th></tr></thead>'
        f"<tbody>{''.join(s5_rows)}</tbody></table>"
    )


def build_appendix_a3() -> str:
    util_rows = []
    for u in DATA["util_validation"]:
        util_rows.append(
            "<tr>"
            f'<td class="nw">{esc(u["haul_band"].replace("-", "–"))} mi</td>'
            f'<td class="r nw">{fmt_int(u["n_tails"])}</td>'
            f'<td class="r nw">{u["obs_med_rt"]:.1f}</td>'
            f'<td class="r nw">{u["pred_med_rt"]:.1f}</td>'
            f'<td class="r nw">{u["mae_rt"]:.1f}</td>'
            f'<td class="r nw">{u["err_pct"]:+.2f}%</td>'
            "</tr>"
        )
    by_rt: dict[str, dict[int, dict]] = {}
    for row in DATA["monthly_rec_stability"]:
        by_rt.setdefault(row["route"], {})[row["mo"]] = row
    mo_rows = []
    for r in DATA["q3_q4_recommended_5"]:
        rt = r["route"]
        d = by_rt[rt]
        otps = [d[m]["otp_pct"] for m in (1, 2, 3)]
        swing = max(otps) - min(otps)
        mo_rows.append(
            "<tr>"
            f'<td class="nw"><b>{fmt_route(rt)}</b></td>'
            f'<td class="r nw">{d[1]["otp_pct"]:.1f}%<div class="sub">{d[1]["cancel_pct"]:.2f}% / {fmt_d(d[1]["delay_cost_rt"],0)}</div></td>'
            f'<td class="r nw">{d[2]["otp_pct"]:.1f}%<div class="sub">{d[2]["cancel_pct"]:.2f}% / {fmt_d(d[2]["delay_cost_rt"],0)}</div></td>'
            f'<td class="r nw">{d[3]["otp_pct"]:.1f}%<div class="sub">{d[3]["cancel_pct"]:.2f}% / {fmt_d(d[3]["delay_cost_rt"],0)}</div></td>'
            f'<td class="r nw">{swing:.1f} pp</td>'
            f'<td class="r nw">{r["cancel_max_mo"]:.2f}%</td>'
            f'<td class="r nw">{fmt_d(r["delay_max_mo"], 0)}/RT</td>'
            "</tr>"
        )
    return (
        '<div class="tbl-title">Dedicated aircraft utilization model accuracy across all five distance bands (5,032 active Q1 aircraft tails)</div>'
        '<table class="bridge compact striped">'
        '<thead><tr><th>Distance Band</th><th class="r">Active Tails</th><th class="r">Obs. Median RTs</th>'
        '<th class="r">Pred. Median RTs</th><th class="r">Mean Abs. Error</th><th class="r">Median Error</th></tr></thead>'
        f"<tbody>{''.join(util_rows)}</tbody></table>"
        '<div class="tbl-title">Monthly Q1 2019 operational variation across the five recommended routes (OTP %, cancel %, delay $/RT)</div>'
        '<table class="bridge compact striped">'
        '<thead><tr><th>Route</th><th class="r">Jan 2019</th><th class="r">Feb 2019</th>'
        '<th class="r">Mar 2019</th><th class="r">OTP Swing</th><th class="r">Peak Canc.</th>'
        '<th class="r">Peak Delay</th></tr></thead>'
        f"<tbody>{''.join(mo_rows)}</tbody></table>"
    )


def build_appendix_a4() -> str:
    hyg_rows = [
        ("Airport directory", f'{fmt_int(S["airports_raw"])} raw &rarr; {fmt_int(S["airports_us_med_large_unique"])} unique U.S. medium/large', "Filtering airport type before joining removes the closed Austin duplicate and 40 global code collisions."),
        ("Q1 2019 flights", f'{fmt_int(S["flights_raw"])} raw &rarr; {fmt_int(S["flights_iso_clean"])} clean dates &rarr; {fmt_int(S["flights_us_med_large_noncanc"])} non-canceled U.S. med/large', f'Removes {fmt_int(S["flights_slash_dups_removed"])} corrupted slash-date copies (10x tail) and {fmt_int(S["flights_us_med_large_cancelled"])} canceled legs ({S["us_network_cancel_pct"]:.2f}%).'),
        ("Diverted flights", f'{fmt_int(S["flights_diverted_noncanc"])} non-canceled legs missing arrival delay', "Counted late in on-time rates and $0 arrival penalty; a 180-minute arrival penalty adds &le;$83/RT on Q2 Top 10 (JFK&ndash;LAX $82.24) and &le;$49/RT on Launch 5 (MCI&ndash;PHX $48.91, SMF&ndash;SNA $43.19; &lt;0.3% of profit/RT)."),
        ("Round-trip tickets", f'{fmt_int(S["tickets_raw"])} raw &rarr; {fmt_int(S["tickets_rt_raw"])} round-trip &rarr; {fmt_int(S["tickets_rt_us_med_large"])} deduped U.S. med/large', f'Removes {fmt_int(S["tickets_rt_exact_dups_removed"])} exact duplicates, cleans {fmt_int(S["tickets_currency_parsed_rt"])} currency-formatted strings, excludes {fmt_int(S["tickets_gt5000_excluded_us"])} keypunch fares &gt;$5,000; matches {S["pct_legs_matched_tickets"]:.2f}% of flight legs ({fmt_int(S["routes_matched_tickets"])}/{fmt_int(S["routes_us_med_large"])} routes).'),
        ("U.S. territories boundary", "Checked PR, VI, GU, MP, AS (undirected pairs)", "Busiest territory route MCO&ndash;SJU flew 1,195 RTs (vs. Q1 #10 ATL&ndash;LGA 2,297); most profitable GUM&ndash;HNL earned $15.47M (vs. Q2 #10 MSP&ndash;ORD $41.79M). Zero Top-10 impact."),
    ]
    rows_html = "".join(
        f"<tr><td class=\"nw\"><b>{a}</b></td><td>{b}</td><td>{c}</td></tr>"
        for a, b, c in hyg_rows
    )
    return (
        '<div class="tbl-title">Data hygiene reconciliation, diverted-flight upper bounds, and U.S. territory boundary checks</div>'
        '<table class="bridge compact striped">'
        "<thead><tr><th>Dataset / Check</th><th>Row Reconciliation</th><th>Analytical Impact</th></tr></thead>"
        f"<tbody>{rows_html}</tbody></table>"
    )


def main() -> None:
    style_block = extract_template_style()
    svg_q2 = load_svg("chart_q2_profit.svg")
    svg_q3 = load_svg("chart_q3_tradeoff.svg")
    svg_q4 = load_svg("chart_q4_breakeven.svg")

    html_doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>U.S. Domestic Airline Market Entry — Q1 2019 Route Profitability &amp; Launch Portfolio</title>
{style_block}
</head>
<body>
<main class="page">

  <div class="kicker">U.S. Domestic Airline Market Entry &middot; Executive Decision Brief</div>
  <h1>Launch four proven point-to-point routes and one conditional contender for a 5.2-year fleet payback</h1>
  <div class="byline">Q1 2019 U.S. Domestic Flights &amp; Round-Trip Tickets &middot; 5 Dedicated Aircraft ($450M Capital) &middot; December 2026</div>
  <div class="rule-bar"></div>

  <section class="bottomline">
    <b>Allocate the five dedicated $90M aircraft to four high-conviction non-fortress point-to-point routes &mdash; PHX&ndash;SAN, HNL&ndash;KOA, SMF&ndash;SNA, and HNL&ndash;OGG &mdash; plus MCI&ndash;PHX as a labelled close call</b> (swapping to PHX&ndash;SNA or ATL&ndash;AUS if commercial paid fares govern, or ATL&ndash;TPA if Santa Ana operating caps bind), projecting <span class="num">$21.46M/quarter ($85.85M/year)</span> in operating profit and a <span class="num">5.24-year</span> fleet payback (<span class="num">4.91 years</span> under demand-capped Hawaii utilization upside). Q1 2019 flight operations, ticket fares, and empirical aircraft utilization settle route costs, punctuality, and the <span class="num">&minus;32.2%</span> median fare discount challengers face in legacy fortress hubs, whereas true route load factors (where the dataset&rsquo;s occupancy column behaves as synthetic uniform noise averaging 65.0%), exact ticket sampling coverage (1.49%&ndash;2.30%), Q2&ndash;Q4 seasonality, and incumbent price responses are unobserved and handled via a unified 65% load-factor baseline and downside stress floors. Revisit or redeploy any route if steady-state realized fares breach its 10-year payback floor (<span class="num">$240</span> PHX&ndash;SAN, <span class="num">$162</span> HNL&ndash;KOA, <span class="num">$266</span> SMF&ndash;SNA, <span class="num">$150</span> HNL&ndash;OGG, <span class="num">$395</span> MCI&ndash;PHX), full-quarter on-time performance drops below <span class="num">72.0%</span> (or delay costs exceed <span class="num">$3,000/RT</span>), own-carrier completion falls below <span class="num">96.5%</span>, or pre-launch airport access fails. Before signing leases (Day 0), confirm Santa Ana departure caps plus Phoenix and Honolulu gates, and audit full-year commercial paid fares excluding <span class="num">$11</span> loyalty awards to finalize slot 5.
  </section>

  <section class="rec">
    <h2>Recommendation</h2>
    <table class="bridge compact">
      <tr><td><b>Call</b></td><td>Launch <b>PHX&ndash;SAN</b>, <b>HNL&ndash;KOA</b>, <b>SMF&ndash;SNA</b>, <b>HNL&ndash;OGG</b> (four firm picks) and <b>MCI&ndash;PHX</b> (labelled close call for slot 5), deploying one dedicated 200-seat aircraft per route ($450M total capital) outside FAA Level 3 slot-controlled hubs and legacy fortress-hub monopolies.</td></tr>
      <tr><td><b>What the data shows</b></td><td>The five routes project <b>$21.46M/quarter ($85.85M/year)</b> at challenger-realizable fares (agreeing with pooled fares within $0.62), <b>85.3%</b> average on-time performance (vs. 78.1% U.S. median), <b>1.04%</b> average cancellations (vs. 2.69% U.S. network), and <b>5.24-year</b> portfolio breakeven (<b>3,732&ndash;7,587 RTs</b> per route; <b>5.02 years</b> cash-flow bound excluding $1.18/mi depreciation/insurance; <b>4.91 years</b> with demand-capped Hawaii utilization).</td></tr>
      <tr><td><b>Judgment call</b></td><td><b>Explicitly labelled judgment on four unobserved inputs:</b> (1) a unified <b>65.0%</b> load factor replaces synthetic occupancy noise; (2) a conservative <b>2.30%</b> ticket-coverage ceiling ensures each plane stays &le;50% of local nonstop demand; (3) the portfolio pairs two contested duopolies (PHX&ndash;SAN, MCI&ndash;PHX) with three single-carrier non-legacy monopolies (HNL&ndash;KOA, HNL&ndash;OGG, SMF&ndash;SNA) whose incumbent pricing risks are bounded via &minus;19% to &minus;26% 10-year fare buffers (&minus;33% on duopoly PHX&ndash;SAN); and (4) slot 5 turns on whether all-fare averages (<b>MCI&ndash;PHX</b>) or commercial paid fares excluding $11 loyalty awards (<b>PHX&ndash;SNA</b>, or <b>ATL&ndash;AUS</b> if SNA is capped) govern.</td></tr>
      <tr><td><b>What would change this</b></td><td>Pre-launch gate or Santa Ana cap denial triggers non-overlapping swaps (SNA blocked &rarr; <b>ATL&ndash;TPA</b>/<b>ATL&ndash;AUS</b>; PHX &rarr; <b>OAK&ndash;SNA</b>/<b>ATL&ndash;TPA</b>; HNL &rarr; <b>OAK&ndash;SNA</b>/<b>ATL&ndash;TPA</b>/<b>ATL&ndash;AUS</b>), aircraft cost &gt;$115M (&gt;6.7-yr portfolio payback), or post-launch steady-state realized fares below 10-year floors ($240/$162/$266/$150/$395), load factor below 46%&ndash;60%, full-quarter on-time rate &lt;72.0% (delay &gt;$3,000/RT), or own-carrier completion &lt;96.5%. None of the five picks trips these triggers today.</td></tr>
      <tr><td><b>What to check next, and when</b></td><td><b>Pre-launch (Day 0):</b> confirm SNA settlement departure caps/curfew slots and PHX/HNL terminal gates, and pull full-year paid fares excluding $11 awards to settle slot 5. <b>Launch + 90 days (end Q1):</b> audit on-time rate, delay cost, and own-carrier completion. <b>Launch + 6 months (steady-state Q2):</b> audit true realized load factors and net fares against 10-year floors.</td></tr>
    </table>
  </section>

  <aside class="ext">
    <b>Business &amp; Cost Parameters (External Challenge Specification):</b> $90M upfront cost per dedicated 200-seat aircraft (1 plane/route); $8.00/mile fuel, oil, maintenance, and crew plus $1.18/mile depreciation, insurance, and other ($9.18/mile total per leg); $5,000 medium / $10,000 large airport operational landing fee per arrival (2 fees/round trip); $75/minute delay penalty beyond 15 minutes applied separately to departure and arrival delays; $35 checked bag fee per leg with 50% of passengers checking 1 bag ($35/round-trip passenger); round-trip flights between U.S. medium/large airports excluding cancellations; brand motto <i>&ldquo;On time, for you&rdquo;</i>; disregard fare seasonality.
    <div class="src">Source: Capital One Data Analyst Airline Challenge dataset (https://github.com/CapitalOneRecruiting/DA-Airline-Data-Challenge) and publicly documented challenge business rules, retrieved December 6, 2026.</div>
  </aside>

  <section class="finding" data-claim="scratch/15_canonical_recompute.py">
    <h2>Q1: High-frequency trunk corridors lead Q1 volume, but most deliver thin margins and weak punctuality</h2>
    <p class="lead">Top 10 busiest routes flew 2,297&ndash;4,170 completed round trips in Q1 2019, yet averaged $8,382/RT profit and 75.9% on-time performance &mdash; only JFK&ndash;LAX enters the top 10 most profitable.</p>
    <p>Across 1,827,557 non-canceled U.S. medium/large flight legs (2,824 routes), short-haul coastal shuttles and congested major hubs dominate raw traffic, led by <b>LAX&ndash;SFO</b> (<span class="num">4,170</span> round trips) and <b>LGA&ndash;ORD</b> (<span class="num">3,578</span>). Intense multi-carrier competition (4&ndash;8 carriers on nine of ten routes) and congestion delays erode unit profitability: fifth-busiest <b>LAX&ndash;SEA</b> (<span class="num">2,499.5</span> RTs) lost <span class="num">&minus;$2.28M</span> (&minus;$911/RT), while only seventh-busiest <b>HNL&ndash;OGG</b> (<span class="num">2,397</span> RTs, 91.4% on-time, 0.08% cancellations) combines deep volume with operational reliability suitable for a new entrant.</p>
    <div class="tbl-title">Top 10 busiest U.S. domestic round-trip routes, Q1 2019 (excluding canceled flights)</div>
    {build_q1_table()}
    <p class="note">Note: Round-trip count equals total non-canceled legs divided by 2; using paired directional minimums produces the exact same Top 10 order (differences &le;11 RTs). Including U.S. territories does not change the ranking (busiest territory route MCO&ndash;SJU flew 1,195 RTs).</p>
  </section>

  <section class="finding" data-claim="scratch/15_canonical_recompute.py">
    <h2>Q2: Hub-dominated business corridors generate $42M&ndash;$67M per quarter once thin-sample regional feeders are screened out</h2>
    <p class="lead">Evidence-supported Q2 leaders (&ge;100 sampled round-trip passengers) averaged $36,710/RT profit and 80.3% on-time performance, led by ATL&ndash;CLT ($66.60M) and DCA&ndash;ORD ($53.54M).</p>
    <p>Excluding upfront aircraft capital, total quarterly operating profit concentrates on legacy hub-to-hub and high-fare business routes where passenger-weighted fares reach $400&ndash;$609 across 762&ndash;3,160 round trips. Enforcing an evidence floor of &ge;100 sampled round-trip passengers &mdash; whose Top 10 membership is unchanged across any cutoff from 30 to 124 passengers &mdash; removes <b>five thin-sample Charlotte regional feeder artifacts</b> (1&ndash;16 sampled tickets each, generating $43.38M&ndash;$61.80M of phantom profit from connecting traffic on regional jets; Appendix A1). Across seven sensitivity checks on the &ge;100-passenger population, uncapped fares, paired flights, excluded diversions, and U.S. territories retain 10/10 routes, while unweighted fare averaging fails by swapping four routes due to single-passenger high-fare outliers ($472.95 unweighted vs. $379.55 passenger-weighted network average).</p>
    <figure class="fig">
      {svg_q2}
      <figcaption>Blue bars show Q1 2019 operating profit excluding upfront aircraft cost (parentheses on route labels show Q1 operating margin, except JFK&ndash;LAX #4 busiest at 18.8% margin, the sole overlap with Q1 Top 10); vertical dashed line marks the $41.8M Top-10 cutoff; five excluded Charlotte regional hub feeders (n = 1&ndash;16) appear in Appendix A1.</figcaption>
    </figure>
    <div class="tbl-title">Top 10 evidence-supported most profitable U.S. domestic round-trip routes, Q1 2019 (excluding upfront aircraft cost and cancellations)</div>
    {build_q2_table()}
    <p class="note">Note: Ticket revenue uses passenger-weighted round-trip fares (&le;$5,000) and Q1 realized occupancy; mileage splits $8.00/mi fuel/oil/maintenance/crew and $1.18/mi depreciation/insurance/other. Diverted flights (missing arrival delay) are bounded at &le;$83/RT on Q2 Top 10 (JFK&ndash;LAX $82.24/RT).</p>
  </section>

  <section class="finding" data-claim="scratch/15_canonical_recompute.py">
    <h2>Q3: Four firm non-fortress point-to-point routes plus one close call avoid the &minus;32.2% legacy hub fare trap</h2>
    <p class="lead">Across 64 deep local-demand routes outside FAA slot-controlled hubs, the five launch picks project $21.46M/quarter ($85.85M/year) at 85.3% average punctuality and 1.04% cancellations.</p>
    <p>Raw Q2 profit leaders fail as new-entrant investments for two empirical reasons. First, long-haul trunk routes cap single-aircraft frequency: on <b>JFK&ndash;LAX</b>, one dedicated airplane flies just ~81.5 round trips per quarter, earning <span class="num">$1.28M/quarter</span> (17.54-year payback) at pooled fares and just <span class="num">$0.28M/quarter</span> (79.84 years) at observed challenger fares. Second, legacy fortress-hub averages disguise steep entrant discounts: across 586 overlapping U.S. routes, bundled point-to-point challengers (Southwest, Alaska, JetBlue, Hawaiian) earn a <span class="num">&minus;32.2% median fare discount</span> on 96 legacy fortress hubs (&ge;70% single-legacy share; identically &minus;32.2% on 50 strictly nonstop head-to-head fortress routes) and <span class="num">&minus;21.3%</span> across 490 non-fortress routes. On <b>ATL&ndash;RDU</b>, Southwest realizes $296 vs. Delta&rsquo;s $440 (cutting quarterly profit from $7.69M to $3.74M); on <b>ATL&ndash;MSP</b>, Southwest&rsquo;s $240 fare loses <span class="num">&minus;$2,561/RT</span> (&minus;$0.41M/quarter); on <b>CLT&ndash;PHL</b>, Frontier realizes $100 vs. American&rsquo;s $569. Those boundary hub routes also require 60%&ndash;77% of local nonstop demand under the conservative 2.30% ticket-coverage bound.</p>
    <p>Pre-committed operational and demand screens narrow the 2,824 U.S. routes to <b>64 investable markets</b> (active all 3 months, &ge;250 Q1 RTs, &ge;100 sampled passengers, &ge;50% mainline jet service, on-time &ge;78.1% U.S. median, cancellations &lt;3.0%, excluding FAA Level 3 slot-controlled hubs JFK/LGA/DCA, &le;50% local demand share at 2.30% coverage, unique metro city-pairs, max 2 routes/airport). Ranking by single-aircraft quarterly profit at challenger-realizable fares and a unified 65.0% load factor produces <b>four firm picks</b> surviving 7&ndash;10 of 11 sensitivity tests &mdash; <b>PHX&ndash;SAN</b> (10/11), <b>HNL&ndash;KOA</b> (9/11), <b>SMF&ndash;SNA</b> (7/11), and <b>HNL&ndash;OGG</b> (7/11; matching 4/5 even under pooled fares) &mdash; combining two contested duopolies (PHX&ndash;SAN, MCI&ndash;PHX) with three single-carrier non-legacy point-to-point monopolies (HNL&ndash;KOA, HNL&ndash;OGG, SMF&ndash;SNA) whose pooled and observed challenger fares match within <span class="num">$0.62</span>. Slot 5 (<b>MCI&ndash;PHX</b>) is a <b>labelled close call</b> (2/11 survival, +0.6 pp punctuality cushion, overlapping #6 OAK&ndash;SNA within sampling uncertainty). Excluding <span class="num">$11</span> frequent-flyer award tickets (commercial paid fares, S5) lifts <b>PHX&ndash;SNA</b> to #2 (<span class="num">$5.07M/quarter</span>, 4.43-year payback) because 26.3% of Southwest&rsquo;s sampled PHX&ndash;SNA passengers fly on $11 awards versus 0.1%&ndash;2.2% on the recommended five; excluding Santa Ana (S11) swaps <b>SMF&ndash;SNA</b> cleanly for <b>ATL&ndash;TPA</b> (or <b>ATL&ndash;AUS</b> on paid fares).</p>
    <figure class="fig">
      {svg_q3}
      <figcaption>Orange points mark the five recommended routes (*MCI&ndash;PHX is the labelled close call for slot 5); blue points mark key sensitivity swap-ins; muted points show remaining eligible routes, with dashed arrows illustrating the pooled-to-challenger profit drop on fortress-hub and transcontinental traps.</figcaption>
    </figure>
    <div class="tbl-title">Five recommended launch routes: eligibility, local demand share, fares, and projected 1-aircraft quarterly profit (65% load factor)</div>
    {build_q3_rec_table()}
    <p class="note">&dagger;SMF&ndash;SNA is outside FAA Level 3 slot control but subject to John Wayne Airport&rsquo;s local settlement departure/passenger caps, 10 PM&ndash;7 AM curfew, and 5,700-ft runway; see Watch Items and S11 in Appendix A2.</p>
    <div class="subclaim">How sensitivity swap-ins and excluded fortress-hub / transcontinental traps compare</div>
    <div class="tbl-title">Selected runner-up swap-ins and excluded benchmark routes (1-aircraft quarterly profit at 65% load factor)</div>
    {build_q3_contrast_table()}
  </section>

  <section class="finding" data-claim="scratch/15_canonical_recompute.py">
    <h2>Q4: Fleet breakeven takes 3,732&ndash;7,587 round trips per route (5.24 years portfolio), with four picks absorbing 19%&ndash;33% fare drops</h2>
    <p class="lead">PHX&ndash;SAN pays back its $90M aircraft in 3.68 years (3,732 RTs), followed by HNL&ndash;KOA (5.03 yrs), SMF&ndash;SNA (5.49 yrs), HNL&ndash;OGG (5.80 yrs), and close-call MCI&ndash;PHX (7.74 yrs).</p>
    <p>Dividing the $90M upfront aircraft cost by single-round-trip profit at the unified 65.0% load factor (and rounding up to whole flights) yields a <span class="num">5.24-year</span> portfolio payback across the five dedicated airplanes. Three boundary checks test capital recovery speed and risk: (1) <b>excluding the bundled $1.18/mile depreciation/insurance cost</b> (bounding potential double-counting of aircraft capital) trims breakeven by 107&ndash;521 round trips per route and lowers portfolio payback to <span class="num">5.02 years</span>; (2) <b>demand-consistent Hawaii utilization upside</b> &mdash; applying Hawaiian Airlines&rsquo; observed 420.2 RTs/quarter on HNL&ndash;OGG (29.6% local share &rarr; <span class="num">4.51 years</span>) while capping HNL&ndash;KOA at 332.3 RTs/quarter to hold the 50% conservative demand ceiling (<span class="num">4.65 years</span>) &mdash; improves portfolio payback to <span class="num">4.91 years</span> (<span class="num">4.99 years</span> if applied to HNL&ndash;OGG alone); and (3) <b>using Q1 realized occupancy</b> instead of unified 65.0% shifts breakeven by just &minus;119 to +68 round trips, confirming minimal distortion from the synthetic occupancy field.</p>
    <figure class="fig">
      {svg_q4}
      <figcaption>Horizontal ranges connect Upside (75% LF, left blue circle), Base Case (65% LF, orange circle with breakeven round-trip counts), and Moderate Fare Stress (&minus;20% fare, right muted circle); hollow blue diamonds show demand-capped Hawaii utilization upside. Asterisk (*) on MCI&ndash;PHX marks the labelled close call; dashed line marks the 10-year governance threshold.</figcaption>
    </figure>
    <div class="tbl-title">Summary unit economics, cost components, and breakeven schedules for the five recommended routes ($90M aircraft, 65% load factor)</div>
    {build_q4_unit_table()}
    <div class="subclaim">Downside stress testing separates four resilient picks from close-call MCI&ndash;PHX</div>
    <p>Across six fare and load-factor stress tests, the four firm picks withstand <span class="num">&minus;19.3% to &minus;32.8%</span> fare drops (or 45.6%&ndash;53.8% load factors) before reaching a 10-year payback. By contrast, close-call <b>MCI&ndash;PHX</b> absorbs only a <span class="num">&minus;7.9%</span> fare decline (to $395) or a 4.7-percentage-point load-factor drop (to 60.3%), stretching to 18.18 years under &minus;20% fare compression and 49.00 years under combined downside.</p>
    <div class="tbl-title">Calendar years and breakeven round trips across six fare and load-factor stress scenarios</div>
    {build_q4_stress_table()}
  </section>

  <section class="finding" data-claim="scratch/15_canonical_recompute.py">
    <h2>Q5: Track six operational and commercial KPIs tied to pre-committed exit and route-swap triggers</h2>
    <p class="lead">Every KPI pairs a Q1 2019 baseline with a 90-day or 6-month governance threshold calibrated strictly outside normal winter operating swings.</p>
    <p>Because load factors and post-entry competitor pricing are unobserved before launch, post-entry governance must measure commercial realization separately from controllable punctuality and schedule completion &mdash; directly enforcing the <i>&ldquo;On time, for you&rdquo;</i> brand promise while protecting capital recovery.</p>
    <div class="tbl-title">Recommended post-launch KPI suite for the five launch routes</div>
    <table class="bridge compact striped">
      <thead><tr><th>KPI</th><th>Definition &amp; Unit</th><th>Q1 Baseline (Launch 5)</th><th>Cadence</th><th>Governance Action</th></tr></thead>
      <tbody>
        <tr><td><b>1. Net Realized Round-Trip Fare</b></td><td>Passenger-weighted net fare excl. taxes, incl. bag revenue ($/RT pax)</td><td>$357, $218, $329, $188, $429 (plus $35 bag)</td><td>Weekly booking; quarterly gate</td><td>Audit fare erosion against 10-year floors; adjust yield management or redeploy aircraft.</td></tr>
        <tr><td><b>2. Realized Load Factor</b></td><td>Revenue passengers divided by 200 seats per completed leg (%)</td><td>65.0% planning baseline (real LF unobserved)</td><td>Weekly; 6-mo steady-state gate</td><td>Replaces synthetic baseline; re-size marketing or exit if sustained below 46%&ndash;60% floor.</td></tr>
        <tr><td><b>3. Contribution Margin / RT</b></td><td>Revenue minus fuel/maint, depr/ins, airport, and delay costs ($/RT &amp; %)</td><td>$11,864&ndash;$24,116/RT (avg $17,668/RT)</td><td>Monthly P&amp;L</td><td>Tracks combined fare, load, and delay impact on unit payback velocity.</td></tr>
        <tr><td><b>4. Quarterly On-Time Rate &amp; Delay Cost</b></td><td>Share of legs with dep. &amp; arr. delay &le;15 min (%); penalties &gt;15 min ($/RT)</td><td>78.7%&ndash;91.7% OTP; $342&ndash;$1,725/RT delay</td><td>Daily ops; 90-day gate</td><td>Protects brand promise; widen turnaround padding or swap slots if OTP &lt;72% or delay &gt;$3,000/RT.</td></tr>
        <tr><td><b>5. Own-Carrier Completion Factor</b></td><td>Share of scheduled legs completed without cancellation (%)</td><td>97.36%&ndash;99.92% (99.1%&ndash;99.9% ex-WN)</td><td>Daily ops; 90-day gate</td><td>Separates controllable mechanical/crew cancels from airport weather; trigger below 96.5%.</td></tr>
        <tr><td><b>6. Aircraft Utilization &amp; Cash Recovery</b></td><td>Completed RTs per plane per quarter; cumulative operating cash vs. $90M (%)</td><td>149.6&ndash;327.2 RTs/qtr; 5.24-yr portfolio payback</td><td>Quarterly capital review</td><td>Measures true payback pace against 5-year target and 10-year redline.</td></tr>
      </tbody>
    </table>
    <div class="subclaim">Pre-committed reversal triggers calibrated outside observed Q1 monthly swings</div>
    <div class="tbl-title">Reversal triggers and non-overlapping fallback routes (quarter-to-quarter seasonality unobserved in Q1-only data)</div>
    <table class="bridge tight striped">
      <thead><tr><th>Trigger</th><th>Current (Launch 5)</th><th>Exit / Swap Threshold</th><th>Normal Variation (Q1 Bounds)</th><th>First Observable</th></tr></thead>
      <tbody>
        <tr><td><b>Realized Net RT Fare</b></td><td>$357, $218, $329, $188, $429</td><td>10-yr floor: &lt;$240, &lt;$162, &lt;$266, &lt;$150, &lt;$395</td><td>Ticket 95% CI &plusmn;$2&ndash;$13; QoQ unobserved (all $21&ndash;$110 below 95% lo)</td><td>Launch + 6 mo (steady-state Q2)</td></tr>
        <tr><td><b>Realized Load Factor</b></td><td>65.0% unified baseline (true LF unobserved)</td><td>10-yr floor: &lt;46%, &lt;51%, &lt;54%, &lt;54%, &lt;60%</td><td>True LF noise unobserved (Q1 synthetic leg 95% CI &plusmn;1.6&ndash;2.3 pp)</td><td>Launch + 6 mo (steady-state Q2)</td></tr>
        <tr><td><b>Quarterly OTP &amp; Delay Cost</b></td><td>78.7%&ndash;91.7% OTP; $342&ndash;$1,725/RT</td><td>&lt;72.0% full-qtr OTP or &gt;$3,000/RT delay</td><td>Q1 monthly swing 3.8&ndash;11.1 pp (worst mo 74.1%, $2,181/RT); QoQ unobserved</td><td>Launch + 90 days (end Q1)</td></tr>
        <tr><td><b>Own-Carrier Completion</b></td><td>97.36%&ndash;99.92% (99.1%&ndash;99.9% ex-WN)</td><td>&lt;96.5% full-qtr completion (&gt;3.5% cancel)</td><td>Q1 monthly max 4.14% (98.6% Q1 WN [71/72; 39/40 in Mar]; AA &le;0.86%); QoQ unobserved</td><td>Launch + 90 days (end Q1)</td></tr>
        <tr><td><b>Gate / Access Caps or Aircraft CapEx</b></td><td>Assumed available / $90M per aircraft</td><td>Non-overlapping swaps (max 2/airport): SNA &rarr; ATL&ndash;TPA/ATL&ndash;AUS; PHX &rarr; OAK&ndash;SNA/ATL&ndash;TPA; HNL &rarr; OAK&ndash;SNA/ATL&ndash;TPA/ATL&ndash;AUS; CapEx &gt;$115M (&gt;6.7-yr port.)</td><td>External contractual / OEM input</td><td>Pre-launch contracting (Day 0)</td></tr>
      </tbody>
    </table>
  </section>

  <h2>Watch Items</h2>
  <ul>
    <li><b>Unobserved true load factors:</b> The Q1 occupancy column displays uniform random noise centered at 65.0% with no systematic route variation. Real post-launch booking pace in months 1&ndash;6 is required to confirm actual demand stays above the 46%&ndash;60% ten-year load-factor floors.</li>
    <li><b>Santa Ana (SNA) operating caps, curfew, and 5,700-ft runway on SMF&ndash;SNA:</b> Outside FAA Level 3 slot control, John Wayne Airport enforces local settlement caps on average daily departures and annual passengers, a 10 PM&ndash;7 AM curfew, and short-field runway limits. If contracting cannot secure compliant departures, execute the pre-committed swap to <b>ATL&ndash;TPA</b> (or <b>ATL&ndash;AUS</b> on paid fares).</li>
    <li><b>Close-call margin and loyalty-award distortion on slot 5 (MCI&ndash;PHX vs. PHX&ndash;SNA):</b> MCI&ndash;PHX carries narrow buffers (&minus;7.9% fare margin to $395, +0.6 pp OTP above median, 2/11 survival) and drops to #10 under commercial paid fares ($50&ndash;$5,000), where <b>PHX&ndash;SNA</b> rises to #2 ($5.07M/quarter, 4.43-year payback) once 26.3% of Southwest&rsquo;s $11 loyalty-award tickets are stripped out (vs. 0.1%&ndash;2.2% across the launch five). Audit full-year paid fares before finalizing plane 5.</li>
    <li><b>Incumbent pricing response on single-carrier point-to-point monopolies:</b> Unlike contested duopolies PHX&ndash;SAN and MCI&ndash;PHX, three picks (<b>HNL&ndash;KOA</b> and <b>HNL&ndash;OGG</b> at 100% Hawaiian; <b>SMF&ndash;SNA</b> at 100% Southwest) are single-carrier non-legacy monopolies. While each absorbs 19%&ndash;26% fare compression before hitting 10-year payback, incumbent matching could push recovery toward the &minus;20% stress scenario (8.2&ndash;10.3 years).</li>
    <li><b>Carrier-specific cancellations on Phoenix routes:</b> Q1 cancellations on PHX&ndash;SAN (2.64%, March peak 4.14%) were 98.6% concentrated in Southwest (3.89% vs. American&rsquo;s 0.11%), with a similar split on MCI&ndash;PHX (Southwest 2.81% vs. American 0.86%). This signals carrier-specific disruption rather than airport congestion, underscoring the need to monitor own-carrier completion against the 96.5% floor.</li>
    <li><b>Undocumented ticket sample coverage and Q2&ndash;Q4 seasonality:</b> Ticket-to-flight coverage spans 1.49% (mean across 87 pure point-to-point routes) to 2.30% (JFK&ndash;LAX upper bound); filtering under 2.30% builds conservative headroom, while summer leisure demand and non-winter weather across Q2&ndash;Q4 remain unobserved in Q1-only data.</li>
  </ul>

  <section class="appendix">
    <h2>Appendix: Supporting Results</h2>

    <section class="finding" data-claim="scratch/15_canonical_recompute.py">
      <h3>A1. Screening out five thin-sample Charlotte feeders stabilizes Q2 rankings across seven specification checks</h3>
      <p class="lead">Unfiltered Q2 places five Charlotte regional feeder routes (1&ndash;16 sampled tickets each) above #10 MSP&ndash;ORD ($41.79M); on &ge;100 passengers, four structural sensitivities match 10/10.</p>
      {build_appendix_a1()}
    </section>

    <section class="finding" data-claim="scratch/15_canonical_recompute.py">
      <h3>A2. Eleven-way launch sensitivity separates four firm picks from slot 5 and highlights commercial paid-fare swap-ins</h3>
      <p class="lead">PHX&ndash;SAN (10/11), HNL&ndash;KOA (9/11), SMF&ndash;SNA (7/11), and HNL&ndash;OGG (7/11) dominate across utilization, fare, and punctuality variants; paid fares lift PHX&ndash;SNA to #2.</p>
      {build_appendix_a2()}
    </section>

    <section class="finding" data-claim="scratch/15_canonical_recompute.py">
      <h3>A3. Aircraft utilization model tracks all five haul bands within 6.2%, while monthly Q1 swings anchor trigger bands</h3>
      <p class="lead">Fitted quarterly capacity (63,495 block minutes; 74.2-minute turnaround per leg across 5,032 active tails) reproduces observed haul-band medians within &minus;6.16% to +3.15%.</p>
      {build_appendix_a3()}
    </section>

    <section class="finding" data-claim="scratch/15_canonical_recompute.py">
      <h3>A4. Data hygiene reconciliation, diverted-leg bounds, and U.S. territory checks confirm zero boundary distortion</h3>
      <p class="lead">Removing 5,050 synthetic corrupted flight rows and 47,564 exact ticket duplicates leaves 99.54% flight-to-ticket route match coverage and negligible diversion or territory impact.</p>
      {build_appendix_a4()}
    </section>
  </section>

  <section class="backmatter">
    <h2>Methodology &amp; Technical Details</h2>
    <div class="method">
      <p><b>Data sources &amp; cleaning:</b> Analysis uses the four Q1 2019 source files (<code>Airport_Codes.csv</code>, <code>Flights.csv</code>, <code>Tickets.csv</code>, and <code>Airline_Challenge_Metadata.xlsx</code>) from the public Capital One Airline Data Challenge repository (retrieved December 6, 2026), combined with the documented challenge cost and revenue parameters. Filtering <code>Airport_Codes.csv</code> to U.S. medium and large airports with valid IATA codes yields 821 unique airports and eliminates the closed Austin duplicate. In <code>Flights.csv</code>, rows 1,910,837&ndash;1,915,886 (5,050 slash-dated rows) were verified as 505&times;10 synthetic corrupted copies containing all invalid distances, missing occupancies, and self-loops; excluding them leaves 1,910,836 clean ISO-dated flights (complete 90-day Q1 window, 2019-01-01 to 2019-03-31, zero natural-key duplicates) and 1,827,557 non-canceled U.S. medium/large legs across 2,824 undirected airport pairs. In <code>Tickets.csv</code>, filtering to round trips (708,600 rows), removing 47,564 exact duplicates, parsing 1,290 currency-formatted strings, filtering to U.S. medium/large endpoints (640,894 rows), and excluding null passenger/fare rows plus 86 extreme keypunch values &gt;$5,000 (max $38,400 on SLC&ndash;TWF) yields 99.54% flight-leg route coverage. All fare means, medians, and DB1B passenger frequency-bucket standard errors (<code>SUM(pax*(fare&minus;&mu;)&sup2;)/(N*(N&minus;1))</code>) apply mandatory <code>PASSENGERS</code> frequency-bucket weighting.</p>
      <p><b>Statistical audits &amp; model validation:</b> A one-way ANOVA on <code>OCCUPANCY_RATE</code> across all 2,824 routes yields <code>F = 0.9601</code> (mean 0.65019, SD 0.2020, matching Uniform[0.30, 1.00] SD 0.2021), confirming synthetic i.i.d. noise; historical Q2 uses realized Q1 occupancy per challenge spec while forward Q3/Q4 projections shrink to an exact unified 65.0% load factor. Dedicated single-aircraft utilization was estimated via unbiased direct nonlinear least squares (NLS) on quarterly round-trip counts across 5,032 active Q1 aircraft tails (<code>RT = T / (2 * (flight time + turn))</code>, yielding <code>T = 63,495 min</code> [1,058.2 hrs] and <code>turn = 74.2 min/leg</code>; mainline-only NLS across 3,400 tails tested in S4; empirical Hawaiian Airlines inter-island median of 420.2 RTs/quarter across 16 tails evaluated under the 50% demand cap). Empirical ticket sampling coverage was bracketed across 87 pure point-to-point routes (Southwest/Hawaiian 100%, mean 1.49%, median 1.41%, p90 2.22%) up to the JFK&ndash;LAX upper bound (2.30%). Challenger-realizable fares were audited via <code>REPORTING_CARRIER</code> across 586 overlapping routes (bundled P2P carriers WN/AS/B6/HA vs. legacy AA/DL/UA: &minus;32.2% median discount across 96 fortress-hub routes with &ge;70% legacy share and &minus;32.2% across 50 strictly nonstop head-to-head fortress routes; &minus;21.3% across 490 non-fortress routes). Local airport constraints at John Wayne Airport (SNA) reflect the 1985 ANCA Settlement Agreement ADD/MAP limits, curfew, and 5,700-ft runway. Two independent pure-Python standard-library hand-traces (ATL&ndash;RDU and #1 PHX&ndash;SAN, zero SQL/pandas dependencies) reconciled all fares, revenue, cost components, profit, and breakeven counts to &lt;$0.01.</p>
    </div>

    <h2>Question &amp; Framing</h2>
    <div class="method">
      <p><b>As asked:</b> Complete the Capital One Airline Data Challenge (https://github.com/CapitalOneRecruiting/DA-Airline-Data-Challenge) answering five questions: (1) The 10 busiest round-trip routes in terms of number of round-trip flights in the quarter, excluding canceled flights; (2) The 10 most profitable round-trip routes (without considering the upfront airplane cost) in the quarter, showing profit, total revenue, total cost, summary values of other key components, and total round-trip flights, excluding canceled flights; (3) The 5 round-trip routes recommended to invest in based on chosen factors; (4) The number of round-trip flights it will take to breakeven on the upfront airplane cost for each of the 5 recommended routes, printing key summary components; and (5) Key Performance Indicators (KPIs) recommended to track in the future to measure the success of the 5 recommended routes.</p>
      <table class="bridge compact">
        <thead><tr><th>Framing decision</th><th>Resolved as</th></tr></thead>
        <tr><td>Period</td><td>Complete Q1 2019 (January 1 &ndash; March 31, 2019; 90 calendar days), after removing the 5,050-row corrupted slash-date duplicate tail.</td></tr>
        <tr><td>Metrics</td><td>Completed round-trip flights (total non-canceled legs / 2, verified against paired directional minimums); Q1 operating profit, total revenue (ticket + bag), and total cost (fuel/maint + depr/ins + airport + delay) in USD; projected 1-aircraft quarterly profit at 65% LF and challenger fares; breakeven round trips (rounded up) and calendar years on $90M upfront aircraft cost.</td></tr>
        <tr><td>Scope &amp; grain</td><td>Undirected airport pairs between 821 U.S. medium and large airports (excluding U.S. territories in primary scope, tested separately), non-canceled flights only, passenger-weighted round-trip tickets (&le;$5,000), &ge;100 sampled passengers for Q2 evidence floor, 64 deep-demand non-slot-controlled routes for Q3 selection (max 2 routes/airport).</td></tr>
        <tr><td>Scope refinements / not answered</td><td>True route load factors (occupancy column is synthetic uniform noise), exact ticket subsample rate (bracketed 1.49%&ndash;2.30%), depreciation share inside $1.18/mi (bounded via ex-$1.18/mi check), Q2&ndash;Q4 seasonality, incumbent price reaction, and terminal gate / SNA settlement access cannot be observed in Q1-only data and are framed as pre-launch checks and post-launch triggers.</td></tr>
      </table>
    </div>
  </section>

</main>
</body>
</html>
"""
    OUT_HTML.write_text(html_doc, encoding="utf-8")
    print(f"Wrote {OUT_HTML} ({len(html_doc):,} bytes)")


if __name__ == "__main__":
    main()
