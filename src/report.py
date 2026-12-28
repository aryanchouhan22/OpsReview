"""Build a draft review deck, then approve it after a person has checked it.

python src/report.py [period]                  -> data/output/review_<period>_DRAFT.pptx
python src/report.py [period] --approve "Name" -> data/output/review_<period>_APPROVED.pptx
"""
import argparse
from datetime import date

import pandas as pd
from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE
from pptx.util import Inches, Pt

from ingest import ROOT, ingest, load
from kpis import compare, get_kpi, months_in, rank_sites

OUT = ROOT / "data" / "output"
ACTIONS = ROOT / "data" / "actions.csv"
ACTION_COLUMNS = ["period", "site", "metric", "action", "owner", "status"]
NAVY = RGBColor(0x14, 0x2F, 0x4E)
DRAFT_MARK = "DRAFT - not yet approved"


def number(value):
    return "no data" if value is None else f"{value:.2f}"


def commentary(data, kpis, period):
    """Template sentences. Code picks every number and every verdict word."""
    lines = []
    for metric, spec in kpis.items():
        now = get_kpi(data, kpis, "All", metric, period)
        change = compare(data, kpis, "All", metric, period)
        text = f"{spec['label']}: {number(now['value'])}"
        if now["status"] in ("met", "missed"):
            text += f", target {spec['target']} {now['status']}"
        if change["change"] is not None:
            text += f"; {change['trend']} vs {change['earlier']} ({change['change']:+.2f}"
            text += f", {len(change['sites_compared'])} comparable sites)"
        if now["used"] < now["expected"]:
            text += f". Data: {now['used']} of {now['expected']} site-months"
        if now["partial_period"]:
            text += ". Partial period"
        lines.append(text)
    return lines


def update_actions(data, kpis, period):
    """Suggest an action for the worst site of each missed KPI. Keeps existing rows."""
    if ACTIONS.exists():
        actions = pd.read_csv(ACTIONS, dtype=str, keep_default_na=False)
    else:
        actions = pd.DataFrame(columns=ACTION_COLUMNS)
    have = set(zip(actions.period, actions.metric))
    new = []
    for metric, spec in kpis.items():
        if get_kpi(data, kpis, "All", metric, period)["status"] != "missed":
            continue
        if (period, metric) in have:
            continue
        for worst in rank_sites(data, kpis, metric, period, n=1):
            new.append([period, worst["scope"], metric,
                        f"Review {spec['label']} ({number(worst['value'])}) with site team",
                        "TBD", "open"])
    if new:
        actions = pd.concat([actions, pd.DataFrame(new, columns=ACTION_COLUMNS)])
        actions.to_csv(ACTIONS, index=False)
    return actions[actions.period <= period]


def new_slide(deck, title):
    slide = deck.slides.add_slide(deck.slide_layouts[5])  # title only
    heading = slide.shapes.title
    heading.left, heading.top = Inches(0.6), Inches(0.3)
    heading.width, heading.height = Inches(12.1), Inches(0.9)
    heading.text = title
    font = heading.text_frame.paragraphs[0].font
    font.size, font.bold, font.color.rgb = Pt(28), True, NAVY
    return slide


def add_lines(slide, lines, top=1.5, size=16):
    frame = slide.shapes.add_textbox(
        Inches(0.6), Inches(top), Inches(12.1), Inches(5.5)).text_frame
    frame.word_wrap = True
    for i, line in enumerate(lines):
        paragraph = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        paragraph.text = line
        paragraph.font.size = Pt(size)
        paragraph.space_after = Pt(12)


def add_table(deck, title, header, rows, widths, per_slide=10):
    """A long table continues on further slides instead of running off the page."""
    rows = rows or [["None"] + [""] * (len(header) - 1)]
    for start in range(0, len(rows), per_slide):
        chunk = [header, *rows[start:start + per_slide]]
        slide = new_slide(deck, title + (" (continued)" if start else ""))
        table = slide.shapes.add_table(
            len(chunk), len(header), Inches(0.6), Inches(1.5),
            Inches(sum(widths)), Inches(0.4 * len(chunk))).table
        for i, width in enumerate(widths):
            table.columns[i].width = Inches(width)
        for r, row in enumerate(chunk):
            for c, value in enumerate(row):
                cell = table.cell(r, c)
                cell.text = str(value)
                cell.text_frame.paragraphs[0].font.size = Pt(13)


def add_chart(deck, title, names, values, kind):
    slide = new_slide(deck, title)
    chart_data = CategoryChartData()
    chart_data.categories = names
    chart_data.add_series(title, values)  # None stays a gap, not zero
    chart = slide.shapes.add_chart(
        kind, Inches(0.6), Inches(1.5), Inches(12.1), Inches(5.4), chart_data).chart
    chart.has_legend = False
    chart.has_title = False
    if kind == XL_CHART_TYPE.COLUMN_CLUSTERED:
        chart.value_axis.minimum_scale = 0  # cut-off bars exaggerate differences
    plot = chart.plots[0]
    plot.has_data_labels = True
    plot.data_labels.number_format = "0.0"
    plot.data_labels.number_format_is_linked = False


def build(period):
    data, issues = ingest()
    kpis = load("kpis.yaml")["kpis"]
    months = months_in(period, set(data.month))
    if not months:
        raise SystemExit(f"No data for {period}")

    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(13.333), Inches(7.5)
    cover = new_slide(deck, f"Operations review: {period}")
    add_lines(cover, [DRAFT_MARK, "All data is synthetic"], top=2.5, size=20)
    add_lines(new_slide(deck, "Summary"), commentary(data, kpis, period))

    regions = list(data.region.unique())
    rows = []
    for metric, spec in kpis.items():
        cells = [number(get_kpi(data, kpis, r, metric, period)["value"])
                 for r in [*regions, "All"]]
        rows.append([spec["label"], *cells, spec["target"] if spec["target"] is not None else "-"])
    add_table(deck, "KPIs by region", ["KPI", *regions, "All", "Target"], rows,
              [3.6] + [1.7] * (len(regions) + 2))

    add_chart(deck, "SLA met % by region", regions,
              [get_kpi(data, kpis, r, "sla_pct", period)["value"] for r in regions],
              XL_CHART_TYPE.COLUMN_CLUSTERED)
    history = sorted(m for m in data.month.unique() if m <= months[-1])
    add_chart(deck, "SLA met % by month", history,
              [get_kpi(data, kpis, "All", "sla_pct", m)["value"] for m in history],
              XL_CHART_TYPE.LINE_MARKERS)

    rows = []
    for metric, spec in kpis.items():
        for site, part in compare(data, kpis, "All", metric, period)["drivers"][:2]:
            rows.append([spec["label"], site, f"{part:+.2f}"])
    add_table(deck, "Biggest site contributions to change",
              ["KPI", "Site", "Contribution to change"], rows, [4.5, 3.0, 3.5])

    found = issues[issues.month.isin(months)]
    add_table(deck, "Data issues in this period", ["Month", "Site", "Column", "Problem"],
              found[["month", "site", "column", "problem"]].values.tolist(),
              [2.0, 2.0, 3.5, 4.0])

    actions = update_actions(data, kpis, period)
    actions = actions[(actions.period == period) | (actions.status != "done")]
    add_table(deck, "Actions", ["Raised", "Site", "Action", "Owner", "Status"],
              actions[["period", "site", "action", "owner", "status"]].values.tolist(),
              [1.4, 1.5, 6.6, 1.5, 1.1])

    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"review_{period}_DRAFT.pptx"
    deck.save(path)
    return path


def approve(period, name):
    """Stamp the reviewed draft, including any edits made to it in PowerPoint."""
    draft = OUT / f"review_{period}_DRAFT.pptx"
    if not draft.exists():
        raise SystemExit("Build the draft first.")
    deck = Presentation(draft)
    for shape in deck.slides[0].shapes:
        if shape.has_text_frame:
            for paragraph in shape.text_frame.paragraphs:
                if paragraph.text == DRAFT_MARK:
                    paragraph.text = f"Approved by {name} on {date.today().isoformat()}"
                    path = OUT / f"review_{period}_APPROVED.pptx"
                    deck.save(path)
                    return path
    raise SystemExit("Draft mark not found on the first slide; not approving.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("period", nargs="?")
    parser.add_argument("--approve", metavar="NAME")
    args = parser.parse_args()
    period = args.period or max(load("regions.yaml")["months"])
    path = approve(period, args.approve) if args.approve else build(period)
    print(f"Saved {path}")


if __name__ == "__main__":
    main()
