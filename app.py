"""Web API and page. Local: uvicorn app:app --reload   Vercel: detected automatically."""
import sys
from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

ROOT = Path(__file__).parent
sys.path.insert(0, str(ROOT / "src"))
from agent import Tools, ask  # noqa: E402
from kpis import compare, get_kpi  # noqa: E402

app = FastAPI()


@lru_cache
def tools():
    return Tools()


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=300)


@app.get("/")
def page():
    return FileResponse(ROOT / "web" / "index.html")


@app.get("/api/summary")
def summary(scope: str = "All", period: str = ""):
    t = tools()
    data = t.data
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
            "scope": scope, "period": period, "cards": cards}


@app.post("/api/ask")
def answer(body: Question):
    try:
        text, call = ask(body.question, tools())
    except Exception as error:
        print(f"ask failed: {error!r}")  # visible in the server logs only
        return {"answer": "The assistant is unavailable right now. Please try again.", "ran": None}
    return {"answer": text, "ran": call[0] if call else None}
