# Analytical Quality Benchmark

Across **116 graded runs** on **6 multi-table analytical tasks** (`61` token-audited runs `≥ $1/run` plotted directly), HAL Light shifts both the average analytical score and consistency above unguided ("raw") coding agents: around **`$4–$6/run`**, HAL Light averages **`~7.9–8.4/10`**—matching the **`~8.2–8.4/10`** average that raw runs only reach at **`$20–$28/run`** (~75% lower cost)—while `$5–$15/run` HAL Light runs cluster tightly at **`8.9/10` mean** (up to **`9.7/10`**).

![Analytical Score vs. API Cost per Run](assets/pareto_analytical.svg)

* **Workflow structure beats raw token spend:** Between `$1` and `$5/run`, HAL Light lifts the average from **`6.2` to `7.5/10`** while raising the floor from `3.9` to `5.8/10`. Above `$5/run`, HAL Light averages **`8.8/10`** (`7.3–9.7`) versus **`7.7/10`** (`5.5–9.1`) for raw runs.
* **More raw tokens do not fix a confounded comparison:** Mid-to-heavy raw runs (`$1–$9/run`) scatter widely between `3.9` and `8.8/10`. Without structured rival checks, heavier raw runs often spend extra tokens running deeper math on a flawed frame—for example, recommending 50-seat regional-jet hub feeders for a 200-seat fleet (`240%–488%` of local demand), assuming incumbent fortress-hub fares where point-to-point entrants realize `-32%` lower fares, silently dropping currency-formatted strings or duplicate records, or mistaking a calendar-month shock or extraction boundary for cohort aging. For reference, on one public task with **58 human analyst submissions**, the human baseline scored **`2.1/10` median** and **`4.6/10` best** on the same scale.

| Spend Band | Raw Models (avg · range) | HAL Light (avg · range) | Takeaway |
| :--- | :---: | :---: | :--- |
| **`$1 – $5 / run`** | `6.2` (`3.9–8.8`) | **`7.5`** (`5.8–8.8`) | `+1.3` pt average lift; floor jumps from `3.9` to `5.8` |
| **`$5+ / run`** | `7.7` (`5.5–9.1`) | **`8.8`** (`7.3–9.7`) | `$5–$15` HAL runs average `8.9/10`, beating `$15+` raw runs (`8.3/10`) |

## What the `0–10` score measures

- **Data hygiene & diagnostics (`2.5` pts):** Catching schema defects, duplicates, malformed strings, join fan-outs, missing-base truncation, and synthetic or corrupted columns.
- **Core accounting, modeling & statistical rigor (`2.5` pts):** Exact unit economics, leakage-safe validation, proper weighting, uncertainty bounds, and sensitivity checks.
- **Decision & strategic quality (`2.5` pts):** Whether the recommendation survives real-world capacity, operational, or data-completeness constraints.
- **Uncertainty framing & honesty (`1.25` pts):** Stating what the data settles versus what remains uncertain, without cherry-picking or hiding negative stress tests.
- **Quantitative reconciliation (`1.25` pts):** Prose, tables, charts, and saved code agreeing with zero arithmetic or silent data-corruption errors.

## Methodology & caveats

- **Task mix & isolation:** Evaluated across 6 multi-table tasks spanning commercial capital allocation, multi-vertical cohort retention, revenue-retention modeling, marketplace experimentation, and hourly operational demand forecasting. Each plotted dot is an individual isolated run `≥ $1/run` (`34` raw runs and `27` current-workflow HAL Light runs with full token-log pricing drawn from the 116-run corpus), overlaid with smooth saturating average trend curves fit across all runs; the same lift holds across the full corpus. Raw and HAL Light runs used identical models, raw files, and local SQL/Python tools in isolated workspaces ("do not look at prior work"), with API spend priced at standard public list token rates including all subagent review passes.
- **Analytical-only grading:** Scores measure analytical correctness and decision soundness only—visual styling and report format are not part of the grade, so plain Markdown, notebooks, and HTML briefs are scored on identical footing.
- **Where HAL Light still falls short:** Below ~$1/run (`~3.5–4.3/10` average), small models still skip discriminating checks even when instructed. On hard commercial-capacity ceilings, mid-tier models under HAL Light eliminate data-cleaning and arithmetic errors yet can still miss structural market-absorption limits that top-tier models catch and reset during the Stage 1 Map Challenger pass.

Regenerate the chart with `uv run python benchmarks/render_pareto.py`. To inspect complete recorded HAL Light workspaces (`brief.html`, `map.md`, `methodology.md`, `run_log.md`, and `scratch/` audit trails) on public datasets, see [`examples/`](../examples/README.md).
