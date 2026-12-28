"""Load site files, validate them and build one consolidated table.

Run from the project folder:  python src/ingest.py
Problems are reported, never guessed at: a bad value is left empty, not set to 0.
"""
import math
from pathlib import Path

import pandas as pd
import yaml
from rapidfuzz import fuzz, process

ROOT = Path(__file__).resolve().parents[1]
ISSUE_COLUMNS = ["month", "site", "column", "problem", "detail"]


def load(name):
    return yaml.safe_load((ROOT / "config" / name).read_text(encoding="utf-8"))


def clean_name(text):
    return " ".join(str(text).lower().replace("_", " ").split())


def map_headers(headers, columns):
    """Return {file header: standard name}. Near matches must score 90+."""
    known = {clean_name(n): std for std, spec in columns.items()
             for n in [std, *spec["aliases"]]}
    mapping = {}
    for header in headers:
        key = clean_name(header)
        if key not in known:
            match = process.extractOne(key, list(known), scorer=fuzz.ratio, score_cutoff=90)
            key = match[0] if match else None
        if key and known[key] not in mapping.values():
            mapping[header] = known[key]
    return mapping


def parse_value(raw, kind):
    """Return (value, problem)."""
    if pd.isna(raw) or str(raw).strip() == "":
        return None, "blank"
    if kind == "text":
        return str(raw).strip(), None
    try:
        number = float(raw)
    except (TypeError, ValueError):
        return None, "not_a_number"
    if not math.isfinite(number):
        return None, "not_a_number"
    if number < 0:
        return None, "negative"
    if kind == "int" and not number.is_integer():
        return None, "not_whole_number"
    return number, None


def read_site_file(path, month, site, columns):
    issues = []

    def report(column, problem, detail=""):
        issues.append(dict(zip(ISSUE_COLUMNS, [month, site, column, problem, detail])))

    record = {c: None for c in columns}
    record.update(site=site, month=month)

    if not path.exists():
        report("", "missing_file", path.name)
        return record, issues
    try:
        frame = pd.read_excel(path, dtype=object, keep_default_na=False)
    except Exception as error:
        report("", "unreadable_file", str(error))
        return record, issues

    frame = frame.rename(columns=map_headers(frame.columns, columns))
    if frame.empty:
        report("", "empty_file")
        return record, issues
    if len(frame) > 1:
        known = frame[[c for c in columns if c in frame]]
        if len(known.drop_duplicates()) > 1:
            report("", "conflicting_rows", f"{len(frame)} rows that differ; none used")
            return record, issues
        report("", "duplicate_row", f"{len(frame)} identical rows; one used")

    row = frame.iloc[0]
    for name, spec in columns.items():
        if name not in frame:
            report(name, "missing_column")
            continue
        value, problem = parse_value(row[name], spec["type"])
        if problem:
            report(name, problem, str(row[name]))
        if name in ("site", "month"):
            expected = record[name]
            if value and value != expected:
                report(name, "wrong_" + name, f"file says {value}, expected {expected}")
            continue
        record[name] = value

    cross_checks(record, report)
    return record, issues


def cross_checks(record, report):
    if record["area_sqft"] == 0:
        report("area_sqft", "zero", "area must be above 0")
        record["area_sqft"] = None
    on_time, closed = record["wo_closed_on_time"], record["wo_closed"]
    if on_time is not None and closed is not None and on_time > closed:
        report("wo_closed_on_time", "on_time_exceeds_closed", f"{on_time:.0f} > {closed:.0f}")
        record["wo_closed_on_time"] = None


def ingest(raw_dir=ROOT / "data" / "raw"):
    config = load("regions.yaml")
    columns = load("columns.yaml")["columns"]
    records, issues = [], []
    for month in config["months"]:
        for region, sites in config["regions"].items():
            for site in sites:
                record, found = read_site_file(
                    Path(raw_dir) / month / f"{site}.xlsx", month, site, columns)
                records.append({"region": region, **record})
                issues.extend(found)
    return pd.DataFrame(records), pd.DataFrame(issues, columns=ISSUE_COLUMNS)


def main():
    data, issues = ingest()
    out = ROOT / "data" / "output"
    out.mkdir(parents=True, exist_ok=True)
    data.to_csv(out / "consolidated.csv", index=False)
    issues.to_csv(out / "validation_report.csv", index=False)
    print(f"{len(data)} site-months, {len(issues)} problems found.\n")
    print(issues.to_string(index=False))


if __name__ == "__main__":
    main()
