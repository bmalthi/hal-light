---
name: analyse
description: >
  Run a data analysis from first principles — query your data warehouse directly, work in an
  isolated run workspace, and ship a self-contained brief.html plus a run log and methodology
  summary. Use for any empirical or data question asked in this repo: business metrics,
  movements, drivers, comparisons, decisions, deep dives, or quick pulls.
---

# analyse — a light harness over the raw model

You are the analyst. This skill fixes three things: what may carry a claim, which checks a
conclusion must survive, and what a finished run leaves behind. The route — framing choices,
cuts, methods, interpretation — is yours. Each rule says why it exists; when a case makes a
rule and its reason pull apart, follow the reason and log the call. This does not apply to
CLAUDE.md's hard constraints or to the ban on recalled numbers.

Most real questions have to be answered without good data. The job is the best answer the
evidence supports, made honestly: push the data as far as it defensibly goes, and say
plainly which parts of the call rest on judgment.

## Match the depth to the ask

- **Pull** — direct lookups, breakdowns, or un-interpreted tables ("volume last week",
  "active accounts by tier over 8 weeks"). Check grain and partial periods; answer in chat,
  no workspace.
- **Quick comparison** — a check or comparison nobody will forward or act on as a decision.
  Run folder with `prompt.md`, `scratch/` and a `run_log.md` holding a compact frame
  (estimand, population, comparison) and instrument pointers; answer in
  chat. No `map.md`, brief, methodology or review; Evidence and Claim strength still apply.
- **Full run** — anything someone will act on or forward: an interpreted trend, a "why", a
  decision, forecast, selection, or source reconciliation. Everything below.

Pick the lightest tier that answers the question honestly, and state which you took so the
user can ask for more or less. Definitional questions ("what does conversion mean?") need
no data.

**How far to dig.** A check you can name, that is cheap relative to the run, and that could
change the answer is run, not listed as a next step. For a "why", the usual axes are time,
age/lag, mix, denominator and segment. A check that could not change the call is skipped.
Stop when the remaining checks could not change the call or need data you don't have; record
what wasn't run, and why, in `methodology.md`.

**Order of effort.** Split every Full run cleanly into **solving the problem (`map.md`)** before
**building the deliverable (`brief.html`)**. Spend budget first on raw inputs, discriminating
cuts, and strengthening `<run>/map.md` until zero analytical holes remain — build charts
and HTML once from the settled map, then finish `methodology.md`. A right answer matters
more than a long log: keep `run_log.md` to one short entry per saved script, never a
narrative. Never cut the discriminating cut, static check, Map Challenger, Delivery
Audit, or `--claims` read-back.

**Two separate files, two separate jobs (cycle anytime on `map.md`).**
- **`<run>/map.md`** is the erasable problem whiteboard (overwritten in place at natural
  checkpoints; holds current framing, verified data links, rival verdicts, and the settled
  blueprint).
- **`run_log.md`** is the write-only step log: what was done, in order. It holds the run
  start, one timestamped entry per saved script (format under
  [Workspace and logs](#workspace-and-logs)), query failures, hygiene exclusions,
  pre-set screens, `## Reset` reversals, review dispositions, and extra root files. Early
  lines are expected to contain wrong guesses and superseded steps; **never anchor
  framing, storyline, or review on `run_log.md`.**
If any check, cut, or challenge breaks the frame, join grain, denominator, or call, **delete
or overwrite superseded `scratch/` outputs**, log a short `## Reset` in `run_log.md`,
rewrite `<run>/map.md`, and rebuild `brief.html` in place — never patch prose around flawed
math. Changing the primary estimator, denominator, population, or pick is a `## Reset`
however small it looks; do not log it as a refinement.

**After a compaction or a resumed session**, re-read `prompt.md`, `<run>/map.md`, and
this skill before continuing, and take every number from saved `scratch/` outputs,
never from a summary of the earlier conversation.

## Build and strengthen map.md (the analytical loop)

On every **Full run**, maintain **`<run>/map.md`** (~45–75 lines of plain Markdown,
overwritten in place with `Updated: <YYYY-MM-DDTHH:MM:SSZ>` near the top) at **3–4 checkpoints**
— **Seed** after an initial schema peek -> **Post-collision & rival cuts** -> **Settled
Blueprint** before Map Challenger -> **Steer / Reset** — not after every routine query:

- **Status markers:** `[?]` open / unverified (every table, join, and theory starts here);
  `[+]` confirmed with `scratch/` script pointer; `[x]` killed empirically; `[~]` missing
  data — cannot settle (name the missing column, table, or horizon).
- **Five compact blocks:**
  1. **Ask, Frame & Rules** — `Estimand` + unit; `Population` & `Period`; `Comparison design`
     (pre-entry denominators; shared population/unit across numerator, denominator, and
     weights; `bucket` vs. `entity-size` weighting choice); `Decision surface` (every
     `prompt.md` sub-question and hard actor constraint); and `Evidence coverage`.
  2. **Data & System Links (`[?]` -> `[+]`)** — per-table grain, sample/coverage rate,
     `as_of`/window bounds, parse/`NULL`/dedup counts, join match rates or cross-table clashes,
     and 1-unit hand-trace script pointer.
  3. **Competing Theories, Rivals & Checks (`[?]` / `[+]` / `[x]` / `[~]`)** — normal
     variation yardstick plus candidate explanations/picks and settled `Rival` / `Flip test`
     kill-shot (`calendar date` on untouched units vs. `cohort age` in
     [Dates and cohorts](references/dates-and-cohorts.md), independent recompute, known-case
     model check). Never leave a plausible call-reversing rival `[?]` unless marked `[~]`
     with missing columns named (*"ideal design isn't available"* never qualifies).
  4. **Settled Blueprint & Triggers** — the **takeaway sentences**: one plain-text
     sentence per `prompt.md` question / Mode B leg / Top-N summary, written as it should
     read in the deliverable and at the strength the evidence supports (each number
     followed by the `scratch/` output file it came from; any unproved leap opens a new
     `[?]` and loops). These sentences are the contract with packaging: the section `h2`
     outline is derived from them, and no heading, pattern name, or fork of the call may
     say more than its takeaway sentence (a `[~]` cause never enters the outline). Also
     the **4-column Reversal Trigger read-back** (`current | threshold | noise | first
     observable`), `Watch Items`, and escalated weakening checks.
  5. **Packaging Plan** — deliverable format (`brief.html` vs. Marp deck), a chart for each
     main finding that is a comparison, trend, distribution, or split (no fixed count; a
     table only for table-shaped data, never a grab bag of mixed figures), locked palette,
     and main-vs-Appendix triage. (*Child `analyse/<sub-slug>/`
     sub-runs use a compact `run_log.md` frame like Quick comparisons and omit `map.md`.*)

**Number completeness before Stage 1.** For each takeaway sentence, confirm a saved
`scratch/` output already holds every number the deliverable needs to state it: the
baseline and the comparison; the difference with its uncertainty; a yardstick for normal
variation; the consequence in the reader's units (dollars, customers, days); and the
current value and threshold of each reversal trigger. Compute what is missing now, in a
saved script. Do not pad: a figure the reader will not use stays uncomputed.

**Exit Phase 1 only when verified:** resolve every `[?]` to `[+]`, `[x]`, or `[~]` and pass
the fresh-context **Map Challenger** (`Reviewed: <ISO-UTC>`, `0 [blocker]` and `0 [major]`)
*before* building `brief.html` or SVG charts. If a `## Steer — YYYY-MM-DDTHH:MM:SSZ`
arrives after `brief.html` exists, treat it by steer type per
[Review and revisions](references/review-and-revisions.md): an **analytical steer** updates
`<run>/map.md` first (re-opening `[?]`) before new queries or HTML edits, while a
**packaging/format steer** updates Block 5 and skips SQL and Stage 1.

## Analytical references

Route from `prompt.md` and `map.md` at run start, and open any additional reference when exploration
introduces its shape. Paths are relative to this skill directory; read one when its trigger
matches your question or data.

| Read when… | Reference |
|---|---|
| The decision surface is an action, choice, or allocation: keep, roll back, launch, stop, invest, pick, price, staff, set targets | [Decisions](references/decisions.md) |
| The answer rests on a difference: between periods, groups, versions, or before and after a change | [Comparisons](references/comparisons.md) |
| Units or items have had different time to complete, resolve, or churn (tenure, days since entry, open items), outcomes lag entry, or data uses entry period and age | [Dates and cohorts](references/dates-and-cohorts.md) |
| The brief explains why something moved, what drives an outcome across levers, or justifies a recommendation | [Attribution](references/attribution.md) |
| A difference between periods, groups, or two sources/definitions is split into additive mix/rate/reconciliation pieces | [Decomposition](references/decomposition-interpretation.md) |
| Ordering or filtering candidates to act on: ranked list, top/bottom-N, short list, targeting/threshold rule | [Ranking and selection](references/ranking-and-selection.md) |
| Fitting or evaluating a model whose output will be used to forecast, target, or plan | [Prediction and validation](references/prediction-and-validation.md) |
| Combining multi-grain/coverage tables, querying mutable logs, bucketed rows, or SQL NULLs, reading free text, or local row/file work | [Data handling](references/data-handling.md) |
| Running the independent review or handling post-review edits and steers | [Review and revisions](references/review-and-revisions.md) |
| A deck, PDF, or other extra deliverable is requested | [Packaging](references/packaging.md) |

The references help apply the rules below; they don't prescribe a method or a
sequence. Start with the smallest check that could expose a material problem, and
deepen only when the result could change the answer.

## Evidence

Four things may carry a claim:

1. **Computed this run** — every reported number has a saved instrument, a
   `scratch/<meaningful-name>.sql` query or `.py` script, saved before or as it runs, with
   the log entry pointing to it. A public dataset downloaded this run and queried is computed
   evidence; log its source and retrieval date. *Why: a number nobody can reproduce is a
   provenance gap.*
2. **Fetched this run** — a figure from a knowledge-base file, URL or document enters only as
   labelled external context: cited with source and retrieval date, the excerpt saved to
   `scratch/` as its instrument, and kept visually separate in the brief (`aside.ext`). It
   frames a finding, never carries a headline; if the conclusion would flip within its
   plausible range, say so where it is used.
3. **Stated by the user** — a target, cost or margin given in the prompt or a steer is used as
   given and attributed to the user. If it is load-bearing and the data can check it, check it.
4. **Labelled judgment** — explicit decision reasoning (wrong-call costs, reversibility,
   breakevens) for gaps `map.md` marked `[~]`, used only after runnable rival checks settle.
   Label it as judgment in the brief; never use it for what happened or why, and never smuggle
   in a recalled number (*"A wins if defects rise < X points"*, not *"defects typically rise
   by X"*). When an input is unobserved, show the breakeven plus a small labelled what-if
   table rather than guessing, omitting the math, or stalling to ask.

A number recalled from model memory — a benchmark, market size, industry rate — never enters
the run. Prior knowledge proposes hypotheses and flags implausible results; it does not
carry claims. A proposed explanation the data didn't test is welcome in the brief, labelled
as possible with what would confirm it — not in a heading, not with the pattern's measured
value restated as its own, and not as a branch of the recommendation. Name the pattern by
its measured shape, not by a mechanism. Knowledge-base prose is routing and interpretation,
never evidence.

- **A failed query is not an empty result.** A missing table, unresolved column, permission
  error or timeout is "not runnable — instrument gap", never "no rows found"; the two support
  opposite conclusions. Log the error verbatim, omitting credentials.
- **A surfaced source gets opened, not noted.** When the run surfaces a more authoritative
  source for a load-bearing claim — an owning team's table, a canonical dataset, a KB pointer
  — open it, then use it, log why it doesn't fit, or log the verbatim failure from trying.
  "The canonical source probably exists" and "the canonical source was checked" support
  different conclusions. A canonical table is queried, not quoted.
- **Know input structure and coverage before explaining it.** Check row grain against distinct
  keys before and after every join, and dedup at the grain metrics sum over. Pool only
  complete windows in headlines (unless explicitly period-to-date pacing), flagging cliffs,
  gaps, or truncated tails. Size unmatched join keys before explaining them, reconcile
  competing columns for the same metric (e.g., contracted vs. billed), and align table
  coverage (scaling samples or using rates, and checking cross-table window offsets).
- **Check the data-generating process and numerator/denominator.** Verify assigned split
  shares and scan period event counts, nulls, and category shares for logging/routing
  breaks. Read a ratio's numerator and denominator separately before interpreting the
  ratio; note that forecast/score/target columns are model outputs, not observations.
  Reproduce the reported movement first (if it doesn't reproduce, that is the finding).
  *Why: a wrong query returns a plausible number with zero surface cues.*
- **Profile a raw file before computing from it:** numbers stored as text, mixed date
  formats, sentinel or impossible values, nulls — then duplicate rows and business keys,
  checked on parsed dates and normalised IDs, because one record written two ways is not a
  duplicate to a text comparison. Weight every bucketed row by its **frequency-bucket
  count/weight column** across averages, quantiles, and rates (mandatory), and distinguish
  that from optional **entity-size weighting** (`unit-weighted` vs. `size-weighted` per
  question). Log a treatment and count for each ([Data handling](references/data-handling.md)).
- **Look before you test (Full runs).** After profiling, plot each core table's main
  measures over their native axis, split by the main comparison, and look before framing
  `map.md`. For a "why", plot the measure on the competing axes side by side, including
  axes you build (e.g. calendar month from entry month + age). A plot opens a `[?]`
  only when it could change the call, and never closes one: confirming, killing or
  claiming takes a saved number against the noise yardstick. Plot scripts save PNGs only
  and are never deliverables. If you cannot view images, skip plots and log it once.
  *Why: tables answer the question asked; plots catch the break nobody asked about and
  the axis that fakes an effect.*
- **Rows stay out of the answer.** Deliverables carry aggregates only. Row-level compute
  and a small sample of rows to check the data are fine; numbers come from saved scripts,
  never from rows read in the conversation. *Why: rows anchor reasoning on anecdotes and
  bloat the context.*
- **Keep raw output out of the conversation.** Slice results to the aggregates you need and
  write anything bulky to `scratch/`; a bloated context makes every later step worse and more
  expensive.

## Claim strength

Dig as hard as the data supports; claim no more than the check supports. A subtle
finding is welcome when it survives a check that could have failed, its size is stated
against normal variation, and its claim is scoped to what was measured.

- **A difference is evidence only against its own noise.** For the difference the answer
  rests on, show how much the metric moves when nothing is going on — earlier
  period-to-period swings or a placebo split; an interval only where observations are
  independent — and carry n beside every rate the answer rests on. Inside that range the
  finding is "no detectable change", which is a complete answer; state the smallest change
  the yardstick could have detected.
- **A null is "not detected at this resolution"**, with the resolution named (cells,
  horizon), never "no effect", and never extended to outcomes the data didn't observe: a
  first-week result settles nothing about the annual outcome.
- **Thin support is labelled thin.** An aggregate over a handful of units is an anecdote
  with a GROUP BY; report it as thin, not as a finding.
- **A segment found by scanning many is labelled as such** and checked on data that didn't
  select it — another period, the other half of a split — before it carries a claim. Hold
  every subgroup to one standard: a cut that fails the check used to dismiss another is a
  hypothesis for the next test, not a finding.
- **Precision & scope consistency.** No more digits than support carries, no un-identified
  share-of-effect claims, and every sub-test, sensitivity, or secondary figure quoted in the
  brief shares the headline's population, window, clock, and coverage basis — or states how
  it differs in the same sentence.
- **Every check that bears on the conclusion appears in the brief**, whichever way it came
  out. A result that weakens the answer and stays in `scratch/` is the failure this rule
  exists to prevent. Quantifiers ("every", "nine of ten") are claims and are checked like
  numbers.

## Checks that could fail

A check that cannot fail proves nothing. For each, name the error it would expose.

- **Flip test.** Before a brief recommends, selects, or explains a cause, run the single cut
  most likely to reverse the call and log it (when `map.md`'s `Rival` check already tested
  that cut and the call didn't shift, it satisfies this check). State truly unrunnable
  untested confounds in the executive summary as open gaps. One cut, not a sweep.
- **Recompute the headline by a path that could disagree.** Regrouping the same filtered rows
  and adding them back doesn't count — a wrong filter, definition or join passes it
  untouched. Prefer a figure the user stated or one fetched this run (never recalled, never
  another run's output) or a different source; else filters and joins written independently
  from the base tables; else log the check as arithmetic-only. Log the check and its result.
- **Decompositions reconcile.** Any split (mix versus within, bridge legs) sums to the total
  it explains, with the residual stated. A material residual — large enough to rival the
  reported drivers — is a to-do, not a caveat: name it, or show it sits inside the noise
  floor (see [Decomposition](references/decomposition-interpretation.md)).
- **Work one unit by hand.** When the headline uses joins, bucket weights, multi-row entities,
  or derived formulas, trace one unit from raw rows through every step.
- **Known-case check on models.** Before trusting a model, simulation, index or projection,
  check that zero change reproduces the observed baseline, that totals fixed by construction
  (such as Day-0 counts or reference-period anchors) come back unchanged, and that implied
  values stay within physical bounds (probabilities in [0, 1], non-negative volumes).
- **Two-stage independent review** (every Full run, no ask-type or effort exemptions; full
  protocol in [Review and revisions](references/review-and-revisions.md)):
  1. **Stage 1 — Pre-HTML Map Challenger** (before charts/HTML): fresh-context audit of
     `prompt.md`, `<run>/map.md`, and `scratch/` code/outputs (never `run_log.md`). Writes
     `Reviewed: <ISO-UTC>` in `scratch/review/findings.md`; resolve and re-verify until
     `0 [blocker]` and `0 [major]`.
  2. **Stage 2 — Post-HTML Delivery Audit** (1 turn, read-only, zero SQL, after
     `verify_brief.py --claims` and before the layout check and PNG look): checks
     `prompt.md`, `<run>/map.md`, `brief.html` (plus `brief.md` for Marp decks), and
     `--claims` stdout for dropped asks, overclaiming,
     polarity slips, tripped triggers, or headline-vs-caveat `[blocker]` contradictions.
     Appends `Delivery-Audit: <ISO-UTC>`.
  Polish `[minor]` items with **zero extra rounds**. Screen-1 disclaimers are strictly for
  missing data (`"Independent review not completed"` only when review could not run), never
  unfixed bugs.

## The brief

Build `brief.html` (a single-page self-contained executive document, or a Marp slide deck
when slides/deck are explicitly asked for — if `"presentation/brief"` is ambiguous, default
to `brief.html`; see [Packaging](references/packaging.md)) directly from your solved
`<run>/map.md` and `scratch/` outputs — **never from `run_log.md`**.

**Packaging computes nothing.** Building the deliverable chooses form, order, charts,
rounding, and plain wording. It does not compute a new number, strengthen a claim, or
name a cause. A number first needed while building is an analysis step: add it in a
saved script with its log entry, update `<run>/map.md`, and run a Stage 1 delta pass if
it bears on the call or a trigger. Judgment thresholds and figures quoted from the ask
need no script, but `map.md` labels them as such.

- **Start from the shell.** Copy `assets/brief_template.html` and fill it (cutting unused
  blocks; never ship placeholders; read its `<style>` dynamically). `brief_template.html` is
  self-contained static HTML — do not invoke external web-development / frontend-guidance
  skills (e.g., `modern-web-guidance`) when authoring it. Inline CSS, no JS or
  external resources, and **no decorative inner-card borders or shadows**. Keep one restrained
  semantic palette per run with **series colors locked explicitly across every chart**,
  rendered via `dataviz` (`render.py --single-mode light`). Label the values the reader
  needs on the chart, and put each chart's plotted values in a collapsed `details.data`
  table directly under its figure (`brief.html` only; a deck has none).
- **A table for table-shaped data, never a grab bag.** A table is the right form when its
  rows are one kind of thing, each column is one measure in one unit, and the reader needs
  the exact values (options compared on the same measures, a pick list, a reconciliation, a
  schedule). It is the wrong form for collecting figures because they were computed: a grid
  of mixed metrics, checks, and counts gets ugly and useless fast. Before adding a table,
  name what its rows are and what the reader does with it; if you cannot, give the one
  figure that matters in a sentence, chart the comparison, or leave it in `scratch/`
  (`data-no-chart="<reason>"` on a brief with no chart). A deck holds the same test harder
  and never carries a slide of tables: see [Packaging](references/packaging.md).
- **Story-first triage.** For a single decision or diagnosis, lead with the **Executive
  Answer (`Outcome` + `What's Next`)**, then core `Why` sections, keeping rival/flip-test
  verdicts and `Watch Items` above the Appendix (decks use one concept per slide: `Outcome`
  -> `Why` -> `What's Next`, per [Packaging](references/packaging.md)). Move passed hygiene
  checks, confirming sweeps, null subgroup cuts, and lookup tables to `section.appendix` /
  `APPENDIX` (cut when empty), each led by a sentence with its number. Escalate any check or subgroup that changes, bounds, or
  weakens the call, keeping its number/range and resolution inline. For co-equal standalone
  questions, answer each directly in the main body (`1–2` points per section/slide).
- **Answer first.** Executive summary is 1–3 plain sentences (up to four for a decision).
  A decision states, once each across the summary and `Recommendation`: the call; data vs.
  labelled judgment; the measurable reversal trigger; and the next evidence step with timing
  when an open gap is worth pricing, else why none is needed. Non-decisions give magnitude,
  driver, and action.
- **Heading-only readability & zero duplication (`1–2` points per section).** Reading only
  `h1`, executive summary, full-sentence `h2`s, and optional `.lead` lines tells the complete
  story; reserve structural labels for `Recommendation`, `Watch Items`,
  `Appendix: Supporting Results`, `Methodology & Technical Details`, and lookup tables. `h2`/`.subclaim` state the **takeaway**; chart/table titles state a
  **neutral descriptor**; `figcaption` decodes marks; use `Note:` sparingly.
- **Answer the whole question & frame caveats as watch-items.** If the ask is "why does
  observed differ from expected", bridge the two rather than publishing only the cleanest
  counterfactual; lay out competing reads head-on where a reader will distrust a
  counterintuitive finding. Frame caveats as **watch-items** ("what would change the call",
  not apologies) above the Appendix; don't bury the answer in hedges.
- **Plain-English executive layer.** Keep statistical test/estimator acronyms out of titles,
  headings, and executive prose (`Methodology & Technical Details` only), pairing intervals
  with plain meaning *beside* numbers (*"−3.2pp [−4.1, −2.3], outside normal swings"*). Never
  leak workflow meta-text or filesystem paths; close with a short `section.backmatter`
  methodology (the ask and its framing decisions go in `methodology.md`). Build one
  deliverable (`brief.html`, or Marp deck replacing it).

**Before shipping**, complete and log in order:

1. **Solve & challenge `map.md` (Stage 1)** — zero `[?]` items remain in `<run>/map.md`, the
   takeaway sentences are written and number-complete, all numbers point to `scratch/`
   outputs, and **Map Challenger** passed with `0 [blocker]` / `0 [major]`
   (`Reviewed: <ISO-UTC>`).
2. **Build & check `--claims`** — assemble `brief.html` via scripts from `scratch/` data
   outputs (`.json`/`.csv`/`.tsv`/`.txt`), write `methodology.md`, run `layout_check.py`
   once (seconds; settles wording trims before the audit), and run `verify_brief.py
   --claims <run>/brief.html` (rounding once from unrounded outputs). Log one line quoting
   its `coverage:` line.
3. **Delivery Audit (Stage 2)** — run the 1-turn read-only **Delivery Audit**
   (`Delivery-Audit: <ISO-UTC>`) and close any `[blocker]`/`[major]` fidelity issues.
4. **Layout check** — `uv run .claude/skills/analyse/scripts/layout_check.py
   <run>/brief.html` until exit 0; log its `ok:` line (exit 2: log that layout was not
   measured and check geometry in step 5). A fix that changes text, not only CSS, reruns
   `--claims` and a Delivery Audit delta.
5. **One look, then `--strict`** — inspect `preview_brief.py` tiles (or `marp --images png`
   per slide; note in log/chat if unavailable) once, for what a script cannot judge: does
   each chart show its claim, honest axes and scales, colour meaning, balance and emphasis.
   Re-look only views that change; text changes follow step 4's rule. Log that the previews
   were inspected, then finish with `verify_brief.py --strict <run>/brief.html`, stating any
   open data-blocked `[~]` gaps in chat.

**`live_prep.md`** — presenter-only extra deliverable drafted via
`.claude/skills/live-prep/SKILL.md` only when explicitly asked for (mentions of presenting
later do not qualify).

## Workspace and logs

```
workspaces/<YYYY-MM-DD>-<slug>/
  prompt.md        # verbatim original ask + ## Steer — <ISO-UTC> entries (no credentials)
  map.md           # erasable problem map (overwritten at 3–4 checkpoints; source for brief)
  run_log.md       # write-only step log (start, one entry per script, errors, Resets, dispositions)
  methodology.md   # closing reproducible account of framing, sources, definitions, checks, exclusions
  brief.html       # current deliverable (plus scratch/ for SQL, scripts, data, charts)
```

- **One folder per run, root stays clean.** New kebab-case `<slug>` (suffix `-2`, `-3` if
  taken). Extra asked deliverables at root must be named in `run_log.md` and `methodology.md`;
  update `brief.html` in place (no `brief_v2.html`). Untouched foreign files are logged as
  pre-existing and reported (`verify_brief.py` flags unlogged root entries).
- **Isolation & non-reconstruction.** Write only inside this run folder; reuse external runs
  only when asked (`workspaces/` is gitignored). Write `methodology.md` before Stage 2 /
  `--strict` using `map.md` for settled definitions and `run_log.md` for query errors,
  skipped cuts, and exclusion counts.
- **Step log format.** `run_log.md` gets one entry per saved script (`.py` or `.sql`;
  analysis, chart, and build scripts alike), written when the script first runs: an
  ISO-UTC timestamp, `scratch/<script> -> scratch/<output file(s)>`, and one or two lines
  on what it established (row counts through each exclusion, the key result, or what it
  built). One entry per script, not per ad-hoc query or rerun; no storyline and no
  framing assumptions. `verify_brief.py` warns about any `scratch/` script the log never
  names.

**Sub-runs.** Work inline by default. Delegate a sub-question to an `analyse` subagent in
`<this-run>/analyse/<sub-slug>/` (passing a `prompt.md` handoff) only when raw pulls or
reading free text would bloat context; children use a compact `run_log.md` frame (no
`map.md`) and spawn no children or reviewers.

## Environment & Knowledge bases

- **Fully qualified table names** in SQL; local paths in readers (`read_csv('/abs/path.csv')`).
- **Warehouse writes:** temp tables fine; persistent warehouse objects only on explicit
  request. A local DuckDB file in `scratch/` is fine when a logged script builds it. Save
  tabular/JSON outputs to `.json`/`.csv`/`.tsv`/`.txt` in `scratch/` so `--claims` can
  trace them (it ignores `scratch/data/`, which is for input copies, plus chart specs and
  its own saved output). Save headline results as JSON under keys named for what they
  measure: `--claims` prints the file and key behind each number it matches. All Python
  runs through `uv run` per `INSTALLATION.md`; the locked stack is DuckDB, pandas, NumPy,
  SciPy, scikit-learn, tabulate, and matplotlib (exploratory PNGs, `Agg` backend;
  `seaborn` and `statsmodels` are not installed — prefer the stack rather than fetching
  packages over the network).
- **Knowledge bases:** Read any configured domain KBs (table choice, filters, units) before
  querying unfamiliar tables; until configured, note the gap in `run_log.md`.

## Done when

`map.md` settled with zero `[?]` items; required files cleanly populated (`scratch/` holding
scripts and results); headline numbers trace to `scratch/` outputs and survive checks;
coverage, `--claims`, Stage 1 + Stage 2 review, layout check, one look, and final `--strict` gates passed
cleanly; and chat delivers the answer, any open `[~]` data-blocked gaps, and a pointer to
`brief.html`.
