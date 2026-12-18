"""Runs 08_independent_recompute.sql statement by statement; prints and saves aggregates."""

import json

import duckdb

D = "scratch/"
sql = open(D + "08_independent_recompute.sql").read()
con = duckdb.connect(":memory:")
out = []
for stmt in [s.strip() for s in sql.split(";") if s.strip()]:
    lines = [ln for ln in stmt.splitlines() if not ln.strip().startswith("--")]
    body = "\n".join(lines).strip()
    if not body:
        continue
    r = con.execute(body)
    if body.upper().startswith(("SELECT", "WITH")):
        cols = [c[0] for c in r.description]
        rows = [dict(zip(cols, [str(v) for v in row])) for row in r.fetchall()]
        out.extend(rows)
        for row in rows:
            print(row)
json.dump(out, open(D + "08_independent_recompute.json", "w"), indent=1)
