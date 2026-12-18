"""Re-run the aggregate-only profiling scripts and save their stdout to scratch/out/*.txt (instrument outputs)."""

import subprocess
import sys

RUN = "."
for name in ["01_profile", "02_dates_and_keys", "03_anomalies", "04_orphan_origin", "06_time_structure", "07_independent_recompute"]:
    res = subprocess.run([sys.executable, "-I", f"{RUN}/scratch/{name}.py"], capture_output=True, text=True, check=True)
    with open(f"{RUN}/scratch/out/{name}.txt", "w") as f:
        f.write(res.stdout)
    print(name, "saved", len(res.stdout.splitlines()), "lines")
