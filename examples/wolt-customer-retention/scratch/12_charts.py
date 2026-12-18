"""Bespoke light-mode SVG charts for the brief (heatmaps + pooled curves), from saved outputs."""

import pandas as pd

RUN = "."
cells = pd.read_csv(f"{RUN}/scratch/out/retention_cells.csv", parse_dates=["cohort_month", "activity_month"])
pooled = pd.read_csv(f"{RUN}/scratch/out/retention_pooled_excl_oct.csv")

FONT = 'font-family="-apple-system, BlinkMacSystemFont, \'Segoe UI\', Helvetica, Arial, sans-serif"'
INK, INK2, MUTED, GRID, SURF = "#0b0b0b", "#52514e", "#72706b", "#e1e0d9", "#fcfcfb"
BLUE, ORANGE = "#2a78d6", "#eb6834"
BINS = [(0.15, "#cde2fb", INK), (0.20, "#b7d3f6", INK), (0.25, "#9ec5f4", INK), (0.30, "#86b6ef", INK),
        (0.35, "#6da7ec", INK), (0.45, "#256abf", "#ffffff"), (9.0, "#184f95", "#ffffff")]
BIN_LABELS = ["<15%", "15–20", "20–25", "25–30", "30–35", "35–45", "≥45%"]
PARTIAL = "#f0efec"
MON = {3: "Mar", 4: "Apr", 5: "May", 6: "Jun", 7: "Jul", 8: "Aug", 9: "Sep"}


def esc(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def fill_for(v):
    for hi, f, t in BINS:
        if v < hi:
            return f, t
    return BINS[-1][1], BINS[-1][2]


def text(x, y, s, size=11, fill=INK, anchor="start", weight="400"):
    return f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" text-anchor="{anchor}" font-weight="{weight}">{esc(s)}</text>'


def heat_panel(line, col, x0, y0, cw, ch, label_w, heading=None):
    """One cohort triangle. Returns (svg parts, height used)."""
    parts = []
    y = y0
    if heading:
        parts.append(text(x0, y + 12, heading, 12, INK, weight="700"))
        y += 22
    # column headers
    for k in range(1, 8):
        lab = f"Month {k}" if k > 1 else "Month 1*"
        parts.append(text(x0 + label_w + (k - 0.5) * cw, y + 11, lab, 10.5, INK2, "middle", "600"))
    y += 18
    d = cells[cells.cohort_product_line == line].sort_values(["cohort_month", "month_number"])
    for cm, g in d.groupby("cohort_month"):
        n = int(g.cohort_users.iloc[0])
        partial_cohort = not bool(g.cohort_month_complete.iloc[0])
        lab = f"{MON[cm.month]} 2020{'†' if partial_cohort else ''}"
        parts.append(text(x0, y + ch / 2 + 1, lab, 11, INK, weight="600"))
        parts.append(text(x0 + 66, y + ch / 2 + 1, f"n={n:,}", 10.5, MUTED))
        for _, r in g.iterrows():
            k = int(r.month_number)
            cx = x0 + label_w + (k - 1) * cw
            if not r.month_fully_observed:
                parts.append(f'<rect x="{cx + 1:.1f}" y="{y + 1:.1f}" width="{cw - 2:.1f}" height="{ch - 2:.1f}" fill="{PARTIAL}"/>')
                parts.append(text(cx + cw / 2, y + ch / 2 + 4, "n/a", 10.5, MUTED, "middle"))
                continue
            v = float(r[col])
            f, t = fill_for(v)
            parts.append(f'<rect x="{cx + 1:.1f}" y="{y + 1:.1f}" width="{cw - 2:.1f}" height="{ch - 2:.1f}" fill="{f}"/>')
            if r.is_october_2020:
                parts.append(f'<rect x="{cx + 2.5:.1f}" y="{y + 2.5:.1f}" width="{cw - 5:.1f}" height="{ch - 5:.1f}" fill="none" stroke="{INK}" stroke-width="1.6"/>')
            parts.append(text(cx + cw / 2, y + ch / 2 + 4, f"{100 * v:.0f}%", 11.5, t, "middle", "600"))
        y += ch
    return parts, y - y0


def legend(x0, y0):
    parts = []
    x = x0
    parts.append(text(x, y0 + 10, "Share returning:", 10.5, INK2, weight="600"))
    x += 92
    for (_, f, _), lab in zip(BINS, BIN_LABELS):
        parts.append(f'<rect x="{x:.1f}" y="{y0:.1f}" width="14" height="12" fill="{f}"/>')
        parts.append(text(x + 17, y0 + 10, lab, 10, INK2))
        x += 17 + 6.0 * len(lab) + 10
    y1 = y0 + 20
    parts.append(f'<rect x="{x0 + 0.8:.1f}" y="{y1 + 0.8:.1f}" width="12.4" height="10.4" fill="none" stroke="{INK}" stroke-width="1.6"/>')
    parts.append(text(x0 + 18, y1 + 10, "October 2020 (all cohorts drop together)", 10, INK2))
    parts.append(f'<rect x="{x0 + 232:.1f}" y="{y1:.1f}" width="14" height="12" fill="{PARTIAL}"/>')
    parts.append(text(x0 + 250, y1 + 10, "month only partly in the data", 10, INK2))
    parts.append(text(x0 + 412, y1 + 10, "† cohort covers part of its month", 10, INK2))
    parts.append(text(x0, y1 + 28, "* Month 1 is likely understated: almost no repeat orders appear in the first weeks after a first order.", 10, INK2))
    return parts, 50


def wrap_svg(w, h, parts, title, subtitle, sid, desc):
    head = [text(16, 24, title, 14, INK, weight="700")]
    yy = 42
    for s in subtitle:
        head.append(text(16, yy, s, 11.5, INK2))
        yy += 16
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" role="img" aria-labelledby="{sid}-t {sid}-d" {FONT}>'
            f'<title id="{sid}-t">{esc(title)}</title><desc id="{sid}-d">{esc(desc)}</desc>'
            f'<rect width="{w}" height="{h}" fill="{SURF}"/>' + "".join(head) + "".join(parts) + "</svg>")


# ---- Figure 1: Restaurant
W = 680
CW, CH, LW = 70, 30, 150
p, h = heat_panel("Restaurant", "retention_any_line", 16, 66, CW, CH, LW)
lg, lh = legend(16, 66 + h + 14)
svg1 = wrap_svg(W, 66 + h + 14 + lh + 8, p + lg,
                "Restaurant cohorts: share ordering again, by month since first purchase",
                ["70,822 users whose first purchase was Restaurant · any order on Wolt · Mar–Oct 2020"],
                "fig1", "Cohort heatmap of monthly retention for Restaurant first-purchase cohorts, March to September 2020.")
open(f"{RUN}/scratch/charts/fig1_restaurant_heatmap.svg", "w").write(svg1)

# ---- Figure 2: Retail paired
p1, h1 = heat_panel("Retail store", "retention_any_line", 16, 80, CW, CH, LW, "A · Back on Wolt (any order)")
svg2a = wrap_svg(W, 80 + h1 + 10, p1,
                 "Retail cohorts: share ordering again, by month since first purchase",
                 ["435 users whose first recorded purchase is Retail · cohorts of 20–89 users,",
                  "so a single cell can move by about ±11 points by chance"],
                 "fig2a", "Cohort heatmap for Retail first-purchase cohorts: share returning with any order on Wolt.")
p2, h2 = heat_panel("Retail store", "retention_same_line", 16, 8, CW, CH, LW, "B · Back in Retail (a Retail order)")
lg, lh = legend(16, 8 + h2 + 14)
svg2b = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {8 + h2 + 14 + lh + 8}" width="{W}" role="img" '
         f'aria-labelledby="fig2b-t" {FONT}><title id="fig2b-t">Retail cohorts: share ordering Retail again, by month since first purchase</title>'
         f'<rect width="{W}" height="{8 + h2 + 14 + lh + 8}" fill="{SURF}"/>' + "".join(p2 + lg) + "</svg>")
open(f"{RUN}/scratch/charts/fig2a_retail_any.svg", "w").write(svg2a)
open(f"{RUN}/scratch/charts/fig2b_retail_same.svg", "w").write(svg2b)

# ---- Figure 3: pooled curves (months 1-5, excl. October)
W3, H3 = 680, 360
PL, PR, PT, PB = 58, 170, 74, 46
pw, ph = W3 - PL - PR, H3 - PT - PB
ks = [1, 2, 3, 4, 5]


def X(k):
    return PL + 34 + (pw - 68) * (k - 1) / (len(ks) - 1)


def Y(v):
    return PT + ph * (1 - v / 0.6)


parts = []
# month-1 band
parts.append(f'<rect x="{X(1) - 30:.1f}" y="{PT}" width="60" height="{ph}" fill="{MUTED}" opacity="0.09"/>')
parts.append(text(X(1), PT + 14, "Month 1 likely", 10, INK2, "middle", "600"))
parts.append(text(X(1), PT + 27, "understated", 10, INK2, "middle", "600"))
for t in [0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6]:
    parts.append(f'<line x1="{PL}" y1="{Y(t):.1f}" x2="{PL + pw}" y2="{Y(t):.1f}" stroke="{GRID}" stroke-width="1"/>')
    parts.append(text(PL - 8, Y(t) + 3.5, f"{100 * t:.0f}%", 10.5, MUTED, "end"))
for k in ks:
    parts.append(text(X(k), PT + ph + 18, f"Month {k}", 10.5, MUTED, "middle"))
parts.append(text(PL + pw / 2, PT + ph + 36, "Calendar months after the first-purchase month", 10.5, INK2, "middle"))
parts.append(text(14, PT + ph / 2, "Share of cohort ordering", 10.5, INK2, "middle") .replace("<text ", f'<text transform="rotate(-90 14 {PT + ph / 2:.1f})" '))

series = [
    ("Restaurant", "any", BLUE, None, 0, "Restaurant"),
    ("Retail store", "any", ORANGE, None, -5, "Retail: back on Wolt"),
    ("Retail store", "same", ORANGE, "5,4", 5, "Retail: back in Retail"),
]
ends = []
for line, m, color, dash, off, name in series:
    d = pooled[(pooled.line == line) & (pooled.k.isin(ks))].sort_values("k")
    pts = [(X(int(r.k)) + off, Y(float(r[m]))) for _, r in d.iterrows()]
    path = "M " + " L ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    da = f' stroke-dasharray="{dash}"' if dash else ""
    parts.append(f'<path d="{path}" fill="none" stroke="{color}" stroke-width="2"{da} stroke-linejoin="round"/>')
    for (_, r), (x, y) in zip(d.iterrows(), pts):
        lo, hi = Y(float(r[f"{m}_lo"])), Y(float(r[f"{m}_hi"]))
        parts.append(f'<line x1="{x:.1f}" y1="{lo:.1f}" x2="{x:.1f}" y2="{hi:.1f}" stroke="{color}" stroke-width="1.2" opacity="0.75"/>')
        parts.append(f'<line x1="{x - 3:.1f}" y1="{lo:.1f}" x2="{x + 3:.1f}" y2="{lo:.1f}" stroke="{color}" stroke-width="1.2" opacity="0.75"/>')
        parts.append(f'<line x1="{x - 3:.1f}" y1="{hi:.1f}" x2="{x + 3:.1f}" y2="{hi:.1f}" stroke="{color}" stroke-width="1.2" opacity="0.75"/>')
        hollow = int(r.k) == 1
        parts.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{SURF if hollow else color}" stroke="{color}" stroke-width="2"/>')
    # value labels at month 2 and month 5
    # (dx, dy) offsets per series and month, chosen to avoid whiskers and other lines
    offs = {("Restaurant", 2): (-22, -8), ("Restaurant", 5): (14, 16),
            ("Retail: back on Wolt", 2): (0, -12), ("Retail: back on Wolt", 5): (14, -12),
            ("Retail: back in Retail", 2): (22, 4), ("Retail: back in Retail", 5): (14, 18)}
    for kk in (2, 5):
        r = d[d.k == kk].iloc[0]
        x, y = X(kk) + off, Y(float(r[m]))
        dx, dy = offs[(name, kk)]
        parts.append(text(x + dx, y + dy, f"{100 * float(r[m]):.0f}%", 10.5, color if color == BLUE else "#b3471b", "middle", "700"))
    ends.append((pts[-1][0], pts[-1][1], name, color))
# end labels, de-collided
ends.sort(key=lambda e: e[1])
last = -99
for x, y, name, color in ends:
    yy = max(y + 4, last + 14)
    parts.append(text(x + 30, yy, name, 11, INK2, "start", "600"))
    last = yy
svg3 = wrap_svg(W3, H3, parts,
                "Pooled retention by month since first purchase (October 2020 excluded)",
                ["Users-weighted across cohorts · whiskers = 95% interval · Retail = 435 users whose first",
                 "recorded purchase is Retail · hollow month-1 points are likely lower bounds"],
                "fig3", "Line chart of pooled monthly retention for Restaurant and Retail first-purchase cohorts, months 1 to 5.")
open(f"{RUN}/scratch/charts/fig3_pooled_curves.svg", "w").write(svg3)
print("ok")
