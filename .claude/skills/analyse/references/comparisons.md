# Comparisons

> **If you read nothing else:** compare like with like at the same age and over the
> same dates; place both sides of the difference in a longer series to see whether
> either is unusual; and size the difference against how much the metric moves when
> nothing is going on.

A difference between periods, groups or versions can reflect the thing being
compared, an unusual starting or ending point, a difference in who is being compared,
or ordinary noise. Check those before interpreting the size or direction.

## Compare like with like

Hold fixed what the question doesn't ask about: the population definition, the age
or exposure of the units, and the calendar dates over which outcomes were observed.
When one side was observed over different dates from the other, anything that
changed between those dates rides along with the comparison. Units the change didn't
reach, observed over the same dates, separate the change from what else happened
then — including earlier units still active after a change that applied only to new
ones — provided both sides moved together before the change and neither could spill
into or cannibalize the other. If no such units exist, say the comparison cannot separate them.

## Check the endpoints

Place both periods in a longer series using the same metric and population
definition. Start with enough comparable history to see whether either endpoint is
unusual; choose the span and granularity for the business cadence and data available.
An existing trend pull may already answer this. A two-period comparison does not
automatically require a forecasting or seasonality model.

If an endpoint stands out, investigate what could change the interpretation:
incomplete data, a calendar difference, a temporary disruption, or a persistent
change. A low observation alone does not establish an outage. Use supporting
evidence to distinguish these explanations, and examine segments when an aggregate
hides materially different patterns.

## Size it against noise

Before explaining a difference, show how much the same metric moves between
comparable periods or groups when nothing in particular happened. Useful yardsticks:

- the spread of earlier period-to-period changes in the same series;
- a placebo split — the same comparison drawn where no change occurred;
- an interval on the difference, with n beside each rate.

Nominal intervals assume independent observations; consecutive periods of one series
usually aren't independent, so prefer the empirical spread when they disagree. With few
independent clusters or time periods on one side, cluster-robust and bootstrap intervals
run narrow: report an interval that respects the dependence (or permutation/group bounds)
with the count of independent units stated alongside it, never size a detectable effect or
equivalence claim from a narrow naive interval, and treat a simulation from one random
seed as a single draw. A difference inside the usual range is "no detectable change at this
resolution", which answers the question; it doesn't establish that nothing changed.

Spread and correlation depend on the window they are computed over: a trend inside the
window inflates both, and a longer window holds more of it. Before reading a change in
volatility or co-movement as a break, compare windows of equal length on detrended values
or period-to-period changes; earlier windows of that length are the yardstick.

## Preserve the requested comparison

Report the actual requested difference. If an unusual endpoint distorts its meaning,
add a relevant contextual comparison and explain why it changes the interpretation.
Choose that baseline for comparability, state its constituent periods, and avoid
selecting it because it supports the preferred story.

Do not remove inconvenient periods solely because they look unusual. When an
adjusted comparison is justified, retain the raw result and explain what was
excluded or adjusted. If the available history cannot establish a typical level,
limit the conclusion accordingly.

**Example:** Orders rise after a documented checkout outage. The adjacent-period
increase answers the requested question; comparison with comparable pre-outage
periods helps distinguish recovery from growth beyond the earlier level. Neither
the increase alone nor its timing establishes how much the outage caused.

**Where the check misleads:** a placebo split drawn over a quiet stretch understates
normal movement if the period being explained sits in a volatile season; draw the
yardstick from comparable periods, not merely recent ones.
