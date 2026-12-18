"""Profile both raw CSVs as text first (aggregates only printed). DuckDB SQL dialect."""

import duckdb

FP = "scratch/data/first_purchases.csv"
PU = "scratch/data/purchases.csv"
con = duckdb.connect(":memory:")


def q(sql):
    return con.execute(sql).fetchall()


for name, path in [("first_purchases", FP), ("purchases", PU)]:
    con.execute(
        f"CREATE OR REPLACE TABLE {name} AS SELECT * FROM read_csv('{path}', all_varchar=true, header=true)"
    )
    cols = [r[0] for r in q(f"DESCRIBE {name}")]
    print(f"\n=== {name} ===  columns: {cols}")
    print("rows:", q(f"SELECT count(*) FROM {name}")[0][0])
    for c in cols:
        r = q(
            f"""SELECT count(*) FILTER (WHERE "{c}" IS NULL OR trim("{c}")=''),
                      count(DISTINCT "{c}"),
                      min(length("{c}")), max(length("{c}"))
               FROM {name}"""
        )[0]
        print(f"  {c!r}: null/blank={r[0]} distinct={r[1]} len[min,max]=[{r[2]},{r[3]}]")
    # character-shape patterns of each column (digits->9, letters->a), top patterns only
    for c in cols:
        pats = q(
            f"""SELECT regexp_replace(regexp_replace("{c}", '[0-9]', '9', 'g'), '[A-Za-z]', 'a', 'g') p, count(*) n
                FROM {name} GROUP BY 1 ORDER BY n DESC LIMIT 6"""
        )
        if c.lower().startswith(("first purchase product", "product")):
            pats = q(f'SELECT "{c}", count(*) FROM {name} GROUP BY 1 ORDER BY 2 DESC')
        print(f"  shape {c!r}: {pats}")
