import openpyxl
from pathlib import Path

xlsx_path = Path("scratch/data/Airline_Challenge_Metadata.xlsx")
out_path = Path("scratch/metadata_dump.txt")

wb = openpyxl.load_workbook(xlsx_path, data_only=True)
lines = []
for name in wb.sheetnames:
    lines.append(f"=== SHEET: {name} ===")
    ws = wb[name]
    for r_idx, row in enumerate(ws.iter_rows(values_only=True), start=1):
        if any(v is not None for v in row):
            vals = [("" if v is None else str(v).replace("\n", "\\n")) for v in row]
            # strip trailing empty cells
            while vals and vals[-1] == "":
                vals.pop()
            lines.append(f"R{r_idx}: " + " | ".join(vals))
    lines.append("")

text = "\n".join(lines)
out_path.write_text(text)
print(text)
