"""KPI calculations. Every number in a report or chat answer comes from here.

scope:  "All", a region or a site.    period: "2026-10" or "2026-Q3" (calendar quarter).
Run from the project folder:  python src/kpis.py [period]
"""
import sys

import pandas as pd

from ingest import ROOT, ingest, load


def months_in(period, months):
    if "-Q" in period:
        year, quarter = period.split("-Q")
        first = 3 * int(quarter) - 2
        wanted = [f"{year}-{m:02d}" for m in range(first, first + 3)]
    else:
        wanted = [period]
    return [m for m in wanted if m in months]


def previous_period(period):
    if "-Q" in period:
        year, q = map(int, period.split("-Q"))
        return f"{year - 1}-Q4" if q == 1 else f"{year}-Q{q - 1}"
    return str(pd.Period(period, freq="M") - 1)


def rows_for(data, scope, period, spec):
    """Rows in scope and period that have BOTH numbers needed for the KPI."""
    if scope == "All":
        rows = data
    else:
        rows = data[(data.region == scope) | (data.site == scope)]
    if rows.empty:
        raise ValueError(f"Unknown site or region: {scope}")
    rows = rows[rows.month.isin(months_in(period, set(data.month)))]
    needed = [spec["numerator"], spec["denominator"]]
    expected = len(rows)
    usable = rows.dropna(subset=needed)
    return usable[usable[spec["denominator"]] != 0], expected


def ratio(rows, spec):
    if rows.empty:
        return None
    total = rows[spec["numerator"]].sum() / rows[spec["denominator"]].sum()
    return float((total + spec["offset"]) * spec["scale"])


def status(value, spec):
    if value is None:
        return "no_data"
    target = spec["target"]
    if target is None:
        return "no_target"
    gap = value - target if spec["higher_is_better"] else target - value
    return "met" if gap >= -spec["tolerance"] else "missed"


def get_kpi(data, kpis, scope, metric, period):
    spec = kpis[metric]
    rows, expected = rows_for(data, scope, period, spec)
    value = ratio(rows, spec)
    full_months = 3 if "-Q" in period else 1
    return {"scope": scope, "metric": metric, "period": period, "value": value,
            "status": status(value, spec), "used": len(rows), "expected": expected,
            "partial_period": len(months_in(period, set(data.month))) < full_months}


def compare(data, kpis, scope, metric, period, earlier=None):
    """Like-for-like change: only sites with data for the same months in both periods."""
    spec = kpis[metric]
    earlier = earlier or previous_period(period)
    now, _ = rows_for(data, scope, period, spec)
    before, _ = rows_for(data, scope, earlier, spec)
    # A site counts only if it has the same number of usable months in both periods.
    a, b = now.site.value_counts(), before.site.value_counts()
    sites = sorted(s for s in a.index if a[s] == b.get(s))
    now, before = now[now.site.isin(sites)], before[before.site.isin(sites)]
    new, old = ratio(now, spec), ratio(before, spec)
    result = {"scope": scope, "metric": metric, "period": period, "earlier": earlier,
              "value": new, "earlier_value": old, "change": None, "trend": "no_data",
              "sites_compared": sites, "drivers": []}
    if new is None or old is None:
        return result
    change = new - old
    better = change if spec["higher_is_better"] else -change
    result["change"] = change
    result["trend"] = ("flat" if abs(change) <= spec["tolerance"]
                       else "improved" if better > 0 else "worsened")
    result["drivers"] = drivers(now, before, spec)
    return result


def drivers(now, before, spec):
    """Split the change into one part per site. The parts add up to the change."""
    top, bottom = spec["numerator"], spec["denominator"]
    base = before[top].sum() / before[bottom].sum()

    def effect(rows):
        sums = rows.groupby("site")[[top, bottom]].sum()
        return (sums[top] - base * sums[bottom]) / rows[bottom].sum()

    parts = (effect(now) - effect(before)) * spec["scale"]
    ordered = sorted(parts.items(), key=lambda item: -abs(item[1]))
    return [(site, float(value)) for site, value in ordered]


def rank_sites(data, kpis, metric, period, n=3):
    """Worst sites first."""
    results = [get_kpi(data, kpis, s, metric, period) for s in sorted(data.site.unique())]
    results = [r for r in results if r["value"] is not None]
    results.sort(key=lambda r: r["value"], reverse=not kpis[metric]["higher_is_better"])
    return results[:n]


def main():
    data, _ = ingest()
    kpis = load("kpis.yaml")["kpis"]
    period = sys.argv[1] if len(sys.argv) > 1 else data.month.max()
    scopes = ["All", *data.region.unique(), *data.site.unique()]
    table = []
    for scope in scopes:
        for metric in kpis:
            row = get_kpi(data, kpis, scope, metric, period)
            change = compare(data, kpis, scope, metric, period)
            row.update(change=change["change"], trend=change["trend"])
            table.append(row)
    table = pd.DataFrame(table)
    out = ROOT / "data" / "output"
    out.mkdir(parents=True, exist_ok=True)
    table.to_csv(out / f"kpis_{period}.csv", index=False)
    print(table[table.scope == "All"][
        ["metric", "value", "status", "change", "trend", "used", "expected"]
    ].round(2).to_string(index=False))


if __name__ == "__main__":
    main()
