---
name: dataviz
description: >
  Design and render clear, accessible charts for analysis briefs. Use when a brief
  needs inline SVG charts, chart form selection, color palettes, chart anatomy,
  interaction affordances, or visual QA for a quantitative finding.
---

# dataviz

Use this skill before authoring charts in `brief.html` (see the `analyse` skill).
HAL briefs are static: use inline SVG, label the values the reader needs on the
chart, and put the chart's plotted values in a collapsed data table under it (a
`details` element: closed by default, opens without JavaScript; a deck has none).
Read the interaction guidance only for requested interactive outputs;
a brief must not need JavaScript, hover or a browser session to reveal its values.

Adapted from Anthropic's bundled dataviz material; see the repository `NOTICE`.
The upstream material is excluded from HAL Light's Apache-2.0 license.

## What to read

- `references/choosing-a-form.md` — choose whether the finding needs a chart, table,
  stat tile, or another form.
- `references/palette.md` and `references/color-formula.md` — choose chart colors and
  validate them.
- `references/marks-and-anatomy.md` — use the expected mark, axis, label, and annotation
  rules.
- `references/anti-patterns.md` — check for common chart failures before shipping.
- `references/components.md` and `references/interaction.md` — use when the chart needs
  table-view, tooltip, legend, or interaction affordances.

## Semantic palette & series locking

Declare **one restrained semantic palette** for the whole brief or deck up front. For
focal-versus-baseline stories, prefer `<= 2` primary series hues (`"blue"` `#2a78d6`
baseline/reference + `"orange"` `#eb6834` focal/comparison) plus `"muted"` for
non-significant or context-only bars; when `>= 3` real segments must be distinguished,
follow `references/palette.md`'s 3-slot `--pairs all` cap (`"blue"`, `"orange"`, `"aqua"`)
or ordered adjacent bar slots. Custom brand hexes are fine once validated against the
actual tile background (`validate_palette.py "<hexes>" --surface "#ffffff" --mode light`).

**Lock series colors across every chart:** once a cohort, arm, scenario, or benchmark gets
a color on its first appearance, pass that **explicit `"color"`** in `chart_specs.json`
(or bespoke SVG) on every subsequent chart across the main body and appendix — never leave
multi-chart runs on positional slot defaults where a series changes hue when the series
count changes.

## Validation

Built-in default named slots (`"blue"`, `"orange"`, `"aqua"`, `"muted"`, up to 3 chromatic slots for `--pairs all`) are already validated by the test suite — skip `validate_palette.py` when using only those defaults. Run the palette validator only when choosing custom hexes, 4+ all-pairs hues, or custom ordinal ramps:

```bash
uv run .claude/skills/dataviz/scripts/validate_palette.py "#2a78d6,#eb6834,#1baf7a,#eda100,#e87ba4,#008300,#6250d6,#e34948" --mode light
```

Validate the colors actually used, in display order. Use `--pairs all` whenever
any two series can meet, including crossing lines, scatter plots, maps and small
multiples. Pass `--allow-neutral` when pairing categorical colors with a single
muted neutral reference series. The first three default slots pass all-pairs checks in both modes;
for more series, prefer facets or another form. Run each displayed scheme.
Warnings require visible labels, distinct marks or the chart's data table as
specified in the report; an exit code of zero alone does not finish the design.

For a lone status/text color (not a palette), check WCAG text contrast instead:

```bash
uv run .claude/skills/dataviz/scripts/validate_palette.py --contrast "#0b0b0b" "#fcfcfb"
```

For an additional text-legibility measure, use `--apca TEXT BACKGROUND`.
Interpret its signed Lc value with font size and weight; it does not replace
WCAG contrast checks when those criteria are required.

## Rendering the chart

Pick the form from `choosing-a-form.md` and the colors from `palette.md` first, as
above — before either has anything to do with `render.py`. Only once the form is
already decided: if it's one of **line, bar, hbar, waterfall, or combo**, hand the
coordinate math to `scripts/render.py` instead of hand-rolling the SVG path/viewBox
arithmetic yourself. If the data's job calls for something else — a dumbbell/range,
a slope chart, stacked-area, a timeline, a dot plot, or anything else the choosing
table points to — write bespoke inline SVG by hand, following the same mark specs
and palette roles. `render.py` is a shortcut for five recurring shapes, never a
reason to bend a chart into one of them.

`render.py` takes a compact JSON spec per chart (form, title/subtitle, series or
rows, palette slot names, and any annotations) and emits the inline SVG string —
title, gridlines, axis labels, direct end-labels, and the fixed chrome/ink tokens
are all handled for you; the CSS custom properties it emits swap light/dark on
`prefers-color-scheme` automatically. You still choose: the form, which palette
slot each series/bar gets (a name like `"blue"` or `"muted"`, or a literal
already-validated hex), which series to plot, and every title/subtitle/annotation
string.

```bash
uv run .claude/skills/dataviz/scripts/render.py <run>/scratch/chart_specs.json --out-dir <run>/scratch/charts
```

Charts default to dual-scheme (light/dark swap on `prefers-color-scheme`). When a
chart is bound for a one-scheme page — the analyse skill's brief template is
light-only — add `--single-mode light` so the SVG is pinned to that scheme and
can't flip dark on a white page. Hand-written bespoke SVG for such a page should
likewise skip the dark-mode block.

Write your specs to `<run>/scratch/chart_specs.json` (an id-keyed dict of specs is
easiest — one call renders every chart for the brief), then inline the resulting
`<run>/scratch/charts/<id>.svg` files into `brief.html`. A malformed spec — an
unknown `form`, a values array that doesn't match `x`/`categories` in length —
fails loudly naming the problem, rather than emitting a broken chart. See the
`REQUIRED_FIELDS` and the chart functions in `scripts/render.py` for each form's fields.

Axes need no tuning. Gridlines fall on round values (0, 50, 100, 150), a bar axis
starts at zero with no padding below it, and a combo chart's right axis is scaled so
its round values sit on the same gridlines as the left. An explicit `y_domain` (or
`bar_y_domain` / `line_y_domain`) is still honoured and gets round ticks inside it;
reach for one only to hold several charts to a common scale.

SVG text does not wrap. The renderer prints a `warning:` line when a title or
subtitle is probably longer than the chart is wide, when hbar row labels are wider
than `pad_l`, or when axis labels are wider than their slots. These are estimates
from character counts: treat a warning as "shorten this or look at it", and no
warning as no substitute for looking.

## Chart titles vs. takeaway headings (zero duplication)

- **Chart `title` = neutral descriptor ("what is plotted"):** state the metric and
  dimension (e.g., `"90-day cumulative churn rate by cohort"`), with optional `subtitle`
  for scope, horizon, or `n`. Title each numeric axis with its measure and unit
  (`x_title`, `y_title`); with no value axis, the unit goes in the subtitle. Title a
  category or date axis only when its labels leave open what they are, as with several
  dates in the data.
- **Section or slide heading (`h2` / `.subclaim`) = takeaway ("so what"):** leave the
  interpretive claim to the surrounding heading or lead-in, never echoing it in the SVG
  `title` or caption. For standalone screenshot clarity, use selective on-chart mark
  annotations: `render.py` supports `vline`, `hline`, `point`, and x-interval `band`
  (`x0`/`x1`) on `line` plus `reference_line` on `bar`/`hbar` (horizontal `±SD`/CI ribbons
  and error bars require bespoke inline SVG or upper/lower `hline` bounds).

## Done when

The chart form matches the data's job, the palette passes validation, the chart title
neutrally describes what is plotted (leaving the takeaway to the section or slide heading),
recurring series keep their locked colors across every chart, selective direct labels and
plain-English annotations decode key values and thresholds, and in `brief.html` the chart's
plotted values sit in a collapsed `details.data` table directly under its figure.
Check the rendered layout: the analyse skill's `layout_check.py` reports clipped labels, collisions, and small chart text exactly; then look at the `preview_brief.py` tiles once for what it cannot judge. Use standalone `qlmanage -t -s 1400 -o <run>/scratch/charts <run>/scratch/charts/<id>.svg` only when iterating on a single bespoke SVG before assembly, and avoid re-rasterizing unchanged charts.
If neither Chrome nor a preview is available, inspect the SVG and report that layout was
not checked; do not turn browser setup into a prerequisite for analysis.
