#!/usr/bin/env python3
"""Render the analytical scatter and average trend chart for HAL Light vs. Raw models.

Generates benchmarks/assets/pareto_analytical.svg deterministically using the
Python standard library and checks that no text labels overlap or clip outside
the canvas.

Each dot is an individual isolated run scored on the analytical-only 0-10 scale
(excluding presentation craft completely), with cumulative API costs priced at
standard public token list rates including subagent review passes. Smooth
saturating logistic trend curves summarize the average cost-quality trajectory.
"""

from __future__ import annotations

import html
import math
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT_SVG = ROOT / "assets" / "pareto_analytical.svg"

SVG_W = 760.0
SVG_H = 430.0
PLOT_L = 62.0
PLOT_R = 26.0
PLOT_T = 84.0
PLOT_B = 52.0
PLOT_W = SVG_W - PLOT_L - PLOT_R
PLOT_H = SVG_H - PLOT_T - PLOT_B

X_MIN = 0.90
X_MAX = 60.0
Y_MIN = 3.0
Y_MAX = 10.0

# Verified individual run (cost_usd, analytical_score_10) pairs across the 6 benchmark tasks.
RAW_RUNS: list[tuple[float, float]] = [
    (0.23, 3.13),
    (0.40, 3.56),
    (0.52, 2.81),
    (0.64, 4.56),
    (1.38, 6.56),
    (1.44, 5.56),
    (1.54, 7.69),
    (1.63, 6.25),
    (1.68, 6.00),
    (1.74, 5.06),
    (1.93, 6.50),
    (2.09, 4.69),
    (2.09, 6.19),
    (2.28, 5.38),
    (2.37, 5.56),
    (2.60, 4.69),
    (2.69, 7.25),
    (2.76, 5.00),
    (2.84, 5.06),
    (3.06, 6.31),
    (3.10, 6.56),
    (3.18, 8.75),
    (3.68, 5.94),
    (3.68, 7.25),
    (3.70, 3.94),
    (4.03, 7.63),
    (4.07, 6.06),
    (4.16, 8.38),
    (4.26, 7.75),
    (4.96, 5.31),
    (5.57, 5.75),
    (9.03, 5.50),
    (12.13, 8.13),
    (12.68, 8.75),
    (19.15, 8.56),
    (21.15, 7.06),
    (22.08, 9.13),
    (27.82, 8.63),
]

HAL_RUNS: list[tuple[float, float]] = [
    (0.39, 4.75),
    (0.58, 3.13),
    (1.00, 5.00),
    (2.51, 8.30),
    (2.77, 5.80),
    (2.81, 8.75),
    (3.43, 8.44),
    (3.44, 7.50),
    (3.95, 7.44),
    (4.48, 7.13),
    (4.49, 6.75),
    (5.26, 8.95),
    (5.71, 7.25),
    (7.05, 8.75),
    (8.55, 9.00),
    (9.38, 9.69),
    (10.33, 8.75),
    (10.84, 9.63),
    (12.02, 8.75),
    (12.10, 9.10),
    (12.65, 9.19),
    (13.36, 9.44),
    (13.42, 8.50),
    (15.16, 8.06),
    (15.91, 7.31),
    (19.17, 9.31),
    (20.86, 9.63),
    (21.42, 7.40),
    (40.52, 9.38),
]

# Palette validated with validate_palette.py "#2a78d6,#52514e" --mode light --pairs all --allow-neutral
C_HAL = "#2A78D6"
C_HAL_DARK = "#1C5CAB"
C_RAW = "#52514E"
C_INK = "#222222"
C_AXIS_TXT = "#72706B"
C_GRID = "#E6E4DE"
C_AXIS_LINE = "#C3C2B7"
C_BG = "#FFFFFF"


@dataclass(frozen=True)
class LabelBox:
    name: str
    x0: float
    y0: float
    x1: float
    y1: float


def sx(cost: float) -> float:
    lo, hi = math.log10(X_MIN), math.log10(X_MAX)
    return PLOT_L + (math.log10(cost) - lo) / (hi - lo) * PLOT_W


def sy(score: float) -> float:
    return PLOT_T + (Y_MAX - score) / (Y_MAX - Y_MIN) * PLOT_H


def eval_logistic(params: tuple[float, float, float, float], cost: float) -> float:
    ymin, ymax, x0, k = params
    return ymin + (ymax - ymin) / (1.0 + math.exp(-k * (math.log10(cost) - x0)))


def invert_logistic(params: tuple[float, float, float, float], target_score: float) -> float:
    ymin, ymax, x0, k = params
    frac = (target_score - ymin) / (ymax - ymin)
    u = x0 - math.log(1.0 / frac - 1.0) / k
    return 10.0**u


def fit_logistic_trend(runs: list[tuple[float, float]], delta: float = 1.0) -> tuple[float, float, float, float]:
    """Fit a smooth saturating 4-parameter logistic trend in log10(cost) via Huber loss."""
    log_runs = [(math.log10(c), y) for c, y in runs]
    best_loss = float("inf")
    best_params = (3.0, 9.0, 0.25, 2.0)

    ymins = [2.2 + 0.1 * i for i in range(16)]
    ymaxs = [8.2 + 0.05 * i for i in range(21)]
    x0s = [-0.40 + 0.04 * i for i in range(35)]
    ks = [1.0 + 0.15 * j for j in range(30)]

    for x0 in x0s:
        for k in ks:
            sigmoids = [1.0 / (1.0 + math.exp(-k * (u - x0))) for u, _ in log_runs]
            for ymin in ymins:
                for ymax in ymaxs:
                    span = ymax - ymin
                    loss = 0.0
                    for (_, y), sig in zip(log_runs, sigmoids):
                        ar = abs(y - (ymin + span * sig))
                        loss += 0.5 * ar * ar if ar <= delta else delta * (ar - 0.5 * delta)
                    if loss < best_loss:
                        best_loss = loss
                        best_params = (ymin, ymax, x0, k)
    return best_params


def build_trend_path(
    params: tuple[float, float, float, float],
    c_min: float,
    c_max: float,
    steps: int = 60,
) -> str:
    lo, hi = math.log10(c_min), math.log10(c_max)
    cmds: list[str] = []
    for idx in range(steps):
        u = lo + (hi - lo) * idx / (steps - 1)
        c = 10.0**u
        y = eval_logistic(params, c)
        prefix = "M" if idx == 0 else "L"
        cmds.append(f"{prefix}{sx(c):.1f},{sy(y):.1f}")
    return " ".join(cmds)


def estimate_label_box(
    name: str,
    text: str,
    x: float,
    y: float,
    font_size: float,
    anchor: str,
    pad: float = 2.0,
) -> LabelBox:
    """Conservative axis-aligned bounding box estimate for sans-serif text."""
    width = len(text) * font_size * 0.56
    height = font_size * 1.15
    if anchor == "start":
        x0, x1 = x, x + width
    elif anchor == "end":
        x0, x1 = x - width, x
    else:
        x0, x1 = x - width / 2.0, x + width / 2.0
    y0, y1 = y - height * 0.82, y + height * 0.25
    return LabelBox(name, x0 - pad, y0 - pad, x1 + pad, y1 + pad)


def check_no_overlaps(boxes: list[LabelBox]) -> list[str]:
    """Return any overlap or out-of-bounds faults across text label boxes."""
    faults: list[str] = []
    for box in boxes:
        if box.x0 < 2.0 or box.x1 > SVG_W - 2.0 or box.y0 < 2.0 or box.y1 > SVG_H - 2.0:
            faults.append(f"Out of bounds: {box.name} ({box.x0:.1f},{box.y0:.1f})-({box.x1:.1f},{box.y1:.1f})")
    for i, a in enumerate(boxes):
        for b in boxes[i + 1 :]:
            if a.x0 < b.x1 and a.x1 > b.x0 and a.y0 < b.y1 and a.y1 > b.y0:
                faults.append(f"Overlap: {a.name} vs {b.name}")
    return faults


def render_svg() -> tuple[str, list[LabelBox]]:
    raw_params = fit_logistic_trend(RAW_RUNS)
    hal_params = fit_logistic_trend(HAL_RUNS)

    raw_cmax = max(c for c, _ in RAW_RUNS)
    hal_cmax = max(c for c, _ in HAL_RUNS)
    raw_path = build_trend_path(raw_params, 1.0, raw_cmax)
    hal_path = build_trend_path(hal_params, 1.0, hal_cmax)

    parts: list[str] = []
    boxes: list[LabelBox] = []

    def add_text(
        name: str,
        text: str,
        x: float,
        y: float,
        *,
        size: float,
        fill: str,
        weight: int = 600,
        anchor: str = "start",
        halo: bool = False,
        track_box: bool = True,
    ) -> None:
        halo_attr = ' stroke="#FFFFFF" stroke-width="4" paint-order="stroke fill"' if halo else ""
        parts.append(
            f'  <text x="{x:.1f}" y="{y:.1f}" fill="{fill}" font-size="{size:.1f}" '
            f'font-weight="{weight}" text-anchor="{anchor}"{halo_attr}>{html.escape(text)}</text>'
        )
        if track_box:
            boxes.append(estimate_label_box(name, text, x, y, size, anchor))

    parts.append(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {int(SVG_W)} {int(SVG_H)}" '
        f'width="{int(SVG_W)}" height="{int(SVG_H)}" role="img" '
        f'aria-label="Analytical score out of 10 versus API cost per run for HAL Light versus raw models">'
    )
    parts.append(
        "  <style>"
        'text { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Helvetica, Arial, sans-serif; }'
        "</style>"
    )
    parts.append(
        f'  <rect x="0.5" y="0.5" width="{SVG_W - 1:.1f}" height="{SVG_H - 1:.1f}" '
        f'rx="6" fill="{C_BG}" stroke="{C_GRID}" stroke-width="1"/>'
    )

    # Title and subtitle
    add_text(
        "title",
        "Analytical Score vs. API Cost per Run",
        18.0,
        26.0,
        size=15.0,
        fill=C_INK,
        weight=700,
    )
    add_text(
        "subtitle",
        "Individual runs (dots) and smooth average trend across 6 analytical tasks",
        18.0,
        47.0,
        size=11.0,
        fill=C_AXIS_TXT,
        weight=400,
    )

    # Legend (2 items)
    parts.append(f'  <line x1="18.0" y1="67.0" x2="42.0" y2="67.0" stroke="{C_HAL_DARK}" stroke-width="3.0"/>')
    parts.append(
        f'  <circle cx="30.0" cy="67.0" r="4.4" fill="{C_HAL}" stroke="{C_BG}" stroke-width="1.2"/>'
    )
    add_text("leg_hal", "HAL Light (Structured Workflow)", 49.0, 71.0, size=11.2, fill=C_INK, weight=700)

    parts.append(
        f'  <line x1="252.0" y1="67.0" x2="276.0" y2="67.0" stroke="{C_RAW}" '
        f'stroke-width="2.4" stroke-dasharray="5,3"/>'
    )
    parts.append(
        f'  <circle cx="264.0" cy="67.0" r="4.2" fill="{C_RAW}" stroke="{C_BG}" stroke-width="1.2"/>'
    )
    add_text("leg_raw", "Raw Models (No Harness)", 283.0, 71.0, size=11.2, fill=C_INK, weight=700)

    # Y gridlines and tick labels
    for tick in (3, 4, 6, 8, 10):
        yy = sy(float(tick))
        stroke = C_AXIS_LINE if tick == 3 else C_GRID
        parts.append(
            f'  <line x1="{PLOT_L:.1f}" y1="{yy:.1f}" x2="{PLOT_L + PLOT_W:.1f}" y2="{yy:.1f}" '
            f'stroke="{stroke}" stroke-width="1"/>'
        )
        if tick >= 4:
            add_text(
                f"ytick_{tick}",
                str(tick),
                PLOT_L - 10.0,
                yy + 4.0,
                size=10.8,
                fill=C_AXIS_TXT,
                weight=400,
                anchor="end",
                track_box=False,
            )

    # Left Y-axis border line and X log-scale gridlines / tick labels
    parts.append(
        f'  <line x1="{PLOT_L:.1f}" y1="{PLOT_T:.1f}" x2="{PLOT_L:.1f}" y2="{PLOT_T + PLOT_H:.1f}" '
        f'stroke="{C_AXIS_LINE}" stroke-width="1"/>'
    )
    for tick in (1, 2, 5, 10, 20, 40):
        xx = sx(float(tick))
        tick_lbl = f"${tick}"
        parts.append(
            f'  <line x1="{xx:.1f}" y1="{PLOT_T:.1f}" x2="{xx:.1f}" y2="{PLOT_T + PLOT_H:.1f}" '
            f'stroke="{C_GRID}" stroke-width="1"/>'
        )
        add_text(
            f"xtick_{tick}",
            tick_lbl,
            xx,
            PLOT_T + PLOT_H + 18.0,
            size=10.8,
            fill=C_AXIS_TXT,
            weight=400,
            anchor="middle",
            track_box=False,
        )

    # Axis titles
    parts.append(
        f'  <text x="18.0" y="{PLOT_T + PLOT_H / 2.0:.1f}" '
        f'transform="rotate(-90, 18.0, {PLOT_T + PLOT_H / 2.0:.1f})" '
        f'fill="{C_INK}" font-size="11.6" font-weight="700" text-anchor="middle">'
        f"Analytical Score (/10)</text>"
    )
    add_text(
        "x_title",
        "API Cost per Run (USD, log scale)",
        PLOT_L + PLOT_W / 2.0,
        SVG_H - 12.0,
        size=11.4,
        fill=C_RAW,
        weight=700,
        anchor="middle",
        track_box=False,
    )

    # Individual run dots (>= $1/run) — one uniform color per series
    for cost, score in RAW_RUNS:
        if cost < 1.0:
            continue
        parts.append(
            f'  <circle cx="{sx(cost):.1f}" cy="{sy(score):.1f}" r="4.2" '
            f'fill="{C_RAW}" fill-opacity="0.58" stroke="{C_BG}" stroke-width="1.1"/>'
        )
    for cost, score in HAL_RUNS:
        if cost < 1.0:
            continue
        parts.append(
            f'  <circle cx="{sx(cost):.1f}" cy="{sy(score):.1f}" r="4.4" '
            f'fill="{C_HAL}" fill-opacity="0.74" stroke="{C_BG}" stroke-width="1.1"/>'
        )

    # Smooth illustrative average trend overlays (white knockout under-stroke + curve)
    parts.append(
        f'  <path d="{raw_path}" fill="none" stroke="{C_BG}" '
        f'stroke-width="4.8" stroke-opacity="0.80" stroke-linecap="round"/>'
    )
    parts.append(
        f'  <path d="{raw_path}" fill="none" stroke="{C_RAW}" '
        f'stroke-width="2.5" stroke-dasharray="6,4" stroke-linecap="round"/>'
    )
    parts.append(
        f'  <path d="{hal_path}" fill="none" stroke="{C_BG}" '
        f'stroke-width="5.4" stroke-opacity="0.82" stroke-linecap="round"/>'
    )
    parts.append(
        f'  <path d="{hal_path}" fill="none" stroke="{C_HAL_DARK}" '
        f'stroke-width="3.2" stroke-linecap="round"/>'
    )

    # Horizontal cost-savings bridge between Raw avg. and HAL avg. at 8.25/10 (~76% lower cost)
    bridge_score = 8.25
    xb0 = sx(invert_logistic(hal_params, bridge_score))
    xb1 = sx(invert_logistic(raw_params, bridge_score))
    yb = sy(bridge_score)
    parts.append(
        f'  <line x1="{xb0 + 7.0:.1f}" y1="{yb:.1f}" x2="{xb1 - 3.0:.1f}" y2="{yb:.1f}" '
        f'stroke="{C_BG}" stroke-width="3.6" stroke-opacity="0.82"/>'
    )
    parts.append(
        f'  <line x1="{xb0 + 7.0:.1f}" y1="{yb:.1f}" x2="{xb1 - 3.0:.1f}" y2="{yb:.1f}" '
        f'stroke="{C_HAL_DARK}" stroke-width="1.5" stroke-dasharray="4,3"/>'
    )
    parts.append(
        f'  <circle cx="{xb1:.1f}" cy="{yb:.1f}" r="2.6" '
        f'fill="{C_RAW}" stroke="{C_BG}" stroke-width="1.0"/>'
    )
    parts.append(
        f'  <polygon points="{xb0 + 2.0:.1f},{yb:.1f} '
        f'{xb0 + 8.5:.1f},{yb - 3.4:.1f} '
        f'{xb0 + 8.5:.1f},{yb + 3.4:.1f}" fill="{C_HAL_DARK}"/>'
    )
    add_text(
        "bridge_callout",
        "Same score at ~75% lower cost",
        403.0,
        yb + 14.0,
        size=9.9,
        fill=C_HAL_DARK,
        weight=700,
        anchor="middle",
        halo=True,
    )

    # Direct end-labels at the right tip of each average curve
    raw_end_y = eval_logistic(raw_params, raw_cmax)
    hal_end_y = eval_logistic(hal_params, hal_cmax)
    add_text(
        "lbl_hal_avg",
        "HAL avg.",
        sx(hal_cmax) + 6.0,
        sy(hal_end_y) + 4.0,
        size=10.6,
        fill=C_HAL_DARK,
        weight=700,
        anchor="start",
        halo=True,
    )
    add_text(
        "lbl_raw_avg",
        "Raw avg.",
        sx(raw_cmax) + 7.0,
        sy(raw_end_y) + 4.0,
        size=10.6,
        fill=C_RAW,
        weight=700,
        anchor="start",
        halo=True,
    )

    parts.append("</svg>\n")
    return "\n".join(parts), boxes


def main() -> int:
    svg, boxes = render_svg()
    faults = check_no_overlaps(boxes)
    if faults:
        for fault in faults:
            print(f"ERROR: {fault}")
        return 1
    OUT_SVG.parent.mkdir(parents=True, exist_ok=True)
    OUT_SVG.write_text(svg, encoding="utf-8")
    print(f"Wrote {OUT_SVG} ({len(boxes)} labels checked, 0 collisions)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
