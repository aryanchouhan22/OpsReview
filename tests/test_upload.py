import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from upload import UploadError, read_upload, template  # noqa: E402

HEAD = ("region,site,month,wo_opened,wo_closed,wo_closed_on_time,wo_overdue,"
        "energy_kwh,area_sqft,opex_spend,budget\n")
GOOD = 'N,A,2026-01,10,10,9,1,500,1000,"1,05,000",100000\n'


def read(rows):
    return read_upload((HEAD + rows).encode(), "x.csv")


@pytest.mark.parametrize("kind", ["csv", "xlsx"])
def test_templates_upload_cleanly(kind):
    data, issues = read_upload(template(kind), f"t.{kind}")
    assert len(data) == 4 and issues.empty


def test_bad_values_and_gaps_are_reported():
    data, issues = read(GOOD + "N,B,2026-02,10,N/A,9,1,500,1000,100,100\n")
    assert set(issues.problem) == {"not_a_number", "missing_file"}
    assert data.opex_spend.max() == 105000


def test_conflicting_rows_are_not_used():
    data, issues = read(GOOD + GOOD.replace(",10,10,", ",11,10,"))
    assert list(issues.problem) == ["conflicting_rows"]
    assert data.wo_closed.isna().all()


def test_clear_errors():
    with pytest.raises(UploadError, match="Missing columns"):
        read_upload(b"site,month\nA,2026-01\n", "x.csv")
    with pytest.raises(UploadError, match="xlsx or"):
        read_upload(b"x", "x.pdf")
