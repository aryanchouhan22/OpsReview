"""Web API and page. Local: uvicorn app:app --reload   Vercel: detected automatically."""
import base64
import io
import sys
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse, Response
from pydantic import BaseModel, Field

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT / "src"))
from agent import Tools, ask  # noqa: E402
from kpis import compare, get_kpi  # noqa: E402
from upload import UploadError, read_upload, template  # noqa: E402

app = FastAPI()


@lru_cache
def sample_tools():
    return Tools()


class Source(BaseModel):
    """The visitor's file travels with each request and is never saved."""
    file: str | None = Field(None, max_length=2_800_000)  # base64
    name: str = ""


class View(Source):
    scope: str = "All"
    period: str = ""


class Question(Source):
    question: str = Field(min_length=1, max_length=300)


def tools_for(source):
    if source.file is None:
        return sample_tools()
    try:
        content = base64.b64decode(source.file, validate=True)
    except ValueError:
        raise UploadError("The file did not arrive intact. Please choose it again.")
    return Tools(*read_upload(content, source.name))


@app.exception_handler(UploadError)
def bad_upload(request, error):
    return JSONResponse({"error": str(error)}, status_code=400)


@app.get("/api/template.{kind}")
def download_template(kind: str):
    if kind not in ("csv", "xlsx"):
        return Response(status_code=404)
    return Response(template(kind), media_type="application/octet-stream", headers={
        "Content-Disposition": f"attachment; filename=opsreview_template.{kind}"})


@app.get("/")
def page():
    return FileResponse(ROOT / "web" / "index.html")


@app.post("/api/summary")
def summary(view: View):
    t = tools_for(view)
    data, scope, period = t.data, view.scope, view.period
    scopes = ["All", *sorted(data.region.unique()), *sorted(data.site.unique())]
    scope = scope if scope in scopes else "All"
    period = period if period in t.months else t.latest
    in_scope = data if scope == "All" else data[(data.region == scope) | (data.site == scope)]
    cards = []
    for metric, spec in t.kpis.items():
        now = get_kpi(data, t.kpis, scope, metric, period)
        moved = compare(data, t.kpis, scope, metric, period)
        sites = [{"site": s, **{k: get_kpi(data, t.kpis, s, metric, period)[k]
                                for k in ("value", "status")}}
                 for s in sorted(in_scope.site.unique())]
        sites.sort(key=lambda r: (r["value"] is None,
                                  (r["value"] or 0) * (1 if spec["higher_is_better"] else -1)))
        cards.append({"label": spec["label"], "target": spec["target"], "sites": sites,
                      "change": moved["change"], "trend": moved["trend"],
                      **{k: now[k] for k in ("value", "status", "used", "expected")}})
    return {"scopes": scopes, "periods": sorted(t.months, reverse=True),
            "scope": scope, "period": period, "cards": cards,
            "issues": [" ".join(x for x in (r.month, r.site, r.column, r.problem.replace("_", " "),
                                            r.detail) if x)
                       for r in t.issues.head(100).itertuples()],
            "issue_count": len(t.issues)}


@app.post("/api/ask")
def answer(body: Question):
    tools = tools_for(body)
    try:
        text, call = ask(body.question, tools)
    except Exception as error:
        print(f"ask failed: {error!r}")  # visible in the server logs only
        return {"answer": "The assistant is unavailable right now. Please try again.", "ran": None}
    return {"answer": text, "ran": call[0] if call else None}
