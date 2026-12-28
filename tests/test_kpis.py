import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from ingest import load  # noqa: E402
from kpis import compare, get_kpi, previous_period  # noqa: E402

KPIS = load("kpis.yaml")["kpis"]


def table(rows):
    return pd.DataFrame(rows, columns=["region", "site", "month",
                                       "wo_closed_on_time", "wo_closed"])


DATA = table([
    ["N", "A", "2026-09", 90, 100], ["N", "B", "2026-09", 270, 300],
    ["N", "A", "2026-10", 50, 100], ["N", "B", "2026-10", 290, 300],
])


def test_region_uses_totals_not_average_of_percentages():
    result = get_kpi(DATA, KPIS, "N", "sla_pct", "2026-10")
    assert result["value"] == pytest.approx(85.0)  # 340 / 400, not (50 + 96.67) / 2
    assert result["status"] == "missed"


def test_driver_parts_add_up_to_change():
    result = compare(DATA, KPIS, "N", "sla_pct", "2026-10")
    assert result["change"] == pytest.approx(-5.0)  # 90% -> 85%
    assert dict(result["drivers"]) == pytest.approx({"A": -10.0, "B": 5.0})


def test_missing_site_is_left_out_of_the_comparison():
    data = DATA.copy()
    data["wo_closed"] = data["wo_closed"].astype(float)
    data.loc[2, "wo_closed"] = None  # site A, October
    result = compare(data, KPIS, "N", "sla_pct", "2026-10")
    assert result["sites_compared"] == ["B"]
    assert get_kpi(data, KPIS, "N", "sla_pct", "2026-10")["used"] == 1


def test_no_data_and_unknown_scope():
    assert get_kpi(DATA, KPIS, "A", "sla_pct", "2026-01")["status"] == "no_data"
    with pytest.raises(ValueError):
        get_kpi(DATA, KPIS, "Z", "sla_pct", "2026-10")
    assert previous_period("2026-Q1") == "2025-Q4"
    assert previous_period("2026-01") == "2025-12"
