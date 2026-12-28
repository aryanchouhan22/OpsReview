"""Create synthetic monthly site files with deliberate, logged errors.

Run from the project folder:  python src/generate.py
"""
import csv
import random
import shutil
from pathlib import Path

import yaml
from openpyxl import Workbook
from openpyxl.styles import Font

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / "data" / "raw"
SEED = 42

# (month, site, column, problem). column is None for file-level problems.
PLANTED = [
    ("2026-07", "North-B", "energy_kwh", "blank"),
    ("2026-08", "South-A", "opex_spend", "text_na"),
    ("2026-09", "West-C", None, "missing_file"),
    ("2026-09", "North-C", "wo_overdue", "negative"),
    ("2026-10", "South-B", "wo_closed_on_time", "on_time_exceeds_closed"),
    ("2026-10", "West-A", None, "duplicate_row"),
    ("2026-11", "South-C", "budget", "blank"),
    ("2026-11", "North-A", "area_sqft", "zero"),
]


def load(name):
    return yaml.safe_load((ROOT / "config" / name).read_text(encoding="utf-8"))


def make_row(rng, site, month, profile):
    opened = rng.randint(int(profile["volume"] * 0.85), int(profile["volume"] * 1.15))
    closed = round(opened * rng.uniform(0.90, 0.98))
    return {
        "site": site,
        "month": month,
        "wo_opened": opened,
        "wo_closed": closed,
        "wo_closed_on_time": round(closed * rng.uniform(0.84, 0.96)),
        "wo_overdue": round(opened * rng.uniform(0.02, 0.09)),
        "energy_kwh": round(profile["area"] * rng.uniform(0.62, 0.78)),
        "area_sqft": profile["area"],
        "opex_spend": round(profile["budget"] * rng.uniform(0.94, 1.08)),
        "budget": profile["budget"],
    }


def main():
    rng = random.Random(SEED)
    config = load("regions.yaml")
    columns = load("columns.yaml")["columns"]
    sites = [s for group in config["regions"].values() for s in group]

    profiles, headers = {}, {}
    for i, site in enumerate(sites):
        area = rng.randrange(50_000, 150_001, 5_000)
        profiles[site] = {"area": area, "volume": area // 500, "budget": area * 15}
        # Some sites use their own column names, consistently every month.
        style = i % 3  # 0 = standard, 1 = first alias, 2 = second alias
        headers[site] = [c if style == 0 else spec["aliases"][style - 1]
                         for c, spec in columns.items()]

    planted = {(m, s): (c, p) for m, s, c, p in PLANTED}
    if RAW.exists():
        shutil.rmtree(RAW)

    written = 0
    for month in config["months"]:
        (RAW / month).mkdir(parents=True, exist_ok=True)
        for site in sites:
            row = make_row(rng, site, month, profiles[site])
            column, problem = planted.get((month, site), (None, None))
            if problem == "missing_file":
                continue
            if problem == "blank":
                row[column] = None
            elif problem == "text_na":
                row[column] = "N/A"
            elif problem == "negative":
                row[column] = -max(1, row[column])
            elif problem == "on_time_exceeds_closed":
                row[column] = row["wo_closed"] + 7
            elif problem == "zero":
                row[column] = 0

            book = Workbook()
            sheet = book.active
            sheet.title = "data"
            sheet.append(headers[site])
            values = [row[c] for c in columns]
            sheet.append(values)
            if problem == "duplicate_row":
                sheet.append(values)
            for cells in sheet.iter_rows():
                for cell in cells:
                    cell.font = Font(name="Arial", bold=cell.row == 1)
            for letter in "ABCDEFGHIJ":
                sheet.column_dimensions[letter].width = 22
            book.save(RAW / month / f"{site}.xlsx")
            written += 1

    with open(ROOT / "data" / "answer_key.csv", "w", newline="", encoding="utf-8") as f:
        out = csv.writer(f)
        out.writerow(["month", "site", "column", "problem"])
        out.writerows(PLANTED)

    print(f"Wrote {written} files and logged {len(PLANTED)} planted errors.")


if __name__ == "__main__":
    main()
