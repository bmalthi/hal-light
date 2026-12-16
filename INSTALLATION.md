# Installation

Run `uv sync --locked` from the repository root. This creates the project-local
environment with DuckDB, pandas, NumPy, SciPy, scikit-learn, tabulate and matplotlib for
agent-written analysis scripts, plus pypdfium2 and Ruff in the default development group.
Run Python scripts with `uv run <script.py>`.

Run folders under `workspaces/` are analysis output, not Python projects. Do not run
`uv init`, `uv venv` or `uv add` inside one: `pyproject.toml` excludes `workspaces/*`
from the uv workspace so a stray project there cannot break
`uv run` for the whole checkout, and a one-off dependency is
`uv run --with <pkg> <script.py>`. If `uv run` ever fails with a workspace-member
error, look for a `pyproject.toml` inside a run folder and for an entry under
`[tool.uv.workspace] members` that should not be there.

## Run mechanics for agents

The `analyse` skill points here at run start.

- All analysis Python runs through `uv run` in the project environment — never system
  Python, never `--break-system-packages`. The skill's helper scripts are
  stdlib-only and run the same way.
- A library the project lacks is a one-off: `uv run --with <pkg> <script.py>`. Note that
  `statsmodels` is not in the locked environment — prefer `scipy`, `numpy`, or
  `scikit-learn` over fetching packages with `--with` when offline or sandboxed.
- Long-running warehouse queries: use the warehouse's asynchronous API, record the
  query ID next to the saved SQL, work on independent tasks meanwhile, and poll within
  the provider's documented limits.
- Slice query output to the aggregates you need (for example with `jq`) before it
  reaches the conversation; write anything bulky to the run's `scratch/`.
- Local DuckDB work (optional): when an analysis needs joins, reshaping or iteration
  that would be slow as repeated warehouse round-trips, pull the needed aggregates
  once into `scratch/` as CSV or Parquet and work them locally. Keep both the pull SQL
  and the local SQL in `scratch/`. Simple pulls don't need this.

## Checks

After changing a helper script, run the checks:

```bash
uv run python tests/test_helpers.py
uv run ruff check .
uv run ruff format --check .
```

## Using it

Open Claude Code or Codex in this checkout. `CLAUDE.md` routes data questions to
the analysis skill; `AGENTS.md` gives Codex the same instructions. Claude Code
discovers `.claude/skills/`, and Codex discovers links to those folders under
`.agents/skills/`. No skill copying or separate installation step is needed.
Analyses use ignored `workspaces/<run>/` folders.

Configure authorized warehouse CLI/API access separately using the vendor's
instructions. See [README](README.md#use-with-an-agent) for agent usage; helper
commands and optional deliverables are described in the relevant skills.
