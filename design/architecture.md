# HAL Light: Architecture and Design Rationale

HAL Light is an agent-assisted data analysis system whose orchestration lives primarily in agent instructions rather than a custom execution engine. The host coding agent supplies the reasoning loop, tool execution, and environment management; the repository supplies the analytical operating procedure, reproducibility contracts, visualization tools, and deliverable standards.

This architecture reflects a core design bet: **as models become more capable, giving the agent freedom to choose its investigative route is more valuable than prescribing its intermediate steps—provided the framework strictly defines what counts as evidence and what a finished answer must leave behind.**

---

## 1. Why HAL Became Light

HAL Light emerged from several generations of attempts to make agent-assisted analysis dependable. Each earlier generation solved real reliability problems while introducing new forms of friction.

### What earlier designs tried

1. **Multi-stage prose workflows:**
   Early versions organized analysis as an explicit sequence: frame, explore, hypothesize, test, stress-test, review, and package. Separate Markdown registers tracked hypotheses, findings, feature definitions, and open questions.
   * **What worked:** It made strong analyst habits explicit—checking denominators, testing rival explanations, and separating audience reports from private presenter notes.
   * **Why it bogged down:** Synchronization overhead. A single new finding could require updating multiple state files before reaching the deliverable. The agent spent substantial context maintaining the workflow's state alongside doing the analysis.

2. **Custom Python runtimes and compiled DAGs:**
   To eliminate manual state synchronization, responsibility moved into a Python controller backed by a per-workspace DuckDB state database. The model emitted typed execution plans (DAGs), and a deterministic runtime executed registered statistical primitives, linked evidence IDs, and enforced blocking gates on claims.
   * **What worked:** Calculations were repeatable, claims had strict programmatic lineage, and known failure modes were checked automatically.
   * **Why it bogged down:** The orchestration surface became an application that itself required debugging—state transitions, transaction retries, and mismatching status filters.

3. **Skills over a deterministic engine:**
   This approach stripped away the DAG compiler and put skills back in charge of orchestration while keeping the typed database backbone and registered statistical engine. It introduced an *output-first* policy ("annotate, never block") so uncertainty would qualify an answer rather than prevent delivery.
   * **What worked:** Much lower orchestration friction while preserving governed statistical routines.
   * **Why it bogged down:** **A method catalog becomes an analytical boundary.** Real questions routinely require an unusual join, custom normalization, a specific comparison cohort, or a bespoke combination of methods. When the agent can only express work through registered operations, answering an unfamiliar question turns into an engine-development task.

4. **Staged skills-only pipelines:**
   These intermediate projects removed the custom Python analysis engine altogether—returning Python to its role as a calculator written during a run—while keeping multi-stage file protocols (`profile → understand → frame → investigate ⇄ challenge → synthesize`).
   * **What worked:** Full analytical flexibility returned immediately.
   * **Why it bogged down:** Multi-stage JSON/Markdown handoffs still created file coordination races and stage mismatches without improving the underlying math.

### The core lessons behind Light

* **Correct computation does not settle the framing.** A registered routine can calculate an exact confidence interval for the wrong population or baseline. For example, a drop in conversion rate after a product launch might simply reflect a shift in user mix. Recomputing the aggregate confirms the arithmetic; comparing equivalent cohorts addresses the actual explanation. The consequential choice is *which question to compute next*.
* **Checks require judgment too.** Blocking gates either fire for the wrong reason (halting useful work) or verify that an evidence record exists without proving that the evidence actually answers the user's question.
* **Spend complexity on the deliverable and evidence contract, not the route.** Light strips away the custom runtime, method registry, and multi-stage state machines. Instead, it gives a capable host agent direct access to SQL and Python, while enforcing strict obligations around framing, adversarial self-checks, and reproducible workspace artifacts.

---

## 2. System Overview

In HAL Light, **the host coding agent is the application runtime.** There is no central Python controller or job scheduler executing a workflow graph. The host agent interprets the prompt, selects tools, writes SQL or Python, handles query failures, decides whether deeper investigation is required, and composes the final report.

```mermaid
flowchart TD
    U[User question and follow-up steers] --> H[Host Coding Agent]
    S[analyse skill: framing & analytical rules] -. guides .-> H
    T[Analytical references, consulted when relevant] -. guides .-> H
    K[Domain reference material, when configured] -. guides .-> H

    H --> Q[Saved SQL and Python scripts]
    Q --> W[Authorized Warehouse Access]
    Q --> D[Local files via DuckDB]
    W --> A[Aggregate results]
    D --> A
    A --> H

    H --> C[Optional Sub-runs]
    C --> F[Findings returned to parent]
    F --> H

    H --> R[Workspace: prompt, map, log, methodology, scratch, review]
    H --> V[Chart JSON specifications]
    V --> SVG[Deterministic SVG renderer & palette checks]
    SVG --> B[brief.html]
    H --> B
    B --> CHECK[Static brief checker]
    B --> P[Optional live-prep presenter notes]
```

### Entry points and environment

The repository routes supported coding agents (such as Claude Code and Codex) to a single shared implementation so instructions never drift:
* `AGENTS.md` points to `CLAUDE.md`, which directs analytical questions to the `analyse` skill.
* The canonical skills live under `.claude/skills/`, while `.agents/skills/` contains symlinks to those same directories.
* The project does not bundle a custom LLM client or database connector framework. Warehouse access is configured externally in the host environment, and `pyproject.toml` supplies the local scientific Python stack (`duckdb`, `pandas`, `numpy`, `scipy`, `scikit-learn`, `tabulate`, `matplotlib`).

### Three focused skills

Responsibilities are divided across three skills:
1. **`analyse`** — Governs problem framing, depth routing, investigation, numerical verification, workspace logging, and the finished HTML brief.
2. **`dataviz`** — Supplies visual selection guidance, a deterministic SVG chart renderer (`render.py`), and programmatic palette checks (`validate_palette.py`).
3. **`live-prep`** — Triggered on explicit request after an analysis is complete; turns the workspace record and methodology into private presenter defense notes (what to own, where to defer, and how to handle expected challenges).

### Targeted analytical references

The `analyse` skill includes short references under [`.claude/skills/analyse/references/`](../.claude/skills/analyse/references/). They develop the existing comparison and evidence obligations into guidance for recognizing particular analytical failure modes. The purpose is to make useful reasoning available when needed while keeping the skill's main instructions compact and method selection open.

| Reference | Analytical concern |
|---|---|
| [Decisions](../.claude/skills/analyse/references/decisions.md) | Making a call the data can't fully settle: options, cost of each wrong call, reversibility, breakeven, reversal trigger, evidence worth buying |
| [Comparisons](../.claude/skills/analyse/references/comparisons.md) | Like-with-like comparison, unusual endpoints, and sizing a difference against noise |
| [Dates and cohorts](../.claude/skills/analyse/references/dates-and-cohorts.md) | Event dates, conversion maturity, incomplete observation, and changes in outcome timing |
| [Attribution](../.claude/skills/analyse/references/attribution.md) | How the process produces the outcome, and which explanatory links the evidence supports |
| [Decomposition interpretation](../.claude/skills/analyse/references/decomposition-interpretation.md) | How grouping, weighting, and allocation choices affect the meaning of a numerical split; resolving material residuals |
| [Ranking and selection](../.claude/skills/analyse/references/ranking-and-selection.md) | Top-N lists and short lists chosen against screens: support floors, separability, firm picks versus close calls |
| [Prediction and validation](../.claude/skills/analyse/references/prediction-and-validation.md) | Forecast, targeting, or planning models: leakage-safe splits, zero-calibration test evaluation, baseline parity |
| [Data handling](../.claude/skills/analyse/references/data-handling.md) | Table coverage, text-first raw-file parsing, natural-key deduplication, frequency-bucket vs. entity-size weights, mutable records, SQL NULLs, and counted free-text themes |
| [Review and revisions](../.claude/skills/analyse/references/review-and-revisions.md) | Pre-HTML Map Challenger, post-HTML Delivery Audit, three-exit closure, and follow-up steers |
| [Packaging](../.claude/skills/analyse/references/packaging.md) | Decks, PDFs, and other extra deliverables |

The routing table in `analyse/SKILL.md` keys each reference to something `prompt.md`, `map.md`, or the data has just surfaced (a decision surface that is an action, a difference being compared, units of different ages), so loading does not depend on the agent remembering an obscure rule. Each reference opens with a few lines to read if nothing else is read; the agent reads one when its trigger matches the question or data.

The references guide judgment; they introduce no fixed sequence or required statistical model. Relevant checks use the existing evidence and logging contract. They are maintained analytical guidance, distinct from configured domain knowledge bases that describe business definitions and data sources; neither substitutes for evidence computed during the run.

### What lives where

The always-loaded skill holds rules that apply to most real runs and whose omission is silent: framing, what may carry a claim, claim strength, checks that could fail, and the brief. References hold how to do something once the agent knows it is doing it. Anything that fails loudly — a `uv` error, a verifier warning, an overflowing slide — lives in `INSTALLATION.md`, a tool's own output, or the packaging reference.

---

## 3. Execution Depths and the Workspace Record

Not every question deserves a full project folder. `analyse` defines three execution depths:
* **Pull:** Single-metric lookups or quick counts are answered directly in the conversation.
* **Quick comparison:** A check nobody will forward or act on as a decision gets a run folder with `prompt.md`, `scratch/`, and a compact frame in `run_log.md` (estimand, population, comparison) plus a chat answer — no `map.md`, brief, or review.
* **Full run:** Anything someone will act on or forward creates the full workspace under `workspaces/<date>-<slug>/`.

```text
workspaces/<date>-<slug>/
├── prompt.md                  # Original ask and chronological follow-up steers
├── map.md                     # Erasable problem map (current frame, data links, rivals, blueprint)
├── run_log.md                 # Write-only step log (start, one entry per script, errors, Resets, dispositions)
├── methodology.md             # Coherent explanation of sources, cohorts, and math
├── brief.html                 # Canonical, self-contained audience deliverable
├── scratch/
│   ├── queries.sql            # Saved warehouse or DuckDB queries
│   ├── analysis.py            # Custom statistical or modeling scripts
│   ├── aggregate_results.json # Intermediate aggregate outputs
│   ├── chart_specs.json       # Input specifications for render.py
│   ├── charts/                # Generated SVG files prior to inline embedding
│   └── review/findings.md     # Stage 1 Map Challenger and Stage 2 Delivery Audit stamps & dispositions
└── analyse/                   # Optional child workspaces for composable sub-runs
    └── <sub-question>/
```

Why keep `<run>/map.md` separate from `run_log.md`? Unlike v1/v2's multi-file hypothesis and open-question registers (which stalled under sync overhead), HAL Light uses **one** ~45–75 line Markdown whiteboard (`map.md`) overwritten in place at 3–4 natural checkpoints while `run_log.md` records the steps taken, in order, one short entry per saved script, and is never rewritten — preventing Day-0 self-anchoring while preserving full chronological history.

### Why the workspace is structured for distinct readers

Each artifact in the workspace serves a specific consumer:

| Artifact | Target Reader | Architectural Purpose |
| :--- | :--- | :--- |
| `brief.html` | Decision-maker / Audience | Delivers the headline answer, supporting evidence, inline SVG charts, and tables in a single portable file. Follow-up steers update this canonical file in place rather than spawning `final_v2` copies. |
| `map.md` | Analyst / Challenger / Steer Agent | Holds the settled current state of the problem — frame, verified table links, killed/confirmed rivals, 4-column triggers, and deliverable blueprint — so heavy analytical checks run before HTML exists. |
| `methodology.md` | Peer Reviewer / Analyst | Explains how the answer was computed, why specific baselines were chosen, and what limitations remain—combining `map.md`'s settled definitions with exclusions and unrun checks from `run_log.md`. |
| `run_log.md` | Auditor / Future Agent | Write-only chronological step log (one entry per saved script with its output and what it established, plus errors, exclusions, `## Reset` reversals, pre-set screens, review dispositions, extra deliverables). Framing, storyline, and review never anchor on it. |
| `scratch/` | Reproducibility Runner | Holds the actual SQL and Python code so any reported number can be recomputed without reconstructing a chat transcript or querying a proprietary evidence database. |
| `prompt.md` | Scope Checker | Preserves the exact initial prompt and subsequent user steers so the final brief can be audited for completeness before shipping. |

### Composable sub-runs

When an investigation uncovers a substantial side question whose exploratory pulls and dead ends would crowd out the main thread (or when reading bulky free text), the parent run can spawn a child workspace under `workspaces/<parent>/analyse/<sub-question>/`. The reason to delegate is context size, never thoroughness or speed — queries returning compact aggregates stay inline by default.

The child follows the exact same workspace contract (`prompt.md`, `run_log.md`, `methodology.md`, `scratch/`) and spawns no children or reviewers of its own. It can return a structured findings summary to the parent without generating a separate audience-facing `brief.html`. This keeps long exploratory branches from exhausting the parent agent's context window while preserving full auditability.

The parent handoff includes applicable definitions and reusable aggregates with their instrument pointers. A child can challenge that frame; the parent reconciles changed definitions before combining findings.

---

## 4. Data Architecture and Privacy Boundaries

A core architectural principle of HAL Light is **separating where computation happens from what the model inspects.** Detailed row-level records may be joined, scored, and filtered inside the data warehouse or local DuckDB engine, but the default output returned to the agent's context and deliverables is **aggregate**.

For example, if an analysis requires evaluating a predictive model, a query or local DuckDB script can score individual entities and return counts by risk bucket for calibration and targeting summaries. Exact AUC requires retaining score ordering and ties in the computation; coarse deciles generally give an approximation. Compute the metric where the detailed scores reside and return the summary. The model interprets performance metrics without exposing raw records in the conversation.

### Aggregate-only deliverables and working patterns

Deliverables carry aggregates only, and every reported number comes from a saved script in `scratch/`, never from raw rows read in the conversation. Inspecting a small sample of rows to check grain, formatting, or defects is fine, while bulky outputs stay on disk under `scratch/`.

1. **Direct warehouse aggregation:** Push joins, window functions, and cohort filtering into authorized warehouse SQL; return compact summary tables.
2. **Local analytical files via DuckDB:** Query local CSV and Parquet files using DuckDB, reading raw delimited text files as `all_varchar=true` first to profile types, dates, sentinels, and natural-key duplicates before casting.
3. **Staged local compute:** Pull aggregated cuts or build a logged local DuckDB file in `scratch/` when multi-step joins, statistical testing, or modeling would be slow as repeated warehouse round-trips, keeping both pull and local scripts in `scratch/`.
4. **Counted free-text themes:** Read unstructured text (such as tickets or survey verbatims) directly—delegating to a child sub-run when more than a screenful—and return every theme with a prevalence count rather than anecdotes.

---

## 5. Analytical Quality Obligations

Because HAL Light does not restrict the agent to a pre-registered catalog of statistical functions, it enforces analytical rigor through mandatory investigative steps tied to the answer. These rules target framing and reasoning errors that ordinary software unit tests cannot catch.

### The Living Problem Map (`map.md`)

On a Full run (Quick comparisons still use a 3-line frame in `run_log.md`), the agent maintains **`<run>/map.md`** across 3–4 checkpoints (*Seed -> Post-collision & rival cuts -> Settled Blueprint before Map Challenger -> Steer / Reset*), encoding all framing fields plus data links and checks:
1. **Estimand:** The exact metric or effect being estimated.
2. **Population & Period:** The specific cohort, unit of analysis, window bounds, and eligibility rules.
3. **Comparison design:** The control group, prior period, or counterfactual design, with denominator filters and grouping variables fixed before the outcome event and numerator, denominator, and weights sharing one population and unit.
4. **Rival:** The explanation that, if true, would reverse the call, settled empirically — separating calendar-date shocks from age/exposure effects when a change lines up with a date (`[?]` open, `[+]` confirmed, `[x]` killed, `[~]` missing data).
5. **Decision surface:** What the user actually needs to decide or know (including every leg of a composite and hard actor constraints).
6. **Evidence coverage:** Which parts of the decision this data can settle, partly settle, or not settle at all.

Before locking `map.md` on a Full run, the agent profiles raw inputs and plots each core table's main measures over their native and competing axes (`matplotlib`, saved as exploratory PNGs in `scratch/`) so structural breaks and axis confounds surface before hypotheses harden. A plot can open a `[?]` check when it could change the call, while confirming, killing, or reporting a claim always requires a saved numerical output sized against normal variation.

Evidence coverage is not a gate on answering. Most real decisions are made without good data; coverage decides what carries each part of the answer. Data computed this run carries what it can settle; for the rest, labelled judgment (cost of each wrong call, reversibility, breakeven) may carry the call once the rival is settled or shown unrunnable, with the trigger that would reverse it. Judgment carries decision reasoning only, never a claim about what happened or why. Recalled figures remain banned: judgment is expressed as where the decision turns, not as an invented number.

Framing and theories evolve in place as evidence or user steers change the estimand, population, comparison, or decision surface: the agent overwrites `<run>/map.md` (logging `## Reset` in `run_log.md` if breaking prior work) and updates affected calculations while preserving the user's intended question.

**The map is also the contract with packaging.** Block 4 holds one takeaway sentence per question, written at the strength the evidence supports, and the saved outputs hold every number those sentences need (baseline and comparison, difference with uncertainty, a normal-variation yardstick, the consequence in the reader's units, trigger values). Building the deliverable chooses form, order, charts, rounding, and wording; it computes nothing new and says nothing stronger than its takeaway sentence. A number first needed while building is an analysis step with its own script, log entry, and (if it bears on the call) a Stage 1 delta pass. `verify_brief.py` notes result files written after the last Stage 1 `Reviewed:` stamp, and after a compaction the agent re-reads `prompt.md`, `map.md`, and the skill and takes numbers only from saved outputs.

### Mandatory Discriminating Checks

| Obligation | Failure Mode Addressed | What the Agent Must Do |
| :--- | :--- | :--- |
| **Challenge the Framing** | Accurate arithmetic applied to a misleading comparison (e.g., Simpson's paradox, mix shift, seasonality, a concurrent shock, or an age/maturation curve misread as a date shock). | Name the rival that would reverse the call — not the easiest one to rule out — and actively compute a fairer comparison (e.g., separating calendar-date effects on unreached units from time-since-entry curves across cohorts, common support), or cite the exact missing data that prevents it. Merely adding a prose caveat is insufficient when a check can be computed. |
| **Input Validity** | Join fan-out, a partial last period, a sample's counts read as population totals, a logging change read as a behavioural change, or unprofiled raw-file defects. | Know what a row is, what the table covers (full population, sample at a stated rate, or subset), and whether the window is whole; profile raw files before computing; and reproduce the asked-about number before explaining it. |
| **Claim Strength** | A real but small or noisy difference narrated as a driver; a non-significant result reported as "no effect"; three-decimal precision on thin data. | Size differences against normal variation, word nulls as "not detected at this resolution", label thin and scanned-for findings, and keep precision to what the support carries. |
| **Recommendation Flip Test** | A recommendation, selection, or causal explanation resting on an untested, decisive confounder or assumption. | Identify and run the single check most likely to reverse the call. |
| **Recompute by a Path That Could Disagree** | Bugs in complex SQL window functions or script logic, and wrong filters or definitions that a regrouping of the same rows would pass. | Recompute the headline against a trusted figure, a different source, or independently written filters and joins; otherwise log the check as arithmetic-only. |
| **Decomposition Reconciliation** | Subgroup breakdowns or waterfall charts whose parts do not sum to the reported headline change. | Explicitly reconcile component totals against the aggregate headline before reporting. |
| **Material Residual Investigation** | Hiding large unexplained variance inside an "Other" bucket or footnote. | Investigate any residual or "unexplained" bucket that is large enough to rival the primary reported drivers. |
| **Work One Unit by Hand** | Per-row fee or revenue double-counting, missing bucket weights, and unit mismatches that aggregate queries hide. | Trace one item, entity, or cohort from raw rows through every join, weight, and formula to its final figure. |
| **Known-Case Model Check** | Models, simulations, indices, or projections that distort baselines, alter construction-fixed totals, or violate physical bounds. | Check that zero change reproduces the observed baseline, totals fixed by construction (e.g., Day-0 counts or reference-period anchors) stay unchanged, and implied values stay within bounds (probabilities in `[0, 1]`, non-negative volumes). |
| **Query Failure vs. Empty Result** | Mistaking missing table permissions, broken joins, or timeout errors for "zero occurrences." | Explicitly distinguish execution/access errors from verified zero-count results. |
| **Final Coverage Audit** | Exploration drift that answers an interesting side question while omitting part of the user's ask. | Re-read `prompt.md` (including all follow-up steers) against `brief.html` before closing the run. |
| **Two-Stage Split Attack Review** | Late post-HTML review fights sunk-cost bias, while pure pre-HTML review misses deliverable fidelity bugs (`Watch Items` contradictions, dropped sub-questions). | Split at the Step 2/3 boundary: (1) **Map Challenger** attacks `prompt.md` + `map.md` + saved scripts (`Steps 1–2`) before HTML is built (`Reviewed:`); (2) **Delivery Fidelity Audit** runs 1 read-only zero-SQL pass on `prompt.md` + `map.md` + `brief.html` + `--claims` (`Steps 3–4`, `Delivery-Audit:`) after packaging. |

---

## 6. Presentation Layer and Deterministic Helpers

While analytical investigation should remain open-ended, generating SVG coordinates, checking color contrast, and verifying HTML structure are bounded deterministic tasks. HAL Light offloads those tasks to small, tested Python scripts.

### Self-contained HTML deliverables (`brief.html`)

The deliverable starts from `brief_template.html` and produces a single static HTML file using inline CSS and system fonts—no JavaScript, no external stylesheets, and no network dependencies. Every charted series must also be backed by an accessible data table in the brief, collapsed under its chart in a `<details>` element (closed by default, opens without JavaScript). A visible table is for table-shaped data (rows of one kind, one measure per column, exact values the reader needs); a grab bag of mixed figures collected because they were computed is cut, and a deck never carries a slide of tables. This ensures the report can be emailed, archived, or viewed offline without a running server or agent session.

### Chart rendering and visual selection (`dataviz`)

```text
Aggregate data → Agent selects visual form & writes chart_specs.json
               → render.py validates schema & computes SVG geometry
               → validate_palette.py validates perceptual contrast & CVD separation
               → Agent embeds inline <svg> into brief.html
```

* **Form follows question:** The agent chooses the visual form based on the analytical relationship (trend, rank, part-to-whole, variance).
* **`render.py`:** Deterministically renders five common forms: line, vertical bar, horizontal bar, waterfall, and combo charts. It validates series lengths, escapes text, sanitizes filenames, calculates axes/labels—including narrow-span tick precision fallback (`_effective_tick_format`), non-negative waterfall baselines when steps stay well above zero, vertical end-label de-collision (`_decollide_y`), safe `hline` / `reference_line` label placement, and multi-row legend wrapping (`_layout_legend`)—and writes clean SVG with scoped styling. If the right visualization is outside those five forms (e.g., a Marimekko or custom scatter plot), the agent is explicitly permitted to author bespoke SVG rather than forcing the data into an ill-fitting bar chart.
* **`validate_palette.py`:** Evaluates candidate color palettes across perceptual lightness, chroma, background contrast, and pairwise color separation—including simulated protanopia and deuteranopia as pass/fail checks, with tritanopia separation reported for review. It distinguishes between adjacent-color checks (for stacked bars) and all-pairs checks (for multi-line charts where any two series may cross), and supports `--allow-neutral` when pairing categorical colors with at most one muted neutral reference series (checked against a neutral lightness band while keeping CVD separation, normal-vision floor, and surface contrast active).

### Static brief verification (`verify_brief.py`)

Before finishing, the agent runs `verify_brief.py --strict` against `brief.html` (and `--claims` beforehand for `--claims` output; Marp decks are auto-detected, with `--deck` optional). The script parses HTML, `map.md`, and `findings.md` to enforce both static hygiene and workspace ordering:
* Leftover template comments or `TODO` / placeholder markers.
* Missing `html`/`body` structure; warnings for missing headings, charts, tables, short text, absent methodology/caveat cues, missing/stale `map.md` (`[?]`, `Updated:`), unclosed `[blocker]`/`[major]` findings, or stale post-steer reviews.
* Disallowed `<script>` tags or external `http://` / `https://` asset dependencies (while treating external `<a>` citation links as informational notes so `--strict` passes valid citations).
* Hard errors when Marp MathJax produces `<mjx-container>` inside an `<svg>`, when a run root contains a nested run or repo directory (`brief.html`, `run_log.md`, `prompt.md`, `pyproject.toml`, or `.git`), or when the parser reaches the end of the document still inside an unclosed heading, lead, caption, or note (everything after it would otherwise go unchecked).
* Browser-free static SVG geometry estimates (`svg_warnings`) emitted as informational notes (while malformed inline `<svg>` XML remains a warning), plus warnings for dark-mode charts on the light-only page, wide tables, malformed ordinals, root files `run_log.md` never mentions, and `scratch/` scripts `run_log.md` never names; a note when a deliverable's own preview images are older than it.
* `--claims` read-back: matches each headline numeral against the sorted pool of numbers in `scratch/` result files (not reviewer notes, `scratch/data/` input copies, chart specs, or saved `--claims` output), names the JSON file and key behind each match (or says there is none), lists numerals inside notes under their own label, and ends with coverage lines (blocks read, numbers checked and skipped, how many matched a JSON key, files read and skipped). It is a lookup, not a binding: a reviewer still confirms the key is the right metric.

### Measured DOM layout (`layout_check.py`)

Static markup checks and character-count estimates cannot see real font metrics or CSS layout. `layout_check.py` loads `brief.html` (at `1024 px`) or a Marp slide deck (at native `1280×720`) in headless Chrome, measures rendered bounding boxes, and reports exact faults: sideways page bleed, clipped containers, elements extending past a slide edge, overlapping or clipped SVG chart text, deck chart text rendered below `10 pt`, and single-word `h1` orphan wraps. It exits `0` when clean, `1` when faults are found, and `2` when Chrome is unavailable (which is logged and never treated as a silent pass).

### Rendered-page preview (`preview_brief.py`)

Once `layout_check.py` passes, `preview_brief.py` rasterises a document brief into overlapping screen-sized PNG tiles in `scratch/preview/` using macOS Quick Look (which needs no browser) for one closing visual judgment pass: whether each chart shows its claim with honest axes, colors keep their meaning across charts, and emphasis and spacing read clearly. Its fixed 1024 px viewport does not exercise narrow-screen phone or print layouts.

---

## 7. Enforcement Model and Architectural Tradeoffs

Understanding HAL Light requires distinguishing between what is **enforced by deterministic code** and what is **governed by agent instructions and inspectable records.**

| System Property | Primary Mechanism | Verification / Enforcement |
| :--- | :--- | :--- |
| Valid chart geometry, series lengths, & text escaping | `render.py` (Python) | Deterministic validation + automated unit tests (`test_helpers.py`). |
| Perceptual color contrast & CVD separation | `validate_palette.py` (Python) | Deterministic calculation when invoked during the dataviz workflow. |
| Absence of `<script>` tags, external asset dependencies, placeholders, `<mjx-container>` in `<svg>`, unclosed captures, nested run/repo dirs, malformed SVG, `--claims` number-to-scratch lookup, `map.md` `[?]`/steer ordering, and split-review closure | `verify_brief.py` (Python) | Static HTML/SVG parser & run-folder check (`--strict`; Marp `--deck` auto-detected; citation hyperlinks and relative local assets permitted). |
| Correct cohort definition, baseline choice, & rival framing | `analyse` skill (`map.md` checkpoints) | Agent reasoning in `map.md`, challenged pre-HTML and preserved for audit in `methodology.md`. |
| Relevant reference selection & application | `analyse` routing table + analytical references | Agent judgment; no runtime loads the references automatically or verifies that their guidance was applied correctly. |
| Independent headline recomputation, unit hand-trace, known-case model checks, & flip tests | `analyse` skill instructions | Agent compliance, backed by concrete scripts saved in `scratch/` and cited in `map.md`. |
| Rendered layout, prose numbers matching outputs (`--claims` + Delivery Audit), & Map Challenger SQL audit | `analyse` skill + `layout_check.py` + `preview_brief.py` + `verify_brief.py` | Headless Chrome DOM geometry check, Quick Look preview tiles, Stage 1 Map Challenger (`Reviewed:`), and Stage 2 Delivery Audit (`Delivery-Audit:`) in `scratch/review/findings.md`. |
| Aggregate-only data boundary & workspace isolation | `analyse` skill + external warehouse IAM | Agent compliance; deliverables carry aggregates only and reported figures trace to saved scripts in `scratch/` (no local runtime proxy intercepts queries). |
| Evidence coverage, labelled judgment & claim strength | `analyse` skill + `decisions.md` | Agent reasoning in `map.md` and `brief.html`; `verify_brief.py --strict` enforces 4-gate causal ordering while semantic fidelity rests on Stage 2 Delivery Audit. |

### Risks of the reference layer

References expand the instructions that can influence an analysis. Moving guidance out of `SKILL.md` does not reduce the scrutiny it deserves, especially when its wording creates a new obligation.

- **Workflow creep:** Accumulated checks can recreate the prescribed pipeline Light moved away from. Keep guidance conditional on the question and consequential uncertainty; a method mentioned in a reference is not a default requirement.
- **Overgeneralization and anchoring:** A lesson from one case can become an invalid universal rule, while a narrow example can make the agent miss the same failure elsewhere. State the general failure mechanism and its limits; avoid treating business categories or example parameters as analytical invariants.
- **Context and query cost:** Broad triggers or routine rereading can load every file and provoke unnecessary work. Clear applicability boundaries, reuse of existing evidence, and proportionate investigation are intended to limit that cost.
- **Instruction drift:** Repeated guidance can diverge across the skill and references. Keep topic-specific detail in its owning reference and routing and standing obligations in the skill; review their consistency when either changes.
- **False assurance:** Reading a reference does not establish a sound comparison or causal explanation. Any claimed improvement needs evidence from actual analyses; structural validation of the documents cannot establish analytical quality.

### Why this tradeoff works

In earlier heavy architectures, attempting to enforce analytical judgment in Python required forcing every hypothesis, data transformation, and statistical check through a rigid schema. That prevented bad formatting, but it also prevented the agent from writing the exact five lines of DuckDB SQL or SciPy code needed to test a nuanced domain confounder.

HAL Light places deterministic code where software excels—geometry, color math, and DOM linting—and places structured procedural obligations where reasoning excels. While the repository cannot programmatically guarantee that an agent chose the single best causal design, its instructions require that **every framing choice, rival check, and underlying calculation be written down in ordinary files where a human reviewer—or a follow-up agent pass—can immediately inspect and rerun it.**
