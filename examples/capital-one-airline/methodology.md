# Methodology — Capital One U.S. Domestic Airline Market Entry Analysis

**Run scope:** Full analytical run answering all five Capital One Data Analyst Airline Challenge questions (Q1–Q5) for a new U.S. domestic airline entering with five dedicated 200-seat aircraft ($90M upfront capital each; $450M total).

---

## 1. Sources & Provenance

- **Primary dataset (computed this run, `non-sensitive`):** Public GitHub repository `https://github.com/CapitalOneRecruiting/DA-Airline-Data-Challenge`, retrieved `2026-12-06T23:38:23Z` and extracted to `scratch/data/`:
  - `Airport_Codes.csv` (`55,369` raw rows; airport metadata, country, type, IATA code)
  - `Flights.csv` (`1,915,886` raw rows; Q1 2019 U.S. flight operations, delays, cancellations, distance, air time, occupancy, tail numbers)
  - `Tickets.csv` (`1,167,285` raw rows; Q1 2019 DB1B-style itinerary fare sample, round-trip flag, passenger bucket counts, reporting carrier)
  - `Airline_Challenge_Metadata.xlsx` (column definitions, parsed via `scratch/01_read_metadata.py` -> `scratch/metadata_dump.txt`)
- **External business parameters (fetched this run):** Publicly documented Capital One Airline Challenge operating rules saved in `scratch/challenge_spec_fetched.txt` (retrieved `2026-12-06T23:41:00Z`):
  - Upfront capital: `$90,000,000` per dedicated 200-seat aircraft (1 airplane per route).
  - Per-mile operating costs: `$8.00/mile` (fuel, oil, maintenance, crew) + `$1.18/mile` (depreciation, insurance, other) = `$9.18/mile` per flight leg.
  - Airport operational fees: `$5,000` per landing at a medium airport, `$10,000` per landing at a large airport (2 landings per round trip: Airport A fee + Airport B fee).
  - Delay penalties: First 15 minutes free, then `$75/minute` applied separately to departure delay (`DEP_DELAY`) and arrival delay (`ARR_DELAY`) per leg: `75 * max(DEP_DELAY - 15, 0) + 75 * max(ARR_DELAY - 15, 0)`.
  - Revenue: Round-trip ticket fare (`ITIN_FARE` where `ROUNDTRIP = 1`) earned across `200 * occupancy` round-trip passengers (`200 * occ * ITIN_FARE` per round trip, equivalently `200 * occ * ITIN_FARE / 2` per one-way leg), plus checked bag fee `$35/leg` paid by `50%` of passengers (`$17.50/leg-pax` = `$35.00/RT-pax` = `200 * occ * $35` per round trip).
  - Strategic rules: Exclude canceled flights (`CANCELLED = 1`), focus on U.S. medium and large airports (`ISO_COUNTRY = 'US'`, `TYPE IN ('medium_airport', 'large_airport')`), brand motto *"On time, for you"*, disregard ticket fare seasonality.
- **Knowledge base:** No repository domain knowledge base configured; metadata and schemas were inspected directly from source files.

---

## 2. Data Hygiene, Deduplication & Grain Alignment

All raw profiling and anomaly verification were executed in-memory via DuckDB (`:memory:`) and Python (`uv run python -I`) in `scratch/02_profile_raw.py`, `scratch/03_deep_hygiene_audit.py`, `scratch/04_verify_anomalies.py`, and `scratch/05_coverage_and_utilization.py`, with final canonical computation in `scratch/15_canonical_recompute.py`:

1. **`Airport_Codes.csv` (`55,369` -> `821` unique U.S. med/large IATA codes):**
   - Filtering `ISO_COUNTRY = 'US'`, `TYPE IN ('medium_airport', 'large_airport')`, and `IATA_CODE IS NOT NULL` *before* joining eliminates the `AUS` duplicate `closed` airport row and 40 global IATA code collisions (`scratch/02_profile_summary.txt`, `scratch/03_deep_hygiene_audit.txt`).
   - U.S. territories (`PR`, `VI`, `GU`, `MP`, `AS`) are excluded from primary domestic scope and audited separately via an undirected territory check (`MCO-SJU` max volume `1,195.0` RTs vs. Q1 `#10 ATL-LGA` `2,297.0`; `GUM-HNL` max profit `$15.47M` vs. Q2 `#10 MSP-ORD` `$41.79M` -> zero Top-10 impact).
2. **`Flights.csv` (`1,915,886` -> `1,910,836` clean ISO -> `1,827,557` non-canceled U.S. med/large legs):**
   - Rows `1,910,837–1,915,886` (`5,050` rows formatted with slash dates `M/D/YY`) were verified as 505 distinct blocks repeated 10× each (`scratch/04_verify_anomalies.txt`), containing 100% of invalid distances (`-198`, `"Hundred"`, `"Twenty"`), null occupancies, non-numeric flight numbers, and self-loops (`ORIGIN = DESTINATION`). Excluding this corrupted tail leaves `1,910,836` clean ISO `YYYY-MM-DD` rows spanning the complete 90-day Q1 window (`2019-01-01` to `2019-03-31`) with `0` natural-key duplicates, `0` invalid distances, and `0` missing occupancies.
   - Filtering to U.S. medium/large endpoints leaves `1,878,091` scheduled legs, of which `50,534` (`2.69%`) were canceled (`CANCELLED = 1`) and `1,827,557` non-canceled legs flew across `2,824` undirected routes (`LEAST(ORIGIN, DESTINATION) || '-' || GREATEST(ORIGIN, DESTINATION)`).
   - **Diverted legs (`4,261` non-canceled legs with `ARR_DELAY IS NULL`):** Treated as late in on-time performance (`OTP = (DEP_DELAY <= 15 AND ARR_DELAY <= 15)`) and `$0` arrival delay penalty in baseline (preserving `$75/min` departure penalty when `DEP_DELAY > 15`). Bounded via two checks: (a) excluding diverted legs entirely changes Q2 Top 10 by `0/10` routes; (b) imputing a severe 180-minute arrival delay (`165 * $75 = $12,375/leg`) adds `<=$83/RT` on Q2 Top 10 (max `JFK-LAX $82.24/RT`) and `<=$49/RT` on the Recommended 5 (`MCI-PHX $48.91/RT`, `SMF-SNA $43.19/RT`, `<0.3%` of profit/RT).
3. **`OCCUPANCY_RATE` synthetic distribution audit:**
   - Across `1,827,557` non-canceled U.S. legs, `OCCUPANCY_RATE` has mean `0.65019` and SD `0.2020` (exact Uniform[0.30, 1.00] mean `0.6500`, SD `0.2021`). One-way ANOVA across all `2,824` routes gives `F = 0.9601` (`scratch/04_verify_anomalies.txt`), confirming synthetic i.i.d. uniform noise with zero route signal.
   - **Treatment:** Historical Q2 uses Q1 realized route `avg_occ` per challenge specification; forward Q3/Q4 projections shrink to exact unified `65.0%` load factor so random occupancy draws cannot distort launch rankings or breakevens (with realized-Q1-occupancy breakevens also reported: `-119` to `+68` RTs).
4. **`Tickets.csv` (`1,167,285` -> `708,600` RT -> `661,036` deduped -> `640,894` U.S. med/large):**
   - Filtered to `ROUNDTRIP = 1.0` (`708,600` rows), removed `47,564` exact duplicate rows (`661,036` distinct), parsed `1,290` currency-formatted strings (`200 $`, `$ 100.00`, `820$$$`), filtered to U.S. medium/large endpoints (`640,894` rows), excluded `934` null-passenger and `439` null-fare rows (`scratch/03_deep_hygiene_audit.txt`), and excluded `86` keypunch outliers `>$5,000` (max `$38,400` on `SLC-TWF`) in primary scope. Uncapped and commercial paid fares (`$50–$5,000`, stripping `$0–$49` loyalty awards) are tested explicitly.
   - Route match coverage: `2,791` of `2,824` routes (`99.54%` of non-canceled flight legs) match valid ticket data.
   - **Mandatory frequency-bucket weighting:** Because each `Tickets.csv` row represents `PASSENGERS` passengers at price `ITIN_FARE`, every mean, median, and DB1B frequency-bucket standard error (`SE = sqrt(SUM(pax * (fare - mu)^2) / (N * (N - 1)))`, where `N = SUM(pax)`) is passenger-weighted. Unweighted averaging inflates network average fare from `$379.55` to `$472.95` (`scratch/03_deep_hygiene_audit.txt`) and corrupts 4 of the Q2 Top 10 routes.

---

## 3. Core Metric Definitions & Analytical Models

- **Q1 (Busiest Round-Trip Routes):** Completed round-trip equivalents = `total_non_canceled_legs / 2`, cross-checked against paired directional minimums `min(legs_A_to_B, legs_B_to_A)` (10/10 identical ranking, max difference `11` RTs).
- **Q2 (Most Profitable Round-Trip Routes, excl. $90M upfront cost):** Sum of Q1 ticket revenue + bag revenue minus fuel/maint (`$8.00/mi`), depreciation/insurance (`$1.18/mi`), airport landing fees, and delay penalties across all non-canceled flights. Enforces an evidence floor of `>=100` sampled round-trip passengers (ranking is invariant from `>=30` to `>=124` pax) to screen out **5 thin-sample Charlotte regional feeder artifacts** (`CLT-FLO` n=1 `$61.80M`, `CLT-GSP` n=3 `$57.62M`, `CLT-GSO` n=1 `$52.46M`, `CLT-ILM` n=14 `$50.71M`, `CHS-CLT` n=16 `$43.38M`). All 7 Q2 sensitivities (`Primary`, `Commercial $50–$5k`, `Uncapped`, `Unweighted`, `Weighted Median`, `Paired min`, `Excl Diverted`) were evaluated strictly on the `>=100` passenger population (`scratch/15_canonical_recompute.py`).
- **Q3 (5 Recommended Launch Routes):**
  - **Pre-committed & upgraded eligibility filters (`64` of `2,824` routes pass):** U.S. med/large endpoints; bidirectional service in all 3 months of Q1; `>=250` Q1 RTs; `>=100` valid sampled RT passengers; `>=50%` mainline jet carrier share (confirming 200-seat aircraft fit); `OTP >= 78.1%` (U.S. route median) and `cancel < 3.0%` (U.S. network `2.69%`); excluding FAA Level 3 slot-controlled hubs (`JFK`, `LGA`, `DCA`; John Wayne Airport `SNA` 1985 ANCA Settlement ADD/MAP caps, 10 PM–7 AM curfew, and 5,700-ft runway explicitly tested in `S11`); **deep local O&D share `<=50%`** under the conservative `2.30%` coverage bound (automatically `<=32.4%` at the central `1.49%` pure-P2P rate); unique metro city-pairs; max 2 routes per airport.
  - **Dedicated aircraft utilization model (unbiased direct NLS):** Fitted across `5,032` active Q1 tails (`>=30` legs) via direct nonlinear least squares on `RT_qtr = T / (2 * (air_min + turn))`, yielding `T = 63,495 min` (`1,058.2 hrs`/quarter) and `turn = 74.2 min/leg`. Known-case validation across all 5 haul bands matches observed median RTs within `+1.82%` (`<500 mi`), `-2.04%` (`500–999`), `+3.15%` (`1000–1499`), `-6.16%` (`1500–1999`), and `+0.14%` (`2000+`). Mainline-only NLS (`n = 3,400` tails, `T = 52,340 min`, `turn = 36.8 min/leg`) tested in `S4`. Empirical Hawaiian Airlines inter-island tail median (`420.2` RTs/quarter across `16` tails) evaluated strictly under the `<=50%` conservative O&D cap (`420.2` RTs feasible on `HNL-OGG` at `29.6%` share -> `4.51 yrs`; `HNL-KOA` capped at `332.3` RTs at `50.0%` share -> `4.65 yrs`; portfolio `4.91 yrs`, or `4.99 yrs` `OGG`-only).
  - **Empirical ticket coverage calibration:** Because the exact DB1B subsample rate in `Tickets.csv` is undocumented, coverage was measured on `n = 87` pure point-to-point routes (`WN 100%` or `HA 100%`, `>=250` RTs, `>=200` pax): mean `1.49%`, median `1.41%`, p90 `2.22%`, with `JFK-LAX` at `2.30%`. Primary Q3 screening uses the conservative `2.30%` upper bound so 1 dedicated aircraft never risks oversupplying local nonstop demand; `1.49%` is tested in `S2`/`S3`.
  - **Challenger-realizable fares (`REPORTING_CARRIER` audit):** Across `586` overlapping routes (`>=30` pax each), bundled P2P challengers (`WN/AS/B6/HA`) realize a `-32.2%` median fare discount vs. legacy carriers (`AA/DL/UA`) on `96` legacy fortress hubs (`>=70%` legacy share; identically `-32.2%` on `50` strictly nonstop head-to-head fortress routes) and `-21.3%` across `490` non-fortress routes. Ranking on challenger-realizable fares eliminates fortress-hub fare illusions (`ATL-RDU`, `ATL-MSP`, `CLT-PHL`, `DTW-MSP`) and yields four firm picks (`PHX-SAN` 10/11, `HNL-KOA` 9/11, `SMF-SNA` 7/11, `HNL-OGG` 7/11) plus one labelled close call (`MCI-PHX` 2/11), where pooled and observed P2P fares match within `$0.62`.
- **Q4 (Breakeven Flights & Stress Matrix):** `be_rts = ceil($90,000,000 / prof_rt_65)`; calendar years = `be_rts / (4 * ac_rt_nls)`. Sensitivity checks cover cash-flow breakeven excluding bundled `$1.18/mi` (`5.02 yrs` portfolio), realized Q1 occupancy, demand-capped Hawaii utilization (`4.91 yrs`), 6 fare/load-factor stress scenarios, and exact 10-year fare/LF breakeven floors.

---

## 4. Verification, Resets & Review Dispositions

- **Dual independent pure-Python standard-library hand-traces (zero DuckDB/pandas):** Verified both `ATL-RDU` (`scratch/10_deep_checks_and_validation.py`) and `#1 PHX-SAN` (`scratch/15_canonical_recompute.py`) directly from raw CSV rows; all fares, revenue, cost components, profit, and breakeven counts reconciled to `<$0.01`.
- **Script fixes logged during exploration:** Fixed one DuckDB `GROUP BY` BinderException in `scratch/06_core_analysis.py` (`ANY_VALUE(b.tk_pax_prim)`) and two minor Python issues in `scratch/09_viability_and_sensitivity.py` (duplicate `otp_mar` merge column + f-string regex brace escaping) before generating canonical outputs.
- **Analytical Resets & Stage 1 Map Challenger (`scratch/review/findings.md`):**
  - *Pre-Stage-1 Reset:* Caught thin-sample CLT regional hub feeders and regional-jet O&D oversupply (`PHL-RIC` `247%–332%` of local demand); added Q2 `>=100` pax floor, mainline jet screen, smooth utilization, and unique metro-pair constraint.
  - *Stage 1 Round 1 (`Reviewed: 2026-12-07T00:03:53Z`, `3 [blocker], 6 [major], 1 [minor]`):* Replaced downward-biased `1/RT` OLS with unbiased direct NLS; replaced `1.51%` rate with `1.49%–2.30%` empirical bracket & `<=50%` @ `2.30%` primary screen; implemented `REPORTING_CARRIER` challenger-fare ranking (pivoting away from legacy fortress hubs to non-fortress P2P routes); aligned Q2 sensitivity strictly on `>=100` pax, fixed undirected territories `GROUP BY`, unified `65%` LF, upgraded to DB1B passenger-bucket SE, and rebuilt reversal triggers. Superseded intermediate CSVs/JSONs from scripts 06–11 were deleted.
  - *Stage 1 Round 2 (`Reviewed: 2026-12-07T00:21:00Z`, `0 [blocker], 4 [major], 1 [minor]`):* Enforced `<=50%` O&D cap on Hawaii utilization upside (`4.91 yrs`); documented `SNA` 1985 ANCA Settlement caps/curfew/runway and added `S11: Excl SNA` + non-overlapping fallbacks; exported full `S5` Commercial Paid Fares Top 10 (`PHX-SNA` `#2`, `26.3%` `$11` awards); harmonized exact parity (`5` CLT feeders, `JFK-LAX` `$1.28M`/`$0.28M`, `<=$49/RT` Rec 5 diverted bound, 2 duopolies vs 3 P2P monopolies).
  - *Stage 1 Round 3 Delta (`Reviewed: 2026-12-07T00:28:34Z`, `0 [blocker], 0 [major], 2 [minor]`):* Cleared Stage 1; applied both minor polish items directly in `map.md`.
- **Stage 2 Delivery Audit & Static/Visual QA:** Fresh-context Stage 2 Delivery Audit (`Delivery-Audit: 2026-12-07T00:46:30Z` in `scratch/review/findings.md`) passed with `0 [blocker], 0 [major], 6 [minor]`. All 6 minor polish items were applied directly to `brief.html` and `methodology.md`, visual preview tiles were inspected via `preview_brief.py`, and `verify_brief.py --strict` passed with exit code `0`.

---

## 5. Data-Blocked Checks & Scope Limits (Not Run)

The following checks could change the investment call but cannot be run because the Q1 2019 source tables lack the required columns or time horizon:

1. **True route-level load factors (`OCCUPANCY_RATE` is synthetic uniform noise):** Cannot verify true baseline load factor per route; addressed via unified `65.0%` baseline, 10-year LF floors (`46%–60%`), and 6-month post-launch gate.
2. **Q2–Q4 seasonal demand, fares, and weather disruptions:** Only Q1 2019 (Jan–Mar) is observed; quarter-to-quarter operational and commercial noise is unobserved and tracked via 90-day / 6-month post-launch gates.
3. **Exact DB1B sampling fraction per route:** Undocumented in `Tickets.csv`; empirically bracketed between `1.49%` (87 pure-P2P routes) and `2.30%` (`JFK-LAX`).
4. **Depreciation share inside bundled `$1.18/mile`:** Insurance and other costs are not separated from depreciation; bounded by reporting both standard `$9.18/mi` (`5.24 yrs`) and ex-`$1.18/mi` (`5.02 yrs`).
5. **Incumbent competitive response & airport gate/ADD availability:** Pre-launch contracting (SNA settlement departures/curfew/5,700-ft runway, PHX/HNL gates) and post-entry competitor pricing are outside the dataset and governed by pre-launch Day-0 checks and non-overlapping swap fallbacks.
