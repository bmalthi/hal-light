# Data handling

> **If you read nothing else:** deliverables carry aggregates only. Check table coverage,
> duplicates, weighting, nulls, and raw-file formatting before computing.

## Data hygiene and semantics (any source)

- **Table coverage and documentation.** Read what ships with a table or file first — a
  README, data dictionary or column notes. That is where it says what the source
  covers: every unit, a sample (and at what rate), or a filtered subset. A count from
  a sample or subset is not a total: scale it by the stated rate or work in rates, and
  put tables with different coverage on one basis before combining them.
- **Untrusted local files and text-first parsing.** Keep downloaded data in its own
  subfolder under `scratch/`, apart from scripts, and run Python that reads it with
  `uv run python -I`. On delimited text files (`csv`/`tsv`), read columns as text first
  (`read_csv(..., all_varchar=true)`) and parse with `try_cast` (leave typed Parquet
  schemas intact), profiling numbers stored as text (symbols, separators, units), mixed
  date formats, sentinel or impossible values, and nulls. Corrupted or impossible values —
  such as future years (`2031`) or two-digit year misparses — are parsing bugs until
  alternative formats are tried; never dismiss them as synthetic artifacts. Parse ambiguous
  date strings with explicit formats, log each count/treatment, and record them in
  `methodology.md`.
- **Natural-key deduplication.** Deduplicate on the natural business key *after* parsing
  dates and normalising IDs, not with `SELECT DISTINCT *` (which misses formatting
  variants and collapses distinct events). Check row counts against distinct keys before
  and after every join.
- **Frequency-bucket vs. entity-size weights.** Distinguish *sampling/frequency bucket*
  rows from *entity-level* rows. When each row represents a frequency bucket with a record
  count or frequency weight column (e.g., `wt`, `n`, `count`), weighting averages, medians,
  other quantiles, and rates by that column is **mandatory** — an unweighted summary over
  bucket rows answers a different question and can diverge sharply. By contrast, weighting
  distinct entities by an entity-size column (e.g., balance, revenue, headcount) is an
  analytical choice (`unit-weighted` vs. `size-weighted`); state which corresponds to the
  question rather than treating both identically. Compare alternatives over the same rows,
  never differently filtered sets.
- **Multi-event and mutable records.** When an entity appears across multiple records or
  state updates, state which record answers the question — entry state, first populated
  value, or final realized state — and separate system or batch updates from user
  events. Check how many records drop or shift when a field is `NULL` at entry.
- **Three-valued SQL `NULL`s and sentinel/catch-all buckets.** In SQL, `flag = false`
  and `x NOT IN (...)` drop `NULL`s silently (`IS NOT TRUE` or `COALESCE` keeps them
  explicit). Reconcile grouped counts back to the eligible total, label `"Other"`,
  `"Unknown"` and `"Error"` buckets explicitly, and check whether threshold expressions
  such as `greatest(x - t, 0)` treat `NULL` as zero rather than missing — state whether
  missing values were treated as zero, excluded, or imputed, and size the difference.

## Rows and free text

- **Look at rows to check the data, not to get numbers.** A small sample is fine; every
  reported number still comes from a saved script, and bulky output goes to `scratch/`,
  not the conversation.
- **Free text** (tickets, survey verbatims, feedback): read it directly, in a sub-run if
  it is more than a screenful. Every theme returns with a count — a theme without a
  prevalence is an anecdote, not a finding.
