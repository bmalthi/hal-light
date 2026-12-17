# Changelog

## Unreleased

### Analytical workflow (`analyse` & `live-prep`)

- Three execution depth tiers (**Pull**, **Quick comparison**, **Full run**) matched to the question so trivial lookups stay in chat while decision-bearing work leaves a complete workspace record.
- Separated **`<run>/map.md`** (an erasable problem whiteboard updated across natural checkpoints with framing, verified data links, rival verdicts, and number-complete takeaway sentences) from **`run_log.md`** (a concise write-only chronological step log with one entry per saved script, never used to anchor framing or review).
- Raw-file profiling and exploratory `matplotlib` plots (`Agg` backend) before locking `map.md` on Full runs so structural breaks and competing axes surface before hypotheses harden.
- Four valid carriers of a claim: **computed this run**, **fetched external context** (`aside.ext`), **user-stated inputs**, and **labelled decision judgment** (explicit wrong-call costs, reversibility, breakevens, labelled what-if tables, and 4-column reversal triggers when data cannot settle part of a call).
- Calibrated claim-strength and failure-exposing checks: sizing differences against normal-variation yardsticks, wording nulls as "not detected at this resolution", tracing one unit by hand across joins/weights/formulas, checking models on known baseline and boundary cases, and recomputing headlines by a path that could disagree.
- Number-complete packaging contract and **two-stage fresh-context review**: a pre-HTML **Map Challenger** (`Reviewed:`) auditing `prompt.md`, `map.md`, and `scratch/` code/outputs, followed after assembly by a 1-turn read-only **Delivery Audit** (`Delivery-Audit:`) checking coverage, `--claims` parity, and headline-vs-caveat consistency.
- **`live-prep`:** restricted to explicit presenter-prep requests, sourced from settled `map.md` and `## Reset` history, and calibrated across three presenter defense tiers (`Tier 1` defend cold, `Tier 2` intuition only, `Tier 3` scripted honest deferral with a named follow-up).

### Analytical references

- Replaced `comparison-baselines.md` with `comparisons.md` (like-with-like cohorts, unusual endpoints, and sizing differences against empirical noise and few-cluster dependence).
- Added `decisions.md`, `ranking-and-selection.md`, `prediction-and-validation.md`, `data-handling.md`, `review-and-revisions.md`, and `packaging.md` (including Marp 16:9 slide patterns, sizing, and one-concept-per-slide layout rules).
- Expanded `attribution.md`, `dates-and-cohorts.md` (separating age since entry from calendar date, boundary predicates, and effective extract cutoffs), and `decomposition-interpretation.md` (resolving material residuals); each reference now opens with a short summary block.

### Verification, layout & brief template

- **`brief_template.html`:** executive typography and structural chrome tokens, booktabs-style `table.bridge` helpers (`.r`, `.striped`, `.compact`, `.tight`, `.across`, `tr.total`, `tr.pick`), collapsed `details.data` tables beneath charts, `aside.ext` external-context boxes, `data-no-chart` opt-out, and separate optional `section.appendix` and `section.backmatter` blocks.
- **`verify_brief.py`:** `--claims` headline and note numeral/quantifier lookup against sorted `scratch/` result pools with backing JSON file and dotted-key attribution; Marp slide deck auto-detection and innermost chart `<svg>` extraction; hard errors on MathJax-corrupted SVGs, unclosed capture tags, and nested run/repo folders; reader-layer lint for leaked filesystem paths, workflow meta-text, malformed ordinals, wide or excessive tables, deck chrome, and headline statistical jargon; and run-folder checks for `map.md` completion, logged `scratch/` scripts, stale previews, and review timestamps/dispositions.
- **`layout_check.py`:** headless Chrome DOM geometry checker for document briefs and Marp decks, reporting sideways page bleed, clipped containers, slide overflow, overlapping or clipped chart text, sub-10pt deck chart labels, and single-word `h1` orphan wraps.
- **`preview_brief.py`:** macOS Quick Look overlapping PNG tiler for final visual inspection without requiring a browser.

### Charts & palettes (`dataviz`)

- **`render.py`:** round 1-2-5 tick steps, zero-anchored baselines on non-negative bar and waterfall charts, secondary combo axes aligned to primary gridlines with bar-centered line points, adaptive tick precision, explicit `x_title` / `y_title` / `y2_title` labels, even-stride x-tick thinning, vertical line end-label de-collision, wrapped multi-row legends, 4.5:1 light-mode muted axis ink (`#72706b`), and stderr layout warnings.
- **`validate_palette.py`:** added `--allow-neutral` to permit at most one low-chroma neutral reference series alongside categorical hues while keeping contrast and CVD separation checks active.
- Updated `dataviz` guidance for explicit series-color locking across multi-chart briefs, neutral chart titles paired with takeaway section headings, direct mark labels, and collapsed chart data tables.

### Repository & environment

- Excluded `workspaces/*` from `[tool.uv.workspace]` in `pyproject.toml` so stray files inside run folders cannot break `uv run`, and added `matplotlib` to the locked Python dependencies.
- Updated `INSTALLATION.md`, `CLAUDE.md`, `README.md`, and `design/architecture.md`, and removed the recorded v1 example workspaces under `examples/`.

## 1.0.0

Initial public release.
