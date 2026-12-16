# Ranking and selection

> **If you read nothing else:** carry the support beside every ranked estimate and
> rank only what clears a floor set in advance; say which neighbouring ranks are
> separable; and rerun the list under the plausible alternatives to separate firm
> picks from close calls.

A ranking or a short list ("the top 10", "the short list for a pilot") turns estimates into
an order, and a cut-off turns a near tie into an in-or-out decision. The arithmetic
can be right while the order is not established. This guidance does not require a
particular interval method, screen, or number of sensitivity runs; it names what a
reader needs to be able to trust the list.

## Say what is ranked, and on what

State which unit counts as one item, the measure, and eligibility before ranking. Totals
reward existing scale; per-unit averages reflect historical utilization, which holds for an
added unit only if demand absorbs it. When ranking where to add capacity, compare one added
unit's physical output against each candidate's current volume and flag small-base picks
where historical averages extrapolate poorly. State which question the metric answers, and
show both when they disagree.

Set screens and thresholds before seeing which items pass — record them in `map.md`
Block 1 plus a timestamped pre-commitment line in `run_log.md`. A threshold chosen after
the result is a selection, not a screen.
A requirement stated in the ask — capacity, compatibility, or an explicit service-level
rule — is a hard constraint: fail it and the item is out, including if a later check
exposes the failure. 'Close call' applies to noisy estimates near a screen threshold
you chose.

## Give each estimate the evidence it stands on

Carry the support (rows, sampled units, events) beside every ranked estimate, set an
evidence floor, and rank only what clears it. Extreme averages come from thin
samples, so an unfiltered ranking tends to put its least reliable items at the top.

Apply [Data handling](data-handling.md) before ranking: weight bucketed rows by their
count column, put sample or subset counts on the population's basis before combining
them with complete counts, decide how to treat non-measurement values (zeros,
sentinels) and SQL `NULL`s in threshold expressions, and size the alternative choice.

## Show how firm the order is

Put an interval on the estimates that drive the order and say which neighbouring
ranks are separable. When two items' intervals overlap, the order between them is
not established: say so instead of narrating the difference.

For a selection, report the margin: how far each chosen item clears each screen, and
how narrowly the nearest excluded items miss. A pick that passes by one observation
is a close call and is labelled as one in the recommendation, not only in a caveat.

Rerun the selection under the plausible alternatives (the two or three alternatives
most likely to change the list) and count how often each pick survives, leaving the
base case out of the count. Separate firm picks from close calls on that evidence.
The flip test for a selection is the alternative definition most likely to change
the list; report the list it produces, not only that it changes.

The top of a ranking is itself a selection: among many noisy estimates the winners are
partly the lucky ones, and their lead overstates what they will deliver. Where noise per
item is material next to the gaps between items, validate stability across a split (another
period, or one half of the sample scored on the other) or shrink noisy estimates toward the
group mean, keeping the full-data ranking for final picks while sizing expected payoff
from the shrunk or held-out figure and reporting how much of the list survives.

When a projection rests on a fitted relationship, report the fit at the level it is
applied (a fit to group means can look far better than the same fit to individual
units) and show how each chosen item's own observed value compares with the fit.

## Report what was computed

The skill's claim-strength rules apply in full: every check that bears on the list
appears in the brief whichever way it came out, and quantifiers are checked like
numbers. For a selection, that includes the alternative lists, the margins, and the
nearest exclusions.

**Example:** Stores are ranked on margin per visit to choose three for a refit. Two
of the top three rest on fewer than 30 sampled receipts, and the third store passes a
footfall screen by two visits while the fourth misses it by one. With a 100-receipt
floor the list changes; with the screen moved 10% either way the third and fourth
swap. The honest result is one firm pick and two close calls, with the fourth store
named as the alternative.
