# FinPulse system architecture

```mermaid
flowchart LR
    Browser["Browser"] -->|"127.0.0.1:8080"| Web
    subgraph Pod["Rootless Podman pod · synthetic or live"]
        Web["Nginx · React / Tailwind / Recharts"] -->|"same-origin /api"| API
        API["FastAPI · one process"]
        API --> News["Company catalog, refresh, deduplication"]
        API --> Analysis["Pandas, NumPy, SciPy and exchange calendar"]
        News --> Models["CPU FinBERT or fixture scores"]
        API --> DB[("PostgreSQL")]
        News --> DB
        Analysis --> DB
    end
    News -->|"live mode"| FH["Finnhub"]
    API -->|"authorized opt-in"| Yahoo["Yahoo Finance via yfinance"]
    CSV["Permitted CSV"] --> API
    DB --> Data[("Mode-specific volume")]
    Models --> Cache[("Pinned model snapshot")]
    Job["One-off training and evaluation container"] --> Cache
    Job --> Artifacts[("Private evaluation artifacts")]
    Artifacts --> API
```

The three services share the pod's network namespace. FastAPI and PostgreSQL bind to pod loopback. Nginx is published to host loopback. A separate pod and PostgreSQL volume are available for each data mode. The operator can run both modes concurrently using different host ports.

Company lookup is local. Dashboard and analytics reads query PostgreSQL. A refresh creates a persisted run, then the API fetches and scores the headlines in an in-process task. A single lock bounds refresh concurrency. Idempotent writes attach a matching article to its company and reuse predictions for the same model revision. A failed transaction preserves prior data. API restart marks interrupted runs failed so the next manual refresh can recover them.

```mermaid
erDiagram
    COMPANY ||--o{ ARTICLE_COMPANY : links
    ARTICLE ||--o{ ARTICLE_COMPANY : links
    ARTICLE ||--o{ SENTIMENT_PREDICTION : receives
    COMPANY ||--o{ REFRESH_RUN : refreshes
    COMPANY ||--o{ STOCK_PRICE : records
```

Predictions store class probabilities keyed by article and model revision. The API derives label, confidence and score. The evaluation workflow stores versioned JSON and trusted local Joblib files in the artifacts volume.

## API and data conventions

The OpenAPI document is available at `/api/openapi.json` and Swagger UI at `/api/docs`. Business routes use `/api/v1`. Send `X-FinPulse: local` for POST requests from local clients. Dashboard periods are 7, 30 or 90 Eastern calendar days inclusive of today. News pagination uses `offset` and `limit`. Comparison accepts repeated `symbols` values. Dates and times use ISO 8601.

Calendar-day dashboard trends use gaps for missing news. Correlation assigns a headline to the first exchange close at or after publication. Returns use adjacent sessions with available adjusted closes. For next-session analysis, returns are shifted before dropping missing observations. Correlation uses one price source at a time, with CSV preferred. Statistical coefficients require 30 paired sessions with variation. Rolling Pearson requires 20 pairs within 30 exchange sessions.

## Operations

Build and dependency installation need network access. Synthetic runtime needs no external service. Model download is a separate network-enabled command. API and research inference use cached weights offline. For container diagnostics use `podman info`, `podman pod ps` and the `logs` command. A rootless UID mapping error should be investigated on the host by checking its Podman prerequisites and subordinate UID/GID setup. A working execution environment is required to validate the pod.

## Refresh sequence

```mermaid
sequenceDiagram
    participant UI as React
    participant API as FastAPI
    participant DB as PostgreSQL
    participant News as Fixture or Finnhub
    participant Model as Local sentiment inference
    UI->>API: Refresh company
    API->>DB: Read latest refresh
    alt Fresh cache
        API-->>UI: Return existing run
    else Refresh required
        API->>DB: Create running status
        API-->>UI: 202 and run ID
        API->>News: Fetch headlines
        API->>DB: Match IDs, URLs and headline fingerprints
        API->>Model: Score new headlines
        API->>DB: Commit article links and predictions
        UI->>API: Poll run and reload dashboard
    end
```

## Evaluation workflow

```mermaid
flowchart LR
    PhraseBank["Financial PhraseBank"] --> Split["Group duplicate text before splitting"]
    Split --> Train["Fit TF-IDF and Logistic Regression within folds"]
    Split --> Holdout["Baseline-only holdout"]
    Train --> Bench["Score frozen independent benchmark"]
    FinBERT["Pinned FinBERT snapshot"] --> Bench
    Bench --> Report["Classification, error and CPU metrics"]
```
