Reviewed: 2026-12-07T18:53:18Z

(Stage 1 Map Challenger — fresh-context reviewer subagent; the subagent could not write files, so the parent saved its report verbatim in substance below.)

Rivals named from prompt.md before reading map: R1 any-line vs same-line retention definition; R2 month clock / observation (partial months, early repeat purchases).
Check script: scratch/review/check_01.py (aggregates only).

Verified OK: dd.mm.yy parse (sql:27,37; first field 1–31, 49,042 fp / 158,707 pu rows with day >12); grain (sql:50–57 one row/user; sql:62–73 one row/user-month; matches 07 pandas recompute); denominators (sql:76–79 all users; full grid + LEFT JOIN sql:81–91,111 keeps zeros); boundaries (sql:72 `>` drops only 39 same-day rows, month 0; sql:102 greys March k=1); October complete (all days present, flat drop from Oct 1, ~900 cohort-user rows/day vs 1,500–2,100 in Sep).

1. [major] Headline pooled numbers include October although map calls it a calendar shock. map l.34–35 quote retention_pooled.csv (sql:120–132 filters only month_fully_observed). M7 is 100% Oct, M6 50% Oct. Excl. Oct: Restaurant M2 32.2→34.2, M3 29.8→31.8, M5 24.4→27.4, M6 21.7→27.0; Retail M2 43.4→45.7, M3 34.0→37.4. Fix: headline + line chart on excl-Oct curve, drop M7, flag M6 single partial cohort; add Oct flag / excl-Oct pooled to SQL; Retail M3 = 34.0% (111/326) not 34.1%.
   Disposition: FIXED — SQL now flags October and outputs retention_pooled_excl_oct; headline/curve use excl-Oct M1–M5 (M6 shown as March-only, M7 dropped from curve); Retail M3 corrected. See scratch/09_revisions.py, scratch/out/revisions.json.
2. [major] M1<M2 likely a data artifact, not behaviour (map l.27 "[+] lag pattern", l.34 "peak in month 2"). Cohorts 04-21..06-22 (n=20,991): only 0.5% return within 3 days, 2.5% within days 1–10, first returns peak days 31–40; yet 100,143/169,144 consecutive pu gaps are 1–7 days. 08(c) weakens rather than supports "lag". Fix: downgrade to [~] likely artifact, drop "peak in month 2" takeaway, flag M1 as likely understated, lead Q2b with it, change trigger.
   Disposition: FIXED — re-tested with a like-for-like per-user check (same users: first-return gap vs gap to their next purchase) in 09; map l.27 now [~] "likely extraction artifact, M1 likely understated"; month-2 peak removed as a behavioural takeaway; Q2b leads with it; trigger row rewritten.
3. [major] Retail cohort probably not representative of Retail customers. 435 cohort users vs 2,976 Retail orphans; orphans 2,953 Retail-only / 335 Restaurant-only / 23 both, vs Retail-first returners 60 Retail-only / 109 Restaurant-only / 108 both. Fix: scope every Retail claim + chart title to "the 435 users whose first purchase is recorded as Retail"; explicit caveat in Q2a/Q2b; "drift to restaurants" scoped to this cohort.
   Disposition: FIXED — scope applied in map and planned brief text/titles; recomputed line-mix counts in 09.
4. [major] Retail chart definition: prompt's "retention for the Retail product line" supports same-line reading as much as any-line; differ ~2x. Exit 3: show both in main body (paired heatmaps, shared scale).
   Disposition: FIXED (Exit 3, both specifications) — Figure 2 is a paired Retail heatmap: "any Wolt order" | "Retail order"; shared colour scale.
5. [minor] Sign test over 27 non-independent cells overstated; cohort-level 7/7 (p≈0.008); pooled CIs separate only M1–M2, M3 marginal, overlap from M4. Disposition: applied — cite cohort-level 7/7 and scope "returns more often" to M1–M2 (09).
6. [minor] Pooled curves include partial Mar/Sep cohorts (sql:131 ignores cohort_month_complete). Disposition: disclosed in assumptions; sensitivity in 09.
7. [minor] l.26 Sep range is 24.4–31.7%; +11.3pp not +11.4pp; Retail 6/6 Oct falls within Retail noise; l.28 pooled mix changes with k. Disposition: applied in map rewrite.
8. [minor] Uncited settled rival: 0 pu rows before first purchase rules out "Retail-first users are existing Restaurant customers" (from 21 Apr on). Disposition: added to map §3.

Summary: 0 [blocker], 4 [major], 4 [minor].

---
Reviewed: 2026-12-07T18:58:59Z  (Stage 1 delta pass 2 — fresh-context reviewer subagent; check script scratch/review/check_02.py, stdout only)

F1 closed (sql is_october_2020 + retention_pooled_excl_oct; 1,887→987 purchases/day confirmed). F2 closed on claim, not evidence (see 1). F3 mostly closed (see 4). F4 closed (Restaurant max any/same gap 0.20pp, Jun M1).
All map §3–§4 numbers re-checked against retention_pooled_excl_oct.csv / revisions.json / retention_cells.csv: match.

1. [major] 09(i) like-for-like gap test is not a fair test (habit formation; censoring of ≥2-return users); 24.8% month 1 is a lower bound. Discriminating test: Restaurant month-1 retention falls with first-purchase day-of-month 33.0% (1–10, n=11,147) / 24.2% (11–20, n=20,403) / 16.0% (21–31, n=16,405) — complete data would push the other way; day≥24 starters 0.0% return within 7 days; 0 next-month rows within 7 days. Fix: cite the day-of-month gradient, restate month-1 as lower bound (early-month 33.0%), mark lower bound in Fig 3, change trigger.
   Disposition: FIXED — reproduced in own instrument scratch/10_month1_artifact.py → out/month1_artifact.json (same numbers; plus month-2 control flat 33.6/33.3/33.6% across bands; min gap to a next-month purchase = 10 days). map §3 now [+] data gap, month 1 = lower bound, 09(i) marked superseded; §4 takeaway and trigger row rewritten; Fig 3 and Fig 1/2 flag month 1.
2. [minor] Cohort counts mix excl./incl.-October bases (7/7, p≈0.008, 25/27 vs stated excl.-Oct basis 6/6, p=0.016, 19/20). Disposition: applied — map cites 6/6, p=0.016, 19/20 (instrument scratch/11_brief_data.py) with incl.-Oct as sensitivity.
3. [minor] Month-1 comparisons across cohorts/lines confounded by day-of-month mix. Disposition: applied — cohort-to-cohort month-1 differences marked [~] not interpreted; Retail vs Restaurant month-1 gap checked within each day band (Retail higher in all three bands, 10).
4. [minor] Retail scope missing from figure titles. Disposition: applied — Fig 2/3 subtitles scoped to "435 users whose first recorded purchase is Retail".
Nits: detectability wording softened to "roughly 20–25pp"; map timestamp corrected.

Summary pass 2: 0 [blocker], 1 [major] (fixed), 3 [minor] (applied).

---
Reviewed: 2026-12-07T19:03:41Z  (Stage 1 delta pass 3 — fresh-context reviewer subagent; check script scratch/review/check_03.py, stdout only)

0 [blocker], 0 [major]. Pass-2 major and cohort-count minor confirmed closed; all map §3–§4 numbers re-verified against outputs; 10_month1_artifact.py SQL measures what the map says.
1. [minor] Gap is anchored on the first purchase (≈0% returns within 7 days for every first-purchase day band), not only the month boundary; framing "day ≥24 → 0.0%" / "0 next-month vs 935 same-month" reads as a boundary effect.
   Disposition: applied — reproduced in own instrument (10_month1_artifact.py, return_rate_by_days_since_first_by_band: d1–7 = 0.0/2.1/1.5%, d29–35 = 10.2/7.3/10.6%); map and brief reworded: "very few repeat orders in the first 1–3 weeks after any first order; the later in the month, the more of this gap lands in month 1".
2. [minor] "Lower bound" holds only if repeat rows are missing (misdated first purchases also fit). Disposition: applied — wording "lower bound if, as most likely, early repeat orders are missing (unconfirmed)"; 33.0% presented as least-affected reading, not the true value.
3. [nit] 10's month-1 eligibility starts 04-21 (could start 04-01); biases against the finding. Disposition: no change (conservative).
4. [nit] map timestamp. Disposition: fixed.

Stage 1 closed: 0 [blocker], 0 [major].

---
Delivery-Audit: 2026-12-07T19:08:00Z  (Stage 2 pass 1 — fresh-context reviewer subagent, read-only, zero SQL; the auditor could not read the clock and wrote an estimated 19:45Z, so the parent recorded the actual completion time)

1. [blocker] Bottom line ("a gap in the purchase extract understates it"; "early repeat orders are missing") and h2 ("…from the calendar and the extract…") state a [~] mechanism as fact; Watch Item 1 ("if first-purchase dates are wrong instead, month 1 could move either way") qualifies it away → self-contradiction.
   Disposition: FIXED (changed text) — bottom line now "most likely understated … for a reason not yet confirmed" and "early repeat orders appear to be missing"; h2 "…the calendar and a data gap…"; "Month 1 is likely understated"; Fig 1/2 footnote, Fig 3 band label/subtitle/caption and appendix note now say "likely lower bound"; Q2c "would show whether early repeat orders are missing".
2. [major] h1 and Retail h2 not scoped to months 1–2 / recorded Retail starters (map l.7, l.24).
   Disposition: FIXED — h1 "recorded Retail starters return to Wolt more often in months 1–2"; Retail h2 "in months 1–2 the 435 recorded Retail-first customers…".
3. [minor] Recommendation "missing Retail first purchases" states [~] cause. Disposition: applied — "until the 2,976 Retail buyers without a first-purchase record are explained"; bottom line "most Retail buyers have no first-purchase record".
4. [minor] "so it is not explained by the extract gap" overreaches. Disposition: applied — "the day-of-month pattern of the early-order gap does not produce it".
5. [minor] 5-point threshold inconsistent with M3 gap 5.6. Disposition: applied — Retail 95% ranges stated as ±5 at month 1 widening to ±8 by month 5 (computed from retention_pooled_excl_oct.csv); M3+ "ranges overlap".
6. [minor] Window mismatch Jul–Sep vs 2.0–2.9. Disposition: applied — recorded Retail first purchases/day Jul–Sep 1.0–2.9.
7. [minor] "about half of those who return buy Retail again" understates (61% ever). Disposition: applied — "in any month only about half or fewer of those returning buy Retail" (M1 48%, M2 58%, M3+ ≤47%).
8. [minor] map rounding (M3 same 17.6, CI 21.9). Disposition: applied to map.md.

Summary Stage 2 pass 1: 1 [blocker], 1 [major] (both fixed by changing text), 6 [minor] (applied).

---
Delivery-Audit: 2026-12-07T19:12:30Z  (Stage 2 pass 2, delta — fresh-context reviewer subagent, read-only; auditor wrote "time unknown", parent recorded completion time)

Pass-1 blocker closed by changed text; pass-1 major closed for h1 and Retail h2. All numbers re-verified against retention_pooled_excl_oct.csv / brief_numbers.json.
1. [major] Bottom line Retail claim "come back to Wolt more often (45.7% vs 34.2% in month 2)" not scoped to months 1–2 (Watch Item 4 / Fig-3 h2 / map l.24).
   Disposition: FIXED — "come back to Wolt more often in months 1–2".
2. [minor] h2 "a data gap" / "With complete data" assumes missing rows. Disposition: applied — "a data artifact"; "With complete, correctly dated data".
3. [minor] "about half or fewer" understates M2 (58%). Disposition: applied — "at most about 6 in 10 … and under half from month 3".
4. [minor] Problems row "Retail first purchases look under-recorded" leans to one explanation. Disposition: applied — "Most Retail buyers have no first-purchase record".
5. [minor] "calendar dip" implies one-off. Disposition: applied — "calendar-month drop"; bottom line "dropped together … calendar-month effect".
6. [minor] Bottom line "before using these curves" vs Recommendation "use months 2–5 now". Disposition: applied — "Before using month 1 or the Retail curves for targets…"; Fig-3 h2 now "Recorded Retail-first customers…".

Summary Stage 2 pass 2: 0 [blocker], 1 [major] (fixed), 5 [minor] (applied).

---
Delivery-Audit: 2026-12-07T19:14:00Z  (Stage 2 pass 3, narrow delta — fresh-context reviewer subagent, read-only; auditor wrote "time unknown", parent recorded completion time)

0 [blocker], 0 [major]. Pass-2 major and all minors closed by changed text; no [~] item stated as fact.
Minors — Disposition: all applied with zero extra rounds:
1. "only 26.7% order Retail again" read as cumulative; "Most of them" ambiguous → "only 26.7% order Retail in month 2"; "Most of those who return come back for restaurants".
2. Q2c "why Retail starters move to restaurants" unscoped → "recorded Retail starters".
3. Recommendation "would close both questions" vs Q2c → next steps split: one-month order re-pull (month 1), pre-March order history (Retail origin), November 2020 (October).
4. Fig 1/2 legend "dip" → "drop together".
5. "all 6 comparable cohorts" → "(across months 1–5, 19 of 20 matched cells)".

Stage 2 closed: 0 [blocker], 0 [major].
