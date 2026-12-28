import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from ingest import ingest, load, map_headers, parse_value  # noqa: E402


def test_aliases_map_to_standard_names():
    columns = load("columns.yaml")["columns"]
    assert map_headers(["closed_wo"], columns) == {"closed_wo": "wo_closed"}
    assert map_headers(["Favourite colour"], columns) == {}


def test_bad_values_are_not_turned_into_zero():
    assert parse_value("N/A", "number") == (None, "not_a_number")
    assert parse_value("", "int") == (None, "blank")
    assert parse_value(-3, "int") == (None, "negative")


def test_finds_exactly_the_planted_errors():
    """Needs generated data: run src/generate.py first."""
    with open(ROOT / "data" / "answer_key.csv", encoding="utf-8") as f:
        expected = {(r["month"], r["site"], r["column"] or "", r["problem"])
                    for r in csv.DictReader(f)}
    expected = {(m, s, c, "not_a_number" if p == "text_na" else p)
                for m, s, c, p in expected}
    _, issues = ingest()
    found = set(issues[["month", "site", "column", "problem"]].itertuples(index=False, name=None))
    assert found == expected
