# OpsReview

An operations review agent. It checks monthly site files, calculates KPIs, builds a review deck and answers questions in chat. Facilities data is the example. **All data is synthetic.**

```mermaid
flowchart LR
    F[Site Excel files] --> V[Load and validate]
    V --> K[KPI engine]
    V --> I[Issue report]
    K --> D[Draft deck]
    I --> D
    D --> H[Human approval]
    Q[Question] --> L[LLM picks a function]
    L --> T[Fixed Python functions]
    K --> T
    I --> T
    T --> A[Answer written by code]
```

## Design choices
- **Code calculates; the LLM only routes.** It never writes a number.
- **Bad values are never guessed.** They are left empty and reported.
- **Totals before percentages**, so regional and quarterly figures are correct.
- **Like-for-like comparisons**: only sites with data in both periods.
- **A person approves** each deck.
- **Limited data sharing:** the LLM gets the question, site, region and KPI names and available months, not KPI values or rows.

## Run it (Windows cmd)

    python -m venv .venv
    .venv\Scripts\activate
    pip install -r requirements-dev.txt
    python src\generate.py
    python src\report.py
    python src\report.py --approve "Your Name"

Chat needs a Gemini API key from Google AI Studio:

    set GEMINI_API_KEY=your-key
    uvicorn app:app --reload

Settings are in `config\`. Set `GEMINI_MODEL` to use another model.

## Results

| Check | Result |
|---|---|
| Planted data errors found | 8 of 8 |
| Unit tests | 12 passing |
| Chat function and argument choice (`gemini-3.5-flash`) | 20 of 20 |

The errors and chat questions were written during development, so these show that the design works, not how it performs on unseen input.

    python -m pytest
    python src\evaluate.py

## Limitations
- One row per site per month. Visitors can upload one .xlsx or .csv file (2 MB, 100 sites, 36 months) using the page template. Uploads are not saved. KPI targets are fixed in `config/kpis.yaml`.
- Chat handles each question on its own, with no follow-ups.
- The model can pick the wrong function, so each answer shows what ran.
- Deck commentary uses templates.
- Driver analysis shows which sites moved a KPI, not why.

## Deploy on Vercel
Import the repository, add `GEMINI_API_KEY` under Environment Variables, then deploy.
