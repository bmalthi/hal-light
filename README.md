# HAL Light

HAL Light is a set of skills and Python helpers for Claude Code and Codex that turns ad-hoc data questions into reproducible HTML briefs.

Left to themselves, coding agents can write SQL and Python, follow leads, and summarize results—but their work usually lives and dies in the chat transcript. HAL Light leaves the analytical choices to the model while enforcing a strict bar for what "done" looks like: a defensible comparison, saved queries someone else can rerun, and a self-contained report that states what would change the conclusion.

Use it when you have a coding agent, access to data, and a question where the answer will be scrutinized—like explaining a metric movement, isolating drivers, or making a recommendation. No external service or custom engine is required.

## How it works

HAL Light runs inside your existing agent environment using three skills (`analyse`, `dataviz`, and `live-prep`) plus local Python utilities for SVG chart rendering, palette checks, and HTML linting. 

Instead of locking the agent into rigid code contracts, the skills set rules for how the agent conducts and documents its work:

* **Challenge the comparison first.** Before computing headline numbers, the agent has to define the estimand, population, baseline, and which parts of the decision the data can actually settle. It names the rival explanation that would reverse the call and tests it. If a comparison is confounded, it is instructed to normalize rates, align time periods, or compare equivalent cohorts rather than reporting raw differences.
* **Make the call, honestly.** Most decisions are made without good data. The brief still makes the call: data carries what it can settle, and labelled judgment (the cost of each wrong call, reversibility, where the decision turns) carries the rest, with the trigger that would reverse it and the next step that buys the missing evidence.
* **Claim no more than the check supports.** Differences are sized against normal variation, a null is "not detected at this resolution" rather than "no effect", and precision follows the support.
* **Try to break the recommendation.** Before recommending, selecting, or explaining a cause, the agent runs the check most likely to reverse its conclusion. If key data is missing, the recommendation is marked conditional in the summary. For driver analyses, it has to check obvious cuts and material unexplained gaps before writing them off as open questions.
* **Keep every number reproducible.** Every reported figure must come from a saved query or script executed during the run (external context is cited and labeled separately). Headline numbers are recomputed by a path that could disagree, decompositions must reconcile to totals, and failed queries are logged as gaps rather than treated as zero.
* **Leave an audit trail.** A finished analysis has to be reviewable without reading the chat history. The agent logs its decisions as it goes, records filters and limitations, and saves all working scripts.

The `analyse` skill consults short [analytical references](.claude/skills/analyse/references/) when the question or data calls for them: decisions under thin evidence, comparisons, event dates and cohorts, causal attribution, decomposition, ranking and selection, prediction and validation, data handling, independent review and revisions, and packaging. As evidence changes the investigation, the agent can revise its framing and consult newly relevant guidance while preserving the user's intended question. These references help identify misleading comparisons and explanations; method selection remains open.

Note that these are prompt-level instructions, not hard programmatic guardrails. The HTML linter catches broken formatting and missing elements, but you still need to review the agent's methodology and SQL.

## What it produces

Simple one-number questions can stay in chat. For deeper work, HAL Light writes everything to a dedicated folder per run (`workspaces/<date>-<question>/`, git-ignored by default):

```text
brief.html       Self-contained report (findings, SVG charts, tables, watch-items)
prompt.md        Your original question and follow-up requests
map.md           Settled problem map (framing, data checks, rival verdicts, takeaways)
methodology.md   Population definitions, filters, methods, and limitations
run_log.md       Chronological step log with pointers to every saved script
scratch/         Saved SQL, Python scripts, intermediate outputs, review notes, and chart specs
```

`brief.html` puts the conclusion up front, followed by supporting evidence, charts (each backed by a collapsed `<details>` data table), and tables where exact figures are the point. Because it's a single HTML file with inline SVG and no JavaScript, you can share it directly without hosting anything. Ask follow-up questions in the same session and the agent updates `map.md` and `brief.html` in place and appends to the logs.

If you need to present the findings live, the optional **live-prep** skill generates private speaker notes from the finished analysis. It flags likely pushback, key assumptions, and next steps, separating what is directly backed by the data from what requires deeper methodological caveats.

## Examples

Three recorded runs on public datasets live in [`examples/`](examples/README.md), each preserving the complete workspace (`brief.html`, `map.md`, `methodology.md`, `run_log.md`, and `scratch/`):

* **[Airline market entry and fleet allocation](examples/capital-one-airline/)** ([brief.html](examples/capital-one-airline/brief.html) · [map.md](examples/capital-one-airline/map.md) · [methodology.md](examples/capital-one-airline/methodology.md)) — `$450M` five-aircraft domestic route selection across `1.92M` flights and `1.17M` fare buckets.
* **[Multi-vertical customer cohort retention](examples/wolt-customer-retention/)** ([brief.html](examples/wolt-customer-retention/brief.html) · [map.md](examples/wolt-customer-retention/map.md) · [retention_cohorts.sql](examples/wolt-customer-retention/retention_cohorts.sql)) — DuckDB cohort retention separating an October calendar shock, a `74%` unmatched-buyer gap, and an early-order extraction boundary.
* **[City bike-share demand and fleet planning](examples/seoul-bike-demand/)** ([brief.html](examples/seoul-bike-demand/brief.html) · [map.md](examples/seoul-bike-demand/map.md) · [methodology.md](examples/seoul-bike-demand/methodology.md)) — rolling 39-week forecast backtest, day-ahead weather-error sensitivity, and weekly peak-capacity rule.

Download any `brief.html` and open it locally in a browser for the rendered report and inline SVG charts; `map.md`, `methodology.md`, `run_log.md`, and `scratch/review/findings.md` render directly on GitHub. Upstream dataset links and rerun instructions are in [`examples/README.md`](examples/README.md).

## Why "Light"?

Earlier iterations [architecture and trade-offs](design/architecture.md) enforced the analytical workflow through strict code contracts and an orchestration engine. In practice, that rigidity restricted what the agent could explore more than it improved accuracy. As frontier models got better at reasoning, giving the agent open-ended tool use with clear methodological rules worked better than a rigid pipeline.

## Benchmarking

Across **116 graded runs** on **6 multi-table analytical tasks**, we benchmarked raw coding agents against HAL Light using identical models, data files, and local SQL/Python tools, graded `0–10` on analytical and decision accuracy:

![Analytical Score vs. API Cost per Run](benchmarks/assets/pareto_analytical.svg)

* **Same accuracy at ~75% lower cost (~4× cheaper):** Around `$4–$6/run`, HAL Light averages `~7.9–8.4/10`—matching the `~8.2–8.4/10` average that raw models only reach at `$20–$28/run`.
* **Higher ceiling and tighter consistency:** Above `$5/run`, HAL Light runs average **`8.8/10`** (clustering up to **`9.7/10`**, with `$5–$15` runs averaging **`8.9/10`**), whereas `$1–$9` raw runs scatter widely between `3.9` and `8.8/10`.
* **Framing beats raw token spend:** Heavier raw runs frequently spend extra tokens elaborating a confounded comparison; HAL Light's lift comes from forcing grain checks, rival tests, and fresh-context review before conclusions harden.

See [`benchmarks/`](benchmarks/README.md) for scoring criteria, failure modes, and caveats, or [`examples/`](examples/README.md) for complete recorded workspaces on public datasets.


## Setup and usage

Requires Python 3.12+ and `uv`:

```sh
git clone https://github.com/bmalthi/hal-light.git
cd hal-light
uv sync --locked
```

Open the repo in **Claude Code** (which reads `.claude/skills/`) or **Codex** (which reads `.agents/skills/` and `AGENTS.md`). For other agents, point them directly to `.claude/skills/analyse/SKILL.md`. See [INSTALLATION.md](INSTALLATION.md) for details.

To run an analysis against local files or links:

> Use hal-analyse to answer [your question]. The data is at [link or local file path].

To let the agent query your warehouse directly (using whatever tools and credentials your agent already has configured):

> Use hal-analyse to investigate [your question]. Use [warehouse connection or query tool] to pull the data.

In Codex, you can also invoke `$analyse`, `$dataviz`, or `$live-prep` directly.

## Repository layout

| Path | Contents |
| --- | --- |
| `.claude/skills/` | `analyse`, `dataviz`, and `live-prep` skills, HTML templates, and Python helpers |
| `.claude/skills/analyse/references/` | Focused analytical guidance, consulted as the question and investigation require |
| `.agents/skills/` | Symlinks for Codex skill discovery |
| `design/` | [How HAL became Light](design/architecture.md) (architecture and trade-offs) |
| `examples/` | Complete recorded HAL Light workspaces on public datasets (`brief.html`, `map.md`, logs, and `scratch/`) |
| `benchmarks/` | Analytical-only evaluation results and cost-vs.-quality Pareto curve |
| `tests/` | Offline behavior and security regression tests |

`CLAUDE.md` routes analysis requests; `AGENTS.md` points to it; `pyproject.toml` and `uv.lock` define the environment. Generated output and personal Claude settings are git-ignored. See [CHANGELOG.md](CHANGELOG.md) for release notes and [NOTICE](NOTICE) for attributions.

Root `workspaces/` stays git-ignored; recorded workspaces under `examples/` are committed.

## License

[Apache-2.0](LICENSE) for original HAL Light material. Copyright 2026 bmalthi. Adapted Anthropic dataviz material is excluded; see [NOTICE](NOTICE).
