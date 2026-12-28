"""Read one uploaded Excel or CSV file holding many sites and months."""
import csv
import io
import re
from datetime import date, datetime

import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Font

from ingest import ISSUE_COLUMNS, cross_checks, load, map_headers, parse_value

GROUPED = re.compile(r"(\d{1,3}(,\d{3})+|\d{1,2}(,\d{2})*,\d{3})(\.\d+)?")


class UploadError(Exception):
    """A problem the visitor can fix. The message is shown to them."""


def columns():
    return {"region": {"type": "text", "aliases": ["Zone"]}, **load("columns.yaml")["columns"]}


def template(kind):
    header = list(columns())
    rows = [["East", site, month, 200, 188, 170, 9, 60000, 90000, 1350000, 1350000]
            for month in ("2026-01", "2026-02") for site in ("Example-A", "Example-B")]
    if kind == "csv":
        out = io.StringIO()
        csv.writer(out).writerows([header, *rows])
        return out.getvalue().encode("utf-8-sig")
    book = Workbook()
    sheet = book.active
    sheet.title = "data"
    for row in [header, *rows]:
        sheet.append(row)
    for i, cell in enumerate(sheet[1]):
        cell.font = Font(bold=True)
        sheet.column_dimensions[cell.column_letter].width = 20
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


def to_month(value):
    if isinstance(value, (date, datetime)):
        return value.strftime("%Y-%m")
    for pattern in ("%Y-%m", "%Y-%m-%d", "%Y-%m-%d %H:%M:%S", "%b-%y", "%b-%Y", "%b %Y"):
        try:
            return datetime.strptime(str(value).strip(), pattern).strftime("%Y-%m")
        except ValueError:
            pass
    return None


def read_table(content, name):
    options = {"dtype": object, "keep_default_na": False}
    try:
        if name.lower().endswith(".csv"):
            return pd.read_csv(io.BytesIO(content), encoding="utf-8-sig", **options)
        if name.lower().endswith(".xlsx"):
            return pd.read_excel(io.BytesIO(content), **options)
    except Exception:
        raise UploadError("The file could not be read. Save it again as .xlsx or UTF-8 CSV.")
    raise UploadError("Upload an .xlsx or .csv file.")


def read_upload(content, name):
    """Return (data, issues) in the same shape as ingest()."""
    spec = columns()
    frame = read_table(content, name)
    frame = frame.rename(columns=map_headers(frame.columns, spec))
    missing = [c for c in spec if c not in frame]
    if missing:
        raise UploadError(f"Missing columns: {', '.join(missing)}. Use the template headings.")
    if not 0 < len(frame) <= 3000:
        raise UploadError("The file needs between 1 and 3000 rows.")

    records, issues = {}, []

    def note(month, site, column, problem, detail=""):
        issues.append(dict(zip(ISSUE_COLUMNS, [month, site, column, problem, detail])))

    for number, row in enumerate(frame.to_dict("records"), start=2):
        if all(str(row[c]).strip() == "" for c in spec):
            continue
        site, month = str(row["site"]).strip(), to_month(row["month"])
        if not site or not month:
            note("", site, "", "row_skipped", f"row {number} needs a site and a month like 2026-01")
            continue
        record = {"region": str(row["region"]).strip() or "Unassigned", "site": site, "month": month}
        for column, rule in spec.items():
            if column in record:
                continue
            value = row[column]
            if isinstance(value, str) and GROUPED.fullmatch(value.strip()):
                value = value.replace(",", "")
            record[column], problem = parse_value(value, rule["type"])
            if problem:
                note(month, site, column, problem, str(row[column]))
        cross_checks(record, lambda column, problem, detail="": note(month, site, column, problem, detail))
        old = records.get((month, site))
        if old is None:
            records[(month, site)] = record
        elif old == record:
            note(month, site, "", "duplicate_row", "used once")
        else:
            note(month, site, "", "conflicting_rows", "figures not used")
            records[(month, site)] = {k: (v if k in ("region", "site", "month") else None)
                                      for k, v in old.items()}

    regions = {}
    for r in records.values():
        if regions.setdefault(r["site"], r["region"]) != r["region"]:
            raise UploadError(f"Site {r['site']} is listed under two regions.")
    months = sorted({m for m, _ in records})
    if not records:
        raise UploadError("No usable rows. Each row needs a site and a month like 2026-01.")
    if len(regions) > 100 or len(months) > 36:
        raise UploadError("The limit is 100 sites and 36 months.")
    if ({"All", *regions.values()} & set(regions)) or "All" in regions.values():
        raise UploadError("Site names must differ from region names, and neither can be 'All'.")

    for month in months:
        for site, region in regions.items():
            if (month, site) not in records:
                records[(month, site)] = {"region": region, "site": site, "month": month}
                note(month, site, "", "missing_file", "no row for this month")
    data = pd.DataFrame(list(records.values()), columns=list(spec))
    for column, rule in spec.items():
        if rule["type"] != "text":
            data[column] = pd.to_numeric(data[column])
    return data, pd.DataFrame(issues, columns=ISSUE_COLUMNS)
