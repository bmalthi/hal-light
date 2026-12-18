# map.md — Wolt cohort retention (Settled Blueprint, Stage 1 passed)
Updated: 2026-12-07T19:12:00Z

## 1. Ask, Frame & Rules
- Estimand: share of a first-purchase cohort (users) with ≥1 purchase in calendar month k after the first-purchase month, k = 1..7. Unit = user; unit-weighted (no bucket/weight columns exist).
- Two retention specifications, both reported (review Exit 3; prompt supports either): "back on Wolt" = purchase in ANY product line; "back in the same line" = purchase in the first purchase's line. Restaurant: the two differ by ≤0.2pp in every cell → one chart. Retail: differ ~2× → paired chart.
- Population: 71,257 users in first_purchases.csv (first purchase 2020-03-12..2020-09-21): Restaurant 70,822 / Retail 435. Retail claims are scoped to "the 435 users whose first purchase is recorded as Retail".
- Comparison design: per-cohort triangle; Retail vs Restaurant on identical cohort×k cells and at cohort level; pooled age curve = users-weighted over fully observed cells EXCLUDING October (calendar shock, §3), months 1–5 (month 6 = March cohort only; month 7 = October only → dropped from curve).
- Decision surface (prompt.md): Q1 Retail chart; Q1 Restaurant chart; Q1 SQL + dialect (DuckDB) → root `retention_cohorts.sql`; Q2a assumptions; Q2b data problems; Q2c additional data/business info.
- Evidence coverage: two local CSVs; no data dictionary/KB (gap).
- Source sensitivity: sensitive (default; not declared non-sensitive). Aggregates only.

## 2. Data & System Links
- [+] fp: 1 row/user (71,257 = distinct users = distinct purchase ids); dd.mm.yy, 0 parse failures; window 2020-03-12..2020-09-21 → March and September cohorts are partial months (20 and 21 days) — 01, 02
- [+] pu: 1 row/purchase (227,457 distinct ids), only later purchases (0 id overlap with fp; 0 rows before a user's first purchase; 39 same-day rows); window 2020-04-21..2020-10-31, hard start → March-cohort month 1 (April) partially observed, greyed/excluded — 02, 05
- [+] Orphans: 3,311 pu users / 10,145 rows have no fp row; 2,976 buy Retail = 74% of Retail purchase rows (7,690/10,358) vs 435 Retail-first users. Orphans: 2,953 Retail-only / 335 Restaurant-only / 23 both; Retail-first returners: 60 Retail-only / 109 Restaurant-only / 108 both. Orphan Retail first-seen 28/day (Apr) → 11–16/day (Jul–Sep) vs 2–3/day recorded Retail first purchases — 03, 08(f), 09(iv)
- [~] Orphan origin (pre-2020-03-12 customers vs Retail first purchases missing from the extract): needs purchase history before 2020-03-12 or a user table with signup dates. Either way the Retail cohort is unlikely to represent Retail buyers in general.
- [+] Venue label clash: 11 venues carry both lines inside fp; relabelling 12 users by the venue's pu line keeps Retail at 435 users, pooled Retail M1 36.2%→35.6%, M2 43.4% unchanged — 03, 08(b)
- [+] Same user/date/venue pu repeats (3,980 extra rows, distinct ids): irrelevant at user-month grain — 02
- [+] Independent pandas recompute = SQL on all 56 cells; invariants hold; traced Retail May cohort k=2: 30/55 both paths — 07

## 3. Competing Theories, Rivals & Checks
- Yardstick: Restaurant cell 95% CI half-width median 0.8pp (max 1.2); Retail median 11.4pp (max 17.8); two Retail cohorts of ~60 users need roughly a 20–25pp gap before a difference is detectable — 08(e)
- [+] Back-on-Wolt: Retail-first (435) above Restaurant-first in 6/6 cohorts on the excl.-October basis (cohort-level sign test one-sided p=0.016; 19/20 cells — 11); incl. October 7/7 cohorts, 25/27 cells (sensitivity). Month-1 gap holds within each first-purchase day band (54.1/33.1/25.7% vs 33.0/24.2/16.0%; Retail bands 74–136 users) so it is not the day-of-month artifact — 10. Pooled excl. Oct M1 36.8% [32.1, 41.8] vs 24.8% [24.5, 25.2]; M2 45.7% [40.4, 51.1] vs 34.2% [33.8, 34.6]; M3 37.4% [31.5, 43.7] vs 31.8% — marginal; M4+ overlap → claim scoped to months 1–2 — 09(ii,iii)
- [+] Back-in-same-line: Retail below Restaurant in 6/6 cohorts excl. Oct (7/7 incl.); pooled excl. Oct M1 17.7% [14.2, 21.9] vs 24.7%; M2 26.7% [22.2, 31.7] vs 34.2%; M3 17.6% vs 31.7%; M4 12.3% vs 28.5%; M5 12.1% vs 27.4% — 09(ii,iii). 78% of Retail-first returners buy Restaurant (217/277) — 09(iv)
- [+] Rival "Retail-first users are existing Restaurant customers": 0 pu rows precede any user's first purchase → not supported from 2020-04-21 on (earlier history unobserved) — 02
- [+] Calendar vs age (October): every cohort falls Sep→Oct (6/6 Restaurant: 24.4–31.7% → 18.0–23.3%; Retail 6/6 but within Retail noise) at ages 1..7 simultaneously; purchases/day 1,887 (Sep) → 987 (Oct); October extract complete daily (no in-month cliff) → calendar-month effect, not ageing — 08(d), review check_01. Cause [~]: needs ops/marketing calendar or source confirmation.
- [+] Month 1 is understated by a data gap (not behaviour): very few repeat orders appear in the first 1–3 weeks after ANY first purchase (within 7 days: 0.0% / 2.1% / 1.5% for first-purchase day bands 1–10 / 11–20 / 21–31; rising to 7–11% by days 29–35), and the later in the month the first purchase, the more of that gap lands in month 1 (no next-month purchase ever within 10 days of a first purchase; day ≥24 starters 0.0% within 7 days, n=9,980). Restaurant month-1 retention falls with first-purchase day: 33.0% (days 1–10, n=11,147) → 24.2% (11–20, n=20,403) → 16.0% (21–31, n=16,405), while month 2 is flat across the same bands (33.6/33.3/33.6%) — 10. Complete data would push month 1 the other way (late starters' month 1 begins sooner). → reported month 1 (24.8%) is a lower bound IF, as most likely, early repeat purchases are missing from the extract (unconfirmed; misdated first purchases would also fit); early-month starters' 33.0% is the least-affected reading, not the true value. (09(i) same-user gap test superseded: biased by habit formation and censoring.) Mechanism [~]: needs data-owner confirmation of how purchases.csv was extracted.
- [~] Cohort-to-cohort month-1 differences (e.g. Restaurant April 27.7% vs May–Aug 22.5–25.7%) are confounded by each cohort's day-of-month mix of first purchases (first purchases spike mid-month) and by calendar month → not interpreted.
- [+] Age decay (excl. October, pooled, mix shifts with k): Restaurant M2 34.2% → M3 31.8% → M4 28.5% → M5 27.4%; complete-cohorts-only variant within 0.6pp — 09(ii)
- [~] Intra-month periodicity (first purchases spike mid-month; repeat purchases spike in last week of May–Sep): campaign/payday calendar not in data — 06

## 4. Settled Blueprint & Triggers
Takeaways (numbers from scratch/out/retention_cells.csv, retention_pooled_excl_oct.csv, revisions.json, rivals_and_sensitivity.json):
- Restaurant: about 1 in 3 new customers orders in each of months 2–3 (34.2%, 31.8%), easing to ~27% by month 5 (27.4%); month 1 reads 24.8% but is a lower bound (early-month starters: 33.0%); October depresses every cohort to 18–23%.
- Retail (435 recorded Retail-first users, cohorts of 20–89): back on Wolt 36.8% / 45.7% in months 1–2, above Restaurant; back in Retail only 17.7% / 26.7%, below Restaurant's same-line rate in every cohort — most of this cohort's returners order restaurants (78%).
- Q2a assumptions; Q2b problems (lead: month-1 gap; Retail coverage; October; partial windows; venue labels); Q2c additional data.

| Claim | current | threshold | noise | first observable |
|---|---|---|---|---|
| Retail back-on-Wolt > Restaurant (M1–2) | +12.0pp M1, +11.5pp M2 pooled; 6/6 cohorts | matched gap ≤ 0 or CI overlap at M1–2 | Retail pooled CI ±5pp | complete Retail first-purchase data / later cohorts |
| Retail same-line < Restaurant | −7.0pp M1, −7.5pp M2; 6/6 cohorts | gap ≥ 0 | Retail pooled CI ±4–5pp | same |
| October dip = calendar | 6/6 Restaurant cohorts fall | any cohort not falling; November rebound | ±0.8pp | November 2020 purchases |
| Month 1 understated (data gap) | M1 33.0→16.0% across day bands; M2 flat 33.3–33.6% | M1 flat across first-purchase day bands in a re-extracted order log | ±0.9pp per band | data owner / re-extract |

Outline (h2): 1 Restaurant triangle; 2 Retail paired triangle; 3 pooled curves Retail vs Restaurant; 4 reading guide (October calendar dip; month 1 understated); 5 Assumptions; 6 Data problems; 7 Additional data; Watch Items; Appendix (pooled values incl./excl. Oct, sensitivity); Methodology (+ SQL).
Watch items: Retail coverage gap; October cause; early-repeat gap; partial Mar/Sep cohorts.

## 5. Packaging Plan
- brief.html; 3 figures: (1) Restaurant heatmap; (2) Retail paired heatmap "back on Wolt" | "back in Retail" (one SVG), subtitle scoped to "435 users whose first recorded purchase is Retail"; shared blue sequential scale 0–55%, October cells marked, partial cell grey, month-1 column flagged as lower bound; (3) pooled curves M1–M5 excl. Oct: Restaurant blue #2a78d6, Retail (435 users) back-on-Wolt orange #eb6834 solid, Retail back-in-Retail orange dashed; Retail 95% whiskers; month 1 marked lower bound. Bespoke SVG, light only.
- SQL shared as root `retention_cohorts.sql` (DuckDB) and reproduced in the brief appendix.
