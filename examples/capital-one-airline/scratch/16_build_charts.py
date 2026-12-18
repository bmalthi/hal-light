import json
import subprocess
import pandas as pd
from pathlib import Path

SCRATCH = Path("scratch")
CHARTS_DIR = SCRATCH / "charts"
CHARTS_DIR.mkdir(exist_ok=True)
RENDER_PY = Path("../../.agents/skills/dataviz/scripts/render.py")

data = json.loads((SCRATCH / "15_canonical_results.json").read_text())
m = pd.read_csv(SCRATCH / "15_master_canonical.csv")

# ==============================================================================
# CHART 1: Q2 TOP 10 MOST PROFITABLE ROUTES (via dataviz render.py --single-mode light)
# ==============================================================================
q2_rows = []
for r in data["q2_top10_profitable"]:
    route = r["route"].replace("-", "\u2013")
    suffix = " (#4 busy)" if r["route"] == "JFK-LAX" else f" ({r['margin_pct_prim']:.0f}%)"
    q2_rows.append({
        "label": f"{route}{suffix}",
        "value": round(r["tot_prof_prim"] / 1e6, 2),
        "color": "blue"
    })

specs = {
    "chart_q2_profit": {
        "form": "hbar",
        "title": "Q1 2019 operating profit by route — Top 10 ($M)",
        "subtitle": "Routes with >=100 sampled RT pax; excludes $90M aircraft cost & 5 thin CLT feeders (n=1–16)",
        "width": 680,
        "pad_l": 148,
        "value_format": "${:.2f}M",
        "x_domain": [0, 78],
        "reference_line": {"value": 41.79, "label": "Top-10 cutoff ($41.8M)"},
        "rows": q2_rows,
    }
}
specs_path = SCRATCH / "chart_specs.json"
specs_path.write_text(json.dumps(specs, indent=2))
res = subprocess.run(
    ["uv", "run", str(RENDER_PY), str(specs_path), "--out-dir", str(CHARTS_DIR), "--single-mode", "light"],
    capture_output=True, text=True, check=True
)
print("render.py stdout:", res.stdout.strip())
if res.stderr.strip():
    print("render.py stderr:", res.stderr.strip())

# ==============================================================================
# CHART 2: BESPOKE SCATTER — 1-AIRCRAFT QUARTERLY PROFIT VS ON-TIME PERFORMANCE
# Locked palette: orange #eb6834 (Rec 5), blue #2a78d6 (Swap-ins / Viable), muted #898781 (Context / Contrasts)
# ==============================================================================
qual_noslot = (
    (m["legs_ab"] > 0) & (m["legs_ba"] > 0) & (m["active_months"] == 3) &
    (m["rt_equiv_half"] >= 250.0) & (m["tk_pax_prim"] >= 100.0) &
    (m["otp_rate"] >= 0.781) & (m["cancel_rate"] < 0.030) &
    (m["mainline_share"] >= 0.50) & (~m["is_slot_l3"]) &
    (m["od_230_nls"] <= 0.50) & (m["prof_rt_chall_65"] > 0)
)
elig_df = m[qual_noslot].copy()
REC5 = ["PHX-SAN", "HNL-KOA", "SMF-SNA", "HNL-OGG", "MCI-PHX"]
SWAPS = ["OAK-SNA", "ATL-TPA", "AUS-PHX", "PHX-SNA"]

W, H = 680, 410
PL, PR, PT, PB = 58, 28, 76, 48
PW, PH = W - PL - PR, H - PT - PB
XMIN, XMAX = 76.0, 94.0
YMIN, YMAX = -1.0, 8.2

def sx(v): return PL + PW * (v - XMIN) / (XMAX - XMIN)
def sy(v): return PT + PH * (YMAX - v) / (YMAX - YMIN)

svg2 = []
svg2.append(f'<svg class="viz-chart viz-q3-tradeoff" viewBox="0 0 {W} {H}" width="100%" role="img" aria-label="1-aircraft quarterly profit versus Q1 on-time performance across 64 deep-O&amp;D routes" xmlns="http://www.w3.org/2000/svg">')
svg2.append('''<style>
  .viz-q3-tradeoff { font-family: system-ui, -apple-system, "Segoe UI", sans-serif; }
  .viz-q3-tradeoff .t { font-size: 13.5px; font-weight: 700; fill: #0b0b0b; }
  .viz-q3-tradeoff .st { font-size: 11px; fill: #52514e; }
  .viz-q3-tradeoff .ax { font-size: 10.5px; fill: #52514e; font-variant-numeric: tabular-nums; }
  .viz-q3-tradeoff .ax-lbl { font-size: 11px; fill: #52514e; font-weight: 600; }
  .viz-q3-tradeoff .lbl { font-size: 10.5px; fill: #0b0b0b; font-weight: 600; }
  .viz-q3-tradeoff .lbl-m { font-size: 10px; fill: #52514e; }
  .viz-q3-tradeoff .leg { font-size: 10.5px; fill: #52514e; }
</style>''')
svg2.append(f'<rect x="0" y="0" width="{W}" height="{H}" fill="#ffffff"/>')
# Title & subtitle (neutral descriptor)
svg2.append('<text x="16" y="20" class="t">1-aircraft quarterly profit ($M) vs. Q1 on-time performance (%)</text>')
svg2.append('<text x="16" y="36" class="st">64 deep-demand non-FAA-Level-3 routes (65% LF, challenger fares) plus hub &amp; scale contrasts</text>')
# Legend row (generous non-overlapping spacing)
ly = 56
svg2.append(f'<circle cx="22" cy="{ly-3}" r="5" fill="#eb6834" stroke="#ffffff" stroke-width="1.5"/>')
svg2.append(f'<text x="31" y="{ly}" class="leg">Recommended 5</text>')
svg2.append(f'<circle cx="142" cy="{ly-3}" r="4.5" fill="#2a78d6" stroke="#ffffff" stroke-width="1.5"/>')
svg2.append(f'<text x="151" y="{ly}" class="leg">Key swap-ins</text>')
svg2.append(f'<circle cx="244" cy="{ly-3}" r="4" fill="#898781" fill-opacity="0.55"/>')
svg2.append(f'<text x="253" y="{ly}" class="leg">Other eligible (n=55)</text>')
svg2.append(f'<circle cx="386" cy="{ly-3}" r="4.5" fill="#ffffff" stroke="#898781" stroke-width="1.8"/>')
svg2.append(f'<text x="395" y="{ly}" class="leg">Excluded contrast (pooled \u2192 challenger)</text>')

# Horizontal hairline gridlines
for yv in [0, 2, 4, 6, 8]:
    yy = sy(yv)
    stroke = "#c3c2b7" if yv == 0 else "#e1e0d9"
    sw = "1.2" if yv == 0 else "1"
    svg2.append(f'<line x1="{PL}" y1="{yy:.1f}" x2="{W-PR}" y2="{yy:.1f}" stroke="{stroke}" stroke-width="{sw}"/>')
    svg2.append(f'<text x="{PL-8}" y="{yy+3.5:.1f}" class="ax" text-anchor="end">${yv}M</text>')

# X-axis ticks & OTP median screen vertical line (78.1%)
for xv in [78, 82, 86, 90, 94]:
    xx = sx(xv)
    svg2.append(f'<line x1="{xx:.1f}" y1="{H-PB}" x2="{xx:.1f}" y2="{H-PB+4}" stroke="#c3c2b7" stroke-width="1"/>')
    svg2.append(f'<text x="{xx:.1f}" y="{H-PB+17}" class="ax" text-anchor="middle">{xv}%</text>')
svg2.append(f'<line x1="{PL}" y1="{H-PB}" x2="{W-PR}" y2="{H-PB}" stroke="#c3c2b7" stroke-width="1"/>')
svg2.append(f'<text x="{PL + PW/2:.1f}" y="{H-10}" class="ax-lbl" text-anchor="middle">Q1 2019 On-Time Performance (% flights &lt;=15 min delay)</text>')
svg2.append(f'<text x="15" y="{PT + PH/2:.1f}" class="ax-lbl" text-anchor="middle" transform="rotate(-90 15 {PT + PH/2:.1f})">1-Aircraft Qtr Profit ($M)</text>')

# Vertical screen line at 78.1%
x78 = sx(78.1)
svg2.append(f'<line x1="{x78:.1f}" y1="{PT}" x2="{x78:.1f}" y2="{H-PB}" stroke="#898781" stroke-width="1" stroke-dasharray="3,3"/>')
svg2.append(f'<text x="{x78+4:.1f}" y="{PT+11}" class="lbl-m" text-anchor="start">78.1% OTP screen</text>')

# 1. Background other eligible routes (55 dots)
for _, r in elig_df[~elig_df["route"].isin(REC5 + SWAPS)].iterrows():
    cx, cy = sx(r["otp_rate"] * 100), sy(r["qtr_chall_nls"] / 1e6)
    if PL <= cx <= W - PR and PT <= cy <= H - PB:
        svg2.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="3.6" fill="#898781" fill-opacity="0.45" stroke="#ffffff" stroke-width="1"/>')

# 2. Fortress-hub pooled-to-challenger arrows & scale contrasts (ATL-RDU, ATL-MSP, JFK-LAX)
contrasts = [
    ("ATL-RDU", "ATL\u2013RDU"),
    ("ATL-MSP", "ATL\u2013MSP"),
    ("JFK-LAX", "JFK\u2013LAX"),
]
for code, lbl in contrasts:
    row = m[m["route"] == code].iloc[0]
    cx = sx(row["otp_rate"] * 100)
    cy_pool = sy(row["qtr_pool_nls"] / 1e6)
    cy_ch = sy(row["qtr_chall_nls"] / 1e6)
    # Dashed drop arrow from pooled to challenger
    svg2.append(f'<line x1="{cx:.1f}" y1="{cy_pool+4:.1f}" x2="{cx:.1f}" y2="{cy_ch-5:.1f}" stroke="#898781" stroke-width="1.3" stroke-dasharray="3,2"/>')
    # Arrowhead at challenger end
    svg2.append(f'<path d="M {cx-3.2:.1f},{cy_ch-8:.1f} L {cx:.1f},{cy_ch-3.5:.1f} L {cx+3.2:.1f},{cy_ch-8:.1f}" fill="none" stroke="#898781" stroke-width="1.3"/>')
    # Pooled hollow circle
    svg2.append(f'<circle cx="{cx:.1f}" cy="{cy_pool:.1f}" r="4.2" fill="#ffffff" stroke="#898781" stroke-width="1.6"/>')
    # Challenger solid muted circle
    svg2.append(f'<circle cx="{cx:.1f}" cy="{cy_ch:.1f}" r="4.5" fill="#898781" stroke="#ffffff" stroke-width="1.5"/>')

# Careful manual label placement for contrasts (zero overlap!)
r_rdu = m[m["route"] == "ATL-RDU"].iloc[0]
svg2.append(f'<text x="{sx(r_rdu["otp_rate"]*100)+8:.1f}" y="{sy(r_rdu["qtr_pool_nls"]/1e6)+3:.1f}" class="lbl-m" text-anchor="start">ATL\u2013RDU pooled ($7.7M)</text>')
svg2.append(f'<text x="{sx(r_rdu["otp_rate"]*100)-8:.1f}" y="{sy(r_rdu["qtr_chall_nls"]/1e6)+3:.1f}" class="lbl-m" text-anchor="end">ATL\u2013RDU at WN ($3.7M)</text>')

r_msp = m[m["route"] == "ATL-MSP"].iloc[0]
svg2.append(f'<text x="{sx(r_msp["otp_rate"]*100)-4:.1f}" y="{sy(r_msp["qtr_pool_nls"]/1e6)-9:.1f}" class="lbl-m" text-anchor="end">ATL\u2013MSP pooled ($4.1M)</text>')
svg2.append(f'<text x="{sx(r_msp["otp_rate"]*100)+8:.1f}" y="{sy(r_msp["qtr_chall_nls"]/1e6)+3.5:.1f}" class="lbl-m" text-anchor="start">ATL\u2013MSP at WN (-$0.4M)</text>')

r_jfk = m[m["route"] == "JFK-LAX"].iloc[0]
svg2.append(f'<text x="{sx(r_jfk["otp_rate"]*100)+8:.1f}" y="{sy(r_jfk["qtr_chall_nls"]/1e6)+3:.1f}" class="lbl-m" text-anchor="start">JFK\u2013LAX ($0.3M / 80 yrs)</text>')

# 3. Key swap-ins (blue)
swap_offsets = {
    "OAK-SNA": (8, 3, "start", "OAK\u2013SNA ($2.7M)"),
    "ATL-TPA": (8, 3.5, "start", "ATL\u2013TPA ($2.5M)"),
    "AUS-PHX": (8, -7, "start", "AUS\u2013PHX ($2.5M)"),
    "PHX-SNA": (8, 14, "start", "PHX\u2013SNA ($2.3M; $5.1M paid)"),
}
for code in SWAPS:
    row = m[m["route"] == code].iloc[0]
    cx, cy = sx(row["otp_rate"] * 100), sy(row["qtr_chall_nls"] / 1e6)
    dx, dy, anch, txt = swap_offsets[code]
    svg2.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="5.2" fill="#2a78d6" stroke="#ffffff" stroke-width="1.8"/>')
    svg2.append(f'<text x="{cx+dx:.1f}" y="{cy+dy:.1f}" class="lbl-m" text-anchor="{anch}">{txt}</text>')

# 4. Recommended 5 picks (orange — foreground layer!)
rec_offsets = {
    "PHX-SAN": (9, 4, "start", "PHX\u2013SAN ($6.1M)"),
    "HNL-KOA": (-10, -8, "end", "HNL\u2013KOA ($4.5M)"),
    "SMF-SNA": (9, -6, "start", "SMF\u2013SNA ($4.1M)"),
    "HNL-OGG": (-10, 14, "end", "HNL\u2013OGG ($3.9M)"),
    "MCI-PHX": (9, -9, "start", "MCI\u2013PHX ($2.9M*)"),
}
for code in REC5:
    row = m[m["route"] == code].iloc[0]
    cx, cy = sx(row["otp_rate"] * 100), sy(row["qtr_chall_nls"] / 1e6)
    dx, dy, anch, txt = rec_offsets[code]
    svg2.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="6.5" fill="#eb6834" stroke="#ffffff" stroke-width="2"/>')
    svg2.append(f'<text x="{cx+dx:.1f}" y="{cy+dy:.1f}" class="lbl" text-anchor="{anch}">{txt}</text>')

svg2.append('</svg>')
(CHARTS_DIR / "chart_q3_tradeoff.svg").write_text("\n".join(svg2))

# ==============================================================================
# CHART 3: BESPOKE DUMBBELL/RANGE — PAYBACK YEARS ACROSS SCENARIOS (Q4)
# ==============================================================================
stress = pd.DataFrame(data["q4_stress_matrix"])
rec5 = data["q3_q4_recommended_5"]

W3, H3 = 680, 315
PL3, PR3, PT3, PB3 = 112, 30, 74, 46
PW3 = W3 - PL3 - PR3
XMIN3, XMAX3 = 0.0, 20.0
ROW_H = 39

def x3(v): return PL3 + PW3 * (v - XMIN3) / (XMAX3 - XMIN3)

svg3 = []
svg3.append(f'<svg class="viz-chart viz-q4-payback" viewBox="0 0 {W3} {H3}" width="100%" role="img" aria-label="Years to recover 90 million dollar aircraft cost across demand scenarios for the 5 recommended routes" xmlns="http://www.w3.org/2000/svg">')
svg3.append('''<style>
  .viz-q4-payback { font-family: system-ui, -apple-system, "Segoe UI", sans-serif; }
  .viz-q4-payback .t { font-size: 13.5px; font-weight: 700; fill: #0b0b0b; }
  .viz-q4-payback .st { font-size: 11px; fill: #52514e; }
  .viz-q4-payback .ax { font-size: 10.5px; fill: #52514e; font-variant-numeric: tabular-nums; }
  .viz-q4-payback .ax-lbl { font-size: 11px; fill: #52514e; font-weight: 600; }
  .viz-q4-payback .rlbl { font-size: 11.5px; fill: #0b0b0b; font-weight: 600; }
  .viz-q4-payback .vlbl { font-size: 10.5px; fill: #0b0b0b; font-weight: 600; }
  .viz-q4-payback .vlbl-m { font-size: 10px; fill: #52514e; }
  .viz-q4-payback .leg { font-size: 10.5px; fill: #52514e; }
</style>''')
svg3.append(f'<rect x="0" y="0" width="{W3}" height="{H3}" fill="#ffffff"/>')
svg3.append('<text x="16" y="20" class="t">Calendar years to recover $90M upfront aircraft cost by scenario</text>')
svg3.append('<text x="16" y="36" class="st">Recommended 5 routes (challenger fares, fitted tail utilization); base round-trip flights to breakeven labeled</text>')

# Legend
ly3 = 56
svg3.append(f'<circle cx="22" cy="{ly3-3}" r="4.5" fill="#2a78d6" stroke="#ffffff" stroke-width="1.5"/>')
svg3.append(f'<text x="31" y="{ly3}" class="leg">Upside (75% LF)</text>')
svg3.append(f'<polygon points="134,{ly3-8} 139,{ly3-3} 134,{ly3+2} 129,{ly3-3}" fill="#ffffff" stroke="#2a78d6" stroke-width="1.8"/>')
svg3.append(f'<text x="144" y="{ly3}" class="leg">Demand-capped HA upside</text>')
svg3.append(f'<circle cx="304" cy="{ly3-3}" r="5.5" fill="#eb6834" stroke="#ffffff" stroke-width="1.5"/>')
svg3.append(f'<text x="314" y="{ly3}" class="leg">Base (65% LF)</text>')
svg3.append(f'<circle cx="408" cy="{ly3-3}" r="4.5" fill="#898781" stroke="#ffffff" stroke-width="1.5"/>')
svg3.append(f'<text x="417" y="{ly3}" class="leg">Stress (-20% fare, 65% LF)</text>')

# Vertical gridlines
y_top = PT3
y_bot = PT3 + ROW_H * len(rec5)
for xv in [0, 5, 10, 15, 20]:
    xx = x3(xv)
    if xv == 10:
        svg3.append(f'<line x1="{xx:.1f}" y1="{y_top-4}" x2="{xx:.1f}" y2="{y_bot+4}" stroke="#898781" stroke-width="1.2" stroke-dasharray="3,3"/>')
        svg3.append(f'<text x="{xx+4:.1f}" y="{y_top+7}" class="vlbl-m" text-anchor="start">10-yr trigger</text>')
    else:
        svg3.append(f'<line x1="{xx:.1f}" y1="{y_top}" x2="{xx:.1f}" y2="{y_bot}" stroke="#e1e0d9" stroke-width="1"/>')
    svg3.append(f'<text x="{xx:.1f}" y="{y_bot+18}" class="ax" text-anchor="middle">{xv} yrs</text>')
svg3.append(f'<line x1="{PL3}" y1="{y_bot}" x2="{W3-PR3}" y2="{y_bot}" stroke="#c3c2b7" stroke-width="1"/>')
svg3.append(f'<text x="{PL3 + PW3/2:.1f}" y="{H3-8}" class="ax-lbl" text-anchor="middle">Payback horizon on $90M aircraft (calendar years)</text>')

for idx, r in enumerate(rec5):
    code = r["route"]
    yc = PT3 + idx * ROW_H + ROW_H / 2.0 + 3
    s_sub = stress[stress["route"] == code].set_index("scenario")
    y_up = float(s_sub.loc["Upside (0% fare, 75% LF)", "be_yrs"])
    y_base = float(r["be_yrs_65"])
    y_st = float(s_sub.loc["Moderate Compression (-20% fare, 65% LF)", "be_yrs"])
    y_ha = r["be_yrs_ha_capped"]
    be_rts = r["be_rts_65"]

    lbl = code.replace("-", "\u2013") + (" *" if code == "MCI-PHX" else "")
    svg3.append(f'<text x="{PL3-10}" y="{yc+4:.1f}" class="rlbl" text-anchor="end">{lbl}</text>')
    # Range bar
    svg3.append(f'<line x1="{x3(y_up):.1f}" y1="{yc:.1f}" x2="{x3(y_st):.1f}" y2="{yc:.1f}" stroke="#c3c2b7" stroke-width="3" stroke-linecap="round"/>')
    # Upside dot
    svg3.append(f'<circle cx="{x3(y_up):.1f}" cy="{yc:.1f}" r="5" fill="#2a78d6" stroke="#ffffff" stroke-width="1.8"/>')
    svg3.append(f'<text x="{x3(y_up)-7:.1f}" y="{yc+3.5:.1f}" class="vlbl-m" text-anchor="end">{y_up:.1f}</text>')
    # Hawaii demand-capped diamond
    if y_ha is not None:
        hx = x3(y_ha)
        svg3.append(f'<polygon points="{hx:.1f},{yc-5.5:.1f} {hx+5.5:.1f},{yc:.1f} {hx:.1f},{yc+5.5:.1f} {hx-5.5:.1f},{yc:.1f}" fill="#ffffff" stroke="#2a78d6" stroke-width="1.8"/>')
    # Stress dot
    svg3.append(f'<circle cx="{x3(y_st):.1f}" cy="{yc:.1f}" r="5" fill="#898781" stroke="#ffffff" stroke-width="1.8"/>')
    svg3.append(f'<text x="{x3(y_st)+8:.1f}" y="{yc+3.5:.1f}" class="vlbl-m" text-anchor="start">{y_st:.1f} yrs</text>')
    # Base dot (foreground)
    bx = x3(y_base)
    svg3.append(f'<circle cx="{bx:.1f}" cy="{yc:.1f}" r="6.2" fill="#eb6834" stroke="#ffffff" stroke-width="2"/>')
    # Place base label cleanly above dot so it never collides with range bar or stress dot
    svg3.append(f'<text x="{bx:.1f}" y="{yc-9.5:.1f}" class="vlbl" text-anchor="middle">{y_base:.2f} yrs ({be_rts:,} RTs)</text>')

svg3.append('</svg>')
(CHARTS_DIR / "chart_q4_breakeven.svg").write_text("\n".join(svg3))
print("Successfully generated all 3 charts in", CHARTS_DIR)
