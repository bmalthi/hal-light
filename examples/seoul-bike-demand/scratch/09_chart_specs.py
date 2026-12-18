"""Build chart_specs.json from saved scratch outputs (no hand-copied numbers)."""

import json

D = "scratch/"
dg = json.load(open(D + "03_diagnose.json"))
bt = json.load(open(D + "04_backtest_metrics.json"))
ab = json.load(open(D + "05_ablation_weather_noise.json"))

BLUE, ORANGE, MUTED = "blue", "orange", "muted"  # locked: workday/deployable=blue, weekend/needs-forecast=orange
prof = dg["hour_profile_mean"]
specs = {}
specs["hour_profile"] = {
    "id": "hour_profile", "form": "line", "single_mode": "light", "width": 680, "height": 330,
    "title": "Average rentals per hour by hour of day",
    "subtitle": "Functioning hours, Dec 2017 - Nov 2018; 238 workdays, 98 weekend days",
    "x": [f"{h:02d}" for h in range(24)], "x_title": "Hour of day (start)",
    "y_title": "Rentals per hour", "value_format": "{:,.0f}", "unit": "",
    "series": [
        {"name": "Workday", "values": [round(v) for v in prof["workday"]], "color": BLUE},
        {"name": "Weekend", "values": [round(v) for v in prof["weekend"]], "color": ORANGE},
    ],
    "annotations": [
        {"kind": "point", "x": 8, "series": "Workday", "label": f"{prof['workday'][8]:,.0f}"},
        {"kind": "point", "x": 18, "series": "Workday", "label": f"{prof['workday'][18]:,.0f}"},
        {"kind": "point", "x": 4, "series": "Workday", "label": f"{prof['workday'][4]:,.0f}", "dy": -12},
    ],
}
order = [12, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]
names = ["Dec", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov"]
mm = dg["month_mean_daily_full_days"]
specs["month_daily"] = {
    "id": "month_daily", "form": "bar", "single_mode": "light", "width": 680, "height": 300,
    "title": "Average daily rentals by month",
    "subtitle": "Fully functioning days only; Dec 2017 through Nov 2018",
    "categories": names, "y_title": "Rentals per day", "value_format": "{:,.0f}",
    "series": [{"name": "Rentals per day", "values": [int(round(mm[str(m)], -2)) for m in order],
                "color": BLUE}],
}
specs["month_daily"]["value_format"] = "{:,.0f}"
w = ab["WAPE"]
o = bt["overall"]
ck = json.load(open(D + "review/check1.json"))
ck2 = json.load(open(D + "review/check2.json"))
rows = [
    ("Same hour last week", o["B0"]["WAPE"], MUTED),
    ("Day-ahead + yesterday's weather", o["M1"]["WAPE"], MUTED),
    ("Day-ahead, calendar only", w["R_cal"], BLUE),
    ("Trailing 28-day average", o["B1"]["WAPE"], BLUE),
    ("Day-ahead + fair forecast*", ck2["daily_fair_wape_mean_of_draws"], ORANGE),
    ("Day-ahead + good forecast*", ck2["daily_good_wape_mean_of_draws"], ORANGE),
    ("Day-ahead + perfect daily weather", ck["WAPE"]["M2d_perfect"], MUTED),
    ("Day-ahead + perfect hourly weather", w["M2f_perfect"], MUTED),
    ("3 hours ahead, live data", ck["WAPE"]["M3s"], BLUE),
    ("2 hours ahead, live data", o["M3"]["WAPE"], BLUE),
]
specs["accuracy"] = {
    "id": "accuracy", "form": "hbar", "single_mode": "light", "width": 680, "pad_l": 230,
    "title": "Hourly forecast error by method",
    "subtitle": "Weighted absolute % error, 39 weekly folds Mar-Nov 2018, 5,938 functioning hours",
    "value_format": "{:.1f}", "unit": "%",
    "rows": [{"label": lbl, "value": round(v * 100, 1), "color": c} for lbl, v, c in rows],
}
json.dump(specs, open(D + "chart_specs.json", "w"), indent=1)
print("specs:", list(specs))
