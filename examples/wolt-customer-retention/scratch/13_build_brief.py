"""Build brief.html from the template stylesheet, the saved outputs and the rendered SVGs."""

import html
import json
import re

import pandas as pd

RUN = "."
TPL = "../../.claude/skills/analyse/assets/brief_template.html"

style = re.search(r"<style>.*?</style>", open(TPL).read(), re.S).group(0)
style = style.replace("</style>", "  pre.sql { font: 11.5px/1.45 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; background: #f6f8fa; padding: 12px 14px; white-space: pre-wrap; overflow-wrap: anywhere; border-radius: 4px; }\n</style>")

cells = pd.read_csv(f"{RUN}/scratch/out/retention_cells.csv", parse_dates=["cohort_month", "activity_month"])
pe = pd.read_csv(f"{RUN}/scratch/out/retention_pooled_excl_oct.csv")
pi = pd.read_csv(f"{RUN}/scratch/out/retention_pooled.csv")
bn = json.load(open(f"{RUN}/scratch/out/brief_numbers.json"))
m1 = json.load(open(f"{RUN}/scratch/out/month1_artifact.json"))
rev = json.load(open(f"{RUN}/scratch/out/revisions.json"))
riv = json.load(open(f"{RUN}/scratch/out/rivals_and_sensitivity.json"))


def P(x, d=1):
    return f"{100 * x:.{d}f}%"


def pt(x, d=1):
    return f"{100 * x:.{d}f}"


def g(line, k, col="any"):
    return float(pe[(pe.line == line) & (pe.k == k)][col].iloc[0])


def gi(line, k, col="any"):
    r = pe[(pe.line == line) & (pe.k == k)].iloc[0]
    return f"{pt(r[col + '_lo'])}–{pt(r[col + '_hi'])}"


RS, RT = "Restaurant", "Retail store"
rs_users, rt_users = bn["restaurant_users"], bn["retail_users"]
svg = {k: open(f"{RUN}/scratch/charts/{f}").read() for k, f in
       [("f1", "fig1_restaurant_heatmap.svg"), ("f2a", "fig2a_retail_any.svg"), ("f2b", "fig2b_retail_same.svg"),
        ("f3", "fig3_pooled_curves.svg")]}

# Restaurant month-2 range across cohorts with a non-October month 2
rsm2 = cells[(cells.cohort_product_line == RS) & (cells.month_number == 2) & (cells.activity_month != "2020-10-01")]
m2lo, m2hi = rsm2.retention_any_line.min(), rsm2.retention_any_line.max()
band = {(x["line"], x["band"]): x for x in m1["month1_by_first_purchase_day_band"]}
band2 = {(x["line"], x["band"]): x for x in m1["month2_by_first_purchase_day_band_control"]}
rsc = cells[cells.cohort_product_line == RS]
sep_v = rsc[rsc.activity_month == "2020-09-01"].retention_any_line
oct_v = rsc[(rsc.activity_month == "2020-10-01") & (rsc.cohort_month <= "2020-08-01")].retention_any_line
sep_lo, sep_hi, oct_lo, oct_hi = sep_v.min(), sep_v.max(), oct_v.min(), oct_v.max()
ppd = bn["purchases_per_day_by_month"]
mix = rev["iv_retail_first_returners_retail_only_restaurant_only_both"]
returners = sum(mix)
food = mix[1] + mix[2]
orph_u, orph_rows, all_rt_rows = riv["f_orphan_retail_users_rows_totalretailrows"]
orph_all_u, orph_all_rows = riv["f_orphan_users_rows_all"]
orph_mix = rev["iv_orphans_retail_only_restaurant_only_both"]
orph_rate = riv["f_orphan_retail_first_seen_per_day"]
fpr_rate = riv["f_retail_first_purchases_per_day"]
relabel = {(x["line"], x["k"]): x for x in riv["b_venue_relabel_pooled_k1_3"]}
pooled_inc = {(r.cohort_product_line, int(r.month_number)): r for r in pi.itertuples()}
cc = {(x["line"], x["k"]): x for x in rev["ii_pooled_excl_oct_complete_cohorts_only"]}
max_cc_shift_rs = max(abs(cc[(RS, k)]["any"] - g(RS, k)) for k in range(1, 6))
gap = {k: g(RT, k) - g(RS, k) for k in range(1, 6)}
gaps_same = {k: g(RT, k, "same") - g(RS, k, "same") for k in range(1, 6)}
n_cells, n_hi, n_hi_same = bn["cells_excl_oct"], bn["cells_excl_oct_retail_higher_any"], bn["cells_excl_oct_retail_higher_same"]
coh = rev["iii_cohorts_compared"]
hw = riv["e_retail_ci_halfwidth_any_median_max"]
rs_hw = riv["e_restaurant_ci_halfwidth_any_median_max"]
m1nm = m1["next_month_purchase_min_gap_days_and_p1"][0]
late = m1["late_month_starters_day24plus_return_within_7d"]
gapb = {x["band"]: x for x in m1["return_rate_by_days_since_first_by_band"]}
rt_hw = {int(r.k): (r.any_hi - r.any_lo) / 2 for r in pe[pe.line == "Retail store"].itertuples()}
early = m1["early_return_rows_by_calendar_side"]
rs_n_range = (int(pe[(pe.line == RS) & (pe.k.between(2, 5))].users.min()), int(pe[(pe.line == RS) & (pe.k.between(2, 5))].users.max()))
rt_n_range = (int(pe[(pe.line == RT) & (pe.k.between(1, 5))].users.min()), int(pe[(pe.line == RT) & (pe.k.between(1, 5))].users.max()))

sql_text = open(f"{RUN}/retention_cohorts.sql").read()
sql_text = sql_text.replace("scratch/data/", "")

# ---------------- appendix tables
rows = []
for line, lab in [(RS, "Restaurant"), (RT, "Retail")]:
    for k in range(1, 7):
        r = pe[(pe.line == line) & (pe.k == k)].iloc[0]
        inc = pooled_inc[(line, k)]
        note = "*" if k == 1 else ("†" if k == 6 else "")
        rows.append(
            f"<tr><td>{lab}</td><td>{k}{note}</td><td class='r'>{int(r.users):,}</td>"
            f"<td class='r'><span class='nw'>{pt(r['any'])}</span><br><span class='sub nw'>{pt(r.any_lo)}–{pt(r.any_hi)}</span></td>"
            f"<td class='r'><span class='nw'>{pt(r['same'])}</span><br><span class='sub nw'>{pt(r.same_lo)}–{pt(r.same_hi)}</span></td>"
            f"<td class='r'>{pt(inc.retention_any_line)}</td></tr>")
pooled_table = "\n".join(rows)

retail_same_rows = []
for cm, gdf in cells[cells.cohort_product_line == RT].groupby("cohort_month"):
    vals = {int(r.month_number): r for r in gdf.itertuples()}
    tds = []
    for k in range(1, 8):
        if k not in vals:
            tds.append("<td class='r'></td>")
        elif not vals[k].month_fully_observed:
            tds.append("<td class='r'>n/a</td>")
        else:
            tds.append(f"<td class='r'>{vals[k].retained_same_line}/{vals[k].cohort_users}</td>")
    retail_same_rows.append(f"<tr><td>{cm.strftime('%b %Y')}</td>{''.join(tds)}</tr>")

doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Wolt cohort retention by product line, March–October 2020</title>
{style}
</head>
<body>
<main class="page">

  <div class="kicker">Customer retention · cohort analysis</div>
  <h1>About a third of new Restaurant customers order again in months 2–3; recorded Retail starters return to Wolt more often in months 1–2, but mostly to order food</h1>
  <div class="byline">Monthly retention by first-purchase cohort and product line · first purchases 12 Mar–21 Sep 2020, later purchases 21 Apr–31 Oct 2020 · prepared 7 Dec 2026</div>
  <div class="rule-bar"></div>

  <section class="bottomline">
    <p>Of the {rs_users:,} customers whose first order was from a restaurant, <b>about 1 in 3 order again in each of months 2 and 3</b> ({P(g(RS, 2))}, {P(g(RS, 3))}), easing to {P(g(RS, 5))} by month 5. Month 1 reads {P(g(RS, 1))}, but it is most likely understated: almost no repeat orders appear in the first weeks after a first order, for a reason not yet confirmed.
    The {rt_users} customers whose first recorded order was Retail come back to Wolt more often in months 1–2 ({P(g(RT, 2))} vs {P(g(RS, 2))} in month 2), but <b>only {P(g(RT, 2, 'same'))} order Retail in month 2</b>. Most of those who return come back for restaurants.
    <b>Before using month 1 or the Retail curves for targets, resolve two data issues</b>: early repeat orders appear to be missing, and most Retail buyers have no first-purchase record. Every cohort also dropped together in October 2020, which is a calendar-month effect rather than customers ageing.</p>
  </section>

  <section class="finding" data-claim="scratch/05_run_retention.py">
    <h2>Restaurant: about a third of each cohort orders again in months 2–3, easing to just over a quarter by month 5</h2>
    <p class="lead">Pooled across cohorts, October excluded: month 2 {P(g(RS, 2))} → month 3 {P(g(RS, 3))} → month 4 {P(g(RS, 4))} → month 5 {P(g(RS, 5))}. Each point is based on {rs_n_range[0]:,}–{rs_n_range[1]:,} users and is precise to ±0.6 points or better.</p>
    <p>The shape repeats from cohort to cohort. Month-2 retention sits between {P(m2lo)} and {P(m2hi)} for every cohort from March to July, so newer cohorts retain neither clearly better nor clearly worse. Individual Restaurant cells are precise to about ±{pt(rs_hw[0])} points. Restaurant-first customers who come back almost always order from restaurants: counting only Restaurant orders changes no cell by more than 0.2 points.</p>
    <figure class="fig">
      {svg['f1']}
      <figcaption>Each row is the month of a customer's first order; each column is the number of calendar months after it. Outlined cells fall in October 2020. Grey cells fall in a month the purchase file only partly covers.</figcaption>
    </figure>
  </section>

  <section class="finding" data-claim="scratch/09_revisions.py">
    <h2>Retail: in months 1–2 the {rt_users} recorded Retail-first customers return to Wolt more often than Restaurant customers, but at most about 6 in 10 of those returning buy Retail, and under half from month 3</h2>
    <p class="lead">Month 2, October excluded: back on Wolt {P(g(RT, 2))} (95% range {gi(RT, 2)}) vs {P(g(RS, 2))} for Restaurant; back in Retail {P(g(RT, 2, 'same'))} ({gi(RT, 2, 'same')}).</p>
    <p>Retail-first customers beat Restaurant-first customers on "any order" in all {coh} comparable cohorts (across months 1–5, {n_hi} of {n_cells} matched cells). On "a Retail order" they trail in all {coh} ({n_cells - n_hi_same} of {n_cells} cells). Of the {returners} Retail-first customers who ordered again, {food} ({food / returners:.0%}) ordered from a restaurant. Each Retail cohort has only 20–89 users, so a single cell can move by about ±{pt(hw[0], 0)} points by chance. Read the pooled curves below rather than individual cells.</p>
    <figure class="fig">
      {svg['f2a']}
      {svg['f2b']}
      <figcaption>Panel A counts any later order on Wolt; panel B counts only Retail orders. Both panels use the same colour scale as the Restaurant chart. Outlined cells fall in October 2020.</figcaption>
    </figure>
  </section>

  <section class="finding" data-claim="scratch/09_revisions.py">
    <h2>Recorded Retail-first customers stay on Wolt at a clearly higher rate only in months 1–2; their Retail repeat rate trails Restaurant every month</h2>
    <p class="lead">Back on Wolt: month 1 {P(g(RT, 1))} vs {P(g(RS, 1))} (+{pt(gap[1])} points), month 2 +{pt(gap[2])} points; month 3 {P(g(RT, 3))} vs {P(g(RS, 3))}, where the ranges overlap. Back in the same line: {P(g(RT, 1, 'same'))} vs {P(g(RS, 1, 'same'))} in month 1 and {P(g(RT, 5, 'same'))} vs {P(g(RS, 5, 'same'))} in month 5.</p>
    <p>The Retail figures rest on {rt_n_range[0]}–{rt_n_range[1]} users per point. Their 95% ranges are about ±{pt(rt_hw[1], 0)} points at month 1 and widen to ±{pt(rt_hw[5], 0)} by month 5. From month 3 the "back on Wolt" ranges for Retail and Restaurant overlap, so no difference is detectable at this sample size. The month-1 gap also holds within each first-order date band (shown below), so the day-of-month pattern of the early-order gap does not produce it.</p>
    <figure class="fig">
      {svg['f3']}
      <figcaption>Whiskers show the 95% range for each point. The Restaurant ranges are narrower than the dots. Hollow month-1 points are likely lower bounds. Month 6 is left off because only the March cohort reaches it outside October.</figcaption>
    </figure>
  </section>

  <section class="finding" data-claim="scratch/10_month1_artifact.py">
    <h2>Two patterns in the triangle come from the calendar and a data artifact, not from customers ageing</h2>
    <p class="lead">October: every Restaurant cohort fell from {P(sep_lo)}–{P(sep_hi)} in September to {P(oct_lo)}–{P(oct_hi)} in October, and purchases per day dropped from {ppd['2020-09-01']:,.0f} to {ppd['2020-10-01']:,.0f}.</p>
    <p><b>October is a calendar-month drop.</b> Cohorts aged 1 to 7 months all fell in the same month, which ageing cannot produce. The October file has every day present, with no break inside the month. October cells are therefore kept in the triangles but left out of the pooled curves. The cause is not in this data.</p>
    <p><b>Month 1 is likely understated.</b> Very few repeat orders appear in the first one to three weeks after a first order. Within 7 days only {P(gapb['01-10']['d1_7'])}, {P(gapb['11-20']['d1_7'])} and {P(gapb['21-31']['d1_7'])} of customers return, by first-order date band, against {P(gapb['21-31']['d29_35'])} in days 29–35 for late-month starters. No order in the following calendar month ever falls within {m1nm} days of a first order. The later in the month the first order, the more of this gap falls in month 1, so month-1 retention drops with first-order date while month 2 stays flat. With complete, correctly dated data the effect would run the other way, because late-month starters reach their month 1 sooner.</p>
    <div class="tbl-title">Restaurant retention by day of month of the first order (first orders 21 Apr–31 Aug 2020)</div>
    <table class="bridge compact">
      <thead><tr><th>First order on day</th><th class="r">Users</th><th class="r">Month 1</th><th class="r">Month 2 (first orders to 31 Jul)</th></tr></thead>
      <tbody>
        <tr><td>1–10</td><td class="r">{band[(RS, '01-10')]['users']:,}</td><td class="r">{P(band[(RS, '01-10')]['month1'])}</td><td class="r">{P(band2[(RS, '01-10')]['month2'])}</td></tr>
        <tr><td>11–20</td><td class="r">{band[(RS, '11-20')]['users']:,}</td><td class="r">{P(band[(RS, '11-20')]['month1'])}</td><td class="r">{P(band2[(RS, '11-20')]['month2'])}</td></tr>
        <tr><td>21–31</td><td class="r">{band[(RS, '21-31')]['users']:,}</td><td class="r">{P(band[(RS, '21-31')]['month1'])}</td><td class="r">{P(band2[(RS, '21-31')]['month2'])}</td></tr>
      </tbody>
    </table>
    <p class="note">If, as is most likely, early repeat orders are missing from the extract (not yet confirmed), the reported month 1 ({P(g(RS, 1))}) is a floor. Early-month starters, who are least affected, show {P(band[(RS, '01-10')]['month1'])}; that is the least-affected reading, not the true value. Retail shows the same gradient ({P(band[(RT, '01-10')]['month1'])} / {P(band[(RT, '11-20')]['month1'])} / {P(band[(RT, '21-31')]['month1'])}, 74–136 users per band) and stays above Restaurant in every band.</p>
  </section>

  <section class="finding">
    <h2>The charts assume calendar-month cohorts, one recorded first purchase per user, and "retained" meaning any order in that month</h2>
    <ul>
      <li><b>Cohort:</b> the calendar month (UTC) of the user's first purchase in the first-purchase file, and that purchase's product line as recorded. Every user appears there exactly once ({rs_users + rt_users:,} users).</li>
      <li><b>Retained in month k:</b> at least one order in the purchase file in the k-th calendar month after the cohort month. The main measure counts any product line ("still uses Wolt"). For Retail the same-line measure is shown alongside, because the prompt's "retention for the Retail product line" supports either reading.</li>
      <li><b>Denominator:</b> all users in the cohort, every month. Nobody is removed for being inactive, and months with zero returners are kept as zeros.</li>
      <li><b>The purchase file holds every later order of these users.</b> It shares no purchase IDs with the first-purchase file and has no order dated before a user's first purchase. Several orders in one month count once.</li>
      <li><b>Dates are day-first</b> (dd.mm.yy, e.g. 21.04.20). This is confirmed because the first field runs up to 31 and the second only to 10.</li>
      <li><b>Only fully observed months are reported.</b> April 2020 is incomplete because purchases start on 21 April, so the March cohort's month 1 shows n/a. The March (from 12 March) and September (to 21 September) cohorts cover only part of their month. They are kept and flagged; dropping them moves the pooled Restaurant curve by at most {pt(max_cc_shift_rs)} points.</li>
      <li><b>Calendar months, not 30-day windows.</b> A customer who first ordered on 31 March has April as month 1. This choice is what exposes the month-1 gap described above.</li>
      <li><b>Users with no first-purchase record are left out</b> because they cannot be placed in a cohort: {orph_all_u:,} users and {orph_all_rows:,} purchase rows.</li>
    </ul>
  </section>

  <section class="finding" data-claim="scratch/08_rivals_and_sensitivity.py">
    <h2>The data has six problems; two of them change how the charts should be read</h2>
    <div class="tbl-title">Data problems found, their size, and how each was handled</div>
    <div class="scroll">
    <table class="bridge compact">
      <thead><tr><th>Problem</th><th>Size</th><th>Handling</th></tr></thead>
      <tbody>
        <tr><td>Very few repeat orders in the first weeks after a first order</td><td>Returns within 7 days: {P(gapb['01-10']['d1_7'])}–{P(gapb['11-20']['d1_7'])} in every first-order date band; no next-month order within {m1nm} days of a first order; month 1 falls {P(band[(RS, '01-10')]['month1'])} → {P(band[(RS, '21-31')]['month1'])} by first-order date band</td><td>Month 1 marked as a likely lower bound; month-1 differences between cohorts not interpreted</td></tr>
        <tr><td>Most Retail buyers have no first-purchase record</td><td>{orph_u:,} Retail buyers ({orph_rows / all_rt_rows:.0%} of Retail purchase rows) have no first-purchase record, against {rt_users} Retail-first users. {orph_mix[0]:,} of them only ever buy Retail. They keep appearing at {orph_rate['2020-07-01']}–{orph_rate['2020-09-01']} a day through Jul–Sep, against {min(fpr_rate[m] for m in ('2020-07-01', '2020-08-01', '2020-09-01'))}–{max(fpr_rate[m] for m in ('2020-07-01', '2020-08-01', '2020-09-01'))} recorded Retail first purchases a day</td><td>Retail results scoped to the {rt_users} recorded users and labelled as possibly unrepresentative</td></tr>
        <tr><td>The two files cover different windows</td><td>First purchases 12 Mar–21 Sep; later purchases 21 Apr–31 Oct</td><td>Partly observed months shown as n/a; partial-month cohorts flagged</td></tr>
        <tr><td>October drop across all cohorts</td><td>Purchases per day {ppd['2020-09-01']:,.0f} (Sep) → {ppd['2020-10-01']:,.0f} (Oct)</td><td>Marked in the triangles; excluded from the pooled curves</td></tr>
        <tr><td>Product line inconsistent for some venues</td><td>11 venues carry both labels in the first-purchase file (12 users disagree with the venue's label elsewhere)</td><td>Kept as recorded; relabelling moves pooled Retail month 1 (October included) from {P(pooled_inc[(RT, 1)].retention_any_line)} to {P(relabel[(RT, 1)]['rate'])} and leaves month 2 unchanged</td></tr>
        <tr><td>Text-encoded dates and repeated user–venue–day orders</td><td>Two-digit years; 3,980 extra same-day rows with distinct purchase IDs</td><td>Parsed with an explicit format; no effect at the user-month level</td></tr>
      </tbody>
    </table>
    </div>
  </section>

  <section class="finding">
    <h2>The order history before March and the extract logic would settle the two open questions; business context would explain the swings</h2>
    <ul>
      <li><b>The complete order history</b> (before 12 March 2020 and after 21 September) or a users table with sign-up and first-order dates. This would show whether the {orph_u:,} unrecorded Retail buyers are older customers or missing first purchases, and would give a representative Retail cohort.</li>
      <li><b>How the purchase file was extracted</b>, confirmed by its owner or re-pulled from the raw order log. This would show whether early repeat orders are missing and give a true month 1.</li>
      <li><b>Order details:</b> basket value, delivery fee, discounts and voucher codes, cancellations and refunds. With these, retention could be measured in value as well as headcount, and promotion-driven returns separated out.</li>
      <li><b>Business calendar:</b> marketing campaigns, pay-day or month-end promotions, app releases, venue launches and closures, market and city launches, and local restrictions or weather. First orders spike mid-month and repeat orders in the last week of May–September; this calendar could explain those spikes and the October drop.</li>
      <li><b>Customer and venue attributes:</b> city or country, acquisition channel, device, referral, and the Retail sub-type (grocery or other shops). This would show where retention differs and why recorded Retail starters move to restaurants.</li>
      <li><b>Service quality:</b> delivery time, ratings and support contacts, which are the usual operational candidates for churn.</li>
      <li><b>Business definitions and targets:</b> the official definition of an active customer, the expected ordering frequency for each line (Retail may suit a weekly or 30-day view), retention targets, and a longer horizon (November 2020 onward) to see whether October recovers.</li>
    </ul>
  </section>

  <section class="rec">
    <h2>Recommendation</h2>
    <p>Use months 2–5 of the Restaurant curve now; they are precise and consistent across cohorts. Confirm the purchase extract with its owner before quoting month 1. Treat the Retail curves as indicative until the {orph_u:,} Retail buyers without a first-purchase record are explained. The quickest next steps: re-pull orders for one month from the raw order log, which would show whether early repeat orders are missing; pull the order history before March 2020, which would show where the unrecorded Retail buyers came from; and add November 2020 to test whether October was a one-off.</p>
  </section>

  <h2>Watch Items</h2>
  <ul>
    <li>If a re-pulled order log shows repeat orders in the first weeks after a first order, month 1 will rise, probably towards the {P(band[(RS, '01-10')]['month1'])} that early-month starters show. If the first-purchase dates are wrong instead, month 1 could move either way.</li>
    <li>If the unrecorded Retail buyers turn out to be new customers, the Retail cohort grows roughly eightfold and its curves could move either way. The "Retail starters drift to restaurants" pattern may not hold for customers who only buy Retail.</li>
    <li>If November 2020 does not recover from October, the drop is a real decline rather than a one-month dip, and the later points of every curve are lower than the pooled curve suggests.</li>
    <li>From month 3 onward, Retail vs Restaurant differences on "any order" sit inside chance for this sample size.</li>
  </ul>

  <section class="appendix">
    <h2>Appendix: Supporting Results</h2>
    <section class="finding" data-claim="scratch/09_revisions.py">
      <h3>Pooled retention values behind Figure 3, with and without October</h3>
      <div class="tbl-title">Pooled retention by first-purchase line and month since first purchase, % of cohort users (95% range beneath)</div>
      <div class="scroll">
      <table class="bridge compact">
        <thead><tr><th>First line</th><th>Month</th><th class="r">Users</th><th class="r">Any order, excl. Oct</th><th class="r">Same line, excl. Oct</th><th class="r">Any order, incl. Oct</th></tr></thead>
        <tbody>
{pooled_table}
        </tbody>
      </table>
      </div>
      <p class="note">* Month 1 is likely a lower bound (see the month-1 section). † Month 6 rests on the March cohort only. Retail = the {rt_users} users whose first recorded purchase is Retail.</p>
    </section>
    <section class="finding" data-claim="scratch/05_run_retention.py">
      <h3>Retail-first cohorts: users ordering Retail again / cohort users</h3>
      <div class="tbl-title">Retail same-line returners by cohort and month since first purchase (counts)</div>
      <div class="scroll">
      <table class="bridge compact tight">
        <thead><tr><th>Cohort</th>{''.join(f"<th class='r'>M{k}</th>" for k in range(1, 8))}</tr></thead>
        <tbody>
{chr(10).join(retail_same_rows)}
        </tbody>
      </table>
      </div>
    </section>
    <section class="finding" data-claim="scratch/07_independent_recompute.py">
      <h3>Checks that could have failed, and passed</h3>
      <ul>
        <li>An independent recompute in pandas, with separate parsing and joins, matches the SQL in all 56 cells (cohort sizes, any-line and same-line counts).</li>
        <li>Counts are consistent: returners never exceed cohort size, same-line never exceeds any-line, and the cells add up to the 79,946 distinct user-month pairs.</li>
        <li>One Retail cell (May cohort, month 2) traced through both paths: 30 of 55.</li>
        <li>Dropping the partial March and September cohorts moves pooled Restaurant by at most {pt(max_cc_shift_rs)} points.</li>
      </ul>
    </section>
  </section>

  <section class="backmatter">
    <h2>Methodology &amp; Technical Details</h2>
    <div class="method">
      <p><b>Sources:</b> first_purchases.csv ({rs_users + rt_users:,} rows, one per user) and purchases.csv (227,457 rows, one per order, distinct purchase IDs), read as text and parsed in DuckDB with an explicit day-first date format. <b>SQL dialect: DuckDB SQL</b> (in-memory, via the Python client). The full script is below; it is also shipped as a separate file, retention_cohorts.sql.</p>
      <p><b>Definitions:</b> cohort = calendar month of first purchase × first-purchase product line. Month k = calendar-month offset of a later purchase. Retention = distinct users with at least one purchase in month k ÷ cohort users. Pooled curves weight cohorts by users and use only fully observed, non-October cells, so the cohorts behind each month change as k grows (month 5 rests on the March and April cohorts).</p>
      <p><b>Uncertainty:</b> 95% Wilson score intervals per cell and per pooled point, treating users as independent within a cell. Retail vs Restaurant was compared on matched cohort × month cells: {n_hi}/{n_cells} cells and {coh}/{coh} cohorts favour Retail on any order (one-sided sign test across cohorts p = {rev['iii_sign_test_one_sided_p_any']:.3f}); {n_hi_same}/{n_cells} cells favour Retail on same-line orders. Including October cells gives 25/27 cells and 7/7 cohorts.</p>
      <p><b>Checks:</b> independent pandas recompute (56/56 cells match); invariants; day-of-month test for the month-1 gap; venue relabel sensitivity; complete-cohort sensitivity. Independent reviewers checked the analysis plan and code before the charts were built (three passes), and then checked this brief.</p>
      <p><b>Not answerable from this data:</b> why October dropped; whether the unrecorded Retail buyers are older customers or missing first purchases; true month-1 retention.</p>
      <pre class="sql">{html.escape(sql_text)}</pre>
      <p class="note">File paths in the read_csv calls are shortened to file names.</p>
    </div>
  </section>

</main>
</body>
</html>
"""
open(f"{RUN}/brief.html", "w").write(doc)
print("written", len(doc))
