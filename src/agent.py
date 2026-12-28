"""Chat agent. The model only picks a function and its arguments.

Code runs the function and writes the answer, so the model never writes a number.
Only the question and the names of sites and KPIs go to the model, not the data.
"""
import inspect
import os
import time

from ingest import ingest, load
from kpis import compare, get_kpi, months_in, rank_sites

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash")
HELP = ("I can't answer that from this data. I can: give a KPI, compare two periods, "
        "rank sites, show which sites drove a change, list data issues, "
        "list missing submissions, or draft a reminder.")


class Tools:
    def __init__(self, data=None, issues=None):
        if data is None:
            data, issues = ingest()
        self.data, self.issues = data, issues
        self.kpis = load("kpis.yaml")["kpis"]
        self.months = set(self.data.month)
        self.latest = max(self.months)

    def _check(self, period, metric=None):
        if metric is not None and metric not in self.kpis:
            raise ValueError(f"Unknown KPI: {metric}")
        if not months_in(period, self.months):
            raise ValueError(f"No data for period: {period}")

    def _show(self, value):
        return "no data" if value is None else f"{value:.2f}"

    def get_kpi(self, scope, metric, period=None):
        """Value of one KPI for a site, a region or All."""
        period = period or self.latest
        self._check(period, metric)
        r = get_kpi(self.data, self.kpis, scope, metric, period)
        note = " Partial period." if r["partial_period"] else ""
        return (f"{self.kpis[metric]['label']} for {scope}, {period}: "
                f"{self._show(r['value'])} ({r['status'].replace('_', ' ')}; "
                f"data for {r['used']} of {r['expected']} site-months).{note}")

    def compare_periods(self, scope, metric, period_a, period_b):
        """Change in one KPI from period_a (earlier) to period_b (later)."""
        self._check(period_a, metric)
        self._check(period_b, metric)
        r = compare(self.data, self.kpis, scope, metric, period_b, earlier=period_a)
        if r["change"] is None:
            return "No like-for-like data to compare those periods."
        return (f"{self.kpis[metric]['label']} for {scope}: {r['earlier_value']:.2f} in "
                f"{period_a}, {r['value']:.2f} in {period_b}. {r['trend'].capitalize()} "
                f"({r['change']:+.2f}), {len(r['sites_compared'])} comparable sites.")

    def rank_sites(self, metric, period=None, n=3):
        """The worst performing sites for one KPI."""
        period = period or self.latest
        self._check(period, metric)
        rows = rank_sites(self.data, self.kpis, metric, period, max(1, int(n)))
        listed = "; ".join(f"{r['scope']} {r['value']:.2f}" for r in rows)
        return f"Worst sites on {self.kpis[metric]['label']}, {period}: {listed or 'no data'}."

    def explain_change(self, metric, period=None, scope="All"):
        """Which sites drove the change in a KPI since the previous period."""
        period = period or self.latest
        self._check(period, metric)
        r = compare(self.data, self.kpis, scope, metric, period)
        if r["change"] is None:
            return "No like-for-like data for the previous period."
        parts = "; ".join(f"{site} {value:+.2f}" for site, value in r["drivers"][:3])
        return (f"{self.kpis[metric]['label']} for {scope} changed {r['change']:+.2f} from "
                f"{r['earlier']} to {period}. Largest site contributions: {parts}.")

    def list_data_issues(self, period=None):
        """Validation problems found in the site files."""
        period = period or self.latest
        self._check(period)
        rows = self.issues[self.issues.month.isin(months_in(period, self.months))]
        listed = "; ".join(f"{r.month} {r.site} {r.column} {r.problem}".replace("  ", " ")
                           for r in rows.itertuples())
        return f"Data issues in {period}: {listed or 'none'}."

    def missing_submissions(self, period=None):
        """Sites that have not sent a file."""
        period = period or self.latest
        self._check(period)
        rows = self.issues[self.issues.month.isin(months_in(period, self.months))
                           & (self.issues.problem == "missing_file")]
        listed = "; ".join(f"{r.site} ({r.month})" for r in rows.itertuples())
        return f"Missing files for {period}: {listed or 'none'}."

    def draft_reminder(self, site, period=None):
        """Draft a message asking a site for a missing or corrected file."""
        period = period or self.latest
        self._check(period)
        if site not in set(self.data.site):
            raise ValueError(f"Unknown site: {site}")
        rows = self.issues[(self.issues.site == site)
                           & self.issues.month.isin(months_in(period, self.months))]
        if rows.empty:
            return f"No problems recorded for {site} in {period}, so no reminder is needed."
        what = ", ".join(f"{r.month}: {r.column or 'file'} ({r.problem})" for r in rows.itertuples())
        return (f"DRAFT (not sent)\nHello {site} team,\nPlease send a corrected file. "
                f"We found: {what}.\nThank you.")


TOOL_NAMES = ["get_kpi", "compare_periods", "rank_sites", "explain_change",
              "list_data_issues", "missing_submissions", "draft_reminder"]


def system_prompt(tools):
    return (
        "You route questions about site operations to one function. Do not answer yourself. "
        "If no function fits, or the question asks for a forecast, a cause outside the data "
        "or advice, call no function.\n"
        f"KPI ids: {', '.join(tools.kpis)}. overdue_rate is overdue work orders.\n"
        f"Scopes: All, {', '.join(sorted(set(tools.data.region)))}, "
        f"{', '.join(sorted(set(tools.data.site)))}.\n"
        f"Months: {', '.join(sorted(tools.months))}. Quarters look like 2026-Q3. "
        f"The latest month is {tools.latest}; use it if no period is given."
    )


def declarations(tools):
    """Describe each function to the model, built from its signature and docstring."""
    result = []
    for name in TOOL_NAMES:
        function = getattr(tools, name)
        properties, required = {}, []
        for param in inspect.signature(function).parameters.values():
            properties[param.name] = {"type": "integer" if param.name == "n" else "string"}
            if param.name == "metric":
                properties[param.name]["enum"] = list(tools.kpis)
            if param.default is param.empty:
                required.append(param.name)
        result.append({"name": name, "description": inspect.getdoc(function),
                       "parameters_json_schema": {"type": "object", "properties": properties,
                                                  "required": required}})
    return result


def gemini_choose(question, tools):
    """Return (function name, arguments), or None if the model picks nothing."""
    from google import genai
    from google.genai import errors, types

    client = genai.Client()  # reads the GEMINI_API_KEY environment variable
    config = types.GenerateContentConfig(
        system_instruction=system_prompt(tools),
        tools=[types.Tool(function_declarations=declarations(tools))],
    )
    for wait in (5, 15, 30, None):
        try:
            reply = client.models.generate_content(
                model=MODEL, contents=question, config=config)
            break
        except errors.APIError as error:
            # Retry only "busy" and "too many requests"; other errors are real problems.
            if error.code not in (429, 503) or wait is None:
                raise
            print(f"Gemini returned {error.code}; retrying in {wait}s...")
            time.sleep(wait)
    calls = reply.function_calls
    return (calls[0].name, dict(calls[0].args or {})) if calls else None


def ask(question, tools, choose=gemini_choose):
    """Return (answer, call). The call is shown so a person can check the routing."""
    call = choose(question, tools)
    if not call or call[0] not in TOOL_NAMES:
        return HELP, None
    name, args = call
    function = getattr(tools, name)
    try:
        inspect.signature(function).bind(**args)
        return function(**args), call
    except (TypeError, ValueError) as error:
        return f"I couldn't run that: {error}", call
