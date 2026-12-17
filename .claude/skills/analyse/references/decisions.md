# Decisions

> **If you read nothing else:** make the call. Say which parts of it the data
> settles and which rest on labelled judgment; give the trigger that would reverse
> it and, when an open gap could still flip the call and is worth pricing, the next step
> that buys the missing evidence (otherwise say none is needed). "Insufficient data" is
> never the answer — the answer is the best action given the gap, and sometimes that
> action is to stop.

Most decisions are made before the data that would settle them exists. The analysis
pushes the data as far as it defensibly goes, then reasons openly about the rest.
This guidance names what a decision-maker needs; it prescribes no decision model and
no default answer.

## Lay out the options and what being wrong costs

Name the realistic options, including partial ones (continue for some segments,
continue with a holdout, pause, stop). For each, say how reversible it is — how fast
and at what cost it can be undone — and what the two wrong calls cost: acting when
you shouldn't have, and not acting when you should. When the costs are lopsided, the
call can be clear even while the estimate is not. Check beside the data, in the
prompt, or in a linked spec first; if a cost or input remains unobserved, show a
labelled what-if (the breakeven plus the call at a few illustrative values) rather
than stalling to ask or inventing a benchmark.

## Separate what the data settles from what it can't

Use `map.md`'s `Evidence coverage` block. For each part of the decision, state
whether this run's data settles it, bounds it, or cannot speak to it (outcomes not
yet observed, a missing dimension, no comparable unit observed without the change).
Run the discriminating cuts first; judgment covers only what remains.

## Decide without the missing number

When a quantity the call depends on can't be measured, find where the decision
turns rather than guessing the value: "option A wins only if the defect rate rises by
less than X points" or "the programme pays only if repeat orders lift by at least Y". Then
say whether that threshold looks easy or hard to cross, and on what evidence. Never
fill the gap with a recalled benchmark. Count each cost once: a payback or breakeven that
sets an upfront outlay against a per-unit figure already net of a charge for the same asset
(depreciation, lease, ownership cost) recovers the capital twice. Use the figure before
that charge.

## Buy the missing evidence — or don't

Name the evidence that would settle the open part: what data, how soon, at what
cost. Waiting has a price too; say whether the evidence is worth its cost and delay,
or whether to act now. When a change was applied everywhere at once there is no untouched
group going forward unless you create a holdout or rollback test (earlier units observed
over those same dates serve as a control only when existing units were grandfathered out of
the change). A holdout or staged rollout is often the cheapest new
evidence, but only worth recommending when the open question could change the call.

## State the call so it can be acted on and revisited

Follow `SKILL.md` for the 4-part decision summary (and [Packaging](packaging.md) for slide
placement); label close calls in the recommendation itself, not only in caveats. Record
each settled trigger's 4-column read-back in `map.md` Block 4: (1) each recommended pick's
current value, (2) proposed threshold, (3) normal movement over the same window length when
nothing is happening, and (4) first date observable (`n/a — external input` for external
cost/policy triggers). Rewrite any trigger already tripped, inside normal noise, or
unobservable in time.

**Example:** A retailer must decide by quarter end whether to renew a loyalty
programme that costs, per the finance lead, 1.2M a quarter. Spend per member is up,
but the run shows members were already the heaviest buyers before launch, and the
gap barely moved after it. At the user-stated margin, renewal pays only if the
programme lifts member spend by at least 6%; the post-launch change in the
member-versus-non-member gap is 1% against period-to-period swings of ±2%, so the
data cannot show a lift anywhere near that. The call: **don't renew**. Relaunching
later is possible but costly; the trigger to revisit is a finance cost below 0.6M a
quarter, where a 3% lift — the most the data can't rule out — would cover it. A
holdout isn't recommended: no plausible result would reach the 6% bar.

**Where it misleads:** a breakeven built on an unconfirmed cost stated as fact looks rigorous
and isn't — label any unobserved input plainly and pair the breakeven with the illustrative
what-if table above.
