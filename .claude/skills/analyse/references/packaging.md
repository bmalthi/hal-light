# Packaging

> **If you read nothing else:** one deliverable per run. Write `brief.html` by default
> (if an ask says `"presentation/brief"` ambiguously without requesting slides/deck, default
> to the `brief.html` document); when slides or a slide deck are explicitly asked for,
> author `brief.md` (Marp) exported to `brief.html` instead. Apply `analyse/SKILL.md`'s
> story-first triage (Mode A `Outcome -> Why -> What's Next` + `APPENDIX` divider, or
> Mode B co-equal questions in main deck), **one concept per slide**, **no grab-bag tables or
> slides of tables**, **title-only readability**, **neutral chart/table titles**, **locked series colors**, **consistent deck
> typography**, **balanced canvas grouping**, and **zero chrome** (omit `paginate`,
> `header`, and `footer`).

Build both (`brief.html` plus `deck.html`) only when the user explicitly asks for both;
assemble the deck directly from your settled `<run>/map.md` and `scratch/` outputs
(never from `run_log.md` chronology). Extra deliverables sit at the run root named in
`run_log.md` and `methodology.md` and pass the same checks.

## Slide hierarchy & `render.py` sizing (`1280×720`)

**One type scale, set by the stylesheet below (no per-slide overrides):** chart and table
slides use the base scale, `.rail-70-30` right rails use `.rail-callout`, and open text-only
slides use `.prose-lg`, top-aligned directly below `.bar`. Keep `h1` + `.bar` at the same
top position on every slide, never enlarge type to fill a sparse slide, and shrink an `h1`
by `1–2 pt` only to fix a wrap reported by `layout_check.py` or seen in the PNG.

Each text layer on a slide has one job (never repeat the same claim across layers):
- **Headline (`h1`, `<= 2` lines, `<= 25` words):** full-sentence executive takeaway
  (*"so what"*), or a clear question/setup on agenda, Appendix, and lookup slides.
- **Quantified `.subtitle` *(optional, above `.bar`)*:** baseline -> comparison, delta, and
  interval.
- **Panel `.subclaim` + optional `.clarifier`:** multi-panel (`.cols-2`) or chart-plus-rail
  (`.rail-70-30`) sub-takeaway and 1-line metric/cohort lens (never `"Chart 1: …"`).
- **Chart / Table Title:** neutral descriptor (*"what is plotted"*: metric, dimension; a
  table adds the unit, a chart carries it on the axis) — never echoes `h1` or `.subclaim`.
- **Micro-caption `.cap` & `.slide-note` *(both optional)*:** `.cap` decodes visual marks
  (`Gray band = +-1 SD`); `Note:` appears only on slides needing an essential
  methodological caveat or exclusion.

**Palette & `render.py` sizing:** Lock recurring cohort/scenario colors explicitly in
`chart_specs.json` using `dataviz`'s validated light slots (`"blue"` `#2A78D6` baseline,
`"orange"` `#EB6834` focal, `"muted"` context/noise — or custom hexes validated via
`validate_palette.py --surface "#FFFFFF" --mode light`). Keep structural terracotta
(`#B54B2C`) strictly on non-data chrome (`.bar`, `.kicker`, Agenda bullets). Set `width` in
`chart_specs.json` to `~0.75x` the on-slide tile width so `10–10.5 px` SVG labels stay
`>= 10 pt` and fit inside the `~500 px` body height:
- **50/50 split (`.cols-2`):** `"width": 420, "height": 230`
- **70/30 split (`.rail-70-30`):** `"width": 560, "height": 280` (cap main-slide `hbar` at `<= 8` rows)
- **Centered proof (`.proof-center`):** `"width": 640, "height": 290`

## Marp setup & default-theme overrides

Set `size: 16:9` and `math: false` (unless LaTeX math is needed, in which case wrap each
single-line `<svg>...</svg>` inside `<div>...</div>` so MathJax never mangles `$` labels).
Marp's default theme centers `section` vertically and scopes `section table { display: block }`
and `section table td { border: 1px solid … }`, so override with `section`-prefixed rules
(avoiding `.lead`, which collides with Marp's `_class: lead`):

```yaml
---
marp: true
math: false
size: 16:9
title: "Executive Brief"
style: |
  :root {
    --bg: #F9F8F4; --tile: #FFFFFF; --ink: #262626; --muted: #5C6470;
    --struct: #B54B2C; --accent: #2B6CB0; --rule: #E4E4E0;
    --pos: #008300; --neg: #D03B3B;
  }
  * { box-sizing: border-box; }
  section {
    display: flex; flex-direction: column; justify-content: flex-start; align-items: stretch;
    background: var(--bg); color: var(--ink); padding: 42px 52px 30px;
    font: 12.5pt/1.35 "Inter", "Helvetica Neue", Arial, sans-serif;
  }
  section.cover { justify-content: center; padding: 60px 72px; }
  section.cover h1 { font-size: 36pt; line-height: 1.15; margin: 6px 0 16px; }
  section.cover .bar { width: 115px; margin: 0 0 18px; }
  section.divider { justify-content: center; align-items: center; text-align: center; }
  section.divider h1 { font-size: 26pt; letter-spacing: .06em; text-transform: uppercase; margin: 0; }
  section.divider .bar { margin: 0 auto 14px; }
  section.agenda { justify-content: flex-start; text-align: left; }
  section.agenda h1 { font-size: 22.5pt; letter-spacing: normal; text-transform: none; margin: 0 0 6px; }
  section.agenda .bar { margin: 0 0 16px; }
  .kicker { font-size: 11pt; font-weight: 700; letter-spacing: .06em; text-transform: uppercase; color: var(--struct); margin: 0; }
  h1 { font-size: 22.5pt; line-height: 1.15; margin: 0 0 6px; font-weight: 700; color: var(--ink); }
  .subtitle { font-size: 15pt; color: var(--muted); margin: 0 0 10px; font-weight: 600; }
  .bar { width: 68px; height: 3px; background: var(--struct); margin: 0 0 16px; flex-shrink: 0; }
  .subclaim { font-size: 13.5pt; color: var(--accent); font-weight: 600; margin: 0 0 3px; }
  .clarifier { font-size: 10.5pt; color: var(--muted); margin: 0 0 8px; }
  .tile { background: var(--tile); padding: 8px; }
  .callout-box { background: #F1EFE9; border-left: 3px solid var(--accent); padding: 10px 16px; }
  section .tile svg, section svg[class^="viz-"] {
    --surface: #FFFFFF; display: block; width: 100%; max-width: 100%; max-height: 430px; height: auto; margin: 0 auto;
  }
  .cols-2 { display: grid; grid-template-columns: 1fr 1fr; gap: 28px 40px; align-items: start; }
  .grid-2x2 { display: grid; grid-template-columns: 1fr 1fr; gap: 44px 52px; margin-top: 14px; align-items: start; }
  .rail-70-30 { display: grid; grid-template-columns: 2.28fr 1fr; gap: 26px; align-items: start; }
  .rail-callout .subclaim { font-size: 15pt; margin: 0 0 5px; }
  .rail-callout p { font-size: 13.5pt; line-height: 1.4; margin: 0 0 16px; }
  .prose-lg .subclaim { font-size: 20.5pt; margin: 0 0 11px; }
  .prose-lg p, .prose-lg li { font-size: 18pt; line-height: 1.44; margin-bottom: 16px; }
  ul.agenda-list li { font-size: 21pt; line-height: 1.42; margin-bottom: 24px; }
  .proof-center { width: 74%; margin: 0 auto; }
  .tbl-wrap { width: 72%; margin: 0 auto; }
  .eq-row { display: flex; align-items: center; justify-content: center; gap: 20px; background: var(--tile); padding: 16px 24px; margin: 10px 0 14px; font-size: 16pt; font-weight: 700; }
  .op-pos { color: var(--pos); font-size: 22pt; }
  .op-neg { color: var(--neg); font-size: 22pt; }
  .cap { font-size: 9.5pt; color: var(--muted); margin-top: 5px; }
  .slide-note { margin-top: auto; padding-top: 8px; font-size: 9.5pt; color: var(--ink); }
  section table {
    display: table; width: 100%; max-width: 100%; overflow: visible; border-collapse: collapse;
    background: var(--tile); border-top: 1.5px solid var(--ink); border-bottom: 1.5px solid var(--ink); font-size: 10.5pt;
  }
  section table tr { background: var(--tile); border: 0; }
  section table tbody tr:nth-child(2n) { background: #F7F7F7; }
  section table th, section table td { border: 0; border-bottom: 1px solid var(--rule); padding: 6px 8px; text-align: left; }
  section table thead th, section table tr:first-child:not(:has(td)) th {
    border-bottom: 1.2px solid var(--ink); color: var(--ink); font-weight: 700; background: var(--tile);
  }
  section table td.r, section table th.r { text-align: right; font-variant-numeric: tabular-nums; }
  section table tbody tr:last-child td, section table tr:last-child td { border-bottom: 0; }
---
```

## Slide patterns (one concept per slide)

Design each slide around **one clear concept**. Text-only slides sit top-aligned below
`.bar` directly on the canvas, without white card boxes, with visibly wider gaps *between*
groups than *within* them (fold 1–2 orphan sentences into an adjacent slide). Charts fill
their white `.tile` nearly edge to edge; keep tinted surfaces (`.callout-box`) for key
takeaways or side-by-side comparisons.

**A table only for table-shaped data, and never a slide of tables.** A table works on a
slide when its rows are one kind of thing, each column is one measure in one unit, and the
audience needs the exact values: options compared on the same measures, a short pick list,
a schedule. Keep it readable from the back of the room (`<= 8` columns and `<= 8` rows on a
main slide), one table per slide, and never beside a chart of the same values. What fails
is the grab bag: mixed metrics, checks, and counts put in one grid because they were
computed. Nobody can take that in on a slide, and it gets ugly and useless fast. Give the
one figure that matters as a sentence or a large figure in `.grid-2x2` / `.cols-2` cells,
chart the comparison (a ranking as ranked bars, a before/after as a dumbbell, a
reconciliation as a waterfall, a sensitivity sweep as a range chart), and leave the rest in
`scratch/`. Fuller lookup tables go on `APPENDIX` slides, one per slide (`<= 12` columns).
A deck has no collapsed data tables.

### Framing, Executive Summary & `What's Next`

- **Cover (`section.cover`):** `h1` -> `.bar` -> `1-line` muted author/date (omit `.kicker` and subtitles unless explicitly requested).
- **Agenda (`section.agenda`, optional):** use only on **`10+`-slide or multi-part decks**:
  a short 3–4 item non-technical roadmap (`ul.agenda-list`), without Appendix bullets or
  internal stats.
- **Section / `APPENDIX` Divider (`section.divider`):** centered `.bar` + uppercase
  `APPENDIX` (or section break) before backup slides.
- **Executive Summary & `What's Next` layout:**
  - *Default (`5+` main slides):* keep **one concept per slide** — dedicate the Executive
    Summary slide to `Outcome` (`2–4` crisp empirical proof bullets incl. rival/flip-test
    verdict and judgment boundary; optionally preview the lead next step or trigger in one
    tight line), and place the full **Next Steps & Reversal Triggers** **once** on a
    closing `What's Next` slide.
  - *Compact option (`<= 4` main slides, or `2–3` tight findings + `1–2` actions):*
    combining findings and next steps on the Executive Summary slide is allowed when both fit
    comfortably without crowding; **never** inject a `.subclaim` divider between them
    and do not repeat those bullets on a separate `What's Next` slide.
  - Keep internal working labels (`Rests on data`, `Reverses if`, etc.) and process notes
    off executive slides — state methods in plain business English.

### Evidence & Appendix Patterns

Layouts the stylesheet provides; pick what the content needs.

- **Single Centered Proof (`.proof-center`):** one decisive chart in `.proof-center .tile` +
  `1–2` plain-English lines below.
- **Multi-Point Unboxed Grid (`.grid-2x2` with plain `<div>` cells):** 4 parallel points in
  unboxed cells directly on the canvas, separated by wide row/column gaps.
- **70/30 Chart + Insight Rail (`.rail-70-30`):** left `.tile` chart (+ optional `.cap`);
  right `2–3` stacked `.subclaim` + muted explanation blocks.
- **Two-Column Comparative Evidence (`.cols-2`):** two `50/50` panels, each `.subclaim` ->
  `.clarifier` -> `.tile` chart/diagram slice.
- **Annotated Concept / Process Diagram:** schematic on `.tile` *before* complex data +
  `2–4` numbered `.subclaim` callout columns below.
- **Visual Equation / Unit Economics (`.eq-row`):** 1-line framing -> `Left [ > / < / = ]
  Right` with `.op-pos`/`.op-neg` -> `2–3` assumption rows -> 1-line business verdict. Use
  only when both sides are in the **same unit**.
- **Appendix Check (chart or sentences):** action `h1` for a sensitivity or subgroup check +
  a range/dot chart in a `.tile`, or `2–4` sentences carrying the numbers; a table only when
  the check is itself one measure across a set of groups.
- **Appendix Lookup Table (`.tbl-wrap`):** descriptive `h1` + one centered booktabs table +
  optional `.slide-note`, for a lookup schedule the audience may ask about.

## Build, raster QA & extra deliverables

1. Export `marp brief.md -o brief.html --html` (and `marp brief.md -o brief.pdf` only if PDF is requested), then in order: `uv run .claude/skills/analyse/scripts/verify_brief.py --claims brief.html`, Stage 2 **Delivery Audit**, `uv run .claude/skills/analyse/scripts/layout_check.py brief.html` until clean, one PNG look, and `uv run .claude/skills/analyse/scripts/verify_brief.py --strict brief.html` (`--deck` is auto-detected).
2. `layout_check.py` reports clipping/overflow, chart label collisions, `< 10 pt` chart labels and one-word `h1` wraps exactly; fix from its list. Then rasterize and look at every slide PNG once (`marp brief.md --images png --browser chrome`, or macOS `qlmanage` on `--template bare` with a `section { zoom: … }` shim) for what it cannot judge: each chart shows its claim with honest axes, steady deck-wide type scale (no inflated fonts on sparse slides), balanced card/group spacing (no content huddled under `.bar` above a dead bottom band), title-only story flow, no slide carrying more than one table or a grab-bag table of mixed figures, neutral chart/table titles, locked series colors, and plain-English main slides. Make small per-slide CSS tweaks (e.g., `-1` to `-2 pt` on an `h1` orphan wrap, or wider `gap`/padding) **only** to fix a flaw reported by `layout_check.py` or visible in the PNGs.
3. **Document PDF & other deliverables:** Render document PDFs only when asked via headless Chrome (`--headless --print-to-pdf=... file://...brief.html`). Extra requested deliverables sit at the run root named in `run_log.md` and `methodology.md`; `live_prep.md` is presenter-only and never shipped to the audience.
