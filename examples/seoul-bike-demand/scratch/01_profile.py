"""Text-first profile of data.csv: header, encoding, per-column parse/null/range stats.
Prints aggregates only (no rows)."""

import json
import duckdb

SRC = "scratch/data/data.csv"
OUT = "scratch/01_profile.json"

# Raw header bytes to detect encoding issues in column names
with open(SRC, "rb") as f:
    head = f.readline()
print("header bytes decode utf-8 ok:", end=" ")
try:
    head.decode("utf-8")
    print(True)
except UnicodeDecodeError:
    print(False)
print("header (latin-1 view):", head.decode("latin-1").strip())

con = duckdb.connect(":memory:")
con.execute(
    f"""CREATE TABLE raw AS SELECT * FROM read_csv('{SRC}', all_varchar=true,
        header=true, encoding='latin-1', normalize_names=true)"""
)
cols = [r[0] for r in con.execute("DESCRIBE raw").fetchall()]
print("columns:", cols)
n = con.execute("SELECT count(*) FROM raw").fetchone()[0]
print("rows:", n)

prof = {"rows": n, "columns": {}}
for c in cols:
    q = f'''SELECT count(*) FILTER (WHERE "{c}" IS NULL OR trim("{c}")=''),
                   count(DISTINCT "{c}"),
                   count(*) FILTER (WHERE "{c}" IS NOT NULL AND try_cast("{c}" AS DOUBLE) IS NULL),
                   min(try_cast("{c}" AS DOUBLE)), max(try_cast("{c}" AS DOUBLE)),
                   avg(try_cast("{c}" AS DOUBLE))
            FROM raw'''
    nulls, nd, nonnum, mn, mx, av = con.execute(q).fetchone()
    d = {"null_or_blank": nulls, "distinct": nd, "non_numeric": nonnum,
         "min": mn, "max": mx, "mean": av}
    if nonnum > 0 and nd <= 12:
        d["levels"] = dict(con.execute(
            f'SELECT "{c}", count(*) FROM raw GROUP BY 1 ORDER BY 1').fetchall())
    prof["columns"][c] = d
    print(c, d)

# date formats
date_col = cols[0]
fmts = con.execute(f'''SELECT
  count(*) FILTER (WHERE regexp_matches("{date_col}", '^\\d{{2}}/\\d{{2}}/\\d{{4}}$')) AS dd_mm_yyyy,
  count(*) FILTER (WHERE regexp_matches("{date_col}", '^\\d{{4}}-\\d{{2}}-\\d{{2}}$')) AS iso,
  count(*) AS n FROM raw''').fetchone()
print("date formats (dd/mm/yyyy, iso, total):", fmts)
prof["date_formats"] = {"dd/mm/yyyy": fmts[0], "iso": fmts[1], "total": fmts[2]}

json.dump(prof, open(OUT, "w"), indent=1, default=str)
