"""Date-format shapes, parse, natural-key (date,hour) dedup, coverage, sentinels,
non-functioning-day structure. Aggregates only."""

import json
import duckdb

SRC = "scratch/data/data.csv"
OUT = "scratch/02_dates_keys.json"
con = duckdb.connect(":memory:")
con.execute(f"""CREATE TABLE raw AS SELECT * FROM read_csv('{SRC}', all_varchar=true,
    header=true, normalize_names=true)""")
res = {}
shapes = con.execute("""SELECT regexp_replace(date, '[0-9]', '9', 'g') s, count(*) FROM raw
    GROUP BY 1 ORDER BY 2 DESC""").fetchall()
print("date shapes:", shapes)
res["date_shapes"] = shapes

# try dd/mm/yyyy and mm/dd/yyyy on all; check which yields 365 distinct days in one year span
for fmt in ["%d/%m/%Y", "%m/%d/%Y", "%d/%m/%y", "%Y-%m-%d"]:
    r = con.execute(f"""SELECT count(*) FILTER (WHERE try_strptime(date, '{fmt}') IS NULL),
        min(try_strptime(date, '{fmt}')), max(try_strptime(date, '{fmt}')),
        count(DISTINCT try_strptime(date, '{fmt}')) FROM raw""").fetchone()
    print(fmt, "fail/min/max/distinct:", r)
    res[fmt] = [str(x) for x in r]

con.execute("""CREATE TABLE t AS SELECT strptime(date, '%d/%m/%Y')::DATE d,
    try_cast(_hour AS INT) h, try_cast(rented_bike_count AS INT) y,
    try_cast(humidity AS DOUBLE) hum, try_cast(visibility AS DOUBLE) vis,
    try_cast(solar_radiation AS DOUBLE) sol, try_cast(temperature AS DOUBLE) tmp,
    seasons, holiday, functioning_day fd FROM raw""")
k = con.execute("SELECT count(*), count(DISTINCT (d,h)) FROM t").fetchone()
print("rows, distinct (date,hour):", k)
res["rows_vs_keys"] = k
hrs = con.execute("SELECT min(c), max(c) FROM (SELECT d, count(*) c FROM t GROUP BY d)").fetchone()
print("hours per day min/max:", hrs)
res["hours_per_day"] = hrs

# season vs month mapping
sm = con.execute("""SELECT seasons, list(DISTINCT month(d) ORDER BY month(d)) FROM t
    GROUP BY 1 ORDER BY 1""").fetchall()
print("season -> months:", sm)
res["season_months"] = sm

# holiday: whole-day flag?
hd = con.execute("""SELECT count(*) FROM (SELECT d FROM t GROUP BY d
    HAVING count(DISTINCT holiday) > 1)""").fetchone()[0]
nh = con.execute("SELECT count(DISTINCT d) FROM t WHERE holiday='Holiday'").fetchone()[0]
print("days with mixed holiday flag:", hd, " holiday days:", nh)
res["holiday_days"] = nh
res["holiday_mixed_days"] = hd

# functioning day structure
fd = con.execute("""SELECT fd, count(*), sum(y), min(y), max(y) FROM t GROUP BY 1""").fetchall()
print("functioning day: fd, rows, sum y, min y, max y:", fd)
res["fd"] = fd
fdd = con.execute("""SELECT count(*) FILTER (WHERE nno=24) full_days, count(*) FILTER (WHERE nno BETWEEN 1 AND 23) partial_days
    FROM (SELECT d, count(*) FILTER (WHERE fd='No') nno FROM t GROUP BY d)""").fetchone()
print("non-functioning full days / partial days:", fdd)
res["fd_days_full_partial"] = fdd
fdm = con.execute("""SELECT strftime(d, '%Y-%m') m, count(DISTINCT d) FROM t WHERE fd='No'
    GROUP BY 1 ORDER BY 1""").fetchall()
print("non-functioning days by month:", fdm)
res["fd_by_month"] = fdm
z = con.execute("""SELECT count(*) FILTER (WHERE y=0 AND fd='Yes'),
    count(*) FILTER (WHERE y=0) FROM t""").fetchone()
print("zero-count hours on functioning days / all zero hours:", z)
res["zero_hours_fd_yes_all"] = z

# sentinels
s = con.execute("""SELECT count(*) FILTER (WHERE hum=0), count(*) FILTER (WHERE vis=2000),
    count(*) FILTER (WHERE sol=0), count(*) FILTER (WHERE sol>0 AND (h<5 OR h>21))
    FROM t""").fetchone()
print("humidity==0, visibility==2000 (cap), solar==0, solar>0 at night:", s)
res["sentinels"] = {"hum0": s[0], "vis2000": s[1], "sol0": s[2], "sol_night": s[3]}
hz = con.execute("""SELECT count(DISTINCT d), min(d), max(d) FROM t WHERE hum=0""").fetchone()
print("humidity==0: distinct days, min, max:", hz)
res["hum0_days"] = [str(x) for x in hz]

# duplicate full weather rows across different keys (copy artifacts)
dup = con.execute("""SELECT count(*) FROM (SELECT * EXCLUDE (d,h) FROM t) GROUP BY ALL HAVING count(*)>1""").fetchall()
print("groups of identical non-key rows:", len(dup))
res["identical_nonkey_groups"] = len(dup)
json.dump(res, open(OUT, "w"), indent=1, default=str)
