# Methodology — Wolt cohort retention by product line

## Ask and framing
- Ask (prompt.md): cohort-based monthly retention charts for the Retail and the Restaurant product lines, computed in SQL (dialect stated), plus answers on assumptions, data problems and additional data.
- Tier: Full run. Source treated as `sensitive` (not declared otherwise); only aggregates left the query engine.
- Framing decisions:
  - Cohort = calendar month (UTC) of the first-ever purchase (first_purchases.csv) × the product line of that purchase.
  - Month k = calendar-month offset of a later purchase (purchases.csv).
  - Retained = at least 1 purchase in month k. Two specifications, both reported: any product line (main; "still uses Wolt") and same product line as the first purchase. For Restaurant they differ by ≤0.2pp in every cell. For Retail they differ ~2×, so both are shown in the main body; the prompt supports either reading.
  - Denominator = all cohort users; zero cells kept.
  - Pooled curves weight cohorts by users and use fully observed, non-October cells only (months 1–5 plotted).

## Deliverables
- `brief.html` — answers and three charts (Restaurant heatmap, Retail paired heatmap, pooled curves).
- `retention_cohorts.sql` (extra root deliverable requested in Q1) — the full retention SQL, **DuckDB SQL dialect**. It is also reproduced in the brief backmatter with file paths shortened.

## Sources
- first_purchases.csv: 71,257 rows, 1 per user (distinct user ids = distinct purchase ids = rows), first purchases 2020-03-12..2020-09-21.
- purchases.csv: 227,457 rows, 1 per purchase (distinct purchase ids), 2020-04-21..2020-10-31. It contains only later purchases: 0 purchase ids are shared with first_purchases, and 0 rows predate a user's first purchase.
- No data dictionary or knowledge base exists for these files; the column names are the only schema documentation.

## Parsing and hygiene (counts)
- All columns read as text (`all_varchar`). Dates parsed with an explicit `%d.%m.%y`; 0 failures in both files. Day-first is confirmed because the first field runs 1–31 and the second 3–10.
- Product line has exactly two values in each file; no nulls or blanks in any column.
- Same user/venue/day/line repeats in purchases: 3,980 extra rows with distinct purchase ids. These are kept as distinct orders; they cannot affect user-month counts.
- 39 purchases dated on the first-purchase day are excluded by `purchase_date > first_purchase_date`. They fall in month 0, which is not reported.
- 3,311 users (10,145 purchase rows) have no first-purchase record and are excluded because they cannot be placed in a cohort. 2,976 of them bought Retail: 74% of Retail purchase rows (7,690 / 10,358).
- 11 venues carry both product lines inside first_purchases (12 users disagree with the venue's label in purchases). They are kept as recorded; the relabel sensitivity is below.

## Coverage and boundary rules
- April 2020 is only partly observed (purchases start 2020-04-21), so March-cohort month 1 is reported as n/a. Every other reported cell has its full calendar month inside the purchase window.
- March (from the 12th) and September (to the 21st) are partial-month cohorts. They are kept and flagged; excluding them moves pooled Restaurant by ≤0.6pp.
- October 2020: purchases per day fall from 1,887 (Sep) to 987 (Oct). Every cohort drops at once, at ages 1–7, and every October day is present. This is treated as a calendar-month effect: October cells are kept in the triangles (outlined) but excluded from the pooled curves.

## Checks run
- **Independent recompute** (pandas, separate parsing and joins): matches SQL in 56/56 cells. Invariants hold: retained ≤ size; same-line ≤ any-line; Σcells = 79,946 distinct user-month pairs. Traced unit: Retail May cohort, month 2 = 30/55 on both paths.
- **Noise yardstick:** 95% Wilson intervals. Cell half-width is 0.8pp median for Restaurant and 11.4pp median for Retail.
- **Retail vs Restaurant:** matched cohort × month cells, October excluded. Any-line: Retail higher in 19/20 cells and 6/6 cohorts (one-sided sign test p = 0.016). Same-line: Retail higher in 2/20 cells and 0/6 cohorts. Including October: 25/27 cells, 7/7 cohorts. Pooled intervals separate at months 1–2 only for any-line; the same-line gap holds at months 1–5. A Restaurant-mix-standardised Retail rate gives the same direction.
- **Calendar vs age (flip test):** Sep→Oct drop in 6/6 Restaurant cohorts across different ages, which identifies a calendar shock.
- **Month-1 artifact:**
  - Restaurant month-1 retention falls with the first-purchase day: 33.0% / 24.2% / 16.0% for days 1–10 / 11–20 / 21–31. Month 2 is flat (33.6 / 33.3 / 33.6%).
  - Returns within 7 days of a first purchase are 0.0–2.1% in every band. No next-month purchase ever falls within 10 days of a first purchase.
  - Conclusion: month 1 is a lower bound if early repeat orders are missing from the extract (most likely, unconfirmed). The Retail-vs-Restaurant month-1 gap holds within each band.
  - An earlier same-user gap test (scratch/09 (i)) was superseded as biased by habit formation and censoring.
- **Sensitivities:** venue relabel (Retail month 1 36.2% → 35.6% on the October-inclusive basis); complete cohorts only (≤0.6pp Restaurant); excluding vs including October (appendix table).
- **Independent review:** Stage 1 Map Challenger, 3 passes, closed at 0 blocker / 0 major. Stage 2 Delivery Audit on the brief. Both are logged in scratch/review/findings.md.

## Not run / not answerable
- Whether the 2,976 unrecorded Retail buyers are pre-March customers or missing first purchases. This needs order history before 2020-03-12 or a users table; user ids are not chronological (rank correlation with first-purchase date 0.003).
- The cause of the October drop. This needs a business calendar or confirmation from the source owner, plus November data.
- The true month-1 retention, which needs a re-extract of the order log.
- 30-day rolling-window retention was not built as a deliverable. Calendar months were kept as asked ("month after month"); rolling windows appear only inside the month-1 diagnostics.

## Instruments (scratch/)
01_profile.py, 02_dates_and_keys.py, 03_anomalies.py, 04_orphan_origin.py, 05_run_retention.py (runs retention_cohorts.sql), 06_time_structure.py, 07_independent_recompute.py, 08_rivals_and_sensitivity.py, 09_revisions.py, 10_month1_artifact.py, 11_brief_data.py, 12_charts.py, 13_build_brief.py, 00_capture_outputs.py. Outputs are in scratch/out/; charts are in scratch/charts/.
