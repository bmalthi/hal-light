# Independent review and post-review revisions

> **If you read nothing else:** split the fresh-context review across the two natural phases
> of a Full run — **Stage 1 (Map Challenger, pre-HTML)** attacks `prompt.md`, `<run>/map.md`,
> and `scratch/` scripts/results (`Steps 1–2`) before any HTML or charts are built; **Stage 2
> (Delivery Audit, post-HTML, 1 turn, read-only, zero SQL)** checks `prompt.md`,
> `<run>/map.md`, `brief.html`, and `--claims` output (`Steps 3–4`). Both log timestamps and
> findings in `scratch/review/findings.md` without inheriting early guesses from `run_log.md`.

## 1. Two-stage split checklist

### Stage 1 — Pre-HTML Map Challenger (heavy analytical & code audit)
**Inputs:** `prompt.md`, `<run>/map.md`, schemas/docs (if any), saved `scratch/*.sql/.py`,
and saved result files (omit `run_log.md` so early guesses cannot anchor the challenger).
**Budget:** Log `Reviewed: <ISO-UTC>` + findings in `scratch/review/findings.md`; may run
at most 1–2 short check scripts inside `scratch/review/` where inspection exposes an
untested boundary or choice; they may draw their own plots (never read the analyst's).

1. **Step 1 — Rivals & constraints from `prompt.md` alone.** Before trusting `<run>/map.md`,
   read `prompt.md` and name the 1–2 explanations, alternative picks, or hard actor
   constraints most likely to reverse the call. Then check whether `<run>/map.md` settles
   each empirically (only `[~]` with missing column/table named is exempt).
2. **Step 2 — Read-first code, boundary & trigger audit.** Inspect saved SQL/Python and quote
   the exact `file:line` implementation for:
   - dedup keys & aggregation grain;
   - weights (mandatory frequency-bucket count/weight columns across averages, medians,
     quantiles, and rates, plus entity-size weighting choice);
   - date boundaries and right-censored tails (`>` vs. `>=`, truncated trailing periods);
   - table coverage parity and rate numerators/denominators; and
   - action-capacity plug-ins, unit-economics denominators, and the 4-column reversal trigger
     table in `<run>/map.md` (already tripped, inside normal noise, or unobservable in time).
   Derive what each should be from `prompt.md` and schemas, trace one boundary-dated or
   thin-support unit, verify no
   script results in `scratch/` weaken the call while staying uncited in `map.md`, and apply
   [Prediction and validation](prediction-and-validation.md) when evaluating a forecast or
   targeting model. Then read Block 4 as the contract with packaging: flag any takeaway
   sentence stronger than its evidence, and name any number a decision-maker would ask
   for that no saved output holds (baseline and comparison, difference with uncertainty,
   normal-variation yardstick, consequence in the reader's units, each trigger's current
   value and threshold).

### Stage 2 — Post-HTML Delivery Fidelity Audit (lightweight, read-only, zero SQL)
**Inputs:** `prompt.md`, `<run>/map.md`, `brief.html` (plus `brief.md` for Marp decks), and
`verify_brief.py --claims` stdout. Do **not** run shell/SQL queries or re-audit scripts.
Runs before `layout_check.py` and the PNG look, so its fixes never undo visual work.
**Output:** Append `Delivery-Audit: <ISO-UTC>` and Stage 2 findings to `findings.md`.

3. **Step 3 — Fidelity, coverage & self-contradiction audit.** Check the deliverable against
   `prompt.md` and settled `<run>/map.md`:
   - every `prompt.md` sub-question, composite leg, and weakening check is answered where
     expected (no dropped asks or buried caveats);
   - zero prose overclaiming beyond `<run>/map.md` (no `"no effect"` on underpowered cuts);
   - no `[~]` explanation in a heading, pattern name, or fork of the call, even if
     `map.md` has it;
   - every heading, slide title, and pattern name says no more than its Block 4 takeaway
     sentence (flag a cause, direction, or size the sentence does not state);
   - zero semantic visual/table slips (`.up`/`.down` polarity flipped on harm metrics such as
     churn, cost, or delay; chart/table mismatch; unflagged partial periods; `.eq-row` unit
     mismatches; wrong scope or window in `backmatter`);
   - zero **self-contradictions**: any `Watch Item`, `.slide-note`, `.caveat`, or footnote
     that qualifies away, reverses, or contradicts a headline, recommendation, or parameter
     is an automatic **`[blocker]`**; and recommended picks still satisfy constraints and
     do not trip their own reversal triggers.
4. **Step 4 — Headline & numbers parity.** Cross-check `verify_brief.py --claims` output
   and secondary table/body numbers against `<run>/map.md` and `scratch/` result files
   (anything stronger than or contradicting `<run>/map.md` is a finding; numbers outside
   `map.md` that reveal an unvetted leap rewind to Stage 1). `--claims` names the JSON
   file and key behind each matched number: confirm the key is the metric the sentence
   states. Treat `no JSON key`, `(+N more)`, `weak match`, and `magnitude match (check
   sign)` as prompts to look, not as passes, and read its closing `coverage:` and
   `sources:` lines. A number `--claims` reports as unmatched, or a result file written
   after the last `Reviewed:` stamp, was computed during packaging: confirm it is plain
   arithmetic on reviewed outputs or a labelled judgment threshold, else rewind to
   Stage 1.

## 2. Findings format, premise-valid closure & rewindable review loop

- **Reviewer writes `scratch/review/findings.md`:** Stage 1 opens with
  `Reviewed: <YYYY-MM-DDTHH:MM:SSZ>`; Stage 2 appends `Delivery-Audit: <YYYY-MM-DDTHH:MM:SSZ>`.
  List numbered findings (`1. [blocker] ...` / `- [major] ...` / `[minor]`) naming the
  claim/`map.md` line/`file:line` and contradictory evidence.
- **Rewind anytime on structural errors:** If Stage 1 or Stage 2 exposes a broken frame,
  join grain, denominator, or recommendation, delete or overwrite superseded `scratch/`
  outputs, log `## Reset` in `run_log.md`, rewrite `<run>/map.md`, rebuild `brief.html` in
  place, and re-run Stage 1 from the top — never patch HTML prose around flawed math.
- **Clean or `[minor]`-only pass (`0 [blocker]` and `0 [major]`):** Apply any `[minor]`
  polish directly, record `Disposition:` for `[minor]` items (or `0 [blocker], 0 [major]` on
  a clean pass) in `findings.md` and summary counts in `run_log.md`, and move on with
  **zero extra review rounds** for that stage.
- **Three-exit closure (`[blocker]` or `[major]` found):** Record `Disposition:` beneath each
  finding in `findings.md` and log closed counts in `run_log.md`. A data- or
  constraint-backed finding changing a pick, call, headline number, or parameter closes
  **only** by:
  1. changing the pick, call, number, or parameter;
  2. refuting the finding with a logged check that could have confirmed it; or
  3. presenting both valid specifications conditionally — **valid only** when both options
     are operationally feasible under `prompt.md`'s actor and constraints *and* available
     data cannot separate them (never when an option violates `prompt.md`, mixes populations,
     pools a partial/right-censored period, or the choice turns on an untested explanation:
     keep one call, with it as the trigger).
  A caveat, footnote, or watch-item alone never closes a finding or resolves a Step 3
  self-contradiction.
- **Substantive verification until clean:** After closing every `[blocker]` and `[major]`
  in a stage, re-run that stage's review pass (delta check of changed claims/blocks, or full
  Stage 1 if frame, call, pick set, or steer constraints changed) and update its timestamp in
  `scratch/review/findings.md` until **zero `[blocker]` and zero `[major]` errors remain**
  (if two valid specs genuinely oscillate across passes, close via Exit 3 rather than
  looping past 4 passes).
- **Screen-1 disclosure strictly for missing data:** Disclose an unresolved gap on screen 1
  *only* when the dataset lacks the required column, table, or horizon (`"Independent review
  not completed"` only when review could not run) — never for unfixed bugs or a round cap.

## 3. Follow-up & extended steers (`## Steer — YYYY-MM-DDTHH:MM:SSZ`)

Append every steer verbatim to `prompt.md` under `## Steer — <ISO-UTC>`, then branch:

- **Packaging / cosmetic steer** (*"convert to Marp slides"*, *"export PDF"*, *"tighten
  layout"* — zero new data queries or altered assumptions): update Block 5 of `<run>/map.md`
  (`Updated: <ISO-UTC>`) on every steer, skip SQL and Stage 1, regenerate `brief.html` (and
  asked PDF; adding a separate requested deliverable such as a second deck does not require
  re-exporting an untouched existing `brief.html`), run `verify_brief.py --claims`,
  then **Stage 2 Delivery Audit**, `layout_check.py`, one PNG look, and
  `verify_brief.py --strict`.
- **Analytical / scope steer** (new cut, changed metric/window/constraint, *"dig deeper"*):
  1. **First edit = `<run>/map.md`:** add the steer and open `[?]` before running queries.
  2. Re-compute and re-evaluate the call (putting confirming open-ended checks in
     `section.appendix` / `APPENDIX`, and direct new questions or call-changing findings in
     the main body), bumping `Updated: <ISO-UTC>` in `<run>/map.md`.
  3. Re-run **Stage 1 Map Challenger** (full if frame/call/picks/constraints changed, delta
     otherwise), rebuild `brief.html` (never hand-patching past `map.md`) and affected SVGs +
     `methodology.md`, log caveat-removal reasons in `run_log.md`, run `verify_brief.py
     --claims`, and finish **Stage 2 Delivery Audit**, `layout_check.py`, one PNG look, and
     `verify_brief.py --strict`.
