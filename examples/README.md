# HAL Light Examples

Three complete recorded HAL Light workspaces on public datasets, each preserving the full analytical audit trail:

- `brief.html` — self-contained static HTML report with inline SVG charts (download and open locally in a browser)
- `prompt.md` — original question and constraints
- `map.md` — settled problem whiteboard (framing, verified data checks, rival verdicts, reversal triggers)
- `methodology.md` — population definitions, filters, methods, and data-blocked gaps
- `run_log.md` — chronological step log pointing to every saved script and `## Reset` reversal
- `scratch/` — saved Python/SQL scripts, intermediate summary outputs, chart specs, and fresh-context review notes (`scratch/review/findings.md`)

`map.md`, `methodology.md`, `run_log.md`, and `scratch/review/findings.md` render directly on GitHub.

---

## 1. Airline market entry & fleet allocation (`capital-one-airline/`)

**Files:** [`brief.html`](capital-one-airline/brief.html) · [`map.md`](capital-one-airline/map.md) · [`methodology.md`](capital-one-airline/methodology.md) · [`run_log.md`](capital-one-airline/run_log.md) · [`findings.md`](capital-one-airline/scratch/review/findings.md)

**Question:** Evaluate Q1 2019 U.S. domestic flight and fare data (`1.92M` flights, `1.17M` ticket buckets, `55k` airport rows) to find the 10 busiest routes, 10 most profitable routes, 5 launch routes for a `$450M` five-aircraft entrant (`200` seats per aircraft, brand motto *"On time, for you"*), breakeven flights, and post-launch KPIs.

**What HAL Light caught:**
- **Data hygiene & synthetic occupancy:** Filtering U.S. medium/large airports before joining eliminates a closed-airport duplicate on `AUS`; excluding a `5,050`-row `M/D/YY` synthetic corruption tail removes 100% of malformed distances and self-loops; ANOVA across `2,824` routes (`F = 0.9601`) proves `OCCUPANCY_RATE` is synthetic `Uniform(0.30, 1.00)` noise, prompting shrinkage to a unified `65.0%` forward load factor.
- **Stage 1 Map Challenger `## Reset`:** Auditing `REPORTING_CARRIER` proved bundled point-to-point entrants realize a `-32.2%` median fare discount on legacy fortress hubs (`>=70%` legacy share) and that `1/RT` OLS utilization biased high-frequency routes downward. The run reset away from fortress-hub picks (`CLT-PHL`, `CLT-TPA`, `DTW-MSP`, `ATL-RDU`) to **4 firm non-fortress point-to-point routes** (`PHX-SAN`, `HNL-KOA`, `SMF-SNA`, `HNL-OGG`) plus **1 labelled close call** (`MCI-PHX`, `5.24`-year blended payback), verified by two pure-Python standard-library hand-traces (`<$0.01`).

**Upstream dataset (not redistributed):** [CapitalOneRecruiting/DA-Airline-Data-Challenge](https://github.com/CapitalOneRecruiting/DA-Airline-Data-Challenge). To rerun `scratch/` scripts locally, download and unpack `Airport_Codes.csv`, `Flights.csv`, `Tickets.csv`, and `Airline_Challenge_Metadata.xlsx` into `examples/capital-one-airline/scratch/data/` (git-ignored) and execute from `examples/capital-one-airline/`.

---

## 2. Multi-vertical customer cohort retention (`wolt-customer-retention/`)

**Files:** [`brief.html`](wolt-customer-retention/brief.html) · [`map.md`](wolt-customer-retention/map.md) · [`retention_cohorts.sql`](wolt-customer-retention/retention_cohorts.sql) · [`methodology.md`](wolt-customer-retention/methodology.md) · [`run_log.md`](wolt-customer-retention/run_log.md) · [`findings.md`](wolt-customer-retention/scratch/review/findings.md)

**Question:** Build monthly cohort-based customer retention charts for the Retail and Restaurant product lines in SQL (stating the dialect), and document data assumptions, data problems, and additional data needed.

**What HAL Light caught:**
- **Missing first-purchase coverage & dual-lens reversal:** `2,976` Retail buyers (`74%` of Retail purchase rows) have no record in `first_purchases.csv`, scoping cohort claims strictly to the `435` recorded Retail-first users. Showing both specifications side by side exposes a sharp reversal: recorded Retail starters return *anywhere on Wolt* more often than Restaurant starters in months 1–2 (`45.7%` vs. `34.2%` in month 2), yet return *in Retail* far less often (`26.7%` vs. `34.2%`) because `78%` of returning Retail starters order from restaurants.
- **Calendar shock vs. cohort aging & Stage 1 `## Reset`:** October 2020 purchases per day drop across all 6 cohorts simultaneously (`1,887 -> 987/day`), identifying a calendar-month effect excluded from the pooled age curve (`retention_cohorts.sql`, DuckDB dialect). During Stage 1 review, a day-of-month test forced a reset reversing the naive "month-2 behavioral peak" reading: Restaurant month-1 retention falls steeply with the day of the first purchase (`33.0%` days 1–10 → `24.2%` days 11–20 → `16.0%` days 21–31) while month 2 stays flat (`33.6% / 33.3% / 33.6%`), proving month 1 (`24.8%`) is understated by an early-order data gap.

**Upstream dataset (not redistributed):** [woltapp/analytics-summer-intern-2022](https://github.com/woltapp/analytics-summer-intern-2022). To rerun `retention_cohorts.sql` or `scratch/` scripts locally, download `first_purchases.csv` and `purchases.csv` into `examples/wolt-customer-retention/scratch/data/` (git-ignored) and execute from `examples/wolt-customer-retention/`.

---

## 3. City bike-share demand & fleet planning (`seoul-bike-demand/`)

**Files:** [`brief.html`](seoul-bike-demand/brief.html) · [`map.md`](seoul-bike-demand/map.md) · [`methodology.md`](seoul-bike-demand/methodology.md) · [`run_log.md`](seoul-bike-demand/run_log.md) · [`findings.md`](seoul-bike-demand/scratch/review/findings.md)

**Question:** Diagnose hourly bike-share demand across hour, season, weather, holiday, and functioning-day status; build a leakage-safe forecast using only predictors known before deployment; recommend staffing, rebalancing, and fleet capacity actions; and define drift monitoring.

**What HAL Light caught:**
- **Outage zeros & ratio-offset forecasting:** All `295` `Functioning Day = No` hours record `0` rentals (and `11/13` outage days fall in autumn) and are analyzed separately. Because raw gradient-boosted trees cannot extrapolate above training ranges in a rising single year (`38.6%` WAPE, `-13%` bias), models were re-specified as Poisson-offset ratios to the trailing 28-day hour profile and backtested across `39` rolling weekly folds (`5,938` common functioning hours).
- **Two Stage 1 `## Reset` upgrades:** Fresh-context review caught an off-by-1 lead bug (relabeling the `18.0%` WAPE live model accurately as 2-hours-ahead alongside strict 3-hour lead `21.4%` vs. `28.7%` 28-day profile), replaced realized hourly rain timing with per-draw daily-resolution forecast weather (`23.9%–25.8%` WAPE), dropped last-winter fleet sizing after matched-temperature growth (`1.83×`), and backtested a weekly trailing-28-day P90 × learned-headroom capacity rule cutting workday-18:00 shortfalls from `33%` of hours (`3.4%` unserved) to `8.9%` (`0.7%` unserved, concentrated in the Feb–Mar ramp).

**Upstream dataset & license (not redistributed):** UCI Machine Learning Repository, *Seoul Bike Sharing Demand* ([Dataset #560](https://archive.ics.uci.edu/dataset/560/seoul+bike+sharing+demand), DOI `10.24432/C5F62R`), licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). To rerun `scratch/` scripts locally, save `SeoulBikeData.csv` as `examples/seoul-bike-demand/scratch/data/data.csv` (git-ignored) and execute from `examples/seoul-bike-demand/`.
